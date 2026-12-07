from datetime import date

import numpy as np
import pandas as pd
import pytest

from sibe.pares import (
    COLUMNAS_NUMERICAS,
    aplicar_campos,
    construir_pares,
    dias_al_cierre,
    etiquetar_pares,
    rasgos_interes,
    rasgos_tiempo,
    unir_particion,
)

REF = date(2026, 12, 1)

PERFILES = pd.DataFrame(
    [
        {"perfil_id": "R1", "sede": "Bogota", "nivel": "pregrado", "programa": "Ingenieria de Sistemas y Computacion",
         "semestre": 7, "avance_pct": 70, "papa": 4.6, "semestres_para_graduarse": 3,
         "tipos_de_interes": "pasantia|auxiliar", "areas_tematicas": "datos|inteligencia_artificial",
         "modalidad_preferida": "remoto", "necesita_remuneracion": "si"},
        {"perfil_id": "S1", "sede": "Medellin", "nivel": "pregrado", "programa": "Ingenieria Civil",
         "semestre": 2, "avance_pct": 15, "papa": 3.2, "semestres_para_graduarse": 8},
    ]
)


def conv(**kw):
    base = {"id": "c1", "grupo_dup": "dup_a", "asunto": "Pasantía en datos", "texto_limpio": "Trabajo con analisis de datos e inteligencia artificial.",
            "fecha_cierre": "", "nivel": "", "programas": "", "avance_min": "", "avance_max": "", "papa_min": "",
            "semestre": "", "tipo_oportunidad": "", "modalidad": "", "apoyo_economico": ""}
    base.update(kw)
    return base


def test_dias_al_cierre_usa_la_fecha_pasada_y_no_la_de_hoy():
    c = conv(fecha_cierre="2026-12-11")
    assert dias_al_cierre(c, date(2026, 12, 1)) == 10
    assert dias_al_cierre(c, date(2026, 12, 11)) == 0
    assert dias_al_cierre(c, date(2026, 12, 12)) == -1
    assert np.isnan(dias_al_cierre(conv(), REF))


def test_rasgos_tiempo_tres_casos():
    assert rasgos_tiempo(conv(), REF) == {"sin_fecha_cierre": 1.0, "ya_cerrada": 0.0, "dias_al_cierre_norm": 0.0}
    assert rasgos_tiempo(conv(fecha_cierre="2026-11-30"), REF)["ya_cerrada"] == 1.0
    hoy = rasgos_tiempo(conv(fecha_cierre="2026-12-01"), REF)["dias_al_cierre_norm"]
    lejos = rasgos_tiempo(conv(fecha_cierre="2027-06-01"), REF)["dias_al_cierre_norm"]
    cerca = rasgos_tiempo(conv(fecha_cierre="2026-12-16"), REF)["dias_al_cierre_norm"]
    assert hoy == 1.0 and lejos == 0.0 and 0 < cerca < 1


def test_pares_producto_cruz_y_columnas():
    cs = pd.DataFrame([conv(id="c1"), conv(id="c2", grupo_dup="dup_b")])
    p = construir_pares(PERFILES, cs, REF)
    assert len(p) == 4
    assert set(p["perfil_id"]) == {"R1", "S1"}
    assert list(p.columns)[4:] == COLUMNAS_NUMERICAS
    assert not p[COLUMNAS_NUMERICAS].isna().any().any()


def test_elegibilidad_se_traduce_a_columnas():
    cs = pd.DataFrame([conv(papa_min="4.0", avance_min="50")])
    p = construir_pares(PERFILES, cs, REF).set_index("perfil_id")
    assert p.loc["R1", "papa_ok"] == 1 and p.loc["R1", "avance_ok"] == 1 and p.loc["R1", "elig_cumple"] == 1
    assert p.loc["S1", "papa_falla"] == 1 and p.loc["S1", "avance_falla"] == 1 and p.loc["S1", "elig_no_cumple"] == 1
    assert p.loc["S1", "papa_ok"] == 0


def test_desconocido_no_es_ok_ni_falla():
    perfil = PERFILES[PERFILES.perfil_id == "S1"].copy()
    perfil["papa"] = np.nan
    p = construir_pares(perfil, pd.DataFrame([conv(papa_min="4.0")]), REF)
    assert p.loc[0, "papa_ok"] == 0 and p.loc[0, "papa_falla"] == 0 and p.loc[0, "n_desconocidos"] >= 1


def test_intereses_solo_para_perfiles_que_los_tienen():
    c = conv(tipo_oportunidad="pasantia", modalidad="Remoto", apoyo_economico="Sí, 1 SMMLV")
    real = rasgos_interes(PERFILES.iloc[0].to_dict(), c)
    assert real["perfil_con_intereses"] == 1
    assert real["tipo_en_intereses"] == 1 and real["modalidad_coincide"] == 1
    assert real["remunerada_y_la_necesita"] == 1 and real["sin_apoyo_y_lo_necesita"] == 0
    assert real["areas_coinciden"] == pytest.approx(2 / 3)
    sintetico = rasgos_interes(PERFILES.iloc[1].to_dict(), c)
    assert all(v == 0 for v in sintetico.values())


def test_sin_apoyo_y_lo_necesita():
    r = rasgos_interes(PERFILES.iloc[0].to_dict(), conv(apoyo_economico="No"))
    assert r["sin_apoyo_y_lo_necesita"] == 1 and r["remunerada_y_la_necesita"] == 0
    r = rasgos_interes(PERFILES.iloc[0].to_dict(), conv(apoyo_economico=""))
    assert r["sin_apoyo_y_lo_necesita"] == 0 and r["remunerada_y_la_necesita"] == 0  # no se sabe


def test_fecha_referencia_obligatoria_y_tipada():
    with pytest.raises(TypeError):
        construir_pares(PERFILES, pd.DataFrame([conv()]), "2026-12-01")


def test_perfil_id_repetido_falla():
    with pytest.raises(ValueError):
        construir_pares(pd.concat([PERFILES, PERFILES]), pd.DataFrame([conv()]), REF)


def test_aplicar_campos_llena_vacios_sin_pisar():
    corpus = pd.DataFrame([conv(id="a", fecha_cierre="2026-12-20"), conv(id="b")])
    campos = pd.DataFrame(
        [{"id": "a", "fecha_cierre": "2027-01-01", "papa_min": "4.0"},
         {"id": "b", "fecha_cierre": "2026-12-30", "papa_min": ""},
         {"id": "b", "fecha_cierre": "2026-12-31", "papa_min": "3.8"}]
    )
    out = aplicar_campos(corpus, campos).set_index("id")
    assert out.loc["a", "fecha_cierre"] == "2026-12-20"  # no se pisa
    assert out.loc["a", "papa_min"] == "4.0"
    assert out.loc["b", "fecha_cierre"] == "2026-12-30"  # primera con valor
    assert out.loc["b", "papa_min"] == "3.8"


def test_etiquetar_pares_y_duplicados():
    p = construir_pares(PERFILES, pd.DataFrame([conv(id="c1"), conv(id="c2")]), REF)
    rel = pd.DataFrame([{"perfil_id": "R1", "id": "c1", "elegible": "si", "interesa": "si"}])
    out = etiquetar_pares(p, rel)
    fila = out[(out.perfil_id == "R1") & (out.id == "c1")].iloc[0]
    assert fila["elegible"] == "si" and fila["interesa"] == "si"
    assert out["elegible"].isna().sum() == 3
    with pytest.raises(ValueError):
        etiquetar_pares(p, pd.concat([rel, rel]))


def test_unir_particion_exige_todos_los_ids():
    p = construir_pares(PERFILES, pd.DataFrame([conv(id="c1"), conv(id="c2")]), REF)
    sp = pd.DataFrame({"id": ["c1", "c2"], "particion": ["entrenamiento", "prueba"]})
    out = unir_particion(p, sp)
    assert set(out.loc[out.id == "c2", "particion"]) == {"prueba"}
    with pytest.raises(ValueError):
        unir_particion(p, sp.iloc[:1])


# --- fecha de referencia = fecha de publicación ---------------------------------------


def test_modo_publicacion_usa_la_fecha_de_cada_convocatoria():
    from sibe.pares import FECHA_PUBLICACION

    cs = pd.DataFrame(
        [conv(id="a", fecha_publicacion="2026-11-20", fecha_cierre="2026-11-25"),
         conv(id="b", fecha_publicacion="2026-12-04", fecha_cierre="2026-11-25")]
    )
    p = construir_pares(PERFILES, cs, FECHA_PUBLICACION).query("perfil_id == 'R1'").set_index("id")
    assert p.loc["a", "fecha_ref"] == "2026-11-20" and p.loc["a", "ya_cerrada"] == 0  # faltaban 5 días
    assert p.loc["b", "fecha_ref"] == "2026-12-04" and p.loc["b", "ya_cerrada"] == 1  # ya había cerrado


def test_modo_publicacion_sin_fecha_exige_respaldo():
    from sibe.pares import FECHA_PUBLICACION

    cs = pd.DataFrame([conv(id="h", fecha_publicacion="", fecha_cierre="2026-12-10")])
    with pytest.raises(ValueError, match="fecha_respaldo"):
        construir_pares(PERFILES, cs, FECHA_PUBLICACION)
    p = construir_pares(PERFILES, cs, FECHA_PUBLICACION, fecha_respaldo=date(2026, 12, 1))
    assert set(p["fecha_ref"]) == {"2026-12-01"}


def test_aplicar_campos_trae_requisitos_en_cuerpo():
    corpus = pd.DataFrame([conv(id="a")])
    campos = pd.DataFrame([{"id": "a", "requisitos_en_cuerpo": "solo_enlace", "nota": "x"}])
    out = aplicar_campos(corpus, campos)
    assert out.loc[0, "requisitos_en_cuerpo"] == "solo_enlace" and "nota" not in out.columns
    # y eso vuelve «no se sabe» a una convocatoria sin otros requisitos
    p = construir_pares(PERFILES, out, REF)
    assert p["elig_cumple"].sum() == 0


def test_main_genera_pares_csv(tmp_path):
    from sibe.pares import main

    (tmp_path / "labels").mkdir()
    (tmp_path / "profiles").mkdir()
    pd.DataFrame([conv(id="c1", fecha_publicacion="2026-11-20", fecha_cierre="2026-12-05"),
                  conv(id="c2", fecha_publicacion="", fecha_cierre="")]).to_csv(tmp_path / "corpus.csv", index=False)
    PERFILES.astype(str).replace("nan", "").to_csv(tmp_path / "profiles" / "perfiles.csv", index=False)
    pd.DataFrame({"id": ["c1", "c2"], "particion": ["entrenamiento", "prueba"]}).to_csv(tmp_path / "splits.csv", index=False)
    (tmp_path / "labels" / "relevancia_R1.csv").write_text(
        "id,elegible,interesa,nota\nc1,si,si,\n", encoding="utf-8"
    )
    (tmp_path / "labels" / "campos_ana.csv").write_text(
        "id,fecha_cierre,nivel,programas,avance_min,avance_max,papa_min,semestre,tipo_oportunidad,requisitos_en_cuerpo,nota\n"
        "c2,2026-12-15,,,,,,,pasantia,si,\n", encoding="utf-8"
    )
    salida = tmp_path / "out" / "pares.csv"
    main(["--corpus", str(tmp_path / "corpus.csv"), "--perfiles", str(tmp_path / "profiles"),
          "--etiquetas", str(tmp_path / "labels"), "--splits", str(tmp_path / "splits.csv"),
          "--salida", str(salida), "--fecha-respaldo", "2026-12-01"])
    out = pd.read_csv(salida, dtype=str)
    assert len(out) == 4 and set(out["particion"]) == {"entrenamiento", "prueba"}
    r1c1 = out[(out.perfil_id == "R1") & (out.id == "c1")].iloc[0]
    assert r1c1["elegible"] == "si" and r1c1["interesa"] == "si"
    assert out["elegible"].notna().sum() == 1
    # el campo etiquetado de c2 llegó a las reglas/rasgos de tiempo (cierra el 15 con respaldo 1-dic)
    c2 = out[(out.perfil_id == "R1") & (out.id == "c2")].iloc[0]
    assert c2["sin_fecha_cierre"] == "0.0" and c2["fecha_ref"] == "2026-12-01"
