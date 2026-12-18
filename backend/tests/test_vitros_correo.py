"""Carga del Excel del Vitros por correo. Datos sintéticos; el buzón se simula (no se habla con Exchange)."""
import base64
import io

import pandas as pd
import pytest
from sqlalchemy import select

from app.config import get_settings
from app.models import LecturaEquipo, Lote, Paciente
from app.services.uc1000_host import registrar_lectura
from app.services.vitros_correo import remitente_autorizado, respuesta_html, revisar_buzon
from tests.test_tamiz_integration import db  # noqa: F401  (fixture)
from tests.test_uc1000_host import mensaje

CURP = "TEST040404HASDDD04"


def excel_vitros(numero="99900123", curp=CURP, cre="120") -> bytes:
    buf = io.BytesIO()
    pd.DataFrame([{"Fecha": "2026-12-18", "Número": numero, "Nombre del Paciente": "LUIS",
                   "Apellidos": "FICTICIO", "NTS": curp, "CRE01": cre}]).to_excel(buf, index=False)
    return buf.getvalue()


def correo(remitente, *adjuntos, ident="m1"):
    return {"id": ident, "changekey": "ck", "remitente": remitente, "asunto": "Resultados Vitros",
            "adjuntos": [{"nombre": n, "contenido_base64": base64.b64encode(c).decode()} for n, c in adjuntos]}


class BuzonFalso:
    def __init__(self, mensajes):
        self.mensajes, self.marcas = mensajes, []

    async def adjuntos(self):
        return self.mensajes

    async def marcar(self, mensaje, accion, carpeta=None, respuesta=None):
        self.marcas.append((mensaje["id"], accion, carpeta, respuesta))


@pytest.fixture
def remitentes(monkeypatch):
    monkeypatch.setattr(get_settings(), "VITROS_REMITENTES", "lab.chmh@ejemplo.gob.mx, @hospital.ejemplo.mx")


def test_remitentes_autorizados():
    lista = ["lab.chmh@ejemplo.gob.mx", "@hospital.ejemplo.mx"]
    assert remitente_autorizado("Lab.CHMH@ejemplo.gob.mx", lista)
    assert remitente_autorizado("quien@hospital.ejemplo.mx", lista)
    assert not remitente_autorizado("quien@otro.hospital.ejemplo.mx", lista)
    assert not remitente_autorizado("x@ejemplo.gob.mx", lista)
    assert not remitente_autorizado("", lista)


@pytest.mark.asyncio
async def test_sin_remitentes_configurados_no_toca_el_buzon(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "VITROS_REMITENTES", "")
    buzon = BuzonFalso([correo("lab.chmh@ejemplo.gob.mx", ("v.xlsx", excel_vitros()))])
    assert (await revisar_buzon(db, buzon))["estado"] == "sin_configurar"
    assert buzon.marcas == []


@pytest.mark.asyncio
async def test_carga_el_excel_contesta_y_mueve_sin_duplicar(db, remitentes):
    archivo = excel_vitros()
    buzon = BuzonFalso([correo("lab.chmh@ejemplo.gob.mx", ("vitros.xlsx", archivo))])
    out = await revisar_buzon(db, buzon)
    (c,) = out["correos"]
    assert c["estado"] == "procesado" and c["archivos"][0]["estado"] == "cargado"
    assert c["archivos"][0]["exitosos"] == 1
    (_, accion, carpeta, respuesta) = buzon.marcas[0]
    assert accion == "mover" and carpeta == "Vitros procesados" and "1 de 1 filas cargadas" in respuesta
    assert (await db.execute(select(Paciente).where(Paciente.identificacion == CURP))).scalar_one()

    # El mismo archivo reenviado en otro correo no se vuelve a cargar
    buzon2 = BuzonFalso([correo("quien@hospital.ejemplo.mx", ("copia.xlsx", archivo), ident="m2")])
    (c2,) = (await revisar_buzon(db, buzon2))["correos"]
    assert c2["archivos"][0]["estado"] == "duplicado"
    assert len((await db.execute(select(Lote).where(Lote.archivo_sha256.is_not(None)))).scalars().all()) == 1


@pytest.mark.asyncio
async def test_remitente_no_autorizado_y_archivo_ajeno(db, remitentes):
    otro = io.BytesIO()
    pd.DataFrame([{"Producto": "Guantes", "Cantidad": 3}]).to_excel(otro, index=False)
    buzon = BuzonFalso([
        correo("desconocido@correo.test", ("vitros.xlsx", excel_vitros()), ident="a"),
        correo("lab.chmh@ejemplo.gob.mx", ("inventario.xlsx", otro.getvalue()), ident="b"),
    ])
    out = await revisar_buzon(db, buzon)
    assert [c["estado"] for c in out["correos"]] == ["ignorado", "procesado"]
    assert buzon.marcas[0] == ("a", "ignorar", None, None)
    assert out["correos"][1]["archivos"][0]["estado"] == "rechazado"
    assert "formato del Excel del Vitros" in buzon.marcas[1][3]
    assert (await db.execute(select(Lote))).scalars().all() == []


@pytest.mark.asyncio
async def test_tira_en_espera_se_liga_cuando_llega_el_vitros_por_correo(db, remitentes):
    lectura, _ = await registrar_lectura(db, mensaje(id_muestra="1799900123", hora="08:30:00"), "UC-1000 prueba")
    await db.commit()
    assert lectura.estado == "sin_asignar"
    await revisar_buzon(db, BuzonFalso([correo("lab.chmh@ejemplo.gob.mx", ("v.xlsx", excel_vitros()))]))
    await db.refresh(lectura)
    assert lectura.estado == "pendiente" and lectura.paciente_id is not None


def test_respuesta_escapa_html_y_resume_errores():
    r = respuesta_html([{"archivo": "<x>.xlsx", "estado": "cargado", "total": 3, "exitosos": 1, "con_error": 2,
                         "errores": [{"fila": 2, "error": "CURP <inválida>"}, {"fila": 3, "error": "Sin fecha"}]}])
    assert "&lt;x&gt;.xlsx" in r and "2 con error" in r and "Fila 2: CURP &lt;inválida&gt;" in r
