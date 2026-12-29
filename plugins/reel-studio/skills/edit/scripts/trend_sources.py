"""Public topic charts, a private dataset connector and original offline prompts."""
from datetime import datetime, timezone
import http.client
import json
import os
import re
from urllib.parse import quote, urlencode, urlsplit

# These prompts are original production exercises and have no popularity metrics.
# Each niche also supplies local keyword matches for imported posts and page titles.
NICHES = {
    "food": ("Еда", "food recipe coffee cooking cake kitchen bread еда кухня кофе хлеб рецепт торт",
             ("Секрет хруста", "Начните со звука готовой корочки. Покажите крупно один важный шаг и вернитесь к разлому."),
             ("Одна основа, два ужина", "Разделите заготовку пополам и снимите сверху, как две разные добавки меняют блюдо.")),
    "travel": ("Путешествия", "travel tourism city airport hotel train island tour город туризм остров путешествия поезд",
               ("Один поворот", "Покажите вид с главной улицы, сверните за угол и раскройте второе место в том же масштабе."),
               ("Маршрут по звуку", "Соберите три коротких фрагмента с уличными звуками. Дайте угадать место до общего плана.")),
    "sport": ("Спорт", "sport sports football fitness tennis league cup game olympics спорт фитнес футбол теннис лига кубок",
              ("Один момент с двух камер", "Снимите движение сбоку и спереди. Сведите оба ракурса по касанию мяча или пола."),
              ("Попытка за попыткой", "Поставьте камеру на штатив и склейте три дубля в одной точке движения. Оставьте реальный счёт.")),
    "tech": ("Технологии", "tech technology ai software app apple android google computer phone технологии ии приложение",
             ("Сколько нажатий", "Покажите одну задачу на экране и отмечайте каждое нажатие. Повторите с быстрым действием."),
             ("Проверка одной функции", "Назовите обещание интерфейса. Запишите непрерывный тест и остановите кадр на результате.")),
    "style": ("Стиль", "fashion beauty hair style design makeup dress мода стиль макияж красота дизайн",
              ("Силуэт за секунду", "Зафиксируйте камеру и смените один аксессуар на взмахе руки. Повторите три раза."),
              ("Деталь в другом свете", "Снимите один цвет у окна и в глубине комнаты с одинаковыми настройками камеры.")),
    "business": ("Бизнес", "business brand company startup market product sales бизнес бренд продажи продукт компания",
                 ("Путь одного заказа", "Покажите три этапа от пустой коробки до готовой посылки. Уберите из кадра адреса."),
                 ("Вопрос перед покупкой", "Поставьте частый вопрос в первый кадр. Ответьте одной демонстрацией с измеримым результатом.")),
    "culture": ("Кино и культура", "film movie cinema series actor actress art book кино фильм сериал актёр актриса книга",
                ("Эффект ракурса", "Снимите свой предмет снизу и сверху. Поменяйте порядок кадров и сравните впечатление."),
                ("Цвет задаёт настроение", "Осветите один и тот же кадр двумя способами. Предложите угадать жанр по цвету.")),
    "science": ("Наука", "science planet space nasa moon sun physics biology наука космос луна солнце планета физика",
                ("Прогноз до опыта", "Предложите угадать, какой предмет утонет в воде. Проверьте ответ в непрерывном кадре."),
                ("Масштаб рядом", "Начните с макросъёмки. Положите рядом линейку и покажите реальный размер объекта.")),
}

LANGUAGES = ("ru", "en", "uk", "de", "fr", "es", "it", "pt", "pl")
AGENT = "ReelStudio/5.0 (https://github.com/TrafimBrokh/reel-studio-codex)"
LIMIT = 8 * 1024 * 1024


def read_json(host, path, headers=None):
    """GET only, no cookies, credentials from URLs, redirect handling or retries."""
    if host in ("youtube.googleapis.com", "wikimedia.org"):
        conn = http.client.HTTPSConnection(host, timeout=6)
    else:
        from stream_import import PublicHTTPS
        conn = PublicHTTPS(host, timeout=6)
    try:
        conn.request("GET", path, headers={"User-Agent": AGENT, "Accept": "application/json",
                                           **(headers or {})})
        response = conn.getresponse()
        if response.status == 404:
            raise FileNotFoundError("HTTP 404")
        if response.status != 200:
            raise ValueError(f"HTTP {response.status}")
        raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError("Размер ответа превышает 8 МБ")
        return json.loads(raw.decode("utf-8-sig"))
    except FileNotFoundError:
        raise
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Не удалось загрузить JSON. Проверьте подключение и источник.") from None
    finally:
        conn.close()


def dataset():
    """Only the operator can configure this trusted, public dataset endpoint."""
    try:
        url = os.environ.get("REEL_TRENDS_DATASET_URL", "")
        p = urlsplit(url)
        if (p.scheme != "https" or not re.fullmatch(r"[a-zA-Z0-9.-]+\.[a-zA-Z]{2,63}", p.netloc)
                or p.query or p.fragment or p.path.startswith("//") or not p.path.endswith(".json")
                or not re.fullmatch(r"/[a-zA-Z0-9_./%~-]+", p.path)):
            raise ValueError
    except ValueError:
        raise ValueError("Задайте REEL_TRENDS_DATASET_URL для доверенного HTTPS-файла .json без параметров") from None
    data = read_json(p.netloc, p.path)
    if not isinstance(data, dict) or not data.get("fetched_utc"):
        raise ValueError("Набору данных нужна дата fetched_utc")
    return data


def youtube(region, category, top):
    if not re.fullmatch("[A-Z]{2}", region) or not re.fullmatch("[0-9]{1,4}", category):
        raise ValueError("Укажите код страны из двух букв и числовой код категории")
    key = os.environ.get("YOUTUBE_API_KEY", "")
    if not re.fullmatch("[A-Za-z0-9_-]+", key):
        raise ValueError("Укажите YOUTUBE_API_KEY в окружении редактора")
    query = urlencode(dict(part="snippet,statistics", chart="mostPopular", regionCode=region,
                           videoCategoryId=category, maxResults=min(50, top),
                           fields="items(id,snippet(title,channelTitle,publishedAt),statistics(viewCount))"))
    data = read_json("youtube.googleapis.com", "/youtube/v3/videos?" + query, {"X-Goog-Api-Key": key})
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("Неизвестный формат YouTube")
    result = []
    for row in data["items"]:
        if not isinstance(row, dict) or not re.fullmatch(r"[a-zA-Z0-9_-]{11}", str(row.get("id", ""))):
            continue
        snippet, stats = row.get("snippet"), row.get("statistics")
        if not isinstance(snippet, dict) or not isinstance(snippet.get("title"), str):
            continue
        views = str(stats.get("viewCount")) if isinstance(stats, dict) else ""
        result.append(dict(title=snippet["title"], channel=snippet.get("channelTitle"),
                           timestamp=snippet.get("publishedAt"),
                           views=int(views) if re.fullmatch("[0-9]{1,20}", views) else None,
                           url="https://www.youtube.com/watch?v=" + str(row["id"])))
    return result


def wiki_top(lang, now):
    # The most recent complete UTC day may not be available yet.
    for offset in (1, 2):
        when = datetime.fromtimestamp(now - offset * 86400, timezone.utc)
        path = f"/api/rest_v1/metrics/pageviews/top/{lang}.wikipedia.org/all-access/{when:%Y/%m/%d}"
        try:
            data = read_json("wikimedia.org", path)
            break
        except FileNotFoundError:
            if offset == 2:
                raise ValueError("Wikimedia ещё не опубликовала данные за последние два дня") from None
    try:
        batch = data["items"][0]
        rows = batch["articles"]
        date = f'{int(batch["year"]):04d}-{int(batch["month"]):02d}-{int(batch["day"]):02d}'
        if (not isinstance(rows, list) or date != when.date().isoformat()
                or batch["project"] not in (lang + ".wikipedia", lang + ".wikipedia.org")):
            raise ValueError
    except (KeyError, TypeError, IndexError, ValueError):
        raise ValueError("Неизвестный формат Wikimedia") from None
    articles = []
    for row in rows[:1000]:
        if not isinstance(row, dict):
            continue
        title = row.get("article")
        if (not isinstance(title, str) or not title or len(title) > 400
                or ":" in title or title in ("Main_Page", "Заглавная_страница", "-", ".", "..")
                or any(type(row.get(k)) is not int or row[k] < 0 for k in ("rank", "views"))):
            continue
        articles.append(dict(title=title.replace("_", " "), rank=row["rank"], views=row["views"],
                             date=date, url=f"https://{lang}.wikipedia.org/wiki/{quote(title, safe='')}"))
    if not articles:
        raise ValueError("Wikimedia не вернула статей")
    return sorted(articles, key=lambda a: a["rank"])


def topics(db, now, lang, refresh, automatic):
    if lang not in LANGUAGES:
        raise ValueError("Выберите язык Википедии")
    db.execute("CREATE TABLE IF NOT EXISTS wiki(lang TEXT PRIMARY KEY, updated REAL, items TEXT)")
    cached = db.execute("SELECT updated, items FROM wiki WHERE lang=?", (lang,)).fetchone()
    updated, rows = (cached[0], json.loads(cached[1])) if cached else (None, [])
    warning = ""
    if refresh or (automatic and (updated is None or now - updated >= 6 * 3600)):
        try:
            rows = wiki_top(lang, now)
            db.execute("INSERT OR REPLACE INTO wiki VALUES(?,?,?)", (lang, now, json.dumps(rows)))
            updated = now
        except (ValueError, OSError) as exc:
            if refresh:
                raise
            warning = str(exc)
    return rows, updated, warning
