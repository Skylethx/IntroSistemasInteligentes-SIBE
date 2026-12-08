import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from sibe import ui
from sibe.demo import construir_demo, seleccionar, solo_abiertas, vigentes
from sibe.explain import COLUMNAS_PREDICCIONES, explicar_pares
from sibe.pares import COLUMNAS_NUMERICAS, aplicar_campos

FECHA = date(2026, 12, 1)
APP = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"


def corpus_demo():
    base = {"remitente_o_lista": "l", "urls": "[]", "nivel": "", "programas": "", "avance_min": "", "avance_max": "", "papa_min": "",
            "semestre": "", "modalidad": "", "apoyo_economico": ""}
    filas = [
        {"id": "c1", "grupo_dup": "g1", "fuente": "correo_a", "fecha_publicacion": "2026-11-25", "asunto": "Pasantía en datos",
         "texto_limpio": "Pasantía de inteligencia artificial", "fecha_cierre": "2026-12-10", "tipo_oportunidad": "pasantia", **base},
        {"id": "c1b", "grupo_dup": "g1", "fuente": "correo_a", "fecha_publicacion": "2026-11-28", "asunto": "Recordatorio: Pasantía en datos",
         "texto_limpio": "Pasantía de inteligencia artificial", "fecha_cierre": "2026-12-10", "tipo_oportunidad": "pasantia", **base},
        {"id": "c2", "grupo_dup": "g2", "fuente": "correo_a", "fecha_publicacion": "2026-03-01", "asunto": "Vieja sin cierre",
         "texto_limpio": "texto", "fecha_cierre": "", "tipo_oportunidad": "", **base},
        {"id": "c3", "grupo_dup": "g3", "fuente": "correo_a", "fecha_publicacion": "2026-11-20", "asunto": "Cerró",
         "texto_limpio": "texto", "fecha_cierre": "2026-11-25", "tipo_oportunidad": "", **base},
        {"id": "c4", "grupo_dup": "g4", "fuente": "correo_a", "fecha_publicacion": "2026-11-27", "asunto": "Solo posgrado",
         "texto_limpio": "texto", "fecha_cierre": "2026-12-15", "tipo_oportunidad": "beca_credito", **{**base, "nivel": "posgrado"}},
        {"id": "c5", "grupo_dup": "g5", "fuente": "correo_a", "fecha_publicacion": "2026-11-27", "asunto": "Boletín",
         "texto_limpio": "varias cosas", "fecha_cierre": "2026-12-15", "tipo_oportunidad": "", **base},
        {"id": "h1", "grupo_dup": "g6", "fuente": "hoja_x", "fecha_publicacion": "", "asunto": "Movilidad", "texto_limpio": "texto",
         "fecha_cierre": "", "tipo_oportunidad": "movilidad", **base},
    ]
    return pd.DataFrame(filas)


PERFILES = pd.DataFrame([
    {"perfil_id": "R1", "sede": "Bogota", "nivel": "pregrado", "programa": "Ingenieria de Sistemas", "semestre": "7", "avance_pct": "60",
     "papa": "4.2", "semestres_para_graduarse": "3", "tipos_de_interes": "pasantia", "areas_tematicas": "inteligencia_artificial",
     "modalidad_preferida": "indiferente", "necesita_remuneracion": "no"},
    {"perfil_id": "S1", "sede": "Bogota", "nivel": "pregrado", "programa": "Ingenieria Civil", "semestre": "2", "avance_pct": "15",
     "papa": "3.2", "semestres_para_graduarse": "8"},
])


class ModeloFalso:
    columnas_ = list(COLUMNAS_NUMERICAS)

    def puntaje(self, df):
        return 0.2 + 0.6 * df["tipo_en_intereses"].to_numpy(dtype=float) + 0.1 * df["areas_coinciden"].to_numpy(dtype=float)


class DetectorFalso:
    def predict(self, df):
        return (~df["asunto"].str.contains("Boletín")).astype(int).to_numpy()


def test_vigentes_quita_cerradas_y_viejas_sin_cierre():
    v = vigentes(corpus_demo(), FECHA)
    assert set(v["id"]) == {"c1", "c1b", "c4", "c5", "h1"}  # c2 vieja sin cierre, c3 ya cerró; la hoja sin fecha se conserva


def test_detector_solo_filtra_correos():
    c = solo_abiertas(corpus_demo(), DetectorFalso())
    assert "c5" not in set(c["id"]) and "h1" in set(c["id"])


def test_demo_sin_duplicados_con_excluidas_aparte_y_score_solo_para_reales():
    sel, usado = construir_demo(corpus_demo(), PERFILES, ModeloFalso(), DetectorFalso(), FECHA, k=5, k_excluidas=1)
    r1 = sel[sel["perfil_id"] == "R1"]
    assert not {"c1", "c1b"} <= set(r1["id"])  # g1 aparece una sola vez
    assert "c4" in set(r1["id"]) and r1.iloc[-1]["id"] == "c4"  # posgrado: no_cumple, al final
    assert r1.iloc[0]["id"] in {"c1", "c1b"} and r1["score"].notna().all()
    assert sel[sel["perfil_id"] == "S1"]["score"].isna().all()
    assert "c3" not in set(sel["id"]) and "c2" not in set(sel["id"]) and "c5" not in set(sel["id"])


def test_k_limita_las_buenas():
    sel, _ = construir_demo(corpus_demo(), PERFILES, ModeloFalso(), None, FECHA, k=1, k_excluidas=0)
    assert sel.groupby("perfil_id").size().max() == 1


def test_predicciones_y_tarjetas_de_extremo_a_extremo(tmp_path):
    sel, usado = construir_demo(corpus_demo(), PERFILES, ModeloFalso(), DetectorFalso(), FECHA, k=5, k_excluidas=1)
    scores = {(r.perfil_id, r.id): r.score for r in sel.itertuples()}
    pred = explicar_pares(list(zip(sel["perfil_id"], sel["id"])), PERFILES, usado, FECHA, None, scores=scores)
    assert list(pred.columns) == COLUMNAS_PREDICCIONES
    pred.to_csv(tmp_path / "p.csv", index=False)
    df = ui.cargar_predicciones(tmp_path / "p.csv")
    assert ui.perfiles_disponibles(df) == ["R1", "S1"]
    t = ui.tarjetas_de(df, "R1")
    assert [x["estado"] for x in t][-1] == ui.NO_CUMPLE and t[0]["afinidad"] is not None
    assert t[0]["titulo"] and t[0]["explicacion"] and isinstance(t[0]["razones"], list)
    assert ui.tarjetas_de(df, "R1", {ui.CUMPLE}) == [x for x in t if x["estado"] == ui.CUMPLE]
    assert all("pasant" in x["titulo"].lower() for x in ui.tarjetas_de(df, "R1", None, "pasant"))
    assert sum(ui.resumen(t).values()) == len(t)
    assert ui.tarjetas_de(df, "S1")[0]["afinidad"] is None


def test_texto_cierre():
    assert ui.texto_cierre({"cierre": "", "dias": None}) == "Sin fecha de cierre en el texto"
    assert ui.texto_cierre({"cierre": "2026-12-10", "dias": 9}) == "Cierre: 2026-12-10 (en 9 días)"
    assert ui.texto_cierre({"cierre": "2026-12-01", "dias": 0}).endswith("(hoy)")


def test_tarjeta_tolera_evidencia_rota():
    t = ui.tarjeta({"id": "x", "elegibilidad_pred": "no_se_sabe", "evidencia": "no es json", "razones": "", "score_interes": "", "explicacion": "e", "origen": "plantilla"})
    assert t["titulo"] == "(sin título)" and t["razones"] == [] and t["afinidad"] is None


def test_la_app_arranca_con_predicciones(tmp_path, monkeypatch):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    sel, usado = construir_demo(corpus_demo(), PERFILES, ModeloFalso(), DetectorFalso(), FECHA)
    pred = explicar_pares(list(zip(sel["perfil_id"], sel["id"])), PERFILES, usado, FECHA, None)
    ruta = tmp_path / "pred.csv"
    pred.to_csv(ruta, index=False)
    monkeypatch.setenv("SIBE_PREDICCIONES", str(ruta))
    at = AppTest.from_file(str(APP), default_timeout=30).run()
    assert not at.exception, at.exception
    assert len(at.metric) == 3 and len(at.selectbox) == 1
    at.selectbox[0].select("S1").run()
    assert not at.exception
    monkeypatch.setenv("SIBE_PREDICCIONES", str(tmp_path / "no_existe.csv"))
    at2 = AppTest.from_file(str(APP), default_timeout=30).run()
    assert len(at2.error) == 1
