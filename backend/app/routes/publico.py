"""
API pública del autorregistro (sin sesión). Es lo único que se expone por el subdominio público del túnel.

- GET  /publico/registro/opciones        catálogos del cuestionario, estados, indicaciones y aviso de privacidad
- GET  /publico/registro/disponibilidad  días y horarios que se pueden elegir
- POST /publico/registro                 datos + cita elegida -> folio del comprobante

Seguimiento (pacientes que ya están en la base de datos y regresan cada 3-6 meses):
- GET  /publico/seguimiento/opciones         estudios, indicaciones y sedes
- POST /publico/seguimiento/verificar        CURP + últimos 4 dígitos del teléfono -> nombre de pila
- GET  /publico/seguimiento/disponibilidad   días antes de su próxima consulta (?consulta=AAAA-MM-DD)
- POST /publico/seguimiento                  identidad + fecha de consulta + cita elegida -> folio

La búsqueda exige CURP y teléfono juntos y responde igual si la CURP no existe o el teléfono no coincide, para no
revelar quién es paciente. No devuelve datos del expediente: solo el nombre de pila para que la persona se reconozca.

Reglas (editables en Citas → Horarios): la primera fecha es hoy + N días hábiles; máximo un cupo de citas por
autorregistro por día (además del cupo de cada franja). Solo escribe: nunca devuelve datos de otras personas ni
indica si una CURP está registrada. Si la CURP ya existe, el perfil NO se modifica: los datos quedan por revisar en
recepción.
"""
import json
import re
import time
from collections import defaultdict, deque
from datetime import date, datetime, time as dtime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import tiempo
from app.config import get_settings
from app.database import get_db
from app.models import AgendaFranja, Cita, Paciente, PreRegistro
from app.routes.citas import DIAS, _cita_activa
from app.services.autorregistro import (
    COCINA_AGUA, DERECHOHABIENCIA, ESTADOS, NINGUN_PADECIMIENTO, PADECIMIENTOS, TIPOS_AGUA, codigo_barras_svg,
    datos_de_curp, dias_inhabiles, discrepancias_curp, es_habil, nuevo_folio, restar_dias_habiles,
    sumar_dias_habiles,
)
from app.services.citas import ESTUDIOS, indicaciones_de
from app.services.sedes import sede_para, sedes
from app.services.identidad import ResolvedorIdentidad
from app.services.reglas_autorregistro import cargar_reglas
from app.services.registro_paciente import aplicar_datos
from app.utils.validators import normalizar_estatura_cm, normalizar_peso_kg, validate_email

router = APIRouter(prefix="/publico", tags=["Autorregistro público"])

MENSAJE_LIMITE = "Se recibieron demasiados registros desde esta conexión. Intenta más tarde."


# ── Límite de envíos por IP (en memoria; un proceso) ──────────────────────────

_envios: dict = defaultdict(deque)


def _ip(request: Request) -> str:
    for h in ("cf-connecting-ip", "x-real-ip"):
        if request.headers.get(h):
            return request.headers[h].strip()
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "desconocida"


def _revisar_limite(request: Request, tipo: str = "registro", limite: Optional[int] = None) -> None:
    limite = limite or get_settings().PUBLICO_REGISTROS_POR_HORA
    ahora = time.monotonic()
    cola = _envios[(tipo, _ip(request))]
    while cola and ahora - cola[0] > 3600:
        cola.popleft()
    if len(cola) >= limite:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail=MENSAJE_LIMITE)
    cola.append(ahora)


# ── Disponibilidad ────────────────────────────────────────────────────────────

def _lista_estudios(valor: str) -> List[str]:
    return [e.strip().upper() for e in valor.split(",") if e.strip().upper() in ESTUDIOS]


def _estudios() -> List[str]:
    return _lista_estudios(get_settings().PUBLICO_ESTUDIOS)


def _estudios_seguimiento() -> List[str]:
    return _lista_estudios(get_settings().SEGUIMIENTO_ESTUDIOS)


def _ventana_seguimiento(consulta: date) -> tuple:
    """(desde, hasta) en que se puede agendar antes de la consulta; hasta < desde si ya no hay margen."""
    s = get_settings()
    hasta = restar_dias_habiles(consulta, s.SEGUIMIENTO_DIAS_ANTES_CONSULTA + 1,
                                dias_inhabiles(s.PUBLICO_DIAS_INHABILES))
    return consulta - timedelta(days=s.SEGUIMIENTO_VENTANA_DIAS), hasta


async def _disponibilidad(db: AsyncSession, desde: Optional[date] = None, hasta: Optional[date] = None,
                          cupo_autorregistro: bool = True) -> dict:
    """Días y horarios libres. Seguimiento usa su propia ventana y no consume el cupo diario de autorregistro
    (solo el cupo de cada franja)."""
    s = get_settings()
    inhabiles = dias_inhabiles(s.PUBLICO_DIAS_INHABILES)
    hoy = tiempo.hoy()
    reglas = await cargar_reglas(db)
    primero = sumar_dias_habiles(hoy, reglas.dias_habiles_min, inhabiles)
    ultimo = hoy + timedelta(days=s.PUBLICO_DIAS_MAX)
    if desde or hasta:
        primero = max(primero, desde or primero)
        ultimo = hasta or ultimo

    franjas = (await db.execute(select(AgendaFranja).where(AgendaFranja.activa.is_(True))
                                .order_by(AgendaFranja.hora_inicio))).scalars().all()
    por_dia = defaultdict(list)
    for f in franjas:
        por_dia[f.dia_semana].append(f)
    citas = (await db.execute(select(Cita.fecha, Cita.hora, Cita.canal, Cita.sin_cita).where(
        Cita.fecha >= primero, Cita.fecha <= ultimo, Cita.estado != "cancelada"))).all()

    dias = []
    d = primero
    while d <= ultimo:
        if es_habil(d, inhabiles) and (not franjas or por_dia.get(d.weekday())):
            del_dia = [c for c in citas if c.fecha == d]
            publicas = sum(1 for c in del_dia if c.canal == "autorregistro")
            if not cupo_autorregistro or publicas < reglas.cupo_de(d):
                horarios = []
                for f in por_dia.get(d.weekday(), []):
                    ocupados = sum(1 for c in del_dia if not c.sin_cita and c.hora is not None
                                   and f.hora_inicio <= c.hora < f.hora_fin)
                    if ocupados < f.cupo:
                        horarios.append(f.hora_inicio.strftime("%H:%M"))
                if horarios or not franjas:
                    dias.append({"fecha": d, "dia": DIAS[d.weekday()], "horarios": horarios})
        d += timedelta(days=1)
    return {"primer_dia": primero, "con_horario": bool(franjas), "dias": dias}


# ── Esquemas ──────────────────────────────────────────────────────────────────

class ConsentimientosPublico(BaseModel):
    whatsapp: bool = False
    email: bool = False
    entrega_resultados: bool = False


class RegistroPublico(BaseModel):
    nombre: str = Field(min_length=1, max_length=80)
    apellido_paterno: str = Field(min_length=1, max_length=80)
    apellido_materno: Optional[str] = Field(None, max_length=80)
    curp: str = Field(min_length=18, max_length=25)
    telefono: str = Field(min_length=10, max_length=20)
    email: Optional[str] = Field(None, max_length=160)
    domicilio: str = Field(min_length=3, max_length=250)
    codigo_postal: str = Field(min_length=5, max_length=5)
    estado_residencia: str = Field(max_length=60)
    municipio_residencia: str = Field(min_length=2, max_length=80)
    peso: float = Field(description="kg")
    estatura: float = Field(description="cm")
    derechohabiencia: str = Field(min_length=2, max_length=80)
    suplemento: str = Field(min_length=1, max_length=200, description="'No' o cuál")
    tipo_agua: str
    cocina_agua_llave: str
    padecimientos: List[str] = Field(min_length=1, max_length=12)
    fecha: date
    hora: Optional[str] = Field(None, max_length=5, description="HH:MM de la franja")
    servicio: Optional[str] = Field(None, max_length=80, description="Consultorio que entregó la liga")
    consentimientos: ConsentimientosPublico = Field(default_factory=ConsentimientosPublico)
    acepta_aviso: bool = False
    curp_confirmada: bool = Field(False, description="La persona confirma su CURP aunque no coincida con el nombre")
    sitio_web: Optional[str] = Field(None, max_length=200, description="Campo trampa: debe venir vacío")


def _invalido(mensaje: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=mensaje)


def _texto(valor: Optional[str]) -> Optional[str]:
    if valor is None:
        return None
    valor = re.sub(r"\s+", " ", valor).strip()
    return valor or None


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/registro/opciones")
async def opciones():
    s = get_settings()
    estudios = _estudios()
    return {
        "derechohabiencia": DERECHOHABIENCIA,
        "tipos_agua": TIPOS_AGUA,
        "cocina_agua": COCINA_AGUA,
        "padecimientos": PADECIMIENTOS,
        "ningun_padecimiento": NINGUN_PADECIMIENTO,
        "estados": ESTADOS,
        "estudios": [ESTUDIOS[e]["nombre"] for e in estudios],
        "estudios_detalle": [{"nombre": ESTUDIOS[e]["nombre"], "muestra": ESTUDIOS[e]["muestra"],
                              "descripcion": ESTUDIOS[e].get("descripcion")} for e in estudios],
        "indicaciones": indicaciones_de(estudios),
        "aviso_privacidad_url": s.PUBLICO_AVISO_PRIVACIDAD_URL,
        "laboratorio": {"nombre": s.LAB_NAME, "telefono": s.LAB_PHONE, "direccion": s.LAB_ADDRESS},
        "sedes": sedes(),
    }


@router.get("/registro/disponibilidad")
async def disponibilidad(db: AsyncSession = Depends(get_db)):
    return await _disponibilidad(db)


@router.post("/registro", status_code=status.HTTP_201_CREATED)
async def registrar(payload: RegistroPublico, request: Request, db: AsyncSession = Depends(get_db)):
    s = get_settings()
    _revisar_limite(request)
    if payload.sitio_web:
        raise _invalido("No se pudo procesar el registro.")
    if not payload.acepta_aviso:
        raise _invalido("Para registrarte debes aceptar el aviso de privacidad.")

    # ── Datos personales ──
    curp_info = datos_de_curp(payload.curp)
    if not curp_info:
        raise _invalido("La CURP no es válida. Revísala con tu acta o en gob.mx/curp.")
    alerta_curp = discrepancias_curp(curp_info["curp"], payload.nombre, payload.apellido_paterno,
                                     payload.apellido_materno)
    if alerta_curp and not payload.curp_confirmada:
        raise _invalido(f"La CURP no coincide con tu {' y '.join(alerta_curp)}. Revisa que sea la tuya y que el "
                        "nombre esté escrito como en tu acta.")
    telefono = re.sub(r"\D", "", payload.telefono)
    if len(telefono) != 10:
        raise _invalido("El teléfono debe tener 10 dígitos.")
    email = (payload.email or "").strip().lower() or None
    if email and not validate_email(email):
        raise _invalido("El correo electrónico no es válido.")
    if not re.fullmatch(r"\d{5}", payload.codigo_postal):
        raise _invalido("El código postal debe tener 5 dígitos.")
    if payload.estado_residencia not in ESTADOS:
        raise _invalido("Elige tu estado de residencia de la lista.")
    peso = normalizar_peso_kg(payload.peso)
    if peso is None:
        raise _invalido("El peso debe estar en kilogramos (por ejemplo 70).")
    estatura = normalizar_estatura_cm(payload.estatura)
    if estatura is None or estatura < 50:
        raise _invalido("La estatura debe estar en centímetros (por ejemplo 165).")
    if payload.tipo_agua not in TIPOS_AGUA:
        raise _invalido("Elige el tipo de agua que tomas.")
    if payload.cocina_agua_llave not in COCINA_AGUA:
        raise _invalido("Indica si cocinas con agua de la llave.")
    padecimientos = [p for p in (_texto(x) for x in payload.padecimientos) if p]
    if not padecimientos:
        raise _invalido("Indica tus padecimientos o elige 'Ningun padecimiento'.")
    if NINGUN_PADECIMIENTO in padecimientos and len(padecimientos) > 1:
        padecimientos = [p for p in padecimientos if p != NINGUN_PADECIMIENTO]

    # ── Fecha y horario elegidos ──
    disp = await _disponibilidad(db)
    dia = next((d for d in disp["dias"] if d["fecha"] == payload.fecha), None)
    if not dia:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail="Ese día ya no tiene lugares disponibles. Elige otra fecha.")
    hora = None
    if disp["con_horario"]:
        if payload.hora not in dia["horarios"]:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                detail="Ese horario ya no tiene lugares disponibles. Elige otro.")
        hora = dtime.fromisoformat(payload.hora)

    datos = {
        "nombre": _texto(payload.nombre).upper(), "apellido": _texto(payload.apellido_paterno).upper(),
        "apellido_materno": (_texto(payload.apellido_materno) or "").upper() or None,
        "sexo": curp_info["sexo"], "fecha_nacimiento": curp_info["fecha_nacimiento"],
        "telefono": telefono, "whatsapp": telefono if payload.consentimientos.whatsapp else None, "email": email,
        "domicilio": _texto(payload.domicilio), "codigo_postal": payload.codigo_postal,
        "estado_residencia": payload.estado_residencia, "municipio_residencia": _texto(payload.municipio_residencia),
        "peso": peso, "estatura": estatura, "derechohabiencia": _texto(payload.derechohabiencia),
        "suplemento_detalle": _texto(payload.suplemento), "tipo_agua": payload.tipo_agua,
        "cocina_agua_llave": payload.cocina_agua_llave, "padecimientos": ", ".join(padecimientos),
        "email_consent": payload.consentimientos.email, "whatsapp_consent": payload.consentimientos.whatsapp,
        "result_delivery_consent": payload.consentimientos.entrega_resultados,
    }
    curp = curp_info["curp"]

    # ── Perfil ──
    # Datos públicos no modifican perfiles existentes: si la persona ya está (por CURP, o por nombre y fecha de
    # nacimiento en un perfil sin CURP), solo se liga la cita y recepción revisa lo enviado. El resolvedor puede
    # adoptar o fusionar perfiles, así que se consulta dentro de un savepoint que se deshace.
    existente = (await db.execute(select(Paciente).where(Paciente.identificacion == curp))).scalar_one_or_none()
    if existente is None:
        sp = await db.begin_nested()
        identidad = await ResolvedorIdentidad(db).resolver(
            curp, datos["nombre"], datos["apellido"], datos["apellido_materno"], datos["sexo"],
            datos["fecha_nacimiento"])
        candidato_id = identidad.paciente.id if identidad.paciente is not None else None
        await sp.rollback()
        if candidato_id is not None:
            existente = await db.get(Paciente, candidato_id, populate_existing=True)
    if existente is not None:
        paciente, estado_pre = existente, "por_revisar"
    else:
        paciente = await aplicar_datos(db, None, curp, {
            **datos, "questionnaire_source_id": f"autorregistro|{datetime.now():%Y%m%d%H%M%S}",
        }, origen="servicio_externo")
        estado_pre = "aplicado"

    previa = await _cita_activa(db, paciente.id)
    if previa:
        fecha_previa = previa.fecha
        await db.rollback()     # el resolvedor pudo crear o adoptar un perfil: no se guarda nada
        raise HTTPException(status.HTTP_409_CONFLICT, detail=(
            f"Ya tienes una cita el {fecha_previa.strftime('%d/%m/%Y')}. Si necesitas cambiarla, "
            f"llama al laboratorio: {s.LAB_PHONE}."))

    cita = Cita(paciente_id=paciente.id, fecha=payload.fecha, hora=hora, estado="agendada", sin_cita=False,
                canal="autorregistro", estudios=json.dumps(_estudios()),
                servicio=_texto(payload.servicio), notas="Autorregistro en línea")
    db.add(cita)
    await db.flush()

    folio = nuevo_folio()
    while (await db.execute(select(func.count(PreRegistro.id)).where(PreRegistro.folio == folio))).scalar():
        folio = nuevo_folio()
    db.add(PreRegistro(folio=folio, cita_id=cita.id, paciente_id=paciente.id, curp=curp, estado=estado_pre,
                       datos=json.dumps({**datos, "alerta_curp": alerta_curp}, default=str, ensure_ascii=False)))
    await db.commit()

    return {
        "folio": folio,
        "nombre": datos["nombre"].title(),
        "fecha": cita.fecha,
        "dia": DIAS[cita.fecha.weekday()],
        "hora": payload.hora if hora else None,
        "estudios": [ESTUDIOS[e]["nombre"] for e in _estudios()],
        "indicaciones": indicaciones_de(_estudios()),
        "laboratorio": {"nombre": s.LAB_NAME, "telefono": s.LAB_PHONE, "direccion": s.LAB_ADDRESS},
        "sede": sede_para(hora),
        "codigo_barras_svg": codigo_barras_svg(folio),
    }


# ── Seguimiento ───────────────────────────────────────────────────────────────

class IdentidadSeguimiento(BaseModel):
    curp: str = Field(min_length=18, max_length=25)
    telefono4: str = Field(min_length=4, max_length=4, description="Últimos 4 dígitos del teléfono registrado")
    sitio_web: Optional[str] = Field(None, max_length=200, description="Campo trampa: debe venir vacío")


class CitaSeguimiento(IdentidadSeguimiento):
    fecha_consulta: date
    fecha: date
    hora: Optional[str] = Field(None, max_length=5)
    whatsapp: bool = False
    acepta_aviso: bool = False


def _no_encontrado() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail=(
        "No encontramos un expediente con esa CURP y ese teléfono. Revisa los datos o llama al laboratorio: "
        f"{get_settings().LAB_PHONE}."))


async def _paciente_seguimiento(db: AsyncSession, datos: IdentidadSeguimiento, request: Request) -> Paciente:
    _revisar_limite(request, "seguimiento", get_settings().SEGUIMIENTO_INTENTOS_POR_HORA)
    if datos.sitio_web:
        raise _no_encontrado()
    curp = re.sub(r"\s", "", datos.curp).upper()
    if not re.fullmatch(r"\d{4}", datos.telefono4):
        raise _invalido("Escribe los últimos 4 dígitos de tu teléfono.")
    paciente = (await db.execute(select(Paciente).where(Paciente.identificacion == curp))).scalar_one_or_none()
    telefonos = [re.sub(r"\D", "", t or "") for t in ((paciente.telefono, paciente.whatsapp) if paciente else ())]
    if not any(len(t) >= 4 and t.endswith(datos.telefono4) for t in telefonos):
        raise _no_encontrado()
    return paciente


def _fecha_consulta_valida(consulta: date) -> None:
    if consulta <= tiempo.hoy():
        raise _invalido("La fecha de tu próxima consulta debe ser posterior a hoy.")
    if consulta > tiempo.hoy() + timedelta(days=get_settings().SEGUIMIENTO_CONSULTA_MAX_DIAS):
        raise _invalido("Revisa la fecha de tu próxima consulta: está demasiado lejos.")


@router.get("/seguimiento/opciones")
async def opciones_seguimiento():
    s = get_settings()
    estudios = _estudios_seguimiento()
    return {
        "estudios_detalle": [{"nombre": ESTUDIOS[e]["nombre"], "muestra": ESTUDIOS[e]["muestra"],
                              "descripcion": ESTUDIOS[e].get("descripcion")} for e in estudios],
        "indicaciones": indicaciones_de(estudios),
        "dias_antes_consulta": s.SEGUIMIENTO_DIAS_ANTES_CONSULTA,
        "sedes": sedes(),
        "aviso_privacidad_url": s.PUBLICO_AVISO_PRIVACIDAD_URL,
        "laboratorio": {"nombre": s.LAB_NAME, "telefono": s.LAB_PHONE, "direccion": s.LAB_ADDRESS},
    }


@router.post("/seguimiento/verificar")
async def verificar_seguimiento(datos: IdentidadSeguimiento, request: Request, db: AsyncSession = Depends(get_db)):
    paciente = await _paciente_seguimiento(db, datos, request)
    previa = await _cita_activa(db, paciente.id)
    return {
        "nombre": (paciente.nombre or "").split(" ")[0].title(),
        "cita_activa": {"fecha": previa.fecha, "hora": previa.hora.strftime("%H:%M") if previa.hora else None}
        if previa else None,
    }


@router.get("/seguimiento/disponibilidad")
async def disponibilidad_seguimiento(consulta: date, db: AsyncSession = Depends(get_db)):
    _fecha_consulta_valida(consulta)
    desde, hasta = _ventana_seguimiento(consulta)
    disp = await _disponibilidad(db, desde, hasta, cupo_autorregistro=False) if hasta >= desde else \
        {"primer_dia": None, "con_horario": True, "dias": []}
    return {**disp, "ultimo_dia": hasta}


@router.post("/seguimiento", status_code=status.HTTP_201_CREATED)
async def agendar_seguimiento(payload: CitaSeguimiento, request: Request, db: AsyncSession = Depends(get_db)):
    s = get_settings()
    paciente = await _paciente_seguimiento(db, payload, request)
    if not payload.acepta_aviso:
        raise _invalido("Para agendar debes aceptar el aviso de privacidad.")
    _fecha_consulta_valida(payload.fecha_consulta)
    if await _cita_activa(db, paciente.id):
        raise HTTPException(status.HTTP_409_CONFLICT, detail=(
            f"Ya tienes una cita agendada. Si necesitas cambiarla, llama al laboratorio: {s.LAB_PHONE}."))

    desde, hasta = _ventana_seguimiento(payload.fecha_consulta)
    disp = await _disponibilidad(db, desde, hasta, cupo_autorregistro=False)
    dia = next((d for d in disp["dias"] if d["fecha"] == payload.fecha), None)
    if not dia:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail="Ese día ya no está disponible. Elige otra fecha.")
    hora = None
    if disp["con_horario"]:
        if payload.hora not in dia["horarios"]:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                detail="Ese horario ya no tiene lugares disponibles. Elige otro.")
        hora = dtime.fromisoformat(payload.hora)

    if payload.whatsapp and not paciente.whatsapp_consent:
        paciente.whatsapp_consent = True
        paciente.whatsapp = paciente.whatsapp or paciente.telefono
    estudios = _estudios_seguimiento()
    cita = Cita(paciente_id=paciente.id, fecha=payload.fecha, hora=hora, estado="agendada", sin_cita=False,
                canal="seguimiento", estudios=json.dumps(estudios), fecha_consulta=payload.fecha_consulta,
                notas="Seguimiento agendado en línea")
    db.add(cita)
    await db.flush()
    folio = nuevo_folio()
    while (await db.execute(select(func.count(PreRegistro.id)).where(PreRegistro.folio == folio))).scalar():
        folio = nuevo_folio()
    db.add(PreRegistro(folio=folio, cita_id=cita.id, paciente_id=paciente.id, curp=paciente.identificacion,
                       estado="aplicado", datos=json.dumps({"seguimiento": True}, ensure_ascii=False)))
    await db.commit()

    return {
        "folio": folio,
        "nombre": (paciente.nombre or "").split(" ")[0].title(),
        "fecha": cita.fecha,
        "dia": DIAS[cita.fecha.weekday()],
        "hora": payload.hora if hora else None,
        "fecha_consulta": payload.fecha_consulta,
        "estudios": [ESTUDIOS[e]["nombre"] for e in estudios],
        "indicaciones": indicaciones_de(estudios),
        "laboratorio": {"nombre": s.LAB_NAME, "telefono": s.LAB_PHONE, "direccion": s.LAB_ADDRESS},
        "sede": sede_para(hora),
        "codigo_barras_svg": codigo_barras_svg(folio),
    }
