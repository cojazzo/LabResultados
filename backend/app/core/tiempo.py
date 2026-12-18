"""Fecha y hora del laboratorio.

El servidor (y el contenedor) corre en UTC, seis horas adelante de Aguascalientes: con `date.today()` el sistema
"cambiaba de día" a las 6 de la tarde. Todo cálculo de "hoy" (citas del día, anticipación del autorregistro, edades,
franjas que ya pasaron) debe usar estas funciones. Las marcas de tiempo que se guardan siguen su propia convención.
"""
from datetime import date, datetime, time
from functools import lru_cache
from zoneinfo import ZoneInfo

from app.config import get_settings


@lru_cache
def zona() -> ZoneInfo:
    return ZoneInfo(get_settings().ZONA_HORARIA)


def ahora() -> datetime:
    """Fecha y hora local del laboratorio, sin zona (para comparar con fechas y horas de la agenda)."""
    return datetime.now(zona()).replace(tzinfo=None)


def hoy() -> date:
    return ahora().date()


def hora_actual() -> time:
    return ahora().time()
