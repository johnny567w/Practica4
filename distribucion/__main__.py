"""Ejecución por consola (sin GUI), útil para probar los modos.

Ejemplos::

    python -m distribucion --modo secuencial --dias 1000
    python -m distribucion --modo multiproceso --trabajadores 2 --dias 10000
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

from .configuracion import ErrorConfiguracion, cargar_configuracion
from .multiproceso import CoordinadorMultiproceso
from .secuencial import EjecutorSecuencial

JSON_POR_DEFECTO = Path(__file__).resolve().parent.parent / "caso_distribucion.json"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Simulación de distribución urbana")
    p.add_argument("--json", default=str(JSON_POR_DEFECTO))
    p.add_argument("--modo", choices=["secuencial", "multiproceso"], default="secuencial")
    p.add_argument("--dias", type=int)
    p.add_argument("--semilla", type=int)
    p.add_argument("--trabajadores", type=int)
    p.add_argument("--lote", type=int)
    p.add_argument("--probabilidad", type=float)
    p.add_argument("--demora", type=int)
    args = p.parse_args(argv)

    try:
        caso, param = cargar_configuracion(args.json)
        cambios = {k: v for k, v in (("dias", args.dias), ("semilla", args.semilla),
                                     ("trabajadores", args.trabajadores),
                                     ("tamano_lote", args.lote)) if v is not None}
        param = replace(param, **cambios)
        caso = caso.con_incidentes(
            caso.probabilidad_incidente if args.probabilidad is None else args.probabilidad,
            caso.demora_incidente if args.demora is None else args.demora)
    except ErrorConfiguracion as exc:
        print(f"Error de configuración: {exc}", file=sys.stderr)
        return 2

    ejecutor = (EjecutorSecuencial if args.modo == "secuencial" else CoordinadorMultiproceso)(caso, param)
    resumen = ejecutor.ejecutar()

    print(f"Modo: {resumen.modo} | trabajadores: {resumen.trabajadores or 'no aplica'} | "
          f"lote: {param.tamano_lote} | semilla: {param.semilla}")
    print(f"Estado: {resumen.estado.value} | días: {resumen.dias_completados}/{resumen.dias_solicitados}"
          f" | tiempo: {resumen.segundos:.3f} s")
    if resumen.pids:
        print("PIDs:", ", ".join(f"T{i}={pid}" for i, pid in sorted(resumen.pids.items())),
              "| códigos de salida:", resumen.codigos_salida)
    for nombre, valor in resumen.indicadores(caso).como_texto():
        print(f"  {nombre}: {valor}")
    for error in resumen.errores:
        print("ERROR:", error, file=sys.stderr)
    return 0 if resumen.completa else 1


if __name__ == "__main__":
    sys.exit(main())
