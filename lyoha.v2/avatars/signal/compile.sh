#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/../.."
mkdir -p work/signal
export ZIG_GLOBAL_CACHE_DIR=$PWD/work/.test-tools/cache ZIG_LOCAL_CACHE_DIR=$PWD/work/.test-tools/local
work/.test-tools/ziglang/zig c++ -target wasm32-freestanding -O3 -nostdlib -fno-exceptions -fno-rtti \
  -Wl,--no-entry -Wl,--export=render -Wl,--export=badge avatars/signal/wasm.cc -o work/signal/renderer.wasm
