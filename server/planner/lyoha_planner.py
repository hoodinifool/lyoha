"""Инструменты OpenAI: дела/встречи и списки Лёхи (данные в data/planner/planner.db)."""

from config.logger import setup_logging
from plugins_func.register import register_function, ToolType, ActionResponse, Action

import json

import lyoha_planner_db as db

try:
    from core.providers.tools.device_mcp.mcp_handler import call_mcp_tool
except Exception:  # вне сервера (тесты)
    call_mcp_tool = None

TAG = __name__
logger = setup_logging()

LIST_HINT = (
    "Название списка — существительное во множественном числе, в нижнем регистре, без лишних слов: "
    "«фильмы», «сериалы», «книги», «покупки», «подарки», «идеи». Всегда используй одно и то же "
    "название для одного списка; если не уверен, какие списки уже есть, сначала вызови list_show без параметров."
)


def _ok(text):
    return ActionResponse(Action.REQLLM, text, None)


def _err(e):
    logger.bind(tag=TAG).warning(f"planner error: {e}")
    return ActionResponse(Action.REQLLM, f"Ошибка: {e}", None)


# ---------- дела и встречи ----------

WHEN_RULES = (
    "Как переводить слова о времени (текущая дата, день недели и время — в служебной пометке реплики): "
    "«завтра», «послезавтра», «через три дня», «через неделю» — прибавь дни к сегодняшней дате; "
    "«через месяц» — то же число следующего месяца (если такого числа нет — последний день месяца); "
    "«через год» — та же дата через год; «в пятницу» — ближайшая будущая пятница (если сегодня пятница — сегодня, "
    "если время ещё не прошло, иначе через неделю); «в следующую пятницу» — пятница следующей недели; "
    "«15-го» или «15 декабря» без года — ближайшая такая дата в будущем; «на выходных» — ближайшая суббота, "
    "в notes «на выходных»; «на следующей неделе» — понедельник следующей недели, в notes «на следующей неделе»; "
    "«в конце месяца» — последний день месяца. "
    "Точное время («в восемь», «в 15:30», «через два часа») — due 'YYYY-MM-DDTHH:MM'; если время без даты — "
    "сегодня, а если оно уже прошло — завтра; «в восемь» без уточнения выбирай ближайшее будущее разумное время "
    "(утро или вечер). Расплывчатое время («утром», «днём», «после обеда», «вечером», «ночью») — НЕ придумывай "
    "часы: due 'YYYY-MM-DD' + daypart. «Вечером», «днём» без даты — сегодня; если эта часть дня уже прошла — завтра. "
    "Без даты вообще — due не передавай."
)

plan_add_desc = {
    "type": "function",
    "function": {
        "name": "plan_add",
        "description": (
            "Записать дело, встречу или план: «напомни сделать X», «напомни позвонить маме», «запиши, что в "
            "пятницу в 15:00 встреча с Петей», «надо оплатить интернет», «в субботу день рождения Оли». "
            "Вещи, которые надо посмотреть, купить, прочитать (фильмы, продукты, книги) без срока, записывай не "
            "сюда, а в list_add. " + WHEN_RULES + " "
            "Ответ инструмента содержит дату словами — коротко повтори её пользователю, чтобы он мог поправить "
            "(«записал на завтра вечер»)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Коротко что сделать, с глаголом: «Позвонить маме», «Встреча с Петей»"},
                "due": {"type": "string", "description": "'YYYY-MM-DDTHH:MM' если названо точное время, 'YYYY-MM-DD' если только день; не передавай, если даты нет"},
                "daypart": {"type": "string", "enum": ["утро", "день", "после обеда", "вечер", "ночь"],
                            "description": "Часть дня, если сказано «утром/днём/после обеда/вечером/ночью» без точного времени; нужен due-дата"},
                "notes": {"type": "string", "description": "Подробности (место, что взять, «на выходных»), если были"},
            },
            "required": ["title"],
        },
    },
}


@register_function("plan_add", plan_add_desc, ToolType.WAIT)
def plan_add(title, due=None, notes="", daypart=None):
    try:
        return _ok("Записано: " + db.describe(db.plan_add(title, due, notes, daypart)))
    except Exception as e:
        return _err(e)


plan_list_desc = {
    "type": "function",
    "function": {
        "name": "plan_list",
        "description": (
            "Показать дела и встречи: «какие у меня дела», «что у меня завтра», «какие планы на выходные», "
            "«когда встреча с Петей», «что на этой неделе». Для конкретного дня или периода передай date_from/date_to. "
            "Без дат вернутся все невыполненные дела, включая дела без даты. "
            "Зачитывай пользователю коротко: время и суть, без номеров, если о них не спросили."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "date_from": {"type": "string", "description": "С какой даты, 'YYYY-MM-DD'"},
                "date_to": {"type": "string", "description": "По какую дату включительно, 'YYYY-MM-DD'"},
                "text": {"type": "string", "description": "Поиск по словам, например «Петя»"},
                "include_done": {"type": "boolean", "description": "Включить выполненные и отменённые"},
            },
            "required": [],
        },
    },
}


@register_function("plan_list", plan_list_desc, ToolType.WAIT)
def plan_list(date_from=None, date_to=None, text=None, include_done=False):
    try:
        rows = db.plan_list(date_from, date_to, text, bool(include_done))
        if not rows:
            return _ok("Ничего не найдено.")
        return _ok(f"Сейчас {db.now_str().replace('T', ' ')}. Найдено {len(rows)}:\n" +
                   "\n".join(db.describe(r) for r in rows))
    except Exception as e:
        return _err(e)


plan_update_desc = {
    "type": "function",
    "function": {
        "name": "plan_update",
        "description": (
            "Изменить дело: перенести («перенеси встречу на 16:00»), переименовать, отметить сделанным "
            "(status=done: «я позвонил маме») или отменить (status=cancelled: «встречи не будет», «удали»). "
            "Номер дела (id) узнай через plan_list, если его нет в разговоре. Слова о времени переводи так же, как в plan_add."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "id": {"type": "integer", "description": "Номер дела"},
                "title": {"type": "string"},
                "due": {"type": "string", "description": "Новое время 'YYYY-MM-DDTHH:MM' или 'YYYY-MM-DD'; пустая строка — убрать дату"},
                "daypart": {"type": "string", "enum": ["утро", "день", "после обеда", "вечер", "ночь"],
                            "description": "Новая часть дня без точного времени"},
                "notes": {"type": "string"},
                "status": {"type": "string", "enum": ["active", "done", "cancelled"]},
            },
            "required": ["id"],
        },
    },
}


@register_function("plan_update", plan_update_desc, ToolType.WAIT)
def plan_update(id, title=None, due=None, notes=None, status=None, daypart=None):
    try:
        return _ok("Обновлено: " + db.describe(db.plan_update(id, title, due, notes, status, daypart)))
    except Exception as e:
        return _err(e)


async def _show_on_screen(conn, title, text, seconds=60):
    """Показать список на экране робота. False — прошивка не умеет (старая) или нет связи с устройством."""
    mcp = getattr(conn, "mcp_client", None)
    if call_mcp_tool is None or mcp is None or not mcp.has_tool("self_screen_show_list"):
        return False
    await call_mcp_tool(conn, mcp, "self_screen_show_list",
                        json.dumps({"title": title, "text": text, "seconds": seconds}, ensure_ascii=False),
                        timeout=10)
    return True


plan_show_desc = {
    "type": "function",
    "function": {
        "name": "plan_show",
        "description": (
            "Показать на экране робота все незакрытые дела: сначала дела без даты (серым), затем дела с датой "
            "списком «число/месяц описание» по порядку дат; просроченные (срок прошёл, но не отмечены сделанными) "
            "горят красным: "
            "«покажи мои дела», «выведи список дел», «покажи на экране, что у меня ближайшее». "
            "Если дел больше, чем влезает, список разбит на страницы — листать кнопками громкости (вверх — дальше, вниз — назад). "
            "После вызова скажи очень коротко, что показал: если есть просроченные — сколько их и какое самое старое, "
            "иначе назови ближайшее дело; "
            "весь список вслух не читай. Если пользователь просит прочитать дела вслух, а не показать, — plan_list."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "date_to": {"type": "string", "description": "Показать только до этой даты включительно, 'YYYY-MM-DD'"},
            },
            "required": [],
        },
    },
}


@register_function("plan_show", plan_show_desc, ToolType.SYSTEM_CTL)
async def plan_show(conn, date_to=None, **_):
    try:
        limit = 60  # робот листает страницы кнопками громкости
        lines, rows, undated_rows, more = db.upcoming_for_screen(limit, date_to)
        text = "\n".join(lines) if lines else "Незакрытых дел нет."
        if more:
            text += f"\nещё {more}"
        overdue = [r for r in rows if db.is_overdue(r)]
        upcoming = [r for r in rows if not db.is_overdue(r)]
        spoken = (f"просрочено {len(overdue)}, самое старое: {db.describe(overdue[0])}; " if overdue else "") + \
                 ("ближайшее: " + db.describe(upcoming[0]) if upcoming else "будущих дел нет")
        title = f"Дела до {date_to[8:10]}/{date_to[5:7]}" if date_to else "Мои дела"
        if not await _show_on_screen(conn, title, text):
            return _ok("Экран робота не поддерживает показ списка (старая прошивка). Прочитай дела вслух коротко:\n"
                       + "\n".join(db.describe(r) for r in rows))
        return _ok(f"Показал на экране {len(rows) + len(undated_rows)} дел ({spoken}). "
                   + ("Если списка много, скажи, что листать можно кнопками громкости. " if len(lines) > 7 else "")
                   + (f"Без даты {len(undated_rows)}. " if undated_rows else "")
                   + (f"Ещё {more} не поместились." if more else ""))
    except Exception as e:
        return _err(e)


# ---------- списки ----------

list_add_desc = {
    "type": "function",
    "function": {
        "name": "list_add",
        "description": (
            "Добавить пункты в список. Используй, когда пользователь хочет что-то посмотреть, купить, "
            "прочитать, попробовать и т.п., даже если он говорит «напомни»: «напомни посмотреть "
            "Ночной дозор» -> list_name «фильмы», items [«Ночной дозор»]; «надо купить молоко и хлеб» -> "
            "«покупки», [«молоко», «хлеб»]. Названия фильмов и книг пиши с заглавной буквы, как принято. "
            + LIST_HINT
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "list_name": {"type": "string", "description": "Название списка"},
                "items": {"type": "array", "items": {"type": "string"}, "description": "Пункты"},
            },
            "required": ["list_name", "items"],
        },
    },
}


@register_function("list_add", list_add_desc, ToolType.WAIT)
def list_add(list_name, items):
    try:
        if isinstance(items, str):
            items = [items]
        name, added = db.list_add(list_name, items)
        total = len(db.list_get(name))
        if not added:
            return _ok(f"Всё это уже есть в списке «{name}». Всего в нём {total}.")
        return _ok(f"Добавлено в «{name}»: {', '.join(added)}. Всего в списке {total}.")
    except Exception as e:
        return _err(e)


list_show_desc = {
    "type": "function",
    "function": {
        "name": "list_show",
        "description": (
            "Показать список: «какие фильмы я хотел посмотреть», «что купить», «что в списке книг». "
            "Без list_name вернёт названия всех списков с количеством пунктов. "
            "Если пунктов много, назови первые несколько и спроси, продолжать ли. " + LIST_HINT
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "list_name": {"type": "string", "description": "Название списка; пусто — показать все списки"},
                "include_done": {"type": "boolean", "description": "Включить отмеченные (уже посмотрел/купил)"},
            },
            "required": [],
        },
    },
}


@register_function("list_show", list_show_desc, ToolType.WAIT)
def list_show(list_name=None, include_done=False):
    try:
        if not list_name:
            rows = db.list_names()
            if not rows:
                return _ok("Списков пока нет.")
            return _ok("Списки: " + "; ".join(
                f"«{r['list_name']}» — {r['open']} пунктов" + (f", отмечено {r['done']}" if r["done"] else "")
                for r in rows))
        rows = db.list_get(list_name, bool(include_done))
        name = db.norm_list(list_name)
        if not rows:
            others = [r["list_name"] for r in db.list_names()]
            return _ok(f"Список «{name}» пуст." + (f" Есть списки: {', '.join(others)}." if others else ""))
        return _ok(f"Список «{name}», {len(rows)} пунктов:\n" + "\n".join(
            r["text"] + (" (отмечено)" if r["done"] else "") for r in rows))
    except Exception as e:
        return _err(e)


list_remove_desc = {
    "type": "function",
    "function": {
        "name": "list_remove",
        "description": (
            "Убрать пункты из списка: «я посмотрел Ночной дозор», «молоко купил» -> mode=done (отметить); "
            "«удали из списка», «вычеркни, передумал» -> mode=delete. " + LIST_HINT
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "list_name": {"type": "string"},
                "items": {"type": "array", "items": {"type": "string"}},
                "mode": {"type": "string", "enum": ["done", "delete"]},
            },
            "required": ["list_name", "items"],
        },
    },
}


@register_function("list_remove", list_remove_desc, ToolType.WAIT)
def list_remove(list_name, items, mode="done"):
    try:
        if isinstance(items, str):
            items = [items]
        name, changed = db.list_remove(list_name, items, mode)
        if not changed:
            return _ok(f"В списке «{name}» таких пунктов не нашлось.")
        verb = "Удалено" if mode == "delete" else "Отмечено"
        return _ok(f"{verb} в «{name}»: {', '.join(changed)}. Осталось {len(db.list_get(name))}.")
    except Exception as e:
        return _err(e)


# ---------- баланс OpenAI API ----------

def _money(x):
    return f"${x:.2f}"


balance_set_desc = {
    "type": "function",
    "function": {
        "name": "balance_set",
        "description": (
            "Запомнить текущий баланс счёта OpenAI API, когда пользователь его называет "
            "(«у меня на балансе 9 долларов 40 центов», «баланс в консоли 12.5»): kind=set. "
            "Если пользователь говорит, что пополнил счёт («закинул 10 долларов»): kind=topup."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "amount_usd": {"type": "number", "description": "Сумма в долларах"},
                "kind": {"type": "string", "enum": ["set", "topup"]},
            },
            "required": ["amount_usd", "kind"],
        },
    },
}


@register_function("balance_set", balance_set_desc, ToolType.WAIT)
def balance_set(amount_usd, kind="set"):
    try:
        db.balance_event(kind, amount_usd)
        st = db.balance_status()
        if st is None:
            return _ok("Пополнение записано, но стартовый баланс ещё не задан: попроси назвать текущий баланс из консоли.")
        return _ok(f"Записано. Расчётный остаток сейчас {_money(st['remaining'])}.")
    except Exception as e:
        return _err(e)


balance_show_desc = {
    "type": "function",
    "function": {
        "name": "balance_show",
        "description": (
            "Баланс и расходы на OpenAI API: «какой у меня баланс», «сколько осталось денег на API», "
            "«сколько я потратил сегодня / за месяц». Остаток расчётный: баланс, который называл "
            "пользователь, минус расходы Лёхи с того момента. Деньги называй словами, округляя до центов."
        ),
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}


@register_function("balance_show", balance_show_desc, ToolType.WAIT)
def balance_show():
    try:
        today = db.now_str()[:10]
        month = today[:7]
        spent_today, n_today = db.spent_between(today)
        spent_month, n_month = db.spent_between(month + "-01")
        lines = [f"Потрачено сегодня {_money(spent_today)} ({n_today} запросов к модели), "
                 f"с начала месяца {_money(spent_month)} ({n_month} запросов)."]
        st = db.balance_status()
        if st is None:
            lines.append("Стартовый баланс не задан: попроси пользователя назвать баланс из platform.openai.com → Billing.")
        else:
            lines.append(
                f"Расчётный остаток {_money(st['remaining'])}: баланс {_money(st['set_amount'])} "
                f"на {st['set_at'].replace('T', ' ')}" +
                (f", пополнения {_money(st['topups'])}" if st["topups"] else "") +
                f", с тех пор потрачено {_money(st['spent'])}.")
            if n_today:
                lines.append(f"При сегодняшнем темпе остатка хватит примерно на "
                             f"{max(0, int(st['remaining'] / max(spent_today, 0.01)))} таких дней.")
        return _ok(" ".join(lines))
    except Exception as e:
        return _err(e)


list_screen_desc = {
    "type": "function",
    "function": {
        "name": "list_screen",
        "description": (
            "Показать список на экране робота: «покажи список фильмов», «выведи на экран покупки», "
            "«покажи мои списки». Без list_name покажет все списки с количеством пунктов. "
            "Длинный список разбит на страницы — листать кнопками громкости (вверх — дальше, вниз — назад). "
            "После вызова скажи очень коротко, что показал и сколько пунктов; сам список вслух не читай. "
            "Если просят прочитать вслух, а не показать, — list_show. " + LIST_HINT
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "list_name": {"type": "string", "description": "Название списка; пусто — показать все списки"},
            },
            "required": [],
        },
    },
}


@register_function("list_screen", list_screen_desc, ToolType.SYSTEM_CTL)
async def list_screen(conn, list_name=None, **_):
    try:
        if not list_name:
            rows = db.list_names()
            lines = [f"{r['list_name'].capitalize()} — {r['open']}" for r in rows]
            title, what = "Мои списки", f"{len(rows)} списков"
            fallback = "; ".join(lines) or "списков нет"
        else:
            name = db.norm_list(list_name)
            rows = db.list_get(name)
            lines = [f"— {r['text']}" for r in rows][:60]
            title, what = name.capitalize(), f"{len(rows)} пунктов в списке «{name}»"
            fallback = ", ".join(r["text"] for r in rows) or "пусто"
        text = "\n".join(lines) if lines else "Пусто."
        if not await _show_on_screen(conn, title, text):
            return _ok("Экран робота не поддерживает показ списка (старая прошивка). Прочитай вслух коротко: " + fallback)
        return _ok(f"Показал на экране: {what}."
                   + (" Если пунктов много, скажи, что листать можно кнопками громкости." if len(lines) > 7 else "")
                   + ("" if rows else " Список пуст — так и скажи."))
    except Exception as e:
        return _err(e)


# ---------- ожидаемые релизы ----------

try:
    import lyoha_releases as releases
    releases.start_background(logger.bind(tag=TAG))
except Exception as e:  # без openai (тесты) — только хранилище
    releases = None
    logger.bind(tag=TAG).warning(f"releases checker unavailable: {e}")

RELEASE_HINT = (
    "Ожидаемые — это фильмы, сериалы и аниме, которые ещё не вышли. Когда у релиза появляется точная дата "
    "(день и месяц), автоматически ставится дело «Посмотреть X» на день выхода."
)

release_add_desc = {
    "type": "function",
    "function": {
        "name": "release_add",
        "description": (
            "Добавить в список ожидаемых фильм, сериал или аниме, который ещё не вышел: «жду новый сезон X, "
            "запиши», «добавь в ожидаемые X», «когда выйдет X — запиши», «напомни посмотреть X, когда выйдет». "
            "ПЕРЕД вызовом найди дату выхода через web_search (официальная дата, не слухи; для сериала и аниме — "
            "первая серия нужного сезона, для аниме — в Японии) и передай её в release_date с той точностью, "
            "что известна. Если релиз уже вышел, не используй этот инструмент — добавь в список list_add. "
            + RELEASE_HINT + " Коротко скажи пользователю, что узнал о дате и что записал."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Название как принято по-русски; для сериала и аниме с сезоном: «Магическая битва, 3 сезон»"},
                "kind": {"type": "string", "enum": ["фильм", "сериал", "аниме"]},
                "release_date": {"type": "string", "description": "'YYYY-MM-DD' если известен день, 'YYYY-MM' если только месяц, 'YYYY' если только год; не передавай, если неизвестно"},
                "notes": {"type": "string", "description": "Уточнение для поиска: оригинальное название, год, студия"},
                "source": {"type": "string", "description": "Откуда дата, коротко"},
            },
            "required": ["title", "kind"],
        },
    },
}


@register_function("release_add", release_add_desc, ToolType.WAIT)
def release_add(title, kind="фильм", release_date=None, notes="", source=""):
    try:
        row, action = db.release_add(title, kind, release_date, notes, source)
        return _ok(("Записано в ожидаемые: " if action != "уже есть в списке ожидаемых" else "Уже было: ")
                   + db.describe_release(row) + (f". {action}." if action else "."))
    except Exception as e:
        return _err(e)


release_list_desc = {
    "type": "function",
    "function": {
        "name": "release_list",
        "description": (
            "Список ожидаемых релизов с известными датами выхода (из базы, без поиска): «что я жду», «какие "
            "премьеры у меня в списке», «покажи ожидаемые». screen=true — показать на экране робота (строки "
            "«дд/мм название», неточные даты серым), тогда вслух список не читай, скажи коротко сколько и "
            "ближайшую премьеру. Для свежей проверки дат — release_check. " + RELEASE_HINT
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "screen": {"type": "boolean", "description": "Показать на экране робота"},
                "include_closed": {"type": "boolean", "description": "Включить посмотренные и убранные"},
            },
            "required": [],
        },
    },
}


@register_function("release_list", release_list_desc, ToolType.SYSTEM_CTL)
async def release_list(conn, screen=False, include_closed=False, **_):
    try:
        rows = db.release_list(bool(include_closed))
        if not rows:
            return _ok("Список ожидаемых пуст.")
        if screen:
            if await _show_on_screen(conn, "Ожидаемые", "\n".join(db.release_screen_lines(rows))):
                return _ok(f"Показал на экране {len(rows)} ожидаемых. Ближайшее: {db.describe_release(rows[0])}."
                           + (" Листать — кнопками громкости." if len(rows) > 7 else ""))
            return _ok("Экран не поддерживает список, прочитай вслух коротко:\n"
                       + "\n".join(db.describe_release(r) for r in rows))
        return _ok(f"Ожидаемые, {len(rows)}:\n" + "\n".join(db.describe_release(r) for r in rows))
    except Exception as e:
        return _err(e)


release_check_desc = {
    "type": "function",
    "function": {
        "name": "release_check",
        "description": (
            "Заново поискать в интернете даты выхода ожидаемых релизов и обновить их: «проверь релизы», "
            "«проверь даты выхода», «что нового с премьерами», «когда выйдет X из моего списка» (передай text). "
            "Проверка занимает до минуты. Ответ — итог по каждому; перескажи коротко только новое и найденные "
            "точные даты (по ним уже поставлены дела «Посмотреть …»), про неизменившиеся скажи одной фразой. "
            "Если релиза нет в списке ожидаемых — найди дату сам через web_search и предложи добавить. "
            + RELEASE_HINT
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Часть названия, если спрашивают про конкретный релиз"},
            },
            "required": [],
        },
    },
}


@register_function("release_check", release_check_desc, ToolType.WAIT)
def release_check(text=None):
    try:
        if releases is None:
            return _ok("Проверка недоступна: модуль поиска не загрузился.")
        rows = db.releases_to_check(text=text)
        if not rows:
            return _ok("Проверять нечего: " + ("в ожидаемых такого нет." if text else "список ожидаемых пуст "
                                              "или всё уже вышло."))
        return _ok("Итог проверки:\n" + "\n".join(releases.check(rows)))
    except Exception as e:
        return _err(e)


release_update_desc = {
    "type": "function",
    "function": {
        "name": "release_update",
        "description": (
            "Изменить ожидаемый релиз: пользователь сам назвал дату («X выходит 5 марта») — release_date; "
            "«я посмотрел X» — status=done; «убери X из ожидаемых», «передумал ждать» — status=cancelled. "
            "Номер (id) узнай через release_list. " + RELEASE_HINT
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "release_date": {"type": "string", "description": "'YYYY-MM-DD', 'YYYY-MM' или 'YYYY'"},
                "title": {"type": "string"},
                "notes": {"type": "string"},
                "status": {"type": "string", "enum": ["done", "cancelled"]},
            },
            "required": ["id"],
        },
    },
}


@register_function("release_update", release_update_desc, ToolType.WAIT)
def release_update(id, release_date=None, title=None, notes=None, status=None):
    try:
        row, action = db.release_set(id, release_date, status, title, notes)
        return _ok("Обновлено: " + db.describe_release(row) + (f"; {action}." if action else "."))
    except Exception as e:
        return _err(e)
