"""Genera el informe técnico en PDF (docs/informe/informe.pdf).

Lee los datos de ``resultados/`` (mediciones, resumen y entorno), dibuja el
diagrama de clases y el flujo de mensajes con matplotlib y arma el documento
con reportlab. Antes de entregar, complete INTEGRANTES y ASIGNATURA y vuelva a
generar el PDF después del último commit, para que aparezca su identificador::

    python docs/informe/generar_informe.py
"""
from __future__ import annotations

import csv
import json
import subprocess
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

# --------------------------------------------------------------------------
# Datos a completar
# --------------------------------------------------------------------------
INTEGRANTES = [
    ("Johnny ____________", "Integrante A: commits 1, 3 y 5"),
    ("____________________", "Integrante B: commits 2, 4 y 6"),
]
ASIGNATURA = "Computación Paralela"
TITULO = "Simulación de distribución urbana: ejecución secuencial y multiproceso"
REPOSITORIO = "https://github.com/johnny567w/Practica4"

RAIZ = Path(__file__).resolve().parents[2]
RESULTADOS = RAIZ / "resultados"
CAPTURAS = RAIZ / "docs" / "capturas"
SALIDA = Path(__file__).resolve().parent

AZUL, NARANJA, AQUA = "#257de0", "#f47230", "#00b894"
TINTA, TINTA2, BORDE = "#191919", "#666666", "#c8c8c8"


# --------------------------------------------------------------------------
# Utilidades de datos
# --------------------------------------------------------------------------
def leer_csv(ruta: Path) -> list[dict]:
    with ruta.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def commit_actual() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=RAIZ, capture_output=True,
                              text=True, timeout=10).stdout.strip() or "(sin git)"
    except OSError:
        return "(sin git)"


def num(valor: float, decimales: int = 2) -> str:
    """Formato con coma decimal y espacio de miles."""
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", " ").replace(".", ",")


# --------------------------------------------------------------------------
# Diagramas
# --------------------------------------------------------------------------
def _caja(ax, x, y, ancho, titulo, lineas, color, estereotipo=None):
    """Dibuja una clase UML (esquina superior izquierda en x, y). Devuelve su alto."""
    alto_linea = 2.1
    alto_titulo = 3.2 + (1.8 if estereotipo else 0)
    alto = alto_titulo + alto_linea * len(lineas) + 1.0
    ax.add_patch(FancyBboxPatch((x, y - alto), ancho, alto, boxstyle="round,pad=0,rounding_size=0.8",
                                linewidth=1.2, edgecolor=color, facecolor="white", zorder=2))
    ax.add_patch(FancyBboxPatch((x, y - alto_titulo), ancho, alto_titulo,
                                boxstyle="round,pad=0,rounding_size=0.8", linewidth=0,
                                facecolor=color, alpha=0.14, zorder=2))
    ty = y - 1.0
    if estereotipo:
        ax.text(x + ancho / 2, ty, f"«{estereotipo}»", ha="center", va="top", fontsize=6.5,
                color=TINTA2, zorder=3)
        ty -= 1.8
    ax.text(x + ancho / 2, ty, titulo, ha="center", va="top", fontsize=8.3, fontweight="bold",
            color=TINTA, zorder=3)
    ax.plot([x, x + ancho], [y - alto_titulo] * 2, color=color, linewidth=0.8, zorder=3)
    for i, linea in enumerate(lineas):
        ax.text(x + 0.8, y - alto_titulo - 0.6 - i * alto_linea, linea, ha="left", va="top",
                fontsize=6.6, color=TINTA, family="monospace", zorder=3)
    return {"x": x, "y": y, "w": ancho, "h": alto,
            "izq": (x, y - alto / 2), "der": (x + ancho, y - alto / 2),
            "arr": (x + ancho / 2, y), "aba": (x + ancho / 2, y - alto)}


def _flecha(ax, p, q, texto=None, estilo="-|>", discontinua=False, rombo=False):
    ax.annotate("", xy=q, xytext=p, zorder=1,
                arrowprops=dict(arrowstyle="-" if rombo else estilo, color=TINTA2, lw=0.9,
                                linestyle="--" if discontinua else "-",
                                shrinkA=0, shrinkB=0))
    if rombo:
        ax.plot(*p, marker="D", markersize=5, color=TINTA2, zorder=4)
    if texto:
        ax.text((p[0] + q[0]) / 2, (p[1] + q[1]) / 2 + 0.6, texto, fontsize=6.2, color=TINTA2,
                ha="center", va="bottom", zorder=4,
                bbox=dict(facecolor="white", edgecolor="none", pad=0.6))


def _recorrido(ax, puntos, texto=None, discontinua=False, pos_texto=None):
    """Conector ortogonal: segmentos rectos y punta de flecha en el último."""
    xs, ys = zip(*puntos)
    ax.plot(xs[:-1], ys[:-1], color=TINTA2, lw=0.9, linestyle="--" if discontinua else "-", zorder=1)
    _flecha(ax, puntos[-2], puntos[-1], discontinua=discontinua)
    if texto:
        x, y = pos_texto
        ax.text(x, y, texto, fontsize=6.2, color=TINTA2, ha="center", va="center", zorder=4,
                bbox=dict(facecolor="white", edgecolor="none", pad=0.6))


def diagrama_clases(ruta: Path) -> None:
    fig, ax = plt.subplots(figsize=(16, 11.2))
    ax.set_xlim(0, 160)
    ax.set_ylim(0, 112)
    ax.axis("off")

    capas = [(1, "Configuración", AZUL), (41, "Simulación y resultados", AQUA),
             (81, "Coordinación", NARANJA), (121, "Presentación", "#6a4ce2")]
    for x, nombre, color in capas:
        ax.text(x + 18.5, 110.5, nombre, ha="center", va="top", fontsize=10, color=color,
                fontweight="bold")

    conf = _caja(ax, 1, 105, 37, "ConfiguracionCaso", [
        "+hora_salida, hora_limite: int", "+descarga_min, descarga_max", "+probabilidad_incidente",
        "+demora_incidente", "+costo_vehiculo, penalizacion", "+meta_jornadas_puntuales",
        "+rutas: tuple[Ruta]", "+entregas_por_dia()", "+con_incidentes(p, demora)"], AZUL, "frozen")
    ruta_c = _caja(ax, 1, 74, 37, "Ruta", ["+vehiculo_id: str", "+paradas: tuple[Tramo]"], AZUL, "frozen")
    tramo = _caja(ax, 1, 59, 37, "Tramo", ["+cliente_id, origen_id", "+viaje_min, viaje_max"],
                  AZUL, "frozen")
    param = _caja(ax, 1, 40, 37, "ParametrosEjecucion", [
        "+dias, semilla", "+trabajadores, tamano_lote", "valida en __post_init__"], AZUL, "frozen")
    ax.text(19.5, 18, "cargar_configuracion(ruta)\nconstruir_configuracion(datos)\nErrorConfiguracion",
            ha="center", va="top", fontsize=6.8, family="monospace", color=TINTA2)

    sim = _caja(ax, 41, 105, 37, "SimuladorJornada", [
        "+caso, semilla_base", "-_recorrer(id_dia)", "  Random(semilla+id_dia)",
        "  viaje→incidente→descarga", "+detalle(id_dia)", "+simular_en(id_dia, acc)",
        "+simular_rango(inicio, fin)"], AQUA)
    acc = _caja(ax, 41, 72, 37, "AcumuladorResultados", [
        "+dias_completados, dias_puntuales", "+entregas_puntuales, tardias", "+suma_retrasos, suma_costos",
        "+puntuales/tardias_por_ruta", "+fusionar(otro)", "+como_tupla()"], AQUA, "serializable")
    ind = _caja(ax, 41, 39, 37, "Indicadores", [
        "+% entregas / jornadas puntuales", "+retraso y costo promedio", "+por_ruta, cumple_meta",
        "+calcular(acc, caso)  «static»", "+como_texto()"], AQUA, "frozen")

    sec = _caja(ax, 81, 105, 37, "EjecutorSecuencial", [
        "+iniciar()", "+avanzar(max_dias) → bool", "+cancelar()", "+resumen()"], NARANJA)
    coord = _caja(ax, 81, 82, 37, "CoordinadorMultiproceso", [
        "-_tareas, _resultados: Queue", "-_evento_cancelar: Event", "-_procesos: dict[Process]",
        "+iniciar()  +sondear()", "+cancelar()  +cerrar()", "+resumen()"], NARANJA)
    trab = _caja(ax, 81, 52, 28, "trabajador()", [
        "(id, caso, semilla, tareas,", " resultados, cancelar)", "simula lotes completos"],
        NARANJA, "función de proceso")
    res = _caja(ax, 81, 30, 37, "ResumenEjecucion", [
        "+modo, trabajadores, estado", "+acumulador: AcumuladorResultados", "+segundos",
        "+pids, codigos_salida, errores", "+indicadores(caso)"], NARANJA)
    ax.text(99.5, 8.5, "Lote(id_lote, inicio, fin)   EstadoEjecucion", ha="center", fontsize=6.8,
            family="monospace", color=TINTA2)

    app = _caja(ax, 121, 105, 37, "AplicacionDistribucion", [
        "-_ejecutor, +historial", "-_paso_secuencial()  after()", "-_sondear_multiproceso()",
        "-_cancelar()  -_al_cerrar()"], "#6a4ce2")
    paneles = _caja(ax, 121, 76, 37, "Paneles (ttk.LabelFrame)", [
        "FormularioParametros", "  valida y crea ParametrosEjecucion", "PanelProgreso",
        "PanelResultados", "TablaEjecuciones", "PanelComparacion"], "#6a4ce2")

    _flecha(ax, (conf["x"] + 8, conf["y"] - conf["h"]), (ruta_c["x"] + 8, ruta_c["y"]), "1..*", rombo=True)
    _flecha(ax, (ruta_c["x"] + 8, ruta_c["y"] - ruta_c["h"]), (tramo["x"] + 8, tramo["y"]), "1..*", rombo=True)
    _flecha(ax, sim["izq"], conf["der"], "usa")
    _flecha(ax, sim["aba"], acc["arr"], "actualiza", discontinua=True)
    _flecha(ax, ind["arr"], acc["aba"], "calcula desde", discontinua=True)
    _flecha(ax, sec["izq"], sim["der"], "usa")
    _flecha(ax, (trab["x"] + 14, coord["y"] - coord["h"]), trab["arr"], "Process(spawn)",
            discontinua=True)
    # trabajador → SimuladorJornada por el pasillo entre columnas
    y_trab = trab["izq"][1]
    y_sim = sim["y"] - sim["h"] + 3
    _recorrido(ax, [trab["izq"], (79.6, y_trab), (79.6, y_sim), (sim["x"] + sim["w"], y_sim)],
               "usa", pos_texto=(79.6, (y_trab + y_sim) / 2))
    x_prod = 113.5
    _recorrido(ax, [(x_prod, coord["y"] - coord["h"]), (x_prod, res["y"])], "produce",
               discontinua=True, pos_texto=(x_prod, (coord["y"] - coord["h"] + res["y"]) / 2))
    _flecha(ax, app["izq"], sec["der"], "crea")
    _flecha(ax, (app["x"], app["y"] - app["h"] + 1.5), coord["der"], "crea")
    _flecha(ax, (app["x"] + 18.5, app["y"] - app["h"]), paneles["arr"], "compone", rombo=True)
    fig.tight_layout(pad=0.3)
    fig.savefig(ruta, dpi=200)
    plt.close(fig)


def diagrama_flujo(ruta: Path) -> None:
    participantes = ["GUI\n(after 50 ms)", "Coordinador", "Cola de\ntareas", "Trabajador i\n(spawn)",
                     "Cola de\nresultados"]
    xs = [8, 30, 52, 74, 96]
    fig, ax = plt.subplots(figsize=(13, 9))
    ax.set_xlim(0, 104)
    ax.set_ylim(0, 100)
    ax.axis("off")
    for x, nombre in zip(xs, participantes):
        ax.add_patch(FancyBboxPatch((x - 8, 92), 16, 7, boxstyle="round,pad=0,rounding_size=0.8",
                                    facecolor="#eef4fc", edgecolor=AZUL, linewidth=1))
        ax.text(x, 95.5, nombre, ha="center", va="center", fontsize=8.5, color=TINTA)
        ax.plot([x, x], [3, 92], color=BORDE, linewidth=1, linestyle="--", zorder=0)

    pasos = [
        (0, 1, "iniciar()  · perf_counter() inicia"),
        (1, 3, "Process(target=trabajador).start()"),
        (3, 4, '("inicio", i, pid)'),
        (1, 2, "Lote(id, inicio, fin) hasta llenar la ventana"),
        (3, 2, "get(timeout=0,2)"),
        (2, 3, "Lote"),
        (3, 3, "simula cada día: Random(semilla + id_dia); Event cada 10 jornadas"),
        (3, 4, '("resultado", i, id_lote, inicio, fin, acumulador, completo)'),
        (0, 1, "sondear()"),
        (1, 4, "get_nowait() de varios mensajes"),
        (1, 1, "valida el lote (duplicados), fusiona el acumulador, cuenta días"),
        (1, 2, "más lotes … y al final None × trabajadores (centinelas)"),
        (3, 4, '("salida", i, pid)  → código de salida 0'),
        (1, 1, "todas las salidas: drenaje final, join(), close(), perf_counter() termina"),
        (1, 0, "estado COMPLETADA y resumen()"),
    ]
    y = 87
    for origen, destino, texto in pasos:
        if origen == destino:
            ax.add_patch(FancyBboxPatch((xs[origen] - 1, y - 2.2), 1.6 if origen == 3 else 1.6, 4,
                                        boxstyle="square,pad=0", facecolor=NARANJA, alpha=0.5,
                                        edgecolor="none"))
            ax.text(xs[origen] + 1.6, y, texto, fontsize=7.4, va="center", ha="left" if origen < 3 else "right",
                    color=TINTA, style="italic",
                    position=(xs[origen] + 1.6, y) if origen < 3 else (xs[origen] - 1.6, y))
        else:
            ax.annotate("", xy=(xs[destino], y), xytext=(xs[origen], y),
                        arrowprops=dict(arrowstyle="-|>", color=TINTA2, lw=1,
                                        linestyle="--" if destino < origen and destino != 2 else "-"))
            ax.text((xs[origen] + xs[destino]) / 2, y + 0.7, texto, fontsize=7.4, ha="center",
                    va="bottom", color=TINTA)
        y -= 5.6
    fig.tight_layout(pad=0.3)
    fig.savefig(ruta, dpi=200)
    plt.close(fig)


# --------------------------------------------------------------------------
# Estilos del documento
# --------------------------------------------------------------------------
def registrar_fuentes() -> str:
    fuentes = Path("C:/Windows/Fonts")
    try:
        pdfmetrics.registerFont(TTFont("Arial", str(fuentes / "arial.ttf")))
        pdfmetrics.registerFont(TTFont("Arial-Bold", str(fuentes / "arialbd.ttf")))
        pdfmetrics.registerFont(TTFont("Arial-Italic", str(fuentes / "ariali.ttf")))
        pdfmetrics.registerFont(TTFont("Arial-BoldItalic", str(fuentes / "arialbi.ttf")))
        pdfmetrics.registerFont(TTFont("Consolas", str(fuentes / "consola.ttf")))
        from reportlab.pdfbase.pdfmetrics import registerFontFamily
        registerFontFamily("Arial", normal="Arial", bold="Arial-Bold", italic="Arial-Italic",
                           boldItalic="Arial-BoldItalic")
        return "Arial"
    except Exception:  # fuera de Windows: fuentes base (sin algunos símbolos)
        return "Helvetica"


FUENTE = registrar_fuentes()
MONO = "Consolas" if FUENTE == "Arial" else "Courier"
NEGRITA = "Arial-Bold" if FUENTE == "Arial" else "Helvetica-Bold"

E = {
    "titulo": ParagraphStyle("titulo", fontName=NEGRITA, fontSize=20, leading=25, alignment=TA_CENTER,
                             textColor=colors.HexColor(TINTA), spaceAfter=10),
    "subtitulo": ParagraphStyle("subtitulo", fontName=FUENTE, fontSize=12, leading=16,
                                alignment=TA_CENTER, textColor=colors.HexColor(TINTA2)),
    "h1": ParagraphStyle("h1", fontName=NEGRITA, fontSize=14, leading=18, spaceBefore=14,
                         spaceAfter=6, textColor=colors.HexColor(AZUL)),
    "h2": ParagraphStyle("h2", fontName=NEGRITA, fontSize=11, leading=14, spaceBefore=9,
                         spaceAfter=4, textColor=colors.HexColor(TINTA)),
    "p": ParagraphStyle("p", fontName=FUENTE, fontSize=9.6, leading=13.4, alignment=TA_JUSTIFY,
                        spaceAfter=5, textColor=colors.HexColor(TINTA)),
    "viñeta": ParagraphStyle("viñeta", fontName=FUENTE, fontSize=9.6, leading=13.2, leftIndent=12,
                             bulletIndent=2, spaceAfter=2.5, textColor=colors.HexColor(TINTA)),
    "celda": ParagraphStyle("celda", fontName=FUENTE, fontSize=8.2, leading=10.4,
                            textColor=colors.HexColor(TINTA)),
    "celda_n": ParagraphStyle("celda_n", fontName=NEGRITA, fontSize=8.2, leading=10.4,
                              textColor=colors.white),
    "pie": ParagraphStyle("pie", fontName=FUENTE, fontSize=8, leading=10, alignment=TA_CENTER,
                          textColor=colors.HexColor(TINTA2), spaceAfter=8),
    "codigo": ParagraphStyle("codigo", fontName=MONO, fontSize=8.2, leading=10.5, leftIndent=10,
                             backColor=colors.HexColor("#f4f4f4"), borderPadding=5, spaceAfter=8,
                             spaceBefore=3),
}


def P(texto, estilo="p"):
    return Paragraph(texto, E[estilo])


def viñetas(items):
    return [Paragraph(t, E["viñeta"], bulletText="•") for t in items]


def tabla(encabezado, filas, anchos, alineacion_derecha=()):
    datos = [[Paragraph(str(c), E["celda_n"]) for c in encabezado]]
    datos += [[Paragraph(str(c), E["celda"]) for c in fila] for fila in filas]
    t = Table(datos, colWidths=[a * cm for a in anchos], repeatRows=1)
    estilo = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(AZUL)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(BORDE)),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    for i in range(1, len(datos)):
        if i % 2 == 0:
            estilo.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f6f8fb")))
    t.setStyle(TableStyle(estilo))
    return t


def figura(ruta: Path, ancho_cm: float, pie: str):
    from reportlab.lib.utils import ImageReader
    w, h = ImageReader(str(ruta)).getSize()
    img = Image(str(ruta), width=ancho_cm * cm, height=ancho_cm * cm * h / w)
    return KeepTogether([img, Spacer(1, 3), P(pie, "pie")])


def pie_de_pagina(canvas, doc):
    canvas.saveState()
    canvas.setFont(FUENTE, 8)
    canvas.setFillColor(colors.HexColor(TINTA2))
    canvas.drawString(2 * cm, 1.2 * cm, "Simulación de distribución urbana – informe técnico")
    canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Página {doc.page}")
    canvas.restoreState()


# --------------------------------------------------------------------------
# Contenido
# --------------------------------------------------------------------------
def construir() -> Path:
    clases_png = SALIDA / "diagrama_clases.png"
    flujo_png = SALIDA / "flujo_mensajes.png"
    diagrama_clases(clases_png)
    diagrama_flujo(flujo_png)

    entorno = json.loads((RESULTADOS / "entorno.json").read_text(encoding="utf-8"))
    mediciones = leer_csv(RESULTADOS / "mediciones.csv")
    resumen = leer_csv(RESULTADOS / "resumen.csv")
    commit = commit_actual()

    def ind(tamano):
        return next(f for f in mediciones if f["tamano"] == str(tamano) and f["modo"] == "secuencial")

    i10, i100 = ind(10000), ind(100000)
    r100_2 = next(f for f in resumen if f["tamano"] == "100000" and f["modo"] == "multiproceso 2")

    h = []
    # Portada --------------------------------------------------------------
    h += [Spacer(1, 3.2 * cm), P(TITULO, "titulo"),
          P("Informe técnico – simulación Monte Carlo de un plan de distribución", "subtitulo"),
          Spacer(1, 0.4 * cm), P(ASIGNATURA, "subtitulo"), Spacer(1, 1.6 * cm)]
    h.append(tabla(["Integrante", "Rol en el repositorio"], INTEGRANTES, [7.5, 7.5]))
    h += [Spacer(1, 1.0 * cm),
          tabla(["Dato", "Valor"], [
              ["Repositorio", REPOSITORIO],
              ["Commit evaluado", f"<font name='{MONO}'>{commit}</font>"],
              ["Fecha de las mediciones", entorno["fecha"].replace("T", " ")],
          ], [4.5, 10.5]),
          PageBreak()]

    # 1. Problema y modelo -------------------------------------------------
    h.append(P("1. Problema y modelo", "h1"))
    h.append(P("Una distribuidora ficticia de alimentos en Cuenca entrega pedidos a 12 restaurantes "
               "con dos vehículos (V1 y V2), seis clientes cada uno, en un orden fijo. Ambos salen "
               "del depósito a las 08:00 y todas las descargas deben terminar hasta las 12:00 "
               "(límite inclusivo). Se busca estimar el porcentaje de entregas puntuales, la "
               "frecuencia de jornadas completamente puntuales y el costo promedio diario, y "
               "determinar si el plan alcanza la meta del 95 % de jornadas con las 12 entregas "
               "puntuales."))
    h.append(P("Cada jornada simulada es un escenario independiente con identificador "
               "<i>id_dia</i> entre 0 y N − 1. Para él se crea un generador local "
               f"<font name='{MONO}'>random.Random(semilla_base + id_dia)</font> y se recorren "
               "V1 y luego V2; cada vehículo reinicia su reloj a las 08:00. En cada parada se "
               "sortea, siempre en este orden y siempre los tres valores:"))
    h += viñetas([
        f"viaje: <font name='{MONO}'>randint(mín, máx)</font> del tramo, en minutos enteros;",
        f"incidente: <font name='{MONO}'>random() &lt; probabilidad</font> (0,10); si ocurre, suma 20 min;",
        f"descarga: <font name='{MONO}'>randint(10, 20)</font> minutos.",
    ])
    h.append(P("El reloj acumula viaje + demora + descarga y representa la hora de entrega "
               "completada. La entrega es puntual si el reloj es ≤ 12:00; el retraso es "
               "max(0, hora_fin − 12:00) y la ruta continúa aunque se supere el límite. El costo "
               "diario es 60 USD × 2 vehículos + 15 USD × entregas tardías. Las rutas, los "
               "horarios, los costos y los rangos se leen de <i>caso_distribucion.json</i>; la "
               "interfaz solo modifica días, semilla, trabajadores, lote, probabilidad y demora."))
    h.append(P("Supuestos: todos los pedidos caben en el vehículo, no hay reposición, descansos, "
               "ventanas por cliente ni retorno al depósito, y hay como máximo un incidente por "
               "tramo. Los tiempos son didácticos y no son mediciones reales de tránsito."))

    # 2. Diseño ------------------------------------------------------------
    from PIL import Image as ImagenPIL
    clases_girado = SALIDA / "diagrama_clases_vertical.png"
    with ImagenPIL.open(clases_png) as imagen:
        imagen.rotate(90, expand=True).save(clases_girado)
    h.append(P("2. Diseño orientado a objetos", "h1"))
    h.append(P("La Figura 1 (al final de esta sección) muestra el diagrama de clases. La solución "
               "se organiza en cinco capas con responsabilidades separadas:"))
    h.append(tabla(["Capa", "Clases", "Responsabilidad"], [
        ["Configuración", "ConfiguracionCaso, Ruta, Tramo, ParametrosEjecucion",
         "Leer y validar el JSON (archivo ausente, JSON mal formado, campos, tipos, rangos, "
         "encadenamiento de tramos). Datos inmutables y serializables."],
        ["Simulación", "SimuladorJornada, AcumuladorResultados",
         "Lógica única de una jornada, sin dependencia de la GUI ni de multiprocessing. "
         "Acumula sumas enteras."],
        ["Resultados", "Indicadores, IndicadorRuta",
         "Indicadores de la sección 5 calculados en el principal; «sin datos» si no hay días."],
        ["Coordinación", "EjecutorSecuencial, CoordinadorMultiproceso, trabajador(), Lote, "
         "ResumenEjecucion", "Repartir el trabajo, consolidar, medir el tiempo, cancelar y cerrar."],
        ["Presentación", "AplicacionDistribucion y paneles",
         "Entradas, controles, progreso y resultados. Solo el proceso principal actualiza widgets."],
    ], [2.6, 5.4, 9.0]))
    h.append(P("Decisiones principales", "h2"))
    h += viñetas([
        "<b>Una sola lógica de jornada.</b> <i>SimuladorJornada._recorrer()</i> es el único lugar "
        "donde se sortea y se avanza el reloj; la usan el secuencial, los trabajadores y las pruebas.",
        "<b>Acumuladores enteros por lote.</b> Los trabajadores devuelven sumas, no promedios ni "
        "objetos por entrega. La consolidación es independiente del orden y la igualdad entre "
        "modos es exacta.",
        "<b>Interfaz común de ejecutores</b> (iniciar, avanzar o sondear, cancelar, resumen), "
        "para que la GUI maneje ambos modos con <i>after()</i>.",
        "<b>trabajador() es una función de módulo:</b> con <i>spawn</i> el hijo la importa y no hay "
        "que serializar el coordinador, que contiene colas y procesos.",
        "<b>Clases inmutables</b> (dataclass frozen): la configuración viaja a los procesos y nadie "
        "la modifica.",
    ])
    h.append(KeepTogether([P("Alternativa considerada", "h2"), P("Se consideró un modelo con objetos <i>Vehiculo</i> y <i>Parada</i> mutables, con su "
               "propio reloj, y un método que devolviera un objeto <i>Jornada</i> con sus 12 "
               "entregas. Se descartó porque crearía unos 1,3 millones de objetos con N = 100 000, "
               "aumentaría la serialización si se enviaran por cola, y obligaría a reiniciar estado "
               "entre días. Con un reloj local y un acumulador por lote, cada día empieza a las "
               "08:00 por construcción y solo viajan enteros. También se descartó una clase base "
               "abstracta para los ejecutores, porque ambos avanzan de forma distinta y compartirían "
               "poco código.")]))
    h.append(PageBreak())
    h.append(figura(clases_girado, 16.2, "Figura 1. Diagrama de clases, agrupado por capa de "
                    "responsabilidad (página girada)."))

    # 3. Procesos y mensajes ------------------------------------------------
    h.append(PageBreak())
    h.append(P("3. Flujo de procesos y mensajes", "h1"))
    h.append(figura(flujo_png, 16.5, "Figura 2. Secuencia de mensajes en una ejecución multiproceso."))
    h.append(tabla(["Elemento", "Uso en la solución"], [
        ["multiprocessing.Process", "Un proceso por trabajador, creado con el contexto spawn. Se "
         "registra el PID de cada uno (mensaje «inicio») y se muestra en la GUI."],
        ["Cola de tareas", "Lotes identificados (id_lote, inicio, fin) y un centinela None por trabajador."],
        ["Cola de resultados", "Mensajes inicio, resultado (acumulador por lote, con id del "
         "trabajador y si el lote está completo), error (traza) y salida."],
        ["multiprocessing.Event", "Cancelación cooperativa; se consulta entre jornadas, cada 10."],
        ["Centinelas y join()", "Fin normal: cada trabajador confirma su salida; el principal drena "
         "la cola, hace join() con límite y verifica los códigos de salida."],
    ], [4.0, 13.0]))
    h.append(Spacer(1, 4))
    h += viñetas([
        "Contexto <i>spawn</i> explícito; procesos, colas y evento salen del mismo contexto; la "
        "entrada está protegida con <i>if __name__ == \"__main__\"</i>.",
        "El principal envía la configuración y los identificadores; cada trabajador genera sus "
        "datos localmente. La consolidación global ocurre en el principal.",
        "El fin no se deduce de <i>empty()</i> ni de <i>qsize()</i>: se cuentan lotes y días, se "
        "rechazan duplicados y se exige la confirmación de salida de cada trabajador.",
        "<b>Ventana de despacho:</b> hasta 10 000 días despachados y sin resultado por trabajador. "
        "Con solo 2 lotes por trabajador, el despacho cada 50 ms dejaba ociosos a los trabajadores "
        "(29 s con 1 trabajador y N = 100 000 contra 3,5 s con la ventana actual).",
        "<b>Consulta del evento:</b> <i>Event.is_set()</i> costó unos 10,7 µs frente a 27 µs por "
        "jornada; consultarlo en cada jornada agregaba un 40 % al tiempo. Cada 10 jornadas agrega "
        "cerca del 4 %, y la cancelación sigue respondiendo en menos de 1 ms.",
        "<b>Cancelar:</b> se deja de despachar, se activa el evento y se envían los centinelas. Cada "
        "trabajador devuelve el avance de las jornadas completas del lote en curso. Los "
        "trabajadores esperan tareas con get(timeout=0,2), así que nunca quedan bloqueados.",
        "<b>Errores:</b> una excepción se informa con su traza y el proceso sale con código 1. Una "
        "muerte sin mensaje se detecta con is_alive() y exitcode. En ambos casos el estado es "
        "FALLIDA, nunca «completada».",
        "<b>Cierre de la ventana:</b> se cancela y se sigue sondeando con after() hasta que todos "
        "salen. <i>terminate()</i> es solo el último recurso tras 10 s y se registra como error.",
    ])

    # 4. Entorno -------------------------------------------------------------
    h.append(P("4. Entorno y criterio de medición", "h1"))
    h.append(tabla(["Elemento", "Valor"], [
        ["Sistema operativo", entorno["sistema_operativo"]],
        ["CPU", entorno["cpu"]],
        ["Núcleos físicos / lógicos", f"{entorno['nucleos_fisicos']} / {entorno['nucleos_logicos']}"],
        ["RAM", f"{num(entorno['ram_gb'], 1)} GB"],
        ["Python / Tkinter", f"{entorno['python']} / {entorno['tkinter']}"],
        ["Bibliotecas adicionales", "matplotlib 3.11.2 (solo gráficas); reportlab (solo este informe)"],
        ["Método de inicio", entorno["metodo_inicio"]],
        ["Medición", f"{entorno['medicion']}; progreso cada {entorno['intervalo_progreso_ms']} ms en ambos modos"],
    ], [5.0, 12.0]))
    h.append(Spacer(1, 4))
    h.append(P("El tiempo se mide con <i>time.perf_counter()</i>, desde antes de preparar los lotes "
               "y crear los trabajadores hasta después de consolidar los resultados y cerrar "
               "procesos y colas. En el secuencial incluye la preparación, el cálculo y la "
               "consolidación equivalentes. Se excluyen la carga del JSON, la exportación, las "
               "gráficas y la presentación. Las 18 ejecuciones se lanzaron una a la vez desde la "
               "aplicación con GUI (script <i>experimentos.py</i>), en el mismo equipo."))

    # 5. Validaciones -------------------------------------------------------
    h.append(P("5. Validaciones", "h1"))
    h.append(P("Las validaciones de la sección 7 están automatizadas con <i>unittest</i> (40 "
               "pruebas, todas correctas):"))
    h.append(P("python -m unittest discover -s tests -t . -v", "codigo"))
    h.append(P("5.1 Ruta pequeña comprobada a mano", "h2"))
    h.append(P("Los valores aleatorios se controlaron inyectando un generador con una secuencia "
               "predeterminada [210; 0,50; 20; 0; 0,90; 10; 5; 0,05; 10], que además registra el "
               "orden de las llamadas (randint, random, randint por parada). Caso: una ruta con "
               "tres paradas, probabilidad 0,10, demora 20 min."))
    h.append(tabla(["Parada", "Inicio", "Viaje", "random()", "Incidente", "Descarga", "Fin", "Retraso"], [
        ["A", "08:00", "210", "0,50", "no", "20", "11:50", "0"],
        ["B", "11:50", "0", "0,90", "no", "10", "12:00 (puntual)", "0"],
        ["C", "12:00", "5", "0,05", "sí (+20)", "10", "12:35", "35"],
    ], [1.5, 1.6, 1.4, 1.8, 2.1, 1.8, 3.4, 1.6]))
    h.append(Spacer(1, 3))
    h.append(P("Costo del día: 60 × 1 + 15 × 1 = 75 USD. Se verificaron el reloj, el límite "
               "inclusivo de las 12:00, el retraso de 35 min y la penalización. Con rangos "
               "degenerados (mínimo = máximo) y probabilidad 1, la prueba con random.Random real "
               "da 10:10, 11:10 y 12:20."))
    h.append(P("5.2 Equivalencia entre modos", "h2"))
    h.append(P("Con la misma semilla y configuración, el acumulador entero completo coincide "
               "exactamente en el secuencial, el multiproceso con 1 trabajador y con 2; los "
               "promedios se comparan con una tolerancia explícita de 1e-9. En las 18 ejecuciones:"))
    filas_eq = []
    for f in (r for r in mediciones if r["repeticion"] == "1"):
        filas_eq.append([num(int(f["tamano"]), 0), f["modo"] + ("" if f["modo"] == "secuencial" else f" ({f['trabajadores']})"),
                         num(int(f["entregas_puntuales"]), 0), num(int(f["entregas_tardias"]), 0),
                         num(int(f["dias_puntuales"]), 0), num(int(f["suma_retrasos"]), 0),
                         num(int(f["suma_costos"]), 0)])
    h.append(tabla(["N", "Modo", "Entregas puntuales", "Entregas tardías", "Días puntuales",
                    "Suma retrasos (min)", "Suma costos (USD)"], filas_eq,
                   [1.8, 3.2, 2.5, 2.3, 2.2, 2.5, 2.5]))
    h.append(P("5.3 Días no divisibles por el lote", "h2"))
    h.append(P("23 días con lotes de 10 generan los lotes [0,10), [10,20) y [20,23). En los tres "
               "modos se obtienen 23 jornadas y 276 entregas, sin duplicados ni faltantes (el "
               "coordinador rechaza lotes repetidos o no despachados y exige que los días sumen N)."))
    h.append(P("5.4 Robustez", "h2"))
    h.append(tabla(["Prueba", "Resultado"], [
        ["Probabilidad 0 y 1", "Resultados idénticos entre modos; con probabilidad 1 el costo es "
         "120 × días + 15 × tardías y hay más tardías que con probabilidad 0."],
        ["Cancelación durante la ejecución", "Estado «cancelada»; solo jornadas completas "
         "(entregas = 12 × días); códigos de salida 0."],
        ["Excepción en un trabajador", "Estado «fallida» con la traza del error; no se muestra como completa."],
        ["Muerte inesperada (kill)", "Detectada por exitcode: «terminó inesperadamente»."],
        ["Entrada inválida / JSON ausente", "Mensaje comprensible; la ejecución no inicia."],
        ["Cierre con trabajadores activos", "La ventana espera la salida ordenada; estado «cancelada», "
         "sin procesos vivos."],
    ], [5.0, 12.0]))
    h.append(Spacer(1, 3))
    h.append(P("Al terminar cada prueba con procesos se comprueba que "
               "<i>multiprocessing.active_children()</i> esté vacío: no quedan trabajadores vivos."))

    # 6. Rendimiento -------------------------------------------------------
    h.append(PageBreak())
    h.append(P("6. Resultados de rendimiento", "h1"))
    h.append(P("18 ejecuciones completas: N = 10 000 y N = 100 000; secuencial, multiproceso con 1 "
               "trabajador y con 2; 3 repeticiones por modo. Semilla 2026, lote 100, probabilidad "
               "0,10, demora 20 min. Rendimiento = N / tiempo promedio; S = Ts / Tp; E = S / p."))
    filas_r = []
    for f in resumen:
        s = "–" if f["aceleramiento"] == "-" else num(float(f["aceleramiento"]), 3)
        e = "–" if f["eficiencia"] == "-" else num(float(f["eficiencia"]), 3)
        tiempos = " / ".join(num(float(t), 3) for t in f["tiempos_s"].split(" / "))
        filas_r.append([num(int(f["tamano"]), 0), f["modo"], tiempos, num(float(f["promedio_s"]), 3),
                        f"{num(float(f['minimo_s']), 3)} – {num(float(f['maximo_s']), 3)}",
                        num(float(f["rendimiento_dias_s"]), 0), s, e])
    h.append(tabla(["N", "Modo", "Tiempos (s)", "Promedio (s)", "Mín – máx (s)", "Días/s", "S", "E"],
                   filas_r, [1.7, 2.8, 3.9, 1.9, 2.6, 1.6, 1.2, 1.2]))
    h.append(Spacer(1, 6))
    h.append(figura(RESULTADOS / "tiempos.png", 16.5, "Figura 3. Tiempo promedio por modo (las "
                    "barras de error marcan el mínimo y el máximo de las 3 repeticiones)."))
    h.append(figura(RESULTADOS / "aceleramiento_eficiencia.png", 16.5,
                    "Figura 4. Aceleramiento y eficiencia respecto al secuencial (línea discontinua = 1)."))

    # 7. Indicadores ---------------------------------------------------------
    h.append(P("7. Indicadores empresariales", "h1"))

    def fila_ind(nombre, clave, dec=2, suf=""):
        return [nombre, num(float(i10[clave]), dec) + suf, num(float(i100[clave]), dec) + suf]

    h.append(tabla(["Indicador", "N = 10 000", "N = 100 000"], [
        fila_ind("Entregas puntuales", "entregas_puntuales_pct", 2, " %"),
        fila_ind("Jornadas completamente puntuales", "jornadas_puntuales_pct", 2, " %"),
        fila_ind("Retraso promedio por entrega", "retraso_promedio_min", 3, " min"),
        fila_ind("Costo promedio diario", "costo_promedio_usd", 2, " USD"),
        ["Ruta V1: puntuales / tardías", f"{num(float(i10['puntuales_pct_V1']))} % / {num(int(i10['tardias_V1']), 0)}",
         f"{num(float(i100['puntuales_pct_V1']))} % / {num(int(i100['tardias_V1']), 0)}"],
        ["Ruta V2: puntuales / tardías", f"{num(float(i10['puntuales_pct_V2']))} % / {num(int(i10['tardias_V2']), 0)}",
         f"{num(float(i100['puntuales_pct_V2']))} % / {num(int(i100['tardias_V2']), 0)}"],
        ["Evaluación de la meta del 95 %", "No alcanza", "No alcanza"],
    ], [7.0, 5.0, 5.0]))
    h.append(Spacer(1, 3))
    h.append(P("Los indicadores son idénticos en los tres modos (sección 5.2). La captura de la "
               "GUI se incluye en el anexo."))

    # 8. Análisis ------------------------------------------------------------
    h.append(P("8. Análisis", "h1"))
    jp = num(float(i100["jornadas_puntuales_pct"]))
    h.append(P("8.1 ¿Se alcanza la meta del 95 %? ¿Qué ruta concentra más incumplimientos?", "h2"))
    h.append(P(f"No. Aunque cerca del 98,7 % de las entregas individuales es puntual, solo el {jp} % "
               "de las jornadas tiene las 12 entregas a tiempo: una sola entrega tardía hace que el "
               "día no cuente. La estimación es estable entre N = 10 000 y N = 100 000. "
               f"<b>V2 concentra los incumplimientos</b> ({num(int(i100['tardias_V2']), 0)} tardías "
               f"contra {num(int(i100['tardias_V1']), 0)} de V1 con N = 100 000): sus tramos suman "
               "entre 85 y 145 min (V1, entre 75 y 135) y, sin incidentes, termina entre las 10:25 y "
               "las 12:25. Cada incidente agrega 20 min y empuja sus últimas paradas (R11 y R12) "
               "más allá del límite. Limitaciones: distribuciones uniformes e independientes "
               "inventadas, incidentes con demora fija, sin correlación de tráfico, sin ventanas "
               "por cliente y un único plan. Es una estimación bajo los supuestos del modelo, no "
               "una medición real."))
    h.append(P("8.2 ¿Por qué los escenarios se prestan a paralelizar?", "h2"))
    h.append(P("<b>Jornada:</b> cada día es independiente, con su propio generador y su reloj desde "
               "las 08:00; se puede simular en cualquier orden y en cualquier proceso, y es la "
               "unidad natural de paralelismo. <b>Vehículo:</b> V1 y V2 comparten el generador del "
               "día y el orden de sorteos es fijo; separarlos cambiaría los números o exigiría "
               "coordinar procesos para 12 sorteos de microsegundos, así que el número de "
               "vehículos no determina el número de procesos. <b>Lote:</b> agrupa días para "
               "amortizar la comunicación (un mensaje por cada 100 días). <b>Proceso:</b> es la "
               "unidad de ejecución real; evita el GIL de CPython, a diferencia de los hilos."))
    h.append(P("8.3 ¿Los modos generan los mismos resultados?", "h2"))
    h.append(P("Sí, exactamente, en las 9 ejecuciones de cada N. La semilla depende solo del "
               "escenario (semilla_base + id_dia), no del PID, del trabajador ni del lote; el orden "
               "de los sorteos es fijo y se hacen los tres en cada parada incluso con probabilidad "
               "0 o 1; y se consolidan sumas enteras, que no dependen del orden de llegada de los "
               "lotes. La evidencia está en las pruebas 7.2 y 7.3 y en la tabla de la sección 5.2."))
    h.append(P("8.4 ¿Cómo cambian el tiempo, el rendimiento, el aceleramiento y la eficiencia?", "h2"))
    h.append(P("Con <i>spawn</i>, cada trabajador arranca un intérprete nuevo e importa los "
               "módulos: un costo fijo de unos 0,4–0,5 s. Con N = 10 000 el cálculo dura apenas "
               "0,3 s, así que ese costo domina y S &lt; 1 incluso con 2 trabajadores. Con "
               f"N = 100 000 el costo se diluye y 2 trabajadores logran S = {num(float(r100_2['aceleramiento']), 2)} "
               f"(E = {num(float(r100_2['eficiencia']), 2)}). No se llega a 2 por el arranque, la "
               "serialización de lotes y acumuladores, el sondeo de la GUI cada 50 ms y la consulta "
               "del evento. Con 1 trabajador el multiproceso siempre es más lento que el "
               "secuencial: hace el mismo cálculo y además paga el costo de comunicación. La "
               "eficiencia baja con más trabajadores y sube con N. Por las colas solo viajan "
               "objetos pequeños (un lote de 3 enteros y un acumulador de unos 10), unos 2000 "
               "mensajes para N = 100 000, despreciables frente al cálculo. El principal solo lee "
               "mensajes con get_nowait() cada 50 ms, por lo que la GUI no se congela."))
    h.append(P("8.5 ¿Cómo se resuelven la cancelación, los errores y el cierre?", "h2"))
    h.append(P("Los trabajadores esperan con un tiempo límite y revisan el evento; se envía un "
               "centinela por trabajador; la cola de resultados se drena antes de join(), porque un "
               "proceso con datos pendientes en una cola no termina hasta que se leen; el fin se "
               "decide contando lotes y confirmaciones de salida, no con empty(). Una ejecución con "
               "errores o lotes faltantes queda «fallida», y una cancelada se muestra como tal con "
               "sus días completados. Ninguna de las dos se usa para evaluar la meta ni para "
               "calcular aceleramiento. Al cerrar la ventana se cancela y se espera la salida "
               "ordenada; terminate() es solo el último recurso."))
    h.append(P("8.6 ¿Qué responsabilidades se asignaron a las clases y por qué?", "h2"))
    h.append(P("La configuración es inmutable y se valida al cargarla; la simulación es pura y se "
               "comparte entre modos; los resultados son acumuladores enteros; hay dos ejecutores "
               "con la misma interfaz; y la GUI solo presenta y controla. Esto permite probar la "
               "lógica sin GUI ni procesos, reutilizarla en ambos modos y comparar los resultados "
               "exactamente. La alternativa con objetos mutables por vehículo y jornada se "
               "descartó (sección 2)."))

    # 9. Conclusiones --------------------------------------------------------
    h.append(P("9. Conclusiones", "h1"))
    h += viñetas([
        f"El plan actual <b>no alcanza</b> la meta: cerca del {jp} % de jornadas completamente "
        "puntuales frente al 95 % requerido. V2 concentra unas 2,2 veces más entregas tardías "
        "que V1 y es la ruta a revisar primero (reordenar paradas, adelantar su salida o "
        "reasignar clientes).",
        "El costo de las penalizaciones es pequeño (unos 2,4 USD diarios sobre 120 USD), por lo "
        "que el problema es de nivel de servicio, no de costo.",
        "Las tres formas de ejecución producen resultados idénticos gracias a la semilla por "
        "escenario, al orden fijo de sorteos y a la consolidación con enteros.",
        "El multiproceso compensa solo cuando el cálculo supera claramente el costo de crear "
        f"procesos con spawn: con N = 100 000 y 2 trabajadores S = {num(float(r100_2['aceleramiento']), 2)}; "
        "con N = 10 000 conviene el secuencial.",
        "Medir reveló dos cuellos de botella (la ventana de despacho y la consulta del evento en "
        "cada jornada); corregirlos redujo el tiempo con 1 trabajador de 29 s a 3,5 s.",
    ])

    # 10. Contribución -------------------------------------------------------
    h.append(P("10. Contribución de cada integrante", "h1"))
    h.append(tabla(["Commit", "Integrante", "Contenido"], [
        ["1", INTEGRANTES[0][0], "Configuración y validación del JSON, simulación de una jornada, "
         "acumulador e indicadores; prueba de la ruta manual (7.1)."],
        ["2", INTEGRANTES[1][0], "Lotes, ejecutor secuencial por bloques y coordinador multiproceso "
         "(Process, colas, Event, centinelas, join); pruebas 7.2 y 7.3."],
        ["3", INTEGRANTES[0][0], "Interfaz Tkinter: entradas, controles, progreso, resultados y modo "
         "secuencial con after()."],
        ["4", INTEGRANTES[1][0], "Multiproceso en la GUI, cancelación, errores, cierre de ventana, "
         "panel de comparación; pruebas 7.4."],
        ["5", INTEGRANTES[0][0], "Experimentos: 18 ejecuciones, CSV, métricas S y E, gráficas y "
         "ajustes de rendimiento."],
        ["6", INTEGRANTES[1][0], "README, diagramas, documentación de validaciones y análisis, capturas."],
    ], [1.5, 4.2, 11.3]))

    # Anexo ------------------------------------------------------------------
    h.append(PageBreak())
    h.append(P("Anexo: capturas de la interfaz", "h1"))
    for archivo, pie in (("04_multiproceso_y_comparacion.png",
                          "Figura 5. Ejecución multiproceso completada (2 trabajadores, PIDs) y comparación con el secuencial."),
                         ("03_multiproceso_en_curso.png", "Figura 6. Multiproceso en curso: parámetros bloqueados, progreso y PIDs."),
                         ("05_multiproceso_cancelado.png", "Figura 7. Ejecución cancelada: días completados recuperados y meta «no concluyente».")):
        if (CAPTURAS / archivo).exists():
            h.append(figura(CAPTURAS / archivo, 15.5, pie))

    destino = SALIDA / "informe.pdf"
    doc = SimpleDocTemplate(str(destino), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=1.8 * cm, bottomMargin=2 * cm, title=TITULO,
                            author=", ".join(n for n, _ in INTEGRANTES))
    doc.build(h, onFirstPage=lambda c, d: None, onLaterPages=pie_de_pagina)
    return destino


if __name__ == "__main__":
    print("Informe generado en", construir())
