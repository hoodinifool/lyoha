// Лёха: пиксельные часы и погода для экрана ожидания.
// Рисование прямо в буфер холста LVGL (RGB565): цифры 3x5 и значки погоды 8x8,
// каждая «клетка» — квадрат scale x scale с зазором 1 px, чтобы был виден пиксель.
#ifndef LYOHA_IDLE_CLOCK_H
#define LYOHA_IDLE_CLOCK_H

#include <lvgl.h>
#include <cstdint>
#include <cstring>

namespace lyoha_clock {

// Цифры 3x5, строки сверху вниз, биты слева направо (0b100 = левая клетка).
static const uint8_t kDigits[10][5] = {
    {0b111, 0b101, 0b101, 0b101, 0b111},  // 0
    {0b010, 0b110, 0b010, 0b010, 0b111},  // 1
    {0b111, 0b001, 0b111, 0b100, 0b111},  // 2
    {0b111, 0b001, 0b111, 0b001, 0b111},  // 3
    {0b101, 0b101, 0b111, 0b001, 0b001},  // 4
    {0b111, 0b100, 0b111, 0b001, 0b111},  // 5
    {0b111, 0b100, 0b111, 0b101, 0b111},  // 6
    {0b111, 0b001, 0b010, 0b010, 0b010},  // 7
    {0b111, 0b101, 0b111, 0b101, 0b111},  // 8
    {0b111, 0b101, 0b111, 0b001, 0b111},  // 9
};

// "HH:MM": 3 + 1 + 3 + 1 + 1(двоеточие) + 1 + 3 + 1 + 3 = 17 колонок, 5 строк.
constexpr int kCols = 17;
constexpr int kRows = 5;

inline void FillCell(uint16_t* buf, int buf_w, int cx, int cy, int scale, uint16_t color) {
    int x0 = cx * scale, y0 = cy * scale;
    int inner = scale > 3 ? scale - 1 : scale;  // зазор между «пикселями»
    for (int y = 0; y < inner; y++) {
        uint16_t* row = buf + (y0 + y) * buf_w + x0;
        for (int x = 0; x < inner; x++) {
            row[x] = color;
        }
    }
}

inline void Fill(uint16_t* buf, int w, int h, uint16_t color) {
    for (int i = 0; i < w * h; i++) {
        buf[i] = color;
    }
}

// buf размером (kCols*scale) x (kRows*scale)
inline void DrawTime(uint16_t* buf, int scale, int hour, int minute, bool colon_on, uint16_t bg,
                     uint16_t fg, uint16_t accent) {
    const int w = kCols * scale, h = kRows * scale;
    Fill(buf, w, h, bg);
    const int digits[4] = {hour / 10, hour % 10, minute / 10, minute % 10};
    const int col_start[4] = {0, 4, 10, 14};
    for (int d = 0; d < 4; d++) {
        for (int r = 0; r < kRows; r++) {
            for (int c = 0; c < 3; c++) {
                if (kDigits[digits[d]][r] & (0b100 >> c)) {
                    FillCell(buf, w, col_start[d] + c, r, scale, fg);
                }
            }
        }
    }
    if (colon_on) {
        FillCell(buf, w, 8, 1, scale, accent);
        FillCell(buf, w, 8, 3, scale, accent);
    }
}

// Значки погоды 8x8. '.' — пусто, Y жёлтый, W белый, G серый, B синий, C голубой.
enum class Icon { Sun, Partly, Cloud, Fog, Rain, Snow, Storm };

inline const char* const* IconRows(Icon icon) {
    static const char* const sun[8] = {"Y..Y..Y.", ".Y.Y.Y..", "..YYY...", "YYYYYYY.",
                                       "..YYY...", ".Y.Y.Y..", "Y..Y..Y.", "........"};
    static const char* const partly[8] = {"Y.Y.....", ".YYY....", "YYWWW...", ".WWWWW..",
                                          "WWWWWWW.", ".WWWWWW.", "........", "........"};
    static const char* const cloud[8] = {"........", "...WW...", ".WWWWW..", "WWWWWWW.",
                                         "WWWWWWWW", ".WWWWWW.", "........", "........"};
    static const char* const fog[8] = {"........", "GGGGGGG.", "........", ".GGGGGGG",
                                       "........", "GGGGGGG.", "........", "........"};
    static const char* const rain[8] = {"...WW...", ".WWWWW..", "WWWWWWW.", ".WWWWWW.",
                                        "........", "B..B..B.", ".B..B..B", "........"};
    static const char* const snow[8] = {"...WW...", ".WWWWW..", "WWWWWWW.", ".WWWWWW.",
                                        "........", "C.C.C.C.", "........", ".C.C.C.C"};
    static const char* const storm[8] = {"...GG...", ".GGGGG..", "GGGGGGG.", ".GGYGGG.",
                                         "...Y....", "..YY....", "...Y....", "..Y....."};
    switch (icon) {
        case Icon::Sun:
            return sun;
        case Icon::Partly:
            return partly;
        case Icon::Cloud:
            return cloud;
        case Icon::Fog:
            return fog;
        case Icon::Rain:
            return rain;
        case Icon::Snow:
            return snow;
        default:
            return storm;
    }
}

// Код погоды WMO (Open-Meteo) -> значок и короткое описание по-русски.
inline Icon IconForCode(int code) {
    if (code <= 1)
        return Icon::Sun;
    if (code == 2)
        return Icon::Partly;
    if (code == 3)
        return Icon::Cloud;
    if (code == 45 || code == 48)
        return Icon::Fog;
    if ((code >= 71 && code <= 77) || code == 85 || code == 86)
        return Icon::Snow;
    if (code >= 95)
        return Icon::Storm;
    return Icon::Rain;
}

inline const char* TextForCode(int code) {
    if (code == 0)
        return "ясно";
    if (code == 1)
        return "почти ясно";
    if (code == 2)
        return "облачно";
    if (code == 3)
        return "пасмурно";
    if (code == 45 || code == 48)
        return "туман";
    if (code >= 51 && code <= 57)
        return "морось";
    if ((code >= 61 && code <= 67) || (code >= 80 && code <= 82))
        return "дождь";
    if ((code >= 71 && code <= 77) || code == 85 || code == 86)
        return "снег";
    if (code >= 95)
        return "гроза";
    return "";
}

// buf размером (8*scale) x (8*scale)
inline void DrawIcon(uint16_t* buf, int scale, Icon icon, uint16_t bg) {
    const int w = 8 * scale;
    Fill(buf, w, w, bg);
    const char* const* rows = IconRows(icon);
    for (int r = 0; r < 8; r++) {
        for (int c = 0; c < 8; c++) {
            lv_color_t color;
            switch (rows[r][c]) {
                case 'Y':
                    color = lv_color_hex(0xFFC83D);
                    break;
                case 'W':
                    color = lv_color_hex(0xE8EAF0);
                    break;
                case 'G':
                    color = lv_color_hex(0x8A8F9C);
                    break;
                case 'B':
                    color = lv_color_hex(0x4C8DFF);
                    break;
                case 'C':
                    color = lv_color_hex(0xA8E4FF);
                    break;
                default:
                    continue;
            }
            FillCell(buf, w, c, r, scale, lv_color_to_u16(color));
        }
    }
}

inline const char* WeekdayRu(int wday) {
    static const char* const names[7] = {"воскресенье", "понедельник", "вторник", "среда",
                                         "четверг",     "пятница",     "суббота"};
    return names[(wday % 7 + 7) % 7];
}

inline const char* MonthRu(int mon) {
    static const char* const names[12] = {"января",   "февраля", "марта",  "апреля",
                                          "мая",      "июня",    "июля",   "августа",
                                          "сентября", "октября", "ноября", "декабря"};
    return names[(mon % 12 + 12) % 12];
}

}  // namespace lyoha_clock

#endif  // LYOHA_IDLE_CLOCK_H
