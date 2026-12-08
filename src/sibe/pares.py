"""Pares (perfil, convocatoria) con columnas numéricas para el modelo de interés.

Una fila = un perfil frente a una convocatoria. Las columnas salen de cosas que
se pueden explicar: qué reglas se cumplen, cuánto falta para el cierre y si
coincide con lo que el perfil dijo que le interesa. No hay texto ni embeddings:
con 3 perfiles reales, cualquier cosa más expresiva memoriza.

Reglas del juego:
  - La fecha de referencia SIEMPRE se pasa como parámetro. Nada de `date.today()`:
    si no, los experimentos cambian de un día para otro y no se pueden repetir.
    Dos modos: una fecha fija (la demo) o `FECHA_PUBLICACION` (evaluación: cada
    convocatoria se mira el día que se publicó, que es cuando la etiquetó una persona).
  - La unidad de partición sigue siendo el grupo de la convocatoria (`grupo_dup`),
    nunca el par. Un mismo perfil aparece en entrenamiento y prueba, y eso está
    bien; una misma convocatoria, no.
  - Las columnas de `elegible` se calculan con las reglas de `eligibility.py`,
    que no se entrenan. La etiqueta humana `elegible` sirve para evaluarlas.
  - Los perfiles sintéticos no tienen intereses: su fila lleva `perfil_con_intereses`
    en 0 y los demás rasgos de interés en 0. No se usan para entrenar `interesa`.

Entradas:
  perfiles:       columnas de `data/profiles/*.csv` (`perfil_id` obligatorio).
  convocatorias:  columnas de `corpus.csv`; los campos vacíos se pueden llenar con
                  `aplicar_campos` (etiquetas) o con la extracción automática.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Iterable

import numpy as np
import pandas as pd

from sibe.eligibility import (
    CUMPLE,
    DESCONOCIDO,
    FALLA,
    NO_CUMPLE,
    OK,
    evaluar_elegibilidad,
)
from sibe.areas import area_en_texto, lista_de_areas
from sibe.schema import es_vacio, normalizar, parsear_fecha

# Reglas de eligibility.py que se convierten en columnas.
CAMPOS_REGLA = ("sede", "nivel", "programas", "avance", "papa", "semestre")
# Días al cierre por encima de este valor se tratan igual (no hay urgencia).
DIAS_MAX = 60
# Valores de `apoyo_economico` que significan «no hay apoyo».
SIN_APOYO = {"no", "ninguno", "ninguna", "sin apoyo", "0", "n/a", "na", "no aplica", "no remunerada", "no remunerado"}
VERDADERO = {"si", "sí", "true", "1", "verdadero", "yes"}
MAX_AREAS = 3

COLUMNAS_ELEGIBILIDAD = (
    [f"{c}_ok" for c in CAMPOS_REGLA]
    + [f"{c}_falla" for c in CAMPOS_REGLA]
    + ["n_desconocidos", "elig_cumple", "elig_no_cumple"]
)
COLUMNAS_TIEMPO = ["sin_fecha_cierre", "ya_cerrada", "dias_al_cierre_norm"]
COLUMNAS_INTERES = [
    "perfil_con_intereses",
    "tipo_en_intereses",
    "modalidad_coincide",
    "remunerada_y_la_necesita",
    "sin_apoyo_y_lo_necesita",
    "areas_coinciden",
]
COLUMNAS_NUMERICAS = COLUMNAS_ELEGIBILIDAD + COLUMNAS_TIEMPO + COLUMNAS_INTERES
COLUMNAS_IDENTIDAD = ["perfil_id", "id", "grupo_dup", "fecha_ref"]
FECHA_PUBLICACION = "publicacion"


# --------------------------------------------------------------------------
# Rasgos
# --------------------------------------------------------------------------


def _lista(valor: Any) -> list[str]:
    """'a|b, c' -> ['a', 'b', 'c'] normalizados y sin vacíos."""
    if es_vacio(valor):
        return []
    partes = str(valor).replace("|", ",").replace(";", ",").split(",")
    return [p for p in (normalizar(x) for x in partes) if p]


def rasgos_elegibilidad(perfil, conv) -> dict[str, float]:
    """Un `_ok` y un `_falla` por regla. «Desconocido» = ambos en 0 (y suma a `n_desconocidos`)."""
    res = evaluar_elegibilidad(perfil, conv)
    por_campo = {r.campo: r.resultado for r in res.razones}
    out: dict[str, float] = {}
    for campo in CAMPOS_REGLA:
        r = por_campo.get(campo)
        out[f"{campo}_ok"] = float(r == OK)
        out[f"{campo}_falla"] = float(r == FALLA)
    out["n_desconocidos"] = float(sum(r.resultado == DESCONOCIDO for r in res.razones))
    out["elig_cumple"] = float(res.estado == CUMPLE)
    out["elig_no_cumple"] = float(res.estado == NO_CUMPLE)
    return out


def dias_al_cierre(conv, fecha_referencia: date) -> float:
    """Días entre la fecha de referencia y el cierre; NaN si no hay fecha. Negativo = ya cerró."""
    cierre = parsear_fecha(conv.get("fecha_cierre"))
    if cierre is None:
        return float("nan")
    return float((cierre - fecha_referencia).days)


def rasgos_tiempo(conv, fecha_referencia: date) -> dict[str, float]:
    dias = dias_al_cierre(conv, fecha_referencia)
    if np.isnan(dias):
        return {"sin_fecha_cierre": 1.0, "ya_cerrada": 0.0, "dias_al_cierre_norm": 0.0}
    if dias < 0:
        return {"sin_fecha_cierre": 0.0, "ya_cerrada": 1.0, "dias_al_cierre_norm": 0.0}
    # 1 = cierra hoy (máxima urgencia), 0 = faltan DIAS_MAX o más.
    urgencia = 1.0 - min(dias, DIAS_MAX) / DIAS_MAX
    return {"sin_fecha_cierre": 0.0, "ya_cerrada": 0.0, "dias_al_cierre_norm": urgencia}


def _tiene_apoyo(valor: Any) -> bool | None:
    """True/False si se sabe; None si el campo está vacío."""
    if es_vacio(valor):
        return None
    return normalizar(valor) not in SIN_APOYO


def rasgos_interes(perfil, conv) -> dict[str, float]:
    tipos = _lista(perfil.get("tipos_de_interes"))
    areas = lista_de_areas(perfil.get("areas_tematicas"))
    modalidad_pref = normalizar(perfil.get("modalidad_preferida"))
    necesita = normalizar(perfil.get("necesita_remuneracion")) in VERDADERO
    tiene_intereses = bool(tipos or areas or modalidad_pref or not es_vacio(perfil.get("necesita_remuneracion")))

    out = {c: 0.0 for c in COLUMNAS_INTERES}
    out["perfil_con_intereses"] = float(tiene_intereses)
    if not tiene_intereses:
        return out

    tipo_conv = normalizar(conv.get("tipo_oportunidad"))
    out["tipo_en_intereses"] = float(bool(tipos) and tipo_conv in tipos)

    modalidad_conv = normalizar(conv.get("modalidad"))
    if modalidad_pref and modalidad_pref != "indiferente" and modalidad_conv:
        out["modalidad_coincide"] = float(modalidad_pref in modalidad_conv)

    apoyo = _tiene_apoyo(conv.get("apoyo_economico"))
    if necesita and apoyo is not None:
        out["remunerada_y_la_necesita"] = float(apoyo)
        out["sin_apoyo_y_lo_necesita"] = float(not apoyo)

    if areas:
        texto = normalizar(f"{conv.get('asunto') or ''} {str(conv.get('texto_limpio') or '')[:1500]}")
        hallados = sum(area_en_texto(a, texto) for a in areas)
        out["areas_coinciden"] = min(hallados, MAX_AREAS) / MAX_AREAS
    return out


# --------------------------------------------------------------------------
# Construcción
# --------------------------------------------------------------------------


def _fechas_de_referencia(convs: list[dict], fecha_referencia, fecha_respaldo) -> list[date]:
    if isinstance(fecha_referencia, date):
        return [fecha_referencia] * len(convs)
    if fecha_referencia != FECHA_PUBLICACION:
        raise TypeError(f"fecha_referencia debe ser datetime.date o '{FECHA_PUBLICACION}'")
    fechas, sin = [], []
    for c in convs:
        f = parsear_fecha(c.get("fecha_publicacion")) or fecha_respaldo
        if f is None:
            sin.append(str(c.get("id")))
        fechas.append(f)
    if sin:
        raise ValueError(
            f"{len(sin)} convocatorias sin fecha_publicacion y sin fecha_respaldo, p. ej. {sin[:3]}. "
            "Pasa fecha_respaldo (las hojas suelen venir sin fecha)."
        )
    return fechas


def construir_pares(
    perfiles: pd.DataFrame,
    convocatorias: pd.DataFrame,
    fecha_referencia: date | str,
    fecha_respaldo: date | None = None,
    perfil_ids: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Producto cruz perfiles × convocatorias con las columnas de `COLUMNAS_NUMERICAS`.

    `fecha_referencia` es obligatoria: una `date` fija o `FECHA_PUBLICACION`. En el
    segundo modo, las convocatorias sin fecha de publicación usan `fecha_respaldo`.
    La fecha usada queda en la columna `fecha_ref`. `perfil_ids` filtra perfiles.
    """
    if not isinstance(fecha_referencia, date) and fecha_referencia != FECHA_PUBLICACION:
        raise TypeError(f"fecha_referencia debe ser datetime.date o '{FECHA_PUBLICACION}'")
    if "perfil_id" not in perfiles.columns:
        raise ValueError("perfiles necesita la columna perfil_id")
    if perfiles["perfil_id"].duplicated().any():
        raise ValueError("perfil_id repetido en perfiles")
    if "id" not in convocatorias.columns:
        raise ValueError("convocatorias necesita la columna id")

    if perfil_ids is not None:
        perfiles = perfiles[perfiles["perfil_id"].isin(set(perfil_ids))]

    convs = convocatorias.to_dict("records")
    fechas = _fechas_de_referencia(convs, fecha_referencia, fecha_respaldo)
    filas = []
    for perfil in perfiles.to_dict("records"):
        for conv, ref in zip(convs, fechas):
            fila = {
                "perfil_id": perfil["perfil_id"],
                "id": str(conv["id"]),
                "grupo_dup": conv.get("grupo_dup", ""),
                "fecha_ref": ref.isoformat(),
            }
            fila.update(rasgos_elegibilidad(perfil, conv))
            fila.update(rasgos_tiempo(conv, ref))
            fila.update(rasgos_interes(perfil, conv))
            filas.append(fila)
    return pd.DataFrame(filas, columns=COLUMNAS_IDENTIDAD + COLUMNAS_NUMERICAS)


def aplicar_campos(corpus: pd.DataFrame, campos: pd.DataFrame) -> pd.DataFrame:
    """Llena los campos vacíos del corpus con los etiquetados (`labels.cargar_campos`).

    Solo llena vacíos; no pisa lo que ya trae el corpus (hojas). Si un `id` tiene
    varias filas de etiquetas, usa la primera con valor en cada columna.
    Para MEDIR el sistema hay que usar los campos extraídos por `extract.py`, no
    las etiquetas: con las etiquetas se mide el modelo de interés con campos perfectos.
    """
    out = corpus.copy()
    out["id"] = out["id"].astype(str)
    cols = [c for c in campos.columns if c not in ("id", "nota", "archivo", "etiquetador")]
    for col in cols:
        if col not in out.columns:
            out[col] = ""  # p. ej. requisitos_en_cuerpo: solo existe en las etiquetas
    c2 = campos.astype({"id": str})
    for col in cols:
        valores = (
            c2.loc[~c2[col].map(es_vacio), ["id", col]].drop_duplicates("id").set_index("id")[col]
        )
        vacio = out[col].map(es_vacio)
        nuevo = out["id"].map(valores)
        llenar = vacio & nuevo.notna()
        out[col] = out[col].astype(object)  # pandas 3: una columna «str» no acepta NaN al asignar
        out.loc[llenar, col] = nuevo[llenar].astype(object)
    return out


def etiquetar_pares(pares: pd.DataFrame, relevancia: pd.DataFrame) -> pd.DataFrame:
    """Agrega `elegible` e `interesa` (texto; NaN si el par no se etiquetó)."""
    rel = relevancia.astype({"id": str})
    claves = ["perfil_id", "id"]
    if rel.duplicated(claves).any():
        dup = rel[rel.duplicated(claves, keep=False)][claves].drop_duplicates().head(5).values.tolist()
        raise ValueError(f"Pares etiquetados más de una vez: {dup}. Resuelvan el conflicto antes de seguir.")
    cols = [c for c in ("elegible", "interesa") if c in rel.columns]
    out = pares.merge(rel[claves + cols], on=claves, how="left")
    for c in cols:
        out[c] = out[c].replace("", np.nan)
    return out


def unir_particion(pares: pd.DataFrame, splits: pd.DataFrame) -> pd.DataFrame:
    """Agrega `particion` según `splits.csv` (por convocatoria). Falla si falta algún id."""
    m = pares.merge(splits[["id", "particion"]].astype({"id": str}), on="id", how="left")
    faltan = m.loc[m["particion"].isna(), "id"].unique()
    if len(faltan):
        raise ValueError(f"{len(faltan)} convocatorias no están en splits.csv, p. ej. {list(faltan[:3])}")
    return m


def main(argv: list[str] | None = None) -> None:
    """Genera `data/processed/pares.csv` (perfiles × convocatorias, con etiquetas y partición si existen)."""
    import argparse
    from pathlib import Path

    from sibe import config
    from sibe.labels import cargar_campos, cargar_relevancia

    p = argparse.ArgumentParser(description="Construye pares.csv")
    p.add_argument("--corpus", default=str(config.CORPUS_CSV))
    p.add_argument("--perfiles", default=str(config.PROFILES_DIR))
    p.add_argument("--etiquetas", default=str(config.LABELS_DIR))
    p.add_argument("--splits", default=str(config.SPLITS_CSV))
    p.add_argument("--salida", default=str(config.PARES_CSV))
    p.add_argument("--fecha", default=FECHA_PUBLICACION, help="'publicacion' (evaluación) o AAAA-MM-DD (demo)")
    p.add_argument("--fecha-respaldo", default=config.FECHA_REFERENCIA_DEMO.isoformat())
    p.add_argument("--sin-campos-etiquetados", action="store_true",
                   help="No llenar campos con las etiquetas (usar solo lo que trae el corpus)")
    p.add_argument("--campos", choices=["etiquetados", "extraidos", "ninguno"], default="etiquetados",
                   help="De dónde salen los campos de las correos: etiquetas humanas (mide solo las reglas), "
                        "extraídos por código (mide de extremo a extremo) o ninguno.")
    p.add_argument("--extraidos", default="data/processed/extraidos.csv")
    a = p.parse_args(argv)

    corpus = pd.read_csv(a.corpus, dtype=str, keep_default_na=False)
    origen = "ninguno" if a.sin_campos_etiquetados else a.campos
    if origen == "etiquetados":
        campos, problemas = cargar_campos(a.etiquetas)
        if problemas:
            raise SystemExit("Problemas en las etiquetas de campos:\n  " + "\n  ".join(problemas))
        corpus = aplicar_campos(corpus, campos)
    elif origen == "extraidos":
        if not Path(a.extraidos).exists():
            raise SystemExit(f"No existe {a.extraidos}. Corre `python -m sibe.extract` primero.")
        corpus = aplicar_campos(corpus, pd.read_csv(a.extraidos, dtype=str, keep_default_na=False))
    print(f"[INFO] Campos de las convocatorias: {origen}")

    archivos = sorted(Path(a.perfiles).glob("*.csv"))
    if not archivos:
        raise SystemExit(f"No hay perfiles en {a.perfiles}")
    perfiles = pd.concat([pd.read_csv(f, dtype=str, keep_default_na=False) for f in archivos], ignore_index=True)

    ref = a.fecha if a.fecha == FECHA_PUBLICACION else date.fromisoformat(a.fecha)
    pares = construir_pares(perfiles, corpus, ref, fecha_respaldo=date.fromisoformat(a.fecha_respaldo))

    rel, problemas = cargar_relevancia(a.etiquetas)
    if problemas:
        raise SystemExit("Problemas en las etiquetas de relevancia:\n  " + "\n  ".join(problemas))
    if len(rel):
        pares = etiquetar_pares(pares, rel)
    if Path(a.splits).exists():
        pares = unir_particion(pares, pd.read_csv(a.splits, dtype=str, keep_default_na=False))

    Path(a.salida).parent.mkdir(parents=True, exist_ok=True)
    pares.to_csv(a.salida, index=False, encoding="utf-8")
    print(f"[OK] {len(pares)} pares ({pares['perfil_id'].nunique()} perfiles × {pares['id'].nunique()} convocatorias) -> {a.salida}")
    for col in ("elegible", "interesa"):
        if col in pares.columns:
            print(f"     {col}: {int(pares[col].notna().sum())} pares etiquetados")


if __name__ == "__main__":
    main()
