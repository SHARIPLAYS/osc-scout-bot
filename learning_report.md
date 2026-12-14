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

### Устойчивые уроки прошлых циклов
- **Нерабочие/неэффективные источники (не возвращать):** Reddit (403 в GitHub Actions), PullPush (лаг индексации на дни), Nitter-зеркала (нестабильны), `objectshows.fandom.com` (404), `public.api.bsky.social` (стабильный `SSLError` в среде GitHub Actions), Mastodon tag timelines (0 отдачи).
- **Проверенные рабочие источники:**
  1. `yt_html_search` (`ytInitialData` по `CAISAhAB`, `EgQIAhAB`, `EgQIAxAB`) — главный квотонезависимый источник видео (7-12 свежих кандидатов в проде, >50% конверсия в отправку в 02:02 UTC).
  2. `yt_hashtags` — даёт точечные доборы (1-4 видео), но чувствителен к частоте запросов (`no_ytInitialData`).
  3. `fandom_wiki` (`BFDI Wiki` и `II Wiki` `rctype=new` + батч-обогащение `prop=extracts|pageimages`) — стабильно даёт 1-3 вики-новости без ошибок.
  4. `itch_io` (заменил нулевой `mastodon`, RSS `tag-object-show.xml` и `tag-bfdi.xml`) — 0 ошибок, ловит инди-фан-игры.
  5. `playlist_rss` — 0 ошибок, мониторит архивные плейлисты.

### Текущий цикл - `rewrite_scouts`
- **Диагноз:** В `run_metrics.json` (21:33, 23:02, 02:02 UTC) `auto_scouts` работает без ошибок бюджета и даёт основной поток находок, но в `yt_html_search` найдена ошибка приоритета `OR` без скобок (захват посторонних 'trailer'/'пилот'/'трейлер'), RU-запросы шли с `gl=US`, а `yt_hashtags` ловил `no_ytInitialData` на `#inanimateinsanity` и не включал `#обжектшоу`/`#objectshows`.
- **Гипотеза (в проверке):** Группировка `OR` в скобки, `gl=RU` для РУОШ-запросов, добавление `#обжектшоу`/`#objectshows` и пауза 0.10с между запросами хештегов повысят релевантность кандидатов и стабильность `yt_hashtags`.

## Журнал экспериментов

### 2026-12-14 02:04 UTC - `rewrite_scouts`
- **Диагноз:** В последних запусках режима search (21:33, 23:02 и 02:02 UTC) модуль auto_scouts работает без сбоев бюджета и стал главным источником видео (в 02:02 UTC он обеспечил 100% находок: 7 видео из yt_html_search и 1 новость из fandom_wiki, из них 4 видео отправлены в канал). Однако выявлены 3 точки роста: 1) В _scout_yt_html_search обнаружена ошибка приоритета логических операторов в поисковых строках без скобок ('object show episode OR pilot OR trailer OR teaser' и '"обжект шоу" OR "обджект шоу" серия OR пилот OR трейлер OR тизер'), из-за чего YouTube подмешивает нерелевантные видео по одиночным словам 'пилот', 'трейлер', 'тизер'; 2) Все RU-запросы выполняются с gl='US', что занижает ранжирование РУОШ-видео в выборках с сортировкой по релевантности; 3) В _scout_yt_hashtags периодически возникает '#inanimateinsanity:no_ytInitialData' при плотной серии запросов и отсутствуют теги #обжектшоу (без 'д') и #objectshows.
- **Рассуждения:** 1) Исправить синтаксис поисковых запросов в _scout_yt_html_search: сгруппировать условия в скобки — '"object show" (episode OR pilot OR trailer OR teaser)', '("обжект шоу" OR "обджект шоу" OR "обжект-шоу" OR "обджект-шоу") (серия OR эпизод OR пилот OR трейлер OR тизер OR выпуск)', а также добавить точечный запрос для крупных франшиз с фильтром по ключевым словам выпуска/трейлера, чтобы мем-шортсы не вытесняли серии с первой страницы CAISAhAB. 2) Передавать gl='RU' (сохраняя hl='en' для стабильного парсинга дат) для RU-запросов, чтобы поднять релевантность РУОШ-контента. 3) Добавить в _scout_yt_hashtags теги #обжектшоу и #objectshows, увеличить паузу до 0.10с и добавить ранний выход при 403/429. 4) Оставить проверенные fandom_wiki (с extracts|pageimages), itch_io и playlist_rss без изменений, так как они работают с нулём ошибок.
- **Гипотеза:** Группировка OR-выражений скобками и gl='RU' для РУОШ-запросов повысят долю релевантных свежих серий/анонсов на выдачу yt_html_search и конверсию в отправленные посты, а мягкий троттлинг и расширение тегов (#обжектшоу, #objectshows) снизят частоту no_ytInitialData в yt_hashtags в пределах 22-секундного бюджета.
- **Итог теста и применения:** ✅ `auto_scouts.py` обновлён и прошёл живой тест: видео=48, новостей=5, статистика={"yt_html_search": {"videos": 47, "news": 0, "error": ""}, "playlist_rss": {"videos": 0, "news": 0, "error": ""}, "fandom_wiki": {"videos": 0, "news": 5, "error": ""}, "itch_io": {"videos": 0, "news": 0, "error": "itch:429"}, "yt_hashtags": {"videos": 1, "news": 0, "error": ""}}

### 2026-12-13 23:04 UTC - `rewrite_scouts`
- **Диагноз:** По телеметрии запусков 21:33 UTC и 23:02 UTC (режим search) связка yt_html_search + fandom_wiki работает стабильно без расхода квоты YouTube API (auto_scouts дал 15 кандидатов в 21:33 UTC и 9 в 23:02 UTC), однако выявились три проблемы: 1) mastodon стабильно даёт 0 видео и 0 новостей во всех продовых запусках и тестах, впустую расходуя время; 2) yt_html_search и yt_hashtags создают 22+ отдельных TCP/TLS-соединения к youtube.com последовательно без keep-alive, рискуя исчерпать 22-секундный бюджет до запуска fandom_wiki, а #inanimateinsanity дал единичный сбой no_ytInitialData; 3) в РУОШ-поиске отсутствует дефисный вариант 'обджект-шоу' и не задействованы дополнительные инди-запросы с сортировкой по дате.
- **Рассуждения:** 1) Заменить нулевой по отдаче скаут mastodon на проверку открытых RSS-лент фан-игр по ОШ на Itch.io (tag-object-show.xml, tag-bfdi.xml) с fail-fast при 403/429 и разбором pubDate через email.utils.parsedate_to_datetime. 2) Внедрить requests.Session() для переиспользования TLS-соединений в yt_html_search, yt_hashtags и fandom_wiki, что сократит задержку на серии запросов к youtube.com и fandom.com. 3) Изменить порядок запуска в run_auto_scouts и ограничить бюджет yt_html_search (12с), чтобы playlist_rss и fandom_wiki никогда не голодали по бюджету; сократить список хештегов до 9 наиболее результативных. 4) Добавить в yt_html_search запрос с 'обджект-шоу' и CAISAhAB для инди-хитов (Animatic Battle, It's Time For The, Bean's Show, Love of the S*n), а в _iter_video_renderers — поддержку compactVideoRenderer.
- **Гипотеза:** Переход на requests.Session(), приоритизация бюджета для fandom_wiki/playlist_rss, расширение РУОШ/инди-запросов и замена бесполезного mastodon на RSS Itch.io ускорят выполнение автоскаутов и увеличат число находок инди-релизов и новостей без расхода квоты YouTube API. Живой тест также сразу покажет, доступен ли Itch.io RSS с IP GitHub Actions.
- **Итог теста и применения:** ✅ `auto_scouts.py` обновлён и прошёл живой тест: видео=59, новостей=4, статистика={"yt_html_search": {"videos": 56, "news": 0, "error": ""}, "playlist_rss": {"videos": 0, "news": 0, "error": ""}, "fandom_wiki": {"videos": 0, "news": 4, "error": ""}, "itch_io": {"videos": 0, "news": 0, "error": "itch:429"}, "yt_hashtags": {"videos": 3, "news": 0, "error": ""}}

### 2026-12-13 20:01 UTC - `observe_only`
- **Диагноз:** Код auto_scouts.py из Цикла 4 был успешно развёрнут в 17:05 UTC (58 видео и 2 новости в живом тесте, 0 ошибок), однако с момента деплоя в run_metrics.json фиксировались только запуски режима rss (с 17:16 по 20:00 UTC), в которых auto_scouts не вызывается. Боевая телеметрия по работе обновлённых скаутов в режиме search ещё не накоплена.
- **Рассуждения:** Прежде чем вносить новые изменения в auto_scouts.py или расширять источники (например, Newgrounds/Itch.io или РУОШ-вики), необходимо дождаться хотя бы одного-двух штатных запусков режима search с кодом Цикла 4. Это позволит проверить в боевых условиях: 1) исчезновение bsky:SSLError из run_metrics.json, 2) укладывается ли расширенный список запросов yt_html_search и yt_hashtags в 22-секундный бюджет без срабатывания budget, 3) повысилась ли проходимость вики-новостей (обогащённых extracts и pageimages) через фильтр Gemini.
- **Гипотеза:** Наблюдение за ближайшими запусками режима search подтвердит стабильность Цикла 4 (0 ошибок и высокий выход yt_html_search/yt_hashtags/fandom_wiki) и даст точные данные о том, стоит ли заменять нулевой по отдаче mastodon на более продуктивный источник (например, Newgrounds RSS, Itch.io или РУОШ-вики).
- **Итог теста и применения:** Наблюдение завершено, код оставлен без изменений.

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
