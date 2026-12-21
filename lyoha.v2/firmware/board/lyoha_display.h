#ifndef LYOHA_V2_DISPLAY_H
#define LYOHA_V2_DISPLAY_H

#include <esp_heap_caps.h>
#include <esp_lvgl_port.h>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <ctime>
#include <new>
#include <string>
#include <vector>
#include "application.h"
#include "display/lcd_display.h"
#include "lvgl_theme.h"
#include "lyoha_idle_clock.h"
#include "lyoha_signal.h"
#include "panel.h"
extern "C" {
LV_FONT_DECLARE(lyoha_manrope_17)
LV_FONT_DECLARE(lyoha_manrope_20)
LV_FONT_DECLARE(lyoha_oxanium_68)
}

// Only the peak amplitude is shared with the animation, never audio samples.
inline std::atomic<int> lyoha_output_peak{0};

class LyohaDisplay : public SpiLcdDisplay {
public:
    using SpiLcdDisplay::SpiLcdDisplay;

    void SetupUI() override {
        SpiLcdDisplay::SetupUI();
        DisplayLockGuard lock(this);
        if (!emoji_box_ || signal_)
            return;
        ApplySkin();
        lv_obj_add_flag(emoji_image_, LV_OBJ_FLAG_HIDDEN);
        void* mem = heap_caps_calloc(1, sizeof(lyoha_signal::Frame), MALLOC_CAP_SPIRAM);
        if (!mem) {
            lv_obj_set_style_text_font(emoji_label_, &title_font_, 0);
            lv_label_set_text(emoji_label_, "ЛЁХА");
            return;
        }
        signal_ = new (mem) lyoha_signal::Frame{};
        lv_obj_add_flag(emoji_label_, LV_OBJ_FLAG_HIDDEN);
        signal_->badge(badge_pixels_);
        badge_ = lv_canvas_create(lv_obj_get_parent(mute_label_));
        lv_canvas_set_buffer(badge_, badge_pixels_, lyoha_signal::Frame::Badge,
                             lyoha_signal::Frame::Badge, LV_COLOR_FORMAT_RGB565);
        lv_obj_add_flag(badge_, LV_OBJ_FLAG_HIDDEN);
        lv_obj_set_size(emoji_box_, 144, 144);
        signal_canvas_ = lv_canvas_create(emoji_box_);
        lv_canvas_set_buffer(signal_canvas_, signal_->rgb, 144, 144, LV_COLOR_FORMAT_RGB565);
        PaintSignal();
        animator_ = lv_timer_create(
            [](lv_timer_t* t) {
                static_cast<LyohaDisplay*>(lv_timer_get_user_data(t))->PaintSignal();
            },
            70, this);
    }

    ~LyohaDisplay() override {
        DisplayLockGuard lock(this);
        if (animator_)
            lv_timer_delete(animator_);
        if (signal_canvas_)
            lv_obj_delete(signal_canvas_);
        if (badge_)
            lv_obj_delete(badge_);
        heap_caps_free(signal_);
    }

    void SetTheme(Theme* theme) override {
        SpiLcdDisplay::SetTheme(theme);
        DisplayLockGuard lock(this);
        if (container_)
            ApplySkin();
    }

    bool SetEmotion(const char* emotion) override {
        thinking_ = emotion && strcmp(emotion, "thinking") == 0;
        return true;
    }

private:
    lyoha_signal::Frame* signal_ = nullptr;
    lv_timer_t* animator_ = nullptr;
    lv_obj_t* signal_canvas_ = nullptr;
    lv_obj_t* badge_ = nullptr;
    uint16_t badge_pixels_[lyoha_signal::Frame::Badge * lyoha_signal::Frame::Badge]{};
    float turns_ = 0, power_ = 0;
    std::atomic<bool> thinking_{false};
    lv_font_t body_font_{}, title_font_{};

    void ApplySkin() {
        auto theme = static_cast<LvglTheme*>(current_theme_);
        body_font_ = lyoha_manrope_17;
        body_font_.fallback = theme->text_font()->font();
        title_font_ = lyoha_manrope_20;
        title_font_.fallback = &body_font_;
        lv_obj_set_style_text_font(lv_screen_active(), &body_font_, 0);
        if (chat_message_label_)
            lv_obj_set_style_text_font(chat_message_label_, &body_font_, 0);
        if (status_label_)
            lv_obj_set_style_text_font(status_label_, &body_font_, 0);
        if (notification_label_)
            lv_obj_set_style_text_font(notification_label_, &body_font_, 0);
        if (top_bar_)
            lv_obj_set_style_pad_ver(top_bar_, 4, 0);
        if (status_bar_)
            lv_obj_set_style_pad_ver(status_bar_, 4, 0);
    }

    // Runs in LVGL, with no network calls or allocations in the frame loop.
    void PaintSignal() {
        using namespace lyoha_signal;
        if (view_ != panel::View::Chat || lv_obj_has_flag(emoji_box_, LV_OBJ_FLAG_HIDDEN))
            return;
        const auto state = Application::GetInstance().GetDeviceState();
        const int peak = lyoha_output_peak.exchange(0);
        power_ = std::max(power_ * .66f, std::min(1.f, peak / 10000.f));
        const int phase = state == kDeviceStateSpeaking || state == kDeviceStateNotifying ? Speak
                          : state == kDeviceStateConnecting || thinking_.load()           ? Think
                          : state == kDeviceStateListening                                ? Listen
                                                                                          : Rest;
        turns_ += phase == Think ? .018f : phase == Listen ? .008f : phase == Speak ? .009f : .005f;
        if (turns_ >= 1.f)
            turns_ -= 1.f;
        signal_->draw(phase, turns_, power_);
        lv_obj_invalidate(signal_canvas_);
    }

    // ---------- Часы и погода ----------

private:
    static constexpr int kIconScale = 3;
    lv_obj_t* idle_box_ = nullptr;
    lv_obj_t* time_label_ = nullptr;
    lv_obj_t* date_label_ = nullptr;
    lv_obj_t* weather_row_ = nullptr;
    lv_obj_t* weather_icon_ = nullptr;
    lv_obj_t* weather_label_ = nullptr;

    uint16_t* icon_buf_ = nullptr;
    int64_t clock_retry_us_ = 0;
    int last_clock_key_ = -1;
    int weather_code_ = -1;
    float weather_temp_ = 0;
    bool weather_dirty_ = false;

    lv_obj_t* focus_ = nullptr;
    lv_obj_t* keys_[4] = {};
    std::string focus_text_;
    panel::View view_ = panel::View::Chat;
    int filter_ = -1;

    void Controls(panel::View view, int filter = 0) {
        if (keys_[0] && view_ == view && filter_ == filter)
            return;
        view_ = view;
        filter_ = filter;
        const bool chat = view == panel::View::Chat;
        if (badge_) {
            if (chat)
                lv_obj_add_flag(badge_, LV_OBJ_FLAG_HIDDEN);
            else
                lv_obj_remove_flag(badge_, LV_OBJ_FLAG_HIDDEN);
        }
        if (animator_) {
            if (chat)
                lv_timer_resume(animator_);
            else
                lv_timer_pause(animator_);
        }
        const bool home = chat || view == panel::View::Clock;
        const char* labels[] = {home ? "−" : "<",
                                home                         ? "Дела"
                                : view == panel::View::Tasks ? panel::kFilters[filter]
                                                             : "Дела",
                                home ? "Кино" : "Домой", home ? "+" : ">"};
        for (int i = 0; i < 4; ++i) {
            auto*& key = keys_[i];
            if (!key) {
                key = lv_obj_create(lv_screen_active());
                lv_obj_set_style_border_width(key, 0, 0);
                lv_obj_set_style_pad_all(key, 0, 0);
                lv_obj_set_style_radius(key, 10, 0);
                lv_obj_remove_flag(key, LV_OBJ_FLAG_SCROLLABLE);
                auto* label = lv_label_create(key);
                lv_obj_set_style_text_color(label, lv_color_white(), 0);
                lv_obj_center(label);
            }
            if (chat && (i == 1 || i == 2)) {
                lv_obj_add_flag(key, LV_OBJ_FLAG_HIDDEN);
                continue;
            }
            const int x = panel::kEdges[i];
            lv_obj_set_pos(key, x + 3, (chat ? panel::kChatTop : panel::kBarY) + 2);
            lv_obj_set_size(key, panel::kEdges[i + 1] - x - 6, chat ? 56 : 42);
            lv_obj_set_style_radius(key, chat ? 27 : 12, 0);
            lv_obj_set_style_bg_color(key,
                                      lv_color_hex(i == 1   ? 0x62F6C0
                                                   : i == 2 ? 0x15312F
                                                            : 0x10191D),
                                      0);
            lv_obj_set_style_border_width(key, i == 1 ? 0 : 1, 0);
            lv_obj_set_style_border_color(key, lv_color_hex(i == 2 ? 0x245349 : 0x253137), 0);
            auto* caption = lv_obj_get_child(key, 0);
            lv_obj_set_style_text_font(caption, (i == 0 || i == 3) ? &title_font_ : &body_font_, 0);
            lv_obj_set_style_text_color(caption,
                                        lv_color_hex(i == 1   ? 0x03221A
                                                     : i == 2 ? 0x88FFD8
                                                              : 0xDCEDF0),
                                        0);
            lv_label_set_text(caption, labels[i]);
            lv_obj_move_foreground(key);
            lv_obj_remove_flag(key, LV_OBJ_FLAG_HIDDEN);
        }
    }

    bool CreateIdleClock() {
        if (idle_box_ != nullptr) {
            return true;
        }
        if (container_ == nullptr || top_bar_ == nullptr ||
            esp_timer_get_time() < clock_retry_us_) {
            return false;
        }
        auto theme = static_cast<LvglTheme*>(current_theme_);

        const int iw = 8 * kIconScale;

        icon_buf_ = static_cast<uint16_t*>(heap_caps_malloc(iw * iw * 2, MALLOC_CAP_SPIRAM));
        if (icon_buf_ == nullptr) {
            heap_caps_free(icon_buf_);

            icon_buf_ = nullptr;
            clock_retry_us_ = esp_timer_get_time() + 30000000;
            return false;
        }

        lv_obj_update_layout(top_bar_);
        const int top = lv_obj_get_height(top_bar_);
        idle_box_ = lv_obj_create(lv_screen_active());
        lv_obj_set_size(idle_box_, LV_HOR_RES, panel::kBarY - top);
        lv_obj_set_pos(idle_box_, 0, top);
        lv_obj_set_style_radius(idle_box_, 0, 0);
        lv_obj_set_style_border_width(idle_box_, 0, 0);
        lv_obj_set_style_pad_all(idle_box_, 0, 0);
        lv_obj_set_style_bg_color(idle_box_, theme->background_color(), 0);
        lv_obj_set_style_bg_opa(idle_box_, LV_OPA_COVER, 0);
        lv_obj_set_scrollbar_mode(idle_box_, LV_SCROLLBAR_MODE_OFF);
        lv_obj_remove_flag(idle_box_, LV_OBJ_FLAG_SCROLLABLE);
        lv_obj_set_flex_flow(idle_box_, LV_FLEX_FLOW_COLUMN);
        lv_obj_set_flex_align(idle_box_, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER,
                              LV_FLEX_ALIGN_CENTER);
        lv_obj_set_style_pad_row(idle_box_, 3, 0);

        date_label_ = lv_label_create(idle_box_);
        lv_obj_set_style_text_color(date_label_, lv_color_hex(0x87979F), 0);
        lv_label_set_text(date_label_, "");
        time_label_ = lv_label_create(idle_box_);
        lv_obj_set_style_text_font(time_label_, &lyoha_oxanium_68, 0);
        lv_obj_set_style_text_letter_space(time_label_, 2, 0);
        lv_obj_set_style_text_color(time_label_, theme->text_color(), 0);
        lv_obj_set_style_margin_ver(time_label_, 5, 0);
        lv_label_set_text(time_label_, "");
        weather_row_ = lv_obj_create(idle_box_);
        lv_obj_set_size(weather_row_, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
        lv_obj_set_style_bg_opa(weather_row_, LV_OPA_TRANSP, 0);
        lv_obj_set_style_border_width(weather_row_, 0, 0);
        lv_obj_set_style_pad_all(weather_row_, 0, 0);
        lv_obj_set_style_pad_column(weather_row_, 8, 0);
        lv_obj_set_flex_flow(weather_row_, LV_FLEX_FLOW_ROW);
        lv_obj_set_flex_align(weather_row_, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER,
                              LV_FLEX_ALIGN_CENTER);
        lv_obj_remove_flag(weather_row_, LV_OBJ_FLAG_SCROLLABLE);
        weather_icon_ = lv_canvas_create(weather_row_);
        lv_canvas_set_buffer(weather_icon_, icon_buf_, iw, iw, LV_COLOR_FORMAT_RGB565);
        weather_label_ = lv_label_create(weather_row_);
        lv_obj_set_style_text_color(weather_label_, lv_color_hex(0x43CFA2), 0);
        lv_obj_add_flag(weather_row_, LV_OBJ_FLAG_HIDDEN);  // пока погода не получена

        focus_ = lv_label_create(idle_box_);
        lv_obj_set_width(focus_, 300);
        lv_label_set_long_mode(focus_, LV_LABEL_LONG_SCROLL_CIRCULAR);
        lv_obj_set_style_text_color(focus_, lv_color_hex(0xFFCE84), 0);
        lv_obj_set_style_bg_color(focus_, lv_color_hex(0x231D12), 0);
        lv_obj_set_style_bg_opa(focus_, LV_OPA_COVER, 0);
        lv_obj_set_style_pad_ver(focus_, 5, 0);
        lv_obj_set_style_pad_hor(focus_, 8, 0);
        lv_obj_set_style_radius(focus_, 9, 0);
        lv_obj_set_style_margin_top(focus_, 3, 0);
        lv_obj_set_style_text_align(focus_, LV_TEXT_ALIGN_CENTER, 0);
        lv_label_set_text(focus_, focus_text_.c_str());
        if (focus_text_.empty())
            lv_obj_add_flag(focus_, LV_OBJ_FLAG_HIDDEN);

        lv_obj_add_flag(idle_box_, LV_OBJ_FLAG_HIDDEN);
        weather_dirty_ = true;
        return true;
    }

    void SetTopBarTimeVisible(bool visible) {
        if (status_label_ != nullptr) {
            lv_obj_set_style_opa(status_label_, visible ? LV_OPA_COVER : LV_OPA_TRANSP, 0);
        }
    }

    void RedrawWeather() {
        weather_dirty_ = false;
        if (weather_code_ < 0) {
            return;
        }
        auto theme = static_cast<LvglTheme*>(current_theme_);
        lyoha_clock::DrawIcon(icon_buf_, kIconScale, lyoha_clock::IconForCode(weather_code_),
                              lv_color_to_u16(theme->background_color()));
        lv_obj_invalidate(weather_icon_);
        char text[48];
        snprintf(text, sizeof(text), "%d° %s", (int)lroundf(weather_temp_),
                 lyoha_clock::TextForCode(weather_code_));
        lv_label_set_text(weather_label_, text);
        lv_obj_remove_flag(weather_row_, LV_OBJ_FLAG_HIDDEN);
    }

public:
    // Вызывается раз в секунду. show=false — спрятать часы (Лёха слушает/говорит).
    panel::View View() const { return view_; }

    void SetFocus(const std::string& value) {
        DisplayLockGuard lock(this);
        if (value == focus_text_)
            return;
        focus_text_ = value;
        if (!focus_)
            return;
        lv_label_set_text(focus_, value.c_str());
        if (value.empty())
            lv_obj_add_flag(focus_, LV_OBJ_FLAG_HIDDEN);
        else
            lv_obj_remove_flag(focus_, LV_OBJ_FLAG_HIDDEN);
    }

    void UpdateIdleClock(bool show) {
        DisplayLockGuard lock(this);
        if (!CreateIdleClock()) {
            return;
        }
        time_t now = time(nullptr);
        struct tm tm_now;
        localtime_r(&now, &tm_now);
        // Не закрываем предупреждение о низком заряде.
        auto visible = [](lv_obj_t* o) {
            return o != nullptr && !lv_obj_has_flag(o, LV_OBJ_FLAG_HIDDEN);
        };
        if (visible(low_battery_popup_)) {
            show = false;
        }
        if (!show || tm_now.tm_year < 2025 - 1900) {  // время ещё не синхронизировано
            if (!lv_obj_has_flag(idle_box_, LV_OBJ_FLAG_HIDDEN)) {
                lv_obj_add_flag(idle_box_, LV_OBJ_FLAG_HIDDEN);
            }
            last_clock_key_ = -1;
            Controls(panel::View::Chat);
            SetTopBarTimeVisible(true);
            return;
        }
        auto theme = static_cast<LvglTheme*>(current_theme_);
        lv_obj_set_style_bg_color(idle_box_, theme->background_color(), 0);
        const int key = (tm_now.tm_yday * 24 + tm_now.tm_hour) * 60 + tm_now.tm_min;
        if (key != last_clock_key_) {
            last_clock_key_ = key;
            char time_text[16];
            snprintf(time_text, sizeof(time_text), "%02d:%02d", tm_now.tm_hour, tm_now.tm_min);
            lv_label_set_text(time_label_, time_text);
            lv_obj_set_style_text_color(time_label_, theme->text_color(), 0);
            char date[48];
            snprintf(date, sizeof(date), "%s, %d %s", lyoha_clock::WeekdayRu(tm_now.tm_wday),
                     tm_now.tm_mday, lyoha_clock::MonthRu(tm_now.tm_mon));
            lv_label_set_text(date_label_, date);
        }
        if (weather_dirty_) {
            RedrawWeather();
        }
        Controls(panel::View::Clock);
        SetTopBarTimeVisible(false);  // большие часы уже на экране — маленькие сверху не нужны
        if (lv_obj_has_flag(idle_box_, LV_OBJ_FLAG_HIDDEN)) {
            lv_obj_move_foreground(idle_box_);
            lv_obj_remove_flag(idle_box_, LV_OBJ_FLAG_HIDDEN);
        }
    }

    // ---------- Лёха: список дел на экране ----------
private:
    lv_obj_t* list_box_ = nullptr;
    lv_obj_t* countdown_label_ = nullptr;
    lv_obj_t* list_title_ = nullptr;
    lv_obj_t* list_body_ = nullptr;
    std::string list_title_text_;
    std::vector<lv_obj_t*> list_lines_;
    std::vector<int> page_starts_;  // индекс первой строки каждой страницы
    int page_ = 0;

    // Разбить строки на страницы по реальной высоте (длинные строки переносятся).
    void Paginate() {
        page_starts_.clear();
        for (auto* l : list_lines_) {
            lv_obj_remove_flag(l, LV_OBJ_FLAG_HIDDEN);
        }
        lv_obj_update_layout(list_box_);
        const int avail = lv_obj_get_content_height(list_box_) - lv_obj_get_height(list_title_) -
                          lv_obj_get_style_pad_row(list_box_, LV_PART_MAIN);
        const int gap = lv_obj_get_style_pad_row(list_body_, LV_PART_MAIN);
        for (auto* line : list_lines_) {
            if (lv_obj_get_height(line) > avail)
                lv_label_set_long_mode(line, LV_LABEL_LONG_SCROLL_CIRCULAR);
        }
        lv_obj_update_layout(list_box_);
        int used = 0;
        for (int i = 0; i < (int)list_lines_.size(); i++) {
            const int h = lv_obj_get_height(list_lines_[i]);
            if (i == 0 || used + gap + h > avail) {
                if (i != 0 || page_starts_.empty()) {
                    page_starts_.push_back(i);
                }
                used = h;
            } else {
                used += gap + h;
            }
        }
        if (page_starts_.empty()) {
            page_starts_.push_back(0);
        }
    }

    void ShowPage(int page) {
        page_ = std::clamp(page, 0, (int)page_starts_.size() - 1);
        const int from = page_starts_[page_];
        const int to = page_ + 1 < (int)page_starts_.size() ? page_starts_[page_ + 1]
                                                            : (int)list_lines_.size();
        for (int i = 0; i < (int)list_lines_.size(); i++) {
            if (i >= from && i < to) {
                lv_obj_remove_flag(list_lines_[i], LV_OBJ_FLAG_HIDDEN);
            } else {
                lv_obj_add_flag(list_lines_[i], LV_OBJ_FLAG_HIDDEN);
            }
        }
        std::string title = list_title_text_;
        if (page_starts_.size() > 1) {
            title += "  " + std::to_string(page_ + 1) + "/" + std::to_string(page_starts_.size());
        }
        lv_label_set_text(list_title_, title.c_str());
    }

    bool CreateListBox() {
        if (list_box_ != nullptr) {
            return true;
        }
        if (container_ == nullptr || top_bar_ == nullptr) {
            return false;
        }
        auto theme = static_cast<LvglTheme*>(current_theme_);
        lv_obj_update_layout(top_bar_);
        const int top = lv_obj_get_height(top_bar_);
        list_box_ = lv_obj_create(lv_screen_active());
        lv_obj_set_size(list_box_, LV_HOR_RES, panel::kBarY - top);
        lv_obj_set_pos(list_box_, 0, top);
        lv_obj_set_style_radius(list_box_, 0, 0);
        lv_obj_set_style_border_width(list_box_, 0, 0);
        lv_obj_set_style_pad_hor(list_box_, 13, 0);
        lv_obj_set_style_pad_ver(list_box_, 6, 0);
        lv_obj_set_style_pad_row(list_box_, 6, 0);
        lv_obj_set_style_bg_color(list_box_, theme->background_color(), 0);
        lv_obj_set_style_bg_opa(list_box_, LV_OPA_COVER, 0);
        lv_obj_set_scrollbar_mode(list_box_, LV_SCROLLBAR_MODE_OFF);
        lv_obj_set_flex_flow(list_box_, LV_FLEX_FLOW_COLUMN);

        list_title_ = lv_label_create(list_box_);
        lv_obj_set_style_text_color(list_title_, lv_color_hex(0x42D9AA), 0);
        lv_obj_set_style_text_font(list_title_, &title_font_, 0);
        lv_obj_set_style_border_side(list_title_, LV_BORDER_SIDE_BOTTOM, 0);
        lv_obj_set_style_border_width(list_title_, 1, 0);
        lv_obj_set_style_border_color(list_title_, lv_color_hex(0x23433C), 0);
        lv_obj_set_style_pad_bottom(list_title_, 5, 0);
        lv_obj_set_width(list_title_, lv_pct(100));
        lv_label_set_long_mode(list_title_, LV_LABEL_LONG_DOT);

        // Тело — колонка строк: каждая строка отдельной меткой, чтобы красить по отдельности.
        list_body_ = lv_obj_create(list_box_);
        lv_obj_set_size(list_body_, lv_pct(100), LV_SIZE_CONTENT);
        lv_obj_set_style_bg_opa(list_body_, LV_OPA_TRANSP, 0);
        lv_obj_set_style_border_width(list_body_, 0, 0);
        lv_obj_set_style_pad_all(list_body_, 0, 0);
        lv_obj_set_style_pad_row(list_body_, 7, 0);
        lv_obj_set_flex_flow(list_body_, LV_FLEX_FLOW_COLUMN);
        lv_obj_remove_flag(list_body_, LV_OBJ_FLAG_SCROLLABLE);

        lv_obj_add_flag(list_box_, LV_OBJ_FLAG_HIDDEN);
        return true;
    }

public:
    void SetCountdown(const std::string& text) {
        DisplayLockGuard lock(this);
        if (text.empty()) {
            if (countdown_label_)
                lv_obj_add_flag(countdown_label_, LV_OBJ_FLAG_HIDDEN);
            return;
        }
        if (!countdown_label_) {
            countdown_label_ = lv_label_create(lv_layer_top());
            lv_obj_set_width(countdown_label_, LV_HOR_RES);
            lv_label_set_long_mode(countdown_label_, LV_LABEL_LONG_DOT);
            lv_obj_align(countdown_label_, LV_ALIGN_TOP_MID, 0, 0);
            lv_obj_set_style_bg_opa(countdown_label_, LV_OPA_COVER, 0);
            lv_obj_set_style_bg_color(countdown_label_, lv_color_black(), 0);
            lv_obj_set_style_text_color(countdown_label_, lv_color_white(), 0);
            lv_obj_set_style_text_font(countdown_label_, &body_font_, 0);
            lv_obj_set_style_text_align(countdown_label_, LV_TEXT_ALIGN_CENTER, 0);
        }
        lv_label_set_text(countdown_label_, text.c_str());
        lv_obj_remove_flag(countdown_label_, LV_OBJ_FLAG_HIDDEN);
    }

    bool IsListShown() {
        DisplayLockGuard lock(this);
        return list_box_ != nullptr && !lv_obj_has_flag(list_box_, LV_OBJ_FLAG_HIDDEN);
    }

    void ShowList(const std::string& title, const std::string& body,
                  panel::View view = panel::View::Other, int filter = 0, bool keep = false) {
        DisplayLockGuard lock(this);
        if (!CreateListBox()) {
            return;
        }
        if (idle_box_ != nullptr) {
            lv_obj_add_flag(idle_box_, LV_OBJ_FLAG_HIDDEN);
            last_clock_key_ = -1;
        }
        SetTopBarTimeVisible(true);
        Controls(view, filter);
        lv_obj_set_style_bg_color(list_box_,
                                  static_cast<LvglTheme*>(current_theme_)->background_color(), 0);
        list_title_text_ = title;
        lv_label_set_text(list_title_, title.c_str());
        list_lines_.clear();
        // Строка с меткой в начале: «!» — просроченное дело, «~» — дело без даты.
        lv_obj_clean(list_body_);
        auto theme = static_cast<LvglTheme*>(current_theme_);
        size_t start = 0;
        while (start <= body.size()) {
            size_t end = body.find('\n', start);
            if (end == std::string::npos) {
                end = body.size();
            }
            std::string line = body.substr(start, end - start);
            start = end + 1;
            if (line.empty()) {
                if (end == body.size())
                    break;
                continue;
            }
            // «!» — просрочено (красным), «~» — без даты (серым)
            const char mark = line[0];
            if (mark == '!' || mark == '~' || mark == '*' || mark == ' ') {
                line.erase(0, 1);
            }
            lv_obj_t* label = lv_label_create(list_body_);
            lv_obj_set_width(label, lv_pct(100));
            lv_label_set_long_mode(label, LV_LABEL_LONG_WRAP);
            lv_obj_set_style_text_color(label,
                                        mark == '!'   ? lv_color_hex(0xFF7778)
                                        : mark == '*' ? lv_color_hex(0xFFBE66)
                                        : mark == '~' ? lv_color_hex(0x93A5AB)
                                                      : theme->text_color(),
                                        0);
            lv_label_set_text(label, line.c_str());
            list_lines_.push_back(label);
            if (end == body.size())
                break;
        }
        lv_obj_scroll_to_y(list_box_, 0, LV_ANIM_OFF);
        lv_obj_move_foreground(list_box_);
        lv_obj_remove_flag(list_box_, LV_OBJ_FLAG_HIDDEN);
        Paginate();
        ShowPage(keep ? page_ : 0);
        // предупреждения остаются поверх списка
        if (low_battery_popup_ != nullptr)
            lv_obj_move_foreground(low_battery_popup_);
    }

    // Перелистнуть список: +1 вперёд, -1 назад. false — листать некуда.
    bool TurnListPage(int delta) {
        DisplayLockGuard lock(this);
        if (list_box_ == nullptr || lv_obj_has_flag(list_box_, LV_OBJ_FLAG_HIDDEN)) {
            return false;
        }
        int target = page_ + delta;
        if (target < 0 || target >= (int)page_starts_.size()) {
            return false;
        }
        ShowPage(target);
        return true;
    }

    void HideList() {
        DisplayLockGuard lock(this);
        if (list_box_ != nullptr && !lv_obj_has_flag(list_box_, LV_OBJ_FLAG_HIDDEN)) {
            lv_obj_add_flag(list_box_, LV_OBJ_FLAG_HIDDEN);
            Controls(panel::View::Chat);
        }
    }

    void SetIdleWeather(float temp_c, int wmo_code) {
        DisplayLockGuard lock(this);
        weather_temp_ = temp_c;
        weather_code_ = wmo_code;
        weather_dirty_ = true;
    }
};

#endif  // LYOHA_V2_DISPLAY_H
