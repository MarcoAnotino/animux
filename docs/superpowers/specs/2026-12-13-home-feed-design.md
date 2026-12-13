# Home feed: últimos episodios, en emisión, tendencias, próximos estrenos

Mockup (approved 2026-12-13): https://claude.ai/artifact/NtNQWMknv9A17oE4rrA6cV

## Why

The home screen today shows only "continuar" and the history. The user saw
AnimeUwU's home (latest episodes, airing now, most viewed, upcoming) and wants
animux to show what is new without searching first.

## Goals

- Home, top to bottom: search, mode chips, `$ continuar` (with cover),
  `$ últimos episodios`, `$ en emisión`, `$ tendencias`, `$ próximos estrenos`,
  `$ historial` (3 rows + "biblioteca ›").
- "continuar" stays first: it is what the user opens the app for most.
- Tapping a latest episode plays it directly (player route, source/server auto).
- Tapping an airing / trending / upcoming title opens Buscar with that title
  already searched in the current mode.

## Non-goals

- "Más vistos" and "Los usuarios recomiendan": they need a server counting
  what everyone watches. animux has no server and does not track the user.
- Banner, Shorts, Aura, chat, accounts.
- Notifications when an episode comes out.

## Anti-goals (a failure even if it works)

- The home screen gets slower to show "continuar": the local sections
  (continuar, historial) must appear first, the online ones fill in afterwards.
- A provider or AniList failure breaks the home screen: each online section
  fails alone and simply hides.
- Any new tracking, account or personal data sent out.

## Approaches

1. **Python backend builds the feed (chosen).** New `home_feed(lang, dub)` in
   `mobile_api.py`: AniList for airing / trending / upcoming (one GraphQL
   request), the source front page for latest episodes; cached on disk.
   Kotlin only shows it. Same path as `details()` today: the network rules,
   size limits and `safe_urlopen` already live there.
2. Kotlin calls AniList directly with OkHttp. Rejected: a second network path
   with its own validation, and the front-page scraping would still need Python.
3. Hard-coded lists. Rejected: stale within a week.

## Design

- **Últimos episodios:** sub es only, from JKAnime's front page, AnimeAV1's as
  fallback (changed 2026-12-13 after the phone test: AnimeAV1's episodes played
  from mp4upload at ~2 Mbps and stuttered; JKAnime's HLS measured 8.9 Mbps). Up to 12 items. Other modes hide the section: the English
  sources have no front-page list we use, and dub es lists are mixed. Item id
  `animeav1:https://animeav1.com/media/<slug>` so the player resolves it as a
  normal search result would. "nuevo" mark: the page says it came out
  within the day ("hace N minutos/horas" on AnimeAV1, "Hoy" on JKAnime).
- **En emisión:** AniList `Page(media: status RELEASING, sort POPULARITY_DESC,
  season current)`, 12 items, with `nextAiringEpisode` → "ep N · <weekday>".
- **Tendencias:** AniList `sort TRENDING_DESC`, 5 items, tag "en emisión" /
  "terminado" from `status`.
- **Próximos estrenos:** AniList `status NOT_YET_RELEASED, sort START_DATE`
  with a known start date ≥ today, 5 items, day + month. The mockup's
  "+ ver después" button is **dropped**: the library needs a source id and
  unreleased anime are not on any source yet. Tapping the row searches it.
- **Titles:** AniList `title.romaji` (what the Spanish sources use for
  search), English as fallback.
- **Cache:** one JSON file per (lang, dub) in the app cache, 30 min fresh.
  Offline or on error: the last cached feed if under 24 h, else sections hidden.
  Pull-to-refresh not added (refresh happens on each home open after 30 min).
- **Continuar cover:** from the existing `details(title)` call.

## Security

- No new domains for data: graphql.anilist.co, animeav1.com and jkanime.net
  are already used. New image host for covers: `s4.anilist.co` (already used
  by Buscar), `cdn.animeav1.com` and `cdn.jkdesa.com` (JKAnime's covers).
- Every field validated in Python and again in Kotlin: titles stripped of
  markup and cut to 120 chars, episode numbers digits only, slugs
  `[a-z0-9-]{1,120}`, images https only (`isHttpsUrl`), at most 12 items per
  section, responses read with `read_limited`.
- Nothing about the user is sent: the AniList query has no user data.
- Each section's failure is isolated; errors are not logged with URLs or titles.

## Left to the builder

Exact Compose components and spacing (follow the mockup and the current
HomeScreen style), JSON field names, and how the cache file is named.
