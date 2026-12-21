# Análisis para el informe (sección 9)

Datos: `resultados/mediciones.csv`, `resultados/resumen.md` y
`resultados/entorno.json`. Equipo: AMD Ryzen 7 5800HS (8 núcleos físicos, 16
lógicos), 15,4 GB de RAM, Windows 11, Python 3.13.17, Tk 8.6, contexto `spawn`.
Configuración: semilla 2026, lote 100, probabilidad 0,10, demora 20 min y el
JSON original.

## 1. ¿Se alcanza la meta del 95 %? ¿Qué ruta concentra más incumplimientos?

| Indicador | N = 10 000 | N = 100 000 |
|-----------|-----------:|------------:|
| Entregas puntuales | 98,68 % | 98,67 % |
| Jornadas completamente puntuales | **85,00 %** | **84,84 %** |
| Retraso promedio por entrega | 0,149 min | 0,151 min |
| Costo promedio diario | 122,38 USD | 122,39 USD |
| V1: puntuales / tardías | 99,20 % / 478 | 99,18 % / 4 915 |
| V2: puntuales / tardías | 98,16 % / 1 106 | 98,16 % / 11 041 |

**No se alcanza la meta.** Aunque casi el 99 % de las entregas individuales es
puntual, solo cerca del 85 % de las jornadas tiene las 12 entregas a tiempo:
basta una entrega tardía para que el día completo no cuente. La estimación es
estable entre N = 10 000 y N = 100 000 (diferencia de 0,16 puntos).

**V2 concentra los incumplimientos:** unas 2,2 veces más entregas tardías que
V1. Sus tramos suman entre 85 y 145 min de viaje (V1, entre 75 y 135) y su
primer tramo es el más largo (20 a 30 min). Con seis descargas de 10 a 20 min,
V2 termina sin incidentes entre las 10:25 y las 12:25, y cada incidente le
suma 20 min. Por eso sus últimas paradas (R11 y R12) quedan muy cerca del
límite.

**Limitaciones.** Es una estimación bajo los supuestos del modelo:
distribuciones uniformes e independientes inventadas con fines didácticos, como
máximo un incidente por tramo con demora fija, sin tráfico correlacionado entre
vehículos ni entre días, sin ventanas horarias por cliente, y sin descansos ni
retorno al depósito. Además, un único plan de rutas. No es una medición real
del tránsito de Cuenca. Las ejecuciones canceladas no se usan para concluir.
El aumento del costo diario por penalizaciones es pequeño (unos 2,4 USD sobre
120 USD), así que el problema es de servicio, no de costo.

## 2. ¿Por qué los escenarios se prestan a paralelizar?

* **Jornada**: cada día es independiente. Tiene su propio generador
  `Random(semilla + id_dia)`, empieza a las 08:00 y no comparte estado con los
  demás. Los días pueden simularse en cualquier orden y en cualquier proceso
  sin cambiar el resultado. Es la unidad natural de paralelismo.
* **Vehículo**: dentro de un día, V1 y V2 comparten el mismo generador y el
  orden de sorteos está fijado (V1 y luego V2). Separarlos cambiaría los
  números o exigiría coordinar dos procesos para 12 sorteos de microsegundos.
  No compensa, y por eso el número de vehículos no determina el número de
  procesos.
* **Lote**: agrupa días para amortizar el costo de comunicación. Un mensaje por
  lote de 100 días en lugar de uno por día o por entrega.
* **Proceso**: unidad de ejecución real. Los procesos evitan el GIL de CPython;
  hilos no darían paralelismo para un cálculo puro en Python.

La carga es casi «vergonzosamente paralela»: lo único que se comunica es la
configuración al inicio, los identificadores de lote y un acumulador de enteros
por lote.

## 3. ¿Los modos generan los mismos resultados?

Sí, exactamente. Para cada N, las 9 ejecuciones (3 modos × 3 repeticiones)
tienen acumuladores idénticos: con N = 100 000, 1 184 044 entregas puntuales,
15 956 tardías, 84 838 días puntuales y 12 239 340 USD de suma de costos en
todas. Los motivos:

1. La semilla depende solo del escenario (`semilla_base + id_dia`), no del PID,
   del trabajador ni del lote.
2. El orden de los sorteos es fijo: V1 y luego V2, y en cada parada viaje →
   incidente → descarga, siempre los tres, incluso con probabilidad 0 o 1.
3. Se consolidan sumas enteras. La suma es conmutativa, así que el orden de
   llegada de los lotes no importa. Los promedios se calculan una sola vez, en
   el principal.
4. Evidencia: pruebas 7.2 y 7.3 (`docs/validacion.md`) y las columnas de
   acumuladores en `mediciones.csv`.

## 4. Tiempo, rendimiento, aceleramiento y eficiencia

| N | Modo | Promedio (s) | Mín.–máx. (s) | Rendimiento (días/s) | S | E |
|---|------|------:|------:|------:|------:|------:|
| 10 000 | secuencial | 0,327 | 0,299–0,353 | 30 561 | – | – |
| 10 000 | multiproceso, 1 trabajador | 0,844 | 0,814–0,890 | 11 854 | 0,39 | 0,39 |
| 10 000 | multiproceso, 2 trabajadores | 0,676 | 0,645–0,703 | 14 795 | 0,48 | 0,24 |
| 100 000 | secuencial | 2,850 | 2,729–2,969 | 35 083 | – | – |
| 100 000 | multiproceso, 1 trabajador | 3,527 | 3,435–3,609 | 28 352 | 0,81 | 0,81 |
| 100 000 | multiproceso, 2 trabajadores | 2,082 | 2,036–2,134 | 48 035 | **1,37** | 0,68 |

Gráficas: `resultados/tiempos.png` y `resultados/aceleramiento_eficiencia.png`.

* **Creación de procesos.** Con `spawn` cada trabajador arranca un intérprete
  nuevo e importa los módulos, lo que cuesta unos 0,4–0,5 s fijos. Con
  N = 10 000 el cálculo total dura apenas 0,3 s, así que ese costo domina y
  S < 1 incluso con 2 trabajadores.
* **Con N = 100 000** el costo fijo se diluye: 2 trabajadores logran S = 1,37.
  No llega a 2 por el arranque de los procesos, la serialización (pickle) de
  lotes y acumuladores, el sondeo de la GUI cada 50 ms y la consulta del
  evento.
* **1 trabajador** siempre es más lento que el secuencial (S < 1). Hace el mismo
  cálculo y además paga el arranque y la comunicación. Mide el costo puro del
  multiproceso.
* **Eficiencia.** Baja con más trabajadores (0,81 → 0,68 con N = 100 000) y
  sube con N. Es el comportamiento esperado cuando hay costos fijos y de
  coordinación.
* **Serialización y colas.** Solo viajan objetos pequeños: un `Lote` (3
  enteros) y un acumulador (unos 10 enteros) por cada 100 días, es decir, unos
  2000 mensajes para N = 100 000. Esa comunicación es despreciable frente al
  cálculo.
* **GUI.** El principal solo lee mensajes cada 50 ms con `get_nowait()` y
  despacha más lotes; nunca calcula ni se bloquea. El secuencial cede el
  control cada 50 ms con `after()`, lo que le cuesta unos ms frente a la
  consola (0,26 s contra 0,25 s con N = 10 000).
* **Dos ajustes salieron de las mediciones:**
  1. Con solo 2 lotes en vuelo por trabajador, el despacho cada 50 ms dejaba
     ociosos a los trabajadores: 29 s con 1 trabajador y N = 100 000. Con
     10 000 días en vuelo, 3,5 s.
  2. Consultar `Event.is_set()` en cada jornada añadía un 40 % al tiempo.
     Consultarlo cada 10 jornadas lo reduce a cerca del 4 %.

## 5. Cancelación, errores y cierre

Ver la sección 4 de `docs/diseno.md`. Las decisiones que evitan bloqueos y
resultados incompletos:

* Los trabajadores esperan tareas con `get(timeout=0,2)`, nunca de forma
  indefinida, y revisan el evento cuando no hay tareas.
* Un centinela por trabajador, y se drena la cola de resultados *antes* de
  `join()`. Un proceso con datos pendientes en una cola no termina mientras
  nadie los lea.
* El fin no se deduce de `empty()` ni de `qsize()`. Se cuentan lotes y días y
  se exige la confirmación de salida de cada trabajador.
* Una ejecución con errores, lotes faltantes o duplicados queda FALLIDA, nunca
  «completada». Una cancelada se muestra como tal, con sus días completados, y
  no sirve para evaluar la meta ni para calcular aceleramiento.
* Al cerrar la ventana se cancela y se espera la salida ordenada. `terminate()`
  queda solo como último recurso y se registra como error.

## 6. Responsabilidades de las clases

Ver las secciones 1 y 2 de `docs/diseno.md` (diagrama de clases, separación en
capas y alternativa considerada). En resumen:

* la configuración es inmutable y se valida al cargarla;
* la simulación es pura y se comparte entre modos;
* los resultados se guardan como acumuladores enteros;
* dos ejecutores con la misma interfaz;
* una GUI que solo presenta y controla.
