import io
import os
from datetime import datetime, date
from typing import List, Optional

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import get_current_user
from app.database import get_db
from app.models import Paciente, Prueba, Resultado, ReporteGenerado, User, CampanaPaciente
from app.utils.validators import nombre_completo_paciente
from app.utils.acr import es_cota
from app.services.pdf_generator import (
    generate_report_pdf,
    generate_batch_reports,
    nota_de_visita,
    calculate_egfr,
    get_kdigo_classification,
    resolve_sex,
)

router = APIRouter(prefix="/reportes", tags=["Reportes PDF"])


# Mapa: nombre de columna visible → atributo del modelo (None = calculado)
TAMIZAJE_FIELD_MAP: dict[str, str | None] = {
    "CURP":                     "identificacion",
    "Nombre":                   "nombre",
    "Apellido Paterno":         "apellido",
    "Apellido Materno":         "apellido_materno",
    "Sexo":                     "sexo",
    "Fecha Nacimiento":         "fecha_nacimiento",
    "Peso (kg)":                "peso",
    "Estatura (cm)":            "estatura",
    "IMC":                      None,
    "Derechohabiencia":         "derechohabiencia",
    "Padecimientos":            "padecimientos",
    "Tipo de Agua":             "tipo_agua",
    "Cocina con Agua de Llave": "cocina_agua_llave",
}

ALL_TAMIZAJE_COLS = list(TAMIZAJE_FIELD_MAP.keys())

# Pruebas de función renal: siempre van al final del Excel, en este orden fijo,
# seguidas de la TFG (CKD-EPI 2021) y el estadio KDIGO calculados.
KIDNEY_CODE_LABELS: dict[str, str] = {
    "ALBOR": "ALBOR",
    "CRE01": "CRETU",
    "ACR":   "ACR",
    "CRTS":  "CRTS",
}
KIDNEY_CALC_COLS = ["TFG", "KDIGO"]


def _build_excel_stream(df: pd.DataFrame, sheet_name: str = "Reporte") -> io.BytesIO:
    """Genera un BytesIO con el DataFrame como Excel, ajustando anchos de columna."""
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=sheet_name)
        ws = writer.sheets[sheet_name]
        for col_cells in ws.columns:
            max_len = max(
                (len(str(cell.value)) if cell.value is not None else 0)
                for cell in col_cells
            )
            ws.column_dimensions[col_cells[0].column_letter].width = min(max_len + 4, 50)
    output.seek(0)
    return output


def _build_filename(fecha_inicio: Optional[date], fecha_fin: Optional[date]) -> str:
    """Construye el nombre del archivo Excel incluyendo la fecha de generación."""
    from datetime import date as date_today
    hoy = date_today.today().isoformat()  # YYYY-MM-DD
    if fecha_inicio and fecha_fin:
        return f"Reporte_{fecha_inicio}_a_{fecha_fin}_generado_{hoy}.xlsx"
    elif fecha_inicio:
        return f"Reporte_desde_{fecha_inicio}_generado_{hoy}.xlsx"
    elif fecha_fin:
        return f"Reporte_hasta_{fecha_fin}_generado_{hoy}.xlsx"
    return f"Reporte_Completo_{hoy}.xlsx"


@router.get("/exportar-excel")
async def exportar_excel(
    fecha_inicio: Optional[date] = Query(None, description="Fecha de inicio (YYYY-MM-DD)"),
    fecha_fin: Optional[date] = Query(None, description="Fecha de fin (YYYY-MM-DD)"),
    campos: Optional[str] = Query(
        None,
        description="Columnas de tamizaje a incluir, separadas por coma. Si se omite, se incluyen todas.",
    ),
    prueba_ids: Optional[str] = Query(
        None,
        description="IDs de pruebas a incluir, separados por coma. Si se omite, se incluyen todas.",
    ),
    campana_id: Optional[int] = Query(
        None,
        description="Si se especifica, limita el reporte a los pacientes inscritos en esa campaña.",
    ),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)):
    """
    Genera y descarga un Excel con UNA FILA POR VISITA (paciente + fecha).
    Los parámetros de laboratorio son columnas directas: Creatinina (mg/dL), ACR (mg/g), ...
    Si un paciente tuvo 3 visitas, aparece en 3 filas separadas.
    Columnas tamizaje (izquierda) + Fecha Visita + columnas de pruebas (derecha).
    """
    from collections import defaultdict

    # ── Resolver selecciones del usuario ──────────────────────────────────
    if campos:
        selected_tamizaje = [c.strip() for c in campos.split(",") if c.strip() in TAMIZAJE_FIELD_MAP]
    else:
        selected_tamizaje = ALL_TAMIZAJE_COLS

    selected_prueba_ids: set[int] | None = None
    if prueba_ids:
        try:
            selected_prueba_ids = {int(pid.strip()) for pid in prueba_ids.split(",") if pid.strip()}
        except ValueError:
            raise HTTPException(status_code=400, detail="prueba_ids debe contener enteros separados por coma")

    # ── 1. Obtener resultados filtrados ───────────────────────────────────
    stmt = (
        select(Resultado)
        .options(
            selectinload(Resultado.paciente),
            selectinload(Resultado.prueba),
        )
        .order_by(Resultado.paciente_id, Resultado.fecha_toma, Resultado.prueba_id)
    )
    if fecha_inicio:
        stmt = stmt.where(Resultado.fecha_toma >= fecha_inicio)
    if fecha_fin:
        stmt = stmt.where(Resultado.fecha_toma <= fecha_fin)
    if selected_prueba_ids:
        stmt = stmt.where(Resultado.prueba_id.in_(selected_prueba_ids))
    if campana_id:
        campana_pacientes_subq = select(CampanaPaciente.paciente_id).where(
            CampanaPaciente.campana_id == campana_id
        )
        stmt = stmt.where(Resultado.paciente_id.in_(campana_pacientes_subq))

    res = await db.execute(stmt)
    resultados = res.scalars().all()

    if not resultados:
        df_empty = pd.DataFrame(
            columns=selected_tamizaje + ["Fecha Visita"] + list(KIDNEY_CODE_LABELS.values()) + KIDNEY_CALC_COLS
        )
        output = _build_excel_stream(df_empty)
        filename = _build_filename(fecha_inicio, fecha_fin)
        return StreamingResponse(
            output,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    # ── 2. Mapa de pacientes ───────────────────────────────────────────────
    paciente_ids = list({r.paciente_id for r in resultados})
    stmt_pac = select(Paciente).where(Paciente.id.in_(paciente_ids))
    res_pac = await db.execute(stmt_pac)
    pacientes_map: dict[int, Paciente] = {p.id: p for p in res_pac.scalars().all()}

    # ── 3. Columnas de pruebas en orden consistente (alfabético por nombre) ──
    # Las pruebas de función renal (ALBOR/CRE01/ACR/CRTS) no van aquí: se
    # colocan al final, en un orden fijo, junto con TFG y KDIGO.
    prueba_cols_ordered: list[str] = []
    seen: set[str] = set()
    for r in sorted(resultados, key=lambda x: x.prueba.nombre):
        codigo = (r.prueba.codigo or "").upper()
        if codigo in KIDNEY_CODE_LABELS:
            continue
        label = f"{r.prueba.nombre} ({r.prueba.unidad})" if r.prueba.unidad else r.prueba.nombre
        if label not in seen:
            seen.add(label)
            prueba_cols_ordered.append(label)

    # ── 4. Agrupar resultados por (paciente_id, fecha_toma) ──────────────
    visitas: dict[tuple, dict] = defaultdict(dict)
    visitas_renal: dict[tuple, dict] = defaultdict(dict)  # valores numéricos crudos para TFG/KDIGO
    for r in resultados:
        codigo = (r.prueba.codigo or "").upper()
        if codigo in KIDNEY_CODE_LABELS:
            label = KIDNEY_CODE_LABELS[codigo]
            if r.valor is not None:
                visitas_renal[(r.paciente_id, r.fecha_toma)][codigo] = float(r.valor)
                if codigo == "ACR" and es_cota(r.valor_texto):
                    visitas_renal[(r.paciente_id, r.fecha_toma)]["ACR_COTA"] = True
        else:
            label = f"{r.prueba.nombre} ({r.prueba.unidad})" if r.prueba.unidad else r.prueba.nombre
        val = float(r.valor) if r.valor is not None else (r.valor_texto or "")
        if codigo == "ACR" and es_cota(r.valor_texto):
            val = r.valor_texto  # cota inferior (">150"): no se exporta como si fuera un valor exacto
        visitas[(r.paciente_id, r.fecha_toma)][label] = val

    # ── 5. Construir filas: una por (paciente, fecha_visita) ─────────────
    rows = []
    for (pac_id, fecha_toma) in sorted(visitas.keys(), key=lambda k: (k[0], k[1])):
        paciente = pacientes_map.get(pac_id)
        if not paciente:
            continue

        try:
            peso_f = float(paciente.peso) if paciente.peso else None
            est_m = float(paciente.estatura) / 100 if paciente.estatura else None
            imc = round(peso_f / (est_m ** 2), 2) if peso_f and est_m else None
        except Exception:
            imc = None

        all_tamizaje: dict = {
            "CURP":                     paciente.identificacion,
            "Nombre":                   paciente.nombre,
            "Apellido Paterno":         paciente.apellido,
            "Apellido Materno":         paciente.apellido_materno or "",
            "Sexo":                     paciente.sexo or "",
            "Fecha Nacimiento":         str(paciente.fecha_nacimiento) if paciente.fecha_nacimiento else "",
            "Peso (kg)":                float(paciente.peso) if paciente.peso else "",
            "Estatura (cm)":            float(paciente.estatura) if paciente.estatura else "",
            "IMC":                      imc if imc is not None else "",
            "Derechohabiencia":         paciente.derechohabiencia or "",
            "Padecimientos":            paciente.padecimientos or "",
            "Tipo de Agua":             paciente.tipo_agua or "",
            "Cocina con Agua de Llave": paciente.cocina_agua_llave or "",
        }

        row: dict = {col: all_tamizaje[col] for col in selected_tamizaje}
        row["Fecha Visita"] = str(fecha_toma)

        visita_vals = visitas[(pac_id, fecha_toma)]
        for col in prueba_cols_ordered:
            row[col] = visita_vals.get(col, "")

        for label in KIDNEY_CODE_LABELS.values():
            row[label] = visita_vals.get(label, "")

        # TFG (CKD-EPI 2021) y estadio KDIGO calculados a partir de CRTS y ACR
        renal = visitas_renal.get((pac_id, fecha_toma), {})
        crts = renal.get("CRTS")
        albor = renal.get("ALBOR")
        cre01 = renal.get("CRE01")
        acr = renal.get("ACR")
        if acr is None and albor is not None and cre01 is not None and cre01 > 0:
            acr = (albor / cre01) * 100

        egfr = None
        if crts is not None and crts > 0:
            dob = paciente.fecha_nacimiento
            if dob:
                age = fecha_toma.year - dob.year - ((fecha_toma.month, fecha_toma.day) < (dob.month, dob.day))
            else:
                age = 45
            is_female = resolve_sex(paciente)
            height_cm = float(paciente.estatura) if paciente.estatura is not None else None
            try:
                egfr, _ = calculate_egfr(crts, age, is_female, height_cm)
            except (ValueError, ZeroDivisionError):
                egfr = None

        kdigo = get_kdigo_classification(egfr, acr, bool(renal.get("ACR_COTA")))
        row["TFG"] = round(egfr, 1) if egfr is not None else ""
        if kdigo["g_cat"] and kdigo["a_cat"]:
            row["KDIGO"] = f"{kdigo['g_cat']}{kdigo['a_label']} - {kdigo['riesgo']}"
        elif kdigo["a_cat"]:
            row["KDIGO"] = f"{kdigo['a_label']} - {kdigo['riesgo']}"
        else:
            row["KDIGO"] = ""

        rows.append(row)

    # ── 6. Generar Excel en memoria ───────────────────────────────────────
    df = pd.DataFrame(rows)
    columnas_finales = (
        selected_tamizaje + ["Fecha Visita"] + prueba_cols_ordered
        + list(KIDNEY_CODE_LABELS.values()) + KIDNEY_CALC_COLS
    )
    df = df.reindex(columns=columnas_finales)
    output = _build_excel_stream(df)
    filename = _build_filename(fecha_inicio, fecha_fin)
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ─────────────────────────────────────────────────────────────────────────────

class GenerarReporteRequest(BaseModel):
    paciente_id: int
    resultado_ids: List[int]
    lote_id: Optional[int] = None
    quimico_id: Optional[int] = None
    nota: Optional[str] = Field(None, max_length=600)  # None conserva la nota de la visita; "" la quita

class GenerarMasivoRequest(BaseModel):
    lote_id: int
    quimico_id: Optional[int] = None

class ReporteResponse(BaseModel):
    id: int
    folio: str
    paciente_nombre: str
    paciente_id: int
    fecha_generacion: datetime
    estado: str
    ruta_archivo: str

    class Config:
        from_attributes = True

@router.get("/nota")
async def get_nota_visita(
    paciente_id: int = Query(...),
    fecha_toma: date = Query(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Nota del laboratorio que ya tiene el reporte de esa visita (paciente + fecha de toma)."""
    return {"nota": await nota_de_visita(db, paciente_id, fecha_toma)}

@router.post("/generar", response_model=ReporteResponse)
async def generar_reporte(
    req: GenerarReporteRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Genera un reporte PDF para un paciente con un conjunto específico de resultados.
    """
    try:
        reporte = await generate_report_pdf(
            db=db,
            paciente_id=req.paciente_id,
            resultado_ids=req.resultado_ids,
            generado_por=current_user.id,
            lote_id=req.lote_id,
            quimico_id=req.quimico_id,
            nota=req.nota,
        )
        
        # Recargar para traer datos del paciente
        stmt = select(ReporteGenerado).where(ReporteGenerado.id == reporte.id).options(selectinload(ReporteGenerado.paciente))
        res = await db.execute(stmt)
        rep_full = res.scalar_one_or_none()
        
        pac_nombre = nombre_completo_paciente(rep_full.paciente) if rep_full.paciente else "Desconocido"
        
        return ReporteResponse(
            id=rep_full.id,
            folio=rep_full.folio,
            paciente_nombre=pac_nombre,
            paciente_id=rep_full.paciente_id,
            fecha_generacion=rep_full.fecha_generacion,
            estado=rep_full.estado,
            ruta_archivo=rep_full.ruta_archivo
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        import traceback
        error_details = traceback.format_exc()
        print(error_details)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error generando PDF: {str(e)}. TRACEBACK: {error_details}"
        )

@router.post("/generar-masivo", response_model=List[ReporteResponse])
async def generar_reporte_masivo(
    req: GenerarMasivoRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Genera reportes PDF para todo un lote de resultados agrupado por paciente.
    """
    try:
        reportes = await generate_batch_reports(
            db=db,
            lote_id=req.lote_id,
            generado_por=current_user.id,
            quimico_id=req.quimico_id
        )
        
        response_list = []
        for r in reportes:
            # Traer datos del paciente
            stmt = select(ReporteGenerado).where(ReporteGenerado.id == r.id).options(selectinload(ReporteGenerado.paciente))
            res = await db.execute(stmt)
            rep_full = res.scalar_one_or_none()
            
            pac_nombre = nombre_completo_paciente(rep_full.paciente) if rep_full.paciente else "Desconocido"
            
            response_list.append(
                ReporteResponse(
                    id=rep_full.id,
                    folio=rep_full.folio,
                    paciente_nombre=pac_nombre,
                    paciente_id=rep_full.paciente_id,
                    fecha_generacion=rep_full.fecha_generacion,
                    estado=rep_full.estado,
                    ruta_archivo=rep_full.ruta_archivo
                )
            )
        return response_list
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error en generación masiva: {str(e)}"
        )

@router.get("", response_model=List[ReporteResponse])
async def get_reportes(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Lista todos los reportes PDF generados con paginación.
    """
    offset = (page - 1) * limit
    stmt = (
        select(ReporteGenerado)
        .options(selectinload(ReporteGenerado.paciente))
        .order_by(desc(ReporteGenerado.fecha_generacion))
        .offset(offset)
        .limit(limit)
    )
    result = await db.execute(stmt)
    reportes = result.scalars().all()
    
    response_list = []
    for r in reportes:
        pac_nombre = nombre_completo_paciente(r.paciente) if r.paciente else "Desconocido"
        response_list.append(
            ReporteResponse(
                id=r.id,
                folio=r.folio,
                paciente_nombre=pac_nombre,
                paciente_id=r.paciente_id,
                fecha_generacion=r.fecha_generacion,
                estado=r.estado,
                ruta_archivo=r.ruta_archivo
            )
        )
    return response_list

@router.get("/{id}/descargar")
async def descargar_reporte(
    id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Descarga el archivo PDF de un reporte específico.
    """
    stmt = select(ReporteGenerado).where(ReporteGenerado.id == id)
    result = await db.execute(stmt)
    reporte = result.scalar_one_or_none()
    
    if not reporte:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Reporte con ID {id} no encontrado"
        )
        
    if not os.path.exists(reporte.ruta_archivo):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="El archivo PDF físico no se encuentra en el servidor"
        )
        
    return FileResponse(
        path=reporte.ruta_archivo,
        media_type="application/pdf",
        filename=f"{reporte.folio}.pdf"
    )

class ReporteBusquedaResponse(BaseModel):
    folio: str
    paciente_nombre: str
    pdf_url: str

@router.get("/buscar-por-telefono", response_model=ReporteBusquedaResponse)
async def buscar_por_telefono(
    telefono: str = Query(..., description="Número de teléfono del paciente"),
    db: AsyncSession = Depends(get_db)
):
    """
    Busca el reporte más reciente de un paciente dado su número de teléfono.
    Este endpoint es de uso interno/webhook para automatizaciones (ej. n8n).
    """
    from app.config import get_settings
    settings = get_settings()

    # Limpiar el teléfono para dejar solo los últimos 10 dígitos (local)
    clean_phone = "".join(c for c in telefono if c.isdigit())
    if len(clean_phone) > 10:
        clean_phone = clean_phone[-10:]

    # Buscar al paciente por teléfono (que contenga los últimos 10 dígitos)
    stmt_pac = select(Paciente).where(Paciente.telefono.like(f"%{clean_phone}%"))
    res_pac = await db.execute(stmt_pac)
    paciente = res_pac.scalar_one_or_none()

    if not paciente:
        raise HTTPException(status_code=404, detail="Paciente no encontrado con ese teléfono")

    # Buscar el reporte más reciente del paciente (y que esté autorizado)
    stmt_rep = (
        select(ReporteGenerado)
        .where(ReporteGenerado.paciente_id == paciente.id)
        # .where(ReporteGenerado.authorized_at.isnot(None)) # Opcional: solo reportes autorizados
        .order_by(desc(ReporteGenerado.fecha_generacion))
        .limit(1)
    )
    res_rep = await db.execute(stmt_rep)
    reporte = res_rep.scalar_one_or_none()

    if not reporte:
        raise HTTPException(status_code=404, detail="El paciente no tiene reportes generados")

    pac_nombre = nombre_completo_paciente(paciente)
    pdf_url = f"{settings.BASE_URL}/storage/pdfs/{reporte.folio}.pdf"

    return ReporteBusquedaResponse(
        folio=reporte.folio,
        paciente_nombre=pac_nombre,
        pdf_url=pdf_url
    )
