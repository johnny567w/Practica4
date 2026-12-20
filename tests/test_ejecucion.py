"""Pruebas de los modos de ejecución.

* 7.2 – misma semilla y configuración: secuencial vs. multiproceso con 1 y 2
  trabajadores. Los conteos y acumuladores enteros deben coincidir exactamente;
  las medias se comparan con tolerancia explícita ``TOLERANCIA``.
* 7.3 – 23 días con lotes de 10: 23 jornadas y 276 entregas, sin duplicados ni
  faltantes.
"""
import unittest
from dataclasses import replace
from pathlib import Path

from distribucion.configuracion import cargar_configuracion
from distribucion.ejecucion import EstadoEjecucion, dividir_en_lotes
from distribucion.multiproceso import CoordinadorMultiproceso
from distribucion.secuencial import EjecutorSecuencial

RAIZ = Path(__file__).resolve().parent.parent
TOLERANCIA = 1e-9


class PruebaLotes(unittest.TestCase):
    def test_ultimo_lote_mas_corto(self):
        lotes = dividir_en_lotes(23, 10)
        self.assertEqual([(l.inicio, l.fin) for l in lotes], [(0, 10), (10, 20), (20, 23)])
        self.assertEqual(sum(l.cantidad for l in lotes), 23)

    def test_lote_mayor_que_dias(self):
        self.assertEqual(len(dividir_en_lotes(5, 100)), 1)


class PruebaSecuencial(unittest.TestCase):
    def setUp(self):
        self.caso, param = cargar_configuracion(RAIZ / "caso_distribucion.json")
        self.param = replace(param, dias=500)

    def test_avance_por_bloques_igual_a_completo(self):
        completo = EjecutorSecuencial(self.caso, self.param).ejecutar()
        por_bloques = EjecutorSecuencial(self.caso, self.param)
        por_bloques.iniciar()
        while not por_bloques.avanzar(7):
            pass
        self.assertEqual(completo.acumulador.como_tupla(),
                         por_bloques.resumen().acumulador.como_tupla())

    def test_cancelar_conserva_dias_completos(self):
        ejecutor = EjecutorSecuencial(self.caso, self.param)
        ejecutor.iniciar()
        ejecutor.avanzar(120)
        ejecutor.cancelar()
        resumen = ejecutor.resumen()
        self.assertEqual(resumen.estado, EstadoEjecucion.CANCELADA)
        self.assertEqual(resumen.dias_completados, 120)


class PruebaEquivalencia(unittest.TestCase):
    """7.2 – mismos resultados en los tres modos."""

    @classmethod
    def setUpClass(cls):
        cls.caso, param = cargar_configuracion(RAIZ / "caso_distribucion.json")
        cls.param = replace(param, dias=3000, tamano_lote=100, semilla=2026)
        cls.ref = EjecutorSecuencial(cls.caso, cls.param).ejecutar()

    def comparar_con(self, trabajadores):
        param = replace(self.param, trabajadores=trabajadores)
        coord = CoordinadorMultiproceso(self.caso, param)
        res = coord.ejecutar()
        self.assertEqual(res.estado, EstadoEjecucion.COMPLETADA, res.errores)
        self.assertEqual(res.acumulador.como_tupla(), self.ref.acumulador.como_tupla())
        a, b = res.indicadores(self.caso), self.ref.indicadores(self.caso)
        for campo in ("porcentaje_entregas_puntuales", "porcentaje_jornadas_puntuales",
                      "retraso_promedio_entrega", "costo_promedio_diario"):
            self.assertAlmostEqual(getattr(a, campo), getattr(b, campo), delta=TOLERANCIA)
        # Evidencia de procesos: PIDs distintos, salida 0 y ninguno vivo.
        self.assertEqual(len(set(res.pids.values())), trabajadores)
        self.assertTrue(all(c == 0 for c in res.codigos_salida.values()))
        self.assertEqual(coord.procesos_vivos(), [])

    def test_un_trabajador(self):
        self.comparar_con(1)

    def test_dos_trabajadores(self):
        self.comparar_con(2)


class PruebaDiasNoDivisibles(unittest.TestCase):
    """7.3 – 23 días con lotes de 10."""

    def test_23_dias_lotes_de_10(self):
        caso, param = cargar_configuracion(RAIZ / "caso_distribucion.json")
        param = replace(param, dias=23, tamano_lote=10)
        resultados = [EjecutorSecuencial(caso, param).ejecutar()]
        for t in (1, 2):
            resultados.append(CoordinadorMultiproceso(caso, replace(param, trabajadores=t)).ejecutar())
        for res in resultados:
            with self.subTest(modo=res.modo, trabajadores=res.trabajadores):
                self.assertEqual(res.estado, EstadoEjecucion.COMPLETADA, res.errores)
                self.assertEqual(res.dias_completados, 23)
                self.assertEqual(res.acumulador.entregas_totales, 276)
                self.assertEqual(res.acumulador.como_tupla(), resultados[0].acumulador.como_tupla())


if __name__ == "__main__":
    unittest.main()
