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

# Быстрая и дешёвая мультимодальная модель для массовой классификации
# При желании можно заменить на "gemini-4-hydrogen"
GEMINI_MODEL = "gemini-3.5-flash-lite"

SEEN_FILE = Path("seen_videos.json")
CHANNELS_FILE = Path("channels.json")

MAX_VIDEO_AGE_HOURS = 24       # Не спамить старыми роликами при первом запуске
MIN_DURATION_SECONDS = 62      # Отсекаем Shorts (кроме трейлеров/тизеров)
TRAILER_MIN_SECONDS = 25       # Минимальная длина для трейлеров и интро
AI_CONFIDENCE_THRESHOLD = 70   # Порог уверенности ИИ (0–100)
MAX_SEEN_HISTORY = 3000        # Сколько ID хранить в базе

# 5 запросов для РУОШ + 5 для западного OSC = 1000 ед. квоты за запуск
# При запуске раз в 3 часа (8 раз/сутки) = 8000 / 10000 ед. квоты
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
    """Добирает длительность и полные описания пачкой (1 ед. квоты за 50 видео)."""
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
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_VIDEO_AGE_HOURS)
    candidates = []

    for region in ("ru", "en"):
        for ch in channels_cfg.get(region, []):
            cid = ch.get("id", "").strip()
            if not cid or not cid.startswith("UC"):
                continue

            url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
            try:
                resp = requests.get(url, timeout=15)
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
                        "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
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
                    "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                    "url": f"https://www.youtube.com/watch?v={vid}",
                }
    return list(found_by_id.values())


# --- ИИ-ФИЛЬТР ЧЕРЕЗ GEMINI ---
def evaluate_with_gemini(client: genai.Client, video: dict) -> VideoVerdict | None:
    prompt = (
        "Ты — редактор-скаут новостного канала об обжект-шоу (Object Shows / OSC / РУОШ, "
        "в стиле BFDI, Inanimate Insanity, ИНМТ, CFMOT). "
        "Оцени видео по названию, описанию и обложке.\n\n"
        "Критерии is_object_show = true:\n"
        "- Полноценная серия, пилот, ребут, трейлер, тизер, интро или анонс набора в кемп "
        "настоящего обжект-шоу (антропоморфные предметы с конечностями/лицами).\n\n"
        "Критерии is_object_show = false:\n"
        "- Фан-эдиты, нарезки, мемы, реакции, летсплеи (Roblox/Minecraft), Gacha, тир-листы, "
        "компиляции, случайные мультфильмы или видео не про обжект-шоу.\n\n"
        f"Название: {video['title']}\n"
        f"Канал: {video['channel']}\n"
        f"Длительность: {format_duration(video.get('duration', 0))}\n"
        f"Описание: {video.get('description', '')[:500]}\n\n"
        "Поле summary_ru напиши на русском (1 короткое предложение для редакции)."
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


# --- ОТПРАВКА В TELEGRAM ---
def send_to_telegram(video: dict, verdict: VideoVerdict | None) -> None:
    region_code = verdict.region if verdict else video["region_hint"]
    region_tag = "🇷🇺 #РУОШ" if region_code == "ru" else "🌍 #OSC"
    source_tag = "#отслеживаемый" if video["source"] == "rss" else "#поиск"
    cat_tag = f"#{verdict.category}" if verdict else "#новинка"

    title_safe = html.escape(video["title"])
    channel_safe = html.escape(video["channel"])
    dur_str = format_duration(video.get("duration", 0))

    lines = [
        f"{region_tag}  {cat_tag}  {source_tag}",
        "",
        f"🎬 <b>{title_safe}</b>",
        f"📺 Канал: {channel_safe}",
        f"⏱ Длительность: {dur_str}",
    ]
    if verdict and verdict.summary_ru:
        lines.append(f"🤖 <i>{html.escape(verdict.summary_ru)}</i>")
    lines.append(f"\n🔗 <a href=\"{video['url']}\">Открыть на YouTube</a>")

    caption = "\n".join(lines)
    base_payload: dict = {
        "chat_id": TG_CHAT_ID,
        "parse_mode": "HTML",
    }
    if TG_THREAD_ID:
        base_payload["message_thread_id"] = int(TG_THREAD_ID)

    # Пробуем отправить с превью, при ошибке — обычным сообщением
    photo_payload = {**base_payload, "photo": video["thumbnail"], "caption": caption}
    r = requests.post(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendPhoto",
        json=photo_payload,
        timeout=15,
    )
    if not r.ok:
        text_payload = {**base_payload, "text": caption}
        r2 = requests.post(
            f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
            json=text_payload,
            timeout=15,
        )
        r2.raise_for_status()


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

        # Помечаем как просмотренное сразу, чтобы не проверять повторно
        seen_list.append(vid)
        seen_set.add(vid)

        if is_short_filtered(video["title"], video["duration"]):
            print(f"[SKIP short] {video['title']} ({video['duration']}s)")
            continue

        verdict = None
        if video["source"] == "search":
            if gemini_client:
                verdict = evaluate_with_gemini(gemini_client, video)
                time.sleep(1.5)  # Щадим лимит запросов в минуту (RPM)
                if not verdict or not verdict.is_object_show or verdict.confidence < AI_CONFIDENCE_THRESHOLD:
                    print(f"[SKIP AI] {video['title']} -> {verdict}")
                    continue
        else:
            # Для доверенных RSS-каналов ИИ нужен только для тега и краткой сводки;
            # даже если ИИ откажет, ролик всё равно дойдёт до крева.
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