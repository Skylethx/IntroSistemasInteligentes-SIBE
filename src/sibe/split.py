"""Utilidades para consultar particiones congeladas."""

from __future__ import annotations

import pandas as pd

SPLIT_VALUES = {"entrenamiento", "validación", "prueba"}


def validate_splits(frame: pd.DataFrame) -> None:
    """Valida que cada id tenga una partición reconocida y aparezca una sola vez."""
    required = {"id", "split"}
    if not required.issubset(frame.columns):
        raise ValueError("El archivo de particiones debe incluir las columnas id y split.")
    if frame["id"].duplicated().any():
        raise ValueError("Hay ids repetidos en las particiones.")
    invalid = set(frame["split"].dropna()) - SPLIT_VALUES
    if invalid:
        raise ValueError(f"Particiones no reconocidas: {sorted(invalid)}")
