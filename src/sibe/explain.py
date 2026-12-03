"""Explicaciones legibles de la priorización."""


def explain(item: dict) -> str:
    """Genera una explicación breve basada en los datos disponibles."""
    return str(item.get("explanation") or "Sin explicación disponible.")
