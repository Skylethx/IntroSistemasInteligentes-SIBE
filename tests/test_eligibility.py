"""Pruebas de las reglas de elegibilidad, con casos tomados de convocatorias reales de UNAL
(los ejemplos que pegó el equipo) y los perfiles sintéticos S1-S8."""

import pandas as pd
import pytest

from sibe.eligibility import (
    CUMPLE,
    NO_CUMPLE,
    NO_SE_SABE,
    evaluar_elegibilidad,
    evaluar_pares,
    sedes_de_convocatoria,
)

# Perfiles tal como están en data/profiles/perfiles_sinteticos.csv (sin tildes).
PERFILES = {
    "S1": dict(perfil_id="S1", sede="Bogota", nivel="pregrado", programa="Ingenieria de Sistemas y Computacion",
               area_conocimiento="Ingenieria y Tecnologia", semestre="3", avance_pct="25.0", papa="3.6",
               semestres_para_graduarse="7"),
    "S2": dict(perfil_id="S2", sede="Bogota", nivel="pregrado", programa="Diseño Grafico",
               area_conocimiento="Artes y Diseño", semestre="6", avance_pct="55.0", papa="4.0",
               semestres_para_graduarse="4"),
    "S3": dict(perfil_id="S3", sede="Bogota", nivel="pregrado", programa="Enfermeria",
               area_conocimiento="Ciencias de la Salud", semestre="8", avance_pct="80.0", papa="4.3",
               semestres_para_graduarse="2"),
    "S4": dict(perfil_id="S4", sede="Bogota", nivel="pregrado", programa="Estadistica",
               area_conocimiento="Ciencias Exactas y Naturales", semestre="9", avance_pct="92.0", papa="4.5",
               semestres_para_graduarse="1"),
    "S5": dict(perfil_id="S5", sede="Bogota", nivel="pregrado", programa="Ingenieria Industrial",
               area_conocimiento="Ingenieria y Tecnologia", semestre="5", avance_pct="50.0", papa="3.2",
               semestres_para_graduarse="5"),
    "S6": dict(perfil_id="S6", sede="Bogota", nivel="posgrado",
               programa="Maestria en Ingenieria - Ingenieria de Sistemas y Computacion",
               area_conocimiento="Ingenieria y Tecnologia", semestre="2", avance_pct="40.0", papa="4.4",
               semestres_para_graduarse="2"),
    "S7": dict(perfil_id="S7", sede="Medellin", nivel="pregrado", programa="Ingenieria Mecanica",
               area_conocimiento="Ingenieria y Tecnologia", semestre="6", avance_pct="60.0", papa="4.1",
               semestres_para_graduarse="4"),
    "S8": dict(perfil_id="S8", sede="Bogota", nivel="pregrado", programa="Antropologia",
               area_conocimiento="Ciencias Humanas y Sociales", semestre="7", avance_pct="70.0", papa="4.2",
               semestres_para_graduarse="3"),
}


def estado(pid, conv):
    return evaluar_elegibilidad(PERFILES[pid], conv).estado


# --- Estudiante auxiliar de Admisiones: avance entre 30 % y 85 %, Sede Bogotá ---------

AUXILIAR = dict(
    id="mail_aux",
    asunto="Convocatorias de Estudiante Auxiliar",
    texto_limpio="Estimados estudiantes de pregrado Sede Bogotá: la Dirección Nacional de Admisiones...",
    nivel="pregrado",
    avance_min="30",
    avance_max="85",
)


def test_auxiliar_avance_en_rango():
    assert estado("S5", AUXILIAR) == CUMPLE  # 50 %


def test_auxiliar_avance_por_debajo():
    assert estado("S1", AUXILIAR) == NO_CUMPLE  # 25 %


def test_auxiliar_avance_por_encima():
    assert estado("S4", AUXILIAR) == NO_CUMPLE  # 92 %


def test_auxiliar_otra_sede_no_cumple():
    res = evaluar_elegibilidad(PERFILES["S7"], AUXILIAR)  # Medellín
    assert res.estado == NO_CUMPLE
    assert any(r.campo == "sede" and r.resultado == "falla" for r in res.razones)


def test_avance_borde_es_inclusivo():
    perfil = dict(PERFILES["S5"], avance_pct="30")
    assert evaluar_elegibilidad(perfil, AUXILIAR).estado == CUMPLE


# --- Beca de asistente docente: solo posgrado ------------------------------------------

ASISTENTE = dict(id="mail_asist", asunto="Beca Asistente Docente 2027-1S", nivel="posgrado")


def test_solo_posgrado():
    assert estado("S6", ASISTENTE) == CUMPLE
    assert estado("S1", ASISTENTE) == NO_CUMPLE


# --- Pasantía Casaluker: lista de programas con sede entre paréntesis -------------------

CASALUKER = dict(
    id="sheet_cas",
    programas=(
        "Administración de Empresas (Bogotá), Antropología (Bogotá), Ciencias de la Computación (Bogotá), "
        "Estadística (Bogotá), Ingeniería de Sistemas y Computación (Bogotá), Ingeniería Industrial (Bogotá)"
    ),
    nivel="pregrado",
)


@pytest.mark.parametrize(
    "pid,esperado",
    [("S1", CUMPLE), ("S5", CUMPLE), ("S8", CUMPLE), ("S4", CUMPLE), ("S2", NO_CUMPLE), ("S3", NO_CUMPLE), ("S7", NO_CUMPLE)],
)
def test_lista_de_programas(pid, esperado):
    assert estado(pid, CASALUKER) == esperado


def test_programa_correcto_pero_otra_sede():
    conv = dict(programas="Ingeniería Mecánica (Bogotá)")
    res = evaluar_elegibilidad(PERFILES["S7"], conv)  # Mecánica, pero en Medellín
    assert res.estado == NO_CUMPLE
    assert "otras sedes" in res.razones[0].detalle


def test_programa_con_nombre_incompleto_en_el_perfil():
    # El perfil real R1 dice «Ingenieria de Sistemas» (sin «y Computacion»).
    perfil = dict(PERFILES["S1"], programa="Ingenieria de Sistemas")
    assert evaluar_elegibilidad(perfil, CASALUKER).estado == CUMPLE


# --- Erasmus de enfermería (DRE): nivel «Pregrado/Posgrado» y programa --------------------

ERASMUS = dict(id="mail_eras", nivel="Pregrado/Posgrado", programas="Enfermería")


def test_erasmus_enfermeria():
    assert estado("S3", ERASMUS) == CUMPLE
    assert estado("S1", ERASMUS) == NO_CUMPLE


def test_nivel_con_varios_valores():
    assert estado("S6", ERASMUS) == NO_CUMPLE  # el nivel sí encaja, pero el programa no
    # Con solo el nivel como requisito, un posgrado y un pregrado cumplen.
    assert estado("S6", dict(nivel="Pregrado/Posgrado")) == CUMPLE
    assert estado("S1", dict(nivel="Pregrado/Posgrado")) == CUMPLE


# --- Texto libre y «todos» ---------------------------------------------------------------


def test_todos_los_programas_corto_es_ok():
    conv = dict(programas="Todos los programas", nivel="pregrado")
    assert estado("S2", conv) == CUMPLE


def test_texto_libre_de_la_dre_no_se_sabe():
    conv = dict(
        programas="Todas las áreas comunes y conforme a lo establecido en el respectivo convenio de movilidad académica.",
        nivel="Pregrado/Posgrado",
    )
    assert estado("S1", conv) == NO_SE_SABE


# --- PAPA y semestre ---------------------------------------------------------------------


def test_papa_minimo():
    conv = dict(papa_min="4.0", nivel="pregrado")
    assert estado("S5", conv) == NO_CUMPLE  # 3.2
    assert estado("S2", conv) == CUMPLE  # 4.0 exacto


def test_papa_con_coma_decimal():
    conv = dict(papa_min="3,5", nivel="pregrado")
    assert estado("S1", conv) == CUMPLE  # 3.6


def test_ultimos_semestres():
    conv = dict(semestre="últimos semestres", nivel="pregrado")
    assert estado("S4", conv) == CUMPLE  # falta 1
    assert estado("S1", conv) == NO_CUMPLE  # faltan 7


def test_semestre_numerico_es_minimo():
    conv = dict(semestre="9", nivel="pregrado")
    assert estado("S4", conv) == CUMPLE
    assert estado("S8", conv) == NO_CUMPLE


# --- «No se sabe» ------------------------------------------------------------------------


def test_sin_requisitos_conocidos_no_se_sabe():
    res = evaluar_elegibilidad(PERFILES["S1"], dict(id="x", asunto="Convocatoria", texto_limpio="Mira el enlace"))
    assert res.estado == NO_SE_SABE


def test_sin_requisitos_pero_texto_completo_cumple():
    conv = dict(id="x", requisitos_en_cuerpo="si")
    assert evaluar_elegibilidad(PERFILES["S1"], conv).estado == CUMPLE


def test_solo_enlace_impide_cumple():
    conv = dict(nivel="pregrado", requisitos_en_cuerpo="solo_enlace")
    assert estado("S1", conv) == NO_SE_SABE


def test_falla_domina_sobre_solo_enlace():
    conv = dict(nivel="posgrado", requisitos_en_cuerpo="solo_enlace")
    assert estado("S1", conv) == NO_CUMPLE


def test_dato_faltante_del_perfil_no_se_sabe():
    perfil = dict(PERFILES["S1"], papa="")
    assert evaluar_elegibilidad(perfil, dict(papa_min="4.0")).estado == NO_SE_SABE


def test_valores_na_de_pandas():
    conv = dict(nivel="pregrado", avance_min=float("nan"), papa_min="NA", programas=None)
    assert estado("S1", conv) == CUMPLE


# --- Sede, privacidad y tabla ------------------------------------------------------------


def test_sede_se_detecta_en_el_texto():
    conv = dict(asunto="Convocatoria", texto_limpio="Estudiantes de la Sede de La Paz")
    assert sedes_de_convocatoria(conv) == {"de la paz"}


def test_sede_en_la_firma_lejana_no_cuenta():
    conv = dict(asunto="x", texto_limpio="a" * 900 + " Sede Bogotá")
    assert sedes_de_convocatoria(conv) == set()


def test_detalle_no_filtra_datos_del_perfil():
    conv = dict(papa_min="4.0", avance_min="30", nivel="pregrado")
    res = evaluar_elegibilidad(PERFILES["S5"], conv)  # PAPA 3.2, avance 50
    for r in res.razones:
        assert "3.2" not in r.detalle
        assert "50" not in r.detalle
    assert any("3.2" in r.interno for r in res.razones)  # el interno sí lleva datos del perfil
    assert "interno" not in res.a_dict()["razones"][0]
    assert "interno" in res.a_dict(interno=True)["razones"][0]


def test_evaluar_pares_forma_y_conteo():
    perfiles = pd.DataFrame([PERFILES["S1"], PERFILES["S6"]])
    convs = pd.DataFrame([ASISTENTE, CASALUKER])
    out = evaluar_pares(perfiles, convs)
    assert list(out.columns) == ["perfil_id", "id", "elegibilidad_pred", "razones"]
    assert len(out) == 4
    fila = out[(out.perfil_id == "S6") & (out.id == "mail_asist")].iloc[0]
    assert fila.elegibilidad_pred == CUMPLE


def test_pasantia_exige_aval_de_practicas():
    from sibe.eligibility import evaluar_elegibilidad

    conv = {"tipo_oportunidad": "pasantia", "requisitos_en_cuerpo": "si"}
    con = evaluar_elegibilidad({"avalado_practicas": "si"}, conv)
    sin = evaluar_elegibilidad({"avalado_practicas": "no"}, conv)
    vacio = evaluar_elegibilidad({}, conv)
    assert con.estado == "cumple" and sin.estado == "no_cumple" and vacio.estado == "no_se_sabe"
    assert [r.campo for r in sin.razones] == ["practicas"] and "no se cumple" in sin.razones[0].detalle
    # solo aplica a pasantías
    assert evaluar_elegibilidad({"avalado_practicas": "no"}, {"tipo_oportunidad": "auxiliar", "requisitos_en_cuerpo": "si"}).estado == "cumple"
    # el detalle (que puede ir al LLM) no lleva datos del perfil
    assert "avalado=" not in sin.razones[0].detalle


def test_sede_compatible_sola_no_basta_para_cumplir():
    conv = dict(asunto="Sede Bogotá: convocatoria", texto_limpio="Sede Bogotá. Convocatoria docente.", requisitos_en_cuerpo="")
    res = evaluar_elegibilidad(PERFILES["S1"], conv)  # S1 es de Bogotá
    assert res.estado == NO_SE_SABE


def test_sede_otra_sigue_siendo_no_cumple_y_con_requisitos_cumple():
    conv = dict(asunto="Sede Bogotá: convocatoria", texto_limpio="Sede Bogotá. Convocatoria.", requisitos_en_cuerpo="si")
    assert evaluar_elegibilidad(PERFILES["S7"], conv).estado == NO_CUMPLE
    assert evaluar_elegibilidad(PERFILES["S1"], conv).estado == CUMPLE


def test_ultimos_semestres_incluye_faltar_tres():
    conv = dict(asunto="Pasantías", texto_limpio="", semestre="últimos semestres", requisitos_en_cuerpo="si")
    assert evaluar_elegibilidad(dict(PERFILES["S1"], semestres_para_graduarse="3"), conv).estado == CUMPLE
    assert evaluar_elegibilidad(dict(PERFILES["S1"], semestres_para_graduarse="4"), conv).estado == NO_CUMPLE
