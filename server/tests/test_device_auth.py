"""Offline checks for the voice server and firmware endpoints."""
import json
import os
import secrets
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from multidict import CIMultiDict
from core.api.ota_handler import OTAHandler
from core.auth import AuthenticationError
from core.websocket_server import WebSocketServer

DEVICE = "02:00:00:00:00:01"


class DeviceTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.key = secrets.token_hex(32)
        env = patch.dict(os.environ, LYOHA_DEVICE_KEY=self.key)
        env.start()
        self.addCleanup(env.stop)
        self.server = SimpleNamespace(allowed_devices={DEVICE}, auth_enable=True)
        self.ota = OTAHandler({"server": {"auth_key": secrets.token_hex(32),
            "auth": {"enabled": True, "allowed_devices": [DEVICE]},
            "websocket": "wss://voice.example.org/xiaozhi/v1/"}})

    def request(self, key="", device=DEVICE):
        return SimpleNamespace(method="POST", headers=CIMultiDict({"Device-Id": device, "Client-Id": "demo",
                                  "X-Lyoha-Key": key}), text=AsyncMock(return_value="{}"))

    async def test_reject(self):
        for req in (self.request(), self.request("invalid"), self.request(self.key, "unknown")):
            self.assertEqual((await self.ota.handle_post(req)).status, 403)
            self.assertEqual((await self.ota.handle_download(req)).status, 403)
            with self.assertRaises(AuthenticationError):
                await WebSocketServer._handle_auth(self.server, SimpleNamespace(request=req))

    async def test_missing_env(self):
        with patch.dict(os.environ, LYOHA_DEVICE_KEY=""):
            with self.assertRaises(AuthenticationError):
                await WebSocketServer._handle_auth(self.server, SimpleNamespace(request=self.request()))

    async def test_accept(self):
        req = self.request(self.key)
        with patch("core.api.ota_handler.get_local_ip", return_value="127.0.0.1"):
            body = json.loads((await self.ota.handle_post(req)).text)
        self.assertEqual(body["websocket"]["url"], "wss://voice.example.org/xiaozhi/v1/")
        await WebSocketServer._handle_auth(self.server, SimpleNamespace(request=req))
        self.assertNotIn("X-Lyoha-Key", req.headers)
