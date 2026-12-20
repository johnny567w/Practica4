"""Elementos comunes a los modos de ejecución: lotes, estados y resumen."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from .configuracion import ConfiguracionCaso, ParametrosEjecucion
from .indicadores import Indicadores
from .simulacion import AcumuladorResultados


@dataclass(frozen=True)
class Lote:
    """Rango de identificadores de día ``inicio .. fin-1``."""

    id_lote: int
    inicio: int
    fin: int

    @property
    def cantidad(self) -> int:
        return self.fin - self.inicio


def dividir_en_lotes(dias: int, tamano_lote: int) -> list[Lote]:
    """Divide ``0 .. dias-1`` en lotes; el último puede tener menos días."""
    if dias < 1 or tamano_lote < 1:
        raise ValueError("días y tamaño de lote deben ser ≥ 1")
    return [Lote(i, inicio, min(inicio + tamano_lote, dias))
            for i, inicio in enumerate(range(0, dias, tamano_lote))]


class EstadoEjecucion(str, Enum):
    PREPARADA = "preparada"
    EJECUTANDO = "ejecutando"
    CANCELANDO = "cancelando"
    COMPLETADA = "completada"
    CANCELADA = "cancelada"
    FALLIDA = "fallida"

    @property
    def es_final(self) -> bool:
        return self in (EstadoEjecucion.COMPLETADA, EstadoEjecucion.CANCELADA,
                        EstadoEjecucion.FALLIDA)


@dataclass
class ResumenEjecucion:
    """Resultado consolidado de una ejecución (secuencial o multiproceso)."""

    modo: str
    trabajadores: int | None          # None: no aplica (secuencial)
    parametros: ParametrosEjecucion
    probabilidad: float
    demora: int
    estado: EstadoEjecucion
    acumulador: AcumuladorResultados
    segundos: float | None
    pids: dict[int, int] = field(default_factory=dict)
    codigos_salida: dict[int, int | None] = field(default_factory=dict)
    errores: list[str] = field(default_factory=list)

    @property
    def dias_solicitados(self) -> int:
        return self.parametros.dias

    @property
    def dias_completados(self) -> int:
        return self.acumulador.dias_completados

    @property
    def completa(self) -> bool:
        return self.estado is EstadoEjecucion.COMPLETADA

    def indicadores(self, caso: ConfiguracionCaso) -> Indicadores:
        return Indicadores.calcular(self.acumulador, caso)
