"""Evalúa las reglas de elegibilidad contra las etiquetas humanas `elegible` (data/processed/pares.csv).

Las reglas devuelven cumple / no_cumple / no_se_sabe; la etiqueta humana, si / no / no_se_sabe.
No todo desacuerdo pesa igual, así que no se resume en un solo número:

- **Error dicho con seguridad**: la regla decide y la etiqueta es lo contrario
  (cumple vs `no`, o no_cumple vs `si`). Es el error que perjudica al estudiante.
- **Decide donde la etiqueta duda**: la regla decide y la etiqueta es `no_se_sabe`. Puede ser una regla
  que adivina o una etiqueta cauta; se revisa a mano, no se cuenta como error.
- **Abstención**: la regla dice no_se_sabe. Es un costo de cobertura, no un error. «Abstención
  innecesaria» = la etiqueta sí decide (si/no).

Perfiles reales (R*) y sintéticos (S*) se reportan por separado: se etiquetaron con criterios distintos.
Por defecto solo la partición de entrenamiento; `--incluir-prueba` la usa (una sola vez, al final).

Uso: python -m sibe.eval_elegibilidad [--pares data/processed/pares.csv] [--incluir-prueba] [--detalle]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

CUMPLE, NO_CUMPLE, NO_SE_SABE = "cumple", "no_cumple", "no_se_sabe"
ETIQUETAS = ("si", "no", "no_se_sabe")
PREDICHAS = (CUMPLE, NO_CUMPLE, NO_SE_SABE)
# Qué etiqueta humana contradice una decisión de la regla.
CONTRARIA = {CUMPLE: "no", NO_CUMPLE: "si"}


def predicha(pares: pd.DataFrame) -> pd.Series:
    """cumple / no_cumple / no_se_sabe a partir de las columnas de pares.csv."""
    out = np.where(pares["elig_cumple"].astype(float) == 1, CUMPLE,
                   np.where(pares["elig_no_cumple"].astype(float) == 1, NO_CUMPLE, NO_SE_SABE))
    return pd.Series(out, index=pares.index)


def preparar(pares: pd.DataFrame, incluir_prueba: bool = False) -> pd.DataFrame:
    """Pares etiquetados (y de entrenamiento salvo `incluir_prueba`), con la columna `pred`."""
    d = pares[pares["elegible"].notna() & (pares["elegible"].astype(str) != "")].copy()
    if "particion" in d.columns and not incluir_prueba:
        d = d[d["particion"] == "entrenamiento"]
    d["pred"] = predicha(d)
    d["real"] = d["elegible"].astype(str)
    return d


def _tasa(mask_num: pd.Series, mask_den: pd.Series) -> float:
    den = int(mask_den.sum())
    return float(mask_num[mask_den].sum() / den) if den else float("nan")


def metricas(d: pd.DataFrame) -> dict:
    decide = d["pred"] != NO_SE_SABE
    contraria = d.apply(lambda r: CONTRARIA.get(r["pred"]) == r["real"], axis=1) if len(d) else pd.Series(dtype=bool)
    duda = decide & (d["real"] == "no_se_sabe")
    abst = d["pred"] == NO_SE_SABE
    cumple = d["pred"] == CUMPLE
    return {
        "n": len(d),
        "decide": int(decide.sum()),
        "error_seguro": _tasa(contraria, decide),
        "errores_seguros": int(contraria.sum()) if len(d) else 0,
        "decide_donde_dudan": int(duda.sum()),
        "abstencion": float(abst.mean()) if len(d) else float("nan"),
        "abstencion_innecesaria": _tasa(abst & (d["real"] != "no_se_sabe"), d["real"] != "no_se_sabe"),
        "precision_cumple": _tasa(d["real"] == "si", cumple),
        "recall_si": _tasa(cumple, d["real"] == "si"),
    }


def ic_error_seguro(d: pd.DataFrame, n_boot: int = 1000, semilla: int = 42) -> tuple[float, float]:
    """Intervalo del 95 % del error dicho con seguridad, remuestreando por grupo de duplicados."""
    decide = d["pred"] != NO_SE_SABE
    d = d[decide]
    if d.empty:
        return float("nan"), float("nan")
    err = d.apply(lambda r: CONTRARIA.get(r["pred"]) == r["real"], axis=1).astype(float)
    grupos = d["grupo_dup"].astype(str) if "grupo_dup" in d.columns else pd.Series(range(len(d)), index=d.index)
    suma = err.groupby(grupos).sum()
    cuenta = err.groupby(grupos).count()
    rng = np.random.default_rng(semilla)
    idx = rng.integers(0, len(suma), size=(n_boot, len(suma)))
    s, c = suma.values[idx].sum(axis=1), cuenta.values[idx].sum(axis=1)
    tasas = s / c
    return float(np.percentile(tasas, 2.5)), float(np.percentile(tasas, 97.5))


def matriz(d: pd.DataFrame) -> pd.DataFrame:
    return pd.crosstab(d["real"].astype(pd.CategoricalDtype(ETIQUETAS)), d["pred"].astype(pd.CategoricalDtype(PREDICHAS)),
                       rownames=["etiqueta"], colnames=["regla"], dropna=False)


def _f(x: float) -> str:
    return "n/d" if x != x else f"{x:.0%}"


def informe(pares: pd.DataFrame, incluir_prueba: bool = False, detalle: bool = False) -> str:
    d = preparar(pares, incluir_prueba)
    out = [f"Elegibilidad: {len(d)} pares etiquetados ({'entrenamiento y prueba' if incluir_prueba else 'solo entrenamiento'})"]
    if d.empty:
        return "\n".join(out + ["  (no hay pares etiquetados)"])
    for nombre, mascara in (("Perfiles reales (R*)", d["perfil_id"].str.startswith("R")),
                            ("Perfiles sintéticos (S*)", d["perfil_id"].str.startswith("S"))):
        g = d[mascara]
        if g.empty:
            continue
        m = metricas(g)
        lo, hi = ic_error_seguro(g)
        out.append(f"\n{nombre}: n={m['n']}")
        out.append(matriz(g).to_string())
        out.append(f"  La regla decide en {m['decide']} de {m['n']} pares; abstención {_f(m['abstencion'])}"
                   f" (innecesaria, con etiqueta que sí decide: {_f(m['abstencion_innecesaria'])})")
        out.append(f"  Error dicho con seguridad: {m['errores_seguros']} de {m['decide']} = {_f(m['error_seguro'])}"
                   f" (IC 95 %: {_f(lo)}–{_f(hi)})")
        out.append(f"  Decide donde la etiqueta dice no_se_sabe: {m['decide_donde_dudan']} pares (revisar, no cuenta como error)")
        out.append(f"  Cuando dice «cumple», la etiqueta es `si` en {_f(m['precision_cumple'])}; de los `si`, la regla acierta {_f(m['recall_si'])}")
        if mascara is not None and nombre.startswith("Perfiles s") and (g["real"] == "si").sum() < 5:
            out.append(f"  AVISO: solo {(g['real'] == 'si').sum()} etiquetas `si`; la precisión de «cumple» no se puede medir con esto.")
        if len(g["perfil_id"].unique()) > 1:
            out.append("  Por perfil (decide / errores seguros / abstención):")
            for pid, gg in g.groupby("perfil_id"):
                mm = metricas(gg)
                out.append(f"    {pid}: n={mm['n']}, decide={mm['decide']}, errores={mm['errores_seguros']}, abstención={_f(mm['abstencion'])}")
        if detalle:
            malos = g[g.apply(lambda r: CONTRARIA.get(r["pred"]) == r["real"], axis=1)]
            out.append("  Errores dichos con seguridad (perfil, id, regla, etiqueta):")
            out += [f"    {r.perfil_id}  {r.id}  {r.pred}  {r.real}" for r in malos.itertuples()][:40]
            dudas = g[(g["pred"] != NO_SE_SABE) & (g["real"] == "no_se_sabe")]
            out.append(f"  Decide donde la etiqueta duda ({len(dudas)}), primeros 20:")
            out += [f"    {r.perfil_id}  {r.id}  {r.pred}" for r in dudas.itertuples()][:20]
    return "\n".join(out)


def causa_abstencion(perfil, conv) -> str:
    """Por qué la regla dice no_se_sabe (el primer motivo de desconocido)."""
    from sibe.eligibility import DESCONOCIDO, evaluar_elegibilidad

    for r in evaluar_elegibilidad(perfil, conv).razones:
        if r.resultado != DESCONOCIDO:
            continue
        d = r.detalle.lower()
        if r.campo == "requisitos":
            return "requisitos solo en enlace" if "enlace" in d else "sin requisitos encontrados en el texto"
        if "falta el dato del perfil" in d:
            return f"{r.campo}: falta el dato del perfil"
        if "libre" in d:
            return f"{r.campo}: texto libre en la convocatoria"
        return f"{r.campo}: {r.detalle[:50]}"
    return "(sin motivo)"


def diagnostico(pares: pd.DataFrame, corpus: pd.DataFrame, perfiles: pd.DataFrame, incluir_prueba: bool = False) -> str:
    """De los pares donde la etiqueta decide (si/no) y la regla se abstiene, ¿por qué se abstuvo y de qué fuente son?

    `corpus` debe traer ya los campos etiquetados (pares.aplicar_campos), como en pares.csv.
    """
    d = preparar(pares, incluir_prueba)
    d = d[d["real"].isin(["si", "no"]) & (d["pred"] == NO_SE_SABE)]
    if d.empty:
        return "Diagnóstico: no hay pares donde la etiqueta decida y la regla se abstenga."
    convs = {str(r["id"]): r for r in corpus.to_dict("records")}
    perfs = {str(r["perfil_id"]): r for r in perfiles.to_dict("records")}
    filas = []
    for r in d.itertuples():
        conv, perfil = convs.get(str(r.id)), perfs.get(str(r.perfil_id))
        if conv is None or perfil is None:
            continue
        fuente = "hoja" if str(conv.get("fuente", "")).startswith("hoja") else "correo"
        filas.append({"perfil": r.perfil_id, "etiqueta": r.real, "fuente": fuente, "causa": causa_abstencion(perfil, conv),
                      "tipo": "real" if str(r.perfil_id).startswith("R") else "sintetico"})
    t = pd.DataFrame(filas)
    ejemplos = sorted({(r.id, str(convs[str(r.id)].get("programas", ""))[:110]) for r in d.itertuples()
                       if str(r.id) in convs and str(r.perfil_id) in perfs
                       and "programas: texto libre" in causa_abstencion(perfs[str(r.perfil_id)], convs[str(r.id)])})
    out = [f"Diagnóstico de la abstención innecesaria: {len(t)} pares (etiqueta si/no, regla no_se_sabe)"]
    for tipo, g in t.groupby("tipo"):
        out.append(f"\n{tipo}: {len(g)} pares")
        tabla = pd.crosstab(g["causa"], [g["fuente"], g["etiqueta"]])
        tabla[("total", "")] = tabla.sum(axis=1)
        out.append(tabla.sort_values("total", ascending=False).to_string())
    if ejemplos:
        out.append(f"\nTextos de `programas` que la regla no pudo comparar ({len(ejemplos)} convocatorias, primeros 15):")
        out += [f"  {i}: {txt}" for i, txt in ejemplos[:15]]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> None:
    from sibe import config

    p = argparse.ArgumentParser(description="Evalúa las reglas de elegibilidad contra las etiquetas humanas.")
    p.add_argument("--pares", default=str(config.PARES_CSV))
    p.add_argument("--incluir-prueba", action="store_true", help="Usa también la partición de prueba (solo al final).")
    p.add_argument("--detalle", action="store_true", help="Lista los pares en desacuerdo.")
    p.add_argument("--diagnostico", action="store_true",
                   help="Explica por qué la regla se abstiene donde la etiqueta sí decide (por causa y fuente).")
    a = p.parse_args(argv)
    if not Path(a.pares).exists():
        raise SystemExit(f"No existe {a.pares}. Corra primero: python -m sibe.pares")
    pares = pd.read_csv(a.pares, dtype={"id": str, "perfil_id": str, "grupo_dup": str}, keep_default_na=True)
    print(informe(pares, a.incluir_prueba, a.detalle))
    if a.diagnostico:
        from sibe.labels import cargar_campos
        from sibe.pares import aplicar_campos

        corpus = pd.read_csv(config.CORPUS_CSV, dtype=str, keep_default_na=False)
        campos, _ = cargar_campos(config.LABELS_DIR)
        corpus = aplicar_campos(corpus, campos)
        archivos = sorted(Path(config.PROFILES_DIR).glob("*.csv"))
        perfiles = pd.concat([pd.read_csv(f, dtype=str, keep_default_na=False) for f in archivos], ignore_index=True)
        print("\n" + diagnostico(pares, corpus, perfiles, a.incluir_prueba))


if __name__ == "__main__":
    main()
