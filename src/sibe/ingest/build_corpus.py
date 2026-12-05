"""
Script de ingesta y unificación del corpus para SIBE.

Lee:
  - Exportaciones de correos en JSON (desde data/raw/)
  - Hojas de cálculo de dependencias en CSV o XLSX (desde data/raw/)

Genera:
  - data/processed/corpus.csv (esquema común normalizado, limpieza de HTML,
    extracción de URLs y agrupación de duplicados).
"""

import csv
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
from bs4 import BeautifulSoup

from sibe.dedup import asignar_grupos_duplicados, reporte_grupos
from sibe.schema import (
    ESQUEMA_CORPUS as ESQUEMA_COLUMNAS,
    normalizar,
    parsear_fecha,
    a_numero,
    es_vacio,
    generar_hash,
)

RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")
OUTPUT_CSV = PROCESSED_DIR / "corpus.csv"


def limpiar_html_y_extraer_urls(
    cuerpo_html: Optional[str], texto_plano: Optional[str] = None
) -> tuple[str, List[str]]:
    """Limpia HTML conservando el texto ancla de los enlaces y extrae todas las URLs aparte."""
    urls_encontradas: List[str] = []

    if cuerpo_html and str(cuerpo_html).strip():
        soup = BeautifulSoup(str(cuerpo_html), "html.parser")
        for tag in soup(["script", "style", "head", "meta", "noscript"]):
            tag.decompose()

        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if href.startswith(("http://", "https://")) and href not in urls_encontradas:
                urls_encontradas.append(href)

        texto = soup.get_text(separator="\n")
    else:
        texto = str(texto_plano or "")

    patron_url = re.compile(r"https?://[^\s<>\"\')\]]+")
    for match in patron_url.findall(texto):
        url_limpia = match.rstrip(".,;:")
        if url_limpia not in urls_encontradas:
            urls_encontradas.append(url_limpia)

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
            "fecha_publicacion": _fecha_iso(item.get("fecha_publicacion"), "correo.fecha_publicacion"),
            "remitente_o_lista": str(item.get("remitente_o_lista") or "").strip(),
            "recibido_por": str(item.get("recibido_por") or "").strip(),
            "asunto": asunto,
            "texto_limpio": texto_limpio,
            "urls": json.dumps(urls, ensure_ascii=False),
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


def _normalizar_nombre_col(col: str) -> str:
    """Quita saltos de línea y espacios múltiples en nombres de columnas."""
    return re.sub(r"\s+", " ", str(col)).strip().lower()


def _leer_tabla_con_encabezado(ruta_archivo: Path) -> pd.DataFrame:
    """
    Lee CSV o XLSX buscando automáticamente la fila real de encabezados
    (útil para las hojas de la DRE que tienen 4 filas de banner/nota arriba).
    """
    if ruta_archivo.suffix.lower() == ".csv":
        # csv.reader en vez de pd.read_csv: las filas de banner suelen tener menos
        # columnas que las de datos y pandas falla con "Expected N fields".
        with open(ruta_archivo, encoding="utf-8-sig", newline="") as f:
            filas = list(csv.reader(f))
        ancho = max((len(r) for r in filas), default=0)
        df_raw = pd.DataFrame([r + [""] * (ancho - len(r)) for r in filas], dtype=str)
    else:
        hojas = pd.read_excel(ruta_archivo, sheet_name=None, header=None, dtype=str)
        dfs = [df_h.fillna("") for df_h in hojas.values()]
        df_raw = pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame()

    if df_raw.empty:
        return pd.DataFrame()

    # Buscar en las primeras 10 filas cuál contiene palabras clave de encabezado
    palabras_clave_header = {
        "numero de convocatoria",
        "título de la convocatoria",
        "universidad anfitriona/destino",
        "país",
        "fecha de cierre",
    }
    fila_header = 0
    for i in range(min(10, len(df_raw))):
        valores_fila = {_normalizar_nombre_col(v) for v in df_raw.iloc[i].values if str(v).strip()}
        if any(any(pk in v for pk in palabras_clave_header) for v in valores_fila):
            fila_header = i
            break

    nuevas_cols = [re.sub(r"\s+", " ", str(c)).strip() for c in df_raw.iloc[fila_header].values]
    df = df_raw.iloc[fila_header + 1 :].copy()
    df.columns = nuevas_cols
    return df.reset_index(drop=True)


def procesar_hoja_calculo(ruta_archivo: Path) -> List[Dict[str, Any]]:
    """Convierte las hojas de Facultad de Ingeniería (Pasantías) y DRE (Ofertas) al esquema común."""
    df = _leer_tabla_con_encabezado(ruta_archivo)
    if df.empty:
        return []

    cols_map = {_normalizar_nombre_col(c): c for c in df.columns}

    def get_col(subcadena: str) -> Optional[str]:
        for k, orig in cols_map.items():
            if subcadena in k:
                return orig
        return None

    es_pasantias_ing = get_col("numero de convocatoria") is not None or get_col("nombre de la entidad") is not None
    es_ofertas_dre = get_col("universidad anfitriona") is not None

    fuente_nombre = f"hoja_{generar_hash(ruta_archivo.stem)[:8]}"
    registros = []

    for idx, fila in df.iterrows():
        def val(subcadena: str) -> Optional[str]:
            col = get_col(subcadena)
            if col is not None:
                v = str(fila[col]).strip()
                if v and v.lower() != "nan":
                    return v
            return None

        # Saltar filas vacías o filas repetidas de encabezado
        valores_no_vacios = [str(v).strip() for v in fila.values if str(v).strip()]
        if len(valores_no_vacios) < 2:
            continue

        if es_pasantias_ing:
            num_conv = val("numero de convocatoria") or f"ING-{idx + 1}"
            titulo = val("título de la convocatoria") or val("cargo") or f"Pasantía {num_conv}"
            entidad = val("nombre de la entidad") or ""
            asunto = f"Convocatoria {num_conv}: {titulo}" + (f" - {entidad}" if entidad else "")

            partes = [asunto]
            for etiqueta, clave in [
                ("Entidad", "nombre de la entidad"),
                ("Sector", "sector de la entidad"),
                ("Cargo", "cargo"),
                ("Área", "área"),
                ("Programas requeridos", "programas académicos requeridos"),
                ("Modalidad", "modalidad"),
                ("Horario", "horario"),
                ("Apoyo económico", "apoyo económico"),
                ("Fecha de cierre", "fecha de cierre"),
                ("Inicio de actividades", "fecha de inicio"),
                ("Vacantes", "vacantes"),
                ("Ciudad", "ciudad"),
                ("Descripción", "descripción"),
                ("Perfil del aspirante", "perfil del aspirante"),
            ]:
                v = val(clave)
                if v:
                    partes.append(f"{etiqueta}: {v}")

            texto_bruto = "\n".join(partes)
            url_form = val("postule su hoja de vida") or ""
            texto_limpio, urls = limpiar_html_y_extraer_urls(None, f"{texto_bruto}\n{url_form}")

            # Extraer posible PAPA mínimo mencionado en "Perfil del aspirante"
            perfil_txt = val("perfil del aspirante") or ""
            match_papa = re.search(r"(?:papa|promedio)[^\d]{0,15}([34][.,]\d)", perfil_txt, re.IGNORECASE)
            papa_min = a_numero(match_papa.group(1)) if match_papa else None

            registros.append({
                "id": f"sheet_{generar_hash('ing_' + num_conv + '_' + titulo)}",
                "fuente": "hoja_ingenieria_pasantias",
                "id_fuente": num_conv,
                "grupo_dup": "",
                "fecha_publicacion": _fecha_iso(val("marca temporal"), "ingenieria.fecha_publicacion"),
                "remitente_o_lista": "Facultad de Ingeniería - Pasantías",
                "recibido_por": "hoja_dependencia",
                "asunto": asunto,
                "texto_limpio": texto_limpio,
                "urls": json.dumps(urls, ensure_ascii=False),
                "fecha_cierre":     _fecha_iso(val("fecha de cierre"), "ingenieria.fecha_cierre"),
                "nivel": "pregrado",
                "programas": val("programas académicos requeridos"),
                "avance_min": None,
                "avance_max": None,
                "papa_min": papa_min,
                "semestre": None,
                "tipo_oportunidad": "pasantia",
                "modalidad": val("modalidad"),
                "apoyo_economico": val("apoyo económico"),
                "vacantes": val("vacantes"),
            })

        elif es_ofertas_dre:
            num_fila = val("no.") or str(idx + 1)
            pais = val("país") or ""
            univ = val("universidad anfitriona") or ""
            if not univ and not pais:
                continue

            nacionalidad = _detectar_nacionalidad(ruta_archivo.stem)
            es_nacional = (nacionalidad == "nacional")
            tipo_mov = "Movilidad Nacional" if es_nacional else "Movilidad Internacional"
            asunto = f"{tipo_mov}: {univ} ({pais})" if pais else f"{tipo_mov}: {univ}"

            cierre_est = val("fecha de cierre con documentos completos")
            cierre_ori = val("fecha límite para que las ori")
            nivel = val("nivel de estudios")
            areas = val("área de conocimiento")
            oferta = val("oferta académica")
            cupos = val("cupos disponibles")
            modalidad = val("modalidad en la que se impartirán")
            info_gen = val("información general")
            obs = val("observaciones")

            partes = [asunto]
            for etiqueta, valor in [
                ("Fecha de apertura", val("fecha de apertura")),
                ("Fecha de cierre estudiantes", cierre_est),
                ("Fecha límite ORI", cierre_ori),
                ("Nivel de estudios", nivel),
                ("Área / Facultad", areas),
                ("Oferta académica", oferta),
                ("Cupos disponibles", cupos),
                ("Modalidad", modalidad),
                ("Información general", info_gen),
                ("Observaciones", obs),
            ]:
                if valor:
                    partes.append(f"{etiqueta}: {valor}")

            texto_bruto = "\n".join(partes)
            texto_limpio, urls = limpiar_html_y_extraer_urls(None, texto_bruto)

            # Extraer posible PAPA mínimo de información general u observaciones
            texto_req = f"{info_gen or ''} {obs or ''}"
            match_papa = re.search(r"(?:papa|promedio)[^\d]{0,15}([34][.,]\d)", texto_req, re.IGNORECASE)
            papa_min = a_numero(match_papa.group(1)) if match_papa else None

            registros.append({
                "id": f"sheet_{generar_hash(tipo_mov + '_' + num_fila + '_' + univ + '_' + str(cierre_est))}",
                "fuente": "hoja_dre_nacionales" if es_nacional else "hoja_dre_internacionales",
                "id_fuente": f"{tipo_mov} #{num_fila}",
                "grupo_dup": "",
                "fecha_publicacion": _fecha_iso(val("fecha de apertura"), "dre.fecha_publicacion"),
                "remitente_o_lista": f"DRE UN - {tipo_mov}",
                "recibido_por": "hoja_dependencia",
                "asunto": asunto,
                "texto_limpio": texto_limpio,
                "urls": json.dumps(urls, ensure_ascii=False),
                "fecha_cierre":     _fecha_iso(cierre_est or cierre_ori, "dre.fecha_cierre"),
                "nivel": nivel,
                "programas": areas,
                "avance_min": None,
                "avance_max": None,
                "papa_min": papa_min,
                "semestre": None,
                "tipo_oportunidad": "movilidad",
                "modalidad": modalidad,
                "apoyo_economico": None,
                "vacantes": cupos,
            })

    return registros


# Conteo de fechas vacías y no parseables, por campo, para el resumen final.
_STATS_FECHAS: Counter = Counter()
_EJEMPLOS_NO_PARSEABLES: Dict[str, List[str]] = {}


def _fecha_iso(valor, campo: str = "") -> str:
    """Fecha a ISO. '' si es vacía o no se pudo leer; ambos casos se cuentan aparte."""
    if es_vacio(valor):
        _STATS_FECHAS[(campo, "vacia")] += 1
        return ""
    f = parsear_fecha(valor)
    if f is None:
        _STATS_FECHAS[(campo, "no_parseable")] += 1
        ejemplos = _EJEMPLOS_NO_PARSEABLES.setdefault(campo, [])
        if len(ejemplos) < 5:
            ejemplos.append(str(valor)[:60])
        return ""
    _STATS_FECHAS[(campo, "ok")] += 1
    return f.isoformat()


def _resumen_fechas() -> None:
    """Imprime cuántas fechas quedaron vacías o no se pudieron leer, por campo."""
    campos = sorted({c for c, _ in _STATS_FECHAS})
    for campo in campos:
        ok = _STATS_FECHAS[(campo, "ok")]
        vac = _STATS_FECHAS[(campo, "vacia")]
        nop = _STATS_FECHAS[(campo, "no_parseable")]
        print(f"[FECHAS] {campo or '?'}: {ok} ok, {vac} vacías, {nop} no parseables")
        if nop:
            print(f"         ejemplos no parseables: {_EJEMPLOS_NO_PARSEABLES.get(campo, [])}")

def _detectar_nacionalidad(stem: str) -> str:
    s = re.sub(r"[_\-\s]+", " ", normalizar(stem))
    if re.search(r"\b\d+\.?\s*ofertas\s+internacionales\b", s):
        return "internacional"
    if re.search(r"\b\d+\.?\s*ofertas\s+nacionales\b", s):
        return "nacional"
    tiene_int = re.search(r"\binternacionales\b", s) is not None
    tiene_nac = re.search(r"\bnacionales\b", s) is not None
    if tiene_int and not tiene_nac:
        return "internacional"
    if tiene_nac and not tiene_int:
        return "nacional"
    raise ValueError(
        f"No se pudo determinar la nacionalidad de '{stem}'. "
        f"Renombra el archivo para incluir solo 'Nacionales' o solo "
        f"'Internacionales' como palabra completa."
    )

def archivos_sin_filtro(raw_dir: Optional[Path] = None) -> List[Path]:
    """Exportaciones SIN filtro de palabras clave (una por integrante/buzón)."""
    raw_dir = raw_dir or RAW_DIR
    return sorted(raw_dir.glob("*sin_filtro*.json"))


def cargar_sin_filtro(raw_dir: Optional[Path] = None) -> pd.DataFrame:
    """Todas las muestras sin filtro en un solo DataFrame con el esquema común."""
    registros: List[Dict[str, Any]] = []
    for ruta in archivos_sin_filtro(raw_dir):
        registros.extend(procesar_json_correos(ruta))
    return pd.DataFrame(registros, columns=ESQUEMA_COLUMNAS)


def agrupar_universo(df_corpus: pd.DataFrame, df_sf: pd.DataFrame):
    """Asigna `grupo_dup` al corpus y a la muestra sin filtro AGRUPÁNDOLOS JUNTOS.

    El nombre del grupo depende del conjunto de filas; si cada uno se agrupara
    por separado, la misma convocatoria recibiría dos nombres y no se podría
    saber qué correos sin filtro ya están en el corpus. Los mensajes del
    sin-filtro cuyo `id` ya está en el corpus se descartan (es el mismo correo).
    Devuelve (df_corpus, df_sf) con `grupo_dup` en ambos.
    """
    df_sf = df_sf[~df_sf["id"].isin(set(df_corpus["id"]))].drop_duplicates(subset=["id"])
    todo = pd.concat(
        [df_corpus.assign(_origen="corpus"), df_sf.assign(_origen="sin_filtro")],
        ignore_index=True,
    )
    todo = asignar_grupos_duplicados(todo)
    corpus = todo[todo["_origen"] == "corpus"].drop(columns="_origen").reset_index(drop=True)
    sf = todo[todo["_origen"] == "sin_filtro"].drop(columns="_origen").reset_index(drop=True)
    return corpus, sf


def main():
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    if not RAW_DIR.exists():
        print(f"[AVISO] No existe {RAW_DIR}. Créala y coloca allí los .json y .csv/.xlsx.")
        return

    todos_los_registros: List[Dict[str, Any]] = []

    archivos_json = sorted(RAW_DIR.glob("*.json"))
    for ruta in archivos_json:
        if "sin_filtro" in ruta.stem.lower():
            print(f"[INFO] Omitiendo muestra sin filtro en corpus principal: {ruta.name}")
            continue
        regs = procesar_json_correos(ruta)
        print(f"[OK] {ruta.name}: {len(regs)} correos procesados.")
        todos_los_registros.extend(regs)

    archivos_hojas = sorted(list(RAW_DIR.glob("*.csv")) + list(RAW_DIR.glob("*.xlsx")))
    for ruta in archivos_hojas:
        regs = procesar_hoja_calculo(ruta)
        print(f"[OK] {ruta.name}: {len(regs)} filas válidas procesadas.")
        todos_los_registros.extend(regs)

    if not todos_los_registros:
        print("[AVISO] No se encontraron registros para procesar en data/raw/.")
        return

    df_corpus = pd.DataFrame(todos_los_registros, columns=ESQUEMA_COLUMNAS)

    antes = len(df_corpus)
    df_corpus = df_corpus.drop_duplicates(subset=["id"], keep="first").reset_index(drop=True)
    # Se agrupa junto con la muestra sin filtro (ver agrupar_universo): así
    # preparar_etiquetado.py obtiene exactamente los mismos nombres de grupo.
    stats_corpus = Counter(_STATS_FECHAS)  # la muestra sin filtro no cuenta en el resumen de fechas
    df_sf = cargar_sin_filtro()
    _STATS_FECHAS.clear()
    _STATS_FECHAS.update(stats_corpus)
    df_corpus, df_sf = agrupar_universo(df_corpus, df_sf)

    df_corpus.to_csv(OUTPUT_CSV, index=False, encoding="utf-8")
    print(f"\n[COMPLETADO] Corpus guardado en {OUTPUT_CSV}")
    print(f"Total registros únicos: {len(df_corpus)} (eliminados {antes - len(df_corpus)} IDs repetidos)")
    print(f"Grupos de duplicados únicos (grupo_dup): {df_corpus['grupo_dup'].nunique()}")
    rep = reporte_grupos(df_corpus)
    print(f"Filas en grupos de más de una fila: {rep['filas_en_grupos_multiples']} | mayores: {rep['mayores']}")
    print(f"Muestra sin filtro usada solo para agrupar (no va al corpus): {len(df_sf)} correos nuevos")
    print("\nDistribución por fuente:")
    print(df_corpus["fuente"].value_counts().to_string())
    print()
    _resumen_fechas()


if __name__ == "__main__":
    main()