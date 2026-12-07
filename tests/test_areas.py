import pandas as pd

from sibe.areas import AREAS, area_en_texto, canonizar_area, cobertura, desconocidas, lista_de_areas, main
from sibe.schema import normalizar


def n(t):
    return normalizar(t)


def test_nombre_con_guion_bajo_encuentra_la_frase_con_espacios():
    # el error original: «inteligencia_artificial» nunca estaba como subcadena de «inteligencia artificial»
    assert area_en_texto("inteligencia_artificial", n("Beca en Inteligencia Artificial"))
    assert area_en_texto("inteligencia_artificial", n("curso de aprendizaje automático"))
    assert area_en_texto("inteligencia_artificial", n("Machine Learning para todos"))


def test_sinonimos_y_alias_de_los_perfiles():
    assert lista_de_areas("datos|inteligencia_artificial|software") == ["ciencia_de_datos", "inteligencia_artificial", "software"]
    # «datos» y «ciencia_de_datos» en el mismo perfil cuentan como una sola
    assert lista_de_areas("datos|ciencia_de_datos") == ["ciencia_de_datos"]
    assert canonizar_area("IA") == "inteligencia_artificial" and canonizar_area("Ciberseguridad") == "ciberseguridad"
    assert lista_de_areas("") == [] and lista_de_areas(None) == []


def test_palabra_suelta_datos_del_aviso_legal_no_cuenta():
    aviso = n("Los Datos Personales serán tratados conforme a la Ley 1581 de 2012 y a la Política de Datos Personales.")
    assert not area_en_texto("datos", aviso) and not area_en_texto("ciencia_de_datos", aviso)
    assert area_en_texto("datos", n("Análisis de datos con Python"))


def test_palabra_completa_no_subcadena():
    assert not area_en_texto("inteligencia_artificial", n("Dirección Mediática y Radio"))  # «ia» dentro de otras palabras
    assert not area_en_texto("software", n("hardware libre"))
    assert area_en_texto("inteligencia_artificial", n("Curso de IA aplicada"))
    assert not area_en_texto("ambiente", n("Cuidar el medio ambiente es responsabilidad de TODOS"))  # pie de página de casi todos los correos


def test_area_desconocida_se_busca_por_su_nombre_literal():
    assert desconocidas(["software", "computacion_cuantica"]) == ["computacion_cuantica"]
    assert area_en_texto("computacion_cuantica", n("Escuela de computación cuántica"))
    assert not area_en_texto("computacion_cuantica", n("Escuela de computación"))


def test_todas_las_frases_clave_estan_normalizadas():
    for area, frases in AREAS.items():
        for f in frases:
            assert f == normalizar(f), (area, f)


def test_cobertura_cuenta_convocatorias():
    corpus = pd.DataFrame({"asunto": ["Pasantía en IA", "Beca de ingles", "Comunicado"],
                           "texto_limpio": ["Proyecto de aprendizaje automático", "curso de inglés", "Datos Personales"]})
    c = cobertura(corpus, ["inteligencia_artificial", "idiomas", "ciencia_de_datos"])
    assert c == {"inteligencia_artificial": 1, "idiomas": 1, "ciencia_de_datos": 0}


def test_cli_avisa_de_lo_que_no_reconoce(tmp_path, capsys):
    perfiles = tmp_path / "p.csv"
    pd.DataFrame({"perfil_id": ["R1"], "areas_tematicas": ["datos|inteligencia_artificial|quimica_cuantica"]}).to_csv(perfiles, index=False)
    pd.DataFrame({"asunto": ["IA"], "texto_limpio": ["inteligencia artificial"]}).to_csv(tmp_path / "c.csv", index=False)
    main(["--perfiles", str(perfiles), "--corpus", str(tmp_path / "c.csv")])
    out = capsys.readouterr().out
    assert "'datos' se lee como 'ciencia_de_datos'" in out and "quimica_cuantica" in out and "aparece en 1 de 1" in out
