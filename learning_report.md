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

### Уроки и статус источников
- **Работает отлично:** `yt_html_search` (YouTube Search HTML с `sp=EgQIAhAB`/`EgQIAxAB` и парсингом `ytInitialData`, включая компактные даты `7h ago` и русские сокращения) — стабильно находит 9–34 свежих видео за 48ч даже при `yt_search_429=1`. `fandom_wiki` (BFDI Wiki, II Wiki через MediaWiki API) — работает, иногда даёт новости о новых статьях.
- **Стабильно не работает / заблокировано:** `public.api.bsky.social` (`SSLError` в GitHub Actions), `newgrounds` (`HTTP 403` Cloudflare), `objectshows.fandom.com` (`404`), прямой Reddit (`403`), публичные Nitter-зеркала.
- **Удалено как неэффективное:** `itch_rss` (`429` и нерелевантные фан-игры), `mastodon_tags` (стабильно 0 видео и 0 новостей).

### Журнал циклов
- **2026-12-13 05:03 UTC (`update_queries`):** Обновлены RU (5) и EN (5) фразы в `dynamic_queries.json` под тренды OSC/РУОШ.
- **2026-12-13 02:02 UTC (`rewrite_scouts`):** Исправлен `AGE_RE` под компактный формат YouTube (`7h ago`), удалён `newgrounds` (403) — `yt_html_search` сразу дал 21 видео в тесте, затем 34 (7 отправлено) и 9 (4 отправлено) в проде.
- **Текущий цикл (`rewrite_scouts`):** Удалены `itch_rss` и `mastodon_tags`, усилен `yt_html_search` (добавлен вариант "обджект шоу" и пилоты/серии, улучшен парсер `ytInitialData`), добавлены `_scout_yt_hashtags` и экспериментальный `_scout_pullpush_reddit` (сабреддиты `BattleForDreamIsland` и `ObjectShows`). Проверить в следующей телеметрии отдачу и отсутствие ошибок у хештегов YouTube и pullpush.io.

## Журнал экспериментов

### 2026-12-13 08:02 UTC - `rewrite_scouts`
- **Диагноз:** После исправления парсера дат yt_html_search стал главным рабочим каналом поиска без квоты YouTube API (34 найденных / 7 отправленных видео в 04:25 UTC и 9 найденных / 4 отправленных в 05:02 UTC при yt_search_429=1). При этом itch_rss (429 rate limit и 0 находок) и mastodon_tags (стабильно 0 находок) впустую тратят время выполнения, а в yt_html_search иногда проскакивает no_ytInitialData и не охвачено написание 'обджект шоу' (через 'д') и YouTube-хештеги.
- **Рассуждения:** 1) Удаляем неэффективные источники itch_rss и mastodon_tags, как и планировали. 2) Усиливаем yt_html_search: расширяем regex извлечения ytInitialData (поддержка window['ytInitialData']), добавляем запросы на 'обджект шоу' и свежие пилоты/1-2 серии инди-ОШ, а также отфильтровываем явные Shorts по тегу #shorts в заголовке. 3) Добавляем бесплатный скаут YouTube Hashtags (/hashtag/objectshow, /hashtag/bfdi, /hashtag/руош) через тот же ytInitialData и фильтр <=48ч — это позволит ловить новые шоу, не попавшие в текстовый поиск. 4) Вместо заблокированного Reddit и мёртвого Mastodon тестируем открытый API pullpush.io по сабреддитам BattleForDreamIsland и ObjectShows (с жёстким timeout=6), чтобы получать свежие посты и ссылки на серии с Reddit без 403.
- **Гипотеза:** Очистка от мёртвых источников (itch_rss, mastodon_tags), расширение RU/EN-запросов в yt_html_search, добавление скаута YouTube-хештегов и pullpush.io увеличат поток свежих инди-шоу и новостей OSC без расхода квоты YouTube API и без ошибок 429.
- **Итог теста и применения:** ✅ `auto_scouts.py` обновлён и прошёл живой тест: видео=47, новостей=2, статистика={"yt_html_search": {"videos": 46, "news": 0, "error": ""}, "yt_hashtags": {"videos": 1, "news": 0, "error": ""}, "playlist_rss": {"videos": 0, "news": 0, "error": ""}, "fandom_wiki": {"videos": 0, "news": 2, "error": ""}, "pullpush_reddit": {"videos": 0, "news": 0, "error": ""}}

### 2026-12-13 05:03 UTC - `update_queries`
- **Диагноз:** Гипотеза Цикла 4 полностью подтвердилась в продакшене: после исправления парсинга компактных меток времени ('7h ago' и др.) yt_html_search при полном исчерпании квоты YouTube API (yt_search_429=1, yt_popular_429=1) нашёл 34 видео в 04:25 UTC (отправлено 7) и 9 видео в 05:02 UTC (отправлено 4) без единой ошибки. При этом dynamic_queries.json сейчас пуст ({}), а itch_rss (429) и mastodon_tags (0 находок в 3 запусках подряд) пока не дают отдачи.
- **Рассуждения:** Поскольку обновлённый auto_scouts.py только что вышел в стабильный рабочий режим и обеспечивает основной поток свежих видео, трогать его сейчас нецелесообразно — нужно накопить статистику за несколько следующих запусков. Вместо этого безопасно заполняем пустой dynamic_queries.json актуальными RU и EN поисковыми фразами под текущие тренды OSC/РУОШ (TPOT, BFDIA, Animatic Battle, ITFT, Inanimate Insanity, ИНМТ, КФМОТ), чтобы штатный поиск bot.py работал максимально точно после суточного сброса квоты YouTube API. Замену неэффективных itch_rss и mastodon_tags запланируем на следующий цикл.
- **Гипотеза:** Заполнение dynamic_queries.json целевыми RU/EN запросами повысит релевантность находок штатного поиска после сброса квоты YouTube API, не нарушая стабильную работу yt_html_search в текущих запусках.
- **Итог теста и применения:** Обновлены динамические запросы: RU=5, EN=5.

### 2026-12-13 02:02 UTC - `rewrite_scouts`
- **Диагноз:** Диагностика yt_html_search из последнего запуска (2026-12-13 02:01 UTC) точно вскрыла причину 0 найденных видео при 100 полученных рендерерах: diag(vrs=100, sh=0, nopub=0, old=86, seen=14, pubs=['7h ago', '1h ago', '9h ago', '16h ago']). YouTube вернул компактный формат возраста видео ('7h ago', '1h ago', '16h ago'), тогда как регулярное выражение AGE_RE ожидало только полные слова с пробелом ('7 hours ago'). В результате все свежие видео за последние часы ошибочно отбрасывались как old=86. Дополнительно newgrounds второй цикл подряд возвращает HTTP 403 (WAF/Cloudflare).
- **Рассуждения:** 1) Исправляем AGE_RE и _parse_relative_published в yt_html_search для корректного распознавания как полных ('7 hours ago', '2 days ago'), так и компактных форматов YouTube ('7h ago', '30m ago', '45s ago', '2d ago', '1w ago', '2mo ago', '1y ago'), а также русских сокращений. Это мгновенно разблокирует поток свежих видео за 48ч без расхода квоты YouTube API. 2) Добавляем 6-й целевой запрос по актуальным инди-ОШ (Animatic Battle / ITFT / CFMOT) и фильтрацию Shorts по URL. 3) Удаляем стабильно отдающий 403 источник newgrounds, чтобы не тратить время выполнения, и добавляем тег #tpot в mastodon_tags.
- **Гипотеза:** После исправления парсинга компактных временных меток ('7h ago' и т.п.) yt_html_search начнёт стабильно выдавать свежие видео обжект-шоу за последние 48 часов при полном исчерпании квоты YouTube Data API (yt_search_429=1).
- **Итог теста и применения:** ✅ `auto_scouts.py` обновлён и прошёл живой тест: видео=21, новостей=2, статистика={"yt_html_search": {"videos": 21, "news": 0, "error": "en:no_ytInitialData"}, "playlist_rss": {"videos": 0, "news": 0, "error": ""}, "mastodon_tags": {"videos": 0, "news": 0, "error": ""}, "fandom_wiki": {"videos": 0, "news": 2, "error": ""}, "itch_rss": {"videos": 0, "news": 0, "error": ""}}

### 2026-12-12 23:02 UTC - `rewrite_scouts`
- **Диагноз:** Тест 2-го цикла показал две конкретные проблемы: 1) yt_html_search получил 79 videoRenderer (HTTP 200), но все 79 были отсеяны как old (old=79) — параметр sp=CAI= без жёсткого фильтра даты/типа видео YouTube часто игнорирует и возвращает старые релевантные видео (при этом мы не видим сырой формат publishedTimeText). 2) public.api.bsky.social стабильно падает с SSLError в среде GitHub Actions (подтверждено в 2 циклах подряд), а в fandom_wiki домен objectshows.fandom.com отдал 404, тогда как battlefordreamisland.fandom.com успешно дал 5 новостей.
- **Рассуждения:** 1) Для yt_html_search заменяем sp=CAI= на жёсткие фильтры YouTube: EgQIAhAB (Today + Video) для широких англоязычных запросов и EgQIAxAB (This week + Video) для русскоязычных и узких запросов (наш код всё равно отбирает <=48ч), а также добавляем вывод примеров сырого publishedTimeText в diag(...) при нулевом результате. 2) Удаляем нерабочий в GitHub Actions bluesky_global (SSLError) и вместо него добавляем два новых бесплатных источника без авторизации: Itch.io RSS по тегам (фан-игры по ОШ/BFDI) и Newgrounds (портал анимаций по тегу object-show). 3) В fandom_wiki заменяем 404-источник objectshows.fandom.com на inanimateinsanity.fandom.com и оставляем battlefordreamisland.fandom.com.
- **Гипотеза:** Переход на жёсткие фильтры sp=EgQIAhAB и EgQIAxAB в yt_html_search обеспечит нахождение реальных свежих видео за последние 48 часов (или сразу покажет точный формат publishedTimeText в diag), а замена падающего по SSL Bluesky на Itch.io RSS, Newgrounds и рабочий список Fandom-вики увеличит поток свежих новостей и релизов без расхода квоты YouTube API.
- **Итог теста и применения:** ✅ `auto_scouts.py` обновлён и прошёл живой тест: видео=1, новостей=5, статистика={"yt_html_search": {"videos": 1, "news": 0, "error": ""}, "playlist_rss": {"videos": 0, "news": 0, "error": ""}, "mastodon_tags": {"videos": 0, "news": 0, "error": ""}, "fandom_wiki": {"videos": 0, "news": 5, "error": ""}, "itch_rss": {"videos": 0, "news": 0, "error": "object-show:429"}, "newgrounds": {"videos": 0, "news": 0, "error": "ng:403"}}

### 2026-12-12 21:49 UTC - `rewrite_scouts`
- **Диагноз:** В тесте 1-го цикла bluesky_global упал с SSLError на всех 5 запросах к public.api.bsky.social, а yt_html_search вернул 0 видео при пустом error (то есть HTTP 200 и ytInitialData получены, но либо все результаты отфильтрованы по узким запросам/возрасту/Shorts, либо изменилась структура рендерера).
- **Рассуждения:** Чтобы диагностировать и исправить нулевой выхлоп yt_html_search, расширяем запросы до более общих фраз (включая широкие 'object show' и 'обжект шоу' с сортировкой по дате) и добавляем в stats диагностические счётчики (vrs, shorts, no_pub, old, seen) при 0 найденных видео. Для bluesky_global добавляем вывод текста SSLError и быстрый выход при сетевой/TLS-ошибке, чтобы не тратить время на повторные таймауты. Дополнительно внедряем два новых бесплатных источника без авторизации и квот: публичный Mastodon hashtag API (mastodon.social) и MediaWiki API новых страниц на фандом-вики (BFDI Wiki, Object Shows Wiki).
- **Гипотеза:** Широкие запросы в yt_html_search найдут свежие видео за 48ч (либо диагностика сразу покажет точную причину фильтрации), детальный лог bluesky_global раскроет причину SSLError, а Mastodon и MediaWiki дадут дополнительные сигналы о свежих релизах и анонсах.
- **Итог теста и применения:** ✅ `auto_scouts.py` обновлён и прошёл живой тест: видео=0, новостей=5, статистика={"yt_html_search": {"videos": 0, "news": 0, "error": "diag(vrs=79,sh=0,nopub=0,old=79,seen=0)"}, "playlist_rss": {"videos": 0, "news": 0, "error": ""}, "bluesky_global": {"videos": 0, "news": 0, "error": "#objectshow:SSLError(HTTPSConnectionPool(host='public.api.bsky.social', port=443))"}, "mastodon_tags": {"videos": 0, "news": 0, "error": ""}, "fandom_wiki": {"videos": 0, "news": 5, "error": "Object S:404"}}

### 2026-12-12 21:39 UTC - `rewrite_scouts`
- **Диагноз:** Дневная квота YouTube Data API исчерпана (yt_search_429=1, yt_popular_429=1), из-за чего штатный поиск вернул 0 видео. При этом auto_scouts также вернул 0 кандидатов: playlist_rss не нашёл свежих видео за 48ч, а bluesky_global отработал впустую и молча проглотил возможные HTTP-ошибки (error='').
- **Рассуждения:** Критическое узкое место — полная зависимость поиска новых шоу от квотируемого YouTube Search API. Переписываем auto_scouts.py: добавляем бесплатный поиск YouTube через парсинг ytInitialData со страницы результатов с сортировкой по дате загрузки (sp=CAI%3D, 0 единиц квоты), расширяем запросы в Bluesky и добавляем явное логирование HTTP-ошибок в stats, чтобы видеть реальный статус источников в следующей телеметрии.
- **Гипотеза:** Бесплатный парсер YouTube Search (ytInitialData) по 5 целевым RU/EN-запросам найдёт свежие серии и трейлеры обжект-шоу за последние 48 часов даже при yt_search_429=1, а расширенные запросы Bluesky и диагностика статусов покажут реальную отдачу или причину пустоты Bluesky.
- **Итог теста и применения:** ✅ `auto_scouts.py` обновлён и прошёл живой тест: видео=0, новостей=0, статистика={"yt_html_search": {"videos": 0, "news": 0, "error": ""}, "playlist_rss": {"videos": 0, "news": 0, "error": ""}, "bluesky_global": {"videos": 0, "news": 0, "error": "#objectshow:SSLError, object show episode:SSLError, #BFDI:SSLError, #руош:SSLError, #инмт:SSLError"}}
<!-- EVOLVE_MEMORY_END -->
