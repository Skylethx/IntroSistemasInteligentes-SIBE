# Demo de SIBE: cómo prepararla y qué llevar

La interfaz **solo lee** `results/predicciones.csv`. No usa red, ni la clave de Anthropic, ni los datos crudos.
Todo lo que usa internet se hace antes, en el computador de ustedes.

## 1. Preparar (en su computador, con internet)

```
python -m sibe.extract          # campos extraídos por código -> data/processed/extraidos.csv
python -m sibe.pares            # pares.csv (necesario para entrenar el ranking)
python -m sibe.rank --entrenar-con-todo     # SOLO después de la medición final; guarda results/modelo_interes.json
python -m sibe.demo --perfiles R1 R2 R3 S4 S6 --k 6 --excluidas 2
```

`sibe.demo` elige, por perfil, las 6 mejores convocatorias vigentes a la fecha de la demo (`config.FECHA_REFERENCIA_DEMO`,
o `--fecha AAAA-MM-DD`), sin duplicados, más 2 excluidas para mostrar el «por qué no». Genera las explicaciones con el
LLM si hay clave (`ANTHROPIC_API_KEY` en `.env`) y, si no, con la plantilla fija. Al final imprime cuántas fueron del LLM y
cuántas de plantilla, y los estados de elegibilidad por perfil.

Revisen la salida: si un perfil queda sin ninguna convocatoria en «Cumple» o «No se sabe», cambien `--fecha` a un día con
más convocatorias vigentes. La fecha de la demo se decide una vez y se escribe en el informe.

## 2. Revisar las explicaciones

```
python -m sibe.explain --fidelidad
```

Muestra cuántas explicaciones del LLM tuvieron algún dato no respaldado. Esas se muestran con la plantilla fija
(`origen = plantilla_por_fidelidad`), nunca con el texto del LLM.

## 3. Probar la interfaz

```
streamlit run app/streamlit_app.py
```

Abre `http://localhost:8501`. Elijan un perfil real y uno sintético, abran «¿Por qué?» de una tarjeta, prueben los filtros.

## 4. Qué llevar al computador de la sustentación

- El repositorio (o una carpeta con `app/`, `src/`, `requirements.txt`) y **`results/predicciones.csv`**. Nada más.
- `pip install -r requirements.txt` con antelación (si no hay internet allá, lleven la carpeta `.venv` ya instalada
  o instalen la víspera en ese mismo computador).
- Una **captura de pantalla** y un **video de 60 s** de la demo ya grabados, por si falla el computador o el proyector.
- `results/predicciones.csv` copiado también en un USB o en la nube.

No necesitan `data/raw`, `data/processed` ni los perfiles reales en ese computador. Los perfiles reales **no** deben subirse al
repositorio.

## 5. Guion de 60 segundos

1. (10 s) Perfil real. «Estas son las convocatorias de correos y hojas de la UNAL, ordenadas por afinidad con mis intereses.»
2. (20 s) Una tarjeta en «Cumple»: leer la explicación y abrir «¿Por qué?» para mostrar las reglas.
3. (15 s) Una tarjeta en «No se sabe»: «nada me excluye, pero falta información: el sistema lo dice en vez de adivinar».
4. (15 s) Una en «No cumple»: «aquí sí dice con seguridad por qué no». Cambiar a un perfil sintético para mostrar que cambia.

## 6. Si algo falla

- **No hay internet:** la interfaz no la necesita.
- **No abre Streamlit:** muestren la captura o el video.
- **Falta `predicciones.csv`:** la interfaz lo avisa; generen con `python -m sibe.demo --sin-llm --sin-detector`.
