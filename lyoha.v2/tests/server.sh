#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
docker run --rm --network none --pull never --entrypoint python \
  -v "$PWD/server/runtime:/panel:ro" -v "$PWD/server/lyoha_panel.py:/tests/lyoha_panel.py:ro" \
  -v "$PWD/tests/test_panel.py:/tests/test_panel.py:ro" \
  -e PYTHONPATH=/panel ghcr.io/xinnan-tech/xiaozhi-esp32-server@sha256:cececd7752e00e044bf9f099751a140834053573bbe6dd55ecbcedcb20c19c25 /tests/test_panel.py
