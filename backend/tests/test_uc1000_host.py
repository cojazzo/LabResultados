"""Conexión en línea con el UC-1000 (formato host UC-3500). Datos sintéticos: IDs y pacientes ficticios."""
import json
from datetime import date, datetime

import pytest
from sqlalchemy import select

from app.models import ExamenOrina, LecturaEquipo, Paciente, User
from app.services.peticiones import vincular_peticion
from app.services.uc1000_host import aplicar_lectura, decodificar, decodificar_parametro, registrar_lectura
from tests.test_tamiz_integration import db, valores  # noqa: F401  (db es fixture)

CURP = "TEST030303HASCCC03"
NEG = "0  -"
# Mismo formato que la captura del equipo (campos con relleno), con valores inventados.
NORMAL = ["0 normal", NEG, NEG, NEG, NEG, NEG, "0 6.0", NEG, NEG, "0 1.015", "0 100", "0 30", "0 normal", "0 normal"]
POSITIVO = ["0*1+ 2.0", "0 +- 0.03", NEG, "0*3+ 80", "0*2+ 250", "0*2+ 100", "0 7.5", "0* +", "0*3+ 500",
            "0 1.020", "0 200", "0 over", "0*2+ >=0.50", "0*>=1+ >=150"]


def mensaje(id_muestra="1799900001", serie="N00000001", params=NORMAL, hora="09:15:00", codigo="0000"):
    campos = [f"{id_muestra:<14}", "    ", "  ", serie, codigo, " Strip 12S", "2026/12/18", hora]
    campos += [f"{p:<31}" for p in params] + ["1             ", "1                   "]
    return ",".join(campos)


def test_decodifica_parametros_con_y_sin_marca():
    assert decodificar_parametro("0 normal        ") == {"codigo": "0", "marca": False, "alerta": "", "grado": "normal",
                                                         "conc": "", "crudo": "0 normal"}
    assert decodificar_parametro("0  -   ")["grado"] == "-"
    p = decodificar_parametro("0*2+ 250   ")
    assert (p["marca"], p["grado"], p["conc"]) == (True, "2+", "250")
    p = decodificar_parametro("0*>=1+ >=150")
    assert (p["grado"], p["conc"]) == (">=1+", ">=150")


def test_decodifica_mensaje_completo():
    d = decodificar(mensaje())
    assert d["id_muestra"] == "1799900001" and d["serie"] == "normal" and d["consecutivo"] == "1"
    assert d["medido_en"] == datetime(2026, 12, 18, 9, 15)
    r = d["resultados"]
    assert list(r)[:3] == ["URO", "BLD", "BIL"] and len(r) == 14
    assert (r["pH"]["grado"], r["S.G"]["grado"], r["CRE"]["grado"], r["ALB"]["grado"]) == ("6.0", "1.015", "100", "30")
    assert r["CRE"]["unidad"] == "mg/dL" and d["extras"] == ["1", "1"]
    assert decodificar(mensaje(serie="C00000002"))["serie"] == "control"
    assert decodificar(mensaje(id_muestra=""))["id_muestra"] == ""
    with pytest.raises(ValueError):
        decodificar("basura,sin,forma")


async def _paciente(db):
    p = Paciente(identificacion=CURP, nombre="ANA", apellido="PRUEBA", origen="servicio_externo")
    db.add(p)
    await db.flush()
    return p


async def _usuario(db):
    return (await db.execute(select(User))).scalars().first()


@pytest.mark.asyncio
async def test_lectura_con_peticion_vinculada_queda_pendiente_y_al_aplicar_carga_tira_y_ego(db):
    p = await _paciente(db)
    await vincular_peticion(db, "99900001", p, "api")
    lectura, dup = await registrar_lectura(db, mensaje(), "UC-1000 prueba")
    assert not dup and lectura.estado == "pendiente" and lectura.paciente_id == p.id

    # Guardar no carga resultados
    assert await valores(db, p.id) == {}

    out = await aplicar_lectura(db, lectura, await _usuario(db))
    await db.commit()
    assert out["ok"] and lectura.estado == "aplicada" and lectura.lote_id
    v = await valores(db, p.id)
    hoy = date(2026, 12, 18)
    assert v[("ALBOR", hoy)] == (30.0, "tira_uc1000")
    assert v[("CRE01", hoy)] == (100.0, "tira_uc1000")
    assert v[("ACR", hoy)][0] == pytest.approx(30.0)
    ego = (await db.execute(select(ExamenOrina).where(ExamenOrina.paciente_id == p.id))).scalar_one()
    assert (ego.ph, ego.densidad, ego.glucosa, ego.quimico_fuente) == ("6.0", "1.015", "Negativo", "tira_uc1000")

    # No se aplica dos veces
    assert not (await aplicar_lectura(db, lectura, await _usuario(db)))["ok"]


@pytest.mark.asyncio
async def test_reenvio_del_equipo_no_duplica(db):
    a, _ = await registrar_lectura(db, mensaje(), "UC-1000 prueba")
    b, dup = await registrar_lectura(db, mensaje(), "UC-1000 prueba")
    assert dup and a.id == b.id
    # Releer la misma muestra (otro consecutivo) sí es otra lectura: el validador elige
    c, dup = await registrar_lectura(db, mensaje(serie="N00000002", hora="09:20:00"), "UC-1000 prueba")
    assert not dup and c.id != a.id


@pytest.mark.asyncio
async def test_sin_id_queda_sin_asignar_y_se_puede_asignar_a_mano(db):
    p = await _paciente(db)
    lectura, _ = await registrar_lectura(db, mensaje(id_muestra="", params=POSITIVO), "UC-1000 prueba")
    assert lectura.estado == "sin_asignar" and lectura.paciente_id is None
    assert lectura.marcas == 8

    assert not (await aplicar_lectura(db, lectura, await _usuario(db)))["ok"]
    out = await aplicar_lectura(db, lectura, await _usuario(db), identificacion=CURP.lower())
    assert out["ok"] and lectura.paciente_id == p.id
    ego = (await db.execute(select(ExamenOrina).where(ExamenOrina.paciente_id == p.id))).scalar_one()
    assert ego.glucosa == "2+ (250)" and ego.nitritos == "Positivo"
    v = await valores(db, p.id)
    assert v[("CRE01", date(2026, 12, 18))] == (200.0, "tira_uc1000")
    assert ("ALBOR", date(2026, 12, 18)) not in v  # "over": sin número, solo texto


@pytest.mark.asyncio
async def test_id_desconocido_controles_y_errores_no_se_ligan(db):
    l1, _ = await registrar_lectura(db, mensaje(id_muestra="1799999999"), "UC-1000 prueba")
    assert l1.estado == "sin_asignar" and "99999999" in l1.mensaje

    l2, _ = await registrar_lectura(db, mensaje(id_muestra="", serie="C00000001"), "UC-1000 prueba")
    assert l2.estado == "control"
    await _paciente(db)
    assert not (await aplicar_lectura(db, l2, await _usuario(db), identificacion=CURP))["ok"]

    l3, _ = await registrar_lectura(db, mensaje(id_muestra="1799900002", codigo="0012"), "UC-1000 prueba")
    assert l3.estado == "error"
    l3.estado = "rechazada"  # aunque la rechacen, una lectura con código de error no se aplica
    assert not (await aplicar_lectura(db, l3, await _usuario(db), identificacion=CURP))["ok"]

    l4, _ = await registrar_lectura(db, "texto que no es del equipo", "UC-1000 prueba")
    assert l4.estado == "error" and l4.crudo


@pytest.mark.asyncio
async def test_endpoint_exige_token_y_es_idempotente(client, auth_headers, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "UC1000_TOKEN", "token-de-prueba")
    cuerpo = {"crudo": mensaje(id_muestra="1799900077", hora="10:00:00"), "equipo": "UC-1000 prueba",
              "resultados": {"ignorado": True}}

    r = await client.post("/api/integraciones/uc1000", json=cuerpo)
    assert r.status_code == 401
    r = await client.post("/api/integraciones/uc1000", json=cuerpo, headers={"X-UC1000-Token": "otro"})
    assert r.status_code == 401
    r = await client.post("/api/integraciones/uc1000", json=cuerpo, headers={"X-UC1000-Token": "token-de-prueba"})
    assert r.status_code == 200 and r.json()["estado"] == "sin_asignar" and not r.json()["duplicado"]
    r2 = await client.post("/api/integraciones/uc1000", json=cuerpo, headers={"X-UC1000-Token": "token-de-prueba"})
    assert r2.json() == {**r.json(), "duplicado": True}

    lid = r.json()["id"]
    r = await client.get("/api/equipos/lecturas?estado=sin_asignar", headers=auth_headers)
    assert r.status_code == 200 and any(l["id"] == lid for l in r.json()["lecturas"])
    assert (await client.get("/api/equipos/lecturas")).status_code == 401

    r = await client.post(f"/api/equipos/lecturas/{lid}/aplicar", json={}, headers=auth_headers)
    assert r.status_code == 422
    r = await client.post(f"/api/equipos/lecturas/{lid}/rechazar", json={"motivo": "Tira de práctica"},
                          headers=auth_headers)
    assert r.status_code == 200 and r.json()["estado"] == "rechazada"


@pytest.mark.asyncio
async def test_tira_que_llega_antes_del_vitros_se_liga_al_registrar_la_peticion(db):
    lectura, _ = await registrar_lectura(db, mensaje(id_muestra="1799900088", hora="12:00:00"), "UC-1000 prueba")
    otra, _ = await registrar_lectura(db, mensaje(id_muestra="1799900089", hora="12:01:00"), "UC-1000 prueba")
    assert lectura.estado == otra.estado == "sin_asignar"

    p = await _paciente(db)
    assert await vincular_peticion(db, "99900088", p, "vitros") == "vinculada"  # lo que hace el Excel del Vitros
    assert lectura.estado == "pendiente" and lectura.paciente_id == p.id and "Vitros" in lectura.mensaje
    assert otra.estado == "sin_asignar"  # otra petición: no se toca
    assert await valores(db, p.id) == {}  # solo se sugiere: nada se carga sin que alguien aplique


@pytest.mark.asyncio
async def test_reintento_encuentra_paciente_dado_de_alta_despues(db):
    from app.services.uc1000_host import reintentar_sin_asignar
    lectura, _ = await registrar_lectura(db, mensaje(id_muestra=CURP, hora="12:10:00"), "UC-1000 prueba")
    assert lectura.estado == "sin_asignar"
    assert await reintentar_sin_asignar(db) == 0
    p = await _paciente(db)
    assert await reintentar_sin_asignar(db) == 1
    assert lectura.estado == "pendiente" and lectura.paciente_id == p.id


# Avisos "!" y "?" del equipo (formato de una captura real, valores inventados)
CON_AVISOS = ["0*3+    8.0", NEG, "0? -", "0*1+    10", NEG, "0! -", "0 5.5", "0* +", "0*2+    75",
              "0 1.030", "0 200", "0!10", "0!normal", "0!normal"]


def test_decodifica_avisos_del_equipo():
    p = decodificar_parametro("0!10")
    assert (p["alerta"], p["marca"], p["grado"]) == ("!", False, "10")
    p = decodificar_parametro("0? -")
    assert (p["alerta"], p["grado"]) == ("?", "-")
    p = decodificar_parametro("0*!2+ 75")
    assert (p["alerta"], p["marca"], p["grado"], p["conc"]) == ("!", True, "2+", "75")
    assert decodificar_parametro("0*2+ 250")["alerta"] == ""


@pytest.mark.asyncio
async def test_parametros_con_aviso_no_se_cargan_ni_dejan_resultados_vacios(db):
    p = await _paciente(db)
    await vincular_peticion(db, "99900001", p, "api")
    lectura, _ = await registrar_lectura(db, mensaje(params=CON_AVISOS), "UC-1000 prueba")
    assert lectura.estado == "pendiente" and "BIL, PRO, ALB, P/C, A/C" in lectura.mensaje

    out = await aplicar_lectura(db, lectura, await _usuario(db))
    await db.commit()
    assert out["ok"] and any("ALB" in a and "a mano" in a for a in out["avisos"])
    v = await valores(db, p.id)
    hoy = date(2026, 12, 18)
    assert ("ALBOR", hoy) not in v and ("ACR", hoy) not in v   # nada de albúmina vacía
    assert v[("CRE01", hoy)] == (200.0, "tira_uc1000")
    ego = (await db.execute(select(ExamenOrina).where(ExamenOrina.paciente_id == p.id))).scalar_one()
    assert ego.proteinas is None and ego.bilirrubina is None     # con aviso: los captura el químico
    assert (ego.densidad, ego.ph, ego.glucosa) == ("1.030", "5.5", "Negativo")


@pytest.mark.asyncio
async def test_lectura_guardada_antes_del_cambio_se_redecodifica(db):
    """Lecturas viejas traen el aviso pegado al grado ("!10"): se vuelven a leer desde el texto del equipo."""
    p = await _paciente(db)
    await vincular_peticion(db, "99900001", p, "api")
    lectura, _ = await registrar_lectura(db, mensaje(params=CON_AVISOS), "UC-1000 prueba")
    datos = json.loads(lectura.resultados)
    for v in datos["parametros"].values():
        v.pop("alerta", None)
    datos["parametros"]["ALB"]["grado"] = "!10"
    lectura.resultados = json.dumps(datos)
    out = await aplicar_lectura(db, lectura, await _usuario(db))
    await db.commit()
    assert out["ok"] and ("ALBOR", date(2026, 12, 18)) not in await valores(db, p.id)
