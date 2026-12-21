"""Interfaz gráfica (Tkinter).

La GUI vive solo en el proceso principal y es el único lugar que actualiza
widgets. No contiene lógica de simulación: crea un ejecutor (secuencial o
multiproceso) y lo hace avanzar con ``after()`` para no bloquear el bucle
gráfico.

Frecuencia de actualización del progreso (igual en todas las mediciones):
cada ``INTERVALO_MS`` ms aproximadamente.
"""
from __future__ import annotations

import time
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .configuracion import (ConfiguracionCaso, ErrorConfiguracion, ParametrosEjecucion,
                            cargar_configuracion)
from .ejecucion import EstadoEjecucion, ResumenEjecucion
from .indicadores import SIN_DATOS
from .multiproceso import CoordinadorMultiproceso
from .secuencial import EjecutorSecuencial

INTERVALO_MS = 50          # cada cuánto se refresca el progreso (ambos modos)
DIAS_POR_PASO = 50         # granularidad del modo secuencial dentro de un intervalo
LIMITE_CIERRE_S = 10.0     # espera máxima de los trabajadores al cerrar la ventana


# --------------------------------------------------------------------------
# Lectura y validación de entradas
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class EntradasEjecucion:
    parametros: ParametrosEjecucion
    probabilidad: float
    demora: int


def _leer_entero(texto: str, nombre: str, minimo: int) -> int:
    texto = texto.strip()
    try:
        valor = int(texto)
    except ValueError:
        raise ErrorConfiguracion(f"«{nombre}» debe ser un número entero (se escribió «{texto}»).")
    if valor < minimo:
        raise ErrorConfiguracion(f"«{nombre}» debe ser mayor o igual a {minimo}.")
    return valor


def _leer_probabilidad(texto: str) -> float:
    texto = texto.strip().replace(",", ".")
    try:
        valor = float(texto)
    except ValueError:
        raise ErrorConfiguracion(f"«Probabilidad de incidente» debe ser un número (se escribió «{texto}»).")
    if not 0 <= valor <= 1:
        raise ErrorConfiguracion("«Probabilidad de incidente» debe estar entre 0 y 1.")
    return valor


class FormularioParametros(ttk.LabelFrame):
    """Entradas modificables: días, semilla, trabajadores, lote, probabilidad y demora."""

    CAMPOS = (("dias", "Días"), ("semilla", "Semilla"), ("trabajadores", "Trabajadores"),
              ("lote", "Tamaño de lote"), ("probabilidad", "Probabilidad de incidente"),
              ("demora", "Demora por incidente (min)"))

    def __init__(self, padre: tk.Misc) -> None:
        super().__init__(padre, text="Parámetros", padding=8)
        self.variables: dict[str, tk.StringVar] = {}
        self._entradas: list[ttk.Entry] = []
        for fila, (clave, etiqueta) in enumerate(self.CAMPOS):
            ttk.Label(self, text=etiqueta).grid(row=fila, column=0, sticky="w", pady=2)
            var = tk.StringVar()
            entrada = ttk.Entry(self, textvariable=var, width=12)
            entrada.grid(row=fila, column=1, sticky="ew", padx=(8, 0), pady=2)
            self.variables[clave] = var
            self._entradas.append(entrada)
        ttk.Label(self, text="(En modo secuencial, «Trabajadores» no aplica.)",
                  foreground="gray").grid(row=len(self.CAMPOS), column=0, columnspan=2, sticky="w")

    def cargar_valores(self, caso: ConfiguracionCaso, parametros: ParametrosEjecucion) -> None:
        valores = {"dias": parametros.dias, "semilla": parametros.semilla,
                   "trabajadores": parametros.trabajadores, "lote": parametros.tamano_lote,
                   "probabilidad": caso.probabilidad_incidente, "demora": caso.demora_incidente}
        for clave, valor in valores.items():
            self.variables[clave].set(str(valor))

    def leer(self, usa_trabajadores: bool) -> EntradasEjecucion:
        """Valida las entradas; lanza ``ErrorConfiguracion`` con un mensaje claro."""
        v = {k: var.get() for k, var in self.variables.items()}
        dias = _leer_entero(v["dias"], "Días", 1)
        semilla = _leer_entero(v["semilla"], "Semilla", 0)
        trabajadores = _leer_entero(v["trabajadores"], "Trabajadores", 1) if usa_trabajadores else 1
        lote = _leer_entero(v["lote"], "Tamaño de lote", 1)
        probabilidad = _leer_probabilidad(v["probabilidad"])
        demora = _leer_entero(v["demora"], "Demora por incidente", 0)
        return EntradasEjecucion(ParametrosEjecucion(dias, semilla, trabajadores, lote),
                                 probabilidad, demora)

    def bloquear(self, bloqueado: bool) -> None:
        for entrada in self._entradas:
            entrada.configure(state="disabled" if bloqueado else "normal")


# --------------------------------------------------------------------------
# Paneles de seguimiento y resultados
# --------------------------------------------------------------------------
class PanelProgreso(ttk.LabelFrame):
    def __init__(self, padre: tk.Misc) -> None:
        super().__init__(padre, text="Seguimiento", padding=8)
        self.barra = ttk.Progressbar(self, maximum=100, length=360)
        self.barra.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.texto = tk.StringVar(value="Estado: en espera")
        ttk.Label(self, textvariable=self.texto).grid(row=1, column=0, columnspan=2,
                                                      sticky="w", pady=(6, 0))
        self.columnconfigure(0, weight=1)

    def mostrar(self, estado: str, modo: str, trabajadores: int | None,
                completados: int, solicitados: int, pids: dict[int, int] | None = None) -> None:
        self.barra["value"] = 100.0 * completados / solicitados if solicitados else 0
        trab = "no aplica" if trabajadores is None else str(trabajadores)
        texto = (f"Estado: {estado} | modo: {modo} | trabajadores: {trab}\n"
                 f"Días: {completados} / {solicitados}")
        if pids:
            texto += "\nPIDs: " + ", ".join(f"T{i}={pid}" for i, pid in sorted(pids.items()))
        self.texto.set(texto)


class PanelResultados(ttk.LabelFrame):
    """Datos de la ejecución e indicadores de la sección 5."""

    def __init__(self, padre: tk.Misc) -> None:
        super().__init__(padre, text="Resultados de la última ejecución", padding=8)
        self.tabla = ttk.Treeview(self, columns=("valor",), show="tree headings", height=17)
        self.tabla.heading("#0", text="Indicador")
        self.tabla.heading("valor", text="Valor")
        self.tabla.column("#0", width=280)
        self.tabla.column("valor", width=420)
        self.tabla.grid(row=0, column=0, sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

    def mostrar(self, resumen: ResumenEjecucion, caso: ConfiguracionCaso) -> None:
        self.tabla.delete(*self.tabla.get_children())
        p = resumen.parametros
        filas = [
            ("Escenarios solicitados", str(p.dias)),
            ("Escenarios completados", str(resumen.dias_completados)),
            ("Estado", resumen.estado.value),
            ("Modo", resumen.modo),
            ("Procesos trabajadores", "no aplica" if resumen.trabajadores is None
             else str(resumen.trabajadores)),
            ("Tamaño de lote", str(p.tamano_lote)),
            ("Semilla", str(p.semilla)),
            ("Probabilidad / demora", f"{resumen.probabilidad} / {resumen.demora} min"),
            ("Tiempo", SIN_DATOS if resumen.segundos is None else f"{resumen.segundos:.3f} s"),
        ]
        if resumen.pids:
            filas.append(("PIDs", ", ".join(str(pid) for _, pid in sorted(resumen.pids.items()))))
        indicadores = resumen.indicadores(caso).como_texto()
        if not resumen.completa:
            # Un resultado cancelado o fallido no permite concluir sobre la meta.
            indicadores[-1] = ("Evaluación de la meta",
                               f"no concluyente (ejecución {resumen.estado.value})")
        for nombre, valor in filas + [("", "")] + indicadores:
            self.tabla.insert("", "end", text=nombre, values=(valor,))


class TablaEjecuciones(ttk.LabelFrame):
    """Historial de ejecuciones para comparar tiempos."""

    COLUMNAS = (("modo", "Modo", 110), ("trab", "Trabajadores", 90), ("dias", "Días", 80),
                ("lote", "Lote", 60), ("semilla", "Semilla", 70), ("estado", "Estado", 90),
                ("tiempo", "Tiempo (s)", 90))

    def __init__(self, padre: tk.Misc) -> None:
        super().__init__(padre, text="Ejecuciones de esta sesión", padding=8)
        self.tabla = ttk.Treeview(self, columns=[c[0] for c in self.COLUMNAS],
                                  show="headings", height=6)
        for clave, titulo, ancho in self.COLUMNAS:
            self.tabla.heading(clave, text=titulo)
            self.tabla.column(clave, width=ancho, anchor="center")
        self.tabla.grid(row=0, column=0, sticky="nsew")
        self.columnconfigure(0, weight=1)

    def agregar(self, r: ResumenEjecucion) -> None:
        self.tabla.insert("", 0, values=(
            r.modo, "no aplica" if r.trabajadores is None else r.trabajadores,
            f"{r.dias_completados}/{r.dias_solicitados}", r.parametros.tamano_lote,
            r.parametros.semilla, r.estado.value,
            "-" if r.segundos is None else f"{r.segundos:.3f}"))


def clave_equivalencia(r: ResumenEjecucion) -> tuple:
    """Ejecuciones con la misma clave producen los mismos resultados."""
    return (r.parametros.dias, r.parametros.semilla, r.probabilidad, r.demora)


class PanelComparacion(ttk.LabelFrame):
    """Compara el último secuencial y el último multiproceso completos y equivalentes.

    Solo se usan ejecuciones completadas: las canceladas o fallidas no sirven
    para calcular aceleramiento.
    """

    def __init__(self, padre: tk.Misc) -> None:
        super().__init__(padre, text="Comparación secuencial vs. multiproceso", padding=8)
        self.texto = tk.StringVar(value="Ejecute ambos modos con la misma configuración "
                                        "(días, semilla, probabilidad y demora).")
        ttk.Label(self, textvariable=self.texto, justify="left").grid(sticky="w")

    def actualizar(self, historial: list[ResumenEjecucion]) -> None:
        completas = [r for r in historial if r.completa]
        if not completas:
            return
        ultimo = completas[-1]
        clave = clave_equivalencia(ultimo)
        sec = next((r for r in reversed(completas)
                    if r.modo == "secuencial" and clave_equivalencia(r) == clave), None)
        par = next((r for r in reversed(completas)
                    if r.modo == "multiproceso" and clave_equivalencia(r) == clave), None)
        if sec is None or par is None:
            falta = "secuencial" if sec is None else "multiproceso"
            self.texto.set(f"Falta una ejecución {falta} completa con días={clave[0]}, "
                           f"semilla={clave[1]}, probabilidad={clave[2]}, demora={clave[3]}.")
            return
        ts, tp, p = sec.segundos, par.segundos, par.trabajadores
        s = ts / tp
        iguales = sec.acumulador.como_tupla() == par.acumulador.como_tupla()
        self.texto.set(
            f"N = {clave[0]} días | semilla {clave[1]}\n"
            f"Secuencial: Ts = {ts:.3f} s  ({clave[0] / ts:,.0f} días/s)\n"
            f"Multiproceso ({p} trabajadores, lote {par.parametros.tamano_lote}): "
            f"Tp = {tp:.3f} s  ({clave[0] / tp:,.0f} días/s)\n"
            f"Aceleramiento S = Ts/Tp = {s:.3f} | Eficiencia E = S/p = {s / p:.3f}\n"
            f"Resultados idénticos: {'sí' if iguales else 'NO'}")


# --------------------------------------------------------------------------
# Ventana principal
# --------------------------------------------------------------------------
class AplicacionDistribucion:
    """Coordina formulario, ejecutor activo y paneles."""

    def __init__(self, raiz: tk.Tk, ruta_json: str | Path) -> None:
        self.raiz = raiz
        self.ruta_json = Path(ruta_json)
        self.caso: ConfiguracionCaso | None = None
        self._ejecutor = None
        self._id_after: str | None = None
        self._cerrando = False
        self._limite_cierre = 0.0
        self.historial: list[ResumenEjecucion] = []

        raiz.title("Distribución urbana – simulación Monte Carlo")
        raiz.protocol("WM_DELETE_WINDOW", self._al_cerrar)
        self._construir()
        self._cargar_json(mostrar_error=True)

    # -- construcción -------------------------------------------------------
    def _construir(self) -> None:
        marco = ttk.Frame(self.raiz, padding=10)
        marco.grid(sticky="nsew")
        self.raiz.columnconfigure(0, weight=1)
        self.raiz.rowconfigure(0, weight=1)

        archivo = ttk.Frame(marco)
        archivo.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        self.etiqueta_json = tk.StringVar()
        ttk.Label(archivo, textvariable=self.etiqueta_json).pack(side="left")
        self.boton_json = ttk.Button(archivo, text="Cambiar JSON…", command=self._elegir_json)
        self.boton_json.pack(side="right")

        izquierda = ttk.Frame(marco)
        izquierda.grid(row=1, column=0, sticky="nsw", padx=(0, 10))
        self.formulario = FormularioParametros(izquierda)
        self.formulario.pack(fill="x")

        botones = ttk.Frame(izquierda, padding=(0, 8))
        botones.pack(fill="x")
        self.boton_secuencial = ttk.Button(botones, text="Ejecutar secuencial",
                                           command=self._ejecutar_secuencial)
        self.boton_multiproceso = ttk.Button(botones, text="Ejecutar multiproceso",
                                             command=self._ejecutar_multiproceso)
        self.boton_cancelar = ttk.Button(botones, text="Cancelar", command=self._cancelar,
                                         state="disabled")
        for boton in (self.boton_secuencial, self.boton_multiproceso, self.boton_cancelar):
            boton.pack(fill="x", pady=2)

        self.progreso = PanelProgreso(izquierda)
        self.progreso.pack(fill="x")

        self.resultados = PanelResultados(marco)
        self.resultados.grid(row=1, column=1, sticky="nsew")
        self.ejecuciones = TablaEjecuciones(marco)
        self.ejecuciones.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.comparacion = PanelComparacion(marco)
        self.comparacion.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        marco.columnconfigure(1, weight=1)
        marco.rowconfigure(1, weight=1)

    # -- configuración ------------------------------------------------------
    def _cargar_json(self, mostrar_error: bool) -> bool:
        """Carga y valida el JSON. Devuelve ``False`` si hay errores."""
        try:
            caso, parametros = cargar_configuracion(self.ruta_json)
        except ErrorConfiguracion as exc:
            self.etiqueta_json.set(f"JSON: {self.ruta_json} (con errores)")
            if mostrar_error:
                messagebox.showerror("Configuración inválida", str(exc), parent=self.raiz)
            return False
        primera_carga = self.caso is None
        self.caso = caso
        self.etiqueta_json.set(f"JSON: {self.ruta_json}")
        if primera_carga:
            self.formulario.cargar_valores(caso, parametros)
        return True

    def _elegir_json(self) -> None:
        ruta = filedialog.askopenfilename(parent=self.raiz, filetypes=[("JSON", "*.json")],
                                          initialdir=self.ruta_json.parent)
        if ruta:
            self.ruta_json = Path(ruta)
            self.caso = None
            self._cargar_json(mostrar_error=True)

    def _preparar(self, usa_trabajadores: bool) -> tuple[ConfiguracionCaso, ParametrosEjecucion] | None:
        """Valida JSON y entradas antes de iniciar (fuera de la medición de tiempo)."""
        if self._ejecutor is not None:
            return None                      # impide ejecuciones superpuestas
        if not self._cargar_json(mostrar_error=True):
            return None
        try:
            entradas = self.formulario.leer(usa_trabajadores)
            caso = self.caso.con_incidentes(entradas.probabilidad, entradas.demora)
        except ErrorConfiguracion as exc:
            messagebox.showerror("Entrada inválida", str(exc), parent=self.raiz)
            return None
        return caso, entradas.parametros

    # -- ejecución secuencial -----------------------------------------------
    def _ejecutar_secuencial(self) -> None:
        preparado = self._preparar(usa_trabajadores=False)
        if preparado is None:
            return
        caso, parametros = preparado
        self._caso_en_curso = caso
        self._ejecutor = EjecutorSecuencial(caso, parametros)
        self._bloquear(True)
        self._ejecutor.iniciar()
        self._id_after = self.raiz.after(0, self._paso_secuencial)

    def _paso_secuencial(self) -> None:
        """Procesa días durante ~INTERVALO_MS y devuelve el control a Tkinter."""
        self._id_after = None
        ejecutor = self._ejecutor
        limite = time.perf_counter() + INTERVALO_MS / 1000
        while not ejecutor.terminado and time.perf_counter() < limite:
            ejecutor.avanzar(DIAS_POR_PASO)
        self._mostrar_progreso()
        if ejecutor.terminado:
            self._al_terminar()
        else:
            self._id_after = self.raiz.after(0, self._paso_secuencial)

    # -- ejecución multiproceso ---------------------------------------------
    def _ejecutar_multiproceso(self) -> None:
        preparado = self._preparar(usa_trabajadores=True)
        if preparado is None:
            return
        caso, parametros = preparado
        self._caso_en_curso = caso
        coordinador = CoordinadorMultiproceso(caso, parametros)
        self._ejecutor = coordinador
        self._bloquear(True)
        try:
            coordinador.iniciar()          # crea procesos y despacha los primeros lotes
        except Exception as exc:           # p. ej. el SO no permite crear procesos
            if coordinador.estado is not EstadoEjecucion.PREPARADA:
                coordinador.cerrar(LIMITE_CIERRE_S)
            self._ejecutor = None
            self._bloquear(False)
            messagebox.showerror("No se pudo iniciar", f"Error al crear los trabajadores:\n{exc}",
                                 parent=self.raiz)
            return
        self._mostrar_progreso()
        self._id_after = self.raiz.after(INTERVALO_MS, self._sondear_multiproceso)

    def _sondear_multiproceso(self) -> None:
        """Lee los mensajes disponibles sin bloquear y vuelve a programarse."""
        self._id_after = None
        coordinador = self._ejecutor
        terminado = coordinador.sondear()
        if not terminado and self._cerrando and time.perf_counter() > self._limite_cierre:
            coordinador.cerrar(limite_s=0)   # último recurso: join con límite y terminate()
            terminado = True
        self._mostrar_progreso()
        if terminado:
            self._al_terminar()
        else:
            self._id_after = self.raiz.after(INTERVALO_MS, self._sondear_multiproceso)

    # -- control común --------------------------------------------------------
    def _cancelar(self) -> None:
        if self._ejecutor is not None and not self._ejecutor.terminado:
            self._ejecutor.cancelar()
            self.boton_cancelar.configure(state="disabled")
            self._mostrar_progreso()

    def _mostrar_progreso(self) -> None:
        e = self._ejecutor
        multiproceso = e.modo == "multiproceso"
        estado = "cerrando la aplicación…" if self._cerrando else e.estado.value
        self.progreso.mostrar(estado, e.modo,
                              e.parametros.trabajadores if multiproceso else None,
                              e.dias_completados, e.parametros.dias,
                              e.pids if multiproceso else None)

    def _al_terminar(self) -> None:
        resumen = self._ejecutor.resumen()
        self._ejecutor = None
        if self._cerrando:
            self.raiz.destroy()
            return
        self.historial.append(resumen)
        self.resultados.mostrar(resumen, self._caso_en_curso)
        self.ejecuciones.agregar(resumen)
        self.comparacion.actualizar(self.historial)
        self._bloquear(False)
        if resumen.estado is EstadoEjecucion.FALLIDA:
            messagebox.showerror("Ejecución fallida", "\n\n".join(resumen.errores) or
                                 "La ejecución no se completó.", parent=self.raiz)

    def _bloquear(self, ejecutando: bool) -> None:
        estado = "disabled" if ejecutando else "normal"
        self.formulario.bloquear(ejecutando)
        for boton in (self.boton_secuencial, self.boton_multiproceso, self.boton_json):
            boton.configure(state=estado)
        self.boton_cancelar.configure(state="normal" if ejecutando else "disabled")

    def _al_cerrar(self) -> None:
        """Cierre de la ventana.

        Con trabajadores activos no se destruye la ventana de inmediato: se
        cancela, se siguen drenando resultados con ``after()`` hasta que todos
        confirman su salida y se hace ``join()``; luego se destruye la ventana.
        """
        if self._cerrando:
            return
        e = self._ejecutor
        if e is not None and e.modo == "multiproceso" and not e.terminado:
            self._cerrando = True
            self._limite_cierre = time.perf_counter() + LIMITE_CIERRE_S
            e.cancelar()
            self._bloquear(True)
            self.boton_cancelar.configure(state="disabled")
            self._mostrar_progreso()
            return                           # _sondear_multiproceso destruirá la ventana
        if e is not None and not e.terminado:
            e.cancelar()                     # secuencial: se detiene en el acto
        if self._id_after is not None:
            self.raiz.after_cancel(self._id_after)
        self.raiz.destroy()


def main(ruta_json: str | Path) -> None:
    raiz = tk.Tk()
    raiz.minsize(980, 620)
    AplicacionDistribucion(raiz, ruta_json)
    raiz.mainloop()
