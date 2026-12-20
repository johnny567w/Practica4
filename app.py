"""Punto de entrada de la aplicación con GUI.

Uso::

    python app.py                      # usa caso_distribucion.json
    python app.py ruta/a/otro.json
"""
import sys
from pathlib import Path

from distribucion.gui import main

if __name__ == "__main__":     # necesario con el contexto spawn de multiprocessing
    ruta = sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent / "caso_distribucion.json"
    main(ruta)
