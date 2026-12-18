#!/usr/bin/env python3
"""
EWS Email Server - Sistema de envío de emails para LabResultados
Utiliza Exchange Web Services del Gobierno de Aguascalientes
Soporta adjuntos en Base64.
"""

import os
import logging
import base64
from typing import Optional, List
from pydantic import BaseModel
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import JSONResponse
import uvicorn

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Intentar importar exchangelib
try:
    from exchangelib import Account, Configuration, Credentials, NTLM, Message, Mailbox, HTMLBody, FileAttachment, Folder
    from exchangelib.errors import ErrorFolderNotFound
    from exchangelib.protocol import BaseProtocol, NoVerifyHTTPAdapter
except ImportError as e:
    logger.error(f"exchangelib no instalado: {e}")
    logger.error("Instala con: pip3 install exchangelib --break-system-packages")

# Variables de entorno — obligatorias, sin defaults
EWS_USERNAME = os.getenv('EWS_USERNAME')
EWS_PASSWORD = os.getenv('EWS_PASSWORD')
EWS_EMAIL = os.getenv('EWS_EMAIL')
EWS_URL = os.getenv('EWS_URL')
API_KEY = os.getenv('EWS_API_KEY')

# Validación al arranque: fallar rápido si falta variable obligatoria
_missing = [k for k, v in {
    'EWS_USERNAME': EWS_USERNAME,
    'EWS_PASSWORD': EWS_PASSWORD,
    'EWS_EMAIL': EWS_EMAIL,
    'EWS_URL': EWS_URL,
    'EWS_API_KEY': API_KEY,
}.items() if not v]

if _missing:
    _vars = ', '.join(_missing)
    logger.critical(f"🚨 Variables de entorno obligatorias no configuradas: {_vars}")
    logger.critical("El servicio EWS no puede arrancar sin estas variables. Revisa tu .env")
    raise SystemExit(1)

# Modelos Pydantic
class Attachment(BaseModel):
    filename: str
    content_base64: str

class EmailRequest(BaseModel):
    """Modelo de solicitud para enviar email"""
    to: str  # Puede ser comma-separated
    subject: str
    body: str
    is_html: bool = False
    cc: Optional[str] = None
    bcc: Optional[str] = None
    attachments: Optional[List[Attachment]] = None

class EmailResponse(BaseModel):
    """Modelo de respuesta"""
    success: bool
    message: str
    to: List[str] = []
    subject: Optional[str] = None
    error: Optional[str] = None

# Crear aplicación FastAPI
app = FastAPI(
    title="EWS Email Service",
    description="Sistema de envío de emails para LabResultados via EWS (Soporte Base64)",
    version="1.1.0"
)

@app.get("/health")
async def health():
    """Verificar estado del servidor"""
    return {
        "status": "ok",
        "ews_configured": bool(EWS_PASSWORD),
        "ews_email": EWS_EMAIL,
        "version": "1.1.0"
    }

@app.post("/send-email", response_model=EmailResponse)
async def send_email(request: EmailRequest, x_api_key: Optional[str] = Header(None)):
    """
    Enviar email con adjuntos via EWS
    Requiere header X-API-Key con la API key correcta
    """
    
    if x_api_key != API_KEY:
        logger.warning(f"❌ Intento con API key inválida")
        raise HTTPException(status_code=401, detail="API key inválida")
    
    if not EWS_PASSWORD:
        return EmailResponse(
            success=False,
            message="Error: Servidor no configurado",
            error="EWS_PASSWORD no está configurada"
        )
    
    try:
        logger.info(f"📧 Enviando email a: {request.to}")
        
        BaseProtocol.HTTP_ADAPTER_CLS = NoVerifyHTTPAdapter
        config = Configuration(
            server=EWS_URL,
            credentials=Credentials(EWS_USERNAME, EWS_PASSWORD),
            auth_type=NTLM,
        )
        
        account = Account(
            primary_smtp_address=EWS_EMAIL,
            config=config,
            autodiscover=False,
            access_type='delegate'
        )
        
        # Probar conectividad
        _ = account.root
        logger.info("✓ Conectado a EWS")
        
        to_list = [addr.strip() for addr in request.to.split(",")]
        cc_list = [addr.strip() for addr in request.cc.split(",")] if request.cc else []
        bcc_list = [addr.strip() for addr in request.bcc.split(",")] if request.bcc else []
        
        msg = Message(
            account=account,
            subject=request.subject,
            body=request.body,
            to_recipients=[Mailbox(email_address=addr) for addr in to_list],
            cc_recipients=[Mailbox(email_address=addr) for addr in cc_list] if cc_list else [],
            bcc_recipients=[Mailbox(email_address=addr) for addr in bcc_list] if bcc_list else [],
        )
        
        if request.is_html:
            msg.body = HTMLBody(request.body)
        
        if request.attachments:
            for att in request.attachments:
                content_bytes = base64.b64decode(att.content_base64)
                attachment = FileAttachment(name=att.filename, content=content_bytes)
                msg.attachments.append(attachment)
                logger.info(f"📎 Adjunto agregado: {att.filename} ({len(content_bytes)/1024:.1f} KB)")
        msg.send()
        logger.info(f"✅ Email enviado correctamente a {to_list}")
        
        return EmailResponse(
            success=True,
            message="Email enviado exitosamente",
            to=to_list,
            subject=request.subject
        )
        
    except Exception as e:
        error_msg = str(e)
        logger.error(f"❌ Error enviando email: {error_msg}")
        return EmailResponse(
            success=False,
            message="Error procesando solicitud",
            error=error_msg
        )

# ---------------------------------------------------------------------------
# Lectura del buzón: adjuntos de Excel (resultados del Vitros que manda el CHMH)
# ---------------------------------------------------------------------------
# El backend decide qué hacer con cada correo (remitentes autorizados, formato, duplicados); este servicio solo
# lee el buzón, entrega los adjuntos y luego mueve/etiqueta/responde el correo según le indique el backend.

CATEGORIA_IGNORADO = "LabResultados: ignorado"
MAX_ADJUNTO = 15 * 1024 * 1024


def _cuenta():
    BaseProtocol.HTTP_ADAPTER_CLS = NoVerifyHTTPAdapter
    config = Configuration(server=EWS_URL, credentials=Credentials(EWS_USERNAME, EWS_PASSWORD), auth_type=NTLM)
    return Account(primary_smtp_address=EWS_EMAIL, config=config, autodiscover=False, access_type='delegate')


def _verificar_clave(x_api_key):
    if x_api_key != API_KEY:
        logger.warning("❌ Intento con API key inválida")
        raise HTTPException(status_code=401, detail="API key inválida")


def _carpeta(account, nombre):
    """Subcarpeta de la Bandeja de entrada; se crea si no existe."""
    try:
        return account.inbox / nombre
    except ErrorFolderNotFound:
        f = Folder(parent=account.inbox, name=nombre)
        f.save()
        logger.info(f"📁 Carpeta creada: {nombre}")
        return f


@app.get("/buzon/adjuntos")
async def buzon_adjuntos(limite: int = 10, revisar: int = 100, extensiones: str = "xlsx,xls",
                         x_api_key: Optional[str] = Header(None)):
    """
    Correos de la Bandeja de entrada con adjuntos de esas extensiones, del más antiguo al más nuevo.
    Omite los que ya se marcaron como ignorados. Revisa a lo más `revisar` correos recientes con adjuntos.
    """
    _verificar_clave(x_api_key)
    exts = tuple("." + e.strip().lower().lstrip(".") for e in extensiones.split(",") if e.strip())
    try:
        account = _cuenta()
        recientes = list(account.inbox.filter(has_attachments=True).order_by("-datetime_received")[:max(1, min(revisar, 500))])
        mensajes = []
        for item in reversed(recientes):
            if CATEGORIA_IGNORADO in (item.categories or []):
                continue
            adjuntos = []
            for att in item.attachments or []:
                if isinstance(att, FileAttachment) and (att.name or "").lower().endswith(exts):
                    contenido = att.content or b""
                    if len(contenido) > MAX_ADJUNTO:
                        adjuntos.append({"nombre": att.name, "error": "adjunto demasiado grande"})
                        continue
                    adjuntos.append({"nombre": att.name, "contenido_base64": base64.b64encode(contenido).decode()})
            if not adjuntos:
                continue
            mensajes.append({
                "id": item.id, "changekey": item.changekey,
                "remitente": (item.sender.email_address if item.sender else "") or "",
                "asunto": item.subject or "",
                "recibido": item.datetime_received.isoformat() if item.datetime_received else None,
                "adjuntos": adjuntos,
            })
            if len(mensajes) >= limite:
                break
        return {"mensajes": mensajes}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"❌ Error leyendo el buzón: {e}")
        raise HTTPException(status_code=502, detail=f"Error leyendo el buzón: {e}")


class MarcarRequest(BaseModel):
    id: str
    changekey: str
    accion: str  # "mover" | "ignorar"
    carpeta: Optional[str] = None  # para "mover": subcarpeta de la Bandeja de entrada
    respuesta_html: Optional[str] = None  # si viene, se responde al remitente antes de mover


@app.post("/buzon/marcar")
async def buzon_marcar(req: MarcarRequest, x_api_key: Optional[str] = Header(None)):
    """Después de procesar: responde (opcional) y mueve a una carpeta, o etiqueta como ignorado (no se borra nada)."""
    _verificar_clave(x_api_key)
    if req.accion not in ("mover", "ignorar") or (req.accion == "mover" and not req.carpeta):
        raise HTTPException(status_code=422, detail="accion debe ser 'mover' (con carpeta) o 'ignorar'")
    try:
        account = _cuenta()
        item = list(account.fetch(ids=[(req.id, req.changekey)]))[0]
        if isinstance(item, Exception):
            raise HTTPException(status_code=404, detail=f"Correo no encontrado: {item}")
        if req.accion == "ignorar":
            item.categories = list(set((item.categories or []) + [CATEGORIA_IGNORADO]))
            item.save(update_fields=["categories"])
            return {"success": True, "accion": "ignorar"}
        if req.respuesta_html:
            item.reply(subject=f"RE: {item.subject or ''}", body=HTMLBody(req.respuesta_html))
            logger.info(f"↩️ Respuesta enviada a {item.sender.email_address if item.sender else '?'}")
        item.move(_carpeta(account, req.carpeta))
        return {"success": True, "accion": "mover", "carpeta": req.carpeta, "respondido": bool(req.respuesta_html)}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"❌ Error marcando correo: {e}")
        raise HTTPException(status_code=502, detail=f"Error marcando el correo: {e}")


if __name__ == "__main__":
    logger.info("=" * 60)
    logger.info("🚀 Iniciando EWS Email Service para LabResultados")
    logger.info("=" * 60)
    logger.info(f"📧 Email: {EWS_EMAIL}")
    logger.info(f"🔗 URL EWS: {EWS_URL}")
    logger.info(f"👤 Usuario: {EWS_USERNAME}")
    logger.info(f"🔑 API Key configurada: {bool(API_KEY != 'change-me-in-production')}")
    logger.info("=" * 60)
    
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=8765,
        log_level="info"
    )
