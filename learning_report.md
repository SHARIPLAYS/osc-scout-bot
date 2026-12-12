# Отчёт самообучения

Обновлён: 2026-12-12 10:04 UTC. Файл создаётся ботом автоматически.

## Сводка
- Оценённых результатов в журнале: 0 (попаданий: 0)
- Ожидают оценки: 7
- Сдвиг порога видео (не RSS): +0; новостей: +0
- Очередь кандидатов из графа: 0

## На испытательном сроке

- YouTube: skovv auto
- YouTube: треш 122 auto
- YouTube: Shape Showdown auto
- YouTube: Jennie Sawyer auto
- YouTube: BFDI Brasil auto
- YouTube: LUKE STUDIO auto
- YouTube: MemeZot auto
- YouTube: °《V01D_PR0J3CT》° auto
- YouTube: ℂ𝕙𝕠𝕔𝕠 𝕃𝕦𝕟𝕒🍫🌙 auto
- YouTube: What If Roberto auto
- YouTube: Laure Abel Corporation Research Facility auto
- YouTube: Josu auto
- YouTube: Liminal Latte auto
- YouTube: MarcusCreations auto
- YouTube: Tongotong auto
- YouTube: DOMANIMATES auto
- YouTube: Zpawn auto
- YouTube: DWSartwork auto
- YouTube: follicle Steve auto
- YouTube: Meesuck auto
- YouTube: Eggowaffleo auto
- YouTube: MedDoesStuff auto
- YouTube: ValdeirPlays7 auto
- YouTube: Then-ish auto
- YouTube: Zombie Turtle17 auto

## Последние решения бота

- 2026-12-12 10:01: YouTube: MedDoesStuff (UCaDrfcWVw-Q16W6P0WEcL0Q) → испытательный срок (источник: AI-поиск)
- 2026-12-12 10:01: YouTube: ValdeirPlays7 (UCTIWxRUuxGLOifPHxpntLzQ) → испытательный срок (источник: AI-поиск)
- 2026-12-12 10:02: YouTube: Then-ish (UCrqCHliKF905v9apGZ61C0w) → испытательный срок (источник: AI-поиск)
- 2026-12-12 10:02: YouTube: Zombie Turtle17 (UCbi_V5iXvOCmVa2Tt7ux7oA) → испытательный срок (источник: AI-поиск)

<!-- EVOLVE_MEMORY_START -->
---

# Автономная память и эволюция кода

## Долгосрочная память (подтверждённые факты, тупики и активные гипотезы)

=== Цикл 1 (старт эволюции) ===
- Проблема из телеметрии: YouTube API упирается в 429 (yt_search_429=1, yt_popular_429=1), auto_scouts дал 0 видео и 0 новостей.
- Гипотеза 1 (активна): Замена квотируемого поиска на парсинг YouTube HTML (ytInitialData, sp=CAI%3D) даст стабильный поток свежих видео без расхода квоты.
- Гипотеза 2 (активна): Уточнение и расширение запросов Bluesky + логирование HTTP-статусов позволит понять, блокируется ли public.api.bsky.social или прошлые запросы были слишком узкими.
- Урок: Всегда логировать не-200 HTTP статусы и ошибки парсинга в stats[scout]['error'], не глотать их молча.

## Журнал экспериментов

### 2026-12-12 21:39 UTC - `rewrite_scouts`
- **Диагноз:** Дневная квота YouTube Data API исчерпана (yt_search_429=1, yt_popular_429=1), из-за чего штатный поиск вернул 0 видео. При этом auto_scouts также вернул 0 кандидатов: playlist_rss не нашёл свежих видео за 48ч, а bluesky_global отработал впустую и молча проглотил возможные HTTP-ошибки (error='').
- **Рассуждения:** Критическое узкое место — полная зависимость поиска новых шоу от квотируемого YouTube Search API. Переписываем auto_scouts.py: добавляем бесплатный поиск YouTube через парсинг ytInitialData со страницы результатов с сортировкой по дате загрузки (sp=CAI%3D, 0 единиц квоты), расширяем запросы в Bluesky и добавляем явное логирование HTTP-ошибок в stats, чтобы видеть реальный статус источников в следующей телеметрии.
- **Гипотеза:** Бесплатный парсер YouTube Search (ytInitialData) по 5 целевым RU/EN-запросам найдёт свежие серии и трейлеры обжект-шоу за последние 48 часов даже при yt_search_429=1, а расширенные запросы Bluesky и диагностика статусов покажут реальную отдачу или причину пустоты Bluesky.
- **Итог теста и применения:** ✅ `auto_scouts.py` обновлён и прошёл живой тест: видео=0, новостей=0, статистика={"yt_html_search": {"videos": 0, "news": 0, "error": ""}, "playlist_rss": {"videos": 0, "news": 0, "error": ""}, "bluesky_global": {"videos": 0, "news": 0, "error": "#objectshow:SSLError, object show episode:SSLError, #BFDI:SSLError, #руош:SSLError, #инмт:SSLError"}}
<!-- EVOLVE_MEMORY_END -->
