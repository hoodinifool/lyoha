#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")/.."
[[ -s firmware/sdkconfig.lyoha && -s firmware/device_auth.h ]] || { echo "Run configure.py first" >&2; exit 1; }
rev=92d400d6374bbe750e0a0188fa969fc4042820c2
source "${IDF_PATH:-$HOME/esp/esp-idf}/export.sh" >/dev/null
export IDF_COMPONENT_CHECK_NEW_VERSION=0
if [[ ! -d xiaozhi-esp32/.git ]]; then
    git init -q xiaozhi-esp32
    git -C xiaozhi-esp32 remote add origin https://github.com/78/xiaozhi-esp32.git
fi
cd xiaozhi-esp32
if ! git rev-parse --verify HEAD >/dev/null 2>&1; then
    git fetch --depth 1 origin "$rev"
    git checkout -q --detach "$rev"
fi
[[ $(git rev-parse HEAD) == "$rev" ]] || { echo "Unexpected upstream revision" >&2; exit 1; }
if git diff --quiet HEAD; then
    git apply ../firmware/lyoha-firmware.patch
    git add -N main/boards/zhengchen/1.54tft-wifi/lyoha_idle_clock.h
elif ! git diff HEAD | cmp -s - ../firmware/lyoha-firmware.patch; then
    echo "Unexpected changes in xiaozhi-esp32/" >&2
    exit 1
fi
[[ -L lyoha ]] || ln -sT ../firmware lyoha
[[ lyoha -ef ../firmware ]]
[[ -f dependencies.lock ]] || cp ../firmware/dependencies.lock .
if [[ ! -f build/build.ninja || lyoha/sdkconfig.lyoha -nt sdkconfig ]]; then
    if [[ -f sdkconfig ]]; then mv sdkconfig "sdkconfig.saved.$(date +%s)"; fi
    idf.py -DIDF_TARGET=esp32s3 '-DSDKCONFIG_DEFAULTS=sdkconfig.defaults;lyoha/sdkconfig.lyoha' \
        -DBOARD_NAME=zhengchen-1.54tft-wifi reconfigure
fi
nice -n 10 ninja -C build -j "${JOBS:-3}"
cd build
python3 -m esptool --chip esp32s3 merge-bin -o lyoha-zhengchen-usb.bin @flash_args
