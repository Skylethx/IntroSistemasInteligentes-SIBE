"""Esquema común para los registros del corpus SIBE."""

from __future__ import annotations

import pandas as pd

CORPUS_COLUMNS = [
    "id",
    "source",
    "source_id",
    "received_at",
    "sender",
    "subject",
    "text",
    "url",
    "organization",
    "country",
    "deadline",
]

CORPUS_DTYPES = {
    "id": "string",
    "source": "string",
    "source_id": "string",
    "received_at": "string",
    "sender": "string",
    "subject": "string",
    "text": "string",
    "url": "string",
    "organization": "string",
    "country": "string",
    "deadline": "string",
}


def empty_corpus() -> pd.DataFrame:
    """Crea un corpus vacío con todas las columnas y tipos definidos."""
    return pd.DataFrame({column: pd.Series(dtype=dtype) for column, dtype in CORPUS_DTYPES.items()})


def conform_corpus(frame: pd.DataFrame) -> pd.DataFrame:
    """Completa columnas faltantes y devuelve el corpus en orden canónico."""
    result = frame.copy()
    for column in CORPUS_COLUMNS:
        if column not in result:
            result[column] = pd.NA
        result[column] = result[column].astype(CORPUS_DTYPES[column])
    return result[CORPUS_COLUMNS]
