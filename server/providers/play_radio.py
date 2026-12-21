"""Интернет-радио для Лёхи. Входные адреса задаются только здесь."""
import os
import re
import select
import subprocess
import time
from dataclasses import dataclass

import opuslib_next
from core.providers.tts.dto.dto import SentenceType
from plugins_func.register import Action, ActionResponse, ToolType, register_function


@dataclass(frozen=True)
class Station:
    name: str
    codec: str
    url: str
    aliases: tuple = ()


JAPAN = (
    Station("J1 Hits", "mp3", "https://jenny.torontocast.com:2000/stream/J1HITS",
            ("Джей Уан Хитс", "J1", "джей поп", "J-pop", "японские хиты")),
    Station("AnimeAMAZE", "aac", "https://radio.animeamaze.net:8443/AnimeAMAZE64",
            ("Аниме Амейз", "аниме", "аниме музыка", "аниме песни")),
    Station("FM Setagaya", "mp3", "https://fmsetagaya834.out.airtime.pro/fmsetagaya834_a",
            ("Эф Эм Сэтагая", "Сетагая", "Токио", "японская речь")),
    Station("J1 Gold", "mp3", "https://jenny.torontocast.com:2000/stream/J1GOLD",
            ("Джей Уан Голд", "японское ретро")),
    Station("Shonan Beach FM", "mp3", "https://shonanbeachfm.out.airtime.pro/shonanbeachfm_c",
            ("Сёнан Бич Эф Эм", "Шонан", "японский джаз", "джаз")),
    Station("J-Pop Sakura", "mp3", "https://quincy.torontocast.com:2070/stream.mp3",
            ("Джей поп Сакура", "Сакура")),
)
UK = (
    Station("Capital UK", "aac", "https://media-ssl.musicradio.com/CapitalUK",
            ("Кэпитал", "Capital", "Capital FM", "Капитал", "английские хиты")),
    Station("Radio X UK", "aac", "https://media-ssl.musicradio.com/RadioXUK",
            ("Радио Икс", "Radio X", "британский рок", "английский рок", "рок")),
    Station("Heart 80s", "mp3", "https://media-ssl.musicradio.com/Heart80sMP3",
            ("Харт восьмидесятые", "Heart", "английское ретро")),
    Station("Classic FM", "aac", "https://media-ssl.musicradio.com/ClassicFM",
            ("Классик Эф Эм", "классика", "классическая музыка")),
    Station("BBC World Service", "mp3", "https://stream.live.vc.bbcmedia.co.uk/bbc_world_service",
            ("Би-би-си", "BBC", "новости на английском", "английская речь")),
)
RUSSIA = (
    Station("Европа Плюс", "mp3", "https://europaplus.hostingradio.ru:8030/ep128",
            ("Европу Плюс", "Европа", "Europa Plus", "поп")),
    Station("Русское радио", "aac", "https://rusradio.hostingradio.ru/rusradio96.aacp"),
    Station("Ретро ФМ", "mp3", "https://retro.hostingradio.ru:8043/retro256.mp3",
            ("Ретро", "Retro FM", "Ретро FM")),
    Station("Наше радио", "mp3", "https://nashe1.hostingradio.ru/nashe-128.mp3",
            ("русский рок", "рок")),
    Station("Дорожное радио", "mp3", "https://dorognoe.hostingradio.ru/dorognoe"),
    Station("Детское радио", "aac", "https://pub0201.101.ru/stream/air/aac/64/199",
            ("детские песни", "для детей")),
    Station("Радио Рекорд", "aac", "https://radiorecord.hostingradio.ru/rr_main96.aacp",
            ("Record", "танцевальная")),
    Station("Рекорд Чилл-аут", "aac", "https://radiorecord.hostingradio.ru/chil96.aacp",
            ("чиллаут", "чилаут", "Chill Out", "Record Chill Out", "релакс")),
    Station("Радио Эрмитаж", "mp3", "https://hermitage.hostingradio.ru/hermitage128.mp3",
            ("джаз",)),
)
GROUPS = {"jp": JAPAN, "uk": UK, "ru": RUSSIA}
STATIONS = JAPAN + UK + RUSSIA
NAMES = ". ".join(key + " — " + ", ".join(s.name for s in group)
                  for key, group in GROUPS.items())


def normalize(name):
    name = name.casefold().replace("+", " плюс ").replace("ё", "е")
    return re.sub(r"\W+|радио|radio", "", name)


def find_station(name, group):
    if not name.strip() or name.strip().casefold() in ("радио", "radio"):
        return (group or JAPAN)[0]
    key = normalize(name)
    if key in ("японское", "япония", "наяпонском"):
        return JAPAN[0]
    if key in ("английское", "британское", "англия", "наанглийском"):
        return UK[0]
    return next((s for s in group or STATIONS if key in map(normalize, (s.name, *s.aliases))), None)


description = {
    "type": "function",
    "function": {
        "name": "play_radio",
        "description": (
            "Управление интернет-радио. play — включить станцию, next и previous — "
            "переключить, stop — выключить, list — перечислить станции. "
            "Японские хиты — J1 Hits, аниме — AnimeAMAZE, Токио и японская речь — FM Setagaya, "
            "японское ретро — J1 Gold, джаз — Shonan Beach FM. Британские хиты — Capital UK, "
            "рок — Radio X UK, восьмидесятые — Heart 80s, классика — Classic FM, "
            "новости и речь на английском — BBC World Service. Российские станции по жанру: рок — Наше радио, танцевальная — Радио Рекорд, "
            "спокойная — Рекорд Чилл-аут, джаз — Радио Эрмитаж."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["play", "next", "previous", "stop", "list"]},
                "group": {"type": "string", "enum": ["jp", "uk", "ru"],
                          "description": "Укажи только если названа страна или язык. Япония jp, Англия uk, Россия ru."},
                "station": {"type": "string", "description": (
                    f"Доступны {NAMES}. Если станция не указана, оставь пустым. "
                    "Если названной станции нет, передай её название как есть."
                )},
            },
            "required": ["action"],
        },
    },
}


def reply(text):
    return ActionResponse(action=Action.RESPONSE, result=text, response=text)


@register_function("play_radio", description, ToolType.SYSTEM_CTL)
async def play_radio(conn, action="play", station="", group=None):
    stations = GROUPS.get(group)
    last = getattr(conn, "last_station", None)
    if action == "list":
        if stations is None:
            return reply("Есть японские, английские и российские станции. Какие перечислить?")
        names = [s.name if stations is RUSSIA else s.aliases[0] for s in stations]
        return reply("Могу включить " + ", ".join(names) + ".")
    if action == "stop":
        conn.radio = None
        return reply("Радио выключено.")
    if action in ("next", "previous"):
        if not stations:
            stations = next((g for g in GROUPS.values() if last in g), JAPAN)
        step = 1 if action == "next" else -1
        selected = (stations[(stations.index(last) + step) % len(stations)]
                    if last in stations else stations[0])
    elif action == "play":
        selected = find_station(station or "", stations)
        if selected is None:
            return reply("Такой станции у меня нет. Спроси, какие есть.")
    else:
        return reply("Не понял, что сделать с радио.")

    # Вызов инструмента ограничен по времени. Эфир читает рабочий поток TTS
    # перед LAST, когда все слова текущей реплики уже в очереди.
    if not conn.client_abort and not conn.stop_event.is_set():
        conn.radio = Radio(conn.sentence_id, selected)
    text = f"Включаю {selected.name}"
    return ActionResponse(action=Action.RECORD, result=text, response=text)


class Radio:
    def __init__(self, sentence_id, station):
        self.sentence_id = sentence_id
        self.station = station
        self.started = False

    def active(self, conn):
        return (conn.radio is self and self.sentence_id == conn.sentence_id
                and not conn.client_abort and not conn.stop_event.is_set())

    def stream(self, conn):
        for _ in range(2):
            if not self.active(conn):
                return
            try:
                self._receive(conn)
            except (OSError, EOFError) as error:
                conn.logger.bind(tag=__name__).warning(f"{self.station.name}: {error}")
            if not self.active(conn):
                return
            if not self.started:
                break
        if self.active(conn):
            conn.radio = None
            error = "Эфир прервался." if self.started else "Не удалось подключиться к станции."
            conn.tts.to_tts_stream(error, opus_handler=conn.tts.handle_opus)

    def _receive(self, conn):
        rate = conn.sample_rate
        samples = rate * 60 // 1000
        encoder = opuslib_next.Encoder(rate, 1, opuslib_next.APPLICATION_AUDIO)
        encoder.bitrate = 48000
        cmd = [
            "ffmpeg", "-nostdin", "-loglevel", "error", "-rw_timeout", "5000000",
            "-protocol_whitelist", "https,tls,tcp", "-tls_verify", "1",
            "-probesize", "32768", "-analyzeduration", "300000",
            "-f", self.station.codec, "-i", self.station.url,
            "-vn", "-ac", "1", "-ar", str(rate), "-af", "volume=-4dB", "-f", "s16le", "pipe:1",
        ]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            try:
                self._pump(conn, proc.stdout, encoder, samples)
            finally:
                if proc.poll() is None:
                    proc.kill()

    def _pump(self, conn, pipe, encoder, samples):
        audio = conn.tts.tts_audio_queue
        buf = bytearray()
        deadline = time.monotonic() + 8
        while self.active(conn):
            # Ограничиваем обе очереди. Сервер сам отправляет кадры каждые 60 мс.
            controller = getattr(conn, "audio_rate_controller", None)
            if audio.qsize() + (len(controller.queue) if controller else 0) >= 12:
                time.sleep(0.03)
                continue
            if len(buf) < samples * 2:
                if time.monotonic() > deadline:
                    raise TimeoutError("нет звука от станции")
                if not select.select([pipe], [], [], 0.1)[0]:
                    continue
                chunk = os.read(pipe.fileno(), 8192)
                if not chunk:
                    raise EOFError("конец потока")
                buf.extend(chunk)
                continue
            deadline = time.monotonic() + 8
            packet = encoder.encode(bytes(buf[:samples * 2]), samples)
            del buf[:samples * 2]
            if not self.active(conn):
                return
            if not self.started:
                self.started = True
                conn.last_station = self.station
                audio.put((SentenceType.FIRST, [], self.station.name, self.sentence_id))
            # Список пакетов не копируется в накопитель голосовых отчётов TTS.
            audio.put((SentenceType.MIDDLE, [packet], None, self.sentence_id))
