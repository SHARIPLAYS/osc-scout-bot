"""Автономно эволюционирующий модуль поиска шоу и новостей (без расхода квоты YouTube API).
Управляется и переписывается агентом evolve.py после проверки в песочнице.
"""

from datetime import datetime, timedelta, timezone
import html
import json
import re
import time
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
    r"(\d+)\s+(second|minute|hour|day|week|month|year|секунд|минут|час|дн|ден)",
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
    m = re.search(r"(?:var\s+)?ytInitialData\s*=\s*", html_text)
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
        vr = obj.get("videoRenderer")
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
    if unit.startswith(("week", "month", "year")):
        return None
    if unit.startswith(("day", "дн", "ден")):
        if val > 2:
            return None
        delta = timedelta(days=val)
    elif unit.startswith(("hour", "час")):
        if val > MAX_AGE_HOURS:
            return None
        delta = timedelta(hours=val)
    elif unit.startswith(("minute", "минут")):
        delta = timedelta(minutes=val)
    elif unit.startswith(("second", "секунд")):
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


def _scout_yt_html_search(seen_videos: set[str]) -> tuple[list[dict], str]:
    """Бесплатный поиск YouTube через ytInitialData (сортировка по дате, 0 квоты)."""
    queries = [
        ("en", "object show episode 1"),
        ("en", '"object show" trailer OR teaser'),
        ("en", "object show premiere OR episode"),
        ("ru", "обжект шоу серия"),
        ("ru", "руош анимация OR серия"),
    ]
    now_utc = datetime.now(timezone.utc)
    found: dict[str, dict] = {}
    errors: list[str] = []

    for idx, (region, query) in enumerate(queries):
        if idx > 0:
            time.sleep(0.25)
        try:
            resp = requests.get(
                "https://www.youtube.com/results",
                params={"search_query": query, "sp": "CAI="},
                headers=BROWSER_HEADERS,
                cookies=YT_COOKIES,
                timeout=8,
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

        for vr in _iter_video_renderers(data):
            vid = (vr.get("videoId") or "").strip()
            if len(vid) != 11 or vid in seen_videos or vid in found:
                continue

            web_type = (
                ((vr.get("navigationEndpoint") or {}).get("commandMetadata") or {})
                .get("webCommandMetadata") or {}
            ).get("webPageType", "")
            if web_type == "WEB_PAGE_TYPE_SHORTS":
                continue

            pub_raw = _runs_text(vr.get("publishedTimeText"))
            pub_iso = _parse_relative_published(pub_raw, now_utc)
            if not pub_iso:
                if vr.get("upcomingEventData"):
                    pub_iso = now_utc.isoformat()
                else:
                    continue

            title = _runs_text(vr.get("title")).strip()
            if not title:
                continue

            owner_runs = ((vr.get("ownerText") or vr.get("longBylineText") or {}).get("runs") or [])
            channel = owner_runs[0].get("text", "YouTube") if owner_runs and isinstance(owner_runs[0], dict) else "YouTube"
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
                "source": "auto_yt_html_search",
                "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                "url": f"https://www.youtube.com/watch?v={vid}",
            }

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
            resp = requests.get(url, timeout=8)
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


def _scout_bluesky_global(seen_videos: set[str], seen_news: set[str]) -> tuple[list[dict], list[dict], str]:
    """Публичный глобальный поиск по Bluesky (без авторизации и квот)."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
    queries = [
        ("en", "#objectshow"),
        ("en", "object show episode"),
        ("en", "#BFDI"),
        ("ru", "#руош"),
        ("ru", "#инмт"),
    ]
    videos: dict[str, dict] = {}
    news: list[dict] = []
    seen_local_news: set[str] = set()
    errors: list[str] = []

    for region, q in queries:
        try:
            resp = requests.get(
                "https://public.api.bsky.social/xrpc/app.bsky.feed.searchPosts",
                params={"q": q, "limit": 15, "sort": "latest"},
                headers={"User-Agent": BROWSER_HEADERS["User-Agent"]},
                timeout=8,
            )
            if not resp.ok:
                errors.append(f"{q}:{resp.status_code}")
                continue
            posts = resp.json().get("posts", [])
        except Exception as exc:
            errors.append(f"{q}:{type(exc).__name__}")
            continue

        for p in posts:
            uri = p.get("uri", "")
            nid = f"bsky_search:{uri}"
            if not uri or nid in seen_news or nid in seen_local_news:
                continue
            seen_local_news.add(nid)
            rec = p.get("record") or {}
            created = rec.get("createdAt", "")
            if created:
                try:
                    if datetime.fromisoformat(created.replace("Z", "+00:00")) < cutoff:
                        continue
                except ValueError:
                    pass

            author = (p.get("author") or {}).get("handle", "bluesky")
            text = (rec.get("text") or "").strip()
            ext_uri = ((p.get("embed") or {}).get("external") or {}).get("uri", "")
            blob = f"{text} {ext_uri}"

            yt_m = YOUTUBE_URL_RE.search(blob)
            if yt_m:
                vid = yt_m.group(1)
                if vid not in seen_videos and vid not in videos:
                    videos[vid] = {
                        "id": vid,
                        "title": (text.splitlines()[0][:120] if text else f"@{author}"),
                        "channel": f"@{author} (Bluesky)",
                        "channel_id": "",
                        "description": text[:800],
                        "published_at": created,
                        "region_hint": region,
                        "source": "auto_bluesky_search",
                        "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                        "url": f"https://www.youtube.com/watch?v={vid}",
                    }
                continue

            if len(text) < 25:
                continue
            rkey = uri.rsplit("/", 1)[-1]
            images = (p.get("embed") or {}).get("images") or []
            img_url = images[0].get("fullsize", "") if images else ""
            news.append(
                {
                    "id": nid,
                    "source_name": f"Bluesky @{author}",
                    "text": html.unescape(text)[:1200],
                    "image": img_url,
                    "url": f"https://bsky.app/profile/{author}/post/{rkey}",
                    "region_hint": region,
                }
            )
    return list(videos.values()), news[:12], ", ".join(errors[:5])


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
        pl_vids, pl_err = _scout_playlist_rss(channels_cfg, seen_videos)
        for v in pl_vids:
            all_videos.setdefault(v["id"], v)
        stats["playlist_rss"] = {"videos": len(pl_vids), "news": 0, "error": pl_err}
    except Exception as exc:
        stats["playlist_rss"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    try:
        bs_vids, bs_news, bs_err = _scout_bluesky_global(seen_videos, seen_news)
        for v in bs_vids:
            all_videos.setdefault(v["id"], v)
        all_news.extend(bs_news)
        stats["bluesky_global"] = {"videos": len(bs_vids), "news": len(bs_news), "error": bs_err}
    except Exception as exc:
        stats["bluesky_global"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    return list(all_videos.values()), all_news[:15], stats
