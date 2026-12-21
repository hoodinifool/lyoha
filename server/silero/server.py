"""Мини-HTTP сервер для Silero TTS (ru). POST / {"text": "...", "speaker": "aidar"} -> audio/wav"""
import io
import os
import re
import wave

from num2words import num2words
from speech_links import without_links
from years import spoken_years

import torch
from flask import Flask, Response, request

MODEL_PATH = os.environ.get("SILERO_MODEL", "/models/v5_6_ru.pt")
DEFAULT_SPEAKER = os.environ.get("SILERO_SPEAKER", "aidar")
SAMPLE_RATE = int(os.environ.get("SILERO_SAMPLE_RATE", "24000"))

torch.set_num_threads(int(os.environ.get("SILERO_THREADS", "3")))
model = torch.package.PackageImporter(MODEL_PATH).load_pickle("tts_models", "model")
model.to(torch.device("cpu"))
# Прогрев: первая синтезированная фраза после загрузки заметно медленнее
for _sp in model.speakers:
    model.apply_tts(text="Да, слушаю!", speaker=_sp, sample_rate=SAMPLE_RATE, put_accent=True, put_yo=True)

app = Flask(__name__)


# Русская модель пропускает латиницу даже при успешном синтезе фразы.
GAME_AWARDS = re.compile(r"\b(?:the\s+)?game\s+awards\b(?:\s+(20[0-9]{2})(?![\w-]))?", re.I)


NAMES = {"prime video": "Прайм Видео", "fallout": "Фоллаут"}
NAME = re.compile(r"\b(?:prime\s+video|fallout)\b", re.I)
CLOCK = re.compile(r"(?<![\w:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])")
NUMBER = re.compile(r"(?<!\w)([−-]?\d{1,15}(?:[.,]\d+)?)(?!\w)")


def unit(n, forms, gender):
    last = n % 10
    form = 2 if 11 <= n % 100 <= 14 else 0 if last == 1 else 1 if 2 <= last <= 4 else 2
    return num2words(n, lang="ru", gender=gender) + " " + forms[form]


def clock_words(match):
    hours, minutes = map(int, match.groups())
    result = unit(hours, ("час", "часа", "часов"), "m")
    if minutes:
        result += " " + unit(minutes, ("минута", "минуты", "минут"), "f")
    return result


def spoken_text(text):
    def ceremony(match):
        name = "Зэ Гейм Эв+ордз" if match[0].lower().startswith("the") else "Гейм Эв+ордз"
        return name + (" " + spoken_years(match[1] + " года") if match[1] else "")

    text = GAME_AWARDS.sub(ceremony, spoken_years(without_links(text)))
    text = NAME.sub(lambda m: NAMES[" ".join(m[0].lower().split())], text)
    text = CLOCK.sub(clock_words, text)
    text = re.sub(r"(?<![\w.,])(\d{1,15})\s*%", lambda m: unit(int(m[1]), ("процент", "процента", "процентов"), "m"), text)
    text = re.sub(r"(?<=\d)\s*%", " процента", text)
    def number_words(match):
        value = match[1].replace(",", ".").replace("−", "-")
        feminine = re.match(r"\s+(?:минут|секунд|тысяч)", text[match.end():], re.I)
        return num2words(value, lang="ru", gender="f" if feminine else "m")
    return NUMBER.sub(number_words, text)


@app.post("/")
def tts():
    data = request.get_json(force=True)
    text = (data.get("text") or "").strip()
    if not text:
        return Response("empty text", status=400)
    speaker = data.get("speaker") or DEFAULT_SPEAKER
    text = spoken_text(text).strip()
    pcm = bytes(2 * (SAMPLE_RATE // 50))
    if re.search(r"\w", text):
        audio = model.apply_tts(text=text, speaker=speaker, sample_rate=SAMPLE_RATE,
                                put_accent=True, put_yo=True)
        pcm = (audio.clamp(-1, 1) * 32767).to(torch.int16).numpy().tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm)
    return Response(buf.getvalue(), mimetype="audio/wav")


@app.get("/health")
def health():
    return {"ok": True, "speakers": model.speakers}
