"""Deduplicación inicial del corpus."""

from __future__ import annotations

import pandas as pd


def deduplicate(frame: pd.DataFrame) -> pd.DataFrame:
    """Elimina duplicados exactos de texto y conserva la primera aparición."""
    if "text" not in frame.columns:
        return frame.copy()
    key = frame["text"].fillna("").astype("string").str.strip().str.casefold()
    return frame.loc[~key.duplicated(keep="first")].reset_index(drop=True)
