# Plan de remediación — animux

**Fecha:** 2026-12-13 · Hallazgos en `SECURITY_AUDIT.md` · Amenazas en `THREAT_MODEL.md`

## Ya corregido en esta auditoría

| Commit | Hallazgos | Pruebas |
|---|---|---|
| `ba3395a` | SEC-01, 02, 03, 04, 05, 06, 07, 08, 13 | `tests/test_security_hardening.py`; suites de proxy, mobile_api, anidb y shell actualizadas |
| `8e54679` | SEC-09, 10, 11; checksum de Gradle (SEC-16 parcial) | `UrlPolicyTest`, `PlayerViewModelTest.localSchemeStreamsAreRefused`, `JsonTest.nonHttpsCoversAreDropped` |
| `70a1971` | SEC-12 | `HistoryFileTests` |
| (este commit) | Documentación; SHA-1 marcado como no criptográfico (Bandit B324) | — |

## Pendiente, por prioridad

### P1 — Antes de considerar una versión "de producción"

#### R-01 · Build Release firmado (SEC-14, High)
- **Estado (2026-12-13):** hecho (commit `ff9b5bc`). Falta solo la prueba de los cuatro modos en release.
- **Qué:**
  - `buildTypes.release` con `isMinifyEnabled = true`, `isShrinkResources = true` y reglas de R8 para Chaquopy (`com.chaquo.python.**`) y Media3;
  - `signingConfig` que lea la llave de fuera del repositorio: `~/.gradle/gradle.properties` con la ruta del keystore y las contraseñas en el llavero de macOS, nunca en el repo.
- **Depende de:** que el usuario decida dónde vive la llave y la genere (`keytool`). **Requiere aprobación:** cambia la firma, así que el APK release no se instala encima del debug. Hay que desinstalar primero, lo que **borra la biblioteca del teléfono**, salvo que antes se exporte.
- **Impacto técnico:** el build tarda más (R8) y hay riesgo de clases eliminadas por error. Se mitiga con las reglas de R8 y una prueba en el dispositivo.
- **Pruebas:** `aapt dump badging` no muestra `debuggable`; `run-as com.animux.app` falla; se reproduce un episodio en cada modo; `apksigner verify --print-certs` muestra la llave propia.
- **Aceptación:** APK release instalado, no depurable, firmado con la llave del usuario, sin secretos en el repositorio y con los cuatro modos reproduciéndose.

#### R-02 · Actualizar dependencias de escritorio (SEC-15, Medium)
- **Qué:** `python3 -m pip install --upgrade "yt-dlp>=2026.7.4" "urllib3>=2.8.0"` en el entorno del usuario; documentar versiones mínimas en el README y en `animux --doctor`.
- **Depende de:** aprobación del usuario (cambia paquetes globales fuera del repositorio).
- **Pruebas:** `pip list` muestra las versiones nuevas; una nueva consulta a OSV no devuelve avisos; la suite de Python sigue verde; se reproduce un episodio con mpv.
- **Aceptación:** sin avisos conocidos para las versiones instaladas.
- **Estado (2026-12-13):** hecho en Python 3.13 y 3.12 (`yt-dlp 2026.12.12` y `urllib3 2.8.0`; OSV sin avisos; `pip check` sin conflictos; suite de Python igual que antes: 257 pruebas y solo la falla preexistente de AniDB). Falta:
  - `brew upgrade yt-dlp` (su copia de urllib3 es la 2.7.0);
  - las versiones mínimas en el README.

  Reproducción verificada después de la actualización: mpv con `--tls-verify=yes` reprodujo sub en (Miruro), sub es (JKAnime) y dub es (AnimeAV1/mp4upload). Un primer intento de dub es falló porque mp4upload devolvía `504 Gateway Timeout` incluso con `curl`; era una falla del proveedor, no de la actualización.

### P2 — Cadena de suministro

#### R-03 · Instalador con integridad (SEC-16)
- **Qué:** publicar releases etiquetadas con `SHA256SUMS`. `install.sh` descarga una etiqueta (no `main`) y verifica el checksum antes de extraer.
- **Pruebas:** un tarball alterado hace fallar la instalación; con el correcto, instala.
- **Aceptación:** `install.sh` no instala nada cuyo SHA-256 no coincida.

#### R-04 · pip con hashes en Chaquopy (SEC-16)
- **Qué:** `requirements-android.txt` con `yt-dlp==2026.12.12 --hash=sha256:…`, instalado con `pip { install("-r", "requirements-android.txt") }` y `--require-hashes`.
- **Riesgo:** confirmar que Chaquopy 17.2 pasa las opciones de pip. Si no, documentar el bloqueo.
- **Aceptación:** el build falla si el wheel de yt-dlp cambia.

#### R-05 · Verificación de dependencias de Gradle, SBOM y CI (SEC-16)
- **Qué:**
  - `./gradlew --write-verification-metadata sha256 help` para generar `gradle/verification-metadata.xml`;
  - SBOM CycloneDX del APK;
  - en la CI: fijar acciones por SHA, agregar `gitleaks` (secretos), Bandit y la build y pruebas de Android.
- **Aceptación:** la CI falla ante un secreto, una dependencia alterada o una regresión de las pruebas de seguridad.

### P3 — Endurecimiento adicional

#### R-06 · Bloquear la bajada de https a http (SEC-17)
- **Qué:** `HttpOnlyRedirectHandler` rechaza un redirect de `https:` a `http:`.
- **Antes:** medir durante unos días qué proveedores lo hacen; registrar sin bloquear.
- **Aceptación:** prueba unitaria con un redirect https→http rechazado; los proveedores actuales siguen funcionando.

#### R-07 · Validar en vivo el Web Player con sandbox (SEC-08)
- **Qué:** abrir un episodio de Gogoanime que use megaplay (`ext: html`) y confirmar que reproduce. Si el reproductor necesita `allow-forms` o `allow-popups-to-escape-sandbox`, agregar **solo** ese permiso y justificarlo.
- **Aceptación:** reproduce, no abre popups y no navega la pestaña principal.

#### R-08 · `ep_no` fuera de `sed` (SEC-18)
- **Qué:** reemplazar `sed -n "/^${ep_no}$/…"` por `awk` con `ENVIRON`, igual que `update_history`.
- **Prueba:** un `ep_no` igual a `1/w /tmp/x` no crea el archivo y la navegación sigue funcionando.

#### R-09 · Registrar las fallas silenciosas (SEC-19)
- **Qué:** reemplazar los `except: pass` de las rutas de respaldo por `self._log(...)` con `_safe_url`.
- **Aceptación:** Bandit sin B110/B112 en `extractors/`.

#### R-10 · Verificación en el teléfono del APK auditado
- **Qué:** con el teléfono desbloqueado, reproducir sub es, sub en, dub es y dub en; revisar que logcat no muestre texto de subtítulos y que la biblioteca persista.
- **Motivo:** durante la auditoría el teléfono estaba bloqueado; la misma lógica de Python se validó en la Mac contra proveedores reales.
- **Aceptación:** los cuatro modos reproducen con el APK de `8e54679` o posterior.

#### R-11 · Allowlist de dominios por proveedor (opcional)
- **Qué:** cada extractor declara los dominios de origen de sus páginas; las URLs de stream siguen siendo libres porque los CDNs rotan.
- **Costo:** mantenimiento cada vez que un proveedor cambia de dominio. Evaluarlo solo si aparece un proveedor comprometido.

#### R-12 · Retención del historial (privacidad)
- **Qué:** opción para borrar el historial y la biblioteca desde Ajustes (Android) y con `animux --delete-history` (escritorio), además de un tope de entradas.
- **Aceptación:** el borrado elimina `history.json`, `library.json` y `ani-hsts` de forma atómica.

## Orden recomendado

1. R-10 (inmediato, sin cambios de código)
2. R-02
3. R-01
4. R-07
5. R-03, R-05, R-04
6. R-08, R-09, R-06
7. R-12, R-11
