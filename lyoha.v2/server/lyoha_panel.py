"""Read-only touch panel for one paired board, served on the existing OTA port."""
import asyncio
from datetime import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import time

from aiohttp import web
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import lyoha_planner_db as db


def _short(text, limit=72):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 3] + "..."


def _when(row, today):
    due = row["due"]
    if not due:
        return "Без даты"
    day = "" if due[:10] == today else due[8:10] + "/" + due[5:7]
    clock = due[11:16] or row["daypart"] or ""
    return (day + " " + clock).strip() or "Сегодня"


def snapshot(now=None):
    now = now or datetime.now(db.TZ)
    today = now.date().isoformat()
    tasks = db.plan_list(limit=-1)
    upcoming = next((r for r in tasks if r["priority"] == "important"
                     and not db.is_overdue(r, now)), None)
    focus = _when(upcoming, today) + "  " + _short(upcoming["title"]) if upcoming else ""
    groups = {"work": "w", "personal": "p", None: "-"}
    lines = []
    for r in tasks[:60]:
        important = r["priority"] == "important"
        mark = "!" if db.is_overdue(r, now) else "*" if important else "~" if not r["due"] else " "
        prefix = ("* " if important else "") + _when(r, today) + "  "
        lines.append(groups[r["category"]] + mark + prefix + _short(r["title"]))
    films = db.list_get("фильмы")
    movies = [str(n) + ". " + _short(r["text"]) for n, r in enumerate(films[:60], 1)]
    if len(tasks) > 60:
        lines.append("-~Ещё дел " + str(len(tasks) - 60))
    if len(films) > 60:
        movies.append("Ещё фильмов " + str(len(films) - 60))
    return {"focus": focus, "tasks": lines, "movies": movies}


def _pair():
    return json.loads(Path(__file__).with_name("pair.local.json").read_text())


async def handle(request, allowed_devices):
    if request.content_length != 36:
        raise web.HTTPForbidden()
    data = await request.read()
    pair = _pair()
    if pair["mac"] not in allowed_devices:
        raise web.HTTPForbidden()
    cipher = AESGCM(bytes.fromhex(pair["key"]))
    try:
        if cipher.decrypt(data[:12], data[12:], None) != b"panel-v1":
            raise web.HTTPForbidden()
    except (InvalidTag, ValueError):
        raise web.HTTPForbidden() from None
    content = json.dumps(await asyncio.to_thread(snapshot), ensure_ascii=False, separators=(",", ":")).encode()
    nonce = os.urandom(12)
    return web.Response(body=nonce + cipher.encrypt(nonce, content, data[:12]),
                        headers={"Cache-Control": "no-store"})


def paired(device_id, client_id):
    pair = _pair()
    return device_id.lower() == pair["mac"] and hmac.compare_digest(
        hashlib.sha256(client_id.encode()).hexdigest(), pair["client"])


def ticket(name, slot=None):
    if slot is None:
        slot = int(time.time()) // 300
    return hmac.digest(bytes.fromhex(_pair()["key"]), f"ota/{slot}/{name}".encode(), "sha256").hex()


def valid_ticket(name, value):
    slot = int(time.time()) // 300
    return value.isascii() and any(hmac.compare_digest(value, ticket(name, i)) for i in (slot, slot - 1))
