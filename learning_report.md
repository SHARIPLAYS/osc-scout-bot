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
- Подтверждено: yt_html_search (ytInitialData с сортировкой по дате CAISAhAB + неделя EgQIAxAB) стабильно находит 11-46 видео за запуск без расхода квоты.
- Подтверждено: yt_hashtags (1-4 видео) и fandom_wiki для BFDI Wiki / II Wiki (1-3 новости) работают без ошибок.
- Тупики: pullpush_reddit (0 результатов из-за лага индексации); objectshows.fandom.com (404); YouTube Search API ловит 429 при пиках.

Цикл 2 (2026-12-13):
- Подтверждено: удаление 404-вики убрало ошибку fandom_wiki; yt_html_search + yt_hashtags дали 12 находок в проде (14:03 UTC) и 12 в проде (17:04 UTC).
- Тупик подтверждён: public.api.bsky.social стабильно выдаёт SSLError в окружении GitHub Actions (проверено в Циклах 1, 2 и в продах 14:03 и 17:04 UTC) — подлежит полному удалению.
- Наблюдение: Mastodon tag API (mastodon.social) работает без ошибок, но пока даёт 0 находок — оставлен в облегчённом виде (objectshow, bfdi).

Цикл 3-4 (2026-12-13):
- Патч Цикла 3 был отклонён AST-проверкой из-за опечатки (SyntaxError). В Цикле 4 корректно внедряются: удаление bluesky, батч-обогащение fandom_wiki через prop=extracts|pageimages, расширение yt_html_search (CAISAhAB для BFDI/TPOT/II и дефисные RU-запросы) и yt_hashtags (animaticbattle, обжектшоу).
- Активная гипотеза: исчезновение bsky:SSLError, рост проходимости вики-новостей через Gemini и прирост свежих видео из yt_html_search/yt_hashtags.

## Журнал экспериментов

### 2026-12-13 17:05 UTC - `rewrite_scouts`
- **Диагноз:** Предыдущий патч Цикла 3 был отклонён на проверке синтаксиса (SyntaxError), поэтому в продовом запуске 17:04 UTC продолжил работать код Цикла 2. Телеметрия 17:04 UTC подтверждает: auto_scouts по-прежнему даёт основной объём кандидатов (12 видео из yt_html_search), но bluesky стабильно падает с SSLError, yt_hashtags и fandom_wiki не получили запланированных расширений, а вики-новости отправляются без текстовых экстрактов и превью-картинок.
- **Рассуждения:** 1) Повторно и синтаксически чисто применить улучшения Цикла 3: полностью удалить неработающий в GitHub Actions скаут bluesky (стабильный SSLError), чтобы не тратить время бюджета и не засорять метрики. 2) В _scout_fandom_wiki_rc добавить батч-запрос MediaWiki API (prop=extracts|pageimages) для найденных новых статей BFDI Wiki и II Wiki, чтобы передавать Gemini вводный текст и обложку. 3) Расширить _scout_yt_html_search точечными CAISAhAB-запросами (сортировка по дате загрузки) для BFDI/TPOT/II и дефисных РУОШ-вариантов ('обжект-шоу'), а также добавить в _scout_yt_hashtags теги animaticbattle и обжектшоу. 4) Сохранить mastodon в облегчённом виде (objectshow, bfdi) без лишних запросов.
- **Гипотеза:** Чистое применение патча уберёт постоянную ошибку bsky:SSLError из run_metrics.json, обогащённые экстрактами и обложками вики-новости будут чаще проходить фильтр Gemini, а расширенные CAISAhAB-запросы и хештеги увеличат долю свежих инди-шоу без расхода квоты YouTube API и в пределах 22-секундного бюджета.
- **Итог теста и применения:** ✅ `auto_scouts.py` обновлён и прошёл живой тест: видео=58, новостей=2, статистика={"yt_html_search": {"videos": 55, "news": 0, "error": ""}, "yt_hashtags": {"videos": 3, "news": 0, "error": ""}, "playlist_rss": {"videos": 0, "news": 0, "error": ""}, "mastodon": {"videos": 0, "news": 0, "error": ""}, "fandom_wiki": {"videos": 0, "news": 2, "error": ""}}

### 2026-12-13 14:04 UTC - `rewrite_scouts`
- **Диагноз:** В продовом запуске 14:03 UTC и живом тесте Цикла 2 auto_scouts обеспечил основную долю находок (12 из 17 в проде, 50 видео и 3 новости в тесте), но выявились 3 узких места: 1) public.api.bsky.social стабильно падает с SSLError во всех запусках на GitHub Actions; 2) в fandom_wiki для новых страниц собираются только заголовок и краткий комментарий без текста и обложки, из-за чего Gemini сложнее оценивать значимость новости; 3) в yt_html_search для BFDI/TPOT/II и части RU-запросов не хватает сортировки по дате загрузки (CAISAhAB) и дефисных вариантов ('обжект-шоу'/'обджект-шоу').
- **Рассуждения:** 1) Удалить неработающий в среде GitHub Actions скаут bluesky (стабильный SSLError), чтобы не тратить время на TLS-рукопожатия и не засорять телеметрию ошибок. 2) Усилить _scout_fandom_wiki_rc: для найденных новых страниц делать 1 батч-запрос к MediaWiki API (prop=extracts|pageimages), чтобы передавать в news текст-вступление и превью-картинку для более точной фильтрации Gemini и красивых карточек. 3) Расширить _scout_yt_html_search: добавить CAISAhAB для 'BFDI OR BFDIA OR TPOT OR Inanimate Insanity', точечный запрос на премьеры/пилоты/трейлеры, а также RU-варианты с дефисом и недельным окном EgQIAxAB; добавить в yt_hashtags теги animaticbattle и обжектшоу. 4) Оставить Mastodon облегчённым (objectshow, bfdi) без лишних запросов, так как пока он даёт 0 находок при 0 ошибок.
- **Гипотеза:** Удаление Bluesky уберёт постоянную ошибку SSLError из телеметрии, добавление extracts+pageimages в fandom_wiki повысит качество и проходимость вики-новостей через Gemini, а дополнительные CAISAhAB/EgQIAxAB-запросы в yt_html_search увеличат охват свежих EN и РУОШ-релизов в пределах 22-секундного бюджета.
- **Итог теста и применения:** ❌ тклонено на проверке безопасности/синтаксиса: SyntaxError: closing parenthesis ']' does not match opening parenthesis '(' (<unknown>, line 48)

### 2026-12-13 13:31 UTC - `rewrite_scouts`
- **Диагноз:** По итогам живого теста Цикла 1 (2026-12-13 11:03 UTC) yt_html_search (45 видео) и yt_hashtags (4 видео) работают стабильно без расхода квоты, а fandom_wiki дал 3 новости, но выявились две проблемы: 1) objectshows.fandom.com стабильно отдаёт 404; 2) public.api.bsky.social падает с SSLError на всех 4 запросах в среде GitHub Actions и впустую тратит время.
- **Рассуждения:** 1) В fandom_wiki нужно убрать битый домен objectshows.fandom.com (404), оставив рабочие BFDI Wiki и II Wiki. 2) В bluesky необходимо добавить fail-fast выход при первой сетевой/SSL-ошибке, чтобы не повторять запросы при блокировке/ошибке TLS. 3) Добавить открытый и не требующий авторизации JSON API Mastodon (mastodon.social/api/v1/timelines/tag/objectshow и bfdi) для извлечения свежих YouTube-ссылок и новостей OSC. 4) Усилить quota-free yt_html_search и yt_hashtags дополнительными запросами с сортировкой по дате загрузки (CAISAhAB) и фильтром 'за сегодня' (EgQIAhAB) для RU/EN-сегмента (включая КФМОТ, TPOT, BFDIA).
- **Гипотеза:** Удаление 404-вики, fail-fast в Bluesky, подключение Mastodon API и расширение запросов CAISAhAB/EgQIAhAB уберут ошибки из телеметрии автоскаутов и увеличат приток свежих инди-видео и новостей в рамках 22-секундного бюджета.
- **Итог теста и применения:** ✅ `auto_scouts.py` обновлён и прошёл живой тест: видео=50, новостей=3, статистика={"yt_html_search": {"videos": 46, "news": 0, "error": "en:no_ytInitialData"}, "yt_hashtags": {"videos": 4, "news": 0, "error": ""}, "playlist_rss": {"videos": 0, "news": 0, "error": ""}, "mastodon": {"videos": 0, "news": 0, "error": ""}, "bluesky": {"videos": 0, "news": 0, "error": "bsky:SSLError"}, "fandom_wiki": {"videos": 0, "news": 3, "error": ""}}

### 2026-12-13 11:03 UTC - `rewrite_scouts`
- **Диагноз:** В телеметрии видно 429/исчерпание квоты YouTube Search API в утреннем запуске и нулевую отдачу от pullpush_reddit (PullPush часто отстаёт по индексации на дни и не даёт свежих постов). При этом yt_html_search стабильно приносит 9-14 видео без траты квоты, а fandom_wiki и yt_hashtags дают точечные находки.
- **Рассуждения:** Чтобы находить свежие инди-шоу и анонсы быстрее и без расхода квоты YouTube API: 1) в yt_html_search нужно добавить сортировку по дате загрузки (sp=CAISAhAB), так как фильтр 'за неделю' (EgQIAxAB) сортирует по релевантности и может пропускать свежие серии с малым числом просмотров; 2) заменить неэффективный pullpush_reddit на поиск по реальновременному публичному API Bluesky (public.api.bsky.social), где активно OSC-сообщество и публикуются ссылки на YouTube-премьеры и тизеры; 3) расширить список хештегов YouTube (включая ru-теги) и добавить Object Show Community Wiki в мониторинг новых страниц; 4) добавить общий временной бюджет (22с) и timeout=8 на каждый запрос.
- **Гипотеза:** Добавление сортировки по дате загрузки (CAISAhAB) в yt_html_search и подключение поиска Bluesky + расширенных YouTube-хештегов увеличит число свежих находок автоскаутов (включая новости и инди-премьеры) без превышения 25-секундного лимита.
- **Итог теста и применения:** ✅ `auto_scouts.py` обновлён и прошёл живой тест: видео=49, новостей=3, статистика={"yt_html_search": {"videos": 45, "news": 0, "error": ""}, "yt_hashtags": {"videos": 4, "news": 0, "error": ""}, "playlist_rss": {"videos": 0, "news": 0, "error": ""}, "bluesky": {"videos": 0, "news": 0, "error": "bsky:SSLError, bsky:SSLError, bsky:SSLError, bsky:SSLError"}, "fandom_wiki": {"videos": 0, "news": 3, "error": "OSC Wiki:404"}}
<!-- EVOLVE_MEMORY_END -->
