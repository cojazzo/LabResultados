"""
Carga automática del Excel del Vitros que el CHMH manda por correo al buzón del laboratorio (EWS_EMAIL).

Ciclo (lo dispara n8n cada pocos minutos con POST /api/integraciones/vitros/revisar-correo):
  1. Se piden al servicio `ews` los correos de la Bandeja de entrada con adjuntos .xlsx/.xls.
  2. Remitente no autorizado (VITROS_REMITENTES) -> el correo se etiqueta "ignorado" y no se toca más.
  3. Cada Excel se procesa igual que la carga manual (process_excel_file), solo si tiene el formato del Vitros
     y no se cargó antes (huella SHA-256 del archivo en lotes_carga).
  4. Se contesta al remitente con el resumen y el correo se mueve a "Vitros procesados". Nada se borra.

No envía nada a pacientes: solo reemplaza el paso de subir el Excel a mano.
"""

import base64
import hashlib
import html
import io
import json
import logging
from typing import Optional, Protocol

import httpx
import pandas as pd
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Lote
from app.services.excel_parser import process_excel_file
from app.utils.validators import normalize_column_name

logger = logging.getLogger(__name__)

EXTENSIONES = (".xlsx", ".xls")
MAX_ERRORES_RESPUESTA = 15


# ---------------------------------------------------------------------------
# Reglas
# ---------------------------------------------------------------------------

def lista_remitentes(valor: Optional[str] = None) -> list[str]:
    valor = get_settings().VITROS_REMITENTES if valor is None else valor
    return [r.strip().lower() for r in (valor or "").split(",") if r.strip()]


def remitente_autorizado(correo: str, autorizados: list[str]) -> bool:
    """Correo exacto, o dominio si la entrada empieza con @ (p. ej. '@hidalgo.gob.mx')."""
    correo = (correo or "").strip().lower()
    if not correo or "@" not in correo:
        return False
    dominio = "@" + correo.rsplit("@", 1)[1]
    return any(correo == a or (a.startswith("@") and dominio == a) for a in autorizados)


def es_formato_vitros(contenido: bytes) -> bool:
    """Mismo criterio que process_excel_file usa para el formato de visitas del sistema del hospital."""
    try:
        cols = {normalize_column_name(c) for c in pd.read_excel(io.BytesIO(contenido), nrows=0).columns}
    except Exception:
        return False
    return bool(cols & {"nts", "sexo_del_paciente", "edad_del_paciente"})


async def cargar_excel_vitros(db: AsyncSession, contenido: bytes, nombre: str, origen: str,
                             usuario_id: Optional[int] = None) -> dict:
    """Carga un Excel del Vitros (sin duplicar). `origen` queda como descripción del lote. Devuelve {estado, lote_id, ...}.
    Hace commit. Lo usan la carga por correo y la página de carga del Vitros."""
    huella = hashlib.sha256(contenido).hexdigest()
    previo = (await db.execute(select(Lote).where(Lote.archivo_sha256 == huella).limit(1))).scalar_one_or_none()
    if previo:
        return {"archivo": nombre, "estado": "duplicado", "lote_id": previo.id,
                "mensaje": f"Este archivo ya se había cargado (lote {previo.id})."}
    if not nombre.lower().endswith(EXTENSIONES):
        return {"archivo": nombre, "estado": "rechazado", "mensaje": "No es un archivo de Excel."}
    if not es_formato_vitros(contenido):
        return {"archivo": nombre, "estado": "rechazado",
                "mensaje": "No tiene el formato del Excel del Vitros (no se encontraron las columnas NTS/sexo/edad)."}
    try:
        lote = await process_excel_file(db=db, file_content=contenido, filename=nombre, usuario_id=usuario_id)
    except Exception as e:  # no reintentar en cada vuelta: se registra y se contesta
        await db.rollback()
        logger.exception("Error procesando Excel del Vitros (%s)", nombre)
        lote = Lote(nombre=nombre, usuario_id=usuario_id, estado="error", total_registros=0, registros_exitosos=0, registros_error=0,
                    log_errores=json.dumps([{"error": f"Error interno al procesar: {e}"}], ensure_ascii=False))
        db.add(lote)
    lote.descripcion = origen[:250]
    lote.archivo_sha256 = huella
    await db.commit()
    await db.refresh(lote)
    errores = []
    if lote.log_errores:
        try:
            errores = json.loads(lote.log_errores)
        except ValueError:
            errores = [{"error": lote.log_errores}]
    return {"archivo": nombre, "estado": "cargado", "lote_id": lote.id, "lote_estado": lote.estado,
            "total": lote.total_registros, "exitosos": lote.registros_exitosos,
            "con_error": lote.registros_error, "errores": errores}


# ---------------------------------------------------------------------------
# Respuesta al remitente
# ---------------------------------------------------------------------------

def respuesta_html(resultados: list[dict]) -> str:
    partes = ["<p>Recibimos su correo en LabResultados. Resumen de la carga automática:</p><ul>"]
    for r in resultados:
        a = html.escape(r["archivo"])
        if r["estado"] == "cargado":
            partes.append(f"<li><b>{a}</b>: {r['exitosos']} de {r['total']} filas cargadas"
                          + (f", <b>{r['con_error']} con error</b>" if r["con_error"] else "") + ".</li>")
        else:
            partes.append(f"<li><b>{a}</b>: no se cargó. {html.escape(r['mensaje'])}</li>")
    partes.append("</ul>")
    errores = [e for r in resultados if r["estado"] == "cargado" for e in r.get("errores") or []]
    if errores:
        partes.append("<p>Filas con error:</p><ul>")
        for e in errores[:MAX_ERRORES_RESPUESTA]:
            fila = f"Fila {e.get('fila')}: " if e.get("fila") not in (None, "", 0) else ""
            partes.append(f"<li>{html.escape(fila + str(e.get('error', '')))}</li>")
        if len(errores) > MAX_ERRORES_RESPUESTA:
            partes.append(f"<li>… y {len(errores) - MAX_ERRORES_RESPUESTA} más (ver el lote en LabResultados).</li>")
        partes.append("</ul>")
    partes.append("<p>Mensaje automático. Si algo no corresponde, responda a este correo.</p>")
    return "".join(partes)


# ---------------------------------------------------------------------------
# Ciclo de revisión del buzón
# ---------------------------------------------------------------------------

class ClienteBuzon(Protocol):
    async def adjuntos(self) -> list[dict]: ...
    async def marcar(self, mensaje: dict, accion: str, carpeta: Optional[str] = None,
                     respuesta: Optional[str] = None) -> None: ...


class ClienteEws:
    """Habla con el servicio ews (backend/email_service)."""

    def __init__(self):
        s = get_settings()
        self.url, self.clave = s.EWS_SERVICE_URL.rstrip("/"), s.EWS_API_KEY or ""

    async def adjuntos(self) -> list[dict]:
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.get(f"{self.url}/buzon/adjuntos", headers={"X-API-Key": self.clave},
                            params={"limite": 10, "extensiones": "xlsx,xls"})
            r.raise_for_status()
            return r.json()["mensajes"]

    async def marcar(self, mensaje, accion, carpeta=None, respuesta=None) -> None:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(f"{self.url}/buzon/marcar", headers={"X-API-Key": self.clave}, json={
                "id": mensaje["id"], "changekey": mensaje["changekey"], "accion": accion,
                "carpeta": carpeta, "respuesta_html": respuesta})
            r.raise_for_status()


async def revisar_buzon(db: AsyncSession, cliente: Optional[ClienteBuzon] = None) -> dict:
    s = get_settings()
    autorizados = lista_remitentes()
    if not autorizados:
        return {"estado": "sin_configurar",
                "mensaje": "VITROS_REMITENTES está vacío: no se procesa ningún correo.", "correos": []}
    cliente = cliente or ClienteEws()
    correos = []
    for m in await cliente.adjuntos():
        remitente = m.get("remitente", "")
        if not remitente_autorizado(remitente, autorizados):
            await cliente.marcar(m, "ignorar")
            correos.append({"remitente": remitente, "asunto": m.get("asunto"), "estado": "ignorado"})
            continue
        resultados = []
        for adj in m.get("adjuntos", []):
            if "contenido_base64" not in adj:
                resultados.append({"archivo": adj.get("nombre", "?"), "estado": "rechazado",
                                   "mensaje": adj.get("error", "No se pudo leer el adjunto.")})
                continue
            try:
                contenido = base64.b64decode(adj["contenido_base64"])
            except ValueError:
                resultados.append({"archivo": adj.get("nombre", "?"), "estado": "rechazado",
                                   "mensaje": "Adjunto ilegible."})
                continue
            resultados.append(await cargar_excel_vitros(
                db, contenido, adj.get("nombre", "vitros.xlsx"),
                f"Excel del Vitros por correo — {remitente}: {m.get('asunto', '')}"))
        await cliente.marcar(m, "mover", s.VITROS_CARPETA_PROCESADOS,
                             respuesta_html(resultados) if s.VITROS_RESPONDER else None)
        correos.append({"remitente": remitente, "asunto": m.get("asunto"), "estado": "procesado",
                        "archivos": [{k: v for k, v in r.items() if k != "errores"} for r in resultados]})
    return {"estado": "ok", "correos": correos}
