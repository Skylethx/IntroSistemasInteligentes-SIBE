"""Hojas de la segunda fase de etiquetado, a partir de lo que ya se etiquetó como `tipo`.

Se corre DESPUÉS de etiquetar `tipo` (calibración + 220 + sin filtro) y de exportarlo a
`data/labels/` con `exportar_etiquetas`. Genera en `data/interim/`:

  sheet_5_campos_abiertas.csv     Etiqueta B de las convocatorias abiertas que aún no tienen campos.
                                  Con `asignado_a` (reparto en ronda entre integrante_1..3).
  sheet_relevancia_R1..R3.csv     Etiqueta D de los perfiles reales: el MISMO conjunto de
                                  convocatorias para los tres (hojas + correos abiertos), así
                                  el ranking es comparable. Columnas `elegible` e `interesa`.
  sheet_relevancia_S1..S8.csv     Etiqueta D de los perfiles sintéticos: un subconjunto común de 20
                                  del conjunto anterior, solo `elegible`. Con `asignado_a`.

Las hojas de relevancia NO traen los campos que el código ya mapeó (nivel, programas, PAPA…):
quien etiqueta debe leer el texto, no la columna, o las reglas se evaluarían a sí mismas.

Selección (determinista, `--semilla`): las hojas son las primeras de `sheet_4_hojas_relevancia_45.csv`;
los correos son abiertos, un representante por grupo, con ~25 % de la partición de prueba si hay
`splits.csv` (así los pares de prueba no quedan vacíos).

Uso:  python -m sibe.ingest.preparar_fase2 [--n-hojas 45 --n-correos 45 --n-sinteticas 20]
"""

from __future__ import annotations

import argparse
import warnings
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from sibe.detector import consolidar_tipo
from sibe.labels import cargar_campos, cargar_tipo
from sibe.schema import COLUMNAS_CAMPOS

ABIERTA = "convocatoria_abierta"
REALES = ("R1", "R2", "R3")
SINTETICOS = tuple(f"S{i}" for i in range(1, 9))
COLS_VISTA = ["id", "grupo_dup", "fuente", "fecha_publicacion", "remitente_o_lista", "asunto", "texto_limpio", "urls"]
COLS_REL_VISTA = ["id", "grupo_dup", "fuente", "asunto", "texto_limpio", "urls"]  # sin campos mapeados
CAMPOS_B = [c for c in COLUMNAS_CAMPOS if c not in ("id", "nota")]
FRAC_PRUEBA_EN_POOL = 0.25


def _asignar(n: int, desplazamiento: int = 0) -> list[str]:
    return [f"integrante_{(i + desplazamiento) % 3 + 1}" for i in range(n)]


def _elegir(df: pd.DataFrame, n: int, rng: np.random.Generator, particion: Optional[pd.Series], frac_prueba: float) -> pd.DataFrame:
    """n filas al azar; si se conoce la partición, ~frac_prueba de ellas de prueba (las que haya)."""
    if len(df) <= n:
        return df
    if particion is None:
        return df.iloc[rng.permutation(len(df))[:n]]
    p = particion.reindex(df["id"]).fillna("entrenamiento").to_numpy()
    prueba, entren = np.flatnonzero(p == "prueba"), np.flatnonzero(p != "prueba")
    n_prueba = min(len(prueba), int(round(n * frac_prueba)))
    n_entren = min(len(entren), n - n_prueba)
    n_prueba = min(len(prueba), n - n_entren)  # si faltan de entrenamiento, completar con prueba
    idx = np.concatenate([rng.permutation(prueba)[:n_prueba], rng.permutation(entren)[:n_entren]])
    return df.iloc[np.sort(idx)]


def construir_lotes(
    corpus: pd.DataFrame,
    tipo: pd.DataFrame,
    campos: pd.DataFrame,
    splits: Optional[pd.DataFrame],
    hojas_ids: Optional[list[str]] = None,
    n_hojas: int = 45,
    n_correos: int = 45,
    n_sinteticas: int = 20,
    semilla: int = 42,
) -> tuple[dict[str, pd.DataFrame], list[str]]:
    """Devuelve ({nombre_de_archivo: DataFrame}, avisos). No escribe nada."""
    rng = np.random.default_rng(semilla)
    avisos: list[str] = []
    corpus = corpus.astype({"id": str})
    part = splits.astype({"id": str}).set_index("id")["particion"] if splits is not None else None

    consolidado, conflictos = consolidar_tipo(tipo)
    if conflictos:
        avisos.append(f"{len(conflictos)} ids con etiquetas de tipo en conflicto, excluidos: {conflictos[:5]}")
    abiertas_ids = set(consolidado.loc[consolidado["tipo"] == ABIERTA, "id"])
    abiertas = corpus[corpus["id"].isin(abiertas_ids)].drop_duplicates("grupo_dup").sort_values("id")
    correos = abiertas[abiertas["fuente"].astype(str).str.startswith("correo_")]

    lotes: dict[str, pd.DataFrame] = {}

    # --- Etiqueta B de las abiertas que aún no tienen campos ---------------------------------
    ya = set(campos["id"].astype(str)) if len(campos) else set()
    falta = abiertas[~abiertas["id"].isin(ya) & abiertas["fuente"].astype(str).str.startswith("correo_")]
    falta = falta.iloc[rng.permutation(len(falta))]
    b = falta[COLS_VISTA].copy()
    b.insert(0, "asignado_a", _asignar(len(b)))
    for c in CAMPOS_B:
        b[c] = ""
    b["nota"] = ""
    lotes["sheet_5_campos_abiertas.csv"] = b

    # --- Conjunto común de relevancia ---------------------------------------------------------
    hojas = corpus[corpus["fuente"].astype(str).str.startswith("hoja_")].drop_duplicates("grupo_dup")
    if hojas_ids:
        orden = {i: k for k, i in enumerate(hojas_ids)}
        hojas = hojas[hojas["id"].isin(orden)].assign(_o=lambda d: d["id"].map(orden)).sort_values("_o").head(n_hojas)
    else:
        hojas = _elegir(hojas.sort_values("id"), n_hojas, rng, part, FRAC_PRUEBA_EN_POOL)
        avisos.append("No encontré sheet_4_hojas_relevancia_45.csv: elegí las hojas de nuevo.")
    pool_correos = _elegir(correos, n_correos, rng, part, FRAC_PRUEBA_EN_POOL)
    if len(pool_correos) < n_correos:
        avisos.append(f"Solo hay {len(pool_correos)} correos abiertos (pedidos: {n_correos}). Etiqueten más tipo o bajen --n-correos.")
    if len(hojas) < n_hojas:
        avisos.append(f"Solo hay {len(hojas)} hojas (pedidas: {n_hojas}).")
    pool = pd.concat([hojas, pool_correos], ignore_index=True)
    pool = pool.iloc[rng.permutation(len(pool))].reset_index(drop=True)  # mezcladas: no se etiqueta primero todo lo de una fuente

    for pid in REALES:
        h = pool[COLS_REL_VISTA].copy()
        h.insert(0, "perfil_id", pid)
        h["elegible"], h["interesa"], h["nota"] = "", "", ""
        lotes[f"sheet_relevancia_{pid}.csv"] = h

    # --- Subconjunto común para los sintéticos: mitad hojas, mitad correos, con prueba ----------
    n_h = min(len(hojas), n_sinteticas // 2)
    n_c = min(len(pool_correos), n_sinteticas - n_h)
    sub = pd.concat(
        [_elegir(hojas, n_h, rng, part, 0.3), _elegir(pool_correos, n_c, rng, part, 0.3)], ignore_index=True
    )
    if len(sub) < n_sinteticas:
        avisos.append(f"El subconjunto sintético quedó con {len(sub)} (pedidas {n_sinteticas}).")
    sub = sub.iloc[rng.permutation(len(sub))].reset_index(drop=True)
    for k, pid in enumerate(SINTETICOS):
        h = sub[COLS_REL_VISTA].copy()
        h.insert(0, "asignado_a", f"integrante_{min(k // 3, 2) + 1}")  # S1-S3 → 1, S4-S6 → 2, S7-S8 → 3
        h.insert(0, "perfil_id", pid)
        h["elegible"], h["nota"] = "", ""
        lotes[f"sheet_relevancia_{pid}.csv"] = h

    if part is not None:
        n_prueba = int(part.reindex(sub["id"]).eq("prueba").sum())
        if n_prueba < 4:
            avisos.append(f"Solo {n_prueba} convocatorias de prueba en el subconjunto sintético (conviene ≥ 4).")
    return lotes, avisos


def main(argv: Optional[list[str]] = None) -> None:
    p = argparse.ArgumentParser(description="Genera las hojas de campos y de relevancia (fase 2).")
    p.add_argument("--corpus", default="data/processed/corpus.csv")
    p.add_argument("--etiquetas", default="data/labels")
    p.add_argument("--splits", default="data/splits.csv")
    p.add_argument("--interim", default="data/interim")
    p.add_argument("--n-hojas", type=int, default=45)
    p.add_argument("--n-correos", type=int, default=45)
    p.add_argument("--n-sinteticas", type=int, default=20)
    p.add_argument("--semilla", type=int, default=42)
    a = p.parse_args(argv)

    corpus = pd.read_csv(a.corpus, dtype=str, keep_default_na=False)
    tipo, p1 = cargar_tipo(a.etiquetas)
    campos, p2 = cargar_campos(a.etiquetas)
    if p1 + p2:
        raise SystemExit("Arreglen primero los problemas de etiquetas:\n  " + "\n  ".join((p1 + p2)[:20]))
    if tipo.empty:
        raise SystemExit("No hay etiquetas de tipo en data/labels/. Exporten primero con exportar_etiquetas.")
    splits = pd.read_csv(a.splits, dtype=str, keep_default_na=False) if Path(a.splits).exists() else None
    if splits is None:
        warnings.warn("No existe splits.csv: la selección no cuidará que haya convocatorias de prueba.")
    sheet4 = Path(a.interim) / "sheet_4_hojas_relevancia_45.csv"
    hojas_ids = list(pd.read_csv(sheet4, dtype=str, keep_default_na=False)["id"]) if sheet4.exists() else None

    lotes, avisos = construir_lotes(corpus, tipo, campos, splits, hojas_ids, a.n_hojas, a.n_correos, a.n_sinteticas, a.semilla)
    Path(a.interim).mkdir(parents=True, exist_ok=True)
    for nombre, df in lotes.items():
        df.to_csv(Path(a.interim) / nombre, index=False, encoding="utf-8")
        print(f"  {nombre}: {len(df)} filas")
    for av in avisos:
        print(f"[AVISO] {av}")


if __name__ == "__main__":
    main()
