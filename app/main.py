"""Interfaz de demostración mínima para el corpus de muestra."""

from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample" / "corpus.csv"

st.set_page_config(page_title="SIBE", page_icon="🎓")
st.title("SIBE · Explorador de oportunidades")
st.caption("Demostración con datos públicos de muestra.")

if SAMPLE.exists():
    corpus = pd.read_csv(SAMPLE).fillna("")
    query = st.text_input("Buscar en el corpus")
    if query:
        mask = corpus.astype(str).apply(lambda column: column.str.contains(query, case=False, regex=False)).any(axis=1)
        corpus = corpus[mask]
    st.dataframe(corpus, use_container_width=True, hide_index=True)
else:
    st.info("Aún no hay corpus de muestra. Consulta docs/data_dictionary.md para el esquema.")
