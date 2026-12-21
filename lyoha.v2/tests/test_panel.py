"""Run in the existing server image with only test code mounted, no live database."""
from datetime import datetime
import hashlib
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch, AsyncMock

from aiohttp import web
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import lyoha_panel as panel
import lyoha_planner_db as db


class PanelTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db.DB_PATH = temp.name + "/planner.db"
        self.now = datetime(2026, 12, 20, 15, 30, tzinfo=db.TZ)

    def test_migration(self):
        with sqlite3.connect(db.DB_PATH) as c:
            c.executescript(db.SCHEMA)
            c.execute("INSERT INTO plans(title, due) VALUES ('Обед','2026-12-21')")
        row = db.plan_list()[0]
        self.assertEqual((row['priority'], row['category']), ('normal', None))
        self.assertEqual(row['title'], 'Обед')
        self.assertEqual(len(db.plan_list(text='обед')), 1)
        db.plan_update(row["id"], priority="important", category="work")
        self.assertEqual(len(db.plan_list(priority="important", category="work")), 1)
        self.assertEqual(db.plan_list(category="personal"), [])
        self.assertIn("важное, работа", db.describe(db.plan_list()[0]))
        db.plan_update(row["id"], priority="normal", category="personal")
        self.assertEqual(db.plan_list(category="personal")[0]["priority"], "normal")
        self.assertEqual(db.upcoming_for_screen(priority='important')[0], [])
        with self.assertRaises(ValueError):
            db.plan_update(row["id"], priority="xx")
        with self.assertRaises(ValueError):
            db.plan_add("xxx", category="xx")

    def test_focus(self):
        db.plan_add("Раньше", "2026-12-20T15:40")
        old = db.plan_add("Прошлое", "2026-12-20T15:29", priority="important")
        db.plan_add("Другое", "2026-12-21", priority="important")
        db.plan_add("Без срока", priority="important")
        p = db.plan_add("Письмо", "2026-12-20T16:30", priority="important", category="work")
        db.plan_add("Бассейн", "2026-12-20", daypart="вечер", priority="important", category="personal")
        data = panel.snapshot(self.now)
        self.assertEqual(data["focus"], "16:30  Письмо")
        self.assertTrue(data["tasks"][0].startswith("-!* "))
        self.assertTrue(any(x.startswith("w** ") for x in data["tasks"]))
        self.assertTrue(any(x.startswith("p** ") for x in data["tasks"]))
        db.plan_update(p["id"], status="done")
        db.plan_update(old["id"], status="cancelled")
        self.assertEqual(panel.snapshot(self.now)["focus"], "вечер  Бассейн")
        self.assertEqual(len(panel.snapshot(self.now)["tasks"]), 4)

    def test_undated_and_movies(self):
        self.assertEqual(panel.snapshot(self.now)['focus'], "")
        db.plan_add("Книги", priority="important")
        self.assertEqual(panel.snapshot(self.now)['focus'], "Без даты  Книги")
        db.list_add("Фильмы", ["Первый", "Второй"])
        db.list_remove("фильмы", ["Первый"])
        db.list_add("сериалы", ["Сериал"])
        self.assertEqual(panel.snapshot(self.now)["movies"], ["1. Второй"])

    def test_focus_is_not_limited_to_first_page(self):
        for i in range(63):
            db.plan_add(str(i), "2026-01-01")
        db.plan_add("Важное", "2026-12-21T09:00", priority="important")
        data = panel.snapshot(self.now)
        self.assertIn("21/12 09:00", data["focus"])
        self.assertEqual(len(data["tasks"]), 61)

    async def test_paired_request(self):
        key = os.urandom(32)
        uid = "test"
        pair = {"key": key.hex(), "client": hashlib.sha256(uid.encode()).hexdigest(), "mac": "mock"}
        with patch.object(panel, "_pair", return_value=pair):
            self.assertTrue(panel.paired("mock", uid))
            self.assertFalse(panel.paired("mock", "no"))
            self.assertFalse(panel.paired("other", uid))
            self.assertFalse(panel.valid_ticket("file.bin", ""))
            self.assertTrue(panel.valid_ticket("file.bin", panel.ticket("file.bin")))
            self.assertFalse(panel.valid_ticket("other.bin", panel.ticket("file.bin")))
            cipher = AESGCM(key)
            nonce = os.urandom(12)
            body = nonce + cipher.encrypt(nonce, b"panel-v1", None)
            req = AsyncMock(content_length=36)
            req.read.return_value = body
            response = await panel.handle(req, {"mock"})
            data = response.body
            self.assertEqual(json.loads(cipher.decrypt(data[:12], data[12:], nonce)), panel.snapshot())
            with self.assertRaises(web.HTTPForbidden):
                await panel.handle(req, {"old"})
            req.read.return_value = os.urandom(36)
            with self.assertRaises(web.HTTPForbidden):
                await panel.handle(req, {"mock"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
