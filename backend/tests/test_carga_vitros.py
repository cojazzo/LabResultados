"""Página de carga del Vitros con usuarios de rol carga_vitros. Datos y usuarios sintéticos."""
import itertools

import pytest

from app.routes import carga_vitros
from tests.test_vitros_correo import excel_vitros

CONTRASENA = "clave-de-prueba-12"
_n = itertools.count()


@pytest.fixture(autouse=True)
def limpiar_contadores():
    carga_vitros._fallos.clear()
    carga_vitros._subidas.clear()


async def crear_usuario(client, auth_headers, rol="carga_vitros", password=CONTRASENA):
    n = next(_n)
    r = await client.post("/api/auth/register", headers=auth_headers, json={
        "username": f"quimica_prueba_{n}_{rol}", "email": f"quimica{n}.{rol}@chmh.example", "password": password,
        "nombre_completo": "Química Ficticia", "rol": rol})
    return r


async def entrar(client, usuario, contrasena=CONTRASENA, ip="203.0.113.10"):
    return await client.post("/api/carga-vitros/entrar", json={"usuario": usuario, "contrasena": contrasena},
                             headers={"CF-Connecting-IP": ip})


async def sesion_de(client, auth_headers):
    usuario = (await crear_usuario(client, auth_headers)).json()["username"]
    token = (await entrar(client, usuario)).json()["token"]
    return usuario, {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_contrasena_minima_para_el_rol_externo(client, auth_headers):
    assert (await crear_usuario(client, auth_headers, password="corta")).status_code == 400
    otro = (await crear_usuario(client, auth_headers, rol="tecnico", password="corta")).json()
    r = await client.put(f"/api/auth/users/{otro['id']}", headers=auth_headers, json={"rol": "carga_vitros"})
    assert r.status_code == 400  # cambiar a este rol exige contraseña nueva y larga
    r = await client.put(f"/api/auth/users/{otro['id']}", headers=auth_headers,
                         json={"rol": "carga_vitros", "password": CONTRASENA})
    assert r.status_code == 200 and r.json()["rol"] == "carga_vitros"


@pytest.mark.asyncio
async def test_solo_entra_el_rol_carga_vitros_y_no_cruza_al_panel(client, auth_headers):
    usuario = (await crear_usuario(client, auth_headers)).json()["username"]
    tecnico = (await crear_usuario(client, auth_headers, rol="tecnico")).json()["username"]

    # un técnico (o el admin) no entra por la página externa, con el mismo mensaje que una contraseña mala
    r = await entrar(client, tecnico)
    assert r.status_code == 401 and r.json()["detail"] == carga_vitros.CREDENCIALES_INVALIDAS
    assert (await entrar(client, "admin", "admin123")).status_code == 401
    assert (await entrar(client, usuario, "otra-cosa")).json()["detail"] == carga_vitros.CREDENCIALES_INVALIDAS
    assert (await entrar(client, "no_existe")).json()["detail"] == carga_vitros.CREDENCIALES_INVALIDAS

    r = await entrar(client, usuario)
    assert r.status_code == 200
    propio = {"Authorization": f"Bearer {r.json()['token']}"}
    assert (await client.get("/api/carga-vitros/sesion", headers=propio)).json()["usuario"] == usuario

    # el token de la página no sirve en el panel, y el usuario externo no entra al panel
    assert (await client.get("/api/auth/me", headers=propio)).status_code == 401
    r = await client.post("/api/auth/login", data={"username": usuario, "password": CONTRASENA})
    assert r.status_code == 403
    # el token del panel no sirve en la página
    assert (await client.get("/api/carga-vitros/sesion", headers=auth_headers)).status_code == 401
    assert (await client.get("/api/carga-vitros/sesion")).status_code == 401


@pytest.mark.asyncio
async def test_bloqueo_tras_intentos_fallidos(client, auth_headers):
    usuario = (await crear_usuario(client, auth_headers)).json()["username"]
    for _ in range(carga_vitros.MAX_FALLOS_USUARIO):
        assert (await entrar(client, usuario, "mala")).status_code == 401
    # bloqueada aunque ahora ponga la contraseña correcta
    assert (await entrar(client, usuario)).status_code == 429

    carga_vitros._fallos.clear()
    ip = "198.51.100.7"
    for i in range(carga_vitros.MAX_FALLOS_IP):
        await entrar(client, f"adivinando_{i}", "mala", ip=ip)
    assert (await entrar(client, usuario, ip=ip)).status_code == 429
    assert (await entrar(client, usuario, ip="198.51.100.8")).status_code == 200


@pytest.mark.asyncio
async def test_usuario_desactivado_pierde_la_sesion(client, auth_headers):
    usuario, h = await sesion_de(client, auth_headers)
    uid = next(u["id"] for u in (await client.get("/api/auth/users", headers=auth_headers)).json()
               if u["username"] == usuario)
    assert (await client.patch(f"/api/auth/users/{uid}/toggle-active", headers=auth_headers)).status_code == 200
    assert (await client.get("/api/carga-vitros/sesion", headers=h)).status_code == 401
    assert (await entrar(client, usuario)).status_code == 401


@pytest.mark.asyncio
async def test_subir_carga_una_vez_y_no_devuelve_valores_de_celdas(client, auth_headers):
    _, h = await sesion_de(client, auth_headers)
    contenido = excel_vitros(numero="99900555", curp="TEST050505MASDDD05")
    archivo = {"archivo": ("vitros_prueba.xlsx", contenido,
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    r = await client.post("/api/carga-vitros/subir", files=archivo, headers=h)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["estado"] == "cargado" and cuerpo["total"] == 1
    assert all(set(e) == {"fila", "columna", "error"} for e in cuerpo["errores"])

    r2 = await client.post("/api/carga-vitros/subir", files=archivo, headers=h)
    assert r2.json()["estado"] == "duplicado" and r2.json()["lote_id"] == cuerpo["lote_id"]

    r = await client.post("/api/carga-vitros/subir", headers=h,
                          files={"archivo": ("notas.xlsx", b"no es excel", "application/octet-stream")})
    assert r.json()["estado"] == "rechazado"

    cargas = (await client.get("/api/carga-vitros/cargas", headers=h)).json()
    assert [c["lote_id"] for c in cargas] == [cuerpo["lote_id"]]
    # otra persona no ve las cargas ajenas
    _, otra = await sesion_de(client, auth_headers)
    assert (await client.get("/api/carga-vitros/cargas", headers=otra)).json() == []


@pytest.mark.asyncio
async def test_limite_de_cargas_por_hora(client, auth_headers, monkeypatch):
    monkeypatch.setattr(carga_vitros, "MAX_SUBIDAS_POR_HORA", 2)
    _, h = await sesion_de(client, auth_headers)
    archivo = {"archivo": ("x.xlsx", b"x", "application/octet-stream")}
    codigos = [(await client.post("/api/carga-vitros/subir", files=archivo, headers=h)).status_code
               for _ in range(3)]
    assert codigos == [200, 200, 429]
