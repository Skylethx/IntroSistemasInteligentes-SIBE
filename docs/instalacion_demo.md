# SIBE: correr la demo en otra máquina

La demo no necesita el proyecto completo. La app (`app/streamlit_app.py`) lee solo `results/predicciones.csv`,
que ya trae las explicaciones pregeneradas. No usa red ni clave de API. Por eso hay un paquete mínimo.

## Camino recomendado: paquete portable (5 minutos)

En **la máquina del proyecto**, con el entorno activo y `PYTHONPATH=src`:

```powershell
$env:PYTHONPATH = "src"
python -m sibe.demo --perfiles R1 R2 R3 S4 S6      # solo si cambiaron las predicciones
python -m sibe.empaquetar --con-ruedas             # crea dist\sibe_demo.zip
```

`--con-ruedas` descarga streamlit y pandas dentro del paquete para instalar **sin internet**. Hay que hacerlo
con el mismo sistema operativo y la misma versión de Python que tendrá la máquina de destino (Windows con Python 3.12,
por ejemplo). Sin esa opción, la máquina de destino necesita internet la primera vez.

Copien `dist\sibe_demo.zip` a una memoria USB y también súbanlo a un repositorio o carpeta privada.

En **la máquina de destino**:

1. Instalar Python 3.10 o superior (marcar *Add Python to PATH*). Comprobar con `python --version`.
2. Descomprimir `sibe_demo.zip`.
3. Doble clic en `iniciar_demo.bat` (Windows) o `bash iniciar_demo.sh` (Linux/macOS).
   - La primera vez crea un entorno virtual, instala los paquetes y abre `http://localhost:8501`.
4. Para detener la app: `Ctrl+C` en la ventana de comandos.

Si el `.bat` falla, los comandos a mano, desde la carpeta `sibe_demo`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-demo.txt          # con internet
pip install --no-index --find-links wheels -r requirements-demo.txt   # sin internet
streamlit run app\streamlit_app.py
```

Si PowerShell bloquea el script de activación: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned`.

## Antes de salir de casa (lista de comprobación)

- [ ] Probar el paquete en una carpeta distinta y, si se puede, en otro computador o en una cuenta de usuario nueva.
- [ ] Verificar que abre y que el perfil real y el sintético muestran tarjetas.
- [ ] Llevar el video de respaldo en el mismo USB y en la nube.
- [ ] Llevar las diapositivas en PDF.
- [ ] Llevar un adaptador HDMI o USB-C si el portátil lo necesita.
- [ ] Cerrar sesión de correo y quitar notificaciones antes de proyectar.
- [ ] Confirmar la resolución: la app se ve bien a 1280 por 720.

## Plan B si nada de esto funciona

1. Reproducir el video de la demo (60 segundos).
2. Mostrar capturas de pantalla de la app en las diapositivas.
3. Seguir con el guion normal: lo que cambia es solo la demo.

## Qué NO lleva el paquete

No incluye `data/raw`, `data/processed`, `data/interim`, perfiles reales, el modelo, ni `.env` con la clave de API. Las
tarjetas muestran fragmentos de correos institucionales que ya están dentro de `predicciones.csv`. Si prefieren no
mostrar perfiles reales, regeneren con solo perfiles sintéticos: `python -m sibe.demo --perfiles S1 S4 S6`.

## Reproducir todo desde cero (solo para el equipo)

Esto reconstruye el proyecto completo. **Necesita los datos privados** (`data/raw` y las etiquetas), que no están en el repositorio.

```powershell
git clone <url-del-repositorio> SIBE
cd SIBE
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt        # si no existe: pip install pandas numpy scikit-learn streamlit anthropic python-dotenv
$env:PYTHONPATH = "src"
# copiar data\raw\ y .env con ANTHROPIC_API_KEY a la raíz del proyecto
python -m pytest -q                    # las pruebas no necesitan los datos privados
python -m sibe.demo --perfiles R1 R2 R3 S4 S6
streamlit run app\streamlit_app.py
```

Pasos intermedios de evaluación (cada medición sobre prueba se hace una sola vez, ya consumidas): `python -m sibe.detector`,
`python -m sibe.extract`, `python -m sibe.eval_elegibilidad`, `python -m sibe.rank`.
