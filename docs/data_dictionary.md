# Diccionario de datos

El corpus usa una fila por mensaje u oportunidad y estas columnas canónicas:

| Columna | Tipo | Descripción |
| --- | --- | --- |
| `id` | texto | Identificador estable del registro en el corpus. |
| `source` | texto | Tipo de fuente (`mbox`, `csv` o `sample`). |
| `source_id` | texto | Identificador original del mensaje o fila. |
| `received_at` | texto/fecha | Fecha indicada por la fuente. |
| `sender` | texto | Remitente del correo, si aplica. |
| `subject` | texto | Asunto o título de la fila. |
| `text` | texto | Contenido descriptivo normalizado. |
| `url` | texto | Enlace a la convocatoria. |
| `organization` | texto | Organización convocante, si se conoce. |
| `country` | texto | País asociado a la convocatoria. |
| `deadline` | texto/fecha | Fecha límite, si se conoce. |

Las fechas se conservan como texto para no perder valores originales durante la ingestión; la normalización a ISO 8601 se definirá con los datos reales.
