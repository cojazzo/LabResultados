"""
Conexión en línea con analizadores (UC-1000).

- POST /api/integraciones/uc1000        lo llama el listener; guarda la lectura en la bandeja (no carga resultados).
- GET  /api/equipos/lecturas            bandeja para el personal.
- POST /api/equipos/lecturas/{id}/aplicar   una persona la aplica al paciente (o la reasigna).
- POST /api/equipos/lecturas/{id}/rechazar
"""

import hmac
import json
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.core.security import get_current_user
from app.database import get_db
from app.models import LecturaEquipo, User
from app.services.uc1000_host import ESTADOS_APLICABLES, aplicar_lectura, registrar_lectura, reintentar_sin_asignar

router_entrada = APIRouter(prefix="/integraciones/uc1000", tags=["Equipos en línea"])
router = APIRouter(prefix="/equipos", tags=["Equipos en línea"])


def _autorizar_listener(x_uc1000_token: Optional[str], authorization: Optional[str]) -> None:
    s = get_settings()
    candidatos = [t for t in (s.UC1000_TOKEN, s.SYSTEM_API_KEY) if t]
    for recibido in (x_uc1000_token, authorization):
        if recibido and any(hmac.compare_digest(recibido, t) for t in candidatos):
            return
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token del equipo inválido")


class MensajeEquipo(BaseModel):
    crudo: str = Field(min_length=1, max_length=4000, description="Texto entre STX y ETX, sin modificar")
    equipo: str = Field(default="UC-1000", max_length=60)

    model_config = {"extra": "ignore"}  # el listener puede mandar campos decodificados; manda el backend


@router_entrada.post("")
async def recibir_uc1000(
    payload: MensajeEquipo,
    db: AsyncSession = Depends(get_db),
    x_uc1000_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
):
    """
    Recibe un mensaje del UC-1000 desde el listener. Idempotente: un reenvío del mismo resultado responde 200
    sin duplicar. Solo responde 2xx cuando la lectura quedó guardada (si no, el listener reintenta).
    """
    _autorizar_listener(x_uc1000_token, authorization)
    lectura, duplicado = await registrar_lectura(db, payload.crudo, payload.equipo)
    await db.commit()
    return {"id": lectura.id, "estado": lectura.estado, "duplicado": duplicado}


def _a_dict(l: LecturaEquipo) -> dict:
    datos = json.loads(l.resultados) if l.resultados else {}
    p = l.paciente
    return {
        "id": l.id, "equipo": l.equipo, "id_muestra": l.id_muestra, "serie": l.serie,
        "consecutivo": l.consecutivo, "codigo": l.codigo, "tira": l.tira,
        "medido_en": l.medido_en.isoformat() if l.medido_en else None,
        "recibido_en": l.recibido_en.isoformat() if l.recibido_en else None,
        "parametros": datos.get("parametros", {}), "marcas": l.marcas or 0,
        "estado": l.estado, "mensaje": l.mensaje, "crudo": l.crudo, "lote_id": l.lote_id,
        "revisado_en": l.revisado_en.isoformat() if l.revisado_en else None,
        "paciente": None if p is None else {
            "id": p.id, "identificacion": p.identificacion,
            "nombre": " ".join(x for x in (p.nombre, p.apellido, p.apellido_materno) if x),
            "folio_tamiz": p.folio_tamiz,
        },
    }


@router.get("/lecturas")
async def listar_lecturas(
    estado: Optional[str] = Query(None, description="pendiente, sin_asignar, control, error, aplicada, rechazada"),
    buscar: Optional[str] = Query(None, max_length=40),
    limite: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    # Paciente o petición registrados después de que llegó la tira (Excel del Vitros, alta, vínculo manual)
    if await reintentar_sin_asignar(db):
        await db.commit()

    q = select(LecturaEquipo).options(selectinload(LecturaEquipo.paciente))
    if estado:
        q = q.where(LecturaEquipo.estado == estado)
    if buscar:
        q = q.where(LecturaEquipo.id_muestra.ilike(f"%{buscar.strip().replace('-', '')}%"))
    q = q.order_by(LecturaEquipo.id.desc()).limit(limite)
    lecturas = (await db.execute(q)).scalars().all()

    conteos = dict((await db.execute(
        select(LecturaEquipo.estado, func.count()).group_by(LecturaEquipo.estado))).all())
    return {"lecturas": [_a_dict(l) for l in lecturas], "conteos": conteos}


async def _obtener(db: AsyncSession, lectura_id: int) -> LecturaEquipo:
    l = (await db.execute(select(LecturaEquipo).options(selectinload(LecturaEquipo.paciente))
                          .where(LecturaEquipo.id == lectura_id))).scalar_one_or_none()
    if not l:
        raise HTTPException(status_code=404, detail="Lectura no encontrada")
    return l


class AplicarRequest(BaseModel):
    identificacion: Optional[str] = Field(None, max_length=60,
                                          description="CURP, folio o ID del equipo para asignar/reasignar")


@router.post("/lecturas/{lectura_id}/aplicar")
async def aplicar(
    lectura_id: int,
    payload: AplicarRequest = AplicarRequest(),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Aplica la lectura al paciente (como una fila del CSV del UC-1000). Solo una persona puede hacerlo."""
    lectura = await _obtener(db, lectura_id)
    out = await aplicar_lectura(db, lectura, user, payload.identificacion or None)
    if not out["ok"]:
        await db.rollback()
        raise HTTPException(status_code=422, detail=out["mensaje"])
    await db.commit()
    lectura = await _obtener(db, lectura_id)
    return {**out, "lectura": _a_dict(lectura)}


class RechazarRequest(BaseModel):
    motivo: str = Field(min_length=3, max_length=300)


@router.post("/lecturas/{lectura_id}/rechazar")
async def rechazar(
    lectura_id: int,
    payload: RechazarRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Descarta la lectura para uso clínico (queda guardada para auditoría y se puede aplicar después)."""
    lectura = await _obtener(db, lectura_id)
    if lectura.estado not in ESTADOS_APLICABLES + ("error",):
        raise HTTPException(status_code=422, detail=f"Una lectura en estado '{lectura.estado}' no se puede rechazar.")
    lectura.estado = "rechazada"
    lectura.mensaje = payload.motivo.strip()
    lectura.revisado_por = user.id
    lectura.revisado_en = datetime.now().astimezone()
    await db.commit()
    return _a_dict(await _obtener(db, lectura_id))
