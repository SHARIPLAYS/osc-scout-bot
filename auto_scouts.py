"""Автономно эволюционирующий модуль поиска шоу и новостей (без расхода квоты YouTube API).
Управляется и переписывается агентом evolve.py после проверки в песочнице.
"""

from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import html
import json
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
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
    """Бесплатный поиск YouTube через ytInitialData с фильтрами Today/Week + Video (0 квоты)."""
    # EgQIAhAB = Upload date: Today + Type: Video
    # EgQIAxAB = Upload date: This week + Type: Video
    queries = [
        ("en", "object show", "EgQIAhAB"),
        ("en", "object show episode OR trailer", "EgQIAxAB"),
        ("en", "BFDI OR \"Inanimate Insanity\" episode", "EgQIAxAB"),
        ("ru", "обжект шоу", "EgQIAxAB"),
        ("ru", "руош OR ИНМТ OR КФМОТ", "EgQIAxAB"),
    ]
    now_utc = datetime.now(timezone.utc)
    found: dict[str, dict] = {}
    errors: list[str] = []
    vrs_total = 0
    skipped_shorts = 0
    skipped_no_pub = 0
    skipped_old = 0
    skipped_seen = 0
    sample_pubs: list[str] = []

    for idx, (region, query, sp_code) in enumerate(queries):
        if idx > 0:
            time.sleep(0.15)
        try:
            resp = requests.get(
                "https://www.youtube.com/results",
                params={"search_query": query, "sp": sp_code, "hl": "en", "gl": "US"},
                headers=BROWSER_HEADERS,
                cookies=YT_COOKIES,
                timeout=7,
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
            vrs_total += 1
            vid = (vr.get("videoId") or "").strip()
            if len(vid) != 11 or vid in seen_videos or vid in found:
                skipped_seen += 1
                continue

            web_type = (
                ((vr.get("navigationEndpoint") or {}).get("commandMetadata") or {})
                .get("webCommandMetadata") or {}
            ).get("webPageType", "")
            if web_type == "WEB_PAGE_TYPE_SHORTS":
                skipped_shorts += 1
                continue

            pub_raw = _runs_text(vr.get("publishedTimeText"))
            if pub_raw and len(sample_pubs) < 4:
                sample_pubs.append(pub_raw[:24])
            if not pub_raw:
                if vr.get("upcomingEventData"):
                    pub_iso = now_utc.isoformat()
                else:
                    skipped_no_pub += 1
                    continue
            else:
                pub_iso = _parse_relative_published(pub_raw, now_utc)
                if not pub_iso:
                    skipped_old += 1
                    continue

            title = _runs_text(vr.get("title")).strip()
            if not title:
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
                "source": "auto_yt_html_search",
                "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                "url": f"https://www.youtube.com/watch?v={vid}",
            }

    if not found:
        errors.append(
            f"diag(vrs={vrs_total},sh={skipped_shorts},nopub={skipped_no_pub},old={skipped_old},seen={skipped_seen},pubs={sample_pubs})"
        )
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


def _scout_mastodon_tags(seen_videos: set[str], seen_news: set[str]) -> tuple[list[dict], list[dict], str]:
    """Публичная лента тегов Mastodon (без авторизации и квот)."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
    tags = [("en", "objectshow"), ("en", "bfdi"), ("en", "inanimateinsanity")]
    videos: dict[str, dict] = {}
    news: list[dict] = []
    seen_local: set[str] = set()
    errors: list[str] = []

    for region, tag in tags:
        try:
            resp = requests.get(
                f"https://mastodon.social/api/v1/timelines/tag/{tag}",
                params={"limit": 15},
                headers={"User-Agent": BROWSER_HEADERS["User-Agent"]},
                timeout=6,
            )
            if not resp.ok:
                errors.append(f"#{tag}:{resp.status_code}")
                continue
            statuses = resp.json()
            if not isinstance(statuses, list):
                errors.append(f"#{tag}:bad_json")
                continue
        except Exception as exc:
            errors.append(f"#{tag}:{type(exc).__name__}")
            continue

        for st in statuses:
            st_id = str(st.get("id") or "")
            nid = f"masto:{st_id}"
            if not st_id or nid in seen_news or nid in seen_local:
                continue
            seen_local.add(nid)

            created = st.get("created_at", "")
            if created:
                try:
                    if datetime.fromisoformat(created.replace("Z", "+00:00")) < cutoff:
                        continue
                except ValueError:
                    pass

            raw_html = st.get("content") or ""
            text = BeautifulSoup(raw_html, "html.parser").get_text(" ", strip=True)
            card = st.get("card") if isinstance(st.get("card"), dict) else {}
            card_url = card.get("url", "")
            acct = (st.get("account") or {}).get("acct") or "mastodon"
            blob = f"{text} {card_url}"

            yt_m = YOUTUBE_URL_RE.search(blob)
            if yt_m:
                vid = yt_m.group(1)
                if vid not in seen_videos and vid not in videos:
                    videos[vid] = {
                        "id": vid,
                        "title": (text.splitlines()[0][:120] if text else f"@{acct}"),
                        "channel": f"@{acct} (Mastodon)",
                        "channel_id": "",
                        "description": text[:800],
                        "published_at": created,
                        "region_hint": region,
                        "source": "auto_mastodon",
                        "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                        "url": f"https://www.youtube.com/watch?v={vid}",
                    }
                continue

            if len(text) < 35:
                continue
            media = st.get("media_attachments") or []
            img_url = ""
            if media and isinstance(media[0], dict):
                img_url = media[0].get("url") or media[0].get("preview_url") or ""
            news.append(
                {
                    "id": nid,
                    "source_name": f"Mastodon @{acct}",
                    "text": html.unescape(text)[:1200],
                    "image": img_url,
                    "url": st.get("url") or "",
                    "region_hint": region,
                }
            )
    return list(videos.values()), news[:8], ", ".join(errors[:5])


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


def _scout_itch_rss(seen_news: set[str]) -> tuple[list[dict], str]:
    """RSS-лента новых фан-игр по обжект-шоу на Itch.io."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
    feeds = [
        ("object-show", "https://itch.io/games/newest/tag-object-show.xml"),
        ("bfdi", "https://itch.io/games/newest/tag-bfdi.xml"),
    ]
    news: list[dict] = []
    seen_local: set[str] = set()
    errors: list[str] = []

    for tag_name, url in feeds:
        try:
            resp = requests.get(url, headers={"User-Agent": BROWSER_HEADERS["User-Agent"]}, timeout=6)
            if not resp.ok:
                errors.append(f"{tag_name}:{resp.status_code}")
                continue
            root = ET.fromstring(resp.content)
        except Exception as exc:
            errors.append(f"{tag_name}:{type(exc).__name__}")
            continue

        for item in root.findall("./channel/item"):
            link = (item.findtext("link") or "").strip()
            title = (item.findtext("title") or "").strip()
            if not link or not title:
                continue
            nid = f"itch:{link}"
            if nid in seen_news or nid in seen_local:
                continue
            seen_local.add(nid)

            pub_str = (item.findtext("pubDate") or "").strip()
            if pub_str:
                try:
                    dt = parsedate_to_datetime(pub_str)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    if dt < cutoff:
                        continue
                except Exception:
                    pass

            raw_desc = item.findtext("description") or ""
            desc_text = BeautifulSoup(raw_desc, "html.parser").get_text(" ", strip=True)
            img_url = ""
            img_tag = BeautifulSoup(raw_desc, "html.parser").find("img")
            if img_tag and img_tag.get("src"):
                img_url = str(img_tag.get("src"))

            news.append(
                {
                    "id": nid,
                    "source_name": f"Itch.io (#{tag_name})",
                    "text": f"Новая инди/фан-игра по ОШ на Itch.io: {title}. {desc_text}"[:1200],
                    "image": img_url,
                    "url": link,
                    "region_hint": "en",
                }
            )
    return news[:5], ", ".join(errors[:5])


def _scout_newgrounds(seen_news: set[str]) -> tuple[list[dict], str]:
    """Мониторинг новых анимаций по тегу object-show на Newgrounds."""
    url = "https://www.newgrounds.com/movies/browse/tag/object-show"
    news: list[dict] = []
    try:
        resp = requests.get(
            url,
            params={"sort": "date"},
            headers=BROWSER_HEADERS,
            timeout=7,
        )
        if not resp.ok:
            return [], f"ng:{resp.status_code}"
    except Exception as exc:
        return [], f"ng:{type(exc).__name__}"

    soup = BeautifulSoup(resp.text, "html.parser")
    seen_local: set[str] = set()
    for a in soup.select("a[href*='/portal/view/']"):
        href = (a.get("href") or "").strip()
        if not href:
            continue
        if href.startswith("/"):
            href = f"https://www.newgrounds.com{href}"
        m = re.search(r"/portal/view/(\d+)", href)
        if not m:
            continue
        nid = f"ng:{m.group(1)}"
        if nid in seen_news or nid in seen_local:
            continue
        title = (a.get("title") or a.get_text(" ", strip=True) or "").strip()
        if len(title) < 3:
            continue
        seen_local.add(nid)
        news.append(
            {
                "id": nid,
                "source_name": "Newgrounds (object-show)",
                "text": f"Новая анимация на Newgrounds (тег object-show): {html.unescape(title)}"[:1200],
                "image": "",
                "url": href,
                "region_hint": "en",
            }
        )
        if len(news) >= 5:
            break
    return news, ""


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
        ms_vids, ms_news, ms_err = _scout_mastodon_tags(seen_videos, seen_news)
        for v in ms_vids:
            all_videos.setdefault(v["id"], v)
        all_news.extend(ms_news)
        stats["mastodon_tags"] = {"videos": len(ms_vids), "news": len(ms_news), "error": ms_err}
    except Exception as exc:
        stats["mastodon_tags"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    try:
        wk_news, wk_err = _scout_fandom_wiki_rc(seen_news)
        all_news.extend(wk_news)
        stats["fandom_wiki"] = {"videos": 0, "news": len(wk_news), "error": wk_err}
    except Exception as exc:
        stats["fandom_wiki"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    try:
        itch_news, itch_err = _scout_itch_rss(seen_news)
        all_news.extend(itch_news)
        stats["itch_rss"] = {"videos": 0, "news": len(itch_news), "error": itch_err}
    except Exception as exc:
        stats["itch_rss"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    try:
        ng_news, ng_err = _scout_newgrounds(seen_news)
        all_news.extend(ng_news)
        stats["newgrounds"] = {"videos": 0, "news": len(ng_news), "error": ng_err}
    except Exception as exc:
        stats["newgrounds"] = {"videos": 0, "news": 0, "error": str(exc)[:120]}

    return list(all_videos.values()), all_news[:15], stats
