# Flujo de etiquetado: de las hojas de Google a los resultados

Qué archivo se genera, quién lo etiqueta, dónde cae, con qué comando y qué módulo lo usa después.
Todos los comandos se corren **desde la raíz del repositorio**, con el entorno virtual activo.

*Estado: 5 de diciembre de 2026. Sustentación: miércoles 9.*

## 0. Reglas que valen para todo el flujo

- **Los CSV que bajan de Google Sheets llevan el texto de los correos.** Se guardan en `data/interim/descargas/` (la carpeta `data/interim/` está en `.gitignore`). **Nunca** en `data/labels/`.
- **`data/labels/` solo lleva ids y etiquetas**, y esa carpeta sí se sube. Ese paso lo hace `exportar_etiquetas`; no se copia a mano.
- **Tu nombre de etiquetador** va en minúsculas y sin espacios (`ana`, `juan`, `luis`). Es el que va en `--etiquetador` y queda en el nombre del archivo (`tipo_ana.csv`). Úsenlo siempre igual.
- **No vuelvan a correr `build_corpus` ni `preparar_etiquetado` con datos nuevos** una vez que empezó el etiquetado: cambian los grupos. Exportar etiquetas sí se puede repetir las veces que sea (actualiza por `id`, no duplica).
- **Etiqueten solo lo que está en su hoja.** Una celda vacía significa «pendiente», no «no aplica». Para «el texto no lo dice» se escribe `NA`.

## 1. Lo que ya existe (antes de etiquetar)

| Paso | Comando | Qué produce | Módulo |
|---|---|---|---|
| Corpus | `python -m sibe.ingest.build_corpus` | `data/processed/corpus.csv` | `ingest/build_corpus.py`, `dedup.py` |
| Partición | `python -m sibe.split --corpus data/processed/corpus.csv --salida data/splits.csv` | `data/splits.csv` (id, grupo_dup, particion, fecha_grupo, criterio) | `split.py` |
| Hojas de etiquetado | `python -m sibe.ingest.preparar_etiquetado` | 4 CSV en `data/interim/` (siguiente sección) | `ingest/preparar_etiquetado.py` |

## 2. Hojas de la fase 1 (`preparar_etiquetado`)

| Archivo en `data/interim/` | Filas | Quién | Columnas que llenas |
|---|---|---|---|
| `sheet_1_calibracion_30.csv` | 30 correos | **Los tres, los mismos 30** (cada quien en su copia) | `tipo` y, si es `convocatoria_abierta`, los campos B: `fecha_cierre`, `nivel`, `programas`, `avance_min`, `avance_max`, `papa_min`, `semestre`, `tipo_oportunidad`, `requisitos_en_cuerpo`; `nota` |
| `sheet_2_etiquetas_tipo_220.csv` | 220 correos | Repartidos: columna `asignado_a` = `integrante_1/2/3`. Cada quien etiqueta **solo** las suyas | `tipo`, `nota` |
| `sheet_3_sin_filtro_75.csv` | 75 correos de la muestra sin filtro | Repartidos con `asignado_a` (25 cada uno) | `tipo`, `nota` |
| `sheet_4_hojas_relevancia_45.csv` | 45 filas de hojas (DRE, Ingeniería) | **No se etiqueta.** Solo fija cuáles 45 hojas entran a la fase 2 | — |

Columnas de contexto (no se tocan): `id`, `muestra`, `grupo_dup`, `fuente`, `fecha_publicacion`, `remitente_o_lista`, `asunto`, `texto_limpio`, `urls`.

Valores válidos de `tipo`: `convocatoria_abierta`, `convocatoria_cerrada`, `resultado`, `evento`, `boletin`, `otro`.
`sheet_4` **no se etiqueta**: trae columnas ya mapeadas por código (`nivel`, `programas`, `papa_min`…) y quien etiqueta debe leer el texto, no esas columnas. Las hojas de relevancia buenas se generan en la fase 2.

## 3. Etiquetar la calibración (hoy)

1. Cada quien sube `sheet_1_calibracion_30.csv` a **su propia copia** en Google Sheets y etiqueta los 30.
2. Descarga («Archivo → Descargar → CSV») y guarda como `data/interim/descargas/calibracion_<nombre>.csv`.
3. Exporta a `data/labels/`:

```
python -m sibe.ingest.exportar_etiquetas data/interim/descargas/calibracion_ana.csv --etiquetador ana
```

Esto escribe `data/labels/tipo_ana.csv` (id, muestra, tipo, nota) y `data/labels/campos_ana.csv` (solo las filas abiertas). Imprime cuántas filas son nuevas y avisa de campos vacíos o filas sin etiquetar.

4. Cuando los tres exportaron, comparen:

```
python -m sibe.labels
```

Muestra: problemas de formato, **acuerdo y kappa por pareja** en `tipo` y en `fecha_cierre`, la lista de ids en desacuerdo, y los grupos de duplicados con etiquetas distintas. Si el acuerdo en `tipo` es menor de ~85 %, aclaren la regla **por escrito en `docs/guia_etiquetado.md`**, re-etiqueten los desacuerdos y vuelvan a exportar (reemplaza esas filas).

**Módulos que usan esto:** `labels.py` (carga y validación; acuerdo).

## 4. Etiquetar `tipo` (220 + 75)

Cada quien toma de `sheet_2` y `sheet_3` las filas con **su** `asignado_a`, las etiqueta, descarga y exporta:

```
python -m sibe.ingest.exportar_etiquetas data/interim/descargas/tipo220_ana.csv data/interim/descargas/sinfiltro_ana.csv --etiquetador ana --asignado integrante_1
```

(`integrante_1/2/3` ↔ quién es quién lo deciden ustedes una vez; úsenlo siempre igual.) Todo cae en el **mismo** `data/labels/tipo_ana.csv` que la calibración.

Control de calidad, antes de seguir:

```
python -m sibe.labels
```

Mira «Tipo etiquetado» y «Convocatorias abiertas por partición». Metas: **60–80 abiertas** en total y **≥ 15 abiertas en la partición de prueba**. Si en prueba hay menos de 15, se rehace el corte **antes de entrenar nada** (`python -m sibe.split ... --forzar`, p. ej. 25 % de prueba); después de ver una métrica, no.

**Módulos que usan esto:** `detector.py` (`consolidar_tipo`, `preparar_datos`), `split.py` (`positivos_en_prueba`), `ingest/preparar_fase2.py`.

## 5. Fase 2: campos y relevancia

Con `tipo` exportado (y los perfiles ya definidos en `data/profiles/`, que no se cambian durante el etiquetado):

```
python -m sibe.ingest.preparar_fase2
```

(`--n-hojas 40 --n-correos 40` si prefieren 80 convocatorias por perfil real en lugar de 90.)

| Archivo en `data/interim/` | Filas | Quién | Columnas que llenas |
|---|---|---|---|
| `sheet_5_campos_abiertas.csv` | las abiertas sin campos | Repartidas por `asignado_a` | campos B + `nota` (`NA` si el texto no lo dice) |
| `sheet_relevancia_R1.csv`, `_R2`, `_R3` | **90** (45 hojas + 45 correos abiertos), **las mismas** para los tres | **Cada quien su perfil real** | `elegible` (`si`/`no`/`no_se_sabe`), `interesa` (`si`/`no`), `nota` |
| `sheet_relevancia_S1.csv` … `_S8` | **20**, las mismas para los 8 (subconjunto de las 90, con convocatorias de prueba) | S1–S3 → `integrante_1`, S4–S6 → `integrante_2`, S7–S8 → `integrante_3` | `elegible`, `nota`. **`interesa` queda vacío** |

Las hojas de relevancia **no traen los campos mapeados por código**: hay que leer el texto. Una fila de estas hojas **es** un par (perfil, convocatoria): `pares.csv` se genera después por código, no se etiqueta aparte.

Descarga y exporta (el perfil sale de la columna `perfil_id`, no hay que decirlo):

```
python -m sibe.ingest.exportar_etiquetas data/interim/descargas/campos_ana.csv --etiquetador ana --asignado integrante_1
python -m sibe.ingest.exportar_etiquetas data/interim/descargas/relevancia_R1_ana.csv --etiquetador ana
python -m sibe.ingest.exportar_etiquetas data/interim/descargas/relevancia_S1_ana.csv data/interim/descargas/relevancia_S2_ana.csv --etiquetador ana
```

Resultado en `data/labels/`: `campos_<nombre>.csv`, `relevancia_R1.csv` … `relevancia_R3.csv`, `relevancia_S1.csv` … `relevancia_S8.csv` (el perfil va en el nombre; la columna `etiquetador` dice quién lo etiquetó).

## 6. Después de etiquetar: la cadena de procesamiento

| Orden | Comando | Lee | Escribe | Responsable (archivo) |
|---|---|---|---|---|
| 1 | `python -m sibe.labels` | `data/labels/*` | informe en pantalla | `labels.py` |
| 2 | `python -m sibe.detector` | corpus, `splits.csv`, `tipo_*` | tabla: mayoritaria / regla / logístico + términos | `detector.py` |
| 3 | `python -m sibe.extract` | corpus, `campos_*`, `splits.csv` | `data/processed/extraidos.csv` + exactitud por campo y por formato (solo entrenamiento) | `extract.py` |
| 4 | `python -m sibe.pares` | corpus, `campos_*`, `data/profiles/*.csv`, `relevancia_*`, `splits.csv` | `data/processed/pares.csv` | `pares.py` (usa `eligibility.py`) |
| 5 | `python -m sibe.rank` | `pares.csv` | `results/modelo_interes.json` + tabla de validación (la prueba solo con `--incluir-prueba`) | `rank.py` |
| 6 | `python -m sibe.explain --generar --pares-ids demo.csv` | corpus, extraídos, perfiles | `results/predicciones.csv` | `explain.py` (+ `prompts/`) |
| 7 | `python -m sibe.explain --fidelidad` | `predicciones.csv` | resumen de fidelidad | `explain.py` |

**Falta:** un comando que mida las **reglas de elegibilidad contra `elegible`** de los 11 perfiles (hoy `eligibility.py` decide, pero no hay un script que compare). Es el siguiente módulo por escribir.

Mapa de archivos de etiquetas → quién los consume:

| Archivo | Cargador | Lo usan |
|---|---|---|
| `tipo_<nombre>.csv` | `labels.cargar_tipo` | `detector.py`, `split.positivos_en_prueba`, `preparar_fase2.py` |
| `campos_<nombre>.csv` | `labels.cargar_campos` | `extract.evaluar_extraccion`, `pares.aplicar_campos` |
| `relevancia_<perfil>.csv` | `labels.cargar_relevancia` | `pares.etiquetar_pares`, `rank.py`, evaluación de elegibilidad |
| `data/profiles/*.csv` | (lectura directa) | `pares.py`, `explain.py` |

## 7. Plan de cuatro días

- **Sábado 5 (noche):** calibración de los 30; `python -m sibe.labels`; ajustar la guía.
- **Domingo 6:** 220 + 75 de `tipo`; exportar; revisar abiertas en prueba; `preparar_fase2`.
- **Lunes 7:** campos de las abiertas; relevancia R y S; exportar; correr la cadena 2–5.
- **Martes 8:** explicaciones, interfaz, informe, video de 60 s; **congelar código a mediodía**.
- **Miércoles 9:** ensayo con cronómetro y sustentación. Sin cambios de código.
