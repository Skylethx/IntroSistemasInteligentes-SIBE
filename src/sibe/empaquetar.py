"""Empaqueta la demo en una carpeta + zip que corre en OTRA máquina sin el proyecto completo.

    python -m sibe.empaquetar                 # dist/sibe_demo/ y dist/sibe_demo.zip
    python -m sibe.empaquetar --con-ruedas    # además descarga los paquetes (para instalar sin internet)

Lleva solo lo que la app necesita: `app/streamlit_app.py`, `src/sibe/ui.py` y `results/predicciones.csv`.
No lleva datos crudos, perfiles reales ni la clave de API.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ARCHIVOS = ("app/streamlit_app.py", "src/sibe/__init__.py", "src/sibe/ui.py")
REQUISITOS = "streamlit>=1.40\npandas>=2.0\n"

BAT = r"""@echo off
cd /d "%~dp0"
if not exist .venv (
  py -3 -m venv .venv 2>nul || python -m venv .venv
)
call .venv\Scripts\activate.bat
if exist wheels (
  pip install --no-index --find-links wheels -r requirements-demo.txt
) else (
  pip install -r requirements-demo.txt
)
start "" http://localhost:8501
streamlit run app\streamlit_app.py --server.headless true --browser.gatherUsageStats false
"""

SH = """#!/usr/bin/env bash
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
if [ -d wheels ]; then pip install --no-index --find-links wheels -r requirements-demo.txt
else pip install -r requirements-demo.txt; fi
(sleep 4; xdg-open http://localhost:8501 2>/dev/null || open http://localhost:8501 2>/dev/null) &
streamlit run app/streamlit_app.py --server.headless true --browser.gatherUsageStats false
"""

LEEME = """SIBE - demo portable

Requisito: Python 3.10 o superior.

Windows: doble clic en iniciar_demo.bat (o ejecutarlo desde PowerShell).
Linux/macOS: bash iniciar_demo.sh

La primera vez instala streamlit y pandas (si existe la carpeta wheels, lo hace sin internet).
Luego abre http://localhost:8501. Para detener: Ctrl+C en la ventana de comandos.

La app lee solo results/predicciones.csv: no necesita internet ni clave de API.
"""


def empaquetar(raiz: Path, destino: Path, con_ruedas: bool = False) -> Path:
    raiz, destino = Path(raiz), Path(destino)
    pred = raiz / "results" / "predicciones.csv"
    if not pred.exists():
        raise FileNotFoundError(f"Falta {pred}. Genéralo con: python -m sibe.demo")
    carpeta = destino / "sibe_demo"
    if carpeta.exists():
        shutil.rmtree(carpeta)
    for rel in ARCHIVOS:
        origen = raiz / rel
        if not origen.exists():
            raise FileNotFoundError(f"Falta {origen}")
        (carpeta / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origen, carpeta / rel)
    (carpeta / "results").mkdir(parents=True, exist_ok=True)
    shutil.copy2(pred, carpeta / "results" / "predicciones.csv")
    (carpeta / "requirements-demo.txt").write_text(REQUISITOS, encoding="utf-8")
    (carpeta / "iniciar_demo.bat").write_text(BAT.replace("\n", "\r\n"), encoding="utf-8", newline="")
    (carpeta / "iniciar_demo.sh").write_text(SH, encoding="utf-8", newline="\n")
    (carpeta / "LEEME.txt").write_text(LEEME, encoding="utf-8")
    if con_ruedas:
        subprocess.run([sys.executable, "-m", "pip", "download", "-r", str(carpeta / "requirements-demo.txt"),
                        "-d", str(carpeta / "wheels")], check=True)
    ruta_zip = destino / "sibe_demo.zip"
    if ruta_zip.exists():
        ruta_zip.unlink()
    with zipfile.ZipFile(ruta_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(carpeta.rglob("*")):
            if f.is_file():
                z.write(f, Path("sibe_demo") / f.relative_to(carpeta))
    return ruta_zip


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Empaqueta la demo de SIBE")
    p.add_argument("--raiz", default=".")
    p.add_argument("--salida", default="dist")
    p.add_argument("--con-ruedas", action="store_true", help="Descarga streamlit y pandas para instalar sin internet (mismo sistema operativo)")
    a = p.parse_args(argv)
    z = empaquetar(Path(a.raiz), Path(a.salida), a.con_ruedas)
    print(f"[OK] {z} ({z.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
