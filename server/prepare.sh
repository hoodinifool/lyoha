#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[[ -s data/.config.yaml && -s .env ]] || { echo "Run configure.py first" >&2; exit 1; }
asr=sherpa-onnx-nemo-ctc-giga-am-v2-russian-2025-04-19
mkdir -p models/sherpa silero/models data/bin music
if [[ ! -s models/sherpa/$asr/model.int8.onnx || ! -s models/sherpa/$asr/tokens.txt ]]; then
    curl -fsSL "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$asr.tar.bz2" |
        tar -xj -C models/sherpa "$asr/model.int8.onnx" "$asr/tokens.txt" "$asr/LICENSE"
fi
if [[ ! -s silero/models/v5_6_ru.pt ]]; then
    curl -fsSL https://models.silero.ai/models/tts/ru/v5_6_ru.pt -o silero/models/v5_6_ru.pt.part
    mv silero/models/v5_6_ru.pt{.part,}
fi
sha256sum -c models.sha256
docker compose build silero
docker compose run --rm --no-deps -T --user "$(id -u):$(id -g)" \
  -v "$PWD/data:/out" -v "$PWD/make_wake.py:/app/make_wake.py:ro" silero python /app/make_wake.py
