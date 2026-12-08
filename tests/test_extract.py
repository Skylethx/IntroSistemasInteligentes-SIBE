from datetime import date

import pandas as pd
import pytest

from sibe.extract import (
    CAMPOS,
    canonizar,
    clasificar_formato,
    evaluar_extraccion,
    extraer_avance,
    extraer_campos,
    extraer_corpus,
    extraer_fecha_cierre,
    extraer_nivel,
    extraer_papa,
    extraer_programas,
    extraer_semestre,
    extraer_tipo_oportunidad,
    verificar_evidencia,
)

REF = date(2026, 11, 26)


def cierre(texto, ref=REF, asunto=""):
    h = extraer_fecha_cierre(asunto, texto, ref)
    return h.valor if h else None


# --- fecha_cierre ---------------------------------------------------------------------


def test_fecha_con_senal_de_cierre():
    assert cierre("Postulaciones hasta el 7 de diciembre.") == "2026-12-07"
    assert cierre("Fecha de cierre: 14 de diciembre de 2026") == "2026-12-14"
    assert cierre("Fecha límite: 01/12/2026") == "2026-12-01"
    assert cierre("Cierre de inscripciones: 2026-12-03") == "2026-12-03"
    assert cierre("Inscripciones abiertas hasta el 7 dic. a las 5:00 p. m.") == "2026-12-07"


def test_apertura_no_es_cierre():
    t = "Fecha de apertura: 30 de noviembre de 2026. Fecha de cierre: 14 de diciembre de 2026."
    assert cierre(t) == "2026-12-14"
    assert cierre("Fecha de apertura: 30 de noviembre de 2026.") is None


def test_rangos():
    assert cierre("Postulaciones del 26 de noviembre al 7 de diciembre.") == "2026-12-07"
    assert cierre("Postulaciones del 26 al 30 de noviembre.") == "2026-11-30"
    assert cierre("Inscripciones entre el 26 nov y el 7 dic") == "2026-12-07"


def test_otras_fechas_no_cuentan():
    assert cierre("Te invitamos a la sesión del jueves 3 de diciembre a las 10:30 a. m.") is None
    assert cierre("Cierre: 7 de diciembre. Resultados el 15 de diciembre.") == "2026-12-07"
    assert cierre("Cierre el 7 de diciembre; entrevistas el 10 de diciembre.") == "2026-12-07"
    assert cierre("Bogotá, 3 de diciembre de 2026. Convocatoria abierta.") is None


def test_ano_inferido():
    assert cierre("Postulaciones hasta el 15 de enero", ref=date(2026, 12, 3)) == "2027-01-15"
    # el mes ya pasó: año siguiente (regla de la guía de etiquetado); queda marcado como inferido
    h = extraer_fecha_cierre("", "Postulaciones hasta el 30 de noviembre", date(2026, 12, 3))
    assert h.valor == "2027-11-30" and h.regla == "fecha_cierre_inferida"
    # mismo mes: no cambia de año
    assert cierre("Cierra el 2 de diciembre", ref=date(2026, 12, 3)) == "2026-12-02"
    # sin año y sin fecha de referencia: no se adivina
    assert cierre("Postulaciones hasta el 7 de diciembre", ref=None) is None
    assert cierre("Postulaciones hasta el 7 de diciembre de 2026", ref=None) == "2026-12-07"


def test_abstenerse_si_hay_dos_candidatas_iguales():
    assert cierre("Cierre de la convocatoria A: 7 de diciembre. Cierre de la convocatoria B: 9 de diciembre.") is None
    assert cierre("Cierre: 7 de diciembre. Recuerda: cierre el 7 de diciembre.") == "2026-12-07"
    # la señal más fuerte gana
    assert cierre("Fecha de cierre: 9 de diciembre. Estaremos hasta el 10 de diciembre.") == "2026-12-09"


def test_fecha_invalida_se_descarta():
    assert cierre("Fecha de cierre: 31 de febrero de 2027") is None


def test_asunto_tambien_cuenta():
    assert cierre("Detalles en el enlace.", asunto="Beca: cierre el 12 de diciembre") == "2026-12-12"


# --- nivel, programas, papa, avance, semestre, tipo -------------------------------------


def test_nivel():
    f = lambda t: (extraer_nivel("", t) or None) and extraer_nivel("", t).valor  # noqa: E731
    assert f("Dirigido a estudiantes de pregrado.") == "pregrado"
    assert f("estudiantes activos y admitidos de posgrado") == "posgrado"
    assert f("pregrado o maestría") == "pregrado;posgrado"
    assert f("Abierta a docentes y estudiantes de doctorado") == "posgrado;docentes"
    assert f("Convocatoria para estudiantes de la Facultad de Ingeniería") is None


def test_programas():
    h = extraer_programas("", "Programas requeridos: Estadística (Bogotá), Ingeniería Industrial (Bogotá). Modalidad: remota")
    assert h.valor == "Estadística (Bogotá), Ingeniería Industrial (Bogotá)"
    assert extraer_programas("", "Programas requeridos: todos los programas. Cierre: 1/12/2026").valor == "todos"
    assert extraer_programas("", "Abierta a estudiantes de cualquier carrera.").valor == "todos"
    assert extraer_programas("", "Para estudiantes del área de enfermería") is None


@pytest.mark.parametrize(
    "texto,esperado",
    [
        ("PAPA mínimo 4.0", "4.0"),
        ("promedio académico mínimo de 3,8", "3.8"),
        ("con promedio superior a 4.2", "4.2"),
        ("PAPA: 3.5", "3.5"),
        ("PAPA mínimo 3.5 para sistemas y 4.0 para medicina", None),  # dos valores: no se elige
        ("PAPA mínimo 6.5", None),
        ("se valora el promedio", None),
    ],
)
def test_papa(texto, esperado):
    h = extraer_papa("", texto)
    assert (h.valor if h else None) == esperado


@pytest.mark.parametrize(
    "texto,mn,mx",
    [
        ("avance de carrera superior al 30% e inferior al 85%", "30", "85"),
        ("con un avance entre 30 % y 85 %", "30", "85"),
        ("con avance de al menos 60%", "60", None),
        ("avance máximo de 50 %", None, "50"),
        ("avance del 40% al 70%", "40", "70"),
        ("con avance académico destacado", None, None),
        ("créditos aprobados superior al 50%", None, None),  # sin «avance»: no se toma
    ],
)
def test_avance(texto, mn, mx):
    a, b = extraer_avance("", texto)
    assert (a.valor if a else None) == mn and (b.valor if b else None) == mx


def test_semestre():
    assert extraer_semestre("", "estudiantes de últimos semestres").valor == "últimos semestres"
    assert extraer_semestre("", "pregrado próximos a graduarse").valor == "últimos semestres"
    assert extraer_semestre("", "Perfil: semestre 6 en adelante.").valor == "6"
    assert extraer_semestre("", "a partir del 5° semestre").valor == "5"
    assert extraer_semestre("", "periodo 2027-1, semestre 2027-1") is None  # es el periodo, no un requisito
    assert extraer_semestre("", "primer semestre de 2027") is None


def test_tipo_oportunidad():
    assert extraer_tipo_oportunidad("Convocatoria de estudiante auxiliar", "").valor == "auxiliar"
    assert extraer_tipo_oportunidad("Pasantías 2027", "").valor == "pasantia"
    assert extraer_tipo_oportunidad("Movilidad Erasmus+", "").valor == "movilidad"
    assert extraer_tipo_oportunidad("Crédito educativo 2027-1", "").valor == "beca_credito"
    assert extraer_tipo_oportunidad("Concurso regional", "").valor == "concurso"
    assert extraer_tipo_oportunidad("Programa de verano de investigación", "").valor == "investigacion"
    assert extraer_tipo_oportunidad("Aviso importante", "Sin pistas.") is None
    # empate entre dos tipos: se abstiene
    assert extraer_tipo_oportunidad("Beca de movilidad", "") is None
    # el asunto pesa más que el cuerpo
    assert extraer_tipo_oportunidad("Convocatoria de monitores", "ver también la beca de movilidad").valor == "auxiliar"


# --- formato y campos completos ---------------------------------------------------------


def test_clasificar_formato():
    largo = "Texto de la convocatoria. " * 20
    assert clasificar_formato("Boletín # 17", largo) == "boletin"
    assert clasificar_formato("Aviso", largo, urls=["u"] * 5) == "boletin"
    assert clasificar_formato("Aviso", "Inscríbete aquí: https://x.org/abc") == "solo_enlace"
    estructurado = "Entidad: Acme\nCargo: pasante\nModalidad: remota\nFecha de cierre: 01/12/2026\n" + largo
    assert clasificar_formato("Convocatoria 1", estructurado) == "estructurado"
    assert clasificar_formato("Convocatoria", largo) == "prosa"


def test_boletin_no_se_extrae():
    assert extraer_campos("Boletín # 17", "Próximo cierre hasta el 4 de diciembre de 2026", REF) == {}


def test_requisitos_en_cuerpo():
    solo = extraer_campos("Auxiliares", "Está abierta la convocatoria para estudiante auxiliar. Conoce los detalles y requisitos en el enlace.", REF)
    assert solo["requisitos_en_cuerpo"].valor == "solo_enlace"
    si = extraer_campos("Auxiliares", "Dirigido a estudiantes de pregrado con avance superior al 30% e inferior al 85%. Inscripción en el enlace.", REF)
    assert si["requisitos_en_cuerpo"].valor == "si"
    nada = extraer_campos("Aviso", "Para más información comunícate con tu sede.", REF)
    assert "requisitos_en_cuerpo" not in nada


def test_toda_evidencia_esta_en_el_texto():
    d = pd.read_csv("data/sample/corpus.csv", dtype=str, keep_default_na=False)
    n = 0
    for r in d.to_dict("records"):
        for h in extraer_campos(r["asunto"], r["texto_limpio"], date(2026, 11, 26)).values():
            assert verificar_evidencia(h, r["texto_limpio"], r["asunto"]), (r["id"], h)
            n += 1
    assert n > 20


def test_muestra_publica_resultados_esperados():
    d = pd.read_csv("data/sample/corpus.csv", dtype=str, keep_default_na=False)
    e = extraer_corpus(d).set_index("id")
    assert e.loc["mail_muestra_01", ["avance_min", "avance_max", "nivel"]].tolist() == ["30", "85", "pregrado"]
    assert e.loc["mail_muestra_02", "fecha_cierre"] == "2026-12-07"
    assert e.loc["mail_muestra_03", "fecha_cierre"] == "2026-12-14"  # no la de apertura
    assert e.loc["mail_muestra_04", ["fecha_cierre", "papa_min"]].tolist() == ["2027-01-15", "4.0"]
    assert e.loc["mail_muestra_10", "formato"] == "boletin" and e.loc["mail_muestra_10", "fecha_cierre"] == ""
    assert e.loc["mail_muestra_11", "fecha_cierre"] == ""  # una sesión, no una convocatoria
    assert e.loc["hoja_muestra_12", ["papa_min", "semestre", "programas"]].tolist() == ["3.5", "6", "todos"]


# --- evaluación -----------------------------------------------------------------------------


def test_canonizar():
    assert canonizar("papa_min", "4.0") == canonizar("papa_min", "4") == "4"
    assert canonizar("avance_min", "30 %") == "30"
    assert canonizar("nivel", "posgrado;pregrado") == canonizar("nivel", "pregrado; posgrado")
    assert canonizar("nivel", "docentes") == canonizar("nivel", "docente")
    assert canonizar("semestre", "últimos semestres") == canonizar("semestre", "próximos a graduarse") == "ultimos"
    assert canonizar("semestre", "6 en adelante") == "6"
    assert canonizar("fecha_cierre", "2026-12-7") == "2026-12-07"
    assert canonizar("fecha_cierre", "NA") == ""
    assert canonizar("programas", "Estadística; Sistemas") == canonizar("programas", "sistemas, estadistica")


def test_evaluar_extraccion_distingue_error_de_abstencion():
    ext = pd.DataFrame(
        {"id": ["a", "b", "c", "d"], "formato": ["prosa", "prosa", "estructurado", "prosa"],
         "fecha_cierre": ["2026-12-07", "2026-12-09", "", "2026-12-01"]}
    )
    etiq = pd.DataFrame(
        {"id": ["a", "b", "c", "d"], "fecha_cierre": ["2026-12-07", "2026-12-10", "2026-12-20", "NA"]}
    )
    r = evaluar_extraccion(ext, etiq, campos=["fecha_cierre"])
    f = r["por_campo"].iloc[0]
    assert (f["exactas"], f["errores_seguros"], f["abstenciones"], f["falsos_positivos"]) == (1, 1, 1, 1)
    pf = r["fecha_por_formato"].set_index("formato")
    assert pf.loc["estructurado", "abstenciones"] == 1 and pf.loc["prosa", "errores_seguros"] == 1


def test_main_mide_solo_entrenamiento_por_defecto(tmp_path, capsys):
    from sibe.extract import main

    (tmp_path / "labels").mkdir()
    pd.DataFrame(
        [{"id": "a", "fuente": "correo_x", "fecha_publicacion": "2026-11-26", "asunto": "Beca", "texto_limpio": "Postulaciones hasta el 7 de diciembre. " * 3, "urls": "[]"},
         {"id": "b", "fuente": "correo_x", "fecha_publicacion": "2026-11-26", "asunto": "Beca", "texto_limpio": "Postulaciones hasta el 8 de diciembre. " * 3, "urls": "[]"}]
    ).to_csv(tmp_path / "corpus.csv", index=False)
    pd.DataFrame({"id": ["a", "b"], "particion": ["entrenamiento", "prueba"]}).to_csv(tmp_path / "splits.csv", index=False)
    (tmp_path / "labels" / "campos_ana.csv").write_text(
        "id,fecha_cierre,nivel,programas,avance_min,avance_max,papa_min,semestre,tipo_oportunidad,requisitos_en_cuerpo,nota\n"
        "a,2026-12-07,NA,NA,NA,NA,NA,NA,NA,NA,\nb,2026-12-08,NA,NA,NA,NA,NA,NA,NA,NA,\n", encoding="utf-8")
    args = ["--corpus", str(tmp_path / "corpus.csv"), "--salida", str(tmp_path / "ext.csv"),
            "--etiquetas", str(tmp_path / "labels"), "--splits", str(tmp_path / "splits.csv")]
    main(args)
    out = capsys.readouterr().out
    assert "entrenamiento (1 filas" in out and "PRUEBA" not in out
    main(args + ["--incluir-prueba"])
    assert "PRUEBA" in capsys.readouterr().out


@pytest.mark.parametrize(
    "texto,esperado",
    [
        ("Fechas de inscripción: del 26 de noviembre al 4 de diciembre de 2026. Publicación de resultados: 9 de diciembre.", "2026-12-04"),
        ("Las inscripciones estarán abiertas hasta el viernes 5 de diciembre de 2026 a las 11:59 p.m.", "2026-12-05"),
        ("Cierre: 05-12-2026", "2026-12-05"),
        ("Plazo máximo de postulación: 5 de diciembre", "2026-12-05"),
        ("Fecha límite de inscripción para estudiantes: 30/12/2026; Fecha límite ORI: 20/12/2026", None),
        ("Apertura 26 de noviembre y cierre 5 de diciembre", "2026-12-05"),
        ("La convocatoria 2026-0066 cierra el 5 de diciembre de 2026.", "2026-12-05"),
        ("Nos vemos el 3 de diciembre en el auditorio.", None),
        ("Los resultados se publicarán el 10 de diciembre. Inscripciones hasta el 4 de diciembre.", "2026-12-04"),
        ("Taller informativo el 2 de diciembre. Cierre de postulaciones: 6 de diciembre.", "2026-12-06"),
    ],
)
def test_fecha_casos_realistas(texto, esperado):
    assert cierre(texto) == esperado


def test_listar_errores_separa_error_seguro_y_falso_positivo():
    from sibe.extract import listar_errores

    cmp = pd.DataFrame({"pred_nivel": ["posgrado", "pregrado", "", "pregrado"], "real_nivel": ["pregrado", "pregrado", "pregrado", ""],
                        "formato": ["prosa", "prosa", "prosa", "estructurado"]}, index=["a", "b", "c", "d"])
    corpus = pd.DataFrame({"id": ["a", "b", "c", "d"], "asunto": ["A", "B", "C", "D"]})
    txt = listar_errores(cmp, corpus, ["nivel", "papa"])
    assert "nivel: 1 errores seguros, 1 falsos positivos" in txt and "a: 'posgrado' | 'pregrado'" in txt and "d: 'pregrado'" in txt
    assert "papa: campo desconocido" in txt and "b:" not in txt and "c:" not in txt


def test_nivel_auxiliares_docentes_no_es_docente():
    from sibe.extract import extraer_nivel

    h = extraer_nivel("Convocatorias abiertas | Becas Auxiliares Docentes 2026-2", "Dirigida a estudiantes de posgrado.")
    assert h is not None and h.valor == "posgrado"
    assert extraer_nivel("Becas asistentes docentes", "Para estudiantes de maestría") .valor == "posgrado"


def test_nivel_docentes_solo_con_frase_de_destinatario():
    from sibe.extract import extraer_nivel

    assert extraer_nivel("Concurso profesoral", "¿Quieres ser profesor de la UNAL? Conoce el concurso.") is None
    assert extraer_nivel("Convocatoria Editorial", "Dirigidas a docentes de planta.").valor == "docentes"
    assert extraer_nivel("Convocatoria", "Se invita a profesores de planta y ocasionales").valor == "docentes"


def test_nivel_los_tres_juntos_es_todos():
    from sibe.extract import extraer_nivel

    h = extraer_nivel("Representantes", "Postúlate como representante estudiantil de pregrado o posgrado, docente o del personal administrativo; los docentes también")
    assert h.valor == "todos"
    assert extraer_nivel("Admisión", "Para pregrado y posgrado").valor == "pregrado;posgrado"
    assert extraer_nivel("Nada", "Sin niveles") is None


def test_tipo_otro_por_asunto_y_cuerpo_necesita_dos_menciones():
    from sibe.extract import extraer_tipo_oportunidad as t

    assert t("Charla virtual sobre movilidad", "").valor == "otro"
    assert t("Doble titulación con universidad X", "movilidad").valor == "otro"
    assert t("Convocatoria", "Hay una beca para ti.") is None
    assert t("Convocatoria", "beca de apoyo; la beca cubre matrícula").valor == "beca_credito"
    assert t("Pasantías 2027", "").valor == "pasantia"
