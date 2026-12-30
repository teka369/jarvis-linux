# Jarvis para Linux

Asistente de escritorio en español para CachyOS con Hyprland o KDE Plasma 6. El avatar aparece en un lateral al activarlo y se retira al terminar. Puedes hablar, escribir, cambiar de modelo y revisar acciones antes de autorizarlas.

![Captura de tres estados del panel Qt, con ejemplos de color](docs/preview.webp)

La captura muestra el modelo generado por el programa con tres paletas de ejemplo. El estado de las pruebas y los límites por escritorio se explican en [la guía de verificación](docs/VERIFICACION.md).

## Arranque en CachyOS

Desde una terminal de la sesión gráfica, instala lo que corresponda a tu escritorio. Ejecuta Jarvis como tu usuario habitual.

```bash
sudo pacman -S --needed python python-pip pyside6 portaudio libsndfile ffmpeg libnotify xdg-utils python-gobject at-spi2-core
# Hyprland
sudo pacman -S --needed grim wtype
# Plasma 6
sudo pacman -S --needed spectacle kscreen
```

Para manejar las ventanas de Plasma Wayland se necesita además [kdotool](https://github.com/jinliu/kdotool). Comprueba su disponibilidad en tu distribución o en AUR. Para los clics físicos, la rueda y los atajos de teclado en Wayland se necesita [ydotool y su servicio ydotoold](https://github.com/ReimuNotMoe/ydotool). Es un mecanismo de entrada con permisos sensibles. Revisa la configuración de tu distribución y limita el acceso al servicio a tu usuario. El instalador de Jarvis deja esos permisos intactos.

Desde el directorio del repositorio ejecuta lo siguiente.

```bash
./install.sh
export PATH="$HOME/.local/bin:$PATH"
jarvis doctor
jarvis preview
```

Cierra la demostración con clic derecho → Salir. El instalador crea un entorno virtual en `~/.local/share/jarvis-linux/venv` y enlaza el código de esta carpeta. Si mueves el repositorio, vuelve a ejecutar el instalador. Mantiene tus archivos de configuración anteriores. Revisa `~/.config/jarvis-linux/config.yaml` si vienes de otra versión.

## Primero, pruébalo sin cuenta

```bash
jarvis text "Hola Jarvis" --silent
jarvis setup-voice
jarvis listen
```

El segundo comando descarga el [modelo pequeño de español de Vosk](https://alphacephei.com/vosk/models.html), de unos 39 MB, y comprueba su SHA-256. Con `listen` el micrófono permanece activo y la detección del nombre ocurre localmente al terminar cada frase. El reconocimiento puede equivocarse, especialmente con ruido, acentos y nombres propios. Prueba «Jarvis, ¿estás ahí?», «Hola, Jarvis» o «Jarvis, abre YouTube». Los saludos y algunas aperturas simples funcionan sin modelo de lenguaje.

La voz predeterminada de Edge envía el texto de la respuesta al servicio de síntesis. Para mantener la voz local, instala `espeak-ng` y cambia `tts.engine` a `espeak`. El valor `"off"` silencia la salida. Puedes desactivar la escucha continua desde el menú. **Ocultar el avatar no apaga el micrófono**. Para cerrar el proceso usa `jarvis stop-ui`.

## Elige el cerebro

Edita las secciones existentes de `~/.config/jarvis-linux/config.yaml` y guarda las claves en `~/.config/jarvis-linux/.env`. El menú **Modelo de esta sesión** cambia el proveedor temporalmente y descarta el historial corto. El reconocimiento y la visión tienen sus propios órdenes de proveedores.

| Opción | Configuración |
| --- | --- |
| [OpenRouter](https://openrouter.ai/docs/guides/routing/routers/free-router) | `OPENROUTER_API_KEY` y `llm_order: [openrouter]`. Los nuevos perfiles usan `openrouter/free`. Cambia manualmente `openrouter/auto` si conservas un perfil previo. |
| [Ollama](https://ollama.com/) | `llm_order: [ollama]` y el nombre exacto de un modelo local con herramientas. Jarvis consulta el puerto local 11434. |
| Gemini, Groq o NVIDIA | `gemini`, `groq` o `nvidia` con la clave correspondiente de [la plantilla](.env.example). Revisa cuotas y modelos disponibles en tu cuenta. |
| API de OpenAI, Anthropic o xAI | `openai`, `anthropic` o `xai`. El proveedor factura el uso de su API. Los identificadores de modelo son configurables. |
| ChatGPT mediante [Codex](https://developers.openai.com/codex/cli/) | Instala la CLI oficial, usa `jarvis connect chatgpt` y elige `llm_order: [codex]`. Necesitas una versión con `exec --ephemeral --ignore-user-config`. |
| [Grok Build](https://docs.grok.com/build/cli/headless-scripting) | Instala la CLI oficial, usa `jarvis connect grok` y elige `llm_order: [grok-cli]`. Requiere modo headless, filtro de herramientas y sandbox. |
| [Claude Code](https://code.claude.com/docs/en/legal-and-compliance) | `jarvis connect claude` abre el cliente oficial interactivo, donde puedes iniciar sesión con tu plan. Para las acciones internas de Jarvis configura `anthropic` con `ANTHROPIC_API_KEY`. |

Las CLI gestionan su propio inicio de sesión. La disponibilidad y los límites dependen del plan y la versión instalados. Jarvis no extrae cookies ni tokens. Codex y Grok Build reciben un pedido de planificación estructurada por turno. Sus respuestas se validan antes de ejecutar acciones locales. Revisa los permisos y extensiones de los clientes que instales.

**Para evitar pasar a otro servicio al fallar uno**, deja un solo proveedor en cada lista. Si hay varios, el siguiente puede recibir el contexto, los resultados o la imagen del intento anterior. Para usar OpenRouter gratuito con reconocimiento y síntesis locales, ajusta estas claves dentro de las secciones existentes.

```yaml
providers:
  llm_order: [openrouter]
  openrouter_llm_model: openrouter/free
  stt_order: [vosk]
  vision_order: [openrouter]
  openrouter_vision_model: openrouter/free
audio:
  wake_transcriber: local
tts:
  engine: espeak
```

Para procesar el lenguaje localmente cambia `llm_order` a `[ollama]` y `vision_order` a `[]` para desactivar visión remota. Las búsquedas web y las URL siguen necesitando conexión. Por defecto `wake_transcriber: local` usa Vosk para el turno completo. Si prefieres Whisper después de detectar el nombre, elige `wake_transcriber: providers` y `stt_order: [groq, vosk]`. En ese modo se envía la grabación de la frase detectada, incluidas posibles activaciones falsas.

## Integración y estilo

```bash
jarvis adapt           # muestra el perfil y los cambios previstos
jarvis adapt apply     # genera los complementos en ~/.config/jarvis-linux/generated
jarvis ui              # habilita la interfaz sin escucha continua por defecto
jarvis trigger         # escucha una orden desde tu atajo
```

La interfaz vuelve a leer el perfil cada 12 segundos. Aplica colores, tipografía, redondeo, margen, ubicación y preferencia de movimiento. Detecta herramientas instaladas y lee archivos de apariencia conocidos, incluidas importaciones estáticas de Waybar, Rofi y Hyprland. En Plasma toma colores del esquema, datos del panel y ajustes de animación. Puedes forzar `visual.side: left` o `right`, `visual.reduced_motion: true` o `visual.hide_after: 0`. Los temas calculados mediante código, los diseños multibarra y las rutas personalizadas pueden necesitar ajustes.

- **Hyprland con Lua**. Añade una vez `dofile(os.getenv("HOME") .. "/.config/jarvis-linux/generated/hyprland.lua")` al archivo principal. Para Hyprland 0.53–0.54 usa `source = ~/.config/jarvis-linux/generated/hyprland.conf`. Elige solo el formato de tu configuración. Incluye el atajo Super+Shift+J. Revisa posibles conflictos antes de recargar.
- **Plasma 6**. En Preferencias del sistema → Teclado → Atajos añade el comando con la ruta completa a `~/.local/bin/jarvis trigger`. Jarvis intenta posicionarse con kdotool. El fragmento opcional `plasma.js` se puede revisar y probar en la consola de scripting de KWin.
- **Waybar y Rofi**. Integra el objeto `custom/jarvis` de `waybar.jsonc` en tu configuración de Waybar, añade su nombre a la lista de módulos deseada e importa `waybar.css`. El fragmento `jarvis.rasi` ofrece el color de selección para un tema de Rofi.

Los cambios automáticos se limitan a archivos generados por Jarvis. Se conservan las ediciones manuales. Antes de `jarvis adapt remove`, quita de tus dotfiles las referencias que añadiste. El programa jamás evalúa el código de tus temas para averiguar sus colores.

## Uso diario

- Con la rueda cambias el tamaño. Un doble clic en el avatar activa el micrófono. El botón de teclado permite dictar una orden por escrito. Pulsa el texto para leer la respuesta completa.
- Con `jarvis show` y `jarvis hide` controlas el panel. `jarvis cancel` interrumpe la tarea entre acciones. Una petición de red en curso puede tardar en terminar. Las operaciones completadas no se deshacen.
- Con `jarvis ptt-start` y `jarvis ptt-stop` puedes configurar dos eventos de pulsar y soltar en el compositor mientras la interfaz está activa.
- Para iniciar con una sesión gráfica gestionada por systemd usa `systemctl --user enable --now jarvis-ui.service`. Si quieres activación por voz permanente, configura `audio.wake_enabled: true` tras instalar Vosk. La unidad antigua `jarvis.service` también inicia la interfaz con escucha. Elige una sola unidad. Si tu sesión no activa `graphical-session.target`, usa el autoinicio de tu compositor.

### Prueba dos tareas completas

1. «Jarvis, abre YouTube, enfoca la ventana y pulsa el botón Buscar». El agente puede usar accesibilidad AT-SPI para localizar controles por nombre. Si necesita visión, pide permiso para compartir una captura. El clic visual requiere una segunda autorización con la región marcada. Verifica el objetivo.
2. «Jarvis, en `~/Proyectos/demo/app.py` cambia la línea 12 de `debug = True` a `debug = False` y ábrela en Visual Studio Code». La herramienta lee la versión guardada, valida el contenido esperado y verifica la escritura. Guarda antes los cambios pendientes en tu editor. No controla el contenido de pestañas sin guardar.

Las acciones dependen de las herramientas disponibles y de la capacidad del modelo para seleccionarlas. Revisa las solicitudes de autorización con especial atención a rutas, comandos, texto y destinos. Consulta [arquitectura y permisos](docs/ARCHITECTURE.md) y [pruebas en tu equipo](docs/VERIFICACION.md).

Licencia MIT.
