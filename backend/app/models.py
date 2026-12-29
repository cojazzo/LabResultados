from sqlalchemy import Column, Integer, String, Boolean, Date, DateTime, Time, ForeignKey, Numeric, Text, Table, Index, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base

class User(Base):
    __tablename__ = "usuarios"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    nombre_completo = Column(String, nullable=False)
    rol = Column(String, default="tecnico")  # admin, tecnico, quimico
    is_active = Column(Boolean, default=True)
    is_superuser = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class Paciente(Base):
    __tablename__ = "pacientes"

    id = Column(Integer, primary_key=True, index=True)
    identificacion = Column(String, unique=True, index=True, nullable=False)
    nombre = Column(String, nullable=False)
    apellido = Column(String, nullable=False)
    apellido_materno = Column(String, nullable=True)
    fecha_nacimiento = Column(Date, nullable=True)
    sexo = Column(String, nullable=True)  # M, F
    telefono = Column(String, nullable=True)
    email = Column(String, nullable=True)
    whatsapp = Column(String, nullable=True)
    domicilio = Column(String, nullable=True)
    codigo_postal = Column(String, nullable=True)
    estado_residencia = Column(String, nullable=True)
    municipio_residencia = Column(String, nullable=True)
    peso = Column(Numeric(precision=10, scale=2), nullable=True)
    estatura = Column(Numeric(precision=10, scale=2), nullable=True)
    derechohabiencia = Column(String, nullable=True)
    suplemento_detalle = Column(String, nullable=True)
    tipo_agua = Column(String, nullable=True)
    cocina_agua_llave = Column(String, nullable=True)
    padecimientos = Column(Text, nullable=True)
    # --- Nuevos campos de automatización ---
    questionnaire_data = Column(Text, nullable=True) # JSON string
    questionnaire_source_id = Column(String, nullable=True)
    email_consent = Column(Boolean, default=False)
    whatsapp_consent = Column(Boolean, default=False)
    result_delivery_consent = Column(Boolean, default=False)
    # ---------------------------------------
    # --- Clasificación por origen ---
    origen = Column(String, default="servicio_externo", nullable=True)  # secundaria | servicio_externo | campana_externa
    # ---------------------------------
    # --- Integración con tamiz-escolar ---
    # Folio estable del alumno en tamiz (letra + 8 dígitos). Es el ID que lleva la tira UC-1000
    # y el Excel de Vitros en las muestras de la campaña escolar.
    folio_tamiz = Column(String, unique=True, index=True, nullable=True)
    # -------------------------------------
    # --- Geocoordinadas (Nominatim / OpenStreetMap) ---
    lat = Column(Numeric(precision=9, scale=6), nullable=True)
    lon = Column(Numeric(precision=9, scale=6), nullable=True)
    geocoded_at = Column(DateTime(timezone=True), nullable=True)
    # --------------------------------------------------
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    resultados = relationship("Resultado", back_populates="paciente")
    reportes = relationship("ReporteGenerado", back_populates="paciente")
    campana_inscripciones = relationship("CampanaPaciente", back_populates="paciente")

class Quimico(Base):
    __tablename__ = "quimicos"

    id = Column(Integer, primary_key=True, index=True)
    nombre_completo = Column(String, nullable=False)
    cedula = Column(String, unique=True, index=True, nullable=False)
    activo = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class Prueba(Base):
    __tablename__ = "pruebas"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, index=True, nullable=False)
    nombre = Column(String, nullable=False)
    categoria = Column(String, nullable=False)
    unidad = Column(String, nullable=False)
    valor_min = Column(Numeric(precision=10, scale=2), nullable=True)
    valor_max = Column(Numeric(precision=10, scale=2), nullable=True)
    valor_critico_min = Column(Numeric(precision=10, scale=2), nullable=True)
    valor_critico_max = Column(Numeric(precision=10, scale=2), nullable=True)
    metodo = Column(String, nullable=True)
    activa = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    resultados = relationship("Resultado", back_populates="prueba")

class Lote(Base):
    __tablename__ = "lotes_carga"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String, nullable=False)  # matches filename
    descripcion = Column(String, nullable=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    fecha_carga = Column(DateTime(timezone=True), server_default=func.now())
    estado = Column(String, default="procesando")  # procesando, completado, error_parcial, error
    total_registros = Column(Integer, default=0)
    registros_exitosos = Column(Integer, default=0)
    registros_error = Column(Integer, default=0)
    log_errores = Column(Text, nullable=True)  # JSON string
    archivo_sha256 = Column(String(64), nullable=True, index=True)  # cargas por correo: evita procesar dos veces
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    resultados = relationship("Resultado", back_populates="lote")
    reportes = relationship("ReporteGenerado", back_populates="lote")

class Resultado(Base):
    __tablename__ = "resultados"

    id = Column(Integer, primary_key=True, index=True)
    paciente_id = Column(Integer, ForeignKey("pacientes.id"), nullable=False, index=True)
    prueba_id = Column(Integer, ForeignKey("pruebas.id"), nullable=False, index=True)
    lote_id = Column(Integer, ForeignKey("lotes_carga.id"), nullable=False, index=True)
    valor = Column(Numeric(precision=10, scale=2), nullable=True)
    valor_texto = Column(String, nullable=True)
    interpretacion = Column(String, nullable=True)  # normal, alto, bajo, critico_alto, critico_bajo
    fecha_toma = Column(Date, nullable=False)
    fecha_resultado = Column(Date, nullable=True)
    observaciones = Column(Text, nullable=True)
    
    # --- Nuevos campos de automatización/importación ---
    source_row_number = Column(Integer, nullable=True)
    validation_status = Column(String, default="pending") # pending, valid, error
    authorization_status = Column(String, default="pending") # pending, authorized
    fuente = Column(String, default="vitros", nullable=True)  # tira_uc1000 | vitros
    # ---------------------------------------------------
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    paciente = relationship("Paciente", back_populates="resultados")
    prueba = relationship("Prueba", back_populates="resultados")
    lote = relationship("Lote", back_populates="resultados")
    reporte_resultados = relationship("ReporteResultado", back_populates="resultado")

    __table_args__ = (
        Index("idx_resultados_paciente_fecha", "paciente_id", "fecha_toma"),
        Index("idx_resultados_prueba_fecha", "prueba_id", "fecha_toma"),
    )

class ReporteGenerado(Base):
    __tablename__ = "reportes_generados"

    id = Column(Integer, primary_key=True, index=True)
    paciente_id = Column(Integer, ForeignKey("pacientes.id"), nullable=False)
    lote_id = Column(Integer, ForeignKey("lotes_carga.id"), nullable=True)
    folio = Column(String, unique=True, index=True, nullable=False)
    ruta_archivo = Column(String, nullable=False)
    fecha_generacion = Column(DateTime(timezone=True), server_default=func.now())
    generado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    estado = Column(String, default="generado")  # generado, enviado, error
    nota = Column(Text, nullable=True)  # nota del laboratorio impresa en el PDF (p. ej. por qué no se reporta algo)
    
    # --- Campos para automatización de envíos ---
    authorized_at = Column(DateTime(timezone=True), nullable=True)
    authorized_by = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    # --------------------------------------------
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    paciente = relationship("Paciente", back_populates="reportes")
    lote = relationship("Lote", back_populates="reportes")
    reporte_resultados = relationship("ReporteResultado", back_populates="reporte")
    envios = relationship("Envio", back_populates="reporte")

class ReporteResultado(Base):
    __tablename__ = "reportes_resultados"

    id = Column(Integer, primary_key=True, index=True)
    reporte_id = Column(Integer, ForeignKey("reportes_generados.id"), nullable=False)
    resultado_id = Column(Integer, ForeignKey("resultados.id"), nullable=False)

    reporte = relationship("ReporteGenerado", back_populates="reporte_resultados")
    resultado = relationship("Resultado", back_populates="reporte_resultados")

class Envio(Base):
    __tablename__ = "envios"

    id = Column(Integer, primary_key=True, index=True)
    reporte_id = Column(Integer, ForeignKey("reportes_generados.id"), nullable=False)
    canal = Column(String, nullable=False)  # email, whatsapp
    destinatario = Column(String, nullable=False)
    estado = Column(String, default="pendiente")  # pendiente, enviado, fallido
    intentos = Column(Integer, default=0)
    error_detalle = Column(Text, nullable=True)
    fecha_envio = Column(DateTime(timezone=True), nullable=True)
    fecha_proximo_reintento = Column(DateTime(timezone=True), nullable=True)
    enviado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    
    # --- Campos para programación (n8n) ---
    scheduled_at = Column(DateTime(timezone=True), nullable=True)
    # --------------------------------------
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    reporte = relationship("ReporteGenerado", back_populates="envios")

    __table_args__ = (
        Index("idx_envios_estado_reintento", "estado", "fecha_proximo_reintento"),
    )

class AutomationEvent(Base):
    __tablename__ = "automation_events"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String, unique=True, index=True, nullable=False) # UUID para idempotencia
    event_type = Column(String, nullable=False, index=True) # ej. patient.questionnaire.submitted
    entity_id = Column(String, nullable=True)
    status = Column(String, default="pending") # pending, processed, error
    attempt_count = Column(Integer, default=0)
    processed_at = Column(DateTime(timezone=True), nullable=True)
    sanitized_error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class Campana(Base):
    __tablename__ = "campanas"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String, nullable=False)
    slug = Column(String, unique=True, index=True, nullable=False)  # identificador URL-friendly
    tipo = Column(String, nullable=False)  # secundaria | servicio_externo | campana_externa
    descripcion = Column(String, nullable=True)
    fecha_inicio = Column(Date, nullable=True)
    fecha_fin = Column(Date, nullable=True)
    ubicacion = Column(String, nullable=True)       # Nombre del lugar
    direccion = Column(String, nullable=True)        # Dirección completa
    estado = Column(String, default="activa")        # planificada | activa | cerrada
    lat = Column(Numeric(precision=9, scale=6), nullable=True)
    lon = Column(Numeric(precision=9, scale=6), nullable=True)
    metadata_json = Column(Text, nullable=True)      # JSON libre para datos extra
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    inscripciones = relationship("CampanaPaciente", back_populates="campana")


class Peticion(Base):
    """
    ID de petición del servicio externo (8 dígitos, ej. 99922201) vinculado a un paciente. Permite que las filas
    de la tira (UC-1000 manda "17" + petición) encuentren al paciente aunque no exista un resultado de Vitros
    (cuando no se pidió creatinina no hay Excel de Vitros que registre la petición).
    """
    __tablename__ = "peticiones"

    id = Column(Integer, primary_key=True, index=True)
    id_peticion = Column(String, unique=True, index=True, nullable=False)
    paciente_id = Column(Integer, ForeignKey("pacientes.id"), nullable=False, index=True)
    fuente = Column(String, default="manual")  # manual | vitros | api
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    paciente = relationship("Paciente")


class CampanaPaciente(Base):
    __tablename__ = "campana_pacientes"

    id = Column(Integer, primary_key=True, index=True)
    campana_id = Column(Integer, ForeignKey("campanas.id"), nullable=False, index=True)
    paciente_id = Column(Integer, ForeignKey("pacientes.id"), nullable=False, index=True)
    fecha_inscripcion = Column(DateTime(timezone=True), server_default=func.now())
    fuente_registro = Column(String, default="manual")  # excel_escuela | google_form_excel | n8n_form | manual
    datos_contextuales = Column(Text, nullable=True)    # JSON: {secundaria, turno, direccion_escuela, cct}
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    campana = relationship("Campana", back_populates="inscripciones")
    paciente = relationship("Paciente", back_populates="campana_inscripciones")

    __table_args__ = (
        UniqueConstraint("campana_id", "paciente_id", name="uq_campana_paciente"),
        Index("idx_campana_pacientes_campana", "campana_id"),
    )


class ExamenOrina(Base):
    """
    Examen General de Orina (EGO) de una persona en una fecha de toma.

    Lo captura el técnico o el químico (capturado_por; quimico_id es el químico que realizó el examen): examen físico (macroscópico) y microscópico (sedimento). El examen químico
    corresponde a la tira reactiva; mientras la carga del UC-1000 no llene estos campos, el químico los
    puede capturar a mano. Solo se reporta EGO a quien tiene este registro.
    Los valores son texto porque la tira y el sedimento son semicuantitativos ("Negativo", "++", "0-2").
    """
    __tablename__ = "examenes_orina"

    id = Column(Integer, primary_key=True, index=True)
    paciente_id = Column(Integer, ForeignKey("pacientes.id"), nullable=False, index=True)
    fecha_toma = Column(Date, nullable=False)
    # Examen físico
    color = Column(String, nullable=True)
    aspecto = Column(String, nullable=True)
    # Examen químico (tira reactiva)
    glucosa = Column(String, nullable=True)
    bilirrubina = Column(String, nullable=True)
    cetonas = Column(String, nullable=True)
    densidad = Column(String, nullable=True)
    sangre = Column(String, nullable=True)
    ph = Column(String, nullable=True)
    proteinas = Column(String, nullable=True)
    urobilinogeno = Column(String, nullable=True)
    nitritos = Column(String, nullable=True)
    leucocitos_esterasa = Column(String, nullable=True)
    quimico_fuente = Column(String, default="manual")  # manual | tira_uc1000
    # Examen microscópico
    bacterias = Column(String, nullable=True)
    celulas_epiteliales = Column(String, nullable=True)
    leucocitos_campo = Column(String, nullable=True)
    sedimento = Column(Text, nullable=True)
    observaciones = Column(Text, nullable=True)
    quimico_id = Column(Integer, ForeignKey("quimicos.id"), nullable=True)
    capturado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    paciente = relationship("Paciente")
    quimico = relationship("Quimico")

    __table_args__ = (
        UniqueConstraint("paciente_id", "fecha_toma", name="uq_examen_orina_paciente_fecha"),
    )


# ── Citas y seguimiento de muestras ───────────────────────────────────────────

class AgendaFranja(Base):
    """
    Franja de la agenda de toma de muestra: día de la semana (0 = lunes), hora de inicio y cupo de citas.
    Las personas sin cita no consumen cupo (se registran como `sin_cita`).
    """
    __tablename__ = "agenda_franjas"

    id = Column(Integer, primary_key=True, index=True)
    dia_semana = Column(Integer, nullable=False)        # 0 = lunes … 6 = domingo
    hora_inicio = Column(Time, nullable=False)
    hora_fin = Column(Time, nullable=False)
    cupo = Column(Integer, nullable=False, default=10)
    activa = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("dia_semana", "hora_inicio", name="uq_agenda_franja_dia_hora"),
    )


class Cita(Base):
    """
    Cita de toma de muestra de una persona captada en la consulta del hospital.

    Estados: agendada -> llego (registró su llegada; se generan sus muestras) -> tomada (todas las muestras
    tomadas). También: cancelada, no_asistio. `sin_cita` = llegó sin cita (no consume cupo).
    `estudios` es JSON con los códigos pedidos (CRTS, ACR, EGO). `fecha_consulta` es la próxima consulta médica:
    los resultados deben estar antes.
    """
    __tablename__ = "citas"

    id = Column(Integer, primary_key=True, index=True)
    paciente_id = Column(Integer, ForeignKey("pacientes.id"), nullable=False, index=True)
    fecha = Column(Date, nullable=False, index=True)
    hora = Column(Time, nullable=True)
    estado = Column(String, nullable=False, default="agendada")
    sin_cita = Column(Boolean, default=False)
    canal = Column(String, nullable=False, default="recepcion", server_default="recepcion")  # recepcion | autorregistro
    estudios = Column(Text, nullable=False)            # JSON: ["CRTS", "ACR", "EGO"]
    id_peticion = Column(String, nullable=True, index=True)
    fecha_consulta = Column(Date, nullable=True)
    servicio = Column(String, nullable=True)           # consultorio o servicio que la envió
    notas = Column(Text, nullable=True)
    llegada_at = Column(DateTime(timezone=True), nullable=True)
    recordatorio_enviado_at = Column(DateTime(timezone=True), nullable=True)
    creado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    paciente = relationship("Paciente")
    muestras = relationship("Muestra", back_populates="cita", order_by="Muestra.id")
    preregistro = relationship("PreRegistro", back_populates="cita", uselist=False)


class Muestra(Base):
    """
    Muestra física (tubo o frasco) de una cita, identificada por el código de barras de su etiqueta.

    Estados: pendiente (etiqueta generada) -> tomada -> recibida (en el área) -> con_resultado
    (llegó su resultado de Vitros / UC-1000 / EGO). También: rechazada (con motivo) o perdida.
    """
    __tablename__ = "muestras"

    id = Column(Integer, primary_key=True, index=True)
    cita_id = Column(Integer, ForeignKey("citas.id"), nullable=False, index=True)
    paciente_id = Column(Integer, ForeignKey("pacientes.id"), nullable=False, index=True)
    codigo = Column(String, unique=True, index=True, nullable=True)
    tipo = Column(String, nullable=False)              # suero | orina
    estado = Column(String, nullable=False, default="pendiente")
    tomada_at = Column(DateTime(timezone=True), nullable=True)
    tomada_por = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    recibida_at = Column(DateTime(timezone=True), nullable=True)
    recibida_por = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    resultado_at = Column(DateTime(timezone=True), nullable=True)
    motivo = Column(Text, nullable=True)               # motivo de rechazo o de pérdida
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    cita = relationship("Cita", back_populates="muestras")
    paciente = relationship("Paciente")
    eventos = relationship("MuestraEvento", back_populates="muestra", order_by="MuestraEvento.id")


class MuestraEvento(Base):
    """Bitácora de la cadena de custodia de una muestra (quién hizo qué y cuándo)."""
    __tablename__ = "muestra_eventos"

    id = Column(Integer, primary_key=True, index=True)
    muestra_id = Column(Integer, ForeignKey("muestras.id"), nullable=False, index=True)
    evento = Column(String, nullable=False)   # etiqueta | tomada | recibida | resultado | rechazada | perdida | reimpresion
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    detalle = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    muestra = relationship("Muestra", back_populates="eventos")


class PreRegistro(Base):
    """
    Autorregistro desde la página pública: datos que capturó la persona y la cita que eligió.

    `folio` es el comprobante que muestra en recepción (aleatorio, no adivinable). Si la CURP era nueva, los datos se
    aplicaron al crear el perfil (`aplicado`). Si la CURP ya existía, el perfil no se modifica: los datos quedan
    `por_revisar` hasta que recepción decide qué campos actualizar (`revisado`).
    """
    __tablename__ = "preregistros"

    id = Column(Integer, primary_key=True, index=True)
    folio = Column(String, unique=True, index=True, nullable=False)
    cita_id = Column(Integer, ForeignKey("citas.id"), nullable=False, index=True)
    paciente_id = Column(Integer, ForeignKey("pacientes.id"), nullable=False, index=True)
    curp = Column(String, nullable=False)
    datos = Column(Text, nullable=False)               # JSON con las columnas de Paciente que envió
    estado = Column(String, nullable=False, default="aplicado")   # aplicado | por_revisar | revisado
    revisado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    revisado_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    cita = relationship("Cita", back_populates="preregistro")


class AgendaParametro(Base):
    """Ajustes de la agenda que el laboratorio cambia desde el panel (p. ej. el cupo diario de autorregistro)."""
    __tablename__ = "agenda_parametros"

    clave = Column(String, primary_key=True)
    valor = Column(String, nullable=False)
    actualizado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CupoEspecial(Base):
    """
    Periodo con otro cupo diario de autorregistro (campaña: más lugares; vacaciones: 0 = sin registro en línea).
    Fuera de los periodos rige el cupo normal.
    """
    __tablename__ = "agenda_cupos_especiales"

    id = Column(Integer, primary_key=True, index=True)
    fecha_inicio = Column(Date, nullable=False, index=True)
    fecha_fin = Column(Date, nullable=False)
    cupo_diario = Column(Integer, nullable=False)
    motivo = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class LecturaEquipo(Base):
    """
    Mensaje recibido en línea de un analizador (por ahora el UC-1000 vía USR-W610 y el listener).

    Es una bandeja: guardar aquí NO carga resultados. Una persona revisa la lectura y la aplica al paciente
    (mismo proceso que subir el CSV del UC-1000) o la rechaza. Nada se descarta: los controles de calidad,
    las tiras sin ID y las de ID desconocido quedan guardadas con su mensaje crudo para auditoría.

    estado: pendiente (paciente encontrado, falta aplicar) | sin_asignar (sin ID o ID sin paciente) |
            control (serie C, nunca se liga a pacientes) | error (código del equipo distinto de 0000) |
            aplicada | rechazada
    """
    __tablename__ = "lecturas_equipo"

    id = Column(Integer, primary_key=True, index=True)
    equipo = Column(String, nullable=False)
    huella = Column(String(64), unique=True, nullable=False)  # id_muestra|serie|consecutivo|medido_en
    id_muestra = Column(String, nullable=True, index=True)  # tal como llega del equipo (sin guion)
    serie = Column(String, nullable=True)  # normal | urgente | control
    consecutivo = Column(String, nullable=True)
    codigo = Column(String, nullable=True)
    tira = Column(String, nullable=True)
    medido_en = Column(DateTime, nullable=True)  # hora local del equipo
    resultados = Column(Text, nullable=True)  # JSON {param: {grado, conc, marca, codigo, crudo, unidad}}
    marcas = Column(Integer, default=0)  # parámetros con marca "*" del equipo (solo informativo)
    crudo = Column(Text, nullable=False)
    estado = Column(String, nullable=False, default="pendiente", index=True)
    mensaje = Column(Text, nullable=True)  # por qué no se asignó / motivo de rechazo
    paciente_id = Column(Integer, ForeignKey("pacientes.id"), nullable=True, index=True)
    lote_id = Column(Integer, ForeignKey("lotes_carga.id"), nullable=True)
    revisado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    revisado_en = Column(DateTime(timezone=True), nullable=True)
    recibido_en = Column(DateTime(timezone=True), server_default=func.now())

    paciente = relationship("Paciente")
