"""Автономно эволюционирующий модуль поиска шоу и новостей (без расхода квоты YouTube API).
Управляется и переписывается агентом evolve.py после проверки в песочнице.
"""

from datetime import datetime, timedelta, timezone
import html
import json
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET

import requests

ATOM_NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}
YOUTUBE_URL_RE = re.compile(
    r"https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch\?[^\s\"'<>]*v=|live/|shorts/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)
AGE_RE = re.compile(
    r"(\d+)\s*(mo|months?|weeks?|years?|days?|hours?|minutes?|seconds?|мес|нед|год|лет|дн(?:я|ей)?|день|час(?:а|ов)?|минут[уы]?|секунд[уы]?|[smhdwy]|ч|м|д|с)(?=\b|\s|\.|,|$)",
    re.IGNORECASE,
)
SOCIAL_NEWS_KW_RE = re.compile(
    r"\b(object\s*show|bfdi|tpot|bfdia|inanimate\s*insanity|animatic\s*battle|episode|pilot|trailer|teaser|premiere|release|out\s+now|обжект\s*шоу|обджект\s*шоу|руош|инмт|кфмот|серия|эпизод|трейлер|тизер|анонс|премьера|вышла|вышел)\b",
    re.IGNORECASE,
)
HTML_TAG_RE = re.compile(r"<[^>]+>")
MAX_AGE_HOURS = 48
REQUEST_TIMEOUT = 8
TOTAL_BUDGET_SEC = 22.0

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}
YT_COOKIES = {"CONSENT": "YES+cb", "PREF": "hl=en&gl=US"}


def _extract_yt_initial_data(html_text: str) -> dict | None:
    m = re.search(r"(?:var\s+|window\[[\"']?)?ytInitialData(?:[\"']\])?\s*=\s*", html_text)
    if not m:
        return None
    idx = m.end()
    while idx < len(html_text) and html_text[idx] != "{":
        idx += 1
    if idx >= len(html_text):
        return None
    try:
        data, _ = json.JSONDecoder().raw_decode(html_text, idx)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _iter_video_renderers(obj):
    if isinstance(obj, dict):
        for key in ("videoRenderer", "gridVideoRenderer"):
            vr = obj.get(key)
            if isinstance(vr, dict):
                yield vr
        for v in obj.values():
            if isinstance(v, (dict, list)):
                yield from _iter_video_renderers(v)
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (dict, list)):
                yield from _iter_video_renderers(item)


def _parse_relative_published(pub_text: str, now_utc: datetime) -> str | None:
    low = (pub_text or "").strip().lower()
    if not low:
        return None
    if "just now" in low or "только что" in low or "moments ago" in low:
        return now_utc.isoformat()
    m = AGE_RE.search(low)
    if not m:
        return None
    val = int(m.group(1))
    unit = m.group(2).lower()
    if unit in ("w", "mo", "y") or unit.startswith(("week", "month", "year", "нед", "мес", "год", "лет")):
        return None
    if unit in ("d", "д") or unit.startswith(("day", "дн", "ден")):
        if val > 2:
            return None
        delta = timedelta(days=val)
    elif unit in ("h", "ч") or unit.startswith(("hour", "час")):
        if val > MAX_AGE_HOURS:
            return None
        delta = timedelta(hours=val)
    elif unit in ("m", "м") or unit.startswith(("minute", "минут")):
        delta = timedelta(minutes=val)
    elif unit in ("s", "с") or unit.startswith(("second", "секунд")):
        delta = timedelta(seconds=val)
    else:
        return None
    return (now_utc - delta).isoformat()


def _runs_text(node: dict | None) -> str:
    if not isinstance(node, dict):
        return ""
    if "simpleText" in node:
        return str(node.get("simpleText") or "")
    runs = node.get("runs") or []
    return "".join(str(r.get("text") or "") for r in runs if isinstance(r, dict))


def _collect_videos_from_yt_data(
    data: dict,
    region: str,
    source_tag: str,
    now_utc: datetime,
    seen_videos: set[str],
    found: dict[str, dict],
    counters: dict,
) -> None:
    for vr in _iter_video_renderers(data):
        counters["vrs"] += 1
        vid = (vr.get("videoId") or "").strip()
        if len(vid) != 11 or vid in seen_videos or vid in found:
            counters["seen"] += 1
            continue

        web_meta = ((vr.get("navigationEndpoint") or {}).get("commandMetadata") or {}).get("webCommandMetadata") or {}
        web_type = web_meta.get("webPageType", "")
        web_url = str(web_meta.get("url", ""))
        if web_type == "WEB_PAGE_TYPE_SHORTS" or "/shorts/" in web_url:
            counters["sh"] += 1
            continue

        title = _runs_text(vr.get("title")).strip()
        if not title:
            continue
        if "#shorts" in title.lower():
            counters["sh"] += 1
            continue

        pub_raw = _runs_text(vr.get("publishedTimeText"))
        if pub_raw and len(counters["pubs"]) < 4:
            counters["pubs"].append(pub_raw[:24])
        if not pub_raw:
            if vr.get("upcomingEventData"):
                pub_iso = now_utc.isoformat()
            else:
                counters["nopub"] += 1
                continue
        else:
            pub_iso = _parse_relative_published(pub_raw, now_utc)
            if not pub_iso:
                counters["old"] += 1
                continue

        owner_runs = ((vr.get("ownerText") or vr.get("longBylineText") or {}).get("runs") or [])
        channel = (
            owner_runs[0].get("text", "YouTube")
            if owner_runs and isinstance(owner_runs[0], dict)
            else "YouTube"
        )
        channel_id = (
            ((owner_runs[0].get("navigationEndpoint") or {}).get("browseEndpoint") or {}).get("browseId", "")
            if owner_runs and isinstance(owner_runs[0], dict)
            else ""
        )

        snippets = vr.get("detailedMetadataSnippets") or []
        desc = ""
        if snippets and isinstance(snippets[0], dict):
            desc = _runs_text(snippets[0].get("snippetText"))
        if not desc:
            desc = _runs_text(vr.get("descriptionSnippet"))

        found[vid] = {
            "id": vid,
            "title": html.unescape(title)[:200],
            "channel": html.unescape(channel)[:120],
            "channel_id": channel_id,
            "description": html.unescape(desc)[:800],
            "published_at": pub_iso,
            "region_hint": region,
            "source": source_tag,
            "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "url": f"https://www.youtube.com/watch?v={vid}",
        }


def _scout_yt_html_search(seen_videos: set[str], deadline: float) -> tuple[list[dict], str]:
    """Бесплатный поиск YouTube через ytInitialData: Today, Upload Date и This Week (0 квоты)."""
    queries = [
        ("en", "object show", "CAISAhAB"),
        ("en", "object show", "EgQIAhAB"),
        ("en", "\"object show\" episode OR pilot OR trailer OR teaser", "CAISAhAB"),
        ("en", "object show episode OR pilot OR trailer OR teaser", "EgQIAxAB"),
        ("en", "BFDI OR BFDIA OR TPOT OR \"Inanimate Insanity\"", "EgQIAxAB"),
        ("en", "\"Animatic Battle\" OR \"It's Time For The\" OR \"Object Cringe\"", "EgQIAxAB"),
        ("ru", "\"обжект шоу\" OR \"обджект шоу\"", "CAISAhAB"),
        ("ru", "\"обжект шоу\" OR \"обджект шоу\" серия OR трейлер OR тизер", "EgQIAxAB"),
        ("ru", "руош OR ИНМТ OR \"И.Н.М.Т.\" OR КФМОТ", "CAISAhAB"),
        ("ru", "руош OR ИНМТ OR \"И.Н.М.Т.\" OR КФМОТ", "EgQIAhAB"),
    ]
    now_utc = datetime.now(timezone.utc)
    found: dict[str, dict] = {}
    errors: list[str] = []
    counters = {"vrs": 0, "sh": 0, "nopub": 0, "old": 0, "seen": 0, "pubs": []}

    for idx, (region, query, sp_code) in enumerate(queries):
        if time.monotonic() > deadline:
            errors.append("budget")
            break
        if idx > 0:
            time.sleep(0.06)
        try:
            resp = requests.get(
                "https://www.youtube.com/results",
                params={"search_query": query, "sp": sp_code, "hl": "en", "gl": "US"},
                headers=BROWSER_HEADERS,
                cookies=YT_COOKIES,
                timeout=REQUEST_TIMEOUT,
            )
            if not resp.ok:
                errors.append(f"{region}:{resp.status_code}")
                continue
            data = _extract_yt_initial_data(resp.text)
            if not data:
                errors.append(f"{region}:no_ytInitialData")
                continue
        except Exception as exc:
            errors.append(f"{region}:{type(exc).__name__}")
            continue

        _collect_videos_from_yt_data(data, region, "auto_yt_html_search", now_utc, seen_videos, found, counters)

    if not found:
        errors.append(
            f"diag(vrs={counters['vrs']},sh={counters['sh']},nopub={counters['nopub']},old={counters['old']},seen={counters['seen']},pubs={counters['pubs']})"
        )
    return list(found.values()), ", ".join(errors[:5])


def _scout_yt_hashtags(seen_videos: set[str], deadline: float) -> tuple[list[dict], str]:
    """Бесплатный сбор свежих видео со страниц хештегов YouTube (0 квоты)."""
    tags = [
        ("en", "objectshow"),
        ("en", "bfdi"),
        ("en", "tpot"),
        ("en", "bfdia"),
        ("en", "inanimateinsanity"),
        ("ru", "руош"),
        ("ru", "обджектшоу"),
        ("ru", "инмт"),
        ("ru", "кфмот"),
    ]
    now_utc = datetime.now(timezone.utc)
    found: dict[str, dict] = {}
    errors: list[str] = []
    counters = {"vrs": 0, "sh": 0, "nopub": 0, "old": 0, "seen": 0, "pubs": []}

    for idx, (region, tag) in enumerate(tags):
        if time.monotonic() > deadline:
            errors.append("budget")
            break
        if idx > 0:
            time.sleep(0.05)
        try:
            url = f"https://www.youtube.com/hashtag/{urllib.parse.quote(tag)}"
            resp = requests.get(
                url,
                params={"hl": "en", "gl": "US"},
                headers=BROWSER_HEADERS,
                cookies=YT_COOKIES,
                timeout=REQUEST_TIMEOUT,
            )
            if not resp.ok:
                errors.append(f"#{tag}:{resp.status_code}")
                continue
            data = _extract_yt_initial_data(resp.text)
            if not data:
                errors.append(f"#{tag}:no_ytInitialData")
                continue
        except Exception as exc:
            errors.append(f"#{tag}:{type(exc).__name__}")
            continue

        _collect_videos_from_yt_data(data, region, "auto_yt_hashtag", now_utc, seen_videos, found, counters)

    return list(found.values()), ", ".join(errors[:5])


def _scout_playlist_rss(channels_cfg: dict, seen_videos: set[str], deadline: float) -> tuple[list[dict], str]:
    """Бесплатный RSS-мониторинг архивных плейлистов (0 единиц квоты YouTube API)."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
    found: dict[str, dict] = {}
    errors: list[str] = []
    for pl in channels_cfg.get("playlists", []):
        if time.monotonic() > deadline:
            errors.append("budget")
            break
        pl_id = (pl.get("id") or "").strip()
        if not pl_id:
            continue
        url = f"https://www.youtube.com/feeds/videos.xml?playlist_id={pl_id}"
        try:
            resp = requests.get(url, timeout=REQUEST_TIMEOUT)
            if not resp.ok:
                errors.append(f"{pl_id[:8]}:{resp.status_code}")
                continue
            root = ET.fromstring(resp.content)
        except Exception as exc:
            errors.append(f"{pl_id[:8]}:{type(exc).__name__}")
            continue

        for entry in root.findall("atom:entry", ATOM_NS):
            vid = entry.findtext("yt:videoId", default="", namespaces=ATOM_NS)
            if not vid or vid in seen_videos or vid in found:
                continue
            pub_str = entry.findtext("atom:published", default="", namespaces=ATOM_NS)
            if pub_str:
                try:
                    if datetime.fromisoformat(pub_str.replace("Z", "+00:00")) < cutoff:
                        continue
                except ValueError:
                    pass
            found[vid] = {
                "id": vid,
                "title": entry.findtext("atom:title", default="", namespaces=ATOM_NS),
                "channel": entry.findtext(
                    "atom:author/atom:name",
                    default=pl.get("name", "Playlist"),
                    namespaces=ATOM_NS,
                ),
                "channel_id": entry.findtext("yt:channelId", default="", namespaces=ATOM_NS),
                "description": entry.findtext(
                    "media:group/media:description", default="", namespaces=ATOM_NS
                )[:800],
                "published_at": pub_str,
                "region_hint": pl.get("region", "ru"),
                "source": "auto_playlist_rss",
                "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                "url": f"https://www.youtube.com/watch?v={vid}",
            }
    return list(found.values()), ", ".join(errors[:5])


def _scout_bluesky(seen_videos: set[str], seen_news: set[str], deadline: float) -> tuple[list[dict], list[dict], str]:
    """Реальновременный поиск по публичному API Bluesky с fail-fast при сетевых/SSL ошибках."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
    queries = [
        ("en", "#objectshow"),
        ("en", "\"object show\" episode OR trailer OR teaser"),
        ("en", "BFDI OR TPOT OR \"Inanimate Insanity\""),
        ("ru", "обжект шоу OR руош OR ИНМТ"),
    ]
    videos: dict[str, dict] = {}
    news: list[dict] = []
    seen_local: set[str] = set()
    errors: list[str] = []

    for region, q in queries:
        if time.monotonic() > deadline:
            errors.append("budget")
            break
        try:
            resp = requests.get(
                "https://public.api.bsky.social/xrpc/app.bsky.feed.searchPosts",
                params={"q": q, "limit": 20, "sort": "latest"},
                headers={"User-Agent": BROWSER_HEADERS["User-Agent"]},
                timeout=REQUEST_TIMEOUT,
            )
            if not resp.ok:
                errors.append(f"bsky:{resp.status_code}")
                if resp.status_code in (401, 403, 429):
                    break
                continue
            posts = (resp.json() or {}).get("posts") or []
        except Exception as exc:
            errors.append(f"bsky:{type(exc).__name__}")
            break

        for post in posts:
            if not isinstance(post, dict):
                continue
            record = post.get("record") or {}
            if record.get("reply"):
                continue
            text = str(record.get("text") or "").strip()
            created_at = str(record.get("createdAt") or post.get("indexedAt") or "")
            if created_at:
                try:
                    dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
                    if dt < cutoff:
                        continue
                    pub_iso = dt.isoformat()
                except ValueError:
                    pub_iso = datetime.now(timezone.utc).isoformat()
            else:
                pub_iso = datetime.now(timezone.utc).isoformat()

            author = post.get("author") or {}
            handle = str(author.get("handle") or "bsky.social")
            display_name = str(author.get("displayName") or handle)
            uri = str(post.get("uri") or "")
            rkey = uri.rsplit("/", 1)[-1] if "/" in uri else ""
            if not rkey:
                continue
            post_url = f"https://bsky.app/profile/{handle}/post/{rkey}"

            embed = post.get("embed") or {}
            media = embed.get("media") if isinstance(embed.get("media"), dict) else embed
            ext = media.get("external") if isinstance(media.get("external"), dict) else {}
            ext_uri = str(ext.get("uri") or "")
            ext_title = str(ext.get("title") or "").strip()
            imgs = media.get("images") if isinstance(media.get("images"), list) else []
            img_url = ""
            if imgs and isinstance(imgs[0], dict):
                img_url = str(imgs[0].get("fullsize") or imgs[0].get("thumb") or "")
            elif ext.get("thumb"):
                img_url = str(ext.get("thumb") or "")

            facet_urls: list[str] = []
            for facet in record.get("facets") or []:
                if not isinstance(facet, dict):
                    continue
                for feat in facet.get("features") or []:
                    if isinstance(feat, dict) and feat.get("uri"):
                        facet_urls.append(str(feat.get("uri")))

            blob = f"{text} {ext_uri} {' '.join(facet_urls)}"
            yt_m = YOUTUBE_URL_RE.search(blob)
            if yt_m:
                vid = yt_m.group(1)
                if vid not in seen_videos and vid not in videos:
                    first_line = text.splitlines()[0] if text else ""
                    v_title = ext_title or first_line or f"Bluesky: {display_name}"
                    videos[vid] = {
                        "id": vid,
                        "title": html.unescape(v_title)[:200],
                        "channel": html.unescape(f"@{handle}")[:120],
                        "channel_id": "",
                        "description": html.unescape(text)[:800],
                        "published_at": pub_iso,
                        "region_hint": region,
                        "source": "auto_bluesky",
                        "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                        "url": f"https://www.youtube.com/watch?v={vid}",
                    }
                continue

            nid = f"bsky:{handle}:{rkey}"
            if nid in seen_news or nid in seen_local:
                continue
            has_media = bool(img_url or ext_uri)
            if not ((has_media and len(text) >= 40) or (len(text) >= 85 and SOCIAL_NEWS_KW_RE.search(text))):
                continue
            seen_local.add(nid)
            news.append(
                {
                    "id": nid,
                    "source_name": f"Bluesky @{handle}",
                    "text": html.unescape(text)[:1200],
                    "image": img_url,
                    "url": post_url,
                    "region_hint": region,
                }
            )

    return list(videos.values()), news[:8], ", ".join(errors[:5])


def _scout_mastodon(seen_videos: set[str], seen_news: set[str], deadline: float) -> tuple[list[dict], list[dict], str]:
    """Открытый JSON API Mastodon (без авторизации) по тегам OSC/BFDI."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
    tags = [("en", "objectshow"), ("en", "bfdi"), ("en", "inanimateinsanity")]
    videos: dict[str, dict] = {}
    news: list[dict] = []
    seen_local: set[str] = set()
    errors: list[str] = []

    for region, tag in tags:
        if time.monotonic() > deadline:
            errors.append("budget")
            break
        try:
            resp = requests.get(
                f"https://mastodon.social/api/v1/timelines/tag/{tag}",
                params={"limit": 20},
                headers={"User-Agent": BROWSER_HEADERS["User-Agent"]},
                timeout=REQUEST_TIMEOUT,
            )
            if not resp.ok:
                errors.append(f"masto:{tag}:{resp.status_code}")
                if resp.status_code in (403, 429):
                    break
                continue
            statuses = resp.json()
            if not isinstance(statuses, list):
                continue
        except Exception as exc:
            errors.append(f"masto:{type(exc).__name__}")
            break

        for st in statuses:
            if not isinstance(st, dict) or st.get("reblog") or st.get("in_reply_to_id"):
                continue
            created_at = str(st.get("created_at") or "")
            if created_at:
                try:
                    dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
                    if dt < cutoff:
                        continue
                    pub_iso = dt.isoformat()
                except ValueError:
                    pub_iso = datetime.now(timezone.utc).isoformat()
            else:
                pub_iso = datetime.now(timezone.utc).isoformat()

            raw_html = str(st.get("content") or "")
            clean_text = html.unescape(HTML_TAG_RE.sub(" ", raw_html))
            clean_text = re.sub(r"\s+", " ", clean_text).strip()
            card = st.get("card") if isinstance(st.get("card"), dict) else {}
            card_url = str(card.get("url") or "")
            card_title = str(card.get("title") or "").strip()
            account = st.get("account") if isinstance(st.get("account"), dict) else {}
            acct = str(account.get("acct") or "mastodon.social")
            display_name = str(account.get("display_name") or acct)
            post_url = str(st.get("url") or "")
            sid = str(st.get("id") or "")
            if not sid or not post_url:
                continue

            blob = f"{raw_html} {card_url}"
            yt_m = YOUTUBE_URL_RE.search(blob)
            if yt_m:
                vid = yt_m.group(1)
                if vid not in seen_videos and vid not in videos:
                    v_title = card_title or clean_text[:140] or f"Mastodon: {display_name}"
                    videos[vid] = {
                        "id": vid,
                        "title": html.unescape(v_title)[:200],
                        "channel": html.unescape(f"@{acct}")[:120],
                        "channel_id": "",
                        "description": clean_text[:800],
                        "published_at": pub_iso,
                        "region_hint": region,
                        "source": "auto_mastodon",
                        "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                        "url": f"https://www.youtube.com/watch?v={vid}",
                    }
                continue

            nid = f"masto:{sid}"
            if nid in seen_news or nid in seen_local:
                continue
            media = st.get("media_attachments") or []
            img_url = ""
            if media and isinstance(media[0], dict):
                img_url = str(media[0].get("url") or media[0].get("preview_url") or "")
            elif card.get("image"):
                img_url = str(card.get("image") or "")

            has_media = bool(img_url or card_url)
            if not ((has_media and len(clean_text) >= 40) or (len(clean_text) >= 85 and SOCIAL_NEWS_KW_RE.search(clean_text))):
                continue
            seen_local.add(nid)
            news.append(
                {
                    "id": nid,
                    "source_name": f"Mastodon @{acct}",
                    "text": clean_text[:1200],
                    "image": img_url,
                    "url": post_url,
                    "region_hint": region,
                }
            )

    return list(videos.values()), news[:6], ", ".join(errors[:5])


def _scout_fandom_wiki_rc(seen_news: set[str], deadline: float) -> tuple[list[dict], str]:
    """Мониторинг новых статей на проверенных OSC-вики через MediaWiki API."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
    wikis = [
        ("BFDI Wiki", "https://battlefordreamisland.fandom.com/api.php", "en"),
        ("II Wiki", "https://inanimateinsanity.fandom.com/api.php", "en"),
    ]
    news: list[dict] = []
    errors: list[str] = []

    for wiki_name, api_url, region in wikis:
        if time.monotonic() > deadline:
            errors.append("budget")
            break
        try:
            resp = requests.get(
                api_url,
                params={
                    "action": "query",
                    "list": "recentchanges",
                    "rctype": "new",
                    "rcnamespace": "0",
                    "rcshow": "!bot",
                    "rcprop": "title|ids|timestamp|user|comment|sizes",
                    "rclimit": "10",
                    "format": "json",
                },
                headers={"User-Agent": BROWSER_HEADERS["User-Agent"]},
                timeout=REQUEST_TIMEOUT,
            )
            if not resp.ok:
                errors.append(f"{wiki_name[:8]}:{resp.status_code}")
                continue
            changes = ((resp.json().get("query") or {}).get("recentchanges") or [])
        except Exception as exc:
            errors.append(f"{wiki_name[:8]}:{type(exc).__name__}")
            continue

        for rc in changes:
            rcid = rc.get("rcid")
            title = (rc.get("title") or "").strip()
            if not rcid or not title:
                continue
            nid = f"wiki:{wiki_name}:{rcid}"
            if nid in seen_news:
                continue
            if int(rc.get("newlen") or 0) < 500:
                continue
            ts = rc.get("timestamp", "")
            if ts:
                try:
                    if datetime.fromisoformat(ts.replace("Z", "+00:00")) < cutoff:
                        continue
                except ValueError:
                    pass
            comment = (rc.get("comment") or "").strip()
            text = f"Новая статья на {wiki_name}: {title}"
            if comment:
                text += f" — {comment[:300]}"
            page_url = api_url.replace("/api.php", "/wiki/") + urllib.parse.quote(title.replace(" ", "_"))
            news.append(
                {
                    "id": nid,
                    "source_name": wiki_name,
                    "text": text[:1200],
                    "image": "",
                    "url": page_url,
                    "region_hint": region,
                }
            )
    return news[:6], ", ".join(errors[:5])


def run_auto_scouts(
    channels_cfg: dict, seen_videos: set[str], seen_news: set[str]
) -> tuple[list[dict], list[dict], dict]:
    """Точка входа для bot.py. Возвращает (video_candidates, news_candidates, stats)."""
    deadline = time.monotonic() + TOTAL_BUDGET_SEC
    stats: dict[str, dict] = {}
    all_videos: dict[str, dict] = {}
    all_news: list[dict] = []

    try:
        yt_vids, yt_err = _scout_yt_html_search(seen_videos, deadline)
        for v in yt_vids:
            all_videos.setdefault(v["id"], v)
        stats["yt_html_search"] = {"videos": len(yt_vids), "news": 0, "error": yt_err}
    except Exception as exc:
        stats["yt_html_search"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    try:
        ht_vids, ht_err = _scout_yt_hashtags(seen_videos, deadline)
        for v in ht_vids:
            all_videos.setdefault(v["id"], v)
        stats["yt_hashtags"] = {"videos": len(ht_vids), "news": 0, "error": ht_err}
    except Exception as exc:
        stats["yt_hashtags"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    try:
        pl_vids, pl_err = _scout_playlist_rss(channels_cfg, seen_videos, deadline)
        for v in pl_vids:
            all_videos.setdefault(v["id"], v)
        stats["playlist_rss"] = {"videos": len(pl_vids), "news": 0, "error": pl_err}
    except Exception as exc:
        stats["playlist_rss"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    try:
        ms_vids, ms_news, ms_err = _scout_mastodon(seen_videos, seen_news, deadline)
        for v in ms_vids:
            all_videos.setdefault(v["id"], v)
        all_news.extend(ms_news)
        stats["mastodon"] = {"videos": len(ms_vids), "news": len(ms_news), "error": ms_err}
    except Exception as exc:
        stats["mastodon"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    try:
        bs_vids, bs_news, bs_err = _scout_bluesky(seen_videos, seen_news, deadline)
        for v in bs_vids:
            all_videos.setdefault(v["id"], v)
        all_news.extend(bs_news)
        stats["bluesky"] = {"videos": len(bs_vids), "news": len(bs_news), "error": bs_err}
    except Exception as exc:
        stats["bluesky"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    try:
        wk_news, wk_err = _scout_fandom_wiki_rc(seen_news, deadline)
        all_news.extend(wk_news)
        stats["fandom_wiki"] = {"videos": 0, "news": len(wk_news), "error": wk_err}
    except Exception as exc:
        stats["fandom_wiki"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    return list(all_videos.values()), all_news[:15], stats
