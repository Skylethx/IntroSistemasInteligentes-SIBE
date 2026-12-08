"""Carga y validación de las etiquetas de `data/labels/`.

Archivos que reconoce (se ignoran los `*_ejemplo.csv`):
    tipo_<etiquetador>.csv        id, muestra, tipo, nota
    campos_<etiquetador>.csv      id, fecha_cierre, nivel, programas, ...
    relevancia_<perfil>.csv       id, elegible, interesa, nota   (perfil = R1..R3, S1..S8)

Las líneas que empiezan con '#' se ignoran (los CSV de ejemplo traen una de comentario).
Las funciones devuelven (DataFrame, problemas): los problemas son texto listo para
leer, nunca excepciones, para poder revisar todos los archivos de una sola vez.
"""

from __future__ import annotations

import io
import re
from itertools import combinations
from pathlib import Path
from typing import Optional

import pandas as pd

from sibe.evaluate import acuerdo
from sibe.schema import (
    ELEGIBLE,
    INTERESA,
    MUESTRAS,
    REQUISITOS_EN_CUERPO,
    TIPOS,
    TIPOS_OPORTUNIDAD,
    a_numero,
    es_vacio,
    normalizar,
    parsear_fecha,
)

NIVELES_CAMPOS = {"pregrado", "posgrado", "docente", "docentes", "todos"}


def _leer_csv(ruta: Path) -> pd.DataFrame:
    lineas = ruta.read_text(encoding="utf-8-sig").splitlines()
    limpio = "\n".join(l for l in lineas if not l.lstrip().startswith("#"))
    df = pd.read_csv(io.StringIO(limpio), dtype=str, keep_default_na=False, skipinitialspace=True)
    df.columns = [c.strip() for c in df.columns]
    return df.apply(lambda col: col.str.strip())


def _archivos(directorio: str | Path, prefijo: str) -> list[Path]:
    return sorted(
        p for p in Path(directorio).glob(f"{prefijo}_*.csv") if not p.stem.endswith("_ejemplo")
    )


def _fila(df: pd.DataFrame, idx: int) -> int:
    return idx + 2  # encabezado + base 1


def _vocab(df: pd.DataFrame, col: str, validos, nombre: str, extra_vacios=("NA",)) -> list[str]:
    if col not in df.columns:
        return []
    out = []
    for idx, v in df[col].items():
        if v == "" or v in extra_vacios or v in validos:
            continue
        out.append(f"{nombre}, fila {_fila(df, idx)}: '{col}' inválido ({v!r}). Valores: {sorted(validos)}")
    return out


def _ids(df: pd.DataFrame, nombre: str) -> list[str]:
    out = []
    vacios = df.index[df["id"] == ""].tolist()
    if vacios:
        out.append(f"{nombre}: {len(vacios)} filas sin id (filas {[_fila(df, i) for i in vacios[:5]]}...)")
    repetidos = df.loc[df["id"] != "", "id"]
    repetidos = repetidos[repetidos.duplicated()].unique().tolist()
    if repetidos:
        out.append(f"{nombre}: ids repetidos dentro del archivo: {repetidos[:5]}")
    return out


def _cargar(directorio, prefijo, obligatorias, validar):
    dfs, problemas = [], []
    for ruta in _archivos(directorio, prefijo):
        sufijo = ruta.stem[len(prefijo) + 1 :]
        df = _leer_csv(ruta)
        faltan = [c for c in obligatorias if c not in df.columns]
        if faltan:
            problemas.append(f"{ruta.name}: faltan columnas {faltan}")
            continue
        problemas += _ids(df, ruta.name)
        problemas += validar(df, ruta.name, sufijo)
        df["archivo"] = ruta.name
        df["_sufijo"] = sufijo
        dfs.append(df)
    todo = pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame(columns=list(obligatorias) + ["archivo", "_sufijo"])
    return todo, problemas


# --------------------------------------------------------------------------


def cargar_tipo(directorio: str | Path) -> tuple[pd.DataFrame, list[str]]:
    def validar(df, nombre, _sufijo):
        p = _vocab(df, "tipo", TIPOS, nombre)
        if "muestra" in df.columns:
            p += _vocab(df, "muestra", MUESTRAS, nombre)
        return p

    df, problemas = _cargar(directorio, "tipo", ("id", "tipo"), validar)
    return df.rename(columns={"_sufijo": "etiquetador"}), problemas


def cargar_campos(directorio: str | Path) -> tuple[pd.DataFrame, list[str]]:
    def validar(df, nombre, _sufijo):
        p: list[str] = []
        for idx, row in df.iterrows():
            f = f"{nombre}, fila {_fila(df, idx)}"
            fc = row.get("fecha_cierre", "")
            if not es_vacio(fc) and (not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fc) or parsear_fecha(fc) is None):
                p.append(f"{f}: 'fecha_cierre' debe ser AAAA-MM-DD o NA ({fc!r})")
            nv = row.get("nivel", "")
            if not es_vacio(nv):
                malos = [t for t in (x.strip() for x in nv.split(";")) if normalizar(t) not in NIVELES_CAMPOS]
                if malos:
                    p.append(f"{f}: 'nivel' tiene valores inválidos {malos}; use {sorted(NIVELES_CAMPOS)} separados por ';'")
            for col, lo, hi in (("avance_min", 0, 100), ("avance_max", 0, 100), ("papa_min", 0, 5)):
                v = row.get(col, "")
                if es_vacio(v):
                    continue
                num = a_numero(v)
                if num is None or not lo <= num <= hi:
                    p.append(f"{f}: '{col}' debe ser un número entre {lo} y {hi} o NA ({v!r})")
            sm = row.get("semestre", "")
            if not es_vacio(sm) and a_numero(sm) is None and "ultim" not in normalizar(sm):
                p.append(f"{f}: 'semestre' debe ser un número, «últimos semestres» o NA ({sm!r})")
        p += _vocab(df, "tipo_oportunidad", TIPOS_OPORTUNIDAD, nombre)
        p += _vocab(df, "requisitos_en_cuerpo", REQUISITOS_EN_CUERPO, nombre)
        return p

    df, problemas = _cargar(directorio, "campos", ("id", "fecha_cierre"), validar)
    return df.rename(columns={"_sufijo": "etiquetador"}), problemas


def cargar_relevancia(directorio: str | Path) -> tuple[pd.DataFrame, list[str]]:
    """Un archivo por perfil: `relevancia_R1.csv`, `relevancia_S3.csv`..."""

    def validar(df, nombre, sufijo):
        p: list[str] = []
        perfil = sufijo.upper()
        if not re.fullmatch(r"[RS]\d+", perfil):
            p.append(f"{nombre}: el nombre debe terminar en el perfil (R1..R3, S1..S8), no en {sufijo!r}")
        if "perfil_id" in df.columns:
            otros = sorted(set(df["perfil_id"]) - {"", perfil})
            if otros:
                p.append(f"{nombre}: la columna perfil_id trae otros perfiles: {otros}")
        p += _vocab(df, "elegible", ELEGIBLE, nombre, extra_vacios=())
        p += _vocab(df, "interesa", INTERESA, nombre)
        if perfil.startswith("S") and "interesa" in df.columns and (df["interesa"] != "").any():
            p.append(f"{nombre}: los perfiles sintéticos no se etiquetan en 'interesa'; déjelo vacío")
        return p

    df, problemas = _cargar(directorio, "relevancia", ("id", "elegible"), validar)
    df["perfil_id"] = df["_sufijo"].str.upper()
    return df.drop(columns="_sufijo"), problemas


def pendientes(df: pd.DataFrame, col: str) -> int:
    """Filas con la etiqueta todavía vacía."""
    return int((df[col] == "").sum())


# --------------------------------------------------------------------------
# Calidad: acuerdo y conflictos
# --------------------------------------------------------------------------


def acuerdo_entre_etiquetadores(
    df: pd.DataFrame, col: str = "tipo", col_etiquetador: str = "etiquetador"
) -> tuple[dict, pd.DataFrame]:
    """Acuerdo y kappa por pareja de etiquetadores sobre los ids que ambos etiquetaron.

    Devuelve ({(a, b): {n, acuerdo, kappa}}, desacuerdos), con una fila por id en desacuerdo.
    Pensado para los 30 correos compartidos de calibración.
    """
    d = df[df[col] != ""].drop_duplicates(["id", col_etiquetador])
    ancho = d.pivot(index="id", columns=col_etiquetador, values=col)
    resultados: dict = {}
    desacuerdos = []
    for a, b in combinations(ancho.columns, 2):
        comunes = ancho[[a, b]].dropna()
        if comunes.empty:
            continue
        resultados[(a, b)] = acuerdo(comunes[a].tolist(), comunes[b].tolist())
        for id_, fila in comunes[comunes[a] != comunes[b]].iterrows():
            desacuerdos.append({"id": id_, "pareja": f"{a} vs {b}", a: fila[a], b: fila[b]})
    return resultados, pd.DataFrame(desacuerdos)


def conflictos_por_grupo(
    df: pd.DataFrame, corpus: pd.DataFrame, col: str = "tipo"
) -> pd.DataFrame:
    """Grupos de duplicados cuyas filas etiquetadas no coinciden.

    Sirve tras volver a agrupar duplicados: si una misma convocatoria se etiquetó
    dos veces (ids distintos, mismo grupo) con valores distintos, aparece aquí.
    `mismo_id` = True indica un desacuerdo sobre el mismo mensaje (calibración);
    False, una inconsistencia entre copias.
    """
    m = df[df[col] != ""].merge(corpus[["id", "grupo_dup"]], on="id", how="left")
    filas = []
    for grupo, sub in m.groupby("grupo_dup"):
        if sub[col].nunique() > 1:
            filas.append(
                {
                    "grupo_dup": grupo,
                    "ids": sorted(sub["id"].unique()),
                    "valores": sorted(sub[col].unique()),
                    "mismo_id": sub["id"].nunique() == 1,
                }
            )
    return pd.DataFrame(filas, columns=["grupo_dup", "ids", "valores", "mismo_id"])


def resumen_calibracion(directorio: str | Path, corpus: Optional[pd.DataFrame] = None, splits: Optional[pd.DataFrame] = None) -> str:
    """Texto con problemas de formato, acuerdo en `tipo` y `fecha_cierre` por pareja y desacuerdos."""
    out: list[str] = []
    tipo, p1 = cargar_tipo(directorio)
    campos, p2 = cargar_campos(directorio)
    rel, p3 = cargar_relevancia(directorio)
    problemas = p1 + p2 + p3
    out.append(f"Archivos: {tipo['archivo'].nunique() if len(tipo) else 0} de tipo, "
               f"{campos['archivo'].nunique() if len(campos) else 0} de campos, "
               f"{rel['archivo'].nunique() if len(rel) else 0} de relevancia")
    out.append(f"Problemas de formato: {len(problemas)}")
    out += [f"  - {p}" for p in problemas[:30]]
    for nombre, df, col in (("tipo", tipo, "tipo"), ("fecha_cierre", campos, "fecha_cierre")):
        if df.empty:
            continue
        res, desac = acuerdo_entre_etiquetadores(df, col)
        out.append(f"\nAcuerdo en {nombre} (ids que etiquetaron ambos):")
        for (a, b), r in res.items():
            kappa = "n/d" if r["kappa"] != r["kappa"] else f"{r['kappa']:.2f}"
            out.append(f"  {a} vs {b}: n={r['n']}, acuerdo={r['acuerdo']:.0%}, kappa={kappa}")
        if len(desac):
            out.append(f"  Desacuerdos en {nombre}:")
            out += [f"    {r['id']}  ({r['pareja']})" for r in desac.to_dict("records")[:40]]
    if len(tipo):
        from sibe.detector import consolidar_tipo

        unico, conflictos = consolidar_tipo(tipo)
        out.append(f"\nTipo etiquetado: {len(unico)} ids con una etiqueta ({len(conflictos)} en conflicto, sin contar)")
        out += [f"  {t}: {n}" for t, n in unico["tipo"].value_counts().items()]
        if splits is not None:
            from sibe.split import positivos_en_prueba

            pp = positivos_en_prueba(splits, unico)
            out.append("Convocatorias abiertas por partición (en prueba conviene >= 15):")
            out += [f"  {k}: {v['positivos']} abiertas de {v['etiquetados']} etiquetados" for k, v in pp.items()]
    if len(campos):
        ids_campos = set(campos["id"])
        out.append(f"\nCampos: {len(ids_campos)} convocatorias con campos ({len(campos)} filas)")
        out += [f"  {e}: {n} filas" for e, n in campos["etiquetador"].value_counts().items()]
        if len(tipo):
            from sibe.detector import consolidar_tipo

            unico_c, _ = consolidar_tipo(tipo)
            abiertas = set(unico_c.loc[unico_c["tipo"] == "convocatoria_abierta", "id"])
            fuera = sorted(ids_campos - abiertas)
            out.append(f"  Abiertas sin campos: {len(abiertas - ids_campos)} de {len(abiertas)}")
            if fuera:
                out.append(f"  AVISO: {len(fuera)} ids con campos que no son convocatoria_abierta (borre esas filas): {fuera[:10]}")
    if len(rel):
        out.append("\nRelevancia por perfil (pares etiquetados):")
        for perfil, g in rel.groupby("perfil_id"):
            el = g["elegible"].value_counts()
            linea = f"  {perfil}: {len(g)} pares; elegible " + ", ".join(f"{k}={v}" for k, v in el.items())
            if perfil.startswith("R"):
                it = g.loc[g["interesa"] != "", "interesa"].value_counts()
                linea += "; interesa " + (", ".join(f"{k}={v}" for k, v in it.items()) or "vacío")
                if len(it) < 2 or it.min() < 5:
                    linea += "  <- AVISO: el ranking necesita al menos 5 de cada clase"
            out.append(linea)
        sint = rel[rel["perfil_id"].str.startswith("S")]
        if sint["perfil_id"].nunique() >= 2:
            tabla = sint.pivot_table(index="id", columns="perfil_id", values="elegible", aggfunc="first")
            tabla = tabla.dropna()
            if len(tabla):
                iguales = int((tabla.nunique(axis=1) == 1).sum())
                out.append(f"  Sintéticos: {iguales} de {len(tabla)} convocatorias tienen la misma etiqueta de elegibilidad en todos los perfiles"
                           + ("  <- AVISO: la etiqueta casi no depende del perfil" if iguales / len(tabla) > 0.8 else ""))
        dup = rel.duplicated(["perfil_id", "id"]).sum()
        if dup:
            out.append(f"  AVISO: {dup} pares (perfil, id) repetidos")
    if corpus is not None and len(tipo):
        conf = conflictos_por_grupo(tipo, corpus)
        out.append(f"\nGrupos de duplicados con etiquetas de tipo distintas: {len(conf)}")
        out += [f"  {r['grupo_dup']}: {r['valores']} ids={r['ids']}" for r in conf.to_dict("records")[:20]]
    return "\n".join(out)


def main(argv: Optional[list[str]] = None) -> None:
    import argparse

    p = argparse.ArgumentParser(description="Revisa las etiquetas de data/labels/ y compara etiquetadores.")
    p.add_argument("--etiquetas", default="data/labels")
    p.add_argument("--corpus", default="data/processed/corpus.csv")
    p.add_argument("--splits", default="data/splits.csv")
    a = p.parse_args(argv)
    corpus = pd.read_csv(a.corpus, dtype=str, keep_default_na=False) if Path(a.corpus).exists() else None
    splits = pd.read_csv(a.splits, dtype=str, keep_default_na=False) if Path(a.splits).exists() else None
    print(resumen_calibracion(a.etiquetas, corpus, splits))


if __name__ == "__main__":
    main()
