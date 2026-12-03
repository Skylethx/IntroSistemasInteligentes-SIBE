# SIBE — Sistema Inteligente de Becas Estudiantiles

*(el nombre del producto puede cambiar)*

Proyecto final del curso de Sistemas Inteligentes, Universidad Nacional de Colombia.

SIBE lee los anuncios de becas, convocatorias y pasantías que llegan al correo institucional y a las hojas de las dependencias, decide cuáles son convocatorias abiertas, extrae sus datos clave y le muestra a cada estudiante las que puede pedir, ordenadas, con una explicación de por qué sí, por qué no o por qué «no se sabe».

> **Estado:** en desarrollo (diciembre de 2026). Las secciones marcadas con **[PENDIENTE]** se completan a medida que existe el código.

## Cómo funciona, en breve

1. Se unifican correos y hojas en un corpus común.
2. Un **clasificador** (regresión logística) detecta si un mensaje es una convocatoria abierta.
3. Se **extraen** los campos clave: fecha de cierre, nivel, programas, avance, promedio.
4. Unas **reglas explícitas** deciden la elegibilidad con tres salidas: `cumple`, `no cumple`, `no se sabe`.
5. Se **ordena** por relevancia y cercanía del cierre.
6. Un **LLM redacta la explicación** a partir de la evidencia del sistema. No toma decisiones.

Detalle completo en [`GUIA_DEL_PROYECTO.md`](GUIA_DEL_PROYECTO.md).

## Instalación

**[PENDIENTE: confirmar versión de Python y comandos cuando exista el código.]**

```bash
git clone <URL-del-repositorio>
cd sibe
python -m venv .venv
source .venv/bin/activate        # en Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Si usan un LLM de terceros, la clave va en un archivo `.env` (no se sube):

```
# .env   [PENDIENTE: nombre exacto de la variable]
```

## Uso

**[PENDIENTE: comandos reales.]** El flujo previsto:

```bash
# 1. Construir el corpus a partir de los datos locales (data/raw/)
# 2. Entrenar y evaluar el detector
# 3. Lanzar la interfaz
```

Para probar sin los datos reales, el repositorio incluye una **muestra pública** en `data/sample/`.

## Datos y privacidad

Los correos y las hojas originales **no están en este repositorio**: son material institucional con datos de terceros. `data/raw/` y `data/processed/` están ignorados por git. Aquí solo hay código, etiquetas (solo con identificador, sin texto) y una muestra pequeña de convocatorias públicas o anonimizadas.

Para reproducir los resultados con los datos completos, hay que pedírselos al equipo.

## Documentación

- [`GUIA_DEL_PROYECTO.md`](GUIA_DEL_PROYECTO.md): alcance, arquitectura, datos, evaluación, reglas de trabajo y reglas para agentes de IA.
- [`docs/guia_etiquetado.md`](docs/guia_etiquetado.md): cómo etiquetar los datos.
- `docs/`: informe final **[PENDIENTE]**.

## Estructura

```
data/        datos (crudos y procesados NO se suben), etiquetas, muestra pública
src/sibe/    ingesta, detector, extracción, elegibilidad, ranking, explicación, evaluación
app/         interfaz
docs/        guías e informe
tests/       pruebas
```

## Resultados

**[PENDIENTE]** Se llenan con la evaluación final: línea base frente a detector, extracción y ranking, con intervalos de confianza. Aquí también van los límites que encontremos.

## Límites

SIBE es una ayuda para enterarse, no una fuente oficial. Puede equivocarse con fechas y requisitos, no lee enlaces ni imágenes, y solo se ha probado con tres perfiles. Cada aviso muestra el fragmento original y el enlace a la fuente. No postula por nadie ni garantiza elegibilidad.

## Equipo

| Integrante | Usuario UNAL | GitHub |
|---|---|---|
| [Ricardo Andres Sarmiento Gomez] | [rsarmientog] | [Skylethx] |
| [Nathalia Milena Diaz Acosta] | [ndiazac] | [lemiuni] |
| [Juan David Morales Parrado] | [jmoralespa] | [Juandmp123] |

## Uso de herramientas de IA

Se usaron herramientas de IA durante el proyecto. El detalle (dónde y para qué) está declarado en el informe. **[PENDIENTE]**
