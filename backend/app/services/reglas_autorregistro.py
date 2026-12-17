"""
Reglas del autorregistro público que el laboratorio ajusta desde el panel (Citas → Horarios):

- cupo diario normal y días hábiles mínimos de anticipación (tabla agenda_parametros);
- periodos especiales con otro cupo (agenda_cupos_especiales), p. ej. una campaña con más lugares o
  vacaciones con 0 (sin registro en línea esos días).

Si nunca se han guardado, rigen los valores de configuración (PUBLICO_CUPO_DIARIO, PUBLICO_DIAS_HABILES_MIN).
"""
from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import AgendaParametro, CupoEspecial

CLAVE_CUPO = "publico_cupo_diario"
CLAVE_DIAS_MIN = "publico_dias_habiles_min"


@dataclass
class ReglasAutorregistro:
    cupo_diario: int
    dias_habiles_min: int
    periodos: List[CupoEspecial] = field(default_factory=list)

    def periodo_de(self, d: date) -> Optional[CupoEspecial]:
        return next((p for p in self.periodos if p.fecha_inicio <= d <= p.fecha_fin), None)

    def cupo_de(self, d: date) -> int:
        p = self.periodo_de(d)
        return p.cupo_diario if p else self.cupo_diario


async def cargar_reglas(db: AsyncSession) -> ReglasAutorregistro:
    s = get_settings()
    params = {p.clave: p.valor for p in (await db.execute(select(AgendaParametro))).scalars().all()}

    def entero(clave, defecto):
        try:
            return int(params[clave])
        except (KeyError, ValueError):
            return defecto

    periodos = (await db.execute(select(CupoEspecial).order_by(CupoEspecial.fecha_inicio))).scalars().all()
    return ReglasAutorregistro(entero(CLAVE_CUPO, s.PUBLICO_CUPO_DIARIO),
                               entero(CLAVE_DIAS_MIN, s.PUBLICO_DIAS_HABILES_MIN), list(periodos))
