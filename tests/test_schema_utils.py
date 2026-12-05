from datetime import date

import pandas as pd

from sibe.schema import a_numero, es_vacio, normalizar, parsear_fecha, parsear_fechas_serie


def test_normalizar_quita_tildes_y_enie():
    assert normalizar("  Diseño   Gráfico ") == "diseno grafico"
    assert normalizar("BOGOTÁ") == normalizar("Bogota") == "bogota"


def test_normalizar_vacios():
    for v in (None, float("nan"), "", "  ", "NA", "nan"):
        assert normalizar(v) == ""


def test_es_vacio():
    assert es_vacio(None) and es_vacio("NA") and es_vacio(float("nan")) and es_vacio("")
    assert not es_vacio("0") and not es_vacio(0)


def test_a_numero():
    assert a_numero("4,5") == 4.5
    assert a_numero("30 %") == 30.0
    assert a_numero(3) == 3.0
    assert a_numero("NA") is None
    assert a_numero("sin dato") is None


def test_parsear_fecha_formatos():
    assert parsear_fecha("2026-12-14") == date(2026, 12, 14)
    assert parsear_fecha("2026-11-26T15:04:05.000Z") == date(2026, 11, 26)
    assert parsear_fecha("26/11/2026") == date(2026, 11, 26)  # día primero
    assert parsear_fecha("12/1/2027") == date(2027, 1, 12)
    assert parsear_fecha("31/02/2026") is None
    assert parsear_fecha("pronto") is None
    assert parsear_fecha("NA") is None


def test_parsear_fechas_serie_mixta():
    s = pd.Series(["2026-11-26T10:00:00Z", "26/11/2026", None, "basura"])
    out = parsear_fechas_serie(s)
    assert out.iloc[0] == out.iloc[1] == pd.Timestamp("2026-11-26")
    assert out.iloc[2:].isna().all()
