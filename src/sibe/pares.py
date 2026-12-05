"""Pares (perfil, convocatoria) con columnas numéricas para el modelo de interés.

Una fila = un perfil frente a una convocatoria. Las columnas salen de cosas que
se pueden explicar: qué reglas se cumplen, cuánto falta para el cierre y si
coincide con lo que el perfil dijo que le interesa. No hay texto ni embeddings:
con 3 perfiles reales, cualquier cosa más expresiva memoriza.

Reglas del juego:
  - La fecha de referencia SIEMPRE se pasa como parámetro. Nada de `date.today()`:
    si no, los experimentos cambian de un día para otro y no se pueden repetir.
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
COLUMNAS_IDENTIDAD = ["perfil_id", "id", "grupo_dup"]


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
    areas = _lista(perfil.get("areas_tematicas"))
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
        hallados = sum(a in texto for a in areas)
        out["areas_coinciden"] = min(hallados, MAX_AREAS) / MAX_AREAS
    return out


# --------------------------------------------------------------------------
# Construcción
# --------------------------------------------------------------------------


def construir_pares(
    perfiles: pd.DataFrame,
    convocatorias: pd.DataFrame,
    fecha_referencia: date,
    perfil_ids: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Producto cruz perfiles × convocatorias con las columnas de `COLUMNAS_NUMERICAS`.

    `fecha_referencia` es obligatoria (ver el encabezado). `perfil_ids` filtra perfiles.
    """
    if not isinstance(fecha_referencia, date):
        raise TypeError("fecha_referencia debe ser datetime.date")
    if "perfil_id" not in perfiles.columns:
        raise ValueError("perfiles necesita la columna perfil_id")
    if perfiles["perfil_id"].duplicated().any():
        raise ValueError("perfil_id repetido en perfiles")
    if "id" not in convocatorias.columns:
        raise ValueError("convocatorias necesita la columna id")

    if perfil_ids is not None:
        perfiles = perfiles[perfiles["perfil_id"].isin(set(perfil_ids))]

    convs = convocatorias.to_dict("records")
    filas = []
    for perfil in perfiles.to_dict("records"):
        for conv in convs:
            fila = {
                "perfil_id": perfil["perfil_id"],
                "id": str(conv["id"]),
                "grupo_dup": conv.get("grupo_dup", ""),
            }
            fila.update(rasgos_elegibilidad(perfil, conv))
            fila.update(rasgos_tiempo(conv, fecha_referencia))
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
    cols = [c for c in campos.columns if c in out.columns and c != "id"]
    c2 = campos.astype({"id": str})
    for col in cols:
        valores = (
            c2.loc[~c2[col].map(es_vacio), ["id", col]].drop_duplicates("id").set_index("id")[col]
        )
        vacio = out[col].map(es_vacio)
        out.loc[vacio, col] = out.loc[vacio, "id"].map(valores)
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
