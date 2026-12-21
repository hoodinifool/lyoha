# ZhengChen 1.54″ TFT WiFi · 2.10.2

Сборка для ESP32-S3 с 16 МБ Flash и 8 МБ PSRAM. В ней есть 21 пиксельная эмоция, часы с погодой, активация по имени «Лёха» и локальные таймеры. Экран повёрнут на 270°. Перебить ответ можно кнопкой BOOT.

## Сборка

Сначала выполните [настройку сервера и ключа](../README.md). Запустите из корня проекта с ESP-IDF 6.1

```sh
./firmware/build.sh
```

Скрипт загружает [Xiaozhi на закреплённом коммите](https://github.com/78/xiaozhi-esp32/tree/92d400d6374bbe750e0a0188fa969fc4042820c2), применяет `lyoha-firmware.patch` и использует локальные `sdkconfig.lyoha` и `device_auth.h`. Готовый файл для USB — `xiaozhi-esp32/build/lyoha-zhengchen-usb.bin`. Если загрузчик недоступен, удерживайте BOOT во время сброса. После установки Лёхи для входа в загрузчик можно зажать обе кнопки громкости на две секунды.

## Обновление

Для OTA увеличьте `PROJECT_VER` в `xiaozhi-esp32/CMakeLists.txt`, сохраните изменения из каталога проекта командой `git -C xiaozhi-esp32 diff HEAD > firmware/lyoha-firmware.patch` и пересоберите. Убедитесь, что в патче нет локальных настроек. Скопируйте **только приложение** `xiaozhi-esp32/build/xiaozhi.bin` в `server/data/bin/zhengchen-1.54tft-wifi_ВЕРСИЯ.bin`, подставив собранную версию. Изменения ресурсов и разметки требуют USB.
