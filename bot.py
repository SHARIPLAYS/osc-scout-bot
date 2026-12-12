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
from email.utils import parsedate_to_datetime
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

import requests
from google import genai
from google.genai import types
from pydantic import BaseModel

import learning

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None

# --- КОНФИГУРАЦИЯ ---
TG_TOKEN = os.environ["TG_TOKEN"]
TG_CHAT_ID = os.environ["TG_CHAT_ID"]
TG_THREAD_ID = os.environ.get("TG_THREAD_ID", "").strip()
YT_API_KEY = os.environ.get("YT_API_KEY", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

WATCH_EMOJI_ID = "5341668817653226478"
GEMINI_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-4-hydrogen",
)

STATE_FILE = Path("seen_videos.json")
CHANNELS_FILE = Path("channels.json")
TG_CHANNELS_FILE = Path("telegram_channels.json")
METRICS_FILE = Path("run_metrics.json")
DYNAMIC_QUERIES_FILE = Path("dynamic_queries.json")
REPORT_FILE = Path("learning_report.md")
EVOLVE_MEM_START = "<!-- EVOLVE_MEMORY_START -->"
EVOLVE_MEM_END = "<!-- EVOLVE_MEMORY_END -->"

RUN_TELEMETRY: dict[str, Any] = {"errors": defaultdict(int), "yields": {}, "auto_scouts": {}}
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

MIN_DURATION_SECONDS = 62        # Отсекаем Shorts и короткие ролики
CLIP_MIN_VIDEO_SECONDS = 65      # Вырезаем фрагмент из любого полноценного видео (>65 сек)
CLIP_DURATION_SECONDS = 12       # Длина вырезки для карусели
MAX_CLIPS_PER_RUN = 5
MAX_COMMENTS_FETCH = 60          # Читаем больше комментариев для поиска таймкодов и смысла

AI_VIDEO_CONFIDENCE = 72
AI_AUTODISCOVER_CONFIDENCE = 88
AI_NEWS_CONFIDENCE = 78
MAX_SEEN_HISTORY = 5000
MAX_CHANNELS_PER_REGION = 300
DAILY_AUDIT_INTERVAL_HOURS = 24
RSS_REJECT_CONFIDENCE = 65
POPULAR_WINDOW_DAYS = 7
POPULAR_MIN_VIEWS = 1500
POPULAR_QUERIES_PER_RUN = 2
POPULAR_QUERIES: list[tuple[str, str]] = [
    ("en", "object show"),
    ("en", "object show episode"),
    ("en", "#objectshow"),
    ("ru", "обжект шоу"),
    ("ru", "обджект шоу"),
    ("ru", "обжект шоу серия"),
]

LEARNER: learning.Learner = learning.Learner.disabled()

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
        ("ru", "#обджектшоу"),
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
    headline_ru: str
    summary_ru: str


class NewsVerdict(BaseModel):
    is_important_news: bool
    region: Literal["ru", "en", "other"]
    confidence: int
    headline_ru: str
    summary_ru: str


class DigestNewsItem(BaseModel):
    post_indices: list[int]
    category: Literal["релиз", "драма", "производство", "ивент", "мета", "тренд"]
    confidence: int
    headline_ru: str
    summary_ru: str


class NewsDigest(BaseModel):
    items: list[DigestNewsItem]


class ChannelVetting(BaseModel):
    is_object_show_channel: bool
    region: Literal["ru", "en", "other"]
    confidence: int


# --- СОСТОЯНИЕ И КАНАЛЫ ---
def load_state() -> dict[str, Any]:
    default_state: dict[str, Any] = {
        "seen": [],
        "seen_news": [],
        "premieres": {},
        "playlists": {},
        "tg_candidates": {},
        "tg_candidates_notified": [],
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
    state["seen"] = state["seen"][-MAX_SEEN_HISTORY:]
    state["seen_news"] = state["seen_news"][-MAX_SEEN_HISTORY:]
    state["tg_candidates_notified"] = state["tg_candidates_notified"][-1000:]
    STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def load_channels() -> dict[str, Any]:
    if not CHANNELS_FILE.exists():
        return {"ru": [], "en": [], "playlists": [], "reddit_subs": [], "bluesky_handles": []}
    data = json.loads(CHANNELS_FILE.read_text(encoding="utf-8"))
    data.setdefault("twitter_handles", [])
    data.setdefault("nitter_instances", [])
    data.setdefault("ru", [])
    data.setdefault("en", [])
    data.setdefault("playlists", [])
    data.setdefault("reddit_subs", [])
    data.setdefault("bluesky_handles", [])
    return data


def load_telegram_channels(channels_cfg: dict[str, Any]) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    if TG_CHANNELS_FILE.exists():
        raw = json.loads(TG_CHANNELS_FILE.read_text(encoding="utf-8"))
        items.extend(raw.get("telegram_channels", []))
    items.extend(channels_cfg.get("telegram_channels", []))
    items.extend(LEARNER.extra_tg_channels())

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


# --- АВТОКОНВЕРТЕР И САМООБУЧЕНИЕ YOUTUBE-БАЗЫ ---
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
                    timeout=15,
                )
            except requests.RequestException as exc:
                print(f"[WARN] resolve videos network error: {exc}")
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
                        timeout=15,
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
        print("[INFO] channels.json обновлён (resolve_channels).")

    return channels_cfg


def maybe_auto_add_channel(channels_cfg: dict[str, Any], video: dict, verdict: VideoVerdict) -> bool:
    cid = video.get("channel_id", "").strip()
    if not cid.startswith("UC"):
        return False
    if verdict.confidence < AI_AUTODISCOVER_CONFIDENCE:
        return False
    if verdict.category not in ("эпизод", "пилот", "трейлер"):
        return False

    region = "ru" if verdict.region == "ru" else "en"
    if LEARNER.enabled:
        return LEARNER.try_add_trial(channels_cfg, cid, video["channel"], region, "AI-поиск", MAX_CHANNELS_PER_REGION)
    existing_ids = {
        ch.get("id", "")
        for r in ("ru", "en")
        for ch in channels_cfg.get(r, [])
    }
    if cid in existing_ids or len(channels_cfg[region]) >= MAX_CHANNELS_PER_REGION:
        return False

    channels_cfg[region].append(
        {
            "name": f"{video['channel']} [auto]",
            "id": cid,
            "auto": True,
        }
    )
    print(f"[AUTO-ADD] Новый канал добавлен в {region}: {video['channel']} ({cid})")
    return True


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


def get_best_thumbnail(video_id: str) -> str:
    maxres = f"https://i.ytimg.com/vi/{video_id}/maxresdefault.jpg"
    try:
        if requests.head(maxres, timeout=5).status_code == 200:
            return maxres
    except Exception:
        pass
    return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"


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
                timeout=15,
            )
        except requests.RequestException as exc:
            print(f"[WARN] videos.list network error: {exc}")
            continue
        if not resp.ok:
            print(f"[WARN] videos.list error: {resp.status_code} {resp.text[:200]}")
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
    """Забирает комментарии к видео (сортировка по релевантности/популярности) для описания и таймкодов."""
    if not YT_API_KEY:
        return []
    comments: list[dict[str, Any]] = []
    page_token = ""
    while len(comments) < limit:
        params: dict[str, Any] = {
            "part": "snippet",
            "videoId": video_id,
            "order": "relevance",
            "textFormat": "html",
            "maxResults": min(50, limit - len(comments)),
            "key": YT_API_KEY,
        }
        if page_token:
            params["pageToken"] = page_token
        try:
            resp = requests.get(
                "https://www.googleapis.com/youtube/v3/commentThreads",
                params=params,
                timeout=12,
            )
        except requests.RequestException:
            break
        if not resp.ok:
            break

        data = resp.json()
        for item in data.get("items", []):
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
        page_token = data.get("nextPageToken", "")
        if not page_token:
            break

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
    """Быстро проверяет ориентацию ролика и ищет примерный интересный момент."""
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
                        "10",
                        video_url,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=14,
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
    """Вырезает 12-секундный фрагмент интересного момента в MP4 (H.264/AAC) с жёсткими таймаутами."""
    if shutil.which("yt-dlp") is None or shutil.which("ffmpeg") is None:
        print(f"[CLIP] Нет yt-dlp или ffmpeg для {video['id']}", flush=True)
        return None
    if video.get("live_status") in ("upcoming", "live"):
        return None

    duration = int(video.get("duration") or 0)
    if duration < CLIP_MIN_VIDEO_SECONDS:
        print(f"[CLIP] Ролик {video['id']} слишком короткий ({duration}с < {CLIP_MIN_VIDEO_SECONDS}с)", flush=True)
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
    span_sec = end_sec - start_sec
    if span_sec < 4:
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
            "10",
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
            proc = subprocess.run(cmd1, capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0 and out_path.exists() and 10_000 < out_path.stat().st_size < 45_000_000:
                print(f"[CLIP] Готово (--download-sections, {client_args}) {start_sec}–{end_sec}с", flush=True)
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
        resp = requests.get(url, timeout=10)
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
                "thumbnail": get_best_thumbnail(vid),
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
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(_fetch_single_rss, r, ch, cutoff, seen_set) for r, ch in tasks]
        for fut in as_completed(futures):
            for v in fut.result():
                results[v["id"]] = v
    return list(results.values())


# --- ИСТОЧНИК 2: ПОИСК YOUTUBE API С РОТАЦИЕЙ КОРЗИН ---
def collect_search_candidates(state: dict, seen_set: set[str]) -> list[dict]:
    if not YT_API_KEY:
        return []

    batch_idx = state.get("search_batch", 0) % len(SEARCH_BATCHES)
    queries = list(SEARCH_BATCHES[batch_idx])
    if DYNAMIC_QUERIES_FILE.exists():
        try:
            dq = json.loads(DYNAMIC_QUERIES_FILE.read_text(encoding="utf-8"))
            if dq.get("ru"):
                queries.append(("ru", dq["ru"][batch_idx % len(dq["ru"])]))
            if dq.get("en"):
                queries.append(("en", dq["en"][batch_idx % len(dq["en"])]))
        except Exception:
            pass
    state["search_batch"] = (batch_idx + 1) % len(SEARCH_BATCHES)
    print(f"[SEARCH] Корзина {batch_idx + 1}/{len(SEARCH_BATCHES)} ({len(queries)} запросов)")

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
            "maxResults": 12,
            "publishedAfter": published_after,
            "q": query,
            "key": YT_API_KEY,
        }
        if region == "ru":
            params["relevanceLanguage"] = "ru"

        try:
            resp = requests.get("https://www.googleapis.com/youtube/v3/search", params=params, timeout=15)
        except requests.RequestException as exc:
            print(f"[WARN] Search network error ({query}): {exc}")
            continue
        if resp.status_code == 429:
            RUN_TELEMETRY["errors"]["yt_search_429"] += 1
            print(f"[WARN] YouTube 429 ({query}) - останавливаем API-поиск до следующего цикла.")
            break
        if not resp.ok:
            RUN_TELEMETRY["errors"][f"yt_search_{resp.status_code}"] += 1
            print(f"[WARN] Search error ({query}): {resp.status_code}")
            continue
        time.sleep(0.8)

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
                "thumbnail": get_best_thumbnail(vid),
                "url": f"https://www.youtube.com/watch?v={vid}",
            }
    return list(found_by_id.values())


# --- ИСТОЧНИК 2б: ПОПУЛЯРНОЕ ЗА 7 ДНЕЙ ---
def collect_popular_candidates(state: dict, seen_set: set[str]) -> list[dict]:
    if not YT_API_KEY:
        return []
    idx = state.get("popular_idx", 0) % len(POPULAR_QUERIES)
    picks = [POPULAR_QUERIES[(idx + i) % len(POPULAR_QUERIES)] for i in range(POPULAR_QUERIES_PER_RUN)]
    state["popular_idx"] = (idx + POPULAR_QUERIES_PER_RUN) % len(POPULAR_QUERIES)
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
            "maxResults": 12,
            "publishedAfter": published_after,
            "q": query,
            "key": YT_API_KEY,
        }
        if region == "ru":
            params["relevanceLanguage"] = "ru"
        try:
            resp = requests.get("https://www.googleapis.com/youtube/v3/search", params=params, timeout=15)
        except requests.RequestException as exc:
            print(f"[WARN] Popular network error ({query}): {exc}")
            continue
        if resp.status_code == 429:
            RUN_TELEMETRY["errors"]["yt_popular_429"] += 1
            print(f"[WARN] YouTube Popular 429 ({query}) - пропускаем.")
            break
        if not resp.ok:
            RUN_TELEMETRY["errors"][f"yt_popular_{resp.status_code}"] += 1
            print(f"[WARN] Popular search error ({query}): {resp.status_code}")
            continue
        time.sleep(0.8)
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
                "thumbnail": get_best_thumbnail(vid),
                "url": f"https://www.youtube.com/watch?v={vid}",
            }
    print(f"[POPULAR] Запросов: {len(picks)}, кандидатов: {len(found)}")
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
                timeout=15,
            )
        except requests.RequestException:
            continue
        if meta_resp.ok and meta_resp.json().get("items"):
            item_count = int(meta_resp.json()["items"][0]["contentDetails"].get("itemCount", 0))
            pl_state[pl_id] = {"count": item_count}
    return []


# --- ИСТОЧНИК 4: СУТОЧНЫЙ СТРАХОВОЧНЫЙ АУДИТ (UPLOADS UU...) ---
def collect_daily_audit_candidates(channels_cfg: dict, state: dict, seen_set: set[str]) -> list[dict]:
    now_ts = int(time.time())
    if not YT_API_KEY or (now_ts - state.get("last_audit_ts", 0)) < DAILY_AUDIT_INTERVAL_HOURS * 3600:
        return []

    print("[AUDIT] Запуск суточной страховочной проверки uploads-плейлистов...")
    cutoff = datetime.now(timezone.utc) - timedelta(hours=72)
    found: dict[str, dict] = {}
    checked = 0

    for region in ("ru", "en"):
        for ch in channels_cfg.get(region, []):
            cid = ch.get("id", "").strip()
            if not cid.startswith("UC") or checked >= 120:
                continue
            uploads_id = "UU" + cid[2:]
            checked += 1
            try:
                resp = requests.get(
                    "https://www.googleapis.com/youtube/v3/playlistItems",
                    params={"part": "snippet", "playlistId": uploads_id, "maxResults": 5, "key": YT_API_KEY},
                    timeout=12,
                )
            except requests.RequestException:
                continue
            if not resp.ok:
                continue
            for item in resp.json().get("items", []):
                sn = item.get("snippet", {})
                vid = sn.get("resourceId", {}).get("videoId")
                if not vid or vid in seen_set or vid in found:
                    continue
                pub_str = sn.get("publishedAt", "")
                if pub_str:
                    pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                    if pub_dt < cutoff:
                        continue
                found[vid] = {
                    "id": vid,
                    "title": html.unescape(sn.get("title", "")),
                    "channel": html.unescape(sn.get("channelTitle", ch["name"])),
                    "channel_id": cid,
                    "description": sn.get("description", ""),
                    "published_at": pub_str,
                    "region_hint": region,
                    "source": "rss",
                    "thumbnail": get_best_thumbnail(vid),
                    "url": f"https://www.youtube.com/watch?v={vid}",
                }

    state["last_audit_ts"] = now_ts
    print(f"[AUDIT] Проверено каналов: {checked}, донайдено видео: {len(found)}")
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
        resp = requests.get(url, headers=headers, timeout=12)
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
                        "thumbnail": get_best_thumbnail(vid),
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
        print("[WARN] beautifulsoup4 не установлен — добавьте его в requirements.txt.")
        return [], [], []

    tg_channels = load_telegram_channels(channels_cfg)
    if not tg_channels:
        return [], [], []

    known_usernames = {ch["username"].lower() for ch in tg_channels}
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_TG_POST_AGE_HOURS)
    video_map: dict[str, dict] = {}
    all_raw_posts: list[dict] = []
    all_forwards: list[tuple[str, str]] = []

    with ThreadPoolExecutor(max_workers=8) as pool:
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
    selected = LEARNER.select_batch(candidates, MAX_TG_BATCH_POSTS, lambda p: float(_priority(p)[0]))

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
        f"В планёрку: {len(selected)} (из {len(candidates)} с сигналами / {len(all_raw_posts)} свежих)"
    )
    return list(video_map.values()), selected, new_channel_suggestions


# --- ИСТОЧНИК 6: REDDIT ---
def collect_reddit_items(channels_cfg: dict, seen_videos: set[str], seen_news: set[str]) -> tuple[list[dict], list[dict]]:
    subs = channels_cfg.get("reddit_subs", [])
    if not subs:
        return [], []

    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_VIDEO_AGE_HOURS)
    headers = {"User-Agent": "python:osc.scout.bot:v2.7 (by /u/osc_news_scout)"}
    video_candidates: dict[str, dict] = {}
    news_candidates: list[dict] = []

    news_keywords = (
        "episode", "trailer", "teaser", "release", "premiere", "cancelled",
        "canceled", "reboot", "hiatus", "announced", "out now", "pilot", "official",
    )

    for sub in subs:
        url = f"https://old.reddit.com/r/{sub}/new.rss"
        try:
            resp = requests.get(url, headers=headers, timeout=12)
            if resp.status_code in (403, 429):
                print(f"[INFO] Reddit ({sub}) ограничил доступ ({resp.status_code}) — пропускаем.")
                time.sleep(2.0)
                continue
            resp.raise_for_status()
            root = ET.fromstring(resp.content)
        except Exception as exc:
            print(f"[WARN] Reddit RSS ({sub}): {exc}")
            time.sleep(2.0)
            continue

        for entry in root.findall("atom:entry", ATOM_NS):
            post_id = entry.findtext("atom:id", default="", namespaces=ATOM_NS)
            pub_str = entry.findtext("atom:updated", default="", namespaces=ATOM_NS)
            if pub_str:
                pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                if pub_dt < cutoff:
                    continue

            title = html.unescape(entry.findtext("atom:title", default="", namespaces=ATOM_NS))
            content_html = entry.findtext("atom:content", default="", namespaces=ATOM_NS)
            link_el = entry.find("atom:link", ATOM_NS)
            post_url = link_el.attrib.get("href", "") if link_el is not None else ""

            yt_match = YOUTUBE_URL_RE.search(content_html + " " + post_url)
            if yt_match:
                vid = yt_match.group(1)
                if vid not in seen_videos and vid not in video_candidates and not has_stop_word(title):
                    video_candidates[vid] = {
                        "id": vid,
                        "title": title,
                        "channel": f"r/{sub}",
                        "channel_id": "",
                        "description": re.sub(r"<[^>]+>", " ", content_html)[:600],
                        "published_at": pub_str,
                        "region_hint": "en",
                        "source": "reddit",
                        "thumbnail": get_best_thumbnail(vid),
                        "url": f"https://www.youtube.com/watch?v={vid}",
                    }
                continue

            nid = f"reddit:{post_id}"
            if nid in seen_news:
                continue
            low = title.lower()
            if any(kw in low for kw in news_keywords):
                img_m = re.search(r'https://(?:i\.redd\.it|preview\.redd\.it)/[^"\'\s<>]+', content_html)
                news_candidates.append(
                    {
                        "id": nid,
                        "source_name": f"Reddit r/{sub}",
                        "text": f"{title}\n\n{re.sub(r'<[^>]+>', ' ', content_html)[:800]}",
                        "image": html.unescape(img_m.group(0)) if img_m else "",
                        "url": post_url,
                        "region_hint": "en",
                    }
                )
        time.sleep(2.0)

    return list(video_candidates.values()), news_candidates[:12]


# --- ИСТОЧНИК 7: ВКЛАДКА «ЗАПИСИ» YOUTUBE ---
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


def collect_youtube_community_posts(
    channels_cfg: dict, seen_videos: set[str], seen_news: set[str]
) -> tuple[list[dict], list[dict]]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
        "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
        "Cookie": "CONSENT=YES+cb.20260101-01-p0.en+FX+111",
    }
    video_candidates: dict[str, dict] = {}
    news_candidates: list[dict] = []

    targets = [
        (region, ch)
        for region in ("ru", "en")
        for ch in channels_cfg.get(region, [])
        if ch.get("community") and ch.get("id", "").startswith("UC")
    ]

    for region, ch in targets[:25]:
        cid = ch["id"]
        try:
            resp = requests.get(f"https://www.youtube.com/channel/{cid}/posts", headers=headers, timeout=10)
            if not resp.ok:
                continue
            data = _extract_yt_initial_data(resp.text)
            if not data:
                continue
        except Exception:
            continue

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
                video_candidates[vid] = {
                    "id": vid,
                    "title": text[:100],
                    "channel": ch["name"],
                    "channel_id": cid,
                    "description": text,
                    "region_hint": region,
                    "source": "rss",
                    "thumbnail": get_best_thumbnail(vid),
                    "url": f"https://www.youtube.com/watch?v={vid}",
                }

            image_url = ""
            thumbs = (
                post.get("backstageAttachment", {})
                .get("backstageImageRenderer", {})
                .get("image", {})
                .get("thumbnails", [])
            )
            if thumbs:
                image_url = thumbs[-1].get("url", "")

            news_candidates.append(
                {
                    "id": nid,
                    "source_name": ch["name"],
                    "text": text[:1200],
                    "image": image_url,
                    "url": f"https://www.youtube.com/post/{post_id}",
                    "region_hint": region,
                }
            )

    return list(video_candidates.values()), news_candidates[:15]


# --- ИСТОЧНИК 8: BLUESKY ---
# --- ИСТОЧНИК: DISCORD-КАНАЛ С РАССЫЛКАМИ ---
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
            resp = requests.get(url, headers=headers, params={"limit": 30}, timeout=12)
            if not resp.ok:
                print(f"[WARN] Discord API ({channel_id}): {resp.status_code} {resp.text[:150]}")
                continue
            messages = resp.json()
        except Exception as exc:
            print(f"[WARN] Discord network error ({channel_id}): {exc}")
            continue

        for msg in messages:
            msg_id = str(msg.get("id", ""))
            nid = f"discord:{msg_id}"
            if not msg_id or nid in seen_news:
                continue

            # Пропускаем системные сообщения (например, «добавляет канал на этот канал»)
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

            # Если в анонсе есть ссылка на YouTube — отправляем в видео-конвейер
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
                        "thumbnail": get_best_thumbnail(vid),
                        "url": f"https://www.youtube.com/watch?v={vid}",
                        "tg_nid": nid,
                    }
                continue

            if not full_text:
                continue

            # Берём первую внешнюю ссылку из текста/эмбеда, если есть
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

    print(f"[DISCORD] Каналов: {len(DISCORD_CHANNEL_IDS)} | YouTube: {len(video_candidates)} | Новостей: {len(news_candidates)}")
    return list(video_candidates.values()), news_candidates[:15]

# --- ИСТОЧНИК 9: X / TWITTER (ЧЕРЕЗ RSS-МОСТЫ NITTER) ---
DEFAULT_NITTER_INSTANCES = [
    "https://xcancel.com",
    "https://nitter.poast.org",
    "https://nitter.privacyredirect.com",
    "https://lightbrd.com",
]
X_STATUS_RE = re.compile(r"/([A-Za-z0-9_]{1,15})/status/(\d+)")


def collect_twitter_rss_posts(
    channels_cfg: dict, seen_videos: set[str], seen_news: set[str]
) -> tuple[list[dict], list[dict]]:
    handles = [h.strip().lstrip("@") for h in channels_cfg.get("twitter_handles", []) if h.strip()]
    if not handles:
        return [], []

    instances = [
        u.strip().rstrip("/")
        for u in (channels_cfg.get("nitter_instances") or DEFAULT_NITTER_INSTANCES)
        if u.strip()
    ]
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_VIDEO_AGE_HOURS)
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
        "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
    }

    video_candidates: dict[str, dict] = {}
    news_candidates: list[dict] = []
    working_instances = list(instances)

    for handle in handles:
        root = None
        for idx, base_url in enumerate(list(working_instances)):
            rss_url = base_url.format(handle=handle) if "{handle}" in base_url else f"{base_url}/{handle}/rss"
            try:
                resp = requests.get(rss_url, headers=headers, timeout=8)
                if resp.ok and "<item>" in resp.text:
                    root = ET.fromstring(resp.content)
                    # Поднимаем живое зеркало наверх, чтобы не тратить время на мёртвые
                    if idx > 0:
                        working_instances.insert(0, working_instances.pop(idx))
                    break
            except Exception:
                continue

        if root is None:
            print(f"[WARN] X/RSS (@{handle}): ни одно зеркало не ответило.")
            continue

        for item in root.findall("./channel/item")[:8]:
            title = (item.findtext("title") or "").strip()
            # Пропускаем обычные реплаи, чтобы не тащить переписки в ленту
            if title.startswith("R to @"):
                continue

            pub_str = (item.findtext("pubDate") or "").strip()
            if pub_str:
                try:
                    pub_dt = parsedate_to_datetime(pub_str)
                    if pub_dt.tzinfo is None:
                        pub_dt = pub_dt.replace(tzinfo=timezone.utc)
                    if pub_dt < cutoff:
                        continue
                except Exception:
                    pass

            raw_link = (item.findtext("link") or item.findtext("guid") or "").strip()
            m_status = X_STATUS_RE.search(raw_link)
            if m_status:
                author_u, status_id = m_status.group(1), m_status.group(2)
                nid = f"x:{status_id}"
                clean_url = f"https://x.com/{author_u}/status/{status_id}"
            else:
                nid = f"x:{raw_link}"
                clean_url = raw_link

            if not raw_link or nid in seen_news:
                continue

            desc_html = item.findtext("description") or ""
            yt_m = YOUTUBE_URL_RE.search(desc_html + " " + title)
            if yt_m and yt_m.group(1) not in seen_videos:
                vid = yt_m.group(1)
                video_candidates[vid] = {
                    "id": vid,
                    "title": title[:120] or f"@{handle}",
                    "channel": f"@{handle} (X)",
                    "channel_id": "",
                    "description": re.sub(r"<[^>]+>", " ", desc_html)[:800],
                    "region_hint": "en",
                    "source": "twitter",
                    "thumbnail": get_best_thumbnail(vid),
                    "url": f"https://www.youtube.com/watch?v={vid}",
                }
                continue

            img_m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', desc_html, flags=re.I)
            image_url = html.unescape(img_m.group(1)) if img_m else ""
            clean_text = html.unescape(re.sub(r"<[^>]+>", " ", desc_html))
            clean_text = re.sub(r"\s+", " ", clean_text).strip() or title

            news_candidates.append(
                {
                    "id": nid,
                    "source_name": f"X @{handle}",
                    "text": clean_text[:1200],
                    "image": image_url,
                    "url": clean_url,
                    "region_hint": "en",
                }
            )

    print(f"[X/RSS] Аккаунтов: {len(handles)} | YouTube: {len(video_candidates)} | Новостей: {len(news_candidates)}")
    return list(video_candidates.values()), news_candidates[:12]


# --- ИИ-ФИЛЬТРЫ GEMINI ---
def _gemini_structured_call(client: genai.Client, contents: list, schema: type[BaseModel]) -> Any:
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
                return schema.model_validate_json(resp.text)
            except Exception as exc:
                err_str = str(exc)
                print(f"[WARN] Gemini ({model_name}, попытка {attempt}): {err_str[:160]}")
                if any(code in err_str for code in ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED")):
                    time.sleep(3 * attempt)
                    continue
                break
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
        "Ты — редактор новостного Telegram-канала об обжект-шоу (Object Shows / OSC / РУОШ, "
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
        "какие у него стиль, сеттинг, юмор или особенности (например: «Проект отличается...» / "
        "«Серия сочетает...»). Комментарии используй только как дополнение к описанию шоу, "
        "не пиши шаблонные «Зрители в восторге» / «Фандом в восторге» и не спойлери сюжет/голосование.\n"
        "- headline_ru: короткий заголовок КАПСОМ, например «CITYWIDE OBJECT SHOW: GOOD MORNING, CITY!» "
        "или «A SATURATED OBJECT SHOW 1 ЭПИЗОД».\n"
        "- confidence: твоя уверенность (0–100) в значении is_object_show.\n\n"
        f"Название: {video['title']}\n"
        f"Канал: {video['channel']}\n"
        f"Длительность: {format_duration(video.get('duration', 0))}\n"
        f"Статус премьеры: {video.get('live_status', 'none')}\n"
        f"Описание: {video.get('description', '')[:900]}"
        f"{comments_block}"
        + LEARNER.examples_block("video")
    )

    contents: list = [prompt]
    try:
        img_resp = requests.get(video["thumbnail"], timeout=10)
        if img_resp.ok and img_resp.content:
            contents.append(types.Part.from_bytes(data=img_resp.content, mime_type="image/jpeg"))
    except Exception:
        pass

    return _gemini_structured_call(client, contents, VideoVerdict)


def evaluate_news_with_gemini(client: genai.Client, item: dict) -> NewsVerdict | None:
    prompt = (
        "Ты — строгий редактор новостного Telegram-канала об обжект-шоу (OSC / РУОШ). "
        "Определи, является ли этот пост ВАЖНОЙ НОВОСТЬЮ об обжект-шоу для комьюнити.\n\n"
        "is_important_news = true: дата выхода, тизер/кадр серии, анонс нового шоу, ребут, "
        "крупный кемп/кастинг, перенос/заморозка/закрытие шоу, громкая драма/разоблачение.\n"
        "is_important_news = false: личный оффтоп, обычные арты/скетчи, мемы, шитпосты, ВП.\n\n"
        "- headline_ru: короткий заголовок КАПСОМ.\n"
        "- summary_ru: 1–2 чётких предложения на русском с сутью новости.\n\n"
        f"Источник: {item['source_name']}\n"
        f"Текст поста:\n{item['text']}"
        + LEARNER.examples_block("news")
    )

    contents: list = [prompt]
    if item.get("image"):
        try:
            img_resp = requests.get(item["image"], timeout=10)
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
        "Ты — главред новостного Telegram-канала об обжект-шоу (РУОШ / OSC). "
        "Ниже — лента свежих постов из Telegram-каналов комьюнити.\n\n"
        "Задача: выбери от 0 до 7 РЕАЛЬНО ВАЖНЫХ инфоповодов для всего комьюнити:\n"
        "1. релиз — анонсы, даты выхода, тизеры и кадры серий/трейлеров/пилотов;\n"
        "2. драма — разоблачения (доки), извинения, конфликты, уход ключевых участников;\n"
        "3. производство — прогресс серий (%), смена стиля/команды, кастинги озвучки, заморозка/закрытие;\n"
        "4. ивент — сходки, реэнимейты, конкурсы, коллабы, крупные стримы, выход фан-игр;\n"
        "5. мета — взломы, баны, переезды крупных каналов, возвращение с долгого реста;\n"
        "6. тренд — событие, о котором одновременно заговорили несколько каналов (сигнал ЭХО).\n\n"
        "Правила:\n"
        "- Если несколько постов рассказывают об одном и том же событии — ОБЪЕДИНИ их в один пункт "
        "и перечисли все их номера в post_indices.\n"
        "- ЖЁСТКО ИГНОРИРУЙ: личный дневник, жалобы на учёбу/жизнь, обычные арты/скетчи, шитпосты, "
        "мемы, ВП, наборы админов в мелкие каналы, новости других фандомов (не про ОШ).\n"
        "- Если ничего важного нет — верни пустой список items: [].\n"
        "- headline_ru: короткий заголовок КАПСОМ.\n"
        "- summary_ru: 1–2 живых и точных предложения на русском с сутью новости.\n\n"
        "ЛЕНТА ПОСТОВ:\n" + "\n".join(lines)
        + LEARNER.examples_block("news")
    )
    return _gemini_structured_call(client, [prompt], NewsDigest)


def vet_channel_with_gemini(
    client: genai.Client, name: str, titles: list[str], ref_names: list[str]
) -> tuple[bool, int, str] | None:
    prompt = (
        "Ты — редактор новостного Telegram-канала об обжект-шоу (Object Shows / OSC / РУОШ). "
        "Определи, публикует ли YouTube-канал ПРЕИМУЩЕСТВЕННО оригинальные обжект-шоу "
        "(эпизоды, пилоты, трейлеры, интро, анонсы кемпов). Не подходят: летсплеи, Gacha, "
        "реакции, нарезки, мемы, игрушки, случайные каналы.\n\n"
        f"Каналы-ориентиры из сообщества: {', '.join(ref_names) or '—'}\n"
        f"Канал: {name}\n"
        "Последние ролики:\n- " + "\n- ".join(titles)
    )
    verdict = _gemini_structured_call(client, [prompt], ChannelVetting)
    if verdict is None:
        return None
    return verdict.is_object_show_channel, verdict.confidence, verdict.region


def gate_decision(video: dict, verdict: VideoVerdict | None, gemini_client: Any, chan_entry: dict | None) -> str:
    if has_stop_word(video.get("title", "")):
        return "reject"
    strict = video["source"] != "rss" or LEARNER.rss_needs_gate(chan_entry)
    if strict:
        if gemini_client and verdict is None:
            return "retry"
        thr = LEARNER.video_threshold(AI_VIDEO_CONFIDENCE, video.get("channel_id", ""))
        if not verdict or not verdict.is_object_show or verdict.confidence < thr:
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
            resp = requests.post(url, json=payload, timeout=25)
            if resp.status_code == 429:
                wait = int(resp.json().get("parameters", {}).get("retry_after", 3))
                print(f"[WARN] Telegram 429 ({method}), ждём {wait}с...")
                time.sleep(wait + 1)
                continue
            if resp.status_code >= 500 and attempt < retries:
                time.sleep(2 * attempt)
                continue
            return resp
        except requests.RequestException as exc:
            print(f"[WARN] Telegram сетевая ошибка ({method}, попытка {attempt}/{retries}): {exc}")
            time.sleep(2 * attempt)
    return None


def _send_preview_then_clip_carousel(
    headline: str,
    author: str,
    summary: str,
    url: str,
    image_url: str,
    clip_path: Path,
    cta_label: str = "СМОТРЕТЬ",
) -> bool:
    """Отправляет карусель (sendMediaGroup): 1-й элемент — превью с подписью, 2-й — видео-фрагмент."""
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
                    timeout=60,
                )
            if resp.status_code == 429:
                wait = int(resp.json().get("parameters", {}).get("retry_after", 3))
                time.sleep(wait + 1)
                continue
            if resp.ok:
                return True
            print(f"[WARN] sendMediaGroup ответ: {resp.status_code} {resp.text[:220]}")
            break
        except requests.RequestException as exc:
            print(f"[WARN] sendMediaGroup сетевая ошибка (попытка {attempt}): {exc}")
            time.sleep(2)
    return False


def _send_rich_card(
    headline: str,
    author: str,
    summary: str,
    url: str,
    image_url: str = "",
    cta_label: str = "СМОТРЕТЬ",
    extra_links: list[tuple[str, str]] | None = None,
) -> bool:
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
            return True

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
        return True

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
            return True
    r4 = _tg_post("sendMessage", {**base_payload, "text": fallback, "parse_mode": "HTML"})
    if r4 is not None and r4.ok:
        return True

    print(f"[ERROR] Не удалось доставить пост в Telegram: {headline}")
    return False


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

    # Карусель: 1-й кадр — превью с текстом, 2-й — видео-фрагмент момента
    if clip_path is not None and clip_path.exists() and video.get("thumbnail"):
        if _send_preview_then_clip_carousel(
            headline=headline,
            author=video["channel"],
            summary=summary,
            url=video["url"],
            image_url=video["thumbnail"],
            clip_path=clip_path,
            cta_label=cta,
        ):
            return True

    return _send_rich_card(
        headline=headline,
        author=video["channel"],
        summary=summary,
        url=video["url"],
        image_url=video["thumbnail"],
        cta_label=cta,
    )


# --- ОБРАБОТКА ПРЕМЬЕР И ОСНОВНОЙ ЦИКЛ ---
def process_due_premieres(state: dict, gemini_client: genai.Client | None, work_dir: Path) -> int:
    premieres = state.get("premieres", {})
    if not premieres:
        return 0

    details = fetch_video_details(list(premieres.keys()))
    sent = 0
    now = datetime.now(timezone.utc)

    for vid in list(premieres.keys()):
        meta = premieres[vid]
        info = details.get(vid)
        if not info:
            sched = meta.get("scheduled", "")
            if sched:
                dt = datetime.fromisoformat(sched.replace("Z", "+00:00"))
                if now - dt > timedelta(hours=48):
                    premieres.pop(vid, None)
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
            "thumbnail": get_best_thumbnail(vid),
            "url": f"https://www.youtube.com/watch?v={vid}",
        }
        if is_short_or_junk(video):
            premieres.pop(vid, None)
            state["seen"].append(vid)
            continue

        comments = fetch_top_comments(vid) if info.get("comment_count", 0) > 0 else []
        verdict = evaluate_video_with_gemini(gemini_client, video, comments) if gemini_client else None
        clip = extract_interesting_clip(video, comments, work_dir)
        if video.get("_is_vertical_short"):
            premieres.pop(vid, None)
            state["seen"].append(vid)
            continue

        if send_video_to_telegram(video, verdict, is_premiere=False, clip_path=clip):
            premieres.pop(vid, None)
            state["seen"].append(vid)
            LEARNER.record_video_sent(video, verdict, video["source"])
            sent += 1
        time.sleep(0.8)

    return sent


def run(mode: str) -> None:
    global LEARNER
    state = load_state()
    LEARNER = learning.Learner.load()
    channels_cfg = resolve_channels(load_channels())
    seen_set = set(state["seen"])
    seen_news_set = set(state["seen_news"])
    gemini_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

    chan_by_id = {
        ch.get("id", ""): ch for r in ("ru", "en") for ch in channels_cfg.get(r, []) if ch.get("id")
    }
    channels_modified = False
    video_candidates_map: dict[str, dict] = {}
    tg_batch_posts: list[dict] = []
    other_news_candidates: list[dict] = []
    tg_channel_suggestions: list[str] = []
    sent_videos = 0
    sent_news = 0
    failed_sends = 0
    clips_made = 0

    with tempfile.TemporaryDirectory(prefix="osc_clips_") as tmp_dir:
        work_dir = Path(tmp_dir)
        try:
            if mode == "rss":
                released_premieres = process_due_premieres(state, gemini_client, work_dir)
                seen_set.update(state["seen"])
                if released_premieres:
                    print(f"[PREMIERE] Опубликовано вышедших премьер: {released_premieres}")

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

                a_vids, a_news = [], []
                try:
                    import auto_scouts
                    a_vids, a_news, a_stats = auto_scouts.run_auto_scouts(channels_cfg, seen_set, seen_news_set)
                    RUN_TELEMETRY["auto_scouts"] = a_stats
                    print(f"[AUTO-SCOUTS] Видео: {len(a_vids)} | Новостей: {len(a_news)} | {a_stats}")
                except Exception as exc:
                    RUN_TELEMETRY["errors"]["auto_scouts_crash"] += 1
                    print(f"[WARN] auto_scouts error: {exc}")

                RUN_TELEMETRY["yields"] = {
                    "tg_vids": len(t_vids),
                    "tg_posts": len(tg_batch_posts),
                    "yt_community": len(c_vids) + len(c_news),
                    "discord": len(d_vids) + len(d_news),
                    "auto_scouts": len(a_vids) + len(a_news),
                }

                for v in t_vids + c_vids + d_vids + a_vids:
                    video_candidates_map.setdefault(v["id"], v)
                other_news_candidates.extend(c_news + d_news + a_news)

            # --- 1. ВИДЕО ---
            candidates = list(video_candidates_map.values())
            details = fetch_video_details([c["id"] for c in candidates]) if candidates else {}

            for video in candidates:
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
                    print(f"[SKIP old] {video['title']} ({video.get('published_at', '')})")
                    continue

                if is_short_or_junk(video):
                    state["seen"].append(vid)
                    seen_set.add(vid)
                    print(f"[SKIP short] {video['title']} ({video.get('duration', 0)}s)")
                    continue

                if video["source"] == "popular" and video.get("views", 0) < POPULAR_MIN_VIEWS:
                    continue

                if video.get("live_status") == "upcoming":
                    if vid in state["premieres"]:
                        continue
                    verdict = evaluate_video_with_gemini(gemini_client, video) if gemini_client else None
                    if gemini_client:
                        decision = gate_decision(video, verdict, gemini_client, chan_by_id.get(video.get("channel_id", "")))
                        if decision == "retry":
                            continue
                        if decision == "reject":
                            state["seen"].append(vid)
                            seen_set.add(vid)
                            LEARNER.note_video_rejected(video.get("channel_id", ""), video.get("channel", ""))
                            continue
                    if send_video_to_telegram(video, verdict, is_premiere=True):
                        state["premieres"][vid] = {
                            "scheduled": video.get("scheduled_start", ""),
                            "title": video["title"],
                            "channel": video["channel"],
                            "region_hint": video["region_hint"],
                            "source": video["source"],
                        }
                        if verdict and maybe_auto_add_channel(channels_cfg, video, verdict):
                            channels_modified = True
                        sent_videos += 1
                    else:
                        failed_sends += 1
                    time.sleep(1.0)
                    continue

                comments = fetch_top_comments(vid) if video.get("comment_count", 0) > 0 else []
                verdict = None
                if gemini_client:
                    verdict = evaluate_video_with_gemini(gemini_client, video, comments)
                    time.sleep(1.2)

                decision = gate_decision(video, verdict, gemini_client, chan_by_id.get(video.get("channel_id", "")))
                if decision == "retry":
                    print(f"[RETRY LATER] ИИ не ответил для {video['title']}, оставляем на следующий цикл.")
                    continue
                if decision == "reject":
                    state["seen"].append(vid)
                    seen_set.add(vid)
                    LEARNER.note_video_rejected(video.get("channel_id", ""), video.get("channel", ""))
                    print(f"[SKIP AI {video['source']}] {video['title']}")
                    continue
                if video["source"] != "rss":
                    if LEARNER.is_duplicate(video["title"], 0.7):
                        state["seen"].append(vid)
                        seen_set.add(vid)
                        print(f"[SKIP дубль] {video['title']}")
                        continue
                    if maybe_auto_add_channel(channels_cfg, video, verdict):
                        channels_modified = True

                clip_path: Path | None = None
                if clips_made < MAX_CLIPS_PER_RUN:
                    clip_path = extract_interesting_clip(video, comments, work_dir)
                    if video.get("_is_vertical_short"):
                        state["seen"].append(vid)
                        seen_set.add(vid)
                        print(f"[SKIP vertical short] {video['title']}")
                        continue
                    if clip_path is not None:
                        clips_made += 1

                if send_video_to_telegram(video, verdict, is_premiere=False, clip_path=clip_path):
                    state["seen"].append(vid)
                    seen_set.add(vid)
                    LEARNER.record_video_sent(video, verdict, video["source"])
                    sent_videos += 1
                else:
                    failed_sends += 1
                    print(f"[RETRY LATER] Не отправилось в Telegram, повторим в след. цикле: {video['title']}")
                time.sleep(0.6)

            # --- 2. ПАКЕТНАЯ ПЛАНЁРКА ПО TELEGRAM-КАНАЛАМ ---
            if tg_batch_posts and gemini_client:
                digest = evaluate_tg_batch_with_gemini(gemini_client, tg_batch_posts)
                if digest is not None:
                    unsent_ids: set[str] = set()
                    picks: list[tuple[list[dict], int, str]] = []

                    for d_item in digest.items:
                        valid_posts = [
                            tg_batch_posts[i - 1]
                            for i in d_item.post_indices
                            if 1 <= i <= len(tg_batch_posts)
                        ]
                        if not valid_posts:
                            continue

                        primary = next((p for p in valid_posts if p.get("image")), valid_posts[0])
                        echo = len({p.get("channel_username", "").lower() for p in valid_posts})
                        thr = LEARNER.news_threshold(
                            AI_NEWS_CONFIDENCE, learning.tg_key(primary.get("channel_username", "")), echo
                        )
                        if d_item.confidence < thr:
                            continue
                        if LEARNER.is_duplicate(d_item.headline_ru, 0.6):
                            print(f"[SKIP дубль] {d_item.headline_ru}")
                            continue

                        extra = [
                            (p["source_name"], p["url"])
                            for p in valid_posts
                            if p["url"] != primary["url"]
                        ]
                        if _send_rich_card(
                            headline=d_item.headline_ru,
                            author=primary["source_name"],
                            summary=d_item.summary_ru,
                            url=primary["url"],
                            image_url=primary.get("image", ""),
                            cta_label="ЧИТАТЬ ИСТОЧНИК",
                            extra_links=extra,
                        ):
                            sent_news += 1
                            LEARNER.remember_headline(d_item.headline_ru)
                            picks.append((valid_posts, echo, d_item.headline_ru))
                        else:
                            failed_sends += 1
                            unsent_ids.update(p["id"] for p in valid_posts)
                        time.sleep(0.6)

                    LEARNER.note_tg_batch(tg_batch_posts, picks)

                    for p in tg_batch_posts:
                        if p["id"] not in unsent_ids and p["id"] not in seen_news_set:
                            state["seen_news"].append(p["id"])
                            seen_news_set.add(p["id"])

            # --- 3. ОСТАЛЬНЫЕ ТЕКСТОВЫЕ НОВОСТИ (COMMUNITY / REDDIT / BLUESKY) ---
            if other_news_candidates and gemini_client:
                for item in other_news_candidates:
                    nid = item["id"]
                    if nid in seen_news_set:
                        continue
                    n_verdict = evaluate_news_with_gemini(gemini_client, item)
                    time.sleep(1.2)
                    if n_verdict is None:
                        continue
                    n_thr = LEARNER.news_threshold(AI_NEWS_CONFIDENCE, learning.news_key(item["source_name"]))
                    if not n_verdict.is_important_news or n_verdict.confidence < n_thr:
                        state["seen_news"].append(nid)
                        seen_news_set.add(nid)
                        LEARNER.note_news(item, False)
                        continue
                    if LEARNER.is_duplicate(n_verdict.headline_ru, 0.6):
                        state["seen_news"].append(nid)
                        seen_news_set.add(nid)
                        LEARNER.note_news(item, False)
                        print(f"[SKIP дубль] {n_verdict.headline_ru}")
                        continue

                    if _send_rich_card(
                        headline=n_verdict.headline_ru,
                        author=item["source_name"],
                        summary=n_verdict.summary_ru,
                        url=item["url"],
                        image_url=item.get("image", ""),
                        cta_label="ЧИТАТЬ ИСТОЧНИК",
                    ):
                        state["seen_news"].append(nid)
                        seen_news_set.add(nid)
                        LEARNER.remember_headline(n_verdict.headline_ru)
                        LEARNER.note_news(item, True)
                        sent_news += 1
                    else:
                        failed_sends += 1
                    time.sleep(0.6)

            # --- 4. ПРЕДЛОЖЕНИЯ НОВЫХ ТГ-КАНАЛОВ ---
            if tg_channel_suggestions and LEARNER.enabled:
                LEARNER.add_tg_trials(tg_channel_suggestions)
            elif tg_channel_suggestions:
                base_payload: dict = {"chat_id": TG_CHAT_ID, "parse_mode": "HTML"}
                if TG_THREAD_ID:
                    base_payload["message_thread_id"] = int(TG_THREAD_ID)
                links = "\n".join(f"• <a href=\"https://t.me/{u}\">@{u}</a>" for u in tg_channel_suggestions[:10])
                _tg_post(
                    "sendMessage",
                    {
                        **base_payload,
                        "text": f"📡 <b>В сетке часто репостят новые каналы — добавить в telegram_channels.json?</b>\n\n{links}",
                        "disable_web_page_preview": True,
                    },
                )

            # --- 5. ФОНОВОЕ САМООБУЧЕНИЕ ---
            if mode == "search":
                vet_fn = (
                    (lambda n, t, r: vet_channel_with_gemini(gemini_client, n, t, r)) if gemini_client else None
                )
                if LEARNER.review(YT_API_KEY, channels_cfg, vet_fn, MAX_CHANNELS_PER_REGION):
                    channels_modified = True
        finally:
            if channels_modified:
                save_channels(channels_cfg)
            save_state(state)

            saved_evolve_mem = ""
            if REPORT_FILE.exists():
                raw_rep = REPORT_FILE.read_text(encoding="utf-8")
                if EVOLVE_MEM_START in raw_rep and EVOLVE_MEM_END in raw_rep:
                    saved_evolve_mem = (
                        EVOLVE_MEM_START
                        + raw_rep.split(EVOLVE_MEM_START, 1)[1].split(EVOLVE_MEM_END, 1)[0]
                        + EVOLVE_MEM_END
                    )

            LEARNER.save()

            if saved_evolve_mem and REPORT_FILE.exists():
                new_rep = REPORT_FILE.read_text(encoding="utf-8").rstrip()
                if EVOLVE_MEM_START not in new_rep:
                    REPORT_FILE.write_text(f"{new_rep}\n\n{saved_evolve_mem}\n", encoding="utf-8")

            try:
                hist = json.loads(METRICS_FILE.read_text(encoding="utf-8")) if METRICS_FILE.exists() else []
                hist.append({
                    "ts": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                    "mode": mode,
                    "sent_videos": sent_videos,
                    "sent_news": sent_news,
                    "errors": dict(RUN_TELEMETRY["errors"]),
                    "yields": RUN_TELEMETRY["yields"],
                    "auto_scouts": RUN_TELEMETRY["auto_scouts"],
                })
                METRICS_FILE.write_text(json.dumps(hist[-25:], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            except Exception as exc:
                print(f"[WARN] Не удалось записать run_metrics.json: {exc}")
            print(
                f"[{mode}] Завершено. Видео отправлено: {sent_videos}, новостей отправлено: {sent_news}, "
                f"вырезок: {clips_made}, ошибок отправки: {failed_sends}"
            )

    if failed_sends:
        raise SystemExit(f"Не доставлено сообщений в Telegram: {failed_sends}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["rss", "search", "telegram"], required=True)
    args = parser.parse_args()
    run(args.mode)
