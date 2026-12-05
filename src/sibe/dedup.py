"""Agrupación de duplicados: misma convocatoria = mismo `grupo_dup`.

Una convocatoria llega varias veces: la misma lista en tres buzones, un
recordatorio, un correo y la fila de una hoja. Para que la partición
entrenamiento/prueba no tenga fugas, todo eso debe quedar en un solo grupo.

Modelo: componentes conexas (union-find). Cada fila genera «claves»; dos filas
que comparten una clave van al mismo grupo, y la unión es transitiva.

Claves:
  cod:  código de convocatoria (2026-0066, 2026-C2322) en el asunto o el comienzo del texto.
  url:  enlace específico (formulario, archivo de Drive). Se ignoran:
          - redes sociales, páginas de inicio y imágenes;
          - enlaces «genéricos»: los que aparecen en filas con más de
            MAX_ASUNTOS_POR_URL asuntos distintos (portales compartidos por
            muchas convocatorias, o el mismo formulario para toda una hoja);
          - los de una fila «concentrador» (boletín con muchos enlaces).
  txt:  asunto sin prefijos de recordatorio + comienzo del texto: copias del
        mismo mensaje sin códigos ni enlaces.

El nombre del grupo es `dup_` + hash del `id` más pequeño del componente.
IMPORTANTE: depende de las filas que se le pasen. Para comparar dos conjuntos
(p. ej. el corpus y la muestra sin filtro) hay que agruparlos JUNTOS (concat),
no por separado, o la misma convocatoria recibe nombres distintos.
"""

from __future__ import annotations

import hashlib
import json
import re
import warnings
from collections import defaultdict
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse

import pandas as pd

from sibe.schema import es_vacio, normalizar

RE_CODIGO = re.compile(r"\b(202\d-[a-z]?\d{3,5})\b", re.IGNORECASE)
CARACTERES_CODIGO = 800
CARACTERES_TEXTO_CLAVE = 300

MAX_CLAVES_POR_FILA = 3  # más códigos o enlaces que esto = fila «concentrador»
MAX_ASUNTOS_POR_URL = 3  # más asuntos distintos que esto = enlace genérico
TAM_ALERTA = 25  # un grupo más grande que esto merece revisión a mano

HOSTS_IGNORADOS = {
    "facebook.com", "twitter.com", "x.com", "linkedin.com", "youtube.com",
    "youtu.be", "instagram.com", "wa.me", "t.me", "tiktok.com",
}
EXTENSIONES_IGNORADAS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico")
PARAMETROS_RASTREO = {"fbclid", "gclid", "mc_cid", "mc_eid"}


def _asunto_base(asunto: Any) -> str:
    """Asunto sin «Re:», «Recordatorio:», «Último plazo», etc., y sin puntuación."""
    s = normalizar(asunto)
    previo = None
    while previo != s:
        previo = s
        s = re.sub(r"^[^\w]+", "", s)
        s = re.sub(r"^(re|rv|fwd|fw|recordatorio)\s*:\s*", "", s)
        s = re.sub(r"^(ultimo plazo|es hoy|ya esta disponible)\b[\s:!.\-]*", "", s)
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _normalizar_url(url: Any) -> str | None:
    """host + ruta (+ parámetros que no son de rastreo). None si no sirve de clave."""
    try:
        p = urlparse(str(url).strip())
    except ValueError:
        return None
    if p.scheme not in ("http", "https"):
        return None
    host = p.netloc.lower().split(":")[0].removeprefix("www.")
    if not host or any(host == h or host.endswith("." + h) for h in HOSTS_IGNORADOS):
        return None
    ruta = p.path.rstrip("/")
    if ruta.lower().endswith(EXTENSIONES_IGNORADAS):
        return None
    consulta = sorted(
        (k, v)
        for k, v in parse_qsl(p.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in PARAMETROS_RASTREO
    )
    if not ruta and not consulta:
        return None  # página de inicio
    clave = host + ruta
    return clave + ("?" + urlencode(consulta) if consulta else "")


def _lista_urls(valor: Any) -> list[str]:
    if isinstance(valor, (list, tuple)):
        return [str(u) for u in valor]
    if es_vacio(valor):
        return []
    try:
        datos = json.loads(valor)
    except (json.JSONDecodeError, TypeError):
        return []
    return [str(u) for u in datos] if isinstance(datos, list) else []


def _hash12(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:12]


def asignar_grupos_duplicados(
    df: pd.DataFrame,
    max_claves_por_fila: int = MAX_CLAVES_POR_FILA,
    max_asuntos_por_url: int = MAX_ASUNTOS_POR_URL,
) -> pd.DataFrame:
    """Devuelve una copia de `df` con la columna `grupo_dup`.

    Requiere las columnas `id`, `asunto`, `texto_limpio` y `urls` (lista JSON).
    """
    out = df.copy()
    n = len(out)
    if n == 0:
        out["grupo_dup"] = pd.Series(dtype=str)
        return out

    ids = [str(x) if not es_vacio(x) else f"fila_{i}" for i, x in enumerate(out["id"])]
    asuntos = [_asunto_base(a) for a in out["asunto"]]
    textos = [str(t) if not es_vacio(t) else "" for t in out["texto_limpio"]]
    urls_por_fila = [
        [u for u in (_normalizar_url(x) for x in _lista_urls(v)) if u] for v in out["urls"]
    ]
    codigos_por_fila = [
        sorted({c.upper() for c in RE_CODIGO.findall(f"{a} {t[:CARACTERES_CODIGO]}")})
        for a, t in zip(out["asunto"].fillna("").astype(str), textos)
    ]

    # Enlaces genéricos: aparecen con demasiados asuntos distintos.
    asuntos_de_url: dict[str, set[str]] = defaultdict(set)
    for lista, a in zip(urls_por_fila, asuntos):
        for u in set(lista):
            asuntos_de_url[u].add(a)
    genericas = {u for u, s in asuntos_de_url.items() if len(s) > max_asuntos_por_url}

    claves_por_fila: list[set[str]] = []
    for i in range(n):
        claves: set[str] = set()
        urls = sorted({u for u in urls_por_fila[i] if u not in genericas})
        codigos = codigos_por_fila[i]
        if len(codigos) <= max_claves_por_fila:
            claves.update(f"cod:{c}" for c in codigos)
        if len(urls) <= max_claves_por_fila:
            claves.update(f"url:{u}" for u in urls)
        base = normalizar(textos[i])[:CARACTERES_TEXTO_CLAVE]
        if asuntos[i] or base:
            claves.add("txt:" + _hash12(f"{asuntos[i]}|{base}"))
        claves_por_fila.append(claves)

    padre = list(range(n))

    def buscar(x: int) -> int:
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x

    def unir(a: int, b: int) -> None:
        ra, rb = buscar(a), buscar(b)
        if ra != rb:
            padre[max(ra, rb)] = min(ra, rb)

    primera_fila: dict[str, int] = {}
    for i, claves in enumerate(claves_por_fila):
        for k in sorted(claves):
            if k in primera_fila:
                unir(primera_fila[k], i)
            else:
                primera_fila[k] = i

    miembros: dict[int, list[str]] = defaultdict(list)
    for i in range(n):
        miembros[buscar(i)].append(ids[i])
    nombre = {raiz: "dup_" + _hash12(min(lista)) for raiz, lista in miembros.items()}
    out["grupo_dup"] = [nombre[buscar(i)] for i in range(n)]

    mayor = max(len(v) for v in miembros.values())
    if mayor > TAM_ALERTA:
        warnings.warn(
            f"Hay un grupo de duplicados con {mayor} filas (> {TAM_ALERTA}): "
            "puede haber una unión indebida. Revise con reporte_grupos().",
            stacklevel=2,
        )
    return out


def reporte_grupos(df: pd.DataFrame, top: int = 5) -> dict:
    """Resumen para revisar a ojo: tamaños y cuántas filas están en grupos múltiples."""
    tam = df.groupby("grupo_dup").size().sort_values(ascending=False)
    return {
        "filas": int(len(df)),
        "grupos": int(len(tam)),
        "filas_en_grupos_multiples": int(tam[tam > 1].sum()),
        "mayores": {k: int(v) for k, v in tam.head(top).items()},
    }
