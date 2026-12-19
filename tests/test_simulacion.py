"""Pruebas de la simulación de una jornada.

Validación 7.1 (ruta pequeña verificada a mano): los valores aleatorios se
controlan inyectando ``GeneradorGuionado``, que devuelve una secuencia fija de
valores y registra qué método se llamó, para comprobar también el orden de los
sorteos (viaje → incidente → descarga).
"""
import random
import unittest
from pathlib import Path

from distribucion.configuracion import cargar_configuracion, construir_configuracion
from distribucion.indicadores import Indicadores
from distribucion.simulacion import AcumuladorResultados, SimuladorJornada

RAIZ = Path(__file__).resolve().parent.parent


def caso_pequeno(probabilidad=0.1, rangos=((200, 220), (0, 10), (5, 15)),
                 descarga=(10, 20)):
    """Una sola ruta V1 con tres paradas; salida 08:00 y límite 12:00."""
    origenes = ["DEP", "A", "B"]
    clientes = ["A", "B", "C"]
    datos = {
        "hora_salida": "08:00", "hora_limite": "12:00",
        "descarga_min_minutos": descarga[0], "descarga_max_minutos": descarga[1],
        "probabilidad_incidente": probabilidad, "demora_incidente_minutos": 20,
        "costo_vehiculo_usd": 60, "penalizacion_entrega_tardia_usd": 15,
        "meta_jornadas_puntuales": 0.95, "dias": 1, "semilla_base": 0,
        "trabajadores": 1, "tamano_lote": 1,
        "rutas": [{"vehiculo_id": "V1", "paradas": [
            {"cliente_id": c, "origen_id": o, "viaje_min_minutos": r[0], "viaje_max_minutos": r[1]}
            for c, o, r in zip(clientes, origenes, rangos)]}],
    }
    return construir_configuracion(datos)[0]


class GeneradorGuionado:
    """Imita ``random.Random`` devolviendo valores predeterminados."""

    def __init__(self, valores):
        self.valores = list(valores)
        self.llamadas = []

    def randint(self, a, b):
        valor = self.valores.pop(0)
        assert a <= valor <= b, f"valor guionado {valor} fuera de [{a}, {b}]"
        self.llamadas.append("randint")
        return valor

    def random(self):
        self.llamadas.append("random")
        return self.valores.pop(0)


class PruebaRutaManual(unittest.TestCase):
    """7.1 – cálculo a mano:

    Parada A: 08:00 + 210 viaje + 0 incidente (0.50 ≥ 0.10) + 20 descarga = 11:50 → puntual.
    Parada B: 11:50 + 0 viaje + 0 incidente (0.90) + 10 descarga = 12:00 → puntual (límite inclusivo).
    Parada C: 12:00 + 5 viaje + 20 incidente (0.05 < 0.10) + 10 descarga = 12:35 → tardía, retraso 35.
    Costo del día: 60 × 1 vehículo + 15 × 1 tardía = 75 USD.
    """

    def setUp(self):
        self.generador = GeneradorGuionado([210, 0.50, 20, 0, 0.90, 10, 5, 0.05, 10])
        self.sim = SimuladorJornada(caso_pequeno(), semilla_base=0,
                                    fabrica_generador=lambda semilla: self.generador)

    def test_reloj_retraso_y_orden_de_sorteos(self):
        entregas = self.sim.detalle(0)
        self.assertEqual([e.hora_fin for e in entregas], [11 * 60 + 50, 12 * 60, 12 * 60 + 35])
        self.assertEqual([e.retraso for e in entregas], [0, 0, 35])
        self.assertEqual([e.incidente for e in entregas], [False, False, True])
        self.assertEqual(self.generador.llamadas, ["randint", "random", "randint"] * 3)

    def test_acumulador_y_penalizacion(self):
        acc = self.sim.nuevo_acumulador()
        self.sim.simular_en(0, acc)
        self.assertEqual(acc.dias_completados, 1)
        self.assertEqual(acc.entregas_puntuales, 2)
        self.assertEqual(acc.entregas_tardias, 1)
        self.assertEqual(acc.dias_puntuales, 0)
        self.assertEqual(acc.suma_retrasos, 35)
        self.assertEqual(acc.suma_costos, 75)


class PruebaRangosDegenerados(unittest.TestCase):
    """Mismo cálculo con ``random.Random`` real: rangos mín = máx fijan los valores."""

    def test_probabilidad_uno_suma_demora_en_cada_tramo(self):
        caso = caso_pequeno(probabilidad=1, rangos=((100, 100), (30, 30), (40, 40)),
                            descarga=(10, 10))
        entregas = SimuladorJornada(caso, 2026).detalle(0)
        # 480+100+20+10=610, 610+30+20+10=670, 670+40+20+10=740 → retraso 20
        self.assertEqual([e.hora_fin for e in entregas], [610, 670, 740])
        self.assertEqual([e.retraso for e in entregas], [0, 0, 20])

    def test_probabilidad_cero_nunca_hay_incidente(self):
        sim = SimuladorJornada(caso_pequeno(probabilidad=0), 7)
        for dia in range(200):
            self.assertFalse(any(e.incidente for e in sim.detalle(dia)))


class PruebaCasoReal(unittest.TestCase):
    def setUp(self):
        self.caso, self.param = cargar_configuracion(RAIZ / "caso_distribucion.json")

    def test_misma_semilla_mismo_resultado(self):
        a = SimuladorJornada(self.caso, 2026).simular_rango(0, 300)
        b = SimuladorJornada(self.caso, 2026).simular_rango(0, 300)
        self.assertEqual(a.como_tupla(), b.como_tupla())

    def test_dia_depende_solo_de_su_id(self):
        sim = SimuladorJornada(self.caso, 2026)
        self.assertEqual(sim.detalle(57), sim.detalle(57))
        self.assertNotEqual(sim.detalle(57), sim.detalle(58))

    def test_fusionar_lotes_equivale_a_un_rango(self):
        sim = SimuladorJornada(self.caso, 2026)
        total = sim.simular_rango(0, 230)
        por_lotes = sim.nuevo_acumulador()
        for inicio in range(0, 230, 100):
            por_lotes.fusionar(sim.simular_rango(inicio, min(inicio + 100, 230)))
        self.assertEqual(total.como_tupla(), por_lotes.como_tupla())
        self.assertEqual(total.entregas_totales, 230 * 12)

    def test_reloj_sigue_tras_el_limite_y_costo_consistente(self):
        sim = SimuladorJornada(self.caso.con_incidentes(1.0, 20), 2026)
        acc = sim.simular_rango(0, 50)
        self.assertEqual(acc.suma_costos, 120 * 50 + 15 * acc.entregas_tardias)
        self.assertEqual(acc.entregas_puntuales + acc.entregas_tardias, 600)


class PruebaIndicadores(unittest.TestCase):
    def test_sin_datos(self):
        caso = caso_pequeno()
        ind = Indicadores.calcular(AcumuladorResultados(num_rutas=1), caso)
        self.assertIsNone(ind.porcentaje_entregas_puntuales)
        self.assertIsNone(ind.cumple_meta)
        self.assertIn(("Entregas puntuales", "sin datos"), ind.como_texto())

    def test_valores_de_la_ruta_manual(self):
        gen = GeneradorGuionado([210, 0.50, 20, 0, 0.90, 10, 5, 0.05, 10])
        sim = SimuladorJornada(caso_pequeno(), 0, lambda s: gen)
        acc = sim.nuevo_acumulador()
        sim.simular_en(0, acc)
        ind = Indicadores.calcular(acc, sim.caso)
        self.assertAlmostEqual(ind.porcentaje_entregas_puntuales, 200 / 3)
        self.assertEqual(ind.porcentaje_jornadas_puntuales, 0.0)
        self.assertAlmostEqual(ind.retraso_promedio_entrega, 35 / 3)
        self.assertEqual(ind.costo_promedio_diario, 75.0)
        self.assertFalse(ind.cumple_meta)


if __name__ == "__main__":
    unittest.main()
