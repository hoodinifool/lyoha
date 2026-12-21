#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
dest=$(mktemp -d server/runtime.XXXXXXXX)
cp ../server/planner/lyoha_planner{,_db}.py ../server/providers/patched/ota_handler.py "$dest/"
patch --batch --fuzz=0 -d "$dest" -p1 < server/panel.patch
python3 -c 'import sys,pathlib; [compile(pathlib.Path(f).read_text(), f, "exec") for f in sys.argv[1:]]' "$dest"/*.py server/lyoha_panel.py
mkdir -p server/runtime
for f in "$dest"/*.py; do mv "$f" server/runtime/; done
rmdir "$dest"
