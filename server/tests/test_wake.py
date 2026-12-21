"""Run inside the xiaozhi image, using its VAD, Opus codec and message handlers."""
import asyncio
import json
import time
import unittest
from unittest.mock import Mock, patch

import opuslib_next
from core.connection import ConnectionHandler
from core.providers.vad.silero import VADProvider
from lyoha_wake import WakeConnection, WakeListenHandler, message_registry


class TestWake(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.handler = WakeListenHandler()
        message_registry.register_handler(cls.handler)
        cls.vad = VADProvider({"model_dir": "models/snakers4_silero-vad"})

    async def asyncSetUp(self):
        self.sent = []
        self.conn = WakeConnection({"exit_commands": []}, None, None, None, None, None)
        self.conn.loop = asyncio.get_running_loop()
        self.conn.bind_completed_event.set()
        self.conn.websocket = self
        self.conn.vad = self.vad
        self.conn.asr = object()

    async def send(self, packet):
        self.sent.append((time.monotonic(), packet))

    async def listen(self, state, **kwargs):
        await self.conn._route_message(json.dumps(dict(type="listen", state=state, **kwargs)))

    async def wake(self):
        await self.conn._route_message(self.handler.packets[0])
        self.assertTrue(self.conn.asr_audio_queue.empty())
        await self.listen("detect", text="Лёха")
        await self.listen("start", mode="auto")

    def check_audio(self):
        states = [json.loads(p)["state"] for _, p in self.sent
                  if isinstance(p, str) and json.loads(p)["type"] == "tts"]
        self.assertEqual(states, ["start", "sentence_start", "stop"])
        decoder = opuslib_next.Decoder(24000, 1)
        packets = [p for _, p in self.sent if isinstance(p, bytes)]
        self.assertEqual(packets, self.handler.packets)
        pcm = b"".join(decoder.decode(p, 1440) for p in packets)
        self.assertGreater(len(pcm), 24000)
        self.assertTrue(any(pcm))
        self.assertFalse(self.conn.client_is_speaking)

    async def test_name(self):
        t = time.monotonic()
        await self.wake()
        await asyncio.wait_for(self.conn.wake_task, 3)
        self.check_audio()
        print("First Opus frame in %.3f s" % (next(t0 for t0, p in self.sent if isinstance(p, bytes)) - t))
        await self.listen("start", mode="auto")
        self.assertTrue(self.conn.wake_task.done())

    async def test_continuous_speech(self):
        await self.wake()
        # Feed real speech as incoming audio and run the same detector as the server.
        for packet in self.handler.packets[:8]:
            await self.conn._route_message(packet)
            frame = self.conn.asr_audio_queue.get_nowait()
            self.vad.is_vad(self.conn, frame)
        self.assertTrue(self.conn.client_have_voice)
        await self.conn.wake_task
        self.assertFalse(self.sent)
        with patch.object(ConnectionHandler, "chat") as chat:
            self.conn.chat("Лёха, какие новости?")
            chat.assert_called_once_with("Лёха, какие новости?", 0)

    async def test_repeated_name(self):
        from core.handle.sendAudioHandle import send_stt_message
        await send_stt_message(self.conn, "леха")
        await asyncio.to_thread(self.conn.chat, "леха")
        self.check_audio()

    async def test_abort(self):
        await self.wake()
        await self.conn._route_message('{"type":"abort"}')
        await self.conn.wake_task
        self.assertFalse(any(isinstance(p, bytes) for _, p in self.sent))

    async def test_manual(self):
        await self.listen("start", mode="manual")
        self.assertIsNone(self.conn.wake_task)
        self.assertFalse(self.sent)

    async def test_stop_before_greeting(self):
        await self.wake()
        self.conn.asr = None
        await self.listen("stop")
        await asyncio.sleep(0)
        self.assertTrue(self.conn.wake_task.cancelled())
        self.assertFalse(self.sent)

    async def test_second_detect(self):
        await self.wake()
        await self.listen("detect", text="Леха")
        await self.listen("start", mode="auto")
        await self.conn.wake_task
        self.check_audio()

    async def test_no_memory_request_for_wake_only(self):
        from core.providers.memory.mem_local_short.mem_local_short import MemoryProvider
        from core.utils.dialogue import Message
        memory = Mock(short_memory="test", save_to_file=True)
        memory.llm.api_key = "test"
        memory.llm.model_name = "test"
        history = [Message(role="system", content="test"),
                   Message(role="user", content="test", is_temporary=True)]
        await MemoryProvider.save_memory(memory, history)
        memory.llm.response_no_stream.assert_not_called()
        history.append(Message(role="user", content="Какие новости?"))
        memory.llm.response_no_stream.return_value = "{}"
        await MemoryProvider.save_memory(memory, history)
        memory.llm.response_no_stream.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
