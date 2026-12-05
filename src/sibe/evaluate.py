"""Métricas de evaluación de SIBE (todas con datos pequeños en mente).

Incluye:
  - métricas binarias y su intervalo por bootstrap (opcionalmente por grupos,
    porque los duplicados no son observaciones independientes);
  - precisión@k por consulta (cada perfil es una consulta);
  - exactitud de extracción de campos, con la distinción que importa aquí:
    «error dicho con seguridad» frente a «no encontrado»;
  - acuerdo entre etiquetadores (porcentaje y kappa de Cohen).
"""

from __future__ import annotations

from typing import Any, Optional, Sequence

import numpy as np
import pandas as pd
from sklearn.metrics import cohen_kappa_score

from sibe.schema import es_vacio, normalizar

# --------------------------------------------------------------------------
# Clasificación binaria
# --------------------------------------------------------------------------


def _conteos(y_true: np.ndarray, y_pred: np.ndarray, positivo: Any) -> tuple[int, int, int, int]:
    real = y_true == positivo
    pred = y_pred == positivo
    tp = int(np.sum(real & pred))
    fp = int(np.sum(~real & pred))
    fn = int(np.sum(real & ~pred))
    tn = int(np.sum(~real & ~pred))
    return tp, fp, fn, tn


def _razon(num: float, den: float) -> float:
    return float(num / den) if den else float("nan")


def metricas_binarias(y_true: Sequence, y_pred: Sequence, positivo: Any = 1) -> dict:
    """precision, recall, f1, exactitud y la matriz de confusión."""
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    if len(y_true) != len(y_pred):
        raise ValueError("y_true y y_pred deben tener el mismo largo")
    tp, fp, fn, tn = _conteos(y_true, y_pred, positivo)
    precision = _razon(tp, tp + fp)
    recall = _razon(tp, tp + fn)
    f1 = _razon(2 * precision * recall, precision + recall) if tp else (0.0 if (tp + fp + fn) else float("nan"))
    return {
        "n": int(len(y_true)),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "exactitud": _razon(tp + tn, len(y_true)),
    }


def _valor(metrica: str, tp: int, fp: int, fn: int, tn: int) -> float:
    if metrica == "precision":
        return _razon(tp, tp + fp)
    if metrica == "recall":
        return _razon(tp, tp + fn)
    if metrica == "exactitud":
        return _razon(tp + tn, tp + fp + fn + tn)
    if metrica == "f1":
        p, r = _razon(tp, tp + fp), _razon(tp, tp + fn)
        if tp == 0:
            return 0.0 if (tp + fp + fn) else float("nan")
        return _razon(2 * p * r, p + r)
    raise ValueError(f"Métrica desconocida: {metrica!r}")


def bootstrap_ic(
    y_true: Sequence,
    y_pred: Sequence,
    metrica: str = "recall",
    positivo: Any = 1,
    grupos: Optional[Sequence] = None,
    n_boot: int = 2000,
    alpha: float = 0.05,
    semilla: int = 42,
) -> tuple[float, float]:
    """Intervalo percentil (1 - alpha) por bootstrap.

    Con `grupos`, se remuestrean grupos completos (bootstrap por conglomerados):
    es lo correcto cuando hay duplicados de una misma convocatoria.
    Devuelve (nan, nan) si la métrica no se puede calcular en ninguna réplica.
    """
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    n = len(y_true)
    if n == 0:
        return (float("nan"), float("nan"))
    rng = np.random.default_rng(semilla)

    if grupos is None:
        indices_por_grupo = [np.array([i]) for i in range(n)]
    else:
        grupos = np.asarray(grupos)
        indices_por_grupo = [np.flatnonzero(grupos == g) for g in pd.unique(grupos)]
    k = len(indices_por_grupo)

    valores = []
    for _ in range(n_boot):
        elegidos = rng.integers(0, k, size=k)
        idx = np.concatenate([indices_por_grupo[j] for j in elegidos])
        tp, fp, fn, tn = _conteos(y_true[idx], y_pred[idx], positivo)
        valores.append(_valor(metrica, tp, fp, fn, tn))
    valores = np.array(valores, dtype=float)
    if np.all(np.isnan(valores)):
        return (float("nan"), float("nan"))
    bajo, alto = np.nanpercentile(valores, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return float(bajo), float(alto)


# --------------------------------------------------------------------------
# Ranking
# --------------------------------------------------------------------------


def precision_en_k(
    df: pd.DataFrame,
    col_consulta: str,
    col_score: str,
    col_relevante: str,
    k: int = 5,
) -> tuple[float, pd.Series]:
    """Precisión@k promedio sobre consultas (una consulta = un perfil).

    En cada consulta se ordena por puntaje descendente (empates: por orden de
    aparición) y se mira cuántos de los primeros k son relevantes. Si una
    consulta tiene menos de k candidatos, se divide por los que hay.
    Devuelve (promedio, serie por consulta).
    """
    por_consulta = {}
    for consulta, sub in df.groupby(col_consulta, sort=False):
        orden = sub.sort_values(col_score, ascending=False, kind="mergesort").head(k)
        rel = orden[col_relevante].astype(bool)
        por_consulta[consulta] = float(rel.mean()) if len(rel) else float("nan")
    serie = pd.Series(por_consulta, name=f"precision@{k}")
    return float(serie.mean()), serie


# --------------------------------------------------------------------------
# Extracción de campos
# --------------------------------------------------------------------------


def exactitud_campo(pred: Sequence, real: Sequence) -> dict:
    """Evalúa un campo extraído frente a la etiqueta humana.

    Se calcula sobre las filas donde la etiqueta humana SÍ tiene valor:
      - tasa_exacta:        la predicción coincide.
      - tasa_error_seguro:  predijo algo distinto (el error peligroso).
      - tasa_abstencion:    no predijo nada («no encontrada»).
    Aparte: `falsos_positivos` = filas donde la etiqueta humana es NA pero el
    sistema inventó un valor.
    """
    pred_n = [normalizar(p) for p in pred]
    real_n = [normalizar(r) for r in real]
    if len(pred_n) != len(real_n):
        raise ValueError("pred y real deben tener el mismo largo")
    n_real = exactas = errores = abst = falsos_pos = 0
    for p, r in zip(pred_n, real_n):
        if r:
            n_real += 1
            if not p:
                abst += 1
            elif p == r:
                exactas += 1
            else:
                errores += 1
        elif p:
            falsos_pos += 1
    return {
        "n": len(real_n),
        "n_con_valor": n_real,
        "exactas": exactas,
        "errores_seguros": errores,
        "abstenciones": abst,
        "falsos_positivos": falsos_pos,
        "tasa_exacta": _razon(exactas, n_real),
        "tasa_error_seguro": _razon(errores, n_real),
        "tasa_abstencion": _razon(abst, n_real),
    }


def exactitud_por_formato(
    df: pd.DataFrame, col_pred: str, col_real: str, col_formato: str
) -> pd.DataFrame:
    """Una fila por formato (estructurado, prosa, solo enlace...) con `exactitud_campo`."""
    filas = []
    for formato, sub in df.groupby(col_formato, sort=True):
        fila = {"formato": formato}
        fila.update(exactitud_campo(sub[col_pred], sub[col_real]))
        filas.append(fila)
    return pd.DataFrame(filas)


# --------------------------------------------------------------------------
# Acuerdo entre etiquetadores
# --------------------------------------------------------------------------


def acuerdo(a: Sequence, b: Sequence) -> dict:
    """Porcentaje de acuerdo y kappa de Cohen entre dos etiquetadores."""
    a, b = list(a), list(b)
    if len(a) != len(b):
        raise ValueError("a y b deben tener el mismo largo")
    if not a:
        return {"n": 0, "acuerdo": float("nan"), "kappa": float("nan")}
    iguales = sum(1 for x, y in zip(a, b) if x == y)
    if len(set(a) | set(b)) < 2:
        kappa = float("nan")  # una sola categoría: kappa no está definido
    else:
        try:
            kappa = float(cohen_kappa_score(a, b))
        except ValueError:
            kappa = float("nan")
    return {"n": len(a), "acuerdo": iguales / len(a), "kappa": kappa}
