"""Validación 7.4: probabilidades 0 y 1, cancelación, errores, entrada inválida
y cierre de la aplicación con trabajadores activos.

Al final de cada prueba con procesos se comprueba con
``multiprocessing.active_children()`` que no queden trabajadores vivos.
"""
import multiprocessing as mp
import time
import tkinter as tk
import unittest
from dataclasses import replace
from pathlib import Path

from distribucion.configuracion import ErrorConfiguracion, cargar_configuracion
from distribucion.ejecucion import EstadoEjecucion
from distribucion.multiproceso import CoordinadorMultiproceso
from distribucion.secuencial import EjecutorSecuencial

RAIZ = Path(__file__).resolve().parent.parent
JSON = RAIZ / "caso_distribucion.json"


def cargar(**cambios):
    caso, param = cargar_configuracion(JSON)
    return caso, replace(param, **cambios)


class BaseProcesos(unittest.TestCase):
    def tearDown(self):
        vivos = mp.active_children()        # también recoge procesos ya terminados
        self.assertEqual(vivos, [], f"Quedaron procesos vivos: {vivos}")


class PruebaProbabilidadesExtremas(BaseProcesos):
    def ejecutar_ambos(self, probabilidad):
        caso, param = cargar(dias=400, tamano_lote=50, trabajadores=2)
        caso = caso.con_incidentes(probabilidad, 20)
        sec = EjecutorSecuencial(caso, param).ejecutar()
        par = CoordinadorMultiproceso(caso, param).ejecutar()
        self.assertEqual(par.estado, EstadoEjecucion.COMPLETADA, par.errores)
        self.assertEqual(sec.acumulador.como_tupla(), par.acumulador.como_tupla())
        return sec

    def test_probabilidad_cero(self):
        res = self.ejecutar_ambos(0)
        # Sin incidentes el peor caso de V2 es 30+25+20+25+20+25 + 6×20 = 265 min → 12:25,
        # así que puede haber tardías, pero nunca más que con probabilidad 1.
        self.assertEqual(res.dias_completados, 400)

    def test_probabilidad_uno(self):
        res = self.ejecutar_ambos(1)
        res_cero = self.ejecutar_ambos(0)
        self.assertGreater(res.acumulador.entregas_tardias, res_cero.acumulador.entregas_tardias)
        self.assertEqual(res.acumulador.suma_costos,
                         120 * 400 + 15 * res.acumulador.entregas_tardias)


class PruebaCancelacion(BaseProcesos):
    def test_cancelar_durante_la_ejecucion(self):
        caso, param = cargar(dias=500_000, tamano_lote=100, trabajadores=2)
        coord = CoordinadorMultiproceso(caso, param)
        coord.iniciar()
        inicio = time.perf_counter()
        while coord.dias_completados < 2000 and time.perf_counter() - inicio < 30:
            coord.sondear(espera=0.05)
        coord.cancelar()
        while not coord.sondear(espera=0.05):
            pass
        res = coord.resumen()
        self.assertEqual(res.estado, EstadoEjecucion.CANCELADA)
        self.assertGreater(res.dias_completados, 0)
        self.assertLess(res.dias_completados, 500_000)
        self.assertEqual(res.acumulador.entregas_totales, 12 * res.dias_completados)
        self.assertTrue(all(c == 0 for c in res.codigos_salida.values()), res.codigos_salida)
        self.assertEqual(coord.procesos_vivos(), [])
        # Con días recuperados los indicadores se calculan (no «sin datos»).
        self.assertIsNotNone(res.indicadores(caso).porcentaje_entregas_puntuales)

    def test_cancelar_antes_de_recibir_resultados(self):
        caso, param = cargar(dias=100_000, trabajadores=2)
        coord = CoordinadorMultiproceso(caso, param)
        coord.iniciar()
        coord.cancelar()
        while not coord.sondear(espera=0.05):
            pass
        self.assertEqual(coord.resumen().estado, EstadoEjecucion.CANCELADA)


class PruebaErroresDeTrabajadores(BaseProcesos):
    def test_excepcion_en_trabajador_se_informa(self):
        caso, param = cargar(dias=1000, trabajadores=2)
        # Rango de descarga inválido sin pasar por la validación: randint falla
        # dentro del trabajador.
        caso_roto = replace(caso, descarga_min=20, descarga_max=10)
        res = CoordinadorMultiproceso(caso_roto, param).ejecutar()
        self.assertEqual(res.estado, EstadoEjecucion.FALLIDA)
        self.assertTrue(any("ValueError" in e for e in res.errores), res.errores)
        self.assertNotEqual(res.dias_completados, 1000)

    def test_salida_inesperada_se_detecta(self):
        caso, param = cargar(dias=500_000, trabajadores=2)
        coord = CoordinadorMultiproceso(caso, param)
        coord.iniciar()
        while len(coord.pids) < 2:
            coord.sondear(espera=0.05)
        coord._procesos[0].kill()              # simula una caída del proceso
        while not coord.sondear(espera=0.05):
            pass
        res = coord.resumen()
        self.assertEqual(res.estado, EstadoEjecucion.FALLIDA)
        self.assertTrue(any("inesperadamente" in e for e in res.errores), res.errores)


class PruebaGUI(BaseProcesos):
    def setUp(self):
        try:
            self.raiz = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk no disponible: {exc}")
        from distribucion import gui
        self.gui = gui
        self.errores = []
        self._original = gui.messagebox.showerror
        gui.messagebox.showerror = lambda titulo, mensaje, **k: self.errores.append(mensaje)
        self.app = gui.AplicacionDistribucion(self.raiz, JSON)

    def tearDown(self):
        self.gui.messagebox.showerror = self._original
        try:
            self.raiz.destroy()
        except tk.TclError:
            pass
        super().tearDown()

    def test_entrada_invalida_no_inicia(self):
        casos = {"dias": "0", "semilla": "-3", "lote": "diez", "probabilidad": "2",
                 "demora": "1.5", "trabajadores": "0"}
        for campo, valor in casos.items():
            with self.subTest(campo=campo):
                correcto = self.app.formulario.variables[campo].get()
                self.app.formulario.variables[campo].set(valor)
                with self.assertRaises(ErrorConfiguracion):
                    self.app.formulario.leer(usa_trabajadores=True)
                self.app._ejecutar_multiproceso()
                self.assertIsNone(self.app._ejecutor)
                self.app.formulario.variables[campo].set(correcto)
        self.assertEqual(len(self.errores), len(casos))

    def test_json_ausente_se_informa(self):
        self.app.ruta_json = RAIZ / "no_existe.json"
        self.app._ejecutar_secuencial()
        self.assertIsNone(self.app._ejecutor)
        self.assertTrue(any("No se encontró" in e for e in self.errores))

    def test_multiproceso_en_gui_y_comparacion(self):
        self.app.formulario.variables["dias"].set("2000")
        terminado = []
        self.raiz.after(10, self.app._ejecutar_secuencial)
        def lanzar_paralelo():
            if self.app._ejecutor is None:
                self.app._ejecutar_multiproceso()
                vigilar()
            else:
                self.raiz.after(20, lanzar_paralelo)
        def vigilar():
            if self.app._ejecutor is None:
                terminado.append(True)
                self.raiz.quit()
            else:
                self.raiz.after(20, vigilar)
        self.raiz.after(30, lanzar_paralelo)
        self.raiz.after(30_000, self.raiz.quit)          # tope de seguridad
        self.raiz.mainloop()
        self.assertTrue(terminado)
        self.assertEqual([r.estado for r in self.app.historial],
                         [EstadoEjecucion.COMPLETADA, EstadoEjecucion.COMPLETADA])
        self.assertIn("Resultados idénticos: sí", self.app.comparacion.texto.get())

    def test_cerrar_ventana_con_trabajadores_activos(self):
        self.app.formulario.variables["dias"].set("500000")
        coordinadores = []
        def iniciar():
            self.app._ejecutar_multiproceso()
            coordinadores.append(self.app._ejecutor)
        self.raiz.after(10, iniciar)
        self.raiz.after(1500, self.app._al_cerrar)     # como si se pulsara la X
        self.raiz.after(30_000, self.raiz.quit)        # tope de seguridad
        self.raiz.mainloop()                           # termina al destruirse la ventana
        coord = coordinadores[0]
        self.assertEqual(coord.estado, EstadoEjecucion.CANCELADA, coord.resumen().errores)
        self.assertEqual(coord.procesos_vivos(), [])
        self.assertTrue(all(c == 0 for c in coord.resumen().codigos_salida.values()))
        with self.assertRaises(tk.TclError):            # la ventana ya no existe
            self.raiz.winfo_exists()


if __name__ == "__main__":
    unittest.main()
