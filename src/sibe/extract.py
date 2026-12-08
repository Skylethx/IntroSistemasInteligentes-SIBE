"""Extracción de campos de una convocatoria con reglas y expresiones regulares.

Cada valor extraído viene con su **evidencia**: el fragmento literal del texto de
donde salió. Eso sirve para tres cosas: la interfaz muestra el fragmento, el LLM
solo cita lo que está ahí, y el chequeo de fidelidad puede verificar que el valor
se apoya en el texto.

Principios (ver GUIA_DEL_PROYECTO.md, sección 9):
  - **Abstenerse es mejor que equivocarse.** Una fecha mal dicha con seguridad es peor
    que «no encontrada». Si hay dos candidatos igual de buenos, no se elige ninguno.
  - Las convenciones son las de `docs/guia_etiquetado.md`, etiqueta B: fecha ISO,
    `nivel` con `;`, `avance_min`/`avance_max` en porcentaje, `NA` = vacío.
  - La fecha sin año se completa con el año de la fecha de referencia (la de
    publicación del correo), salvo que el mes ya haya pasado: entonces, el año siguiente.
  - Un boletín (varias convocatorias en un solo correo) no se extrae: no hay un único
    valor correcto por campo.

Campos cubiertos, de más a menos fiables: fecha_cierre, nivel, papa_min, avance_min /
avance_max, semestre, tipo_oportunidad, requisitos_en_cuerpo. `programas` solo cuando
dice «todos» o trae una línea «Programas: …»; en prosa libre se abstiene.

Las reglas se afinan mirando SOLO la partición de entrenamiento. La prueba se mide una vez.
"""

from __future__ import annotations

import argparse
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from typing import Iterable, Optional

import pandas as pd

from sibe.evaluate import exactitud_campo, exactitud_por_formato
from sibe.schema import a_numero, es_vacio, parsear_fecha

CAMPOS = (
    "fecha_cierre",
    "nivel",
    "programas",
    "avance_min",
    "avance_max",
    "papa_min",
    "semestre",
    "tipo_oportunidad",
    "requisitos_en_cuerpo",
)
FORMATOS = ("estructurado", "prosa", "solo_enlace", "boletin")

CARACTERES_ANALIZADOS = 4000
MAX_EVIDENCIA = 160


@dataclass(frozen=True)
class Hallazgo:
    valor: str
    evidencia: str  # fragmento literal del texto original
    regla: str  # nombre corto de la regla que lo produjo (para depurar y explicar)


# --------------------------------------------------------------------------
# Utilidades de texto
# --------------------------------------------------------------------------


def _plano(texto: str) -> str:
    """Minúsculas y sin tildes, **conservando el largo** (para poder cortar el original)."""
    out = []
    for ch in texto:
        base = unicodedata.normalize("NFD", ch)[0]
        out.append(base.lower() if len(base.lower()) == 1 else base)
    return "".join(out)


def _recorte(texto: str, ini: int, fin: int) -> str:
    """Fragmento texto[ini:fin] ampliado a palabras completas, con espacios colapsados."""
    ini, fin = max(0, ini), min(len(texto), fin)
    while ini > 0 and not texto[ini - 1].isspace():
        ini -= 1
    while fin < len(texto) and not texto[fin].isspace():
        fin += 1
    frag = re.sub(r"\s+", " ", texto[ini:fin]).strip()
    return frag[:MAX_EVIDENCIA]


def _inicio_de_oracion(plano: str, pos: int, max_atras: int = 90) -> int:
    corte = max(0, pos - max_atras)
    ultimo = corte
    for m in re.finditer(r"[.!?]\s|\n", plano[corte:pos]):
        ultimo = corte + m.end()
    return ultimo


# --------------------------------------------------------------------------
# Fechas
# --------------------------------------------------------------------------

_MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
    "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
    "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8,
    "sept": 9, "sep": 9, "oct": 10, "nov": 11, "dic": 12,
}
_MES_RE = "(?:" + "|".join(sorted(_MESES, key=len, reverse=True)) + ")"
_RE_TXT = re.compile(rf"\b(\d{{1,2}})\s*(?:de\s+)?({_MES_RE})\b\.?(?:\s*(?:de|del|,)?\s*(20\d{{2}})\b)?")
_RE_NUM = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b")
_RE_ISO = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
# «del 26 al 30 de noviembre»: el primer día no repite el mes.
_RE_RANGO_DIAS = re.compile(
    rf"\b(\d{{1,2}})\s*(?:al|a|-)\s*(\d{{1,2}})\s*(?:de\s+)?({_MES_RE})\b\.?(?:\s*(?:de|del|,)?\s*(20\d{{2}})\b)?"
)
_RE_ENTRE_FECHAS = re.compile(r"^\s*(?:al|a|hasta(?:\s+el)?|-|–|—)\s*$")
_RE_Y_FECHAS = re.compile(r"^\s*y(?:\s+el)?\s*$")

# Señales (en la oración, antes de la fecha) de que es la fecha de cierre, con su fuerza.
_CIERRE = (
    (re.compile(r"fecha\s+(?:de\s+|limite\s+de\s+)?cierre|fecha\s+limite|cierre\s+de\s+(?:la\s+)?(?:convocatoria|inscripcion|inscripciones|postulacion|postulaciones)"), 3),
    (re.compile(r"(?:inscripcion|inscripciones|postulacion|postulaciones|aplicacion|recepcion\s+de\s+\w+)[^.:\n]{0,40}hasta\s+(?:el\s+|la\s+)?(?:dia\s+)?(?:(?:lunes|martes|miercoles|jueves|viernes|sabado|domingo)\s+)?$"), 3),
    (re.compile(r"\bcierre\b|\bcierra\b|\bcerrara\b"), 3),
    (re.compile(r"\bhasta\s+(?:el\s+|la\s+)?(?:dia\s+)?(?:(?:lunes|martes|miercoles|jueves|viernes|sabado|domingo)\s+)?$"), 2),
    (re.compile(r"\bplazo\b|\bvence\b|ultimo\s+dia|a\s+mas\s+tardar|antes\s+del\b"), 2),
)
# Señales de que es otra fecha (apertura, resultados, un evento...).
_OTRA = re.compile(
    r"apertura|\binicio\b|\binician\b|comienza|\bresultados?\b|publicacion\s+de|publicad[oa]|entrevista|"
    r"\bsesion\b|\btaller\b|\bevento\b|\bcharla\b|reunion|seminario|webinar|\ba\s+las\b|\bcongreso\b"
)


@dataclass
class _Fecha:
    ini: int
    fin: int
    dia: int
    mes: int
    anio: Optional[int]
    fuerza_rango: bool = False  # segunda fecha de un rango «del X al Y»
    apertura_de_rango: bool = False  # primera fecha de un rango


def _fechas_en_texto(plano: str) -> list[_Fecha]:
    encontradas: list[_Fecha] = []
    ocupado: list[tuple[int, int]] = []

    def libre(a: int, b: int) -> bool:
        return all(b <= x or a >= y for x, y in ocupado)

    for m in _RE_RANGO_DIAS.finditer(plano):
        d1, d2, mes, anio = int(m.group(1)), int(m.group(2)), _MESES[m.group(3)], m.group(4)
        if d1 < d2 <= 31 and libre(m.start(), m.end()):
            a = int(anio) if anio else None
            encontradas.append(_Fecha(m.start(1), m.end(1), d1, mes, a, apertura_de_rango=True))
            encontradas.append(_Fecha(m.start(2), m.end(), d2, mes, a, fuerza_rango=True))
            ocupado.append((m.start(), m.end()))
    for m in _RE_ISO.finditer(plano):
        if libre(m.start(), m.end()):
            encontradas.append(_Fecha(m.start(), m.end(), int(m.group(3)), int(m.group(2)), int(m.group(1))))
            ocupado.append((m.start(), m.end()))
    for m in _RE_NUM.finditer(plano):
        if libre(m.start(), m.end()):
            encontradas.append(_Fecha(m.start(), m.end(), int(m.group(1)), int(m.group(2)), int(m.group(3))))
            ocupado.append((m.start(), m.end()))
    for m in _RE_TXT.finditer(plano):
        if libre(m.start(), m.end()):
            a = int(m.group(3)) if m.group(3) else None
            encontradas.append(_Fecha(m.start(), m.end(), int(m.group(1)), _MESES[m.group(2)], a))
            ocupado.append((m.start(), m.end()))
    encontradas.sort(key=lambda f: f.ini)

    # Rango entre dos fechas completas: «del 26 de noviembre al 7 de diciembre».
    for a, b in zip(encontradas, encontradas[1:]):
        if a.apertura_de_rango or b.fuerza_rango:
            continue
        hueco = plano[a.fin : b.ini]
        antes = plano[_inicio_de_oracion(plano, a.ini) : a.ini]
        if _RE_ENTRE_FECHAS.match(hueco) and re.search(r"\b(?:del|desde|entre|de)\s+(?:el\s+)?$", antes):
            a.apertura_de_rango, b.fuerza_rango = True, True
        elif _RE_Y_FECHAS.match(hueco) and re.search(r"\bentre\s+(?:el\s+)?$", antes):
            a.apertura_de_rango, b.fuerza_rango = True, True
    return encontradas


def _resolver_fecha(f: _Fecha, referencia: Optional[date]) -> Optional[tuple[date, bool]]:
    """(fecha, año_inferido). None si no se puede decidir el año o la fecha no existe."""
    anio, inferido = f.anio, False
    if anio is None:
        if referencia is None:
            return None
        # Convención de la guía de etiquetado: año del correo, salvo que el mes ya pasó.
        anio = referencia.year + (1 if f.mes < referencia.month else 0)
        inferido = True
    try:
        return date(anio, f.mes, f.dia), inferido
    except ValueError:
        return None


def _fuerza_de_cierre(plano: str, f: _Fecha) -> int:
    """0 si no parece fecha de cierre; 2–3 según la señal."""
    if f.fuerza_rango:
        return 3
    if f.apertura_de_rango:
        return 0
    ventana = plano[_inicio_de_oracion(plano, f.ini) : f.ini]
    mejor, pos_cierre = 0, -1
    for patron, fuerza in _CIERRE:
        for m in patron.finditer(ventana):
            if fuerza > mejor or (fuerza == mejor and m.end() > pos_cierre):
                mejor, pos_cierre = fuerza, m.end()
            pos_cierre = max(pos_cierre, m.end())
    if not mejor:
        return 0
    pos_otra = max((m.end() for m in _OTRA.finditer(ventana)), default=-1)
    # Si hay señal de «otra fecha» más cerca de la fecha que la de cierre, no es de cierre.
    return mejor if pos_cierre > pos_otra else 0


def extraer_fecha_cierre(asunto: str, texto: str, referencia: Optional[date]) -> Optional[Hallazgo]:
    completo = f"{asunto}\n{texto}"[:CARACTERES_ANALIZADOS]
    plano = _plano(completo)
    candidatos: dict[date, tuple[int, _Fecha, bool]] = {}
    for f in _fechas_en_texto(plano):
        fuerza = _fuerza_de_cierre(plano, f)
        if not fuerza:
            continue
        r = _resolver_fecha(f, referencia)
        if r is None:
            continue
        d, inferido = r
        if d not in candidatos or fuerza > candidatos[d][0]:
            candidatos[d] = (fuerza, f, inferido)
    if not candidatos:
        return None
    mejor = max(v[0] for v in candidatos.values())
    top = [(d, v) for d, v in candidatos.items() if v[0] == mejor]
    if len(top) != 1:
        return None  # dos fechas igual de buenas: no se elige
    d, (_, f, inferido) = top[0]
    ini = _inicio_de_oracion(plano, f.ini)
    return Hallazgo(d.isoformat(), _recorte(completo, ini, f.fin), "fecha_cierre_inferida" if inferido else "fecha_cierre")


# --------------------------------------------------------------------------
# Nivel, programas, requisitos numéricos
# --------------------------------------------------------------------------

_NIVEL_PATRONES = (
    ("pregrado", re.compile(r"\bpregrados?\b")),
    ("posgrado", re.compile(r"\b(?:posgrados?|postgrados?|maestrias?|doctorados?|especializaci(?:on|ones))\b")),
    ("docentes", re.compile(r"\b(?:docentes|profesor(?:es|as)?)\b")),
)


# «Auxiliares docentes» y «asistentes docentes» son cargos de estudiantes, no una convocatoria para docentes.
_RE_CARGO_ESTUDIANTIL = re.compile(r"\b(?:auxiliar(?:es)?|asistentes?)\s+docentes?\b")
# Cuándo «docentes» sí marca a quién va dirigida la convocatoria (y no una simple mención).
_RE_DIRIGIDA_A_DOCENTES = re.compile(
    r"\b(?:dirigid[oa]s?|destinad[oa]s?|exclusivamente|solo|solamente|para)\s+(?:a\s+)?(?:los\s+|las\s+)?(?:docentes|profesor(?:es|as)?)\b"
    r"|\b(?:docentes|profesor(?:es|as)?)\s+(?:de\s+(?:planta|carrera)|ocasionales|de\s+catedra)\b"
)


def extraer_nivel(asunto: str, texto: str) -> Optional[Hallazgo]:
    """Niveles que nombra el texto. Reglas que salieron de los errores de entrenamiento:

    - «auxiliares/asistentes docentes» no cuenta como docentes;
    - «docentes» solo, sin una frase que diga que va dirigida a ellos, se abstiene (es una mención);
    - pregrado + posgrado + docentes juntos = abierta a todos.
    """
    completo = f"{asunto}\n{texto}"[:1500]
    plano = _plano(completo)
    plano_sin_cargos = _RE_CARGO_ESTUDIANTIL.sub(" ", plano)
    hallados, ev_ini, ev_fin = [], len(plano), 0
    for nombre, patron in _NIVEL_PATRONES:
        m = patron.search(plano_sin_cargos if nombre == "docentes" else plano)
        if m:
            hallados.append(nombre)
            if nombre != "docentes":
                ev_ini, ev_fin = min(ev_ini, m.start()), max(ev_fin, m.end())
            else:
                mm = patron.search(plano)
                if mm:
                    ev_ini, ev_fin = min(ev_ini, mm.start()), max(ev_fin, mm.end())
    if not hallados:
        return None
    if hallados == ["docentes"] and not _RE_DIRIGIDA_A_DOCENTES.search(plano_sin_cargos):
        return None
    if set(hallados) == {"pregrado", "posgrado", "docentes"}:
        valor = "todos"
    else:
        valor = ";".join(hallados)
    ini = max(0, ev_ini - 40)
    return Hallazgo(valor, _recorte(completo, ini, min(len(completo), ev_fin + 20)), "nivel")


_RE_TODOS = re.compile(
    r"\b(?:cualquier\s+(?:carrera|programa)|(?:todas?\s+las|todos\s+los)\s+(?:carreras?|programas?)(?:\s+curriculares?)?)\b"
)
_RE_LINEA_PROGRAMAS = re.compile(r"programas?(?:\s+(?:academicos?|requeridos?))*\s*:\s*([^\n.]{3,300})")


def extraer_programas(asunto: str, texto: str) -> Optional[Hallazgo]:
    completo = f"{asunto}\n{texto}"[:CARACTERES_ANALIZADOS]
    plano = _plano(completo)
    m = _RE_LINEA_PROGRAMAS.search(plano)
    if m:
        lista = completo[m.start(1) : m.end(1)].strip()
        if _RE_TODOS.search(_plano(lista)):
            return Hallazgo("todos", _recorte(completo, m.start(), m.end()), "programas_linea_todos")
        return Hallazgo(lista, _recorte(completo, m.start(), m.end()), "programas_linea")
    m = _RE_TODOS.search(plano)
    if m:
        return Hallazgo("todos", _recorte(completo, max(0, m.start() - 30), m.end() + 10), "programas_todos")
    return None


_RE_PAPA = re.compile(
    r"\b(?:papa|promedio(?:\s+(?:academico|ponderado|aritmetico|acumulado))*)"
    r"(?:\s+(?:minimo|superior|igual|mayor|no\s+inferior))*(?:\s+(?:o\s+superior|a|de|al))*\s*[:=]?\s*(?:>=|≥)?\s*(\d)[.,](\d{1,2})\b"
)


def extraer_papa(asunto: str, texto: str) -> Optional[Hallazgo]:
    completo = f"{asunto}\n{texto}"[:CARACTERES_ANALIZADOS]
    plano = _plano(completo)
    valores = {}
    for m in _RE_PAPA.finditer(plano):
        v = float(f"{m.group(1)}.{m.group(2)}")
        if 0 < v <= 5:
            valores.setdefault(v, m)
            # Otro promedio distinto un poco más adelante («3.5 para sistemas y 4.0 para medicina»):
            # los umbrales dependen del programa y no se puede elegir uno.
            for o in re.finditer(r"\b([3-5])[.,](\d{1,2})\b", plano[m.end() : m.end() + 80]):
                if float(f"{o.group(1)}.{o.group(2)}") != v:
                    return None
    if len(valores) != 1:
        return None  # ninguno, o varios distintos (p. ej. por programa)
    v, m = next(iter(valores.items()))
    return Hallazgo(f"{v:g}" if v != int(v) else f"{v:.1f}", _recorte(completo, max(0, m.start() - 20), m.end() + 10), "papa")


_PCT = r"(\d{1,3})(?:[.,]\d+)?\s*(?:%|por\s*ciento)"
_RE_ENTRE = re.compile(rf"(?:entre|desde)\s+(?:el\s+)?{_PCT}\s*(?:y|a|hasta)\s*(?:el\s+)?{_PCT}")
_RE_RANGO_PCT = re.compile(rf"(?:de|del)\s+{_PCT}\s*(?:al|a|hasta\s+el|hasta)\s*{_PCT}")
_RE_MINIMO = re.compile(rf"(?:superior|mayor|minimo|al\s+menos|igual\s+o\s+superior|no\s+menor|por\s+encima)\s*(?:a|al|de|del)?\s*(?:un\s+)?(?:el\s+)?{_PCT}")
_RE_MAXIMO = re.compile(rf"(?:inferior|menor|maximo|no\s+(?:mayor|superior)|por\s+debajo)\s*(?:a|al|de|del)?\s*(?:un\s+)?(?:el\s+)?{_PCT}")


def extraer_avance(asunto: str, texto: str) -> tuple[Optional[Hallazgo], Optional[Hallazgo]]:
    """(avance_min, avance_max). Solo mira lo que sigue a la palabra «avance»."""
    completo = f"{asunto}\n{texto}"[:CARACTERES_ANALIZADOS]
    plano = _plano(completo)
    for m in re.finditer(r"\bavance\b", plano):
        fin = min(len(plano), m.end() + 130)
        # La ventana termina en el primer punto que cierra una oración (no el decimal).
        cola = plano[m.end() : fin]
        corte = re.search(r"\.\s", cola)
        if corte:
            cola = cola[: corte.start()]
        base = m.end()
        ev = lambda a, b: _recorte(completo, m.start(), base + b)  # noqa: E731
        r = _RE_ENTRE.search(cola) or _RE_RANGO_PCT.search(cola)
        if r:
            lo, hi = int(r.group(1)), int(r.group(2))
            if 0 <= lo < hi <= 100:
                return Hallazgo(str(lo), ev(0, r.end()), "avance_rango"), Hallazgo(str(hi), ev(0, r.end()), "avance_rango")
        mn, mx = _RE_MINIMO.search(cola), _RE_MAXIMO.search(cola)
        h_min = Hallazgo(mn.group(1), ev(0, mn.end()), "avance_min") if mn and 0 <= int(mn.group(1)) <= 100 else None
        h_max = Hallazgo(mx.group(1), ev(0, mx.end()), "avance_max") if mx and 0 <= int(mx.group(1)) <= 100 else None
        if h_min or h_max:
            return h_min, h_max
    return None, None


_RE_ULTIMOS = re.compile(r"\bultimos?\s+semestres?\b|\bproxim[oa]s?\s+a\s+graduarse\b|\bproxim[oa]s?\s+a\s+egresar\b")
_RE_SEM_N = re.compile(
    r"\bsemestre\s+(\d{1,2})(?!\d)(?:\s*(?:o\s+superior|en\s+adelante|o\s+mayor|\+))?|"
    r"\b(?:a\s+partir\s+del|desde\s+el)\s+(\d{1,2})\s*(?:o|°)?\s*semestre|\b(\d{1,2})\s*(?:°|o)?\s*semestre\s+(?:en\s+adelante|o\s+superior)"
)


def extraer_semestre(asunto: str, texto: str) -> Optional[Hallazgo]:
    completo = f"{asunto}\n{texto}"[:CARACTERES_ANALIZADOS]
    plano = _plano(completo)
    m = _RE_ULTIMOS.search(plano)
    if m:
        return Hallazgo("últimos semestres", _recorte(completo, max(0, m.start() - 30), m.end() + 10), "semestre_ultimos")
    nums = {}
    for m in _RE_SEM_N.finditer(plano):
        n = int(next(g for g in m.groups() if g))
        if 1 <= n <= 14:
            nums.setdefault(n, m)
    if len(nums) == 1:
        n, m = next(iter(nums.items()))
        return Hallazgo(str(n), _recorte(completo, max(0, m.start() - 20), m.end() + 10), "semestre_n")
    return None


# --------------------------------------------------------------------------
# Tipo de oportunidad y dónde están los requisitos
# --------------------------------------------------------------------------

_TIPOS = {
    "auxiliar": re.compile(r"\bauxiliar(?:es)?\b|\bmonitor(?:es|ia|ias)?\b"),
    "pasantia": re.compile(r"\bpasantias?\b|\bpracticas?\s+(?:profesionales|empresariales)\b|\bpracticantes?\b"),
    "movilidad": re.compile(r"\bmovilidad\b|\bintercambio\b|\berasmus\b|\bdoble\s+titulacion\b"),
    "beca_credito": re.compile(r"\bbecas?\b|\bcredito\s+educativo\b|\bfinanciacion\b|\bcreditos?\s+condonables?\b"),
    "investigacion": re.compile(r"\binvestigacion\b|\bsemillero\b"),
    "concurso": re.compile(r"\bconcurso\b|\bhackathon\b|\bpremios?\b|\bretos?\b"),
}


# Cosas que parecen oportunidades pero, según el etiquetado de entrenamiento, son `otro`.
_RE_OTRO_TIPO = re.compile(
    r"\b(?:charlas?|webinar|conversatorio|conferencia|doble\s+titulacion|creditos?\s+condonables?|extension\s+solidaria)\b"
)


def extraer_tipo_oportunidad(asunto: str, texto: str) -> Optional[Hallazgo]:
    """Tipo de oportunidad. Conservador (salió de los errores de entrenamiento):

    - asunto con charla/webinar/doble titulación/créditos condonables => `otro`;
    - un tipo solo por el cuerpo necesita al menos 2 menciones; si no, se abstiene.
    """
    a, cuerpo = _plano(asunto or ""), _plano((texto or "")[:600])
    m_otro = _RE_OTRO_TIPO.search(a)
    if m_otro:
        return Hallazgo("otro", _recorte(asunto, max(0, m_otro.start() - 20), m_otro.end() + 20), "tipo_otro")
    puntos = {}
    for tipo, patron in _TIPOS.items():
        en_asunto, en_cuerpo = len(patron.findall(a)), len(patron.findall(cuerpo))
        if not en_asunto and en_cuerpo < 2:
            continue
        puntos[tipo] = 3 * en_asunto + en_cuerpo
    if not puntos:
        return None
    orden = sorted(puntos.items(), key=lambda kv: -kv[1])
    if len(orden) > 1 and orden[0][1] == orden[1][1]:
        return None
    tipo = orden[0][0]
    m = _TIPOS[tipo].search(a) or _TIPOS[tipo].search(cuerpo)
    origen = asunto if _TIPOS[tipo].search(a) else (texto or "")[:600]
    return Hallazgo(tipo, _recorte(origen, max(0, m.start() - 20), m.end() + 20), f"tipo_{tipo}")


_RE_REMITE_A_ENLACE = re.compile(
    r"(?:requisitos|detalles|terminos\s+de\s+referencia|bases|condiciones|informacion(?:\s+completa)?|mas\s+informacion)"
    r"[^.\n]{0,70}(?:enlace|link|aqui|siguiente\s+direccion|pagina)"
    r"|(?:conoce|consulta|revisa|encuentra|lee)\s+(?:los\s+)?(?:detalles|requisitos|terminos|bases)[^.\n]{0,50}(?:enlace|aqui|link)"
)
_REQUISITOS_DUROS = ("nivel", "avance_min", "avance_max", "papa_min", "semestre", "programas")


# --------------------------------------------------------------------------
# Formato y extracción completa
# --------------------------------------------------------------------------

_RE_URL = re.compile(r"https?://\S+")
_RE_ETIQUETA = re.compile(r"(?m)^\s*[A-ZÁÉÍÓÚÑ][^:\n]{2,40}:\s+\S")
_RE_BOLETIN = re.compile(r"\bboletin\b|\bnewsletter\b|resumen\s+semanal|te\s+puede\s+interesar")


def clasificar_formato(asunto: str, texto: str, urls: Iterable[str] = ()) -> str:
    """estructurado | prosa | solo_enlace | boletin (para reportar la extracción por formato)."""
    texto = "" if es_vacio(texto) else str(texto)
    n_urls = len(list(urls)) or len(_RE_URL.findall(texto))
    if _RE_BOLETIN.search(_plano(f"{asunto or ''}\n{texto[:300]}")) or n_urls >= 5:
        return "boletin"
    sin_urls = _RE_URL.sub("", texto).strip()
    if len(sin_urls) < 200:
        return "solo_enlace"
    etiquetas = len(_RE_ETIQUETA.findall(texto)) + len(re.findall(r"\.\s+[A-ZÁÉÍÓÚÑ][^:.\n]{2,30}:\s+\S", texto))
    return "estructurado" if etiquetas >= 3 else "prosa"


def extraer_campos(
    asunto: str,
    texto: str,
    fecha_referencia: Optional[date] = None,
    urls: Iterable[str] = (),
) -> dict[str, Hallazgo]:
    """Campos encontrados (solo los que se encontraron). Boletines: dict vacío."""
    asunto = "" if es_vacio(asunto) else str(asunto)
    texto = "" if es_vacio(texto) else str(texto)
    if clasificar_formato(asunto, texto, urls) == "boletin":
        return {}

    out: dict[str, Hallazgo] = {}
    for campo, h in (
        ("fecha_cierre", extraer_fecha_cierre(asunto, texto, fecha_referencia)),
        ("nivel", extraer_nivel(asunto, texto)),
        ("programas", extraer_programas(asunto, texto)),
        ("papa_min", extraer_papa(asunto, texto)),
        ("semestre", extraer_semestre(asunto, texto)),
        ("tipo_oportunidad", extraer_tipo_oportunidad(asunto, texto)),
    ):
        if h:
            out[campo] = h
    h_min, h_max = extraer_avance(asunto, texto)
    if h_min:
        out["avance_min"] = h_min
    if h_max:
        out["avance_max"] = h_max

    # Dónde están los requisitos: si lo decisivo está en el texto → «si»; si remite
    # a un enlace y el texto casi no dice nada → «solo_enlace»; si no, se abstiene.
    duros = [c for c in _REQUISITOS_DUROS if c in out]
    remite = _RE_REMITE_A_ENLACE.search(_plano(texto[:CARACTERES_ANALIZADOS]))
    if remite and len(duros) <= 1:
        out["requisitos_en_cuerpo"] = Hallazgo(
            "solo_enlace", _recorte(texto, max(0, remite.start() - 10), remite.end() + 10), "remite_a_enlace"
        )
    elif len(duros) >= 2:
        out["requisitos_en_cuerpo"] = Hallazgo("si", "; ".join(out[c].evidencia for c in duros[:2])[:MAX_EVIDENCIA], "requisitos_en_texto")
    return out


def verificar_evidencia(h: Hallazgo, texto: str, asunto: str = "") -> bool:
    """La evidencia es un fragmento del texto (salvo espacios). Para el chequeo de fidelidad."""
    base = re.sub(r"\s+", " ", f"{asunto}\n{texto}")
    partes = [p.strip() for p in h.evidencia.split("; ") if p.strip()]
    return bool(partes) and all(p in base for p in partes)


def _fecha_ref_fila(valor, respaldo: Optional[date]) -> Optional[date]:
    return parsear_fecha(valor) or respaldo


def extraer_corpus(
    df: pd.DataFrame, col_fecha: str = "fecha_publicacion", fecha_respaldo: Optional[date] = None
) -> pd.DataFrame:
    """Una fila por convocatoria: `id`, `formato`, los campos y `ev_<campo>` con la evidencia.

    Para completar el corpus sin pisar lo que ya trae (hojas): `pares.aplicar_campos(corpus, extraidos)`.
    """
    filas = []
    for r in df.to_dict("records"):
        urls = r.get("urls")
        n_urls = []
        if not es_vacio(urls):
            n_urls = re.findall(r"https?://[^\"',\]\s]+", str(urls))
        formato = clasificar_formato(r.get("asunto"), r.get("texto_limpio"), n_urls)
        hallazgos = extraer_campos(r.get("asunto"), r.get("texto_limpio"), _fecha_ref_fila(r.get(col_fecha), fecha_respaldo), n_urls)
        fila = {"id": str(r["id"]), "formato": formato}
        for c in CAMPOS:
            h = hallazgos.get(c)
            fila[c] = h.valor if h else ""
            fila[f"ev_{c}"] = h.evidencia if h else ""
        filas.append(fila)
    cols = ["id", "formato"] + list(CAMPOS) + [f"ev_{c}" for c in CAMPOS]
    return pd.DataFrame(filas, columns=cols)


# --------------------------------------------------------------------------
# Evaluación contra las etiquetas B
# --------------------------------------------------------------------------


def canonizar(campo: str, valor) -> str:
    """Lleva predicción y etiqueta a una forma comparable ('4' = '4.0', 'a;b' = 'b;a')."""
    if es_vacio(valor):
        return ""
    s = str(valor).strip()
    if campo == "fecha_cierre":
        d = parsear_fecha(s)
        return d.isoformat() if d else s.casefold()
    if campo in ("avance_min", "avance_max", "papa_min"):
        n = a_numero(s)
        return f"{n:g}" if n is not None else ""
    if campo == "nivel":
        return ";".join(sorted({_plano(x).strip().rstrip("s") for x in s.split(";") if x.strip()}))
    if campo == "semestre":
        p = _plano(s)
        if "ultim" in p or "graduar" in p:
            return "ultimos"
        n = a_numero(s)
        return f"{n:g}" if n is not None else p
    if campo == "programas":
        p = _plano(s)
        if p.strip() in {"todos", "todas"}:
            return "todos"
        return ";".join(sorted(x.strip() for x in re.split(r"[;,\n]", p) if x.strip()))
    return _plano(s).strip()


def evaluar_extraccion(extraidos: pd.DataFrame, etiquetas: pd.DataFrame, campos: Iterable[str] = CAMPOS) -> dict:
    """Exactitud por campo y, para `fecha_cierre`, por formato.

    `etiquetas` = salida de `labels.cargar_campos` (puede traer varias filas por id; se usa
    la primera con valor en cada campo). Solo cuentan los ids etiquetados.
    Devuelve {"por_campo": DataFrame, "fecha_por_formato": DataFrame}.
    """
    e = extraidos.astype({"id": str}).set_index("id")
    ids = sorted(set(e.index) & set(etiquetas["id"].astype(str)))
    if not ids:
        raise ValueError("Ningún id etiquetado aparece en la extracción")
    et = etiquetas.astype({"id": str})
    filas, reales_fecha = [], None
    cmp = pd.DataFrame(index=ids)
    for campo in campos:
        reales = []
        for i in ids:
            vals = [v for v in et.loc[et["id"] == i, campo] if not es_vacio(v)] if campo in et.columns else []
            reales.append(canonizar(campo, vals[0]) if vals else "")
        preds = [canonizar(campo, e.loc[i, campo]) for i in ids]
        cmp[f"pred_{campo}"], cmp[f"real_{campo}"] = preds, reales
        filas.append({"campo": campo, **exactitud_campo(preds, reales)})
    cmp["formato"] = [e.loc[i, "formato"] for i in ids]
    por_formato = pd.DataFrame()
    if "fecha_cierre" in list(campos):
        por_formato = exactitud_por_formato(cmp, "pred_fecha_cierre", "real_fecha_cierre", "formato")
    return {"por_campo": pd.DataFrame(filas), "fecha_por_formato": por_formato, "comparacion": cmp}


def listar_errores(cmp: pd.DataFrame, corpus: pd.DataFrame, campos: Iterable[str], maximo: int = 30) -> str:
    """Casos con valor extraído distinto del real (error seguro) o con valor extraído donde no hay (falso positivo)."""
    asunto = corpus.astype({"id": str}).set_index("id")["asunto"] if "asunto" in corpus.columns else {}
    out = []
    for campo in campos:
        if f"pred_{campo}" not in cmp.columns:
            out.append(f"{campo}: campo desconocido")
            continue
        pred, real = cmp[f"pred_{campo}"], cmp[f"real_{campo}"]
        err = cmp[(pred != "") & (real != "") & (pred != real)]
        fp = cmp[(pred != "") & (real == "")]
        out.append(f"{campo}: {len(err)} errores seguros, {len(fp)} falsos positivos")
        for nombre, g in (("  error seguro (extraído | real | formato | asunto)", err), ("  falso positivo (extraído | formato | asunto)", fp)):
            if g.empty:
                continue
            out.append(nombre)
            for i, r in list(g.iterrows())[:maximo]:
                a = str(asunto.get(i, ""))[:60] if len(asunto) else ""
                if nombre.startswith("  error"):
                    out.append(f"    {i}: {r[f'pred_{campo}']!r} | {r[f'real_{campo}']!r} | {r['formato']} | {a}")
                else:
                    out.append(f"    {i}: {r[f'pred_{campo}']!r} | {r['formato']} | {a}")
    return "\n".join(out)


def main(argv: Optional[list[str]] = None) -> None:
    from pathlib import Path

    from sibe import config
    from sibe.labels import cargar_campos

    p = argparse.ArgumentParser(description="Extrae campos del corpus y, si hay etiquetas, mide la exactitud.")
    p.add_argument("--corpus", default=str(config.CORPUS_CSV))
    p.add_argument("--salida", default="data/processed/extraidos.csv")
    p.add_argument("--etiquetas", default=str(config.LABELS_DIR))
    p.add_argument("--splits", default=str(config.SPLITS_CSV))
    p.add_argument("--fecha-respaldo", default=config.FECHA_REFERENCIA_DEMO.isoformat())
    p.add_argument("--incluir-prueba", action="store_true",
                   help="Medir también en la partición de prueba. Hacerlo UNA vez, al final.")
    p.add_argument("--errores", nargs="*", metavar="CAMPO",
                   help="Lista los casos en que el extractor se equivoca con seguridad (o inventa) en esos campos.")
    a = p.parse_args(argv)

    corpus = pd.read_csv(a.corpus, dtype=str, keep_default_na=False)
    ext = extraer_corpus(corpus, fecha_respaldo=date.fromisoformat(a.fecha_respaldo))
    Path(a.salida).parent.mkdir(parents=True, exist_ok=True)
    ext.to_csv(a.salida, index=False, encoding="utf-8")
    print(f"[OK] {len(ext)} filas -> {a.salida}")
    print(ext["formato"].value_counts().to_string())

    etiquetas, problemas = cargar_campos(a.etiquetas)
    if problemas:
        raise SystemExit("Problemas en las etiquetas de campos:\n  " + "\n  ".join(problemas))
    if etiquetas.empty:
        print("[AVISO] No hay etiquetas de campos todavía; no se mide.")
        return
    if Path(a.splits).exists():
        sp = pd.read_csv(a.splits, dtype=str, keep_default_na=False)
        permitidos = set(sp.loc[sp["particion"].isin(["entrenamiento", "prueba"] if a.incluir_prueba else ["entrenamiento"]), "id"])
        etiquetas = etiquetas[etiquetas["id"].astype(str).isin(permitidos)]
        print(f"[INFO] Midiendo en {'entrenamiento + PRUEBA' if a.incluir_prueba else 'entrenamiento'} ({len(etiquetas)} filas de etiquetas)")
    res = evaluar_extraccion(ext, etiquetas)
    cols = ["campo", "n_con_valor", "exactas", "errores_seguros", "abstenciones", "falsos_positivos", "tasa_exacta", "tasa_error_seguro"]
    print(res["por_campo"][cols].round(3).to_string(index=False))
    if len(res["fecha_por_formato"]):
        print("\nfecha_cierre por formato:")
        print(res["fecha_por_formato"][["formato", "n_con_valor", "exactas", "errores_seguros", "abstenciones"]].to_string(index=False))
    if a.errores:
        print("\n" + listar_errores(res["comparacion"], corpus, a.errores))


if __name__ == "__main__":
    main()
