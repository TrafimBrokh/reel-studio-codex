"""Private project feed. Imports are inline files chosen by the user."""
from contextlib import closing
import csv
import io
import json
import sqlite3
import time

import trends
import trend_sources as sources


def load_export(data, now):
    text = data.get("text")
    if not isinstance(text, str) or len(text.encode("utf-8")) > 2 * 1024**2:
        raise ValueError("Выберите экспорт CSV или JSON до 2 МБ")
    text = text.lstrip("\ufeff")
    observed = data.get("observed", now)
    if type(observed) not in (int, float) or not 0 < observed <= now + 60:
        raise ValueError("Проверьте время файла")
    obj = list(csv.DictReader(io.StringIO(text))) if data.get("csv") is True else json.loads(text)
    rows, stamp = trends.export_rows(obj, observed)
    if len(rows) > 20000 or stamp > now + 60:
        raise ValueError("Проверьте дату наблюдения и лимит в 20 000 строк")
    return rows, stamp


def handle(session, data):
    action = data.get("action", "read")
    if action not in ("read", "wiki", "auto", "dataset", "youtube", "import", "prefer", "vote"):
        raise ValueError("Неизвестная команда ленты")
    now = time.time()
    try:
        if action == "youtube":
            return dict(videos=sources.youtube(str(data.get("region", "")), str(data.get("category", "")), 12))
        imported = None
        with closing(trends.database(session.storage / "trends.sqlite3")) as db, db:
            if action == "import":
                imported = trends.ingest_batches(db, [load_export(data, now)])
            elif action == "dataset":
                imported = trends.ingest_batches(db, [trends.export_rows(sources.dataset(), now)])
            elif action == "prefer":
                terms = data.get("terms")
                if not isinstance(terms, str) or len(terms) > 512:
                    raise ValueError("Укажите интересы через пробел")
                trends.profile(db, terms.split())
            elif action == "vote":
                code = data.get("code")
                if not isinstance(code, str) or data.get("vote") not in ("like", "hide", "clear"):
                    raise ValueError("Выберите ролик и оценку")
                trends.feedback(db, code, data["vote"])
            result = trends.feed(db, now, data.get("niche", "all"), data.get("lang", "ru"),
                                 8, data.get("metric", "views"), action, action == "auto")
            if imported is not None:
                result["imported"] = imported
            return result
    except (csv.Error, json.JSONDecodeError, RecursionError, UnicodeError, OverflowError):
        raise ValueError("Проверьте кодировку UTF-8, формат и даты в экспорте") from None
    except (sqlite3.Error, OSError):
        raise ValueError("Не удалось открыть источник ленты или базу проекта") from None
