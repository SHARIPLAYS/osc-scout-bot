import argparse
import html
import json
import os
import re
import shutil
import statistics
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

import requests
from google import genai
from google.genai import types
from pydantic import BaseModel

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None

# --- КОНФИГУРАЦИЯ ---
TG_TOKEN = os.environ.get("TG_TOKEN", "").strip()
TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "").strip()
TG_THREAD_ID = os.environ.get("TG_THREAD_ID", "").strip()
YT_API_KEY = os.environ.get("YT_API_KEY", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

WATCH_EMOJI_ID = "5341668817653226478"
TG_SECOND_CHAT_ID = os.environ.get("TG_SECOND_CHAT_ID", "").strip()
TG_SECOND_THREAD_ID = os.environ.get("TG_SECOND_THREAD_ID", "").strip()

SECOND_FOOTER_EMOJI_ID = "5416079628567598018"
SECOND_FOOTER_URL = "https://t.me/bedaroscnews"
SECOND_FOOTER_TEXT = "BEDAR NEWS ▷ Подписаться!"
SECOND_LINK_LABEL = "!!!Ссылка!!!"

CATEGORY_EMOJIS = {
    "эпизод": "🎬",
    "мини-эпизод": "🎞",
    "пилот": "🚀",
    "трейлер": "🔥",
    "интро": "🎵",
    "кемп": "🏕",
    "релиз": "📢",
    "драма": "⚡",
    "производство": "🛠",
    "ивент": "🎉",
    "мета": "📡",
    "тренд": "📈",
    "премьера": "⏰",
    "новость": "📰",
    "другое": "✨",
}
GEMINI_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-4-hydrogen",
)
GEMINI_TIMEOUT_MS = 30_000
GEMINI_MAX_CONSECUTIVE_FAILS = 4
GEMINI_CONSECUTIVE_FAILS = 0

STATE_FILE = Path("seen_videos.json")
CHANNELS_FILE = Path("channels.json")
TG_CHANNELS_FILE = Path("telegram_channels.json")

DISCORD_BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
DISCORD_CHANNEL_IDS = [
    cid.strip()
    for cid in os.environ.get("DISCORD_CHANNEL_ID", "").split(",")
    if cid.strip()
]

MSK_TZ = timezone(timedelta(hours=3))
MAX_VIDEO_AGE_HOURS = 48
MAX_TG_POST_AGE_HOURS = 24
MAX_TG_BATCH_POSTS = 45
LONG_POST_MIN_CHARS = 600
VIEW_ANOMALY_MULTIPLIER = 2.2
VIEW_ANOMALY_MIN_VIEWS = 100
ECHO_MIN_CHANNELS = 2
CANDIDATE_NOTIFY_THRESHOLD = 2

MIN_DURATION_SECONDS = 62
CLIP_MIN_VIDEO_SECONDS = 65
CLIP_DURATION_SECONDS = 12
MAX_CLIPS_PER_RUN = 3
MAX_COMMENTS_FETCH = 35

AI_VIDEO_CONFIDENCE = 72
AI_NEWS_CONFIDENCE = 78
RSS_REJECT_CONFIDENCE = 65
MAX_SEEN_HISTORY = 5000
DAILY_AUDIT_INTERVAL_HOURS = 24
POPULAR_WINDOW_DAYS = 7
POPULAR_MIN_VIEWS = 1500
POPULAR_QUERIES_PER_RUN = 2

MAX_VIDEO_AI_EVALS_PER_RUN = 30
MAX_OTHER_NEWS_PER_RUN = 15
RUN_BUDGET_SECONDS = {
    "rss": 240,
    "telegram": 300,
    "search": 540,
}
SOURCE_PRIORITY = {
    "rss": 0,
    "telegram": 1,
    "discord": 2,
    "popular": 3,
    "search": 4,
}

POPULAR_QUERIES: list[tuple[str, str]] = [
    ("en", "object show"),
    ("en", "object show episode"),
    ("en", "#objectshow"),
    ("ru", "обжект шоу"),
    ("ru", "обджект шоу"),
    ("ru", "обжект шоу серия"),
]

SEARCH_BATCHES: list[list[tuple[str, str]]] = [
    [
        ("ru", "обджект шоу 1 серия"),
        ("ru", "обжект шоу 1 серия"),
        ("ru", "обджект шоу эпизод"),
        ("ru", "обжект шоу эпизод"),
        ("en", "object show episode 1"),
        ("en", "object show pilot"),
        ("en", "#objectshow episode"),
        ("en", "#osc episode"),
    ],
    [
        ("ru", "обджект шоу трейлер"),
        ("ru", "обжект шоу трейлер"),
        ("ru", "обжект шоу пилот"),
        ("ru", "#обджектшоу"),
        ("ru", "#обжектшоу"),
        ("en", "object show trailer"),
        ("en", "object show teaser"),
        ("en", "new object show 2026"),
    ],
    [
        ("ru", "#руош"),
        ("ru", "ош 1 серия"),
        ("ru", "обджект шоу кемп набор"),
        ("ru", "обджект шоу ребут"),
        ("en", "object show episode 2"),
        ("en", "object show reboot"),
        ("en", "object camp sign ups"),
        ("en", "bfdi reanimated OR object show news"),
    ],
]

STOP_WORDS = (
    "edit", "эдит", "gacha", "гача", "roblox", "роблокс",
    "minecraft", "майнкрафт", "reaction", "реакция", "tier list",
    "тир лист", "compilation", "компиляция", "tiktok", "тикток",
    "ranking", "speedpaint", "спидпеинт", "ai cover", "ии кавер",
    "fnf", "friday night funkin", "sprunki", "спрунки",
    "gorilla tag", "горилла таг", "vrchat", "fortnite", "фортнайт",
    "brawl stars", "geometry dash", "among us", "poppy playtime",
    "shorts", "шортс",
)

TG_NEWS_TRIGGERS = (
    "сери", "эпизод", "трейлер", "тизер", "пилот", "интро",
    "анонс", "релиз", "премьер", "ребут", "перезапуск", "вышел",
    "вышла", "выйдет", "кемп", "набор в", "кастинг", "озвуч",
    "закрыт", "закрыва", "заморож", "отмен", "перенос", "перенес",
    "сезон", "кадр", "скриншот", "спойлер", "сценари", "анимац",
    "разоблач", "док на", "извинен", "взлома", "забани", "переезд",
    "сходк", "фестивал", "реэнимейт", "коллаб", "фан-игр",
    "episode", "trailer", "teaser", "pilot", "premiere", "reboot",
    "release", "hiatus", "cancel", "drama", "document",
)

TG_MARKER_DOMAINS = (
    "docs.google.com",
    "telegra.ph",
    "carrd.co",
    "forms.gle",
    "boosty.to",
    "itch.io",
)

TG_SPAM_PHRASES = (
    "вп ", "взаимный пиар", "коммишк", "комишк", "прайс",
    "адопт", "аукцион", "розыгрыш", "спокойной ночи", "доброе утро",
)

ATOM_NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}

YOUTUBE_URL_RE = re.compile(
    r"https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch\?[^\s\"'<>]*v=|live/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)
TIMESTAMP_RE = re.compile(r"\b(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\b")
BG_IMG_RE = re.compile(r"background-image:\s*url\(['\"]?(https?://[^'\")\s]+)['\"]?\)")
TG_POST_LINK_RE = re.compile(r"https?://t\.me/([A-Za-z0-9_]{4,32})(?:/(\d+))?")
TG_MENTION_RE = re.compile(r"(?<![A-Za-z0-9_])@([A-Za-z][A-Za-z0-9_]{3,31})")

RU_MONTHS = (
    "", "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)


class VideoVerdict(BaseModel):
    is_object_show: bool
    region: Literal["ru", "en", "other"]
    category: Literal["эпизод", "мини-эпизод", "пилот", "трейлер", "интро", "кемп", "новость", "другое"]
    confidence: int
    emoji: str
    headline_ru: str
    underline_phrases: list[str]
    summary_ru: str


class NewsVerdict(BaseModel):
    is_important_news: bool
    region: Literal["ru", "en", "other"]
    confidence: int
    emoji: str
    headline_ru: str
    underline_phrases: list[str]
    summary_ru: str


class DigestNewsItem(BaseModel):
    post_indices: list[int]
    category: Literal["релиз", "драма", "производство", "ивент", "мета", "тренд"]
    confidence: int
    emoji: str
    headline_ru: str
    underline_phrases: list[str]
    summary_ru: str


class NewsDigest(BaseModel):
    items: list[DigestNewsItem]


# --- СОСТОЯНИЕ И КАНАЛЫ ---
def load_state() -> dict[str, Any]:
    default_state: dict[str, Any] = {
        "seen": [],
        "seen_news": [],
        "premieres": {},
        "playlists": {},
        "tg_candidates": {},
        "tg_candidates_notified": [],
        "recent_headlines": [],
        "search_batch": 0,
        "popular_idx": 0,
        "last_audit_ts": 0,
    }
    if not STATE_FILE.exists():
        return default_state
    raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    for k, v in default_state.items():
        raw.setdefault(k, v)
    return raw


def save_state(state: dict[str, Any]) -> None:
    state["seen"] = list(dict.fromkeys(state["seen"]))[-MAX_SEEN_HISTORY:]
    state["seen_news"] = list(dict.fromkeys(state["seen_news"]))[-MAX_SEEN_HISTORY:]
    state["tg_candidates_notified"] = list(dict.fromkeys(state["tg_candidates_notified"]))[-1000:]
    state["recent_headlines"] = list(dict.fromkeys(state.get("recent_headlines", [])))[-150:]
    STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def merge_state_files(local_path: Path) -> None:
    """Объединяет локальный снимок seen_videos.json с актуальной версией из ветки без потери ID."""
    remote = load_state()
    if not local_path.exists():
        save_state(remote)
        return
    local = json.loads(local_path.read_text(encoding="utf-8"))

    def _union(a: list[str], b: list[str]) -> list[str]:
        return list(dict.fromkeys(list(a) + list(b)))

    remote["seen"] = _union(remote.get("seen", []), local.get("seen", []))
    remote["seen_news"] = _union(remote.get("seen_news", []), local.get("seen_news", []))
    remote["tg_candidates_notified"] = _union(
        remote.get("tg_candidates_notified", []),
        local.get("tg_candidates_notified", []),
    )
    remote["recent_headlines"] = _union(
        remote.get("recent_headlines", []),
        local.get("recent_headlines", []),
    )[-150:]

    seen_set = set(remote["seen"])
    premieres = dict(remote.get("premieres", {}))
    for vid, meta in local.get("premieres", {}).items():
        if vid not in seen_set:
            premieres[vid] = meta
    for vid in list(premieres.keys()):
        if vid in seen_set:
            premieres.pop(vid, None)
    remote["premieres"] = premieres

    playlists = dict(remote.get("playlists", {}))
    playlists.update(local.get("playlists", {}))
    remote["playlists"] = playlists

    tg_cand = dict(remote.get("tg_candidates", {}))
    for target, fwds in local.get("tg_candidates", {}).items():
        cur = tg_cand.setdefault(target, [])
        cur_low = {x.lower() for x in cur}
        for f in fwds:
            if f.lower() not in cur_low:
                cur.append(f)
                cur_low.add(f.lower())
    remote["tg_candidates"] = tg_cand

    remote["last_audit_ts"] = max(int(remote.get("last_audit_ts", 0)), int(local.get("last_audit_ts", 0)))
    remote["search_batch"] = max(int(remote.get("search_batch", 0)), int(local.get("search_batch", 0)))
    remote["popular_idx"] = max(int(remote.get("popular_idx", 0)), int(local.get("popular_idx", 0)))

    save_state(remote)


def load_channels() -> dict[str, Any]:
    if not CHANNELS_FILE.exists():
        return {"ru": [], "en": [], "playlists": []}
    data = json.loads(CHANNELS_FILE.read_text(encoding="utf-8"))
    data.setdefault("ru", [])
    data.setdefault("en", [])
    data.setdefault("playlists", [])
    return data


def load_telegram_channels(channels_cfg: dict[str, Any]) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    if TG_CHANNELS_FILE.exists():
        raw = json.loads(TG_CHANNELS_FILE.read_text(encoding="utf-8"))
        items.extend(raw.get("telegram_channels", []))
    items.extend(channels_cfg.get("telegram_channels", []))

    deduped: list[dict[str, str]] = []
    seen_u: set[str] = set()
    for ch in items:
        u = ch.get("username", "").strip().lstrip("@")
        if not u or u.lower() in seen_u:
            continue
        seen_u.add(u.lower())
        deduped.append(
            {
                "name": ch.get("name", u).strip() or u,
                "username": u,
                "region": ch.get("region", "ru"),
            }
        )
    return deduped


def save_channels(cfg: dict[str, Any]) -> None:
    CHANNELS_FILE.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


# --- АВТОКОНВЕРТЕР YOUTUBE-ССЫЛОК В CHANNEL ID ---
def extract_video_id(value: str) -> str:
    value = value.strip()
    m = re.search(r"(?:v=|youtu\.be/|live/)([A-Za-z0-9_-]{11})", value)
    return m.group(1) if m else value


def resolve_channels(channels_cfg: dict[str, Any]) -> dict[str, Any]:
    if not YT_API_KEY:
        return channels_cfg

    changed = False
    pending_videos: list[tuple[str, dict, str]] = []
    for region in ("ru", "en"):
        for ch in channels_cfg.get(region, []):
            if not ch.get("id") and ch.get("video"):
                pending_videos.append((region, ch, extract_video_id(ch["video"])))

    if pending_videos:
        vid_map: dict[str, tuple[str, str]] = {}
        unique_vids = list({vid for _, _, vid in pending_videos})
        for i in range(0, len(unique_vids), 50):
            try:
                resp = requests.get(
                    "https://www.googleapis.com/youtube/v3/videos",
                    params={"part": "snippet", "id": ",".join(unique_vids[i : i + 50]), "key": YT_API_KEY},
                    timeout=12,
                )
            except requests.RequestException as exc:
                print(f"[WARN] resolve videos network error: {exc}", flush=True)
                continue
            if not resp.ok:
                continue
            for item in resp.json().get("items", []):
                sn = item.get("snippet", {})
                vid_map[item["id"]] = (sn.get("channelId", ""), sn.get("channelTitle", ""))

        for _, ch, vid in pending_videos:
            if vid in vid_map and vid_map[vid][0].startswith("UC"):
                cid, ctitle = vid_map[vid]
                show_name = ch.get("name", "").strip()
                ch["name"] = f"{ctitle} ({show_name})" if show_name else ctitle
                ch["id"] = cid
                ch.pop("video", None)
                changed = True

    for region in ("ru", "en"):
        for ch in channels_cfg.get(region, []):
            if not ch.get("id") and ch.get("handle"):
                handle = ch["handle"].strip().lstrip("@")
                try:
                    resp = requests.get(
                        "https://www.googleapis.com/youtube/v3/channels",
                        params={"part": "snippet", "forHandle": handle, "key": YT_API_KEY},
                        timeout=12,
                    )
                except requests.RequestException:
                    continue
                if resp.ok and resp.json().get("items"):
                    ch["id"] = resp.json()["items"][0]["id"]
                    ch.pop("handle", None)
                    changed = True

    if changed:
        for region in ("ru", "en"):
            deduped, seen_cids = [], set()
            for ch in channels_cfg.get(region, []):
                cid = ch.get("id", "").strip()
                if cid:
                    if cid in seen_cids:
                        continue
                    seen_cids.add(cid)
                deduped.append(ch)
            channels_cfg[region] = deduped
        save_channels(channels_cfg)
        print("[INFO] channels.json обновлён (resolve_channels).", flush=True)

    return channels_cfg


# --- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ---
def parse_iso_duration(iso_dur: str) -> int:
    match = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso_dur or "")
    if not match:
        return 0
    h, m, s = (int(x) if x else 0 for x in match.groups())
    return h * 3600 + m * 60 + s


def parse_tg_views(text: str) -> int:
    s = (text or "").strip().upper().replace(" ", "").replace(",", ".")
    if not s:
        return 0
    try:
        if s.endswith("K"):
            return int(float(s[:-1]) * 1000)
        if s.endswith("M"):
            return int(float(s[:-1]) * 1_000_000)
        return int(float(s))
    except ValueError:
        return 0


def format_duration(seconds: int) -> str:
    if seconds <= 0:
        return "неизвестно"
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def format_msk_time(iso_utc: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_utc.replace("Z", "+00:00")).astimezone(MSK_TZ)
        return f"{dt.day} {RU_MONTHS[dt.month]} в {dt:%H:%M} по МСК"
    except Exception:
        return iso_utc


def default_thumbnail(video_id: str) -> str:
    return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"


def get_best_thumbnail(video_id: str) -> str:
    maxres = f"https://i.ytimg.com/vi/{video_id}/maxresdefault.jpg"
    try:
        if requests.head(maxres, timeout=4).status_code == 200:
            return maxres
    except Exception:
        pass
    return default_thumbnail(video_id)


def _norm_tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-zа-яё0-9]{3,}", (text or "").lower()))


def is_duplicate_headline(state: dict, text: str, threshold: float = 0.65) -> bool:
    tokens = _norm_tokens(text)
    if len(tokens) < 2:
        return False
    for prev in state.get("recent_headlines", []):
        prev_tokens = _norm_tokens(prev)
        if not prev_tokens:
            continue
        overlap = len(tokens & prev_tokens) / max(len(tokens | prev_tokens), 1)
        if overlap >= threshold:
            return True
    return False


def remember_headline(state: dict, text: str) -> None:
    if not text:
        return
    hl = state.setdefault("recent_headlines", [])
    hl.append(text[:180])
    state["recent_headlines"] = hl[-150:]


def _build_stop_re() -> re.Pattern[str]:
    parts = []
    for w in STOP_WORDS:
        esc = re.escape(w)
        if re.search(r"[a-z]", w):
            parts.append(rf"(?<![a-z0-9]){esc}(?:e?s)?(?![a-z0-9])")
        else:
            parts.append(rf"(?<![а-яё0-9]){esc}")
    return re.compile("|".join(parts), re.IGNORECASE)


STOP_RE = _build_stop_re()


def has_stop_word(title: str) -> bool:
    return bool(STOP_RE.search(title or ""))


def is_short_or_junk(video: dict) -> bool:
    """Жёсткая отсечка любых YouTube Shorts (по URL, тегам и длительности <= 61с)."""
    url = (video.get("url") or "").lower()
    if "/shorts/" in url:
        return True
    title_and_desc = f"{video.get('title', '')} {video.get('description', '')[:400]}".lower()
    if "#shorts" in title_and_desc or "#short" in title_and_desc or "youtube shorts" in title_and_desc:
        return True
    if video.get("_is_vertical_short"):
        return True
    if video.get("live_status") in ("upcoming", "live"):
        return False
    dur = video.get("duration", 0)
    if dur > 0 and dur < MIN_DURATION_SECONDS:
        return True
    return False


def is_too_old_video(video: dict) -> bool:
    """Отсекает архивные ролики старше окна поиска."""
    if video.get("live_status") in ("upcoming", "live"):
        return False
    pub_str = video.get("published_at", "")
    if not pub_str:
        return False
    try:
        pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
    except ValueError:
        return False
    max_hours = POPULAR_WINDOW_DAYS * 24 if video.get("source") == "popular" else MAX_VIDEO_AGE_HOURS
    return (datetime.now(timezone.utc) - pub_dt) > timedelta(hours=max_hours)


def fetch_video_details(video_ids: list[str]) -> dict[str, dict]:
    if not YT_API_KEY or not video_ids:
        return {}

    details: dict[str, dict] = {}
    unique_ids = list(dict.fromkeys(video_ids))
    for i in range(0, len(unique_ids), 50):
        chunk = unique_ids[i : i + 50]
        try:
            resp = requests.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={
                    "part": "contentDetails,snippet,statistics,liveStreamingDetails",
                    "id": ",".join(chunk),
                    "key": YT_API_KEY,
                },
                timeout=12,
            )
        except requests.RequestException as exc:
            print(f"[WARN] videos.list network error: {exc}", flush=True)
            continue
        if not resp.ok:
            print(f"[WARN] videos.list error: {resp.status_code} {resp.text[:200]}", flush=True)
            continue
        for item in resp.json().get("items", []):
            vid = item["id"]
            sn = item.get("snippet", {})
            live_details = item.get("liveStreamingDetails", {})
            details[vid] = {
                "title": html.unescape(sn.get("title", "")),
                "channel": html.unescape(sn.get("channelTitle", "")),
                "channel_id": sn.get("channelId", ""),
                "description": sn.get("description", ""),
                "published_at": sn.get("publishedAt", ""),
                "live_status": sn.get("liveBroadcastContent", "none"),
                "scheduled_start": live_details.get("scheduledStartTime", ""),
                "duration": parse_iso_duration(item.get("contentDetails", {}).get("duration", "")),
                "views": int(item.get("statistics", {}).get("viewCount", 0)),
                "comment_count": int(item.get("statistics", {}).get("commentCount", 0)),
            }
    return details


# --- КОММЕНТАРИИ YOUTUBE И ВЫРЕЗКА ИНТЕРЕСНОГО МОМЕНТА ---
def _clean_comment_text(raw_html: str) -> str:
    txt = re.sub(r"<br\s*/?>", " ", raw_html or "", flags=re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = html.unescape(txt)
    txt = re.sub(r"[\r\n\t<>{}`\[\]]+", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def fetch_top_comments(video_id: str, limit: int = MAX_COMMENTS_FETCH) -> list[dict[str, Any]]:
    """Забирает топ-комментарии к видео одним запросом (без бесконечной пагинации)."""
    if not YT_API_KEY:
        return []
    params: dict[str, Any] = {
        "part": "snippet",
        "videoId": video_id,
        "order": "relevance",
        "textFormat": "html",
        "maxResults": min(50, max(limit, 35)),
        "key": YT_API_KEY,
    }
    try:
        resp = requests.get(
            "https://www.googleapis.com/youtube/v3/commentThreads",
            params=params,
            timeout=10,
        )
    except requests.RequestException:
        return []
    if not resp.ok:
        return []

    comments: list[dict[str, Any]] = []
    for item in resp.json().get("items", []):
        top = item.get("snippet", {}).get("topLevelComment", {}).get("snippet", {})
        clean = _clean_comment_text(top.get("textDisplay", ""))
        if not clean or len(clean) < 2:
            continue
        comments.append(
            {
                "text": clean[:240],
                "likes": int(top.get("likeCount", 0) or 0),
            }
        )

    comments.sort(key=lambda x: x["likes"], reverse=True)
    return comments[:limit]


def extract_comment_timestamp(comments: list[dict[str, Any]], duration: int) -> int | None:
    """Находит примерный интересный таймкод из комментариев в безопасной зоне хронометража."""
    if duration < CLIP_MIN_VIDEO_SECONDS:
        return None
    max_safe_sec = max(25, int(duration * 0.80))
    best_ts: int | None = None
    best_score = -1

    for c in comments:
        for m in TIMESTAMP_RE.finditer(c["text"]):
            h_s, m_s, s_s = m.groups()
            sec = (int(h_s) * 3600 if h_s else 0) + int(m_s) * 60 + int(s_s)
            if 8 <= sec <= max_safe_sec:
                score = c["likes"] + 1
                if score > best_score:
                    best_score = score
                    best_ts = sec
    return best_ts


_YTDLP_CLIENT_ARGS: list[list[str]] = [
    ["--extractor-args", "youtube:player_client=android"],
    ["--extractor-args", "youtube:player_client=tv_embedded"],
]


def _inspect_video_meta_and_peak(
    video_url: str, duration: int, comments: list[dict[str, Any]]
) -> tuple[bool, int | None]:
    """Проверяет ориентацию ролика и ищет примерный интересный момент."""
    peak_sec: int | None = None
    is_vertical = False

    if shutil.which("yt-dlp") is not None:
        for client_args in _YTDLP_CLIENT_ARGS:
            try:
                proc = subprocess.run(
                    [
                        "yt-dlp",
                        *client_args,
                        "--dump-single-json",
                        "--no-warnings",
                        "--skip-download",
                        "--socket-timeout",
                        "8",
                        video_url,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=12,
                    check=False,
                )
                if proc.returncode != 0 or not proc.stdout.strip():
                    continue
                info = json.loads(proc.stdout)
                if not info.get("id"):
                    continue

                w = int(info.get("width") or 0)
                h = int(info.get("height") or 0)
                if w and h and h > w:
                    return True, None

                vid_dur = int(info.get("duration") or duration or 0)
                if vid_dur >= CLIP_MIN_VIDEO_SECONDS:
                    max_safe_sec = max(25, int(vid_dur * 0.82))
                    best_mid: int | None = None
                    best_val = -1.0
                    for seg in info.get("heatmap") or []:
                        val = float(seg.get("value", 0))
                        mid = int((float(seg.get("start_time", 0)) + float(seg.get("end_time", 0))) / 2)
                        if 10 <= mid <= max_safe_sec and val > best_val:
                            best_val = val
                            best_mid = mid
                    if best_mid is not None:
                        peak_sec = best_mid
                        print(f"[CLIP] Найден пик heatmap: {peak_sec}с", flush=True)
                break
            except subprocess.TimeoutExpired:
                print(f"[CLIP] Таймаут метаданных ({client_args})", flush=True)
            except Exception as exc:
                print(f"[CLIP] yt-dlp meta err ({client_args}): {exc}", flush=True)

    if peak_sec is None:
        peak_sec = extract_comment_timestamp(comments, duration)
        if peak_sec is not None:
            print(f"[CLIP] Найден таймкод в комментариях: {peak_sec}с", flush=True)

    if peak_sec is None and duration >= CLIP_MIN_VIDEO_SECONDS:
        peak_sec = max(12, min(int(duration * 0.25), int(duration * 0.75)))
        print(f"[CLIP] Выбран примерный момент по хронометражу: {peak_sec}с", flush=True)

    return is_vertical, peak_sec


def extract_interesting_clip(
    video: dict, comments: list[dict[str, Any]], work_dir: Path
) -> Path | None:
    """Вырезает 12-секундный фрагмент интересного момента в MP4 (H.264/AAC)."""
    if shutil.which("yt-dlp") is None or shutil.which("ffmpeg") is None:
        print(f"[CLIP] Нет yt-dlp или ffmpeg для {video['id']}", flush=True)
        return None
    if video.get("live_status") in ("upcoming", "live"):
        return None

    duration = int(video.get("duration") or 0)
    if duration < CLIP_MIN_VIDEO_SECONDS:
        return None

    url = video["url"]
    is_vertical, moment_sec = _inspect_video_meta_and_peak(url, duration, comments)
    if is_vertical:
        video["_is_vertical_short"] = True
        return None
    if moment_sec is None:
        return None

    start_sec = max(0, moment_sec - 3)
    end_sec = min(duration - 1, start_sec + CLIP_DURATION_SECONDS)
    if (end_sec - start_sec) < 4:
        return None

    out_path = work_dir / f"clip_{video['id']}.mp4"
    section = f"*{start_sec}-{end_sec}"

    for client_args in _YTDLP_CLIENT_ARGS:
        cmd1 = [
            "yt-dlp",
            *client_args,
            "--no-warnings",
            "--no-playlist",
            "--socket-timeout",
            "8",
            "-f",
            "bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/best[height<=480][ext=mp4]/best[height<=480]/best",
            "--download-sections",
            section,
            "--force-keyframes-at-cuts",
            "--merge-output-format",
            "mp4",
            "--postprocessor-args",
            "ffmpeg:-c:v libx264 -preset ultrafast -crf 28 -c:a aac -b:a 96k -movflags +faststart",
            "-o",
            str(out_path),
            url,
        ]
        try:
            proc = subprocess.run(cmd1, capture_output=True, text=True, timeout=25, check=False)
            if proc.returncode == 0 and out_path.exists() and 10_000 < out_path.stat().st_size < 45_000_000:
                print(f"[CLIP] Готово ({client_args}) {start_sec}-{end_sec}с", flush=True)
                return out_path
        except subprocess.TimeoutExpired:
            print(f"[CLIP] Таймаут резки ({video['id']}, {client_args})", flush=True)
        except Exception as exc:
            print(f"[CLIP] section cut err ({video['id']}): {exc}", flush=True)

    return None


# --- ИСТОЧНИК 1: ПАРАЛЛЕЛЬНЫЙ RSS-РАДАР ---
def _fetch_single_rss(region: str, ch: dict, cutoff: datetime, seen_set: set[str]) -> list[dict]:
    cid = ch.get("id", "").strip()
    if not cid.startswith("UC"):
        return []
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    try:
        resp = requests.get(url, timeout=8)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
    except Exception:
        return []

    found = []
    for entry in root.findall("atom:entry", ATOM_NS):
        vid = entry.findtext("yt:videoId", default="", namespaces=ATOM_NS)
        if not vid or vid in seen_set:
            continue
        link_el = entry.find("atom:link", ATOM_NS)
        entry_url = link_el.attrib.get("href", "") if link_el is not None else ""
        if "/shorts/" in entry_url.lower():
            continue
        pub_str = entry.findtext("atom:published", default="", namespaces=ATOM_NS)
        if pub_str:
            pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
            if pub_dt < cutoff:
                continue
        found.append(
            {
                "id": vid,
                "title": entry.findtext("atom:title", default="", namespaces=ATOM_NS),
                "channel": entry.findtext("atom:author/atom:name", default=ch["name"], namespaces=ATOM_NS),
                "channel_id": cid,
                "description": entry.findtext("media:group/media:description", default="", namespaces=ATOM_NS),
                "published_at": pub_str,
                "region_hint": region,
                "source": "rss",
                "thumbnail": default_thumbnail(vid),
                "url": f"https://www.youtube.com/watch?v={vid}",
            }
        )
    return found


def collect_rss_candidates(channels_cfg: dict, seen_set: set[str]) -> list[dict]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_VIDEO_AGE_HOURS)
    tasks = [
        (region, ch)
        for region in ("ru", "en")
        for ch in channels_cfg.get(region, [])
        if ch.get("id", "").startswith("UC")
    ]
    results: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = [pool.submit(_fetch_single_rss, r, ch, cutoff, seen_set) for r, ch in tasks]
        for fut in as_completed(futures):
            for v in fut.result():
                results[v["id"]] = v
    return list(results.values())


# --- ИСТОЧНИК 2: ПОИСК YOUTUBE API С РОТАЦИЕЙ КОРЗИН ---
def collect_search_candidates(state: dict, seen_set: set[str]) -> list[dict]:
    if not YT_API_KEY:
        return []

    raw_batch = int(state.get("search_batch", 0))
    batch_idx = raw_batch % len(SEARCH_BATCHES)
    queries = list(SEARCH_BATCHES[batch_idx])
    state["search_batch"] = raw_batch + 1
    print(f"[SEARCH] Корзина {batch_idx + 1}/{len(SEARCH_BATCHES)} ({len(queries)} запросов)", flush=True)

    published_after = (
        datetime.now(timezone.utc) - timedelta(hours=MAX_VIDEO_AGE_HOURS)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")

    found_by_id: dict[str, dict] = {}
    for region, query in queries:
        params = {
            "part": "snippet",
            "type": "video",
            "videoDuration": "medium",
            "order": "date",
            "maxResults": 10,
            "publishedAfter": published_after,
            "q": query,
            "key": YT_API_KEY,
        }
        if region == "ru":
            params["relevanceLanguage"] = "ru"

        try:
            resp = requests.get("https://www.googleapis.com/youtube/v3/search", params=params, timeout=12)
        except requests.RequestException as exc:
            print(f"[WARN] Search network error ({query}): {exc}", flush=True)
            continue
        if resp.status_code in (403, 429):
            print(f"[WARN] YouTube {resp.status_code} ({query}) - останавливаем API-поиск до следующего цикла.", flush=True)
            break
        if not resp.ok:
            print(f"[WARN] Search error ({query}): {resp.status_code}", flush=True)
            continue
        time.sleep(0.5)

        for item in resp.json().get("items", []):
            vid = item.get("id", {}).get("videoId")
            if not vid or vid in seen_set or vid in found_by_id:
                continue
            sn = item.get("snippet", {})
            title = html.unescape(sn.get("title", ""))
            desc = html.unescape(sn.get("description", ""))
            if has_stop_word(title) or "#shorts" in (title + " " + desc).lower():
                continue
            found_by_id[vid] = {
                "id": vid,
                "title": title,
                "channel": html.unescape(sn.get("channelTitle", "")),
                "channel_id": sn.get("channelId", ""),
                "description": desc,
                "published_at": sn.get("publishedAt", ""),
                "region_hint": region,
                "source": "search",
                "thumbnail": default_thumbnail(vid),
                "url": f"https://www.youtube.com/watch?v={vid}",
            }
    return list(found_by_id.values())


# --- ИСТОЧНИК 2б: ПОПУЛЯРНОЕ ЗА 7 ДНЕЙ ---
def collect_popular_candidates(state: dict, seen_set: set[str]) -> list[dict]:
    if not YT_API_KEY:
        return []
    raw_idx = int(state.get("popular_idx", 0))
    idx = raw_idx % len(POPULAR_QUERIES)
    picks = [POPULAR_QUERIES[(idx + i) % len(POPULAR_QUERIES)] for i in range(POPULAR_QUERIES_PER_RUN)]
    state["popular_idx"] = raw_idx + POPULAR_QUERIES_PER_RUN
    published_after = (
        datetime.now(timezone.utc) - timedelta(days=POPULAR_WINDOW_DAYS)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")

    found: dict[str, dict] = {}
    for region, query in picks:
        params = {
            "part": "snippet",
            "type": "video",
            "videoDuration": "medium",
            "order": "viewCount",
            "maxResults": 10,
            "publishedAfter": published_after,
            "q": query,
            "key": YT_API_KEY,
        }
        if region == "ru":
            params["relevanceLanguage"] = "ru"
        try:
            resp = requests.get("https://www.googleapis.com/youtube/v3/search", params=params, timeout=12)
        except requests.RequestException as exc:
            print(f"[WARN] Popular network error ({query}): {exc}", flush=True)
            continue
        if resp.status_code in (403, 429):
            print(f"[WARN] YouTube Popular {resp.status_code} ({query}) - пропускаем.", flush=True)
            break
        if not resp.ok:
            print(f"[WARN] Popular search error ({query}): {resp.status_code}", flush=True)
            continue
        time.sleep(0.5)
        for item in resp.json().get("items", []):
            vid = item.get("id", {}).get("videoId")
            if not vid or vid in seen_set or vid in found:
                continue
            sn = item.get("snippet", {})
            title = html.unescape(sn.get("title", ""))
            desc = html.unescape(sn.get("description", ""))
            if has_stop_word(title) or "#shorts" in (title + " " + desc).lower():
                continue
            found[vid] = {
                "id": vid,
                "title": title,
                "channel": html.unescape(sn.get("channelTitle", "")),
                "channel_id": sn.get("channelId", ""),
                "description": desc,
                "published_at": sn.get("publishedAt", ""),
                "region_hint": region,
                "source": "popular",
                "thumbnail": default_thumbnail(vid),
                "url": f"https://www.youtube.com/watch?v={vid}",
            }
    print(f"[POPULAR] Запросов: {len(picks)}, кандидатов: {len(found)}", flush=True)
    return list(found.values())


# --- ИСТОЧНИК 3: ПЛЕЙЛИСТЫ-АРХИВЫ КОМЬЮНИТИ ---
def collect_playlist_candidates(channels_cfg: dict, state: dict, seen_set: set[str]) -> list[dict]:
    if not YT_API_KEY:
        return []
    playlists = channels_cfg.get("playlists", [])
    if not playlists:
        return []

    pl_state = state.setdefault("playlists", {})
    for pl in playlists:
        pl_id = pl.get("id", "").strip()
        if not pl_id:
            continue
        try:
            meta_resp = requests.get(
                "https://www.googleapis.com/youtube/v3/playlists",
                params={"part": "contentDetails", "id": pl_id, "key": YT_API_KEY},
                timeout=10,
            )
        except requests.RequestException:
            continue
        if meta_resp.ok and meta_resp.json().get("items"):
            item_count = int(meta_resp.json()["items"][0]["contentDetails"].get("itemCount", 0))
            pl_state[pl_id] = {"count": item_count}
    return []


# --- ИСТОЧНИК 4: СУТОЧНЫЙ СТРАХОВОЧНЫЙ АУДИТ (UPLOADS UU...) ---
def _fetch_single_uploads_audit(region: str, ch: dict, cutoff: datetime, seen_set: set[str]) -> list[dict]:
    cid = ch.get("id", "").strip()
    if not cid.startswith("UC"):
        return []
    uploads_id = "UU" + cid[2:]
    try:
        resp = requests.get(
            "https://www.googleapis.com/youtube/v3/playlistItems",
            params={"part": "snippet", "playlistId": uploads_id, "maxResults": 5, "key": YT_API_KEY},
            timeout=8,
        )
    except requests.RequestException:
        return []
    if not resp.ok:
        return []

    out: list[dict] = []
    for item in resp.json().get("items", []):
        sn = item.get("snippet", {})
        vid = sn.get("resourceId", {}).get("videoId")
        if not vid or vid in seen_set:
            continue
        pub_str = sn.get("publishedAt", "")
        if pub_str:
            try:
                pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                if pub_dt < cutoff:
                    continue
            except ValueError:
                pass
        out.append(
            {
                "id": vid,
                "title": html.unescape(sn.get("title", "")),
                "channel": html.unescape(sn.get("channelTitle", ch["name"])),
                "channel_id": cid,
                "description": sn.get("description", ""),
                "published_at": pub_str,
                "region_hint": region,
                "source": "rss",
                "thumbnail": default_thumbnail(vid),
                "url": f"https://www.youtube.com/watch?v={vid}",
            }
        )
    return out


def collect_daily_audit_candidates(channels_cfg: dict, state: dict, seen_set: set[str]) -> list[dict]:
    now_ts = int(time.time())
    if not YT_API_KEY or (now_ts - state.get("last_audit_ts", 0)) < DAILY_AUDIT_INTERVAL_HOURS * 3600:
        return []

    print("[AUDIT] Запуск суточной страховочной проверки uploads-плейлистов...", flush=True)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=72)
    tasks = [
        (region, ch)
        for region in ("ru", "en")
        for ch in channels_cfg.get(region, [])
        if ch.get("id", "").startswith("UC")
    ][:120]

    found: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(_fetch_single_uploads_audit, r, ch, cutoff, seen_set) for r, ch in tasks]
        for fut in as_completed(futures):
            for v in fut.result():
                found.setdefault(v["id"], v)

    state["last_audit_ts"] = now_ts
    print(f"[AUDIT] Проверено каналов: {len(tasks)}, донайдено видео: {len(found)}", flush=True)
    return list(found.values())


# --- ИСТОЧНИК 5: TELEGRAM-КАНАЛЫ ---
def _fetch_single_tg_channel(
    ch: dict[str, str], cutoff: datetime, seen_videos: set[str], seen_news: set[str]
) -> tuple[list[dict], list[dict], list[tuple[str, str]]]:
    username = ch["username"]
    url = f"https://t.me/s/{username}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
    }
    try:
        resp = requests.get(url, headers=headers, timeout=8)
        if not resp.ok or "tgme_widget_message" not in resp.text:
            return [], [], []
    except requests.RequestException:
        return [], [], []

    soup = BeautifulSoup(resp.text, "html.parser")
    msg_nodes = soup.select(".tgme_widget_message")

    recent_views: list[int] = []
    for m in msg_nodes[-12:]:
        v_el = m.select_one(".tgme_widget_message_views")
        if v_el:
            v_num = parse_tg_views(v_el.get_text(strip=True))
            if v_num > 0:
                recent_views.append(v_num)
    median_views = statistics.median(recent_views) if len(recent_views) >= 4 else 0

    videos: list[dict] = []
    raw_posts: list[dict] = []
    forwarded_sources: list[tuple[str, str]] = []

    for msg in msg_nodes:
        data_post = msg.get("data-post", "").strip()
        if not data_post:
            continue
        nid = f"tg:{data_post}"
        if nid in seen_news:
            continue

        time_el = msg.select_one("time[datetime]")
        if not time_el or not time_el.get("datetime"):
            continue
        try:
            pub_dt = datetime.fromisoformat(time_el["datetime"].replace("Z", "+00:00"))
        except ValueError:
            continue
        if pub_dt < cutoff:
            continue

        text_el = msg.select_one(".tgme_widget_message_text")
        text = text_el.get_text("\n", strip=True) if text_el else ""
        if SECOND_FOOTER_TEXT.lower() in text.lower():
            continue
        hrefs = [a.get("href", "") for a in msg.select("a[href]")]
        hrefs_str = " ".join(hrefs)
        post_url = f"https://t.me/{data_post}"

        fwd_el = msg.select_one(".tgme_widget_message_forwarded_from_name")
        fwd_target = ""
        if fwd_el:
            fwd_href = fwd_el.get("href", "")
            m_fwd = TG_POST_LINK_RE.search(fwd_href)
            if m_fwd:
                fwd_user = m_fwd.group(1)
                fwd_post_id = m_fwd.group(2)
                fwd_target = f"{fwd_user.lower()}/{fwd_post_id}" if fwd_post_id else fwd_user.lower()
                if fwd_user.lower() != username.lower():
                    forwarded_sources.append((fwd_user, username))

        yt_m = YOUTUBE_URL_RE.search(text + " " + hrefs_str)
        if yt_m:
            vid = yt_m.group(1)
            if vid not in seen_videos:
                videos.append(
                    {
                        "id": vid,
                        "title": text.splitlines()[0][:120] if text else ch["name"],
                        "channel": ch["name"],
                        "channel_id": "",
                        "description": text[:800],
                        "published_at": pub_dt.isoformat(),
                        "region_hint": ch.get("region", "ru"),
                        "source": "telegram",
                        "thumbnail": default_thumbnail(vid),
                        "url": f"https://www.youtube.com/watch?v={vid}",
                        "tg_nid": nid,
                    }
                )
            continue

        low_text = text.lower()
        if any(spam in low_text for spam in TG_SPAM_PHRASES):
            continue

        v_el = msg.select_one(".tgme_widget_message_views")
        views = parse_tg_views(v_el.get_text(strip=True)) if v_el else 0

        signals: list[str] = []
        marker_hits = [d for d in TG_MARKER_DOMAINS if d in (low_text + " " + hrefs_str.lower())]
        if marker_hits:
            signals.append(f"ссылка:{','.join(marker_hits)}")
        if median_views > 0 and views >= VIEW_ANOMALY_MIN_VIEWS and views >= median_views * VIEW_ANOMALY_MULTIPLIER:
            ratio = round(views / median_views, 1)
            signals.append(f"аномалия_просмотров:{ratio}x")
        if len(text) >= LONG_POST_MIN_CHARS:
            signals.append("длинный_пост")
        if len(text) >= 25 and any(trig in low_text for trig in TG_NEWS_TRIGGERS):
            signals.append("ключевые_слова")

        mentions = [
            m.lower()
            for m in TG_MENTION_RE.findall(text)
            if m.lower() != username.lower()
        ]

        image_url = ""
        photo_el = msg.select_one(".tgme_widget_message_photo_wrap")
        if photo_el and photo_el.get("style"):
            m_img = BG_IMG_RE.search(photo_el["style"])
            if m_img:
                image_url = m_img.group(1)

        if not text and not image_url:
            continue

        raw_posts.append(
            {
                "id": nid,
                "channel_username": username,
                "source_name": f"{ch['name']} (@{username})",
                "text": text[:1200],
                "image": image_url,
                "url": post_url,
                "views": views,
                "signals": signals,
                "fwd_target": fwd_target,
                "mentions": mentions,
                "published_ts": pub_dt.timestamp(),
            }
        )

    return videos, raw_posts, forwarded_sources


def collect_telegram_channels(
    channels_cfg: dict, state: dict, seen_videos: set[str], seen_news: set[str]
) -> tuple[list[dict], list[dict], list[str]]:
    if BeautifulSoup is None:
        print("[WARN] beautifulsoup4 не установлен - добавьте его в requirements.txt.", flush=True)
        return [], [], []

    tg_channels = load_telegram_channels(channels_cfg)
    if not tg_channels:
        return [], [], []

    known_usernames = {ch["username"].lower() for ch in tg_channels}
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_TG_POST_AGE_HOURS)
    video_map: dict[str, dict] = {}
    all_raw_posts: list[dict] = []
    all_forwards: list[tuple[str, str]] = []

    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = [
            pool.submit(_fetch_single_tg_channel, ch, cutoff, seen_videos, seen_news)
            for ch in tg_channels
        ]
        for fut in as_completed(futures):
            vids, posts, fwds = fut.result()
            for v in vids:
                video_map.setdefault(v["id"], v)
            all_raw_posts.extend(posts)
            all_forwards.extend(fwds)

    fwd_channels: dict[str, set[str]] = defaultdict(set)
    mention_channels: dict[str, set[str]] = defaultdict(set)
    for p in all_raw_posts:
        src = p["channel_username"].lower()
        if p["fwd_target"]:
            fwd_channels[p["fwd_target"]].add(src)
        for m in p["mentions"]:
            mention_channels[m].add(src)

    candidates: list[dict] = []
    for p in all_raw_posts:
        if p["fwd_target"] and len(fwd_channels[p["fwd_target"]]) >= ECHO_MIN_CHANNELS:
            p["signals"].append(f"ЭХО_репост:{len(fwd_channels[p['fwd_target']])}_каналов")
        for m in p["mentions"]:
            if len(mention_channels[m]) >= ECHO_MIN_CHANNELS:
                p["signals"].append(f"ЭХО_упоминание:@{m}({len(mention_channels[m])})")
                break

        if p["signals"]:
            candidates.append(p)

    def _priority(p: dict) -> tuple[int, float]:
        s = " ".join(p["signals"])
        score = 0
        if "ЭХО_" in s:
            score += 4
        if "ссылка:" in s:
            score += 3
        if "аномалия_просмотров:" in s:
            score += 2
        if "длинный_пост" in s:
            score += 1
        return (score, p.get("published_ts", 0))

    candidates.sort(key=_priority, reverse=True)
    selected = candidates[:MAX_TG_BATCH_POSTS]

    tg_cand_state: dict[str, list[str]] = state.setdefault("tg_candidates", {})
    notified_set = set(state.setdefault("tg_candidates_notified", []))
    new_channel_suggestions: list[str] = []

    for target_u, forwarder_u in all_forwards:
        tl = target_u.lower()
        if tl in known_usernames or tl in notified_set or tl.endswith("bot"):
            continue
        fwd_list = tg_cand_state.setdefault(target_u, [])
        if forwarder_u.lower() not in [x.lower() for x in fwd_list]:
            fwd_list.append(forwarder_u)
        if len(fwd_list) >= CANDIDATE_NOTIFY_THRESHOLD:
            new_channel_suggestions.append(target_u)
            notified_set.add(tl)
            state["tg_candidates_notified"].append(tl)

    print(
        f"[TG] Каналов: {len(tg_channels)} | YouTube: {len(video_map)} | "
        f"В планёрку: {len(selected)} (из {len(candidates)} с сигналами / {len(all_raw_posts)} свежих)",
        flush=True,
    )
    return list(video_map.values()), selected, new_channel_suggestions


# --- ИСТОЧНИК 6: ВКЛАДКА «ЗАПИСИ» YOUTUBE ---
def _extract_yt_initial_data(html_text: str) -> dict | None:
    for marker in ("var ytInitialData = ", "ytInitialData = "):
        idx = html_text.find(marker)
        if idx != -1:
            start = html_text.find("{", idx)
            if start != -1:
                try:
                    obj, _ = json.JSONDecoder().raw_decode(html_text[start:])
                    return obj
                except Exception:
                    return None
    return None


def _iter_dict_by_key(obj: Any, target_key: str):
    if isinstance(obj, dict):
        if target_key in obj:
            yield obj[target_key]
        for v in obj.values():
            yield from _iter_dict_by_key(v, target_key)
    elif isinstance(obj, list):
        for item in obj:
            yield from _iter_dict_by_key(item, target_key)


def _is_fresh_yt_post(time_label: str) -> bool:
    low = time_label.lower()
    fresh_tokens = ("сек", "мин", "час", "sec", "min", "hour", "1 д", "1 day")
    return any(tok in low for tok in fresh_tokens)


def _fetch_single_community_posts(
    region: str, ch: dict, seen_videos: set[str], seen_news: set[str]
) -> tuple[list[dict], list[dict]]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
        "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
        "Cookie": "CONSENT=YES+cb.20260101-01-p0.en+FX+111",
    }
    cid = ch["id"]
    try:
        resp = requests.get(f"https://www.youtube.com/channel/{cid}/posts", headers=headers, timeout=8)
        if not resp.ok:
            return [], []
        data = _extract_yt_initial_data(resp.text)
        if not data:
            return [], []
    except Exception:
        return [], []

    vids: list[dict] = []
    news: list[dict] = []
    for post in _iter_dict_by_key(data, "backstagePostRenderer"):
        post_id = post.get("postId", "")
        if not post_id:
            continue
        nid = f"ytpost:{post_id}"
        if nid in seen_news:
            continue

        time_runs = post.get("publishedTimeText", {}).get("runs", [])
        time_label = "".join(r.get("text", "") for r in time_runs)
        if time_label and not _is_fresh_yt_post(time_label):
            continue

        text_runs = post.get("contentText", {}).get("runs", [])
        text = "".join(r.get("text", "") for r in text_runs).strip()
        if not text:
            continue

        yt_m = YOUTUBE_URL_RE.search(text)
        if yt_m and yt_m.group(1) not in seen_videos:
            vid = yt_m.group(1)
            vids.append(
                {
                    "id": vid,
                    "title": text[:100],
                    "channel": ch["name"],
                    "channel_id": cid,
                    "description": text,
                    "region_hint": region,
                    "source": "rss",
                    "thumbnail": default_thumbnail(vid),
                    "url": f"https://www.youtube.com/watch?v={vid}",
                }
            )

        image_url = ""
        thumbs = (
            post.get("backstageAttachment", {})
            .get("backstageImageRenderer", {})
            .get("image", {})
            .get("thumbnails", [])
        )
        if thumbs:
            image_url = thumbs[-1].get("url", "")

        news.append(
            {
                "id": nid,
                "source_name": ch["name"],
                "text": text[:1200],
                "image": image_url,
                "url": f"https://www.youtube.com/post/{post_id}",
                "region_hint": region,
            }
        )
    return vids, news


def collect_youtube_community_posts(
    channels_cfg: dict, seen_videos: set[str], seen_news: set[str]
) -> tuple[list[dict], list[dict]]:
    targets = [
        (region, ch)
        for region in ("ru", "en")
        for ch in channels_cfg.get(region, [])
        if ch.get("community") and ch.get("id", "").startswith("UC")
    ][:25]
    if not targets:
        return [], []

    video_candidates: dict[str, dict] = {}
    news_candidates: list[dict] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [
            pool.submit(_fetch_single_community_posts, r, ch, seen_videos, seen_news)
            for r, ch in targets
        ]
        for fut in as_completed(futures):
            vids, news = fut.result()
            for v in vids:
                video_candidates.setdefault(v["id"], v)
            news_candidates.extend(news)

    return list(video_candidates.values()), news_candidates[:12]


# --- ИСТОЧНИК 7: DISCORD-КАНАЛЫ ---
def collect_discord_messages(
    seen_videos: set[str], seen_news: set[str]
) -> tuple[list[dict], list[dict]]:
    if not DISCORD_BOT_TOKEN or not DISCORD_CHANNEL_IDS:
        return [], []

    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_VIDEO_AGE_HOURS)
    headers = {
        "Authorization": f"Bot {DISCORD_BOT_TOKEN}",
        "User-Agent": "osc-scout-bot (https://github.com/SHARIPLAYS/osc-scout-bot, 1.0)",
    }

    video_candidates: dict[str, dict] = {}
    news_candidates: list[dict] = []

    for channel_id in DISCORD_CHANNEL_IDS:
        url = f"https://discord.com/api/v10/channels/{channel_id}/messages"
        try:
            resp = requests.get(url, headers=headers, params={"limit": 30}, timeout=10)
            if not resp.ok:
                print(f"[WARN] Discord API ({channel_id}): {resp.status_code} {resp.text[:150]}", flush=True)
                continue
            messages = resp.json()
        except Exception as exc:
            print(f"[WARN] Discord network error ({channel_id}): {exc}", flush=True)
            continue

        for msg in messages:
            msg_id = str(msg.get("id", ""))
            nid = f"discord:{msg_id}"
            if not msg_id or nid in seen_news:
                continue
            if msg.get("type", 0) not in (0, 19):
                continue

            ts_str = msg.get("timestamp", "")
            if ts_str:
                try:
                    pub_dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                    if pub_dt < cutoff:
                        continue
                except ValueError:
                    pass

            author_name = (msg.get("author") or {}).get("username", "Discord")
            parts: list[str] = []
            if msg.get("content"):
                parts.append(msg["content"].strip())

            image_url = ""
            embed_urls: list[str] = []

            for att in msg.get("attachments") or []:
                if not image_url and (att.get("content_type") or "").startswith("image/"):
                    image_url = att.get("url", "")

            for emb in msg.get("embeds") or []:
                if emb.get("url"):
                    embed_urls.append(emb["url"])
                if emb.get("title"):
                    parts.append(emb["title"].strip())
                if emb.get("description"):
                    parts.append(emb["description"].strip())
                if not image_url:
                    image_url = (emb.get("image") or {}).get("url") or (emb.get("thumbnail") or {}).get("url") or ""

            full_text = "\n".join(p for p in parts if p).strip()
            search_blob = full_text + " " + " ".join(embed_urls)

            yt_m = YOUTUBE_URL_RE.search(search_blob)
            if yt_m:
                vid = yt_m.group(1)
                if vid not in seen_videos and vid not in video_candidates:
                    video_candidates[vid] = {
                        "id": vid,
                        "title": full_text.splitlines()[0][:120] if full_text else author_name,
                        "channel": author_name,
                        "channel_id": "",
                        "description": full_text[:800],
                        "published_at": ts_str,
                        "region_hint": "en",
                        "source": "discord",
                        "thumbnail": default_thumbnail(vid),
                        "url": f"https://www.youtube.com/watch?v={vid}",
                        "tg_nid": nid,
                    }
                continue

            if not full_text:
                continue

            link_m = re.search(r"https?://[^\s<>)\"']+", search_blob)
            post_url = link_m.group(0) if link_m else f"https://discord.com/channels/@me/{channel_id}/{msg_id}"

            news_candidates.append(
                {
                    "id": nid,
                    "source_name": f"Discord ({author_name})",
                    "text": full_text[:1200],
                    "image": image_url,
                    "url": post_url,
                    "region_hint": "en",
                }
            )

    print(
        f"[DISCORD] Каналов: {len(DISCORD_CHANNEL_IDS)} | YouTube: {len(video_candidates)} | Новостей: {len(news_candidates)}",
        flush=True,
    )
    return list(video_candidates.values()), news_candidates[:12]


# --- ИИ-ФИЛЬТРЫ GEMINI ---
def _create_gemini_client() -> genai.Client | None:
    if not GEMINI_API_KEY:
        return None
    try:
        return genai.Client(
            api_key=GEMINI_API_KEY,
            http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS),
        )
    except Exception:
        return genai.Client(api_key=GEMINI_API_KEY)


def _gemini_structured_call(client: genai.Client, contents: list, schema: type[BaseModel]) -> Any:
    global GEMINI_CONSECUTIVE_FAILS
    if GEMINI_CONSECUTIVE_FAILS >= GEMINI_MAX_CONSECUTIVE_FAILS:
        return None

    for model_name in GEMINI_MODELS:
        for attempt in range(1, 3):
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=schema,
                    ),
                )
                GEMINI_CONSECUTIVE_FAILS = 0
                return schema.model_validate_json(resp.text)
            except Exception as exc:
                err_str = str(exc)
                print(f"[WARN] Gemini ({model_name}, попытка {attempt}): {err_str[:160]}", flush=True)
                if any(code in err_str for code in ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED")):
                    time.sleep(2 * attempt)
                    continue
                break

    GEMINI_CONSECUTIVE_FAILS += 1
    if GEMINI_CONSECUTIVE_FAILS >= GEMINI_MAX_CONSECUTIVE_FAILS:
        print("[WARN] Gemini недоступен несколько раз подряд - пропускаем остальные AI-запросы в этом цикле.", flush=True)
    return None


def evaluate_video_with_gemini(
    client: genai.Client, video: dict, comments: list[dict[str, Any]] | None = None
) -> VideoVerdict | None:
    comments_block = ""
    if comments:
        formatted_comments = "\n".join(
            f"- [{c['likes']}👍] {c['text']}" for c in comments[:35]
        )
        comments_block = (
            "\n\nКомментарии под видео (используй как дополнительный контекст к описанию шоу, "
            "но НЕ своди весь текст к отзывам зрителей и КАТЕГОРИЧЕСКИ НЕ спойлери победителей, "
            "выбывших или финал):\n"
            f"{formatted_comments}"
        )

    prompt = (
        "Ты - редактор новостного Telegram-канала об обжект-шоу (Object Shows / OSC / РУОШ, "
        "в стиле BFDI, Inanimate Insanity, TDOS, ИНМТ, CFMOT). "
        "Оцени видео по названию, описанию, обложке и комментариям.\n\n"
        "is_object_show = true:\n"
        "- Полноценный эпизод, мини-эпизод, пилот, ребут, трейлер, тизер, интро, анонс кемпа или "
        "официальный новостной ролик об обжект-шоу.\n\n"
        "is_object_show = false:\n"
        "- Любые Shorts / вертикальные видео, старые подборки, фан-эдиты, нарезки, мемы, реакции, "
        "летсплеи (Roblox/Minecraft), Gacha, тир-листы, компиляции, FNF/Sprunki.\n\n"
        "Правила для summary_ru:\n"
        "- Пиши в первую очередь о САМОМ ШОУ И ВЫПУСКЕ: что это за проект, какой сезон/эпизод, "
        "какие у него стиль, сеттинг, юмор или особенности. Комментарии используй только как дополнение "
        "к описанию шоу, не пиши шаблонные «Зрители в восторге» и не спойлери сюжет/голосование.\n"
        "- emoji: один стандартный Unicode-эмодзи, лучше всего подходящий к контексту поста (например 🎬, 🔥, ⚡, 🎵, 🏆, 🚨, 📢).\n"
        "- headline_ru: короткий живой заголовок в обычном регистре (не капсом; капс допустим только для аббревиатур вроде BFDI, ИНМТ, TDOS).\n"
        "- underline_phrases: 1-2 самых важных слова или коротких словосочетания ТОЧНО из headline_ru, которые стоит подчеркнуть для акцента.\n"
        "- confidence: твоя уверенность (0-100) в значении is_object_show.\n\n"
        f"Название: {video['title']}\n"
        f"Канал: {video['channel']}\n"
        f"Длительность: {format_duration(video.get('duration', 0))}\n"
        f"Статус премьеры: {video.get('live_status', 'none')}\n"
        f"Описание: {video.get('description', '')[:900]}"
        f"{comments_block}"
    )

    contents: list = [prompt]
    try:
        img_resp = requests.get(video["thumbnail"], timeout=8)
        if img_resp.ok and img_resp.content:
            contents.append(types.Part.from_bytes(data=img_resp.content, mime_type="image/jpeg"))
    except Exception:
        pass

    return _gemini_structured_call(client, contents, VideoVerdict)


def evaluate_news_with_gemini(client: genai.Client, item: dict) -> NewsVerdict | None:
    prompt = (
        "Ты - строгий редактор новостного Telegram-канала об обжект-шоу (OSC / РУОШ). "
        "Определи, является ли этот пост ВАЖНОЙ НОВОСТЬЮ об обжект-шоу для комьюнити.\n\n"
        "is_important_news = true: дата выхода, тизер/кадр серии, анонс нового шоу, ребут, "
        "крупный кемп/кастинг, перенос/заморозка/закрытие шоу, громкая драма/разоблачение.\n"
        "is_important_news = false: личный оффтоп, обычные арты/скетчи, мемы, шитпосты, ВП.\n\n"
        "- emoji: один стандартный Unicode-эмодзи, лучше всего подходящий к контексту поста (например 🎬, 🔥, ⚡, 🎵, 🏆, 🚨, 📢).\n"
        "- headline_ru: короткий живой заголовок в обычном регистре (не капсом; капс допустим только для аббревиатур вроде BFDI, ИНМТ, TDOS).\n"
        "- underline_phrases: список ровно из ОДНОГО самого важного слова или короткой фразы ТОЧНО из headline_ru, которую стоит подчеркнуть.\n"
        "- summary_ru: 1-2 чётких предложения на русском с сутью новости.\n\n"
        f"Источник: {item['source_name']}\n"
        f"Текст поста:\n{item['text']}"
    )

    contents: list = [prompt]
    if item.get("image"):
        try:
            img_resp = requests.get(item["image"], timeout=8)
            if img_resp.ok and img_resp.content:
                mime = img_resp.headers.get("Content-Type", "image/jpeg").split(";")[0]
                if mime.startswith("image/"):
                    contents.append(types.Part.from_bytes(data=img_resp.content, mime_type=mime))
        except Exception:
            pass

    return _gemini_structured_call(client, contents, NewsVerdict)


def evaluate_tg_batch_with_gemini(client: genai.Client, posts: list[dict]) -> NewsDigest | None:
    lines = []
    for idx, p in enumerate(posts, start=1):
        sig = ", ".join(p.get("signals", []))
        lines.append(
            f"[{idx}] Канал: {p['source_name']} | Просмотры: {p.get('views', 0)} | Сигналы: {sig}\n"
            f"Текст: {p['text'][:650]}\n"
        )

    prompt = (
        "Ты - главред новостного Telegram-канала об обжект-шоу (РУОШ / OSC). "
        "Ниже - лента свежих постов из Telegram-каналов комьюнити.\n\n"
        "Задача: выбери от 0 до 7 РЕАЛЬНО ВАЖНЫХ инфоповодов для всего комьюнити:\n"
        "1. релиз - анонсы, даты выхода, тизеры и кадры серий/трейлеров/пилотов;\n"
        "2. драма - разоблачения (доки), извинения, конфликты, уход ключевых участников;\n"
        "3. производство - прогресс серий (%), смена стиля/команды, кастинги озвучки, заморозка/закрытие;\n"
        "4. ивент - сходки, реэнимейты, конкурсы, коллабы, крупные стримы, выход фан-игр;\n"
        "5. мета - взломы, баны, переезды крупных каналов, возвращение с долгого реста;\n"
        "6. тренд - событие, о котором одновременно заговорили несколько каналов (сигнал ЭХО).\n\n"
        "Правила:\n"
        "- Если несколько постов рассказывают об одном и том же событии - ОБЪЕДИНИ их в один пункт "
        "и перечисли все их номера в post_indices.\n"
        "- ЖЁСТКО ИГНОРИРУЙ: личный дневник, жалобы на учёбу/жизнь, обычные арты/скетчи, шитпосты, "
        "мемы, ВП, наборы админов в мелкие каналы, новости других фандомов (не про ОШ).\n"
        "- Если ничего важного нет - верни пустой список items: [].\n"
        "- emoji: один стандартный Unicode-эмодзи, лучше всего подходящий к контексту поста (например 🎬, 🔥, ⚡, 🎵, 🏆, 🚨, 📢).\n"
        "- headline_ru: короткий живой заголовок в обычном регистре (не капсом; капс допустим только для аббревиатур вроде BFDI, ИНМТ, TDOS).\n"
        "- underline_phrases: 1-2 самых важных слова или коротких словосочетания ТОЧНО из headline_ru, которые стоит подчеркнуть для акцента.\n"
        "- summary_ru: 1-2 живых и точных предложения на русском с сутью новости.\n\n"
        "ЛЕНТА ПОСТОВ:\n" + "\n".join(lines)
    )
    return _gemini_structured_call(client, [prompt], NewsDigest)


def gate_decision(video: dict, verdict: VideoVerdict | None, gemini_client: Any) -> str:
    if has_stop_word(video.get("title", "")):
        return "reject"
    if video["source"] != "rss":
        if gemini_client and verdict is None:
            return "retry"
        if not verdict or not verdict.is_object_show or verdict.confidence < AI_VIDEO_CONFIDENCE:
            return "reject"
        return "send"
    if verdict and not verdict.is_object_show and verdict.confidence >= RSS_REJECT_CONFIDENCE:
        return "reject"
    return "send"


# --- ОТПРАВКА В TELEGRAM (КАРУСЕЛЬ ПРЕВЬЮ + ВИДЕО / RICH CARD) ---
def _tg_post(method: str, payload: dict, retries: int = 3) -> requests.Response | None:
    url = f"https://api.telegram.org/bot{TG_TOKEN}/{method}"
    for attempt in range(1, retries + 1):
        try:
            resp = requests.post(url, json=payload, timeout=20)
            if resp.status_code == 429:
                wait = int(resp.json().get("parameters", {}).get("retry_after", 3))
                print(f"[WARN] Telegram 429 ({method}), ждём {wait}с...", flush=True)
                time.sleep(wait + 1)
                continue
            if resp.status_code >= 500 and attempt < retries:
                time.sleep(2 * attempt)
                continue
            return resp
        except requests.RequestException as exc:
            print(f"[WARN] Telegram сетевая ошибка ({method}, попытка {attempt}/{retries}): {exc}", flush=True)
            time.sleep(2 * attempt)
    return None
def _parse_optional_int(value: str) -> int | None:
    return int(value) if value.strip().isdigit() else None


def _extract_file_ids(resp: requests.Response | None) -> tuple[str | None, str | None]:
    """Забирает (photo_file_id, video_file_id) из ответа первого чата, чтобы не заливать MP4 дважды."""
    if resp is None or not resp.ok:
        return None, None
    try:
        result = resp.json().get("result")
    except Exception:
        return None, None

    photo_id: str | None = None
    video_id: str | None = None
    messages = result if isinstance(result, list) else ([result] if isinstance(result, dict) else [])
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        if not photo_id and msg.get("photo"):
            photo_id = msg["photo"][-1].get("file_id")
        if not video_id and msg.get("video"):
            video_id = msg["video"].get("file_id")
    return photo_id, video_id


def _clean_emoji(raw: str | None, fallback: str = "📰") -> str:
    s = (raw or "").strip()
    return s if 1 <= len(s) <= 8 else fallback


def _render_underlined_html(headline: str, phrases: list[str] | None) -> str:
    """Безопасно экранирует заголовок и подчёркивает ровно ОДНУ фразу или слово."""
    for raw_phrase in phrases or []:
        phrase = (raw_phrase or "").strip()
        if len(phrase) < 2:
            continue
        pattern = re.compile(
            r"(?<![A-Za-zА-Яа-яЁё0-9])"
            + re.escape(phrase)
            + r"(?![A-Za-zА-Яа-яЁё0-9])",
            re.IGNORECASE,
        )
        m = pattern.search(headline)
        if m:
            return (
                html.escape(headline[: m.start()])
                + f"<u>{html.escape(m.group(0))}</u>"
                + html.escape(headline[m.end() :])
            )
    return html.escape(headline)


def _normalize_tg_url(raw_url: str) -> str:
    u = (raw_url or "").strip()
    if not u:
        return ""
    if not u.startswith(("http://", "https://", "tg://")):
        u = f"https://{u}"
    return html.escape(u, quote=True)


def _build_second_chat_caption(
    headline: str,
    summary: str,
    url: str,
    emoji: str = "📰",
    underline_phrases: list[str] | None = None,
    max_visible_len: int = 1024,
) -> str:
    em = _clean_emoji(emoji)
    hl = headline.strip()[:220]
    url_safe = _normalize_tg_url(url)
    footer_url_safe = _normalize_tg_url(SECOND_FOOTER_URL)

    footer_icon = (
        f'<tg-emoji emoji-id="{SECOND_FOOTER_EMOJI_ID}">⭐</tg-emoji>'
        if SECOND_FOOTER_EMOJI_ID
        else "⭐"
    )

    # Обрезаем только описание до экранирования, чтобы никогда не сломать HTML-теги в конце
    link_overhead = (len(SECOND_LINK_LABEL) + 2) if url_safe else 0
    overhead = len(em) + 1 + len(hl) + 2 + link_overhead + 2 + len(SECOND_FOOTER_TEXT) + 3 + 30
    summary_budget = max(0, max_visible_len - overhead)

    clean_summary = summary.strip()
    if len(clean_summary) > summary_budget:
        clean_summary = (
            clean_summary[: max(0, summary_budget - 1)].rstrip(" ,;:-") + "…"
            if summary_budget > 10
            else ""
        )

    headline_html = _render_underlined_html(hl, underline_phrases)
    summary_safe = html.escape(clean_summary)

    blocks = [f"{em} <b>{headline_html}</b>"]
    if summary_safe:
        blocks.append(summary_safe)
    if url_safe:
        blocks.append(f'<a href="{url_safe}">{html.escape(SECOND_LINK_LABEL)}</a>')
    blocks.append(f'<a href="{footer_url_safe}">{html.escape(SECOND_FOOTER_TEXT)}</a> {footer_icon}')

    return "\n\n".join(blocks)


def _send_to_second_chat(
    headline: str,
    summary: str,
    url: str,
    image_url: str = "",
    clip_path: Path | None = None,
    emoji: str = "📰",
    underline_phrases: list[str] | None = None,
    photo_file_id: str | None = None,
    video_file_id: str | None = None,
) -> bool:
    if not TG_SECOND_CHAT_ID:
        return True

    base_payload: dict[str, Any] = {"chat_id": TG_SECOND_CHAT_ID}
    thread_id = _parse_optional_int(TG_SECOND_THREAD_ID)
    if thread_id is not None:
        base_payload["message_thread_id"] = thread_id

    photo_ref = photo_file_id or image_url
    caption_media = _build_second_chat_caption(
        headline, summary, url, emoji, underline_phrases, max_visible_len=1024
    )

    # 1. Карусель: превью + 12с клип (через file_id — мгновенно, без повторной загрузки)
    if photo_ref and video_file_id:
        media = [
            {"type": "photo", "media": photo_ref, "caption": caption_media, "parse_mode": "HTML"},
            {"type": "video", "media": video_file_id, "supports_streaming": True},
        ]
        r = _tg_post("sendMediaGroup", {**base_payload, "media": media})
        if r is not None and r.ok:
            return True
        if r is not None:
            print(f"[WARN] Второй чат (mediaGroup file_id): {r.status_code} {r.text[:180]}", flush=True)

    # 1б. Запасная отправка карусели файлом
    if photo_ref and clip_path is not None and clip_path.exists():
        media = [
            {"type": "photo", "media": photo_ref, "caption": caption_media, "parse_mode": "HTML"},
            {"type": "video", "media": "attach://clip_video", "supports_streaming": True},
        ]
        form_data: dict[str, str] = {
            "chat_id": str(TG_SECOND_CHAT_ID),
            "media": json.dumps(media, ensure_ascii=False),
        }
        if thread_id is not None:
            form_data["message_thread_id"] = str(thread_id)

        api_url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMediaGroup"
        try:
            with clip_path.open("rb") as fh:
                resp = requests.post(
                    api_url,
                    data=form_data,
                    files={"clip_video": (clip_path.name, fh, "video/mp4")},
                    timeout=50,
                )
            if resp.ok:
                return True
            print(f"[WARN] Второй чат (mediaGroup upload): {resp.status_code} {resp.text[:180]}", flush=True)
        except requests.RequestException as exc:
            print(f"[WARN] Второй чат (mediaGroup) ошибка: {exc}", flush=True)

    # 2. Одиночное фото с подписью
    if photo_ref:
        r = _tg_post(
            "sendPhoto",
            {**base_payload, "photo": photo_ref, "caption": caption_media, "parse_mode": "HTML"},
        )
        if r is not None and r.ok:
            return True
        if r is not None:
            print(f"[WARN] Второй чат (sendPhoto): {r.status_code} {r.text[:180]}", flush=True)

    # 3. Чистый текст (без превью ссылки на канал/ролик внизу)
    caption_text = _build_second_chat_caption(
        headline, summary, url, emoji, underline_phrases, max_visible_len=4096
    )
    r = _tg_post(
        "sendMessage",
        {
            **base_payload,
            "text": caption_text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
    )
    if r is not None and r.ok:
        return True

    print(f"[WARN] Не удалось доставить пост во второй чат: {headline}", flush=True)
    return False

def _send_preview_then_clip_carousel(
    headline: str,
    author: str,
    summary: str,
    url: str,
    image_url: str,
    clip_path: Path,
    cta_label: str = "СМОТРЕТЬ",
) -> tuple[bool, str | None, str | None]:
    """Отправляет карусель (sendMediaGroup): 1-й элемент - превью с подписью, 2-й - видео-фрагмент."""
    headline_safe = html.escape(headline.upper())
    author_safe = html.escape(author)
    summary_safe = html.escape(summary)
    watch_icon = f'<tg-emoji emoji-id="{WATCH_EMOJI_ID}">👆</tg-emoji>' if WATCH_EMOJI_ID else "👆"

    caption = (
        f"<b>{headline_safe}</b>\n"
        f"<i>{author_safe}</i>\n\n"
        f"{summary_safe}\n\n"
        f'{watch_icon} <a href="{url}"><b>{cta_label}</b></a>'
    )[:1024]

    media = [
        {
            "type": "photo",
            "media": image_url,
            "caption": caption,
            "parse_mode": "HTML",
        },
        {
            "type": "video",
            "media": "attach://clip_video",
            "supports_streaming": True,
        },
    ]

    form_data: dict[str, str] = {
        "chat_id": str(TG_CHAT_ID),
        "media": json.dumps(media, ensure_ascii=False),
    }
    if TG_THREAD_ID:
        form_data["message_thread_id"] = str(int(TG_THREAD_ID))

    api_url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMediaGroup"
    for attempt in range(1, 3):
        try:
            with clip_path.open("rb") as fh:
                resp = requests.post(
                    api_url,
                    data=form_data,
                    files={"clip_video": (clip_path.name, fh, "video/mp4")},
                    timeout=50,
                )
            if resp.status_code == 429:
                wait = int(resp.json().get("parameters", {}).get("retry_after", 3))
                time.sleep(wait + 1)
                continue
            if resp.ok:
                return True, *_extract_file_ids(resp)
            print(f"[WARN] sendMediaGroup ответ: {resp.status_code} {resp.text[:220]}", flush=True)
            break
        except requests.RequestException as exc:
            print(f"[WARN] sendMediaGroup сетевая ошибка (попытка {attempt}): {exc}", flush=True)
            time.sleep(2)
    return False, None, None


def _send_rich_card(
    headline: str,
    author: str,
    summary: str,
    url: str,
    image_url: str = "",
    cta_label: str = "СМОТРЕТЬ",
    extra_links: list[tuple[str, str]] | None = None,
) -> tuple[bool, str | None, str | None]:
    headline_safe = html.escape(headline.upper())
    author_safe = html.escape(author)
    summary_safe = html.escape(summary)
    watch_icon = f'<tg-emoji emoji-id="{WATCH_EMOJI_ID}">👆</tg-emoji>' if WATCH_EMOJI_ID else "👆"

    extra_html = ""
    if extra_links:
        links_str = " · ".join(
            f'<a href="{u}">{html.escape(name)}</a>' for name, u in extra_links[:4]
        )
        extra_html = f"\n<p>Ещё источники: {links_str}</p>"

    base_payload: dict = {"chat_id": TG_CHAT_ID}
    if TG_THREAD_ID:
        base_payload["message_thread_id"] = int(TG_THREAD_ID)

    if image_url:
        rich_html = (
            f"<h1>{headline_safe}</h1>\n"
            f'<figure><img src="tg://photo?id=cover"><figcaption>{author_safe}</figcaption></figure>\n'
            f"<p>{summary_safe}</p>{extra_html}\n"
            f'<h3>{watch_icon} <a href="{url}">{cta_label}</a></h3>'
        )
        r1 = _tg_post(
            "sendRichMessage",
            {
                **base_payload,
                "rich_message": {
                    "html": rich_html,
                    "media": [{"id": "cover", "media": {"type": "photo", "media": image_url}}],
                },
            },
        )
        if r1 is not None and r1.ok:
            return True, *_extract_file_ids(r1)

    img_block = (
        f'<figure><img src="{image_url}"><figcaption>{author_safe}</figcaption></figure>\n'
        if image_url
        else f"<p><i>{author_safe}</i></p>\n"
    )
    rich_html_direct = (
        f"<h1>{headline_safe}</h1>\n"
        f"{img_block}"
        f"<p>{summary_safe}</p>{extra_html}\n"
        f'<h3>{watch_icon} <a href="{url}">{cta_label}</a></h3>'
    )
    r2 = _tg_post("sendRichMessage", {**base_payload, "rich_message": {"html": rich_html_direct}})
    if r2 is not None and r2.ok:
        return True, *_extract_file_ids(r2)

    extra_plain = ""
    if extra_links:
        extra_plain = "\n\nИсточники: " + ", ".join(
            f'<a href="{u}">{html.escape(name)}</a>' for name, u in extra_links[:4]
        )

    fallback = (
        f"<b>{headline_safe}</b>\n"
        f"<i>{author_safe}</i>\n\n"
        f"{summary_safe}{extra_plain}\n\n"
        f'{watch_icon} <a href="{url}"><b>{cta_label}</b></a>'
    )
    if image_url:
        r3 = _tg_post(
            "sendPhoto",
            {**base_payload, "photo": image_url, "caption": fallback, "parse_mode": "HTML"},
        )
        if r3 is not None and r3.ok:
            return True, *_extract_file_ids(r3)
    r4 = _tg_post("sendMessage", {**base_payload, "text": fallback, "parse_mode": "HTML"})
    if r4 is not None and r4.ok:
        return True, *_extract_file_ids(r4)

    print(f"[ERROR] Не удалось доставить пост в Telegram: {headline}", flush=True)
    return False, None, None


def publish_post(
    headline: str,
    author: str,
    summary: str,
    url: str,
    image_url: str = "",
    clip_path: Path | None = None,
    cta_label: str = "СМОТРЕТЬ",
    extra_links: list[tuple[str, str]] | None = None,
    emoji: str = "📰",
    underline_phrases: list[str] | None = None,
) -> bool:
    ok = False
    photo_id: str | None = None
    video_id: str | None = None

    if clip_path is not None and clip_path.exists() and image_url:
        ok, photo_id, video_id = _send_preview_then_clip_carousel(
            headline=headline,
            author=author,
            summary=summary,
            url=url,
            image_url=image_url,
            clip_path=clip_path,
            cta_label=cta_label,
        )

    if not ok:
        ok, photo_id, video_id = _send_rich_card(
            headline=headline,
            author=author,
            summary=summary,
            url=url,
            image_url=image_url,
            cta_label=cta_label,
            extra_links=extra_links,
        )

    if not ok:
        return False

    if TG_SECOND_CHAT_ID:
        time.sleep(0.3)
        _send_to_second_chat(
            headline=headline,
            summary=summary,
            url=url,
            image_url=image_url,
            clip_path=clip_path,
            emoji=emoji,
            underline_phrases=underline_phrases,
            photo_file_id=photo_id,
            video_file_id=video_id,
        )
    return True


def send_video_to_telegram(
    video: dict,
    verdict: VideoVerdict | None,
    is_premiere: bool = False,
    clip_path: Path | None = None,
) -> bool:
    headline = (
        verdict.headline_ru.strip()
        if verdict and verdict.headline_ru.strip()
        else video["title"]
    )
    if is_premiere and "ПРЕМЬЕР" not in headline.upper():
        headline = f"ПРЕМЬЕРА: {headline}"

    summary = (
        verdict.summary_ru.strip()
        if verdict and verdict.summary_ru.strip()
        else f"Новое видео на канале {video['channel']} ({format_duration(video.get('duration', 0))})."
    )
    if is_premiere and video.get("scheduled_start"):
        summary = f"⏰ Старт: {format_msk_time(video['scheduled_start'])}\n{summary}"

    cta = "ОТКРЫТЬ ПРЕМЬЕРУ" if is_premiere else "СМОТРЕТЬ"
    thumb_url = get_best_thumbnail(video["id"]) if video.get("id") else video.get("thumbnail", "")

    default_em = (
        CATEGORY_EMOJIS["премьера"]
        if is_premiere
        else (CATEGORY_EMOJIS.get(verdict.category, "🎬") if verdict else "🎬")
    )
    emoji = _clean_emoji(getattr(verdict, "emoji", None), default_em)
    underline = list(verdict.underline_phrases[:1]) if (verdict and verdict.underline_phrases) else []
    if not underline and is_premiere:
        underline = ["ПРЕМЬЕРА"]

    return publish_post(
        headline=headline,
        author=video["channel"],
        summary=summary,
        url=video["url"],
        image_url=thumb_url,
        clip_path=clip_path,
        cta_label=cta,
        emoji=emoji,
        underline_phrases=underline,
    )


# --- ОБРАБОТКА ПРЕМЬЕР И ОСНОВНОЙ ЦИКЛ ---
def process_due_premieres(
    state: dict, gemini_client: genai.Client | None, work_dir: Path, deadline: float
) -> int:
    premieres = state.get("premieres", {})
    if not premieres:
        return 0

    details = fetch_video_details(list(premieres.keys()))
    sent = 0
    now = datetime.now(timezone.utc)

    for vid in list(premieres.keys()):
        if time.monotonic() > deadline:
            break
        meta = premieres[vid]
        info = details.get(vid)
        if not info:
            sched = meta.get("scheduled", "")
            if sched:
                try:
                    dt = datetime.fromisoformat(sched.replace("Z", "+00:00"))
                    if now - dt > timedelta(hours=48):
                        premieres.pop(vid, None)
                except ValueError:
                    pass
            continue

        if info["live_status"] == "upcoming":
            continue

        video = {
            "id": vid,
            "title": info["title"] or meta.get("title", ""),
            "channel": info["channel"] or meta.get("channel", ""),
            "channel_id": info["channel_id"],
            "description": info["description"],
            "duration": info["duration"],
            "live_status": info["live_status"],
            "region_hint": meta.get("region_hint", "en"),
            "source": meta.get("source", "rss"),
            "thumbnail": default_thumbnail(vid),
            "url": f"https://www.youtube.com/watch?v={vid}",
        }
        if is_short_or_junk(video):
            premieres.pop(vid, None)
            state["seen"].append(vid)
            continue

        comments = fetch_top_comments(vid) if info.get("comment_count", 0) > 0 else []
        verdict = evaluate_video_with_gemini(gemini_client, video, comments) if gemini_client else None
        clip = extract_interesting_clip(video, comments, work_dir) if (deadline - time.monotonic()) > 60 else None
        if video.get("_is_vertical_short"):
            premieres.pop(vid, None)
            state["seen"].append(vid)
            continue

        if send_video_to_telegram(video, verdict, is_premiere=False, clip_path=clip):
            premieres.pop(vid, None)
            state["seen"].append(vid)
            remember_headline(state, verdict.headline_ru if verdict else video["title"])
            sent += 1
        time.sleep(0.6)

    return sent


def run(mode: str) -> None:
    if not TG_TOKEN or not TG_CHAT_ID:
        raise SystemExit("Не заданы переменные окружения TG_TOKEN и/или TG_CHAT_ID.")

    deadline = time.monotonic() + RUN_BUDGET_SECONDS.get(mode, 480)
    state = load_state()
    channels_cfg = resolve_channels(load_channels())
    seen_set = set(state["seen"])
    seen_news_set = set(state["seen_news"])
    gemini_client = _create_gemini_client()

    video_candidates_map: dict[str, dict] = {}
    tg_batch_posts: list[dict] = []
    other_news_candidates: list[dict] = []
    tg_channel_suggestions: list[str] = []
    sent_videos = 0
    sent_news = 0
    failed_sends = 0
    clips_made = 0
    ai_video_evals = 0

    with tempfile.TemporaryDirectory(prefix="osc_clips_") as tmp_dir:
        work_dir = Path(tmp_dir)
        try:
            if mode == "rss":
                released_premieres = process_due_premieres(state, gemini_client, work_dir, deadline)
                seen_set.update(state["seen"])
                if released_premieres:
                    print(f"[PREMIERE] Опубликовано вышедших премьер: {released_premieres}", flush=True)

                for v in collect_rss_candidates(channels_cfg, seen_set):
                    video_candidates_map[v["id"]] = v
            elif mode == "telegram":
                t_vids, tg_batch_posts, tg_channel_suggestions = collect_telegram_channels(
                    channels_cfg, state, seen_set, seen_news_set
                )
                for v in t_vids:
                    video_candidates_map.setdefault(v["id"], v)
            else:
                for v in collect_search_candidates(state, seen_set):
                    video_candidates_map[v["id"]] = v
                for v in collect_popular_candidates(state, seen_set):
                    video_candidates_map.setdefault(v["id"], v)
                collect_playlist_candidates(channels_cfg, state, seen_set)
                for v in collect_daily_audit_candidates(channels_cfg, state, seen_set):
                    video_candidates_map.setdefault(v["id"], v)

                t_vids, tg_batch_posts, tg_channel_suggestions = collect_telegram_channels(
                    channels_cfg, state, seen_set, seen_news_set
                )
                c_vids, c_news = collect_youtube_community_posts(channels_cfg, seen_set, seen_news_set)
                d_vids, d_news = collect_discord_messages(seen_set, seen_news_set)

                for v in t_vids + c_vids + d_vids:
                    video_candidates_map.setdefault(v["id"], v)
                other_news_candidates.extend(c_news + d_news)

            # --- 1. ВИДЕО ---
            candidates = sorted(
                video_candidates_map.values(),
                key=lambda v: SOURCE_PRIORITY.get(v.get("source", "search"), 5),
            )
            details = fetch_video_details([c["id"] for c in candidates]) if candidates else {}

            for video in candidates:
                if time.monotonic() > deadline:
                    print("[BUDGET] Лимит времени цикла достигнут, завершаем разбор видео.", flush=True)
                    break

                vid = video["id"]
                if vid in seen_set:
                    continue
                if video.get("tg_nid") and video["tg_nid"] not in seen_news_set:
                    state["seen_news"].append(video["tg_nid"])
                    seen_news_set.add(video["tg_nid"])

                info = details.get(vid, {})
                if info:
                    video["title"] = info["title"] or video["title"]
                    video["channel"] = info["channel"] or video["channel"]
                    video["channel_id"] = info["channel_id"] or video.get("channel_id", "")
                    video["description"] = info["description"] or video.get("description", "")
                    video["published_at"] = info["published_at"] or video.get("published_at", "")
                    video["duration"] = info["duration"]
                    video["live_status"] = info["live_status"]
                    video["scheduled_start"] = info["scheduled_start"]
                    video["views"] = info.get("views", 0)
                    video["comment_count"] = info.get("comment_count", 0)

                if is_too_old_video(video):
                    state["seen"].append(vid)
                    seen_set.add(vid)
                    print(f"[SKIP old] {video['title']}", flush=True)
                    continue

                if is_short_or_junk(video):
                    state["seen"].append(vid)
                    seen_set.add(vid)
                    print(f"[SKIP short] {video['title']} ({video.get('duration', 0)}s)", flush=True)
                    continue

                if has_stop_word(video.get("title", "")):
                    state["seen"].append(vid)
                    seen_set.add(vid)
                    print(f"[SKIP stopword] {video['title']}", flush=True)
                    continue

                if video["source"] == "popular" and video.get("views", 0) < POPULAR_MIN_VIEWS:
                    continue

                if video["source"] != "rss" and is_duplicate_headline(state, video["title"], 0.72):
                    state["seen"].append(vid)
                    seen_set.add(vid)
                    print(f"[SKIP дубль] {video['title']}", flush=True)
                    continue

                if mode == "search" and ai_video_evals >= MAX_VIDEO_AI_EVALS_PER_RUN:
                    print(f"[BUDGET] Достигнут лимит AI-оценок за цикл ({MAX_VIDEO_AI_EVALS_PER_RUN}).", flush=True)
                    break

                if video.get("live_status") == "upcoming":
                    if vid in state["premieres"]:
                        continue
                    verdict = None
                    if gemini_client:
                        ai_video_evals += 1
                        verdict = evaluate_video_with_gemini(gemini_client, video)
                        time.sleep(0.8)
                        decision = gate_decision(video, verdict, gemini_client)
                        if decision == "retry":
                            continue
                        if decision == "reject":
                            state["seen"].append(vid)
                            seen_set.add(vid)
                            continue
                    if send_video_to_telegram(video, verdict, is_premiere=True):
                        state["premieres"][vid] = {
                            "scheduled": video.get("scheduled_start", ""),
                            "title": video["title"],
                            "channel": video["channel"],
                            "region_hint": video["region_hint"],
                            "source": video["source"],
                        }
                        sent_videos += 1
                    else:
                        failed_sends += 1
                    time.sleep(0.6)
                    continue

                comments = fetch_top_comments(vid) if video.get("comment_count", 0) > 0 else []
                verdict = None
                if gemini_client:
                    ai_video_evals += 1
                    verdict = evaluate_video_with_gemini(gemini_client, video, comments)
                    time.sleep(0.8)

                decision = gate_decision(video, verdict, gemini_client)
                if decision == "retry":
                    print(f"[RETRY LATER] ИИ не ответил для {video['title']}, оставляем на следующий цикл.", flush=True)
                    if GEMINI_CONSECUTIVE_FAILS >= GEMINI_MAX_CONSECUTIVE_FAILS:
                        break
                    continue
                if decision == "reject":
                    state["seen"].append(vid)
                    seen_set.add(vid)
                    print(f"[SKIP AI {video['source']}] {video['title']}", flush=True)
                    continue

                clip_path: Path | None = None
                if clips_made < MAX_CLIPS_PER_RUN and (deadline - time.monotonic()) > 90:
                    clip_path = extract_interesting_clip(video, comments, work_dir)
                    if video.get("_is_vertical_short"):
                        state["seen"].append(vid)
                        seen_set.add(vid)
                        print(f"[SKIP vertical short] {video['title']}", flush=True)
                        continue
                    if clip_path is not None:
                        clips_made += 1

                if send_video_to_telegram(video, verdict, is_premiere=False, clip_path=clip_path):
                    state["seen"].append(vid)
                    seen_set.add(vid)
                    remember_headline(state, verdict.headline_ru if verdict else video["title"])
                    sent_videos += 1
                else:
                    failed_sends += 1
                    print(f"[RETRY LATER] Не отправилось в Telegram: {video['title']}", flush=True)
                time.sleep(0.5)

            # --- 2. ПАКЕТНАЯ ПЛАНЁРКА ПО TELEGRAM-КАНАЛАМ ---
            if tg_batch_posts and gemini_client and time.monotonic() < deadline:
                digest = evaluate_tg_batch_with_gemini(gemini_client, tg_batch_posts)
                if digest is not None:
                    unsent_ids: set[str] = set()
                    for d_item in digest.items:
                        valid_posts = [
                            tg_batch_posts[i - 1]
                            for i in d_item.post_indices
                            if 1 <= i <= len(tg_batch_posts)
                        ]
                        if not valid_posts:
                            continue
                        if d_item.confidence < AI_NEWS_CONFIDENCE:
                            continue
                        if is_duplicate_headline(state, d_item.headline_ru, 0.6):
                            print(f"[SKIP дубль] {d_item.headline_ru}", flush=True)
                            continue

                        primary = next((p for p in valid_posts if p.get("image")), valid_posts[0])
                        extra = [
                            (p["source_name"], p["url"])
                            for p in valid_posts
                            if p["url"] != primary["url"]
                        ]
                        if publish_post(
                            headline=d_item.headline_ru,
                            author=primary["source_name"],
                            summary=d_item.summary_ru,
                            url=primary["url"],
                            image_url=primary.get("image", ""),
                            cta_label="ЧИТАТЬ ИСТОЧНИК",
                            extra_links=extra,
                            emoji=_clean_emoji(d_item.emoji, CATEGORY_EMOJIS.get(d_item.category, "📰")),
                            underline_phrases=d_item.underline_phrases,
                        ):
                            sent_news += 1
                            remember_headline(state, d_item.headline_ru)
                        else:
                            failed_sends += 1
                            unsent_ids.update(p["id"] for p in valid_posts)
                        time.sleep(0.5)

                    for p in tg_batch_posts:
                        if p["id"] not in unsent_ids and p["id"] not in seen_news_set:
                            state["seen_news"].append(p["id"])
                            seen_news_set.add(p["id"])

            # --- 3. ОСТАЛЬНЫЕ ТЕКСТОВЫЕ НОВОСТИ (COMMUNITY / DISCORD) ---
            if other_news_candidates and gemini_client:
                for item in other_news_candidates[:MAX_OTHER_NEWS_PER_RUN]:
                    if time.monotonic() > deadline or GEMINI_CONSECUTIVE_FAILS >= GEMINI_MAX_CONSECUTIVE_FAILS:
                        break
                    nid = item["id"]
                    if nid in seen_news_set:
                        continue
                    n_verdict = evaluate_news_with_gemini(gemini_client, item)
                    time.sleep(0.8)
                    if n_verdict is None:
                        continue
                    if not n_verdict.is_important_news or n_verdict.confidence < AI_NEWS_CONFIDENCE:
                        state["seen_news"].append(nid)
                        seen_news_set.add(nid)
                        continue
                    if is_duplicate_headline(state, n_verdict.headline_ru, 0.6):
                        state["seen_news"].append(nid)
                        seen_news_set.add(nid)
                        print(f"[SKIP дубль] {n_verdict.headline_ru}", flush=True)
                        continue

                    if publish_post(
                        headline=n_verdict.headline_ru,
                        author=item["source_name"],
                        summary=n_verdict.summary_ru,
                        url=item["url"],
                        image_url=item.get("image", ""),
                        cta_label="ЧИТАТЬ ИСТОЧНИК",
                        emoji=_clean_emoji(n_verdict.emoji, "📰"),
                        underline_phrases=n_verdict.underline_phrases,
                    ):
                        state["seen_news"].append(nid)
                        seen_news_set.add(nid)
                        remember_headline(state, n_verdict.headline_ru)
                        sent_news += 1
                    else:
                        failed_sends += 1
                    time.sleep(0.5)

            # --- 4. ПОДСКАЗКИ ПО НОВЫМ ТГ-КАНАЛАМ ---
            if tg_channel_suggestions:
                base_payload: dict = {"chat_id": TG_CHAT_ID, "parse_mode": "HTML"}
                if TG_THREAD_ID:
                    base_payload["message_thread_id"] = int(TG_THREAD_ID)
                links = "\n".join(f'• <a href="https://t.me/{u}">@{u}</a>' for u in tg_channel_suggestions[:10])
                _tg_post(
                    "sendMessage",
                    {
                        **base_payload,
                        "text": f"📡 <b>В сетке часто репостят новые каналы - добавить в telegram_channels.json?</b>\n\n{links}",
                        "disable_web_page_preview": True,
                    },
                )
        finally:
            save_state(state)
            print(
                f"[{mode}] Завершено. Видео: {sent_videos}, новостей: {sent_news}, "
                f"AI-оценок видео: {ai_video_evals}, вырезок: {clips_made}, ошибок отправки: {failed_sends}",
                flush=True,
            )

    if failed_sends:
        raise SystemExit(f"Не доставлено сообщений в Telegram: {failed_sends}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--mode", choices=["rss", "search", "telegram"])
    group.add_argument("--merge-state", metavar="PATH")
    args = parser.parse_args()
    if args.merge_state:
        merge_state_files(Path(args.merge_state))
    else:
        run(args.mode)
