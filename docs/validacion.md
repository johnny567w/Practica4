# Validación obligatoria (sección 7)

Todas las comprobaciones están automatizadas con `unittest`, la biblioteca
estándar. Para ejecutarlas, desde la raíz del repositorio:

```powershell
python -m unittest discover -s tests -t . -v
```

Resultado obtenido: **40 pruebas, todas correctas (OK), en unos 7 s**
(Windows 11, Python 3.13.17).

| Validación | Archivo | Clases de prueba |
|-----------|---------|------------------|
| 7.1 Ruta pequeña verificada a mano | `tests/test_simulacion.py` | `PruebaRutaManual`, `PruebaRangosDegenerados`, `PruebaIndicadores` |
| 7.2 Secuencial vs. multiproceso (1 y 2 trabajadores) | `tests/test_ejecucion.py` | `PruebaEquivalencia` |
| 7.3 Días no divisibles por el lote | `tests/test_ejecucion.py` | `PruebaLotes`, `PruebaDiasNoDivisibles` |
| 7.4 Probabilidades 0 y 1, cancelación, entrada inválida, cierre | `tests/test_robustez.py` | todas |
| Carga y validación del JSON | `tests/test_configuracion.py` | todas |

---

## 7.1 Ruta pequeña comprobada a mano

**Cómo se controlaron los valores.** El simulador recibe una *fábrica de
generadores* (por defecto `random.Random`). La prueba inyecta
`GeneradorGuionado`, que devuelve una secuencia fija de valores y registra qué
método se llamó. Así se verifica también el orden de los sorteos.

Caso: una ruta V1 con 3 paradas, salida 08:00, límite 12:00, probabilidad
0,10, demora 20, costo 60 USD por vehículo y 15 USD por entrega tardía.

Valores guionados: `[210, 0.50, 20, 0, 0.90, 10, 5, 0.05, 10]`

| Parada | Inicio | Viaje | `random()` | Incidente | Descarga | Fin | Puntual | Retraso |
|--------|--------|-------|-----------|-----------|----------|-----|---------|---------|
| A | 08:00 | 210 | 0,50 ≥ 0,10 | no (0) | 20 | **11:50** | sí | 0 |
| B | 11:50 | 0 | 0,90 ≥ 0,10 | no (0) | 10 | **12:00** | sí (límite inclusivo) | 0 |
| C | 12:00 | 5 | 0,05 < 0,10 | sí (+20) | 10 | **12:35** | no | 35 |

* Orden de llamadas comprobado: `randint, random, randint` × 3.
* Costo del día: 60 × 1 vehículo + 15 × 1 tardía = **75 USD**.
* Indicadores: 66,67 % de entregas puntuales, 0 % de jornadas puntuales,
  retraso promedio 35/3 = 11,67 min, costo promedio 75 USD, no cumple la meta.

Comprobación adicional con `random.Random` real y rangos degenerados
(mínimo = máximo), con probabilidad 1: viajes 100, 30 y 40, descarga 10 y
demora 20 dan como hora de fin 10:10, 11:10 y 12:20, es decir, 20 min de retraso
en la última parada. Con probabilidad 0, en 200 días no aparece ningún
incidente.

## 7.2 Equivalencia entre modos

Misma semilla (2026), lote 100 y N = 3000 en la prueba automática. El
acumulador entero completo (`como_tupla()`) debe ser **idéntico** en el
secuencial, el multiproceso con 1 trabajador y el multiproceso con 2. Los
promedios (porcentajes, retraso y costo) se comparan con una **tolerancia
explícita de 1e-9**. La prueba también exige PIDs distintos, códigos de salida
0 y ningún proceso vivo al terminar.

Evidencia adicional, tomada de las 18 ejecuciones de `resultados/mediciones.csv`
(repetición 1):

| N | Modo | Días | Entregas puntuales | Entregas tardías | Días puntuales | Suma de retrasos (min) | Suma de costos (USD) |
|---|------|------|----------|---------|----------|---------|-----------|
| 10 000 | secuencial | 10 000 | 118 416 | 1 584 | 8 500 | 17 842 | 1 223 760 |
| 10 000 | multiproceso (1) | 10 000 | 118 416 | 1 584 | 8 500 | 17 842 | 1 223 760 |
| 10 000 | multiproceso (2) | 10 000 | 118 416 | 1 584 | 8 500 | 17 842 | 1 223 760 |
| 100 000 | secuencial | 100 000 | 1 184 044 | 15 956 | 84 838 | 181 315 | 12 239 340 |
| 100 000 | multiproceso (1) | 100 000 | 1 184 044 | 15 956 | 84 838 | 181 315 | 12 239 340 |
| 100 000 | multiproceso (2) | 100 000 | 1 184 044 | 15 956 | 84 838 | 181 315 | 12 239 340 |

Las tres repeticiones de cada modo también coinciden (`resultados/resumen.md`:
«resultados equivalentes entre modos: sí»).

## 7.3 Días no divisibles por el lote

`dividir_en_lotes(23, 10)` produce los lotes `[0,10)`, `[10,20)` y `[20,23)`.
En los tres modos se verifica: 23 jornadas, **276 entregas** (23 × 12), estado
«completada» y acumuladores iguales. El coordinador rechaza los lotes
duplicados o no despachados y, al final, exige que todos los lotes estén
recibidos y que los días sumen N.

Reproducción manual desde la consola:

```powershell
python -m distribucion --modo multiproceso --trabajadores 2 --dias 23 --lote 10
```

Resultado: «Estado: completada | días: 23/23», con 2 PIDs y códigos de salida
`{0: 0, 1: 0}`.

## 7.4 Robustez

| Prueba | Procedimiento | Resultado esperado y obtenido |
|--------|---------------|-------------------------------|
| Probabilidad 0 | 400 días, el secuencial y 2 trabajadores | Acumuladores idénticos y ningún incidente (también en `PruebaRangosDegenerados`). |
| Probabilidad 1 | 400 días, el secuencial y 2 trabajadores | Acumuladores idénticos, más tardías que con probabilidad 0, costo = 120 × 400 + 15 × tardías. |
| Cancelación durante la ejecución | 500 000 días, 2 trabajadores; se cancela con más de 2000 días hechos | Estado CANCELADA; 0 < días < 500 000; entregas = 12 × días (solo jornadas completas); códigos de salida 0; ningún proceso vivo. |
| Cancelación inmediata | Se cancela justo después de `iniciar()` | CANCELADA, sin bloqueos. |
| Excepción en un trabajador | Rango de descarga inválido inyectado (sin pasar por la validación) | Estado FALLIDA y error con la traza (`ValueError`). Nunca aparece como completa. |
| Muerte inesperada | `kill()` a un trabajador durante la ejecución | Estado FALLIDA con el mensaje «terminó inesperadamente con código …». |
| Entrada inválida (GUI) | Días 0, semilla −3, lote «diez», probabilidad 2, demora 1.5, trabajadores 0 | Mensaje de error y la ejecución no inicia. |
| JSON ausente (GUI) | Ruta inexistente | Mensaje «No se encontró el archivo…» y la ejecución no inicia. |
| Cierre con trabajadores activos (GUI) | 500 000 días en multiproceso; se cierra la ventana a los 1,5 s | La ventana espera la salida ordenada; estado CANCELADA, códigos 0, sin procesos vivos y ventana destruida. |

Al terminar cada prueba con procesos, `tearDown` comprueba
`multiprocessing.active_children() == []`: **no quedan trabajadores vivos.**

### Procedimiento manual equivalente con la GUI

1. `python app.py`
2. Poner 1 000 000 días y 2 trabajadores, pulsar **Ejecutar multiproceso**.
3. Durante la ejecución, abrir el Administrador de tareas (pestaña Detalles) y
   ubicar los procesos `python.exe` con los PIDs que muestra la GUI.
4. Pulsar **Cancelar**: el estado pasa a «cancelada» con los días completados
   (captura `docs/capturas/05_multiproceso_cancelado.png`) y esos PIDs
   desaparecen del Administrador de tareas.
5. Repetir el paso 2 y cerrar la ventana con la X durante la ejecución: la
   ventana se cierra en menos de un segundo y no queda ningún `python.exe` de
   los trabajadores.
