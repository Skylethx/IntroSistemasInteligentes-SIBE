# Guía del proyecto SIBE

Documento para cualquier persona **o agente de IA** que trabaje en este repositorio. Léelo completo antes de cambiar nada. Si algo aquí contradice una instrucción puntual de un integrante del equipo, avisa y pregunta antes de seguir.

*Estado: 3 de diciembre de 2026 (noche). Lo marcado como **[POR DECIDIR]** todavía no se ha acordado; no lo asumas. Lo marcado como **[CONFIRMAR]** es una suposición que el equipo debe verificar.*

---

## 1. Qué es esto

**SIBE** (Sistema Inteligente de Becas Estudiantiles) es el proyecto final del curso de Sistemas Inteligentes de la Universidad Nacional de Colombia. El nombre es definitivo. Equipo de 3 estudiantes: Ricardo Andrés Sarmiento Gómez, Nathalia Milena Díaz Acosta y Juan David Morales Parrado.

**Problema.** El correo institucional de un estudiante se llena de anuncios de becas, convocatorias y pasantías, mezclados con boletines, resultados, eventos y convocatorias a las que no puede aplicar (por nivel, carrera o semestre). Hoy se revisan a mano y se corre el riesgo de dejar pasar las que sí sirven.

**Qué hace SIBE.** Lee mensajes y tablas de convocatorias, decide cuáles son convocatorias abiertas para estudiantes, extrae los datos clave (fecha de cierre, nivel, programas, requisitos), los compara con el perfil del estudiante y entrega una lista ordenada con una **explicación** de por qué cada convocatoria sí, no, o no se sabe.

**Plazo.** 7 días desde el 3 de diciembre de 2026 **[CONFIRMAR la fecha exacta de sustentación]**.

**Sustentación (formato actualizado).** Pública, ante un jurado externo: **4 minutos de presentación y 2 de preguntas**, con **demo de 60 segundos** **[CONFIRMAR si los 60 s de demo van dentro de los 4 minutos; esta guía asume que sí]**. El reloj se corta en seco. Con tan poco tiempo, cada decisión del proyecto debe poder decirse en una frase, y lo que no cabe se queda en el informe.

## 2. Cómo nos califican (por qué importan las reglas de abajo)

Cinco criterios: producto que funciona, uso de los temas del curso, evidencia, trabajo en equipo y comunicación. Para esto importa especialmente que:

- Exista una **línea base simple** y una comparación honesta contra ella. Si no le ganamos, se reporta como hallazgo.
- La **métrica esté justificada** por el costo de equivocarse.
- Reconozcamos **límites y riesgos** sin que nos los pregunten.
- **Los tres integrantes puedan explicar cualquier parte del código**, incluida la que no escribieron. El jurado pregunta por cualquier línea.
- Se **declare el uso de herramientas de IA** (dónde y para qué) en el informe.
- El pitch **quepa en 4 minutos**: alguien que no vio el curso debe entender qué hicimos y por qué importa. Cada integrante presenta una parte (propuesta: problema y persona / cómo funciona y demo / resultados, límites y futuro). Los números de evidencia que se dicen en voz alta deben ser pocos y claros.
- Haya **video de respaldo de la demo de 60 segundos**, grabado antes. Las demos en vivo fallan.

## 3. Alcance

**Dentro (núcleo):**
1. Corpus unificado de correos y hojas de cálculo.
2. Detector: ¿este correo es una convocatoria abierta para estudiantes?
3. Extracción de campos clave.
4. Elegibilidad con **tres salidas**: `cumple` / `no cumple` / `no se sabe`.
5. Ranking de relevancia (interés) por perfil.
6. Explicación redactada por un LLM de Anthropic **a partir de evidencia** (ver sección 4).
7. Interfaz en **Streamlit**.
8. Evaluación contra líneas base, informe (máx. 6 páginas), video de respaldo de la demo.

**Fuera (se menciona como trabajo futuro, no se construye):** bot de mensajería, sincronización con calendario, perfil que aprende de lo que el usuario abre o descarta, integración en vivo con Gmail, **ajuste fino (fine-tuning) de un LLM (descartado por tiempo)**, variante de ranking con embeddings, seguir los enlaces de los correos, fuentes web adicionales.

Si una tarea no está en «Dentro», **no la empieces** sin hablar con el equipo.

## 4. Cómo funciona (arquitectura y quién decide qué)

```
correos (JSON) y hojas ─▶ corpus unificado ─▶ detector ─▶ extracción de campos
                                                              │
        perfiles ─────────────▶ pares perfil–convocatoria ─▶ elegibilidad (reglas) ─▶ ranking
                                                              │
                                    evidencia ─▶ LLM de Anthropic redacta la explicación ─▶ Streamlit
```

**Principio central: el LLM explica, no decide.**

- El **detector** es un modelo clásico entrenado por nosotros (propuesta: regresión logística sobre TF-IDF). Decide si un correo es una convocatoria abierta.
- La **elegibilidad** se decide con **reglas explícitas** sobre los campos extraídos y los campos del perfil. Los números y los umbrales no se delegan a embeddings ni a un LLM.
- El **ranking** ordena lo elegible por interés y cercanía del cierre (ver 4.1).
- El **LLM** solo redacta la explicación. Recibe como entrada la *evidencia real* del sistema: campos extraídos, reglas cumplidas o incumplidas, fragmentos del texto original. **Nunca** debe inventar un dato que no esté en esa evidencia. Si falta información, la explicación dice «no se sabe» y muestra el enlace.
- **Extracción:** primero reglas y expresiones regulares. Un LLM puede usarse como respaldo para correos en prosa, siempre con validación en código (por ejemplo, la fecha extraída debe aparecer literalmente en el texto) **[POR DECIDIR si entra en esta entrega]**.

### 4.1 Qué se aprende y qué no

| Tarea | Entrada | Etiqueta | ¿Se aprende? |
|---|---|---|---|
| Detector | texto de un correo | `tipo` (positivo = `convocatoria_abierta`) | Sí, regresión logística |
| Elegibilidad | campos de convocatoria y de perfil | `elegible` | **No**: son reglas. Las etiquetas humanas sirven para *evaluar* las reglas |
| Interés / ranking | pares perfil–convocatoria con columnas numéricas calculadas | `interesa` | Sí, regresión logística pequeña y muy regularizada, si los datos alcanzan |

Con 3 perfiles reales y unas 240 etiquetas, un modelo de interés aprendido es frágil. Es un resultado válido que no supere al orden por cierre o a una regla simple: se reporta como hallazgo.

### 4.2 LLM de Anthropic: decisiones y recomendaciones

- **Fine-tuning descartado.** Usamos un LLM de Anthropic **bien instruido** (instrucciones claras y pocos ejemplos), no ajustado.
- **Modelo recomendado: Claude Haiku 5.5** (`claude-haiku-5-5`) para las explicaciones: la tarea es redactar 2 o 3 frases a partir de evidencia estructurada, así que prima la rapidez y el costo bajo. **Claude Sonnet 5.5** (`claude-sonnet-5-5`) queda como comparación opcional en la muestra de fidelidad, o como respaldo si Haiku inventa datos. **[POR DECIDIR el modelo final tras probar ~30 casos; verificar en la Consola de Anthropic que la cadena del modelo esté disponible para la cuenta y revisar precios en docs.claude.com.]**
- **Fijar la versión exacta del modelo** en una constante de configuración (no usar alias flotantes) para que los resultados sean reproducibles.
- **Parámetros sugeridos:** temperatura 0, `max_tokens` bajo (unos 300), y salida en JSON con dos claves: `explicacion` y `campos_citados` (lista de los campos de la evidencia que usó). Un chequeo en código verifica que todo número y fecha de la explicación aparezca en la evidencia: eso es la medida de fidelidad.
- **Prompt:** instrucción de sistema corta con tres reglas (usa solo la evidencia; si falta algo, di «no se sabe»; no des consejos ni prometas elegibilidad) más 3 a 5 ejemplos de entrada y salida. Se versiona en el repo (`src/sibe/prompts/`) y cada predicción guarda `version_prompt` y `modelo_llm`.
- **Privacidad:** a la API solo se envían la evidencia (campos extraídos, resultado de las reglas, un fragmento corto del anuncio). **No se envía el perfil crudo** (PAPA, programa exacto, etc.); se envía, por ejemplo, «cumple el promedio mínimo». No se envían correos completos.
- **Demo robusta:** las explicaciones de los perfiles y convocatorias de la demo se **generan antes y se guardan** en `results/predicciones.csv`. La interfaz lee de ahí y, si la API falla o no hay internet, muestra la explicación guardada o la plantilla fija. La demo no debe depender de una llamada en vivo.
- **Clave:** variable de entorno `ANTHROPIC_API_KEY` en `.env` (ignorado por git). Nunca en el código ni en el repositorio.
- **Línea base de la explicación:** plantilla fija. El LLM debe superarla en utilidad sin perder fidelidad.

## 5. Datos

### Fuentes

1. **Correo institucional** (@unal.edu.co), exportado con **Google Apps Script** a archivos **JSON**, en dos versiones: **con** el filtro `convocatoria OR beca OR pasantia` y **sin** filtro (una muestra de las mismas listas, para estimar cuántas convocatorias se le escapan al filtro). Hay varios tipos de correo: anuncios casi vacíos con un enlace, convocatorias estructuradas (DRE, Admisiones), convocatorias largas en prosa, boletines con varias convocatorias, resultados y eventos. **[CONFIRMAR nombres y campos exactos de los JSON; el parser de `ingest/` los lee de `data/raw/`.]**
2. **Hojas de cálculo de dependencias** (por ejemplo, pasantías de la Facultad de Ingeniería y ofertas internacionales de la DRE), descargadas como CSV. Ya traen campos estructurados y **todas sus filas son convocatorias**.

### Sesgos conocidos de los datos (decirlos en el informe y en la sustentación)

**De selección**
- Solo vemos lo que llegó a **tres buzones** de estudiantes de ingeniería: faltan las listas de otras facultades.
- Todo correo «con filtro» ya pasó una selección por palabras clave. Sus negativos son ruido que contiene esas palabras. El recall del filtro solo se estima con la muestra sin filtro.
- Solo hay convocatorias **publicadas**; las que circulan por contacto directo no existen en los datos.

**De composición**
- Casi todo es de **Sede Bogotá**. No podemos afirmar nada para otras sedes.
- Fuerte peso de **ingeniería** y computación.
- **Estacionalidad:** noviembre-diciembre y periodo 2027-1, un solo corte del calendario. La partición por fecha tendrá poca variación temporal.
- Mezcla de **niveles** (pregrado, posgrado, docentes).

**De formato**
- Las convocatorias estructuradas (DRE, Admisiones) son fáciles de extraer; las de prosa y las que solo traen un enlace son mucho más difíciles. **Reporten la extracción por tipo de formato**, no solo el total.
- Los enlaces no se siguen: `no se sabe` será frecuente y no es un fallo del modelo.
- Las hojas no tienen negativos: **no sirven para entrenar el detector**.
- Hay **duplicados** (misma convocatoria por correo, hoja y varias listas).

**De etiquetado y de usuarios**
- Tres etiquetadores, todos de ingeniería y con promedio alto: su idea de «interesante» y «elegible» se parece. El acuerdo entre ellos puede verse mejor de lo que sería con otros estudiantes.
- Los perfiles reales tienen PAPA alto: casi ninguna convocatoria dirá `no cumple` por promedio. Por eso se crean perfiles sintéticos que sí fallen (sección 6).

### Privacidad (obligatorio)

- **Nunca subas a GitHub** correos, JSON de correos, hojas ni exportaciones (`data/raw/`, `data/processed/`, `*.json` de correos, `.mbox`, CSV con texto real). Están en `.gitignore`. Se comparten entre integrantes por una carpeta privada de Drive.
- Sí se suben: código, etiquetas (solo con identificadores, **sin texto**), perfiles sintéticos, métricas y una **muestra pequeña** de 15 a 20 convocatorias públicas o anonimizadas en `data/sample/`.
- Claves de APIs: en `.env`, ignorado por git.
- Los perfiles reales (PAPA, programa) son datos personales de los integrantes: se tratan con su consentimiento y conforme a la Ley 1581 de 2012.
- Quedarnos solo con anuncios de listas; descartar mensajes personales antes de guardar.

### Esquema común del corpus (`data/processed/corpus.csv`)

Una fila por correo o fila de hoja:

| Grupo | Columnas |
|---|---|
| Identidad | `id` (estable: `Message-ID` o hash del texto normalizado), `fuente`, `id_fuente`, `grupo_dup` |
| Contexto | `fecha_publicacion`, `remitente_o_lista`, `recibido_por`, `con_filtro` (sí/no, según el JSON de origen) |
| Contenido | `asunto`, `texto_limpio`, `urls` (lista), texto sin limpiar aparte |
| Campos | `fecha_cierre`, `nivel`, `programas`, `avance_min`, `avance_max`, `papa_min`, `semestre`, `tipo_oportunidad`, `modalidad`, `apoyo_economico`, `vacantes` |

Los campos vienen rellenos en las hojas (por mapeo de columnas) y vacíos en los correos hasta que se extraigan o etiqueten. Al limpiar HTML se conserva el texto de los enlaces y las direcciones van aparte.

### Fecha de referencia

Muchas convocatorias ya habrán cerrado en la sustentación. El código **no usa la fecha del sistema**: recibe un parámetro `FECHA_REFERENCIA`. En evaluación es la fecha del propio correo; en la demo, una fecha fija elegida.

## 6. Perfiles

El corpus tiene las convocatorias; los **perfiles** viven aparte. Un perfil es una fila de `data/profiles/`.

### Campos mínimos

Cada campo existe porque alguna convocatoria lo exige. Los valores son controlados (listas cerradas) y deben **coincidir con los campos de la convocatoria** (`nivel`, `programas`, `avance_min`/`avance_max`, `papa_min`, `semestre`).

| Campo | Valores / formato | Lo exigen convocatorias como… |
|---|---|---|
| `perfil_id` | `R1`–`R3` (reales), `S1`–`S8` (sintéticos) | — |
| `tipo` | `real` / `sintetico` | — |
| `sede` | texto controlado (ej. Bogotá) | «Estudiantes de Sede Bogotá» |
| `nivel` | `pregrado` / `posgrado` / `docente` | «únicamente posgrado» |
| `programa` y `area_conocimiento` | programa de una lista; el área se deriva | listas de programas, Erasmus por área |
| `semestre` | entero | «últimos semestres» |
| `avance_pct` | 0–100 | «avance entre 30 % y 85 %» |
| `papa` | 0.0–5.0 | PAPA mínimo |
| `estudiante_activo` | sí / no | estudiante activo y admitido |
| `avalado_practicas` | sí / no | «avalados para realizar prácticas» |
| `semestres_para_graduarse` | entero | «próximos a graduarse» |
| `horas_disponibles` | entero por semana | «20 horas semanales» |
| `nivel_ingles` | ninguno / básico / intermedio / avanzado | «inglés fluido» |
| `mayor_de_edad` | sí / no | «mayores de edad» |

Para **interés** (etiqueta distinta de elegibilidad): `tipos_de_interes` (lista cerrada: auxiliar, pasantía, movilidad, beca/crédito, investigación, concurso), `areas_tematicas` (lista corta controlada), `modalidad_preferida` (presencial / remoto / indiferente) y `necesita_remuneracion` (sí / no).

**Reglas:**
- Un campo vacío en el perfil produce `no se sabe`, **no** `no cumple`.
- **No se guardan** estrato, ingresos, nacionalidad, discapacidad ni datos sensibles similares. SIBE no cubre convocatorias con criterios socioeconómicos; eso se dice en los límites.
- Los perfiles se escriben **antes** de etiquetar y no se modifican durante el etiquetado.

### Perfiles que construimos (11 en total)

- **3 reales** (`R1`–`R3`): los integrantes. Son los **únicos** con los que se mide **interés**.
- **8 sintéticos** (`S1`–`S8`, mínimo viable 6): arquetipos diseñados para **cubrir los ejes que activan las reglas** y que sí **fallen** requisitos. Miden **elegibilidad**, no interés. Propuesta:

| # | Arquetipo | Qué ejercita |
|---|---|---|
| S1 | Pregrado Sistemas, semestre 3, avance ~25 %, PAPA 3.6, sin inglés | No cumple avance ni promedio; sin inglés |
| S2 | Pregrado Diseño Gráfico, semestre 6, avance ~55 %, PAPA 4.0 | Programa no técnico |
| S3 | Pregrado Enfermería, semestre 8, avance ~80 %, PAPA 4.3, inglés intermedio | Convocatoria Erasmus de enfermería |
| S4 | Pregrado Estadística, últimos semestres, avance ~92 %, PAPA 4.5, avalado para prácticas, inglés avanzado | Prácticas, «próximos a graduarse», pasa el tope de avance |
| S5 | Pregrado Ingeniería Industrial, semestre 5, avance ~50 %, PAPA 3.2 | PAPA bajo con avance medio |
| S6 | Maestría Ciencias de la Computación, primer año, PAPA 4.4, inglés avanzado | Posgrado, asistente docente |
| S7 | Pregrado de otra sede distinta de Bogotá, semestre 6, PAPA 4.1 | Todo lo de «Sede Bogotá» debe dar `no cumple` |
| S8 | Pregrado Antropología, semestre 7, avance ~70 %, PAPA 4.2 | Humanidades: probar que una lista casi vacía se maneja bien |

**Reglas de uso de los sintéticos:**
- La elegibilidad de los sintéticos **la decide una persona leyendo el texto**, no las reglas del código. Si no, el sistema se evalúa a sí mismo.
- Todos se etiquetan sobre un **subconjunto común de unas 20 convocatorias** (incluye convocatorias del conjunto de prueba, que se etiquetan una sola vez). Son unas 160 decisiones.
- Incluir convocatorias de borde (rangos de avance, «próximos a graduarse») para ejercitar `no se sabe`.

## 7. Dónde se guarda cada cosa

| Qué | Dónde | ¿Se sube? |
|---|---|---|
| Exportaciones de Apps Script (JSON con y sin filtro) y CSV de hojas | `data/raw/` | No |
| Convocatorias unificadas | `data/processed/corpus.csv` | No |
| Perfiles sintéticos | `data/profiles/perfiles_sinteticos.csv` | Sí |
| Perfiles reales | `data/profiles/perfiles_reales.csv` | **No** por defecto **[POR DECIDIR]**: solo se sube con el consentimiento de los tres |
| Etiquetas humanas | `data/labels/tipo_<nombre>.csv`, `campos_<nombre>.csv`, `relevancia_<nombre>.csv` | Sí (solo ids) |
| Tabla de pares con columnas calculadas | `data/processed/pares.csv` | No: la genera el código |
| Predicciones (elegibilidad, razones, puntaje, explicación) | `results/predicciones.csv` | No, se regenera (excepto la copia de la demo, ver 4.2) |
| Métricas finales y figuras del informe | `results/metricas.json`, `results/figuras/` | Sí |
| Partición congelada | `data/splits.csv` | Sí |

### Esquemas

**`relevancia_<nombre>.csv`**: una fila por (perfil, convocatoria) etiquetado: `perfil_id`, `id_convocatoria`, `elegible` (`si` / `no` / `no_se_sabe`), `interesa` (`si` / `no`, solo para perfiles reales), `etiquetador`, `nota`.

**`pares.csv`** (generado): una fila por (perfil, convocatoria) con columnas numéricas calculadas, por ejemplo `cumple_nivel`, `cumple_programa`, `avance_en_rango`, `papa_sobre_minimo`, `dias_al_cierre`, `tipo_en_intereses`, `area_coincide`, `requisitos_en_cuerpo`; y las etiquetas `elegible` e `interesa` unidas desde `data/labels/`. **[POR DECIDIR el conjunto final de columnas.]**

**`predicciones.csv`** (generado): `perfil_id`, `id_convocatoria`, `elegibilidad_pred`, `razones`, `score_interes`, `explicacion`, `modelo_llm`, `version_prompt`.

## 8. Etiquetas y partición

- Cómo etiquetar: `docs/guia_etiquetado.md`. **No cambies las definiciones** después de empezar sin avisar: obligaría a re-etiquetar todo.
- La partición es **determinista y se congela**: se agrupan duplicados, se ordena por fecha y los grupos más recientes (~20 %) van a prueba. Si todo cae en pocas semanas, se parte por remitente o por grupo de duplicados.
- **La unidad de partición es la convocatoria (con su `grupo_dup`), nunca la fila de pares.** Si la misma convocatoria aparece en entrenamiento con un perfil y en prueba con otro, hay fuga de información y la cifra de prueba se infla.
- `data/splits.csv` se genera **una sola vez**, se sube y no se recalcula después de ver resultados.
- El conjunto de prueba se usa **una vez, al final**. Selección de modelo e hiperparámetros: validación cruzada estratificada solo sobre entrenamiento.

## 9. Evaluación

**Líneas base** (todo resultado se compara contra ellas):
- Detector: predecir siempre la clase más frecuente, y una regla fija simple (palabras como «convocatoria abierta», «postulaciones», «inscripción», «fecha de cierre»). Como el corpus con filtro ya pasó el filtro original, ese filtro por sí solo no es una buena base.
- Ranking: lista ordenada por cercanía del cierre, sin perfil.
- Explicación: plantilla fija («Cumples: X, Y. Falta: Z»).

**Métricas y por qué:**

| Pieza | Métrica | Justificación |
|---|---|---|
| Detector | recall y precisión por clase, F1 | Perder una convocatoria real cuesta más que mostrar una de más; pero la precisión importa porque el problema es la saturación. No usar *accuracy*: las clases están desbalanceadas. |
| Extracción | exactitud de `fecha_cierre` y de los demás campos, **por tipo de formato** | Una fecha mal dicha con seguridad es peor que decir «no encontrada». |
| Elegibilidad | acuerdo de las reglas con la etiqueta humana (sintéticos y reales) | Mide si las reglas se equivocan, y en qué campos. |
| Ranking / interés | precisión@5 contra la línea base | Es lo que ve el usuario primero. Solo con perfiles reales. |
| Explicación | fidelidad (porcentaje con algún dato no respaldado por la evidencia) en ~30 casos; utilidad de 1 a 5 | Una explicación inventada es un riesgo real. |

**Umbrales provisionales** (se fijan antes de ver la prueba; pueden ajustarse tras medir la línea base en validación):
- Detector: recall ≥ 90 % y la mitad de los irrelevantes que deja pasar la regla simple.
- Extracción: ≥ 90 % de fechas exactas cuando la fecha es explícita, y ≤ 5 % de fechas erróneas dichas con seguridad.
- Ranking: precisión@5 mayor que la cronológica, con diferencia que no se explique por azar.
- Explicación: ≤ 5 % con algún dato no respaldado.

Reporta siempre intervalos de confianza: las muestras son pequeñas. Reporta también lo que **no** funcionó.

## 10. Estructura del repositorio

```
sibe/
  README.md
  GUIA_DEL_PROYECTO.md    # este documento
  requirements.txt
  .gitignore              # data/raw, data/processed, perfiles_reales.csv, .env, *.mbox, JSON de correos
  data/
    raw/                  # NO se sube: JSON de Apps Script, CSV de hojas
    processed/            # NO se sube: corpus.csv, pares.csv
    profiles/             # perfiles_sinteticos.csv (sí), perfiles_reales.csv (no por defecto)
    labels/               # sí: tipo_<nombre>.csv, campos_<nombre>.csv, relevancia_<nombre>.csv
    sample/               # sí: muestra pública para pruebas y demo
    splits.csv            # sí; se congela
  src/sibe/
    ingest/  schema.py  dedup.py  split.py  profiles.py
    detector.py  extract.py  eligibility.py  rank.py  explain.py  evaluate.py
    prompts/              # prompts versionados del LLM
  results/                # predicciones.csv (no), metricas.json y figuras/ (sí)
  app/                    # interfaz Streamlit
  docs/                   # guia_etiquetado.md, diccionario de datos, informe
  tests/
```

## 11. Cómo trabajamos

- **Git:** una rama por tarea, pull requests pequeños, aunque sea con revisión rápida de otro integrante. Cada persona es dueña de una zona (propuesta: ingesta, deduplicación y partición / etiquetado y evaluación / interfaz y explicación) **[POR DECIDIR el reparto]**. Después de cada hito, quien lo hizo lo explica a los otros dos en 10 minutos.
- **No subas** notebooks con salidas largas ni archivos de datos.
- **Reproducibilidad:** fija semillas, versiones de librerías y la versión exacta del modelo de lenguaje. Guarda los prompts y las salidas que usemos para evaluar.
- **Idioma:** documentación y mensajes de commit en español.
- **Hitos propuestos** (siete días): día 1–2 ingesta (parser de los JSON), esquema y guía de etiquetado más 30 correos compartidos; día 2–3 etiquetado completo y perfiles; día 3–4 detector y línea base medidos; día 4–5 extracción, elegibilidad y pares; día 5–6 explicación (prompt probado en ~30 casos) e interfaz; día 6–7 informe, video de la demo de 60 s y ensayo con cronómetro de **4 minutos**. **Congelar el código al comenzar el día 6**: después solo se corrigen errores.
- **Si el presupuesto de horas se queda corto**, se recorta en este orden: menos campos de extracción (quedarse con `fecha_cierre` y `nivel`), ranking solo por reglas y cierre, menos perfiles sintéticos (mínimo 6), fidelidad sobre menos casos, interfaz mínima, menos etiquetas (solo si ya hay al menos 40 convocatorias abiertas). **No se recorta:** el detector con su línea base y evaluación, la explicación apoyada en evidencia, una demo funcional, el informe y el ensayo.

## 12. Reglas para agentes de IA

Aplican a cualquier asistente o agente que escriba código o documentos en este repo.

**Haz:**
- Cambios pequeños, un propósito por cambio, con una explicación de qué hiciste y por qué.
- Código que los tres integrantes puedan leer y explicar. Prefiere lo simple y comentado a lo ingenioso.
- Escribe una prueba mínima cuando añadas lógica de elegibilidad, extracción, partición o cruce de pares.
- Pregunta cuando algo sea ambiguo o esté marcado **[POR DECIDIR]** o **[CONFIRMAR]**.
- Deja constancia de qué hiciste, para que el equipo pueda declararlo en la sección de uso de IA del informe.

**No hagas:**
- No toques `data/raw/`, `data/splits.csv` ni las etiquetas ajenas.
- **No uses el conjunto de prueba** para elegir modelos, umbrales, prompts ni reglas. Ni siquiera para «mirar».
- **No partas por filas de pares**: la partición es por convocatoria.
- No evalúes la elegibilidad de los sintéticos con las mismas reglas que programas: esa etiqueta la pone una persona.
- No inventes datos, etiquetas, perfiles «reales» ni resultados. Si no tienes la cifra, dilo.
- No ajustes un umbral después de ver el resultado de prueba.
- No agregues funciones fuera del alcance (sección 3) ni dependencias pesadas sin avisar. No propongas ni implementes fine-tuning: está descartado.
- No subas datos reales, claves ni el contenido de correos al repositorio, a una API externa ni a ningún registro. A la API de Anthropic solo se envía la evidencia permitida en la sección 4.2.
- No pongas la clave de API en el código, en notebooks ni en commits.
- No hagas que el LLM tome decisiones de elegibilidad ni de detección.
- No presentes como resultado algo que no hayas ejecutado.

## 13. Glosario

- **Convocatoria abierta:** anuncio de una oportunidad a la que pueden postular estudiantes, con postulación aún abierta o sin fecha de cierre explícita.
- **Perfil:** fila con los datos de un estudiante, real o sintético, usada para evaluar elegibilidad e interés.
- **Par (perfil, convocatoria):** una combinación de un perfil con una convocatoria; es el ejemplo del modelo de interés.
- **Elegible:** el perfil cumple los requisitos explícitos del texto. Distinto de **interesa** (¿la abriría?).
- **No se sabe:** los requisitos decisivos no están en el texto (suelen estar en un enlace) o el perfil no tiene ese dato, y lo que sí hay no excluye al perfil.
- **grupo_dup:** identificador que agrupa los mensajes y filas que anuncian la misma convocatoria.
- **Fuga de información:** que el modelo vea en entrenamiento algo que luego se evalúa (por ejemplo, un duplicado o la misma convocatoria con otro perfil).
- **Recall:** de las convocatorias reales, cuántas detectamos. **Precisión:** de las que decimos que son convocatorias, cuántas lo son.
- **Fidelidad (de una explicación):** que todo lo que afirma esté respaldado por la evidencia.

## 14. Límites conocidos (para el informe y la sustentación)

- Una fecha o un requisito mal extraído puede hacer que alguien pierda una oportunidad. Cada aviso muestra el fragmento original y el enlace, y SIBE es una ayuda para enterarse, no una fuente oficial.
- Sesgo posible: quien no está en las listas correctas no recibe esos correos. Se mide en la muestra y se dice.
- Solo tres perfiles reales (ingeniería, promedios altos, Bogotá). Los sintéticos miden elegibilidad, no interés. No podemos afirmar que funcione para otras facultades o sedes.
- Datos de un solo ciclo (noviembre-diciembre, periodo 2027-1).
- No cubre convocatorias con criterios socioeconómicos (no guardamos esos datos).
- Convocatorias en imagen o PDF escaneado, y correos que solo traen un enlace, se pierden o quedan como `no se sabe`.
- El LLM puede equivocarse; por eso solo redacta a partir de evidencia y se mide su fidelidad.
- El sistema no postula por nadie ni garantiza elegibilidad: solo avisa.

## 15. Decisiones

**Tomadas**
- Nombre del producto: **SIBE**.
- Interfaz: **Streamlit**.
- LLM: de **Anthropic**, bien instruido; **sin fine-tuning**.
- Exportación de correos: **Google Apps Script**, a JSON, con y sin filtro.
- Sustentación: 4 min + 2 min de preguntas, demo de 60 s.
- Perfiles: 3 reales + 8 sintéticos (mínimo 6).

**Abiertas**
- [ ] **[POR DECIDIR]** Modelo exacto de Anthropic (recomendado: Haiku 5.5; probar con ~30 casos, Sonnet 5.5 como comparación).
- [ ] **[POR DECIDIR]** Si la extracción lleva LLM además de reglas.
- [ ] **[POR DECIDIR]** Reparto de zonas entre los tres integrantes.
- [ ] **[POR DECIDIR]** Si los perfiles reales se suben al repositorio (requiere consentimiento de los tres).
- [ ] **[POR DECIDIR]** Columnas finales de `pares.csv`.
- [ ] **[CONFIRMAR]** Fecha exacta de la sustentación y si los 60 s de demo van dentro de los 4 minutos.
- [ ] **[CONFIRMAR]** Nombres y campos de los JSON de Apps Script.
