"""
Autorregistro público: catálogos del cuestionario, CURP, días hábiles y folio del comprobante.

Las opciones del cuestionario son las mismas del Google Forms "2025 Formulario Tamizaje CHMH" y se guardan con el
mismo texto, para que las estadísticas sigan agrupando igual.
"""
import re
import secrets
import unicodedata
from datetime import date, timedelta
from typing import Iterable, List, Optional, Set

from app.core import tiempo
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
    if nacimiento > tiempo.hoy():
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
    base = (desde or tiempo.hoy()).year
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


def restar_dias_habiles(desde: date, n: int, inhabiles: Iterable[date]) -> date:
    """Fecha que cae N días hábiles antes de `desde`."""
    inhabiles = set(inhabiles)
    d, contados = desde, 0
    while contados < n:
        d -= timedelta(days=1)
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


# ── Coherencia CURP ↔ nombre (reglas de RENAPO para las posiciones 1-4 y 14-16) ─────────────────────────────
# No consulta RENAPO: detecta una CURP ajena o mal escrita comparándola con el nombre capturado. Es un aviso para
# revisar con la identificación, no un rechazo (hay CURP antiguas o con errores de origen).

_PARTICULAS = {"DA", "DAS", "DE", "DEL", "DER", "DI", "DIE", "DD", "EL", "LA", "LOS", "LAS", "LE", "LES",
               "MAC", "MC", "VAN", "VON", "Y"}
_NOMBRES_COMUNES = {"MARIA", "MA", "MA.", "M", "M.", "JOSE", "J", "J."}
_VOCALES = "AEIOU"


def _limpio(texto: str) -> List[str]:
    t = unicodedata.normalize("NFD", (texto or "").upper().replace("Ñ", "\x00"))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn").replace("\x00", "Ñ")
    t = re.sub(r"[^A-ZÑ. ]", " ", t)
    palabras = [p for p in t.split() if p.strip(".")]
    sin_part = [p for p in palabras if p not in _PARTICULAS]
    return sin_part or palabras


def _nombre_curp(nombre: str) -> str:
    partes = _limpio(nombre)
    if len(partes) > 1 and partes[0] in _NOMBRES_COMUNES:
        partes = partes[1:]
    return partes[0].replace(".", "") if partes else ""


def _primera_vocal_interna(p: str) -> str:
    return next((c for c in p[1:] if c in _VOCALES), "X")


def _primera_consonante_interna(p: str) -> str:
    c = next((c for c in p[1:] if c.isalpha() and c not in _VOCALES), "X")
    return "X" if c == "Ñ" else c


def _inicial(p: str) -> str:
    return "X" if not p or p[0] == "Ñ" else p[0]


def discrepancias_curp(curp: str, nombre: str, ap_paterno: str, ap_materno: Optional[str]) -> List[str]:
    """Partes del nombre que no corresponden a la CURP: [] si coincide."""
    curp = (curp or "").upper()
    if len(curp) != 18:
        return []
    pat = "".join(_limpio(ap_paterno)[:1])
    mat = "".join(_limpio(ap_materno or "")[:1])
    nom = _nombre_curp(nombre)
    if not pat or not nom:
        return []
    fallas = []
    # Posición 2 puede ser X por "palabra inconveniente": se acepta X ahí
    if curp[0] != _inicial(pat) or curp[13] != _primera_consonante_interna(pat) \
            or curp[1] not in (_primera_vocal_interna(pat), "X"):
        fallas.append("apellido paterno")
    if curp[2] != (_inicial(mat) if mat else "X") or curp[14] != (_primera_consonante_interna(mat) if mat else "X"):
        fallas.append("apellido materno")
    if curp[3] != _inicial(nom) or curp[15] != _primera_consonante_interna(nom):
        fallas.append("nombre")
    return fallas
