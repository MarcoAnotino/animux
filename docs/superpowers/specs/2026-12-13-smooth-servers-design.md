# Elegir el servidor que no se traba — diseño

**Fecha:** 2026-12-13 · **Estado:** aprobado por el usuario ("si")

## Por qué
El usuario ve que los episodios tardan en empezar (~15 s) y se traban. Medición real
(Tempal ep 12, sub es, 13-dic noche):

| Servidor | Velocidad | Necesita | Calidad |
|---|---|---|---|
| JKAnime tengu | 12 207 KB/s | 156 KB/s (78x) | 720p |
| JKAnime nika (2) | 104–147 KB/s | 225 KB/s (0.5–0.7x) | 1080p |
| AnimeAV1 mp4upload | 32 KB/s | ~167 KB/s (0.2x) | — |

Causas:
1. Cada fuente se queda con el servidor que **responde** primero, no con el que **descarga** más rápido.
2. La medición va fuente por fuente (9 s en JKAnime, luego AnimeAV1): ~15 s.
3. Si un servidor es tan lento que la prueba no recibe nada, se toma como "sin medir" y se acepta.
4. Los archivos directos (mp4upload) se aceptan sin medir.
5. Inicio: la portada de "continuar" (red) se pide antes que las listas (caché), así que estas esperan.

## Objetivos
- Medir todos los servidores de una fuente **a la vez**, con tope de tiempo (~7 s).
- Elegir la **mejor calidad que no se trabe** (velocidad ≥ 1.2x lo que pide el video). Si
  ninguna aguanta, pasar a la siguiente fuente como hoy; si ninguna aguanta en ninguna, la menos mala.
  La calidad se aproxima por los bytes por segundo que pide el video (más bitrate = más calidad).
- Una prueba HLS que llegó a la lista pero no bajó nada a tiempo cuenta como lenta (0x).
- Los archivos directos también se miden (una conexión, como el reproductor).
- Inicio: listas antes que la portada.
- Arreglo en la parte compartida: mejora la versión de Mac y la de Android.

## No objetivos
- Cambiar el botón "servidor" (sigue eligiendo a mano, sin medir).
- Bajar calidad dentro de un mismo servidor (no hay variantes en estas listas).
- Recordar el servidor más rápido entre sesiones.

## Enfoques considerados
1. **Carrera en paralelo por fuente (elegido):** se listan los servidores, cada uno se resuelve
   y se mide en su propio hilo, y se elige con la regla de arriba. Coste: el caso bueno pasa
   de ~3 s a ~5 s porque hay que esperar a medir el de mayor calidad.
2. Medir solo el primero y, si es lento, medir los demás: más rápido en el caso bueno, pero de día
   se quedaría con 720p (tengu responde primero) aunque 1080p vaya bien. Descartado.
3. Modo "stable" existente: secuencial y máximo 3 servidores. Descartado por lento.

## Seguridad
- Sin dependencias ni permisos nuevos. Las URLs siguen pasando por `safe_urlopen` y por la
  validación de `mobile_api.episode` (SEC-07).
- Los hilos de la carrera son daemon y cada petición tiene su propio tiempo límite: un
  servidor colgado no bloquea la app ni el cierre del programa.
- Más peticiones simultáneas a los mismos sitios (hasta 4 servidores): acotado.

## Añadido (pedido del usuario, mismo día)
"Utiliza la pantalla splash para cargar la vista del inicio": el logo del sistema se queda hasta
que Inicio tiene "continuar", "historial" y las listas, como mucho 4 s (`SplashGate`). Para que las
listas estén en ~2 s, Inicio pide primero las guardadas aunque pasen de 30 min (`home_feed(...,
allow_stale=True)`, hasta 24 h) y después, si eran viejas, las nuevas.

## Ajustes tras medir y tras la revisión (mismo día)
- Tiempos: 8 s para obtener los enlaces y 4,5 s para medir cada servidor (3 s daba falsos 0x).
  Cuando uno ya va claramente bien, los demás tienen 1,5 s más; la medición se corta en cuanto un
  servidor va a 1,5x o más (tras 0,75 s), así un 1080p fluido no pierde contra un 720p más rápido.
- Con una transmisión lenta ya encontrada no se buscan otras fuentes pasados 8 s (Re:Monster ep 1:
  la búsqueda extra costaba 14 s y acababa en el mismo servidor).
- Si ningún servidor da su enlace a tiempo, la fuente se intenta a la manera anterior.
- Peor caso por fuente: ~12,5 s.
