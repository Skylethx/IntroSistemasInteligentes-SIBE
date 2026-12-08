"""Corrige una etiqueta de `data/labels/relevancia_<perfil>.csv` sin abrir el archivo a mano.

    python -m sibe.ingest.corregir_etiquetas --perfiles S1 S2 S3 --id mail_8c39d1c28881912b --elegible no \\
        --nota "docentes; ningun perfil es docente"

Cambia `elegible` (y/o `interesa`) de ese id en el archivo de cada perfil, agrega la nota y muestra antes -> después.
Si el id no está en el archivo, avisa y no inventa la fila.
"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional

import pandas as pd

ELEGIBLE = {"si", "no", "no_se_sabe"}
INTERESA = {"si", "no"}


def corregir(directorio: str | Path, perfiles: list[str], id_conv: str, elegible: Optional[str] = None,
             interesa: Optional[str] = None, nota: str = "") -> list[str]:
    if elegible is None and interesa is None:
        raise ValueError("Indica --elegible y/o --interesa")
    if elegible is not None and elegible not in ELEGIBLE:
        raise ValueError(f"--elegible debe ser uno de {sorted(ELEGIBLE)}")
    if interesa is not None and interesa not in INTERESA:
        raise ValueError(f"--interesa debe ser uno de {sorted(INTERESA)}")
    msgs = []
    for perfil in perfiles:
        perfil = perfil.upper()
        ruta = Path(directorio) / f"relevancia_{perfil}.csv"
        if not ruta.exists():
            msgs.append(f"{perfil}: no existe {ruta}")
            continue
        df = pd.read_csv(ruta, dtype=str, keep_default_na=False)
        m = df["id"] == id_conv
        if not m.any():
            msgs.append(f"{perfil}: el id {id_conv} no está en {ruta.name}")
            continue
        if interesa is not None and perfil.startswith("S"):
            msgs.append(f"{perfil}: los sintéticos no llevan 'interesa'; se ignora")
            interesa_aqui = None
        else:
            interesa_aqui = interesa
        antes = {c: df.loc[m, c].iloc[0] for c in ("elegible", "interesa")}
        if elegible is not None:
            df.loc[m, "elegible"] = elegible
        if interesa_aqui is not None:
            df.loc[m, "interesa"] = interesa_aqui
        if nota:
            if "nota" not in df.columns:
                df["nota"] = ""
            previa = df.loc[m, "nota"].iloc[0]
            df.loc[m, "nota"] = f"{previa} | {nota}".strip(" |") if previa else nota
        df.to_csv(ruta, index=False, encoding="utf-8")
        despues = {c: df.loc[m, c].iloc[0] for c in ("elegible", "interesa")}
        msgs.append(f"{perfil}: elegible {antes['elegible']!r} -> {despues['elegible']!r}"
                    + (f"; interesa {antes['interesa']!r} -> {despues['interesa']!r}" if interesa_aqui is not None else ""))
    return msgs


def main(argv: Optional[list[str]] = None) -> None:
    p = argparse.ArgumentParser(description="Corrige una etiqueta de relevancia.")
    p.add_argument("--perfiles", nargs="+", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--elegible")
    p.add_argument("--interesa")
    p.add_argument("--nota", default="")
    p.add_argument("--etiquetas", default="data/labels")
    a = p.parse_args(argv)
    for m in corregir(a.etiquetas, a.perfiles, a.id, a.elegible, a.interesa, a.nota):
        print(m)


if __name__ == "__main__":
    main()
