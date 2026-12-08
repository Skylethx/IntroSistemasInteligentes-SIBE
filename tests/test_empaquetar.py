import zipfile
from pathlib import Path

import pytest

from sibe.empaquetar import empaquetar

RAIZ = Path(__file__).resolve().parents[1]


def _proyecto(tmp_path):
    for rel in ("app/streamlit_app.py", "src/sibe/__init__.py", "src/sibe/ui.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes((RAIZ / rel).read_bytes())
    return tmp_path


def test_falta_predicciones(tmp_path):
    with pytest.raises(FileNotFoundError):
        empaquetar(_proyecto(tmp_path), tmp_path / "dist")


def test_zip_con_lo_justo_y_sin_secretos(tmp_path):
    raiz = _proyecto(tmp_path)
    (raiz / "results").mkdir()
    (raiz / "results" / "predicciones.csv").write_text("perfil_id,id\nR1,x\n", encoding="utf-8")
    (raiz / ".env").write_text("ANTHROPIC_API_KEY=secreta", encoding="utf-8")
    z = empaquetar(raiz, tmp_path / "dist")
    nombres = set(zipfile.ZipFile(z).namelist())
    assert {"sibe_demo/app/streamlit_app.py", "sibe_demo/src/sibe/ui.py", "sibe_demo/results/predicciones.csv",
            "sibe_demo/requirements-demo.txt", "sibe_demo/iniciar_demo.bat", "sibe_demo/iniciar_demo.sh",
            "sibe_demo/LEEME.txt"} <= nombres
    assert not any(".env" in n or "raw" in n for n in nombres)
    assert b"\r\n" in zipfile.ZipFile(z).read("sibe_demo/iniciar_demo.bat")


def test_la_app_empaquetada_corre_sola(tmp_path, monkeypatch):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    from test_demo_ui import FECHA, PERFILES, DetectorFalso, ModeloFalso, corpus_demo
    from sibe.demo import construir_demo
    from sibe.explain import explicar_pares

    raiz = _proyecto(tmp_path / "proyecto")
    (raiz / "results").mkdir()
    sel, usado = construir_demo(corpus_demo(), PERFILES, ModeloFalso(), DetectorFalso(), FECHA)
    explicar_pares(list(zip(sel["perfil_id"], sel["id"])), PERFILES, usado, FECHA, None).to_csv(
        raiz / "results" / "predicciones.csv", index=False)
    empaquetar(raiz, tmp_path / "dist")
    carpeta = tmp_path / "dist" / "sibe_demo"
    monkeypatch.chdir(carpeta)
    monkeypatch.delenv("SIBE_PREDICCIONES", raising=False)
    at = AppTest.from_file(str(carpeta / "app" / "streamlit_app.py"), default_timeout=30).run()
    assert not at.exception, at.exception
    assert len(at.metric) == 3
