import json

import numpy as np
import pandas as pd
import pytest

from sibe import rank
from sibe.pares import COLUMNAS_NUMERICAS
from sibe.rank import (
    ModeloInteres,
    candidatos,
    cargar_pares,
    comparar,
    elegir_C,
    ic_diferencia,
    pares_de_interes,
    preparar_pares,
    puntaje_cronologico,
    puntaje_reglas_y_cierre,
    puntajes_fuera_de_muestra,
)


def sintetico(n_conv=80, semilla=0, con_senal=True, perfiles=("R1", "R2", "R3", "S1")):
    """Pares de juguete: el interés depende de `tipo_en_intereses` y `areas_coinciden`, no del cierre."""
    rng = np.random.default_rng(semilla)
    filas = []
    for c in range(n_conv):
        for pid in perfiles:
            f = {col: 0.0 for col in COLUMNAS_NUMERICAS}
            cumple = rng.random() < 0.6
            f["elig_cumple"], f["elig_no_cumple"] = float(cumple), float(not cumple)
            f["dias_al_cierre_norm"] = float(rng.random())
            f["tipo_en_intereses"] = float(rng.random() < 0.3)
            f["areas_coinciden"] = float(rng.integers(0, 4)) / 3
            f["perfil_con_intereses"] = float(pid.startswith("R"))
            p = 0.05 + (0.6 * f["tipo_en_intereses"] + 0.3 * f["areas_coinciden"] if con_senal else 0.25)
            interesa = "si" if rng.random() < p else "no"
            filas.append({
                "perfil_id": pid, "id": f"c{c}", "grupo_dup": f"dup_{c}", "fecha_ref": "2026-11-26", **f,
                "elegible": "si", "interesa": interesa if pid.startswith("R") else np.nan,
                "particion": "prueba" if c >= int(n_conv * 0.8) else "entrenamiento",
            })
    return preparar_pares(pd.DataFrame(filas))


# --- datos y líneas base ------------------------------------------------------------------------


def test_cargar_pares_desde_csv(tmp_path):
    df = sintetico(10)
    df.drop(columns="relevante").to_csv(tmp_path / "pares.csv", index=False)
    leido = cargar_pares(tmp_path / "pares.csv")
    assert leido["relevante"].sum() == df["relevante"].sum() and leido["dias_al_cierre_norm"].dtype == float


def test_pares_de_interes_solo_reales_etiquetados():
    df = sintetico(10)
    sel = pares_de_interes(df)
    assert set(sel["perfil_id"]) == {"R1", "R2", "R3"} and sel["interesa"].notna().all()


def test_cronologico_ordena_por_cierre():
    df = pd.DataFrame({"dias_al_cierre_norm": [0.2, 0.9, 0.0, 0.0, 0.5], "sin_fecha_cierre": [0, 0, 0, 1, 0], "ya_cerrada": [0, 0, 0, 0, 1]})
    s = puntaje_cronologico(df)
    orden = list(np.argsort(-s, kind="stable"))
    assert orden == [1, 0, 2, 3, 4]  # cierra pronto > lejos con fecha > sin fecha > ya cerrada


def test_reglas_y_cierre_prefiere_cumple_y_castiga_cerradas():
    df = pd.DataFrame({"elig_cumple": [1, 0, 0, 1], "elig_no_cumple": [0, 0, 1, 0],
                       "dias_al_cierre_norm": [0.1, 0.1, 1.0, 0.0], "ya_cerrada": [0, 0, 0, 1]})
    s = puntaje_reglas_y_cierre(df)
    assert list(np.argsort(-s)) == [0, 1, 2, 3]


def test_candidatos_excluye_no_cumple():
    df = sintetico(10)
    assert (candidatos(df)["elig_no_cumple"] == 0).all()
    assert len(candidatos(df, excluir_no_cumple=False)) == len(df)


# --- modelo ------------------------------------------------------------------------------------------


def test_modelo_aprende_la_senal_y_descarta_constantes():
    df = pares_de_interes(sintetico())
    m = ModeloInteres(C=1.0).fit(df, df["relevante"])
    coef = dict(zip(m.columnas_, m.coef_))
    assert "perfil_con_intereses" not in coef  # constante entre perfiles reales
    assert coef["tipo_en_intereses"] > 0.5 and coef["areas_coinciden"] > 0
    assert abs(coef["dias_al_cierre_norm"]) < abs(coef["tipo_en_intereses"])
    assert m.coeficientes().iloc[0]["columna"] == "tipo_en_intereses"
    p = m.puntaje(df)
    assert ((0 < p) & (p < 1)).all()


def test_json_ida_y_vuelta_da_los_mismos_puntajes(tmp_path):
    df = pares_de_interes(sintetico())
    m = ModeloInteres(0.3).fit(df, df["relevante"])
    m.guardar(tmp_path / "m.json")
    m2 = ModeloInteres.cargar(tmp_path / "m.json")
    assert np.allclose(m.puntaje(df), m2.puntaje(df)) and m2.columnas_ == m.columnas_
    d = json.loads((tmp_path / "m.json").read_text())
    assert set(d) >= {"version", "columnas", "coef", "intercepto", "C", "n_pares"}
    with pytest.raises(ValueError):
        ModeloInteres.desde_dict({**d, "version": "otra"})


def test_pocos_datos_falla_con_mensaje_claro():
    df = pares_de_interes(sintetico(5))
    with pytest.raises(ValueError, match="pocos datos"):
        ModeloInteres().fit(df.head(20), df["relevante"].head(20))


def test_determinista():
    df = pares_de_interes(sintetico())
    a = ModeloInteres(0.3).fit(df, df["relevante"])
    b = ModeloInteres(0.3).fit(df, df["relevante"])
    assert np.array_equal(a.coef_, b.coef_) and a.intercepto_ == b.intercepto_


def test_validacion_cruzada_no_parte_una_convocatoria(monkeypatch):
    visto = []

    class Espia(rank.GroupKFold):
        def split(self, X, y=None, groups=None):
            for tr, va in super().split(X, y, groups):
                visto.append((set(groups[tr]), set(groups[va])))
                yield tr, va

    monkeypatch.setattr(rank, "GroupKFold", Espia)
    df = pares_de_interes(sintetico(40))
    p = puntajes_fuera_de_muestra(df, df["relevante"], C=0.3)
    assert not np.isnan(p).any() and len(visto) == 5
    assert all(tr.isdisjoint(va) for tr, va in visto)  # la misma convocatoria (con 3 perfiles) no cruza


def test_elegir_C_esta_en_la_grilla():
    df = pares_de_interes(sintetico(60))
    train = df[df["particion"] == "entrenamiento"].reset_index(drop=True)
    C, por_C = elegir_C(train)
    assert C in rank.GRILLA_C and set(por_C) == set(rank.GRILLA_C)
    assert elegir_C(train)[0] == C


# --- comparación -------------------------------------------------------------------------------------------


def test_el_modelo_le_gana_a_la_cronologica_cuando_hay_senal():
    df = pares_de_interes(sintetico(500, semilla=1))
    train, test = df[df.particion == "entrenamiento"], df[df.particion == "prueba"].reset_index(drop=True)
    m = ModeloInteres(0.3).fit(train, train["relevante"])
    cand = candidatos(test)
    res = comparar(cand, {"cronologico": puntaje_cronologico(cand), "reglas_y_cierre": puntaje_reglas_y_cierre(cand),
                          "logistico_interes": m.puntaje(cand)}, n_boot=200)
    r = res.set_index("ordenador")
    assert r.loc["logistico_interes", "p@5"] > r.loc["cronologico", "p@5"]
    assert r.loc["logistico_interes", "dif_vs_cronologico"] > 0 and r.loc["logistico_interes", "dif_ic_bajo"] > 0
    assert "dif_vs_cronologico" in res.columns and pd.isna(r.loc["cronologico", "dif_vs_cronologico"])
    assert {"p@5_R1", "p@5_R2", "p@5_R3"} <= set(res.columns)


def test_sin_senal_el_ic_incluye_cero():
    df = pares_de_interes(sintetico(200, semilla=2, con_senal=False))
    train, test = df[df.particion == "entrenamiento"], df[df.particion == "prueba"].reset_index(drop=True)
    m = ModeloInteres(0.3).fit(train, train["relevante"])
    cand = candidatos(test)
    d, lo, hi = ic_diferencia(cand, m.puntaje(cand), puntaje_cronologico(cand), n_boot=300)
    assert lo < 0 < hi  # sin señal real, el modelo no es distinguible de la línea base


def test_p_en_k_rapido_coincide_con_precision_en_k():
    df = candidatos(pares_de_interes(sintetico(60, semilla=4)))
    p = np.random.default_rng(0).random(len(df))
    p[::7] = 0.5  # empates
    esperado = rank.precision_en_k(df.assign(_p=p), "perfil_id", "_p", "relevante", 5)[0]
    rapido = rank._p_en_k_rapido(pd.factorize(df["perfil_id"])[0], p, df["relevante"].to_numpy(dtype=float), 5)
    assert rapido == pytest.approx(esperado)


def test_ic_diferencia_es_cero_si_son_el_mismo_puntaje():
    df = pares_de_interes(sintetico(60))
    cand = candidatos(df)
    p = puntaje_cronologico(cand)
    assert ic_diferencia(cand, p, p, n_boot=100) == (0.0, 0.0, 0.0)


# --- línea de comandos -----------------------------------------------------------------------------------------


def test_main_no_mira_la_prueba_a_menos_que_se_pida(tmp_path, capsys):
    df = sintetico(120, semilla=3)
    df.drop(columns="relevante").to_csv(tmp_path / "pares.csv", index=False)
    modelo = tmp_path / "res" / "m.json"
    rank.main(["--pares", str(tmp_path / "pares.csv"), "--modelo", str(modelo)])
    out = capsys.readouterr().out
    assert "VALIDACIÓN" in out and "PRUEBA (una sola vez)" not in out and modelo.exists()
    solo_train = ModeloInteres.cargar(modelo).n_pares_
    rank.main(["--pares", str(tmp_path / "pares.csv"), "--modelo", str(modelo), "--incluir-prueba"])
    assert "PRUEBA (una sola vez)" in capsys.readouterr().out
    rank.main(["--pares", str(tmp_path / "pares.csv"), "--modelo", str(modelo), "--entrenar-con-todo"])
    assert ModeloInteres.cargar(modelo).n_pares_ > solo_train
