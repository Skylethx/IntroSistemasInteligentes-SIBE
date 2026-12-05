"""Esquemas, vocabularios y utilidades comunes de SIBE.

Este módulo es el contrato entre los demás: si cambia una columna o un valor
controlado, se cambia aquí y en ningún otro lado.

Regla de oro para comparar texto: **siempre** con `normalizar()` en los dos
lados (sin tildes, minúsculas, espacios colapsados). Así «Bogotá», «Bogota» y
«BOGOTÁ» son lo mismo, y `Diseño Gráfico` coincide con `Diseno Grafico`.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date, datetime
from typing import Any, Optional

import pandas as pd

# --------------------------------------------------------------------------
# Esquemas de archivos
# --------------------------------------------------------------------------

ESQUEMA_CORPUS = [
    "id",
    "fuente",
    "id_fuente",
    "grupo_dup",
    "fecha_publicacion",
    "remitente_o_lista",
    "recibido_por",
    "asunto",
    "texto_limpio",
    "urls",
    "fecha_cierre",
    "nivel",
    "programas",
    "avance_min",
    "avance_max",
    "papa_min",
    "semestre",
    "tipo_oportunidad",
    "modalidad",
    "apoyo_economico",
    "vacantes",
]

COLUMNAS_TIPO = ["id", "muestra", "tipo", "nota"]
COLUMNAS_CAMPOS = [
    "id",
    "fecha_cierre",
    "nivel",
    "programas",
    "avance_min",
    "avance_max",
    "papa_min",
    "semestre",
    "tipo_oportunidad",
    "requisitos_en_cuerpo",
    "nota",
]
# OJO: `relevancia` necesita `perfil_id`; sin él no se sabe a qué perfil
# corresponde cada etiqueta (hay 3 reales y 8 sintéticos).
COLUMNAS_RELEVANCIA = ["perfil_id", "id", "elegible", "interesa", "etiquetador", "nota"]
COLUMNAS_SPLITS = ["id", "grupo_dup", "particion", "fecha_grupo", "criterio"]

# --------------------------------------------------------------------------
# Vocabularios controlados
# --------------------------------------------------------------------------

TIPOS = (
    "convocatoria_abierta",
    "convocatoria_cerrada",
    "resultado",
    "evento",
    "boletin",
    "otro",
)
MUESTRAS = ("calibracion", "filtrada", "sin_filtro")
TIPOS_OPORTUNIDAD = (
    "auxiliar",
    "pasantia",
    "movilidad",
    "beca_credito",
    "investigacion",
    "concurso",
    "otro",
)
REQUISITOS_EN_CUERPO = ("si", "solo_enlace")
ELEGIBLE = ("si", "no", "no_se_sabe")
INTERESA = ("si", "no")
PARTICIONES = ("entrenamiento", "prueba")

# Clave normalizada -> nombre canónico
SEDES = {
    "bogota": "Bogotá",
    "medellin": "Medellín",
    "manizales": "Manizales",
    "palmira": "Palmira",
    "amazonia": "Amazonia",
    "caribe": "Caribe",
    "orinoquia": "Orinoquia",
    "tumaco": "Tumaco",
    "de la paz": "De La Paz",
}

### CONTENIDOS PASADOS DESDE PROFILES.PY PARA CENTRALIZARLOS EN ESTE MÓDULO (schema.py) ###
# Catálogo controlado de programas y su área de conocimiento derivada
PROGRAMA_A_AREA = {
    "Ingeniería de Sistemas y Computación": "Ingeniería y Tecnología",
    "Ingeniería Industrial": "Ingeniería y Tecnología",
    "Ingeniería Mecánica": "Ingeniería y Tecnología",
    "Ingeniería Civil": "Ingeniería y Tecnología",
    "Ingeniería Electrónica": "Ingeniería y Tecnología",
    "Ingeniería Eléctrica": "Ingeniería y Tecnología",
    "Ingeniería Química": "Ingeniería y Tecnología",
    "Ingeniería Agrícola": "Ingeniería y Tecnología",
    "Ingeniería Mecatrónica": "Ingeniería y Tecnología",
    "Maestría en Ingeniería - Ingeniería de Sistemas y Computación": "Ingeniería y Tecnología",
    "Diseño Gráfico": "Artes y Diseño",
    "Enfermería": "Ciencias de la Salud",
    "Estadística": "Ciencias Exactas y Naturales",
    "Antropología": "Ciencias Humanas y Sociales",
}

NIVELES_VALIDOS = {"pregrado", "posgrado", "docente"}
BOOL_SI_NO = {"si", "no"}
NIVELES_INGLES_VALIDOS = {"ninguno", "basico", "intermedio", "avanzado"}
MODALIDADES_VALIDAS = {"presencial", "remoto", "indiferente"}
TIPOS_INTERES_VALIDOS = {
    "auxiliar",
    "pasantia",
    "movilidad",
    "beca_credito",
    "investigacion",
    "concurso",
}



AREAS_CONOCIMIENTO_VALIDAS = set(PROGRAMA_A_AREA.values()) | {
    "Ciencias Económicas",
    "Derecho y Ciencias Políticas",
    "Ciencias Agrarias",
}


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------


def es_vacio(valor: Any) -> bool:
    """True para None, NaN, cadena vacía y las marcas 'NA', 'nan', 'none', 'n/a'."""
    if valor is None:
        return True
    try:
        if pd.isna(valor):
            return True
    except (TypeError, ValueError):
        pass
    s = str(valor).strip()
    return s == "" or s.upper() in {"NA", "NAN", "NONE", "N/A"}


def normalizar(texto: Any) -> str:
    """Minúsculas, sin tildes (la ñ pasa a n) y con espacios colapsados."""
    if es_vacio(texto):
        return ""
    s = unicodedata.normalize("NFKD", str(texto))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().casefold()


def a_numero(valor: Any) -> Optional[float]:
    """Primer número de `valor` ('4,5' -> 4.5; '30 %' -> 30). None si no hay."""
    if es_vacio(valor):
        return None
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return float(valor)
    s = str(valor).strip().replace("%", "").replace(",", ".")
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    return float(m.group()) if m else None


def parsear_fecha(valor: Any) -> Optional[date]:
    """Fecha ISO (AAAA-MM-DD, con o sin hora) o día/mes/año (26/11/2026).

    Devuelve None si no se puede interpretar. Se asume día primero cuando
    no es ISO, que es el formato de las hojas de la UNAL.
    """
    if es_vacio(valor):
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    s = str(valor).strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        anio, mes, dia = (int(g) for g in m.groups())
    else:
        m = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})", s)
        if not m:
            return None
        dia, mes, anio = (int(g) for g in m.groups())
    try:
        return date(anio, mes, dia)
    except ValueError:
        return None


def parsear_fechas_serie(serie: pd.Series) -> pd.Series:
    """Serie de fechas (datetime64) a partir de una columna de texto mixta."""
    return pd.to_datetime(serie.map(parsear_fecha), errors="coerce")

def generar_hash(texto: str) -> str:
    """Genera un identificador determinista corto a partir de texto normalizado."""
    normalizado = re.sub(r"\s+", " ", str(texto).strip().lower())
    return hashlib.sha256(normalizado.encode("utf-8")).hexdigest()[:16]
