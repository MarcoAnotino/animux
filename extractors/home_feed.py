"""Home screen lists: latest episodes from the Spanish sources' front pages and the
airing / trending / upcoming sections from AniList.

Pure parsing only (no network): every field comes from a third party, so each one is
validated here and anything malformed is dropped instead of raising.
"""
import html
import re
import time
import urllib.parse

from .safety import is_safe_http_url

# Covers load straight into the app (Coil): only the hosts these lists really use, so a hostile
# page cannot make the phone fetch a tracker or an address on the user's network.
COVER_HOSTS = frozenset({"s4.anilist.co", "cdn.animeav1.com", "cdn.jkdesa.com"})

MAX_ITEMS = 12
MAX_TITLE = 120

_WEEKDAYS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")
_MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")

_MEDIA_FIELDS = "title { romaji english } coverImage { large }"
ANILIST_HOME_QUERY = (
    "query ($today: FuzzyDateInt) { "
    "airing: Page(perPage: 12) { media(type: ANIME, status: RELEASING, sort: POPULARITY_DESC, "
    f"isAdult: false) {{ {_MEDIA_FIELDS} nextAiringEpisode {{ episode airingAt }} }} }} "
    "trending: Page(perPage: 5) { media(type: ANIME, sort: TRENDING_DESC, isAdult: false) "
    f"{{ {_MEDIA_FIELDS} status }} }} "
    "upcoming: Page(perPage: 5) { media(type: ANIME, status: NOT_YET_RELEASED, sort: START_DATE, "
    "startDate_greater: $today, popularity_greater: 1000, isAdult: false) "
    f"{{ {_MEDIA_FIELDS} startDate {{ year month day }} }} }} "
    "}"
)

_AV1_HREF = re.compile(r'href="/media/(?P<slug>[a-z0-9-]{1,120})/(?P<ep>\d{1,5})"')
_JK_HREF = re.compile(r'href="https://jkanime\.net/(?P<slug>[a-z0-9-]{1,120})/(?P<ep>\d{1,5})/"')
_IMG = re.compile(r'<img\b[^>]*?\bsrc="([^"]+)"', re.IGNORECASE)
_AV1_TITLE = re.compile(r"<header\b[^>]*>(.*?)</header>", re.IGNORECASE | re.DOTALL)
_JK_TITLE = re.compile(r'card-title"[^>]*>(.*?)</h5>', re.IGNORECASE | re.DOTALL)
_AV1_FRESH = re.compile(r"hace\s+\d+\s+(?:minutos?|horas?)\b", re.IGNORECASE)
_JK_FRESH = re.compile(r">\s*(?:<i[^>]*></i>\s*)?Hoy\s*<", re.IGNORECASE)


def clean_title(value) -> str:
    """Plain text from a third-party title: no markup, entities decoded, single spaces, ≤120 chars."""
    if not isinstance(value, str):
        return ""
    text = html.unescape(re.sub(r"<[^>]*>", " ", value))
    text = re.sub(r"[\x00-\x1f\x7f]", " ", text)
    return re.sub(r"\s+", " ", text).strip()[:MAX_TITLE]


def _image(value) -> str:
    if not isinstance(value, str) or not is_safe_http_url(value, https_only=True):
        return ""
    return value if (urllib.parse.urlsplit(value).hostname or "") in COVER_HOSTS else ""


def _latest(page, separator, href, title_re, fresh_re, make_id):
    if not isinstance(page, str):
        return []
    items, seen = [], set()
    for chunk in page.split(separator)[1:]:
        link = href.search(chunk)
        title_match = title_re.search(chunk)
        if not link or not title_match:
            continue
        title = clean_title(title_match.group(1))
        key = (link.group("slug"), link.group("ep"))
        if not title or key in seen:
            continue
        seen.add(key)
        image = _IMG.search(chunk)
        items.append({
            "id": make_id(link.group("slug")),
            "title": title,
            "episode": link.group("ep"),
            "image": _image(html.unescape(image.group(1))) if image else "",
            "fresh": bool(fresh_re.search(chunk)),
        })
        if len(items) == MAX_ITEMS:
            break
    return items


def parse_animeav1_latest(page) -> list:
    return _latest(page, "<article", _AV1_HREF, _AV1_TITLE, _AV1_FRESH,
                   lambda slug: f"animeav1:https://animeav1.com/media/{slug}")


def parse_jkanime_latest(page) -> list:
    return _latest(page, 'class="card ', _JK_HREF, _JK_TITLE, _JK_FRESH,
                   lambda slug: f"jkanime:https://jkanime.net/{slug}/")


def anilist_variables(today) -> dict:
    return {"today": today.year * 10000 + today.month * 100 + today.day}


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _media(payload, section) -> list:
    data = _dict(_dict(payload).get("data"))
    media = _dict(data.get(section)).get("media")
    return [m for m in media if isinstance(m, dict)][:MAX_ITEMS] if isinstance(media, list) else []


def _base(media):
    title = _dict(media.get("title"))
    name = clean_title(title.get("romaji")) or clean_title(title.get("english"))
    if not name:
        return None
    return {"title": name, "image": _image(_dict(media.get("coverImage")).get("large"))}


def _int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def parse_anilist_home(payload, now) -> dict:
    airing, trending, upcoming = [], [], []
    for media in _media(payload, "airing"):
        item = _base(media)
        if not item:
            continue
        nxt = _dict(media.get("nextAiringEpisode"))
        episode, at = _int(nxt.get("episode")), _int(nxt.get("airingAt"))
        if episode is not None and at is not None and 0 < episode < 100000 and at > 0:
            item.update(next_episode=str(episode), next_weekday=_WEEKDAYS[time.localtime(at).tm_wday])
        else:
            item.update(next_episode="", next_weekday="")
        airing.append(item)
    for media in _media(payload, "trending")[:5]:
        item = _base(media)
        if item:
            item["status"] = "en emisión" if media.get("status") == "RELEASING" else "terminado"
            trending.append(item)
    for media in _media(payload, "upcoming")[:5]:
        item = _base(media)
        start = _dict(media.get("startDate"))
        year, month, day = _int(start.get("year")), _int(start.get("month")), _int(start.get("day"))
        if item and year and month and day and 1 <= month <= 12 and 1 <= day <= 31:
            item.update(day=f"{day:02d}", month=_MONTHS[month - 1])
            upcoming.append(item)
    return {"airing": airing, "trending": trending, "upcoming": upcoming}
