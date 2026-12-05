"""Validador de esquemas y valores controlados para perfiles de SIBE."""

from pathlib import Path
from typing import Any, List, Tuple
import pandas as pd

# Listas cerradas y valores controlados según la Sección 6 de GUIA_DEL_PROYECTO.md
TIPOS_PERFIL_VALIDOS = {"real", "sintetico"}
SEDES_VALIDAS = {
    "Bogotá",
    "Medellín",
    "Manizales",
    "Palmira",
    "Amazonia",
    "Caribe",
    "Orinoquia",
    "Tumaco",
    "De La Paz",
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

AREAS_CONOCIMIENTO_VALIDAS = set(PROGRAMA_A_AREA.values()) | {
    "Ciencias Económicas",
    "Derecho y Ciencias Políticas",
    "Ciencias Agrarias",
}

COLUMNAS_BASE = [
    "perfil_id",
    "tipo",
    "sede",
    "nivel",
    "programa",
    "area_conocimiento",
    "semestre",
    "avance_pct",
    "papa",
    "estudiante_activo",
    "avalado_practicas",
    "semestres_para_graduarse",
    "horas_disponibles",
    "nivel_ingles",
    "mayor_de_edad",
]

COLUMNAS_INTERES = [
    "tipos_de_interes",
    "areas_tematicas",
    "modalidad_preferida",
    "necesita_remuneracion",
]


def _es_vacio(val: Any) -> bool:
    if val is None or pd.isna(val):
        return True
    s = str(val).strip()
    return s == "" or s.upper() == "NA"


def validar_perfiles_df(df: pd.DataFrame, exigir_interes_reales: bool = True) -> List[str]:
    """Valida un DataFrame de perfiles y retorna una lista de errores encontrados."""
    errores: List[str] = []

    # 1. Validar nombres de columnas sin espacios extra
    cols_limpias = [c.strip() for c in df.columns]
    if cols_limpias != list(df.columns):
        errores.append("Los encabezados contienen espacios iniciales o finales.")

    faltantes = [c for c in COLUMNAS_BASE if c not in cols_limpias]
    if faltantes:
        errores.append(f"Faltan columnas obligatorias: {faltantes}")
        return errores

    # 2. Validar unicidad de perfil_id
    if df["perfil_id"].duplicated().any():
        dups = df[df["perfil_id"].duplicated()]["perfil_id"].tolist()
        errores.append(f"Hay perfil_id duplicados: {dups}")

    for idx, row in df.iterrows():
        pid = str(row["perfil_id"]).strip()
        prefijo = f"Fila {idx + 2} ({pid})"

        tipo = str(row["tipo"]).strip()
        if tipo not in TIPOS_PERFIL_VALIDOS:
            errores.append(f"{prefijo}: 'tipo' inválido ({tipo!r}). Esperado: {sorted(TIPOS_PERFIL_VALIDOS)}")

        if tipo == "real" and not pid.startswith("R"):
            errores.append(f"{prefijo}: perfil real debe iniciar con 'R' (ej. R1).")
        if tipo == "sintetico" and not pid.startswith("S"):
            errores.append(f"{prefijo}: perfil sintético debe iniciar con 'S' (ej. S1).")

        # Sede (exige tilde y capitalización estándar: Bogotá, Medellín...)
        if not _es_vacio(row["sede"]):
            sede = str(row["sede"]).strip()
            if sede not in SEDES_VALIDAS:
                errores.append(f"{prefijo}: 'sede' inválida ({sede!r}). Use acentos oficiales: {sorted(SEDES_VALIDAS)}")

        # Nivel
        if not _es_vacio(row["nivel"]):
            nivel = str(row["nivel"]).strip()
            if nivel not in NIVELES_VALIDOS:
                errores.append(f"{prefijo}: 'nivel' inválido ({nivel!r}). Esperado: {sorted(NIVELES_VALIDOS)}")

        # Programa y consistencia con área de conocimiento
        if not _es_vacio(row["programa"]):
            prog = str(row["programa"]).strip()
            if prog not in PROGRAMA_A_AREA:
                errores.append(f"{prefijo}: 'programa' no está en catálogo ({prog!r}). Revise tildes/mayúsculas.")
            elif not _es_vacio(row["area_conocimiento"]):
                area = str(row["area_conocimiento"]).strip()
                area_esperada = PROGRAMA_A_AREA[prog]
                if area != area_esperada:
                    errores.append(
                        f"{prefijo}: 'area_conocimiento' ({area!r}) no coincide con la derivada de '{prog}' ({area_esperada!r})."
                    )

        # Campos numéricos
        if not _es_vacio(row["semestre"]):
            try:
                sem = int(float(row["semestre"]))
                if sem < 1 or sem > 20:
                    errores.append(f"{prefijo}: 'semestre' fuera de rango [1, 20]: {sem}")
            except ValueError:
                errores.append(f"{prefijo}: 'semestre' debe ser entero: {row['semestre']!r}")

        if not _es_vacio(row["avance_pct"]):
            try:
                av = float(row["avance_pct"])
                if av < 0.0 or av > 100.0:
                    errores.append(f"{prefijo}: 'avance_pct' fuera de rango [0, 100]: {av}")
            except ValueError:
                errores.append(f"{prefijo}: 'avance_pct' debe ser numérico: {row['avance_pct']!r}")

        if not _es_vacio(row["papa"]):
            try:
                papa = float(row["papa"])
                if papa < 0.0 or papa > 5.0:
                    errores.append(f"{prefijo}: 'papa' fuera de rango [0.0, 5.0]: {papa}")
            except ValueError:
                errores.append(f"{prefijo}: 'papa' debe ser numérico: {row['papa']!r}")

        if not _es_vacio(row["semestres_para_graduarse"]):
            try:
                spg = int(float(row["semestres_para_graduarse"]))
                if spg < 0 or spg > 15:
                    errores.append(f"{prefijo}: 'semestres_para_graduarse' fuera de rango [0, 15]: {spg}")
            except ValueError:
                errores.append(f"{prefijo}: 'semestres_para_graduarse' debe ser entero.")

        if not _es_vacio(row["horas_disponibles"]):
            try:
                hd = int(float(row["horas_disponibles"]))
                if hd < 0 or hd > 48:
                    errores.append(f"{prefijo}: 'horas_disponibles' fuera de rango [0, 48]: {hd}")
            except ValueError:
                errores.append(f"{prefijo}: 'horas_disponibles' debe ser entero.")

        # Booleanos controlados ('si' / 'no' sin tilde)
        for col_bool in ("estudiante_activo", "avalado_practicas", "mayor_de_edad"):
            if not _es_vacio(row[col_bool]):
                val_b = str(row[col_bool]).strip()
                if val_b not in BOOL_SI_NO:
                    errores.append(f"{prefijo}: '{col_bool}' inválido ({val_b!r}). Use 'si' o 'no' (minúsculas, sin tilde).")

        # Nivel de inglés
        if not _es_vacio(row["nivel_ingles"]):
            ing = str(row["nivel_ingles"]).strip()
            if ing not in NIVELES_INGLES_VALIDOS:
                errores.append(
                    f"{prefijo}: 'nivel_ingles' inválido ({ing!r}). Esperado: {sorted(NIVELES_INGLES_VALIDOS)}"
                )

        # Campos de interés (obligatorios si es perfil real y exigir_interes_reales=True)
        if tipo == "real" and exigir_interes_reales:
            faltantes_int = [c for c in COLUMNAS_INTERES if c not in cols_limpias]
            if faltantes_int:
                errores.append(f"{prefijo}: perfil real requiere columnas de interés: {faltantes_int}")
            else:
                for col_i in COLUMNAS_INTERES:
                    if _es_vacio(row[col_i]):
                        errores.append(f"{prefijo}: perfil real no puede tener '{col_i}' vacío.")

                if not _es_vacio(row["tipos_de_interes"]):
                    items = [x.strip() for x in str(row["tipos_de_interes"]).split("|") if x.strip()]
                    invalidos = [x for x in items if x not in TIPOS_INTERES_VALIDOS]
                    if invalidos:
                        errores.append(
                            f"{prefijo}: 'tipos_de_interes' contiene valores inválidos {invalidos}. Use separador '|' y valores: {sorted(TIPOS_INTERES_VALIDOS)}"
                        )

                if not _es_vacio(row["modalidad_preferida"]):
                    mod = str(row["modalidad_preferida"]).strip()
                    if mod not in MODALIDADES_VALIDAS:
                        errores.append(
                            f"{prefijo}: 'modalidad_preferida' inválida ({mod!r}). Esperado: {sorted(MODALIDADES_VALIDAS)}"
                        )

                if not _es_vacio(row["necesita_remuneracion"]):
                    rem = str(row["necesita_remuneracion"]).strip()
                    if rem not in BOOL_SI_NO:
                        errores.append(f"{prefijo}: 'necesita_remuneracion' debe ser 'si' o 'no'.")

    return errores


def cargar_y_validar_perfiles(ruta_csv: str | Path, exigir_interes_reales: bool = True) -> pd.DataFrame:
    """Lee un archivo CSV de perfiles, valida su esquema y lanza ValueError si hay errores."""
    df = pd.read_csv(ruta_csv, dtype=str, keep_default_na=False)
    errores = validar_perfiles_df(df, exigir_interes_reales=exigir_interes_reales)
    if errores:
        detalle = "\n - ".join(errores)
        raise ValueError(f"Errores de validación en {ruta_csv}:\n - {detalle}")
    return df
