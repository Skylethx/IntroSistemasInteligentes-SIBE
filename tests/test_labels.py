import pandas as pd

from sibe.labels import (
    acuerdo_entre_etiquetadores,
    cargar_campos,
    cargar_relevancia,
    cargar_tipo,
    conflictos_por_grupo,
    pendientes,
)


def escribir(dir_, nombre, contenido):
    (dir_ / nombre).write_text(contenido, encoding="utf-8")


def test_ignora_ejemplos_y_comentarios_y_espacios(tmp_path):
    escribir(tmp_path, "tipo_ejemplo.csv", "id, muestra, tipo, nota\n# int, (...)\n")
    escribir(tmp_path, "tipo_ana.csv",
             "id, muestra, tipo, nota\n# comentario\nmail_1, calibracion, convocatoria_abierta, ok\nmail_2, filtrada, resultado,\n")
    df, problemas = cargar_tipo(tmp_path)
    assert problemas == []
    assert list(df["id"]) == ["mail_1", "mail_2"]
    assert set(df["etiquetador"]) == {"ana"}


def test_tipo_detecta_valores_invalidos_vacios_y_repetidos(tmp_path):
    escribir(tmp_path, "tipo_bob.csv",
             "id,muestra,tipo,nota\nm1,calibracion,convocatoria,\n,filtrada,otro,\nm3,otra,otro,\nm3,filtrada,otro,\n")
    df, problemas = cargar_tipo(tmp_path)
    texto = "\n".join(problemas)
    assert "'tipo' inválido ('convocatoria')" in texto
    assert "sin id" in texto
    assert "'muestra' inválido ('otra')" in texto
    assert "ids repetidos" in texto


def test_tipo_con_etiquetas_pendientes_no_es_error(tmp_path):
    escribir(tmp_path, "tipo_ana.csv", "id,muestra,tipo,nota\nm1,filtrada,,\nm2,filtrada,otro,\n")
    df, problemas = cargar_tipo(tmp_path)
    assert problemas == [] and pendientes(df, "tipo") == 1


def test_campos_valida_formatos(tmp_path):
    escribir(tmp_path, "campos_ana.csv",
             "id,fecha_cierre,nivel,programas,avance_min,avance_max,papa_min,semestre,tipo_oportunidad,requisitos_en_cuerpo,nota\n"
             "ok1,2026-12-14,pregrado;posgrado,todos,30,85,4.0,últimos semestres,auxiliar,si,\n"
             "ok2,NA,NA,NA,NA,NA,NA,NA,NA,solo_enlace,\n"
             "mal1,14/12/2026,estudiantes,x,120,abc,6,pronto,otro_tipo,quizas,\n")
    df, problemas = cargar_campos(tmp_path)
    texto = "\n".join(problemas)
    assert all("ok1" not in p and "ok2" not in p for p in problemas)
    for esperado in ("fecha_cierre", "nivel", "avance_min", "avance_max", "papa_min", "semestre", "tipo_oportunidad", "requisitos_en_cuerpo"):
        assert f"'{esperado}'" in texto
    assert len(df) == 3


def test_relevancia_infiere_el_perfil_del_nombre(tmp_path):
    escribir(tmp_path, "relevancia_R1.csv", "id, elegible, interesa, nota\nm1, si, si,\nm2, no_se_sabe, no,\n")
    escribir(tmp_path, "relevancia_S3.csv", "id,elegible,interesa,nota\nm1,no,,\n")
    df, problemas = cargar_relevancia(tmp_path)
    assert problemas == []
    assert set(df["perfil_id"]) == {"R1", "S3"}


def test_relevancia_problemas(tmp_path):
    escribir(tmp_path, "relevancia_S2.csv", "id,elegible,interesa,nota\nm1,tal vez,si,\n")
    escribir(tmp_path, "relevancia_pedro.csv", "id,elegible,interesa,nota\nm1,si,si,\n")
    escribir(tmp_path, "relevancia_R2.csv", "id,perfil_id,elegible,interesa,nota\nm1,R3,si,si,\n")
    _, problemas = cargar_relevancia(tmp_path)
    texto = "\n".join(problemas)
    assert "'elegible' inválido ('tal vez')" in texto
    assert "sintéticos no se etiquetan en 'interesa'" in texto
    assert "R1..R3, S1..S8" in texto
    assert "trae otros perfiles" in texto


def test_acuerdo_entre_etiquetadores(tmp_path):
    escribir(tmp_path, "tipo_ana.csv", "id,muestra,tipo,nota\nm1,calibracion,otro,\nm2,calibracion,evento,\nm3,calibracion,resultado,\n")
    escribir(tmp_path, "tipo_bob.csv", "id,muestra,tipo,nota\nm1,calibracion,otro,\nm2,calibracion,boletin,\nm4,filtrada,otro,\n")
    df, _ = cargar_tipo(tmp_path)
    res, desacuerdos = acuerdo_entre_etiquetadores(df)
    assert res[("ana", "bob")]["n"] == 2 and res[("ana", "bob")]["acuerdo"] == 0.5
    assert list(desacuerdos["id"]) == ["m2"]


def test_conflictos_por_grupo(tmp_path):
    escribir(tmp_path, "tipo_ana.csv", "id,muestra,tipo,nota\na,filtrada,convocatoria_abierta,\nb,filtrada,otro,\nc,filtrada,evento,\n")
    df, _ = cargar_tipo(tmp_path)
    corpus = pd.DataFrame({"id": ["a", "b", "c"], "grupo_dup": ["g1", "g1", "g2"]})
    c = conflictos_por_grupo(df, corpus)
    assert list(c["grupo_dup"]) == ["g1"]
    assert c.iloc[0]["mismo_id"] == False  # noqa: E712 - son copias distintas, no el mismo mensaje


def test_directorio_sin_archivos(tmp_path):
    df, problemas = cargar_tipo(tmp_path)
    assert len(df) == 0 and problemas == []
