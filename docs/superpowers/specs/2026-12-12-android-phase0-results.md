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
