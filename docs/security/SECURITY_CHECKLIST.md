# Matriz de controles de seguridad — animux

**Fecha:** 2026-12-13 · **Estados:** ✅ Cumple · 🟡 Cumple parcialmente · ❌ No cumple · ➖ No aplica · ❔ No verificado

Las referencias apuntan a los hallazgos de `SECURITY_AUDIT.md` (SEC-xx), a las tareas de `SECURITY_REMEDIATION_PLAN.md` (R-xx) y a pruebas concretas.

## 1. Comunicaciones

| Control | Estado | Evidencia |
|---|---|---|
| HTTPS obligatorio | 🟡 | Android: Kotlin solo permite https o el proxy `127.0.0.1` (`UrlPolicy`, `network_security_config.xml`); subtítulos solo https. Python sigue aceptando `http://` de proveedores (SEC-17) |
| Validación de certificados | ✅ | Python usa `ssl.create_default_context` (urllib); OkHttp/ExoPlayer con validación del sistema; mpv `--tls-verify=yes` (SEC-01, prueba con badssl) |
| Sin certificados inválidos ni autofirmados | ✅ | Se quitaron los `--tls-verify=no`; `test_no_launch_line_disables_tls_verification` |
| Bloqueo de HTTP inseguro | 🟡 | Android, red de Kotlin: solo cleartext hacia `127.0.0.1`. Python en Android no está cubierto por NSC y se valida en `safety.py` |
| Protección MITM | ✅ | TLS verificado en todos los clientes |
| Certificate pinning | ➖ | Sin servicios propios; los CDNs de terceros rotan certificados (ver auditoría §5) |
| Timeouts | ✅ | `request_timeout` de 5 s, global de 20 s, proxy de 30 s, AniList y subtítulos de 15 s, yt-dlp de 8 s |
| Reintentos con backoff | 🟡 | Proxy: 3 intentos con espera lineal (0,4 → 1,2 s). No es exponencial |
| Rate limiting y concurrencia | 🟡 | Proxy: 6 workers y 8 segmentos de adelanto; Android: un solo carril Python. Sin límite explícito por proveedor |
| Validación de redirecciones | ✅ | `HttpOnlyRedirectHandler`; el proxy bloquea redirecciones a hosts privados (prueba); ExoPlayer sin redirecciones entre protocolos |
| Sin fuga de credenciales en cabeceras | ✅ | No hay credenciales; Referer/Origin validados; Web Player con no-referrer |
| Aislamiento de sesiones entre proveedores | ✅ | `CookieJar` por instancia de extractor; no se usan cookies del navegador (SEC-13) |

## 2. Proveedores externos

| Control | Estado | Evidencia |
|---|---|---|
| Patrón Adapter por proveedor | ✅ | `extractors/<proveedor>.py` sobre `BaseAnimeExtractor` |
| Registro central de proveedores | ✅ | `SUPPORTED_SOURCES` en `extractors/base.py` y orquestación en `extractors/__init__.py` |
| Validación de esquema, dominio y puerto | 🟡 | Esquema y host validados (`safety.py`). Sin allowlist de dominios por proveedor, porque los CDNs cambian a menudo (R-11) |
| Allowlist de CDNs | ❌ | No existe; se mitiga validando esquema y host privado (R-11) |
| Bloqueo de localhost, IPs privadas y metadatos | 🟡 | Proxy HLS con ancla de confianza (prueba con 127.0.0.1, 169.254.169.254, 10/8, 192.168/16, ::1). Los extractores no bloquean hosts privados en peticiones directas |
| SSRF | ✅ | Proxy (SEC-05). No hay backend |
| Validación de esquemas de datos | 🟡 | JSON decodificado defensivamente (Kotlin `Json` con valores por defecto; Python con `isinstance`). Sin esquema formal |
| Sanitización de HTML y metadatos | ✅ | Sinopsis sin etiquetas y con 600 caracteres máximo; `sanitize_visible_text` en la terminal; Compose renderiza texto plano |
| Límite de tamaño de respuestas | ✅ | 16 MB por página, 8/64 MB en el proxy, 5 MB por subtítulo, 2 MB de AniList (`PageSizeLimitTests`) |
| Respuestas malformadas | ✅ | Errores como `ok:false` o líneas de error, con reintento y cambio de fuente (pruebas de Task 2 a 6 de v1) |
| Circuit breaker y aislamiento | 🟡 | Timeouts globales y cambio de fuente; sin breaker con estado persistente |
| Deshabilitar un proveedor comprometido | 🟡 | `--source` y ajustes de fuente; sin kill-switch remoto (no hay backend) |
| Sin ejecución de código del proveedor | ✅ | Sin `eval`/`exec` de datos; mkissa usa AES-GCM, no ejecución; yt-dlp con `--` |
| Contaminación de caché | ✅ | Caché de metadatos con `umask 077`; portadas hasheadas; subtítulos con nombre hasheado |
| Inyección de comandos, SQL o JS | ✅ | SEC-02, 03, 12; no hay SQL; sandbox y CSP en el Web Player |

## 3. WebViews y contenido web

| Control | Estado | Evidencia |
|---|---|---|
| WebViews en la app Android | ➖ | No hay WebView (`grep WebView` vacío) |
| Contenido web en el escritorio (Web Player) | 🟡 | Iframe con sandbox sin top-navigation ni popups, CSP, no-referrer, solo https (SEC-08). ❔ Sin validar en vivo (R-07) |
| JS bridges, acceso a archivos, esquemas peligrosos | ✅ | No hay bridges; la URL del iframe se limita a https; el servidor solo sirve la carpeta temporal |
| Safe Browsing | ➖ | Lo aporta el navegador del sistema |

## 4. Reproductor multimedia

| Control | Estado | Evidencia |
|---|---|---|
| Validar URL antes de reproducir | ✅ | `isPlayableUrl` (Kotlin), `require_stream_url` (Python), filtro `https?://` en el shell |
| Validar URLs secundarias (segmentos, claves, subtítulos) | ✅ | El proxy valida cada URI; subtítulos solo https (Android) |
| Restricción de protocolos | ✅ | `UrlPolicyTest` con 12 URLs hostiles |
| Límites de manifiestos, imágenes y subtítulos | ✅ | 8 MB / 5 MB; Coil con su caché por defecto (memoria limitada por el sistema) |
| Archivos malformados | 🟡 | Se delega en ExoPlayer y FFmpeg mantenidos (Media3 1.11.1, mpv 0.41) |
| Liberación de recursos | ✅ | `AnimuxPlayer.release`, parada del proxy por generación (Task 6 de v1) |
| Una sola instancia del player | ✅ | `release()` antes de `prepare` |
| Límites de buffer | ✅ | LoadControl de 50/300 s y 256 MB |
| Enlaces expirados | ✅ | Se vuelve a resolver con el origen de la precarga (Task 6 de v1) |
| Sin eludir DRM | ✅ | No hay código anti-DRM |

## 5. Almacenamiento

| Control | Estado | Evidencia |
|---|---|---|
| Secretos en Keystore | ➖ | La app no maneja secretos |
| Sin credenciales en texto plano | ✅ | No hay credenciales |
| Sandbox de la app | ✅ | `filesDir`, `cacheDir`, `noBackupFilesDir/downloads` (videos descargados); nada en almacenamiento externo (SEC-25) |
| Archivos temporales protegidos | ✅ | `mkstemp`, `mktemp` y `umask 077`; escrituras atómicas |
| Path traversal | ✅ | Nombres de subtítulos hasheados; las claves de biblioteca no se usan como rutas |
| Exclusión de respaldos | ✅ | `allowBackup=false` + `data_extraction_rules.xml` (SEC-10) |
| Retención de datos | 🟡 | El historial no se poda (minor diferido de v1) |
| Límites de caché | 🟡 | Caché de Coil y `cacheDir` gestionados por el sistema; subtítulos sin poda (SEC-22) |
| Límites de descargas | ✅ | 1 GB libre mínimo, 3 GB por episodio, 300 en cola, una a la vez (`DownloadRulesTest`, `DownloadWorkerTest`); "borrar todas las descargas" en Ajustes |
| Respaldo de biblioteca | ✅ | SAF sin permiso de almacenamiento; validación de tamaño, formato y tipos; escritura atómica (`BackupTests`, `SettingsViewModelTest`) |
| Historial protegido | ✅ | 0600/0700 en el escritorio (SEC-12); sandbox sin backup en Android |
| Sin criptografía propia | ✅ | AES-GCM de `cryptography`; SHA-1 solo para nombres de archivo (`usedforsecurity=False`) |

## 6. Autenticación y autorización

| Control | Estado | Evidencia |
|---|---|---|
| Todos los controles de la sección | ➖ | Sin cuentas, sesiones ni backend (auditoría §5) |

## 7. Secretos y configuración

| Control | Estado | Evidencia |
|---|---|---|
| Sin secretos en el código | ✅ | Escaneo del árbol con `git grep` de patrones: vacío |
| Sin secretos en el historial de git | ✅ | `git log -p -G`: vacío; sin `.env`, `.pem`, `.jks` ni keystores versionados |
| Depuración desactivada en producción | ❌ | Solo existe el build debug (SEC-14, R-01) |
| URLs internas sensibles | ✅ | Solo `127.0.0.1` para servicios locales efímeros |

## 8. Dependencias y cadena de suministro

| Control | Estado | Evidencia |
|---|---|---|
| CVE conocidos (Android) | ✅ | OSV.dev: sin avisos para Media3, Coil, OkHttp 4.12.1, Navigation, Activity, Coroutines y yt-dlp 2026.12.12 |
| CVE conocidos (entorno de escritorio) | 🟡 | Python 3.13 y 3.12 actualizados a yt-dlp 2026.12.12 y urllib3 2.8.0 (OSV sin avisos). Falta el urllib3 2.7.0 incluido en el yt-dlp de Homebrew (SEC-15, R-02) |
| Versiones fijadas | 🟡 | Android: todas fijas. Escritorio: sin `requirements.txt` |
| Integridad (lockfiles, hashes) | 🟡 | Checksum del wrapper y de la distribución de Gradle verificados; sin `verification-metadata.xml`; pip sin hashes (R-04, R-05) |
| SDK de publicidad o analítica | ✅ | Ninguno |
| Permisos de librerías | ✅ | El manifiesto fusionado solo pide INTERNET (más los de Media3, que no agregan permisos peligrosos) — ❔ revisar el manifiesto fusionado en el build release |
| SBOM | ❔ | No generado (R-05) |
| Licencias | ❔ | No revisadas en esta auditoría |

## 9. Android

| Control | Estado | Evidencia |
|---|---|---|
| Permisos mínimos | ✅ | `INTERNET`, `ACCESS_NETWORK_STATE`, `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_DATA_SYNC` y `POST_NOTIFICATIONS`, cada uno justificado en SEC-25; sin permisos de almacenamiento ni de ubicación |
| Network Security Config | ✅ | Cleartext solo hacia `127.0.0.1`; trust anchors del sistema por defecto |
| Componentes exportados | ✅ | `MainActivity` (LAUNCHER) y `androidx.profileinstaller.ProfileInstallReceiver`, protegido con `android.permission.DUMP` (solo sistema y `adb shell`). `DownloadsService` y `InitializationProvider` con `exported=false` (`aapt dump xmltree` del release 0.2.0) |
| Intents y deep links | ✅ | No hay deep links; no se leen extras del intent |
| Respaldos | ✅ | SEC-10 |
| Depuración | ✅ | Release 0.2.0 no depurable: `run-as` responde "package not debuggable" (SEC-14) |
| Firma | ✅ | Llave propia `CN=animux`, guardada fuera del repositorio con la contraseña en el llavero (SEC-14) |
| Release con R8 | 🟡 | R8 y shrink de recursos activos; el release reproduce en el teléfono. ❔ Faltan los cuatro modos |
| Servicio en primer plano | ✅ | `dataSync`, notificación privada en la pantalla de bloqueo, `onTimeout` de Android 15, `START_NOT_STICKY`. ❔ Pantalla de bloqueo sin verificar en el teléfono |
| Anti-tampering y root | ➖ | App personal por sideload; no se justifica por el modelo de amenazas |

## 10. Privacidad

| Control | Estado | Evidencia |
|---|---|---|
| Recolección mínima | ✅ | Sin cuentas ni telemetría; los datos se quedan en el dispositivo |
| Permisos justificados | ✅ | INTERNET para el streaming |
| Sin rastreadores | ✅ | Sin SDKs de terceros de analítica |
| Historial protegido | ✅ | SEC-10, SEC-12 |
| Datos a terceros | 🟡 | Las consultas de búsqueda van a los proveedores y a AniList (inherente). Ya no se envían cookies del navegador |
| Política de privacidad | ➖ | Uso personal; no se distribuye |

## 11. Logs

| Control | Estado | Evidencia |
|---|---|---|
| Sin tokens ni URLs firmadas en logs | 🟡 | `_safe_url` y el redactado del shell; Android: diagnósticos solo en debug. En debug sigue habiendo posiciones y episodios |
| Sin datos personales | 🟡 | Texto de subtítulos eliminado; actividad de visualización solo en debug |
| Niveles por ambiente | ✅ | `BuildConfig.DEBUG` |
| Mensajes seguros al usuario | ✅ | Errores breves en español; sin stack traces en la UI |
| Retención | ➖ | logcat lo gestiona el sistema |

## 12. Resiliencia

| Control | Estado | Evidencia |
|---|---|---|
| Sin conexión o red lenta | ✅ | Errores con reintento en cada pantalla (revisión final de v1, Review Focus) |
| URLs expiradas | ✅ | Re-resolución (Task 6 de v1) |
| Memoria | ✅ | Límites de SEC-05 y SEC-06, LoadControl |
| Ciclo de vida, rotación y recreación | ✅ | Singletons por proceso, prueba `RecreateKeepsServicesTest` (fix wave de v1) |
| Solicitudes duplicadas y race conditions | 🟡 | Generación por resolve; los minors diferidos de v1 documentan carreras menores |
| Proveedor que satura recursos | 🟡 | Límites y timeouts; las llamadas Python canceladas siguen corriendo hasta su timeout |

## 13. Compilación y distribución

| Control | Estado | Evidencia |
|---|---|---|
| Separación de ambientes | ✅ | Release `com.animux.app` y debug `com.animux.app.dev` ("animux dev"), instalables a la vez |
| Llaves de firma protegidas | ✅ | Keystore PKCS12 en `~/.android`, contraseña en el llavero de macOS, `*.jks` ignorado por git; el build release falla sin las variables |
| CI/CD segura | 🟡 | CI sin secretos; acciones fijadas por etiqueta y no por SHA; sin SAST ni escaneo de secretos (R-05) |
| Actualizaciones por canal autorizado | 🟡 | `install.sh` por HTTPS sin checksum (R-03) |
| Sin código remoto ejecutable | ✅ | No se descarga ni ejecuta código en runtime; yt-dlp va empaquetado en el APK |

## 14. Experiencia de usuario y calidad

| Control | Estado | Evidencia |
|---|---|---|
| Safe areas, notch y pantalla completa | 🟡 | Edge-to-edge e inmersivo; franja gris en horizontal (known issue de v1) |
| Estados de carga, vacío y error, y botones de reintento | ✅ | Cada pantalla de v1 (revisiones por tarea) |
| Listas virtualizadas | ✅ | `LazyColumn` y `LazyVerticalGrid` |
| Persistencia del progreso | ✅ | Cada 10 s y al 90 % |
| Accesibilidad | 🟡 | Objetivos táctiles de 48 dp y contraste revisados; faltan semánticas de pestañas (minor de v1) |

## 15. Pruebas de seguridad

| Caso pedido | Estado | Prueba |
|---|---|---|
| URLs maliciosas | ✅ | `UrlPolicyTest`, `EpisodeResultSanitizingTests`, `MobileFacadeEpisodeTests` |
| Dominios no autorizados o internos | ✅ | `test_public_streams_cannot_reach_internal_hosts` |
| Redirecciones inseguras | ✅ | `test_redirects_from_public_streams_to_internal_hosts_are_refused` |
| Certificados inválidos | ✅ | Manual: mpv contra `self-signed.badssl.com` (rechazado). ❔ Sin prueba automatizada (depende de la red) |
| JSON malformado | ✅ | Pruebas existentes de `Json` y `mobile_api` (`ok:false`) |
| Inyección HTML y JS | ✅ | `WebPlayerSandboxTests` (javascript: rechazado) |
| Manifiestos o archivos inválidos | 🟡 | Playlist enorme rechazado; sin fuzzing de segmentos |
| Acceso a archivos locales | ✅ | `LocalSchemeTests`, `test_playlist_entries_cannot_read_local_files`, `test_subtitle_refuses_local_and_non_https_urls` |
| Proveedor comprometido simulado | ✅ | Valores hostiles en `PlayerLaunchSecurityTests`, `HistoryFileTests` |
| Respuestas de tamaño excesivo | ✅ | `PageSizeLimitTests`, `test_oversized_upstream_responses_are_refused` |
| Tokens expirados | ➖ | Sin tokens propios; las URLs firmadas expiradas se cubren con re-resolución |
| Permisos denegados | ➖ | Solo INTERNET (sin permisos en runtime) |
| Deep links | ➖ | No hay deep links |
| Acceso no autorizado a recursos | ✅ | `test_proxy_paths_carry_an_unguessable_secret` |
| Agotamiento de recursos | ✅ | Límites de tamaño probados |
| Fuga de información | ✅ | `test_animeflv_never_reads_browser_cookies`, `test_history_file_is_private` |

## Resumen de cobertura

| Estado | Controles |
|---|---|
| ✅ Cumple | 77 |
| 🟡 Cumple parcialmente | 27 |
| ❌ No cumple | 2 |
| ➖ No aplica | 11 |
| ❔ No verificado | 2 (más 5 filas ✅/🟡 con una parte sin verificar, marcada con ❔ en su evidencia) |
