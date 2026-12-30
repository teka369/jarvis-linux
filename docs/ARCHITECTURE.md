# Arquitectura de Jarvis

## Ciclo de un turno

La interfaz Qt vive en el hilo principal. Un trabajador de render mantiene un contexto EGL y entrega un fotograma RGBA cada vez. La cola admite un solo pedido para que la animación no acumule retraso. Si falla EGL se activa la galaxia dibujada con Qt. El avatar 3D se construye con mallas paramétricas, iluminación de estudio y transformaciones articuladas. Sus ojos, postura, boca y anillos reaccionan al estado y la energía del audio.

El micrófono se comparte mediante exclusión mutua. El detector Vosk local espera al final de cada frase. El atajo de voz puede interrumpir la captura pasiva. El proceso suspende la escucha durante la respuesta para no volver a activarse con su propia voz. El reconocimiento local utiliza una gramática de activación y otra para órdenes cortas. Si cambias `wake_transcriber` a `providers`, una activación permite enviar el audio a los proveedores elegidos.

`jarvis/agent.py` resuelve saludos y aperturas simples mediante reglas locales. Para tareas abiertas envía el contexto a los proveedores configurados. En cada iteración valida y ejecuta la primera herramienta propuesta, incorpora la observación y vuelve a consultar. El límite predeterminado es de diez acciones y se detiene antes si repite un error, se cancela o falta una autorización. Las propuestas de una misma respuesta no se ejecutan en lote.

## Control del escritorio

| Función | Hyprland | Plasma Wayland |
| --- | --- | --- |
| Ventanas | `hyprctl -j clients`, `activewindow` y dispatchers | `kdotool` y KWin |
| Monitores | `hyprctl -j monitors` | `kscreen-doctor -j` |
| Posición del puntero | `hyprctl -j cursorpos` | `kdotool getmouselocation --shell` |
| Movimiento | Dispatcher de cursor | Hasta seis correcciones relativas con medición del resultado |
| Clic físico y atajos | `ydotool` | `ydotool` |
| Capturas | `grim` | `spectacle` |
| Texto | `wtype`, con alternativa ASCII | `ydotool` para ASCII, dependiente de la distribución de teclado |

Jarvis prefiere activar por nombre un control accesible, visible y habilitado. AT-SPI requiere que la aplicación publique su árbol. La búsqueda se acota por tiempo y cantidad. Un recorrido parcial no autoriza activar un elemento. Los juegos, los lienzos y algunas páginas web pueden no ofrecer controles accesibles.

Para `visual_click` se selecciona un solo monitor. La visión devuelve un rectángulo normalizado. Se comprueba la proporción de la imagen, se convierte el centro a coordenadas lógicas, se solicita autorización y se compara otra captura de la zona. Antes de emitir el clic se comprueban el foco y la posición final. KWin también informa qué ventana está bajo el puntero. En Hyprland se comprueba el rectángulo de la ventana activa. Una capa superpuesta u otro cambio posterior a la comprobación puede alterar el resultado. Un evento enviado no garantiza que la aplicación haya completado la operación.

## Permisos y datos

- Las solicitudes de herramientas se validan por nombre, tipos, campos requeridos y valores enumerados. Un argumento de confirmación inventado por el modelo se rechaza. La autorización se obtiene de un diálogo local con cancelación predeterminada o escribiendo `ACEPTAR` en una terminal interactiva. Los diálogos caducan al minuto. Si no hay canal de aprobación, se rechaza la acción.
- El canal de control de la sesión es una FIFO privada con bloqueo de instancia. Admite comandos fijos. No procesa prompts, tokens de autorización ni código. Los atajos se configuran en el compositor, sin leer todos los teclados.
- La cámara, las capturas, los archivos y la entrada de escritorio pueden contener información privada. Revisa cada diálogo antes de permitir acceso. Los resultados se pueden compartir con el proveedor de lenguaje y con los siguientes de la lista si falla. El reconocimiento, la síntesis, el lenguaje y la visión tienen configuraciones independientes.
- La carpeta temporal de cada turno se elimina al salir del contexto. El registro de herramientas guarda nombres, estados y longitudes. Los recuerdos guardados con `remember` son texto local en `~/.local/share/jarvis-linux/memory.json` y pueden entrar en el contexto de la conversación. Se pueden desactivar con `memory.enabled: false`.
- El control de rutas resuelve enlaces y restringe herramientas de archivos al directorio personal. Se excluyen varias rutas de credenciales y el almacenamiento interno de Jarvis. Las herramientas externas funcionan con los permisos del usuario y pueden tener acceso más amplio. La lista de programas autorizados no aísla procesos. Revisa especialmente los argumentos de terminales, el gestor de paquetes, el contenido de archivos y posibles acciones iniciadas desde una página web.
- Las CLI oficiales de planificación se inician desde un directorio temporal con variables de entorno seleccionadas. Codex usa ejecución efímera de solo lectura. Grok Build recibe la solicitud mediante un archivo privado temporal y un filtro de herramientas de lectura. Claude Code abre una sesión interactiva independiente. Jarvis no implementa un inicio de sesión propio para esas cuentas.

## Adaptación

`desktop/appearance.py` extrae atributos de color, tipografía, formas y posición. El lector limita la cantidad de archivos, el tamaño y la profundidad de importaciones. Descarta comandos de arranque y no evalúa Lua, shell ni JavaScript. El perfil contiene valores de estilo, nombres de archivos y herramientas disponibles. No se envía al modelo automáticamente.

`desktop/integration.py` genera fragmentos deterministas en una carpeta propia. Un manifiesto de sumas SHA-256 identifica los archivos intactos que Jarvis puede actualizar o retirar. Un archivo desconocido, editado o enlazado se conserva. Los componentes de escritorio solo usan los fragmentos que hayas incorporado. Las ediciones del código de un proyecto pasan por las herramientas de archivos y su correspondiente autorización.

## Referencias técnicas

- [Dispatchers de Hyprland](https://wiki.hypr.land/configuring/core/dispatchers/) y [reglas de ventanas](https://wiki.hypr.land/configuring/core/rules/window-rules/).
- [API de scripting de KWin](https://develop.kde.org/docs/plasma/kwin/api/), [kdotool](https://github.com/jinliu/kdotool) y [ydotool](https://github.com/ReimuNotMoe/ydotool).
- [AT-SPI](https://gnome.pages.gitlab.gnome.org/at-spi2-core/libatspi/) y [CLI de Visual Studio Code](https://code.visualstudio.com/docs/configure/command-line).
- [Codex en procesos automatizados](https://developers.openai.com/codex/noninteractive/), [Grok Build](https://docs.grok.com/build/cli/headless-scripting) y [condiciones de Claude Code](https://code.claude.com/docs/en/legal-and-compliance).
