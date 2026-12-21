"""Run in the xiaozhi container. Set LIVE_RADIO=1 to test real streams."""
import asyncio
import json
import os
import time
import unittest
from unittest.mock import patch

import opuslib_next
from core.providers.tts.dto.dto import ContentType, SentenceType, TTSMessageDTO
from core.providers.tts.lyoha_tts import TTSProvider
from lyoha_wake import WakeConnection
from plugins_func.functions.play_radio import JAPAN, STATIONS, UK, Radio, play_radio


class TestRadio(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.conn = WakeConnection({"exit_commands": []}, None, None, None, None, None)
        self.conn.loop = asyncio.get_running_loop()
        self.conn.bind_completed_event.set()
        self.conn.websocket = self
        self.conn.tts = TTSProvider({"params": {}}, True)
        self.conn.sentence_id = "radio"
        self.sent = []

    async def send(self, packet):
        self.sent.append(packet)

    async def asyncTearDown(self):
        self.conn.stop_event.set()
        self.conn.clear_queues()

    async def test_stations(self):
        for station in STATIONS:
            await play_radio(self.conn, station=station.name)
            self.assertIs(self.conn.radio.station, station)
        for name, expected in (("аниме", JAPAN[1]), ("Би Би Си", UK[-1]), ("английское радио", UK[0])):
            await play_radio(self.conn, station=name)
            self.assertIs(self.conn.radio.station, expected)
        await play_radio(self.conn, "stop")
        self.assertIsNone(self.conn.radio)
        for bad in ("https://example.org", "Байкал"):
            result = await play_radio(self.conn, station=bad)
            self.assertIn("нет", result.response)
            self.assertIsNone(self.conn.radio)
        result = await play_radio(self.conn, "list", group="jp")
        self.assertIn("Аниме", result.response)

    async def test_group(self):
        for key, stations in (("uk", UK), ("jp", JAPAN)):
            await play_radio(self.conn, group=key)
            self.assertIs(self.conn.radio.station, stations[0])
            self.conn.last_station = stations[0]
            await play_radio(self.conn, "previous")
            self.assertIs(self.conn.radio.station, stations[-1])
            self.conn.last_station = stations[-1]
            await play_radio(self.conn, "next")
            self.assertIs(self.conn.radio.station, stations[0])

    async def test_retry_and_failure(self):
        await play_radio(self.conn)
        current = self.conn.radio
        current.started = True
        with patch.object(Radio, "_receive", side_effect=EOFError) as receive, \
                patch.object(self.conn.tts, "to_tts_stream") as speak:
            current.stream(self.conn)
            self.assertEqual(receive.call_count, 2)
            speak.assert_called_once()
            self.assertIsNone(self.conn.radio)

    async def test_stale(self):
        await play_radio(self.conn)
        current = self.conn.radio
        self.conn.sentence_id = "new"
        with patch.object(Radio, "_receive") as receive:
            current.stream(self.conn)
            receive.assert_not_called()

    @unittest.skipUnless(os.getenv("LIVE_RADIO"), "Live radio disabled")
    async def test_live(self):
        conn = self.conn
        await conn.tts.open_audio_channels(conn)
        for station in STATIONS:
            with self.subTest(station=station.name):
                self.sent.clear()
                conn.sentence_id = station.name
                conn.client_abort = False
                conn.client_is_speaking = True
                await play_radio(conn, station=station.name)
                for kind in (SentenceType.FIRST, SentenceType.LAST):
                    conn.tts.tts_text_queue.put(TTSMessageDTO(conn.sentence_id, kind, ContentType.ACTION))
                start = time.monotonic()
                while time.monotonic() - start < 10:
                    packets = [p for p in self.sent if isinstance(p, bytes)]
                    if len(packets) >= 16 or conn.radio is None:
                        break
                    await asyncio.sleep(.05)
                self.assertGreaterEqual(len(packets), 16)
                self.assertEqual(json.loads(self.sent[0])["text"], station.name)
                decoder = opuslib_next.Decoder(24000, 1)
                pcm = b"".join(decoder.decode(p, 1440) for p in packets)
                self.assertTrue(any(pcm))
                self.assertEqual(len(pcm), 2880 * len(packets))
                self.assertLessEqual(len(conn.audio_rate_controller.queue), 13)
                await conn._route_message('{"type":"abort"}')
                self.assertIsNone(conn.radio)
                count = len(self.sent)
                await asyncio.sleep(.2)
                self.assertEqual(len(self.sent), count)
                self.assertEqual(json.loads(self.sent[-1])["state"], "stop")
                print(station.name, len(packets), "Opus frames, abort OK", flush=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
