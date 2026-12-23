"""
Página de carga del Excel del Vitros para los químicos del CHMH.

Se publica por un subdominio propio del túnel de Cloudflare (nginx del frontend, puerto 8081), que solo sirve la
página /carga-vitros y esta API. Entran los usuarios de LabResultados con rol Químico (ROLES_CARGA_VITROS); los
demás roles (admin, técnicos) no entran por aquí, así que esas cuentas no quedan expuestas a internet. La sesión de
esta página solo sirve para subir el Excel y ver sus cargas: no da acceso al panel ni al resto de la API.

- POST /carga-vitros/entrar   usuario + contraseña -> token de la página (8 h)
- GET  /carga-vitros/sesion   usuario con el que se entró
- POST /carga-vitros/subir    un Excel del Vitros -> resumen de la carga (sin datos de pacientes)
- GET  /carga-vitros/cargas   últimas cargas de ese usuario

Protección del login: mensaje igual para cualquier fallo, bloqueo de la cuenta tras 5 intentos fallidos (15 min) y de
la IP tras 20; además nginx limita peticiones por IP. El token lleva audiencia propia: no sirve en el panel, y los del
panel no sirven aquí.

El Excel se procesa igual que la carga manual (process_excel_file), solo si tiene el formato del Vitros y no se cargó
antes. No envía nada a pacientes.
"""
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, File, Header, HTTPException, Request, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.security import ROLES_CARGA_VITROS, get_password_hash, verify_password
from app.database import get_db
from app.models import Lote, User
from app.services.vitros_correo import cargar_excel_vitros

router = APIRouter(prefix="/carga-vitros", tags=["Carga del Vitros (página externa)"])

AUDIENCIA = "carga-vitros"
DURACION_SESION = timedelta(hours=8)
MAX_BYTES = 15 * 1024 * 1024
MAX_SUBIDAS_POR_HORA = 30
MAX_FALLOS_USUARIO = 5
MAX_FALLOS_IP = 20
VENTANA_FALLOS = 15 * 60  # segundos
DESCRIPCION = "Página de carga del Vitros — {usuario}"
CREDENCIALES_INVALIDAS = "Usuario o contraseña incorrectos."
_HASH_FALSO = get_password_hash("contraseña-que-nadie-usa")  # mismo tiempo de respuesta si el usuario no existe

_subidas: dict[str, deque] = defaultdict(deque)
_fallos: dict[str, deque] = defaultdict(deque)


class Entrada(BaseModel):
    usuario: str
    contrasena: str


def _recientes(cola: deque, ventana: float) -> deque:
    ahora = time.monotonic()
    while cola and ahora - cola[0] > ventana:
        cola.popleft()
    return cola


def _ip(request: Request) -> str:
    return request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "?")


def _bloqueado(clave: str, maximo: int) -> bool:
    return len(_recientes(_fallos[clave], VENTANA_FALLOS)) >= maximo


@router.post("/entrar")
async def entrar(datos: Entrada, request: Request, db: AsyncSession = Depends(get_db)):
    usuario = datos.usuario.strip()
    k_usuario, k_ip = f"u:{usuario.lower()}", f"ip:{_ip(request)}"
    if _bloqueado(k_usuario, MAX_FALLOS_USUARIO) or _bloqueado(k_ip, MAX_FALLOS_IP):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Demasiados intentos fallidos. Espera 15 minutos e inténtalo de nuevo.")
    user = (await db.execute(select(User).where(User.username == usuario))).scalar_one_or_none()
    valida = verify_password(datos.contrasena, user.hashed_password if user else _HASH_FALSO)
    if not (user and valida and user.is_active and user.rol in ROLES_CARGA_VITROS):
        ahora = time.monotonic()
        _fallos[k_usuario].append(ahora)
        _fallos[k_ip].append(ahora)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, CREDENCIALES_INVALIDAS)
    _fallos.pop(k_usuario, None)
    s = get_settings()
    ahora = datetime.now(timezone.utc)
    token = jwt.encode({"sub": user.username, "aud": AUDIENCIA, "iat": ahora, "exp": ahora + DURACION_SESION},
                       s.SECRET_KEY, algorithm=s.ALGORITHM)
    return {"token": token, "usuario": user.username, "nombre": user.nombre_completo}


async def usuario_carga(authorization: str = Header(None), db: AsyncSession = Depends(get_db)) -> User:
    """Usuario activo con rol de químico, a partir del token de esta página."""
    no_valida = HTTPException(status.HTTP_401_UNAUTHORIZED, "La sesión no es válida o caducó. Vuelve a entrar.")
    if not authorization or not authorization.startswith("Bearer "):
        raise no_valida
    s = get_settings()
    try:
        datos = jwt.decode(authorization[7:], s.SECRET_KEY, algorithms=[s.ALGORITHM], audience=AUDIENCIA,
                           options={"require": ["exp", "aud", "sub"]})
    except jwt.PyJWTError:
        raise no_valida
    user = (await db.execute(select(User).where(User.username == datos["sub"]))).scalar_one_or_none()
    if not user or not user.is_active or user.rol not in ROLES_CARGA_VITROS:
        raise no_valida
    return user


def _limite_subidas(usuario: str) -> None:
    cola = _recientes(_subidas[usuario], 3600)
    if len(cola) >= MAX_SUBIDAS_POR_HORA:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Demasiadas cargas en la última hora. Intenta más tarde.")
    cola.append(time.monotonic())


def _errores_sin_datos(errores: list) -> list[dict]:
    """Solo fila, columna y mensaje: nunca el valor de la celda."""
    return [{"fila": e.get("fila"), "columna": e.get("columna"), "error": e.get("error")}
            for e in errores if isinstance(e, dict)]


@router.get("/sesion")
async def sesion(user: User = Depends(usuario_carga)):
    return {"usuario": user.username, "nombre": user.nombre_completo, "max_mb": MAX_BYTES // (1024 * 1024)}


@router.post("/subir")
async def subir(archivo: UploadFile = File(...), user: User = Depends(usuario_carga),
                db: AsyncSession = Depends(get_db)):
    _limite_subidas(user.username)
    nombre = (archivo.filename or "vitros.xlsx").replace("\\", "/").rsplit("/", 1)[-1][:150]
    contenido = await archivo.read(MAX_BYTES + 1)
    if len(contenido) > MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "El archivo pasa de 15 MB.")
    if not contenido:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El archivo está vacío.")
    r = await cargar_excel_vitros(db, contenido, nombre, DESCRIPCION.format(usuario=user.username),
                                  usuario_id=user.id)
    if r["estado"] == "cargado":
        r["errores"] = _errores_sin_datos(r.get("errores") or [])
    return r


@router.get("/cargas")
async def cargas(user: User = Depends(usuario_carga), db: AsyncSession = Depends(get_db)):
    filas = (await db.execute(
        select(Lote).where(Lote.usuario_id == user.id, Lote.descripcion == DESCRIPCION.format(usuario=user.username))
        .order_by(desc(Lote.id)).limit(10))).scalars().all()
    return [{"lote_id": l.id, "archivo": l.nombre, "fecha": l.fecha_carga, "estado": l.estado,
             "total": l.total_registros, "exitosos": l.registros_exitosos, "con_error": l.registros_error}
            for l in filas]
