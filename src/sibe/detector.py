"""Detector de «convocatoria abierta»: regresión logística sobre TF-IDF + dos líneas base.

Pregunta que responde: ¿este correo anuncia una oportunidad a la que todavía
se puede postular? (`tipo == convocatoria_abierta` frente a todo lo demás).

Modelos comparables (misma interfaz: fit(df, y) / puntaje(df) / predict(df)):
  - LineaBaseMayoritaria:   predice siempre la clase más frecuente del entrenamiento.
                            Existe para mostrar por qué la exactitud no sirve:
                            con pocos positivos acierta casi siempre y no detecta nada.
  - LineaBaseReglaPalabras: regla fija con palabras clave, escrita ANTES de ver las
                            etiquetas y que no se ajusta. Es lo que haría alguien sin ML.
  - DetectorLogistico:      TF-IDF (1–2-gramas) + regresión logística con pesos de clase.

Reglas que protegen la evaluación:
  - Todo se parte por `grupo_dup`, nunca por fila (ver split.py).
  - El umbral se elige solo con el entrenamiento (predicciones fuera de muestra por
    grupos) para llegar al recall objetivo. La prueba se mira una vez, al final.
  - Solo se entrena con correos: las hojas no tienen negativos.
  - Se reporta recall y precisión de la clase positiva, nunca solo exactitud.

Entrada: DataFrame con `asunto` y `texto_limpio` (columnas de corpus.csv).
"""

from __future__ import annotations

import argparse
import math
import re
import warnings
from typing import Optional, Sequence

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline

from sibe.config import MIN_POSITIVOS_PRUEBA, RECALL_OBJETIVO_DETECTOR as RECALL_OBJETIVO
from sibe.evaluate import bootstrap_ic, metricas_binarias
from sibe.schema import es_vacio, normalizar

POSITIVO = "convocatoria_abierta"
MAX_CARACTERES = 2000

_RE_URL = re.compile(r"https?://\S+")


# --------------------------------------------------------------------------
# Texto
# --------------------------------------------------------------------------


def texto_modelo(asunto, texto, max_caracteres: int = MAX_CARACTERES) -> str:
    """Asunto + comienzo del cuerpo, con las URL reemplazadas por «url»."""
    a = "" if es_vacio(asunto) else str(asunto)
    t = "" if es_vacio(texto) else _RE_URL.sub(" url ", str(texto))[:max_caracteres]
    return f"{a}\n{t}"


def textos_de(df: pd.DataFrame, max_caracteres: int = MAX_CARACTERES) -> list[str]:
    return [texto_modelo(a, t, max_caracteres) for a, t in zip(df["asunto"], df["texto_limpio"])]


# --------------------------------------------------------------------------
# Línea base 1: clase mayoritaria
# --------------------------------------------------------------------------


class LineaBaseMayoritaria:
    nombre = "mayoritaria"

    def fit(self, df: pd.DataFrame, y: Sequence[int], grupos: Optional[Sequence] = None):
        y = np.asarray(y)
        if len(y) == 0:
            raise ValueError("No hay datos para entrenar")
        self.clase_ = int(y.mean() >= 0.5)
        return self

    def puntaje(self, df: pd.DataFrame) -> np.ndarray:
        return np.full(len(df), float(self.clase_))

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        return np.full(len(df), self.clase_, dtype=int)


# --------------------------------------------------------------------------
# Línea base 2: regla de palabras clave fija
# --------------------------------------------------------------------------

# Escritas a priori, con el mismo espíritu del filtro `convocatoria OR beca OR pasantia`.
# No se ajustan mirando las etiquetas: si se ajustan, deja de ser una línea base.
PALABRAS_POSITIVAS = ("convocatoria", "beca", "pasantia", "inscripcion", "postulacion", "postulate")
# Solo en el ASUNTO: en el cuerpo, «los resultados se publicarán…» aparece en convocatorias abiertas.
PALABRAS_NEGATIVAS_ASUNTO = ("resultado", "seleccionad", "admitid", "listado", "cerrad", "finalizad")

_RE_POS = re.compile(r"\b(?:" + "|".join(PALABRAS_POSITIVAS) + r")")
_RE_NEG = re.compile(r"\b(?:" + "|".join(PALABRAS_NEGATIVAS_ASUNTO) + r")")


class LineaBaseReglaPalabras:
    """Positivo si el asunto o el comienzo del texto traen una palabra positiva y el asunto no trae una negativa."""

    nombre = "regla_palabras"

    def fit(self, df: pd.DataFrame, y: Sequence[int], grupos: Optional[Sequence] = None):
        return self  # no aprende nada, a propósito

    def puntaje(self, df: pd.DataFrame) -> np.ndarray:
        out = []
        for a, t in zip(df["asunto"], df["texto_limpio"]):
            asunto = normalizar(a)
            cuerpo = normalizar(str(t)[:MAX_CARACTERES]) if not es_vacio(t) else ""
            positivo = bool(_RE_POS.search(asunto) or _RE_POS.search(cuerpo))
            negativo = bool(_RE_NEG.search(asunto))
            out.append(float(positivo and not negativo))
        return np.array(out)

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        return self.puntaje(df).astype(int)


# --------------------------------------------------------------------------
# Modelo: TF-IDF + regresión logística
# --------------------------------------------------------------------------


def umbral_para_recall(y: Sequence[int], puntajes: Sequence[float], objetivo: float = RECALL_OBJETIVO) -> float:
    """El umbral MÁS ALTO con el que el recall sobre `y` sigue siendo >= objetivo.

    (Más alto = menos falsos positivos entre los que cumplen el recall.)
    """
    y = np.asarray(y).astype(int)
    p = np.asarray(puntajes, dtype=float)
    pos = np.sort(p[y == 1])[::-1]
    if len(pos) == 0:
        raise ValueError("No hay positivos para fijar el umbral")
    k = max(1, math.ceil(objetivo * len(pos) - 1e-9))
    return float(pos[k - 1])


class DetectorLogistico:
    nombre = "logistico_tfidf"

    def __init__(
        self,
        C: float = 1.0,
        umbral: float = 0.5,
        min_df: int = 2,
        ngram_range: tuple[int, int] = (1, 2),
        max_features: int = 20000,
        semilla: int = 0,
    ):
        self.C, self.umbral, self.min_df = C, umbral, min_df
        self.ngram_range, self.max_features, self.semilla = ngram_range, max_features, semilla

    def _nuevo_pipeline(self) -> Pipeline:
        return Pipeline(
            [
                (
                    "tfidf",
                    TfidfVectorizer(
                        strip_accents="unicode",
                        lowercase=True,
                        ngram_range=self.ngram_range,
                        min_df=self.min_df,
                        max_features=self.max_features,
                        sublinear_tf=True,
                    ),
                ),
                (
                    "lr",
                    LogisticRegression(
                        C=self.C, class_weight="balanced", max_iter=1000, random_state=self.semilla
                    ),
                ),
            ]
        )

    def fit(self, df: pd.DataFrame, y: Sequence[int], grupos: Optional[Sequence] = None):
        y = np.asarray(y).astype(int)
        if len(set(y)) < 2:
            raise ValueError("El entrenamiento necesita positivos y negativos")
        self.pipe_ = self._nuevo_pipeline().fit(textos_de(df), y)
        return self

    def puntaje(self, df: pd.DataFrame) -> np.ndarray:
        return self.pipe_.predict_proba(textos_de(df))[:, 1]

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        return (self.puntaje(df) >= self.umbral).astype(int)

    def puntajes_fuera_de_muestra(
        self, df: pd.DataFrame, y: Sequence[int], grupos: Sequence, n_splits: int = 5
    ) -> np.ndarray:
        """Puntaje de cada fila con un modelo que NO vio su grupo (validación cruzada por grupos)."""
        y = np.asarray(y).astype(int)
        grupos = np.asarray(grupos)
        k = min(n_splits, len(set(grupos)))
        if k < 2:
            raise ValueError("Se necesitan al menos 2 grupos para validar")
        out = np.full(len(y), np.nan)
        for tr, va in GroupKFold(n_splits=k).split(df, y, grupos):
            if len(set(y[tr])) < 2:
                warnings.warn("Un pliegue de entrenamiento tiene una sola clase; se omite.")
                continue
            m = DetectorLogistico(self.C, self.umbral, self.min_df, self.ngram_range, self.max_features, self.semilla)
            m.fit(df.iloc[tr], y[tr])
            out[va] = m.puntaje(df.iloc[va])
        return out

    def fijar_umbral(
        self,
        df: pd.DataFrame,
        y: Sequence[int],
        grupos: Sequence,
        recall_objetivo: float = RECALL_OBJETIVO,
        n_splits: int = 5,
    ) -> float:
        """Elige `self.umbral` con predicciones fuera de muestra del ENTRENAMIENTO."""
        p = self.puntajes_fuera_de_muestra(df, y, grupos, n_splits)
        ok = ~np.isnan(p)
        self.umbral = umbral_para_recall(np.asarray(y)[ok], p[ok], recall_objetivo)
        return self.umbral

    def terminos_influyentes(self, k: int = 15) -> tuple[list[tuple[str, float]], list[tuple[str, float]]]:
        """(los k términos que más empujan a «abierta», los k que más empujan a «no»)."""
        nombres = self.pipe_["tfidf"].get_feature_names_out()
        coef = self.pipe_["lr"].coef_[0]
        orden = np.argsort(coef)
        pos = [(str(nombres[i]), float(coef[i])) for i in orden[::-1][:k]]
        neg = [(str(nombres[i]), float(coef[i])) for i in orden[:k]]
        return pos, neg


# --------------------------------------------------------------------------
# Etiquetas y datos
# --------------------------------------------------------------------------


def consolidar_tipo(tipo: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Una etiqueta por `id`. Si varias personas etiquetaron y no coinciden, el id se excluye.

    Devuelve (df con id, tipo), lista de ids en conflicto. Las filas con `tipo` vacío
    (pendientes) se ignoran.
    """
    t = tipo[["id", "tipo"]].astype({"id": str})
    t = t[t["tipo"].map(lambda v: not es_vacio(v))]
    n_valores = t.groupby("id")["tipo"].nunique()
    conflictos = sorted(n_valores[n_valores > 1].index)
    limpio = t[~t["id"].isin(conflictos)].drop_duplicates("id").reset_index(drop=True)
    return limpio, conflictos


def preparar_datos(corpus: pd.DataFrame, tipo: pd.DataFrame, splits: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Corpus de correos + etiqueta binaria `y` + `particion`. Devuelve (df, ids en conflicto)."""
    etiquetas, conflictos = consolidar_tipo(tipo)
    c = corpus.astype({"id": str})
    c = c[c["fuente"].astype(str).str.startswith("correo_")]
    df = c.merge(etiquetas, on="id", how="inner").merge(
        splits[["id", "particion"]].astype({"id": str}), on="id", how="inner"
    )
    df["y"] = (df["tipo"] == POSITIVO).astype(int)
    return df.reset_index(drop=True), conflictos


# --------------------------------------------------------------------------
# Evaluación comparada
# --------------------------------------------------------------------------


def evaluar_detectores(df: pd.DataFrame, recall_objetivo: float = RECALL_OBJETIVO, n_boot: int = 2000) -> pd.DataFrame:
    """Entrena con `particion == entrenamiento` y mide los tres modelos en `prueba`.

    `df` sale de `preparar_datos`. Devuelve una fila por modelo con precision, recall, f1,
    exactitud (solo informativa), matriz de confusión e IC 95 % por bootstrap de grupos.
    """
    tr = df[df["particion"] == "entrenamiento"].reset_index(drop=True)
    te = df[df["particion"] == "prueba"].reset_index(drop=True)
    if tr.empty or te.empty:
        raise ValueError("Hacen falta filas en entrenamiento y en prueba")
    if te["y"].sum() < MIN_POSITIVOS_PRUEBA:
        warnings.warn(
            f"Solo hay {int(te['y'].sum())} positivos en prueba (< {MIN_POSITIVOS_PRUEBA}): "
            "los intervalos serán muy anchos. Revisar el corte antes de entrenar."
        )

    logistico = DetectorLogistico()
    logistico.fijar_umbral(tr, tr["y"], tr["grupo_dup"], recall_objetivo)
    modelos = [LineaBaseMayoritaria(), LineaBaseReglaPalabras(), logistico]

    filas = []
    for m in modelos:
        m.fit(tr, tr["y"], tr["grupo_dup"])
        pred = m.predict(te)
        fila = {"modelo": m.nombre, **metricas_binarias(te["y"], pred)}
        for met in ("recall", "precision", "f1"):
            bajo, alto = bootstrap_ic(te["y"], pred, met, grupos=te["grupo_dup"], n_boot=n_boot)
            fila[f"{met}_ic_bajo"], fila[f"{met}_ic_alto"] = bajo, alto
        if isinstance(m, DetectorLogistico):
            fila["umbral"] = m.umbral
        filas.append(fila)
    resultado = pd.DataFrame(filas)
    resultado.attrs["positivos_prueba"] = int(te["y"].sum())
    resultado.attrs["modelo_logistico"] = logistico
    return resultado


def main(argv: Optional[list[str]] = None) -> None:
    from sibe.labels import cargar_tipo

    p = argparse.ArgumentParser(description="Compara las líneas base con el detector logístico.")
    p.add_argument("--corpus", default="data/processed/corpus.csv")
    p.add_argument("--etiquetas", default="data/labels")
    p.add_argument("--splits", default="data/splits.csv")
    p.add_argument("--recall-objetivo", type=float, default=RECALL_OBJETIVO)
    p.add_argument("--errores", action="store_true", help="Lista los falsos positivos y negativos en prueba (para el informe).")
    a = p.parse_args(argv)

    corpus = pd.read_csv(a.corpus, dtype=str, keep_default_na=False)
    splits = pd.read_csv(a.splits, dtype=str, keep_default_na=False)
    tipo, problemas = cargar_tipo(a.etiquetas)
    if problemas:
        raise SystemExit("Problemas en las etiquetas:\n  " + "\n  ".join(problemas))
    df, conflictos = preparar_datos(corpus, tipo, splits)
    if conflictos:
        print(f"[AVISO] {len(conflictos)} ids con etiquetas en conflicto, excluidos: {conflictos[:5]}...")
    res = evaluar_detectores(df, a.recall_objetivo)
    cols = ["modelo", "n", "tp", "fp", "fn", "tn", "precision", "recall", "f1", "exactitud"]
    print(res[cols].round(3).to_string(index=False))
    print("\nIntervalos del 95 % (bootstrap por grupos de duplicados):")
    for r in res.to_dict("records"):
        print(f"  {r['modelo']}: recall {r['recall']:.2f} [{r['recall_ic_bajo']:.2f}, {r['recall_ic_alto']:.2f}]"
              f"  precisión {r['precision']:.2f} [{r['precision_ic_bajo']:.2f}, {r['precision_ic_alto']:.2f}]"
              f"  F1 {r['f1']:.2f} [{r['f1_ic_bajo']:.2f}, {r['f1_ic_alto']:.2f}]")
    print(f"  (positivos en prueba: {res.attrs['positivos_prueba']})")
    if a.errores:
        te = df[df["particion"] == "prueba"].reset_index(drop=True)
        pred = res.attrs["modelo_logistico"].predict(te)
        print("\nERRORES del logístico en prueba (solo para el informe; no se cambia el modelo después de verlos):")
        for nombre, mask in (("Falsos negativos (abierta que no detectó)", (te["y"] == 1) & (pred == 0)),
                             ("Falsos positivos (dijo abierta y no lo era)", (te["y"] == 0) & (pred == 1))):
            print(f"  {nombre}: {int(mask.sum())}")
            for r in te[mask].itertuples():
                print(f"    {r.id}  [{r.tipo}]  {str(r.asunto)[:80]}")
    pos, neg = res.attrs["modelo_logistico"].terminos_influyentes(10)
    print("\nTérminos hacia «abierta»:", [t for t, _ in pos])
    print("Términos hacia «no»:     ", [t for t, _ in neg])


if __name__ == "__main__":
    main()
