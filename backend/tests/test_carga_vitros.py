"""Página de carga del Vitros detrás de Cloudflare Access. Datos sintéticos; las llaves de Access se simulan."""
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config import get_settings
from app.routes import carga_vitros
from tests.test_vitros_correo import excel_vitros

TEAM = "prueba.cloudflareaccess.com"
AUD = "aud-de-prueba"
LLAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTRA_LLAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(correo="quimica@chmh.example", aud=AUD, iss=f"https://{TEAM}", llave=LLAVE, exp=300):
    ahora = int(time.time())
    return jwt.encode({"email": correo, "aud": [aud], "iss": iss, "iat": ahora, "exp": ahora + exp},
                      llave, algorithm="RS256")


def h(tok):
    return {"Cf-Access-Jwt-Assertion": tok}


@pytest.fixture
def access(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "CF_ACCESS_TEAM_DOMAIN", TEAM)
    monkeypatch.setattr(s, "CF_ACCESS_AUD", AUD)
    monkeypatch.setattr(s, "VITROS_CARGA_CORREOS", "@chmh.example")
    monkeypatch.setattr(carga_vitros, "_llave_publica", lambda tok, team: LLAVE.public_key())
    carga_vitros._subidas.clear()


@pytest.mark.asyncio
async def test_sin_configurar_la_pagina_esta_desactivada(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "CF_ACCESS_AUD", "")
    r = await client.get("/api/carga-vitros/sesion", headers=h(token()))
    assert r.status_code == 503


@pytest.mark.asyncio
async def test_solo_entra_un_token_valido_de_un_correo_autorizado(client, access):
    assert (await client.get("/api/carga-vitros/sesion")).status_code == 401
    assert (await client.get("/api/carga-vitros/sesion", headers=h("no-es-jwt"))).status_code == 401
    assert (await client.get("/api/carga-vitros/sesion", headers=h(token(aud="otra-app")))).status_code == 401
    assert (await client.get("/api/carga-vitros/sesion", headers=h(token(iss="https://otro.example")))).status_code == 401
    assert (await client.get("/api/carga-vitros/sesion", headers=h(token(exp=-60)))).status_code == 401
    assert (await client.get("/api/carga-vitros/sesion", headers=h(token(llave=OTRA_LLAVE)))).status_code == 401
    assert (await client.get("/api/carga-vitros/sesion", headers=h(token("alguien@gmail.example")))).status_code == 403
    # el resto de la API sigue pidiendo sesión de LabResultados aunque traiga el token de Access
    assert (await client.get("/api/equipos/lecturas", headers=h(token()))).status_code == 401

    r = await client.get("/api/carga-vitros/sesion", headers=h(token("Quimica@CHMH.example")))
    assert r.status_code == 200 and r.json()["correo"] == "quimica@chmh.example"
    r = await client.get("/api/carga-vitros/sesion", cookies={"CF_Authorization": token()})
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_subir_carga_una_vez_y_no_devuelve_valores_de_celdas(client, access):
    contenido = excel_vitros(numero="99900555", curp="TEST050505MASDDD05")
    archivo = {"archivo": ("vitros_prueba.xlsx", contenido,
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    r = await client.post("/api/carga-vitros/subir", files=archivo, headers=h(token()))
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["estado"] == "cargado" and cuerpo["total"] == 1
    assert all(set(e) == {"fila", "columna", "error"} for e in cuerpo["errores"])

    r2 = await client.post("/api/carga-vitros/subir", files=archivo, headers=h(token()))
    assert r2.json()["estado"] == "duplicado" and r2.json()["lote_id"] == cuerpo["lote_id"]

    r = await client.post("/api/carga-vitros/subir", headers=h(token()),
                          files={"archivo": ("notas.xlsx", b"no es excel", "application/octet-stream")})
    assert r.json()["estado"] == "rechazado"

    cargas = (await client.get("/api/carga-vitros/cargas", headers=h(token()))).json()
    assert [c["lote_id"] for c in cargas] == [cuerpo["lote_id"]]
    # otra persona autorizada no ve las cargas ajenas
    assert (await client.get("/api/carga-vitros/cargas", headers=h(token("otra@chmh.example")))).json() == []


@pytest.mark.asyncio
async def test_limite_de_cargas_por_hora(client, access, monkeypatch):
    monkeypatch.setattr(carga_vitros, "MAX_SUBIDAS_POR_HORA", 2)
    archivo = {"archivo": ("x.xlsx", b"x", "application/octet-stream")}
    codigos = [(await client.post("/api/carga-vitros/subir", files=archivo, headers=h(token()))).status_code
               for _ in range(3)]
    assert codigos == [200, 200, 429]
