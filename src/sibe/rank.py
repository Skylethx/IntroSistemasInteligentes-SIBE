"""Priorización de oportunidades elegibles."""


def rank(opportunities: list[dict]) -> list[dict]:
    """Ordena por score descendente si existe; conserva orden ante empate."""
    return sorted(opportunities, key=lambda item: item.get("score", 0), reverse=True)
