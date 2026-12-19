"""Carga, validación y representación de la configuración del caso.

Las rutas, horarios, costos y rangos de viaje/descarga se leen siempre desde el
JSON; no se duplican como constantes en la lógica. Todas las clases son
inmutables y serializables (pickle), por lo que pueden enviarse a procesos
trabajadores creados con el contexto ``spawn``.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any


class ErrorConfiguracion(ValueError):
    """Error comprensible para el usuario al cargar o validar la configuración."""


# --------------------------------------------------------------------------
# Utilidades de hora (minutos desde medianoche)
# --------------------------------------------------------------------------
def hora_a_minutos(texto: str) -> int:
    """Convierte ``"HH:MM"`` a minutos desde medianoche."""
    if not isinstance(texto, str):
        raise ErrorConfiguracion(f"La hora debe ser texto 'HH:MM', se recibió {texto!r}.")
    partes = texto.strip().split(":")
    if len(partes) != 2 or not all(p.isdigit() for p in partes):
        raise ErrorConfiguracion(f"Hora inválida {texto!r}; formato esperado 'HH:MM'.")
    horas, minutos = int(partes[0]), int(partes[1])
    if not (0 <= horas <= 23 and 0 <= minutos <= 59):
        raise ErrorConfiguracion(f"Hora fuera de rango: {texto!r}.")
    return horas * 60 + minutos


def minutos_a_hora(minutos: int) -> str:
    """Convierte minutos desde medianoche a ``"HH:MM"`` (puede pasar de 24 h)."""
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


# --------------------------------------------------------------------------
# Modelo de configuración
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Tramo:
    """Una parada de la ruta: viaje desde ``origen_id`` hasta ``cliente_id``."""

    cliente_id: str
    origen_id: str
    viaje_min: int
    viaje_max: int


@dataclass(frozen=True)
class Ruta:
    """Secuencia ordenada de paradas que atiende un vehículo."""

    vehiculo_id: str
    paradas: tuple[Tramo, ...]


@dataclass(frozen=True)
class ConfiguracionCaso:
    """Datos fijos del caso (salvo probabilidad y demora, ajustables en la GUI)."""

    descripcion: str
    hora_salida: int          # minutos desde medianoche
    hora_limite: int          # minutos desde medianoche, límite inclusivo
    descarga_min: int
    descarga_max: int
    probabilidad_incidente: float
    demora_incidente: int
    costo_vehiculo: int | float
    penalizacion_tardia: int | float
    meta_jornadas_puntuales: float
    rutas: tuple[Ruta, ...]

    @property
    def entregas_por_dia(self) -> int:
        return sum(len(r.paradas) for r in self.rutas)

    @property
    def costo_fijo_diario(self) -> int | float:
        return self.costo_vehiculo * len(self.rutas)

    def con_incidentes(self, probabilidad: float, demora: int) -> "ConfiguracionCaso":
        """Devuelve una copia con otra probabilidad y demora de incidente."""
        _validar_probabilidad(probabilidad, "probabilidad de incidente")
        _validar_entero(demora, "demora por incidente", minimo=0)
        return replace(self, probabilidad_incidente=float(probabilidad), demora_incidente=demora)


@dataclass(frozen=True)
class ParametrosEjecucion:
    """Parámetros de una ejecución (modificables desde la GUI)."""

    dias: int
    semilla: int
    trabajadores: int
    tamano_lote: int

    def __post_init__(self) -> None:
        _validar_entero(self.dias, "días", minimo=1)
        _validar_entero(self.semilla, "semilla", minimo=0)
        _validar_entero(self.trabajadores, "trabajadores", minimo=1)
        _validar_entero(self.tamano_lote, "tamaño de lote", minimo=1)


# --------------------------------------------------------------------------
# Validaciones
# --------------------------------------------------------------------------
def _es_entero(valor: Any) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _es_numero(valor: Any) -> bool:
    return (isinstance(valor, (int, float)) and not isinstance(valor, bool)
            and math.isfinite(valor))


def _validar_entero(valor: Any, nombre: str, minimo: int | None = None) -> int:
    if not _es_entero(valor):
        raise ErrorConfiguracion(f"'{nombre}' debe ser un entero, se recibió {valor!r}.")
    if minimo is not None and valor < minimo:
        raise ErrorConfiguracion(f"'{nombre}' debe ser ≥ {minimo}, se recibió {valor}.")
    return valor


def _validar_numero(valor: Any, nombre: str, minimo: float | None = None) -> float:
    if not _es_numero(valor):
        raise ErrorConfiguracion(f"'{nombre}' debe ser numérico, se recibió {valor!r}.")
    if minimo is not None and valor < minimo:
        raise ErrorConfiguracion(f"'{nombre}' debe ser ≥ {minimo}, se recibió {valor}.")
    return valor


def _validar_probabilidad(valor: Any, nombre: str) -> float:
    _validar_numero(valor, nombre)
    if not 0 <= valor <= 1:
        raise ErrorConfiguracion(f"'{nombre}' debe estar entre 0 y 1, se recibió {valor}.")
    return float(valor)


def _validar_rango(minimo: int, maximo: int, nombre: str) -> None:
    if minimo > maximo:
        raise ErrorConfiguracion(f"Rango inválido en {nombre}: mínimo {minimo} > máximo {maximo}.")


def _campo(datos: dict, clave: str, contexto: str) -> Any:
    if clave not in datos:
        raise ErrorConfiguracion(f"Falta el campo '{clave}' en {contexto}.")
    return datos[clave]


def _leer_tramo(datos: Any, contexto: str) -> Tramo:
    if not isinstance(datos, dict):
        raise ErrorConfiguracion(f"{contexto} debe ser un objeto JSON.")
    cliente = _campo(datos, "cliente_id", contexto)
    origen = _campo(datos, "origen_id", contexto)
    if not isinstance(cliente, str) or not cliente.strip():
        raise ErrorConfiguracion(f"'cliente_id' inválido en {contexto}.")
    if not isinstance(origen, str) or not origen.strip():
        raise ErrorConfiguracion(f"'origen_id' inválido en {contexto}.")
    vmin = _validar_entero(_campo(datos, "viaje_min_minutos", contexto),
                           f"viaje_min_minutos ({contexto})", minimo=0)
    vmax = _validar_entero(_campo(datos, "viaje_max_minutos", contexto),
                           f"viaje_max_minutos ({contexto})", minimo=0)
    _validar_rango(vmin, vmax, contexto)
    return Tramo(cliente, origen, vmin, vmax)


def _leer_ruta(datos: Any, indice: int) -> Ruta:
    contexto = f"rutas[{indice}]"
    if not isinstance(datos, dict):
        raise ErrorConfiguracion(f"{contexto} debe ser un objeto JSON.")
    vehiculo = _campo(datos, "vehiculo_id", contexto)
    if not isinstance(vehiculo, str) or not vehiculo.strip():
        raise ErrorConfiguracion(f"'vehiculo_id' inválido en {contexto}.")
    paradas_json = _campo(datos, "paradas", contexto)
    if not isinstance(paradas_json, list) or not paradas_json:
        raise ErrorConfiguracion(f"La ruta {vehiculo} debe tener al menos una parada.")
    paradas = tuple(_leer_tramo(p, f"ruta {vehiculo}, parada {i + 1}")
                    for i, p in enumerate(paradas_json))
    # Cada tramo debe partir del cliente anterior (el primero, del depósito).
    for anterior, actual in zip(paradas, paradas[1:]):
        if actual.origen_id != anterior.cliente_id:
            raise ErrorConfiguracion(
                f"Ruta {vehiculo}: el tramo hacia {actual.cliente_id} parte de "
                f"{actual.origen_id}, pero la parada anterior es {anterior.cliente_id}.")
    return Ruta(vehiculo, paradas)


def construir_configuracion(datos: Any) -> tuple[ConfiguracionCaso, ParametrosEjecucion]:
    """Valida un diccionario ya decodificado y construye la configuración."""
    if not isinstance(datos, dict):
        raise ErrorConfiguracion("La raíz del JSON debe ser un objeto.")
    raiz = "la raíz del JSON"

    salida = hora_a_minutos(_campo(datos, "hora_salida", raiz))
    limite = hora_a_minutos(_campo(datos, "hora_limite", raiz))
    if limite < salida:
        raise ErrorConfiguracion("La hora límite no puede ser anterior a la hora de salida.")

    dmin = _validar_entero(_campo(datos, "descarga_min_minutos", raiz), "descarga_min_minutos", 0)
    dmax = _validar_entero(_campo(datos, "descarga_max_minutos", raiz), "descarga_max_minutos", 0)
    _validar_rango(dmin, dmax, "descarga")

    probabilidad = _validar_probabilidad(_campo(datos, "probabilidad_incidente", raiz),
                                         "probabilidad_incidente")
    demora = _validar_entero(_campo(datos, "demora_incidente_minutos", raiz),
                             "demora_incidente_minutos", 0)
    costo = _validar_numero(_campo(datos, "costo_vehiculo_usd", raiz), "costo_vehiculo_usd", 0)
    penal = _validar_numero(_campo(datos, "penalizacion_entrega_tardia_usd", raiz),
                            "penalizacion_entrega_tardia_usd", 0)
    meta = _validar_probabilidad(_campo(datos, "meta_jornadas_puntuales", raiz),
                                 "meta_jornadas_puntuales")

    rutas_json = _campo(datos, "rutas", raiz)
    if not isinstance(rutas_json, list) or not rutas_json:
        raise ErrorConfiguracion("'rutas' debe ser una lista con al menos una ruta.")
    rutas = tuple(_leer_ruta(r, i) for i, r in enumerate(rutas_json))

    vehiculos = [r.vehiculo_id for r in rutas]
    if len(set(vehiculos)) != len(vehiculos):
        raise ErrorConfiguracion("Hay identificadores de vehículo repetidos.")
    clientes = [p.cliente_id for r in rutas for p in r.paradas]
    if len(set(clientes)) != len(clientes):
        raise ErrorConfiguracion("Hay clientes repetidos entre las rutas.")

    descripcion = datos.get("descripcion", "")
    caso = ConfiguracionCaso(
        descripcion=str(descripcion),
        hora_salida=salida,
        hora_limite=limite,
        descarga_min=dmin,
        descarga_max=dmax,
        probabilidad_incidente=probabilidad,
        demora_incidente=demora,
        costo_vehiculo=costo,
        penalizacion_tardia=penal,
        meta_jornadas_puntuales=meta,
        rutas=rutas,
    )
    parametros = ParametrosEjecucion(
        dias=_campo(datos, "dias", raiz),
        semilla=_campo(datos, "semilla_base", raiz),
        trabajadores=_campo(datos, "trabajadores", raiz),
        tamano_lote=_campo(datos, "tamano_lote", raiz),
    )
    return caso, parametros


def cargar_configuracion(ruta: str | Path) -> tuple[ConfiguracionCaso, ParametrosEjecucion]:
    """Lee el archivo JSON y devuelve el caso y los parámetros iniciales."""
    ruta = Path(ruta)
    if not ruta.is_file():
        raise ErrorConfiguracion(f"No se encontró el archivo de configuración: {ruta}")
    try:
        texto = ruta.read_text(encoding="utf-8")
    except OSError as exc:
        raise ErrorConfiguracion(f"No se pudo leer {ruta}: {exc}") from exc
    try:
        datos = json.loads(texto)
    except json.JSONDecodeError as exc:
        raise ErrorConfiguracion(
            f"JSON mal formado en {ruta.name} (línea {exc.lineno}, columna {exc.colno}): {exc.msg}"
        ) from exc
    return construir_configuracion(datos)
