import tempfile
from pathlib import Path
from google import genai

import bot

TEST_URLS = [
    "https://www.youtube.com/watch?v=RZO6YTa_LUI",
    "https://www.youtube.com/watch?v=C12IDxmdpZA",
    "https://www.youtube.com/watch?v=uIMRCGge4Cc",
]


def main() -> None:
    gemini_client = genai.Client(api_key=bot.GEMINI_API_KEY) if bot.GEMINI_API_KEY else None
    vids = [bot.extract_video_id(u) for u in TEST_URLS if bot.extract_video_id(u)]
    details = bot.fetch_video_details(vids)

    with tempfile.TemporaryDirectory(prefix="osc_test_") as tmp_dir:
        work_dir = Path(tmp_dir)
        for vid in vids:
            info = details.get(vid, {})
            video = {
                "id": vid,
                "title": info.get("title") or vid,
                "channel": info.get("channel") or "Test Channel",
                "channel_id": info.get("channel_id", ""),
                "description": info.get("description", ""),
                "published_at": info.get("published_at", ""),
                "duration": info.get("duration", 0),
                "live_status": info.get("live_status", "none"),
                "views": info.get("views", 0),
                "comment_count": info.get("comment_count", 0),
                "thumbnail": bot.get_best_thumbnail(vid),
                "url": f"https://www.youtube.com/watch?v={vid}",
                "source": "test",
            }
            comments = bot.fetch_top_comments(vid) if video["comment_count"] > 0 else []
            verdict = bot.evaluate_video_with_gemini(gemini_client, video, comments) if gemini_client else None
            clip = bot.extract_interesting_clip(video, comments, work_dir)
            ok = bot.send_video_to_telegram(video, verdict, is_premiere=False, clip_path=clip)
            print(f"[TEST] {vid}: sent={ok}, clip={bool(clip)}")


if __name__ == "__main__":
    main()
