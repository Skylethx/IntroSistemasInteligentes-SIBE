"""Partición entrenamiento / prueba, determinista y por grupo de duplicados.

Reglas (ver GUIA_DEL_PROYECTO.md, sección 8):
  - La unidad es el grupo (`grupo_dup`), nunca la fila: una misma convocatoria
    no puede estar a la vez en entrenamiento y en prueba.
  - La prueba son los grupos más recientes (~20 % de las filas con fecha).
  - Los grupos sin fecha (p. ej. filas de hojas) se asignan por hash estable.
  - No necesita etiquetas: se puede congelar apenas el corpus esté consolidado.
  - `data/splits.csv` se escribe UNA vez y no se vuelve a sobrescribir salvo
    que se pida explícitamente (`--forzar`).

Uso:
    python -m sibe.split --corpus data/processed/corpus.csv --salida data/splits.csv
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
from typing import Optional

import pandas as pd

from sibe.schema import COLUMNAS_SPLITS, es_vacio, parsear_fechas_serie

SALT = "sibe-split-v1"


def _bucket(grupo: str) -> float:
    """Número estable en [0, 1) a partir del nombre del grupo."""
    h = hashlib.sha256(f"{SALT}:{grupo}".encode("utf-8")).hexdigest()
    return (int(h, 16) % 10_000) / 10_000


def construir_splits(corpus: pd.DataFrame, frac_prueba: float = 0.20) -> pd.DataFrame:
    """Devuelve un DataFrame con las columnas de `COLUMNAS_SPLITS`."""
    if not 0 < frac_prueba < 1:
        raise ValueError("frac_prueba debe estar entre 0 y 1")
    df = corpus[["id", "grupo_dup", "fecha_publicacion"]].copy()
    df["id"] = df["id"].astype(str)
    df["grupo"] = [
        str(g) if not es_vacio(g) else f"solo_{i}" for g, i in zip(df["grupo_dup"], df["id"])
    ]
    df["fecha"] = parsear_fechas_serie(df["fecha_publicacion"])

    por_grupo = (
        df.groupby("grupo")
        .agg(n=("id", "size"), fecha_grupo=("fecha", "min"))
        .reset_index()
    )

    prueba: set[str] = set()
    criterio: dict[str, str] = {}

    # 1) Grupos con fecha: los más recientes, hasta cubrir frac_prueba de sus filas.
    con_fecha = por_grupo[por_grupo["fecha_grupo"].notna()].sort_values(
        ["fecha_grupo", "grupo"], ascending=[False, True]
    )
    meta = frac_prueba * con_fecha["n"].sum()
    acumulado = 0
    for g, n in zip(con_fecha["grupo"], con_fecha["n"]):
        criterio[g] = "fecha"
        if acumulado < meta:
            prueba.add(g)
            acumulado += n

    # 2) Grupos sin fecha: hash estable.
    for g in por_grupo.loc[por_grupo["fecha_grupo"].isna(), "grupo"]:
        criterio[g] = "hash"
        if _bucket(g) < frac_prueba:
            prueba.add(g)

    fecha_txt = por_grupo.set_index("grupo")["fecha_grupo"].map(
        lambda d: d.strftime("%Y-%m-%d") if pd.notna(d) else ""
    )
    out = pd.DataFrame(
        {
            "id": df["id"],
            "grupo_dup": df["grupo"],
            "particion": ["prueba" if g in prueba else "entrenamiento" for g in df["grupo"]],
            "fecha_grupo": df["grupo"].map(fecha_txt),
            "criterio": df["grupo"].map(criterio),
        }
    )
    return out[COLUMNAS_SPLITS]


def escribir_splits(splits: pd.DataFrame, ruta: str | Path, forzar: bool = False) -> None:
    """Escribe el CSV, negándose a sobrescribir uno que ya tenga filas."""
    ruta = Path(ruta)
    if ruta.exists() and not forzar:
        try:
            previo = pd.read_csv(ruta, dtype=str)
        except (pd.errors.EmptyDataError, pd.errors.ParserError):
            previo = pd.DataFrame()
        if len(previo) > 0:
            raise FileExistsError(
                f"{ruta} ya tiene {len(previo)} filas: la partición está congelada. "
                "Si de verdad hay que rehacerla (y nadie ha entrenado ni mirado la prueba), "
                "use --forzar."
            )
    ruta.parent.mkdir(parents=True, exist_ok=True)
    splits.to_csv(ruta, index=False, encoding="utf-8")


def verificar_splits(corpus: pd.DataFrame, splits: pd.DataFrame) -> list[str]:
    """Lista de problemas encontrados; vacía si todo está bien."""
    problemas: list[str] = []
    ids_corpus = set(corpus["id"].astype(str))
    ids_splits = splits["id"].astype(str)
    if ids_splits.duplicated().any():
        problemas.append("Hay ids repetidos en splits.")
    faltan = ids_corpus - set(ids_splits)
    sobran = set(ids_splits) - ids_corpus
    if faltan:
        problemas.append(f"{len(faltan)} ids del corpus no están en splits.")
    if sobran:
        problemas.append(f"{len(sobran)} ids de splits no están en el corpus.")
    invalidas = set(splits["particion"]) - {"entrenamiento", "prueba"}
    if invalidas:
        problemas.append(f"Particiones inválidas: {sorted(invalidas)}")
    mixtos = splits.groupby("grupo_dup")["particion"].nunique()
    n_mixtos = int((mixtos > 1).sum())
    if n_mixtos:
        problemas.append(f"{n_mixtos} grupos aparecen en entrenamiento y en prueba (fuga).")
    return problemas


def resumen_splits(splits: pd.DataFrame) -> dict:
    """Conteos para revisar a ojo antes de congelar."""
    out: dict = {"filas": len(splits), "grupos": int(splits["grupo_dup"].nunique())}
    for p in ("entrenamiento", "prueba"):
        sub = splits[splits["particion"] == p]
        fechas = sub.loc[sub["fecha_grupo"].fillna("") != "", "fecha_grupo"]
        out[p] = {
            "filas": len(sub),
            "grupos": int(sub["grupo_dup"].nunique()),
            "desde": fechas.min() if len(fechas) else None,
            "hasta": fechas.max() if len(fechas) else None,
            "sin_fecha": int((sub["criterio"] == "hash").sum()),
        }
    return out


def positivos_en_prueba(
    splits: pd.DataFrame, etiquetas_tipo: pd.DataFrame, positivo: str = "convocatoria_abierta"
) -> dict:
    """Cuenta etiquetas positivas y totales en cada partición.

    Úsalo después de etiquetar y ANTES de entrenar: si la prueba tiene muy
    pocas convocatorias abiertas (menos de ~15), el recall medido no dice casi
    nada y conviene rehacer el corte (con --forzar) antes de ver resultados.
    """
    m = etiquetas_tipo.astype({"id": str}).merge(splits[["id", "particion"]], on="id", how="inner")
    res = {}
    for p, sub in m.groupby("particion"):
        res[p] = {"etiquetados": len(sub), "positivos": int((sub["tipo"] == positivo).sum())}
    return res


def main(argv: Optional[list[str]] = None) -> None:
    ap = argparse.ArgumentParser(description="Congela la partición entrenamiento/prueba.")
    ap.add_argument("--corpus", default="data/processed/corpus.csv")
    ap.add_argument("--salida", default="data/splits.csv")
    ap.add_argument("--frac-prueba", type=float, default=0.20)
    ap.add_argument("--forzar", action="store_true", help="sobrescribe un splits.csv existente")
    args = ap.parse_args(argv)

    corpus = pd.read_csv(args.corpus, dtype=str, keep_default_na=False)
    splits = construir_splits(corpus, args.frac_prueba)
    problemas = verificar_splits(corpus, splits)
    if problemas:
        raise SystemExit("Problemas en la partición:\n - " + "\n - ".join(problemas))
    escribir_splits(splits, args.salida, forzar=args.forzar)
    print(f"[OK] {args.salida} escrito.")
    for k, v in resumen_splits(splits).items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
