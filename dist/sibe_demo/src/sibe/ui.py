"""Lógica de la interfaz sin Streamlit (para poder probarla): lee `results/predicciones.csv` y arma las tarjetas."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

CUMPLE, NO_CUMPLE, NO_SE_SABE = "cumple", "no_cumple", "no_se_sabe"
ETIQUETA_ESTADO = {
    CUMPLE: "Cumple lo que pide el texto",
    NO_SE_SABE: "No se sabe: nada te excluye, pero falta información",
    NO_CUMPLE: "No cumple",
}
ICONO_REGLA = {"ok": "✅", "falla": "❌", "desconocido": "❔"}
NOMBRE_CAMPO = {
    "sede": "Sede", "nivel": "Nivel", "programas": "Programa", "avance": "Avance de la carrera",
    "papa": "PAPA", "semestre": "Semestre", "practicas": "Aval para prácticas", "requisitos": "Requisitos",
}
ORIGEN = {
    "llm": "Explicación redactada por IA y verificada contra la evidencia",
    "plantilla": "Explicación de plantilla fija (sin IA)",
    "plantilla_por_fidelidad": "Explicación de plantilla fija: la IA dijo algo que la evidencia no respalda",
    "plantilla_por_error": "Explicación de plantilla fija (la IA no estuvo disponible)",
}


def _json(valor: Any, defecto):
    try:
        return json.loads(valor) if isinstance(valor, str) and valor.strip() else defecto
    except (TypeError, ValueError):
        return defecto


def cargar_predicciones(ruta: str | Path) -> pd.DataFrame:
    df = pd.read_csv(ruta, dtype=str, keep_default_na=False)
    df["score"] = pd.to_numeric(df["score_interes"], errors="coerce")
    return df


def perfiles_disponibles(pred: pd.DataFrame) -> list[str]:
    return sorted(pred["perfil_id"].unique())


def tarjeta(fila: dict) -> dict:
    """Una fila de predicciones -> lo que se muestra de una convocatoria."""
    ev = _json(fila.get("evidencia"), {})
    conv = ev.get("convocatoria", {}) if isinstance(ev, dict) else {}
    razones = _json(fila.get("razones"), [])
    score = pd.to_numeric(fila.get("score_interes"), errors="coerce")
    cierre = conv.get("fecha_cierre", "")
    dias = conv.get("cierra_en_dias")
    return {
        "id": fila["id"],
        "titulo": conv.get("titulo") or "(sin título)",
        "estado": fila["elegibilidad_pred"],
        "afinidad": None if pd.isna(score) else float(score),
        "cierre": cierre,
        "dias": dias,
        "tipo": conv.get("tipo_oportunidad", ""),
        "enlace": conv.get("enlace", ""),
        "explicacion": fila.get("explicacion", ""),
        "origen": fila.get("origen", ""),
        "razones": [{"campo": NOMBRE_CAMPO.get(r.get("campo"), r.get("campo")), "icono": ICONO_REGLA.get(r.get("resultado"), "•"),
                     "detalle": r.get("detalle", "")} for r in razones],
    }


def tarjetas_de(pred: pd.DataFrame, perfil_id: str, estados: set[str] | None = None, texto: str = "") -> list[dict]:
    """Tarjetas de un perfil. Primero las que no están excluidas (en el orden pregenerado: mejor afinidad primero)."""
    f = pred[pred["perfil_id"].astype(str) == str(perfil_id)]
    tarjetas = [tarjeta(r) for r in f.to_dict("records")]
    if estados is not None:
        tarjetas = [t for t in tarjetas if t["estado"] in estados]
    q = texto.strip().lower()
    if q:
        tarjetas = [t for t in tarjetas if q in t["titulo"].lower() or q in t["explicacion"].lower()]
    return [t for t in tarjetas if t["estado"] != NO_CUMPLE] + [t for t in tarjetas if t["estado"] == NO_CUMPLE]


def resumen(tarjetas: list[dict]) -> dict:
    return {e: sum(t["estado"] == e for t in tarjetas) for e in (CUMPLE, NO_SE_SABE, NO_CUMPLE)}


def texto_cierre(t: dict) -> str:
    if not t["cierre"]:
        return "Sin fecha de cierre en el texto"
    dias = t["dias"]
    if dias is None:
        return f"Cierre: {t['cierre']}"
    if dias == 0:
        return f"Cierre: {t['cierre']} (hoy)"
    return f"Cierre: {t['cierre']} (en {dias} días)"
