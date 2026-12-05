import math

import numpy as np
import pandas as pd
import pytest

from sibe.evaluate import (
    acuerdo,
    bootstrap_ic,
    exactitud_campo,
    exactitud_por_formato,
    metricas_binarias,
    precision_en_k,
)


def test_metricas_binarias_valores_conocidos():
    m = metricas_binarias([1, 1, 1, 0, 0, 0], [1, 1, 0, 0, 0, 1])
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (2, 1, 1, 2)
    assert m["precision"] == pytest.approx(2 / 3)
    assert m["recall"] == pytest.approx(2 / 3)
    assert m["f1"] == pytest.approx(2 / 3)
    assert m["exactitud"] == pytest.approx(4 / 6)


def test_metricas_con_etiquetas_de_texto():
    y = ["convocatoria_abierta", "otro", "otro"]
    p = ["convocatoria_abierta", "convocatoria_abierta", "otro"]
    m = metricas_binarias(y, p, positivo="convocatoria_abierta")
    assert m["recall"] == 1.0 and m["precision"] == 0.5


def test_sin_positivos_da_nan_no_error():
    m = metricas_binarias([0, 0, 0], [0, 0, 0])
    assert math.isnan(m["recall"]) and math.isnan(m["precision"])
    assert m["exactitud"] == 1.0  # la trampa de la exactitud con clases desbalanceadas


def test_clase_mayoritaria_tiene_recall_cero_pero_exactitud_alta():
    y = [1] * 5 + [0] * 95
    m = metricas_binarias(y, [0] * 100)
    assert m["exactitud"] == 0.95 and m["recall"] == 0.0


def test_bootstrap_perfecto_da_intervalo_degenerado():
    y = [1, 1, 1, 0, 0, 0, 1, 0]
    assert bootstrap_ic(y, y, "recall") == (1.0, 1.0)


def test_bootstrap_contiene_el_valor_puntual_y_es_reproducible():
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 120)
    p = np.where(rng.random(120) < 0.8, y, 1 - y)
    punto = metricas_binarias(y, p)["recall"]
    a = bootstrap_ic(y, p, "recall", semilla=7)
    b = bootstrap_ic(y, p, "recall", semilla=7)
    assert a == b
    assert a[0] <= punto <= a[1]
    assert 0 <= a[0] <= a[1] <= 1


def test_bootstrap_por_grupos_es_mas_ancho_con_duplicados():
    # 20 grupos de 5 copias idénticas: remuestrear filas subestima la incertidumbre.
    rng = np.random.default_rng(1)
    y_g = rng.integers(0, 2, 20)
    p_g = np.where(rng.random(20) < 0.7, y_g, 1 - y_g)
    y, p, g = np.repeat(y_g, 5), np.repeat(p_g, 5), np.repeat(np.arange(20), 5)
    ancho = lambda ic: ic[1] - ic[0]
    assert ancho(bootstrap_ic(y, p, "recall", grupos=g)) >= ancho(bootstrap_ic(y, p, "recall"))


def test_bootstrap_vacio():
    lo, hi = bootstrap_ic([], [], "recall")
    assert math.isnan(lo) and math.isnan(hi)


def test_metrica_desconocida():
    with pytest.raises(ValueError):
        bootstrap_ic([1, 0], [1, 0], "nombre_raro")


def test_precision_en_k():
    df = pd.DataFrame(
        {
            "perfil": ["A", "A", "A", "B", "B"],
            "score": [0.9, 0.8, 0.1, 0.5, 0.4],
            "rel": [1, 0, 1, 1, 1],
        }
    )
    media, por = precision_en_k(df, "perfil", "score", "rel", k=2)
    assert por["A"] == 0.5 and por["B"] == 1.0
    assert media == pytest.approx(0.75)


def test_precision_en_k_empates_estables():
    df = pd.DataFrame({"perfil": ["A"] * 3, "score": [1, 1, 1], "rel": [1, 0, 0]})
    media, _ = precision_en_k(df, "perfil", "score", "rel", k=1)
    assert media == 1.0  # gana el primero en aparecer


def test_exactitud_campo_distingue_error_seguro_de_abstencion():
    real = ["2026-12-14", "NA", "2026-11-26", "2026-12-01"]
    pred = ["2026-12-14", "NA", "2026-11-27", "NA"]
    r = exactitud_campo(pred, real)
    assert r["n_con_valor"] == 3
    assert r["tasa_exacta"] == pytest.approx(1 / 3)
    assert r["tasa_error_seguro"] == pytest.approx(1 / 3)
    assert r["tasa_abstencion"] == pytest.approx(1 / 3)
    assert r["falsos_positivos"] == 0


def test_exactitud_campo_cuenta_falsos_positivos():
    r = exactitud_campo(["2026-12-14"], ["NA"])
    assert r["falsos_positivos"] == 1 and r["n_con_valor"] == 0
    assert math.isnan(r["tasa_exacta"])


def test_exactitud_por_formato():
    df = pd.DataFrame(
        {
            "formato": ["estructurado", "estructurado", "prosa", "prosa"],
            "pred": ["2026-12-14", "2026-12-15", "NA", "2026-01-15"],
            "real": ["2026-12-14", "2026-12-15", "2026-12-01", "2026-01-15"],
        }
    )
    t = exactitud_por_formato(df, "pred", "real", "formato").set_index("formato")
    assert t.loc["estructurado", "tasa_exacta"] == 1.0
    assert t.loc["prosa", "tasa_exacta"] == 0.5
    assert t.loc["prosa", "tasa_abstencion"] == 0.5


def test_acuerdo():
    a = ["si", "no", "si", "si"]
    b = ["si", "no", "no", "si"]
    r = acuerdo(a, b)
    assert r["acuerdo"] == 0.75
    assert -1 <= r["kappa"] <= 1
    assert acuerdo(["x", "x"], ["x", "x"])["acuerdo"] == 1.0
    assert acuerdo([], [])["n"] == 0
