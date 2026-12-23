from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache
from typing import Optional
import os

class Settings(BaseSettings):
    DATABASE_URL: str = "sqlite+aiosqlite:///./lab_resultados.db"
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    SYSTEM_API_KEY: str

    # Configuración del Laboratorio
    LAB_NAME: str = "Laboratorio Clínico"
    LAB_ADDRESS: str = "Av. Gómez Morín S/N Col. la Estación C.P. 20180, Aguascalientes, Ags. Fideicomiso complejo Tres Centurias (a un costado del CHMH)"
    LAB_PHONE: str = "449 459 57 97"
    # Sedes de toma para el autorregistro: antes de SEDE_HORA_CAMBIO se atiende en el INAER y a partir de esa
    # hora en el laboratorio (LAB_ADDRESS, junto al CHMH).
    SEDE_HORA_CAMBIO: str = "10:00"
    SEDE_TEMPRANA_NOMBRE: str = "Instituto de Atención Integral de Enfermedades Renales (INAER)"
    SEDE_TEMPRANA_DIRECCION: str = "Av. de la Convención de 1914 Ote. 102, Col. del Trabajo, C.P. 20180, Aguascalientes, Ags."
    SEDE_TEMPRANA_MAPS: str = ("https://www.google.com/maps/search/?api=1&query="
                               "Instituto+de+Atenci%C3%B3n+Integral+de+Enfermedades+Renales+Aguascalientes")
    SEDE_LAB_NOMBRE: str = "Laboratorio del Centenario Hospital Miguel Hidalgo"
    SEDE_LAB_MAPS: str = ("https://www.google.com/maps/search/?api=1&query="
                          "Centenario+Hospital+Miguel+Hidalgo+Aguascalientes")
    # Zona horaria del laboratorio: define qué día es "hoy" (el servidor corre en UTC)
    ZONA_HORARIA: str = "America/Mexico_City"
    LAB_EMAIL: str = "contacto@laboratorio.com"

    # Email (SMTP)
    MAIL_USERNAME: str = "your-email@example.com"
    MAIL_PASSWORD: Optional[str] = None
    MAIL_FROM: str = "resultados@labsanrafael.com"
    MAIL_PORT: int = 587
    MAIL_SERVER: str = "smtp.example.com"
    MAIL_STARTTLS: bool = True
    MAIL_SSL_TLS: bool = False
    MAIL_USE_CREDENTIALS: bool = True

    # Integración con n8n
    N8N_WEBHOOK_URL: str = "http://n8n:5678/webhook/enviar-resultados"
    N8N_WEBHOOK_SECRET: str = "n8n-webhook-secret-key-change-this"
    N8N_OUTLOOK_WEBHOOK_URL: str = "http://n8n:5678/webhook/enviar-resultados"
    N8N_OUTLOOK_WEBHOOK_SECRET: str

    # Conexión en línea con el UC-1000: token que manda el listener en X-UC1000-Token
    UC1000_TOKEN: Optional[str] = None

    # Carga automática del Excel del Vitros por correo (buzón de EWS_EMAIL, servicio ews)
    EWS_SERVICE_URL: str = "http://ews:8765"
    EWS_API_KEY: Optional[str] = None
    VITROS_REMITENTES: str = ""  # correos o dominios autorizados, separados por coma: "a@x.gob.mx,@chmh.gob.mx"
    VITROS_CARPETA_PROCESADOS: str = "Vitros procesados"
    VITROS_RESPONDER: bool = True  # contestar al remitente con el resumen de la carga
    # Página de carga del Vitros (subdominio propio detrás de Cloudflare Access). Vacíos = página desactivada.
    CF_ACCESS_TEAM_DOMAIN: str = ""  # p. ej. "inaer.cloudflareaccess.com"
    CF_ACCESS_AUD: str = ""  # "Application Audience (AUD) Tag" de la aplicación de Access
    VITROS_CARGA_CORREOS: str = ""  # quién puede subir: "quimico@x.gob.mx,@chmh.gob.mx" (además de la política de Access)

    # Twilio (WhatsApp) - DEPRECATED en backend (se mueve a n8n)
    TWILIO_ACCOUNT_SID: str = "your-twilio-sid"
    TWILIO_AUTH_TOKEN: str = "your-twilio-token"
    TWILIO_WHATSAPP_FROM: str = "whatsapp:+14155238886"

    # App Settings
    BASE_URL: str = "http://localhost:8000"
    PDF_STORAGE_PATH: str = "./storage/pdfs"
    MOCK_EMAIL: bool = True
    MOCK_WHATSAPP: bool = True

    # Geocodificación (mapa de pacientes)
    #  - NOMINATIM_BASE_URL: instancia local de Nominatim (servicio del stack).
    #  - GOOGLE_GEOCODING_API_KEY: fallback cuando Nominatim no resuelve a nivel
    #    calle. Si es None, sólo se usa Nominatim.
    NOMINATIM_BASE_URL: str = "http://nominatim:8080"
    GOOGLE_GEOCODING_API_KEY: Optional[str] = None
    GEOCODING_GOOGLE_SLEEP: float = 0.05
    GEOCODING_CONCURRENCY: int = 5
    GEOCODING_BATCH_SIZE: int = 80

    # Autorregistro público (página /registro expuesta por el túnel)
    PUBLICO_CUPO_DIARIO: int = 7              # citas por autorregistro por día
    PUBLICO_DIAS_HABILES_MIN: int = 2         # la primera fecha que se ofrece: hoy + N días hábiles
    PUBLICO_DIAS_MAX: int = 30                # hasta cuántos días naturales se ofrecen
    PUBLICO_DIAS_INHABILES: str = ""          # cierres propios del laboratorio, ISO separadas por coma (los de descanso obligatorio LFT ya se excluyen)
    PUBLICO_ESTUDIOS: str = "CRTS,ACR"        # estudios de las citas por autorregistro (tamizaje externo)
    # Citas de seguimiento en línea (/seguimiento): pacientes que ya están en la base de datos
    SEGUIMIENTO_ESTUDIOS: str = "CRTS,ACR,EGO"
    SEGUIMIENTO_DIAS_ANTES_CONSULTA: int = 2  # días hábiles previos a su consulta en que ya no se puede agendar
    SEGUIMIENTO_VENTANA_DIAS: int = 30        # se ofrecen fechas desde N días naturales antes de la consulta
    SEGUIMIENTO_CONSULTA_MAX_DIAS: int = 270  # hasta cuántos días adelante puede estar la consulta
    SEGUIMIENTO_INTENTOS_POR_HORA: int = 10   # búsquedas de expediente por IP por hora
    PUBLICO_REGISTROS_POR_HORA: int = 5       # envíos por IP por hora
    # Aviso de privacidad integral vigente del INAER (publicado en aguascalientes.gob.mx)
    PUBLICO_AVISO_PRIVACIDAD_URL: Optional[str] = (
        "https://www.aguascalientes.gob.mx/INAER/pdf/AVISO_PRIVACIDAD/aviso%20de%20privacidad%20integral.pdf")

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

@lru_cache
def get_settings() -> Settings:
    return Settings()
