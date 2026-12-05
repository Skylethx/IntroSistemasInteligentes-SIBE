import json
import random
import warnings

import pandas as pd

from sibe.dedup import (
    _asunto_base,
    _normalizar_url,
    asignar_grupos_duplicados,
    reporte_grupos,
)


def fila(id_, asunto, texto="", urls=()):
    return dict(id=id_, asunto=asunto, texto_limpio=texto, urls=json.dumps(list(urls)))


def grupos(filas):
    out = asignar_grupos_duplicados(pd.DataFrame(filas))
    return dict(zip(out["id"], out["grupo_dup"]))


# --- normalización ---------------------------------------------------------------------


def test_asunto_base_quita_prefijos_de_recordatorio():
    assert _asunto_base("Re: RECORDATORIO: ¡Último plazo! Beca X") == "beca x"
    assert _asunto_base("Beca X") == "beca x"


def test_url_ignora_rastreo_hash_y_barra_final():
    a = _normalizar_url("https://www.forms.gle/AbC123/?utm_source=mail&fbclid=zz#seccion")
    b = _normalizar_url("https://forms.gle/AbC123")
    assert a == b == "forms.gle/AbC123"


def test_url_ignora_redes_inicio_e_imagenes():
    for u in ("https://www.facebook.com/DIEB.UNAL", "https://unal.edu.co/", "https://x.org/logo.PNG", "mailto:a@b.co"):
        assert _normalizar_url(u) is None


def test_url_conserva_parametro_de_id():
    assert _normalizar_url("https://drive.google.com/open?id=XYZ&utm_x=1") == "drive.google.com/open?id=XYZ"


# --- agrupación ------------------------------------------------------------------------


def test_tres_copias_del_mismo_correo_en_distintos_buzones():
    comun = dict(asunto="Convocatoria de auxiliares", texto="Estimados estudiantes, inscripción abierta hasta el 18 de diciembre.")
    g = grupos([
        fila("m1", comun["asunto"], comun["texto"], ["https://forms.gle/AUX123", "https://lista.unal.edu.co/baja?u=111"]),
        fila("m2", comun["asunto"], comun["texto"], ["https://forms.gle/AUX123", "https://lista.unal.edu.co/baja?u=222"]),
        fila("m3", comun["asunto"], comun["texto"], ["https://forms.gle/AUX123"]),
        fila("otro", "Otra convocatoria", "Texto muy distinto", ["https://forms.gle/OTRO999"]),
    ])
    assert g["m1"] == g["m2"] == g["m3"]
    assert g["otro"] != g["m1"]


def test_recordatorio_con_texto_distinto_se_une_por_enlace():
    g = grupos([
        fila("a", "Beca de verano", "Primer anuncio con detalles", ["https://forms.gle/VERANO77"]),
        fila("b", "Recordatorio: Beca de verano", "Cierra mañana, no lo olvide", ["https://forms.gle/VERANO77"]),
    ])
    assert g["a"] == g["b"]


def test_recordatorio_sin_enlaces_con_mismo_texto_se_une_por_texto():
    g = grupos([
        fila("a", "Beca de verano", "Texto idéntico del anuncio."),
        fila("b", "RE: Beca de verano", "Texto idéntico del anuncio."),
    ])
    assert g["a"] == g["b"]


def test_codigo_comun_une_correo_y_hoja():
    g = grupos([
        fila("mail", "Convocatoria N.° 2026-0066 movilidad", "Fecha de cierre 14 de diciembre"),
        fila("hoja", "Movilidad Internacional: Hacettepe", "Convocatoria 2026-0066 enfermería"),
        fila("aparte", "Convocatoria N.° 2026-0070 movilidad", "Otra distinta"),
    ])
    assert g["mail"] == g["hoja"]
    assert g["aparte"] != g["mail"]


def test_correo_con_dos_codigos_une_las_dos_convocatorias_y_es_transitivo():
    # Comportamiento deliberado: unir de más es seguro para el split (no hay fuga),
    # solo reduce la muestra efectiva. Se documenta aquí.
    g = grupos([
        fila("dos", "Convocatorias de estudiante auxiliar", "2026-C2322 ... 2026-C2341"),
        fila("solo1", "Auxiliar diseño", "Convocatoria 2026-C2322 para diseño"),
        fila("solo2", "Auxiliar general", "Convocatoria 2026-C2341 general"),
    ])
    assert g["dos"] == g["solo1"] == g["solo2"]


def test_correo_y_fila_de_hoja_comparten_formulario_especifico():
    g = grupos([
        fila("mail", "Pasantía en Casaluker", "Postule aquí", ["https://forms.gle/wMTkBf3rZogW1kcDA"]),
        fila("hoja", "Convocatoria 1587: Practicante - CASALUKER", "Entidad: CASALUKER", ["https://forms.gle/wMTkBf3rZogW1kcDA"]),
        fila("hoja2", "Convocatoria 1590: Analista - OTRA", "Entidad: OTRA", ["https://forms.gle/otroFormulario"]),
    ])
    assert g["mail"] == g["hoja"]
    assert g["hoja2"] != g["hoja"]


def test_portal_compartido_por_muchas_convocatorias_no_las_une():
    portal = "https://convocatoriasbogota.unal.edu.co/estudiantes-auxiliares"
    filas = [fila(f"c{i}", f"Convocatoria auxiliar número {i}", f"Texto propio {i}", [portal]) for i in range(6)]
    g = grupos(filas)
    assert len(set(g.values())) == 6


def test_mismo_formulario_para_toda_una_hoja_no_la_colapsa():
    form = "https://forms.gle/UNICOFORMULARIO"
    filas = [fila(f"h{i}", f"Convocatoria {1500 + i}: Cargo {i}", f"Entidad {i}", [form]) for i in range(8)]
    assert len(set(grupos(filas).values())) == 8


def test_fila_concentrador_no_une_lo_que_enlaza():
    enlaces = [f"https://bit.ly/Conv{i}x" for i in range(8)]
    filas = [fila("boletin", "Boletín # 17 | 2026", "Resumen de noticias", enlaces)]
    filas += [fila(f"c{i}", f"Convocatoria distinta {i}", f"Detalle {i}", [enlaces[i]]) for i in range(8)]
    g = grupos(filas)
    assert len(set(g.values())) == 9


def test_redes_e_inicios_no_unen():
    g = grupos([
        fila("a", "Asunto A", "Texto A", ["https://www.facebook.com/DIEB.UNAL", "https://unal.edu.co/"]),
        fila("b", "Asunto B", "Texto B", ["https://www.facebook.com/DIEB.UNAL", "https://unal.edu.co/"]),
    ])
    assert g["a"] != g["b"]


def test_filas_vacias_no_se_unen_entre_si():
    g = grupos([fila("a", "", ""), fila("b", "", "")])
    assert g["a"] != g["b"]


# --- robustez y determinismo -----------------------------------------------------------


def test_urls_nan_o_invalidas_no_rompen():
    df = pd.DataFrame([
        dict(id="a", asunto="A", texto_limpio="x", urls=None),
        dict(id="b", asunto="B", texto_limpio="y", urls="esto no es json"),
        dict(id="c", asunto="C", texto_limpio=float("nan"), urls=float("nan")),
        dict(id="d", asunto="D", texto_limpio="z", urls='{"no": "lista"}'),
    ])
    out = asignar_grupos_duplicados(df)
    assert out["grupo_dup"].nunique() == 4


def test_dataframe_vacio():
    out = asignar_grupos_duplicados(pd.DataFrame(columns=["id", "asunto", "texto_limpio", "urls"]))
    assert "grupo_dup" in out.columns and len(out) == 0


def test_no_modifica_el_original_y_conserva_el_indice():
    df = pd.DataFrame([fila("a", "A", "x"), fila("b", "B", "y")], index=[10, 10])  # índice repetido
    out = asignar_grupos_duplicados(df)
    assert "grupo_dup" not in df.columns
    assert list(out.index) == [10, 10]


def test_determinista_sin_importar_el_orden_de_las_filas():
    filas = [
        fila("m1", "Beca X", "Texto de la beca X", ["https://forms.gle/X1"]),
        fila("m2", "Recordatorio: Beca X", "Texto de la beca X", ["https://forms.gle/X1"]),
        fila("m3", "Beca Y", "Texto de la beca Y", ["https://forms.gle/Y1"]),
        fila("h1", "Convocatoria 2026-0066", "Movilidad", []),
        fila("m4", "Aviso 2026-0066", "Movilidad", []),
    ]
    base = grupos(filas)
    for semilla in range(5):
        mezcla = filas[:]
        random.Random(semilla).shuffle(mezcla)
        assert grupos(mezcla) == base


def test_agrupar_juntos_da_el_mismo_nombre_a_la_misma_convocatoria():
    corpus = pd.DataFrame([fila("c1", "Beca X", "Texto X", ["https://forms.gle/X1"])])
    sin_filtro = pd.DataFrame([fila("s1", "Recordatorio: Beca X", "Texto X", ["https://forms.gle/X1"])])
    juntos = asignar_grupos_duplicados(pd.concat([corpus, sin_filtro], ignore_index=True))
    assert juntos["grupo_dup"].nunique() == 1


def test_aviso_si_hay_un_grupo_enorme():
    filas = [fila(f"m{i}", "Mismo asunto", "Mismo texto exacto") for i in range(30)]
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        asignar_grupos_duplicados(pd.DataFrame(filas))
    assert any("grupo de duplicados" in str(x.message) for x in w)


def test_reporte():
    out = asignar_grupos_duplicados(pd.DataFrame([fila("a", "A", "x"), fila("b", "A", "x"), fila("c", "C", "z")]))
    r = reporte_grupos(out)
    assert r["filas"] == 3 and r["grupos"] == 2 and r["filas_en_grupos_multiples"] == 2
