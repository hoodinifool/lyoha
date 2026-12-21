#!/usr/bin/env bash
# Build the isolated LCDWiki firmware. No device or server operations.
set -eo pipefail
cd "$(dirname "$0")"
root=$PWD
[[ -s firmware/sdkconfig.lyoha && -s firmware/device_auth.h ]] || { echo "Run configure.py from the project root first" >&2; exit 1; }
python3 server/pair.py --build
revision=92d400d6374bbe750e0a0188fa969fc4042820c2
source "${IDF_PATH:-$HOME/esp/esp-idf}/export.sh" >/dev/null
export IDF_COMPONENT_CHECK_NEW_VERSION=0

if [[ ! -d work/.git ]]; then
    git init -q work
    git -C work remote add origin https://github.com/78/xiaozhi-esp32.git
fi
cd work
if ! git rev-parse --verify HEAD >/dev/null 2>&1; then
    git fetch --depth 1 origin "$revision"
    git checkout -q --detach "$revision"
fi
if [[ $(git rev-parse HEAD) != "$revision" ]]; then
    echo "Unexpected upstream revision in $PWD" >&2
    exit 1
fi
if git diff --quiet HEAD; then
    git apply ../firmware/lyoha-v2.patch
elif ! git diff HEAD | cmp -s - ../firmware/lyoha-v2.patch; then
    echo "Changes in work/ differ from firmware/lyoha-v2.patch. See README.md." >&2
    exit 1
fi
[[ -L lyoha ]] || ln -sT ../firmware lyoha
[[ -L main/boards/lyoha-v2 ]] || ln -sT ../../../firmware/board main/boards/lyoha-v2
[[ lyoha -ef ../firmware && main/boards/lyoha-v2 -ef ../firmware/board ]]
[[ -f dependencies.lock ]] || cp ../firmware/dependencies.lock .
xtensa-esp32s3-elf-g++ -std=c++17 -fsyntax-only ../tests/gestures.cc
if [[ ! -f build/build.ninja || lyoha/sdkconfig.lyoha -nt sdkconfig ]]; then
    if [[ -f sdkconfig ]]; then
        mv sdkconfig "sdkconfig.saved.$(date +%s)"
    fi
    idf.py -DIDF_TARGET=esp32s3 '-DSDKCONFIG_DEFAULTS=sdkconfig.defaults;lyoha/sdkconfig.lyoha' \
        -DBOARD_NAME=lyoha-v2 reconfigure
fi
nice -n 10 ninja -C build -j "${JOBS:-3}"
cd "$root"
python3 package.py
