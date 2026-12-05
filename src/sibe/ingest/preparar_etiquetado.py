"""
Genera los lotes iniciales de etiquetado en data/interim/ para subir a Google Sheets.
Respeta grupo_dup para no etiquetar dos veces la misma convocatoria.

Uso (desde la raíz del repo):  python -m sibe.ingest.preparar_etiquetado

Requiere haber corrido antes `python -m sibe.ingest.build_corpus` con los MISMOS
archivos de data/raw/: los nombres de grupo del corpus y de la muestra sin filtro
se calculan juntos y deben coincidir (el script lo verifica).
"""

import pandas as pd

from sibe.ingest.build_corpus import agrupar_universo, cargar_sin_filtro
from pathlib import Path

CORPUS_CSV = Path("data/processed/corpus.csv")
INTERIM_DIR = Path("data/interim")
SEMILLA = 42

# Columna `muestra` (ver sibe.schema.MUESTRAS): de dónde sale cada fila.
# Sin ella no se puede calcular el recall del filtro de palabras clave.
MUESTRA_CALIBRACION = "calibracion"
MUESTRA_FILTRADA = "filtrada"
MUESTRA_SIN_FILTRO = "sin_filtro"


def main():
    INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    # dtype=str: los ids y grupos son texto; evita que pandas convierta vacíos en NaN numéricos.
    df = pd.read_csv(CORPUS_CSV, dtype=str, keep_default_na=False)

    # 0. Agrupar corpus + muestra sin filtro JUNTOS y comprobar que el corpus
    #    guardado usó los mismos nombres de grupo.
    df_sf_todo = cargar_sin_filtro()
    df_chequeo, df_sf = agrupar_universo(df.copy(), df_sf_todo)
    esperado = df_chequeo.set_index("id")["grupo_dup"]
    actual = df.set_index("id")["grupo_dup"]
    if not esperado.equals(actual.reindex(esperado.index)):
        raise SystemExit(
            "[ERROR] grupo_dup de data/processed/corpus.csv no coincide con el recalculado "
            "(cambiaron los archivos de data/raw/ después de construir el corpus). "
            "Ejecuta de nuevo: python -m sibe.ingest.build_corpus"
        )

    # 1. Separar correos y hojas, tomando 1 representante por grupo_dup
    df_correos = df[df["fuente"].str.startswith("correo_")].drop_duplicates(subset=["grupo_dup"]).copy()
    df_hojas = df[df["fuente"].str.startswith("hoja_")].drop_duplicates(subset=["grupo_dup"]).copy()

    # Ordenar aleatoriamente con semilla fija
    df_correos_shuf = df_correos.sample(frac=1, random_state=SEMILLA).reset_index(drop=True)

    # Lote 1: 30 correos compartidos para calibración (Etiqueta A + B)
    calibracion_30 = df_correos_shuf.iloc[:30].copy()

    # Lote 2: 220 correos adicionales para repartir Etiqueta A (tipo) entre los 3
    etiquetas_tipo_220 = df_correos_shuf.iloc[30:250].copy()
    etiquetas_tipo_220["asignado_a"] = [
        f"integrante_{(i % 3) + 1}" for i in range(len(etiquetas_tipo_220))
    ]

    # Columnas útiles para leer en el Sheet privado mientras etiquetan
    cols_vista = ["id", "grupo_dup", "fuente", "fecha_publicacion", "remitente_o_lista", "asunto", "texto_limpio", "urls"]

    # Agregar columnas vacías de etiquetado según guia_etiquetado.md
    cols_etiqueta_ab = [
        "tipo", "fecha_cierre", "nivel", "programas", "avance_min",
        "avance_max", "papa_min", "semestre", "tipo_oportunidad",
        "requisitos_en_cuerpo", "nota"
    ]

    df_cal = calibracion_30[cols_vista].copy()
    df_cal.insert(1, "muestra", MUESTRA_CALIBRACION)
    for c in cols_etiqueta_ab:
        df_cal[c] = ""
    df_cal.to_csv(INTERIM_DIR / "sheet_1_calibracion_30.csv", index=False, encoding="utf-8")

    df_tipo = etiquetas_tipo_220[["asignado_a"] + cols_vista].copy()
    df_tipo.insert(2, "muestra", MUESTRA_FILTRADA)
    df_tipo["tipo"] = ""
    df_tipo["nota"] = ""
    df_tipo.to_csv(INTERIM_DIR / "sheet_2_etiquetas_tipo_220.csv", index=False, encoding="utf-8")

    # Lote 3: 75 correos de la muestra sin filtro que NO estén ya en el corpus filtrado.
    # df_sf ya viene sin los ids del corpus y con grupo_dup calculado junto con él.
    df_sf_out = None
    if not df_sf.empty:
        grupos_ya_vistos = set(df["grupo_dup"])
        df_nuevos = df_sf[~df_sf["grupo_dup"].isin(grupos_ya_vistos)].drop_duplicates(subset=["grupo_dup"])
        df_sf_unicos = df_nuevos.sample(n=min(75, len(df_nuevos)), random_state=SEMILLA)
        df_sf_out = df_sf_unicos[cols_vista].copy()
        df_sf_out.insert(1, "muestra", MUESTRA_SIN_FILTRO)
        df_sf_out["tipo"] = ""
        df_sf_out["nota"] = ""
        df_sf_out.to_csv(INTERIM_DIR / "sheet_3_sin_filtro_75.csv", index=False, encoding="utf-8")

    # Lote 4: Muestra base de 45 filas de hojas de cálculo (para mezclar con 45 correos abiertos en Etiqueta D)
    df_hojas_sample = df_hojas.sample(n=min(45, len(df_hojas)), random_state=SEMILLA)[
        ["id", "grupo_dup", "fuente", "asunto", "texto_limpio", "fecha_cierre", "nivel", "programas", "papa_min", "apoyo_economico", "urls"]
    ].copy()
    df_hojas_sample["elegible"] = ""
    df_hojas_sample["interesa"] = ""
    df_hojas_sample["nota"] = ""
    df_hojas_sample.to_csv(INTERIM_DIR / "sheet_4_hojas_relevancia_45.csv", index=False, encoding="utf-8")

    print("[COMPLETADO] Archivos listos en data/interim/:")
    print(f"  - sheet_1_calibracion_30.csv ({len(df_cal)} registros)")
    print(f"  - sheet_2_etiquetas_tipo_220.csv ({len(df_tipo)} registros)")
    if df_sf_out is not None:
        print(f"  - sheet_3_sin_filtro_75.csv ({len(df_sf_out)} registros)")
    else:
        print("  - sheet_3_sin_filtro: no hay archivos *sin_filtro*.json (o no hay correos nuevos)")
    print(f"  - sheet_4_hojas_relevancia_45.csv ({len(df_hojas_sample)} registros)")
    if len(df_correos) < 250:
        print(f"[AVISO] Solo hay {len(df_correos)} grupos de correos filtrados; los lotes 1+2 pedían 250.")


if __name__ == "__main__":
    main()
