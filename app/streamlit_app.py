"""SIBE: interfaz de la demo. Lee `results/predicciones.csv` (pregenerado con `python -m sibe.demo`); no usa red ni clave.

    streamlit run app/streamlit_app.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import streamlit as st  # noqa: E402

from sibe import ui  # noqa: E402

RUTA = Path(os.environ.get("SIBE_PREDICCIONES", "results/predicciones.csv"))
COLOR = {ui.CUMPLE: "green", ui.NO_SE_SABE: "orange", ui.NO_CUMPLE: "red"}

st.set_page_config(page_title="SIBE", page_icon="🎓", layout="centered")
st.title("🎓 SIBE")
st.caption("Sistema Inteligente de Becas Estudiantiles · convocatorias de la UNAL para tu perfil")

if not RUTA.exists():
    st.error(f"No encuentro {RUTA}. Genera las predicciones con: `python -m sibe.demo`")
    st.stop()


@st.cache_data
def leer(ruta: str, mtime: float):
    return ui.cargar_predicciones(ruta)


pred = leer(str(RUTA), RUTA.stat().st_mtime)
perfiles = ui.perfiles_disponibles(pred)

with st.sidebar:
    st.header("Tu perfil")
    perfil = st.selectbox("Perfil", perfiles, format_func=lambda p: f"{p} (real)" if p.startswith("R") else f"{p} (sintético)")
    st.header("Filtros")
    mostrar = {
        ui.CUMPLE: st.checkbox("Cumple", value=True),
        ui.NO_SE_SABE: st.checkbox("No se sabe", value=True),
        ui.NO_CUMPLE: st.checkbox("No cumple", value=True),
    }
    texto = st.text_input("Buscar", placeholder="auxiliar, movilidad, inteligencia artificial…")
    tecnico = st.toggle("Mostrar detalle técnico", value=False)
    st.divider()
    st.caption(
        "SIBE **no decide por ti**: las reglas leen lo que dice el correo y lo comparan con tu perfil. "
        "Verifica siempre en el enlace oficial."
    )

tarjetas = ui.tarjetas_de(pred, perfil, {e for e, v in mostrar.items() if v}, texto)
todas = ui.tarjetas_de(pred, perfil)
conteo = ui.resumen(todas)
c1, c2, c3 = st.columns(3)
c1.metric("Cumple", conteo[ui.CUMPLE])
c2.metric("No se sabe", conteo[ui.NO_SE_SABE])
c3.metric("No cumple", conteo[ui.NO_CUMPLE])

if not tarjetas:
    st.info("Nada que mostrar con estos filtros.")

for t in tarjetas:
    with st.container(border=True):
        titulo = f"[{t['titulo']}]({t['enlace']})" if t["enlace"] else t["titulo"]
        st.markdown(f"**{titulo}**")
        st.markdown(f":{COLOR.get(t['estado'], 'gray')}[**{ui.ETIQUETA_ESTADO.get(t['estado'], t['estado'])}**]")
        cols = st.columns(3)
        cols[0].caption(ui.texto_cierre(t))
        if t["tipo"]:
            cols[1].caption(f"Tipo: {t['tipo']}")
        if t["afinidad"] is not None:
            cols[2].caption(f"Afinidad con tus intereses: {t['afinidad']:.0%}")
        st.write(t["explicacion"])
        with st.expander("¿Por qué?"):
            for r in t["razones"]:
                st.markdown(f"{r['icono']} **{r['campo']}:** {r['detalle']}")
            if tecnico:
                st.caption(ui.ORIGEN.get(t["origen"], t["origen"]) + f" · id {t['id']}")
