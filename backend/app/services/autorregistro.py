"""
Autorregistro público: catálogos del cuestionario, CURP, días hábiles y folio del comprobante.

Las opciones del cuestionario son las mismas del Google Forms "2025 Formulario Tamizaje CHMH" y se guardan con el
mismo texto, para que las estadísticas sigan agrupando igual.
"""
import secrets
from datetime import date, timedelta
from typing import Iterable, Optional, Set

from app.services.identidad import curp_valida

DERECHOHABIENCIA = ["IMSS", "INSABI", "ISSSTE"]   # + "Otro" con texto libre
TIPOS_AGUA = [
    "agua de la llave",
    "agua rellanada",
    "agua de marca reconocida (ciel, bonafont, epura, etc.).",
]
COCINA_AGUA = ["Sí", "No"]
NINGUN_PADECIMIENTO = "Ningun padecimiento"
PADECIMIENTOS = [
    "Hipertensión(presión alta)",
    "Diabetes",
    "Obesidad",
    "Algun familiar cuenta con enfermedad renal",
    "Enfermedad del corazon",
    "Quiste Renal",
    "Infecciones urinarias de repeticion",
    NINGUN_PADECIMIENTO,
]                                                   # + "Otro" con texto libre

# Entidad de nacimiento (posiciones 12-13 de la CURP)
ENTIDADES_CURP = {
    "AS": "Aguascalientes", "BC": "Baja California", "BS": "Baja California Sur", "CC": "Campeche",
    "CL": "Coahuila", "CM": "Colima", "CS": "Chiapas", "CH": "Chihuahua", "DF": "Ciudad de México",
    "DG": "Durango", "GT": "Guanajuato", "GR": "Guerrero", "HG": "Hidalgo", "JC": "Jalisco", "MC": "Estado de México",
    "MN": "Michoacán", "MS": "Morelos", "NT": "Nayarit", "NL": "Nuevo León", "OC": "Oaxaca", "PL": "Puebla",
    "QT": "Querétaro", "QR": "Quintana Roo", "SP": "San Luis Potosí", "SL": "Sinaloa", "SR": "Sonora",
    "TC": "Tabasco", "TS": "Tamaulipas", "TL": "Tlaxcala", "VZ": "Veracruz", "YN": "Yucatán", "ZS": "Zacatecas",
    "NE": "Nacido en el extranjero",
}
ESTADOS = sorted(v for k, v in ENTIDADES_CURP.items() if k != "NE")

_CURP_VALORES = "0123456789ABCDEFGHIJKLMNÑOPQRSTUVWXYZ"
_FOLIO_ALFABETO = "ACDEFGHJKMNPQRTUVWXY34679"     # sin caracteres que se confunden (0/O, 1/I, 5/S, 8/B…)


def datos_de_curp(valor) -> Optional[dict]:
    """
    CURP normalizada con su fecha de nacimiento, sexo y entidad de nacimiento, o None si no tiene formato válido,
    la fecha no existe o el dígito verificador no corresponde.
    """
    curp = curp_valida(valor)
    if not curp:
        return None
    suma = sum(_CURP_VALORES.index(c) * (18 - i) for i, c in enumerate(curp[:17]))
    if str((10 - suma % 10) % 10) != curp[17]:
        return None
    anio = int(curp[4:6]) + (1900 if curp[16].isdigit() else 2000)
    try:
        nacimiento = date(anio, int(curp[6:8]), int(curp[8:10]))
    except ValueError:
        return None
    if nacimiento > date.today():
        return None
    return {
        "curp": curp,
        "fecha_nacimiento": nacimiento,
        "sexo": "M" if curp[10] == "H" else "F",
        "entidad_nacimiento": ENTIDADES_CURP.get(curp[11:13]),
    }


def _lunes_n(anio: int, mes: int, n: int) -> date:
    d = date(anio, mes, 1)
    d += timedelta(days=(7 - d.weekday()) % 7)      # primer lunes
    return d + timedelta(weeks=n - 1)


def descanso_obligatorio(anio: int) -> Set[date]:
    """Días de descanso obligatorio (art. 74 LFT) que no caen en fin de semana fijo."""
    dias = {date(anio, 1, 1), _lunes_n(anio, 2, 1), _lunes_n(anio, 3, 3), date(anio, 5, 1),
            date(anio, 9, 16), _lunes_n(anio, 11, 3), date(anio, 12, 25)}
    if (anio - 2024) % 6 == 0:
        dias.add(date(anio, 10, 1))                  # transmisión del Ejecutivo Federal
    return dias


def dias_inhabiles(texto: str, desde: Optional[date] = None) -> Set[date]:
    """Descanso obligatorio de este año y el siguiente, más los días que configure el laboratorio."""
    base = (desde or date.today()).year
    salida = descanso_obligatorio(base) | descanso_obligatorio(base + 1)
    for parte in (texto or "").split(","):
        parte = parte.strip()
        if parte:
            try:
                salida.add(date.fromisoformat(parte))
            except ValueError:
                pass
    return salida


def es_habil(d: date, inhabiles: Iterable[date]) -> bool:
    return d.weekday() < 5 and d not in inhabiles


def sumar_dias_habiles(desde: date, n: int, inhabiles: Iterable[date]) -> date:
    """Fecha que cae N días hábiles después de `desde` (lunes a viernes, sin días inhábiles)."""
    inhabiles = set(inhabiles)
    d, contados = desde, 0
    while contados < n:
        d += timedelta(days=1)
        if es_habil(d, inhabiles):
            contados += 1
    return d


def nuevo_folio() -> str:
    """Folio del comprobante: R + 7 caracteres aleatorios (no adivinable, fácil de dictar)."""
    return "R" + "".join(secrets.choice(_FOLIO_ALFABETO) for _ in range(7))


def codigo_barras_svg(valor: str) -> str:
    """Code 128 del folio en SVG, para que recepción lo lea con el mismo escáner de las etiquetas."""
    from reportlab.graphics import renderSVG
    from reportlab.graphics.barcode import createBarcodeDrawing
    from reportlab.lib.units import mm

    dibujo = createBarcodeDrawing("Code128", value=valor, barHeight=14 * mm, barWidth=0.45 * mm, humanReadable=False)
    svg = renderSVG.drawToString(dibujo)
    return svg[svg.index("<svg"):]
