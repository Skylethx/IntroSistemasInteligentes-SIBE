"""Métricas básicas para resultados de clasificación."""

from __future__ import annotations


def precision_recall(true_positive: int, false_positive: int, false_negative: int) -> dict[str, float]:
    """Calcula precisión y exhaustividad con manejo de denominadores cero."""
    precision_denominator = true_positive + false_positive
    recall_denominator = true_positive + false_negative
    return {
        "precision": true_positive / precision_denominator if precision_denominator else 0.0,
        "recall": true_positive / recall_denominator if recall_denominator else 0.0,
    }
