"""Sede donde se toma la muestra según la hora de la cita (INAER temprano, laboratorio junto al CHMH después)."""
from datetime import time
from typing import Dict, List, Optional

from app.config import get_settings


def sedes() -> List[Dict]:
    s = get_settings()
    return [
        {"clave": "inaer", "nombre": s.SEDE_TEMPRANA_NOMBRE, "direccion": s.SEDE_TEMPRANA_DIRECCION,
         "maps_url": s.SEDE_TEMPRANA_MAPS, "desde": None, "hasta": s.SEDE_HORA_CAMBIO},
        {"clave": "laboratorio", "nombre": s.SEDE_LAB_NOMBRE, "direccion": s.LAB_ADDRESS,
         "maps_url": s.SEDE_LAB_MAPS, "desde": s.SEDE_HORA_CAMBIO, "hasta": None},
    ]


def sede_para(hora: Optional[time]) -> Optional[Dict]:
    """Sede de una cita; None si la cita no tiene hora (no se puede saber a dónde va)."""
    if hora is None:
        return None
    cambio = time.fromisoformat(get_settings().SEDE_HORA_CAMBIO)
    return sedes()[0] if hora < cambio else sedes()[1]
