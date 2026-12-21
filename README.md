# Simulación de distribución urbana – secuencial vs. multiproceso

Caso didáctico ficticio: una distribuidora de alimentos en Cuenca con dos
vehículos (V1 y V2) que atienden 12 restaurantes, 6 cada uno. Ambos salen del
depósito a las 08:00 y todas las descargas deben terminar hasta las 12:00. Se
simulan miles de jornadas (Monte Carlo) para estimar la puntualidad, el costo
diario y si se alcanza la meta del 95 % de jornadas con todas las entregas
puntuales. La misma simulación se ejecuta en modo **secuencial** y
**multiproceso** (`multiprocessing.Process` con el contexto `spawn`), desde una
GUI en **Tkinter**.

![GUI: comparación secuencial vs. multiproceso](docs/capturas/04_multiproceso_y_comparacion.png)

## Resultado principal

Con N = 100 000 jornadas, semilla 2026, probabilidad de incidente 0,10 y demora
de 20 min:

* Entregas puntuales: 98,67 %. Jornadas completamente puntuales: **84,84 %**.
  **No se alcanza la meta del 95 %.**
* V2 concentra los incumplimientos: 11 041 entregas tardías contra 4 915 de V1.
* Costo promedio diario: 122,39 USD. Retraso promedio por entrega: 0,151 min.
* Aceleramiento con 2 trabajadores: **S = 1,37** (E = 0,68). Con N = 10 000 el
  costo de crear los procesos domina y S < 1.

Detalle y discusión en [docs/analisis.md](docs/analisis.md).

## Requisitos

* Python 3.13 (probado con 3.13.17). `tkinter` viene con el instalador oficial
  de Windows.
* `matplotlib==3.11.2`, solo para las gráficas de `experimentos.py`.

## Instalación

```powershell
git clone https://github.com/johnny567w/Practica4.git
cd Practica4
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Ejecución

**GUI:**

```powershell
python app.py
```

Se puede indicar otro JSON: `python app.py ruta\otro.json`.

Desde la GUI se cambian solo los días, la semilla, los trabajadores, el tamaño
de lote, la probabilidad y la demora. Las rutas, los horarios, los costos y los
rangos se leen siempre de `caso_distribucion.json`.

**Consola (sin GUI):**

```powershell
python -m distribucion --modo secuencial --dias 10000
python -m distribucion --modo multiproceso --trabajadores 2 --dias 100000 --lote 100
```

## Pruebas

```powershell
python -m unittest discover -s tests -t . -v
```

Son 40 pruebas que cubren la validación del JSON, la ruta pequeña verificada a
mano (7.1), la equivalencia entre el secuencial y 1 y 2 trabajadores (7.2), 23
días con lotes de 10 (7.3), y probabilidades 0 y 1, cancelación, errores de
trabajadores, entrada inválida y cierre de la GUI con trabajadores activos
(7.4). Los procedimientos y resultados están documentados en
[docs/validacion.md](docs/validacion.md).

## Experimentos de rendimiento (18 ejecuciones)

```powershell
python experimentos.py                  # se ejecuta a través de la GUI (unos 40 s)
python experimentos.py --solo-graficas  # rehace el resumen y las gráficas desde el CSV
```

El script genera en `resultados/`:

| Archivo | Contenido |
|---------|-----------|
| `mediciones.csv` | Las 18 ejecuciones: tamaño, modo, trabajadores, lote, semilla, probabilidad, demora, repetición, días completados, segundos, estado, indicadores y acumuladores. |
| `resumen.csv` / `resumen.md` | Tiempos, promedio, mínimo, máximo, rendimiento, S = Ts/Tp y E = S/p. |
| `entorno.json` | SO, CPU, núcleos físicos y lógicos, RAM, versiones de Python y Tk, método de inicio. |
| `tiempos.png`, `aceleramiento_eficiencia.png` | Gráficas. |

Criterios de medición:

* Se usa `time.perf_counter()`. Empieza antes de preparar los lotes y crear los
  trabajadores, y termina después de consolidar y cerrar los procesos y las
  colas.
* Queda fuera la carga del JSON, la exportación y las gráficas.
* La medición corresponde a la aplicación con GUI, que refresca el progreso cada
  50 ms en ambos modos.

## Estructura

```
caso_distribucion.json   datos del caso (rutas, horarios, costos, rangos)
app.py                   punto de entrada de la GUI
experimentos.py          18 ejecuciones, CSV, resumen y gráficas
distribucion/
  configuracion.py       carga y validación del JSON (clases inmutables)
  simulacion.py          SimuladorJornada y AcumuladorResultados
  indicadores.py         indicadores empresariales (sección 5)
  ejecucion.py           Lote, EstadoEjecucion, ResumenEjecucion
  secuencial.py          EjecutorSecuencial (avanza por bloques)
  multiproceso.py        trabajador() y CoordinadorMultiproceso
  gui.py                 interfaz Tkinter
  __main__.py            ejecución por consola
tests/                   pruebas unittest
docs/                    diseño, validación, análisis, capturas y plan de trabajo
resultados/              mediciones y gráficas
```

## Documentación

* [docs/diseno.md](docs/diseno.md): diagrama de clases, responsabilidades,
  alternativa considerada, flujo de procesos y mensajes, cancelación, errores
  y cierre.
* [docs/validacion.md](docs/validacion.md): validaciones 7.1 a 7.4.
* [docs/analisis.md](docs/analisis.md): respuestas a las preguntas de la
  sección 9.
* [docs/plan_trabajo.md](docs/plan_trabajo.md): reparto de commits entre los
  integrantes.
* [docs/capturas/](docs/capturas): capturas de la GUI (inicio, secuencial,
  multiproceso en curso con PIDs, comparación y cancelación).

## Entorno de las mediciones

Windows 11 (10.0.26300), AMD Ryzen 7 5800HS (8 núcleos físicos, 16 lógicos),
15,4 GB de RAM, Python 3.13.17, Tkinter 8.6, matplotlib 3.11.2, método de
inicio `spawn`.

## Commit evaluado

Identificador del commit entregado: `<completar con git rev-parse HEAD>`
