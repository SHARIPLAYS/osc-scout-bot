"""втономно эволюционирующий модуль поиска шоу и новостей (без расхода квоты YouTube API).
правляется и переписывается агентом evolve.py после проверки в песочнице.
"""

from datetime import datetime, timedelta, timezone
import html
import re
import xml.etree.ElementTree as ET

import requests

ATOM_NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}
YOUTUBE_URL_RE = re.compile(
    r"https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch\?[^\s\"'<>]*v=|live/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)
MAX_AGE_HOURS = 48


def _scout_playlist_rss(channels_cfg: dict, seen_videos: set[str]) -> list[dict]:
    """есплатный RSS-мониторинг архивных плейлистов (0 единиц квоты YouTube API)."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
    found: dict[str, dict] = {}
    for pl in channels_cfg.get("playlists", []):
        pl_id = (pl.get("id") or "").strip()
        if not pl_id:
            continue
        url = f"https://www.youtube.com/feeds/videos.xml?playlist_id={pl_id}"
        try:
            resp = requests.get(url, timeout=10)
            if not resp.ok:
                continue
            root = ET.fromstring(resp.content)
        except Exception:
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
    return list(found.values())


def _scout_bluesky_global(seen_videos: set[str], seen_news: set[str]) -> tuple[list[dict], list[dict]]:
    """убличный глобальный поиск по Bluesky (без авторизации и квот)."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
    queries = [
        ("en", "#objectshow episode"),
        ("en", "object show out now"),
        ("ru", "#руош"),
    ]
    videos: dict[str, dict] = {}
    news: list[dict] = []

    for region, q in queries:
        try:
            resp = requests.get(
                "https://public.api.bsky.social/xrpc/app.bsky.feed.searchPosts",
                params={"q": q, "limit": 15, "sort": "latest"},
                timeout=10,
            )
            if not resp.ok:
                continue
            posts = resp.json().get("posts", [])
        except Exception:
            continue

        for p in posts:
            uri = p.get("uri", "")
            nid = f"bsky_search:{uri}"
            if not uri or nid in seen_news:
                continue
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

            if len(text) < 40:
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
    return list(videos.values()), news[:10]


def run_auto_scouts(
    channels_cfg: dict, seen_videos: set[str], seen_news: set[str]
) -> tuple[list[dict], list[dict], dict]:
    """Точка входа для bot.py. озвращает (video_candidates, news_candidates, stats)."""
    stats: dict[str, dict] = {}
    all_videos: dict[str, dict] = {}
    all_news: list[dict] = []

    try:
        pl_vids = _scout_playlist_rss(channels_cfg, seen_videos)
        for v in pl_vids:
            all_videos.setdefault(v["id"], v)
        stats["playlist_rss"] = {"videos": len(pl_vids), "news": 0, "error": ""}
    except Exception as exc:
        stats["playlist_rss"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    try:
        bs_vids, bs_news = _scout_bluesky_global(seen_videos, seen_news)
        for v in bs_vids:
            all_videos.setdefault(v["id"], v)
        all_news.extend(bs_news)
        stats["bluesky_global"] = {"videos": len(bs_vids), "news": len(bs_news), "error": ""}
    except Exception as exc:
        stats["bluesky_global"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    return list(all_videos.values()), all_news[:15], stats
