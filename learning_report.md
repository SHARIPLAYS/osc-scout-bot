# Отчёт самообучения

Обновлён: 2026-12-13 11:02 UTC. Файл создаётся ботом автоматически.

## Сводка
- Оценённых результатов в журнале: 0 (попаданий: 0)
- Ожидают оценки: 67
- Сдвиг порога видео (не RSS): +0; новостей: +0
- Очередь кандидатов из графа: 0

## YouTube-каналы по отклику

| Канал | Рейтинг | Оценено | Попаданий |
|---|---|---|---|
| Then-ish | 0.17 | 3.9 | 0.0 |
| ValdeirPlays7 | 0.17 | 3.9 | 0.0 |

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
- YouTube: Zombie Turtle17 auto
- Telegram: @osfdlv (trial)
- Telegram: @oscrisesmod (trial)

## Текущие темы интереса

specialty, juice, speed, character, sauce, apple, geff, cliff, cross, wttfos, just, school, like, vanilla, high

## Последние решения бота

- 2026-12-12 10:01: YouTube: MedDoesStuff (UCaDrfcWVw-Q16W6P0WEcL0Q) → испытательный срок (источник: AI-поиск)
- 2026-12-12 10:01: YouTube: ValdeirPlays7 (UCTIWxRUuxGLOifPHxpntLzQ) → испытательный срок (источник: AI-поиск)
- 2026-12-12 10:02: YouTube: Then-ish (UCrqCHliKF905v9apGZ61C0w) → испытательный срок (источник: AI-поиск)
- 2026-12-12 10:02: YouTube: Zombie Turtle17 (UCbi_V5iXvOCmVa2Tt7ux7oA) → испытательный срок (источник: AI-поиск)
- 2026-12-12 11:34: Telegram: @osfdlv → испытательный срок
- 2026-12-12 14:36: Telegram: @oscrisesmod → испытательный срок
- 2026-12-13 11:02: YouTube: ValdeirPlays7 [auto] удалён по итогам пробы (рейтинг 0.17)
- 2026-12-13 11:02: YouTube: Then-ish [auto] удалён по итогам пробы (рейтинг 0.17)

<!-- EVOLVE_MEMORY_START -->
---

# Автономная память и эволюция кода

## Долгосрочная память (подтверждённые факты, тупики и активные гипотезы)

Цикл 1 (2026-12-13):
- Подтверждено: yt_html_search (парсинг ytInitialData) стабильно работает без квоты (9-14 видео за запуск).
- Подтверждено: yt_hashtags (1 видео) и fandom_wiki (1 новость) работают без ошибок.
- Не сработало: pullpush_reddit дал 0 видео и 0 новостей (вероятная задержка индексации PullPush); YouTube Search API ловит 429 при пиках.
- В тесте (гипотеза): сортировка по дате загрузки YouTube (sp=CAISAhAB), публичный поиск Bluesky (app.bsky.feed.searchPosts) для YouTube-ссылок и новостей, расширение хештегов (inanimateinsanity, обджектшоу, инмт) и добавление objectshows.fandom.com.

## Журнал экспериментов

### 2026-12-13 11:03 UTC - `rewrite_scouts`
- **Диагноз:** В телеметрии видно 429/исчерпание квоты YouTube Search API в утреннем запуске и нулевую отдачу от pullpush_reddit (PullPush часто отстаёт по индексации на дни и не даёт свежих постов). При этом yt_html_search стабильно приносит 9-14 видео без траты квоты, а fandom_wiki и yt_hashtags дают точечные находки.
- **Рассуждения:** Чтобы находить свежие инди-шоу и анонсы быстрее и без расхода квоты YouTube API: 1) в yt_html_search нужно добавить сортировку по дате загрузки (sp=CAISAhAB), так как фильтр 'за неделю' (EgQIAxAB) сортирует по релевантности и может пропускать свежие серии с малым числом просмотров; 2) заменить неэффективный pullpush_reddit на поиск по реальновременному публичному API Bluesky (public.api.bsky.social), где активно OSC-сообщество и публикуются ссылки на YouTube-премьеры и тизеры; 3) расширить список хештегов YouTube (включая ru-теги) и добавить Object Show Community Wiki в мониторинг новых страниц; 4) добавить общий временной бюджет (22с) и timeout=8 на каждый запрос.
- **Гипотеза:** Добавление сортировки по дате загрузки (CAISAhAB) в yt_html_search и подключение поиска Bluesky + расширенных YouTube-хештегов увеличит число свежих находок автоскаутов (включая новости и инди-премьеры) без превышения 25-секундного лимита.
- **Итог теста и применения:** ✅ `auto_scouts.py` обновлён и прошёл живой тест: видео=49, новостей=3, статистика={"yt_html_search": {"videos": 45, "news": 0, "error": ""}, "yt_hashtags": {"videos": 4, "news": 0, "error": ""}, "playlist_rss": {"videos": 0, "news": 0, "error": ""}, "bluesky": {"videos": 0, "news": 0, "error": "bsky:SSLError, bsky:SSLError, bsky:SSLError, bsky:SSLError"}, "fandom_wiki": {"videos": 0, "news": 3, "error": "OSC Wiki:404"}}
<!-- EVOLVE_MEMORY_END -->
