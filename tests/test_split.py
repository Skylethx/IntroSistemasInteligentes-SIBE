import pandas as pd
import pytest

from sibe.split import (
    construir_splits,
    escribir_splits,
    positivos_en_prueba,
    resumen_splits,
    verificar_splits,
)


def corpus_falso() -> pd.DataFrame:
    """40 grupos con fecha (1 a 3 correos cada uno, a lo largo de 40 días) + 15 filas de hojas sin fecha."""
    filas = []
    for i in range(40):
        for j in range(1 + i % 3):
            filas.append(
                dict(id=f"mail_{i}_{j}", grupo_dup=f"dup_{i}", fecha_publicacion=f"2026-10-{1 + i % 28:02d}"
                     if i < 28 else f"2026-11-{i - 27:02d}")
            )
    for k in range(15):
        filas.append(dict(id=f"sheet_{k}", grupo_dup=f"dup_sheet_{k}", fecha_publicacion=""))
    return pd.DataFrame(filas)


def test_ningun_grupo_queda_en_las_dos_particiones():
    corpus = corpus_falso()
    sp = construir_splits(corpus)
    assert verificar_splits(corpus, sp) == []
    assert (sp.groupby("grupo_dup")["particion"].nunique() == 1).all()


def test_prueba_son_los_mas_recientes():
    corpus = corpus_falso()
    sp = construir_splits(corpus)
    con_fecha = sp[sp.criterio == "fecha"]
    max_train = con_fecha[con_fecha.particion == "entrenamiento"]["fecha_grupo"].max()
    min_test = con_fecha[con_fecha.particion == "prueba"]["fecha_grupo"].min()
    assert min_test >= max_train


def test_fraccion_aproximada():
    corpus = corpus_falso()
    sp = construir_splits(corpus, frac_prueba=0.2)
    dated = sp[sp.criterio == "fecha"]
    frac = (dated.particion == "prueba").mean()
    assert 0.18 <= frac <= 0.30


def test_es_determinista():
    corpus = corpus_falso()
    a = construir_splits(corpus)
    b = construir_splits(corpus.sample(frac=1, random_state=3).reset_index(drop=True))
    m = a.merge(b, on="id", suffixes=("_a", "_b"))
    assert (m.particion_a == m.particion_b).all()


def test_grupos_sin_fecha_usan_hash():
    sp = construir_splits(corpus_falso())
    hojas = sp[sp.id.str.startswith("sheet_")]
    assert (hojas.criterio == "hash").all()
    assert (hojas.fecha_grupo == "").all()


def test_filas_sin_grupo_son_su_propio_grupo():
    corpus = pd.DataFrame(
        [dict(id="a", grupo_dup="", fecha_publicacion="2026-10-01"),
         dict(id="b", grupo_dup=None, fecha_publicacion="2026-10-02")]
    )
    sp = construir_splits(corpus)
    assert sp.grupo_dup.nunique() == 2


def test_verificar_detecta_fuga_y_faltantes():
    corpus = corpus_falso()
    sp = construir_splits(corpus)
    grupo = sp.grupo_dup.iloc[0]
    idx = sp.index[sp.grupo_dup == grupo]
    otra = "prueba" if sp.loc[idx[0], "particion"] == "entrenamiento" else "entrenamiento"
    if len(idx) == 1:
        # fabrica un grupo con dos filas para poder partirlo
        sp = pd.concat([sp, sp.loc[idx].assign(id="extra")], ignore_index=True)
        corpus = pd.concat([corpus, pd.DataFrame([dict(id="extra", grupo_dup=grupo, fecha_publicacion="")])])
        idx = sp.index[sp.grupo_dup == grupo]
    sp.loc[idx[0], "particion"] = otra
    sp = sp[sp["id"] != "sheet_0"]  # además, falta un id
    problemas = verificar_splits(corpus, sp)
    assert any("fuga" in p for p in problemas)
    assert any("no están en splits" in p for p in problemas)


def test_no_sobrescribe_si_esta_congelado(tmp_path):
    sp = construir_splits(corpus_falso())
    ruta = tmp_path / "splits.csv"
    escribir_splits(sp, ruta)
    with pytest.raises(FileExistsError):
        escribir_splits(sp, ruta)
    escribir_splits(sp, ruta, forzar=True)  # explícito: permitido


def test_si_el_archivo_solo_tiene_encabezado_se_puede_escribir(tmp_path):
    ruta = tmp_path / "splits.csv"
    ruta.write_text("id,grupo_dup,particion,fecha_grupo,criterio\n")
    escribir_splits(construir_splits(corpus_falso()), ruta)
    assert len(pd.read_csv(ruta)) > 0


def test_archivo_vacio_tambien_se_puede_escribir(tmp_path):
    ruta = tmp_path / "splits.csv"
    ruta.write_text("")
    escribir_splits(construir_splits(corpus_falso()), ruta)
    assert len(pd.read_csv(ruta)) > 0


def test_resumen_y_positivos():
    corpus = corpus_falso()
    sp = construir_splits(corpus)
    r = resumen_splits(sp)
    assert r["filas"] == len(corpus)
    assert r["prueba"]["filas"] + r["entrenamiento"]["filas"] == len(corpus)
    etiquetas = pd.DataFrame(
        {"id": sp.id.iloc[:20], "tipo": ["convocatoria_abierta", "otro"] * 10}
    )
    conteo = positivos_en_prueba(sp, etiquetas)
    assert sum(v["etiquetados"] for v in conteo.values()) == 20
    assert sum(v["positivos"] for v in conteo.values()) == 10
