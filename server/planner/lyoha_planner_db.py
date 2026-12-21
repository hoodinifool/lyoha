"""Хранилище Лёхи: дела/встречи (с датой или без) и именованные списки (фильмы, покупки, ...).

Используется плагином xiaozhi-server (голосовые инструменты). Время — локальное московское,
в формате «YYYY-MM-DDTHH:MM» (или просто «YYYY-MM-DD», если время не важно).
"""

import logging
import os
import re
import sqlite3
from datetime import datetime, date
from zoneinfo import ZoneInfo

DB_PATH = os.environ.get("LYOHA_PLANNER_DB", "data/planner/planner.db")
TZ = ZoneInfo(os.environ.get("LYOHA_TZ", "Europe/Moscow"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    notes TEXT DEFAULT '',
    due TEXT,                       -- 'YYYY-MM-DD' или 'YYYY-MM-DDTHH:MM', может быть пустым
    status TEXT DEFAULT 'active',   -- active | done | cancelled
    created_at TEXT,
    done_at TEXT
);
CREATE TABLE IF NOT EXISTS list_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    list_name TEXT NOT NULL,
    text TEXT NOT NULL,
    done INTEGER DEFAULT 0,
    created_at TEXT,
    done_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_plans ON plans(status, due);
CREATE INDEX IF NOT EXISTS idx_list ON list_items(list_name, done);
"""


def now_str():
    return datetime.now(TZ).strftime("%Y-%m-%dT%H:%M")


def norm_due(value):
    """'2026-11-25 15:00' / '2026-11-25T15:00:00' / '2026-11-25' -> каноничная строка; '' -> None."""
    if value in (None, ""):
        return None
    v = str(value).strip().replace(" ", "T")
    if len(v) == 10:
        return datetime.strptime(v, "%Y-%m-%d").strftime("%Y-%m-%d")
    dt = datetime.fromisoformat(v)
    if dt.tzinfo is not None:
        dt = dt.astimezone(TZ)
    return dt.strftime("%Y-%m-%dT%H:%M")


def connect():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    cols = {r[1] for r in con.execute("PRAGMA table_info(plans)")}
    if "daypart" not in cols:  # миграция: часть дня без точного времени
        try:
            con.execute("ALTER TABLE plans ADD COLUMN daypart TEXT")
        except sqlite3.OperationalError as e:  # параллельное подключение успело раньше
            if "duplicate column" not in str(e):
                raise
    return con


# Часть дня, когда точное время не названо. Порядок важен для сортировки.
DAYPARTS = {"утро": "08:00", "день": "13:00", "после обеда": "15:00", "вечер": "19:00", "ночь": "23:00"}
DAYPART_SAY = {"утро": "утром", "день": "днём", "после обеда": "после обеда", "вечер": "вечером", "ночь": "ночью"}
WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
          "сентября", "октября", "ноября", "декабря"]


def norm_daypart(value):
    if not value:
        return None
    v = " ".join(str(value).strip().lower().replace("ё", "е").split())
    aliases = {"утром": "утро", "днем": "день", "день": "день", "днём": "день", "обед": "после обеда",
               "после обеда": "после обеда", "вечером": "вечер", "ночью": "ночь", "дн": "день"}
    v = aliases.get(v, v)
    if v not in DAYPARTS:
        raise ValueError(f"daypart должен быть одним из: {', '.join(DAYPARTS)}")
    return v


def human_when(due, daypart=None):
    """'2026-11-24T19:00' -> 'завтра, вторник 24 ноября, в 19:00'."""
    if not due:
        return "без даты"
    d = date.fromisoformat(due[:10])
    today = datetime.now(TZ).date()
    delta = (d - today).days
    rel = {-1: "вчера", 0: "сегодня", 1: "завтра", 2: "послезавтра"}.get(delta)
    s = f"{WEEKDAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1]}"
    if d.year != today.year:
        s += f" {d.year}"
    if rel:
        s = f"{rel}, {s}"
    if len(due) > 10:
        s += f", в {due[11:16]}"
    elif daypart:
        s += f", {DAYPART_SAY.get(daypart, daypart)}"
    if delta < 0:
        s += " (уже прошло)"
    return s


def norm_list(name):
    return " ".join(str(name or "").strip().lower().split())


# ---------- дела и встречи ----------

def describe(row):
    keys = row.keys()
    dp = row["daypart"] if "daypart" in keys else None
    s = f"#{row['id']} {row['title']} — {human_when(row['due'], dp)}"
    if row["notes"]:
        s += f" ({row['notes']})"
    if row["status"] != "active":
        s += f" [{'сделано' if row['status'] == 'done' else 'отменено'}]"
    return s


def _check(due, daypart):
    """Время важнее части дня; часть дня без даты не имеет смысла."""
    due = norm_due(due)
    daypart = norm_daypart(daypart)
    if due and len(due) > 10:
        daypart = None
    if daypart and not due:
        raise ValueError("Для части дня нужна дата (due 'YYYY-MM-DD')")
    return due, daypart


def plan_add(title, due=None, notes="", daypart=None):
    due, daypart = _check(due, daypart)
    with connect() as con:
        cur = con.execute(
            "INSERT INTO plans(title, notes, due, daypart, created_at) VALUES (?,?,?,?,?)",
            (title.strip(), notes or "", due, daypart, now_str()),
        )
        return con.execute("SELECT * FROM plans WHERE id=?", (cur.lastrowid,)).fetchone()


def plan_list(date_from=None, date_to=None, text=None, include_done=False, undated=True):
    """Дела в интервале дат (включительно). Без интервала — все активные.
    undated=True добавляет дела без даты, когда интервал не задан."""
    sql = "SELECT * FROM plans WHERE 1=1"
    args = []
    if not include_done:
        sql += " AND status='active'"
    if date_from or date_to:
        sql += " AND due IS NOT NULL"
        if date_from:
            sql += " AND substr(due,1,10) >= ?"
            args.append(norm_due(date_from)[:10])
        if date_to:
            sql += " AND substr(due,1,10) <= ?"
            args.append(norm_due(date_to)[:10])
    elif not undated:
        sql += " AND due IS NOT NULL"
    if text:
        sql += " AND (lower(title) LIKE ? OR lower(notes) LIKE ?)"
        args += [f"%{text.lower()}%", f"%{text.lower()}%"]
    sql += (" ORDER BY due IS NULL, substr(due,1,10), CASE WHEN length(due)>10 THEN substr(due,12,5) ELSE "
            "CASE daypart WHEN 'утро' THEN '08:00' WHEN 'день' THEN '13:00' WHEN 'после обеда' THEN '15:00' "
            "WHEN 'вечер' THEN '19:00' WHEN 'ночь' THEN '23:00' ELSE '' END END, id LIMIT 60")
    with connect() as con:
        return con.execute(sql, args).fetchall()


def plan_update(plan_id, title=None, due=None, notes=None, status=None, daypart=None):
    sets, args = [], []
    if due is not None or daypart is not None:
        with connect() as con:
            r = con.execute("SELECT due, daypart FROM plans WHERE id=?", (int(plan_id),)).fetchone()
        if r is None:
            raise ValueError(f"Дело #{plan_id} не найдено")
        if due is None:  # меняется только часть дня — дата прежняя
            due = (r["due"] or "")[:10]
        elif daypart is None and due and len(str(due).strip()) == 10:
            daypart = r["daypart"]  # перенос на другой день сохраняет «вечером» и т.п.
        nd, ndp = _check(due, daypart)
        sets.append("daypart=?"); args.append(ndp)
        sets.append("due=?"); args.append(nd)
        due = None
    if title:
        sets.append("title=?"); args.append(title.strip())
    if due is not None:
        sets.append("due=?"); args.append(norm_due(due))
    if notes is not None:
        sets.append("notes=?"); args.append(notes)
    if status in ("active", "done", "cancelled"):
        sets.append("status=?"); args.append(status)
        sets.append("done_at=?"); args.append(now_str() if status != "active" else None)
    if not sets:
        raise ValueError("Нечего менять")
    with connect() as con:
        con.execute(f"UPDATE plans SET {', '.join(sets)} WHERE id=?", args + [int(plan_id)])
        row = con.execute("SELECT * FROM plans WHERE id=?", (int(plan_id),)).fetchone()
    if row is None:
        raise ValueError(f"Дело #{plan_id} не найдено")
    return row


# ---------- списки ----------

def list_add(list_name, items):
    name = norm_list(list_name)
    added = []
    with connect() as con:
        existing = {r["text"].lower() for r in con.execute(
            "SELECT text FROM list_items WHERE list_name=? AND done=0", (name,))}
        for it in items:
            it = str(it).strip()
            if it and it.lower() not in existing:
                con.execute("INSERT INTO list_items(list_name, text, created_at) VALUES (?,?,?)",
                            (name, it, now_str()))
                existing.add(it.lower())
                added.append(it)
    return name, added


def list_names():
    with connect() as con:
        return con.execute(
            "SELECT list_name, SUM(done=0) AS open, SUM(done=1) AS done FROM list_items "
            "GROUP BY list_name ORDER BY list_name").fetchall()


def list_get(list_name, include_done=False):
    sql = "SELECT * FROM list_items WHERE list_name=?" + ("" if include_done else " AND done=0")
    with connect() as con:
        return con.execute(sql + " ORDER BY id", (norm_list(list_name),)).fetchall()


def list_remove(list_name, items, mode="done"):
    """mode='done' — отметить (посмотрел/купил), 'delete' — удалить без следа."""
    name = norm_list(list_name)
    changed = []
    with connect() as con:
        rows = con.execute("SELECT * FROM list_items WHERE list_name=? AND done=0", (name,)).fetchall()
        for it in items:
            key = str(it).strip().lower()
            match = next((r for r in rows if r["text"].lower() == key), None) or \
                next((r for r in rows if key and key in r["text"].lower()), None)
            if match is None:
                continue
            if mode == "delete":
                con.execute("DELETE FROM list_items WHERE id=?", (match["id"],))
            else:
                con.execute("UPDATE list_items SET done=1, done_at=? WHERE id=?", (now_str(), match["id"]))
            changed.append(match["text"])
            rows = [r for r in rows if r["id"] != match["id"]]
    return name, changed


# ---------- расходы на OpenAI API и баланс ----------

USAGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS openai_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT, model TEXT,
    input INTEGER, output INTEGER, cache_read INTEGER, cache_write INTEGER, searches INTEGER,
    cost_usd REAL
);
CREATE TABLE IF NOT EXISTS openai_balance_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT, kind TEXT,            -- set (баланс по консоли) | topup (пополнение)
    usage_id INTEGER DEFAULT 0,
    amount_usd REAL
);
"""

# $ за 1 млн токенов: вход, выход, чтение и запись кэша. Поиск: $10 за 1000.
DEFAULT_MODEL = "gpt-6-luna"
PRICES = {
    "gpt-5.4-mini": (0.75, 4.50, 0.075, 0.75),
    "gpt-6-luna": (0.10, 0.50, 0.01, 0.125),
}
SEARCH_PRICE = 0.01


def _uconnect():
    con = connect()
    con.executescript(USAGE_SCHEMA)
    return con


def record_openai_usage(response):
    model = response.model
    usage = response.usage
    if usage is None:
        return
    try:
        base_model = re.sub(r"-\d{4}-\d{2}-\d{2}$", "", model)
        pi, po, pcr, pcw = PRICES[base_model]
        cache_read = getattr(usage.input_tokens_details, "cached_tokens", 0) or 0
        cache_write = getattr(usage.input_tokens_details, "cache_write_tokens", 0) or 0
        input_tokens = usage.input_tokens - cache_read - cache_write
        output_tokens = usage.output_tokens
        searches = sum(item.type == "web_search_call" for item in response.output)
        input_cost = input_tokens * pi + cache_read * pcr + cache_write * pcw
        output_cost = output_tokens * po
        if base_model == "gpt-6-luna" and usage.input_tokens > 272_000:
            input_cost *= 2
            output_cost *= 1.5
        cost = (input_cost + output_cost) / 1e6 + searches * SEARCH_PRICE
        with _uconnect() as con:
            con.execute(
                "INSERT INTO openai_usage(ts, model, input, output, cache_read, cache_write, searches, cost_usd) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (now_str(), model, input_tokens, output_tokens, cache_read, cache_write, searches, cost),
            )
    except (KeyError, sqlite3.Error) as exc:
        logging.getLogger(__name__).warning("Не удалось учесть запрос к %s: %s", model, exc)


def balance_event(kind, amount_usd):
    with _uconnect() as con:
        last = con.execute("SELECT COALESCE(MAX(id),0) AS m FROM openai_usage").fetchone()["m"]
        con.execute("INSERT INTO openai_balance_events(ts, kind, amount_usd, usage_id) VALUES (?,?,?,?)",
                    (now_str(), kind, float(amount_usd), last))


def spent_between(ts_from=None, ts_to=None):
    sql, args = "SELECT COALESCE(SUM(cost_usd),0) AS s, COUNT(*) AS n FROM openai_usage WHERE 1=1", []
    if ts_from:
        sql += " AND ts >= ?"; args.append(ts_from)
    if ts_to:
        sql += " AND ts < ?"; args.append(ts_to)
    with _uconnect() as con:
        r = con.execute(sql, args).fetchone()
    return r["s"], r["n"]


def balance_status():
    """Оценка остатка: последний 'set' + пополнения после него − расходы после него."""
    with _uconnect() as con:
        base = con.execute("SELECT * FROM openai_balance_events WHERE kind='set' ORDER BY id DESC LIMIT 1").fetchone()
        if base is None:
            return None
        topups = con.execute(
            "SELECT COALESCE(SUM(amount_usd),0) AS s FROM openai_balance_events WHERE kind='topup' AND id > ?",
            (base["id"],)).fetchone()["s"]
    with _uconnect() as con:
        spent = con.execute("SELECT COALESCE(SUM(cost_usd),0) AS s FROM openai_usage WHERE id > ?",
                            (base["usage_id"] or 0,)).fetchone()["s"]
    return {"set_at": base["ts"], "set_amount": base["amount_usd"], "topups": topups,
            "spent": spent, "remaining": base["amount_usd"] + topups - spent}


def is_overdue(row, now=None):
    """Срок прошёл: у дела со временем — момент в прошлом, у дела на день — день уже прошёл."""
    due = row["due"]
    if not due:
        return False
    now = now or datetime.now(TZ)
    if len(due) > 10:
        return due < now.strftime("%Y-%m-%dT%H:%M")
    return due < now.date().isoformat()


def upcoming_for_screen(limit=60, date_to=None, max_undated=60):
    """Список для экрана (робот сам делит его на страницы): сначала дела без даты («~— описание», серым),
    затем все незакрытые дела с датой по порядку дат, включая просроченные («!» — красным).
    Возвращает строки, показанные записи с датой, показанные без даты и сколько не поместилось."""
    all_rows = plan_list()  # активные: с датой по порядку, без даты — в конце
    undated = [r for r in all_rows if not r["due"]]
    dated = [r for r in all_rows if r["due"]]
    if date_to:
        last = norm_due(date_to)[:10]
        dated = [r for r in dated if r["due"][:10] <= last]
    shown_undated = undated[:min(max_undated, limit)]
    shown_dated = dated[:limit - len(shown_undated)]
    now = datetime.now(TZ)
    lines = [f"~— {r['title']}" for r in shown_undated]
    lines += [("!" if is_overdue(r, now) else "") + f"{r['due'][8:10]}/{r['due'][5:7]} {r['title']}"
              for r in shown_dated]
    more = len(undated) - len(shown_undated) + len(dated) - len(shown_dated)
    return lines, shown_dated, shown_undated, more


# ---------- ожидаемые релизы (фильмы, сериалы, аниме, которые ещё не вышли) ----------

RELEASES_SCHEMA = """
CREATE TABLE IF NOT EXISTS releases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    kind TEXT DEFAULT 'фильм',          -- фильм | сериал | аниме
    notes TEXT DEFAULT '',
    release_date TEXT,                  -- 'YYYY-MM-DD' | 'YYYY-MM' | 'YYYY' | NULL
    status TEXT DEFAULT 'waiting',      -- waiting (точной даты нет) | scheduled (есть дело) | done | cancelled
    plan_id INTEGER,                    -- дело «Посмотреть ...», когда известна точная дата
    last_checked TEXT,
    source TEXT DEFAULT '',
    created_at TEXT
);
"""
KINDS = ("фильм", "сериал", "аниме")


def _rconnect():
    con = connect()
    con.executescript(RELEASES_SCHEMA)
    return con


def norm_release_date(value):
    """'2027-03-05' / '2027-03' / '2027' / '' -> каноничная строка или None."""
    if value in (None, ""):
        return None
    v = str(value).strip()
    if v.lower() in ("none", "null", "неизвестно", "нет", "?"):
        return None
    for fmt, n in (("%Y-%m-%d", 10), ("%Y-%m", 7), ("%Y", 4)):
        if len(v) < n:
            continue
        try:
            return datetime.strptime(v[:n], fmt).strftime(fmt)
        except ValueError:
            continue
    raise ValueError("Дата выхода: 'YYYY-MM-DD', 'YYYY-MM' или 'YYYY'")


def human_release(rd):
    if not rd:
        return "дата выхода неизвестна"
    if len(rd) == 10:
        return "выходит " + human_when(rd)
    if len(rd) == 7:
        return f"выходит в {MONTHS_IN[int(rd[5:7]) - 1]} {rd[:4]} года, точный день неизвестен"
    return f"выходит в {rd} году, точная дата неизвестна"


MONTHS_IN = ["январе", "феврале", "марте", "апреле", "мае", "июне", "июле", "августе",
             "сентябре", "октябре", "ноябре", "декабре"]


def describe_release(row):
    s = f"#{row['id']} {row['kind']} «{row['title']}» — {human_release(row['release_date'])}"
    if row["notes"]:
        s += f" ({row['notes']})"
    if row["status"] == "scheduled":
        s += f"; записано дело «Посмотреть {row['title']}»"
    elif row["status"] in ("done", "cancelled"):
        s += " [посмотрено]" if row["status"] == "done" else " [убрано]"
    return s


def _day_month(rd):
    d = date.fromisoformat(rd)
    return f"{d.day} {MONTHS[d.month - 1]}" + (f" {d.year}" if d.year != datetime.now(TZ).year else "")


def _watch_title(row):
    return f"Посмотреть {row['title']}"


def _apply_release_date(con, rid, release_date, source=None):
    """Сохранить дату выхода. Точная дата -> дело «Посмотреть X» на этот день (создать или перенести);
    дата стала неточной (перенос) -> дело отменяется, релиз снова ждёт. Возвращает (row, что сделано)."""
    row = con.execute("SELECT * FROM releases WHERE id=?", (rid,)).fetchone()
    if row is None:
        raise ValueError(f"Релиз #{rid} не найден")
    rd = norm_release_date(release_date)
    action = ""
    plan = con.execute("SELECT * FROM plans WHERE id=?", (row["plan_id"],)).fetchone() if row["plan_id"] else None
    if plan is not None and plan["status"] == "done":  # уже посмотрел
        con.execute("UPDATE releases SET status='done' WHERE id=?", (rid,))
        return con.execute("SELECT * FROM releases WHERE id=?", (rid,)).fetchone(), ""
    status, plan_id = "waiting", row["plan_id"]
    if rd and len(rd) == 10:
        status = "scheduled"
        notes = f"премьера: {row['kind']}" + (f", {row['notes']}" if row["notes"] else "")
        if plan is None or plan["status"] == "cancelled":
            cur = con.execute(
                "INSERT INTO plans(title, notes, due, created_at) VALUES (?,?,?,?)",
                (_watch_title(row), notes, rd, now_str()))
            plan_id = cur.lastrowid
            action = f"поставлено дело на {_day_month(rd)}"
        elif plan["due"] != rd:
            con.execute("UPDATE plans SET due=?, daypart=NULL WHERE id=?", (rd, plan_id))
            action = f"дело перенесено на {_day_month(rd)}"
    elif plan is not None and plan["status"] == "active":
        con.execute("UPDATE plans SET status='cancelled', done_at=? WHERE id=?", (now_str(), plan_id))
        action = f"точная дата пропала (перенос), дело «{_watch_title(row)}» снято"
    sets = "release_date=?, status=?, plan_id=?, last_checked=?"
    args = [rd, status, plan_id, now_str()]
    if source is not None:
        sets += ", source=?"
        args.append(source)
    con.execute(f"UPDATE releases SET {sets} WHERE id=?", args + [rid])
    return con.execute("SELECT * FROM releases WHERE id=?", (rid,)).fetchone(), action


def release_add(title, kind="фильм", release_date=None, notes="", source=""):
    kind = (kind or "фильм").strip().lower()
    if kind not in KINDS:
        kind = "фильм"
    title = title.strip()
    with _rconnect() as con:
        # lower() в SQLite не знает кириллицу — сравниваем в Python
        dup = next((r for r in con.execute("SELECT * FROM releases WHERE status IN ('waiting','scheduled')")
                    if r["title"].lower().replace("ё", "е") == title.lower().replace("ё", "е")), None)
        if dup is not None:
            return dup, "уже есть в списке ожидаемых"
        cur = con.execute("INSERT INTO releases(title, kind, notes, created_at) VALUES (?,?,?,?)",
                          (title, kind, notes or "", now_str()))
        return _apply_release_date(con, cur.lastrowid, release_date, source)


def release_set(rid, release_date=None, status=None, title=None, notes=None, source=None):
    with _rconnect() as con:
        row = con.execute("SELECT * FROM releases WHERE id=?", (int(rid),)).fetchone()
        if row is None:
            raise ValueError(f"Релиз #{rid} не найден")
        if title:
            con.execute("UPDATE releases SET title=? WHERE id=?", (title.strip(), row["id"]))
            if row["plan_id"]:
                con.execute("UPDATE plans SET title=? WHERE id=?", (f"Посмотреть {title.strip()}", row["plan_id"]))
        if notes is not None:
            con.execute("UPDATE releases SET notes=? WHERE id=?", (notes, row["id"]))
        if status in ("done", "cancelled"):
            con.execute("UPDATE releases SET status=? WHERE id=?", (status, row["id"]))
            if row["plan_id"]:
                con.execute("UPDATE plans SET status=?, done_at=? WHERE id=? AND status='active'",
                            (status, now_str(), row["plan_id"]))
            return con.execute("SELECT * FROM releases WHERE id=?", (row["id"],)).fetchone(), \
                ("отмечено посмотренным" if status == "done" else "убрано из ожидаемых")
        return _apply_release_date(con, row["id"], release_date if release_date is not None else row["release_date"],
                                   source)


def _sync_release_status(con):
    """Дело «Посмотреть X» закрыли — релиз тоже закрыт."""
    con.execute("UPDATE releases SET status=(SELECT p.status FROM plans p WHERE p.id=releases.plan_id) "
                "WHERE status='scheduled' AND plan_id IN (SELECT id FROM plans WHERE status IN ('done','cancelled'))")


def release_list(include_closed=False):
    with _rconnect() as con:
        _sync_release_status(con)
        sql = "SELECT * FROM releases" + ("" if include_closed else " WHERE status IN ('waiting','scheduled')")
        # сначала с точной датой по порядку, потом по месяцу/году, в конце без даты
        return con.execute(sql + " ORDER BY release_date IS NULL, release_date, id").fetchall()


def release_screen_lines(rows):
    """Строки для экрана: «дд/мм Название» для точных дат, серым («~») — месяц/год или «?»."""
    out = []
    for r in rows:
        rd = r["release_date"]
        if rd and len(rd) == 10:
            yy = f"/{rd[2:4]}" if rd[:4] != datetime.now(TZ).strftime("%Y") else ""
            out.append(f"{rd[8:10]}/{rd[5:7]}{yy} {r['title']}")
        elif rd and len(rd) == 7:
            out.append(f"~{rd[5:7]}/{rd[2:4]} {r['title']}")
        elif rd:
            out.append(f"~{rd} {r['title']}")
        else:
            out.append(f"~? {r['title']}")
    return out


def _days_since(ts):
    if not ts:
        return 10 ** 6
    return (datetime.now(TZ).replace(tzinfo=None) - datetime.fromisoformat(ts)).days


def releases_to_check(background=False, text=None, every_days=14):
    """Что проверять. По команде — все незакрытые (или найденные по text), кроме уже вышедших;
    в фоне — то же, но только те, что не проверялись every_days дней."""
    today = datetime.now(TZ).date().isoformat()
    out = []
    for r in release_list():
        if r["status"] == "scheduled" and r["release_date"] < today:
            continue  # уже вышло, дело стоит
        if text and text.lower() not in r["title"].lower():
            continue
        if background and _days_since(r["last_checked"]) < every_days:
            continue
        out.append(r)
    return out


def release_touch(rid):
    with _rconnect() as con:
        con.execute("UPDATE releases SET last_checked=? WHERE id=?", (now_str(), int(rid)))
