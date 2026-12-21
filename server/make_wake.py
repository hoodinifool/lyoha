"""Generate the local greeting with the same model as the voice server."""
from pathlib import Path
import io
import wave
from server import app

with app.test_client() as client:
    response = client.post("/", json={"speaker": "eugene", "text": "Да, слушаю!"})
    if response.status_code != 200:
        raise SystemExit("Speech synthesis failed")
    with wave.open(io.BytesIO(response.data)) as wav:
        if wav.getparams()[:3] != (1, 2, 24000) or wav.getnframes() < 12000:
            raise SystemExit("Unexpected audio format or length")
    Path("/out/lyoha-wake.wav").write_bytes(response.data)
