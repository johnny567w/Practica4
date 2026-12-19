"""Pruebas de carga y validación del JSON."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from distribucion.configuracion import (ErrorConfiguracion, ParametrosEjecucion,
                                        cargar_configuracion, construir_configuracion,
                                        hora_a_minutos, minutos_a_hora)

RAIZ = Path(__file__).resolve().parent.parent
ARCHIVO = RAIZ / "caso_distribucion.json"


def datos_originales():
    return json.loads(ARCHIVO.read_text(encoding="utf-8"))


class PruebaCarga(unittest.TestCase):
    def test_carga_caso_original(self):
        caso, param = cargar_configuracion(ARCHIVO)
        self.assertEqual(caso.hora_salida, 8 * 60)
        self.assertEqual(caso.hora_limite, 12 * 60)
        self.assertEqual([r.vehiculo_id for r in caso.rutas], ["V1", "V2"])
        self.assertEqual(caso.entregas_por_dia, 12)
        self.assertEqual(caso.costo_fijo_diario, 120)
        self.assertEqual(param, ParametrosEjecucion(10000, 2026, 2, 100))

    def test_archivo_ausente(self):
        with self.assertRaisesRegex(ErrorConfiguracion, "No se encontró"):
            cargar_configuracion(RAIZ / "no_existe.json")

    def test_json_mal_formado(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "malo.json"
            ruta.write_text("{ \"rutas\": [ ", encoding="utf-8")
            with self.assertRaisesRegex(ErrorConfiguracion, "JSON mal formado"):
                cargar_configuracion(ruta)


class PruebaValidacion(unittest.TestCase):
    def verificar_error(self, modificar, patron):
        datos = copy.deepcopy(datos_originales())
        modificar(datos)
        with self.assertRaisesRegex(ErrorConfiguracion, patron):
            construir_configuracion(datos)

    def test_campo_faltante(self):
        self.verificar_error(lambda d: d.pop("hora_limite"), "hora_limite")

    def test_hora_invalida(self):
        self.verificar_error(lambda d: d.update(hora_salida="8h"), "Hora inválida")

    def test_probabilidad_fuera_de_rango(self):
        self.verificar_error(lambda d: d.update(probabilidad_incidente=1.5), "entre 0 y 1")

    def test_rango_de_viaje_invertido(self):
        def cambiar(d):
            d["rutas"][0]["paradas"][0]["viaje_min_minutos"] = 30
        self.verificar_error(cambiar, "Rango inválido")

    def test_tramos_desencadenados(self):
        def cambiar(d):
            d["rutas"][1]["paradas"][2]["origen_id"] = "R01"
        self.verificar_error(cambiar, "parte de")

    def test_ruta_sin_paradas(self):
        self.verificar_error(lambda d: d["rutas"][0].update(paradas=[]), "al menos una parada")

    def test_booleano_no_es_entero(self):
        self.verificar_error(lambda d: d.update(dias=True), "entero")

    def test_parametros_de_ejecucion(self):
        for kwargs in ({"dias": 0}, {"semilla": -1}, {"trabajadores": 0}, {"tamano_lote": 0}):
            base = {"dias": 10, "semilla": 0, "trabajadores": 1, "tamano_lote": 1}
            base.update(kwargs)
            with self.subTest(kwargs=kwargs), self.assertRaises(ErrorConfiguracion):
                ParametrosEjecucion(**base)

    def test_con_incidentes(self):
        caso, _ = cargar_configuracion(ARCHIVO)
        self.assertEqual(caso.con_incidentes(0, 0).probabilidad_incidente, 0.0)
        with self.assertRaises(ErrorConfiguracion):
            caso.con_incidentes(-0.1, 20)
        with self.assertRaises(ErrorConfiguracion):
            caso.con_incidentes(0.5, -1)


class PruebaHoras(unittest.TestCase):
    def test_conversion(self):
        self.assertEqual(hora_a_minutos("12:00"), 720)
        self.assertEqual(minutos_a_hora(755), "12:35")


if __name__ == "__main__":
    unittest.main()
