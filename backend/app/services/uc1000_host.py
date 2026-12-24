"""
Conexión en línea con el UC-1000 (salida host "Formato UC-3500", RS-232C → USR-W610 → listener).

El listener (integraciones/uc1000/uc1000_listener.py) responde el handshake del equipo y reenvía el texto
crudo de cada mensaje (lo que va entre STX y ETX) a POST /api/integraciones/uc1000. Aquí se decodifica y
se guarda en la bandeja `lecturas_equipo`. Guardar NO carga resultados: una persona revisa la lectura y la
aplica (mismo proceso que subir el CSV del UC-1000: ALB/CRE de tira con jerarquía Vitros > Tira, ACR y
precarga del examen químico del EGO) o la rechaza.

Mensaje (24 campos separados por coma, con relleno de espacios):
  0 ID de muestra  1 color  2 turbidez  3 serie+consecutivo (N normal, # urgente, C control)
  4 código (0000 = sin error, por confirmar)  5 tira  6 fecha AAAA/MM/DD  7 hora
  8..21 parámetros (tira 12S): URO BLD BIL KET GLU PRO pH NIT LEU S.G CRE ALB P/C A/C
  22, 23 desconocidos (se guardan sin interpretar)

Cada parámetro es "<código><marcas><grado> <concentración>", p. ej. "0 normal", "0  -", "0*2+ 250", "0 1.020".
La marca "*" del equipo se guarda y se muestra, pero el sistema no interpreta resultados con ella.
Las marcas "!" y "?" (p. ej. "0!10", "0? -") son avisos del equipo sobre esa lectura: el parámetro no se
carga solo (ni ALB/CRE ni el examen químico del EGO); queda en la lectura para que el químico lo revise
y lo capture a mano. El sistema no interpreta qué significa cada aviso.
"""

import hashlib
import json
from datetime import datetime
from typing import Optional

from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LecturaEquipo, Lote, Paciente, User
from app.services.peticiones import normalizar_peticion, paciente_por_peticion
from app.services.ego_tira import precargar_quimico, quimico_desde_lecturas
from app.services.tamiz_sync import SugeridorFolios, normalizar_folio, fecha_toma_tamiz
from app.services.uc1000_parser import (
    CODIGO_ACR, CODIGO_ALB, CODIGO_CRE, FUENTE_TIRA,
    _get_or_create_prueba, _parse_numeric, _parse_over, _resolve_paciente,
    _upsert_resultado_jerarquico, calculate_acr_for_patient,
)

PARAMS_12S = ["URO", "BLD", "BIL", "KET", "GLU", "PRO", "pH", "NIT", "LEU", "S.G", "CRE", "ALB", "P/C", "A/C"]
PARAMS_10S = PARAMS_12S[:10]  # UC-10S: sin CRE, ALB ni cocientes (por confirmar con una captura real)
UNIDADES = {"URO": "mg/dL", "BIL": "mg/dL", "KET": "mg/dL", "GLU": "mg/dL", "PRO": "mg/dL",
            "CRE": "mg/dL", "ALB": "mg/L", "P/C": "g/gCr", "A/C": "mg/gCr"}
SERIES = {"N": "normal", "#": "urgente", "C": "control"}
CODIGO_SIN_ERROR = "0000"

ESTADOS_APLICABLES = ("pendiente", "sin_asignar", "rechazada")


# ---------------------------------------------------------------------------
# Decodificador (puro, sin base de datos)
# ---------------------------------------------------------------------------

MARCAS_ALERTA = "!?"  # avisos del equipo: el parámetro no se carga automáticamente


def decodificar_parametro(crudo: str) -> dict:
    """'0*2+ 250' -> {codigo: '0', marca: True, alerta: '', grado: '2+', conc: '250'}; '0!10' -> alerta '!'."""
    s = crudo.strip()
    codigo = ""
    if s[:1].isdigit():
        codigo, s = s[0], s[1:]
    marca, alerta = False, ""
    while s[:1] in ("*",) + tuple(MARCAS_ALERTA) and s:
        if s[0] == "*":
            marca = True
        elif s[0] not in alerta:
            alerta += s[0]
        s = s[1:]
    partes = s.split()
    return {
        "codigo": codigo,
        "marca": marca,
        "alerta": alerta,
        "grado": partes[0] if partes else "",
        "conc": " ".join(partes[1:]),
        "crudo": crudo.strip(),
    }


def decodificar(crudo: str) -> dict:
    """Texto entre STX y ETX -> diccionario. Lanza ValueError si no tiene la forma esperada."""
    texto = crudo.strip("\x02\x03\x17\r\n")
    f = [c.strip() for c in texto.split(",")]
    if len(f) < 9:
        raise ValueError(f"mensaje con {len(f)} campos; se esperaban al menos 9")

    serie_num = f[3]
    try:
        medido_en = datetime.strptime(f"{f[6]} {f[7]}", "%Y/%m/%d %H:%M:%S")
    except ValueError:
        raise ValueError(f"fecha/hora no reconocida: '{f[6]} {f[7]}'")

    tira = f[5]
    nombres = PARAMS_12S if "12" in tira else PARAMS_10S
    resultados = {}
    i = 8
    for nombre in nombres:
        if i >= len(f):
            break
        p = decodificar_parametro(f[i])
        p["unidad"] = UNIDADES.get(nombre, "")
        resultados[nombre] = p
        i += 1

    return {
        "id_muestra": f[0].replace(" ", "").upper(),
        "color": f[1],
        "turbidez": f[2],
        "serie": SERIES.get(serie_num[:1], serie_num[:1]),
        "consecutivo": serie_num[1:].lstrip("0") or "0",
        "codigo": f[4],
        "tira": tira,
        "medido_en": medido_en,
        "resultados": resultados,
        "extras": f[i:],
    }


def huella(equipo: str, d: Optional[dict], crudo: str) -> str:
    """Clave de idempotencia: el reenvío del mismo resultado desde el equipo no crea otra lectura."""
    if d:
        clave = f"{equipo}|{d['id_muestra']}|{d['serie']}|{d['consecutivo']}|{d['medido_en'].isoformat()}"
    else:
        clave = f"{equipo}|crudo|{crudo.strip()}"
    return hashlib.sha256(clave.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Bandeja
# ---------------------------------------------------------------------------

async def registrar_lectura(db: AsyncSession, crudo: str, equipo: str) -> tuple[LecturaEquipo, bool]:
    """
    Guarda el mensaje en la bandeja y sugiere el paciente. Devuelve (lectura, duplicado).
    No carga resultados. Nunca descarta un mensaje: si no se puede decodificar queda en estado error.
    """
    try:
        d = decodificar(crudo)
        error_decod = None
    except ValueError as e:
        d, error_decod = None, str(e)

    h = huella(equipo, d, crudo)
    existente = (await db.execute(select(LecturaEquipo).where(LecturaEquipo.huella == h))).scalar_one_or_none()
    if existente:
        return existente, True

    lectura = LecturaEquipo(equipo=equipo, huella=h, crudo=crudo.strip("\x02\x03"))
    if d is None:
        lectura.estado, lectura.mensaje = "error", f"No se pudo decodificar: {error_decod}"
    else:
        lectura.id_muestra = d["id_muestra"] or None
        lectura.serie = d["serie"]
        lectura.consecutivo = d["consecutivo"]
        lectura.codigo = d["codigo"]
        lectura.tira = d["tira"]
        lectura.medido_en = d["medido_en"]
        lectura.resultados = json.dumps(
            {"parametros": d["resultados"], "color": d["color"], "turbidez": d["turbidez"], "extras": d["extras"]},
            ensure_ascii=False,
        )
        lectura.marcas = sum(1 for p in d["resultados"].values() if p["marca"])
        alertas = [k for k, p in d["resultados"].items() if p["alerta"]]

        if d["serie"] == "control":
            lectura.estado, lectura.mensaje = "control", "Control de calidad: no se liga a pacientes."
        elif d["codigo"] and d["codigo"] != CODIGO_SIN_ERROR:
            lectura.estado = "error"
            lectura.mensaje = f"El equipo reportó el código {d['codigo']}: revisar la tira antes de usarla."
        elif not d["id_muestra"]:
            lectura.estado, lectura.mensaje = "sin_asignar", "La tira se leyó sin ID de muestra."
        else:
            paciente, err = await _resolve_paciente(db, d["id_muestra"], SugeridorFolios(db))
            if paciente:
                lectura.estado, lectura.paciente_id = "pendiente", paciente.id
            else:
                lectura.estado, lectura.mensaje = "sin_asignar", err
        if alertas and lectura.estado in ("pendiente", "sin_asignar"):
            aviso = f"El equipo marcó con ! o ? {', '.join(alertas)}: esos parámetros no se cargarán al aplicar."
            lectura.mensaje = f"{lectura.mensaje} {aviso}" if lectura.mensaje else aviso

    db.add(lectura)
    await db.flush()
    return lectura, False


async def _buscar_paciente(db: AsyncSession, identificacion: str) -> tuple[Optional[Paciente], Optional[str]]:
    """CURP, folio de paciente/tamiz o ID del equipo (17 + petición)."""
    ident = identificacion.strip().upper()
    paciente = (await db.execute(select(Paciente).where(
        or_(Paciente.identificacion == ident, Paciente.folio_tamiz == ident)))).scalars().first()
    if paciente:
        return paciente, None
    # La etiqueta lleva guion (17-99924814); el equipo y el resolvedor lo usan sin guion
    return await _resolve_paciente(db, ident.replace("-", "").replace(" ", ""), SugeridorFolios(db))


def parametros_lectura(lectura: LecturaEquipo) -> dict[str, dict]:
    """Parámetros de la lectura, decodificados de nuevo desde el texto del equipo (las lecturas guardadas
    antes de reconocer las marcas "!" y "?" las traen pegadas al grado)."""
    params = json.loads(lectura.resultados or "{}").get("parametros", {})
    return {k: ({**v, **decodificar_parametro(v["crudo"])} if v.get("crudo") else v) for k, v in params.items()}


def parametros_con_alerta(lectura: LecturaEquipo) -> list[str]:
    """Parámetros que el equipo marcó con "!" o "?" (no se cargan automáticamente)."""
    return [k for k, v in parametros_lectura(lectura).items() if v.get("alerta")]


def lecturas_para_ego(lectura: LecturaEquipo) -> dict[str, tuple[str, str]]:
    """{parámetro: (grado, concentración)} sin los parámetros con aviso "!" o "?" del equipo."""
    return {k: (v.get("grado", ""), v.get("conc", "")) for k, v in parametros_lectura(lectura).items()
            if not v.get("alerta")}


async def aplicar_lectura(
    db: AsyncSession, lectura: LecturaEquipo, usuario: User, identificacion: Optional[str] = None,
) -> dict:
    """
    Aplica la lectura al paciente: mismo proceso que una fila del CSV del UC-1000.
    `identificacion` reasigna la lectura a otro paciente (o asigna una sin ID).
    Devuelve {ok, mensaje, avisos}. No hace commit.
    """
    if lectura.estado not in ESTADOS_APLICABLES:
        return {"ok": False, "mensaje": f"Una lectura en estado '{lectura.estado}' no se puede aplicar."}
    if lectura.serie == "control" or not lectura.medido_en:
        return {"ok": False, "mensaje": "Los controles de calidad y los mensajes sin decodificar no se aplican a pacientes."}
    if lectura.codigo and lectura.codigo != CODIGO_SIN_ERROR:
        return {"ok": False, "mensaje": f"El equipo reportó el código {lectura.codigo}: no se aplica a pacientes."}

    if identificacion:
        paciente, err = await _buscar_paciente(db, identificacion)
    elif lectura.paciente_id:
        paciente, err = await db.get(Paciente, lectura.paciente_id), None
    elif lectura.id_muestra:
        paciente, err = await _resolve_paciente(db, lectura.id_muestra, SugeridorFolios(db))
    else:
        paciente, err = None, "La lectura no tiene ID de muestra: indica a qué paciente pertenece."
    if not paciente:
        return {"ok": False, "mensaje": err or "Paciente no encontrado."}

    fecha_toma = lectura.medido_en.date()
    if normalizar_folio(lectura.id_muestra or "") or paciente.folio_tamiz:
        fecha_toma = await fecha_toma_tamiz(db, paciente, fecha_toma) or fecha_toma

    lote = Lote(
        nombre=f"UC-1000 en línea — lectura {lectura.id}",
        descripcion=f"{lectura.equipo}: muestra {lectura.id_muestra or '(sin ID)'} {lectura.medido_en:%Y-%m-%d %H:%M}",
        usuario_id=usuario.id, estado="completado",
        total_registros=1, registros_exitosos=1, registros_error=0,
    )
    db.add(lote)
    await db.flush()

    avisos = []
    con_alerta = parametros_con_alerta(lectura)
    if con_alerta:
        avisos.append(f"El equipo marcó con ! o ? {', '.join(con_alerta)}: no se cargaron; revísalos y captúralos a mano.")
    lecturas = lecturas_para_ego(lectura)
    if not await precargar_quimico(db, paciente.id, fecha_toma, quimico_desde_lecturas(lecturas)):
        avisos.append("El examen químico del EGO no se tocó: ya lo capturó o corrigió una persona.")

    obs = f"Tira UC-1000 en línea — lectura {lectura.id}"
    alb_raw, cre_raw = lecturas.get("ALB", ("", ""))[0], lecturas.get("CRE", ("", ""))[0]
    if alb_raw or cre_raw:
        cache: dict = {}
        p_alb = await _get_or_create_prueba(db, cache, CODIGO_ALB, "Albúmina Urinaria", "mg/L")
        p_cre = await _get_or_create_prueba(db, cache, CODIGO_CRE, "Creatinina Urinaria", "mg/dL")
        p_acr = await _get_or_create_prueba(db, cache, CODIGO_ACR, "Relación Albúmina/Creatinina", "mg/g",
                                            valor_max=30.0)
        alb_num, alb_over = _parse_numeric(alb_raw), _parse_over(alb_raw)
        cre_num, cre_over = _parse_numeric(cre_raw), _parse_over(cre_raw)
        for prueba, num, over, nombre in ((p_alb, alb_num, alb_over, "Albúmina"), (p_cre, cre_num, cre_over, "Creatinina")):
            if num is None and not over:
                continue  # sin valor legible: no se guarda un resultado vacío
            ok = await _upsert_resultado_jerarquico(
                db, paciente.id, prueba, lote.id, fecha_toma, num,
                "over" if over and num is None else None, FUENTE_TIRA, obs,
            )
            if not ok:
                avisos.append(f"{nombre} no se cargó: ya hay un valor de Vitros (mayor jerarquía).")
        if cre_num is not None and (alb_num is not None or alb_over):
            await db.flush()
            await calculate_acr_for_patient(db, paciente.id, fecha_toma, lote.id, p_alb, p_cre, p_acr)

    if avisos:
        lote.log_errores = json.dumps([{"error": a} for a in avisos], ensure_ascii=False)
    lectura.estado = "aplicada"
    lectura.paciente_id = paciente.id
    lectura.lote_id = lote.id
    lectura.mensaje = " ".join(avisos) or None
    lectura.revisado_por = usuario.id
    lectura.revisado_en = datetime.now().astimezone()
    return {"ok": True, "mensaje": "Lectura aplicada.", "avisos": avisos, "paciente_id": paciente.id,
            "fecha_toma": fecha_toma.isoformat(), "lote_id": lote.id}


async def reintentar_sin_asignar(db: AsyncSession, limite: int = 200) -> int:
    """
    Vuelve a buscar el paciente de las lecturas sin asignar que traen ID (CURP, folio o petición registrados
    después de que llegó la tira). Solo sugiere: quedan "pendiente", no se aplican. No hace commit.
    """
    lecturas = (await db.execute(select(LecturaEquipo).where(
        LecturaEquipo.estado == "sin_asignar", LecturaEquipo.id_muestra.is_not(None),
    ).order_by(LecturaEquipo.id.desc()).limit(limite))).scalars().all()
    n = 0
    for l in lecturas:
        # Petición (17 + 8 dígitos): solo el vínculo registrado, que es una búsqueda por índice; el Excel del
        # Vitros y el vínculo manual ya ligan estas lecturas al registrar la petición (peticiones.py).
        peticion = normalizar_peticion(l.id_muestra)
        if peticion:
            paciente = await paciente_por_peticion(db, peticion)
        else:
            paciente, _ = await _resolve_paciente(db, l.id_muestra)  # CURP o folio de tamiz
        if paciente:
            l.paciente_id, l.estado = paciente.id, "pendiente"
            l.mensaje = "Paciente encontrado después de recibir la tira."
            n += 1
    return n
