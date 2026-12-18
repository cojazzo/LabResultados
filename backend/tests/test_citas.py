"""Citas de toma, etiquetas y seguimiento de muestras. Datos sintéticos."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.core import tiempo
from app.models import Lote, Paciente, Peticion, Prueba, Resultado
from app.services.citas import normalizar_estudios, tipos_requeridos

MANANA = tiempo.hoy() + timedelta(days=1)


async def nuevo_paciente(db, ident, nombre="SINTETICA", whatsapp=None, consent=False):
    p = Paciente(identificacion=ident, nombre=nombre, apellido="CITA", apellido_materno="PRUEBA", sexo="F",
                 fecha_nacimiento=date(1980, 1, 1), origen="servicio_externo", whatsapp=whatsapp,
                 whatsapp_consent=consent)
    db.add(p)
    await db.commit()
    return p


@pytest_asyncio.fixture
async def agenda(client, auth_headers):
    """Franja de 7:00 a 8:00 con cupo 1 el día de mañana; se limpia al terminar."""
    r = await client.put("/api/agenda/franjas", headers=auth_headers, json=[
        {"dia_semana": MANANA.weekday(), "hora_inicio": "07:00", "hora_fin": "08:00", "cupo": 1}])
    assert r.status_code == 200, r.text
    yield
    await client.put("/api/agenda/franjas", headers=auth_headers, json=[])


def test_estudios_y_contenedores():
    assert normalizar_estudios(["ego", "CRTS", "EGO"]) == ["CRTS", "EGO"]
    assert tipos_requeridos(["ACR", "EGO"]) == ["orina"]
    assert tipos_requeridos(["CRTS", "ACR"]) == ["suero", "orina"]
    with pytest.raises(ValueError):
        normalizar_estudios(["BH"])
    with pytest.raises(ValueError):
        normalizar_estudios([])


@pytest.mark.asyncio
async def test_flujo_cita_llegada_toma_y_resultado(client, auth_headers, db_session, agenda):
    db = db_session
    ana = await nuevo_paciente(db, "CITA-SINT-001", "ANA")
    bea = await nuevo_paciente(db, "CITA-SINT-002", "BEA")

    disp = (await client.get("/api/agenda/disponibilidad", headers=auth_headers,
                             params={"desde": MANANA.isoformat(), "dias": 1})).json()
    assert disp["dias"][0]["franjas"][0]["disponibles"] == 1

    # Agendar: la hora se ajusta al inicio de la franja
    r = await client.post("/api/citas", headers=auth_headers, json={
        "paciente_id": ana.id, "fecha": MANANA.isoformat(), "hora": "07:30", "estudios": ["CRTS", "EGO"],
        "fecha_consulta": (MANANA + timedelta(days=7)).isoformat(), "servicio": "Nefrología"})
    assert r.status_code == 201, r.text
    cita = r.json()
    assert cita["hora"] == "07:00:00" and cita["estado"] == "agendada" and cita["muestras"] == []

    # Franja llena y cita duplicada
    r = await client.post("/api/citas", headers=auth_headers, json={
        "paciente_id": bea.id, "fecha": MANANA.isoformat(), "hora": "07:00", "estudios": ["ACR"]})
    assert r.status_code == 409 and "lleno" in r.json()["detail"]
    r = await client.post("/api/citas", headers=auth_headers, json={
        "paciente_id": ana.id, "fecha": (MANANA + timedelta(days=7)).isoformat(), "estudios": ["ACR"]})
    assert r.status_code == 409
    # Fuera de horario
    r = await client.post("/api/citas", headers=auth_headers, json={
        "paciente_id": bea.id, "fecha": MANANA.isoformat(), "hora": "09:00", "estudios": ["ACR"]})
    assert r.status_code == 422

    # Etiquetas antes de la llegada: no hay muestras
    r = await client.get(f"/api/citas/{cita['id']}/etiquetas", headers=auth_headers)
    assert r.status_code == 409

    # Llegada (un día antes de lo agendado): la toma es hoy, se vincula la petición y se crean 2 muestras
    r = await client.post(f"/api/citas/{cita['id']}/llegada", headers=auth_headers,
                          json={"id_peticion": "99930001"})
    assert r.status_code == 200, r.text
    cita = r.json()
    assert cita["estado"] == "llego" and cita["fecha"] == tiempo.hoy().isoformat()
    assert [m["tipo"] for m in cita["muestras"]] == ["suero", "orina"]
    assert all(m["codigo"].startswith("M") and m["estado"] == "pendiente" for m in cita["muestras"])
    pet = (await db.execute(select(Peticion).where(Peticion.id_peticion == "99930001"))).scalar_one()
    assert pet.paciente_id == ana.id
    # Repetir la llegada no duplica muestras
    r = await client.post(f"/api/citas/{cita['id']}/llegada", headers=auth_headers, json={})
    assert len(r.json()["muestras"]) == 2

    r = await client.get(f"/api/citas/{cita['id']}/etiquetas", headers=auth_headers)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")

    suero, orina = cita["muestras"]
    # Escaneos: toma del suero; la orina llega al área sin toma registrada (aviso)
    r = await client.post("/api/muestras/escaneo", headers=auth_headers,
                          json={"codigo": suero["codigo"].lower(), "accion": "tomada"})
    assert r.status_code == 200 and r.json()["mensaje"] == "Toma registrada"
    r = await client.post("/api/muestras/escaneo", headers=auth_headers,
                          json={"codigo": suero["codigo"], "accion": "tomada"})
    assert "ya estaba" in r.json()["mensaje"]
    r = await client.post("/api/muestras/escaneo", headers=auth_headers,
                          json={"codigo": orina["codigo"], "accion": "recibida"})
    assert r.json()["aviso"]
    citas = (await client.get("/api/citas", headers=auth_headers)).json()
    assert next(c for c in citas if c["id"] == cita["id"])["estado"] == "tomada"

    r = await client.post("/api/muestras/escaneo", headers=auth_headers, json={"codigo": "M9999999", "accion": "tomada"})
    assert r.status_code == 404

    # Llega el resultado de creatinina sérica: el seguimiento cierra el suero; la orina sigue abierta
    prueba = (await db.execute(select(Prueba).where(Prueba.codigo == "CRTS"))).scalar_one_or_none()
    if not prueba:
        prueba = Prueba(codigo="CRTS", nombre="Creatinina Sérica", unidad="mg/dL", categoria="Función Renal")
        db.add(prueba)
    lote = Lote(nombre="lote-sintetico-citas")
    db.add(lote)
    await db.flush()
    db.add(Resultado(paciente_id=ana.id, prueba_id=prueba.id, lote_id=lote.id, valor=Decimal("0.9"),
                     fecha_toma=tiempo.hoy(), fuente="vitros"))
    await db.commit()

    seg = (await client.get("/api/muestras/seguimiento", headers=auth_headers)).json()
    codigos_abiertos = {a["codigo"] for a in seg["abiertas"]}
    assert seg["cerradas_ahora"] >= 1
    assert suero["codigo"] not in codigos_abiertos and orina["codigo"] in codigos_abiertos

    hist = (await client.get(f"/api/muestras/{suero['codigo']}/historial", headers=auth_headers)).json()
    assert [e["evento"] for e in hist["eventos"]] == ["etiqueta", "tomada", "resultado"]

    # La orina se pierde: se reagenda solo el EGO
    r = await client.post(f"/api/muestras/{orina['id']}/incidencia", headers=auth_headers, json={
        "tipo": "perdida", "motivo": "No se encontró en gradilla", "nueva_cita": MANANA.isoformat()})
    assert r.status_code == 200, r.text
    nueva = r.json()
    assert nueva["id"] != cita["id"] and nueva["estudios"] == ["EGO"] and nueva["id_peticion"] == "99930001"
    seg = (await client.get("/api/muestras/seguimiento", headers=auth_headers)).json()
    assert orina["codigo"] in {i["codigo"] for i in seg["incidencias"]}

    ind = (await client.get("/api/citas/indicadores", headers=auth_headers,
                            params={"desde": tiempo.hoy().isoformat(), "hasta": MANANA.isoformat()})).json()
    assert ind["muestras_perdidas"] >= 1 and ind["atendidas"] >= 1


@pytest.mark.asyncio
async def test_sin_cita_y_conflicto_de_peticion(client, auth_headers, db_session):
    db = db_session
    carla = await nuevo_paciente(db, "CITA-SINT-003", "CARLA")
    dora = await nuevo_paciente(db, "CITA-SINT-004", "DORA")

    r = await client.post("/api/citas", headers=auth_headers, json={
        "paciente_id": carla.id, "estudios": ["ACR", "EGO"], "sin_cita": True, "registrar_llegada": True,
        "id_peticion": "1799930002"})
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["sin_cita"] and c["estado"] == "llego" and c["id_peticion"] == "99930002"
    assert [m["tipo"] for m in c["muestras"]] == ["orina"]

    # La misma petición para otra persona: conflicto, no se registra la llegada
    r = await client.post("/api/citas", headers=auth_headers, json={
        "paciente_id": dora.id, "fecha": (tiempo.hoy() + timedelta(days=3)).isoformat(), "estudios": ["CRTS"],
        "id_peticion": "99930002"})
    assert r.status_code == 201
    r2 = await client.post(f"/api/citas/{r.json()['id']}/llegada", headers=auth_headers, json={})
    assert r2.status_code == 409 and "otra persona" in r2.json()["detail"]

    # Cancelar y reactivar
    r3 = await client.patch(f"/api/citas/{r.json()['id']}", headers=auth_headers, json={"estado": "cancelada"})
    assert r3.json()["estado"] == "cancelada"
    r3 = await client.patch(f"/api/citas/{r.json()['id']}", headers=auth_headers,
                            json={"estado": "agendada", "id_peticion": "99930003"})
    assert r3.status_code == 200 and r3.json()["estado"] == "agendada"


@pytest.mark.asyncio
async def test_recordatorios_solo_con_consentimiento(client, auth_headers, db_session):
    db = db_session
    fecha = tiempo.hoy() + timedelta(days=5)
    con = await nuevo_paciente(db, "CITA-SINT-005", "ELSA", whatsapp="4490000001", consent=True)
    sin = await nuevo_paciente(db, "CITA-SINT-006", "FABI", whatsapp="4490000002", consent=False)
    for p in (con, sin):
        r = await client.post("/api/citas", headers=auth_headers, json={
            "paciente_id": p.id, "fecha": fecha.isoformat(), "hora": "08:00", "estudios": ["CRTS", "EGO"]})
        assert r.status_code == 201, r.text

    rec = (await client.get("/api/citas/recordatorios", headers=auth_headers,
                            params={"fecha": fecha.isoformat()})).json()
    assert [c["nombre"] for c in rec["citas"]] == ["ELSA"]
    assert rec["citas"][0]["indicaciones"]
    cid = rec["citas"][0]["cita_id"]
    await client.post(f"/api/citas/{cid}/recordatorio-enviado", headers=auth_headers)
    rec = (await client.get("/api/citas/recordatorios", headers=auth_headers,
                            params={"fecha": fecha.isoformat()})).json()
    assert rec["citas"] == []
