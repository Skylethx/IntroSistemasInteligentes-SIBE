"""De las hojas de Google Sheets a `data/labels/`.

Las hojas de etiquetado llevan el texto de los correos para poder leerlos. `data/labels/` se
sube al repositorio y solo puede llevar ids. Este script lee los CSV que cada integrante
descarga de Google Sheets («Archivo → Descargar → CSV»), se queda con las columnas de
etiqueta y escribe/actualiza:

    data/labels/tipo_<etiquetador>.csv        id, muestra, tipo, nota
    data/labels/campos_<etiquetador>.csv      id, fecha_cierre, ..., requisitos_en_cuerpo, nota
    data/labels/relevancia_<perfil>.csv       id, elegible, interesa, etiquetador, nota

Qué es cada hoja se reconoce por sus columnas:
  - trae `tipo`            → etiquetas de tipo. Si además trae `requisitos_en_cuerpo` (la hoja de
                             calibración), las filas con tipo = convocatoria_abierta producen también
                             las etiquetas de campos.
  - trae `requisitos_en_cuerpo` y no `tipo` → hoja de campos de las convocatorias abiertas.
  - trae `elegible`        → relevancia. El perfil sale de la columna `perfil_id` de la hoja o de `--perfil`.

Solo se exportan las filas ya etiquetadas (las vacías quedan pendientes). Si el archivo de destino
ya existe, las filas con el mismo `id` se reemplazan y las demás se conservan: se puede exportar
varias veces, la calibración hoy y el resto mañana.

Uso:
  python -m sibe.ingest.exportar_etiquetas --etiquetador ana HOJA.csv [HOJA2.csv ...] [--asignado integrante_2] [--perfil R1]
"""

from __future__ import annotations

import argparse
import io
from pathlib import Path
from typing import Optional

import pandas as pd

from sibe.schema import COLUMNAS_CAMPOS, es_vacio

COLS_TIPO = ["id", "muestra", "tipo", "nota"]
COLS_REL = ["id", "elegible", "interesa", "etiquetador", "nota"]
CAMPOS_DE_ETIQUETA = [c for c in COLUMNAS_CAMPOS if c not in ("id", "nota")]
ABIERTA = "convocatoria_abierta"


def leer_hoja(ruta: str | Path) -> pd.DataFrame:
    texto = Path(ruta).read_text(encoding="utf-8-sig")
    df = pd.read_csv(io.StringIO(texto), dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    df = df.apply(lambda col: col.str.strip())
    if "id" not in df.columns:
        raise ValueError(f"{ruta}: la hoja no tiene columna 'id'")
    return df


def _fusionar(ruta: Path, nuevo: pd.DataFrame, columnas: list[str]) -> tuple[pd.DataFrame, int, int]:
    """Reemplaza por id las filas existentes y agrega las nuevas. Devuelve (df, agregadas, reemplazadas)."""
    nuevo = nuevo.reindex(columns=columnas, fill_value="")
    if ruta.exists():
        viejo = pd.read_csv(ruta, dtype=str, keep_default_na=False, comment="#")
        viejo = viejo.reindex(columns=columnas, fill_value="")
        reemplazadas = int(viejo["id"].isin(nuevo["id"]).sum())
        mantener = viejo[~viejo["id"].isin(nuevo["id"])]
        out = pd.concat([mantener, nuevo], ignore_index=True)
    else:
        reemplazadas, out = 0, nuevo.copy()
    return out, len(nuevo) - reemplazadas, reemplazadas


def _escribir(ruta: Path, df: pd.DataFrame) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(ruta, index=False, encoding="utf-8")


def exportar_hoja(
    df: pd.DataFrame,
    etiquetador: str,
    directorio: str | Path,
    asignado: Optional[str] = None,
    perfil: Optional[str] = None,
) -> list[str]:
    """Exporta una hoja descargada. Devuelve líneas de resumen para imprimir."""
    d = Path(directorio)
    if asignado and "asignado_a" in df.columns:
        df = df[df["asignado_a"] == asignado]
    mensajes: list[str] = []

    def informar(nombre: str, agregadas: int, reemplazadas: int, total: int) -> None:
        mensajes.append(f"{nombre}: +{agregadas} nuevas, {reemplazadas} actualizadas, {total} en total")

    if "tipo" in df.columns:
        hechas = df[df["tipo"] != ""].copy()
        if "muestra" not in hechas.columns:
            hechas["muestra"] = ""
        out, a, r = _fusionar(d / f"tipo_{etiquetador}.csv", hechas, COLS_TIPO)
        _escribir(d / f"tipo_{etiquetador}.csv", out)
        informar(f"tipo_{etiquetador}.csv", a, r, len(out))
        pendientes = int((df["tipo"] == "").sum())
        if pendientes:
            mensajes.append(f"  ({pendientes} filas de la hoja siguen sin tipo)")
        if "requisitos_en_cuerpo" in df.columns:  # hoja de calibración: A + B
            abiertas = hechas[hechas["tipo"] == ABIERTA]
            mensajes += _exportar_campos(abiertas, etiquetador, d, informar)
    elif "requisitos_en_cuerpo" in df.columns:
        con_algo = df[df[CAMPOS_DE_ETIQUETA].apply(lambda fila: any(v != "" for v in fila), axis=1)]
        mensajes += _exportar_campos(con_algo, etiquetador, d, informar)
        pend = len(df) - len(con_algo)
        if pend:
            mensajes.append(f"  ({pend} filas de la hoja siguen sin campos)")
    elif "elegible" in df.columns:
        pid = perfil
        if "perfil_id" in df.columns and (df["perfil_id"] != "").any():
            ids = sorted(set(df["perfil_id"]) - {""})
            if len(ids) != 1:
                raise ValueError(f"La hoja mezcla perfiles {ids}; exporta una hoja por perfil")
            if perfil and perfil.upper() != ids[0].upper():
                raise ValueError(f"--perfil {perfil} no coincide con perfil_id de la hoja ({ids[0]})")
            pid = ids[0]
        if not pid:
            raise ValueError("No se sabe de qué perfil es la hoja: usa --perfil R1 (o la columna perfil_id)")
        pid = pid.upper()
        hechas = df[df["elegible"] != ""].copy()
        hechas["etiquetador"] = etiquetador
        if "interesa" not in hechas.columns:
            hechas["interesa"] = ""
        if pid.startswith("S") and (hechas["interesa"] != "").any():
            mensajes.append("  [AVISO] los perfiles sintéticos no se etiquetan en 'interesa'; se exporta vacío")
            hechas["interesa"] = ""
        ruta = d / f"relevancia_{pid}.csv"
        out, a, r = _fusionar(ruta, hechas, COLS_REL)
        _escribir(ruta, out)
        informar(ruta.name, a, r, len(out))
        pend = int((df["elegible"] == "").sum())
        if pend:
            mensajes.append(f"  ({pend} filas de la hoja siguen sin 'elegible')")
    else:
        raise ValueError("No reconozco la hoja: no tiene 'tipo', 'requisitos_en_cuerpo' ni 'elegible'")
    return mensajes


def _exportar_campos(filas: pd.DataFrame, etiquetador: str, d: Path, informar) -> list[str]:
    filas = filas.copy()
    if "nota" not in filas.columns:
        filas["nota"] = ""
    ruta = d / f"campos_{etiquetador}.csv"
    out, a, r = _fusionar(ruta, filas, COLUMNAS_CAMPOS)
    _escribir(ruta, out)
    informar(ruta.name, a, r, len(out))
    vacias = {c: int((filas[c] == "").sum()) for c in CAMPOS_DE_ETIQUETA if c in filas.columns and (filas[c] == "").any()}
    if vacias:
        return [f"  [AVISO] celdas de campos vacías (escribe NA si el texto no lo dice): {vacias}"]
    return []


def main(argv: Optional[list[str]] = None) -> None:
    from sibe.labels import cargar_campos, cargar_relevancia, cargar_tipo

    p = argparse.ArgumentParser(description="Pasa hojas de Google Sheets (CSV) a data/labels/.")
    p.add_argument("hojas", nargs="+", help="CSV descargados de Google Sheets")
    p.add_argument("--etiquetador", required=True, help="Tu nombre en minúsculas, sin espacios (ana, juan…)")
    p.add_argument("--salida", default="data/labels")
    p.add_argument("--asignado", help="Si la hoja trae `asignado_a`, solo tus filas (p. ej. integrante_2)")
    p.add_argument("--perfil", help="Perfil de una hoja de relevancia sin columna perfil_id (R1…R3, S1…S8)")
    a = p.parse_args(argv)
    if not a.etiquetador.isidentifier() or a.etiquetador != a.etiquetador.lower():
        raise SystemExit("--etiquetador debe ir en minúsculas, sin espacios ni guiones bajos raros (ana, juan_david)")

    for ruta in a.hojas:
        print(f"== {ruta}")
        for linea in exportar_hoja(leer_hoja(ruta), a.etiquetador, a.salida, a.asignado, a.perfil):
            print("  " + linea)

    problemas = cargar_tipo(a.salida)[1] + cargar_campos(a.salida)[1] + cargar_relevancia(a.salida)[1]
    print(f"\nValidación de data/labels/: {len(problemas)} problemas")
    for pr in problemas[:30]:
        print("  - " + pr)


if __name__ == "__main__":
    main()
