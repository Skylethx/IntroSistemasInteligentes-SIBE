"""Prepara la demo: elige qué convocatorias se muestran a cada perfil y pregenera sus explicaciones.

Corre antes de la sustentación, con internet si se quieren explicaciones del LLM; la interfaz solo lee el
resultado (`results/predicciones.csv`) y no necesita red ni clave.

Pasos (todo con las piezas ya construidas):
  1. Corpus + campos extraídos por código (`data/processed/extraidos.csv`; no se usan las etiquetas humanas).
  2. Detector: de los correos, solo los que parecen convocatoria abierta (las hojas ya son convocatorias).
  3. Vigentes a la fecha de la demo: con cierre posterior a esa fecha, o sin cierre pero publicadas hace poco.
  4. Pares perfil–convocatoria: elegibilidad por reglas y puntaje de interés (solo perfiles con intereses).
  5. Por perfil: las K mejores sin duplicados, más unas pocas excluidas (para mostrar «por qué no»).
  6. Explicaciones (LLM verificado o plantilla) -> `results/predicciones.csv`.

Uso: python -m sibe.demo [--perfiles R1 R2 R3 S4] [--k 6] [--excluidas 2] [--sin-llm] [--fecha 2026-12-01]
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path
from typing import Iterable, Optional

import numpy as np
import pandas as pd

from sibe import config
from sibe.pares import aplicar_campos, construir_pares
from sibe.schema import es_vacio, parsear_fecha

DIAS_SIN_CIERRE = 60  # una convocatoria sin cierre se considera vigente si se publicó hace menos de esto


def vigentes(corpus: pd.DataFrame, fecha: date, dias_sin_cierre: int = DIAS_SIN_CIERRE) -> pd.DataFrame:
    """Convocatorias que a `fecha` siguen en pie. Sin cierre: solo si son recientes (o no tienen fecha de publicación)."""
    def ok(r) -> bool:
        cierre = parsear_fecha(r.get("fecha_cierre"))
        if cierre is not None:
            return cierre >= fecha
        pub = parsear_fecha(r.get("fecha_publicacion"))
        if pub is None:
            return True
        return timedelta(0) <= (fecha - pub) <= timedelta(days=dias_sin_cierre)

    mask = [ok(r) for r in corpus.to_dict("records")]
    return corpus[mask].reset_index(drop=True)


def solo_abiertas(corpus: pd.DataFrame, detector) -> pd.DataFrame:
    """Quita los correos que el detector no marca como convocatoria abierta. Las filas de hojas se conservan."""
    es_correo = corpus["fuente"].astype(str).str.startswith("correo_").to_numpy()
    pred = np.ones(len(corpus), dtype=int)
    if es_correo.any():
        pred[es_correo] = detector.predict(corpus[es_correo])
    return corpus[pred == 1].reset_index(drop=True)


def seleccionar(pares: pd.DataFrame, k: int = 6, k_excluidas: int = 2) -> pd.DataFrame:
    """Por perfil: K mejores (no excluidas) sin duplicados + `k_excluidas` excluidas. Columnas: perfil_id, id, score."""
    d = pares.copy()
    con_interes = d["perfil_con_intereses"] == 1
    d["score"] = np.where(con_interes, d["puntaje"], np.nan)
    # Sin intereses no hay puntaje: se ordena por «cumple» y urgencia.
    d["_orden"] = np.where(con_interes, d["puntaje"], d["elig_cumple"] + 0.5 * d["dias_al_cierre_norm"])
    d = d.sort_values(["perfil_id", "_orden"], ascending=[True, False], kind="stable")
    d = d.drop_duplicates(["perfil_id", "grupo_dup"], keep="first")
    d = d[d["ya_cerrada"] == 0]
    filas = []
    for _, g in d.groupby("perfil_id", sort=True):
        buenas = g[g["elig_no_cumple"] == 0].head(k)
        excluidas = g[g["elig_no_cumple"] == 1].head(k_excluidas)
        filas += [buenas, excluidas]
    if not filas:
        return pd.DataFrame(columns=["perfil_id", "id", "score"])
    return pd.concat(filas)[["perfil_id", "id", "score"]].reset_index(drop=True)


def construir_demo(
    corpus: pd.DataFrame,
    perfiles: pd.DataFrame,
    modelo,
    detector=None,
    fecha: date = config.FECHA_REFERENCIA_DEMO,
    extraidos: Optional[pd.DataFrame] = None,
    perfil_ids: Optional[Iterable[str]] = None,
    k: int = 6,
    k_excluidas: int = 2,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Devuelve (selección con score, corpus usado)."""
    c = aplicar_campos(corpus, extraidos) if extraidos is not None else corpus
    if detector is not None:
        c = solo_abiertas(c, detector)
    c = vigentes(c, fecha)
    pares = construir_pares(perfiles, c, fecha, fecha_respaldo=fecha, perfil_ids=perfil_ids)
    pares["puntaje"] = modelo.puntaje(pares)
    return seleccionar(pares, k, k_excluidas), c


def _detector_entrenado(corpus: pd.DataFrame, etiquetas: str, splits: pd.DataFrame):
    """Detector logístico entrenado con la partición de entrenamiento (umbral por validación cruzada)."""
    from sibe.detector import DetectorLogistico, RECALL_OBJETIVO, preparar_datos
    from sibe.labels import cargar_tipo

    tipo, problemas = cargar_tipo(etiquetas)
    if problemas:
        raise SystemExit("Problemas en las etiquetas de tipo:\n  " + "\n  ".join(problemas))
    df, _ = preparar_datos(corpus, tipo, splits)
    tr = df[df["particion"] == "entrenamiento"].reset_index(drop=True)
    det = DetectorLogistico()
    det.fijar_umbral(tr, tr["y"], tr["grupo_dup"], RECALL_OBJETIVO)
    det.fit(tr, tr["y"], tr["grupo_dup"])
    return det


def main(argv: Optional[list[str]] = None) -> None:
    from sibe.explain import COLUMNAS_PREDICCIONES, Cache, ClienteNoDisponible, crear_cliente, explicar_pares
    from sibe.rank import ModeloInteres

    p = argparse.ArgumentParser(description="Prepara results/predicciones.csv para la demo.")
    p.add_argument("--corpus", default=str(config.CORPUS_CSV))
    p.add_argument("--extraidos", default="data/processed/extraidos.csv")
    p.add_argument("--perfiles-dir", default=str(config.PROFILES_DIR))
    p.add_argument("--etiquetas", default=str(config.LABELS_DIR))
    p.add_argument("--splits", default=str(config.SPLITS_CSV))
    p.add_argument("--modelo", default="results/modelo_interes.json")
    p.add_argument("--perfiles", nargs="*", help="perfil_id a incluir (por defecto, todos)")
    p.add_argument("--k", type=int, default=6)
    p.add_argument("--excluidas", type=int, default=2)
    p.add_argument("--fecha", default=config.FECHA_REFERENCIA_DEMO.isoformat())
    p.add_argument("--salida", default=str(config.PREDICCIONES_CSV))
    p.add_argument("--sin-llm", action="store_true", help="Solo plantilla fija (no usa la API)")
    p.add_argument("--sin-detector", action="store_true", help="No filtrar correos con el detector")
    a = p.parse_args(argv)

    corpus = pd.read_csv(a.corpus, dtype=str, keep_default_na=False)
    extraidos = pd.read_csv(a.extraidos, dtype=str, keep_default_na=False) if Path(a.extraidos).exists() else None
    if extraidos is None:
        print(f"[AVISO] No existe {a.extraidos}: se usan solo los campos que trae el corpus. Corre `python -m sibe.extract`.")
    archivos = sorted(Path(a.perfiles_dir).glob("*.csv"))
    if not archivos:
        raise SystemExit(f"No hay perfiles en {a.perfiles_dir}")
    perfiles = pd.concat([pd.read_csv(f, dtype=str, keep_default_na=False) for f in archivos], ignore_index=True)
    if not Path(a.modelo).exists():
        raise SystemExit(f"No existe {a.modelo}. Corre `python -m sibe.rank` primero.")
    modelo = ModeloInteres.cargar(a.modelo)
    detector = None
    if not a.sin_detector:
        splits = pd.read_csv(a.splits, dtype=str, keep_default_na=False)
        detector = _detector_entrenado(corpus, a.etiquetas, splits)

    fecha = date.fromisoformat(a.fecha)
    sel, usado = construir_demo(corpus, perfiles, modelo, detector, fecha, extraidos, a.perfiles or None, a.k, a.excluidas)
    print(f"[INFO] {len(usado)} convocatorias vigentes al {fecha}; {len(sel)} pares elegidos para {sel['perfil_id'].nunique()} perfiles")

    cliente = None
    if not a.sin_llm:
        try:
            cliente = crear_cliente()
        except ClienteNoDisponible as e:
            print(f"[AVISO] Sin LLM ({e}); se usa la plantilla fija.")
    corpus_explicar = aplicar_campos(corpus, extraidos) if extraidos is not None else corpus
    scores = {(r.perfil_id, r.id): r.score for r in sel.itertuples()}
    pred = explicar_pares(list(zip(sel["perfil_id"], sel["id"])), perfiles, corpus_explicar, fecha, cliente,
                          Cache(config.CACHE_EXPLICACIONES), scores=scores)
    Path(a.salida).parent.mkdir(parents=True, exist_ok=True)
    pred[COLUMNAS_PREDICCIONES].to_csv(a.salida, index=False, encoding="utf-8")
    print(f"[OK] {len(pred)} filas -> {a.salida}")
    print(pred["origen"].value_counts().to_string())
    print(pred.groupby("perfil_id")["elegibilidad_pred"].value_counts().unstack(fill_value=0).to_string())


if __name__ == "__main__":
    main()
