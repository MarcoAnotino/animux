# Animux para Android — diseño

Fecha: 2026-12-12 · Estado: borrador para aprobación (revisado tras la verificación del constructor)

## Intención

Llevar animux al teléfono del autor (Nothing Phone 3) como una **app propia,
independiente**: se abre desde su ícono, se maneja con el dedo, y todo vive en
el teléfono (sin Termux, sin depender de la Mac). Debe conservar la identidad
de terminal de animux ("night signal") y, sobre todo, **reproducir fluido**:
el motivo de origen de este trabajo fue que la versión de escritorio se
trababa cargando, y eso no debe repetirse en el móvil.

Es una app de uso personal, instalada como APK (sideload). No se publica en
tiendas.

## Metas (v1)

- Buscar anime, ver la lista de episodios y reproducir, en los cuatro modos de
  animux: sub es, sub en, dub es, dub en.
- Reanudar donde se quedó ("seguir viendo") y guardar el historial.
- Biblioteca con las listas de animux: viendo, ver después, completado,
  favoritos, abandonado.
- Cambiar fuente, calidad y servidor de un episodio desde la app.
- Reproducción fluida en CDNs lentos, reutilizando lo hecho en escritorio:
  proxy HLS de descarga en paralelo, verificación de velocidad del CDN antes
  de reproducir y un buffer grande.
- La interfaz del mockup aprobado (ver "Interfaz").

## Fuera de v1 (no-metas)

- Descargas para ver sin conexión.
- Glyph Matrix (queda como mejora v1.1; ver "Ideas posteriores").
- Reproductor web de Gogoanime en un WebView (queda para v1.1, tras una
  revisión de seguridad; v1 muestra un error claro).
- Pantalla de ajustes completa (v1 solo necesita el modo/idioma por defecto).
- Diseños específicos para tablet o plegable.
- Sincronizar historial o biblioteca con la Mac.
- Saltar intros (ani-skip), Chromecast, iOS, tiendas de apps.

## Anti-metas (fallaría aunque "funcione")

- Que el video se trabe o tarde mucho en arrancar en condiciones normales de red.
- Que se vea como una app Material genérica: la identidad de terminal del
  mockup es parte del producto.
- Que los extractores se bifurquen: un arreglo a un sitio debe servir para
  escritorio y móvil a la vez (un solo paquete Python).
- Un arranque de la app lento o pesado sin necesidad.

## Restricciones

- Dispositivo: Nothing Phone 3 (arm64, pantalla 1260×2800 ≈ 412×915 dp,
  120 Hz, Android 15/16 con Nothing OS).
- Los extractores (`extractors/`, `extractor.py`) son Python, ~5 000 líneas,
  casi todo librería estándar; los sitios cambian a menudo.
- Algunas rutas de los extractores llaman programas externos por
  `subprocess`, que no existen en Android:
  - `curl` (en `base.py`, `animeflv.py`) → reemplazable por `urllib`.
  - `yt-dlp` (fallback de JKAnime) → usable como librería de Python.
  - `curl-cffi` / curl-impersonate (AniZone, para pasar Cloudflare) →
    puede no tener build para Android. Deja de ser crítico porque el inglés
    pasa a depender primero de Miruro (ver "Fuentes en inglés").
- Las portadas en escritorio salen de Jikan/AniList (`animux`, funciones
  `cover_pick_*`).
- Instalación por APK; se depura con `adb` por USB.

## Enfoques considerados

| Enfoque | Qué es | A favor | En contra |
|---|---|---|---|
| **A. Kotlin + Compose + Python embebido (Chaquopy)** — **elegido** | UI nativa en Jetpack Compose; reproductor Media3/ExoPlayer; los extractores Python corren dentro de la app con Chaquopy | Reutiliza los extractores y el proxy tal cual; un arreglo sirve a escritorio y móvil; UI y video nativos a 120 Hz; acceso al SDK de Glyph | +30–40 MB de APK; 1–2 s de arranque de Python la primera vez |
| B. Todo Kotlin | Reescribir extractores en Kotlin | La más ligera y rápida | ~5 000 líneas duplicadas que mantener por partida doble |
| C. Flutter | UI en Flutter + Python o extractores en Dart | Facilita UI muy custom | Python en Flutter es inmaduro; Glyph necesita puente; sin ventaja real sobre A |

El autor eligió **A**. Se descartó una app web empaquetada (WebView) porque el
reproductor y la fluidez serían peores, justo lo que se quiere evitar.

## Fuentes en inglés

El autor aprobó agregar **Miruro** (`miruro.cx`) como primera fuente en
inglés, siguiendo a ani-cli upstream, que la adoptó el 2026-11-25 (#1993).
Orden nuevo, en escritorio y en móvil: **Miruro → AniZone → Gogoanime**.

- La página `/watch/<id>/x?ep=N` trae pistas `sub`, `ssub` (softsub) y
  `dub`; cada una lista servidores con sus cabeceras `Referer`/`Origin`,
  streams HLS reales y subtítulos en inglés `.vtt`. La búsqueda es
  `/search?q=`. Referencia de parseo: funciones `miruro_*` de ani-cli
  (GPL-3, misma licencia que animux).
- Probado el 2026-12-12 desde la Mac con `curl` simple: sin bloqueo de
  Cloudflare (0.4–0.5 s por página); un servidor midió 5.7 MB/s (19× el
  bitrate). Otros devolvieron 403 con un parseo rápido que no emparejaba bien
  las cabeceras de cada servidor; el extractor debe asociar a cada servidor
  sus propias cabeceras, como hace ani-cli, y la verificación de velocidad
  elige entre ellos.
- El extractor de Miruro se escribe en el paquete Python compartido, con
  pruebas, y también mejora animux de escritorio.
- Si las tres fuentes fallan salvo el reproductor web de Gogoanime
  (`ext: "html"`), v1 muestra el error claro "<fuente>: solo ofrece
  reproductor web" con reintentar y cambiar de fuente; no reproduce esa
  página. *Decisión del controlador (revisión final de v1)*: abrirla en un
  WebView dentro de la app como último recurso, avisando que esa reproducción
  no usa el proxy ni el buffer, pasa a v1.1, pendiente de una revisión de
  seguridad de incrustar páginas de proveedores no confiables.

## Arquitectura (A)

### Repositorio

La app vive en el **mismo repositorio**, en `android/`. El módulo Gradle
configura Chaquopy para tomar como código Python `../extractors/` y
`../extractor.py` (sin copiarlos), más un pequeño módulo propio de la app
(ver abajo). *Decisión del diseñador*: así un arreglo de extractor llega a
ambas plataformas con un solo cambio.

### Capas

```
Compose UI (pantallas del mockup)
   │  StateFlow
ViewModels (Kotlin, coroutines)
   │
Repositorios Kotlin ── Biblioteca/historial (archivo JSON local)
   │                └─ Portadas (Jikan/AniList, caché de imágenes)
   │  llamadas en Dispatchers.IO
Fachada Python `mobile_api.py` (Chaquopy)
   ├─ search / episodes / sources / servers / episode  → AnimeExtractor
   └─ hls_proxy start/stop                              → extractors.hls_proxy
   │
Media3 ExoPlayer ← URL local 127.0.0.1 del proxy (+ subtítulo y audio)
```

- **Fachada Python (`mobile_api.py`)**: funciones que devuelven dicts/JSON
  sencillos (mismo contenido que hoy imprime `extractor.py`). No hay
  `subprocess`; todo en proceso.
- **Adaptación de extractores**: las llamadas por `subprocess` se reemplazan
  detrás de una función de transporte común, de modo que en escritorio sigan
  usando `curl`/`curl-cffi` y en Android usen `urllib`, `yt-dlp` como librería
  y `curl-cffi` si existe. Cambio compatible: la suite actual de escritorio
  debe seguir pasando.
- **Proxy HLS**: se reutiliza `extractors/hls_proxy.py`, iniciado en un hilo
  dentro del proceso de la app; se detiene al salir del reproductor (no hace
  falta el apagado por inactividad de 15 min, aunque se conserva).
- **Verificación de velocidad**: se reutiliza `AnimeExtractor.get_episode`
  (sonda de 3 segmentos y cambio de fuente si el CDN no alcanza).
- **Reproductor (Media3 ExoPlayer, módulo HLS)**:
  - Reproduce la URL local del proxy.
  - Subtítulos externos (`subtitle_url` de AniZone) como pista adicional;
    si el formato no lo admite ExoPlayer, se convierte en Python a WebVTT.
  - Pista de audio por idioma (`audio_lang`: japonés para sub; inglés o
    español para dub).
  - Buffer amplio con `DefaultLoadControl` (*decisión del diseñador*: hasta
    ~5 min o ~256 MB, para no presionar la memoria del teléfono).
  - Pantalla completa en horizontal, PiP, pantalla siempre encendida mientras
    reproduce, retomar posición, avanzar al siguiente episodio.
- **Datos locales**: biblioteca en un archivo JSON con **el mismo esquema que
  `animux-library` (`library.json`)**, para que una futura sincronización con
  la Mac sea posible sin migrar. Escritura atómica. *Decisión del diseñador*:
  `library.json` no guarda la posición dentro del episodio ni el estado "a
  medias", así que cada entrada gana campos **opcionales** (el ayudante de
  escritorio conserva los campos que no conoce):
  `resume: {episode, position_s, duration_s, updated_at}` y
  `progress: {"<episodio>": position_s}` para episodios a medias.
  El historial ("$ historial" en Inicio) se guarda aparte en `history.json`
  (lista de `{id, title, episode, mode, updated_at}`, más reciente primero),
  equivalente a `ani-hsts` de escritorio.
- **Portadas**: Jikan y AniList desde Kotlin, con caché de imágenes (Coil).

## Interfaz

Mockup aprobado tal cual por el autor:
<https://claude.ai/artifact/FjjRkxSLRVJXcPimEZ1YgJ>

- Identidad: fondo `#131118`, superficie `#1b1822`, líneas `#3a3446`, texto
  `#ece8f2`, texto secundario `#9a93a8`, acento rosa `#ff87ff`, cian `#5fd7ff`
  para encabezados `$ comando`, verde `#87ffaf` para estados correctos.
  Tipografía única: JetBrains Mono (incluida en el APK). Logo ASCII real de
  animux en Inicio. Tema oscuro fijo (sin color dinámico).
- Pantallas: **Inicio** (logo, buscar, idioma, seguir viendo, historial),
  **Buscar** (estilo fzf con coincidencias resaltadas, vista previa con
  portada/sinopsis, recientes), **Episodios** (cuadrícula visto / a medias /
  sin ver, fuente y calidad, velocidad del CDN, seguir, ver después,
  favorito), **Reproductor** (barra con lo ya cargado, controles, subs/audio/
  servidor, panel `$ animux status`, siguiente episodio), **Biblioteca**
  (cinco listas, barras de progreso en bloques).
- Navegación inferior de 4 destinos: inicio, buscar, biblioteca, ajustes.
- Objetivos táctiles ≥ 48 dp; contraste AA; `contentDescription` en
  controles con ícono.
- Estados de carga y error con voz de terminal (por ejemplo, una línea de
  estado que muestre qué fuente se está probando), y errores que digan qué
  pasó y qué hacer (cambiar fuente, reintentar).

## Punto de partida

El trabajo actual quedó guardado en la rama `feat/smooth-streaming-android-prep`
(commit `45e00e9`); esa es la base, y "la suite de escritorio sigue en verde" se
mide contra ella. `main` no cambia. Las carpetas `.animux-*-backup-*` de la
raíz son respaldos del autor y no se tocan.

## Fase 0: prueba técnica (antes de construir la UI)

Antes de la fase 0, en escritorio: extractor de Miruro con pruebas, integrado
como primera fuente en inglés y con la suite completa en verde.

Después, una app mínima que, en el Phone 3, ejecute con Chaquopy: búsqueda,
episodios y resolución de stream en JKAnime (es) y Miruro (en), y reproduzca
un HLS por el proxy en ExoPlayer.

Criterios para seguir:

1. Los extractores en español resuelven un episodio.
2. Miruro resuelve un episodio en inglés (sub y dub) en Android.
3. ExoPlayer reproduce por el proxy local con subtítulos `.vtt`.
4. AniZone en Android se intenta con un tope de 1 día de trabajo
   (`curl-cffi` o alternativa); si no se logra, queda solo como fuente de
   escritorio y se informa al autor. No bloquea la v1.

## Pruebas

- Python: la suite actual (`python3 -m unittest discover -s tests`) debe
  seguir verde; se añaden pruebas para la fachada `mobile_api.py` y para el
  transporte sin `subprocess`.
- Kotlin: pruebas unitarias de ViewModels y del repositorio de biblioteca
  (lectura/escritura del esquema `library.json`).
- En dispositivo: instalación por `adb`, recorrido manual de las cinco
  pantallas y reproducción de un episodio por idioma.

## Entorno necesario

Android SDK, JDK 17 y Gradle en la Mac (Android Studio opcional); el teléfono
con depuración USB activada.

## Ideas posteriores (no v1)

- **Glyph Matrix**: progreso del episodio como barra de puntos mientras se
  reproduce; parpadeo al terminar una descarga.
- Descargas offline, sincronización con la Mac, ajustes completos, ani-skip.
- **WebView para `ext: "html"`** (v1.1): abrir el reproductor web de Gogoanime
  como último recurso, solo después de revisar la seguridad de incrustar
  páginas de proveedores no confiables.

## Lo que queda al constructor

Nombre de paquete, `minSdk` (sugerido 26), ícono de la app, animaciones
exactas, texto de errores, estructura interna de módulos Gradle, librerías
de inyección de dependencias y de navegación concretas.
