"""Nota del laboratorio en el reporte PDF (datos sintéticos)."""
from datetime import date

import pytest
PdfReader = pytest.importorskip("pypdf").PdfReader
from sqlalchemy import select

from app.config import get_settings
from app.models import Lote, Paciente, Prueba, Resultado, User
from app.services.pdf_generator import generate_report_pdf
from tests.test_tamiz_integration import db  # noqa: F401  (fixture)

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
