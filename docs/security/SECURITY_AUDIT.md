# Auditoría de seguridad — animux

**Fecha:** 2026-12-13 · **Rama:** `security/audit-v1` · **Base:** `main` en `23cc6e4`
**Alcance:** todo el repositorio. CLI de escritorio (`animux`, `anime-extractor`,
`animux-library`, `extractor.py`, `extractors/`), instaladores, CI y la app Android
(`android/`, Kotlin + Chaquopy).

Este informe no declara la aplicación "segura". Resume lo revisado, lo
corregido con pruebas y lo que sigue abierto. La cobertura alcanzada y sus
límites están al final.

## 1. Stack y arquitectura identificados

| Parte | Tecnología | Plataforma |
|---|---|---|
| CLI de escritorio | POSIX sh (~5 600 líneas), Python 3 (stdlib `urllib`), Perl en dos ayudas de UI | macOS, Linux, Termux |
| Extractores | Python (`extractors/*.py`) compartidos por escritorio y Android | ambos |
| Reproductores (escritorio) | mpv, IINA, VLC, flatpak mpv, syncplay, mpv-android, catt | externos |
| App Android | Kotlin, Jetpack Compose, Media3/ExoPlayer 1.11.1, Coil 3.7.0, Navigation 2.10.2, Chaquopy 17.2 (Python 3.13) | Android 8+ (minSdk 26, targetSdk 35), arm64 |
| Dependencias Python de terceros | `yt-dlp` (fijado a 2026.12.12 en Android; sin fijar en escritorio), `cryptography`, `curl_cffi` (opcional) | |
| CI | GitHub Actions: `sh -n` y `python3 -m unittest` | |

**No hay backend propio, cuentas ni autenticación.** Todo el contenido viene de
proveedores externos (Miruro, AniZone, JKAnime, AnimeAV1, AnimeFLV, Gogoanime,
AniDB, mkissa…) y de AniList para metadatos. Los proveedores son la principal
frontera de confianza: su HTML, JSON, playlists y URLs se tratan como entrada
hostil (ver `THREAT_MODEL.md`).

## 2. Herramientas y evidencias

| Verificación | Herramienta | Resultado |
|---|---|---|
| Pruebas de seguridad nuevas | `tests/test_security_hardening.py` (26 pruebas, más subcasos) | todas en verde; cada prueba de defecto falló primero (RED) por el defecto que cubre (la de valores limpios es la línea base) |
| Regresión Python | `python3 -m unittest discover -s tests` | 257 pruebas; 1 falla **preexistente**, ajena a esta auditoría (`test_anidb_uses_japanese_audio_for_sub_and_english_for_dub`) |
| Regresión Kotlin | `./gradlew :app:testDebugUnitTest` | 111 pruebas, 0 fallas |
| SAST Python | Bandit 1.9.4 | 1 HIGH (B324, SHA-1 no criptográfico → marcado `usedforsecurity=False`), 19 LOW (except/pass, uso de subprocess sin shell) |
| SAST Android | Android Lint (AGP 9.5.3) | 0 avisos de la categoría Security |
| SCA | API de OSV.dev (consulta por paquete y versión) | ver SEC-15; dependencias de Android sin CVE conocidos |
| Secretos | `git grep` y `git log -p -G` con patrones de llaves, tokens, PEM, keystores | sin hallazgos en el árbol ni en el historial |
| Integridad del wrapper de Gradle | SHA-256 oficial de services.gradle.org | `gradle-wrapper.jar` coincide; checksum de la distribución añadido |
| TLS en mpv | mpv 0.41 contra `self-signed.badssl.com` y streams reales | con `--tls-verify=yes` rechaza el certificado y reproduce los tres modos reales |
| Extremo a extremo (Python de la app) | `mobile_api` contra Miruro y JKAnime reales | resolución, subtítulo https y proxy con ruta secreta funcionando |

## 3. Resumen de hallazgos

| ID | Severidad | Título | Estado |
|---|---|---|---|
| SEC-01 | High | Verificación TLS desactivada en mpv, IINA, flatpak mpv, syncplay y mpv-android | Corregido |
| SEC-02 | High | Inyección de opciones en el reproductor con datos del proveedor | Corregido |
| SEC-12 | High | Inyección en `sed` al escribir el historial (lo borra en macOS; ejecución con GNU sed); historial legible por otros usuarios | Corregido |
| SEC-24 | High | `animux -d`: `aria2c` sin verificar TLS; título del proveedor usado como ruta de archivo | Corregido |
| SEC-14 | High | No existe build Release: APK depurable, firmado con llave debug, sin R8 | Corregido (falta probar en release los cuatro modos) |
| SEC-03 | Medium | Inyección de opciones en `yt-dlp` y `curl-cffi` (URL sin `--`) | Corregido |
| SEC-04 | Medium | Lectura de archivos locales vía `file:`, `ftp:` o `data:` en la capa HTTP de los extractores | Corregido |
| SEC-05 | Medium | Proxy HLS: lectura de archivos locales, SSRF a la red interna, memoria sin límite, rutas predecibles | Corregido |
| SEC-07 | Medium | La fachada de Android aceptaba cualquier esquema; la configuración de red de Android no protege a Python | Corregido |
| SEC-08 | Medium | Iframe del Web Player sin sandbox | Corregido (pendiente de validación en vivo) |
| SEC-09 | Medium | ExoPlayer y Coil aceptaban `file:`, `content:` y similares; se permitía redirigir de https a http | Corregido |
| SEC-10 | Medium | Respaldo automático en la nube del historial y la biblioteca (`allowBackup` por defecto) | Corregido |
| SEC-13 | Medium | Código que leía las cookies de Safari y Chrome del usuario (AnimeFLV) | Corregido (eliminado) |
| SEC-15 | Medium | Dependencias de escritorio sin fijar; `yt-dlp` y `urllib3` instalados con avisos de seguridad | Mitigado en el equipo; falta el yt-dlp de Homebrew y fijar versiones |
| SEC-16 | Medium | Cadena de suministro: instalador sin verificación de integridad, pip de Chaquopy sin hashes, sin verificación de dependencias de Gradle, CI mínima | Parcial |
| SEC-06 | Low | Respuestas de tamaño ilimitado (agotamiento de memoria) | Corregido |
| SEC-11 | Low | Registros con actividad de visualización y texto de subtítulos | Corregido |
| SEC-17 | Low | El opener de Python sigue redirecciones de https a http | Abierto |
| SEC-18 | Low | `ep_no` interpolado en expresiones `sed` | Abierto |
| SEC-19 | Low | Bloques `except: pass` en rutas de respaldo de red | Abierto |
| SEC-25 | Informational | Descargas sin conexión y respaldo de biblioteca: nueva superficie revisada | Controlado (falta ver la pantalla de bloqueo) |
| SEC-26 | Informational | Inicio con listas en línea (AniList y portadas de AnimeAV1/JKAnime): nueva superficie revisada | Controlado |
| SEC-27 | Informational | Medición en paralelo de los servidores de un episodio: más conexiones simultáneas a los proveedores | Controlado |
| SEC-20 | Informational | Llave de cliente de mkissa en el script | Aceptado (no es un secreto del usuario) |
| SEC-21 | Informational | La salida de `ani-skip` se pasa sin comillas a mpv a propósito | Aceptado |
| SEC-22 | Informational | La caché de subtítulos en Android nunca se poda | Aceptado (Android gestiona `cacheDir`) |

---

## 4. Hallazgos en detalle

### SEC-01 — Verificación TLS desactivada en los reproductores de escritorio
- **Categoría OWASP:** MASVS-NETWORK-1 / Mobile Top 10 M5 (comunicación insegura)
- **Archivo:** `animux`, función `play_episode` (líneas de lanzamiento de mpv, IINA, flatpak, syncplay y mpv-android)
- **Evidencia:** cada lanzamiento pasaba `--tls-verify=no` (`--mpv-tls-verify=no` en IINA). Además, `mpv --list-options` muestra `--tls-verify Flag (default: no)`: quitar el flag **no basta**.
- **Impacto:** un atacante en la red (Wi-Fi pública, proxy hostil) puede sustituir el video o los subtítulos. El demuxer de FFmpeg y los parsers de subtítulos procesan ese contenido, lo que es superficie de explotación de memoria.
- **Probabilidad:** media. Requiere posición MITM, pero se usa en redes no confiables.
- **Severidad:** High
- **Solución aplicada:** se lanza siempre con `--tls-verify=yes` (`--mpv-tls-verify=yes` en IINA). Para mpv-android se escribe `tls-verify=yes` en su archivo de configuración.
- **Prueba:** `PlayerLaunchSecurityTests.test_every_mpv_family_player_verifies_tls_certificates` ejecuta `play_episode` con un reproductor falso y revisa su argv real. `test_no_launch_line_disables_tls_verification` comprueba que el flag inseguro ya no existe. En la Mac, mpv 0.41 rechazó `self-signed.badssl.com` ("certificate verify failed") y reprodujo los streams reales de Miruro, JKAnime y mp4upload.
- **Estado:** Corregido (`ba3395a`)

### SEC-02 — Inyección de opciones en el reproductor
- **Categoría OWASP:** MASVS-CODE-4 (validación de entradas) / Mobile Top 10 M4
- **Archivos:** `animux` (`$_animux_subtitle_flag`, `$_animux_audio_flag`, `${provider_origin:+…}` y `$refr_flag` sin comillas); `extractor.py` (`print_episode_result` imprimía los valores tal cual)
- **Evidencia:** con una `subtitle_url` del proveedor igual a `https://s/a.vtt --log-file=/tmp/pwn`, mpv recibió `--log-file=/tmp/pwn`, `--o=…`, `--script=…` e `--input-ipc-server=…` como opciones separadas. Lo reproduce la prueba antes de la corrección. Un salto de línea en un campo además agregaba líneas `clave >valor` falsas a la salida que lee el shell.
- **Impacto:** escritura de archivos arbitrarios (`--log-file=~/.zshrc` con contenido parcialmente controlado). Eso puede llevar a ejecución de código en la siguiente sesión del shell.
- **Probabilidad:** baja. Requiere un proveedor malicioso o comprometido.
- **Severidad:** High
- **Solución aplicada:** defensa en dos capas.
  1. `extractor.py` exige que la URL del stream sea http(s), en una línea y sin espacios; si no, falla, y el shell prueba otro servidor. Las URLs secundarias, el Origin (solo `esquema://host[:puerto]`, sin comas) y los idiomas se validan con `extractors/safety.py`; un valor inválido se descarta.
  2. El shell pone entre comillas cada valor del proveedor (`${var:+"$var"}`).
- **Prueba:** `test_hostile_provider_values_cannot_add_player_options` y la clase `EpisodeResultSanitizingTests` (4 casos).
- **Estado:** Corregido (`ba3395a`)

### SEC-03 — Inyección de opciones en yt-dlp y curl-cffi
- **Categoría OWASP:** MASVS-CODE-4
- **Archivos:** `extractors/base.py` (`_get_url_via_ytdlp`), `extractors/animeflv.py`, `extractors/anidb.py`, `extractors/anizone.py`
- **Evidencia:** la URL iba como último argumento sin `--`. Una URL `--exec=…` se interpretaría como opción; `yt-dlp --exec` ejecuta comandos.
- **Impacto:** ejecución de comandos si una URL del proveedor llega sin pasar por `urljoin`.
- **Probabilidad:** baja.
- **Severidad:** Medium
- **Solución aplicada:** se agrega `--` antes de la URL en todas las llamadas. `curl-cffi` lo acepta (verificado con `curl-cffi get … -- https://example.com/`).
- **Prueba:** `SubprocessOptionInjectionTests` y el ajuste en `test_anidb_extractor.py`.
- **Estado:** Corregido (`ba3395a`)

### SEC-04 — Lectura de archivos locales desde la capa HTTP
- **Categoría OWASP:** MASVS-PLATFORM / API Security Top 10 API7 (SSRF)
- **Archivos:** `extractors/base.py:244` (`build_opener` incluye FileHandler, FTPHandler y DataHandler); `extractors/gogoanime.py`, `extractors/streaming.py` (`urllib.request.urlopen`)
- **Evidencia:** `_download_webpage("file:///…")` devolvía el contenido del archivo (prueba RED).
- **Impacto:** una URL extraída de una página del proveedor podía leer archivos del usuario dentro del proceso.
- **Severidad:** Medium
- **Solución aplicada:** `extractors/safety.py` crea un opener que solo tiene los handlers HTTP(S), y un `urlopen` que rechaza otros esquemas. También comprueba los destinos de las redirecciones. Los extractores y las sondas de `streaming.py` lo usan.
- **Prueba:** `LocalSchemeTests` (`file:` y `data:`).
- **Estado:** Corregido (`ba3395a`)

### SEC-05 — Proxy HLS: archivos locales, SSRF, memoria y rutas predecibles
- **Categoría OWASP:** API7 (SSRF), API4 (consumo de recursos sin límite), MASVS-NETWORK
- **Archivo:** `extractors/hls_proxy.py` (lo usan el escritorio y Android)
- **Evidencia (antes):**
  - las URIs del playlist se registraban y se descargaban con `urllib.request.urlopen`, sin validar el esquema ni el host. Un segmento `file:///…` servía el archivo local (prueba RED);
  - `response.read()` no tenía límite, y se hacían 8 prefetches en paralelo;
  - las rutas eran `/p/0.m3u8`, `/s/1.ts`…, enumerables por cualquier proceso local; en Android, el loopback lo comparten todas las apps.
- **Impacto:** lectura de archivos y peticiones a la red interna (router, `169.254.169.254`, servicios en `localhost`). Un playlist enorme podía agotar la memoria y cerrar la app. Otra app del teléfono podía usar el proxy.
- **Severidad:** Medium
- **Solución aplicada:**
  - solo se permite http(s);
  - las URIs del playlist y las redirecciones no pueden ir a hosts privados, de loopback, link-local, multicast o reservados, **salvo que el stream inicial ya esté en uno** (ancla de confianza);
  - límites de 8 MB por playlist y 64 MB por segmento;
  - un secreto `secrets.token_urlsafe(18)` en cada ruta, comparado con `hmac.compare_digest`.
- **Prueba:** `HlsProxyUpstreamValidationTests` (5 casos) y la suite existente `test_hls_proxy.py`. Probado contra Miruro y JKAnime reales.
- **Estado:** Corregido (`ba3395a`)

### SEC-06 — Respuestas de tamaño ilimitado
- **Categoría OWASP:** API4
- **Archivos:** `extractors/base.py`, `animeflv.py`, `miruro.py`, `gogoanime.py`, `mobile_api._post_json`
- **Solución aplicada:** `read_limited` con 16 MB por página, 2 MB para AniList y 64 KB para cuerpos de error. Una respuesta más grande es un error, no un éxito truncado.
- **Prueba:** `PageSizeLimitTests`
- **Severidad:** Low · **Estado:** Corregido (`ba3395a`)

### SEC-07 — Fachada de Android sin validación de URLs
- **Categoría OWASP:** MASVS-NETWORK-1, MASVS-CODE-4
- **Archivo:** `android/app/src/main/python/mobile_api.py` (`episode`, `subtitle`, `proxy_start`)
- **Evidencia:** `subtitle("file:///…")` copiaba un archivo con forma de subtítulo a la caché. `episode` devolvía cualquier esquema al reproductor.
- **Detalle importante:** `network_security_config.xml` solo gobierna la red de Java/Kotlin. Los sockets de Python (Chaquopy) **no** están cubiertos, así que las reglas deben vivir en Python.
- **Solución aplicada:**
  - la URL del stream debe ser http(s), si no es un error;
  - el Referer y la URL de subtítulos inválidos se vacían; el Origin se valida;
  - los subtítulos solo se aceptan por **https**;
  - `proxy_start` rechaza URLs que no sean http(s).
- **Prueba:** `MobileFacadeUrlTests` y `MobileFacadeEpisodeTests`; fixtures de `test_mobile_api.py` actualizados a https.
- **Severidad:** Medium · **Estado:** Corregido (`ba3395a`)

### SEC-08 — Iframe del Web Player sin sandbox
- **Categoría OWASP:** MASVS-PLATFORM-2 (contenido web)
- **Archivo:** `animux`, función `animux_create_web_player`
- **Evidencia:** la página del proveedor (megaplay) se incrustaba sin `sandbox`, sin política de referrer y sin CSP. Podía abrir ventanas emergentes y navegar la pestaña principal hacia una página de phishing.
- **Solución aplicada:**
  - solo URLs `https://` sin espacios ni caracteres de control;
  - `sandbox="allow-scripts allow-same-origin allow-presentation"`, sin top-navigation ni popups;
  - `referrerpolicy="no-referrer"`;
  - CSP `default-src 'none'; frame-src https:; …`.
- **Prueba:** `WebPlayerSandboxTests` (2 casos).
- **Pendiente:** confirmar en vivo que el reproductor de megaplay funciona con el sandbox (ver el plan, R-07).
- **Severidad:** Medium · **Estado:** Corregido; validación en vivo pendiente

### SEC-09 — Esquemas locales en ExoPlayer y Coil
- **Categoría OWASP:** MASVS-PLATFORM, MASVS-NETWORK
- **Archivos:** `ui/player/AnimuxPlayer.kt` (`DefaultDataSource` abre `file:`, `content:`, `asset:`…; `setAllowCrossProtocolRedirects(true)`); `data/Json.kt` (portadas)
- **Solución aplicada:**
  - `data/UrlPolicy.kt`: `isPlayableUrl` acepta https, o http **solo** hacia `127.0.0.1` con puerto (el proxy); `isHttpsUrl` es para las portadas;
  - `PlayerViewModel` falla con "URL de stream inválida" antes de `engine.prepare`;
  - ya no se permiten redirecciones entre protocolos.
- **Prueba:** `UrlPolicyTest` (3 casos, 12 URLs hostiles), `PlayerViewModelTest.localSchemeStreamsAreRefused`, `JsonTest.nonHttpsCoversAreDropped`.
- **Severidad:** Medium · **Estado:** Corregido (`8e54679`)

### SEC-10 — Respaldo automático de datos personales
- **Categoría OWASP:** MASVS-STORAGE-2 / Mobile Top 10 M6 (privacidad)
- **Archivo:** `AndroidManifest.xml` (sin `allowBackup`, que por defecto es `true`)
- **Impacto:** el historial, la biblioteca y los ajustes se copiaban a la nube de Google y en las transferencias entre dispositivos.
- **Solución aplicada:** `android:allowBackup="false"` y `data_extraction_rules.xml`, que excluye todos los dominios en `cloud-backup` y en `device-transfer`.
- **Efecto para el usuario:** al cambiar de teléfono no se lleva la biblioteca de la app. Es reversible si se prefiere conservarla.
- **Severidad:** Medium · **Estado:** Corregido (`8e54679`)

### SEC-11 — Registros con información personal
- **Categoría OWASP:** MASVS-STORAGE-2 (registros)
- **Archivos:** `ui/player/AnimuxPlayer.kt`, `ui/Nav.kt`
- **Evidencia:** logcat recibía el episodio, la fuente, posiciones y el **texto de los subtítulos** (`CUES text=…`) en todos los builds.
- **Solución aplicada:** los diagnósticos del reproductor solo se registran si `BuildConfig.DEBUG`; el texto de los subtítulos no se registra nunca. En el escritorio ya había un redactado de tokens en las URLs de depuración (`animux`, filtros `token|st|e|signature|auth|key`).
- **Severidad:** Low · **Estado:** Corregido (`8e54679`)

### SEC-12 — Inyección en `sed` al escribir el historial e historial legible
- **Categoría OWASP:** MASVS-CODE-4, MASVS-STORAGE-1
- **Archivo:** `animux`, `update_history` e inicialización de `hist_dir`
- **Evidencia:** `sed -E "s|…${id}…|…${title}|"` con el título del proveedor. Con un `|` en el título, BSD sed falla y el `mv` siguiente **deja el historial vacío** (prueba RED). Con GNU sed, el flag `e` ejecutaría el resultado como comando. En el equipo auditado, `~/.local/state/animux/ani-hsts` tenía permisos `0644` y la carpeta `0755`.
- **Solución aplicada:** `awk` recibe los valores por `ENVIRON`, como datos y no como programa; tabs y saltos de línea se reemplazan. Archivo temporal con `umask 077`, `chmod 600` y `mv` atómico; si algo falla, no se toca el original. La carpeta se crea con `0700` y el historial existente se pasa a `0600` al arrancar.
- **Prueba:** `HistoryFileTests` (2 casos).
- **Severidad:** High · **Estado:** Corregido (`70a1971`)

### SEC-13 — Lectura de cookies del navegador
- **Categoría OWASP:** MASVS-PRIVACY / mínimo privilegio
- **Archivo:** `extractors/animeflv.py` (`_get_url_via_ytdlp_advanced`, `_download_webpage_premium`)
- **Evidencia:** `yt-dlp --cookies-from-browser safari|chrome` ("Usa las cookies reales de Safari/Chrome del usuario sin preguntar"). Ninguna de las dos funciones tenía llamadas.
- **Solución aplicada:** se eliminaron las dos funciones.
- **Prueba:** `test_animeflv_never_reads_browser_cookies`
- **Severidad:** Medium · **Estado:** Corregido (`ba3395a`)

### SEC-24 — Descargas de escritorio sin TLS y con rutas controladas por el proveedor
- **Categoría OWASP:** MASVS-NETWORK-1, MASVS-CODE-4
- **Archivo:** `animux`, función `download` (`animux -d`)
- **Evidencia:**
  - `aria2c … --check-certificate=false` descargaba MP4 sin verificar el certificado;
  - `-o "$download_dir/$2.mp4"` usaba el título del proveedor tal cual: un `../` escribía fuera de la carpeta de descargas y un `%(...)s` se expandía como plantilla de yt-dlp;
  - la URL iba antes de `--` en yt-dlp.

  Las cuatro pruebas fallaron antes de corregir. Se encontró después de la auditoría inicial, al revisar las descargas.
- **Impacto:** un atacante en la red podía sustituir el archivo descargado; un proveedor hostil podía escribir un `.mp4` en cualquier carpeta del usuario.
- **Severidad:** High
- **Solución aplicada:**
  - `--check-certificate=true`;
  - el nombre de archivo se limpia: sin `/`, `\`, `%` ni caracteres de control, y sin `.`, `-` o espacios al inicio;
  - `--` antes de la URL en yt-dlp.
- **Prueba:** `DownloadSecurityTests` (4 casos). Con la herramienta real, `aria2c` descarga de `example.com` y rechaza `self-signed.badssl.com`.
- **Estado:** Corregido

### SEC-14 — No existe build Release
- **Categoría OWASP:** MASVS-RESILIENCE, MASVS-CODE-2 / Mobile Top 10 M8 (configuración insegura)
- **Archivo:** `android/app/build.gradle.kts` (sin `buildTypes.release` configurado, sin `signingConfig`, sin `minifyEnabled`)
- **Evidencia:** el APK del teléfono es `debug`: `android:debuggable=true` y firmado con la llave de depuración.
- **Impacto:** quien tenga acceso USB al teléfono desbloqueado puede usar `run-as` para leer los archivos privados de la app y adjuntar un depurador. Sin R8, el APK es más fácil de analizar.
- **Severidad:** High, porque bloquea el Security Gate para una versión "de producción". Para el uso actual (personal, por sideload) el riesgo práctico es bajo.
- **Recomendación:** build Release firmado con una llave propia guardada fuera del repositorio (Keystore del sistema o gestor de secretos), con `isMinifyEnabled = true`, reglas de R8 para Chaquopy y Media3, y `isDebuggable = false`.
- **Estado:** Corregido el 2026-12-13 (rama `feat/offline-downloads`, commit `ff9b5bc`).
  - `buildTypes.release`: `isMinifyEnabled`, `isShrinkResources`, `isDebuggable = false`; reglas de R8 para `com.chaquo.python.**`.
  - Llave PKCS12 RSA 4096 en `~/.android/animux-release.jks`, fuera del repositorio; la contraseña vive en el llavero de macOS (servicio `animux-release-keystore`) y `android/scripts/build-release.sh` la pasa por variables de entorno. `*.jks` y `*.keystore` están en `.gitignore`.
  - Sin las variables, `preReleaseBuild` falla ("release signing not configured"): no se puede generar un release sin firmar ni con la llave debug.
  - El build de depuración usa otro paquete (`com.animux.app.dev`), así que ya no se instala encima del release.
- **Evidencia:**
  - `apksigner verify --print-certs`: `CN=animux`, SHA-256 del certificado `021fce7a…2720`.
  - `aapt dump badging` no muestra `application-debuggable`; `run-as com.animux.app` responde "package not debuggable".
  - Migración en el teléfono: biblioteca exportada, debug desinstalado (con aprobación), release 0.2.0 instalado, biblioteca importada ("importado: 2 series · 4 en historial").
  - Reproducción con R8: el release reprodujo un episodio en el teléfono (pista de audio `CONTENT_TYPE_MOVIE` activa, `KEEP_SCREEN_ON`). ❔ Falta confirmar los cuatro modos (sub es, sub en, dub es, dub en).

### SEC-25 — Descargas sin conexión y respaldo de biblioteca (revisión de nueva superficie)
- **Categoría OWASP:** MASVS-STORAGE-1/2, MASVS-PLATFORM-1, MASVS-PRIVACY-1, MASVS-NETWORK-1
- **Qué se agregó (Android 0.2.0):**
  - descargar un episodio, la serie completa o solo los no vistos, y verlos sin conexión;
  - exportar e importar la biblioteca con el selector de archivos del sistema (SAF).
- **Amenazas consideradas y controles:**
  - **URL de descarga maliciosa o SSRF:** la URL sale de `episode()`, que solo exige esquema permitido y un host (SEC-07). Las descargas no pasan por el proxy de Python, así que Kotlin aplica su propio bloqueo (`isDownloadableUrl`):
    - solo `https`;
    - rechaza localhost, loopback, redes privadas, link-local (incluido `169.254.169.254`), CGNAT, multicast, ULA de IPv6, IPv4 mapeadas y formas numéricas ofuscadas (`2130706433`, `127.1`, `0x7f…`);
    - se comprueba antes de empezar (`DownloadWorker`) y en cada petición de playlist, segmento o clave (resolver de Media3);
    - Media3 no sigue redirecciones entre protocolos.
    - Residual: las redirecciones del mismo protocolo y los nombres DNS que resuelven a IPs privadas no se vuelven a comprobar (igual que T19).
  - **Fuentes de solo Web Player:** se rechazan.
  - **Agotamiento del almacenamiento:**
    - 1 GB libre para empezar cada episodio, y 300 MB mínimo durante la descarga (si baja de ahí, se detiene, se borra lo parcial y la cola espera);
    - tope de 3 GB por episodio; cola de máximo 300; una descarga a la vez; 720p por defecto;
    - cuando una nueva resolución cambia la URL, la descarga parcial anterior se borra antes de empezar, para que no queden bytes huérfanos en la caché;
    - un episodio borrado mientras se resolvía o descargaba no se conserva, y su subtítulo se borra.
  - **Acceso de otras apps a los videos:** todo vive en almacenamiento privado (`noBackupFilesDir/downloads`), fuera de la galería y de los respaldos. No se usa almacenamiento compartido ni se pide permiso de archivos. Los subtítulos copiados usan nombres `sha256(id)`, nunca el título del proveedor.
  - **Privacidad en la pantalla de bloqueo:** la notificación es `VISIBILITY_PRIVATE` con versión pública "animux · descargando", sin título del anime.
  - **Componentes nuevos:** `DownloadsService` con `exported=false` y tipo `dataSync`; la acción "cancelar" usa un `PendingIntent` explícito e inmutable.
  - **URLs firmadas que caducan:** cada episodio se resuelve justo antes de descargarlo. Con 403, 404 o 410 se resuelve de nuevo una vez y luego se marca como fallido, sin reintentos infinitos.
  - **Caída de internet:** si 3 episodios seguidos fallan sin respuesta del servidor, la cola se pausa ("sin conexión: la cola espera") en lugar de marcar todo como fallido. Al volver una red validada, la cola se reanuda si Android permite iniciar el servicio; si lo rechaza (app en segundo plano o límite diario de `dataSync`), se registra y la cola espera a la próxima apertura, sin cerrar la app.
  - **Datos móviles:** solo Wi-Fi por defecto; el usuario puede cambiarlo en Ajustes.
  - **Respaldo:** el archivo lo elige el usuario por SAF, sin permiso de almacenamiento. La importación valida tamaño (5 MB, antes de entrar a Python), formato `animux-backup`, versión 1 y tipos. Escribe de forma atómica y restaura la biblioteca si falla el historial; pide confirmación "sí / no" antes de reemplazar.
- **Permisos nuevos:**
  - `FOREGROUND_SERVICE` y `FOREGROUND_SERVICE_DATA_SYNC`: Android exige un servicio en primer plano para que una descarga larga siga con la pantalla apagada.
  - `POST_NOTIFICATIONS`: muestra el progreso y el botón "cancelar". Se pide una sola vez, al poner algo en cola; si se niega, la descarga sigue igual.
  - `ACCESS_NETWORK_STATE`: ya venía de Media3; ahora se declara explícitamente. Distingue Wi-Fi de datos móviles y redacta "sin conexión y sin descarga".
- **Pruebas:** `DownloadKeyTest`, `DownloadQueueTest`, `DownloadRulesTest`, `DownloadMetaTest`, `DownloadWorkerTest` (incluye URL http, Web Player, 403 y poco espacio), pruebas de descarga en `PlayerViewModelTest`, `EpisodesDownloadsTest`, `LibraryDownloadsTest`, `SettingsViewModelTest` y `BackupTests` (Python).
- **Estado:** Controlado. Verificado en el teléfono (2026-12-13): modo avión (reproducción, siguiente episodio, progreso) y cancelación a mitad de una descarga, que libera sus bytes. ❔ Falta ver la notificación en la pantalla de bloqueo (se comprobó con `dumpsys` que es `PRIVATE` con versión pública).

### SEC-26 — Listas de Inicio: últimos episodios, en emisión, tendencias y próximos estrenos (revisión de nueva superficie)
- **Categoría OWASP:** MASVS-NETWORK-1, MASVS-CODE-4, MASVS-PRIVACY-1
- **Qué se agregó (Android):** Inicio muestra los últimos episodios (portada de JKAnime, o de AnimeAV1 si falla; solo en sub es) y tres listas de AniList.
- **Amenazas consideradas y controles:**
  - **Contenido malicioso de la página o de AniList:** `extractors/home_feed.py` acepta solo slugs `[a-z0-9-]{1,120}`, episodios `\d{1,5}`, títulos sin HTML ni caracteres de control (máximo 120) e imágenes `https`; descarta lo demás y nunca lanza por un dato mal formado. Kotlin (`Json.homeFeed`) vuelve a exigir el id con el prefijo exacto de AnimeAV1 o JKAnime, el episodio numérico, la imagen `https` (`isHttpsUrl`), días y meses de una lista fija, y máximo 12 elementos por sección.
  - **Contenido para adultos:** la consulta de AniList lleva `isAdult: false` en sus tres secciones.
  - **Red y tamaño:** todo pasa por `safe_urlopen` con `read_limited` (3 MB por portada, 2 MB para AniList) y timeout de 15 s.
  - **Disponibilidad:** cada sección falla sola; sin red se usa una caché de hasta 24 h o se ocultan las secciones. Las listas y la portada de "continuar" van por un carril propio del puente de Python, así que una red lenta no hace esperar a la reproducción, la búsqueda ni el guardado del progreso. Además, armar las listas tiene un tope de unos 20 s (AniList 10 s; la portada de respaldo solo si queda tiempo).
  - **Privacidad:** las listas no llevan datos del usuario (solo la fecha de hoy para próximos estrenos). La portada de "continuar" sí envía a AniList el título de la serie que el usuario está viendo, sin cuenta ni identificador; se pide una vez por título mientras la app está abierta ("sin portada" no se vuelve a pedir; solo un error de red). Buscar ya enviaba a AniList los títulos de sus vistas previas. Los registros solo nombran la clase del error, sin URLs ni títulos.
  - **Caché:** `home_feed_v2_<idioma>_<sub|dub>.json` en `cacheDir` (privado), escrito de forma atómica; un archivo corrupto o viejo se ignora.
- **Imágenes:** solo `https` y solo de `s4.anilist.co`, `cdn.animeav1.com` y `cdn.jkdesa.com` (lista fija en Python, `home_feed.COVER_HOSTS`, y en Kotlin, `Json.feedImage`). Una página hostil no puede hacer que el teléfono pida un rastreador ni una dirección de la red local. Los hosts de datos ya estaban en uso.
- **Residual:** si un sitio cambia su HTML, la fila de últimos episodios desaparece hasta actualizar el parser; el usuario no ve un error.
- **Pruebas:** `tests/test_home_feed.py` (11), `HomeFeedTests` en `tests/test_mobile_api.py` (13), `HomeFeedJsonTest` (10), `HomeViewModelTest` (+9), `SearchViewModelTest.presearchRunsOnceAndSkipsBlank`, `IframeVideoRegexTests` (2).
- **Severidad:** Informational · **Estado:** Controlado

### SEC-27 — Medir los servidores de un episodio a la vez (revisión de nueva superficie)

- **Qué cambia:** al abrir un episodio se resuelven y miden hasta 4 servidores de la misma fuente al mismo tiempo, en lugar de quedarse con el primero que responde (`extractors/__init__.py`, `_race_servers`). También se miden los archivos directos (mp4) con una sola conexión (`streaming.probe_progressive_throughput`).
- **Superficie nueva:** más peticiones simultáneas a sitios que ya se usaban (hasta 4 servidores × 3 segmentos). No hay dominios, dependencias ni permisos nuevos.
- **Controles:**
  - Toda petición sigue pasando por `safe_urlopen` (solo http/https, sin TLS desactivado) y la URL ganadora sigue validándose en `mobile_api.episode` (SEC-07).
  - Límites fijos: 4 servidores, 8 s para obtener los enlaces, 4,5 s para medir cada uno, 4 MB como máximo por archivo directo y 512 KB por segmento HLS. La medición se corta antes si a los 0,75 s ya va a 1,5x o más.
  - Al terminar la carrera se detienen las mediciones que quedaron a medias (`stop`), y la prueba HLS usa hilos daemon simples (no `ThreadPoolExecutor`, cuyos hilos Python espera al salir): un servidor colgado no bloquea el episodio ni el cierre del programa (`test_abandoned_probe_does_not_hold_the_program_exit`).
  - Si ningún servidor da su enlace a tiempo, esa fuente se intenta a la manera anterior (sin tope total) en vez de descartarla: una red lenta no deja sin episodio.
  - Con una transmisión lenta ya encontrada, no se buscan otras fuentes después de 8 s.
  - **Datos móviles:** medir puede bajar hasta ~1,5 MB por servidor HLS (4 MB si es archivo directo) al abrir un episodio, antes ~1,5 MB por fuente; el corte temprano lo reduce cuando el servidor es rápido.
  - Los errores de cada servidor se registran con `_record_error`, que oculta URLs y tokens.
  - La página del episodio se guarda 2 minutos solo en memoria, para no descargarla una vez por servidor.
- **Riesgo residual:** la medición es una muestra de unos segundos; un CDN puede cambiar de velocidad durante el episodio. Un archivo directo se compara contra un episodio de 24 min: una película parece más exigente de lo que es (error del lado seguro).
- **Inicio y splash (mismo cambio):** el logo del sistema se mantiene hasta que Inicio está listo, como máximo 4 s (`SplashGate`); solo en un arranque nuevo. Las listas guardadas de hasta 24 h se muestran primero (`home_feed(..., allow_stale=True)`): son las mismas que ya se mostraban sin conexión, validadas otra vez en `Json.homeFeed`.
- **Pruebas:** `ParallelServerRaceTests` (11), `ReviewFindingTests` (4), `ServerContextReuseTests` (2), `HlsThroughputProbeTests` (+3), `SpeedAwareSourceSelectionTests` (+1) en `tests/test_stream_speed_selection.py`; `tests/test_mobile_api.py` (+3 `allow_stale`); `SplashGateTest` (2), `HomeViewModelTest` (+5), `HomeFeedJsonTest.staleFlagIsRead`.
- **Pendiente:** antes de Android 12 no hay logo del sistema: la espera (máx. 4 s) se ve como pantalla oscura.

### SEC-15 — Dependencias de escritorio sin fijar y vulnerables en el equipo
- **Categoría OWASP:** MASVS-CODE-3 / Mobile Top 10 M2 (cadena de suministro)
- **Evidencia (OSV.dev):**
  - `yt-dlp 2026.6.9` instalado: GHSA-6v4j-43gg-vj32 (High, inyección de comandos con `--write-link`, corregido en 2026.7.4). animux no usa `--write-link`, así que la explotabilidad es baja.
  - `urllib3 2.7.0`: GHSA-8988-9cw3-xx77 (High), GHSA-vxq7-64xx-v4gw (High) y GHSA-gh4c-6fx4-qh6g (Moderate), corregidos en 2.8.0.
  - Sin CVE conocidos: `cryptography 50.0.0`, `curl_cffi 0.15.0`, `yt-dlp 2026.12.12` (Android) y todas las dependencias de Android (Media3 1.11.1, Coil 3.7.0, OkHttp 4.12.1, Navigation 2.10.2, Activity 1.13.0, Coroutines 1.11.0).
- **Recomendación:** actualizar `yt-dlp` y `urllib3` en el entorno del usuario y documentar versiones mínimas en el README.
- **Estado:** Mitigado en el equipo (2026-12-13, con aprobación del usuario). Python 3.13 (el que usa animux) y 3.12 quedaron con `yt-dlp 2026.12.12` y `urllib3 2.8.0`; OSV no devuelve avisos para esas versiones y `pip check` no encuentra conflictos. Pendiente: el yt-dlp de Homebrew (2026.8.19, sin avisos propios) trae su copia de `urllib3 2.7.0`. No es el primero en el PATH, pero hay que actualizarlo con `brew upgrade yt-dlp`. También faltan las versiones mínimas en el README (plan R-02). La reproducción con mpv después de la actualización está verificada en los tres modos de escritorio.

### SEC-16 — Cadena de suministro y CI
- **Categoría OWASP:** Mobile Top 10 M2
- **Evidencia:**
  - `install.sh` descarga el tarball de `main` por HTTPS sin checksum ni firma;
  - Chaquopy instala `yt-dlp` desde PyPI sin `--require-hashes`;
  - no hay `gradle/verification-metadata.xml`;
  - la CI solo corre `sh -n` y `unittest`; las acciones están fijadas por etiqueta y no por SHA; no hay escaneo de secretos ni revisión de dependencias.
- **Ya aplicado:** `distributionSha256Sum` de Gradle 9.6.0 (checksum oficial). El `gradle-wrapper.jar` del repositorio coincide con el SHA-256 oficial.
- **Estado:** Parcial (plan R-03, R-04, R-05)

### SEC-17 — Redirección de https a http en Python
- **Archivo:** `extractors/safety.py` (`HttpOnlyRedirectHandler` acepta http y https)
- **Impacto:** un servidor https puede redirigir a http y exponer esa petición a un atacante en la red. El contenido igual se valida, y los streams del escritorio ahora verifican TLS en mpv.
- **Recomendación:** bloquear la bajada de https a http, después de medir qué proveedores la usan.
- **Severidad:** Low · **Estado:** Abierto (plan R-06)

### SEC-18 — `ep_no` interpolado en `sed`
- **Archivo:** `animux` (cálculo del episodio siguiente y anterior, `sed -n "/^${ep_no}$/…"`)
- **Impacto:** un número de episodio con `/` podría agregar comandos de `sed` (`w archivo`). `ep_no` sale de la lista del proveedor, filtrada como numérica en la mayoría de las rutas.
- **Recomendación:** usar `awk` con `ENVIRON`, igual que en SEC-12.
- **Severidad:** Low · **Estado:** Abierto (plan R-08)

### SEC-19 — `except: pass` en rutas de respaldo de red
- **Evidencia:** Bandit B110/B112, 11 casos (`animeflv.py`, `base.py`, `anizone.py`…).
- **Impacto:** se ocultan fallas de red. No se encontró ninguno que oculte una falla de validación de seguridad: las validaciones nuevas lanzan excepciones y se registran.
- **Recomendación:** registrar la causa con `_log` (sin URLs firmadas).
- **Severidad:** Low · **Estado:** Abierto (plan R-09)

### SEC-20, SEC-21, SEC-22 — Informativos
- **SEC-20:** la llave AES de mkissa la entrega el propio proveedor al cliente (ofuscación pública). No es un secreto del usuario ni del proyecto.
- **SEC-21:** `$skip_flag` contiene opciones de mpv generadas por `ani-skip`, una herramienta local que el usuario instala. Se pasan sin comillas a propósito.
- **SEC-22:** los subtítulos se guardan en `cacheDir` con nombre hasheado y escritura atómica; Android vacía `cacheDir` cuando necesita espacio.

## 5. No aplica

- **Autenticación y autorización (sección 6 del encargo):** la aplicación no tiene cuentas, sesiones, tokens ni backend propio. No hay IDOR/BOLA ni OAuth que revisar.
- **iOS:** no existe proyecto iOS.
- **Certificate pinning:** no hay servicios propios. Los CDNs de terceros rotan certificados sin aviso; fijarlos rompería la reproducción sin una relación de confianza que proteger. Se usa la validación estándar del sistema.
- **WebView en Android:** la app no usa WebView. El fallback web de Gogoanime se aplazó a v1.1, en parte por este riesgo.

## 6. Cobertura y límites

- **Revisado línea por línea:** las rutas de red, subprocesos, reproductor, proxy, almacenamiento y registros del escritorio y de Android. El script `animux` (~5 600 líneas) se revisó por patrones de riesgo (`eval`, `sed` y `awk` con datos, opciones sin comillas, temporales, TLS, `rm -rf`, lanzamientos de procesos) y no línea por línea.
- **No verificado en el teléfono:** la reproducción con el APK nuevo. El teléfono estaba bloqueado y no se desbloqueó; queda como prueba pendiente R-10. La misma lógica de Python se probó en la Mac contra proveedores reales.
- **No verificado en vivo:** el Web Player de megaplay con sandbox (R-07).
- **No ejecutado:** shellcheck (no instalado), MobSF y OWASP Dependency-Check, y pruebas dinámicas con un proxy MITM.
- **Riesgos residuales:** ver `THREAT_MODEL.md`, sección 8.
