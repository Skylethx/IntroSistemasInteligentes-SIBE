# Guía del proyecto SIBE

Documento para cualquier persona **o agente de IA** que trabaje en este repositorio. Léelo completo antes de cambiar nada. Si algo aquí contradice una instrucción puntual de un integrante del equipo, avisa y pregunta antes de seguir.

*Estado: 3 de diciembre de 2026. Lo marcado como **[POR DECIDIR]** todavía no se ha acordado; no lo asumas.*

---

## 1. Qué es esto

**SIBE** (Sistema Inteligente de Becas Estudiantiles; el nombre puede cambiar) es el proyecto final del curso de Sistemas Inteligentes de la Universidad Nacional de Colombia. Es un equipo de 3 estudiantes.

**Problema.** El correo institucional de un estudiante se llena de anuncios de becas, convocatorias y pasantías, mezclados con boletines, resultados, eventos y convocatorias a las que no puede aplicar (por nivel, carrera o semestre). Hoy se revisan a mano y se corre el riesgo de dejar pasar las que sí sirven.

**Qué hace SIBE.** Lee mensajes y tablas de convocatorias, decide cuáles son convocatorias abiertas para estudiantes, extrae los datos clave (fecha de cierre, nivel, programas, requisitos), los compara con el perfil del estudiante y entrega una lista ordenada con una **explicación** de por qué cada convocatoria sí, no, o no se sabe.

**Plazo.** 7 días desde el 3 de diciembre de 2026 **[confirmar la fecha exacta de sustentación]**. La sustentación es pública ante un jurado externo: 12 minutos de presentación y 8 de preguntas, con demo.

## 2. Cómo nos califican (por qué importan las reglas de abajo)

Cinco criterios: producto que funciona, uso de los temas del curso, evidencia, trabajo en equipo y comunicación. Para esto importa especialmente que:

- Exista una **línea base simple** y una comparación honesta contra ella. Si no le ganamos, se reporta como hallazgo.
- La **métrica esté justificada** por el costo de equivocarse.
- Reconozcamos **límites y riesgos** sin que nos los pregunten.
- **Los tres integrantes puedan explicar cualquier parte del código**, incluida la que no escribieron. El jurado pregunta por cualquier línea.
- Se **declare el uso de herramientas de IA** (dónde y para qué) en el informe.

## 3. Alcance

**Dentro (núcleo):**
1. Corpus unificado de correos y hojas de cálculo.
2. Detector: ¿este correo es una convocatoria abierta para estudiantes?
3. Extracción de campos clave.
4. Elegibilidad con **tres salidas**: `cumple` / `no cumple` / `no se sabe`.
5. Ranking de relevancia por perfil.
6. Explicación redactada por un LLM **a partir de evidencia** (ver sección 4).
7. Interfaz sencilla **[POR DECIDIR: Streamlit o Gradio]**.
8. Evaluación contra líneas base, informe (máx. 6 páginas), video de respaldo de la demo.

**Fuera (se menciona como trabajo futuro, no se construye):** bot de mensajería, sincronización con calendario, perfil que aprende de lo que el usuario abre o descarta, integración en vivo con Gmail, ajuste fino de un LLM, variante de ranking con embeddings, seguir los enlaces de los correos, fuentes web adicionales.

Si una tarea no está en «Dentro», **no la empieces** sin hablar con el equipo.

## 4. Cómo funciona (arquitectura y quién decide qué)

```
correos y hojas ─▶ corpus unificado ─▶ detector ─▶ extracción de campos
                                                         │
                  perfil del estudiante ─▶ elegibilidad (reglas) ─▶ ranking
                                                         │
                                  evidencia ─▶ LLM redacta la explicación ─▶ interfaz
```

**Principio central: el LLM explica, no decide.**

- El **detector** es un modelo clásico entrenado por nosotros (propuesta: regresión logística sobre representación de texto como TF-IDF). Decide si un correo es una convocatoria abierta.
- La **elegibilidad** se decide con **reglas explícitas** sobre los campos extraídos (nivel, programa, avance, PAPA, semestre). Los números y los umbrales no se delegan a embeddings ni a un LLM.
- El **ranking** ordena lo elegible por relevancia y cercanía del cierre.
- El **LLM** solo redacta la explicación. Recibe como entrada la *evidencia real* del sistema: campos extraídos, reglas cumplidas o incumplidas, fragmentos del texto original. **Nunca** debe inventar un dato que no esté en esa evidencia. Si falta información, la explicación dice «no se sabe» y muestra el enlace.
- **[POR DECIDIR]** qué LLM se usa (uno de terceros con instrucciones y ejemplos, o uno abierto y pequeño) y si la extracción usa solo reglas o reglas más LLM con validación. Si usas un LLM de terceros, **no envíes datos personales del perfil**: manda solo el resultado de las reglas (por ejemplo, «cumple el promedio mínimo»).

**Tres salidas de elegibilidad.** Muchos correos solo traen un enlace y no dicen los requisitos. Con siete días no seguimos enlaces: esos casos son `no se sabe` y se muestra el enlace.

## 5. Datos

### Fuentes

1. **Correo institucional** (@unal.edu.co), exportado con el filtro `convocatoria OR beca OR pasantia`. Hay varios tipos: anuncios casi vacíos con un enlace, convocatorias estructuradas en el cuerpo (DRE, Admisiones), convocatorias largas en prosa (programas en el exterior, concursos), boletines con varias convocatorias, resultados, eventos.
2. **Hojas de cálculo de dependencias** (por ejemplo, pasantías de la Facultad de Ingeniería y ofertas internacionales de la DRE). Ya traen campos estructurados y **todas sus filas son convocatorias**.

### Sesgos conocidos de los datos (decirlos en el informe y en la sustentación)

- Todo correo recolectado **ya pasó un filtro de palabras clave**. Por eso los negativos son ruido que contiene esas palabras, y no podemos medir el recall del filtro con estos datos solos. Para estimarlo se etiqueta una muestra de correos de las mismas listas **sin** filtro.
- Las hojas no tienen negativos: **no sirven para entrenar el detector**. Se usan para elegibilidad, ranking y demo.
- Una misma convocatoria llega por correo y por hoja, y por varias listas: hay **duplicados** que deben quedar del mismo lado de la partición.
- Un correo puede traer varias convocatorias (boletines, o dos auxiliares en un mensaje). Para el detector la unidad es el correo; para extracción y ranking solo se usan correos con una convocatoria.
- Solo hay **tres perfiles reales** (los integrantes). No podemos afirmar que funcione para cualquier estudiante.
- Los enlaces no se siguen: parte de la información no está en el correo.

### Privacidad (obligatorio)

- **Nunca subas a GitHub** correos, hojas ni exportaciones (`data/raw/`, `data/processed/`, `.mbox`, CSV con texto real). Están en `.gitignore`. Se comparten entre integrantes por una carpeta privada de Drive.
- Sí se suben: código, etiquetas (solo con identificador, **sin texto**) y una **muestra pequeña** de 15 a 20 convocatorias públicas o anonimizadas en `data/sample/`.
- Claves de APIs: en `.env`, ignorado por git.
- Los perfiles (PAPA, carrera) son datos personales de los integrantes: se tratan con su consentimiento y conforme a la Ley 1581 de 2012.
- Quedarnos solo con anuncios de listas; descartar mensajes personales antes de guardar.

### Esquema común del corpus

Un registro por correo o fila de hoja:

| Grupo | Columnas |
|---|---|
| Identidad | `id` (estable: `Message-ID` o hash del texto normalizado), `fuente`, `id_fuente`, `grupo_dup` |
| Contexto | `fecha_publicacion`, `remitente_o_lista`, `recibido_por` |
| Contenido | `asunto`, `texto_limpio`, `urls` (lista), texto sin limpiar aparte |
| Campos | `fecha_cierre`, `nivel`, `programas`, `avance_min`, `avance_max`, `papa_min`, `semestre`, `tipo_oportunidad`, `modalidad`, `apoyo_economico`, `vacantes` |

Los campos vienen rellenos en las hojas (por mapeo de columnas) y vacíos en los correos hasta que se extraigan o etiqueten. Al limpiar HTML se conserva el texto de los enlaces y las direcciones van aparte.

### Fecha de referencia

Muchas convocatorias ya habrán cerrado en la sustentación. El código **no usa la fecha del sistema**: recibe un parámetro `FECHA_REFERENCIA`. En evaluación es la fecha del propio correo; en la demo, una fecha fija elegida.

## 6. Etiquetas y partición

- Cómo etiquetar: `docs/guia_etiquetado.md`. **No cambies las definiciones** después de empezar sin avisar: obligaría a re-etiquetar todo.
- Las etiquetas viven en `data/labels/` (un CSV por persona para evitar conflictos de fusión).
- La partición es **determinista y se congela**: se agrupan los duplicados, se ordena por fecha y los grupos más recientes (~20 %) van a prueba. Si todo cae en pocas semanas, se parte por remitente o por grupo de duplicados.
- `data/splits.csv` se genera **una sola vez**, se sube y no se recalcula después de ver resultados.
- El conjunto de prueba se usa **una vez, al final**. Selección de modelo e hiperparámetros: validación cruzada estratificada solo sobre entrenamiento.

## 7. Evaluación

**Líneas base** (todo resultado se compara contra ellas):
- Detector: predecir siempre la clase más frecuente, y una regla fija simple (palabras como «convocatoria abierta», «postulaciones», «inscripción», «fecha de cierre»). Como el corpus ya pasó el filtro original, el filtro por sí solo no es una buena base.
- Ranking: lista ordenada por cercanía del cierre, sin perfil.
- Explicación: plantilla fija («Cumples: X, Y. Falta: Z»).

**Métricas y por qué:**

| Pieza | Métrica | Justificación |
|---|---|---|
| Detector | recall y precisión por clase, F1 | Perder una convocatoria real cuesta más que mostrar una de más; pero la precisión importa porque el problema es la saturación. No usar *accuracy*: las clases están desbalanceadas. |
| Extracción | exactitud de `fecha_cierre` y de los otros campos | Una fecha mal dicha con seguridad es peor que decir «no encontrada». |
| Ranking | precisión@5 contra la línea base | Es lo que ve el usuario primero. |
| Explicación | fidelidad (porcentaje de explicaciones con un dato no respaldado por la evidencia) en ~30 casos; utilidad de 1 a 5 | Una explicación inventada es un riesgo real. |

**Umbrales provisionales** (se fijan antes de ver la prueba; pueden ajustarse tras medir la línea base en validación):
- Detector: recall ≥ 90 % y la mitad de los irrelevantes que deja pasar la regla simple.
- Extracción: ≥ 90 % de fechas exactas cuando la fecha es explícita, y ≤ 5 % de fechas erróneas dichas con seguridad.
- Ranking: precisión@5 mayor que la cronológica, con diferencia que no se explique por azar.
- Explicación: ≤ 5 % con algún dato no respaldado.

Reporta siempre intervalos de confianza: las muestras son pequeñas. Reporta también lo que **no** funcionó.

## 8. Estructura del repositorio (planeada; ajustar si hace falta)

```
sibe/
  README.md               # cómo instalar y correr, de punta a punta
  GUIA_DEL_PROYECTO.md    # este documento
  requirements.txt
  .gitignore              # data/raw, data/interim, data/processed, .env, *.mbox
  data/
    raw/                  # NO se sube
    processed/            # NO se sube (corpus.csv)
    labels/               # se sube: tipo_<nombre>.csv, campos_<nombre>.csv, relevancia_<nombre>.csv
    sample/               # se sube: muestra pública para pruebas y demo
    splits.csv            # se sube; se congela
  src/sibe/
    ingest/  schema.py  dedup.py  split.py
    detector.py  extract.py  eligibility.py  rank.py  explain.py  evaluate.py
  app/                    # interfaz
  docs/                   # guía de etiquetado, diccionario de datos, informe
  tests/
```

## 9. Cómo trabajamos

- **Git:** una rama por tarea, pull requests pequeños, aunque sea con revisión rápida de otro integrante. Cada persona es dueña de una zona (propuesta: ingesta, deduplicación y partición / etiquetado y evaluación / interfaz y explicación) **[POR DECIDIR el reparto]**. Después de cada hito, quien lo hizo lo explica a los otros dos en 10 minutos.
- **No subas** notebooks con salidas largas ni archivos de datos.
- **Reproducibilidad:** fija semillas, versiones de librerías y la versión del modelo de lenguaje. Guarda los prompts y las salidas que usemos para evaluar.
- **Idioma:** documentación y mensajes de commit en español. Nombres en el código, consistentes entre sí **[POR DECIDIR]**; los nombres de columnas del corpus ya están definidos arriba.
- **Hitos propuestos** (siete días): día 1–2 ingesta, esquema y guía de etiquetado más 30 correos compartidos; día 2–3 etiquetado completo; día 3–4 detector y línea base medidos; día 4–5 extracción y elegibilidad; día 5–6 explicación e interfaz; día 6–7 informe, video de la demo y ensayo con cronómetro. **Congelar el código al comenzar el día 6**: después solo se corrigen errores.
- **Si el presupuesto de horas se queda corto**, se recorta en este orden: menos campos de extracción (quedarse con `fecha_cierre` y `nivel`), ranking solo por reglas y cierre, fidelidad sobre menos casos, interfaz mínima, menos etiquetas (solo si ya hay al menos 40 convocatorias abiertas). **No se recorta:** el detector con su línea base y evaluación, la explicación apoyada en evidencia, una demo funcional, el informe y el ensayo.

## 10. Reglas para agentes de IA

Aplican a cualquier asistente o agente que escriba código o documentos en este repo.

**Haz:**
- Cambios pequeños, un propósito por cambio, con una explicación de qué hiciste y por qué.
- Código que los tres integrantes puedan leer y explicar. Prefiere lo simple y comentado a lo ingenioso.
- Escribe una prueba mínima cuando añadas lógica de elegibilidad, extracción o partición.
- Pregunta cuando algo sea ambiguo o esté marcado **[POR DECIDIR]**.
- Deja constancia de qué hiciste, para que el equipo pueda declararlo en la sección de uso de IA del informe.

**No hagas:**
- No toques `data/raw/`, `data/splits.csv` ni las etiquetas ajenas.
- **No uses el conjunto de prueba** para elegir modelos, umbrales, prompts ni reglas. Ni siquiera para «mirar».
- No inventes datos, etiquetas, ejemplos «reales» ni resultados. Si no tienes la cifra, dilo.
- No ajustes un umbral después de ver el resultado de prueba.
- No agregues funciones fuera del alcance (sección 3) ni dependencias pesadas sin avisar.
- No subas datos reales, claves ni el contenido de correos al repositorio, a una API externa ni a ningún registro.
- No hagas que el LLM tome decisiones de elegibilidad ni de detección.
- No presentes como resultado algo que no hayas ejecutado.

## 11. Glosario

- **Convocatoria abierta:** anuncio de una oportunidad a la que pueden postular estudiantes, con postulación aún abierta o sin fecha de cierre explícita.
- **Elegible:** el perfil cumple los requisitos explícitos del texto. Es distinto de **interesa** (¿la abriría?).
- **No se sabe:** los requisitos decisivos no están en el texto (suelen estar en un enlace) y lo que sí está no excluye al perfil.
- **grupo_dup:** identificador que agrupa los mensajes y filas que anuncian la misma convocatoria.
- **Fuga de información:** que el modelo vea en entrenamiento algo que luego se evalúa (por ejemplo, un duplicado).
- **Recall:** de las convocatorias reales, cuántas detectamos. **Precisión:** de las que decimos que son convocatorias, cuántas lo son.
- **Fidelidad (de una explicación):** que todo lo que afirma esté respaldado por la evidencia.

## 12. Límites conocidos (para el informe y la sustentación)

- Una fecha o un requisito mal extraído puede hacer que alguien pierda una oportunidad. Cada aviso muestra el fragmento original y el enlace, y SIBE es una ayuda para enterarse, no una fuente oficial.
- Hay sesgo posible: quien no está en las listas correctas no recibe esos correos. Se mide en la muestra y se dice.
- Solo tres perfiles reales; nuestros primeros usuarios son nosotros (ingeniería, promedios altos).
- Convocatorias en imagen o PDF escaneado, y correos que solo traen un enlace, se pierden o quedan como `no se sabe`.
- El sistema no postula por nadie ni garantiza elegibilidad: solo avisa.

## 13. Decisiones abiertas

- [ ] **[POR DECIDIR]** Cómo se exportan los correos (Apps Script en la propia cuenta o Google Takeout).
- [ ] **[POR DECIDIR]** Interfaz: Streamlit o Gradio.
- [ ] **[POR DECIDIR]** LLM para las explicaciones y si la extracción lleva LLM además de reglas.
- [ ] **[POR DECIDIR]** Reparto de zonas entre los tres integrantes.
- [ ] **[POR DECIDIR]** Nombre final del producto.
- [ ] Confirmar con el profesor si el ajuste fino de un modelo es exigido o basta con un modelo existente bien instruido.
