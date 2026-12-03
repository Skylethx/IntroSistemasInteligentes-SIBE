"""Detección de registros que podrían corresponder a una beca."""


def detect(text: str) -> bool:
    """Heurística inicial; reemplazar por un clasificador etiquetado."""
    terms = ("beca", "scholarship", "fellowship", "grant")
    normalized = (text or "").casefold()
    return any(term in normalized for term in terms)
