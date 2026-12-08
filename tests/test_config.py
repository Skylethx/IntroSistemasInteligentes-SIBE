import inspect
import re
from datetime import date

from sibe import config, detector, split


def test_modelo_llm_es_cadena_exacta_sin_alias():
    for m in (config.MODELO_LLM, config.MODELO_LLM_COMPARACION):
        assert re.fullmatch(r"claude-[a-z]+-\d+-\d+", m), m  # sin «-latest» ni alias flotantes


def test_version_de_prompt_y_parametros_de_reproducibilidad():
    assert config.VERSION_PROMPT
    assert config.TEMPERATURA_LLM == 0.0 and config.MAX_TOKENS_LLM <= 2000
    assert isinstance(config.SEMILLA, int)


def test_fechas_coherentes():
    assert config.FECHA_SUSTENTACION == date(2026, 12, 9)
    assert config.FECHA_REFERENCIA_DEMO <= config.FECHA_SUSTENTACION


def test_un_solo_origen_de_los_umbrales():
    assert detector.RECALL_OBJETIVO == config.RECALL_OBJETIVO_DETECTOR
    assert detector.MIN_POSITIVOS_PRUEBA == config.MIN_POSITIVOS_PRUEBA
    assert inspect.signature(split.construir_splits).parameters["frac_prueba"].default == config.FRAC_PRUEBA
