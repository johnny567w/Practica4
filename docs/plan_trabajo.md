# Plan de trabajo – Simulación de distribución urbana (Cuenca)

Pareja: **Integrante A** y **Integrante B**. Cada integrante hace 3 commits,
alternados, para que cada commit se apoye en el anterior.

| # | Autor | Contenido | Archivos principales |
|---|-------|-----------|----------------------|
| 1 | A | Modelo y lógica de una jornada: carga y validación del JSON, clases de configuración, simulador de una jornada (sorteos en el orden exigido), acumulador de resultados e indicadores de la sección 5. Pruebas de validación y prueba manual de ruta (7.1). | `distribucion/configuracion.py`, `simulacion.py`, `indicadores.py`, `tests/test_configuracion.py`, `tests/test_simulacion.py` |
| 2 | B | Ejecución: división en lotes, ejecutor secuencial por bloques (apto para `after()`), coordinador multiproceso con `spawn`, `Process`, cola de tareas, cola de resultados, `Event`, centinelas y `join()`. CLI mínima. Pruebas de equivalencia secuencial vs. 1 y 2 trabajadores (7.2) y 23 días con lotes de 10 (7.3). | `distribucion/ejecucion.py`, `secuencial.py`, `multiproceso.py`, `__main__.py`, `tests/test_ejecucion.py` |
| 3 | A | GUI Tkinter: entradas validadas, botones (secuencial / multiproceso / cancelar), bloqueo de parámetros, barra de progreso, estado, tabla de indicadores y comparación de tiempos (secuencial vs. paralelo). Modo secuencial integrado con `after()`. | `distribucion/gui.py`, `app.py` |
| 4 | B | Integración multiproceso en la GUI con sondeo por `after()`; cancelación, errores de trabajadores, cierre de ventana con trabajadores activos (sin `terminate()` como camino normal). Pruebas 7.4 (probabilidad 0 y 1, cancelación, entrada inválida, cierre y procesos vivos). | `distribucion/gui.py`, `tests/test_robustez.py` |
| 5 | A | Experimentos (sección 8): script de las 18 ejecuciones, CSV con mediciones e indicadores, cálculo de rendimiento, aceleramiento y eficiencia, gráficas. | `experimentos.py`, `resultados/mediciones.csv`, `resultados/*.png` |
| 6 | B | Documentación: README (instalación, ejecución, pruebas), diagrama de clases, flujo de procesos y mensajes, procedimientos de validación documentados, capturas de la GUI, versiones usadas (SO, CPU, Python, Tk). Base del informe PDF. | `README.md`, `docs/` |

## Decisiones de diseño (resumen)

* **Configuración** (`ConfiguracionCaso`, `Ruta`, `Tramo`, `ParametrosEjecucion`):
  inmutables y serializables; se cargan solo desde el JSON. La GUI únicamente
  cambia días, semilla, trabajadores, lote, probabilidad y demora.
* **Simulación** (`SimuladorJornada`): no conoce la GUI ni los procesos. Recibe
  un `id_dia`, crea `random.Random(semilla_base + id_dia)` y sortea
  viaje → incidente → descarga en cada parada (V1 y luego V2).
* **Resultados** (`AcumuladorResultados`): solo enteros; se fusiona por lote,
  así secuencial y multiproceso se comparan exactamente.
* **Indicadores** (`Indicadores`): se calculan en el proceso principal a partir
  del acumulador global; devuelven `None` («sin datos») si no hay días.
* **Coordinación**: `EjecutorSecuencial` y `CoordinadorMultiproceso` comparten la
  misma interfaz (`iniciar`, `avanzar/sondear`, `cancelar`, `resumen`), de modo
  que la GUI los maneja igual con temporización.
