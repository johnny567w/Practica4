"""Simulación de una jornada y acumulación de resultados.

Este módulo no depende de la GUI ni de ``multiprocessing``: la misma lógica la
usan el ejecutor secuencial y los procesos trabajadores.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Callable, Iterator

from .configuracion import ConfiguracionCaso


@dataclass(frozen=True)
class EntregaSimulada:
    """Detalle de una entrega (se usa para pruebas y verificación manual)."""

    indice_ruta: int
    vehiculo_id: str
    cliente_id: str
    viaje: int
    incidente: bool
    descarga: int
    hora_fin: int        # minutos desde medianoche
    retraso: int         # minutos, 0 si es puntual

    @property
    def puntual(self) -> bool:
        return self.retraso == 0


@dataclass
class AcumuladorResultados:
    """Sumas enteras de un conjunto de jornadas (un lote o el total).

    Solo contiene enteros (salvo costos si el JSON los trae decimales), por lo
    que el resultado no depende del orden en que se fusionan los lotes.
    """

    num_rutas: int
    dias_completados: int = 0
    dias_puntuales: int = 0
    entregas_puntuales: int = 0
    entregas_tardias: int = 0
    suma_retrasos: int = 0
    suma_costos: int | float = 0
    puntuales_por_ruta: list[int] = field(default_factory=list)
    tardias_por_ruta: list[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.puntuales_por_ruta:
            self.puntuales_por_ruta = [0] * self.num_rutas
        if not self.tardias_por_ruta:
            self.tardias_por_ruta = [0] * self.num_rutas

    def fusionar(self, otro: "AcumuladorResultados") -> None:
        """Suma en este acumulador los valores de ``otro``."""
        if otro.num_rutas != self.num_rutas:
            raise ValueError("No se pueden fusionar acumuladores con distinto número de rutas.")
        self.dias_completados += otro.dias_completados
        self.dias_puntuales += otro.dias_puntuales
        self.entregas_puntuales += otro.entregas_puntuales
        self.entregas_tardias += otro.entregas_tardias
        self.suma_retrasos += otro.suma_retrasos
        self.suma_costos += otro.suma_costos
        for i in range(self.num_rutas):
            self.puntuales_por_ruta[i] += otro.puntuales_por_ruta[i]
            self.tardias_por_ruta[i] += otro.tardias_por_ruta[i]

    @property
    def entregas_totales(self) -> int:
        return self.entregas_puntuales + self.entregas_tardias

    def como_tupla(self) -> tuple:
        """Representación comparable exactamente (útil en pruebas)."""
        return (self.num_rutas, self.dias_completados, self.dias_puntuales,
                self.entregas_puntuales, self.entregas_tardias, self.suma_retrasos,
                self.suma_costos, tuple(self.puntuales_por_ruta), tuple(self.tardias_por_ruta))


# Tipo de la fábrica de generadores: recibe la semilla y devuelve un objeto con
# ``randint(a, b)`` y ``random()``. Por defecto ``random.Random``; las pruebas
# pueden inyectar un generador con valores controlados.
FabricaGenerador = Callable[[int], random.Random]


class SimuladorJornada:
    """Simula jornadas independientes a partir de su identificador.

    Para cada día ``id_dia`` crea ``random.Random(semilla_base + id_dia)``; la
    semilla depende solo del escenario, no del proceso, trabajador ni lote.
    """

    def __init__(self, caso: ConfiguracionCaso, semilla_base: int,
                 fabrica_generador: FabricaGenerador = random.Random) -> None:
        self.caso = caso
        self.semilla_base = semilla_base
        self._fabrica = fabrica_generador

    # -- núcleo único de la simulación ------------------------------------
    def _recorrer(self, id_dia: int) -> Iterator[EntregaSimulada]:
        caso = self.caso
        rng = self._fabrica(self.semilla_base + id_dia)
        randint, aleatorio = rng.randint, rng.random
        limite = caso.hora_limite
        prob, demora = caso.probabilidad_incidente, caso.demora_incidente
        dmin, dmax = caso.descarga_min, caso.descarga_max

        for indice, ruta in enumerate(caso.rutas):          # V1 y luego V2
            reloj = caso.hora_salida                          # cada vehículo sale a las 08:00
            for tramo in ruta.paradas:                        # orden del JSON
                # Orden obligatorio de sorteos: viaje, incidente, descarga.
                viaje = randint(tramo.viaje_min, tramo.viaje_max)
                incidente = aleatorio() < prob
                descarga = randint(dmin, dmax)
                reloj += viaje + (demora if incidente else 0) + descarga
                yield EntregaSimulada(indice, ruta.vehiculo_id, tramo.cliente_id, viaje,
                                      incidente, descarga, reloj, max(0, reloj - limite))

    # -- interfaces públicas ----------------------------------------------
    def detalle(self, id_dia: int) -> list[EntregaSimulada]:
        """Lista de entregas de un día (para verificación y depuración)."""
        return list(self._recorrer(id_dia))

    def simular_en(self, id_dia: int, acumulador: AcumuladorResultados) -> None:
        """Simula el día ``id_dia`` y registra sus resultados en ``acumulador``."""
        tardias_dia = 0
        puntuales_ruta = acumulador.puntuales_por_ruta
        tardias_ruta = acumulador.tardias_por_ruta
        for entrega in self._recorrer(id_dia):
            if entrega.retraso == 0:
                puntuales_ruta[entrega.indice_ruta] += 1
            else:
                tardias_dia += 1
                tardias_ruta[entrega.indice_ruta] += 1
                acumulador.suma_retrasos += entrega.retraso
        entregas = self.caso.entregas_por_dia
        acumulador.dias_completados += 1
        acumulador.entregas_tardias += tardias_dia
        acumulador.entregas_puntuales += entregas - tardias_dia
        if tardias_dia == 0:
            acumulador.dias_puntuales += 1
        acumulador.suma_costos += self.costo_dia(tardias_dia)

    def costo_dia(self, entregas_tardias: int) -> int | float:
        """Costo diario = costo por vehículo × vehículos + penalización × tardías."""
        return self.caso.costo_fijo_diario + self.caso.penalizacion_tardia * entregas_tardias

    def nuevo_acumulador(self) -> AcumuladorResultados:
        return AcumuladorResultados(num_rutas=len(self.caso.rutas))

    def simular_rango(self, inicio: int, fin: int) -> AcumuladorResultados:
        """Simula los días ``inicio .. fin-1`` y devuelve su acumulador."""
        acumulador = self.nuevo_acumulador()
        for id_dia in range(inicio, fin):
            self.simular_en(id_dia, acumulador)
        return acumulador
