"""Autorregistro público con selección de cita. Datos sintéticos (CURP generadas con dígito verificador válido)."""
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.core import tiempo
from app.models import Cita, Paciente, PreRegistro
from app.routes import publico
from app.services.autorregistro import _CURP_VALORES, datos_de_curp, sumar_dias_habiles


def curp_sintetica(base17: str) -> str:
    suma = sum(_CURP_VALORES.index(c) * (18 - i) for i, c in enumerate(base17))
    return base17 + str((10 - suma % 10) % 10)


def formulario(curp, fecha, **extra):
    datos = {
        "nombre": "Prueba", "apellido_paterno": "Sintetica", "apellido_materno": "Registro", "curp": curp,
        "telefono": "449 000 0000", "domicilio": "Calle Ficticia 1, Col. Demo", "codigo_postal": "20000",
        "estado_residencia": "Aguascalientes", "municipio_residencia": "Aguascalientes", "peso": 70, "estatura": 165,
        "derechohabiencia": "IMSS", "suplemento": "No", "tipo_agua": "agua de la llave", "cocina_agua_llave": "Sí",
        "padecimientos": ["Ningun padecimiento"], "fecha": fecha, "acepta_aviso": True,
        "consentimientos": {"whatsapp": True}, "curp_confirmada": True,
    }
    datos.update(extra)
    return datos


@pytest.fixture(autouse=True)
def sin_limite_por_ip():
    publico._envios.clear()
    yield
    publico._envios.clear()


def test_curp_y_dias_habiles():
    curp = curp_sintetica("XEXX800315MASRRA0")
    info = datos_de_curp(curp)
    assert info["fecha_nacimiento"] == date(1980, 3, 15) and info["sexo"] == "F"
    assert info["entidad_nacimiento"] == "Aguascalientes"
    malo = curp[:-1] + str((int(curp[-1]) + 1) % 10)
    assert datos_de_curp(malo) is None                       # dígito verificador incorrecto
    assert datos_de_curp(curp_sintetica("XEXX801345MASRRA0")) is None   # fecha imposible
    # jueves + 2 hábiles = lunes; viernes + 2 hábiles = martes; con el lunes inhábil, el martes
    assert sumar_dias_habiles(date(2026, 12, 17), 2, set()) == date(2026, 12, 21)
    assert sumar_dias_habiles(date(2026, 12, 18), 2, set()) == date(2026, 12, 22)
    assert sumar_dias_habiles(date(2026, 12, 17), 2, {date(2026, 12, 21)}) == date(2026, 12, 22)


@pytest.mark.asyncio
async def test_registro_publico_y_limites(client, auth_headers, db_session):
    disp = (await client.get("/api/publico/registro/disponibilidad")).json()
    primero = date.fromisoformat(disp["primer_dia"])
    assert primero == sumar_dias_habiles(tiempo.hoy(), 2, set())
    assert all(date.fromisoformat(d["fecha"]) >= primero and date.fromisoformat(d["fecha"]).weekday() < 5
               for d in disp["dias"])
    # Elegir un día que nadie más usa en estas pruebas
    fecha = disp["dias"][-1]["fecha"]

    # Antes de la primera fecha permitida: no se acepta
    r = await client.post("/api/publico/registro",
                          json=formulario(curp_sintetica("XEXX800315MASRRA0"), tiempo.hoy().isoformat()))
    assert r.status_code == 409

    # CURP inválida, campo trampa y aviso sin aceptar
    r = await client.post("/api/publico/registro", json=formulario("XEXX800315MASRRA00", fecha))
    assert r.status_code == 422 and "CURP" in r.json()["detail"]
    r = await client.post("/api/publico/registro",
                          json=formulario(curp_sintetica("XEXX800315MASRRA0"), fecha, sitio_web="http://spam"))
    assert r.status_code == 422
    r = await client.post("/api/publico/registro",
                          json=formulario(curp_sintetica("XEXX800315MASRRA0"), fecha, acepta_aviso=False))
    assert r.status_code == 422
    publico._envios.clear()

    # Registro válido: crea el perfil con datos de la CURP y la cita por autorregistro
    curp = curp_sintetica("XEXX800315MASRRA0")
    r = await client.post("/api/publico/registro", json=formulario(curp, fecha, servicio="Nefrología"))
    assert r.status_code == 201, r.text
    comp = r.json()
    assert comp["folio"].startswith("R") and len(comp["folio"]) == 8 and comp["codigo_barras_svg"].startswith("<svg")
    p = (await db_session.execute(select(Paciente).where(Paciente.identificacion == curp))).scalar_one()
    assert p.fecha_nacimiento == date(1980, 3, 15) and p.sexo == "F" and p.whatsapp == "4490000000"
    assert float(p.estatura) == 165 and p.padecimientos == "Ningun padecimiento"
    cita = (await db_session.execute(select(Cita).where(Cita.paciente_id == p.id))).scalar_one()
    assert cita.canal == "autorregistro" and cita.servicio == "Nefrología"

    # Segunda cita de la misma persona: se rechaza
    r = await client.post("/api/publico/registro", json=formulario(curp, fecha))
    assert r.status_code == 409 and "Ya tienes una cita" in r.json()["detail"]

    # Recepción encuentra la cita por folio
    citas = (await client.get("/api/citas", headers=auth_headers, params={"folio": comp["folio"].lower()})).json()
    assert len(citas) == 1 and citas[0]["folio"] == comp["folio"] and not citas[0]["datos_por_revisar"]

    # Cupo diario de autorregistro: 7 por día
    publico._envios.clear()
    for i in range(6):
        r = await client.post("/api/publico/registro",
                              json=formulario(curp_sintetica(f"XEXX80031{i}HASRRB0"), fecha))
        assert r.status_code == 201, r.text
        publico._envios.clear()
    r = await client.post("/api/publico/registro", json=formulario(curp_sintetica("XEXX800317HASRRB0"), fecha))
    assert r.status_code == 409 and "lugares" in r.json()["detail"]
    disp = (await client.get("/api/publico/registro/disponibilidad")).json()
    assert fecha not in [d["fecha"] for d in disp["dias"]]


@pytest.mark.asyncio
async def test_curp_existente_no_modifica_el_perfil(client, auth_headers, db_session):
    curp = curp_sintetica("XEXX750101HASRRC0")
    db_session.add(Paciente(identificacion=curp, nombre="ORIGINAL", apellido="PERFIL", telefono="4491111111",
                            origen="servicio_externo"))
    await db_session.commit()
    fecha = (await client.get("/api/publico/registro/disponibilidad")).json()["dias"][0]["fecha"]

    r = await client.post("/api/publico/registro", json=formulario(curp, fecha, nombre="Otro Nombre"))
    assert r.status_code == 201, r.text
    p = (await db_session.execute(select(Paciente).where(Paciente.identificacion == curp))).scalar_one()
    await db_session.refresh(p)
    assert p.nombre == "ORIGINAL" and p.telefono == "4491111111"

    cita = (await client.get("/api/citas", headers=auth_headers, params={"folio": r.json()["folio"]})).json()[0]
    assert cita["datos_por_revisar"]
    rev = (await client.get(f"/api/citas/{cita['id']}/preregistro", headers=auth_headers)).json()
    campos = {c["campo"]: c for c in rev["cambios"]}
    assert campos["nombre"]["actual"] == "ORIGINAL" and campos["nombre"]["enviado"] == "OTRO NOMBRE"
    assert campos["telefono"]["enviado"] == "4490000000"

    # Recepción acepta solo el teléfono
    r = await client.post(f"/api/citas/{cita['id']}/preregistro/revisar", headers=auth_headers,
                          json={"campos": ["telefono", "fecha_nacimiento"]})
    assert r.status_code == 200
    await db_session.refresh(p)
    assert p.telefono == "4490000000" and p.nombre == "ORIGINAL" and p.fecha_nacimiento == date(1975, 1, 1)
    pre = (await db_session.execute(select(PreRegistro).where(PreRegistro.cita_id == cita["id"]))).scalar_one()
    await db_session.refresh(pre)
    assert pre.estado == "revisado"


@pytest.mark.asyncio
async def test_limite_por_ip(client):
    fecha = (await client.get("/api/publico/registro/disponibilidad")).json()["dias"][0]["fecha"]
    codigos = []
    for i in range(6):
        r = await client.post("/api/publico/registro", json=formulario("INVALIDA000000000X", fecha),
                              headers={"CF-Connecting-IP": "203.0.113.9"})
        codigos.append(r.status_code)
    assert codigos[:5] == [422] * 5 and codigos[5] == 429


def test_descanso_obligatorio():
    from app.services.autorregistro import descanso_obligatorio, dias_inhabiles
    assert descanso_obligatorio(2027) == {date(2027, 1, 1), date(2027, 2, 1), date(2027, 3, 15), date(2027, 5, 1),
                                          date(2027, 9, 16), date(2027, 11, 15), date(2027, 12, 25)}
    assert date(2030, 10, 1) in descanso_obligatorio(2030)
    inh = dias_inhabiles("2026-12-24, basura", desde=date(2026, 12, 17))
    assert {date(2026, 12, 24), date(2026, 12, 25), date(2027, 1, 1)} <= inh
    # jueves 24 + 2 hábiles saltando 24, 25 (feriado) → lunes 28, martes 29
    assert sumar_dias_habiles(date(2026, 12, 23), 2, inh) == date(2026, 12, 29)


@pytest.mark.asyncio
async def test_perfil_sin_curp_no_se_adopta_sin_revision(client, auth_headers, db_session):
    """Un perfil capturado sin CURP (SYN-) con el mismo nombre y nacimiento: se liga, pero no se toca."""
    curp = curp_sintetica("XEXX660707HASRRG0")
    db_session.add(Paciente(identificacion="SYN-PRUEBA0000001", nombre="PRUEBA", apellido="SINTETICA",
                            apellido_materno="REGISTRO", sexo="M", fecha_nacimiento=date(1966, 7, 7),
                            telefono="4492222222", origen="servicio_externo"))
    await db_session.commit()
    fecha = (await client.get("/api/publico/registro/disponibilidad")).json()["dias"][1]["fecha"]
    r = await client.post("/api/publico/registro", json=formulario(curp, fecha))
    assert r.status_code == 201, r.text

    perfiles = (await db_session.execute(
        select(Paciente).where(Paciente.identificacion.in_([curp, "SYN-PRUEBA0000001"])))).scalars().all()
    for p in perfiles:
        await db_session.refresh(p)
    assert [p.identificacion for p in perfiles] == ["SYN-PRUEBA0000001"] and perfiles[0].telefono == "4492222222"

    cita = (await client.get("/api/citas", headers=auth_headers, params={"folio": r.json()["folio"]})).json()[0]
    assert cita["datos_por_revisar"] and cita["paciente_id"] == perfiles[0].id
    rev = (await client.get(f"/api/citas/{cita['id']}/preregistro", headers=auth_headers)).json()
    assert rev["perfil_sin_curp"]
    r = await client.post(f"/api/citas/{cita['id']}/preregistro/revisar", headers=auth_headers,
                          json={"campos": [], "asignar_curp": True})
    assert r.status_code == 200, r.text
    await db_session.refresh(perfiles[0])
    assert perfiles[0].identificacion == curp


def test_curp_coincide_con_nombre():
    from app.services.autorregistro import discrepancias_curp
    # Prueba Sintetica Registro → S I R P … N G R ; de la Cruz / María / Ñ / sin materno
    assert discrepancias_curp(curp_sintetica("SIRP800315MASNGR0"), "Prueba", "Sintética", "Registro") == []
    assert discrepancias_curp(curp_sintetica("CUMR800101HASRXL0"), "Raúl", "de la Cruz", "Muñoz") == []
    assert discrepancias_curp(curp_sintetica("LOHA800101MASPRN0"), "María de los Ángeles", "López",
                              "Hernández") == []
    assert discrepancias_curp(curp_sintetica("PEXL800101HASRXS0"), "José Luis", "Pérez", None) == []
    assert discrepancias_curp(curp_sintetica("SIRP800315MASNGR0"), "Ana", "Sintética", "Registro") == ["nombre"]
    assert discrepancias_curp(curp_sintetica("SIRP800315MASNGR0"), "Prueba", "Otro", "Registro") == [
        "apellido paterno"]


@pytest.mark.asyncio
async def test_curp_que_no_coincide_pide_confirmacion(client, auth_headers):
    fecha = (await client.get("/api/publico/registro/disponibilidad")).json()["dias"][2]["fecha"]
    ajena = curp_sintetica("SIRP800315MASNGR0")
    r = await client.post("/api/publico/registro",
                          json=formulario(ajena, fecha, nombre="Ana", curp_confirmada=False))
    assert r.status_code == 422 and "no coincide con tu nombre" in r.json()["detail"]
    publico._envios.clear()
    r = await client.post("/api/publico/registro", json=formulario(ajena, fecha, nombre="Ana"))
    assert r.status_code == 201
    cita = (await client.get("/api/citas", headers=auth_headers, params={"folio": r.json()["folio"]})).json()[0]
    assert cita["alerta_curp"] == ["nombre"]
    publico._envios.clear()
    buena = curp_sintetica("SIRP800316HASNGR0")
    r = await client.post("/api/publico/registro", json=formulario(buena, fecha, curp_confirmada=False))
    assert r.status_code == 201, r.text


@pytest.mark.asyncio
async def test_reglas_editables_y_periodos(client, auth_headers):
    actuales = (await client.get("/api/agenda/autorregistro", headers=auth_headers)).json()
    assert actuales["cupo_diario"] == 7 and actuales["dias_habiles_min"] == 2
    disp = (await client.get("/api/publico/registro/disponibilidad")).json()
    d1, d2 = disp["dias"][3]["fecha"], disp["dias"][4]["fecha"]

    # Periodos encimados: se rechazan
    r = await client.put("/api/agenda/autorregistro", headers=auth_headers, json={
        "cupo_diario": 7, "dias_habiles_min": 2,
        "periodos": [{"fecha_inicio": d1, "fecha_fin": d2, "cupo_diario": 0},
                     {"fecha_inicio": d2, "fecha_fin": d2, "cupo_diario": 20}]})
    assert r.status_code == 422

    # d1 cerrado (vacaciones), d2 con 1 lugar (campaña al revés), anticipación de 3 días
    r = await client.put("/api/agenda/autorregistro", headers=auth_headers, json={
        "cupo_diario": 7, "dias_habiles_min": 3,
        "periodos": [{"fecha_inicio": d1, "fecha_fin": d1, "cupo_diario": 0, "motivo": "Vacaciones"},
                     {"fecha_inicio": d2, "fecha_fin": d2, "cupo_diario": 1, "motivo": "Prueba"}]})
    assert r.status_code == 200, r.text
    assert len(r.json()["periodos"]) == 2
    disp = (await client.get("/api/publico/registro/disponibilidad")).json()
    from app.services.autorregistro import dias_inhabiles
    assert disp["primer_dia"] == sumar_dias_habiles(tiempo.hoy(), 3, dias_inhabiles("")).isoformat()
    fechas = [d["fecha"] for d in disp["dias"]]
    assert d1 not in fechas and d2 in fechas
    r = await client.post("/api/publico/registro", json=formulario(curp_sintetica("XEXX900101HASRRJ0"), d2))
    assert r.status_code == 201, r.text
    publico._envios.clear()
    r = await client.post("/api/publico/registro", json=formulario(curp_sintetica("XEXX900102HASRRJ0"), d2))
    assert r.status_code == 409

    # Solo administradores cambian las reglas; se restablecen para las demás pruebas
    r = await client.put("/api/agenda/autorregistro", headers=auth_headers,
                         json={"cupo_diario": 7, "dias_habiles_min": 2, "periodos": []})
    assert r.status_code == 200 and r.json()["periodos"] == []


def test_hoy_usa_la_hora_del_laboratorio():
    # El servidor corre en UTC: "hoy" debe ser el día de Aguascalientes, no el de UTC
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    local = datetime.now(ZoneInfo("America/Mexico_City"))
    assert tiempo.hoy() == local.date()
    assert abs((tiempo.ahora() - local.replace(tzinfo=None)).total_seconds()) < 60
    assert tiempo.ahora().tzinfo is None and datetime.now(timezone.utc).utcoffset().total_seconds() == 0


def test_sede_segun_hora():
    from datetime import time
    from app.services.sedes import sede_para
    assert sede_para(time(8, 0))["clave"] == "inaer"
    assert sede_para(time(9, 40))["clave"] == "inaer"
    assert sede_para(time(10, 0))["clave"] == "laboratorio"
    assert sede_para(time(16, 0))["clave"] == "laboratorio"
    assert sede_para(None) is None
    for s in (sede_para(time(8, 0)), sede_para(time(12, 0))):
        assert s["direccion"] and s["maps_url"].startswith("https://www.google.com/maps/")


@pytest.mark.asyncio
async def test_opciones_incluye_sedes(client):
    op = (await client.get("/api/publico/registro/opciones")).json()
    assert [s["clave"] for s in op["sedes"]] == ["inaer", "laboratorio"]
    assert any("3 horas" in i for i in op["indicaciones"])


@pytest.mark.asyncio
async def test_seguimiento(client, db_session):
    from app.services.autorregistro import dias_inhabiles, restar_dias_habiles
    curp = curp_sintetica("XEXX750505HASRRS0")
    db_session.add(Paciente(identificacion=curp, nombre="PRUEBA SEGUIMIENTO", apellido="SINTETICO",
                            telefono="4490001234"))
    await db_session.commit()

    # Tamizaje sin EGO; seguimiento con sus propios estudios
    op = (await client.get("/api/publico/registro/opciones")).json()
    assert "Examen general de orina" not in op["estudios"]
    op_seg = (await client.get("/api/publico/seguimiento/opciones")).json()
    assert op_seg["estudios_detalle"]

    # Identidad: CURP + últimos 4 del teléfono; misma respuesta si no existe o no coincide
    r = await client.post("/api/publico/seguimiento/verificar", json={"curp": curp, "telefono4": "9999"})
    assert r.status_code == 404
    r2 = await client.post("/api/publico/seguimiento/verificar",
                           json={"curp": curp_sintetica("XEXX750506HASRRS0"), "telefono4": "1234"})
    assert r2.status_code == 404 and r2.json()["detail"] == r.json()["detail"]
    r = await client.post("/api/publico/seguimiento/verificar", json={"curp": curp.lower(), "telefono4": "1234"})
    assert r.status_code == 200 and r.json() == {"nombre": "Prueba", "cita_activa": None}

    # Días: nunca en los 2 días hábiles previos a la consulta
    consulta = tiempo.hoy() + timedelta(days=40)
    disp = (await client.get(f"/api/publico/seguimiento/disponibilidad?consulta={consulta}")).json()
    limite = restar_dias_habiles(consulta, 3, dias_inhabiles(""))
    assert disp["ultimo_dia"] == limite.isoformat()
    fechas = [d["fecha"] for d in disp["dias"]]
    assert fechas and max(fechas) <= limite.isoformat()
    assert min(fechas) >= (consulta - timedelta(days=30)).isoformat()
    # Consulta demasiado próxima: sin días
    pronto = (await client.get(
        f"/api/publico/seguimiento/disponibilidad?consulta={tiempo.hoy() + timedelta(days=2)}")).json()
    assert pronto["dias"] == []

    cuerpo = {"curp": curp, "telefono4": "1234", "fecha_consulta": str(consulta), "acepta_aviso": True,
              "whatsapp": True}
    r = await client.post("/api/publico/seguimiento", json={**cuerpo, "fecha": str(consulta - timedelta(days=1))})
    assert r.status_code == 409                                  # dentro de los 2 días previos
    r = await client.post("/api/publico/seguimiento", json={**cuerpo, "fecha": fechas[0]})
    assert r.status_code == 201, r.text
    assert r.json()["folio"] and r.json()["fecha_consulta"] == str(consulta)
    cita = (await db_session.execute(select(Cita).where(Cita.canal == "seguimiento"))).scalar_one()
    assert cita.fecha_consulta == consulta and cita.fecha.isoformat() == fechas[0]
    pre = (await db_session.execute(select(PreRegistro).where(PreRegistro.cita_id == cita.id))).scalar_one()
    assert pre.estado == "aplicado"
    # Una cita activa a la vez
    r = await client.post("/api/publico/seguimiento", json={**cuerpo, "fecha": fechas[-1]})
    assert r.status_code == 409
    r = await client.post("/api/publico/seguimiento/verificar", json={"curp": curp, "telefono4": "1234"})
    assert r.json()["cita_activa"]["fecha"] == fechas[0]
