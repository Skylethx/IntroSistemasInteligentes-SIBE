"""Constantes de configuración compartidas. Un solo lugar, para que lo que se reporte sea lo que se corrió.

Lo marcado POR DECIDIR todavía no está acordado por el equipo: cámbienlo aquí y en ningún otro sitio.
Los módulos con constantes propias (p. ej. `pares.DIAS_MAX`, `eligibility.SEMESTRES_ULTIMOS`)
son parte de la definición de esa pieza; se reportan en el informe.
"""

from datetime import date
from pathlib import Path

# --- Reproducibilidad ---------------------------------------------------------
SEMILLA = 42

# --- Fechas ---------------------------------------------------------------------
FECHA_SUSTENTACION = date(2026, 12, 9)
# Fecha con la que se ve el sistema en la demo (qué convocatorias siguen abiertas).
# POR DECIDIR: elegir una en la que haya varias abiertas en el corpus real.
FECHA_REFERENCIA_DEMO = date(2026, 12, 1)
# En evaluación cada convocatoria se mira «el día que se publicó» (pares.FECHA_PUBLICACION).

# --- Partición ----------------------------------------------------------------------
FRAC_PRUEBA = 0.20

# --- LLM (solo redacta la explicación) ----------------------------------------------
# Cadena exacta, sin alias flotantes. POR DECIDIR el modelo final tras ~30 casos;
# verificar que la cuenta lo tenga disponible (Consola de Anthropic).
MODELO_LLM = "claude-haiku-5-5"
MODELO_LLM_COMPARACION = "claude-sonnet-5-5"
VERSION_PROMPT = "explicacion-v1"  # sube el número cada vez que cambie el texto del prompt
TEMPERATURA_LLM = 0.0
MAX_TOKENS_LLM = 1024  # con 300 el JSON salía cortado o vacío (json_invalido en 37/40)

# --- Umbrales provisionales (se fijan ANTES de ver la prueba) ------------------------
RECALL_OBJETIVO_DETECTOR = 0.90
MIN_POSITIVOS_PRUEBA = 15
EXTRACCION_FECHAS_EXACTAS_MIN = 0.90
EXTRACCION_ERRONEAS_SEGURAS_MAX = 0.05
EXPLICACION_NO_RESPALDADA_MAX = 0.05
K_RANKING = 5

# --- Rutas (relativas a la raíz del repo) ---------------------------------------------
RAW_DIR = Path("data/raw")
CORPUS_CSV = Path("data/processed/corpus.csv")
PARES_CSV = Path("data/processed/pares.csv")
SPLITS_CSV = Path("data/splits.csv")
LABELS_DIR = Path("data/labels")
PROFILES_DIR = Path("data/profiles")
PREDICCIONES_CSV = Path("results/predicciones.csv")
CACHE_EXPLICACIONES = Path("results/cache_explicaciones.jsonl")
