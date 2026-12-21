# Diseño orientado a objetos y flujo de procesos

## 1. Diagrama de clases

```mermaid
classDiagram
    direction LR

    class ConfiguracionCaso {
        <<frozen dataclass>>
        +descripcion: str
        +hora_salida: int
        +hora_limite: int
        +descarga_min: int
        +descarga_max: int
        +probabilidad_incidente: float
        +demora_incidente: int
        +costo_vehiculo
        +penalizacion_tardia
        +meta_jornadas_puntuales: float
        +rutas: tuple~Ruta~
        +entregas_por_dia() int
        +costo_fijo_diario()
        +con_incidentes(probabilidad, demora) ConfiguracionCaso
    }
    class Ruta {
        <<frozen dataclass>>
        +vehiculo_id: str
        +paradas: tuple~Tramo~
    }
    class Tramo {
        <<frozen dataclass>>
        +cliente_id: str
        +origen_id: str
        +viaje_min: int
        +viaje_max: int
    }
    class ParametrosEjecucion {
        <<frozen dataclass>>
        +dias: int
        +semilla: int
        +trabajadores: int
        +tamano_lote: int
    }
    class SimuladorJornada {
        +caso: ConfiguracionCaso
        +semilla_base: int
        -_recorrer(id_dia) Iterator~EntregaSimulada~
        +detalle(id_dia) list~EntregaSimulada~
        +simular_en(id_dia, acumulador)
        +simular_rango(inicio, fin) AcumuladorResultados
        +costo_dia(tardias)
    }
    class EntregaSimulada {
        <<frozen dataclass>>
        +vehiculo_id, cliente_id
        +viaje, incidente, descarga
        +hora_fin: int
        +retraso: int
    }
    class AcumuladorResultados {
        <<dataclass, serializable>>
        +dias_completados: int
        +dias_puntuales: int
        +entregas_puntuales: int
        +entregas_tardias: int
        +suma_retrasos: int
        +suma_costos
        +puntuales_por_ruta: list~int~
        +tardias_por_ruta: list~int~
        +fusionar(otro)
        +como_tupla() tuple
    }
    class Indicadores {
        <<frozen dataclass>>
        +porcentaje_entregas_puntuales
        +porcentaje_jornadas_puntuales
        +retraso_promedio_entrega
        +costo_promedio_diario
        +por_ruta: tuple~IndicadorRuta~
        +cumple_meta: bool | None
        +calcular(acumulador, caso)$ Indicadores
        +como_texto() list
    }
    class Lote {
        <<frozen dataclass>>
        +id_lote: int
        +inicio: int
        +fin: int
    }
    class ResumenEjecucion {
        <<dataclass>>
        +modo: str
        +trabajadores: int | None
        +estado: EstadoEjecucion
        +acumulador: AcumuladorResultados
        +segundos: float
        +pids, codigos_salida, errores
        +indicadores(caso) Indicadores
    }
    class EstadoEjecucion {
        <<enum>>
        PREPARADA
        EJECUTANDO
        CANCELANDO
        COMPLETADA
        CANCELADA
        FALLIDA
    }
    class EjecutorSecuencial {
        +iniciar()
        +avanzar(max_dias) bool
        +cancelar()
        +ejecutar() ResumenEjecucion
        +resumen() ResumenEjecucion
    }
    class CoordinadorMultiproceso {
        -_tareas: Queue
        -_resultados: Queue
        -_evento_cancelar: Event
        -_procesos: dict~int, Process~
        +iniciar()
        +sondear(espera) bool
        +cancelar()
        +cerrar(limite_s) ResumenEjecucion
        +ejecutar() ResumenEjecucion
        +resumen() ResumenEjecucion
    }
    class trabajador {
        <<función de entrada del proceso>>
        trabajador(id, caso, semilla, tareas, resultados, cancelar)
    }
    class AplicacionDistribucion {
        -_ejecutor
        +historial: list~ResumenEjecucion~
        -_paso_secuencial()
        -_sondear_multiproceso()
        -_cancelar()
        -_al_cerrar()
    }
    class FormularioParametros
    class PanelProgreso
    class PanelResultados
    class TablaEjecuciones
    class PanelComparacion

    ConfiguracionCaso "1" *-- "1..*" Ruta
    Ruta "1" *-- "1..*" Tramo
    SimuladorJornada --> ConfiguracionCaso
    SimuladorJornada ..> EntregaSimulada : genera
    SimuladorJornada ..> AcumuladorResultados : actualiza
    Indicadores ..> AcumuladorResultados : calcula desde
    ResumenEjecucion *-- AcumuladorResultados
    ResumenEjecucion --> EstadoEjecucion
    EjecutorSecuencial --> SimuladorJornada
    EjecutorSecuencial ..> ResumenEjecucion : produce
    CoordinadorMultiproceso ..> Lote : despacha
    CoordinadorMultiproceso ..> trabajador : crea procesos
    trabajador --> SimuladorJornada
    CoordinadorMultiproceso ..> ResumenEjecucion : produce
    AplicacionDistribucion --> EjecutorSecuencial
    AplicacionDistribucion --> CoordinadorMultiproceso
    AplicacionDistribucion *-- FormularioParametros
    AplicacionDistribucion *-- PanelProgreso
    AplicacionDistribucion *-- PanelResultados
    AplicacionDistribucion *-- TablaEjecuciones
    AplicacionDistribucion *-- PanelComparacion
    FormularioParametros ..> ParametrosEjecucion : valida y crea
```

GitHub muestra el diagrama directamente. Para el PDF puede exportarse desde
<https://mermaid.live> pegando el bloque anterior.

## 2. Separación de responsabilidades

| Capa | Módulo | Clases | Responsabilidad |
|------|--------|--------|-----------------|
| Configuración | `configuracion.py` | `ConfiguracionCaso`, `Ruta`, `Tramo`, `ParametrosEjecucion`, `ErrorConfiguracion` | Leer y validar el JSON; datos inmutables y serializables. Nada de rutas ni costos fijos en el código. |
| Simulación | `simulacion.py` | `SimuladorJornada`, `EntregaSimulada`, `AcumuladorResultados` | Lógica de una jornada; no conoce la GUI ni `multiprocessing`. Es la misma en ambos modos. |
| Resultados | `indicadores.py` | `Indicadores`, `IndicadorRuta` | Indicadores de la sección 5 a partir del acumulador global; «sin datos» si no hay días. |
| Coordinación | `ejecucion.py`, `secuencial.py`, `multiproceso.py` | `Lote`, `EstadoEjecucion`, `ResumenEjecucion`, `EjecutorSecuencial`, `CoordinadorMultiproceso`, `trabajador()` | Repartir el trabajo, consolidar, medir el tiempo, cancelar y cerrar. |
| Presentación | `gui.py` | `AplicacionDistribucion` y paneles | Entradas, botones, progreso y resultados. Solo el proceso principal toca widgets. |

Decisiones principales:

* **Una sola lógica de jornada.** `SimuladorJornada._recorrer()` es el único lugar
  donde se sortea y se avanza el reloj. `detalle()` (pruebas) y `simular_en()`
  (ejecuciones) lo reutilizan. El secuencial y los trabajadores llaman a
  `simular_en()`, por eso los resultados coinciden.
* **Semilla por escenario.** `random.Random(semilla_base + id_dia)`. El día no
  depende del proceso, del trabajador ni del lote.
* **Acumulador entero.** Los trabajadores devuelven sumas enteras por lote, no
  promedios. Así la consolidación no depende del orden de llegada y la igualdad
  entre modos es exacta (`como_tupla()`).
* **Interfaz común de ejecutores.** `iniciar` / `avanzar` o `sondear` /
  `cancelar` / `resumen`, con `terminado`, `dias_completados` y `estado`. La GUI
  los maneja igual con `after()`.
* **`trabajador` es una función de módulo**, no un método. Con el contexto
  `spawn` el proceso hijo importa el módulo y necesita una función importable;
  así se evita serializar el coordinador, que contiene colas y procesos.
* **Inmutabilidad** (`frozen=True`). La configuración se envía a los procesos y
  nadie la modifica; `con_incidentes()` crea una copia con los valores de la GUI.

### Alternativa considerada

Se consideró una jerarquía `Vehiculo` → `Parada` con objetos mutables que
guardan su propio reloj, y un método `Jornada.simular()` que devuelve un objeto
`Jornada` con sus 12 entregas. Se descartó por dos razones:

1. Crear unos 13 objetos por día (1,3 millones con N = 100 000) y enviarlos por
   la cola multiplicaría el costo de serialización. El enunciado pide devolver
   acumuladores por lote.
2. Un reloj guardado en un objeto mutable obliga a reiniciarlo entre días y
   facilita errores de estado compartido. Con un reloj local en `_recorrer()`,
   cada día empieza a las 08:00 por construcción.

También se consideró un `Ejecutor` abstracto como clase base de ambos modos. Se
prefirió una interfaz por convención (*duck typing*): los dos modos se avanzan
de forma distinta (`avanzar` hace cálculo, `sondear` solo lee mensajes), así
que una clase base apenas compartiría código.

## 3. Flujo de procesos y mensajes

```mermaid
sequenceDiagram
    participant GUI as GUI (after cada 50 ms)
    participant C as CoordinadorMultiproceso
    participant QT as Cola de tareas
    participant W as Trabajador i (spawn)
    participant QR as Cola de resultados

    GUI->>C: iniciar()
    Note over C: perf_counter() inicia
    C->>W: Process(target=trabajador).start()
    W->>QR: ("inicio", i, pid)
    C->>QT: Lote(id, inicio, fin) hasta llenar la ventana
    loop mientras haya lotes
        W->>QT: get(timeout=0,2)
        QT-->>W: Lote
        Note over W: simula cada día con Random(semilla+id_dia)<br/>consulta el Event cada 10 jornadas
        W->>QR: ("resultado", i, id_lote, inicio, fin, acumulador, completo)
        GUI->>C: sondear()
        C->>QR: get_nowait() (varios mensajes)
        Note over C: detecta duplicados y fusiona el acumulador
        C->>QT: más lotes
    end
    C->>QT: None × trabajadores (centinelas)
    W->>QR: ("salida", i, pid)
    Note over W: el proceso termina con código 0
    GUI->>C: sondear()
    Note over C: todas las salidas recibidas → drenaje final,<br/>join(), cierre de colas, perf_counter() termina
    C-->>GUI: estado COMPLETADA y resumen()
```

**Ventana de despacho.** El coordinador mantiene a lo sumo unos 10 000 días
despachados y sin resultado por trabajador (100 lotes con lote 100). Al
principio había solo 2 lotes por trabajador: como la GUI despacha cada 50 ms,
los trabajadores pasaban la mayor parte del tiempo ociosos. Con 1 trabajador y
N = 100 000 tardaba 29 s; con la ventana actual tarda 3,5 s.

**Consulta del evento.** El evento se revisa entre jornadas, cada 10.
`Event.is_set()` costó unos 10,7 µs en Windows y una jornada unos 27 µs: revisarlo
en cada jornada agregaba un 40 % al tiempo. Cada 10 jornadas agrega cerca del 4 %,
y la cancelación sigue respondiendo en menos de 1 ms.

## 4. Cancelación, errores y cierre

| Situación | Qué ocurre |
|-----------|------------|
| **Cancelar** | `cancelar()` vacía los lotes pendientes (deja de despachar), activa el `Event` y envía los centinelas. Cada trabajador corta el lote en curso entre jornadas y devuelve el acumulador de las jornadas completas (`completo=False`). Los lotes que quedaban en la cola se descartan, y el trabajador sale al recibir el centinela o, si la cola queda vacía, al vencer `get(timeout)` con el evento activo. La GUI muestra «cancelada» y los días completados. |
| **Excepción en un trabajador** | El trabajador envía `("error", i, pid, traza)` y termina con código 1. El coordinador registra el error, detiene el despacho y el estado final es FALLIDA, nunca «completada». |
| **Muerte inesperada** (sin mensaje) | `sondear()` revisa `is_alive()` y `exitcode` de cada proceso. Un código distinto de 0 se informa como «terminó inesperadamente». |
| **Lote duplicado, ajeno o inconsistente** | Se rechaza y se registra el error. |
| **Fin normal** | No se usa `empty()` ni `qsize()`. Se exige que todos los lotes estén recibidos, que los días sumen N y que cada trabajador haya confirmado su salida o haya terminado. Después hay un drenaje final, `join()` con límite, `close()` de ambas colas y `join_thread()` de la cola de resultados. |
| **Cerrar la ventana** | Con multiproceso activo, la ventana no se destruye de inmediato: se cancela, se sigue sondeando con `after()` hasta que todos salen y entonces se destruye. `terminate()` es solo el último recurso si en 10 s no respondieron, y queda registrado como error. |
| **Sin `join()` bloqueante antes de drenar** | Un proceso que puso datos en una cola no termina hasta que se lean. Por eso el `join()` solo se hace cuando todos confirmaron su salida y se drenaron los resultados. |
