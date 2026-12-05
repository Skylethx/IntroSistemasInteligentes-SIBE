"""
Genera los lotes iniciales de etiquetado en data/interim/ para subir a Google Sheets.
Respeta grupo_dup para no etiquetar dos veces la misma convocatoria.
"""

import json
import re
from pathlib import Path
import pandas as pd

from build_corpus import procesar_json_correos, asignar_grupos_duplicados

CORPUS_CSV = Path("data/processed/corpus.csv")
SIN_FILTRO_JSON = Path("data/raw/sibe_muestra_sin_filtro.json")
INTERIM_DIR = Path("data/interim")
SEMILLA = 42


def main():
    INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(CORPUS_CSV)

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
    for c in cols_etiqueta_ab:
        df_cal[c] = ""
    df_cal.to_csv(INTERIM_DIR / "sheet_1_calibracion_30.csv", index=False, encoding="utf-8")

    df_tipo = etiquetas_tipo_220[["asignado_a"] + cols_vista].copy()
    df_tipo["tipo"] = ""
    df_tipo["nota"] = ""
    df_tipo.to_csv(INTERIM_DIR / "sheet_2_etiquetas_tipo_220.csv", index=False, encoding="utf-8")

    # Lote 3: 75 correos de la muestra sin filtro que NO estén ya en el corpus filtrado
    if SIN_FILTRO_JSON.exists():
        regs_sf = procesar_json_correos(SIN_FILTRO_JSON)
        df_sf = pd.DataFrame(regs_sf)
        df_sf = asignar_grupos_duplicados(df_sf)
        grupos_ya_vistos = set(df["grupo_dup"].dropna())
        df_sf_unicos = (
            df_sf[~df_sf["grupo_dup"].isin(grupos_ya_vistos)]
            .drop_duplicates(subset=["grupo_dup"])
            .sample(n=min(75, len(df_sf)), random_state=SEMILLA)
        )
        df_sf_out = df_sf_unicos[cols_vista].copy()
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
    if SIN_FILTRO_JSON.exists():
        print(f"  - sheet_3_sin_filtro_75.csv ({len(df_sf_out)} registros)")
    print(f"  - sheet_4_hojas_relevancia_45.csv ({len(df_hojas_sample)} registros)")


if __name__ == "__main__":
    main()