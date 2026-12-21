"""Локальный ответ на имя для WebSocket-прошивки Лёхи."""
import asyncio
import time
import uuid
import wave

from core.connection import ConnectionHandler
from core.handle.sendAudioHandle import sendAudio, send_stt_message, send_tts_message
from core.handle.textHandle import message_registry
from core.handle.textHandler.listenMessageHandler import ListenTextMessageHandler
from core.utils.util import pcm_to_data_stream

REPLY = "Да, слушаю!"
# У робота нет эхоподавления. Если человек продолжает говорить, не включаем динамик.
COMMAND_GRACE = 0.48


def is_name(text):
    return isinstance(text, str) and text.strip(" \t\r\n.,!?…").casefold() in {"лёха", "леха"}


class WakeListenHandler(ListenTextMessageHandler):
    def __init__(self):
        self.packets = []
        with wave.open("data/lyoha-wake.wav", "rb") as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (24000, 1, 2):
                raise ValueError("Для отклика нужен моно WAV 24 кГц, 16 бит")
            pcm_to_data_stream(wav.readframes(wav.getnframes()),
                               callback=self.packets.append, sample_rate=24000)
        if not self.packets:
            raise ValueError("Нет записи отклика Лёхи")

    async def handle(self, conn, msg_json):
        state = msg_json.get("state")
        if conn.wake_task and not conn.client_is_speaking and not conn.wake_task.done():
            conn.wake_task.cancel()
        if state == "detect" and is_name(msg_json.get("text")):
            conn.reset_audio_states()
            conn.last_activity_time = time.time() * 1000
            conn.wake_pending = True
            return

        await super().handle(conn, msg_json)
        if state == "start":
            conn.listening_started = True
            if conn.wake_pending and conn.client_listen_mode == "auto":
                conn.client_abort = False
                conn.wake_task = asyncio.create_task(self.greet_if_quiet(conn))
        conn.wake_pending = False

    async def greet_if_quiet(self, conn):
        try:
            await asyncio.sleep(COMMAND_GRACE)
            # Пакет мог прийти ровно в момент проверки. Даём VAD его разобрать.
            for _ in range(6):
                if conn.asr_audio_queue.empty():
                    break
                await asyncio.sleep(0.01)
            if (conn.stop_event.is_set() or conn.client_abort or conn.client_is_speaking
                    or conn.client_listen_mode != "auto" or conn.client_have_voice
                    or conn.last_is_voice or not conn.asr_audio_queue.empty()):
                return
            await send_stt_message(conn, "Лёха")
            await self.play(conn)
        except Exception:
            conn.logger.bind(tag=__name__).exception("Ошибка локального отклика")

    async def play(self, conn):
        if conn.client_abort or conn.stop_event.is_set():
            return
        conn.sentence_id = uuid.uuid4().hex
        try:
            await send_tts_message(conn, "sentence_start", REPLY)
            await sendAudio(conn, self.packets)
            conn.logger.bind(tag=__name__).info("Отправлено начало локального отклика")
        finally:
            if not conn.client_abort and not conn.stop_event.is_set():
                await send_tts_message(conn, "stop")


class WakeConnection(ConnectionHandler):
    radio = None
    listening_started = False
    wake_pending = False
    wake_task = None

    async def _route_message(self, message):
        # Перед detect прошивка присылает запись самого имени. Не отдаём её
        # в асинхронную очередь ASR, где она могла бы стать второй командой.
        if isinstance(message, bytes) and not self.listening_started and not self.conn_from_mqtt_gateway:
            return
        await super()._route_message(message)

    def chat(self, query, depth=0):
        # Повторный зов в открытом диалоге приходит от GigaAM, без detect.
        # startToChat уже отправил stt и tts/start и вызвал chat в executor.
        if depth == 0 and is_name(query):
            handler = message_registry.get_handler("listen")
            return asyncio.run_coroutine_threadsafe(handler.play(self), self.loop).result(timeout=5)
        return super().chat(query, depth)

    def clear_queues(self):
        # Сбрасываем эфир даже при быстром переходе от abort к listen/start.
        self.radio = None
        super().clear_queues()

    async def close(self, ws=None):
        self.radio = None
        if self.wake_task and not self.wake_task.done():
            self.wake_task.cancel()
        await super().close(ws)
