"""Ejecución multiproceso con ``multiprocessing.Process`` (contexto ``spawn``).

Protocolo de mensajes
---------------------
Cola de tareas (principal → trabajadores):
    ``Lote``              lote de identificadores de día a simular.
    ``None``              centinela de fin de trabajo (uno por trabajador).

Cola de resultados (trabajadores → principal), tuplas cuyo primer campo es el tipo:
    ``("inicio", id_trabajador, pid)``
    ``("resultado", id_trabajador, id_lote, inicio, fin_procesado, acumulador, completo)``
    ``("error", id_trabajador, pid, traza)``
    ``("salida", id_trabajador, pid)``

El principal nunca decide el fin con ``Queue.empty()``/``qsize()``: cuenta lotes
y días recibidos y espera la confirmación de salida (o el código de salida) de
cada trabajador. ``sondear()`` no bloquea, para poder llamarlo desde la GUI.
"""
from __future__ import annotations

import multiprocessing as mp
import os
import queue
import time
import traceback
from collections import deque

from .configuracion import ConfiguracionCaso, ParametrosEjecucion
from .ejecucion import EstadoEjecucion, Lote, ResumenEjecucion, dividir_en_lotes
from .simulacion import AcumuladorResultados, SimuladorJornada

ESPERA_TAREA_S = 0.2      # tiempo máximo de espera bloqueante del trabajador
ESPERA_JOIN_S = 5.0       # espera de join() al cerrar


# --------------------------------------------------------------------------
# Función de entrada del proceso trabajador (importable → serializable con spawn)
# --------------------------------------------------------------------------
def trabajador(id_trabajador: int, caso: ConfiguracionCaso, semilla: int,
               tareas, resultados, cancelar) -> None:
    """Toma lotes de la cola de tareas hasta recibir el centinela ``None``.

    Consulta ``cancelar`` entre jornadas; si se activa, devuelve el avance de
    las jornadas completas del lote en curso y descarta los lotes restantes.
    """
    pid = os.getpid()
    resultados.put(("inicio", id_trabajador, pid))
    try:
        simulador = SimuladorJornada(caso, semilla)
        while True:
            try:
                tarea = tareas.get(timeout=ESPERA_TAREA_S)
            except queue.Empty:
                if cancelar.is_set():
                    break             # no quedarse esperando tareas tras cancelar
                continue
            if tarea is None:         # centinela
                break
            if cancelar.is_set():
                continue              # se descarta; se sigue hasta el centinela
            lote: Lote = tarea
            acumulador = simulador.nuevo_acumulador()
            fin = lote.inicio
            for id_dia in range(lote.inicio, lote.fin):
                if cancelar.is_set():
                    break
                simulador.simular_en(id_dia, acumulador)
                fin = id_dia + 1
            resultados.put(("resultado", id_trabajador, lote.id_lote, lote.inicio, fin,
                            acumulador, fin == lote.fin))
    except BaseException:  # noqa: BLE001 - se informa cualquier fallo al principal
        resultados.put(("error", id_trabajador, pid, traceback.format_exc()))
        raise SystemExit(1)
    resultados.put(("salida", id_trabajador, pid))


# --------------------------------------------------------------------------
# Coordinador en el proceso principal
# --------------------------------------------------------------------------
class CoordinadorMultiproceso:
    modo = "multiproceso"

    def __init__(self, caso: ConfiguracionCaso, parametros: ParametrosEjecucion,
                 lotes_en_vuelo_por_trabajador: int = 2) -> None:
        self.caso = caso
        self.parametros = parametros
        self.estado = EstadoEjecucion.PREPARADA
        self._max_en_vuelo = max(1, lotes_en_vuelo_por_trabajador) * parametros.trabajadores
        self._acumulador = AcumuladorResultados(num_rutas=len(caso.rutas))
        self._pendientes: deque[Lote] = deque()
        self._enviados: dict[int, Lote] = {}     # id_lote → lote en vuelo
        self._recibidos: set[int] = set()
        self._total_lotes = 0
        self._centinelas_enviados = False
        self._cancelado = False
        self._procesos: dict[int, mp.Process] = {}
        self._pids: dict[int, int] = {}
        self._salidas: set[int] = set()
        self._terminados: dict[int, int | None] = {}   # id → exitcode observado
        self._errores: list[str] = []
        self._t0: float | None = None
        self._segundos: float | None = None

    # -- inicio ---------------------------------------------------------------
    def iniciar(self) -> None:
        if self.estado is not EstadoEjecucion.PREPARADA:
            raise RuntimeError("La ejecución ya fue iniciada.")
        self._t0 = time.perf_counter()
        ctx = mp.get_context("spawn")
        self._tareas = ctx.Queue()
        self._resultados = ctx.Queue()
        self._evento_cancelar = ctx.Event()

        lotes = dividir_en_lotes(self.parametros.dias, self.parametros.tamano_lote)
        self._pendientes.extend(lotes)
        self._total_lotes = len(lotes)

        for i in range(self.parametros.trabajadores):
            proceso = ctx.Process(
                target=trabajador, name=f"trabajador-{i}",
                args=(i, self.caso, self.parametros.semilla,
                      self._tareas, self._resultados, self._evento_cancelar),
            )
            self._procesos[i] = proceso
            proceso.start()
        self.estado = EstadoEjecucion.EJECUTANDO
        self._despachar()

    # -- despacho -------------------------------------------------------------
    def _despachar(self) -> None:
        """Mantiene a lo sumo ``_max_en_vuelo`` lotes en la cola de tareas."""
        while self._pendientes and len(self._enviados) < self._max_en_vuelo:
            lote = self._pendientes.popleft()
            self._enviados[lote.id_lote] = lote
            self._tareas.put(lote)
        if not self._pendientes:
            self._enviar_centinelas()

    def _enviar_centinelas(self) -> None:
        if not self._centinelas_enviados:
            for _ in self._procesos:
                self._tareas.put(None)
            self._centinelas_enviados = True

    def _detener_despacho(self) -> None:
        self._pendientes.clear()
        self._evento_cancelar.set()
        self._enviar_centinelas()

    # -- sondeo ---------------------------------------------------------------
    def sondear(self, espera: float = 0.0, max_mensajes: int = 500) -> bool:
        """Procesa mensajes disponibles sin bloquear la GUI.

        ``espera`` > 0 permite bloquear brevemente en el primer ``get`` (modo
        consola). Devuelve ``True`` cuando la ejecución terminó.
        """
        if self.estado.es_final or self.estado is EstadoEjecucion.PREPARADA:
            return self.estado.es_final
        for n in range(max_mensajes):
            try:
                if n == 0 and espera > 0:
                    mensaje = self._resultados.get(timeout=espera)
                else:
                    mensaje = self._resultados.get_nowait()
            except queue.Empty:
                break
            self._procesar(mensaje)
        if not self._cancelado and not self._errores:
            self._despachar()
        self._revisar_procesos()
        if len(self._salidas | self._terminados.keys()) == len(self._procesos):
            self._finalizar()
        return self.estado.es_final

    def _procesar(self, mensaje: tuple) -> None:
        tipo = mensaje[0]
        if tipo == "inicio":
            _, id_trab, pid = mensaje
            self._pids[id_trab] = pid
        elif tipo == "resultado":
            _, id_trab, id_lote, inicio, fin, acumulador, completo = mensaje
            self._registrar_resultado(id_trab, id_lote, inicio, fin, acumulador, completo)
        elif tipo == "error":
            _, id_trab, pid, traza = mensaje
            self._registrar_error(f"Trabajador {id_trab} (PID {pid}) falló:\n{traza}")
        elif tipo == "salida":
            self._salidas.add(mensaje[1])
        else:
            self._registrar_error(f"Mensaje desconocido: {mensaje!r}")

    def _registrar_resultado(self, id_trab: int, id_lote: int, inicio: int, fin: int,
                             acumulador: AcumuladorResultados, completo: bool) -> None:
        lote = self._enviados.pop(id_lote, None)
        if id_lote in self._recibidos or lote is None:
            self._registrar_error(f"Lote {id_lote} duplicado o no despachado (trabajador {id_trab}).")
            return
        if inicio != lote.inicio or not lote.inicio <= fin <= lote.fin \
                or acumulador.dias_completados != fin - inicio:
            self._registrar_error(f"Lote {id_lote} con conteo inconsistente.")
            return
        if not completo and not self._cancelado:
            self._registrar_error(f"Lote {id_lote} incompleto sin cancelación.")
            return
        self._recibidos.add(id_lote)
        self._acumulador.fusionar(acumulador)

    def _registrar_error(self, texto: str) -> None:
        self._errores.append(texto)
        if self.estado is EstadoEjecucion.EJECUTANDO:
            self._detener_despacho()      # los demás trabajadores terminan ordenadamente

    def _revisar_procesos(self) -> None:
        """Detecta salidas inesperadas mediante ``is_alive()`` y ``exitcode``."""
        for id_trab, proceso in self._procesos.items():
            if id_trab in self._terminados or proceso.is_alive():
                continue
            self._terminados[id_trab] = proceso.exitcode
            if proceso.exitcode != 0:
                self._registrar_error(
                    f"El trabajador {id_trab} (PID {proceso.pid}) terminó inesperadamente "
                    f"con código {proceso.exitcode}.")

    # -- cancelación y cierre -----------------------------------------------
    def cancelar(self) -> None:
        """Cancelación cooperativa: detiene el despacho y activa el evento."""
        if self.estado is EstadoEjecucion.EJECUTANDO:
            self._cancelado = True
            self.estado = EstadoEjecucion.CANCELANDO
            self._detener_despacho()

    def cerrar(self, limite_s: float = 10.0) -> ResumenEjecucion:
        """Cancela y espera el cierre ordenado de los trabajadores.

        Se usa al cerrar la aplicación. Si en ``limite_s`` segundos los
        trabajadores no confirmaron su salida, se finaliza igualmente: ``join()``
        con tiempo límite y, solo como último recurso, ``terminate()``.
        """
        if self.estado is EstadoEjecucion.PREPARADA or self.estado.es_final:
            return self.resumen()
        self.cancelar()
        limite = time.perf_counter() + limite_s
        while not self.sondear(espera=0.05):
            if time.perf_counter() > limite:
                self._errores.append("Cierre: los trabajadores no confirmaron su salida a tiempo.")
                self._finalizar()
                break
        return self.resumen()

    def ejecutar(self, espera: float = 0.05) -> ResumenEjecucion:
        """Ejecuta de principio a fin (modo consola / pruebas)."""
        self.iniciar()
        while not self.sondear(espera=espera):
            pass
        return self.resumen()

    def _finalizar(self) -> None:
        # Todos los trabajadores enviaron "salida" o ya no están vivos: lo que
        # hayan puesto en la cola ya está en la tubería; se drena el resto.
        while True:
            try:
                self._procesar(self._resultados.get_nowait())
            except queue.Empty:
                break
        for id_trab, proceso in self._procesos.items():
            proceso.join(ESPERA_JOIN_S)
            if proceso.is_alive():   # último recurso, no es el camino normal
                self._registrar_error(f"El trabajador {id_trab} no cerró; se forzó terminate().")
                proceso.terminate()
                proceso.join()
            self._terminados[id_trab] = proceso.exitcode
            if proceso.exitcode != 0 and not any(f"trabajador {id_trab} " in e.lower()
                                                 for e in self._errores):
                self._errores.append(f"El trabajador {id_trab} terminó con código {proceso.exitcode}.")
        # Ya no hay lectores: los centinelas sobrantes pueden descartarse.
        self._tareas.close()
        self._tareas.cancel_join_thread()
        self._resultados.close()
        self._resultados.join_thread()
        self._segundos = time.perf_counter() - self._t0

        if self._errores:
            self.estado = EstadoEjecucion.FALLIDA
        elif self._cancelado:
            self.estado = EstadoEjecucion.CANCELADA
        elif (len(self._recibidos) != self._total_lotes
              or self._acumulador.dias_completados != self.parametros.dias):
            faltantes = self.parametros.dias - self._acumulador.dias_completados
            self._errores.append(f"Faltan {faltantes} días / "
                                 f"{self._total_lotes - len(self._recibidos)} lotes.")
            self.estado = EstadoEjecucion.FALLIDA
        else:
            self.estado = EstadoEjecucion.COMPLETADA

    # -- consulta -------------------------------------------------------------
    @property
    def terminado(self) -> bool:
        return self.estado.es_final

    @property
    def dias_completados(self) -> int:
        return self._acumulador.dias_completados

    @property
    def pids(self) -> dict[int, int]:
        return dict(self._pids)

    def procesos_vivos(self) -> list[int]:
        return [p.pid for p in self._procesos.values() if p.is_alive()]

    def resumen(self) -> ResumenEjecucion:
        return ResumenEjecucion(
            modo=self.modo, trabajadores=self.parametros.trabajadores,
            parametros=self.parametros, probabilidad=self.caso.probabilidad_incidente,
            demora=self.caso.demora_incidente, estado=self.estado,
            acumulador=self._acumulador, segundos=self._segundos,
            pids=dict(self._pids), codigos_salida=dict(self._terminados),
            errores=list(self._errores),
        )
