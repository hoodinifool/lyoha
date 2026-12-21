# Лёха 2.13.1 · Облако

[Автономная примерка](../lyoha-2.13.1.html) содержит локальные шрифты, макет экрана и WebAssembly. Макет не открывает микрофон, не подключается к серверу и не управляет устройством. Экран в браузере свёрстан на HTML. Возможны небольшие отличия в высоте строк, переносах, значках и сглаживании от LVGL. Изображения частиц формирует тот же код C++, что и на плате, в формате 144 × 144 RGB565. Цвета и движение можно менять в `firmware/board/lyoha_signal.h`.

## Сборка

Готовые шрифты LVGL находятся в `firmware/board/lyoha_*.c`. Для сборки прошивки достаточно обычного `./build.sh`. Пересборка макета и шрифтов нужна при изменении исходников. Команды запускаются из `lyoha.v2`. Локальный компилятор Zig 0.14.1 расположен в `work/.test-tools/ziglang/zig`. Для конвертации нужны FontTools, Node и пакеты из примера ниже.

```sh
mkdir -p work/signal
python3 -m pip install --target work/.test-tools ziglang==0.14.1
python3 -m pip install fonttools
npm install --prefix work/.signal-tools --ignore-scripts lv_font_conv@1.5.3 gifenc@1.0.3
python3 avatars/signal/fonts/build.py
bash avatars/signal/compile.sh
node avatars/signal/pack.cjs
node avatars/signal/gif.cjs
```

[Manrope](https://github.com/google/fonts/tree/main/ofl/manrope) используется для текста 17 и заголовков 20 пикселей. [Oxanium](https://github.com/google/fonts/tree/main/ofl/oxanium) используется для времени, размер 68 пикселей. Лицензии SIL OFL прилагаются для [Manrope](fonts/Manrope-OFL.txt) и [Oxanium](fonts/Oxanium-OFL.txt).

## Проверки

`tests/signal.cc` проверяет 1440 кадров и отклик на громкость. `tests/signal.cjs` запускает Chromium через Playwright, проверяет четыре состояния облака и его миниатюру, нажатия, жест, списки и размеры. Для браузерной проверки можно указать переменные окружения NODE_PATH для модулей Node и CHROMIUM для пути к исполняемому файлу браузера.

```sh
c++ -std=c++17 tests/signal.cc -o work/signal/test && work/signal/test
node tests/signal.cjs
node avatars/signal/export-png.cjs
```
