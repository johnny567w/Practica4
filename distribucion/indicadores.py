"""Indicadores empresariales (sección 5) calculados a partir del acumulador global."""
from __future__ import annotations

from dataclasses import dataclass

from .configuracion import ConfiguracionCaso
from .simulacion import AcumuladorResultados

SIN_DATOS = "sin datos"


@dataclass(frozen=True)
class IndicadorRuta:
    vehiculo_id: str
    porcentaje_puntuales: float | None
    entregas_tardias: int


@dataclass(frozen=True)
class Indicadores:
    """Valores ``None`` significan «sin datos» (ningún día completado)."""

    dias_completados: int
    porcentaje_entregas_puntuales: float | None
    porcentaje_jornadas_puntuales: float | None
    retraso_promedio_entrega: float | None
    costo_promedio_diario: float | None
    por_ruta: tuple[IndicadorRuta, ...]
    meta: float
    cumple_meta: bool | None

    @classmethod
    def calcular(cls, acumulador: AcumuladorResultados,
                 caso: ConfiguracionCaso) -> "Indicadores":
        dias = acumulador.dias_completados
        meta = caso.meta_jornadas_puntuales
        if dias == 0:
            rutas = tuple(IndicadorRuta(r.vehiculo_id, None, 0) for r in caso.rutas)
            return cls(0, None, None, None, None, rutas, meta, None)

        entregas = caso.entregas_por_dia * dias
        pct_jornadas = 100.0 * acumulador.dias_puntuales / dias
        rutas = tuple(
            IndicadorRuta(
                ruta.vehiculo_id,
                100.0 * acumulador.puntuales_por_ruta[i] / (len(ruta.paradas) * dias),
                acumulador.tardias_por_ruta[i],
            )
            for i, ruta in enumerate(caso.rutas)
        )
        return cls(
            dias_completados=dias,
            porcentaje_entregas_puntuales=100.0 * acumulador.entregas_puntuales / entregas,
            porcentaje_jornadas_puntuales=pct_jornadas,
            retraso_promedio_entrega=acumulador.suma_retrasos / entregas,
            costo_promedio_diario=acumulador.suma_costos / dias,
            por_ruta=rutas,
            meta=meta,
            cumple_meta=pct_jornadas >= 100.0 * meta,
        )

    def ruta_con_mas_incumplimientos(self) -> str | None:
        if self.dias_completados == 0:
            return None
        return max(self.por_ruta, key=lambda r: r.entregas_tardias).vehiculo_id

    def como_texto(self) -> list[tuple[str, str]]:
        """Pares (indicador, valor formateado) para mostrar en GUI o consola."""
        def fmt(valor: float | None, sufijo: str = "", decimales: int = 2) -> str:
            return SIN_DATOS if valor is None else f"{valor:.{decimales}f}{sufijo}"

        filas = [
            ("Días completados", str(self.dias_completados)),
            ("Entregas puntuales", fmt(self.porcentaje_entregas_puntuales, " %")),
            ("Jornadas completamente puntuales", fmt(self.porcentaje_jornadas_puntuales, " %")),
            ("Retraso promedio por entrega", fmt(self.retraso_promedio_entrega, " min", 3)),
            ("Costo promedio diario", fmt(self.costo_promedio_diario, " USD")),
        ]
        for r in self.por_ruta:
            filas.append((f"Ruta {r.vehiculo_id}: puntuales / tardías",
                          f"{fmt(r.porcentaje_puntuales, ' %')} / {r.entregas_tardias}"))
        if self.cumple_meta is None:
            evaluacion = SIN_DATOS
        else:
            evaluacion = ("ALCANZA" if self.cumple_meta else "NO alcanza") + \
                f" la meta del {100 * self.meta:.0f} % (estimación bajo los supuestos del modelo)"
        filas.append(("Evaluación de la meta", evaluacion))
        return filas
