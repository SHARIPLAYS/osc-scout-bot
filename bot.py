import argparse
import html
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

import requests
from google import genai
from google.genai import types
from pydantic import BaseModel

# --- КОНФИГУРАЦИЯ ---
TG_TOKEN = os.environ["TG_TOKEN"]
TG_CHAT_ID = os.environ["TG_CHAT_ID"]
TG_THREAD_ID = os.environ.get("TG_THREAD_ID", "").strip()
YT_API_KEY = os.environ.get("YT_API_KEY", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

WATCH_EMOJI_ID = "5341668817653226478"
GEMINI_MODEL = "gemini-3.5-flash-lite"

SEEN_FILE = Path("seen_videos.json")
CHANNELS_FILE = Path("channels.json")

MAX_VIDEO_AGE_HOURS = 24       # Не спамить старыми роликами при первом запуске
MIN_DURATION_SECONDS = 62      # Отсекаем Shorts (кроме трейлеров/тизеров)
TRAILER_MIN_SECONDS = 25       # Минимальная длина для трейлеров и интро
AI_CONFIDENCE_THRESHOLD = 70   # Порог уверенности ИИ (0–100)
MAX_SEEN_HISTORY = 3000        # Сколько ID хранить в базе

SEARCH_QUERIES = {
    "ru": [
        "обжект шоу 1 серия",
        "обжект шоу эпизод",
        "обжект шоу трейлер",
        "#обжектшоу",
        "#руош",
    ],
    "en": [
        "object show episode 1",
        "object show trailer",
        "new object show pilot",
        "#objectshow episode",
        "#osc object show",
    ],
}

STOP_WORDS = (
    "edit", "эдит", "gacha", "гача", "roblox", "роблокс",
    "minecraft", "майнкрафт", "reaction", "реакция", "tier list",
    "тир лист", "compilation", "компиляция", "tiktok", "тикток",
    "meme", "мемы", "ranking", "speedpaint", "спидпеинт",
)

TRAILER_WORDS = (
    "trailer", "teaser", "intro", "sneak peek",
    "трейлер", "тизер", "интро", "анонс",
)

ATOM_NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}


class VideoVerdict(BaseModel):
    is_object_show: bool
    region: Literal["ru", "en", "other"]
    category: Literal["эпизод", "трейлер", "интро", "кемп", "другое"]
    confidence: int
    headline_ru: str
    summary_ru: str


# --- ХРАНИЛИЩЕ ---
def load_seen() -> list[str]:
    if not SEEN_FILE.exists():
        return []
    data = json.loads(SEEN_FILE.read_text(encoding="utf-8"))
    return data.get("seen", [])


def save_seen(seen_list: list[str]) -> None:
    trimmed = seen_list[-MAX_SEEN_HISTORY:]
    SEEN_FILE.write_text(
        json.dumps({"seen": trimmed}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


# --- АВТОКОНВЕРТЕР VIDEO / HANDLE -> UC... ID ---
def extract_video_id(value: str) -> str:
    value = value.strip()
    m = re.search(r"(?:v=|youtu\.be/|shorts/)([A-Za-z0-9_-]{11})", value)
    return m.group(1) if m else value


def resolve_channels(channels_cfg: dict) -> dict:
    """Превращает записи с 'video' или 'handle' в точные UC... ID и сохраняет channels.json."""
    if not YT_API_KEY:
        return channels_cfg

    changed = False

    # 1. Собираем все видео для пачечного запроса videos.list (50 шт = 1 ед. квоты)
    pending_videos: list[tuple[str, dict, str]] = []
    for region in ("ru", "en"):
        for ch in channels_cfg.get(region, []):
            if not ch.get("id") and ch.get("video"):
                vid = extract_video_id(ch["video"])
                pending_videos.append((region, ch, vid))

    if pending_videos:
        vid_map: dict[str, tuple[str, str]] = {}
        unique_vids = list({vid for _, _, vid in pending_videos})
        for i in range(0, len(unique_vids), 50):
            chunk = unique_vids[i : i + 50]
            resp = requests.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={"part": "snippet", "id": ",".join(chunk), "key": YT_API_KEY},
                timeout=15,
            )
            if not resp.ok:
                print(f"[WARN] resolve videos error: {resp.status_code} {resp.text[:200]}")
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
            else:
                print(f"[WARN] Видео недоступно/удалено, канал не определён: {ch.get('name')} ({vid})")

    # 2. Раскрываем записи с 'handle' (1 ед. квоты на канал)
    for region in ("ru", "en"):
        for ch in channels_cfg.get(region, []):
            if not ch.get("id") and ch.get("handle"):
                handle = ch["handle"].strip().lstrip("@")
                resp = requests.get(
                    "https://www.googleapis.com/youtube/v3/channels",
                    params={"part": "snippet", "forHandle": handle, "key": YT_API_KEY},
                    timeout=15,
                )
                if resp.ok and resp.json().get("items"):
                    cid = resp.json()["items"][0]["id"]
                    ch["id"] = cid
                    ch.pop("handle", None)
                    changed = True
                else:
                    print(f"[WARN] Не удалось найти handle @{handle}: {resp.status_code}")

    # 3. Убираем дубликаты каналов по UC... ID внутри каждого региона
    if changed:
        for region in ("ru", "en"):
            deduped = []
            seen_cids: set[str] = set()
            for ch in channels_cfg.get(region, []):
                cid = ch.get("id", "").strip()
                if cid:
                    if cid in seen_cids:
                        continue
                    seen_cids.add(cid)
                deduped.append(ch)
            channels_cfg[region] = deduped

        CHANNELS_FILE.write_text(
            json.dumps(channels_cfg, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print("[INFO] channels.json обновлён: видео и handle конвертированы в UC ID.")

    return channels_cfg


# --- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ---
def parse_iso_duration(iso_dur: str) -> int:
    match = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso_dur or "")
    if not match:
        return 0
    h, m, s = (int(x) if x else 0 for x in match.groups())
    return h * 3600 + m * 60 + s


def format_duration(seconds: int) -> str:
    if seconds <= 0:
        return "неизвестно"
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def get_best_thumbnail(video_id: str) -> str:
    maxres = f"https://i.ytimg.com/vi/{video_id}/maxresdefault.jpg"
    try:
        r = requests.head(maxres, timeout=5)
        if r.status_code == 200:
            return maxres
    except Exception:
        pass
    return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"


def has_stop_word(title: str) -> bool:
    low = title.lower()
    return any(word in low for word in STOP_WORDS)


def is_short_filtered(title: str, duration: int) -> bool:
    if duration == 0:
        return False
    low = title.lower()
    is_trailer = any(w in low for w in TRAILER_WORDS)
    min_allowed = TRAILER_MIN_SECONDS if is_trailer else MIN_DURATION_SECONDS
    return duration < min_allowed


def fetch_video_details(video_ids: list[str]) -> dict[str, dict]:
    if not YT_API_KEY or not video_ids:
        return {}

    details: dict[str, dict] = {}
    for i in range(0, len(video_ids), 50):
        chunk = video_ids[i : i + 50]
        resp = requests.get(
            "https://www.googleapis.com/youtube/v3/videos",
            params={
                "part": "contentDetails,snippet,statistics",
                "id": ",".join(chunk),
                "key": YT_API_KEY,
            },
            timeout=15,
        )
        if not resp.ok:
            print(f"[WARN] videos.list error: {resp.status_code} {resp.text[:200]}")
            continue
        for item in resp.json().get("items", []):
            vid = item["id"]
            snippet = item.get("snippet", {})
            details[vid] = {
                "duration": parse_iso_duration(item.get("contentDetails", {}).get("duration", "")),
                "description": snippet.get("description", ""),
                "views": int(item.get("statistics", {}).get("viewCount", 0)),
            }
    return details


# --- ИСТОЧНИК 1: RSS ИЗВЕСТНЫХ КАНАЛОВ ---
def collect_rss_candidates(seen_set: set[str]) -> list[dict]:
    if not CHANNELS_FILE.exists():
        return []
    channels_cfg = json.loads(CHANNELS_FILE.read_text(encoding="utf-8"))
    channels_cfg = resolve_channels(channels_cfg)

    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_VIDEO_AGE_HOURS)
    candidates = []
    session = requests.Session()

    for region in ("ru", "en"):
        for ch in channels_cfg.get(region, []):
            cid = ch.get("id", "").strip()
            if not cid or not cid.startswith("UC"):
                continue

            url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
            try:
                resp = session.get(url, timeout=12)
                resp.raise_for_status()
                root = ET.fromstring(resp.content)
            except Exception as exc:
                print(f"[WARN] RSS ошибка для {ch.get('name')}: {exc}")
                continue

            for entry in root.findall("atom:entry", ATOM_NS):
                vid = entry.findtext("yt:videoId", default="", namespaces=ATOM_NS)
                if not vid or vid in seen_set:
                    continue

                pub_str = entry.findtext("atom:published", default="", namespaces=ATOM_NS)
                if pub_str:
                    pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                    if pub_dt < cutoff:
                        continue

                title = entry.findtext("atom:title", default="", namespaces=ATOM_NS)
                author = entry.findtext("atom:author/atom:name", default=ch["name"], namespaces=ATOM_NS)
                desc = entry.findtext("media:group/media:description", default="", namespaces=ATOM_NS)

                candidates.append(
                    {
                        "id": vid,
                        "title": title,
                        "channel": author,
                        "description": desc,
                        "region_hint": region,
                        "source": "rss",
                        "thumbnail": get_best_thumbnail(vid),
                        "url": f"https://www.youtube.com/watch?v={vid}",
                    }
                )
    return candidates


# --- ИСТОЧНИК 2: ПОИСК YOUTUBE API ---
def collect_search_candidates(seen_set: set[str]) -> list[dict]:
    if not YT_API_KEY:
        raise RuntimeError("YT_API_KEY не задан для режима поиска.")

    published_after = (
        datetime.now(timezone.utc) - timedelta(hours=MAX_VIDEO_AGE_HOURS)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")

    found_by_id: dict[str, dict] = {}
    for region, queries in SEARCH_QUERIES.items():
        for query in queries:
            params = {
                "part": "snippet",
                "type": "video",
                "order": "date",
                "maxResults": 10,
                "publishedAfter": published_after,
                "q": query,
                "key": YT_API_KEY,
            }
            if region == "ru":
                params["relevanceLanguage"] = "ru"

            resp = requests.get(
                "https://www.googleapis.com/youtube/v3/search",
                params=params,
                timeout=15,
            )
            if not resp.ok:
                print(f"[WARN] Search error ({query}): {resp.status_code} {resp.text[:200]}")
                continue

            for item in resp.json().get("items", []):
                vid = item.get("id", {}).get("videoId")
                if not vid or vid in seen_set or vid in found_by_id:
                    continue
                snippet = item.get("snippet", {})
                title = html.unescape(snippet.get("title", ""))
                if has_stop_word(title):
                    continue

                found_by_id[vid] = {
                    "id": vid,
                    "title": title,
                    "channel": html.unescape(snippet.get("channelTitle", "")),
                    "description": snippet.get("description", ""),
                    "region_hint": region,
                    "source": "search",
                    "query": query,
                    "thumbnail": get_best_thumbnail(vid),
                    "url": f"https://www.youtube.com/watch?v={vid}",
                }
    return list(found_by_id.values())


# --- ИИ-ФИЛЬТР ЧЕРЕЗ GEMINI ---
def evaluate_with_gemini(client: genai.Client, video: dict) -> VideoVerdict | None:
    prompt = (
        "Ты — редактор новостного Telegram-канала об обжект-шоу (Object Shows / OSC / РУОШ, "
        "в стиле BFDI, Inanimate Insanity, TDOS, ИНМТ, CFMOT). "
        "Оцени видео по названию, описанию и обложке.\n\n"
        "Критерии is_object_show = true:\n"
        "- Полноценная серия, пилот, ребут, трейлер, тизер, интро или анонс набора в кемп "
        "настоящего обжект-шоу (антропоморфные предметы с конечностями/лицами).\n\n"
        "Критерии is_object_show = false:\n"
        "- Фан-эдиты, нарезки, мемы, реакции, летсплеи (Roblox/Minecraft), Gacha, тир-листы, "
        "компиляции, случайные мультфильмы или видео не про обжект-шоу.\n\n"
        "Требования к текстовым полям:\n"
        "- headline_ru: короткий заголовок КАПСОМ в стиле новостного поста, например "
        "«TDOS BREAKDOWN 2 ТРЕЙЛЕР» или «ИНМТ 8 ЭПИЗОД» (название шоу оставляй в оригинале, "
        "тип видео пиши по-русски: ЭПИЗОД, ТРЕЙЛЕР, ТИЗЕР, ПИЛОТ, ИНТРО, КЕМП).\n"
        "- summary_ru: 1–2 живых предложения на русском о чём видео (номер эпизода/сезона, "
        "дата выхода по МСК, если упомянута в описании, без канцеляризмов и лишней воды).\n\n"
        f"Название: {video['title']}\n"
        f"Канал: {video['channel']}\n"
        f"Длительность: {format_duration(video.get('duration', 0))}\n"
        f"Описание: {video.get('description', '')[:800]}"
    )

    contents: list = [prompt]
    try:
        img_resp = requests.get(video["thumbnail"], timeout=10)
        if img_resp.ok and img_resp.content:
            contents.append(
                types.Part.from_bytes(data=img_resp.content, mime_type="image/jpeg")
            )
    except Exception as exc:
        print(f"[WARN] Не удалось скачать превью {video['id']}: {exc}")

    try:
        resp = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=contents,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=VideoVerdict,
            ),
        )
        return VideoVerdict.model_validate_json(resp.text)
    except Exception as exc:
        print(f"[WARN] Gemini ошибка для {video['id']}: {exc}")
        return None


# --- ОТПРАВКА В TELEGRAM (ФОРМАТ СТАТЬИ / RICH MESSAGE) ---
def send_to_telegram(video: dict, verdict: VideoVerdict | None) -> None:
    headline = (
        verdict.headline_ru.strip().upper()
        if verdict and verdict.headline_ru.strip()
        else video["title"].upper()
    )
    summary = (
        verdict.summary_ru.strip()
        if verdict and verdict.summary_ru.strip()
        else f"Новое видео на канале {video['channel']} ({format_duration(video.get('duration', 0))})."
    )

    headline_safe = html.escape(headline)
    channel_safe = html.escape(video["channel"])
    summary_safe = html.escape(summary)

    watch_icon = (
        f'<tg-emoji emoji-id="{WATCH_EMOJI_ID}">👆</tg-emoji>'
        if WATCH_EMOJI_ID
        else "👆"
    )

    base_payload: dict = {"chat_id": TG_CHAT_ID}
    if TG_THREAD_ID:
        base_payload["message_thread_id"] = int(TG_THREAD_ID)

    rich_html_media = (
        f"<h1>{headline_safe}</h1>\n"
        f'<figure><img src="tg://photo?id=cover"><figcaption>{channel_safe}</figcaption></figure>\n'
        f"<p>{summary_safe}</p>\n"
        f'<h3>{watch_icon} <a href="{video["url"]}">СМОТРЕТЬ</a></h3>'
    )
    payload_v1 = {
        **base_payload,
        "rich_message": {
            "html": rich_html_media,
            "media": [
                {
                    "id": "cover",
                    "media": {
                        "type": "photo",
                        "media": video["thumbnail"],
                    },
                }
            ],
        },
    }
    r1 = requests.post(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendRichMessage",
        json=payload_v1,
        timeout=20,
    )
    if r1.ok:
        return
    print(f"[WARN] sendRichMessage (media) ошибка: {r1.status_code} {r1.text[:300]}")

    rich_html_direct = (
        f"<h1>{headline_safe}</h1>\n"
        f'<figure><img src="{video["thumbnail"]}"><figcaption>{channel_safe}</figcaption></figure>\n'
        f"<p>{summary_safe}</p>\n"
        f'<h3>{watch_icon} <a href="{video["url"]}">СМОТРЕТЬ</a></h3>'
    )
    payload_v2 = {
        **base_payload,
        "rich_message": {"html": rich_html_direct},
    }
    r2 = requests.post(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendRichMessage",
        json=payload_v2,
        timeout=20,
    )
    if r2.ok:
        return
    print(f"[WARN] sendRichMessage (direct) ошибка: {r2.status_code} {r2.text[:300]}")

    fallback_caption = (
        f"<b>{headline_safe}</b>\n"
        f"<i>{channel_safe}</i>\n\n"
        f"{summary_safe}\n\n"
        f'{watch_icon} <a href="{video["url"]}"><b>СМОТРЕТЬ</b></a>'
    )
    r3 = requests.post(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendPhoto",
        json={
            **base_payload,
            "photo": video["thumbnail"],
            "caption": fallback_caption,
            "parse_mode": "HTML",
        },
        timeout=15,
    )
    r3.raise_for_status()


# --- ОСНОВНОЙ ЦИКЛ ---
def run(mode: str) -> None:
    seen_list = load_seen()
    seen_set = set(seen_list)

    candidates = (
        collect_rss_candidates(seen_set)
        if mode == "rss"
        else collect_search_candidates(seen_set)
    )
    if not candidates:
        print(f"[{mode}] Новых кандидатов нет.")
        return

    details = fetch_video_details([c["id"] for c in candidates])
    gemini_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

    sent_count = 0
    for video in candidates:
        vid = video["id"]
        info = details.get(vid, {})
        video["duration"] = info.get("duration", 0)
        if info.get("description"):
            video["description"] = info["description"]

        seen_list.append(vid)
        seen_set.add(vid)

        if is_short_filtered(video["title"], video["duration"]):
            print(f"[SKIP short] {video['title']} ({video['duration']}s)")
            continue

        verdict = None
        if video["source"] == "search":
            if gemini_client:
                verdict = evaluate_with_gemini(gemini_client, video)
                time.sleep(1.5)
                if not verdict or not verdict.is_object_show or verdict.confidence < AI_CONFIDENCE_THRESHOLD:
                    print(f"[SKIP AI] {video['title']} -> {verdict}")
                    continue
        else:
            if gemini_client:
                verdict = evaluate_with_gemini(gemini_client, video)
                time.sleep(1.0)

        send_to_telegram(video, verdict)
        sent_count += 1
        time.sleep(0.5)

    save_seen(seen_list)
    print(f"[{mode}] Проверено: {len(candidates)}, отправлено в чат: {sent_count}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["rss", "search"], required=True)
    args = parser.parse_args()
    run(args.mode)
