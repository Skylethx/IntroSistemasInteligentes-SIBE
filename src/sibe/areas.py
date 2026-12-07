"""Vocabulario controlado de áreas temáticas y cómo se reconocen en el texto de una convocatoria.

Un perfil lista áreas con un nombre corto (`inteligencia_artificial`); el texto de un correo dice
«inteligencia artificial», «machine learning», «aprendizaje automático»... Aquí se une lo uno con lo otro.

- Un área conocida se busca por sus **frases clave**, como palabra completa y sin tildes.
- Un área desconocida se busca por su nombre literal (con espacios en vez de guion bajo).
- La palabra suelta «datos» NO es frase clave: aparece en el aviso legal de casi todos los correos
  («Los Datos Personales serán tratados…»).

Uso:  python -m sibe.areas --perfiles data/profiles/perfiles_reales.csv [--corpus data/processed/corpus.csv]
imprime, por perfil, qué áreas se reconocen y en cuántas convocatorias del corpus aparece cada una.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Iterable

import pandas as pd

from sibe.schema import es_vacio, normalizar

# área -> frases clave (en minúsculas y sin tildes; se comparan como palabra completa)
AREAS: dict[str, tuple[str, ...]] = {
    "inteligencia_artificial": (
        "inteligencia artificial", "ia", "machine learning", "aprendizaje automatico", "aprendizaje de maquina",
        "aprendizaje profundo", "deep learning", "redes neuronales", "modelos de lenguaje", "llm",
        "vision por computador", "vision artificial", "procesamiento de lenguaje natural", "nlp",
    ),
    "ciencia_de_datos": (
        "ciencia de datos", "analitica de datos", "analisis de datos", "big data", "mineria de datos",
        "bases de datos", "base de datos", "data science", "estadistica", "visualizacion de datos",
    ),
    "software": (
        "software", "programacion", "desarrollo web", "desarrollo de aplicaciones", "aplicaciones moviles",
        "full stack", "fullstack", "backend", "frontend", "ingenieria de software", "desarrollador", "desarrolladora",
    ),
    "ciberseguridad": (
        "ciberseguridad", "seguridad informatica", "seguridad de la informacion", "hacking", "pentesting",
        "ctf", "criptografia", "seguridad digital",
    ),
    "devops": (
        "devops", "docker", "kubernetes", "contenedores", "computacion en la nube", "nube", "cloud",
        "integracion continua", "ci/cd", "infraestructura de ti", "sistemas distribuidos",
    ),
    "robotica": ("robotica", "robot", "robots", "automatizacion", "sistemas embebidos", "internet de las cosas", "iot"),
    "emprendimiento": ("emprendimiento", "emprendedor", "emprendedores", "startup", "startups"),
    "idiomas": ("idiomas", "ingles", "frances", "aleman", "portugues", "lengua extranjera", "lenguas extranjeras"),
    "salud": ("salud", "medicina", "enfermeria", "clinica", "hospital", "biomedica"),
    "ambiente": ("ambiental", "sostenibilidad", "cambio climatico", "biodiversidad", "conservacion"),
    "economia_finanzas": ("economia", "finanzas", "financiero", "financiera", "negocios", "administracion de empresas"),
    "arte_diseno": ("arte", "arte digital", "diseno", "diseno grafico", "musica", "audiovisual", "cultura"),
    "ciencias_sociales": ("ciencias sociales", "ciencias humanas", "antropologia", "sociologia", "politica publica", "educacion", "paz"),
}

# Nombres que ya se usan en los perfiles y se leen como un área del vocabulario.
ALIAS: dict[str, str] = {
    "datos": "ciencia_de_datos",
    "data": "ciencia_de_datos",
    "analitica": "ciencia_de_datos",
    "ia": "inteligencia_artificial",
    "inteligencia artificial": "inteligencia_artificial",
    "ml": "inteligencia_artificial",
    "desarrollo_de_software": "software",
    "desarrollo": "software",
    "seguridad": "ciberseguridad",
    "seguridad_informatica": "ciberseguridad",
    "nube": "devops",
    "cloud": "devops",
}


def canonizar_area(nombre: str) -> str:
    """'Inteligencia Artificial' / 'inteligencia_artificial' / 'ia' -> 'inteligencia_artificial'."""
    n = normalizar(nombre).replace(" ", "_")
    if n in AREAS:
        return n
    return ALIAS.get(n, ALIAS.get(n.replace("_", " "), n))


def lista_de_areas(valor) -> list[str]:
    """'a|b, c' -> áreas canónicas, sin repetidas y en orden."""
    if es_vacio(valor):
        return []
    partes = str(valor).replace("|", ",").replace(";", ",").split(",")
    out: list[str] = []
    for p in partes:
        a = canonizar_area(p) if p.strip() else ""
        if a and a not in out:
            out.append(a)
    return out


def frases_de_area(area: str) -> tuple[str, ...]:
    a = canonizar_area(area)
    return AREAS.get(a, (a.replace("_", " "),))


def _patron(frases: Iterable[str]) -> re.Pattern:
    alternativas = "|".join(re.escape(f) for f in sorted(frases, key=len, reverse=True))
    return re.compile(rf"(?<![a-z0-9])(?:{alternativas})(?![a-z0-9])")


_PATRONES: dict[str, re.Pattern] = {}


def area_en_texto(area: str, texto: str) -> bool:
    """¿El texto menciona el área? `texto` ya normalizado (minúsculas, sin tildes)."""
    a = canonizar_area(area)
    if a not in _PATRONES:
        _PATRONES[a] = _patron(frases_de_area(a))
    return bool(_PATRONES[a].search(texto))


def desconocidas(areas: Iterable[str]) -> list[str]:
    """Áreas del perfil que no están en el vocabulario (se buscan por su nombre literal)."""
    return [a for a in areas if a not in AREAS]


def cobertura(corpus: pd.DataFrame, areas: Iterable[str], largo: int = 1500) -> dict[str, int]:
    """Cuántas convocatorias del corpus mencionan cada área (asunto + primeros `largo` caracteres)."""
    textos = [normalizar(f"{a or ''} {str(t or '')[:largo]}") for a, t in zip(corpus["asunto"], corpus["texto_limpio"])]
    return {a: sum(area_en_texto(a, t) for t in textos) for a in areas}


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Revisa las áreas temáticas de los perfiles contra el vocabulario y el corpus.")
    p.add_argument("--perfiles", nargs="+", default=["data/profiles/perfiles_reales.csv", "data/profiles/perfiles_sinteticos.csv"])
    p.add_argument("--corpus", default="data/processed/corpus.csv")
    a = p.parse_args(argv)
    corpus = None
    if Path(a.corpus).exists():
        corpus = pd.read_csv(a.corpus, dtype=str, keep_default_na=False)
    print(f"Vocabulario: {', '.join(AREAS)}")
    for ruta in a.perfiles:
        if not Path(ruta).exists():
            print(f"\n(no existe {ruta})")
            continue
        df = pd.read_csv(ruta, dtype=str, keep_default_na=False, sep=None, engine="python")
        for _, fila in df.iterrows():
            crudas = [x for x in re.split(r"[|;,]", fila.get("areas_tematicas", "")) if x.strip()]
            areas = lista_de_areas(fila.get("areas_tematicas", ""))
            print(f"\n{fila.get('perfil_id', '?')}: {len(areas)} áreas")
            for c, canon in zip(crudas, [canonizar_area(x) for x in crudas]):
                if canon != normalizar(c).replace(" ", "_"):
                    print(f"  '{c.strip()}' se lee como '{canon}'")
            for ar in desconocidas(areas):
                print(f"  AVISO: '{ar}' no está en el vocabulario; solo se busca ese nombre literal")
            if corpus is not None and areas:
                for ar, n in cobertura(corpus, areas).items():
                    print(f"  {ar}: aparece en {n} de {len(corpus)} convocatorias")
            elif not areas:
                print("  sin áreas (el rasgo de área queda en 0)")


if __name__ == "__main__":
    main()
