#include "assets/lang_config.h"
#include "codecs/es8311_audio_codec.h"
#include "display/lvgl_display/lvgl_theme.h"
#include "gesture.h"
#include "lyoha_display.h"
#include "mcp_server.h"
#include "ota.h"
#include "panel_sync.h"
#include "settings.h"
#include "wifi_board.h"

#include <esp_timer.h>
#include <cJSON.h>
#include <algorithm>
#include <atomic>
#include "application.h"
#include "button.h"
#include "config.h"
#include "esp_lcd_ili9341.h"

#include <driver/i2c_master.h>
#include <driver/spi_common.h>
#include <esp_lcd_panel_vendor.h>
#include <esp_log.h>

#define TAG "LyohaV2"

// LCDWiki ILI9341V init table, adapted from the Quandong 2.8-inch driver.
static const ili9341_lcd_init_cmd_t vendor_specific_init[] = {
    {0xCF, (uint8_t[]){0x00, 0xC1, 0x30}, 3, 0},
    {0xED, (uint8_t[]){0x64, 0x03, 0x12, 0x81}, 4, 0},
    {0xE8, (uint8_t[]){0x85, 0x00, 0x78}, 3, 0},
    {0xCB, (uint8_t[]){0x39, 0x2C, 0x00, 0x34, 0x02}, 5, 0},
    {0xF7, (uint8_t[]){0x20}, 1, 0},
    {0xEA, (uint8_t[]){0x00, 0x00}, 2, 0},
    {0xC0, (uint8_t[]){0x13}, 1, 0},
    {0xC1, (uint8_t[]){0x13}, 1, 0},
    {0xC5, (uint8_t[]){0x22, 0x35}, 2, 0},
    {0xC7, (uint8_t[]){0xBD}, 1, 0},
    {0x36, (uint8_t[]){0x08}, 1, 0},
    {0xB6, (uint8_t[]){0x0A, 0xA2}, 2, 0},
    {0x3A, (uint8_t[]){0x55}, 1, 0},
    {0xF6, (uint8_t[]){0x01, 0x30}, 2, 0},
    {0xB1, (uint8_t[]){0x00, 0x1B}, 2, 0},
    {0xF2, (uint8_t[]){0x00}, 1, 0},
    {0x26, (uint8_t[]){0x01}, 1, 0},
    {0xE0,
     (uint8_t[]){0x0F, 0x35, 0x31, 0x0B, 0x0E, 0x06, 0x49, 0xA7, 0x33, 0x07, 0x0F, 0x03, 0x0C, 0x0A,
                 0x00},
     15, 0},
    {0xE1,
     (uint8_t[]){0x00, 0x0A, 0x0F, 0x04, 0x11, 0x08, 0x36, 0x58, 0x4D, 0x07, 0x10, 0x0C, 0x32, 0x34,
                 0x0F},
     15, 0},
};

class SignalCodec final : public Es8311AudioCodec {
public:
    using Es8311AudioCodec::Es8311AudioCodec;
    void OutputData(std::vector<int16_t>& data) override {
        int peak = 0;
        for (size_t i = 0; i < data.size(); i += 16)
            peak = std::max(peak, std::abs(static_cast<int>(data[i])));
        lyoha_output_peak.store(peak);
        Es8311AudioCodec::OutputData(data);
    }
};

class LyohaV2 : public WifiBoard {
private:
    i2c_master_bus_handle_t codec_i2c_bus_;
    Button boot_button_;
    LyohaDisplay* display_ = nullptr;

    void InitializeI2c() {
        i2c_master_bus_config_t i2c_bus_cfg = {
            .i2c_port = I2C_NUM_0,
            .sda_io_num = AUDIO_CODEC_I2C_SDA_PIN,
            .scl_io_num = AUDIO_CODEC_I2C_SCL_PIN,
            .clk_source = I2C_CLK_SRC_DEFAULT,
            .glitch_ignore_cnt = 7,
            .intr_priority = 0,
            .trans_queue_depth = 0,
            .flags =
                {
                    .enable_internal_pullup = 1,
                },
        };
        ESP_ERROR_CHECK(i2c_new_master_bus(&i2c_bus_cfg, &codec_i2c_bus_));
    }

    void InitializeSpi() {
        spi_bus_config_t buscfg = {};
        buscfg.mosi_io_num = DISPLAY_SPI_MOSI_PIN;
        buscfg.miso_io_num = GPIO_NUM_NC;
        buscfg.sclk_io_num = DISPLAY_SPI_SCK_PIN;
        buscfg.quadwp_io_num = GPIO_NUM_NC;
        buscfg.quadhd_io_num = GPIO_NUM_NC;
        buscfg.max_transfer_sz = DISPLAY_WIDTH * DISPLAY_HEIGHT * sizeof(uint16_t);
        ESP_ERROR_CHECK(spi_bus_initialize(SPI2_HOST, &buscfg, SPI_DMA_CH_AUTO));
    }

    // The onboard amplifier is active low.
    void InitializeAudioPaEnable() {
        gpio_config_t io_conf = {};
        io_conf.pin_bit_mask = (1ULL << AUDIO_PA_ENABLE_PIN);
        io_conf.mode = GPIO_MODE_OUTPUT;
        io_conf.pull_up_en = GPIO_PULLUP_DISABLE;
        io_conf.pull_down_en = GPIO_PULLDOWN_DISABLE;
        io_conf.intr_type = GPIO_INTR_DISABLE;
        ESP_ERROR_CHECK(gpio_config(&io_conf));
        ESP_ERROR_CHECK(gpio_set_level(AUDIO_PA_ENABLE_PIN, 0));
    }

    TaskHandle_t sync_task_ = nullptr;
    panel::Snapshot data_;
    bool loaded_ = false, offline_ = false;
    int filter_ = 0;
    std::atomic<bool> sync_pending_{false};

    void Refresh() {
        if (sync_task_)
            xTaskNotifyGive(sync_task_);
    }

    void RenderList(panel::View view, bool keep = false) {
        const bool films = view == panel::View::Movies;
        std::string title = films ? "Кино" : filter_ == 0 ? "Дела" : panel::kFilters[filter_];
        if (offline_)
            title += " (офлайн)";
        auto body = loaded_    ? data_.Body(view, filter_)
                    : offline_ ? "Нет связи с сервером"
                               : "Загрузка...";
        display_->ShowList(title, body, view, filter_, keep);
    }

    void SyncLoop() {
        panel::Sync sync;
        ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(10000));
        while (true) {
            if (!sync_pending_.exchange(true)) {
                panel::Snapshot fresh;
                auto http = GetNetwork()->CreateHttp(0);
                bool ok = http && sync.Fetch(*http, Ota().GetCheckVersionUrl(), GetUuid(), fresh);
                Application::GetInstance().Schedule([this, ok, fresh = std::move(fresh)]() mutable {
                    const auto view = display_->View();
                    const bool changed =
                        offline_ == ok ||
                        (ok &&
                         (!loaded_ || (view == panel::View::Tasks && data_.tasks != fresh.tasks) ||
                          (view == panel::View::Movies && data_.movies != fresh.movies)));
                    offline_ = !ok;
                    if (ok) {
                        data_ = std::move(fresh);
                        loaded_ = true;
                    }
                    display_->SetFocus(!ok                   ? "Нет связи с делами"
                                       : data_.focus.empty() ? ""
                                                             : "* " + data_.focus);
                    if (changed && ListVisible() &&
                        (view == panel::View::Tasks || view == panel::View::Movies))
                        RenderList(view, true);
                    sync_pending_ = false;
                });
            }
            ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(60000));
        }
    }

    void Home() {
        list_until_us_ = 0;
        display_->HideList();
        bool idle = Application::GetInstance().GetDeviceState() == kDeviceStateIdle;
        idle_seconds_ = idle ? 5 : 0;
        display_->UpdateIdleClock(idle);
    }

    void HandleGesture(Gesture action, int64_t pressed_us, int x = -1, int y = -1) {
        using panel::Action;
        using panel::View;
        Action button;
        if (action == Gesture::Tap) {
            button = panel::Hit(display_->View(), x, y);
        } else if (ListVisible()) {
            button = (action == Gesture::Up || action == Gesture::Left) ? Action::Next
                                                                        : Action::Previous;
        } else if (action == Gesture::Up || action == Gesture::Down) {
            button = action == Gesture::Up ? Action::Louder : Action::Quieter;
        } else
            return;
        switch (button) {
            case Action::Center:
                if (RepeatFinishedTimer(pressed_us))
                    return;
                if (display_->IsListShown())
                    Home();
                else
                    Application::GetInstance().ToggleChatState();
                break;
            case Action::Home:
                Home();
                break;
            case Action::Filter:
                filter_ = (filter_ + 1) % 3;
                list_until_us_ = esp_timer_get_time() + kListShowUs;
                RenderList(View::Tasks);
                break;
            case Action::Tasks:
            case Action::Movies:
                filter_ = 0;
                list_until_us_ = esp_timer_get_time() + kListShowUs;
                RenderList(button == Action::Tasks ? View::Tasks : View::Movies);
                Refresh();
                break;
            case Action::Next:
            case Action::Previous:
                display_->TurnListPage(button == Action::Next ? 1 : -1);
                list_until_us_ = esp_timer_get_time() + kListShowUs;
                break;
            case Action::Quieter:
            case Action::Louder: {
                auto* codec = GetAudioCodec();
                int volume = std::clamp(
                    codec->output_volume() + (button == Action::Louder ? 10 : -10), 0, 100);
                codec->SetOutputVolume(volume);
                display_->ShowNotification("Громкость " + std::to_string(volume) + "%");
                break;
            }
        }
    }

    void InitializeButtons() {
        boot_button_.OnClick([this]() {
            auto now = esp_timer_get_time();
            Application::GetInstance().Schedule([this, now]() {
                if (Application::GetInstance().GetDeviceState() == kDeviceStateStarting) {
                    EnterWifiConfigMode();
                } else {
                    HandleGesture(Gesture::Tap, now);
                }
            });
        });
        boot_button_.OnLongPress(
            [this]() { Application::GetInstance().Schedule([this]() { EnterWifiConfigMode(); }); });
    }

    void TouchLoop() {
        // Read TD_STATUS and the first contact in a single transaction on the shared bus.
        i2c_master_dev_handle_t touch = nullptr;
        i2c_device_config_t cfg = {};
        cfg.dev_addr_length = I2C_ADDR_BIT_LEN_7;
        cfg.device_address = TOUCH_I2C_ADDR;
        cfg.scl_speed_hz = 100000;
        if (i2c_master_probe(codec_i2c_bus_, TOUCH_I2C_ADDR, 50) != ESP_OK ||
            i2c_master_bus_add_device(codec_i2c_bus_, &cfg, &touch) != ESP_OK) {
            ESP_LOGW(TAG, "FT6336G unavailable, use BOOT");
            return;
        }
        ESP_LOGI(TAG, "FT6336G detected");
        static_assert(DISPLAY_WIDTH == GestureTracker::Width &&
                      DISPLAY_HEIGHT == GestureTracker::Height);
        GestureTracker tracker;
        const uint8_t reg = 0x02;
        int errors = 0;
        while (true) {
            vTaskDelay(pdMS_TO_TICKS(25));
            uint8_t data[5];
            if (i2c_master_transmit_receive(touch, &reg, 1, data, sizeof(data), 30) != ESP_OK) {
                tracker.Feed(-1, 0, 0, 0);
                if (++errors == 5)
                    break;
                continue;
            }
            errors = 0;
            const int raw_x = ((data[1] & 15) << 8) | data[2];
            const int raw_y = ((data[3] & 15) << 8) | data[4];
            const auto now = esp_timer_get_time();
            const auto action = tracker.FeedTouch(data[0] & 15, raw_x, raw_y, now);
            if (action != Gesture::None && !gesture_pending_.exchange(true)) {
                Application::GetInstance().Schedule(
                    [this, action, now, x = tracker.X(), y = tracker.Y()]() {
                        HandleGesture(action, now, x, y);
                        gesture_pending_ = false;
                    });
            }
        }
        i2c_master_bus_rm_device(touch);
        ESP_LOGW(TAG, "FT6336G stopped after repeated errors, use BOOT");
    }

    std::atomic<bool> gesture_pending_{false};

    void InitializeTouch() {
        if (gpio_set_direction(TOUCH_RST_PIN, GPIO_MODE_OUTPUT) != ESP_OK ||
            gpio_set_level(TOUCH_RST_PIN, 0) != ESP_OK)
            return;
        vTaskDelay(pdMS_TO_TICKS(20));
        if (gpio_set_level(TOUCH_RST_PIN, 1) != ESP_OK)
            return;
        if (xTaskCreate(
                [](void* arg) {
                    vTaskDelay(pdMS_TO_TICKS(500));
                    static_cast<LyohaV2*>(arg)->TouchLoop();
                    vTaskDelete(nullptr);
                },
                "lyoha_touch", 4096, this, 2, nullptr) != pdPASS) {
            ESP_LOGW(TAG, "Touch task unavailable");
        }
    }

    void InitializeIli9341Display() {
        esp_lcd_panel_io_handle_t panel_io = nullptr;
        esp_lcd_panel_handle_t panel = nullptr;

        ESP_LOGD(TAG, "Install panel IO");
        esp_lcd_panel_io_spi_config_t io_config = {};
        io_config.cs_gpio_num = DISPLAY_SPI_CS_PIN;
        io_config.dc_gpio_num = DISPLAY_DC_PIN;
        io_config.spi_mode = 0;
        io_config.pclk_hz = 40 * 1000 * 1000;
        io_config.trans_queue_depth = 10;
        io_config.lcd_cmd_bits = 8;
        io_config.lcd_param_bits = 8;
        ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi(SPI2_HOST, &io_config, &panel_io));

        ESP_LOGD(TAG, "Install LCD driver");
        const ili9341_vendor_config_t vendor_config = {
            .init_cmds = &vendor_specific_init[0],
            .init_cmds_size = sizeof(vendor_specific_init) / sizeof(ili9341_lcd_init_cmd_t),
        };

        esp_lcd_panel_dev_config_t panel_config = {};
        panel_config.reset_gpio_num = GPIO_NUM_NC;
        panel_config.flags.reset_active_high = 1;
        panel_config.rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB;
        panel_config.bits_per_pixel = 16;
        panel_config.vendor_config = (void*)&vendor_config;
        ESP_ERROR_CHECK(esp_lcd_new_panel_ili9341(panel_io, &panel_config, &panel));

        ESP_ERROR_CHECK(esp_lcd_panel_reset(panel));
        ESP_ERROR_CHECK(esp_lcd_panel_init(panel));
        ESP_ERROR_CHECK(esp_lcd_panel_invert_color(panel, true));
        ESP_ERROR_CHECK(esp_lcd_panel_swap_xy(panel, DISPLAY_SWAP_XY));
        ESP_ERROR_CHECK(esp_lcd_panel_mirror(panel, DISPLAY_MIRROR_X, DISPLAY_MIRROR_Y));
        ESP_ERROR_CHECK(esp_lcd_panel_disp_on_off(panel, true));

        MigrateToDarkThemeOnce();
        display_ =
            new LyohaDisplay(panel_io, panel, DISPLAY_WIDTH, DISPLAY_HEIGHT, DISPLAY_OFFSET_X,
                             DISPLAY_OFFSET_Y, DISPLAY_MIRROR_X, DISPLAY_MIRROR_Y, DISPLAY_SWAP_XY);

        // Темы созданы конструктором; подложку под текстом тоже делаем чёрной (по умолчанию
        // #1F1F1F).
        auto dark = LvglThemeManager::GetInstance().GetTheme("dark");
        if (dark != nullptr) {
            dark->set_chat_background_color(lv_color_black());
            dark->set_assistant_bubble_color(lv_color_black());
        }
    }

    // Лёха: один раз переключить на тёмную тему (чёрный фон). Флаг в своём пространстве NVS,
    // чтобы потом выбор светлой темы голосом сохранялся.
    void MigrateToDarkThemeOnce() {
        Settings lyoha("lyoha", true);
        if (lyoha.GetInt("black_screen", 0) == 1) {
            return;
        }
        Settings display_settings("display", true);
        display_settings.SetString("theme", "dark");
        lyoha.SetInt("black_screen", 1);
    }

    struct Countdown {
        int id;
        std::string name;
        int64_t deadline_us;
    };

    // The application task owns the queue. The clock callback posts at most one update.
    std::vector<Countdown> timers_;
    std::atomic<bool> tick_pending_{false};
    int next_timer_id_ = 1;
    int64_t alarm_until_us_ = 0;
    std::string alarm_text_;
    Countdown repeat_timer_{};
    int64_t alarm_start_us_ = 0;

    void InsertTimer(Countdown timer) {
        auto pos = std::upper_bound(
            timers_.begin(), timers_.end(), timer.deadline_us,
            [](int64_t deadline, const Countdown& t) { return deadline < t.deadline_us; });
        timers_.insert(pos, std::move(timer));
    }

    bool RepeatFinishedTimer(int64_t pressed_us) {
        if (pressed_us < alarm_start_us_ || pressed_us >= alarm_until_us_ ||
            repeat_timer_.id == 0 || timers_.size() >= 8)
            return false;
        repeat_timer_.deadline_us = esp_timer_get_time() + 60000000;
        InsertTimer(repeat_timer_);
        alarm_until_us_ = 0;
        UpdateCountdown();
        return true;
    }

    static std::string Remaining(const Countdown& timer, int64_t now) {
        int seconds =
            static_cast<int>(std::max<int64_t>(0, timer.deadline_us - now + 999999) / 1000000);
        char text[24];
        snprintf(text, sizeof(text), "%d:%02d", seconds / 60, seconds % 60);
        return text;
    }

    void UpdateCountdown() {
        const auto now = esp_timer_get_time();
        std::string finished;
        size_t finished_count = 0;
        while (!timers_.empty() && timers_.front().deadline_us <= now) {
            if (!finished.empty())
                finished += ", ";
            finished += timers_.front().name;
            ++finished_count;
            repeat_timer_ = timers_.front();
            timers_.erase(timers_.begin());
        }
        if (!finished.empty()) {
            alarm_text_ = "Готово: " + finished;
            alarm_start_us_ = now;
            alarm_until_us_ = now + 8000000;
            if (finished_count > 1)
                repeat_timer_.id = 0;
            Application::GetInstance().PlaySound(Lang::Sounds::OGG_EXCLAMATION);
        }

        std::string text;
        if (now < alarm_until_us_) {
            text = alarm_text_;
            if (repeat_timer_.id && timers_.size() < 8)
                text = "Коснись для +1 мин\n" + text;
        } else if (!timers_.empty()) {
            const auto& next = timers_.front();
            text = Remaining(next, now) + "  " + next.name;
        }
        if (now >= alarm_until_us_)
            alarm_until_us_ = 0;
        display_->SetCountdown(text);
    }

    void InitializeCountdownTools() {
        auto& mcp = McpServer::GetInstance();
        mcp.AddTool(
            "self.timer.start",
            "Запустить локальный таймер. seconds — длительность в секундах, name — короткое "
            "название.",
            PropertyList(
                {Property("seconds", kPropertyTypeInteger, 1, 86400),
                 Property("name", kPropertyTypeString, std::string("Таймер")).SetMaxLength(64)}),
            [this](const PropertyList& p) -> ReturnValue {
                UpdateCountdown();
                if (timers_.size() >= 8)
                    return std::string("Уже запущено восемь таймеров");
                auto name = p["name"].value<std::string>();
                if (name.empty())
                    name = "Таймер";
                const int id = next_timer_id_++;
                const int seconds = p["seconds"].value<int>();
                InsertTimer({id, name, esp_timer_get_time() + seconds * 1000000LL});
                UpdateCountdown();
                return "Запущен таймер " + name + " (id " + std::to_string(id) + ")";
            });
        mcp.AddTool("self.timer.list", "Проверить оставшееся время и номера активных таймеров.",
                    PropertyList(), [this](const PropertyList&) -> ReturnValue {
                        UpdateCountdown();
                        if (timers_.empty())
                            return std::string("Активных таймеров нет");
                        std::string result;
                        const auto now = esp_timer_get_time();
                        for (const auto& timer : timers_) {
                            result += std::to_string(timer.id) + " " + timer.name + " " +
                                      Remaining(timer, now) + "\n";
                        }
                        return result;
                    });
        mcp.AddTool("self.timer.cancel", "Отменить один таймер по id из self.timer.list.",
                    PropertyList({Property("id", kPropertyTypeInteger)}),
                    [this](const PropertyList& p) -> ReturnValue {
                        UpdateCountdown();
                        const int id = p["id"].value<int>();
                        auto it = std::find_if(timers_.begin(), timers_.end(),
                                               [id](const auto& t) { return t.id == id; });
                        if (it == timers_.end())
                            return std::string("Такого активного таймера нет");
                        auto name = it->name;
                        timers_.erase(it);
                        UpdateCountdown();
                        return "Отменён таймер " + name;
                    });
    }

    void InitializeTools() {
        // Лёха: сервер показывает на экране список (например, ближайшие дела).
        McpServer::GetInstance().AddTool(
            "self.screen.show_list",
            "Show a text list on the screen for a while (lines separated by \\n).",
            PropertyList({Property("title", kPropertyTypeString),
                          Property("text", kPropertyTypeString),
                          Property("seconds", kPropertyTypeInteger, 30, 5, 300)}),
            [this](const PropertyList& properties) -> ReturnValue {
                auto title = properties["title"].value<std::string>();
                auto text = properties["text"].value<std::string>();
                int seconds = properties["seconds"].value<int>();
                list_until_us_ = esp_timer_get_time() + (int64_t)seconds * 1000000;
                display_->ShowList(title, text);
                return true;
            });
    }

    // ---------- Лёха: часы и погода в режиме ожидания ----------
    esp_timer_handle_t idle_clock_timer_ = nullptr;
    int idle_seconds_ = 0;
    int64_t list_until_us_ = 0;                             // до какого момента показывать список
    static constexpr int64_t kListShowUs = 45 * 1000000LL;  // после листания список виден ещё 45 с
    bool ListVisible() const { return list_until_us_ > esp_timer_get_time(); }

    void InitializeIdleClock() {
        esp_timer_create_args_t args = {
            .callback = [](void* arg) { static_cast<LyohaV2*>(arg)->OnIdleClockTick(); },
            .arg = this,
            .dispatch_method = ESP_TIMER_TASK,
            .name = "lyoha_clock",
            .skip_unhandled_events = true,
        };
        ESP_ERROR_CHECK(esp_timer_create(&args, &idle_clock_timer_));
        ESP_ERROR_CHECK(esp_timer_start_periodic(idle_clock_timer_, 1000 * 1000));
        if (xTaskCreate([](void* arg) { static_cast<LyohaV2*>(arg)->SyncLoop(); }, "lyoha_panel",
                        8192, this, 1, &sync_task_) != pdPASS) {
            offline_ = true;
            ESP_LOGW(TAG, "Panel task unavailable");
        }
        xTaskCreate([](void* arg) { static_cast<LyohaV2*>(arg)->WeatherLoop(); }, "lyoha_weather",
                    6144, this, 1, nullptr);
    }

    void OnIdleClockTick() {
        if (!tick_pending_.exchange(true)) {
            Application::GetInstance().Schedule([this]() {
                if (!timers_.empty() || alarm_until_us_ != 0)
                    UpdateCountdown();
                UpdateClock();
                tick_pending_ = false;
            });
        }
    }

    void UpdateClock() {
        // Часы появляются после 5 с непрерывного ожидания, чтобы не закрывать
        // короткие сообщения (подсказка при старте, ошибки соединения).
        bool idle = Application::GetInstance().GetDeviceState() == kDeviceStateIdle;
        idle_seconds_ = idle ? idle_seconds_ + 1 : 0;
        if (list_until_us_ != 0) {
            if (esp_timer_get_time() < list_until_us_) {
                idle_seconds_ = 0;  // пока виден список, часы не показываем
                return;
            }
            Home();
            return;
        }
        if (idle_seconds_ == 5)
            Refresh();
        display_->UpdateIdleClock(idle_seconds_ >= 5);
    }

    void WeatherLoop() {
        vTaskDelay(pdMS_TO_TICKS(20 * 1000));  // дать подключиться к Wi-Fi
        while (true) {
            bool ok = FetchWeather();
            vTaskDelay(pdMS_TO_TICKS(ok ? 30 * 60 * 1000 : 2 * 60 * 1000));
        }
    }

    bool FetchWeather() {
        auto network = GetNetwork();
        if (network == nullptr) {
            return false;
        }
        auto http = network->CreateHttp(0);
        if (!http) {
            return false;
        }
        http->SetTimeout(10000);
        // Москва; погода от Open-Meteo, без ключа
        const char* url =
            "https://api.open-meteo.com/v1/forecast?latitude=55.7558&longitude=37.6176"
            "&current=temperature_2m,weather_code&timezone=Europe%2FMoscow";
        if (auto opened = http->Open("GET", url); !opened) {
            ESP_LOGW(TAG, "Weather: request failed");
            return false;
        }
        auto status = http->GetStatusCode();
        std::string body = http->ReadAll();
        http->Close();
        if (!status || *status != 200) {
            ESP_LOGW(TAG, "Weather: HTTP status error");
            return false;
        }
        cJSON* root = cJSON_ParseWithLength(body.data(), body.size());
        if (root == nullptr) {
            return false;
        }
        bool ok = false;
        cJSON* current = cJSON_GetObjectItem(root, "current");
        if (cJSON_IsObject(current)) {
            cJSON* temp = cJSON_GetObjectItem(current, "temperature_2m");
            cJSON* code = cJSON_GetObjectItem(current, "weather_code");
            if (cJSON_IsNumber(temp) && cJSON_IsNumber(code)) {
                const auto temperature = static_cast<float>(temp->valuedouble);
                const auto weather_code = code->valueint;
                Application::GetInstance().Schedule([this, temperature, weather_code]() {
                    display_->SetIdleWeather(temperature, weather_code);
                });
                ESP_LOGI(TAG, "Weather: %.1f C, code %d", temp->valuedouble, code->valueint);
                ok = true;
            }
        }
        cJSON_Delete(root);
        return ok;
    }

public:
    LyohaV2() : boot_button_(BOOT_BUTTON_GPIO) {
        InitializeI2c();
        InitializeSpi();
        InitializeAudioPaEnable();
        InitializeIli9341Display();
        InitializeButtons();
        InitializeTools();
        InitializeCountdownTools();
        InitializeIdleClock();
        InitializeTouch();
        GetBacklight()->RestoreBrightness();
    }

    virtual AudioCodec* GetAudioCodec() override {
        static SignalCodec audio_codec(codec_i2c_bus_, I2C_NUM_0, AUDIO_INPUT_SAMPLE_RATE,
                                       AUDIO_OUTPUT_SAMPLE_RATE, AUDIO_I2S_GPIO_MCLK,
                                       AUDIO_I2S_GPIO_BCLK, AUDIO_I2S_GPIO_WS, AUDIO_I2S_GPIO_DOUT,
                                       AUDIO_I2S_GPIO_DIN,
                                       GPIO_NUM_NC,  // PA is enabled separately on GPIO1.
                                       AUDIO_CODEC_ES8311_ADDR, true, true);
        return &audio_codec;
    }

    virtual Display* GetDisplay() override { return display_; }

    virtual Backlight* GetBacklight() override {
        static PwmBacklight backlight(DISPLAY_BACKLIGHT_PIN, DISPLAY_BACKLIGHT_OUTPUT_INVERT);
        return &backlight;
    }
};

DECLARE_BOARD(LyohaV2);
