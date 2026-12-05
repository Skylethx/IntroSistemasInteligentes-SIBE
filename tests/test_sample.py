"""La muestra pública debe tener el esquema real y poder recorrer todo el flujo sin datos privados."""

from pathlib import Path

import pandas as pd
import pytest

from sibe.dedup import asignar_grupos_duplicados
from sibe.eligibility import CUMPLE, NO_CUMPLE, NO_SE_SABE, evaluar_pares
from sibe.schema import ESQUEMA_CORPUS
from sibe.split import construir_splits, verificar_splits

RUTA = Path(__file__).resolve().parents[1] / "data" / "sample" / "corpus.csv"
pytestmark = pytest.mark.skipif(not RUTA.exists(), reason="no existe data/sample/corpus.csv")


@pytest.fixture(scope="module")
def corpus():
    return pd.read_csv(RUTA, dtype=str, keep_default_na=False)


def test_tiene_el_esquema_del_corpus(corpus):
    assert list(corpus.columns) == ESQUEMA_CORPUS
    assert corpus["id"].is_unique


def test_no_trae_datos_personales(corpus):
    texto = corpus.to_csv()
    assert "@unal.edu.co" not in texto
    assert (corpus["recibido_por"] == "muestra_publica").all()


def test_los_grupos_ya_estan_asignados_y_son_estables(corpus):
    de_nuevo = asignar_grupos_duplicados(corpus)
    assert list(de_nuevo["grupo_dup"]) == list(corpus["grupo_dup"])


def test_el_split_funciona_sobre_la_muestra(corpus):
    sp = construir_splits(corpus, frac_prueba=0.25)
    assert verificar_splits(corpus, sp) == []


def test_elegibilidad_recorre_los_tres_estados(corpus):
    perfiles = pd.DataFrame(
        [
            dict(perfil_id="S1", sede="Bogota", nivel="pregrado", programa="Ingenieria de Sistemas y Computacion",
                 area_conocimiento="Ingenieria y Tecnologia", semestre="3", avance_pct="25.0", papa="3.6",
                 semestres_para_graduarse="7"),
            dict(perfil_id="S5", sede="Bogota", nivel="pregrado", programa="Ingenieria Industrial",
                 area_conocimiento="Ingenieria y Tecnologia", semestre="5", avance_pct="50.0", papa="3.2",
                 semestres_para_graduarse="5"),
            dict(perfil_id="S6", sede="Bogota", nivel="posgrado",
                 programa="Maestria en Ingenieria - Ingenieria de Sistemas y Computacion",
                 area_conocimiento="Ingenieria y Tecnologia", semestre="2", avance_pct="40.0", papa="4.4",
                 semestres_para_graduarse="2"),
        ]
    )
    res = evaluar_pares(perfiles, corpus)
    assert len(res) == 3 * len(corpus)
    assert set(res["elegibilidad_pred"]) == {CUMPLE, NO_CUMPLE, NO_SE_SABE}
    est = lambda p, i: res[(res.perfil_id == p) & (res.id == i)].elegibilidad_pred.iloc[0]
    assert est("S5", "mail_muestra_01") == CUMPLE  # avance 50 %, Bogotá
    assert est("S1", "mail_muestra_01") == NO_CUMPLE  # avance 25 %
    assert est("S6", "mail_muestra_02") == CUMPLE  # asistencia docente, posgrado
    assert est("S1", "mail_muestra_05") == NO_SE_SABE  # crédito sin requisitos en el texto
    assert est("S1", "hoja_muestra_08") == NO_CUMPLE  # solo programas de Medellín
