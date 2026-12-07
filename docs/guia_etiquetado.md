# Guía de etiquetado de SIBE

Para quien etiquete datos del proyecto. Léela entera antes de empezar (10 minutos). **No cambies las definiciones durante el etiquetado**: si algo no encaja, anótalo en la columna `nota` y avisa al equipo.

## Reglas generales

1. Etiqueta solo con lo que dice el texto del correo o la fila. **No sigas enlaces** y no uses lo que sabes por fuera.
2. Etiqueta en una hoja de Google compartida con listas desplegables (nada de escribir las categorías a mano). Una pestaña por persona.
3. Si dudas entre dos categorías, escoge según las reglas de borde de abajo y escribe una nota corta.
4. Etiqueta sin mirar lo que predice el modelo ni lo que puso otra persona.
5. No copies texto de los correos en las etiquetas: usa solo el `id`.
6. Primero los **30 correos compartidos** (los mismos para los tres). Después se compara el acuerdo y se aclaran las reglas antes de seguir.

## Etiqueta A: `tipo` (un valor por correo)

| Valor | Cuándo |
|---|---|
| `convocatoria_abierta` | Anuncia una oportunidad a la que pueden postular estudiantes (beca, pasantía, auxiliar, movilidad, crédito, investigación, concurso) y la postulación está abierta o no dice cierre. Solo importa la **fecha de cierre**: si la convocatoria empieza después de la fecha del correo, sigue siendo abierta (ver «Reglas aclaradas en la calibración»). |
| `convocatoria_cerrada` | Es una convocatoria, pero el correo dice que ya cerró, o la fecha de cierre es anterior a la fecha del correo. |
| `resultado` | Publica resultados, ganadores, listas de admitidos o aclaraciones sobre una convocatoria. |
| `evento` | Sesión, charla, congreso, taller, **curso o serie de charlas de varios días con preinscripción**, o jornada de socialización. No es una oportunidad de postulación. |
| `boletin` | Varias noticias o convocatorias en un solo mensaje. |
| `otro` | Todo lo demás (publicidad, avisos administrativos, spam). |

**Reglas de borde:**
- Un correo con **dos o más convocatorias** de un mismo remitente (por ejemplo, dos de estudiante auxiliar) es `convocatoria_abierta`, y en `nota` escribe «varias». Un boletín que mezcla temas es `boletin`.
- Una convocatoria **solo para docentes o posgrado** sigue siendo `convocatoria_abierta`: la elegibilidad se mide aparte.
- **Información general** de una entidad (por ejemplo, el ICETEX con alternativas de financiación) cuenta como `convocatoria_abierta` si invita a postular o consultar una convocatoria concreta de un periodo. Si solo describe la entidad, es `otro`.
- Un correo casi vacío con un enlace («Se encuentra abierta la convocatoria…, conoce los detalles aquí») es `convocatoria_abierta` **si el asunto o el cuerpo dicen que está abierta o dan un plazo**. Si no hay ninguna señal de apertura, es `otro` (ver reglas aclaradas).
- **Cierre ya pasado:** compara con la fecha del propio correo, no con la de hoy. Si el correo no trae cierre, es abierta.
- Si es una **respuesta o reenvío** de otra convocatoria, etiquétalo igual que el original.

La etiqueta binaria del detector se deriva sola: positivo = `convocatoria_abierta`.

## Etiqueta B: campos (solo en `convocatoria_abierta`)

Usa `NA` si el texto **no lo dice**. Nunca adivines. «No dice» es una respuesta válida y útil.

| Campo | Valores |
|---|---|
| `fecha_cierre` | AAAA-MM-DD. Si hay varias, la de postulación. `NA` si no hay. |
| `nivel` | `pregrado`, `posgrado`, `docentes`, o varios separados por `;`. `NA` si no dice. |
| `programas` | Programas separados por `;`, `todos` si dice que es para cualquier carrera, `NA` si no dice. |
| `avance_min`, `avance_max` | Porcentaje del plan de estudios (por ejemplo, «superior al 30 % y menor al 85 %» → 30 y 85). `NA` si no hay. |
| `papa_min` | Promedio mínimo exigido. `NA` si no hay. |
| `semestre` | Rango o frase tal cual (por ejemplo, «últimos semestres»). `NA` si no hay. |
| `tipo_oportunidad` | `auxiliar`, `pasantia`, `movilidad`, `beca_credito`, `investigacion`, `concurso`, `otro`. |
| `requisitos_en_cuerpo` | `si` si los requisitos decisivos están en el texto; `solo_enlace` si el correo remite a un enlace para saberlos. |

**Reglas de borde:**
- «Preferiblemente» no es un requisito duro: anótalo en `nota` y deja el campo.
- Si hay varias convocatorias en el correo y los valores difieren, usa la **primera** y escribe «varias» en `nota`.
- La fecha sin año se completa con el año del correo, salvo que el mes ya haya pasado; en ese caso, usa el año siguiente y anota «inferida».

## Etiqueta D: relevancia por perfil (perfiles reales y sintéticos)

Se guarda en `data/labels/relevancia_<perfil>.csv` (el perfil, `R1`…`R3` o `S1`…`S8`, va en el nombre del archivo) con las columnas `id`, `elegible`, `interesa`, `etiquetador`, `nota`. No se escribe a mano: se etiqueta en la hoja y se exporta con `python -m sibe.ingest.exportar_etiquetas` (ver `docs/flujo_etiquetado.md`). Los perfiles están definidos en `data/profiles/` (`perfiles_sinteticos.csv` y `perfiles_reales.csv`; campos y valores en `GUIA_DEL_PROYECTO.md`, sección 6).

Dos etiquetas por convocatoria, **independientes**:

| Etiqueta | Valores | Qué significa |
|---|---|---|
| `elegible` | `si` / `no` / `no_se_sabe` | ¿Mi perfil cumple lo que el texto exige? |
| `interesa` | `si` / `no` | ¿La abriría para leerla? (aunque no sea elegible). |

- `elegible = no` solo si el texto **excluye** al perfil de forma explícita (nivel, programa, avance, promedio, semestre).
- `elegible = no_se_sabe` si lo decisivo está en un enlace, o el texto no permite decidir.
- `elegible = si` solo si cumple **todo lo que el texto exige**, y lo que exige alcanza para decidir.
- **No mezcles** las dos: una convocatoria puede ser elegible y no interesarte, o al revés.
- Cada perfil se define en `data/profiles/` **antes** de etiquetar, y no se cambia después. Etiqueta siempre como ese perfil, no como tú.
- **Perfiles reales (R1..R3):** cada integrante etiqueta `elegible` e `interesa` para su propio perfil.
- **Perfiles sintéticos (S1..S8):** etiqueta **solo `elegible`** y deja `interesa` vacío. Su interés no es real y no se mide.
- **Lee el texto de la convocatoria para decidir `elegible`.** No uses lo que predice el código ni la fila de la hoja ya mapeada: si lo haces, las reglas se evaluarían a sí mismas.
- Los sintéticos se etiquetan sobre un **subconjunto común de unas 20 convocatorias** (incluye las de prueba, que se etiquetan una sola vez y no se tocan al desarrollar).

## Reglas aclaradas en la calibración (6 de diciembre de 2026)

Salen de los 4 desacuerdos de los 30 correos compartidos (acuerdo en `tipo`: 87–93 %, kappa 0,81–0,91) y de las etiquetas consensuadas. Valen para todo el etiquetado que sigue.

### Etiqueta A

1. **`convocatoria_abierta` se decide solo con la fecha de cierre.** Si el correo dice que la convocatoria empieza después de la fecha del correo (por ejemplo, el correo es del 12 de junio y empieza el 15), sigue siendo `convocatoria_abierta`. La fecha de inicio no cuenta. Si el cierre es anterior a la fecha del correo, es `convocatoria_cerrada`.
   *Caso:* «Programa Intensive English», correo del 28 de mayo, preinscripción del 1 al 7 de junio → abierta, `fecha_cierre = 2026-06-07`.
2. **`evento` incluye cursos y series de charlas de varios días con preinscripción.** Un curso internacional de 11 días, de 8:00 a. m. a 6:00 p. m., con preinscripción, es `evento`, aunque se llame «curso abierto». Las **jornadas de socialización o sesiones informativas** de una convocatoria, de una reforma o de un comité también son `evento`: el correo anuncia la sesión, no la postulación.
   *Casos:* curso «Decoding Host-Pathogen Interactions…» → evento; socialización de convocatorias Editorial UNAL → evento; sesión del CNRE → evento.
3. **Información insuficiente → `otro`.** Si el correo no trae texto útil (cuerpo vacío o cortado, o el contenido está en una imagen que no vemos) y ni el asunto ni el cuerpo dan una **señal de apertura** (palabras como «abierta», «inscripciones», «postúlate», «quedan pocas horas», o un plazo), se etiqueta `otro`. No se supone que el adjunto contiene una convocatoria: no es verificable ni hay garantía de que otro correo igual lo sea.
   *Casos:* «Convocatoria de financiación de movilidad interna entre Sedes 2026-1S» con el cuerpo vacío → otro. «Recordatorio: Convocatoria Estudiante Auxiliar… ¡Postúlate antes del 27 de julio!» con el cuerpo vacío → **abierta**, porque el asunto trae la señal y el plazo.
4. **El asunto cuenta como texto del correo.** Se puede sacar `fecha_cierre`, `tipo_oportunidad` y otros campos del asunto.
5. **`boletin`:** los boletines institucionales con varias secciones (DIB, SIUN) son `boletin`, aunque incluyan convocatorias con fecha. Para campos no se extraen.
6. **`resultado`:** también lo es un aviso o adenda que solo informa cuándo se publicarán los resultados de una convocatoria.
7. **`otro`:** comunicados y pronunciamientos institucionales (Consejo Superior, consejos de facultad), mensajes de representaciones estudiantiles, difusión de campañas o propuestas de decanatura, y avisos a beneficiarios sobre obligaciones (por ejemplo, la corresponsabilidad).
8. **Un correo con varias convocatorias y una sola fecha:** se anota esa fecha en `fecha_cierre` y se escribe «varias» en `nota`.

### Etiqueta B

- **`fecha_cierre`**: sin hora (solo AAAA-MM-DD). Si el correo trae una fecha para quien se postula y otra interna de la institución (nominación), se usa la del postulante. En una preinscripción, es el último día de la preinscripción.
- **Si cambias un correo de abierta a otra clase, borra sus campos** (o déjalos todos en `NA`). Una fila de campos solo se conserva si el correo es `convocatoria_abierta`.

### Campos B: criterios decididos tras la calibración

- **`programas`**: `todos` si el correo dice a quién va dirigido sin nombrar programas, facultades o áreas («estudiantes de pregrado y posgrado»); los programas nombrados, separados por `;`; `NA` solo si el correo no dice a quién va dirigido (cuerpo vacío o solo enlace).
- **`requisitos_en_cuerpo`**: `si` si el cuerpo trae al menos un requisito decisivo (nivel, programa, avance, promedio, cargos); `solo_enlace` si remite a un enlace o adjunto para conocerlos.
- **`tipo_oportunidad`** se refiere a la actividad. Una movilidad es `movilidad`, **salvo que exija tener ya la movilidad aprobada** (aceptación en la universidad de destino): entonces es un apoyo económico y va como `beca_credito` (caso CEF–Francia). Una contratación para recién egresados es `otro`.
- **Convocatorias para egresados:** `nivel = NA`, `avance_min = 100`, y «solo egresados» en `nota`. No se usa `todos`, porque las reglas de elegibilidad marcarían elegible a un estudiante.

### Por confirmar

- [ ] **Audiencia mixta** (estudiantes, docentes y personal administrativo): `nivel = todos`, y `avance_min` y `papa_min` se anotan solo si el requisito es para la parte estudiantil, con la aclaración en `nota`.

## Verificación de calidad

- Al terminar los 30 compartidos, comparen: porcentaje de acuerdo en `tipo` y en `fecha_cierre`. Si el acuerdo en `tipo` es menor de ~85 %, revisen los casos en desacuerdo, aclaren la regla **por escrito aquí** y re-etiqueten los afectados.
- Cada integrante revisa 10 etiquetas del compañero al final.
- Cuenten cuántos `convocatoria_abierta` hay. Si son menos de 60, avisen para conseguir más convocatorias reales antes de añadir ruido.

## Cuántos y en qué orden

1. 30 correos compartidos (`tipo` y campos).
2. 200 a 250 correos con `tipo`, repartidos entre los tres. Que incluyan al menos 60 convocatorias abiertas y bastante ruido.
3. 60 a 80 correos de las mismas listas **sin el filtro de palabras clave** (`tipo`), para estimar cuántas convocatorias se le escapan al filtro.
4. Campos (B) en 60 a 80 convocatorias abiertas.
5. Etiqueta D: unas 80 convocatorias por persona para su perfil real (mezclando correos y filas de las hojas), más unas 20 convocatorias comunes para cada perfil sintético, repartiendo los sintéticos entre los tres (unas 160 decisiones en total, alrededor de 1,5 a 2 horas).
6. Al final, 30 explicaciones generadas se revisan en busca de datos no respaldados (la fidelidad); esa guía se agrega cuando llegue ese paso.

## Ejemplos

| Texto (resumido) | `tipo` | Nota |
|---|---|---|
| «Está abierta la convocatoria para estudiante auxiliar… 15 horas semanales… conoce los detalles aquí» | `convocatoria_abierta` | `requisitos_en_cuerpo = solo_enlace` |
| «Beca Asistente Docente… dirigida únicamente a estudiantes de posgrado… postulaciones del 26 nov al 7 dic» | `convocatoria_abierta` | `nivel = posgrado`, cierre 7 dic |
| «Publicación de resultados de la convocatoria de tesis» | `resultado` | |
| «Sesión sobre alerta y vigilancia de convocatorias, jueves 10:30» | `evento` | |
| Boletín con tres noticias y una lista «Te puede interesar» | `boletin` | |
| «Dos convocatorias de estudiante auxiliar, avance entre 30 % y 85 %» | `convocatoria_abierta` | «varias»; `avance_min = 30`, `avance_max = 85` |

## Si algo no encaja

Escribe la duda en la columna `nota` y súmala a la lista de «casos raros» compartida. Una vez a la semana (o antes si hace falta) se decide la regla y se agrega aquí con la fecha. **No improvises una regla distinta por tu cuenta.**
