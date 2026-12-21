"""Experimentos y medición de rendimiento (sección 8).

Ejecuta 18 corridas completas: para N = 10 000 y N = 100 000, tres repeticiones
de cada modo (secuencial, multiproceso con 1 trabajador y con 2 trabajadores),
con semilla 2026, lote 100, probabilidad 0,10, demora 20 y el JSON original.

Por defecto las corridas se hacen **a través de la aplicación con GUI**: se abre
la ventana, se cargan los parámetros en el formulario y se pulsan los mismos
botones que usaría una persona. El tiempo es el que mide la propia aplicación
con ``time.perf_counter()`` (desde ``iniciar()`` hasta consolidar resultados y
cerrar procesos y colas). Queda fuera la carga del JSON, la exportación, las
gráficas y la presentación. El progreso se refresca cada ``gui.INTERVALO_MS``
ms en ambos modos.

Uso::

    python experimentos.py                    # 18 corridas con GUI
    python experimentos.py --consola          # sin ventana (solo para pruebas)
    python experimentos.py --solo-graficas    # rehace resumen y gráficas desde el CSV
"""
from __future__ import annotations

import argparse
import csv
import ctypes
import json
import multiprocessing as mp
import os
import platform
import statistics
import subprocess
import sys
import time
import tkinter as tk
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from distribucion import gui
from distribucion.configuracion import cargar_configuracion
from distribucion.ejecucion import ResumenEjecucion
from distribucion.multiproceso import CoordinadorMultiproceso
from distribucion.secuencial import EjecutorSecuencial

RAIZ = Path(__file__).resolve().parent
JSON = RAIZ / "caso_distribucion.json"

TAMANOS = (10_000, 100_000)
MODOS = (("secuencial", None), ("multiproceso", 1), ("multiproceso", 2))
REPETICIONES = 3
SEMILLA, LOTE, PROBABILIDAD, DEMORA = 2026, 100, 0.10, 20

# Paleta categórica validada (slots 1-3), siempre en el mismo orden por modo.
COLORES = {"secuencial": "#257de0", "multiproceso 1": "#f47230", "multiproceso 2": "#00b894"}
TINTA, TINTA_SECUNDARIA, REJILLA = "#191919", "#666666", "#e6e6e6"


# --------------------------------------------------------------------------
# Entorno
# --------------------------------------------------------------------------
def _info_cpu_windows() -> dict:
    comando = ("Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,"
               "NumberOfLogicalProcessors | ConvertTo-Json")
    salida = subprocess.run(["powershell", "-NoProfile", "-Command", comando],
                            capture_output=True, text=True, timeout=30).stdout
    datos = json.loads(salida)
    datos = datos[0] if isinstance(datos, list) else datos
    return {"cpu": datos["Name"].strip(), "nucleos_fisicos": datos["NumberOfCores"],
            "nucleos_logicos": datos["NumberOfLogicalProcessors"]}


def _ram_gb() -> float | None:
    if sys.platform == "win32":
        class Memoria(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        memoria = Memoria()
        memoria.dwLength = ctypes.sizeof(Memoria)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memoria))
        return round(memoria.ullTotalPhys / 1024 ** 3, 1)
    try:
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3, 1)
    except (ValueError, OSError, AttributeError):
        return None


def registrar_entorno(con_gui: bool) -> dict:
    cpu = {"cpu": platform.processor(), "nucleos_fisicos": None,
           "nucleos_logicos": os.cpu_count()}
    if sys.platform == "win32":
        try:
            cpu = _info_cpu_windows()
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            pass
    return {
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "sistema_operativo": platform.platform(),
        **cpu,
        "ram_gb": _ram_gb(),
        "python": platform.python_version(),
        "tkinter": str(tk.TkVersion),
        "metodo_inicio": "spawn",
        "medicion": "aplicación con GUI" if con_gui else "consola (sin GUI)",
        "intervalo_progreso_ms": gui.INTERVALO_MS,
    }


# --------------------------------------------------------------------------
# Corridas
# --------------------------------------------------------------------------
class CorredorGUI:
    """Ejecuta corridas pulsando los botones de la aplicación real."""

    def __init__(self) -> None:
        self.raiz = tk.Tk()
        self.raiz.minsize(980, 620)
        self.app = gui.AplicacionDistribucion(self.raiz, JSON)

    def correr(self, dias: int, trabajadores: int | None) -> ResumenEjecucion:
        f = self.app.formulario.variables
        for clave, valor in (("dias", dias), ("semilla", SEMILLA), ("lote", LOTE),
                             ("probabilidad", PROBABILIDAD), ("demora", DEMORA),
                             ("trabajadores", trabajadores or 1)):
            f[clave].set(str(valor))
        previas = len(self.app.historial)
        boton = self.app.boton_secuencial if trabajadores is None else self.app.boton_multiproceso

        def vigilar() -> None:
            if len(self.app.historial) > previas or self.app._ejecutor is None:
                self.raiz.quit()
            else:
                self.raiz.after(20, vigilar)

        def pulsar() -> None:
            boton.invoke()
            vigilar()

        self.raiz.after(200, pulsar)      # deja que la ventana se dibuje antes de medir
        self.raiz.mainloop()
        if len(self.app.historial) == previas:
            raise RuntimeError("La aplicación no inició la corrida (revise el mensaje de error).")
        return self.app.historial[-1]

    def cerrar(self) -> None:
        self.raiz.destroy()


class CorredorConsola:
    def __init__(self) -> None:
        caso, param = cargar_configuracion(JSON)
        self.caso = caso.con_incidentes(PROBABILIDAD, DEMORA)
        self.param = replace(param, semilla=SEMILLA, tamano_lote=LOTE)

    def correr(self, dias: int, trabajadores: int | None) -> ResumenEjecucion:
        if trabajadores is None:
            return EjecutorSecuencial(self.caso, replace(self.param, dias=dias)).ejecutar()
        param = replace(self.param, dias=dias, trabajadores=trabajadores)
        return CoordinadorMultiproceso(self.caso, param).ejecutar()

    def cerrar(self) -> None:
        pass


def fila_csv(r: ResumenEjecucion, repeticion: int, caso) -> dict:
    ind = r.indicadores(caso)
    acc = r.acumulador
    fila = {
        "tamano": r.dias_solicitados, "modo": r.modo,
        "trabajadores": "no aplica" if r.trabajadores is None else r.trabajadores,
        "lote": r.parametros.tamano_lote, "semilla": r.parametros.semilla,
        "probabilidad": r.probabilidad, "demora": r.demora, "repeticion": repeticion,
        "dias_completados": r.dias_completados, "segundos": f"{r.segundos:.6f}",
        "estado": r.estado.value,
        "entregas_puntuales_pct": f"{ind.porcentaje_entregas_puntuales:.6f}",
        "jornadas_puntuales_pct": f"{ind.porcentaje_jornadas_puntuales:.6f}",
        "retraso_promedio_min": f"{ind.retraso_promedio_entrega:.6f}",
        "costo_promedio_usd": f"{ind.costo_promedio_diario:.6f}",
        "entregas_puntuales": acc.entregas_puntuales, "entregas_tardias": acc.entregas_tardias,
        "dias_puntuales": acc.dias_puntuales, "suma_retrasos": acc.suma_retrasos,
        "suma_costos": acc.suma_costos,
    }
    for ruta in ind.por_ruta:
        fila[f"puntuales_pct_{ruta.vehiculo_id}"] = f"{ruta.porcentaje_puntuales:.6f}"
        fila[f"tardias_{ruta.vehiculo_id}"] = ruta.entregas_tardias
    return fila


def correr_experimentos(carpeta: Path, con_gui: bool) -> Path:
    caso, _ = cargar_configuracion(JSON)
    caso = caso.con_incidentes(PROBABILIDAD, DEMORA)
    entorno = registrar_entorno(con_gui)
    (carpeta / "entorno.json").write_text(json.dumps(entorno, indent=2, ensure_ascii=False),
                                          encoding="utf-8")
    print("Entorno:", json.dumps(entorno, ensure_ascii=False))

    ruta_csv = carpeta / "mediciones.csv"
    corredor = CorredorGUI() if con_gui else CorredorConsola()
    total, n = len(TAMANOS) * len(MODOS) * REPETICIONES, 0
    try:
        with ruta_csv.open("w", newline="", encoding="utf-8") as archivo:
            escritor = None
            for dias in TAMANOS:
                for modo, trabajadores in MODOS:
                    for repeticion in range(1, REPETICIONES + 1):
                        n += 1
                        r = corredor.correr(dias, trabajadores)
                        fila = fila_csv(r, repeticion, caso)
                        if escritor is None:
                            escritor = csv.DictWriter(archivo, fieldnames=list(fila))
                            escritor.writeheader()
                        escritor.writerow(fila)
                        archivo.flush()
                        print(f"[{n:2d}/{total}] N={dias:>7} {modo:<12} "
                              f"trab={fila['trabajadores']:<9} rep={repeticion} "
                              f"{r.segundos:8.3f} s  {r.estado.value}")
    finally:
        corredor.cerrar()
    vivos = mp.active_children()
    print("Procesos trabajadores vivos al terminar:", vivos or "ninguno")
    return ruta_csv


# --------------------------------------------------------------------------
# Resumen y gráficas
# --------------------------------------------------------------------------
def etiqueta(modo: str, trabajadores: str) -> str:
    return "secuencial" if modo == "secuencial" else f"multiproceso {trabajadores}"


def resumir(ruta_csv: Path, carpeta: Path) -> list[dict]:
    with ruta_csv.open(encoding="utf-8") as archivo:
        filas = list(csv.DictReader(archivo))

    grupos: dict[tuple[int, str], list[dict]] = {}
    for f in filas:
        grupos.setdefault((int(f["tamano"]), etiqueta(f["modo"], f["trabajadores"])), []).append(f)

    # Equivalencia: todas las corridas completas de un mismo N deben coincidir.
    claves = ("dias_completados", "entregas_puntuales", "entregas_tardias", "dias_puntuales",
              "suma_retrasos", "suma_costos")
    equivalencia = {}
    for dias in sorted({k[0] for k in grupos}):
        firmas = {tuple(f[c] for c in claves) for (d, _), fs in grupos.items() if d == dias
                  for f in fs if f["estado"] == "completada"}
        equivalencia[dias] = len(firmas) == 1

    resumen = []
    for (dias, nombre), fs in sorted(grupos.items(), key=lambda kv: (kv[0][0], list(COLORES).index(kv[0][1]))):
        completas = [float(f["segundos"]) for f in fs if f["estado"] == "completada"]
        promedio = statistics.mean(completas) if completas else None
        resumen.append({
            "tamano": dias, "modo": nombre,
            "trabajadores": fs[0]["trabajadores"],
            "repeticiones_completas": f"{len(completas)}/{len(fs)}",
            "tiempos_s": " / ".join(f"{t:.3f}" for t in completas),
            "promedio_s": promedio, "minimo_s": min(completas) if completas else None,
            "maximo_s": max(completas) if completas else None,
            "rendimiento_dias_s": dias / promedio if promedio else None,
            "resultados_equivalentes": "sí" if equivalencia[dias] else "NO",
        })
    for fila in resumen:
        ts = next(r["promedio_s"] for r in resumen
                  if r["tamano"] == fila["tamano"] and r["modo"] == "secuencial")
        if fila["modo"] == "secuencial" or not fila["promedio_s"] or not ts:
            fila["aceleramiento"] = fila["eficiencia"] = None
        else:
            p = int(fila["trabajadores"])
            fila["aceleramiento"] = ts / fila["promedio_s"]
            fila["eficiencia"] = fila["aceleramiento"] / p

    def fmt(valor, decimales=3):
        return "-" if valor is None else (f"{valor:.{decimales}f}" if isinstance(valor, float) else str(valor))

    with (carpeta / "resumen.csv").open("w", newline="", encoding="utf-8") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=list(resumen[0]))
        escritor.writeheader()
        for fila in resumen:
            escritor.writerow({k: fmt(v, 6) for k, v in fila.items()})

    encabezado = ("| N | Modo | Tiempos (s) | Promedio (s) | Mín (s) | Máx (s) | "
                  "Rendimiento (días/s) | S | E |\n|---|---|---|---|---|---|---|---|---|\n")
    cuerpo = "".join(
        f"| {f['tamano']:,} | {f['modo']} | {f['tiempos_s']} | {fmt(f['promedio_s'])} | "
        f"{fmt(f['minimo_s'])} | {fmt(f['maximo_s'])} | {fmt(f['rendimiento_dias_s'], 0)} | "
        f"{fmt(f['aceleramiento'])} | {fmt(f['eficiencia'])} |\n" for f in resumen)
    notas = "".join(f"\nN = {d:,}: resultados equivalentes entre modos: "
                    f"{'sí' if ok else 'NO'}." for d, ok in equivalencia.items())
    (carpeta / "resumen.md").write_text(encabezado + cuerpo + notas + "\n", encoding="utf-8")
    print("\n" + encabezado + cuerpo + notas)
    return resumen


def _estilo_ejes(ax) -> None:
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    for lado in ("left", "bottom"):
        ax.spines[lado].set_color(REJILLA)
    ax.tick_params(colors=TINTA_SECUNDARIA, labelsize=9)
    ax.yaxis.grid(True, color=REJILLA, linewidth=0.8)
    ax.set_axisbelow(True)


def graficar(resumen: list[dict], carpeta: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    tamanos = sorted({f["tamano"] for f in resumen})
    modos = list(COLORES)

    # 1) Tiempo promedio por modo (un panel por N: escalas muy distintas).
    fig, ejes = plt.subplots(1, len(tamanos), figsize=(5 * len(tamanos), 4.2))
    for ax, dias in zip(ejes, tamanos):
        filas = [next(f for f in resumen if f["tamano"] == dias and f["modo"] == m) for m in modos]
        promedios = [f["promedio_s"] or 0 for f in filas]
        errores = [[p - (f["minimo_s"] or p) for p, f in zip(promedios, filas)],
                   [(f["maximo_s"] or p) - p for p, f in zip(promedios, filas)]]
        x = range(len(modos))
        ax.bar(x, promedios, width=0.6, color=[COLORES[m] for m in modos],
               edgecolor="white", linewidth=2)
        ax.errorbar(x, promedios, yerr=errores, fmt="none", ecolor=TINTA_SECUNDARIA,
                    elinewidth=1.2, capsize=4)
        for xi, p, f in zip(x, promedios, filas):
            ax.annotate(f"{p:.2f} s", (xi, f["maximo_s"] or p), xytext=(0, 6), textcoords="offset points",
                        ha="center", fontsize=9, color=TINTA)
        ax.set_xticks(list(x), ["Secuencial", "Multiproceso\n1 trabajador", "Multiproceso\n2 trabajadores"])
        ax.set_title(f"N = {dias:,} días".replace(",", " "), color=TINTA, fontsize=11)
        ax.set_ylabel("Tiempo promedio (s)", color=TINTA_SECUNDARIA, fontsize=9)
        ax.set_ylim(0, max(f["maximo_s"] or 0 for f in filas) * 1.2)
        _estilo_ejes(ax)
    fig.suptitle("Tiempo de ejecución (promedio de 3 repeticiones; barras = mín. y máx.)",
                 color=TINTA, fontsize=12)
    fig.tight_layout()
    fig.savefig(carpeta / "tiempos.png", dpi=150)
    plt.close(fig)

    # 2) Aceleramiento y eficiencia (dos gráficas: medidas distintas, sin doble eje).
    paralelos = [m for m in modos if m != "secuencial"]
    fig, ejes = plt.subplots(1, 2, figsize=(10, 4.2))
    for ax, clave, titulo in ((ejes[0], "aceleramiento", "Aceleramiento S = Ts / Tp"),
                              (ejes[1], "eficiencia", "Eficiencia E = S / p")):
        ancho = 0.35
        for i, modo in enumerate(paralelos):
            valores = [next(f for f in resumen if f["tamano"] == d and f["modo"] == modo)[clave] or 0
                       for d in tamanos]
            posiciones = [j + (i - 0.5) * ancho for j in range(len(tamanos))]
            barras = ax.bar(posiciones, valores, width=ancho, color=COLORES[modo],
                            edgecolor="white", linewidth=2,
                            label=modo.replace("multiproceso 1", "Multiproceso, 1 trabajador")
                                      .replace("multiproceso 2", "Multiproceso, 2 trabajadores"))
            for barra, v in zip(barras, valores):
                ax.annotate(f"{v:.2f}", (barra.get_x() + barra.get_width() / 2, v),
                            xytext=(0, 4), textcoords="offset points", ha="center",
                            fontsize=9, color=TINTA)
        ax.axhline(1, color=TINTA_SECUNDARIA, linewidth=1, linestyle="--")
        ax.set_xticks(range(len(tamanos)), [f"N = {d:,}".replace(",", " ") for d in tamanos])
        ax.set_title(titulo, color=TINTA, fontsize=11)
        ax.set_ylim(0, max(1.2, max((f[clave] or 0) for f in resumen) * 1.25))
        _estilo_ejes(ax)
    ejes[0].legend(frameon=False, fontsize=9, labelcolor=TINTA_SECUNDARIA, loc="upper left")
    fig.tight_layout()
    fig.savefig(carpeta / "aceleramiento_eficiencia.png", dpi=150)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--consola", action="store_true", help="medir sin GUI")
    parser.add_argument("--solo-graficas", action="store_true",
                        help="no ejecutar; rehacer resumen y gráficas desde el CSV")
    parser.add_argument("--salida", default=str(RAIZ / "resultados"))
    args = parser.parse_args()

    carpeta = Path(args.salida)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta_csv = carpeta / "mediciones.csv"
    inicio = time.perf_counter()
    if not args.solo_graficas:
        ruta_csv = correr_experimentos(carpeta, con_gui=not args.consola)
    resumen = resumir(ruta_csv, carpeta)
    graficar(resumen, carpeta)
    print(f"\nArchivos en {carpeta} (duración total {time.perf_counter() - inicio:.1f} s)")


if __name__ == "__main__":
    main()
