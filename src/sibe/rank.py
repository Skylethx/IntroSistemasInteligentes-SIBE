"""Ranking por interés: dos líneas base sin aprendizaje y una regresión logística pequeña.

Pregunta: dado un perfil, ¿en qué orden le mostramos las convocatorias? La etiqueta es
`interesa` («¿la abriría?»), que solo existe para los perfiles reales (R1–R3).

Tres ordenadores con la misma interfaz (reciben el DataFrame de `pares.csv`, devuelven un
puntaje; mayor = antes):
  - cronologico:       cercanía del cierre, sin perfil (la línea base de la guía).
  - reglas_y_cierre:   fórmula fija: elegibilidad por reglas + urgencia. Sin ajustar con datos.
  - ModeloInteres:     regresión logística L2 fuerte sobre las columnas de `pares.py`.

Con 3 perfiles y unos cientos de etiquetas, el modelo aprendido es frágil. Que no gane a las
líneas base es un resultado válido y se reporta como tal.

Reglas de evaluación:
  - Todo se parte por convocatoria (`grupo_dup`): la misma convocatoria con otro perfil no
    puede estar en entrenamiento y en prueba.
  - El hiperparámetro C se elige por validación cruzada por grupos SOLO en entrenamiento.
  - Candidatos de cada perfil: pares etiquetados cuya predicción de elegibilidad no es
    `no_cumple` (propuesta de la guía; se puede cambiar con `excluir_no_cumple`).
  - Precisión@5 por perfil, promedio, y diferencia contra la línea base con IC por bootstrap
    de grupos de convocatorias.

Portabilidad: el modelo se guarda como JSON (coeficientes), no como pickle. Para puntuar solo
hace falta numpy; no depende de la versión de scikit-learn de la máquina de la demo.
"""

from __future__ import annotations

import argparse
import json
import warnings
from pathlib import Path
from typing import Optional, Sequence

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.model_selection import GroupKFold

from sibe import config
from sibe.evaluate import precision_en_k
from sibe.pares import COLUMNAS_NUMERICAS

VERSION_MODELO = "interes-v1"
GRILLA_C = (0.01, 0.03, 0.1, 0.3, 1.0, 3.0)
MIN_PARES = 30
MIN_POSITIVOS = 5
PERFILES_REALES_PREFIJO = "R"


# --------------------------------------------------------------------------
# Datos
# --------------------------------------------------------------------------


def cargar_pares(ruta: str | Path) -> pd.DataFrame:
    """`pares.csv` con las columnas numéricas como número y `relevante` (interesa == si)."""
    df = pd.read_csv(ruta, dtype=str, keep_default_na=False)
    return preparar_pares(df)


def preparar_pares(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for c in COLUMNAS_NUMERICAS:
        df[c] = pd.to_numeric(df[c], errors="raise")
    if "interesa" not in df.columns:
        df["interesa"] = np.nan
    df["interesa"] = df["interesa"].replace("", np.nan)
    df["relevante"] = (df["interesa"] == "si").astype(int)
    return df


def pares_de_interes(df: pd.DataFrame) -> pd.DataFrame:
    """Solo perfiles reales con `interesa` etiquetado: lo único con lo que se puede entrenar y medir."""
    m = df["perfil_id"].astype(str).str.startswith(PERFILES_REALES_PREFIJO) & df["interesa"].notna()
    return df[m].reset_index(drop=True)


def candidatos(df: pd.DataFrame, excluir_no_cumple: bool = True) -> pd.DataFrame:
    if excluir_no_cumple:
        df = df[df["elig_no_cumple"] == 0]
    return df.reset_index(drop=True)


# --------------------------------------------------------------------------
# Ordenadores sin aprendizaje
# --------------------------------------------------------------------------


def puntaje_cronologico(df: pd.DataFrame) -> np.ndarray:
    """Más cerca el cierre, antes. Sin fecha: después de las que tienen; ya cerradas: al final.

    (Más allá de 60 días `dias_al_cierre_norm` vale 0: esas empatan y quedan en el orden de entrada.)
    """
    s = df["dias_al_cierre_norm"].to_numpy(dtype=float)
    s = np.where(df["sin_fecha_cierre"].to_numpy() == 1, -0.5, s)
    s = np.where(df["ya_cerrada"].to_numpy() == 1, -1.0, s)
    return s


def puntaje_reglas_y_cierre(df: pd.DataFrame) -> np.ndarray:
    """2·(cumple − no_cumple) + urgencia − 3·ya_cerrada. Fórmula fija, escrita antes de ver datos."""
    base = df["elig_cumple"].to_numpy(dtype=float) - df["elig_no_cumple"].to_numpy(dtype=float)
    return 2.0 * base + df["dias_al_cierre_norm"].to_numpy(dtype=float) - 3.0 * df["ya_cerrada"].to_numpy(dtype=float)


# --------------------------------------------------------------------------
# Modelo
# --------------------------------------------------------------------------


class ModeloInteres:
    nombre = "logistico_interes"

    def __init__(self, C: float = 0.3, semilla: int = config.SEMILLA):
        self.C, self.semilla = C, semilla

    def fit(self, df: pd.DataFrame, y: Sequence[int]) -> "ModeloInteres":
        y = np.asarray(y).astype(int)
        if len(y) < MIN_PARES or y.sum() < MIN_POSITIVOS or (len(y) - y.sum()) < MIN_POSITIVOS:
            raise ValueError(
                f"Muy pocos datos para ajustar el modelo: {len(y)} pares, {int(y.sum())} positivos "
                f"(mínimo {MIN_PARES} pares y {MIN_POSITIVOS} de cada clase)."
            )
        return self._ajustar(df, y)

    def _ajustar(self, df: pd.DataFrame, y: np.ndarray) -> "ModeloInteres":
        """Ajuste sin exigir mínimos (los pliegues de la validación son más chicos que el total)."""
        X = df[COLUMNAS_NUMERICAS].to_numpy(dtype=float)
        # Columnas constantes no aportan y con L2 harían de segundo intercepto.
        self.columnas_ = [c for c, s in zip(COLUMNAS_NUMERICAS, X.std(axis=0)) if s > 0]
        if self.columnas_:
            lr = LogisticRegression(C=self.C, class_weight="balanced", max_iter=2000, random_state=self.semilla)
            lr.fit(df[self.columnas_].to_numpy(dtype=float), y)
            self.coef_, self.intercepto_ = lr.coef_[0].astype(float), float(lr.intercept_[0])
        else:
            self.coef_, self.intercepto_ = np.array([]), 0.0
        self.n_pares_, self.n_positivos_ = int(len(y)), int(np.sum(y))
        return self

    def puntaje(self, df: pd.DataFrame) -> np.ndarray:
        z = df[self.columnas_].to_numpy(dtype=float) @ self.coef_ + self.intercepto_
        return 1.0 / (1.0 + np.exp(-z))

    def coeficientes(self) -> pd.DataFrame:
        """Para el informe: qué empuja a una convocatoria hacia arriba o abajo."""
        return (
            pd.DataFrame({"columna": self.columnas_, "coeficiente": self.coef_})
            .sort_values("coeficiente", ascending=False, key=lambda s: s.abs())
            .reset_index(drop=True)
        )

    def a_dict(self) -> dict:
        return {
            "version": VERSION_MODELO,
            "C": self.C,
            "semilla": self.semilla,
            "columnas": self.columnas_,
            "coef": [float(x) for x in self.coef_],
            "intercepto": self.intercepto_,
            "n_pares": self.n_pares_,
            "n_positivos": self.n_positivos_,
        }

    def guardar(self, ruta: str | Path) -> None:
        Path(ruta).parent.mkdir(parents=True, exist_ok=True)
        Path(ruta).write_text(json.dumps(self.a_dict(), indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def desde_dict(cls, d: dict) -> "ModeloInteres":
        if d.get("version") != VERSION_MODELO:
            raise ValueError(f"Versión de modelo desconocida: {d.get('version')!r}")
        m = cls(C=d["C"], semilla=d["semilla"])
        m.columnas_, m.coef_ = list(d["columnas"]), np.asarray(d["coef"], dtype=float)
        m.intercepto_, m.n_pares_, m.n_positivos_ = float(d["intercepto"]), d["n_pares"], d["n_positivos"]
        return m

    @classmethod
    def cargar(cls, ruta: str | Path) -> "ModeloInteres":
        return cls.desde_dict(json.loads(Path(ruta).read_text(encoding="utf-8")))


def puntajes_fuera_de_muestra(df: pd.DataFrame, y: Sequence[int], C: float, n_splits: int = 5) -> np.ndarray:
    """Puntaje de cada par con un modelo que no vio su convocatoria (GroupKFold por `grupo_dup`)."""
    y = np.asarray(y).astype(int)
    grupos = df["grupo_dup"].to_numpy()
    k = min(n_splits, len(set(grupos)))
    if k < 2:
        raise ValueError("Se necesitan al menos 2 convocatorias distintas para validar")
    out = np.full(len(y), np.nan)
    for tr, va in GroupKFold(n_splits=k).split(df, y, grupos):
        if y[tr].sum() < 1 or (len(tr) - y[tr].sum()) < 1:
            warnings.warn("Un pliegue de entrenamiento tiene una sola clase; se omite.")
            continue
        m = ModeloInteres(C)._ajustar(df.iloc[tr], y[tr])
        out[va] = m.puntaje(df.iloc[va])
    return out


def _ap_medio(df: pd.DataFrame, puntaje: np.ndarray) -> float:
    """Precisión promedio por perfil, promediada entre perfiles que tienen algún positivo."""
    vals = []
    for _, sub in df.assign(_p=puntaje).groupby("perfil_id"):
        if sub["relevante"].sum() > 0 and not sub["_p"].isna().any():
            vals.append(average_precision_score(sub["relevante"], sub["_p"]))
    return float(np.mean(vals)) if vals else float("nan")


def elegir_C(df: pd.DataFrame, grilla: Sequence[float] = GRILLA_C, n_splits: int = 5) -> tuple[float, dict]:
    """C con mejor precisión promedio fuera de muestra; en empate, el más regularizado."""
    y = df["relevante"].to_numpy()
    resultados = {}
    for C in sorted(grilla):
        p = puntajes_fuera_de_muestra(df, y, C, n_splits)
        resultados[C] = _ap_medio(df, np.where(np.isnan(p), 0.0, p))
    mejor = max(resultados.values())
    C = min(c for c, v in resultados.items() if v >= mejor - 1e-12)
    return C, resultados


# --------------------------------------------------------------------------
# Comparación
# --------------------------------------------------------------------------


def precision_k(df: pd.DataFrame, puntaje: np.ndarray, k: int = config.K_RANKING) -> tuple[float, pd.Series]:
    return precision_en_k(df.assign(_p=puntaje), "perfil_id", "_p", "relevante", k)


def _p_en_k_rapido(codigos: np.ndarray, puntaje: np.ndarray, rel: np.ndarray, k: int) -> float:
    """Igual que `evaluate.precision_en_k` pero sobre arreglos (el bootstrap la llama miles de veces)."""
    vals = []
    for c in np.unique(codigos):
        m = codigos == c
        orden = np.argsort(-puntaje[m], kind="stable")[:k]
        vals.append(rel[m][orden].mean())
    return float(np.mean(vals)) if vals else float("nan")


def ic_diferencia(
    df: pd.DataFrame, a: np.ndarray, b: np.ndarray, k: int = config.K_RANKING,
    n_boot: int = 1000, alpha: float = 0.05, semilla: int = config.SEMILLA,
) -> tuple[float, float, float]:
    """(diferencia observada, IC bajo, IC alto) de precisión@k(a) − precisión@k(b).

    Bootstrap por conglomerados: se remuestrean convocatorias completas (`grupo_dup`), con todos
    sus pares de todos los perfiles.
    """
    d = df.reset_index(drop=True)
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    obs = precision_en_k(d.assign(_a=a), "perfil_id", "_a", "relevante", k)[0] - \
        precision_en_k(d.assign(_b=b), "perfil_id", "_b", "relevante", k)[0]
    perfiles = pd.factorize(d["perfil_id"])[0]
    rel = d["relevante"].to_numpy(dtype=float)
    grupos = d["grupo_dup"].to_numpy()
    idx_por_grupo = [np.flatnonzero(grupos == g) for g in pd.unique(grupos)]
    rng = np.random.default_rng(semilla)
    difs = []
    for _ in range(n_boot):
        elegidos = rng.integers(0, len(idx_por_grupo), size=len(idx_por_grupo))
        idx = np.concatenate([idx_por_grupo[j] for j in elegidos])
        pa = _p_en_k_rapido(perfiles[idx], a[idx], rel[idx], k)
        pb = _p_en_k_rapido(perfiles[idx], b[idx], rel[idx], k)
        if not (np.isnan(pa) or np.isnan(pb)):
            difs.append(pa - pb)
    if not difs:
        return float(obs), float("nan"), float("nan")
    lo, hi = np.percentile(difs, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return float(obs), float(lo), float(hi)


def comparar(df: pd.DataFrame, puntajes: dict[str, np.ndarray], referencia: str = "cronologico",
             k: int = config.K_RANKING, n_boot: int = 1000) -> pd.DataFrame:
    """Una fila por ordenador: precisión@k promedio, por perfil y diferencia con IC contra la referencia."""
    filas = []
    for nombre, p in puntajes.items():
        media, por_perfil = precision_k(df, p, k)
        fila = {"ordenador": nombre, f"p@{k}": media, **{f"p@{k}_{pid}": v for pid, v in por_perfil.items()}}
        if nombre != referencia:
            d, lo, hi = ic_diferencia(df, p, puntajes[referencia], k, n_boot)
            fila.update({f"dif_vs_{referencia}": d, "dif_ic_bajo": lo, "dif_ic_alto": hi})
        filas.append(fila)
    return pd.DataFrame(filas)


def puntajes_de_ordenadores(df: pd.DataFrame, modelo_o_oof) -> dict[str, np.ndarray]:
    return {
        "cronologico": puntaje_cronologico(df),
        "reglas_y_cierre": puntaje_reglas_y_cierre(df),
        "logistico_interes": modelo_o_oof(df) if callable(modelo_o_oof) else np.asarray(modelo_o_oof),
    }


def main(argv: Optional[list[str]] = None) -> None:
    p = argparse.ArgumentParser(description="Ranking por interés: líneas base y regresión logística.")
    p.add_argument("--pares", default=str(config.PARES_CSV))
    p.add_argument("--modelo", default="results/modelo_interes.json")
    p.add_argument("--k", type=int, default=config.K_RANKING)
    p.add_argument("--incluir-prueba", action="store_true", help="Medir también en PRUEBA. Una sola vez, al final.")
    p.add_argument("--entrenar-con-todo", action="store_true",
                   help="Guardar el modelo entrenado con entrenamiento + prueba. Solo DESPUÉS de la medición final.")
    p.add_argument("--incluir-no-cumple", action="store_true", help="No excluir los pares con elegibilidad no_cumple")
    a = p.parse_args(argv)

    df = pares_de_interes(cargar_pares(a.pares))
    excl = not a.incluir_no_cumple
    train = df[df["particion"] == "entrenamiento"].reset_index(drop=True)
    test = df[df["particion"] == "prueba"].reset_index(drop=True)
    print(f"[INFO] {len(train)} pares etiquetados en entrenamiento ({int(train['relevante'].sum())} con interés), "
          f"{len(test)} en prueba; perfiles: {sorted(df['perfil_id'].unique())}")

    C, por_C = elegir_C(train)
    print("[INFO] Validación cruzada por convocatoria, precisión promedio por C:",
          {c: round(v, 3) for c, v in por_C.items()}, "-> C =", C)

    # Validación (solo entrenamiento): el modelo se evalúa con puntajes fuera de muestra.
    oof = puntajes_fuera_de_muestra(train, train["relevante"].to_numpy(), C)
    cand = candidatos(train.assign(_oof=oof), excl)
    val = comparar(cand, puntajes_de_ordenadores(cand, cand["_oof"].to_numpy()), k=a.k)
    print("\nVALIDACIÓN (entrenamiento, fuera de muestra):")
    print(val.round(3).to_string(index=False))

    modelo = ModeloInteres(C).fit(train, train["relevante"].to_numpy())
    if a.incluir_prueba:
        ct = candidatos(test, excl)
        res = comparar(ct, puntajes_de_ordenadores(ct, modelo.puntaje), k=a.k)
        print("\nPRUEBA (una sola vez):")
        print(res.round(3).to_string(index=False))
    print("\nCoeficientes (mayor valor absoluto primero):")
    print(modelo.coeficientes().round(3).to_string(index=False))

    final = ModeloInteres(C).fit(df, df["relevante"].to_numpy()) if a.entrenar_con_todo else modelo
    final.guardar(a.modelo)
    print(f"\n[OK] modelo guardado en {a.modelo} ({'entrenamiento + prueba' if a.entrenar_con_todo else 'solo entrenamiento'})")


if __name__ == "__main__":
    main()
