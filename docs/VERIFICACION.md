# Cómo verificar Jarvis

## Qué cubren las pruebas automatizadas

| Área | Qué se comprueba | Qué necesita un equipo real |
| --- | --- | --- |
| Panel Qt y modelo | Render con EGL por software, menús, permisos, cancelación y canal privado entre procesos | Transparencia, foco, tasa de fotogramas y atajos con el compositor real |
| Wayland | Datos simulados de Hyprland y Plasma, escalas fraccionarias, rotación, orígenes negativos y cambios de ventana | Controladores, política del compositor, movimientos físicos y árbol AT-SPI de cada aplicación |
| Visión | Conversión de regiones, rechazo de objetivos dudosos y comparación de dos capturas de prueba | Calidad del proveedor visual en una página real |
| Editor | Archivo temporal real, verificación del contenido antes y después, permisos, CRLF y argumentos de apertura | Comportamiento de VS Code con pestañas sin guardar |
| Proveedores | Solicitudes y respuestas simuladas, orden de respaldo, exclusión de claves de los procesos de planificación | Inicio de sesión, facturación, compatibilidad y cuotas de los modelos |
| Estilos | Dotfiles de ejemplo, referencias estáticas, cambios, restauración y conservación de archivos editados | Variaciones de configuraciones personales y temas dinámicos |

Para repetir las comprobaciones en una copia del repositorio usa un entorno aislado.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/ruff check jarvis tests tools/preview.py
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
.venv/bin/python -m jarvis text --silent "Jarvis, ¿estás ahí?"
.venv/bin/python -m tools.preview
```

La última orden regenera la captura de documentación y requiere EGL y OpenGL 3.3. Las pruebas de escritorio inyectan datos de ejemplo y evitan clics reales. Los adaptadores de API se prueban sin consumo de saldo.

## Comprobación de voz

Durante el desarrollo se usó Vosk pequeño de español 0.42 con audio sintético de eSpeak NG en español y español latinoamericano, a 145 palabras por minuto, PCM mono de 16 kHz. Los cuatro saludos se reconocieron con las dos voces. En ocho muestras sin la palabra de activación, el filtro final no disparó ninguna orden. Esto describe esa muestra pequeña y no predice la tasa de error de un micrófono real. La variante pronunciada «Yarvis» dio resultados inconsistentes.

1. Ejecuta `jarvis setup-voice` y `jarvis listen` en la sesión gráfica. Espera a que se cargue el modelo.
2. Prueba «Jarvis, hola», «Hola, Jarvis», «Jarvis, ¿estás ahí?» y «Jarvis, háblame». Comprueba que la respuesta hablada no active otro turno.
3. Di «Jarvis, abre YouTube». Revisa el destino antes de autorizar. En otra ocasión cancela y comprueba que no se abre otra pestaña.
4. Si deja pasar mucho ruido, aumenta gradualmente `audio.energy_threshold`. Si corta tus pausas, incrementa `audio.silence_seconds`. Reinicia Jarvis al cambiar su archivo YAML. El perfil visual del escritorio se actualiza durante la sesión.
5. Si deseas mantener el reconocimiento y la síntesis sin red, usa `stt_order: [vosk]`, `wake_transcriber: local` y `tts.engine: espeak`. Apaga las notificaciones habladas con `tts.engine: "off"`.

## Comprobación en cada compositor

1. Ejecuta `jarvis doctor`. Comprueba la sesión y la geometría de cada monitor. Si faltan datos, revisa `hyprctl -j monitors` o `kscreen-doctor -j` en la misma terminal. No pruebes clics a ciegas.
2. Abre una ventana de prueba sin información privada. Usa `jarvis trigger` y pide que la enfoque. El título debe ser único. Si hay dos ventanas con el mismo nombre, prueba con el identificador de una de ellas.
3. Pide que enumere controles de una ventana compatible con accesibilidad. Elige un botón inofensivo y verifica que la aplicación haya recibido la acción.
4. En una pantalla sin datos privados prueba una acción visual. Verifica la zona marcada antes de aprobar. Cambia de ventana o mueve el objetivo durante una segunda prueba. El clic debe cancelarse cuando falle la verificación.
5. Repite la prueba al 100 % y con escala fraccionaria. En Plasma con varios monitores, coloca el puntero en la pantalla de destino antes de capturarla. Si el diálogo mueve el puntero a otra pantalla, la acción puede detenerse. En esta situación usa el nombre accesible del control.
6. Ejecuta `jarvis adapt` y verifica color, tipografía, lado y fuentes. Si usas `jarvis adapt apply`, revisa los fragmentos antes de importarlos. Prueba cambiar temporalmente el color de un tema de prueba. Jarvis debe recoger los cambios en el siguiente ciclo de lectura.

## Edición reversible de prueba

Crea un archivo temporal en tu directorio personal y abre la interfaz.

```bash
demo="$(mktemp -d "$HOME/jarvis-prueba.XXXXXX")"
printf 'idioma = "es"\ndebug = True\n' > "$demo/app.py"
printf '%s\n' "$demo/app.py"
jarvis ui
```

Pide «En la ruta que te voy a dar cambia la segunda línea de debug igual a True a debug igual a False y ábrela en VS Code». Incluye la ruta mostrada. Verifica lo que propone cada diálogo, en especial el texto esperado. Cambia después la línea a mano antes de aprobar una segunda edición. Jarvis debe detener el reemplazo si el contenido ya no coincide.
