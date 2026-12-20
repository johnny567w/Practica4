"""Ejecución secuencial (referencia de corrección y rendimiento).

Se avanza por bloques cortos con ``avanzar()`` para que la GUI pueda llamarlo
desde ``after()`` sin congelarse; ``ejecutar()`` hace todo de una vez.
"""
from __future__ import annotations

import time

from .configuracion import ConfiguracionCaso, ParametrosEjecucion
from .ejecucion import EstadoEjecucion, ResumenEjecucion
from .simulacion import SimuladorJornada


class EjecutorSecuencial:
    modo = "secuencial"

    def __init__(self, caso: ConfiguracionCaso, parametros: ParametrosEjecucion) -> None:
        self.caso = caso
        self.parametros = parametros
        self.estado = EstadoEjecucion.PREPARADA
        self._simulador = SimuladorJornada(caso, parametros.semilla)
        self._acumulador = self._simulador.nuevo_acumulador()
        self._siguiente_dia = 0
        self._t0: float | None = None
        self._segundos: float | None = None

    # -- control ------------------------------------------------------------
    def iniciar(self) -> None:
        if self.estado is not EstadoEjecucion.PREPARADA:
            raise RuntimeError("La ejecución ya fue iniciada.")
        self._t0 = time.perf_counter()
        self.estado = EstadoEjecucion.EJECUTANDO

    def avanzar(self, max_dias: int | None = None) -> bool:
        """Simula hasta ``max_dias`` días más. Devuelve ``True`` al terminar."""
        if self.estado is not EstadoEjecucion.EJECUTANDO:
            return self.terminado
        bloque = max_dias if max_dias is not None else self.parametros.tamano_lote
        fin = min(self._siguiente_dia + bloque, self.parametros.dias)
        simular_en, acc = self._simulador.simular_en, self._acumulador
        for id_dia in range(self._siguiente_dia, fin):
            simular_en(id_dia, acc)
        self._siguiente_dia = fin
        if fin == self.parametros.dias:
            self._finalizar(EstadoEjecucion.COMPLETADA)
        return self.terminado

    def cancelar(self) -> None:
        """Cancela entre bloques; conserva los días ya completados."""
        if self.estado is EstadoEjecucion.EJECUTANDO:
            self._finalizar(EstadoEjecucion.CANCELADA)

    def ejecutar(self) -> ResumenEjecucion:
        self.iniciar()
        while not self.avanzar():
            pass
        return self.resumen()

    def _finalizar(self, estado: EstadoEjecucion) -> None:
        self._segundos = time.perf_counter() - self._t0
        self.estado = estado

    # -- consulta -----------------------------------------------------------
    @property
    def terminado(self) -> bool:
        return self.estado.es_final

    @property
    def dias_completados(self) -> int:
        return self._acumulador.dias_completados

    def resumen(self) -> ResumenEjecucion:
        return ResumenEjecucion(
            modo=self.modo, trabajadores=None, parametros=self.parametros,
            probabilidad=self.caso.probabilidad_incidente, demora=self.caso.demora_incidente,
            estado=self.estado, acumulador=self._acumulador, segundos=self._segundos,
        )
