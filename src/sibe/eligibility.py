"""Elegibilidad perfil–convocatoria por reglas explícitas.

Decide con tres salidas: `cumple`, `no_cumple`, `no_se_sabe`. No hay nada
aprendido aquí: las etiquetas humanas `elegible` sirven para *evaluar* estas
reglas, no para entrenarlas.

Entradas (cualquier objeto con `.get`, p. ej. un dict o una fila de pandas):
  - perfil: columnas de `data/profiles/*.csv`.
  - conv:   columnas de `data/processed/corpus.csv` (+ opcional
            `requisitos_en_cuerpo`: 'si' / 'solo_enlace', que sale del
            etiquetado o de la extracción).

Privacidad: `Razon.detalle` solo habla de lo que pide la convocatoria y del
resultado (cumple o no). Los datos del perfil van únicamente en
`Razon.interno`, que no debe enviarse a ninguna API externa.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

import pandas as pd

from sibe.schema import SEDES, a_numero, es_vacio, normalizar

CUMPLE, NO_CUMPLE, NO_SE_SABE = "cumple", "no_cumple", "no_se_sabe"
OK, FALLA, DESCONOCIDO = "ok", "falla", "desconocido"

# «Últimos semestres» se interpreta como: faltan 2 semestres o menos.
SEMESTRES_ULTIMOS = 3  # «últimos semestres» = faltan 3 o menos (con 2, un perfil de 7.º de 10 quedaba fuera)
# Un texto de programas con más palabras que esto por elemento es prosa, no lista.
MAX_PALABRAS_ITEM_PROGRAMA = 8
# Cuántos caracteres del texto se miran para detectar la sede.
CARACTERES_SEDE = 800


@dataclass
class Razon:
    campo: str
    resultado: str  # ok | falla | desconocido
    detalle: str  # seguro para enviar al LLM (sin datos del perfil)
    interno: str = ""  # con datos del perfil, solo para depurar


@dataclass
class Elegibilidad:
    estado: str  # cumple | no_cumple | no_se_sabe
    razones: list[Razon] = field(default_factory=list)

    def a_dict(self, interno: bool = False) -> dict:
        razones = []
        for r in self.razones:
            d = {"campo": r.campo, "resultado": r.resultado, "detalle": r.detalle}
            if interno:
                d["interno"] = r.interno
            razones.append(d)
        return {"estado": self.estado, "razones": razones}


# --------------------------------------------------------------------------
# Reglas por campo. Cada una devuelve None si la convocatoria no dice nada
# sobre ese campo (no hay restricción conocida).
# --------------------------------------------------------------------------

_NIVELES = {
    "pregrado": "pregrado",
    "pregrados": "pregrado",
    "posgrado": "posgrado",
    "posgrados": "posgrado",
    "postgrado": "posgrado",
    "maestria": "posgrado",
    "doctorado": "posgrado",
    "especializacion": "posgrado",
    "docente": "docente",
    "docentes": "docente",
    "profesor": "docente",
    "profesores": "docente",
    "todos": "todos",
    "todas": "todos",
}


def _niveles_pedidos(texto: Any) -> set[str]:
    palabras = re.findall(r"[a-z]+", normalizar(texto))
    return {_NIVELES[p] for p in palabras if p in _NIVELES}


def _regla_nivel(perfil, conv) -> Optional[Razon]:
    pedidos = _niveles_pedidos(conv.get("nivel"))
    if not pedidos:
        return None
    if "todos" in pedidos:
        return Razon("nivel", OK, "Abierta a todos los niveles.")
    lista = " o ".join(sorted(pedidos))
    mio = normalizar(perfil.get("nivel"))
    if not mio:
        return Razon("nivel", DESCONOCIDO, f"Pide nivel {lista}; falta el dato del perfil.")
    if mio in pedidos:
        return Razon("nivel", OK, f"Pide nivel {lista}: se cumple.", f"perfil: {mio}")
    return Razon("nivel", FALLA, f"Pide nivel {lista}: no se cumple.", f"perfil: {mio}")


def _dividir_lista(texto: Any) -> list[str]:
    """Separa por ';', ',' o salto de línea, sin partir lo que está entre paréntesis."""
    partes: list[str] = []
    actual: list[str] = []
    profundidad = 0
    for ch in str(texto):
        if ch == "(":
            profundidad += 1
        elif ch == ")":
            profundidad = max(0, profundidad - 1)
        if ch in ";,\n" and profundidad == 0:
            partes.append("".join(actual))
            actual = []
        else:
            actual.append(ch)
    partes.append("".join(actual))
    return [p.strip() for p in partes if p.strip()]


def _item_programa(item: str) -> tuple[str, set[str]]:
    """'Ingeniería de Sistemas (Bogotá)' -> ('ingenieria de sistemas', {'bogota'})."""
    sedes: set[str] = set()
    for contenido in re.findall(r"\(([^)]*)\)", item):
        n = normalizar(contenido)
        if n in SEDES:
            sedes.add(n)
    nombre = normalizar(re.sub(r"\([^)]*\)", "", item))
    return nombre, sedes


def _coincide(a: str, b: str) -> bool:
    """Iguales, o uno es prefijo de palabras completas del otro."""
    if not a or not b:
        return False
    return a == b or b.startswith(a + " ") or a.startswith(b + " ")


def _regla_programas(perfil, conv) -> Optional[Razon]:
    crudo = conv.get("programas")
    if es_vacio(crudo):
        return None
    norm = normalizar(crudo)
    if re.search(r"\b(todos|todas|cualquier)\b", norm):
        if len(norm.split()) <= MAX_PALABRAS_ITEM_PROGRAMA:
            return Razon("programas", OK, "Abierta a cualquier programa.")
        return Razon(
            "programas",
            DESCONOCIDO,
            "El texto de programas es libre y depende de otras condiciones; hay que leerlo.",
        )

    mi_prog = normalizar(perfil.get("programa"))
    mi_area = normalizar(perfil.get("area_conocimiento"))
    mi_sede = normalizar(perfil.get("sede"))
    if not mi_prog and not mi_area:
        return Razon("programas", DESCONOCIDO, "Pide ciertos programas; falta el dato del perfil.")

    items = [_item_programa(i) for i in _dividir_lista(crudo)]
    es_lista = all(len(nombre.split()) <= MAX_PALABRAS_ITEM_PROGRAMA for nombre, _ in items)
    solo_otras_sedes = False
    for nombre, sedes in items:
        if _coincide(nombre, mi_prog) or (mi_area and nombre == mi_area):
            if sedes and mi_sede and mi_sede not in sedes:
                solo_otras_sedes = True
                continue
            return Razon(
                "programas",
                OK,
                "El programa está entre los que piden: se cumple.",
                f"perfil: {mi_prog} ({mi_sede})",
            )
    if not es_lista:
        return Razon(
            "programas",
            DESCONOCIDO,
            "El texto de programas es libre y no se puede comparar con certeza.",
        )
    if solo_otras_sedes:
        return Razon(
            "programas",
            FALLA,
            "El programa solo aparece para otras sedes: no se cumple.",
            f"perfil: {mi_prog} ({mi_sede})",
        )
    return Razon(
        "programas",
        FALLA,
        "El programa no está entre los que piden: no se cumple.",
        f"perfil: {mi_prog}",
    )


def _regla_avance(perfil, conv) -> Optional[Razon]:
    minimo = a_numero(conv.get("avance_min"))
    maximo = a_numero(conv.get("avance_max"))
    if minimo is None and maximo is None:
        return None
    if minimo is not None and maximo is not None:
        pedido = f"avance entre {minimo:g} % y {maximo:g} %"
    elif minimo is not None:
        pedido = f"avance de al menos {minimo:g} %"
    else:
        pedido = f"avance de máximo {maximo:g} %"
    mio = a_numero(perfil.get("avance_pct"))
    if mio is None:
        return Razon("avance", DESCONOCIDO, f"Pide {pedido}; falta el dato del perfil.")
    # Los bordes se tratan como «cumple» (comparación inclusiva).
    if (minimo is not None and mio < minimo) or (maximo is not None and mio > maximo):
        return Razon("avance", FALLA, f"Pide {pedido}: no se cumple.", f"perfil: {mio:g} %")
    return Razon("avance", OK, f"Pide {pedido}: se cumple.", f"perfil: {mio:g} %")


def _regla_papa(perfil, conv) -> Optional[Razon]:
    minimo = a_numero(conv.get("papa_min"))
    if minimo is None:
        return None
    mio = a_numero(perfil.get("papa"))
    if mio is None:
        return Razon("papa", DESCONOCIDO, f"Pide PAPA mínimo de {minimo:g}; falta el dato del perfil.")
    if mio < minimo:
        return Razon("papa", FALLA, f"Pide PAPA mínimo de {minimo:g}: no se cumple.", f"perfil: {mio:g}")
    return Razon("papa", OK, f"Pide PAPA mínimo de {minimo:g}: se cumple.", f"perfil: {mio:g}")


def _regla_semestre(perfil, conv) -> Optional[Razon]:
    crudo = conv.get("semestre")
    if es_vacio(crudo):
        return None
    norm = normalizar(crudo)
    if "ultim" in norm or "graduarse" in norm:
        faltan = a_numero(perfil.get("semestres_para_graduarse"))
        pedido = f"estar en los últimos semestres (faltan {SEMESTRES_ULTIMOS} o menos)"
        if faltan is None:
            return Razon("semestre", DESCONOCIDO, f"Pide {pedido}; falta el dato del perfil.")
        if faltan <= SEMESTRES_ULTIMOS:
            return Razon("semestre", OK, f"Pide {pedido}: se cumple.", f"perfil: faltan {faltan:g}")
        return Razon("semestre", FALLA, f"Pide {pedido}: no se cumple.", f"perfil: faltan {faltan:g}")
    # Un número se lee como «desde el semestre N».
    n = a_numero(crudo)
    if n is None:
        return Razon("semestre", DESCONOCIDO, "El requisito de semestre está en texto libre; hay que leerlo.")
    mio = a_numero(perfil.get("semestre"))
    if mio is None:
        return Razon("semestre", DESCONOCIDO, f"Pide semestre {n:g} o superior; falta el dato del perfil.")
    if mio < n:
        return Razon("semestre", FALLA, f"Pide semestre {n:g} o superior: no se cumple.", f"perfil: {mio:g}")
    return Razon("semestre", OK, f"Pide semestre {n:g} o superior: se cumple.", f"perfil: {mio:g}")


_RE_SEDE = re.compile(
    r"\bsede\s+(?:de\s+)?("
    + "|".join(sorted((re.escape(k) for k in SEDES), key=len, reverse=True))
    + r")\b"
)


def sedes_de_convocatoria(conv) -> set[str]:
    """Sedes (claves normalizadas) a las que se dirige la convocatoria.

    Usa la columna `sede` si existe; si no, busca «Sede X» al comienzo del
    asunto y del texto. Es una heurística: una firma que diga «Sede Bogotá»
    puede restringir de más, por eso solo se mira el comienzo.
    """
    explicita = conv.get("sede")
    if not es_vacio(explicita):
        n = normalizar(explicita)
        return {k for k in SEDES if k in n}
    texto = normalizar(f"{conv.get('asunto') or ''} {str(conv.get('texto_limpio') or '')[:CARACTERES_SEDE]}")
    return set(_RE_SEDE.findall(texto))


def _regla_sede(perfil, conv) -> Optional[Razon]:
    sedes = sedes_de_convocatoria(conv)
    if not sedes:
        return None
    lista = " o ".join(SEDES[s] for s in sorted(sedes))
    mio = normalizar(perfil.get("sede"))
    if not mio:
        return Razon("sede", DESCONOCIDO, f"Se dirige a la sede {lista}; falta el dato del perfil.")
    if mio in sedes:
        return Razon("sede", OK, f"Se dirige a la sede {lista}: se cumple.", f"perfil: {mio}")
    return Razon("sede", FALLA, f"Se dirige a la sede {lista}: no se cumple.", f"perfil: {mio}")


_SI = {"si", "true", "1", "verdadero", "yes"}
_NO = {"no", "false", "0", "falso"}


def _regla_practicas(perfil, conv) -> Optional[Razon]:
    """Una pasantía es una práctica: pide estar avalado para prácticas (regla de dominio, no siempre escrita en el texto).

    Se agregó tras revisar los desacuerdos de entrenamiento (perfiles sintéticos sin aval). Si el perfil no trae el dato, es desconocido.
    """
    if normalizar(conv.get("tipo_oportunidad")) != "pasantia":
        return None
    aval = normalizar(perfil.get("avalado_practicas"))
    if aval in _SI:
        return Razon("practicas", OK, "Es una pasantía y pide estar avalado para prácticas: se cumple.", f"perfil: avalado={aval}")
    if aval in _NO:
        return Razon("practicas", FALLA, "Es una pasantía y pide estar avalado para prácticas: no se cumple.", f"perfil: avalado={aval}")
    return Razon("practicas", DESCONOCIDO, "Es una pasantía y pide estar avalado para prácticas; falta el dato del perfil.")


REGLAS: tuple[Callable[[Any, Any], Optional[Razon]], ...] = (
    _regla_sede,
    _regla_nivel,
    _regla_programas,
    _regla_avance,
    _regla_papa,
    _regla_semestre,
    _regla_practicas,
)


# --------------------------------------------------------------------------
# Decisión
# --------------------------------------------------------------------------


def evaluar_elegibilidad(perfil, conv) -> Elegibilidad:
    """Aplica todas las reglas y combina: una falla basta para `no_cumple`."""
    razones = [r for r in (regla(perfil, conv) for regla in REGLAS) if r is not None]

    if any(r.resultado == FALLA for r in razones):
        return Elegibilidad(NO_CUMPLE, razones)
    if any(r.resultado == DESCONOCIDO for r in razones):
        return Elegibilidad(NO_SE_SABE, razones)

    requisitos = normalizar(conv.get("requisitos_en_cuerpo"))
    if requisitos in {"solo_enlace", "solo enlace"}:
        razones.append(
            Razon("requisitos", DESCONOCIDO, "Los requisitos completos están en un enlace, no en el texto.")
        )
        return Elegibilidad(NO_SE_SABE, razones)
    # Que la sede sea compatible no dice nada de los requisitos: sin otra razón, no hay evidencia de que se cumplan.
    if not [r for r in razones if r.campo != "sede"]:
        if requisitos == "si":
            razones.append(Razon("requisitos", OK, "El texto no exige requisitos específicos."))
            return Elegibilidad(CUMPLE, razones)
        razones.append(Razon("requisitos", DESCONOCIDO, "No se encontraron requisitos en el texto."))
        return Elegibilidad(NO_SE_SABE, razones)
    return Elegibilidad(CUMPLE, razones)


def evaluar_pares(perfiles: pd.DataFrame, convocatorias: pd.DataFrame) -> pd.DataFrame:
    """Producto cruz perfiles × convocatorias con el resultado de las reglas.

    Columnas: perfil_id, id, elegibilidad_pred, razones (JSON, sin datos del perfil).
    """
    filas = []
    convs = convocatorias.to_dict("records")
    for perfil in perfiles.to_dict("records"):
        for conv in convs:
            res = evaluar_elegibilidad(perfil, conv)
            filas.append(
                {
                    "perfil_id": perfil.get("perfil_id"),
                    "id": conv.get("id"),
                    "elegibilidad_pred": res.estado,
                    "razones": json.dumps(res.a_dict()["razones"], ensure_ascii=False),
                }
            )
    return pd.DataFrame(filas, columns=["perfil_id", "id", "elegibilidad_pred", "razones"])
