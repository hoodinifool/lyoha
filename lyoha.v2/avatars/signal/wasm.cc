#include "../../firmware/board/lyoha_signal.h"
static lyoha_signal::Frame frame;
extern "C" uint16_t* render(int phase, float turns, float volume) {
    frame.draw(phase, turns, volume);
    return frame.rgb;
}
extern "C" uint16_t* badge() {
    constexpr int size = lyoha_signal::Frame::Badge;
    static uint16_t pixels[size * size];
    frame.badge(pixels);
    return pixels;
}
