"""Поиск дат выхода ожидаемых фильмов, сериалов и аниме через OpenAI с веб-поиском.

Проверка запускается по команде (инструмент release_check) и в фоне раз в LYOHA_RELEASE_EVERY_DAYS дней
(по умолчанию 14; 0 — фон выключен). Когда находится точная дата (день и месяц), lyoha_planner_db
ставит дело «Посмотреть X» на этот день.
"""

import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from openai import OpenAI

import lyoha_planner_db as db

MODEL = os.environ.get("LYOHA_RELEASE_MODEL", db.DEFAULT_MODEL)
EVERY_DAYS = int(os.environ.get("LYOHA_RELEASE_EVERY_DAYS", "14"))
_client = None
_lock = threading.Lock()  # одна проверка за раз (команда и фон не пересекаются)

SYSTEM = (
    "Ты помогаешь вести список ожидаемых премьер. Найди в интернете дату выхода и ответь строго в конце "
    "ответа двумя строками:\n"
    "ДАТА: YYYY-MM-DD (если известен точный день), YYYY-MM (известен только месяц), YYYY (только год) "
    "или НЕИЗВЕСТНО\n"
    "ИСТОЧНИК: сайт и что там сказано, коротко\n"
    "Правила: только официально объявленная дата (студия, дистрибьютор, стриминг, крупные новостные и "
    "киносайты), слухи и прогнозы фанатов не считаются. Для фильма — первая дата, когда его можно "
    "посмотреть: мировая премьера в кино или выход на стриминге (фестивальные показы не считаются). "
    "Для сериала и аниме — дата выхода первой серии указанного сезона (для аниме — в Японии). "
    "Если премьера уже состоялась, дай её дату. Если найдено несколько дат, бери самую раннюю общедоступную."
)


def _api():
    global _client
    if _client is None:
        _client = OpenAI(timeout=90.0)
    return _client


def _search_one(row):
    """Один релиз -> (release_date или None, источник). Исключение — при ошибке API."""
    today = datetime.now(db.TZ).strftime("%Y-%m-%d")
    q = (f"Сегодня {today}. Когда выходит {row['kind']} «{row['title']}»"
         + (f" ({row['notes']})" if row["notes"] else "")
         + (f"? Ранее было известно: {row['release_date']}." if row["release_date"] else "?"))
    final = _api().responses.create(
        model=MODEL, input=q, instructions=SYSTEM, tools=[{"type": "web_search"}],
        tool_choice={"type": "web_search"}, max_tool_calls=3, max_output_tokens=4000,
        reasoning={"effort": "low"}, store=False,
    )
    db.record_openai_usage(final)
    if final.status != "completed" or not any(item.type == "web_search_call" for item in final.output):
        raise RuntimeError("поиск не завершён")
    text = final.output_text
    m = re.findall(r"ДАТА:\s*([0-9]{4}(?:-[0-9]{2}){0,2}|НЕИЗВЕСТНО)", text)
    if not m:
        raise RuntimeError("не удалось разобрать ответ")
    date = None if m[-1] == "НЕИЗВЕСТНО" else m[-1]
    src = re.findall(r"ИСТОЧНИК:\s*(.+)", text)
    return date, (src[-1].strip()[:300] if src else "")


def _better(old, new):
    """Не теряем известное из-за неудачного поиска: «неизвестно» не затирает найденную раньше дату,
    менее точная дата затирает только если это перенос (новая позже старой)."""
    if not new:
        return old
    if not old or len(new) >= len(old):
        return new
    return new if new > old[:len(new)] else old


def check(rows, workers=4):
    """Проверить релизы параллельно. Возвращает строки-итоги для пересказа."""
    if not rows:
        return []
    with _lock:
        with ThreadPoolExecutor(workers) as ex:
            results = list(ex.map(lambda r: (r, _safe(r)), rows))
    out = []
    for row, (date, src, err) in results:
        if err:
            db.release_touch(row["id"])
            out.append(f"«{row['title']}»: проверить не получилось ({err})")
            continue
        new = _better(row["release_date"], db.norm_release_date(date))
        r2, action = db.release_set(row["id"], release_date=new or "", source=src)
        changed = (r2["release_date"] or "") != (row["release_date"] or "")
        line = db.describe_release(r2) + (" — НОВОЕ" if changed else " — без изменений")
        if action:
            line += f"; {action}"
        out.append(line)
    return out


def _safe(row):
    try:
        d, s = _search_one(row)
        return d, s, None
    except Exception as e:  # noqa: BLE001 — одна ошибка не должна ронять всю проверку
        return None, "", str(e)[:200]


def _background(logger):
    time.sleep(120)  # дать серверу подняться
    while True:
        try:
            rows = db.releases_to_check(background=True, every_days=EVERY_DAYS)
            if rows:
                for line in check(rows):
                    logger.info(f"releases: {line}")
        except Exception as e:  # noqa: BLE001
            logger.warning(f"releases background check failed: {e}")
        time.sleep(6 * 3600)


_started = False


def start_background(logger):
    global _started
    if _started or EVERY_DAYS <= 0:
        return
    _started = True
    threading.Thread(target=_background, args=(logger,), daemon=True, name="lyoha-releases").start()
