import numpy as np
import pandas as pd
import pytest

from sibe.ingest.exportar_etiquetas import exportar_hoja, leer_hoja, main as exportar_main
from sibe.ingest.preparar_fase2 import construir_lotes, main as fase2_main
from sibe.labels import cargar_campos, cargar_relevancia, cargar_tipo, resumen_calibracion

CAMPOS = ["fecha_cierre", "nivel", "programas", "avance_min", "avance_max", "papa_min", "semestre", "tipo_oportunidad", "requisitos_en_cuerpo", "nota"]


def hoja_calibracion(tipos, campos_abierta=None):
    """Imita sheet_1_calibracion_30.csv ya diligenciada: texto + A + B en un solo archivo."""
    filas = []
    for i, t in enumerate(tipos):
        f = {"id": f"m{i}", "muestra": "calibracion", "grupo_dup": f"dup_{i}", "texto_limpio": "TEXTO PRIVADO DEL CORREO", "tipo": t}
        f.update({c: "" for c in CAMPOS})
        if t == "convocatoria_abierta":
            f.update(campos_abierta or {"fecha_cierre": "2026-12-07", "nivel": "pregrado", "programas": "NA", "avance_min": "NA",
                                        "avance_max": "NA", "papa_min": "NA", "semestre": "NA", "tipo_oportunidad": "auxiliar",
                                        "requisitos_en_cuerpo": "si"})
        filas.append(f)
    return pd.DataFrame(filas)


# --- exportar_etiquetas -----------------------------------------------------------------------


def test_calibracion_produce_tipo_y_campos_sin_texto(tmp_path):
    df = hoja_calibracion(["convocatoria_abierta", "evento", "convocatoria_abierta", "resultado"])
    msgs = exportar_hoja(df, "ana", tmp_path)
    tipo = pd.read_csv(tmp_path / "tipo_ana.csv", dtype=str, keep_default_na=False)
    campos = pd.read_csv(tmp_path / "campos_ana.csv", dtype=str, keep_default_na=False)
    assert list(tipo.columns) == ["id", "muestra", "tipo", "nota"] and len(tipo) == 4
    assert list(campos["id"]) == ["m0", "m2"]  # solo las abiertas
    assert "TEXTO PRIVADO" not in (tmp_path / "tipo_ana.csv").read_text() + (tmp_path / "campos_ana.csv").read_text()
    assert any("campos_ana.csv" in m for m in msgs)
    assert cargar_tipo(tmp_path)[1] == [] and cargar_campos(tmp_path)[1] == []


def test_filas_sin_etiquetar_quedan_pendientes(tmp_path):
    df = hoja_calibracion(["convocatoria_abierta", "", "evento"])
    msgs = exportar_hoja(df, "ana", tmp_path)
    assert len(pd.read_csv(tmp_path / "tipo_ana.csv")) == 2 and any("sin tipo" in m for m in msgs)


def test_exportar_dos_veces_actualiza_y_no_duplica(tmp_path):
    exportar_hoja(hoja_calibracion(["otro", "evento"]), "ana", tmp_path)
    corregida = hoja_calibracion(["boletin", "evento"])  # cambió de opinión sobre m0
    exportar_hoja(corregida, "ana", tmp_path)
    t = pd.read_csv(tmp_path / "tipo_ana.csv", dtype=str).set_index("id")
    assert len(t) == 2 and t.loc["m0", "tipo"] == "boletin"
    # y se puede agregar otra tanda (las 220) al mismo archivo
    otra = pd.DataFrame({"asignado_a": ["integrante_1"], "id": ["x1"], "muestra": ["filtrada"], "tipo": ["otro"], "nota": [""]})
    exportar_hoja(otra, "ana", tmp_path, asignado="integrante_1")
    assert len(pd.read_csv(tmp_path / "tipo_ana.csv")) == 3


def test_asignado_a_filtra_las_filas_de_cada_quien(tmp_path):
    df = pd.DataFrame({"asignado_a": ["integrante_1", "integrante_2", "integrante_1"], "id": ["a", "b", "c"],
                       "muestra": "filtrada", "tipo": ["otro", "evento", "otro"], "nota": ""})
    exportar_hoja(df, "ana", tmp_path, asignado="integrante_1")
    assert list(pd.read_csv(tmp_path / "tipo_ana.csv")["id"]) == ["a", "c"]


def test_hoja_de_campos_de_abiertas(tmp_path):
    df = pd.DataFrame([{"id": "m1", "asunto": "x", **{c: "" for c in CAMPOS}, "fecha_cierre": "2026-12-07", "requisitos_en_cuerpo": "si"},
                       {"id": "m2", "asunto": "y", **{c: "" for c in CAMPOS}}])
    msgs = exportar_hoja(df, "juan", tmp_path)
    c = pd.read_csv(tmp_path / "campos_juan.csv", dtype=str, keep_default_na=False)
    assert list(c["id"]) == ["m1"] and any("sin campos" in m for m in msgs) and any("AVISO" in m for m in msgs)


def test_relevancia_real_y_sintetico(tmp_path):
    real = pd.DataFrame({"perfil_id": "R2", "id": ["a", "b", "c"], "texto_limpio": "SECRETO", "elegible": ["si", "no", ""],
                         "interesa": ["si", "no", ""], "nota": ""})
    exportar_hoja(real, "ana", tmp_path)
    r = pd.read_csv(tmp_path / "relevancia_R2.csv", dtype=str, keep_default_na=False)
    assert list(r["id"]) == ["a", "b"] and set(r["etiquetador"]) == {"ana"} and "texto_limpio" not in r.columns
    sint = pd.DataFrame({"perfil_id": "S3", "asignado_a": "integrante_1", "id": ["a"], "elegible": ["no_se_sabe"], "interesa": ["si"], "nota": ""})
    msgs = exportar_hoja(sint, "ana", tmp_path)
    assert pd.read_csv(tmp_path / "relevancia_S3.csv", dtype=str, keep_default_na=False).loc[0, "interesa"] == "" and any("AVISO" in m for m in msgs)
    assert cargar_relevancia(tmp_path)[1] == []


def test_hoja_de_relevancia_sin_perfil_exige_perfil(tmp_path):
    df = pd.DataFrame({"id": ["a"], "elegible": ["si"], "interesa": ["si"], "nota": ""})
    with pytest.raises(ValueError, match="--perfil"):
        exportar_hoja(df, "ana", tmp_path)
    exportar_hoja(df, "ana", tmp_path, perfil="r1")
    assert (tmp_path / "relevancia_R1.csv").exists()
    with pytest.raises(ValueError, match="no coincide"):
        exportar_hoja(df.assign(perfil_id="R2"), "ana", tmp_path, perfil="R1")


def test_hoja_irreconocible():
    with pytest.raises(ValueError, match="No reconozco"):
        exportar_hoja(pd.DataFrame({"id": ["a"], "asunto": ["x"]}), "ana", "/tmp/no")


def test_nivel_docentes_es_valido(tmp_path):
    df = hoja_calibracion(["convocatoria_abierta"], {"fecha_cierre": "NA", "nivel": "docentes;posgrado", "programas": "NA", "avance_min": "NA",
                                                      "avance_max": "NA", "papa_min": "NA", "semestre": "NA", "tipo_oportunidad": "otro",
                                                      "requisitos_en_cuerpo": "si"})
    exportar_hoja(df, "ana", tmp_path)
    assert cargar_campos(tmp_path)[1] == []


def test_cli_exportar_y_resumen_de_calibracion(tmp_path, capsys):
    tipos = {"ana": ["convocatoria_abierta", "evento", "otro", "convocatoria_abierta"],
             "juan": ["convocatoria_abierta", "otro", "otro", "convocatoria_abierta"],
             "luis": ["convocatoria_abierta", "evento", "otro", "convocatoria_cerrada"]}
    labels = tmp_path / "labels"
    for quien, t in tipos.items():
        hoja = tmp_path / f"{quien}.csv"
        hoja_calibracion(t).to_csv(hoja, index=False)
        exportar_main([str(hoja), "--etiquetador", quien, "--salida", str(labels)])
    assert "0 problemas" in capsys.readouterr().out
    txt = resumen_calibracion(labels)
    assert "Acuerdo en tipo" in txt and "ana vs juan: n=4, acuerdo=75%" in txt and "m1" in txt  # m1: evento vs otro
    assert "Acuerdo en fecha_cierre" in txt
    assert "Tipo etiquetado: 2 ids con una etiqueta (2 en conflicto" in txt and "convocatoria_abierta: 1" in txt
    splits = pd.DataFrame({"id": [f"m{i}" for i in range(4)], "particion": ["prueba", "entrenamiento", "entrenamiento", "prueba"]})
    assert "prueba: 1 abiertas de 1 etiquetados" in resumen_calibracion(labels, None, splits)


# --- preparar_fase2 -------------------------------------------------------------------------------


def mundo(n_correos=120, n_hojas=60):
    filas = []
    for i in range(n_correos):
        filas.append({"id": f"m{i}", "fuente": "correo_x", "grupo_dup": f"dup_m{i}", "fecha_publicacion": "2026-11-20",
                      "remitente_o_lista": "l", "asunto": f"Convocatoria {i}", "texto_limpio": "texto", "urls": "[]",
                      "nivel": "MAPEADO", "papa_min": "9"})
    for i in range(n_hojas):
        filas.append({"id": f"s{i}", "fuente": "hoja_x", "grupo_dup": f"dup_s{i}", "fecha_publicacion": "", "remitente_o_lista": "h",
                      "asunto": f"Hoja {i}", "texto_limpio": "texto", "urls": "[]", "nivel": "MAPEADO", "papa_min": "9"})
    corpus = pd.DataFrame(filas)
    tipos = ["convocatoria_abierta" if i % 2 == 0 else "otro" for i in range(n_correos)]
    tipo = pd.DataFrame({"id": [f"m{i}" for i in range(n_correos)], "tipo": tipos, "etiquetador": "ana"})
    splits = pd.DataFrame({"id": corpus["id"], "particion": ["prueba" if i % 5 == 0 else "entrenamiento" for i in range(len(corpus))]})
    return corpus, tipo, splits


def test_lotes_de_fase2_estructura_y_reglas():
    corpus, tipo, splits = mundo()
    campos = pd.DataFrame({"id": ["m0", "m2"]})  # ya tienen campos
    lotes, avisos = construir_lotes(corpus, tipo, campos, splits, hojas_ids=[f"s{i}" for i in range(45)])
    assert set(lotes) == {"sheet_5_campos_abiertas.csv"} | {f"sheet_relevancia_R{i}.csv" for i in (1, 2, 3)} | {f"sheet_relevancia_S{i}.csv" for i in range(1, 9)}
    b = lotes["sheet_5_campos_abiertas.csv"]
    assert len(b) == 58 and not {"m0", "m2"} & set(b["id"]) and set(b["id"]) <= {f"m{i}" for i in range(0, 120, 2)}
    assert sorted(b["asignado_a"].value_counts().tolist()) == [19, 19, 20]
    reales = [lotes[f"sheet_relevancia_R{i}.csv"] for i in (1, 2, 3)]
    assert all(list(r["id"]) == list(reales[0]["id"]) for r in reales)  # mismo conjunto, mismo orden
    pool = reales[0]
    assert len(pool) == 90 and pool["id"].str.startswith("s").sum() == 45 and set(pool["perfil_id"]) == {"R1"}
    assert all(c not in pool.columns for c in ("nivel", "papa_min", "fecha_cierre", "programas"))  # nada mapeado por código
    assert {"elegible", "interesa"} <= set(pool.columns)
    sint = [lotes[f"sheet_relevancia_S{i}.csv"] for i in range(1, 9)]
    assert all(len(s) == 20 and list(s["id"]) == list(sint[0]["id"]) for s in sint)
    assert set(sint[0]["id"]) <= set(pool["id"]) and "interesa" not in sint[0].columns
    assert [s["asignado_a"].iloc[0] for s in sint] == ["integrante_1"] * 3 + ["integrante_2"] * 3 + ["integrante_3"] * 2
    # los de prueba están representados
    assert splits.set_index("id").loc[pool["id"], "particion"].eq("prueba").sum() >= 15
    assert splits.set_index("id").loc[sint[0]["id"], "particion"].eq("prueba").sum() >= 4
    assert not any("Solo hay" in a for a in avisos)


def test_lotes_son_deterministas_y_la_semilla_cambia_la_seleccion():
    corpus, tipo, splits = mundo()
    campos = pd.DataFrame({"id": []})
    a, _ = construir_lotes(corpus, tipo, campos, splits)
    b, _ = construir_lotes(corpus, tipo, campos, splits)
    c, _ = construir_lotes(corpus, tipo, campos, splits, semilla=7)
    assert a["sheet_relevancia_R1.csv"].equals(b["sheet_relevancia_R1.csv"])
    assert not a["sheet_relevancia_R1.csv"]["id"].equals(c["sheet_relevancia_R1.csv"]["id"])


def test_pocas_abiertas_avisa_y_conflictos_se_excluyen():
    corpus, tipo, splits = mundo(n_correos=30)
    tipo = pd.concat([tipo, pd.DataFrame({"id": ["m0"], "tipo": ["evento"], "etiquetador": "juan"})])  # m0: conflicto
    lotes, avisos = construir_lotes(corpus, tipo, pd.DataFrame({"id": []}), splits)
    assert any("conflicto" in a for a in avisos) and any("Solo hay" in a for a in avisos)
    assert "m0" not in set(lotes["sheet_relevancia_R1.csv"]["id"])


def test_main_fase2_de_extremo_a_extremo(tmp_path, capsys):
    corpus, tipo, splits = mundo()
    corpus.to_csv(tmp_path / "corpus.csv", index=False)
    splits.to_csv(tmp_path / "splits.csv", index=False)
    labels = tmp_path / "labels"
    exportar_hoja(tipo.assign(muestra="filtrada", nota=""), "ana", labels)  # tipo ya exportado
    pd.DataFrame({"id": [f"s{i}" for i in range(45)], "elegible": "", "interesa": ""}).to_csv(tmp_path / "sheet_4_hojas_relevancia_45.csv", index=False)
    fase2_main(["--corpus", str(tmp_path / "corpus.csv"), "--etiquetas", str(labels), "--splits", str(tmp_path / "splits.csv"), "--interim", str(tmp_path)])
    assert (tmp_path / "sheet_relevancia_R3.csv").exists() and (tmp_path / "sheet_5_campos_abiertas.csv").exists()
    # y lo que vuelve de esas hojas entra a data/labels sin pasos manuales
    hoja = leer_hoja(tmp_path / "sheet_relevancia_R1.csv")
    hoja.loc[:4, ["elegible", "interesa"]] = ["si", "no"]
    hoja.to_csv(tmp_path / "R1_hecha.csv", index=False)
    exportar_main([str(tmp_path / "R1_hecha.csv"), "--etiquetador", "ana", "--salida", str(labels)])
    assert len(cargar_relevancia(labels)[0]) == 5


def test_resumen_incluye_campos_y_relevancia(tmp_path):
    labels = tmp_path / "labels"
    exportar_hoja(hoja_calibracion(["convocatoria_abierta", "evento", "convocatoria_abierta"]), "ana", labels)
    rel = pd.DataFrame({"perfil_id": "R1", "id": [f"r{i}" for i in range(12)], "elegible": ["si"] * 12,
                        "interesa": ["si"] * 8 + ["no"] * 4, "nota": ""})
    exportar_hoja(rel, "ana", labels)
    rel2 = pd.DataFrame({"perfil_id": "R2", "id": ["r0", "r1", "r2"], "elegible": ["si", "no", "no_se_sabe"], "interesa": ["si", "si", "si"], "nota": ""})
    exportar_hoja(rel2, "ana", labels)
    # un campo para un id que no es abierta
    extra = pd.DataFrame([{"id": "m1", **{c: "" for c in CAMPOS}, "tipo_oportunidad": "otro", "requisitos_en_cuerpo": "si", "fecha_cierre": "NA", "nivel": "NA", "programas": "NA",
                           "avance_min": "NA", "avance_max": "NA", "papa_min": "NA", "semestre": "NA"}])
    exportar_hoja(extra, "ana", labels)
    txt = resumen_calibracion(labels)
    assert "Campos: 3 convocatorias" in txt and "Abiertas sin campos: 0 de 2" in txt and "AVISO: 1 ids con campos que no son" in txt
    assert "R1: 12 pares; elegible si=12; interesa si=8, no=4" in txt
    assert "R2: 3 pares" in txt and "al menos 5 de cada clase" in txt


def test_corregir_etiqueta_de_relevancia(tmp_path):
    from sibe.ingest.corregir_etiquetas import corregir

    labels = tmp_path / "l"
    for perfil in ("S1", "S2"):
        exportar_hoja(pd.DataFrame({"perfil_id": perfil, "asignado_a": "integrante_1", "id": ["a", "b"],
                                    "elegible": ["no_se_sabe", "si"], "nota": ""}), "ana", labels)
    msgs = corregir(labels, ["s1", "S2", "S9"], "a", elegible="no", nota="solo docentes")
    assert "S1: elegible 'no_se_sabe' -> 'no'" in msgs[0] and msgs[2].startswith("S9: no existe")
    r = pd.read_csv(labels / "relevancia_S2.csv", dtype=str, keep_default_na=False).set_index("id")
    assert r.loc["a", "elegible"] == "no" and r.loc["b", "elegible"] == "si" and r.loc["a", "nota"] == "solo docentes"
    assert any("no está" in m for m in corregir(labels, ["S1"], "zzz", elegible="si"))
    assert any("sintéticos no llevan" in m for m in corregir(labels, ["S1"], "a", elegible="si", interesa="si"))
    with pytest.raises(ValueError):
        corregir(labels, ["S1"], "a", elegible="quizas")
    assert cargar_relevancia(labels)[1] == []
