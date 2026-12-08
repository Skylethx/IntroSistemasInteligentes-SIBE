import numpy as np
import pandas as pd
import pytest

from sibe.eval_elegibilidad import CUMPLE, NO_CUMPLE, NO_SE_SABE, informe, main, matriz, metricas, predicha, preparar
from sibe.labels import resumen_calibracion
from sibe.ingest.exportar_etiquetas import exportar_hoja


def pares(filas):
    df = pd.DataFrame(filas, columns=["perfil_id", "id", "grupo_dup", "elig_cumple", "elig_no_cumple", "elegible", "particion"])
    return df


BASE = [
    ("R1", "a", "g1", 1, 0, "si", "entrenamiento"),         # acierto
    ("R1", "b", "g2", 1, 0, "no", "entrenamiento"),         # error seguro (cumple vs no)
    ("R1", "c", "g3", 0, 1, "no", "entrenamiento"),         # acierto
    ("R1", "d", "g4", 0, 1, "si", "entrenamiento"),         # error seguro (no_cumple vs si)
    ("R1", "e", "g5", 0, 0, "si", "entrenamiento"),         # abstención innecesaria
    ("R1", "f", "g6", 0, 0, "no_se_sabe", "entrenamiento"), # abstención correcta
    ("R1", "g", "g7", 1, 0, "no_se_sabe", "entrenamiento"), # decide donde dudan
    ("R1", "h", "g8", 1, 0, "si", "prueba"),                # prueba: no entra por defecto
    ("S1", "a", "g1", 0, 1, "no", "entrenamiento"),
    ("S1", "z", "g9", 0, 0, np.nan, "entrenamiento"),       # sin etiquetar: se ignora
]


def test_prediccion_a_partir_de_las_columnas():
    d = pares(BASE)
    assert list(predicha(d)[:6]) == [CUMPLE, CUMPLE, NO_CUMPLE, NO_CUMPLE, NO_SE_SABE, NO_SE_SABE]


def test_prepara_solo_etiquetados_y_entrenamiento():
    d = preparar(pares(BASE))
    assert len(d) == 8 and "h" not in set(d["id"])
    assert len(preparar(pares(BASE), incluir_prueba=True)) == 9


def test_metricas_separan_error_abstencion_y_duda():
    d = preparar(pares(BASE))
    m = metricas(d[d["perfil_id"] == "R1"])
    assert m["n"] == 7 and m["decide"] == 5
    assert m["errores_seguros"] == 2 and m["error_seguro"] == pytest.approx(2 / 5)
    assert m["decide_donde_dudan"] == 1
    assert m["abstencion"] == pytest.approx(2 / 7)
    assert m["abstencion_innecesaria"] == pytest.approx(1 / 5)  # 1 de las 5 etiquetas que sí deciden
    assert m["precision_cumple"] == pytest.approx(1 / 3) and m["recall_si"] == pytest.approx(1 / 3)


def test_matriz_tiene_las_tres_filas_y_columnas():
    m = matriz(preparar(pares(BASE)))
    assert list(m.index) == ["si", "no", "no_se_sabe"] and list(m.columns) == [CUMPLE, NO_CUMPLE, NO_SE_SABE]
    assert m.loc["no", NO_CUMPLE] == 2 and m.loc["si", NO_CUMPLE] == 1


def test_informe_separa_reales_de_sinteticos_y_avisa_si_faltan_si():
    txt = informe(pares(BASE), detalle=True)
    assert "Perfiles reales (R*): n=7" in txt and "Perfiles sintéticos (S*): n=1" in txt
    assert "AVISO: solo 0 etiquetas `si`" in txt and "R1  b  cumple  no" in txt and "R1  d  no_cumple  si" in txt


def test_sin_pares_etiquetados():
    assert "no hay pares etiquetados" in informe(pares([("R1", "a", "g", 1, 0, np.nan, "entrenamiento")]))


def test_cli(tmp_path, capsys):
    ruta = tmp_path / "pares.csv"
    pares(BASE).to_csv(ruta, index=False)
    main(["--pares", str(ruta)])
    assert "IC 95 %" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["--pares", str(tmp_path / "no_existe.csv")])


def test_resumen_avisa_si_los_sinteticos_no_dependen_del_perfil(tmp_path):
    labels = tmp_path / "l"
    for i in range(1, 4):
        df = pd.DataFrame({"perfil_id": f"S{i}", "asignado_a": "integrante_1", "id": [f"x{j}" for j in range(10)],
                           "elegible": ["no"] * 5 + ["no_se_sabe"] * 5, "nota": ""})
        exportar_hoja(df, "ana", labels)
    txt = resumen_calibracion(labels)
    assert "Sintéticos: 10 de 10 convocatorias tienen la misma etiqueta" in txt and "casi no depende del perfil" in txt


def test_diagnostico_explica_la_abstencion():
    from sibe.eval_elegibilidad import diagnostico

    perfiles = pd.DataFrame([{"perfil_id": "R1", "sede": "Bogota", "nivel": "pregrado", "programa": "Ingenieria de Sistemas",
                              "semestre": "7", "avance_pct": "70", "papa": "4.2"}])
    corpus = pd.DataFrame([
        {"id": "m1", "fuente": "correo_x", "asunto": "a", "texto_limpio": "t", "nivel": "pregrado", "requisitos_en_cuerpo": "solo_enlace"},
        {"id": "s1", "fuente": "hoja_x", "asunto": "b", "texto_limpio": "t", "nivel": "", "requisitos_en_cuerpo": ""},
        {"id": "m2", "fuente": "correo_x", "asunto": "c", "texto_limpio": "t", "semestre": "segun lo indicado en el reglamento", "requisitos_en_cuerpo": "si"},
    ]).fillna("")
    d = pares([("R1", "m1", "g1", 0, 0, "si", "entrenamiento"), ("R1", "s1", "g2", 0, 0, "si", "entrenamiento"),
               ("R1", "m2", "g3", 0, 0, "no", "entrenamiento"), ("R1", "m1", "g4", 1, 0, "si", "entrenamiento")])
    txt = diagnostico(d, corpus, perfiles)
    assert "3 pares" in txt and "requisitos solo en enlace" in txt and "sin requisitos encontrados" in txt and "semestre: texto libre" in txt
    assert "hoja" in txt and "correo" in txt
