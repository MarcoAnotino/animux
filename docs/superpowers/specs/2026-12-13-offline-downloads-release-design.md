# Descargas sin conexión, exportar biblioteca y build release — diseño

Fecha: 2026-12-13 · Estado: decisiones del autor (el usuario pidió "con lo que recomiendas")

## Intención

Poder ver anime **sin conexión**, por ejemplo de viaje: descargar un episodio o
una serie completa en el teléfono y reproducirlos sin red, con el progreso
guardado igual que siempre. Además, cerrar el hallazgo SEC-14 con un **build
release firmado**. Como cambiar la firma obliga a reinstalar la app, antes hace
falta poder **exportar e importar la biblioteca**.

## Metas

1. **Exportar e importar la biblioteca** (`library.json` + `history.json`) desde
   Ajustes, a un archivo que elige el usuario.
2. **Build release:** firmado con una llave propia guardada fuera del
   repositorio, no depurable, con R8.
3. **Descargas:**
   - descargar un episodio, todos los de una serie o solo los que faltan por ver, en el modo actual;
   - ver el avance, cancelar y borrar (un episodio, una serie o todo);
   - reproducir lo descargado sin red, con subtítulos y progreso, y pasar al siguiente episodio descargado.

## No-metas

- Guardar los videos fuera de la app (Películas, tarjeta SD) o compartirlos con otras apps.
- Descargas en el escritorio: ya existen (`animux -d`); allí solo se corrigió SEC-24.
- Descargas programadas, o que sigan después de que el sistema mate la app (no hay scheduler).
- Elegir servidor o fuente para la descarga: se usa la misma resolución automática que al reproducir.

## Anti-metas (fracaso aunque "funcione")

- Pedir permiso de almacenamiento, o dejar los videos legibles por otras apps.
- Llenar el teléfono: una descarga no puede dejarlo sin espacio.
- Desactivar TLS, o descargar por http, o desde hosts privados.
- Perder la biblioteca al pasar al build release.
- Que el título del episodio aparezca en la pantalla de bloqueo.

## Decisiones

### Exportar e importar
- **Selector de archivos del sistema** (Storage Access Framework: `CreateDocument` y `OpenDocument`), sin permisos.
- **Formato:** `{"format":"animux-backup","version":1,"library":{…},"history":{…}}`, con el contenido actual de los dos archivos.
- **Importar reemplaza** la biblioteca y el historial, tras una confirmación.
- **Validación en Python:** se valida antes de escribir; si algo falla, no se toca nada.
  - tamaño máximo de 5 MB;
  - JSON válido;
  - `format` y `version` correctos;
  - `library` e `history` deben ser objetos con la forma que usa `animux_library` (id → entrada);
  - la escritura es atómica y con permisos 0600.

### Build release
- **Llave de firma:**
  - keystore en `~/.android/animux-release.jks` (fuera del repo), alias `animux`;
  - contraseña aleatoria guardada en el Llavero de macOS (`security add-generic-password -s animux-release-keystore`);
  - Gradle lee la ruta y la contraseña de variables de entorno (`ANIMUX_KEYSTORE`, `ANIMUX_KEYSTORE_PASSWORD`) que llena `android/scripts/build-release.sh` desde el Llavero;
  - sin esas variables el build release **falla**, nunca firma con la llave de depuración.
- **Compilación:** `isMinifyEnabled = true`, `isShrinkResources = true`, reglas de R8 en `proguard-rules.pro` y `versionCode 2` / `versionName 0.2.0`.
- **Migración en el teléfono:**
  1. respaldar los datos con `adb exec-out run-as … cat` mientras el APK sigue siendo debug;
  2. desinstalar, **con confirmación del usuario**;
  3. instalar el release;
  4. importar el respaldo con la función nueva.

### Descargas
- **Motor:** `DownloadManager` de Media3 (`media3-exoplayer` y `media3-exoplayer-hls`, que ya están), sin dependencias nuevas. Descarga **directo del CDN** con el Referer y el Origin del proveedor; el proxy HLS no transforma bytes, así que no hace falta.
- **Almacenamiento:**
  - `SimpleCache` en `noBackupFilesDir/downloads/media`, privado y fuera de los respaldos;
  - subtítulos copiados a `noBackupFilesDir/downloads/subs/<hash>.<ext>`;
  - metadatos de cada descarga en `DownloadRequest.data` (JSON):
    - serie (id y título), modo y número;
    - ruta, MIME e idioma de los subtítulos;
    - idioma de audio, Referer, Origin y si los subtítulos se activan por defecto.
- **Cola propia:**
  - Las URLs firmadas caducan, así que cada episodio se resuelve con `episode()` **justo antes** de descargarlo. A Media3 se le pasa un episodio a la vez.
  - La cola guarda episodios pendientes (clave `id|MODO|número`) en `filesDir/downloads/queue.json`, con escritura atómica y un máximo de 300 entradas.
- **Servicio en primer plano propio:**
  - `DownloadsService`, de tipo `dataSync` y no exportado;
  - corre mientras la cola tenga trabajo y muestra una notificación con el avance, con `VISIBILITY_PRIVATE` para que el título no salga en la pantalla de bloqueo;
  - si la app se cierra a la fuerza, la cola sigue en disco y se reanuda al abrirla.
- **Permisos nuevos:**
  - `FOREGROUND_SERVICE` y `FOREGROUND_SERVICE_DATA_SYNC`: sin ellos Android no deja descargar con la pantalla apagada;
  - `POST_NOTIFICATIONS` (Android 13+): se pide al tocar la primera descarga, y si se niega la descarga sigue igual, sin notificación visible.
- **Red:** por defecto **solo con Wi-Fi** (ajuste "descargar con datos móviles", apagado), con `Requirements.NETWORK_UNMETERED`. Sin Wi-Fi, la cola espera y el servicio se detiene.
- **Calidad:**
  - por defecto, la mejor variante de video de **720p o menos**; el ajuste "descargas en 1080p" sube el tope;
  - todas las pistas de audio y de texto del HLS;
  - los MP4 se descargan tal cual.
- **Límites:**
  - no se empieza un episodio si quedan menos de 1 GB libres;
  - se cancela uno que pase de 3 GB;
  - un episodio que falla se reintenta una vez, con resolución nueva, y si vuelve a fallar se marca como error, que se puede reintentar a mano;
  - solo se aceptan URLs https (`isHttpsUrl`).
- **Reproducción sin red:**
  - si existe una descarga completa para `id|modo|número`, `PlayerViewModel` no llama a `episode()` ni al proxy;
  - el motor lee el `MediaItem` de la descarga con `CacheDataSource` de solo lectura sobre el caché de descargas, y el subtítulo local;
  - el progreso se guarda con `progress()`, que es local;
  - el siguiente episodio automático, si está descargado, también se reproduce sin red.
- **Interfaz:**
  - **Episodios:**
    - una mantención larga en un episodio abre "descargar" o "borrar descarga";
    - el encabezado tiene la acción "↓ descargar" con dos opciones: "todos" y "sin ver";
    - cada celda muestra su estado: en cola `↓`, el porcentaje `37%`, descargado `⤓` en verde o error `!`.
  - **Biblioteca:** una pestaña nueva, "descargas", que funciona sin red.
    - Cada serie aparece con sus episodios descargados y el espacio que usa.
    - La cola muestra el avance, con opciones para cancelar y borrar.
    - Tocar un episodio lo reproduce.
  - **Ajustes:**
    - "exportar biblioteca" e "importar biblioteca";
    - "descargar con datos móviles";
    - "descargas en 1080p";
    - "espacio usado: X GB" y "borrar todas las descargas", con confirmación.

## Seguridad

- **Datos no confiables:**
  - las URLs resueltas pasan por `episode()`, que ya valida esquema y una sola línea;
  - además, Kotlin exige https;
  - el Referer y el Origin ya llegan validados.
- **Los archivos descargados** los procesan ExoPlayer y sus parsers, igual que en streaming.
- **Rutas:** solo se generan con hashes, nunca con títulos.
- **Respaldo importado:** es entrada no confiable; se valida en Python antes de escribir.
- **Registros:** solo en debug, sin URLs ni títulos.
- **Recursos:**
  - límites de espacio y de tamaño;
  - un solo episodio a la vez;
  - el servicio se detiene sin trabajo;
  - borrar libera los bytes del caché.

## Lo que queda a criterio de quien implementa

Los nombres internos, el diseño exacto de las celdas y de la notificación, y
cómo se elige la pista con `DownloadHelper`, siempre dentro de estas reglas.
