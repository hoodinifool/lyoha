#!/usr/bin/env bash
# Run only offline tests. Do not mount user databases, settings or API keys.
set -euo pipefail
cd "$(dirname "$0")/.."
base=/opt/xiaozhi-esp32-server
[[ -s data/lyoha-wake.wav ]] || { echo "Run server/prepare.sh first"; exit 1; }
image=$(docker compose config --images | grep '^ghcr.io/xinnan-tech/')
docker run --rm --network none --pull never --entrypoint python \
  -v "$PWD/data/.config.yaml.example:$base/data/.config.yaml:ro" \
  -v "$PWD/data/lyoha-wake.wav:$base/data/lyoha-wake.wav:ro" \
  -v "$PWD/silero/speech_links.py:$base/speech_links.py:ro" \
  -v "$PWD/providers/mem_local_short.py:$base/core/providers/memory/mem_local_short/mem_local_short.py:ro" \
  -v "$PWD/providers/lyoha_wake.py:$base/lyoha_wake.py:ro" \
  -v "$PWD/providers/lyoha_auth.py:$base/lyoha_auth.py:ro" \
  -v "$PWD/providers/lyoha_tts.py:$base/core/providers/tts/lyoha_tts.py:ro" \
  -v "$PWD/providers/play_radio.py:$base/plugins_func/functions/play_radio.py:ro" \
  -v "$PWD/providers/patched/websocket_server.py:$base/core/websocket_server.py:ro" \
  -v "$PWD/providers/patched/ota_handler.py:$base/core/api/ota_handler.py:ro" \
  -v "$PWD/tests:/tests:ro" "$image" -m unittest discover -v -s /tests
