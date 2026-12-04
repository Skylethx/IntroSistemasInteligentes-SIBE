"""
Script de ingesta y unificación del corpus para SIBE.

Lee:
  - Exportaciones de correos en JSON (desde data/raw/)
  - Hojas de cálculo de dependencias en CSV o XLSX (desde data/raw/)

Genera:
  - data/processed/corpus.csv (esquema común normalizado, limpieza de HTML,
    extracción de URLs y agrupación básica de duplicados).
"""

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import pandas as pd
from bs4 import BeautifulSoup

# Rutas por defecto según la estructura del proyecto (GUIA_DEL_PROYECTO.md)
RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")
OUTPUT_CSV = PROCESSED_DIR / "corpus.csv"

# Columnas exactas definidas en la Sección 5 de GUIA_DEL_PROYECTO.md
ESQUEMA_COLUMNAS = [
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

# Mapeo flexible de posibles nombres de columnas en las hojas de cálculo (DRE, Ingeniería, etc.)
MAPEO_COLUMNAS_HOJAS = {
    "id_fuente": ["id", "codigo", "código", "convocatoria", "numero", "número", "ref"],
    "fecha_publicacion": ["fecha_publicacion", "fecha publicación", "fecha", "publicacion", "inicio"],
    "remitente_o_lista": ["dependencia", "entidad", "facultad", "origen", "remitente"],
    "asunto": ["titulo", "título", "nombre", "asunto", "oportunidad", "convocatoria_nombre", "programa_movilidad"],
    "texto_limpio": ["descripcion", "descripción", "detalle", "detalles", "requisitos", "observaciones", "resumen"],
    "urls": ["url", "urls", "enlace", "enlaces", "link", "links", "web"],
    "fecha_cierre": ["fecha_cierre", "fecha cierre", "cierre", "plazo", "fecha_limite", "fecha límite", "vencimiento"],
    "nivel": ["nivel", "nivel_formacion", "nivel formación", "dirigido_a", "estudiantes"],
    "programas": ["programas", "programa", "carrera", "carreras", "area", "área", "facultades"],
    "avance_min": ["avance_min", "avance mínimo", "avance", "porcentaje_avance"],
    "avance_max": ["avance_max", "avance máximo"],
    "papa_min": ["papa_min", "papa", "promedio", "promedio_minimo", "promedio mínimo"],
    "semestre": ["semestre", "semestres", "periodo"],
    "tipo_oportunidad": ["tipo_oportunidad", "tipo", "modalidad_convocatoria", "categoria", "categoría"],
    "modalidad": ["modalidad", "presencialidad", "lugar", "pais", "país"],
    "apoyo_economico": ["apoyo_economico", "apoyo económico", "apoyo", "beca", "estimulo", "estímulo", "financiacion", "financiación"],
    "vacantes": ["vacantes", "cupos", "plazas", "numero_cupos"],
}


def generar_hash(texto: str) -> str:
    """Genera un identificador determinista corto a partir de texto normalizado."""
    normalizado = re.sub(r"\s+", " ", str(texto).strip().lower())
    return hashlib.sha256(normalizado.encode("utf-8")).hexdigest()[:16]


def limpiar_html_y_extraer_urls(cuerpo_html: Optional[str], texto_plano: Optional[str] = None) -> tuple[str, List[str]]:
    """
    Limpia HTML conservando el texto ancla de los enlaces y extrae todas las URLs aparte.
    """
    urls_encontradas: List[str] = []

    if cuerpo_html and str(cuerpo_html).strip():
        soup = BeautifulSoup(str(cuerpo_html), "html.parser")

        # Eliminar etiquetas no visibles
        for tag in soup(["script", "style", "head", "meta", "noscript"]):
            tag.decompose()

        # Extraer hrefs conservando el texto visible del enlace
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if href.startswith(("http://", "https://")) and href not in urls_encontradas:
                urls_encontradas.append(href)

        texto = soup.get_text(separator="\n")
    else:
        texto = str(texto_plano or "")

    # Buscar también URLs sueltas en texto plano
    patron_url = re.compile(r"https?://[^\s<>\"\')\]]+")
    for match in patron_url.findall(texto):
        url_limpia = match.rstrip(".,;:")
        if url_limpia not in urls_encontradas:
            urls_encontradas.append(url_limpia)

    # Normalizar saltos de línea y espacios excesivos
    lineas = [re.sub(r"[ \t]+", " ", linea).strip() for linea in texto.splitlines()]
    texto_limpio = "\n".join([l for l in lineas if l])

    return texto_limpio, urls_encontradas


def procesar_json_correos(ruta_json: Path) -> List[Dict[str, Any]]:
    """Convierte un archivo JSON exportado por Google Apps Script al esquema común."""
    with open(ruta_json, "r", encoding="utf-8") as f:
        datos = json.load(f)

    fuente_nombre = f"correo_{ruta_json.stem}"
    registros = []

    for idx, item in enumerate(datos):
        msg_id = str(item.get("message_id") or "").strip("<> ")
        asunto = str(item.get("asunto") or "").strip()
        cuerpo_html = item.get("cuerpo_html")
        texto_plano = item.get("texto_plano")

        texto_limpio, urls = limpiar_html_y_extraer_urls(cuerpo_html, texto_plano)

        # ID estable: Message-ID si existe, o hash de asunto + texto
        if msg_id:
            reg_id = f"mail_{generar_hash(msg_id)}"
            id_fuente = msg_id
        else:
            reg_id = f"mail_{generar_hash(asunto + texto_limpio[:300])}"
            id_fuente = f"{ruta_json.name}:{idx}"

        registros.append({
            "id": reg_id,
            "fuente": fuente_nombre,
            "id_fuente": id_fuente,
            "grupo_dup": "",
            "fecha_publicacion": str(item.get("fecha_publicacion") or "").strip(),
            "remitente_o_lista": str(item.get("remitente_o_lista") or "").strip(),
            "recibido_por": str(item.get("recibido_por") or "").strip(),
            "asunto": asunto,
            "texto_limpio": texto_limpio,
            "urls": json.dumps(urls, ensure_ascii=False),
            # Campos vacíos en correos (se llenan luego por extracción o etiquetado)
            "fecha_cierre": None,
            "nivel": None,
            "programas": None,
            "avance_min": None,
            "avance_max": None,
            "papa_min": None,
            "semestre": None,
            "tipo_oportunidad": None,
            "modalidad": None,
            "apoyo_economico": None,
            "vacantes": None,
        })

    return registros


def _buscar_columna(df_cols: List[str], candidatos: List[str]) -> Optional[str]:
    """Busca coincidencia exacta o parcial insensible a mayúsculas entre columnas."""
    cols_lower = {c.lower().strip(): c for c in df_cols}
    for cand in candidatos:
        if cand in cols_lower:
            return cols_lower[cand]
    for cand in candidatos:
        for col_l, col_orig in cols_lower.items():
            if cand in col_l:
                return col_orig
    return None


def procesar_hoja_calculo(ruta_archivo: Path) -> List[Dict[str, Any]]:
    """Convierte un CSV o XLSX de dependencias (DRE, Ingeniería, etc.) al esquema común."""
    if ruta_archivo.suffix.lower() == ".csv":
        df = pd.read_csv(ruta_archivo, dtype=str).fillna("")
    else:
        # Si es .xlsx lee todas las pestañas y las concatena
        hojas = pd.read_excel(ruta_archivo, sheet_name=None, dtype=str)
        dfs = []
        for nombre_hoja, df_hoja in hojas.items():
            df_hoja = df_hoja.fillna("")
            df_hoja["_pestana"] = nombre_hoja
            dfs.append(df_hoja)
        df = pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame()

    if df.empty:
        return []

    columnas_df = list(df.columns)
    mapa_encontrado = {
        campo: _buscar_columna(columnas_df, cands)
        for campo, cands in MAPEO_COLUMNAS_HOJAS.items()
    }

    fuente_nombre = f"hoja_{ruta_archivo.stem}"
    registros = []

    for idx, fila in df.iterrows():
        # Saltar filas completamente vacías
        if all(str(v).strip() == "" for v in fila.values):
            continue

        def val(campo: str) -> Optional[str]:
            col = mapa_encontrado.get(campo)
            if col and str(fila[col]).strip():
                return str(fila[col]).strip()
            return None

        asunto = val("asunto") or f"Oferta {ruta_archivo.stem} #{idx + 1}"
        desc = val("texto_limpio") or ""

        # Construir texto_limpio enriquecido con los campos estructurados de la fila
        partes_texto = [asunto]
        if desc:
            partes_texto.append(desc)
        for campo_extra in ["nivel", "programas", "fecha_cierre", "apoyo_economico", "modalidad"]:
            v = val(campo_extra)
            if v:
                partes_texto.append(f"{campo_extra}: {v}")
        texto_completo = "\n".join(partes_texto)

        # Extraer URLs de la columna de enlaces y del texto
        raw_url = val("urls") or ""
        texto_limpio, urls = limpiar_html_y_extraer_urls(None, f"{texto_completo}\n{raw_url}")

        id_fuente = val("id_fuente") or f"{ruta_archivo.name}:fila_{idx + 2}"
        reg_id = f"sheet_{generar_hash(fuente_nombre + '_' + id_fuente + '_' + asunto)}"

        registros.append({
            "id": reg_id,
            "fuente": fuente_nombre,
            "id_fuente": id_fuente,
            "grupo_dup": "",
            "fecha_publicacion": val("fecha_publicacion"),
            "remitente_o_lista": val("remitente_o_lista") or ruta_archivo.stem,
            "recibido_por": "hoja_dependencia",
            "asunto": asunto,
            "texto_limpio": texto_limpio,
            "urls": json.dumps(urls, ensure_ascii=False),
            "fecha_cierre": val("fecha_cierre"),
            "nivel": val("nivel"),
            "programas": val("programas"),
            "avance_min": val("avance_min"),
            "avance_max": val("avance_max"),
            "papa_min": val("papa_min"),
            "semestre": val("semestre"),
            "tipo_oportunidad": val("tipo_oportunidad"),
            "modalidad": val("modalidad"),
            "apoyo_economico": val("apoyo_economico"),
            "vacantes": val("vacantes"),
        })

    return registros


def asignar_grupos_duplicados(df: pd.DataFrame) -> pd.DataFrame:
    """
    Agrupa duplicados exactos o casi exactos (mismo correo recibido por varios
    integrantes o misma convocatoria en correo y hoja) bajo un mismo grupo_dup.
    """
    if df.empty:
        return df

    # 1. Duplicados exactos por Message-ID (cuando dos integrantes reciben el mismo correo)
    # 2. Duplicados por asunto normalizado + primeros 200 caracteres del texto
    huellas = []
    for _, row in df.iterrows():
        id_f = str(row["id_fuente"] or "")
        if str(row["fuente"]).startswith("correo_") and "@" in id_f:
            huella = f"msgid:{id_f.lower()}"
        else:
            asunto_norm = re.sub(r"^(re:|rv:|fwd:)\s*", "", str(row["asunto"]).lower().strip())
            asunto_norm = re.sub(r"\W+", " ", asunto_norm).strip()
            cuerpo_norm = re.sub(r"\W+", " ", str(row["texto_limpio"]).lower())[:200].strip()
            huella = f"txt:{asunto_norm}|{cuerpo_norm}"
        huellas.append(generar_hash(huella)[:12])

    df["grupo_dup"] = [f"dup_{h}" for h in huellas]
    return df


def main():
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    if not RAW_DIR.exists():
        print(f"[AVISO] No existe {RAW_DIR}. Créala y coloca allí los .json y .csv/.xlsx.")
        return

    todos_los_registros: List[Dict[str, Any]] = []

    # 1. Procesar archivos JSON de correos (excluyendo muestra sin filtro si tiene 'sin_filtro' en el nombre)
    archivos_json = sorted(RAW_DIR.glob("*.json"))
    for ruta in archivos_json:
        if "sin_filtro" in ruta.stem.lower():
            print(f"[INFO] Omitiendo muestra sin filtro en corpus principal: {ruta.name}")
            continue
        regs = procesar_json_correos(ruta)
        print(f"[OK] {ruta.name}: {len(regs)} correos procesados.")
        todos_los_registros.extend(regs)

    # 2. Procesar hojas de cálculo (.csv y .xlsx)
    archivos_hojas = sorted(list(RAW_DIR.glob("*.csv")) + list(RAW_DIR.glob("*.xlsx")))
    for ruta in archivos_hojas:
        regs = procesar_hoja_calculo(ruta)
        print(f"[OK] {ruta.name}: {len(regs)} filas procesadas.")
        todos_los_registros.extend(regs)

    if not todos_los_registros:
        print("[AVISO] No se encontraron registros para procesar en data/raw/.")
        return

    df_corpus = pd.DataFrame(todos_los_registros, columns=ESQUEMA_COLUMNAS)

    # Eliminar duplicados idénticos dentro de la misma fuente (mismo id)
    antes = len(df_corpus)
    df_corpus = df_corpus.drop_duplicates(subset=["id"], keep="first").reset_index(drop=True)

    # Asignar grupo_dup para deduplicación entre integrantes y entre correo/hoja
    df_corpus = asignar_grupos_duplicados(df_corpus)

    df_corpus.to_csv(OUTPUT_CSV, index=False, encoding="utf-8")
    print(f"\n[COMPLETADO] Corpus guardado en {OUTPUT_CSV}")
    print(f"Total registros únicos: {len(df_corpus)} (eliminados {antes - len(df_corpus)} IDs repetidos)")
    print(f"Grupos de duplicados únicos (grupo_dup): {df_corpus['grupo_dup'].nunique()}")


if __name__ == "__main__":
    main()
