"""
Agenda de toma de muestra, registro de llegada, etiquetas y seguimiento de muestras.

- /agenda: franjas con cupo y disponibilidad por día.
- /citas: agendar, reprogramar, cancelar, registrar llegada (crea las muestras), etiquetas, cierre del día,
  recordatorios (para n8n) e indicadores.
- /muestras: escaneo (tomada / recibida), rechazo o pérdida, y seguimiento de lo que sigue abierto.
"""
import json
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import tiempo
from app.services.sedes import sede_para
from app.core.security import get_current_user, get_current_user_or_system
from app.database import get_db
from app.models import (AgendaFranja, AgendaParametro, Cita, CupoEspecial, Muestra, MuestraEvento, Paciente,
                        PreRegistro, User)
from app.services.citas import (
    ESTADOS_ABIERTOS, ESTUDIOS, HORAS_ALERTA, HORAS_ALERTA_SIN_TOMA, TIPOS_MUESTRA, actualizar_estado_cita, ahora,
    crear_muestras, estudios_de, generar_etiquetas_pdf, horas_desde, indicaciones_de, normalizar_estudios,
    registrar_evento, resultados_huerfanos, sincronizar_resultados,
)
from app.services.peticiones import normalizar_peticion, vincular_peticion
from app.services.identidad import curp_valida
from app.services.registro_paciente import aplicar_datos
from app.services.reglas_autorregistro import CLAVE_CUPO, CLAVE_DIAS_MIN, cargar_reglas
from app.utils.validators import nombre_completo_paciente

router_agenda = APIRouter(prefix="/agenda", tags=["Citas y agenda"])
router = APIRouter(prefix="/citas", tags=["Citas y agenda"])
router_muestras = APIRouter(prefix="/muestras", tags=["Seguimiento de muestras"])

DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]


def _solo_admin(user: User) -> None:
    if user.rol != "admin" and not user.is_superuser:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Solo un administrador puede cambiar la agenda")


def _peticion_valida(valor: Optional[str]) -> Optional[str]:
    if valor is None or not str(valor).strip():
        return None
    pet = normalizar_peticion(valor)
    if not pet:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="id_peticion: debe tener 8 dígitos (o 10 con el modificador del UC-1000)")
    return pet


# ── Esquemas ──────────────────────────────────────────────────────────────────

class FranjaIn(BaseModel):
    dia_semana: int = Field(ge=0, le=6)
    hora_inicio: time
    hora_fin: time
    cupo: int = Field(ge=0, le=500)
    activa: bool = True


class FranjaOut(FranjaIn):
    id: int


class MuestraOut(BaseModel):
    id: int
    codigo: Optional[str]
    tipo: str
    tipo_nombre: str
    estado: str
    tomada_at: Optional[datetime] = None
    recibida_at: Optional[datetime] = None
    resultado_at: Optional[datetime] = None
    motivo: Optional[str] = None


class CitaOut(BaseModel):
    id: int
    paciente_id: int
    paciente: str
    identificacion: str
    telefono: Optional[str] = None
    fecha: date
    hora: Optional[time] = None
    estado: str
    sin_cita: bool
    estudios: List[str]
    id_peticion: Optional[str] = None
    fecha_consulta: Optional[date] = None
    servicio: Optional[str] = None
    notas: Optional[str] = None
    llegada_at: Optional[datetime] = None
    recordatorio_enviado_at: Optional[datetime] = None
    canal: str = "recepcion"
    folio: Optional[str] = None
    datos_por_revisar: bool = False
    alerta_curp: List[str] = Field(default_factory=list, description="Partes del nombre que no cuadran con la CURP")
    muestras: List[MuestraOut] = []


class CitaCrear(BaseModel):
    paciente_id: int
    fecha: Optional[date] = Field(None, description="Obligatoria salvo sin_cita (entonces es hoy)")
    hora: Optional[time] = Field(None, description="Inicio de la franja")
    estudios: List[str] = Field(min_length=1, max_length=10)
    id_peticion: Optional[str] = Field(None, max_length=12)
    fecha_consulta: Optional[date] = None
    servicio: Optional[str] = Field(None, max_length=120)
    notas: Optional[str] = Field(None, max_length=1000)
    sin_cita: bool = Field(False, description="Llegó sin cita: no consume cupo")
    registrar_llegada: bool = Field(False, description="Registrar la llegada en el mismo paso (persona sin cita)")


class CitaActualizar(BaseModel):
    fecha: Optional[date] = None
    hora: Optional[time] = None
    estudios: Optional[List[str]] = Field(None, min_length=1, max_length=10)
    id_peticion: Optional[str] = Field(None, max_length=12)
    fecha_consulta: Optional[date] = None
    servicio: Optional[str] = Field(None, max_length=120)
    notas: Optional[str] = Field(None, max_length=1000)
    estado: Optional[Literal["cancelada", "no_asistio", "agendada"]] = None


class LlegadaIn(BaseModel):
    id_peticion: Optional[str] = Field(None, max_length=12)


class EscaneoIn(BaseModel):
    codigo: str = Field(min_length=1, max_length=40)
    accion: Literal["tomada", "recibida"]


class IncidenciaIn(BaseModel):
    tipo: Literal["rechazada", "perdida"]
    motivo: str = Field(min_length=3, max_length=500)
    nueva_cita: Optional[date] = Field(None, description="Reagendar a la persona en esta fecha")


# ── Utilidades ────────────────────────────────────────────────────────────────

def _muestra_out(m: Muestra) -> MuestraOut:
    return MuestraOut(
        id=m.id, codigo=m.codigo, tipo=m.tipo, tipo_nombre=TIPOS_MUESTRA.get(m.tipo, {}).get("nombre", m.tipo),
        estado=m.estado, tomada_at=m.tomada_at, recibida_at=m.recibida_at, resultado_at=m.resultado_at,
        motivo=m.motivo,
    )


def _alerta_curp(c: Cita) -> List[str]:
    if not c.preregistro or c.estado != "agendada":
        return []
    try:
        return json.loads(c.preregistro.datos).get("alerta_curp") or []
    except (ValueError, AttributeError):
        return []


def _cita_out(c: Cita) -> CitaOut:
    p = c.paciente
    return CitaOut(
        id=c.id, paciente_id=c.paciente_id, paciente=nombre_completo_paciente(p), identificacion=p.identificacion,
        telefono=p.whatsapp or p.telefono, fecha=c.fecha, hora=c.hora, estado=c.estado, sin_cita=bool(c.sin_cita),
        estudios=estudios_de(c), id_peticion=c.id_peticion, fecha_consulta=c.fecha_consulta, servicio=c.servicio,
        notas=c.notas, llegada_at=c.llegada_at, recordatorio_enviado_at=c.recordatorio_enviado_at,
        muestras=[_muestra_out(m) for m in c.muestras],
        canal=c.canal or "recepcion",
        folio=c.preregistro.folio if c.preregistro else None,
        datos_por_revisar=bool(c.preregistro and c.preregistro.estado == "por_revisar"),
        alerta_curp=_alerta_curp(c),
    )


async def _cargar_cita(db: AsyncSession, cita_id: int) -> Cita:
    cita = (await db.execute(
        select(Cita).where(Cita.id == cita_id)
        .options(selectinload(Cita.paciente), selectinload(Cita.muestras), selectinload(Cita.preregistro))
        .execution_options(populate_existing=True)
    )).scalar_one_or_none()
    if not cita:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Cita no encontrada")
    return cita


async def _franja_de(db: AsyncSession, fecha: date, hora: Optional[time]) -> Optional[AgendaFranja]:
    """Franja activa del día que contiene la hora. None si no hay agenda configurada para ese día."""
    franjas = (await db.execute(select(AgendaFranja).where(
        AgendaFranja.dia_semana == fecha.weekday(), AgendaFranja.activa.is_(True)))).scalars().all()
    if not franjas:
        return None
    if hora is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Elige el horario de la cita")
    for f in franjas:
        if f.hora_inicio <= hora < f.hora_fin:
            return f
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail=f"No hay horario de toma a las {hora.strftime('%H:%M')} ese día")


async def _ocupados(db: AsyncSession, fecha: date, franja: AgendaFranja, excluir_id: Optional[int] = None) -> int:
    q = select(func.count(Cita.id)).where(
        Cita.fecha == fecha, Cita.sin_cita.is_(False), Cita.estado != "cancelada",
        Cita.hora >= franja.hora_inicio, Cita.hora < franja.hora_fin)
    if excluir_id:
        q = q.where(Cita.id != excluir_id)
    return (await db.execute(q)).scalar() or 0


async def _validar_cupo(db: AsyncSession, fecha: date, hora: Optional[time], excluir_id: Optional[int] = None):
    """Devuelve la hora a guardar (inicio de la franja). 409 si la franja está llena."""
    franja = await _franja_de(db, fecha, hora)
    if franja is None:
        return hora
    if await _ocupados(db, fecha, franja, excluir_id) >= franja.cupo:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail=f"El horario de las {franja.hora_inicio.strftime('%H:%M')} ya está lleno")
    return franja.hora_inicio


async def _cita_activa(db: AsyncSession, paciente_id: int, excluir_id: Optional[int] = None) -> Optional[Cita]:
    """Cita pendiente de la persona: agendada de hoy en adelante, o con llegada y muestras sin tomar."""
    q = select(Cita).where(Cita.paciente_id == paciente_id, (
        ((Cita.estado == "agendada") & (Cita.fecha >= tiempo.hoy())) | (Cita.estado == "llego")))
    if excluir_id:
        q = q.where(Cita.id != excluir_id)
    return (await db.execute(q.limit(1))).scalar_one_or_none()


async def _registrar_llegada(db: AsyncSession, cita: Cita, id_peticion: Optional[str], usuario: User) -> None:
    if cita.estado not in ("agendada", "llego"):
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"La cita está {cita.estado.replace('_', ' ')}")
    if id_peticion:
        cita.id_peticion = id_peticion
    if cita.id_peticion:
        estado = await vincular_peticion(db, cita.id_peticion, cita.paciente, "cita")
        if estado == "conflicto":
            raise HTTPException(status.HTTP_409_CONFLICT,
                                detail=f"La petición {cita.id_peticion} ya está registrada a otra persona")
    if cita.estado == "agendada":
        cita.estado = "llego"
        cita.llegada_at = ahora()
        if cita.fecha != tiempo.hoy():   # llegó otro día del agendado: la toma es hoy
            cita.notas = ((cita.notas + "\n") if cita.notas else "") + f"Agendada para {cita.fecha.isoformat()}"
            cita.fecha = tiempo.hoy()
    await crear_muestras(db, cita, usuario.id)


# ── Agenda ────────────────────────────────────────────────────────────────────

@router_agenda.get("/franjas", response_model=List[FranjaOut])
async def listar_franjas(db: AsyncSession = Depends(get_db), _u: User = Depends(get_current_user)):
    filas = (await db.execute(select(AgendaFranja).order_by(AgendaFranja.dia_semana, AgendaFranja.hora_inicio)))
    return [FranjaOut(id=f.id, dia_semana=f.dia_semana, hora_inicio=f.hora_inicio, hora_fin=f.hora_fin,
                      cupo=f.cupo, activa=bool(f.activa)) for f in filas.scalars().all()]


@router_agenda.put("/franjas", response_model=List[FranjaOut])
async def guardar_franjas(franjas: List[FranjaIn], db: AsyncSession = Depends(get_db),
                          user: User = Depends(get_current_user)):
    """Reemplaza la configuración de la agenda. Las citas ya agendadas no se modifican."""
    _solo_admin(user)
    vistas = set()
    for f in franjas:
        if f.hora_fin <= f.hora_inicio:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail=f"{DIAS[f.dia_semana]} {f.hora_inicio}: la hora final debe ser posterior")
        if (f.dia_semana, f.hora_inicio) in vistas:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail=f"{DIAS[f.dia_semana]} {f.hora_inicio}: franja repetida")
        vistas.add((f.dia_semana, f.hora_inicio))
    for actual in (await db.execute(select(AgendaFranja))).scalars().all():
        await db.delete(actual)
    await db.flush()
    for f in franjas:
        db.add(AgendaFranja(**f.model_dump()))
    await db.commit()
    return await listar_franjas(db, user)


# ── Reglas del autorregistro en línea ──────────────────────────────────────────

class PeriodoCupo(BaseModel):
    fecha_inicio: date
    fecha_fin: date
    cupo_diario: int = Field(..., ge=0, le=500)
    motivo: Optional[str] = Field(None, max_length=120)


class ReglasAutorregistroIn(BaseModel):
    cupo_diario: int = Field(..., ge=0, le=500, description="Autorregistros por día fuera de los periodos")
    dias_habiles_min: int = Field(..., ge=0, le=20, description="Días hábiles de anticipación")
    periodos: List[PeriodoCupo] = Field(default_factory=list)


async def _reglas_out(db: AsyncSession) -> dict:
    r = await cargar_reglas(db)
    hoy = tiempo.hoy()
    vigente = r.periodo_de(hoy)
    return {
        "cupo_diario": r.cupo_diario, "dias_habiles_min": r.dias_habiles_min,
        "periodos": [{"id": p.id, "fecha_inicio": p.fecha_inicio, "fecha_fin": p.fecha_fin,
                      "cupo_diario": p.cupo_diario, "motivo": p.motivo} for p in r.periodos if p.fecha_fin >= hoy],
        "hoy": {"cupo_diario": r.cupo_de(hoy), "periodo": vigente.motivo if vigente else None},
    }


@router_agenda.get("/autorregistro")
async def ver_reglas_autorregistro(db: AsyncSession = Depends(get_db), _u: User = Depends(get_current_user)):
    """Cupo diario normal, anticipación mínima y periodos especiales vigentes o futuros."""
    return await _reglas_out(db)


@router_agenda.put("/autorregistro")
async def guardar_reglas_autorregistro(payload: ReglasAutorregistroIn, db: AsyncSession = Depends(get_db),
                                       user: User = Depends(get_current_user)):
    """Reemplaza las reglas. Las citas ya agendadas no se tocan: un cupo menor solo frena registros nuevos."""
    _solo_admin(user)
    periodos = sorted(payload.periodos, key=lambda p: p.fecha_inicio)
    for i, p in enumerate(periodos):
        if p.fecha_fin < p.fecha_inicio:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail=f"Periodo del {p.fecha_inicio:%d/%m/%Y}: la fecha final es anterior a la inicial")
        if i and p.fecha_inicio <= periodos[i - 1].fecha_fin:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail=f"Los periodos del {periodos[i - 1].fecha_inicio:%d/%m/%Y} y del "
                                       f"{p.fecha_inicio:%d/%m/%Y} se enciman")
    for clave, valor in ((CLAVE_CUPO, payload.cupo_diario), (CLAVE_DIAS_MIN, payload.dias_habiles_min)):
        fila = await db.get(AgendaParametro, clave)
        if fila:
            fila.valor, fila.actualizado_por = str(valor), user.id
        else:
            db.add(AgendaParametro(clave=clave, valor=str(valor), actualizado_por=user.id))
    # Los periodos ya terminados se conservan como historial; se reemplazan los vigentes y futuros
    for actual in (await db.execute(select(CupoEspecial).where(CupoEspecial.fecha_fin >= tiempo.hoy()))).scalars():
        await db.delete(actual)
    await db.flush()
    for p in periodos:
        if p.fecha_fin >= tiempo.hoy():
            db.add(CupoEspecial(**p.model_dump()))
    await db.commit()
    return await _reglas_out(db)


@router_agenda.get("/disponibilidad")
async def disponibilidad(
    desde: date = Query(default_factory=date.today),
    dias: int = Query(14, ge=1, le=60),
    db: AsyncSession = Depends(get_db),
    _u: User = Depends(get_current_user),
):
    """Cupo y lugares ocupados por día y franja. Los días sin franjas no aparecen."""
    franjas = (await db.execute(select(AgendaFranja).where(AgendaFranja.activa.is_(True))
                                .order_by(AgendaFranja.hora_inicio))).scalars().all()
    por_dia = defaultdict(list)
    for f in franjas:
        por_dia[f.dia_semana].append(f)
    hasta = desde + timedelta(days=dias - 1)
    citas = (await db.execute(select(Cita.fecha, Cita.hora).where(
        Cita.fecha >= desde, Cita.fecha <= hasta, Cita.sin_cita.is_(False), Cita.estado != "cancelada"))).all()
    salida = []
    for i in range(dias):
        d = desde + timedelta(days=i)
        fr = por_dia.get(d.weekday(), [])
        if not fr:
            continue
        if d == tiempo.hoy():   # hoy solo las franjas que no han terminado
            fr = [f for f in fr if f.hora_fin > tiempo.hora_actual()]
            if not fr:
                continue
        franjas_dia = []
        for f in fr:
            ocupados = sum(1 for cf, ch in citas if cf == d and ch is not None and f.hora_inicio <= ch < f.hora_fin)
            franjas_dia.append({"hora_inicio": f.hora_inicio, "hora_fin": f.hora_fin, "cupo": f.cupo,
                                "ocupados": ocupados, "disponibles": max(0, f.cupo - ocupados)})
        salida.append({"fecha": d, "dia": DIAS[d.weekday()], "franjas": franjas_dia,
                       "disponibles": sum(x["disponibles"] for x in franjas_dia)})
    return {"configurada": bool(franjas), "dias": salida}


# ── Citas ─────────────────────────────────────────────────────────────────────

@router.get("/catalogo")
async def catalogo(_u: User = Depends(get_current_user)):
    """Estudios que se agendan, contenedor de cada uno e indicaciones de preparación."""
    return {
        "estudios": [{"codigo": k, "nombre": v["nombre"], "muestra": v["muestra"],
                      "indicaciones": indicaciones_de([k])} for k, v in ESTUDIOS.items()],
        "tipos_muestra": [{"codigo": k, "nombre": v["nombre"]} for k, v in TIPOS_MUESTRA.items()],
    }


@router.get("", response_model=List[CitaOut])
async def listar_citas(
    fecha: Optional[date] = None,
    paciente_id: Optional[int] = None,
    estado: Optional[str] = None,
    folio: Optional[str] = Query(None, description="Folio del comprobante de autorregistro (cualquier fecha)"),
    db: AsyncSession = Depends(get_db),
    _u: User = Depends(get_current_user),
):
    """Citas de un día (por omisión hoy), de una persona o la del folio de autorregistro, ordenadas por hora."""
    q = select(Cita).options(selectinload(Cita.paciente), selectinload(Cita.muestras), selectinload(Cita.preregistro))
    if folio:
        q = q.join(PreRegistro, PreRegistro.cita_id == Cita.id).where(PreRegistro.folio == folio.strip().upper())
    elif paciente_id:
        q = q.where(Cita.paciente_id == paciente_id).order_by(Cita.fecha.desc())
    else:
        q = q.where(Cita.fecha == (fecha or tiempo.hoy())).order_by(Cita.hora.is_(None), Cita.hora, Cita.id)
    if estado:
        q = q.where(Cita.estado == estado)
    return [_cita_out(c) for c in (await db.execute(q)).scalars().all()]


@router.post("", response_model=CitaOut, status_code=status.HTTP_201_CREATED)
async def crear_cita(payload: CitaCrear, db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """
    Agenda una cita. Valida el cupo de la franja (salvo `sin_cita`) y que la persona no tenga otra cita
    pendiente. Con `registrar_llegada` también registra la llegada y genera las muestras.
    """
    paciente = await db.get(Paciente, payload.paciente_id)
    if not paciente:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Paciente no encontrado")
    try:
        estudios = normalizar_estudios(payload.estudios)
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
    pet = _peticion_valida(payload.id_peticion)

    previa = await _cita_activa(db, paciente.id)
    if previa:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail=f"La persona ya tiene una cita {previa.estado.replace('_', ' ')} "
                                   f"el {previa.fecha.strftime('%d/%m/%Y')} (id {previa.id}): reprográmala")

    if payload.sin_cita:
        fecha, hora = tiempo.hoy(), payload.hora or tiempo.hora_actual().replace(second=0, microsecond=0)
    else:
        if not payload.fecha:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Indica la fecha de la cita")
        if payload.fecha < tiempo.hoy():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="La fecha ya pasó")
        fecha = payload.fecha
        hora = await _validar_cupo(db, fecha, payload.hora)
    if payload.fecha_consulta and payload.fecha_consulta < fecha:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="La cita de toma debe ser antes de la consulta médica")

    cita = Cita(paciente_id=paciente.id, fecha=fecha, hora=hora, estado="agendada", sin_cita=payload.sin_cita,
                estudios=json.dumps(estudios), id_peticion=pet, fecha_consulta=payload.fecha_consulta,
                servicio=(payload.servicio or "").strip() or None, notas=(payload.notas or "").strip() or None,
                creado_por=user.id)
    db.add(cita)
    await db.flush()
    if payload.registrar_llegada:
        cita.paciente = paciente
        await _registrar_llegada(db, cita, None, user)
    await db.commit()
    return _cita_out(await _cargar_cita(db, cita.id))


@router.patch("/{cita_id}", response_model=CitaOut)
async def actualizar_cita(cita_id: int, payload: CitaActualizar, db: AsyncSession = Depends(get_db),
                          user: User = Depends(get_current_user)):
    """Reprograma, corrige datos, cancela o marca inasistencia. Solo citas que aún no llegan."""
    cita = await _cargar_cita(db, cita_id)
    cambios = payload.model_dump(exclude_unset=True)
    if cita.estado not in ("agendada", "cancelada", "no_asistio"):
        # Con llegada solo se corrigen datos administrativos
        if set(cambios) - {"id_peticion", "servicio", "notas", "fecha_consulta"}:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                detail="La persona ya llegó: solo se pueden corregir petición, servicio y notas")

    if "estudios" in cambios:
        try:
            cita.estudios = json.dumps(normalizar_estudios(payload.estudios))
        except ValueError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
    if "id_peticion" in cambios:
        cita.id_peticion = _peticion_valida(payload.id_peticion)
        if cita.id_peticion and cita.estado in ("llego", "tomada"):
            if await vincular_peticion(db, cita.id_peticion, cita.paciente, "cita") == "conflicto":
                raise HTTPException(status.HTTP_409_CONFLICT,
                                    detail=f"La petición {cita.id_peticion} ya está registrada a otra persona")
    for campo in ("servicio", "notas"):
        if campo in cambios:
            setattr(cita, campo, (cambios[campo] or "").strip() or None)
    if "fecha_consulta" in cambios:
        cita.fecha_consulta = payload.fecha_consulta

    nuevo_estado = cambios.get("estado")
    if nuevo_estado == "agendada" and cita.estado in ("cancelada", "no_asistio"):
        previa = await _cita_activa(db, cita.paciente_id, excluir_id=cita.id)
        if previa:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                detail=f"La persona ya tiene otra cita el {previa.fecha.strftime('%d/%m/%Y')}")
    if "fecha" in cambios or "hora" in cambios or nuevo_estado == "agendada":
        fecha = payload.fecha or cita.fecha
        hora = payload.hora if "hora" in cambios else cita.hora
        if fecha < tiempo.hoy():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="La fecha ya pasó")
        if not cita.sin_cita:
            hora = await _validar_cupo(db, fecha, hora, excluir_id=cita.id)
        cita.fecha, cita.hora = fecha, hora
        cita.recordatorio_enviado_at = None
        if cita.estado in ("cancelada", "no_asistio"):
            cita.estado = "agendada"
    if nuevo_estado in ("cancelada", "no_asistio"):
        if cita.estado != "agendada":
            raise HTTPException(status.HTTP_409_CONFLICT, detail=f"La cita está {cita.estado.replace('_', ' ')}")
        cita.estado = nuevo_estado
    if cita.fecha_consulta and cita.fecha_consulta < cita.fecha:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="La cita de toma debe ser antes de la consulta médica")
    await db.commit()
    return _cita_out(await _cargar_cita(db, cita.id))


@router.post("/{cita_id}/llegada", response_model=CitaOut)
async def registrar_llegada(cita_id: int, payload: LlegadaIn = LlegadaIn(), db: AsyncSession = Depends(get_db),
                            user: User = Depends(get_current_user)):
    """
    Registra que la persona llegó: vincula la petición (si la hay) y crea sus muestras con código de barras.
    Repetirla no duplica muestras.
    """
    cita = await _cargar_cita(db, cita_id)
    await _registrar_llegada(db, cita, _peticion_valida(payload.id_peticion), user)
    await db.commit()
    return _cita_out(await _cargar_cita(db, cita.id))


@router.get("/{cita_id}/etiquetas")
async def etiquetas(
    cita_id: int,
    muestra_id: Optional[int] = Query(None, description="Solo esta muestra (reimpresión)"),
    copias: int = Query(1, ge=1, le=5),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """PDF de etiquetas 50 × 25 mm (una por página) de las muestras vigentes de la cita."""
    cita = await _cargar_cita(db, cita_id)
    muestras = [m for m in cita.muestras if m.estado not in ("rechazada", "perdida")]
    if muestra_id:
        muestras = [m for m in muestras if m.id == muestra_id]
    if not muestras:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Registra primero la llegada para generar las etiquetas")
    for m in muestras:
        m.cita, m.paciente = cita, cita.paciente
        if muestra_id:
            registrar_evento(db, m, "reimpresion", user.id)
    pdf = generar_etiquetas_pdf(muestras, copias)
    await db.commit()
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="etiquetas_cita_{cita.id}.pdf"'})


@router.post("/cerrar-dia")
async def cerrar_dia(fecha: date = Query(...), db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """Marca como `no_asistio` las citas agendadas de un día que ya terminó (o de hoy, al cierre)."""
    if fecha > tiempo.hoy():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Ese día aún no llega")
    citas = (await db.execute(select(Cita).where(Cita.fecha == fecha, Cita.estado == "agendada"))).scalars().all()
    for c in citas:
        c.estado = "no_asistio"
    await db.commit()
    return {"fecha": fecha, "no_asistio": len(citas)}


@router.get("/recordatorios")
async def recordatorios(
    fecha: Optional[date] = Query(None, description="Por omisión, mañana"),
    db: AsyncSession = Depends(get_db),
    _auth=Depends(get_current_user_or_system),
):
    """
    Citas agendadas a las que falta enviar recordatorio, con su teléfono e indicaciones. Pensado para el
    workflow de n8n que envía el WhatsApp; solo incluye a quien dio consentimiento de WhatsApp.
    """
    fecha = fecha or tiempo.hoy() + timedelta(days=1)
    citas = (await db.execute(select(Cita).options(selectinload(Cita.paciente)).where(
        Cita.fecha == fecha, Cita.estado == "agendada", Cita.recordatorio_enviado_at.is_(None)))).scalars().all()
    salida = []
    for c in citas:
        p = c.paciente
        telefono = p.whatsapp or p.telefono
        if not (p.whatsapp_consent and telefono):
            continue
        estudios = estudios_de(c)
        salida.append({
            "cita_id": c.id, "nombre": p.nombre, "telefono": telefono, "fecha": c.fecha,
            "hora": c.hora.strftime("%H:%M") if c.hora else None,
            "estudios": [ESTUDIOS[e]["nombre"] for e in estudios if e in ESTUDIOS],
            "indicaciones": indicaciones_de(estudios),
            "sede": sede_para(c.hora),
        })
    return {"fecha": fecha, "citas": salida}


@router.post("/{cita_id}/recordatorio-enviado")
async def marcar_recordatorio(cita_id: int, db: AsyncSession = Depends(get_db),
                              _auth=Depends(get_current_user_or_system)):
    cita = await db.get(Cita, cita_id)
    if not cita:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Cita no encontrada")
    cita.recordatorio_enviado_at = ahora()
    await db.commit()
    return {"cita_id": cita.id, "recordatorio_enviado_at": cita.recordatorio_enviado_at}


@router.get("/indicadores")
async def indicadores(
    desde: date = Query(default_factory=lambda: tiempo.hoy() - timedelta(days=30)),
    hasta: date = Query(default_factory=date.today),
    db: AsyncSession = Depends(get_db),
    _u: User = Depends(get_current_user),
):
    """Inasistencia, personas sin cita, muestras perdidas/rechazadas y horas de la toma al resultado."""
    citas = (await db.execute(select(Cita).options(selectinload(Cita.muestras)).where(
        Cita.fecha >= desde, Cita.fecha <= hasta))).scalars().all()
    agendadas = [c for c in citas if not c.sin_cita and c.estado != "cancelada"]
    vencidas = [c for c in agendadas if c.fecha < tiempo.hoy() or c.estado != "agendada"]
    no_asistio = sum(1 for c in vencidas if c.estado == "no_asistio")
    atendidas = [c for c in citas if c.estado in ("llego", "tomada")]
    sin_cita = sum(1 for c in atendidas if c.sin_cita)
    muestras = [m for c in citas for m in c.muestras]
    tiempos = [
        (m.resultado_at - m.tomada_at).total_seconds() / 3600
        for m in muestras if m.resultado_at and m.tomada_at
    ]
    por_dia = defaultdict(lambda: {"agendadas": 0, "atendidas": 0, "sin_cita": 0, "no_asistio": 0})
    for c in citas:
        d = por_dia[c.fecha.isoformat()]
        if not c.sin_cita and c.estado != "cancelada":
            d["agendadas"] += 1
        if c.estado in ("llego", "tomada"):
            d["atendidas"] += 1
            d["sin_cita"] += 1 if c.sin_cita else 0
        if c.estado == "no_asistio":
            d["no_asistio"] += 1

    def pct(a, b):
        return round(100 * a / b, 1) if b else None

    return {
        "desde": desde, "hasta": hasta,
        "citas_agendadas": len(agendadas),
        "atendidas": len(atendidas),
        "no_asistio": no_asistio,
        "pct_inasistencia": pct(no_asistio, len(vencidas)),
        "sin_cita": sin_cita,
        "pct_sin_cita": pct(sin_cita, len(atendidas)),
        "canceladas": sum(1 for c in citas if c.estado == "cancelada"),
        "muestras": len(muestras),
        "muestras_perdidas": sum(1 for m in muestras if m.estado == "perdida"),
        "muestras_rechazadas": sum(1 for m in muestras if m.estado == "rechazada"),
        "horas_toma_resultado_promedio": round(sum(tiempos) / len(tiempos), 1) if tiempos else None,
        "por_dia": [{"fecha": k, **v} for k, v in sorted(por_dia.items())],
    }


# ── Autorregistro: datos enviados por la persona ──────────────────────────────

CAMPOS_PREREGISTRO = {
    "nombre": "Nombre", "apellido": "Apellido paterno", "apellido_materno": "Apellido materno",
    "fecha_nacimiento": "Fecha de nacimiento", "sexo": "Sexo", "telefono": "Teléfono", "whatsapp": "WhatsApp",
    "email": "Correo", "domicilio": "Domicilio", "codigo_postal": "Código postal",
    "estado_residencia": "Estado de residencia", "municipio_residencia": "Municipio", "peso": "Peso (kg)",
    "estatura": "Estatura (cm)", "derechohabiencia": "Derechohabiencia", "suplemento_detalle": "Suplemento",
    "tipo_agua": "Tipo de agua", "cocina_agua_llave": "Cocina con agua de la llave", "padecimientos": "Padecimientos",
    "email_consent": "Acepta correo", "whatsapp_consent": "Acepta WhatsApp",
    "result_delivery_consent": "Acepta entrega de resultados",
}


def _comparable(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "Sí" if valor else "No"
    if isinstance(valor, float) or hasattr(valor, "as_tuple"):
        return f"{float(valor):g}"
    return str(valor).strip()


class RevisionPreregistro(BaseModel):
    campos: List[str] = Field(default_factory=list, description="Campos a actualizar con lo que envió la persona")
    asignar_curp: bool = Field(False, description="Poner la CURP enviada a un perfil que no tiene CURP")


async def _preregistro_de(db: AsyncSession, cita_id: int) -> PreRegistro:
    pre = (await db.execute(select(PreRegistro).where(PreRegistro.cita_id == cita_id))).scalar_one_or_none()
    if not pre:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="La cita no viene de autorregistro")
    return pre


@router.get("/{cita_id}/preregistro")
async def ver_preregistro(cita_id: int, db: AsyncSession = Depends(get_db), _u: User = Depends(get_current_user)):
    """Diferencias entre lo que envió la persona y su perfil (solo campos distintos)."""
    pre = await _preregistro_de(db, cita_id)
    paciente = await db.get(Paciente, pre.paciente_id)
    enviados = json.loads(pre.datos)
    cambios = []
    for campo, etiqueta in CAMPOS_PREREGISTRO.items():
        nuevo = _comparable(enviados.get(campo))
        actual = _comparable(getattr(paciente, campo, None))
        if nuevo and nuevo != actual:
            cambios.append({"campo": campo, "etiqueta": etiqueta, "actual": actual or None, "enviado": nuevo})
    sin_curp = not curp_valida(paciente.identificacion)
    return {"folio": pre.folio, "estado": pre.estado, "curp": pre.curp, "cambios": cambios,
            "perfil_sin_curp": sin_curp, "identificacion_actual": paciente.identificacion}


@router.post("/{cita_id}/preregistro/revisar")
async def revisar_preregistro(cita_id: int, payload: RevisionPreregistro, db: AsyncSession = Depends(get_db),
                              user: User = Depends(get_current_user)):
    """Actualiza en el perfil los campos elegidos con lo que envió la persona y marca el pre-registro revisado."""
    pre = await _preregistro_de(db, cita_id)
    desconocidos = set(payload.campos) - CAMPOS_PREREGISTRO.keys()
    if desconocidos:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Campos no válidos: {sorted(desconocidos)}")
    enviados = json.loads(pre.datos)
    if "fecha_nacimiento" in enviados and enviados["fecha_nacimiento"]:
        enviados["fecha_nacimiento"] = date.fromisoformat(str(enviados["fecha_nacimiento"]))
    paciente = await db.get(Paciente, pre.paciente_id)
    if payload.asignar_curp and pre.curp and paciente.identificacion != pre.curp:
        if curp_valida(paciente.identificacion):
            raise HTTPException(status.HTTP_409_CONFLICT, detail="El perfil ya tiene otra CURP; corrígela desde el perfil.")
        if (await db.execute(select(Paciente.id).where(Paciente.identificacion == pre.curp))).first():
            raise HTTPException(status.HTTP_409_CONFLICT, detail="Esa CURP ya pertenece a otro perfil; revisa duplicados.")
        paciente.identificacion = pre.curp
    await aplicar_datos(db, paciente, paciente.identificacion, {c: enviados.get(c) for c in payload.campos})
    pre.estado, pre.revisado_por, pre.revisado_at = "revisado", user.id, ahora()
    await db.commit()
    return {"folio": pre.folio, "estado": pre.estado, "actualizados": payload.campos}


# ── Muestras ──────────────────────────────────────────────────────────────────

async def _muestra_por_codigo(db: AsyncSession, codigo: str) -> Muestra:
    codigo = codigo.strip().upper()
    m = (await db.execute(select(Muestra).where(Muestra.codigo == codigo).options(
        selectinload(Muestra.cita).selectinload(Cita.paciente)))).scalar_one_or_none()
    if not m:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"No existe ninguna muestra con el código {codigo}")
    return m


def _escaneo_out(m: Muestra, mensaje: str, aviso: Optional[str] = None) -> dict:
    return {
        "mensaje": mensaje, "aviso": aviso, "muestra": _muestra_out(m).model_dump(),
        "cita_id": m.cita_id, "paciente": nombre_completo_paciente(m.cita.paciente),
        "id_peticion": m.cita.id_peticion,
    }


@router_muestras.post("/escaneo")
async def escanear(payload: EscaneoIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """
    Registra un paso de la cadena de custodia al escanear la etiqueta: `tomada` (al tomar la muestra) o
    `recibida` (al llegar al área). Escanear dos veces no duplica el registro.
    """
    m = await _muestra_por_codigo(db, payload.codigo)
    if m.estado in ("rechazada", "perdida"):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail=f"La muestra {m.codigo} está marcada como {m.estado}: no se puede usar")
    aviso = None
    if payload.accion == "tomada":
        if m.estado != "pendiente":
            return _escaneo_out(m, f"La muestra ya estaba registrada como {m.estado.replace('_', ' ')}")
        m.estado, m.tomada_at, m.tomada_por = "tomada", ahora(), user.id
        registrar_evento(db, m, "tomada", user.id)
        mensaje = "Toma registrada"
    else:
        if m.estado in ("recibida", "con_resultado"):
            return _escaneo_out(m, f"La muestra ya estaba registrada como {m.estado.replace('_', ' ')}")
        if m.estado == "pendiente":
            aviso = "No se registró la toma de esta muestra: verifica que la etiqueta corresponda a la persona"
            m.tomada_at = ahora()
        m.estado, m.recibida_at, m.recibida_por = "recibida", ahora(), user.id
        registrar_evento(db, m, "recibida", user.id, "Sin registro de toma" if aviso else None)
        mensaje = "Recepción registrada"
    await actualizar_estado_cita(db, m.cita)
    await db.commit()
    return _escaneo_out(m, mensaje, aviso)


@router_muestras.post("/{muestra_id}/incidencia", response_model=CitaOut)
async def incidencia(muestra_id: int, payload: IncidenciaIn, db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """
    Marca una muestra como rechazada (hemolizada, insuficiente, mal etiquetada…) o perdida, con motivo. Con
    `nueva_cita` reagenda a la persona solo con los estudios de esa muestra.
    """
    m = (await db.execute(select(Muestra).where(Muestra.id == muestra_id).options(
        selectinload(Muestra.cita).selectinload(Cita.paciente)))).scalar_one_or_none()
    if not m:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Muestra no encontrada")
    if m.estado not in ESTADOS_ABIERTOS:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"La muestra está {m.estado.replace('_', ' ')}")
    m.estado, m.motivo = payload.tipo, payload.motivo.strip()
    registrar_evento(db, m, payload.tipo, user.id, m.motivo)
    await actualizar_estado_cita(db, m.cita)

    cita_id = m.cita_id
    if payload.nueva_cita:
        if payload.nueva_cita < tiempo.hoy():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="La nueva fecha ya pasó")
        estudios = [e for e in estudios_de(m.cita) if ESTUDIOS.get(e, {}).get("muestra") == m.tipo]
        nueva = Cita(paciente_id=m.paciente_id, fecha=payload.nueva_cita, hora=None, estado="agendada",
                     sin_cita=False, estudios=json.dumps(estudios), id_peticion=m.cita.id_peticion,
                     fecha_consulta=m.cita.fecha_consulta, servicio=m.cita.servicio,
                     notas=f"Nueva toma: muestra {m.codigo} {payload.tipo} ({m.motivo})", creado_por=user.id)
        db.add(nueva)
        await db.flush()
        cita_id = nueva.id
    await db.commit()
    return _cita_out(await _cargar_cita(db, cita_id))


@router_muestras.get("/seguimiento")
async def seguimiento(
    dias: int = Query(14, ge=1, le=90, description="Muestras de citas de los últimos N días"),
    db: AsyncSession = Depends(get_db),
    _u: User = Depends(get_current_user),
):
    """
    Muestras abiertas (sin resultado) con el último paso en que se vieron, en alerta si llevan más de
    24 h tomadas sin resultado o más de 2 h con etiqueta sin toma. Antes cierra las que ya tienen resultado.
    También lista los resultados huérfanos (sin cita con llegada).
    """
    desde = tiempo.hoy() - timedelta(days=dias)
    muestras = (await db.execute(
        select(Muestra).join(Cita, Cita.id == Muestra.cita_id)
        .where(Cita.fecha >= desde, Muestra.estado.in_(ESTADOS_ABIERTOS))
        .options(selectinload(Muestra.cita).selectinload(Cita.paciente), selectinload(Muestra.eventos))
        .order_by(Cita.fecha, Muestra.id)
    )).scalars().all()
    cerradas = await sincronizar_resultados(db, muestras)
    citas_tocadas = {m.cita.id: m.cita for m in muestras if m.estado == "con_resultado"}
    for c in citas_tocadas.values():
        await actualizar_estado_cita(db, c)
    await db.commit()

    abiertas = []
    for m in muestras:
        if m.estado not in ESTADOS_ABIERTOS:
            continue
        if m.estado == "pendiente":
            horas = horas_desde(m.cita.llegada_at or m.created_at)
            alerta = horas is not None and horas > HORAS_ALERTA_SIN_TOMA
            ultimo = "Etiqueta impresa, sin toma registrada"
        else:
            horas = horas_desde(m.tomada_at)
            alerta = horas is not None and horas > HORAS_ALERTA
            ultimo = "Tomada, no ha llegado al área" if m.estado == "tomada" else "Recibida en el área, sin resultado"
        ev = m.eventos[-1] if m.eventos else None
        abiertas.append({
            **_muestra_out(m).model_dump(), "cita_id": m.cita_id, "fecha_cita": m.cita.fecha,
            "paciente_id": m.paciente_id, "paciente": nombre_completo_paciente(m.cita.paciente),
            "id_peticion": m.cita.id_peticion, "ultimo_paso": ultimo,
            "ultimo_evento_at": ev.created_at if ev else None, "horas": horas, "alerta": alerta,
        })
    abiertas.sort(key=lambda x: (not x["alerta"], -(x["horas"] or 0)))

    incidencias = (await db.execute(
        select(Muestra).join(Cita, Cita.id == Muestra.cita_id)
        .where(Cita.fecha >= desde, Muestra.estado.in_(("rechazada", "perdida")))
        .options(selectinload(Muestra.cita).selectinload(Cita.paciente)).order_by(Muestra.id.desc())
    )).scalars().all()

    return {
        "desde": desde,
        "cerradas_ahora": cerradas,
        "abiertas": abiertas,
        "en_alerta": sum(1 for a in abiertas if a["alerta"]),
        "incidencias": [{**_muestra_out(m).model_dump(), "cita_id": m.cita_id, "fecha_cita": m.cita.fecha,
                         "paciente": nombre_completo_paciente(m.cita.paciente)} for m in incidencias],
        "huerfanos": await resultados_huerfanos(db, desde, tiempo.hoy()),
    }


@router_muestras.get("/{codigo}/historial")
async def historial(codigo: str, db: AsyncSession = Depends(get_db), _u: User = Depends(get_current_user)):
    """Bitácora completa de una muestra: quién hizo cada paso y cuándo."""
    m = await _muestra_por_codigo(db, codigo)
    eventos = (await db.execute(
        select(MuestraEvento, User.nombre_completo).outerjoin(User, User.id == MuestraEvento.usuario_id)
        .where(MuestraEvento.muestra_id == m.id).order_by(MuestraEvento.id))).all()
    return {
        **_escaneo_out(m, ""),
        "eventos": [{"evento": e.evento, "detalle": e.detalle, "usuario": nombre, "fecha": e.created_at}
                    for e, nombre in eventos],
    }
