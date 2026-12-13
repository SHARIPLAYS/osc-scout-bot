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
MAX_AGE_HOURS = 48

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


def _scout_yt_html_search(seen_videos: set[str]) -> tuple[list[dict], str]:
    """Бесплатный поиск YouTube через ytInitialData с фильтрами Today/Week + Video (0 квоты)."""
    queries = [
        ("en", "object show", "EgQIAhAB"),
        ("en", "object show episode OR pilot OR trailer OR teaser", "EgQIAxAB"),
        ("en", "\"object show\" \"episode 1\" OR \"episode 2\" OR \"official trailer\"", "EgQIAxAB"),
        ("en", "BFDI OR BFDIA OR TPOT OR \"Inanimate Insanity\"", "EgQIAxAB"),
        ("en", "\"Animatic Battle\" OR \"It's Time For The\" OR \"Object Cringe\"", "EgQIAxAB"),
        ("ru", "\"обжект шоу\" OR \"обджект шоу\"", "EgQIAxAB"),
        ("ru", "\"обжект шоу\" OR \"обджект шоу\" серия OR трейлер OR тизер", "EgQIAxAB"),
        ("ru", "руош OR ИНМТ OR \"И.Н.М.Т.\" OR КФМОТ", "EgQIAxAB"),
    ]
    now_utc = datetime.now(timezone.utc)
    found: dict[str, dict] = {}
    errors: list[str] = []
    counters = {"vrs": 0, "sh": 0, "nopub": 0, "old": 0, "seen": 0, "pubs": []}

    for idx, (region, query, sp_code) in enumerate(queries):
        if idx > 0:
            time.sleep(0.12)
        try:
            resp = requests.get(
                "https://www.youtube.com/results",
                params={"search_query": query, "sp": sp_code, "hl": "en", "gl": "US"},
                headers=BROWSER_HEADERS,
                cookies=YT_COOKIES,
                timeout=6,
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


def _scout_yt_hashtags(seen_videos: set[str]) -> tuple[list[dict], str]:
    """Бесплатный сбор свежих видео со страниц хештегов YouTube (0 квоты)."""
    tags = [
        ("en", "objectshow"),
        ("en", "bfdi"),
        ("ru", "руош"),
    ]
    now_utc = datetime.now(timezone.utc)
    found: dict[str, dict] = {}
    errors: list[str] = []
    counters = {"vrs": 0, "sh": 0, "nopub": 0, "old": 0, "seen": 0, "pubs": []}

    for idx, (region, tag) in enumerate(tags):
        if idx > 0:
            time.sleep(0.1)
        try:
            url = f"https://www.youtube.com/hashtag/{urllib.parse.quote(tag)}"
            resp = requests.get(
                url,
                params={"hl": "en", "gl": "US"},
                headers=BROWSER_HEADERS,
                cookies=YT_COOKIES,
                timeout=6,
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


def _scout_playlist_rss(channels_cfg: dict, seen_videos: set[str]) -> tuple[list[dict], str]:
    """Бесплатный RSS-мониторинг архивных плейлистов (0 единиц квоты YouTube API)."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
    found: dict[str, dict] = {}
    errors: list[str] = []
    for pl in channels_cfg.get("playlists", []):
        pl_id = (pl.get("id") or "").strip()
        if not pl_id:
            continue
        url = f"https://www.youtube.com/feeds/videos.xml?playlist_id={pl_id}"
        try:
            resp = requests.get(url, timeout=6)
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


def _scout_fandom_wiki_rc(seen_news: set[str]) -> tuple[list[dict], str]:
    """Мониторинг новых статей на OSC-вики через MediaWiki API."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
    wikis = [
        ("BFDI Wiki", "https://battlefordreamisland.fandom.com/api.php", "en"),
        ("II Wiki", "https://inanimateinsanity.fandom.com/api.php", "en"),
    ]
    news: list[dict] = []
    errors: list[str] = []

    for wiki_name, api_url, region in wikis:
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
                timeout=6,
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


def _scout_pullpush_reddit(seen_videos: set[str], seen_news: set[str]) -> tuple[list[dict], list[dict], str]:
    """Поиск свежих постов и YouTube-релизов из OSC-сабреддитов через открытый PullPush API."""
    cutoff_ts = int((datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)).timestamp())
    subreddits = ["ObjectShows", "BattleForDreamIsland"]
    videos: dict[str, dict] = {}
    news: list[dict] = []
    seen_local: set[str] = set()
    errors: list[str] = []

    for sub in subreddits:
        try:
            resp = requests.get(
                "https://api.pullpush.io/reddit/search/submission/",
                params={
                    "subreddit": sub,
                    "sort": "desc",
                    "sort_type": "created_utc",
                    "size": 12,
                    "after": cutoff_ts,
                },
                headers={"User-Agent": BROWSER_HEADERS["User-Agent"]},
                timeout=6,
            )
            if not resp.ok:
                errors.append(f"r/{sub}:{resp.status_code}")
                continue
            payload = resp.json()
            posts = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(posts, list):
                errors.append(f"r/{sub}:bad_json")
                continue
        except Exception as exc:
            errors.append(f"r/{sub}:{type(exc).__name__}")
            continue

        for post in posts:
            if not isinstance(post, dict) or post.get("over_18"):
                continue
            pid = str(post.get("id") or "").strip()
            title = html.unescape(str(post.get("title") or "")).strip()
            if not pid or len(title) < 12:
                continue

            created_utc = post.get("created_utc")
            try:
                pub_iso = datetime.fromtimestamp(float(created_utc), tz=timezone.utc).isoformat()
            except Exception:
                pub_iso = datetime.now(timezone.utc).isoformat()

            ext_url = str(post.get("url") or "")
            selftext = html.unescape(str(post.get("selftext") or "")).strip()
            if selftext in ("[deleted]", "[removed]"):
                selftext = ""
            blob = f"{ext_url} {selftext}"

            yt_m = YOUTUBE_URL_RE.search(blob)
            if yt_m:
                vid = yt_m.group(1)
                if vid not in seen_videos and vid not in videos:
                    author = str(post.get("author") or "reddit")
                    videos[vid] = {
                        "id": vid,
                        "title": title[:200],
                        "channel": f"r/{sub} (u/{author})"[:120],
                        "channel_id": "",
                        "description": selftext[:800],
                        "published_at": pub_iso,
                        "region_hint": "en",
                        "source": "auto_pullpush_reddit",
                        "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                        "url": f"https://www.youtube.com/watch?v={vid}",
                    }
                continue

            nid = f"reddit:{pid}"
            if nid in seen_news or nid in seen_local:
                continue
            seen_local.add(nid)

            img_url = ""
            if ext_url.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                img_url = ext_url
            elif len(selftext) < 40:
                continue

            permalink = str(post.get("permalink") or f"/r/{sub}/comments/{pid}/")
            full_url = permalink if permalink.startswith("http") else f"https://www.reddit.com{permalink}"
            text = title if not selftext else f"{title}\n\n{selftext}"
            news.append(
                {
                    "id": nid,
                    "source_name": f"r/{sub}",
                    "text": text[:1200],
                    "image": img_url,
                    "url": full_url,
                    "region_hint": "en",
                }
            )

    return list(videos.values()), news[:6], ", ".join(errors[:5])


def run_auto_scouts(
    channels_cfg: dict, seen_videos: set[str], seen_news: set[str]
) -> tuple[list[dict], list[dict], dict]:
    """Точка входа для bot.py. Возвращает (video_candidates, news_candidates, stats)."""
    stats: dict[str, dict] = {}
    all_videos: dict[str, dict] = {}
    all_news: list[dict] = []

    try:
        yt_vids, yt_err = _scout_yt_html_search(seen_videos)
        for v in yt_vids:
            all_videos.setdefault(v["id"], v)
        stats["yt_html_search"] = {"videos": len(yt_vids), "news": 0, "error": yt_err}
    except Exception as exc:
        stats["yt_html_search"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    try:
        ht_vids, ht_err = _scout_yt_hashtags(seen_videos)
        for v in ht_vids:
            all_videos.setdefault(v["id"], v)
        stats["yt_hashtags"] = {"videos": len(ht_vids), "news": 0, "error": ht_err}
    except Exception as exc:
        stats["yt_hashtags"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    try:
        pl_vids, pl_err = _scout_playlist_rss(channels_cfg, seen_videos)
        for v in pl_vids:
            all_videos.setdefault(v["id"], v)
        stats["playlist_rss"] = {"videos": len(pl_vids), "news": 0, "error": pl_err}
    except Exception as exc:
        stats["playlist_rss"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    try:
        wk_news, wk_err = _scout_fandom_wiki_rc(seen_news)
        all_news.extend(wk_news)
        stats["fandom_wiki"] = {"videos": 0, "news": len(wk_news), "error": wk_err}
    except Exception as exc:
        stats["fandom_wiki"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    try:
        pp_vids, pp_news, pp_err = _scout_pullpush_reddit(seen_videos, seen_news)
        for v in pp_vids:
            all_videos.setdefault(v["id"], v)
        all_news.extend(pp_news)
        stats["pullpush_reddit"] = {"videos": len(pp_vids), "news": len(pp_news), "error": pp_err}
    except Exception as exc:
        stats["pullpush_reddit"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    return list(all_videos.values()), all_news[:15], stats
