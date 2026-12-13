# Animux para Android: resultados de la Fase 0

Fecha: 2026-12-12. Dispositivo: Nothing Phone 3 (A024), Android 15 (API 35), arm64-v8a.
App de prueba: `com.animux.spike` (rama `feat/android-phase0`, carpeta `android/`).

## Veredicto

**Se puede seguir con la app completa (plan 3).** Los cuatro criterios del diseño se cumplen en el
teléfono. Además funciona el doblaje en español, que se agregó a pedido del autor.

## Criterios

1. **Los extractores en español resuelven un episodio: cumplido.**
   - `CHECK es-sub ok=true ms=4515–5309`: Frieren ep. 1 por JKAnime.
   - Doblaje: `CHECK es-dub ok=true ms=16640` por AnimeAV1 → mp4upload, con `yt-dlp` como
     librería (ver Cambios).
   - El MP4 se reproduce directo en ExoPlayer desde el minuto 5, sin pausas de carga.
2. **Miruro resuelve inglés sub y dub en Android: cumplido.**
   - Sub: `CHECK en-sub ok=true ms=2201–2603`, audio `ja`, subtítulos en inglés,
     `origin=https://ultracloud.cc`.
   - Dub: `CHECK en-dub ok=true ms=2149–2407`, audio `en`.
3. **ExoPlayer reproduce por el proxy local con subtítulos: cumplido.**
   - En la primera corrida, sin tocar el teléfono, pasó de `PLAYER state=READY` a 0 pausas de
     carga durante varios minutos, con el búfer ~5 min por delante (máximo configurado: 300 s).
   - Pista de audio elegida: `ja-jp`.
   - Subtítulos: los registros `CUES` muestran el texto, y la captura muestra líneas arriba y
     abajo ("It's dark and scary in here!" / "Seriously? We told her it was a trap.").
   - ANR: 0.
4. **AniZone en Android: cumplido sin trabajo extra.**
   - `CHECK anizone ok=true ms=1373–1711`, con una URL real (`https://seiryuu.vid-cdn.xyz/…`).
     Su ruta con `urllib` funcionó en el teléfono, así que no hizo falta `curl-cffi`, que no tiene
     paquete para Android.
   - Límite de la prueba: llamó a `AniZoneExtractor` directamente, no por el orquestador ni la
     fachada. El plan 3 debe probar esa ruta.

**Qué no cubrió la prueba:** la lista de episodios (`episodes()`) no se ejecutó en el teléfono.
El diseño la incluye en la Fase 0; queda para la primera prueba en dispositivo del plan 3.

## Hallazgos que cambian el plan 3

- **Los subtítulos de Miruro no son VTT.** Miruro marca como `format:"vtt"` (y con nombre `.jpeg`)
  archivos ASS de Crunchyroll, y sin `Referer`/`Origin` responde 403.
  - Solución actual: Python los descarga con esas cabeceras y detecta el formato real por el
    contenido (`mobile_api.subtitle`). ExoPlayer los muestra como `text/x-ssa`.
  - En la Mac no afecta: mpv detecta el formato por sí mismo.
- **Fallos silenciosos de subtítulos en ExoPlayer.** La pista aparece "seleccionada" aunque el
  archivo no cargue. Hay que leer subtítulos locales con `DefaultDataSource` y registrar
  `onLoadError`.
- **`yt-dlp` como librería.**
  - Desde esta fase está en `BaseAnimeExtractor._ytdlp_library_info` y se usa solo si no existe
    el programa.
  - Es lo que hace funcionar el doblaje en español en Android; queda cubierta esa parte de la
    "capa de transporte" del diseño.
  - Costo: el APK pasa de 34 a 47 MB.
- **La búsqueda de doblaje en español devuelve primero la temporada 2** (también en la Mac). La
  app completa debe mostrar las temporadas y no tomar el primer resultado a ciegas.
- **Errores 502 del CDN.** Hubo 502 ocasionales de los segmentos de Miruro; ExoPlayer los
  reintentó con una sola pausa breve. Se puede valorar que el proxy reintente más antes de
  devolver 502.
- **Las pausas de carga en corridas posteriores las causó el uso manual.** Al cambiar la pista de
  audio o retroceder 5 s, ExoPlayer vacía el búfer. Son pausas de milisegundos y no se deben a la
  red.

## Números

| Medida | Valor |
|---|---|
| Arranque de Python (`PY ready`), en frío / en caliente | 2195 ms / ~400 ms |
| es-sub / es-dub / en-sub / en-dub / anizone | ~5 s / ~17 s / ~2,4 s / ~2,2 s / ~1,5 s |
| Tamaño del APK (debug, solo arm64) | 33,8 MB sin `yt-dlp`, 47,2 MB con él |

## Versiones usadas

AGP 9.5.3, Gradle 9.6.0, Kotlin Compose plugin 2.5.0, Chaquopy 17.2.0 con Python 3.13,
Compose BOM 2026.12.00, activity-compose 1.13.0, Media3 1.11.1 y yt-dlp 2026.12.12.

- `compileSdk` es 37.1, porque lo exige el BOM de Compose; `targetSdk` es 35 y `minSdk` 26.
- Se instaló la plataforma `android-37.1` con el `sdkmanager` del SDK.

## Capturas

Capturas del teléfono en el directorio temporal de la sesión (no versionadas): video con
subtítulos en inglés, video de la apertura y doblaje en español reproduciéndose.

## v1 en el teléfono

Pasada de punta a punta con la app completa (`com.animux.app`, APK debug) en el mismo teléfono, con
las cinco pantallas, un episodio por modo y las listas de la biblioteca. Los episodios probados
fueron "Sousou no Frieren" ep 5 en cada modo.

### Tiempos

| Medida | Valor |
|---|---|
| Arranque en frío hasta la primera pantalla (`am start -W`, TotalTime, 3 corridas) | 694 / 692 / 677 ms, mediana 692 ms |
| Búsqueda ("frieren" hasta ver resultados, sub en) | ~2 s, cota superior (medida con sondeos de `uiautomator`, que suman ~1 s) |

| Modo | Fuente | Resolver (línea `RESOLVE`) | Hasta reproducir (`READY`) | Pausas de carga en 60 s |
|---|---|---|---|---|
| sub es | jkanime (720p, subtítulos incrustados) | 4,2 s | 6,1 s | 0 |
| sub en | miruro (1080p, `text/x-ssa`) | ~2,3 s | 4,7 s | 0 |
| dub es | animeav1 (mp4 1080p) | 5,7 s | 9,2 s | 0 |
| dub en | miruro (1080p, audio `en`) | 2,1 s | 6,9 s | 0 |

- Cero ANR (`Input dispatching timed out`), pero el registro se limpió entre modos: el conteo
  cubre solo el último tramo (desde sub es), no toda la sesión.
- Hubo 502 sueltos del CDN de miruro en sub en; ExoPlayer los reintentó sin pausas visibles.
- En sub en, el resolver se midió entre `OPEN` y `PLAYER prepare` (no se registró `RESOLVE`).
- En dub en, la reproducción empezó desde el segundo 68 por el progreso guardado
  de la corrida de sub en: el progreso es por episodio y se comparte entre modos.

### Biblioteca

- `files/library.json` y `files/history.json` existen en los archivos de la app.
- Cada entrada de `library.json` tiene todas las claves de `new_entry` de `animux-library`
  (`id`, `title`, `status`, `language`, `mode`, `provider`, `watched_episodes`, `last_episode`,
  `total_episodes`, `favorite`, `added_at`, `updated_at`, `completed_at`) y solo agrega `resume` y
  `progress`.
- `history.json` es un JSON propio de la app (episodio, id, idioma, modo, título, fecha); el
  historial de la Mac (`ani-hsts`) es un TSV y no se comparte.
- Las cinco listas (viendo, ver después, completado, favoritos, abandonado) mostraron la fila
  correcta. Completado y abandonado se llenaron desde la interfaz; viendo se llenó al reproducir;
  las marcas de ver después y favoritos de la entrada de jkanime ya existían de pruebas anteriores.

### Observaciones

- El modo por defecto de Ajustes cambia al usar el botón de modo de Buscar. Al final quedó en
  `SUB_EN` (comprobado en `shared_prefs/animux.xml`), como al empezar.
- Residuos de la prueba en el teléfono: la entrada de animeav1 "Sousou No Frieren" quedó en
  abandonado, hay progreso del episodio 5 en tres entradas y el historial tiene esas
  reproducciones. Ver `files/library.json` y `files/history.json`.
- Después de esta pasada se desinstaló `com.animux.spike` (con permiso del usuario).
- La búsqueda en sub en incluye títulos sin episodios publicados (por ejemplo la 3.ª temporada,
  "? eps"); al abrirla, Episodios muestra el error con el botón "reintentar".
