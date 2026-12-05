"""Prompts versionados del LLM. Un archivo por versión; `config.VERSION_PROMPT` elige cuál se usa.

Regla: nunca se edita una versión que ya se usó para medir algo. Se copia a `explicacion_v2.py`,
se cambia, se registra aquí y se sube `config.VERSION_PROMPT`. Así cada fila de
`results/predicciones.csv` dice con qué prompt se generó.
"""

from sibe.prompts import explicacion_v1

PROMPTS = {"explicacion-v1": explicacion_v1}


def obtener(version: str):
    if version not in PROMPTS:
        raise KeyError(f"Versión de prompt desconocida: {version!r}. Disponibles: {sorted(PROMPTS)}")
    return PROMPTS[version]
