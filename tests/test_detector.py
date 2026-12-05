import numpy as np
import pandas as pd
import pytest

from sibe.detector import (
    DetectorLogistico,
    LineaBaseMayoritaria,
    LineaBaseReglaPalabras,
    consolidar_tipo,
    evaluar_detectores,
    preparar_datos,
    texto_modelo,
    umbral_para_recall,
)

ABIERTAS = [
    "Convocatoria de monitores: postúlate hasta el viernes mediante el formulario de inscripción",
    "Abierta la convocatoria de becas: inscripciones hasta el 20 de diciembre, requisitos y cronograma",
    "Pasantías en empresas: envía tu hoja de vida, plazo de inscripción abierto",
    "Beca de movilidad: postulaciones abiertas, fecha límite y documentos requeridos",
]
CERRADAS = [
    "Resultados de la convocatoria: lista de seleccionados y admitidos",
    "Seminario de matemáticas aplicadas, auditorio principal, entrada libre",
    "Boletín semanal de la facultad: noticias, eventos y recordatorios generales",
    "Cierre de cafetería y horarios de biblioteca durante las vacaciones",
]


def sintetico(n_grupos=40, semilla=0):
    rng = np.random.default_rng(semilla)
    filas = []
    for g in range(n_grupos):
        abierta = g % 2 == 0
        base = rng.choice(ABIERTAS if abierta else CERRADAS)
        for r in range(rng.integers(1, 3)):  # 1–2 copias por grupo
            filas.append(
                {"id": f"m{g}_{r}", "fuente": "correo_x", "grupo_dup": f"dup_{g}",
                 "asunto": base.split(":")[0], "texto_limpio": base + f" detalle {g}",
                 "tipo": "convocatoria_abierta" if abierta else "otro",
                 "particion": "prueba" if g >= 32 else "entrenamiento"}
            )
    df = pd.DataFrame(filas)
    df["y"] = (df["tipo"] == "convocatoria_abierta").astype(int)
    return df


def test_texto_modelo_quita_urls_y_trunca():
    t = texto_modelo("Asunto", "Mira https://forms.gle/ABC123xyz y " + "a" * 5000, max_caracteres=100)
    assert "forms.gle" not in t and " url " in t and len(t) < 120
    assert texto_modelo(None, float("nan")) == "\n"


def test_mayoritaria():
    df = sintetico()
    m = LineaBaseMayoritaria().fit(df, [0, 0, 0, 1])
    assert set(m.predict(df)) == {0}
    assert set(LineaBaseMayoritaria().fit(df, [1, 1, 0]).predict(df)) == {1}


def test_regla_palabras_asunto_negativo_y_acentos():
    df = pd.DataFrame(
        {"asunto": ["Convocatoria de pasantía", "Resultados de la convocatoria", "Charla sobre IA", "Beca"],
         "texto_limpio": ["x", "convocatoria beca", "Habrá inscripción gratis", "Los resultados se publicarán el lunes"]}
    )
    assert list(LineaBaseReglaPalabras().fit(df, [0] * 4).predict(df)) == [1, 0, 1, 1]
    # «resultados» en el cuerpo de una convocatoria abierta no la descarta (solo cuenta el asunto)


def test_umbral_para_recall():
    y = [1, 1, 1, 1, 0, 0]
    p = [0.9, 0.8, 0.6, 0.3, 0.7, 0.1]
    assert umbral_para_recall(y, p, 1.0) == 0.3
    assert umbral_para_recall(y, p, 0.75) == 0.6
    assert umbral_para_recall(y, p, 0.5) == 0.8
    with pytest.raises(ValueError):
        umbral_para_recall([0, 0], [0.1, 0.2])


def test_logistico_aprende_y_marca_terminos():
    df = sintetico()
    tr = df[df.particion == "entrenamiento"]
    m = DetectorLogistico(min_df=1).fit(tr, tr.y)
    te = df[df.particion == "prueba"]
    pred = m.predict(te)
    assert (pred == te.y.values).mean() > 0.9
    pos, neg = m.terminos_influyentes(5)
    assert len(pos) == 5 and pos[0][1] > 0 > neg[0][1]


def test_logistico_necesita_dos_clases():
    df = sintetico()
    with pytest.raises(ValueError):
        DetectorLogistico().fit(df, np.ones(len(df)))


def test_fuera_de_muestra_no_ve_su_grupo_y_umbral_en_rango():
    df = sintetico()
    tr = df[df.particion == "entrenamiento"].reset_index(drop=True)
    m = DetectorLogistico(min_df=1)
    p = m.puntajes_fuera_de_muestra(tr, tr.y, tr.grupo_dup, n_splits=4)
    assert not np.isnan(p).any()
    u = m.fijar_umbral(tr, tr.y, tr.grupo_dup, 0.9, n_splits=4)
    assert 0 < u < 1 and m.umbral == u
    # recall sobre las predicciones fuera de muestra >= objetivo
    assert (p[tr.y.values == 1] >= u).mean() >= 0.9
    # determinista
    assert m.fijar_umbral(tr, tr.y, tr.grupo_dup, 0.9, n_splits=4) == u


def test_consolidar_tipo_conflictos_y_pendientes():
    t = pd.DataFrame(
        {"id": ["a", "a", "b", "b", "c", "d"],
         "tipo": ["otro", "otro", "otro", "convocatoria_abierta", "evento", ""]}
    )
    limpio, conf = consolidar_tipo(t)
    assert conf == ["b"]
    assert sorted(limpio["id"]) == ["a", "c"]


def test_preparar_datos_solo_correos_etiquetados_con_particion():
    corpus = pd.DataFrame(
        [{"id": "m1", "fuente": "correo_x", "grupo_dup": "g1", "asunto": "a", "texto_limpio": "t"},
         {"id": "s1", "fuente": "hoja_x", "grupo_dup": "g2", "asunto": "a", "texto_limpio": "t"},
         {"id": "m2", "fuente": "correo_x", "grupo_dup": "g3", "asunto": "a", "texto_limpio": "t"}]
    )
    tipo = pd.DataFrame({"id": ["m1", "s1"], "tipo": ["convocatoria_abierta", "otro"]})
    sp = pd.DataFrame({"id": ["m1", "s1", "m2"], "particion": ["entrenamiento", "prueba", "prueba"]})
    df, conf = preparar_datos(corpus, tipo, sp)
    assert list(df["id"]) == ["m1"] and list(df["y"]) == [1] and conf == []


def test_evaluar_detectores_tres_modelos():
    df = sintetico()
    with pytest.warns(UserWarning, match="positivos en prueba"):
        res = evaluar_detectores(df, n_boot=50)
    assert list(res["modelo"]) == ["mayoritaria", "regla_palabras", "logistico_tfidf"]
    may = res.set_index("modelo").loc["mayoritaria"]
    assert may["recall"] == 0 or may["recall"] == 1  # nunca un término medio
    log = res.set_index("modelo").loc["logistico_tfidf"]
    assert log["recall"] >= 0.9 and not np.isnan(log["recall_ic_bajo"])
    assert (res["tp"] + res["fp"] + res["fn"] + res["tn"] == res["n"]).all()
