"""Evaluación de elegibilidad de una oportunidad para un perfil."""


def assess(opportunity: dict, profile: dict) -> dict:
    """Resultado explícitamente no concluyente hasta definir reglas y perfil."""
    return {"status": "desconocido", "reasons": ["Reglas de elegibilidad pendientes"]}
