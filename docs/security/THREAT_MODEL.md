# Modelo de amenazas — animux

**Fecha:** 2026-12-13 · Complementa `SECURITY_AUDIT.md` (IDs `SEC-xx`) y `SECURITY_REMEDIATION_PLAN.md` (IDs `R-xx`).

## 1. Contexto

animux reproduce anime buscando en proveedores externos. Tiene dos clientes que
comparten la capa de extracción en Python:

- **CLI de escritorio** (macOS/Linux): un script POSIX sh orquesta los extractores
  de Python y lanza un reproductor externo (mpv, IINA, VLC…).
- **App Android** (uso personal, por sideload): una interfaz en Kotlin y Compose,
  con Python incrustado (Chaquopy) y ExoPlayer.

No hay backend propio, cuentas, pagos ni telemetría.

## 2. Activos protegidos

| Activo | Dónde vive | Sensibilidad |
|---|---|---|
| Historial de visualización y progreso | Escritorio: `~/.local/state/animux/ani-hsts`, `library.json`. Android: `filesDir/library.json`, `history.json` | Personal: revela hábitos y gustos |
| Biblioteca, favoritos y estados | Mismos archivos | Personal |
| Preferencias (modo, idioma, fuentes) | Escritorio: variables y config. Android: SharedPreferences | Baja |
| Integridad del dispositivo y del usuario de la Mac | Shell, `~/.zshrc`, archivos del usuario, procesos | Crítica |
| Archivos privados de la app Android | `/data/data/com.animux.app` | Alta |
| Red local del usuario | Router, impresoras, servicios en `localhost` | Media |
| Cookies del navegador del usuario | Safari y Chrome | Alta (ya no se leen, SEC-13) |
| Recursos del dispositivo (memoria, batería, almacenamiento) | Procesos de la app y del proxy | Media |
| Episodios descargados y su lista | Android: `noBackupFilesDir/downloads/{media,subs}`, `filesDir/downloads/queue.json` | Personal: revelan qué ve el usuario; ocupan gigas |
| Archivo de respaldo de la biblioteca | Donde el usuario lo guarde (SAF) | Personal; fuera del control de la app una vez exportado |
| Llave de firma release | Mac: `~/.android/animux-release.jks` y el llavero | Alta: quien la tenga puede publicar actualizaciones de animux |

## 3. Superficie de ataque

1. **Respuestas de proveedores:** HTML, JSON, playlists HLS, URLs de stream, subtítulos y Referer/Origin sugeridos.
2. **AniList (GraphQL):** portada, sinopsis y total de episodios.
3. **Streams y CDNs:** segmentos, manifiestos, claves AES-128 y redirecciones.
4. **Reproductores externos (escritorio):** reciben argumentos construidos con datos del proveedor.
5. **Subprocesos:** `yt-dlp`, `curl-cffi`, `curl`, `awk`, `sed` y `python3 -c`.
6. **Servidores locales en 127.0.0.1:** el proxy HLS (escritorio y Android) y el Web Player (escritorio, `python3 -m http.server`).
7. **Navegador del sistema:** el Web Player abre la página de un proveedor en un iframe.
8. **Almacenamiento local:** historial, biblioteca y caché de portadas y subtítulos.
9. **Android:**
   - una única Activity exportada (LAUNCHER), sin deep links, sin WebView;
   - permiso INTERNET;
   - tráfico en claro solo hacia `127.0.0.1`;
   - build release firmado y no depurable (SEC-14 corregido);
   - servicio de descargas no exportado (`dataSync`) y su notificación;
   - selector de archivos del sistema para exportar e importar la biblioteca.
10. **Cadena de suministro:** PyPI (yt-dlp vía Chaquopy y entorno de escritorio), Maven/Google (Gradle), el instalador `install.sh` y GitHub Actions.

## 4. Fronteras de confianza

```
 [Proveedores / CDNs / AniList]  ← no confiable (Internet)
            │  HTTPS (TLS verificado)
 ═══════════╪════════════ Frontera 1: red ══════════════════════════════
            ▼
 [Extractores Python] ── safety.py: esquema http(s), tamaño, una línea, Origin, idioma
            │
 ═══════════╪════════════ Frontera 2: datos del proveedor → comandos/UI ═
            ▼                                   ▼
 [Shell animux] ── comillas, awk+ENVIRON     [Kotlin] ── UrlPolicy (https | 127.0.0.1)
            │                                   │
            ▼                                   ▼
 [mpv/IINA --tls-verify=yes]             [ExoPlayer / Coil]
            │                                   │
 ═══════════╪════════════ Frontera 3: loopback compartido ══════════════
            ▼                                   ▼
 [Proxy HLS 127.0.0.1:/<secreto>/…]  ← otras apps/procesos locales pueden conectarse
            │
 ═══════════╪════════════ Frontera 4: almacenamiento ═══════════════════
            ▼
 [Historial/biblioteca 0600 (escritorio) · sandbox de la app, sin backup (Android)]
```

## 5. Flujos de información

1. **Búsqueda:** la consulta del usuario va al proveedor por HTTPS. Vuelven títulos e IDs, que se muestran en fzf o Compose; el escritorio limpia secuencias de terminal con `sanitize_visible_text`.
2. **Resolución:**
   - el ID y el episodio van al extractor, que devuelve URL, Referer, Origin, subtítulo e idioma;
   - `print_episode_result` (escritorio) y `mobile_api.episode` (Android) validan esos valores;
   - en el escritorio el shell los lee; en Android, Kotlin.
3. **Reproducción HLS:**
   - la URL va al proxy local, que descarga el playlist, reescribe las URIs a `127.0.0.1/<secreto>/…` y descarga los segmentos con los límites de SEC-05;
   - el reproductor consume el proxy.
4. **Reproducción directa (MP4):** la URL https va directo al reproductor, con Referer y Origin.
5. **Subtítulos:**
   - Android: Python descarga solo por https, con límite de 5 MB y nombre hasheado en `cacheDir`; ExoPlayer los lee como `file://`, un archivo creado por la app.
   - Escritorio: mpv los descarga con `--sub-file` y TLS verificado.
6. **Progreso:** al 90 % el episodio se marca como visto. Se escribe `library.json` (escritura atómica, 0600) y el historial (escritura atómica, 0600).
7. **Descarga (Android):**
   - el usuario pone episodios en cola; justo antes de cada uno, `episode()` lo resuelve (URL validada) y Kotlin exige https;
   - Media3 descarga del CDN con Referer y Origin a un caché privado, con los topes de espacio y tamaño de SEC-25; el subtítulo se copia con nombre hasheado;
   - sin red, ExoPlayer lee solo de ese caché (sin escribir) y el progreso se guarda igual que en línea.
8. **Respaldo:** Python serializa `library.json` e `history.json`; Kotlin escribe el texto en el documento que eligió el usuario. Al importar, Kotlin limita a 5 MB, Python valida formato y tipos, y escribe de forma atómica tras la confirmación del usuario.
9. **Metadatos:** la consulta va a AniList por HTTPS. Vuelve la portada (solo https en Android) y la sinopsis, con el HTML quitado y un máximo de 600 caracteres.
10. **Listas de Inicio (Android):** Python pide a AniList las secciones en emisión, tendencias y próximos estrenos (sin datos del usuario; la portada de "continuar" sí envía el título que se está viendo) y, en sub es, la portada de JKAnime o, si falla, la de AnimeAV1. Valida cada campo (SEC-26), guarda el resultado en `cacheDir` por 30 min y Kotlin lo vuelve a validar antes de mostrarlo. Tocar un episodio lo reproduce por la ruta normal (flujos 2–4); tocar un título lo busca en Buscar.

## 6. Amenazas (STRIDE)

| # | STRIDE | Amenaza | Componente | Control | Estado |
|---|---|---|---|---|---|
| T1 | Spoofing | MITM sustituye video o subtítulos en una red hostil | Reproductores de escritorio | `--tls-verify=yes` (SEC-01); TLS por defecto en Python y OkHttp | Mitigado |
| T2 | Spoofing | CDN con certificado inválido se acepta | Reproductores de escritorio | SEC-01 | Mitigado |
| T3 | Tampering | El proveedor inyecta opciones de mpv mediante espacios en URLs | Shell y reproductor | Validación en `extractor.py` + comillas (SEC-02) | Mitigado |
| T4 | Tampering | Un salto de línea en un campo agrega líneas `clave >valor` falsas | `extractor.py` → shell | Campos de una sola línea (SEC-02) | Mitigado |
| T5 | Tampering / EoP | Una URL `--exec=…` se interpreta como opción de yt-dlp | Subprocesos | `--` antes de la URL (SEC-03) | Mitigado |
| T6 | Tampering / EoP | Un título con `\|e` en `sed` ejecuta un comando (GNU) o borra el historial (BSD) | `update_history` | awk + ENVIRON (SEC-12) | Mitigado |
| T7 | Tampering | Un `ep_no` con `/` agrega comandos de sed | Navegación de episodios | Filtro numérico parcial | Residual (SEC-18) |
| T8 | Information disclosure | Un playlist con `file:///` lee archivos locales a través del proxy | Proxy HLS | Solo http(s) (SEC-05) | Mitigado |
| T9 | Information disclosure | Una URL de página `file://` se lee en el extractor | Extractores | Opener solo HTTP(S) (SEC-04) | Mitigado |
| T10 | Information disclosure | Otra app del teléfono usa el proxy local | Proxy en Android | Ruta con secreto de 144 bits (SEC-05) | Mitigado (el puerto sigue siendo visible) |
| T11 | Information disclosure | El historial se respalda en la nube o se copia a otro dispositivo | Android | Sin backup (SEC-10) | Mitigado |
| T12 | Information disclosure | Otro usuario de la Mac lee el historial | Escritorio | 0700/0600 (SEC-12) | Mitigado |
| T13 | Information disclosure | logcat expone qué se ve y el texto de los subtítulos | Android | Solo en debug, sin texto (SEC-11) | Mitigado en release; el build actual es debug |
| T14 | Information disclosure | `run-as` o un depurador leen los datos de la app | Android | Requiere build release (SEC-14) | **Abierto** |
| T15 | Information disclosure | El proveedor recibe cookies del navegador del usuario | AnimeFLV | Código eliminado (SEC-13) | Mitigado |
| T16 | Information disclosure | La página del proveedor recibe el Referer local o navega la pestaña principal | Web Player | sandbox, no-referrer, CSP (SEC-08) | Mitigado (falta validar en vivo) |
| T17 | DoS | Playlist o página infinita agota la memoria | Proxy y extractores | Límites de 8/64/16 MB (SEC-05, SEC-06) | Mitigado |
| T18 | DoS | Un proveedor lento bloquea la app | Extractores | Timeouts por petición y globales (5 s / 20 s), carril Python único con cancelación | Parcial (las llamadas en Python no se interrumpen) |
| T19 | EoP / SSRF | El playlist o una redirección apuntan al router, a `169.254.169.254` o a servicios locales | Proxy HLS | Bloqueo de hosts privados con ancla de confianza (SEC-05) | Mitigado (los nombres DNS que resuelven a IPs privadas no se comprueban) |
| T20 | EoP | ExoPlayer abre `content://` o `file://` de otra app | Android | `UrlPolicy` (SEC-09) | Mitigado |
| T21 | Tampering | Un paquete PyPI o Maven comprometido | Build | Versiones fijadas en Android, wrapper verificado | Parcial (SEC-16) |
| T22 | Tampering | El tarball de `install.sh` se modifica | Instalación | Solo HTTPS | Abierto (SEC-16) |
| T23 | Repudiation | — | — | No hay acciones entre usuarios; no aplica | N/A |

## 7. Escenarios de compromiso

1. **Proveedor comprometido** (por ejemplo, la API de Miruro o AniZone):
   - Antes: podía escribir archivos en la Mac vía opciones de mpv, leer archivos locales vía el proxy y sondear la LAN.
   - Ahora: puede servir video o subtítulos falsos y mostrar títulos engañosos, pero no salir de las validaciones. El impacto restante es contenido no deseado y la superficie de los decodificadores (FFmpeg/ExoPlayer), que se mantienen actualizados.
2. **Red Wi-Fi hostil:**
   - Antes: el escritorio aceptaba cualquier certificado en mpv.
   - Ahora: TLS verificado en todos los clientes. Lo que queda es SEC-17 (bajada de https a http en redirecciones de Python).
3. **App maliciosa en el mismo teléfono:**
   - Antes: podía consumir el proxy enumerando rutas.
   - Ahora: necesita el secreto. Sigue pudiendo ver que el puerto está abierto.
   - Con el build debug y acceso físico al teléfono desbloqueado, `run-as` expone los datos (SEC-14).
4. **Acceso físico a la Mac de otro usuario:** el historial ya no es legible para otros usuarios.
5. **Paquete comprometido en PyPI (yt-dlp):** se ejecutaría con los permisos del usuario. Mitigación parcial: versión fijada en Android. Pendiente: hashes (R-04).

## 8. Controles

**Preventivos (implementados):**
- validación de URLs con `extractors/safety.py` y `UrlPolicy.kt`;
- opener solo HTTP(S);
- límites de tamaño y timeouts;
- comillas y `--` en comandos;
- awk con ENVIRON;
- TLS verificado;
- sandbox del iframe;
- secreto en el proxy;
- permisos 0600/0700;
- sin backup;
- registros solo en debug;
- checksum de Gradle.

**De detección:**
- registro de URLs bloqueadas y de errores del proveedor (`_log`, con URLs redactadas por `_safe_url`);
- en el escritorio, aviso explícito al activar el modo debug ("debug mode exposes private stream URLs");
- pruebas de regresión de seguridad en `tests/test_security_hardening.py` (CI con `python3 -m unittest`).

No hay monitoreo remoto. No se agrega porque contradiría la recolección mínima de datos.

## 9. Riesgos residuales

| Riesgo | Por qué queda | Tratamiento |
|---|---|---|
| Reproducción release con R8 en los cuatro modos (SEC-14) | Un modo verificado en el teléfono; faltan los otros tres | Prueba manual pendiente |
| Pérdida de la llave release | Si se pierde, las próximas versiones exigen desinstalar (y exportar la biblioteca antes) | Respaldar `~/.android/animux-release.jks` y su entrada del llavero |
| Archivo de respaldo exportado | Queda donde el usuario lo guarde, sin cifrar | Aceptado: el usuario decide el destino; el contenido es solo su biblioteca |
| Descargas: verificación en el teléfono (SEC-25) | Modo avión y cancelación verificados; falta ver la pantalla de bloqueo | Prueba manual pendiente |
| Cambio de HTML en la portada de AnimeAV1/JKAnime (SEC-26) | El parser depende del diseño del sitio | Aceptado: la fila se oculta sin error hasta actualizar el parser |
| Dependencias de escritorio con avisos (SEC-15) | Python 3.13 y 3.12 ya actualizados; falta el yt-dlp de Homebrew y fijar versiones mínimas | R-02 |
| Integridad del instalador y de pip (SEC-16) | Requiere releases con checksums | R-03, R-04 |
| Nombres DNS que resuelven a IPs privadas (T19) | Comprobarlo exige resolver y fijar la IP (el TOCTOU no se elimina con urllib) | Aceptado: el valor es bajo y el ataque requiere un proveedor malicioso |
| Decodificadores de video y subtítulos | Superficie inherente a reproducir contenido no confiable | Mantener mpv, FFmpeg y Media3 actualizados |
| Bajada de https a http en redirecciones de Python (SEC-17) | Falta medir el impacto en los proveedores | R-06 |
| Web Player con sandbox no probado en vivo | Validación manual pendiente | R-07 |
