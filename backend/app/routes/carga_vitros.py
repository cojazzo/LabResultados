"""
Página de carga del Excel del Vitros para los químicos del CHMH.

Se publica por un subdominio propio del túnel de Cloudflare (nginx del frontend, puerto 8081), que solo sirve la
página /carga-vitros y esta API. Delante va Cloudflare Access: la persona entra con su correo y un código de un solo
uso. Aquí se verifica de nuevo, sin confiar en el túnel:
  1. el JWT que Cloudflare Access firma (header Cf-Access-Jwt-Assertion): firma con las llaves públicas del equipo,
     audiencia (AUD) e emisor;
  2. que el correo esté en VITROS_CARGA_CORREOS.
Si falta la configuración, la página responde 503 (desactivada).

- GET  /carga-vitros/sesion   correo con el que se entró
- POST /carga-vitros/subir    un Excel del Vitros -> resumen de la carga (sin datos de pacientes)
- GET  /carga-vitros/cargas   últimas cargas hechas desde la página por ese correo

El archivo se procesa igual que la carga manual (process_excel_file), solo si tiene el formato del Vitros y no se
cargó antes. No envía nada a pacientes.
"""
import json
import time
from collections import defaultdict, deque
from functools import lru_cache

import jwt
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.database import get_db
from app.models import Lote
from app.services.vitros_correo import cargar_excel_vitros, lista_remitentes, remitente_autorizado

router = APIRouter(prefix="/carga-vitros", tags=["Carga del Vitros (página externa)"])

MAX_BYTES = 15 * 1024 * 1024
MAX_SUBIDAS_POR_HORA = 30
DESCRIPCION = "Página de carga del Vitros — {correo}"
_subidas: dict[str, deque] = defaultdict(deque)


@lru_cache(maxsize=4)
def _cliente_llaves(team_domain: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"https://{team_domain}/cdn-cgi/access/certs", cache_keys=True, lifespan=3600)


def _llave_publica(token: str, team_domain: str):
    """Llave pública de Cloudflare Access con la que se firmó el token (se cachea una hora)."""
    return _cliente_llaves(team_domain).get_signing_key_from_jwt(token).key


async def usuario_access(request: Request) -> str:
    """Correo verificado de quien entró por Cloudflare Access, o error."""
    s = get_settings()
    team = (s.CF_ACCESS_TEAM_DOMAIN or "").strip().removeprefix("https://").rstrip("/")
    aud = (s.CF_ACCESS_AUD or "").strip()
    autorizados = lista_remitentes(s.VITROS_CARGA_CORREOS)
    if not team or not aud or not autorizados:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "La página de carga del Vitros no está configurada.")
    token = request.headers.get("cf-access-jwt-assertion") or request.cookies.get("CF_Authorization")
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Entra por el enlace de la página de carga del Vitros.")
    try:
        llave = await run_in_threadpool(_llave_publica, token, team)
        datos = jwt.decode(token, llave, algorithms=["RS256"], audience=aud, issuer=f"https://{team}",
                           options={"require": ["exp", "iat", "aud", "iss"]})
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "La sesión no es válida o caducó. Vuelve a entrar.")
    correo = (datos.get("email") or "").strip().lower()
    if not remitente_autorizado(correo, autorizados):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Este correo no está autorizado para cargar el Excel del Vitros.")
    return correo


def _limite(correo: str) -> None:
    ahora = time.monotonic()
    cola = _subidas[correo]
    while cola and ahora - cola[0] > 3600:
        cola.popleft()
    if len(cola) >= MAX_SUBIDAS_POR_HORA:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Demasiadas cargas en la última hora. Intenta más tarde.")
    cola.append(ahora)


def _errores_sin_datos(errores: list) -> list[dict]:
    """Solo fila, columna y mensaje: nunca el valor de la celda."""
    return [{"fila": e.get("fila"), "columna": e.get("columna"), "error": e.get("error")}
            for e in errores if isinstance(e, dict)]


@router.get("/sesion")
async def sesion(correo: str = Depends(usuario_access)):
    return {"correo": correo, "max_mb": MAX_BYTES // (1024 * 1024)}


@router.post("/subir")
async def subir(archivo: UploadFile = File(...), correo: str = Depends(usuario_access),
                db: AsyncSession = Depends(get_db)):
    _limite(correo)
    nombre = (archivo.filename or "vitros.xlsx").replace("\\", "/").rsplit("/", 1)[-1][:150]
    contenido = await archivo.read(MAX_BYTES + 1)
    if len(contenido) > MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "El archivo pasa de 15 MB.")
    if not contenido:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El archivo está vacío.")
    r = await cargar_excel_vitros(db, contenido, nombre, DESCRIPCION.format(correo=correo))
    if r["estado"] == "cargado":
        r["errores"] = _errores_sin_datos(r.get("errores") or [])
    return r


@router.get("/cargas")
async def cargas(correo: str = Depends(usuario_access), db: AsyncSession = Depends(get_db)):
    filas = (await db.execute(
        select(Lote).where(Lote.descripcion == DESCRIPCION.format(correo=correo))
        .order_by(desc(Lote.id)).limit(10))).scalars().all()
    return [{"lote_id": l.id, "archivo": l.nombre, "fecha": l.fecha_carga, "estado": l.estado,
             "total": l.total_registros, "exitosos": l.registros_exitosos, "con_error": l.registros_error}
            for l in filas]
