import os
from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager

from app.config import get_settings
from app.database import engine, Base
from app.core.security import get_password_hash

# Importar routers
from app.routes.auth import router as auth_router
from app.routes.excel_upload import router as upload_router
from app.routes.resultados import router as resultados_router
from app.routes.reportes import router as reportes_router
from app.routes.envios import router as envios_router
from app.routes.dashboard import router as dashboard_router
from app.routes.catalogos import pruebas_router
from app.routes.pacientes import router as pacientes_router
from app.routes.pacientes_alta import router as pacientes_alta_router
from app.routes.automation import router as automation_router
from app.routes.quimicos import router as quimicos_router
from app.routes.ego import router as ego_router
from app.routes.campanas import router as campanas_router
from app.routes.citas import router as citas_router, router_agenda as agenda_router, router_muestras as muestras_router
from app.routes.publico import router as publico_router
from app.routes.equipos import router as equipos_router, router_entrada as equipos_entrada_router
from app.routes.carga_vitros import router as carga_vitros_router
from app.routes.integraciones import router as integraciones_router, router_forms as integraciones_forms_router, router_peticiones as integraciones_peticiones_router, router_vitros as integraciones_vitros_router

settings = get_settings()

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup actions
    # 1. Asegurar directorios de almacenamiento
    os.makedirs(settings.PDF_STORAGE_PATH, exist_ok=True)
    os.makedirs("./storage/emails", exist_ok=True)
    os.makedirs("./storage/whatsapp", exist_ok=True)
    
    # 2. Crear tablas de base de datos si no existen
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
            
    # 3. Insertar usuario administrador por defecto si no existe
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy import select
    from app.models import User
    from app.database import AsyncSessionLocal
    
    async with AsyncSessionLocal() as session:
        async with session.begin():
            stmt = select(User).where(User.username == "admin")
            result = await session.execute(stmt)
            admin_user = result.scalar_one_or_none()
            
            if not admin_user:
                admin_password = os.getenv("ADMIN_DEFAULT_PASSWORD")
                if not admin_password:
                    raise RuntimeError(
                        "ADMIN_DEFAULT_PASSWORD no está configurada. "
                        "Define esta variable en tu .env antes de arrancar el backend."
                    )
                new_admin = User(
                    username="admin",
                    email="admin@labsanrafael.com",
                    hashed_password=get_password_hash(admin_password),
                    nombre_completo="Administrador General",
                    rol="admin",
                    is_active=True,
                    is_superuser=True
                )
                session.add(new_admin)
                print("✅ Usuario admin creado con la contraseña de ADMIN_DEFAULT_PASSWORD")
    yield
    # Shutdown actions
    await engine.dispose()

app = FastAPI(
    title="LabResultados API",
    description="Sistema de Gestión de Resultados de Laboratorio Clínico",
    version="1.0.0",
    lifespan=lifespan
)

# Configuración de CORS
origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8080",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Montar almacenamiento estático para PDFs
# Esto permite acceder directamente a los PDFs vía http://localhost:8000/storage/pdfs/...
os.makedirs("./storage", exist_ok=True)
app.mount("/storage", StaticFiles(directory="./storage"), name="storage")

# Incluir routers bajo el prefijo /api
app.include_router(auth_router, prefix="/api")
app.include_router(upload_router, prefix="/api")
app.include_router(resultados_router, prefix="/api")
app.include_router(reportes_router, prefix="/api")
app.include_router(envios_router, prefix="/api")
app.include_router(dashboard_router, prefix="/api")
app.include_router(pruebas_router, prefix="/api")
app.include_router(pacientes_router, prefix="/api")
app.include_router(pacientes_alta_router, prefix="/api")

app.include_router(automation_router, prefix="/api")
app.include_router(quimicos_router, prefix="/api")
app.include_router(ego_router, prefix="/api")
app.include_router(campanas_router, prefix="/api")
app.include_router(agenda_router, prefix="/api")
app.include_router(citas_router, prefix="/api")
app.include_router(muestras_router, prefix="/api")
app.include_router(publico_router, prefix="/api")
app.include_router(integraciones_router, prefix="/api")
app.include_router(integraciones_forms_router, prefix="/api")
app.include_router(integraciones_peticiones_router, prefix="/api")
app.include_router(integraciones_vitros_router, prefix="/api")
app.include_router(carga_vitros_router, prefix="/api")
app.include_router(equipos_entrada_router, prefix="/api")
app.include_router(equipos_router, prefix="/api")

@app.get("/health")
async def health_check():
    return {"status": "ok", "service": "LabResultados Backend"}
