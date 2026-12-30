"""Nota del laboratorio en el reporte PDF (datos sintéticos)."""
from datetime import date

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.models import Lote, Paciente, Prueba, Resultado, User
from app.services.pdf_generator import generate_report_pdf, nota_de_visita
from tests.test_tamiz_integration import db  # noqa: F401  (fixture)

PdfReader = pytest.importorskip("pypdf").PdfReader

NOTA = "No se reporta la albúmina por tira: interferencia por un medicamento (prueba sintética)."


def _texto(ruta):
    return " ".join(" ".join((p.extract_text() or "") for p in PdfReader(ruta).pages).split())


@pytest.mark.asyncio
async def test_nota_se_imprime_y_se_conserva_al_regenerar(db, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "PDF_STORAGE_PATH", str(tmp_path))
    usuario = (await db.execute(select(User))).scalars().first()
    p = Paciente(identificacion="TEST040404HASDDD04", nombre="ANA", apellido="PRUEBA")
    prueba = Prueba(codigo="CRE01", nombre="Creatinina Urinaria", categoria="Química", unidad="mg/dL")
    lote = Lote(nombre="sintético", usuario_id=usuario.id, estado="completado")
    db.add_all([p, prueba, lote])
    await db.flush()
    r = Resultado(paciente_id=p.id, prueba_id=prueba.id, lote_id=lote.id, valor=100, fecha_toma=date(2026, 12, 18))
    db.add(r)
    await db.commit()

    rep = await generate_report_pdf(db, p.id, [r.id], usuario.id, lote_id=lote.id, nota=NOTA)
    assert rep.nota == NOTA
    texto = _texto(rep.ruta_archivo)
    assert "Nota del laboratorio" in texto and "interferencia por un medicamento" in texto
    assert "No reportado (ver nota)" in texto and "No solicitado" not in texto
    assert len(PdfReader(rep.ruta_archivo).pages) == 1

    # Regenerar sin pasar nota la conserva; "" la quita
    rep2 = await generate_report_pdf(db, p.id, [r.id], usuario.id, lote_id=lote.id)
    assert rep2.id == rep.id and rep2.nota == NOTA and "Nota del laboratorio" in _texto(rep2.ruta_archivo)
    rep3 = await generate_report_pdf(db, p.id, [r.id], usuario.id, lote_id=lote.id, nota="")
    assert rep3.nota is None and "Nota del laboratorio" not in _texto(rep3.ruta_archivo)


@pytest.mark.asyncio
async def test_nota_no_pasa_a_otra_visita_y_nota_general_no_toca_albumina(db, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "PDF_STORAGE_PATH", str(tmp_path))
    usuario = (await db.execute(select(User))).scalars().first()
    p = Paciente(identificacion="TEST050505HASEEE05", nombre="ANA", apellido="PRUEBA")
    prueba = Prueba(codigo="CRE01", nombre="Creatinina Urinaria", categoria="Química", unidad="mg/dL")
    lote = Lote(nombre="sintético", usuario_id=usuario.id, estado="completado")
    db.add_all([p, prueba, lote])
    await db.flush()
    d1, d2 = date(2026, 12, 18), date(2026, 12, 28)
    r1, r2 = (Resultado(paciente_id=p.id, prueba_id=prueba.id, lote_id=lote.id, valor=100, fecha_toma=d) for d in (d1, d2))
    db.add_all([r1, r2])
    await db.commit()

    await generate_report_pdf(db, p.id, [r1.id], usuario.id, nota=NOTA)
    assert await nota_de_visita(db, p.id, d1) == NOTA and await nota_de_visita(db, p.id, d2) is None
    rep = await generate_report_pdf(db, p.id, [r2.id], usuario.id)  # reutiliza el reporte, no la nota
    assert rep.nota is None and "Nota del laboratorio" not in _texto(rep.ruta_archivo)

    # Nota ajena a la albúmina, de largo máximo: se imprime, no cambia las celdas y cabe en una hoja
    rep = await generate_report_pdf(db, p.id, [r2.id], usuario.id, nota=("Muestra con <poco> volumen & turbia. " * 20)[:600])
    texto = _texto(rep.ruta_archivo)
    assert "<poco> volumen & turbia" in texto and "No solicitado" in texto and "No reportado" not in texto
    assert len(PdfReader(rep.ruta_archivo).pages) == 1


@pytest.mark.asyncio
async def test_endpoint_nota(client, auth_headers):
    url = "/api/reportes/nota?paciente_id=999999&fecha_toma=2026-12-18"
    assert (await client.get(url)).status_code in (401, 403)
    r = await client.get(url, headers=auth_headers)
    assert r.status_code == 200 and r.json() == {"nota": None}
