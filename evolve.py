"""втономный агент самообучения и эволюции кода osc-scout-bot.

- итает телеметрию (run_metrics.json), память (learning_report.md) и исходники.
- ридумывает новые бесквотные источники и стратегии поиска обжект-шоу.
- ереписывает auto_scouts.py после AST-проверки и живого теста в песочнице без секретов.
- ри необходимости менять ядро bot.py - проверяет патч и открывает Pull Request на GitHub.
- сю память, гипотезы, рассуждения и итоги экспериментов сохраняет в learning_report.md.
"""

import ast
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
from typing import Literal

import requests
from google import genai
from google.genai import types
from pydantic import BaseModel

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
GITHUB_REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "").strip()

EVOLVE_MODELS = ("gemini-4-hydrogen", "gemini-3.5-flash")

BOT_FILE = Path("bot.py")
AUTO_SCOUTS_FILE = Path("auto_scouts.py")
CHANNELS_FILE = Path("channels.json")
METRICS_FILE = Path("run_metrics.json")
DYNAMIC_QUERIES_FILE = Path("dynamic_queries.json")
REPORT_FILE = Path("learning_report.md")

MEMORY_START = "<!-- EVOLVE_MEMORY_START -->"
MEMORY_END = "<!-- EVOLVE_MEMORY_END -->"
MAX_JOURNAL_ENTRIES = 15

ALLOWED_IMPORTS = {
    "re", "json", "html", "time", "math", "datetime", "collections", "typing",
    "urllib", "urllib.parse", "xml", "xml.etree", "xml.etree.ElementTree",
    "email", "email.utils", "requests", "bs4", "itertools", "functools",
}
BANNED_CALLS = {"eval", "exec", "compile", "__import__", "open", "input", "breakpoint"}


class CorePatch(BaseModel):
    pr_title: str
    pr_reason: str
    search_block: str
    replace_block: str


class EvolutionPlan(BaseModel):
    action: Literal["rewrite_scouts", "update_queries", "propose_core_pr", "observe_only"]
    diagnosis: str
    reasoning: str
    hypothesis: str
    updated_long_term_memory: str
    new_auto_scouts_code: str = ""
    dynamic_queries_ru: list[str] = []
    dynamic_queries_en: list[str] = []
    core_patch: CorePatch | None = None


def _extract_memory_section(report_text: str) -> tuple[str, str]:
    if MEMORY_START in report_text and MEMORY_END in report_text:
        before, rest = report_text.split(MEMORY_START, 1)
        mem, _ = rest.split(MEMORY_END, 1)
        return before.rstrip(), mem.strip()
    return report_text.rstrip(), ""


def _parse_existing_journal(memory_body: str) -> list[str]:
    marker = "## Журнал экспериментов"
    if marker not in memory_body:
        return []
    journal_part = memory_body.split(marker, 1)[1].strip()
    if not journal_part:
        return []
    entries = [e.strip() for e in journal_part.split("\n### ") if e.strip()]
    normalized = [e if e.startswith("### ") else f"### {e}" for e in entries]
    return normalized[:MAX_JOURNAL_ENTRIES]


def _save_memory_to_report(long_term_memory: str, new_entry_md: str) -> None:
    raw = REPORT_FILE.read_text(encoding="utf-8") if REPORT_FILE.exists() else "# Отчёт самообучения OSC Scout\n"
    base_part, old_mem = _extract_memory_section(raw)
    old_entries = _parse_existing_journal(old_mem)
    entries = [new_entry_md.strip()] + old_entries
    entries = entries[:MAX_JOURNAL_ENTRIES]

    memory_block = (
        f"{MEMORY_START}\n"
        "---\n\n"
        "# Автономная память и эволюция кода\n\n"
        "## Долгосрочная память (подтверждённые факты, тупики и активные гипотезы)\n\n"
        f"{long_term_memory.strip()}\n\n"
        "## Журнал экспериментов\n\n"
        + "\n\n".join(entries)
        + f"\n{MEMORY_END}\n"
    )
    REPORT_FILE.write_text(f"{base_part}\n\n{memory_block}", encoding="utf-8")


def validate_scouts_ast(code: str) -> tuple[bool, str]:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return False, f"SyntaxError: {exc}"

    has_entrypoint = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "run_auto_scouts":
            has_entrypoint = True
        elif isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if alias.name not in ALLOWED_IMPORTS and root not in ALLOWED_IMPORTS:
                    return False, f"Запрещённый импорт: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            root = mod.split(".")[0]
            if mod not in ALLOWED_IMPORTS and root not in ALLOWED_IMPORTS:
                return False, f"Запрещённый from-импорт: {mod}"
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in BANNED_CALLS:
                return False, f"Запрещённый вызов: {node.func.id}()"

    if not has_entrypoint:
        return False, "Отсутствует обязательная функция run_auto_scouts(channels_cfg, seen_videos, seen_news)"
    return True, "AST OK"


def sandbox_test_scouts(code: str) -> tuple[bool, str, dict]:
    channels_data = CHANNELS_FILE.read_text(encoding="utf-8") if CHANNELS_FILE.exists() else "{}"
    runner = textwrap.dedent(
        """
        import importlib.util, json, sys
        spec = importlib.util.spec_from_file_location("candidate_scouts", sys.argv[1])
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cfg = json.loads(sys.stdin.read())
        vids, news, stats = mod.run_auto_scouts(cfg, set(), set())
        assert isinstance(vids, list), "videos must be list"
        assert isinstance(news, list), "news must be list"
        assert isinstance(stats, dict), "stats must be dict"
        for v in vids[:20]:
            assert isinstance(v, dict) and v.get("id") and v.get("url"), f"bad video item: {v}"
        for n in news[:20]:
            assert isinstance(n, dict) and n.get("id") and n.get("text") and n.get("url"), f"bad news item: {n}"
        print(json.dumps({
            "videos_count": len(vids),
            "news_count": len(news),
            "stats": stats,
            "sample_videos": [v.get("title", "")[:70] for v in vids[:3]],
            "sample_news": [n.get("source_name", "") for n in news[:3]],
        }, ensure_ascii=False))
        """
    )

    clean_env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONIOENCODING": "utf-8",
    }
    if os.environ.get("SYSTEMROOT"):
        clean_env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]

    with tempfile.TemporaryDirectory(prefix="scout_sandbox_") as tmp:
        cand_path = Path(tmp) / "candidate_scouts.py"
        cand_path.write_text(code, encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, "-c", runner, str(cand_path)],
                input=channels_data,
                capture_output=True,
                text=True,
                timeout=45,
                env=clean_env,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return False, "Таймаут живого теста (>45с)", {}

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "unknown error").strip()[-400:]
        return False, f"Ошибка выполнения в песочнице: {err}", {}

    try:
        out_line = proc.stdout.strip().splitlines()[-1]
        summary = json.loads(out_line)
        return True, "Песочница пройдена", summary
    except Exception as exc:
        return False, f"Невалидный вывод теста: {exc}", {}


def create_core_pr(patch: CorePatch) -> tuple[bool, str]:
    if not BOT_FILE.exists():
        return False, "bot.py не найден"
    src = BOT_FILE.read_text(encoding="utf-8")
    count = src.count(patch.search_block)
    if count != 1:
        return False, f"search_block найден {count} раз (нужно ровно 1)"

    patched = src.replace(patch.search_block, patch.replace_block, 1)
    try:
        ast.parse(patched)
    except SyntaxError as exc:
        return False, f"Синтаксическая ошибка в патче bot.py: {exc}"

    if not GITHUB_TOKEN or not GITHUB_REPOSITORY:
        return False, "Нет GITHUB_TOKEN/GITHUB_REPOSITORY - PR не создан (патч валиден локально)"

    branch = f"evolve/core-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
    with tempfile.TemporaryDirectory(prefix="evolve_pr_") as wt_dir:
        try:
            subprocess.run(["git", "worktree", "add", "-b", branch, wt_dir, "HEAD"], check=True, capture_output=True)
            (Path(wt_dir) / "bot.py").write_text(patched, encoding="utf-8")
            subprocess.run(["git", "-C", wt_dir, "config", "user.name", "osc-scout-bot"], check=True)
            subprocess.run(
                ["git", "-C", wt_dir, "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"],
                check=True,
            )
            subprocess.run(["git", "-C", wt_dir, "add", "bot.py"], check=True)
            subprocess.run(["git", "-C", wt_dir, "commit", "-m", f"evolve: {patch.pr_title[:65]}"], check=True)
            subprocess.run(["git", "-C", wt_dir, "push", "origin", branch], check=True)
        except subprocess.CalledProcessError as exc:
            return False, f"Git error при создании PR-ветки: {exc}"
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", wt_dir], capture_output=True)

    resp = requests.post(
        f"https://api.github.com/repos/{GITHUB_REPOSITORY}/pulls",
        headers={
            "Authorization": f"Bearer {GITHUB_TOKEN}",
            "Accept": "application/vnd.github+json",
        },
        json={
            "title": f"[Auto-Evolve] {patch.pr_title}",
            "head": branch,
            "base": "main",
            "body": f"### Причина изменения\n{patch.pr_reason}\n\n*Патч прошёл синтаксическую проверку `ast.parse`.*",
        },
        timeout=20,
    )
    if resp.ok:
        pr_url = resp.json().get("html_url", branch)
        return True, f"Создан Pull Request: {pr_url}"
    return False, f"GitHub API PR error: {resp.status_code} {resp.text[:200]}"


def build_prompt() -> str:
    metrics_txt = METRICS_FILE.read_text(encoding="utf-8")[-6000:] if METRICS_FILE.exists() else "Нет телеметрии (первый запуск)."
    scouts_txt = AUTO_SCOUTS_FILE.read_text(encoding="utf-8") if AUTO_SCOUTS_FILE.exists() else "# пусто"
    queries_txt = DYNAMIC_QUERIES_FILE.read_text(encoding="utf-8") if DYNAMIC_QUERIES_FILE.exists() else "{}"
    report_raw = REPORT_FILE.read_text(encoding="utf-8") if REPORT_FILE.exists() else ""
    _, prev_memory = _extract_memory_section(report_raw)
    prev_mem_str = prev_memory[-8000:] if prev_memory else "Память пока пуста. Это твой первый цикл самоэволюции."

    bot_outline = ""
    if BOT_FILE.exists():
        lines = BOT_FILE.read_text(encoding="utf-8").splitlines()
        bot_outline = "\n".join(
            f"{i+1}: {ln}" for i, ln in enumerate(lines)
            if ln.startswith(("def ", "class ", "SEARCH_BATCHES", "POPULAR_QUERIES", "STOP_WORDS", "MAX_", "AI_"))
        )

    return f"""Ты - автономный AI-инженер проекта osc-scout-bot (новостной бот по обжект-шоу: OSC / РУОШ, BFDI, Inanimate Insanity, ИНМТ, CFMOT и инди-шоу).
Твоя цель - эволюционно развивать способности бота находить свежие шоу и новости, особенно БЕЗ расхода дневной квоты YouTube Search API (100 запросов/день).

Что тебе доступно:
1. `rewrite_scouts` - полностью переписать или расширить `auto_scouts.py` (новый код пройдёт AST-проверку и реальный 45-секундный тест на сервере GitHub Actions).
   Идеи, которые стоит проверять и улучшать итеративно:
   - Бесплатный поиск YouTube через парсинг `ytInitialData` со страницы `https://www.youtube.com/results?search_query=...&sp=CAI%253D` (сортировка по дате, 0 единиц квоты).
   - RSS-ленты плейлистов-архивов из `channels_cfg["playlists"]`.
   - Глобальный поиск Bluesky (`public.api.bsky.social/xrpc/app.bsky.feed.searchPosts`) по тегам и ключевым фразам.
   - MediaWiki API (`recentchanges` / новые страницы) на фандом-вики (например, Object Show Community Wiki / РУОШ вики) для поимки только что вышедших серий и анонсов.
   - RSS/ленты Newgrounds (тег object-show), Itch.io (фан-игры по ОШ), либо любые другие открытые источники без авторизации.
   Ограничения для `auto_scouts.py`:
   - Разрешённые импорты: {sorted(ALLOWED_IMPORTS)}.
   - Запрещены `os`, `sys`, `subprocess`, `open()`, `eval()`, `exec()`.
   - Обязательна функция `run_auto_scouts(channels_cfg: dict, seen_videos: set[str], seen_news: set[str]) -> tuple[list[dict], list[dict], dict]`.
   - Все сетевые запросы ОБЯЗАТЕЛЬНО с `timeout=8..10` и `try/except`, чтобы весь модуль укладывался в <25 секунд.
   - Каждый элемент `videos` должен иметь ключи: `id`, `title`, `channel`, `channel_id`, `description`, `published_at`, `region_hint` ("ru"/"en"), `source`, `thumbnail`, `url`.
   - Каждый элемент `news` должен иметь ключи: `id`, `source_name`, `text`, `image`, `url`, `region_hint`.
2. `update_queries` - обновить `dynamic_queries_ru` и `dynamic_queries_en` (новые свежие поисковые фразы под сезон/тренды).
3. `propose_core_pr` - если узкое место именно в `bot.py`, предложи точечный патч `core_patch` (будет открыт как Pull Request).
4. `observe_only` - если текущие скауты работают отлично и нужно накопить данные перед следующим изменением.

Правила ведения памяти (`updated_long_term_memory`):
- Пиши на русском, чётко и по делу.
- Сохраняй важные уроки из прошлой памяти (не теряй их!), обновляй статус гипотез: что сработало, что стабильно блокируется (например, Reddit 403, публичные Nitter-зеркала), что пробовать дальше.

=== ТВОЯ ПРОШЛАЯ ПАМЯТЬ (из learning_report.md) ===
{prev_mem_str}

=== ТЕЛЕМЕТРИЯ ПОСЛЕДНИХ ЗАПУСКОВ (run_metrics.json) ===
{metrics_txt}

=== ТЕКУЩИЙ auto_scouts.py ===
{scouts_txt}

=== ТЕКУЩИЕ dynamic_queries.json ===
{queries_txt}

=== КАРТА ЯДРА bot.py ===
{bot_outline}
"""


def run_evolution() -> None:
    if not GEMINI_API_KEY:
        print("[EVOLVE] Нет GEMINI_API_KEY, выход.")
        return

    client = genai.Client(api_key=GEMINI_API_KEY)
    prompt = build_prompt()

    plan: EvolutionPlan | None = None
    for model in EVOLVE_MODELS:
        try:
            resp = client.models.generate_content(
                model=model,
                contents=[prompt],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=EvolutionPlan,
                ),
            )
            plan = EvolutionPlan.model_validate_json(resp.text)
            print(f"[EVOLVE] План получен от {model}: action={plan.action}")
            break
        except Exception as exc:
            print(f"[WARN] Evolve Gemini ({model}): {exc}")

    if plan is None:
        print("[EVOLVE] Не удалось получить план от Gemini.")
        return

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    outcome_lines: list[str] = []

    if plan.dynamic_queries_ru or plan.dynamic_queries_en:
        dq = {
            "updated_at": now_str,
            "ru": [q.strip() for q in plan.dynamic_queries_ru if q.strip()][:8],
            "en": [q.strip() for q in plan.dynamic_queries_en if q.strip()][:8],
        }
        DYNAMIC_QUERIES_FILE.write_text(json.dumps(dq, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        outcome_lines.append(f"Обновлены динамические запросы: RU={len(dq['ru'])}, EN={len(dq['en'])}.")

    if plan.action == "rewrite_scouts" and plan.new_auto_scouts_code.strip():
        ok_ast, msg_ast = validate_scouts_ast(plan.new_auto_scouts_code)
        if not ok_ast:
            outcome_lines.append(f"❌ тклонено на проверке безопасности/синтаксиса: {msg_ast}")
        else:
            ok_test, msg_test, summary = sandbox_test_scouts(plan.new_auto_scouts_code)
            if ok_test:
                AUTO_SCOUTS_FILE.write_text(plan.new_auto_scouts_code.strip() + "\n", encoding="utf-8")
                outcome_lines.append(
                    f"✅ `auto_scouts.py` обновлён и прошёл живой тест: "
                    f"видео={summary.get('videos_count', 0)}, новостей={summary.get('news_count', 0)}, "
                    f"статистика={json.dumps(summary.get('stats', {}), ensure_ascii=False)}"
                )
            else:
                outcome_lines.append(f"❌ ткат `auto_scouts.py` - песочница не пройдена: {msg_test}")

    if plan.action == "propose_core_pr" and plan.core_patch is not None:
        ok_pr, msg_pr = create_core_pr(plan.core_patch)
        mark = "✅" if ok_pr else "⚠️"
        outcome_lines.append(f"{mark} Патч ядра `bot.py`: {msg_pr}")

    if not outcome_lines:
        outcome_lines.append("Наблюдение завершено, код оставлен без изменений.")

    entry_md = (
        f"### {now_str} - `{plan.action}`\n"
        f"- **Диагноз:** {plan.diagnosis}\n"
        f"- **Рассуждения:** {plan.reasoning}\n"
        f"- **Гипотеза:** {plan.hypothesis}\n"
        f"- **Итог теста и применения:** " + " | ".join(outcome_lines)
    )
    _save_memory_to_report(plan.updated_long_term_memory, entry_md)
    print("[EVOLVE] Память и рассуждения сохранены в learning_report.md")
    for ln in outcome_lines:
        print(f"[EVOLVE] {ln}")


if __name__ == "__main__":
    run_evolution()
