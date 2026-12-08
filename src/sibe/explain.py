"""Explicaciones: el LLM redacta, las reglas deciden, el código verifica.

Flujo de una explicación:
  1. `construir_evidencia`: lo ÚNICO que puede ver el LLM. Campos extraídos de la
     convocatoria, el resultado de cada regla (`detalle`, sin datos del perfil) y un
     fragmento corto del anuncio. El perfil crudo (PAPA, programa, semestre…) nunca sale.
  2. `generar_explicacion`: llama al modelo con el prompt versionado (`sibe.prompts`).
  3. `verificar_fidelidad`: todo número y fecha de la explicación debe aparecer en la
     evidencia, y los campos citados deben existir. Si algo falla, se muestra la
     **plantilla fija** en lugar del texto del LLM (y se guarda qué falló).

La plantilla fija es también la línea base de la explicación (guía, sección 9) y el
respaldo de la demo si no hay internet, clave o respuesta válida.

Qué NO verifica el chequeo: afirmaciones cualitativas («es para pregrado»). Eso lo
cubre la revisión manual de ~30 casos (fidelidad y utilidad de 1 a 5).

Uso desde la línea de comandos (el modelo se elige en `config.py`):
  python -m sibe.explain --probar                       # una llamada real de prueba
  python -m sibe.explain --generar --pares-ids demo.csv  # pregenera y guarda predicciones.csv
  python -m sibe.explain --fidelidad                     # resumen de lo guardado
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Optional

import pandas as pd

from sibe import config
from sibe.eligibility import CUMPLE, DESCONOCIDO, FALLA, NO_CUMPLE, NO_SE_SABE, OK, Elegibilidad, evaluar_elegibilidad
from sibe.extract import _fechas_en_texto, _plano
from sibe.prompts import obtener as obtener_prompt
from sibe.schema import es_vacio, parsear_fecha

CAMPOS_CONVOCATORIA = (
    "tipo_oportunidad", "fecha_cierre", "nivel", "programas", "avance_min", "avance_max",
    "papa_min", "semestre", "modalidad", "apoyo_economico",
)
MAX_FRAGMENTO = 300
_RE_URL = re.compile(r"https?://[^\s<>\"')\]]+")
# Frases que prometen o aconsejan (regla 3 del prompt); si aparecen se marca el problema.
_PROMESAS = re.compile(r"\b(?:te\s+aceptar|garantiz|aseguramos|seguro\s+que\s+(?:te|puedes)|no\s+dejes\s+pasar|te\s+recomendamos|deberias\s+aplicar)")


class ClienteNoDisponible(RuntimeError):
    """Falta la librería `anthropic` o la clave `ANTHROPIC_API_KEY`."""


# --------------------------------------------------------------------------
# 1. Evidencia (lo único que se envía al LLM)
# --------------------------------------------------------------------------


def _primera_url(urls: Any) -> str:
    if es_vacio(urls):
        return ""
    if isinstance(urls, (list, tuple)):
        return str(urls[0]) if urls else ""
    m = _RE_URL.search(str(urls))
    return m.group().rstrip(".,;") if m else ""


def construir_evidencia(conv, res: Elegibilidad, fecha_referencia: date) -> dict:
    """Evidencia para el LLM. `conv`: fila del corpus con los campos ya completados."""
    campos: dict[str, Any] = {"titulo": str(conv.get("asunto") or "").strip()[:160]}
    for c in CAMPOS_CONVOCATORIA:
        v = conv.get(c)
        if not es_vacio(v):
            campos[c] = str(v).strip()
    cierre = parsear_fecha(conv.get("fecha_cierre"))
    if cierre is not None:
        campos["fecha_cierre"] = cierre.isoformat()
        dias = (cierre - fecha_referencia).days
        if dias < 0:
            campos["ya_cerro"] = True
        else:
            campos["cierra_en_dias"] = dias
    enlace = _primera_url(conv.get("urls"))
    if enlace:
        campos["enlace"] = enlace
    texto = _RE_URL.sub("", str(conv.get("texto_limpio") or ""))
    fragmento = re.sub(r"\s+", " ", texto).strip()[:MAX_FRAGMENTO]
    return {
        "convocatoria": campos,
        "estado": res.estado,
        # Solo `detalle`: `interno` lleva datos del perfil y no sale de aquí.
        "reglas": [{"campo": r.campo, "resultado": r.resultado, "detalle": r.detalle} for r in res.razones],
        "fragmento": fragmento,
    }


def _campos_permitidos(ev: dict) -> set[str]:
    # También las secciones de la evidencia: citar «reglas» o «convocatoria» es citar algo que existe.
    return set(ev["convocatoria"]) | {r["campo"] for r in ev["reglas"]} | {"estado", "fragmento", "reglas", "convocatoria"}


# --------------------------------------------------------------------------
# 2. Plantilla fija (línea base y respaldo)
# --------------------------------------------------------------------------


def explicar_con_plantilla(ev: dict) -> str:
    """«Cumples: X, Y. Falta: Z. No se sabe: W.» + cierre + enlace. Determinista, sin LLM."""
    por = {OK: [], FALLA: [], DESCONOCIDO: []}
    for r in ev["reglas"]:
        por[r["resultado"]].append(r["campo"])
    partes = []
    if por[OK]:
        partes.append("Cumples: " + ", ".join(por[OK]) + ".")
    if por[FALLA]:
        partes.append("No cumples: " + ", ".join(por[FALLA]) + ".")
    if por[DESCONOCIDO]:
        partes.append("No se sabe: " + ", ".join(por[DESCONOCIDO]) + ".")
    if not partes:
        partes.append("El texto no trae requisitos que el sistema pueda comprobar.")
    c = ev["convocatoria"]
    if c.get("ya_cerro"):
        partes.append(f"Ya cerró (cierre: {c['fecha_cierre']}).")
    elif "fecha_cierre" in c:
        partes.append(f"Cierra el {c['fecha_cierre']}.")
    if ev["estado"] == NO_SE_SABE and c.get("enlace"):
        partes.append(f"Más información: {c['enlace']}")
    return " ".join(partes)


# --------------------------------------------------------------------------
# 3. Verificación de fidelidad
# --------------------------------------------------------------------------

_RE_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def _sin_fechas(plano: str) -> tuple[str, list]:
    """Quita del texto los tramos que son fechas y las devuelve aparte."""
    fechas = _fechas_en_texto(plano)
    out, ult = [], 0
    for f in fechas:
        out.append(plano[ult : f.ini])
        ult = f.fin
    out.append(plano[ult:])
    return " ".join(out), fechas


def _numeros(plano: str) -> set[float]:
    return {float(t.replace(",", ".")) for t in _RE_NUM.findall(plano)}


def _aplanar(valor: Any) -> str:
    return json.dumps(valor, ensure_ascii=False)


def verificar_fidelidad(explicacion: str, campos_citados: Iterable[str], ev: dict) -> list[str]:
    """Lista de problemas; vacía = fiel. Revisa fechas, números, campos citados y promesas."""
    problemas: list[str] = []
    expl_plana = _plano(explicacion)
    ev_plana = _plano(_aplanar(ev))

    # Fechas: (mes, día) deben estar en la evidencia; si traen año, el año también.
    sin_f_expl, fechas_expl = _sin_fechas(expl_plana)
    sin_f_ev, fechas_ev = _sin_fechas(ev_plana)
    permitidas = {(f.mes, f.dia, f.anio) for f in fechas_ev}
    for f in fechas_expl:
        ok = any(m == f.mes and d == f.dia and (a is None or f.anio is None or a == f.anio) for m, d, a in permitidas)
        if not ok:
            problemas.append(f"fecha_no_respaldada:{f.dia}/{f.mes}" + (f"/{f.anio}" if f.anio else ""))

    # Números fuera de las fechas.
    respaldados = _numeros(sin_f_ev)
    for n in sorted(_numeros(sin_f_expl) - respaldados):
        problemas.append(f"numero_no_respaldado:{n:g}")

    permitidos = _campos_permitidos(ev)
    for c in campos_citados:
        if c not in permitidos:
            problemas.append(f"campo_citado_inexistente:{c}")
    if _PROMESAS.search(expl_plana):
        problemas.append("promesa_o_consejo")
    if not explicacion.strip():
        problemas.append("explicacion_vacia")
    return problemas


# --------------------------------------------------------------------------
# 4. Llamada al LLM
# --------------------------------------------------------------------------


def crear_cliente():
    """Cliente de Anthropic con la clave de `.env` (`ANTHROPIC_API_KEY`). Nunca en el código."""
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:  # pragma: no cover
        pass
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise ClienteNoDisponible("Falta ANTHROPIC_API_KEY (ponla en .env)")
    try:
        import anthropic
    except ImportError as e:  # pragma: no cover
        raise ClienteNoDisponible("Falta instalar la librería `anthropic`") from e
    return anthropic.Anthropic()


def _mensajes(prompt, ev: dict) -> list[dict]:
    msgs: list[dict] = []
    for entrada, salida in prompt.EJEMPLOS:
        msgs.append({"role": "user", "content": _aplanar(entrada)})
        msgs.append({"role": "assistant", "content": _aplanar(salida)})
    msgs.append({"role": "user", "content": _aplanar(ev)})
    return msgs


def _parsear_json(texto: str) -> Optional[dict]:
    texto = texto.strip()
    texto = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto)
    for candidato in (texto, *re.findall(r"\{.*\}", texto, flags=re.S)):
        try:
            d = json.loads(candidato)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(d, dict) and isinstance(d.get("explicacion"), str):
            citados = d.get("campos_citados", [])
            d["campos_citados"] = [str(c) for c in citados] if isinstance(citados, list) else []
            return d
    return None


@dataclass
class Explicacion:
    explicacion: str  # la que se muestra (LLM si es fiel; plantilla si no)
    origen: str  # llm | plantilla | plantilla_por_fidelidad | plantilla_por_error
    explicacion_llm: str = ""  # lo que dijo el modelo, aunque no se haya usado
    campos_citados: tuple = ()
    problemas: tuple = ()
    modelo_llm: str = ""
    version_prompt: str = ""


def generar_explicacion(
    ev: dict,
    cliente=None,
    modelo: str | None = None,
    version_prompt: str | None = None,
) -> Explicacion:
    """Explicación con LLM verificada. Sin cliente: plantilla. Nunca lanza por fallas del API."""
    modelo = modelo or config.MODELO_LLM
    version = version_prompt or config.VERSION_PROMPT
    plantilla = explicar_con_plantilla(ev)
    if cliente is None:
        return Explicacion(plantilla, "plantilla", version_prompt=version)

    prompt = obtener_prompt(version)
    try:
        args = dict(model=modelo, max_tokens=config.MAX_TOKENS_LLM, system=prompt.SISTEMA, messages=_mensajes(prompt, ev))
        try:
            resp = cliente.messages.create(temperature=config.TEMPERATURA_LLM, **args)
        except TypeError:  # algunos modelos/SDK ya no aceptan `temperature`
            resp = cliente.messages.create(**args)
        texto = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text")
        if getattr(resp, "stop_reason", "") == "max_tokens":
            return Explicacion(plantilla, "plantilla_por_fidelidad", explicacion_llm=texto[:500], problemas=("json_truncado",),
                               modelo_llm=modelo, version_prompt=version)
    except Exception as e:  # red, clave, límite de uso, parámetro no soportado…
        return Explicacion(plantilla, "plantilla_por_error", problemas=(f"api:{type(e).__name__}: {str(e)[:120]}",),
                           modelo_llm=modelo, version_prompt=version)

    d = _parsear_json(texto)
    if d is None:
        return Explicacion(plantilla, "plantilla_por_fidelidad", explicacion_llm=texto[:500], problemas=("json_invalido",),
                           modelo_llm=modelo, version_prompt=version)
    problemas = verificar_fidelidad(d["explicacion"], d["campos_citados"], ev)
    if problemas:
        return Explicacion(plantilla, "plantilla_por_fidelidad", d["explicacion"], tuple(d["campos_citados"]),
                           tuple(problemas), modelo, version)
    return Explicacion(d["explicacion"], "llm", d["explicacion"], tuple(d["campos_citados"]), (), modelo, version)


# --------------------------------------------------------------------------
# 5. Caché y predicciones
# --------------------------------------------------------------------------


def _clave(ev: dict, modelo: str, version: str) -> str:
    return hashlib.sha256(f"{modelo}|{version}|{_aplanar(ev)}".encode("utf-8")).hexdigest()


class Cache:
    """JSONL clave→resultado. Evita pagar dos veces por la misma evidencia, modelo y prompt."""

    def __init__(self, ruta: Path | None):
        self.ruta = Path(ruta) if ruta else None
        self.datos: dict[str, dict] = {}
        if self.ruta and self.ruta.exists():
            for linea in self.ruta.read_text(encoding="utf-8").splitlines():
                if linea.strip():
                    d = json.loads(linea)
                    self.datos[d["clave"]] = d["resultado"]

    def get(self, clave: str) -> Optional[Explicacion]:
        r = self.datos.get(clave)
        if r is None:
            return None
        r = dict(r)
        r["campos_citados"], r["problemas"] = tuple(r["campos_citados"]), tuple(r["problemas"])
        return Explicacion(**r)

    def put(self, clave: str, e: Explicacion) -> None:
        r = {**e.__dict__, "campos_citados": list(e.campos_citados), "problemas": list(e.problemas)}
        self.datos[clave] = r
        if self.ruta:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            with self.ruta.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"clave": clave, "resultado": r}, ensure_ascii=False) + "\n")


COLUMNAS_PREDICCIONES = [
    "perfil_id", "id", "elegibilidad_pred", "razones", "score_interes", "explicacion",
    "origen", "explicacion_llm", "problemas", "modelo_llm", "version_prompt", "evidencia",
]


def explicar_pares(
    pares_ids: Iterable[tuple[str, str]],
    perfiles: pd.DataFrame,
    convocatorias: pd.DataFrame,
    fecha_referencia: date,
    cliente=None,
    cache: Cache | None = None,
    scores: dict | None = None,
    modelo: str | None = None,
    version_prompt: str | None = None,
) -> pd.DataFrame:
    """Una fila por (perfil, convocatoria) con elegibilidad, evidencia y explicación.

    Las columnas extra respecto a la guía (`origen`, `explicacion_llm`, `problemas`,
    `evidencia`) permiten medir la fidelidad del LLM aunque se haya mostrado la plantilla.
    """
    modelo = modelo or config.MODELO_LLM
    version = version_prompt or config.VERSION_PROMPT
    perfs = {str(p["perfil_id"]): p for p in perfiles.to_dict("records")}
    convs = {str(c["id"]): c for c in convocatorias.to_dict("records")}
    cache = cache if cache is not None else Cache(None)
    filas = []
    for pid, cid in pares_ids:
        perfil, conv = perfs[str(pid)], convs[str(cid)]
        res = evaluar_elegibilidad(perfil, conv)
        ev = construir_evidencia(conv, res, fecha_referencia)
        clave = _clave(ev, modelo, version)
        e = cache.get(clave) if cliente is not None else None
        if e is None:
            e = generar_explicacion(ev, cliente, modelo, version)
            # No se guardan los fallos de red ni las respuestas cortadas o ilegibles: se reintentan.
            if cliente is not None and e.origen != "plantilla_por_error" and not {"json_invalido", "json_truncado"} & set(e.problemas):
                cache.put(clave, e)
        filas.append({
            "perfil_id": pid, "id": cid, "elegibilidad_pred": res.estado,
            "razones": json.dumps(ev["reglas"], ensure_ascii=False),
            "score_interes": (scores or {}).get((pid, cid), float("nan")),
            "explicacion": e.explicacion, "origen": e.origen, "explicacion_llm": e.explicacion_llm,
            "problemas": json.dumps(list(e.problemas), ensure_ascii=False),
            "modelo_llm": e.modelo_llm, "version_prompt": e.version_prompt or version,
            "evidencia": _aplanar(ev),
        })
    return pd.DataFrame(filas, columns=COLUMNAS_PREDICCIONES)


def resumen_fidelidad(pred: pd.DataFrame) -> dict:
    """Sobre lo que dijo el LLM (no lo que se mostró): cuántas explicaciones tuvieron algún problema."""
    llm = pred[pred["explicacion_llm"].astype(str).str.len() > 0]
    n = len(llm)
    con = int((llm["problemas"].map(lambda s: len(json.loads(s)) > 0)).sum()) if n else 0
    return {
        "n_llm": n,
        "con_problemas": con,
        "tasa_no_respaldada": (con / n) if n else float("nan"),
        "umbral": config.EXPLICACION_NO_RESPALDADA_MAX,
        "mostradas_con_plantilla": int((pred["origen"] != "llm").sum()),
        "total": len(pred),
    }


def leer_explicacion(pred: pd.DataFrame, perfil_id: str, id_conv: str) -> Optional[str]:
    """Para la interfaz: la explicación guardada de un par, o None si no se pregeneró."""
    f = pred[(pred["perfil_id"].astype(str) == str(perfil_id)) & (pred["id"].astype(str) == str(id_conv))]
    return None if f.empty else str(f.iloc[0]["explicacion"])


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _evidencia_de_prueba() -> dict:
    return {
        "convocatoria": {
            "titulo": "Convocatoria de prueba - Estudiante auxiliar",
            "tipo_oportunidad": "auxiliar",
            "fecha_cierre": "2026-12-18",
            "cierra_en_dias": 13,
            "nivel": "pregrado",
            "papa_min": "3.8",
            "enlace": "https://example.org/prueba",
        },
        "estado": CUMPLE,
        "reglas": [
            {"campo": "nivel", "resultado": "ok", "detalle": "Pide nivel pregrado: se cumple."},
            {"campo": "papa", "resultado": "ok", "detalle": "Pide PAPA mínimo de 3.8: se cumple."},
        ],
        "fragmento": "Se abre la convocatoria para estudiante auxiliar de pregrado con PAPA mínimo 3.8.",
    }


def main(argv: list[str] | None = None) -> None:
    from sibe.pares import aplicar_campos

    p = argparse.ArgumentParser(description="Explicaciones SIBE")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--probar", action="store_true", help="Una llamada real con evidencia de prueba")
    g.add_argument("--generar", action="store_true", help="Pregenera explicaciones y guarda predicciones.csv")
    g.add_argument("--fidelidad", action="store_true", help="Resume la fidelidad de predicciones.csv")
    p.add_argument("--sin-llm", action="store_true", help="Solo plantilla (demo sin internet)")
    p.add_argument("--modelo", default=config.MODELO_LLM)
    p.add_argument("--pares-ids", help="CSV con columnas perfil_id,id (los pares a explicar)")
    p.add_argument("--corpus", default=str(config.CORPUS_CSV))
    p.add_argument("--extraidos", default="data/processed/extraidos.csv")
    p.add_argument("--perfiles", default=str(config.PROFILES_DIR))
    p.add_argument("--salida", default=str(config.PREDICCIONES_CSV))
    p.add_argument("--fecha", default=config.FECHA_REFERENCIA_DEMO.isoformat())
    a = p.parse_args(argv)

    if a.fidelidad:
        print(json.dumps(resumen_fidelidad(pd.read_csv(a.salida, dtype=str, keep_default_na=False)), indent=2, ensure_ascii=False))
        return

    if a.probar:
        ev = _evidencia_de_prueba()
        e = generar_explicacion(ev, crear_cliente(), a.modelo)
        print(f"modelo={e.modelo_llm} prompt={e.version_prompt} origen={e.origen}")
        print("LLM:      ", e.explicacion_llm or "(vacío)")
        print("Mostrada: ", e.explicacion)
        print("Problemas:", list(e.problemas) or "ninguno")
        print("Plantilla:", explicar_con_plantilla(ev))
        return

    if not a.pares_ids:
        raise SystemExit("--generar necesita --pares-ids")
    corpus = pd.read_csv(a.corpus, dtype=str, keep_default_na=False)
    if Path(a.extraidos).exists():
        corpus = aplicar_campos(corpus, pd.read_csv(a.extraidos, dtype=str, keep_default_na=False))
    archivos = sorted(Path(a.perfiles).glob("*.csv"))
    perfiles = pd.concat([pd.read_csv(f, dtype=str, keep_default_na=False) for f in archivos], ignore_index=True)
    ids = pd.read_csv(a.pares_ids, dtype=str, keep_default_na=False)
    cliente = None if a.sin_llm else crear_cliente()
    pred = explicar_pares(list(zip(ids["perfil_id"], ids["id"])), perfiles, corpus, date.fromisoformat(a.fecha),
                          cliente, Cache(config.CACHE_EXPLICACIONES), modelo=a.modelo)
    Path(a.salida).parent.mkdir(parents=True, exist_ok=True)
    pred.to_csv(a.salida, index=False, encoding="utf-8")
    print(f"[OK] {len(pred)} explicaciones -> {a.salida}")
    print(pred["origen"].value_counts().to_string())


if __name__ == "__main__":
    main()
