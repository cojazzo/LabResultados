"""
Citas de toma de muestra y cadena de custodia de las muestras.

Flujo: la persona se capta en la consulta y se le da cita (con la fecha de su próxima consulta médica). Al llegar
se registra su llegada: se crean sus muestras (una por tipo de contenedor) y se imprimen las etiquetas con código
de barras. Cada escaneo (tomada, recibida) queda en la bitácora. Cuando llegan los resultados (Excel de Vitros,
CSV del UC-1000 o EGO capturado) la muestra se cierra sola; lo que se queda abierto es lo que hay que buscar.

Este módulo no interpreta resultados: solo registra si existen.
"""
import json
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from typing import Iterable, List, Optional

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Cita, ExamenOrina, Muestra, MuestraEvento, Paciente, Prueba, Resultado

# ── Catálogos ─────────────────────────────────────────────────────────────────

# Estudios que se agendan y el contenedor que requiere cada uno.
ESTUDIOS = {
    "CRTS": {"nombre": "Creatinina sérica", "muestra": "suero",
             "descripcion": "En una muestra de sangre; indica qué tan bien filtran tus riñones."},
    "ACR": {"nombre": "Relación albúmina/creatinina", "muestra": "orina",
            "descripcion": "En orina; busca albúmina, una de las primeras señales de daño en el riñón."},
    "EGO": {"nombre": "Examen general de orina", "muestra": "orina",
            "descripcion": "Revisa tu orina para detectar infecciones, sangre u otras alteraciones."},
}

# Contenedores. `pruebas` = códigos del catálogo cuyo resultado cierra la muestra; `ego` = también la cierra
# un EGO capturado.
TIPOS_MUESTRA = {
    "suero": {"nombre": "Suero", "abreviatura": "SUERO", "pruebas": ["CRTS"], "ego": False},
    "orina": {"nombre": "Orina", "abreviatura": "ORINA", "pruebas": ["ALBOR", "CRE01", "ACR"], "ego": True},
}

# Indicaciones de preparación que se envían en el recordatorio. Texto operativo editable:
# debe validarlo el responsable del laboratorio antes de enviarlo a pacientes.
INDICACIONES = {
    "CRTS": "Ayuno de 3 horas.",
    "ACR": ("De ser posible, trae la primera orina de la mañana en un frasco estéril (de preferencia). Si no, "
            "procura que hayan pasado 3 horas desde la última vez que orinaste y aquí se te dará un frasco."),
    "EGO": ("De ser posible, trae la primera orina de la mañana en un frasco estéril (de preferencia). Si no, "
            "procura que hayan pasado 3 horas desde la última vez que orinaste y aquí se te dará un frasco."),
}

ESTADOS_CITA = ("agendada", "llego", "tomada", "cancelada", "no_asistio")
ESTADOS_MUESTRA = ("pendiente", "tomada", "recibida", "con_resultado", "rechazada", "perdida")
ESTADOS_ABIERTOS = ("pendiente", "tomada", "recibida")

# Días después de la toma en que se busca el resultado (el Vitros o la tira pueden correr al día siguiente).
VENTANA_RESULTADO_DIAS = 3
# Horas tras la toma sin resultado para marcar la muestra en alerta.
HORAS_ALERTA = 24
# Horas tras la llegada con la etiqueta impresa pero sin toma registrada.
HORAS_ALERTA_SIN_TOMA = 2


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    """SQLite devuelve fechas sin zona; se asumen en UTC."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def horas_desde(dt: Optional[datetime]) -> Optional[float]:
    dt = _aware(dt)
    return round((ahora() - dt).total_seconds() / 3600, 1) if dt else None


def normalizar_estudios(estudios: Iterable[str]) -> List[str]:
    """Códigos válidos, sin repetir y en el orden del catálogo. ValueError si alguno no existe."""
    pedidos = {e.strip().upper() for e in estudios if e and e.strip()}
    desconocidos = pedidos - ESTUDIOS.keys()
    if desconocidos:
        raise ValueError(f"Estudios desconocidos: {', '.join(sorted(desconocidos))}")
    if not pedidos:
        raise ValueError("Indica al menos un estudio")
    return [c for c in ESTUDIOS if c in pedidos]


def estudios_de(cita: Cita) -> List[str]:
    try:
        return json.loads(cita.estudios or "[]")
    except ValueError:
        return []


def tipos_requeridos(estudios: Iterable[str]) -> List[str]:
    """Contenedores que requieren los estudios (uno por tipo), en el orden del catálogo."""
    tipos = {ESTUDIOS[e]["muestra"] for e in estudios if e in ESTUDIOS}
    return [t for t in TIPOS_MUESTRA if t in tipos]


def indicaciones_de(estudios: Iterable[str]) -> List[str]:
    vistas, salida = set(), []
    for e in estudios:
        txt = INDICACIONES.get(e)
        if txt and txt not in vistas:
            vistas.add(txt)
            salida.append(txt)
    return salida


def codigo_muestra(muestra_id: int) -> str:
    """Código de barras de la muestra: M + 7 dígitos (Code 128)."""
    return f"M{muestra_id:07d}"


def registrar_evento(db: AsyncSession, muestra: Muestra, evento: str, usuario_id: Optional[int],
                     detalle: Optional[str] = None) -> None:
    db.add(MuestraEvento(muestra_id=muestra.id, evento=evento, usuario_id=usuario_id, detalle=detalle))


# ── Muestras ──────────────────────────────────────────────────────────────────

async def crear_muestras(db: AsyncSession, cita: Cita, usuario_id: Optional[int]) -> List[Muestra]:
    """
    Crea las muestras que faltan para los estudios de la cita (idempotente: no duplica un tipo que ya tiene una
    muestra abierta o cerrada con resultado). Devuelve todas las muestras de la cita.
    """
    existentes = (await db.execute(select(Muestra).where(Muestra.cita_id == cita.id))).scalars().all()
    vigentes = {m.tipo for m in existentes if m.estado not in ("rechazada", "perdida")}
    nuevas = []
    for tipo in tipos_requeridos(estudios_de(cita)):
        if tipo in vigentes:
            continue
        m = Muestra(cita_id=cita.id, paciente_id=cita.paciente_id, tipo=tipo, estado="pendiente")
        db.add(m)
        await db.flush()
        m.codigo = codigo_muestra(m.id)
        registrar_evento(db, m, "etiqueta", usuario_id)
        nuevas.append(m)
    await db.flush()
    return list(existentes) + nuevas


async def actualizar_estado_cita(db: AsyncSession, cita: Cita) -> None:
    """La cita pasa a `tomada` cuando ninguna de sus muestras sigue pendiente de toma."""
    if cita.estado not in ("llego", "tomada"):
        return
    muestras = (await db.execute(select(Muestra).where(Muestra.cita_id == cita.id))).scalars().all()
    if muestras and all(m.estado != "pendiente" for m in muestras):
        cita.estado = "tomada"
    elif cita.estado == "tomada":
        cita.estado = "llego"


async def _hay_resultado(db: AsyncSession, muestra: Muestra, fecha: date) -> bool:
    tipo = TIPOS_MUESTRA.get(muestra.tipo)
    if not tipo:
        return False
    hasta = fecha + timedelta(days=VENTANA_RESULTADO_DIAS)
    if tipo["pruebas"]:
        q = (select(Resultado.id).join(Prueba, Prueba.id == Resultado.prueba_id).where(
            Resultado.paciente_id == muestra.paciente_id,
            Prueba.codigo.in_(tipo["pruebas"]),
            Resultado.fecha_toma >= fecha, Resultado.fecha_toma <= hasta,
        ).limit(1))
        if (await db.execute(q)).first():
            return True
    if tipo["ego"]:
        q = select(ExamenOrina.id).where(
            ExamenOrina.paciente_id == muestra.paciente_id,
            ExamenOrina.fecha_toma >= fecha, ExamenOrina.fecha_toma <= hasta,
        ).limit(1)
        if (await db.execute(q)).first():
            return True
    return False


async def sincronizar_resultados(db: AsyncSession, muestras: Iterable[Muestra]) -> int:
    """
    Cierra (`con_resultado`) las muestras abiertas que ya tienen resultado cargado. Las muestras deben traer su
    cita cargada. Devuelve cuántas se cerraron (sin confirmar la transacción).
    """
    cerradas = 0
    for m in muestras:
        if m.estado not in ("tomada", "recibida", "pendiente") or m.cita is None:
            continue
        if await _hay_resultado(db, m, m.cita.fecha):
            anterior = m.estado
            m.estado = "con_resultado"
            m.resultado_at = ahora()
            registrar_evento(db, m, "resultado", None,
                             "Resultado cargado" + (" (sin registro de toma)" if anterior == "pendiente" else ""))
            cerradas += 1
    return cerradas


async def resultados_huerfanos(db: AsyncSession, desde: date, hasta: date) -> List[dict]:
    """
    Resultados (Vitros / UC-1000) de personas del servicio externo que no corresponden a ninguna cita con llegada
    en los días previos: posible etiqueta equivocada o persona registrada sin cita. Se excluyen las campañas
    escolares (folio de tamiz) y las fechas anteriores a la primera cita del sistema.
    """
    primera = (await db.execute(select(Cita.fecha).order_by(Cita.fecha).limit(1))).scalar()
    if primera is None:
        return []
    desde = max(desde, primera)
    filas = (await db.execute(
        select(Resultado.paciente_id, Resultado.fecha_toma, Prueba.codigo, Resultado.fuente)
        .join(Prueba, Prueba.id == Resultado.prueba_id)
        .join(Paciente, Paciente.id == Resultado.paciente_id)
        .where(Resultado.fecha_toma >= desde, Resultado.fecha_toma <= hasta,
               Paciente.folio_tamiz.is_(None),
               or_(Paciente.origen.is_(None), Paciente.origen == "servicio_externo"))
    )).all()
    grupos: dict = {}
    for pid, fecha, codigo, fuente in filas:
        g = grupos.setdefault((pid, fecha), {"pruebas": set(), "fuentes": set()})
        g["pruebas"].add(codigo)
        if fuente:
            g["fuentes"].add(fuente)

    salida = []
    for (pid, fecha), g in sorted(grupos.items(), key=lambda kv: kv[0][1], reverse=True):
        cita = (await db.execute(select(Cita.id).where(
            Cita.paciente_id == pid,
            Cita.fecha >= fecha - timedelta(days=VENTANA_RESULTADO_DIAS), Cita.fecha <= fecha,
            Cita.estado.in_(("llego", "tomada")),
        ).limit(1))).first()
        if cita:
            continue
        p = await db.get(Paciente, pid)
        salida.append({
            "paciente_id": pid,
            "paciente": " ".join(x for x in (p.nombre, p.apellido, p.apellido_materno) if x),
            "identificacion": p.identificacion,
            "fecha_toma": fecha,
            "pruebas": sorted(g["pruebas"]),
            "fuentes": sorted(g["fuentes"]),
        })
    return salida


# ── Etiquetas ─────────────────────────────────────────────────────────────────

ANCHO_ETIQUETA_MM = 50
ALTO_ETIQUETA_MM = 25


def _edad(fecha_nacimiento: Optional[date], hoy: date) -> Optional[int]:
    if not fecha_nacimiento:
        return None
    return hoy.year - fecha_nacimiento.year - ((hoy.month, hoy.day) < (fecha_nacimiento.month, fecha_nacimiento.day))


def _recortar(c, texto: str, fuente: str, tam: float, ancho: float) -> str:
    while texto and c.stringWidth(texto, fuente, tam) > ancho:
        texto = texto[:-1]
    return texto


def generar_etiquetas_pdf(muestras: List[Muestra], copias: int = 1) -> bytes:
    """
    PDF con una etiqueta de 50 × 25 mm por página (impresoras térmicas). Cada muestra debe traer `cita` y
    `paciente` cargados. Contenido: nombre, edad/sexo, tipo de muestra, petición, fecha y código de barras.
    """
    from reportlab.graphics.barcode import code128
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    ancho, alto = ANCHO_ETIQUETA_MM * mm, ALTO_ETIQUETA_MM * mm
    margen = 1.5 * mm
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(ancho, alto))
    c.setTitle("Etiquetas de muestras")
    for m in muestras:
        p, cita = m.paciente, m.cita
        nombre = " ".join(x for x in (p.apellido, p.apellido_materno, p.nombre) if x).upper()
        edad = _edad(p.fecha_nacimiento, cita.fecha)
        datos = " · ".join(x for x in (
            f"{edad} a" if edad is not None else None, p.sexo,
            f"Pet. {cita.id_peticion}" if cita.id_peticion else None,
        ) if x)
        tipo = TIPOS_MUESTRA.get(m.tipo, {}).get("abreviatura", m.tipo.upper())
        estudios = "/".join(e for e in estudios_de(cita) if ESTUDIOS.get(e, {}).get("muestra") == m.tipo)
        for _ in range(max(1, copias)):
            y = alto - margen - 2.2 * mm
            c.setFont("Helvetica-Bold", 7)
            c.drawString(margen, y, _recortar(c, nombre, "Helvetica-Bold", 7, ancho - 2 * margen))
            y -= 2.8 * mm
            c.setFont("Helvetica", 6)
            c.drawString(margen, y, _recortar(c, datos, "Helvetica", 6, ancho - 2 * margen))
            y -= 2.6 * mm
            c.setFont("Helvetica-Bold", 6.5)
            c.drawString(margen, y, f"{tipo}  {estudios}")
            c.setFont("Helvetica", 6)
            c.drawRightString(ancho - margen, y, cita.fecha.strftime("%d/%m/%Y"))

            barra = code128.Code128(m.codigo, barHeight=8 * mm, barWidth=0.3 * mm, quiet=False)
            x = max(margen, (ancho - barra.width) / 2)
            barra.drawOn(c, x, margen + 2.4 * mm)
            c.setFont("Helvetica", 6)
            c.drawCentredString(ancho / 2, margen, m.codigo)
            c.showPage()
    c.save()
    return buf.getvalue()
