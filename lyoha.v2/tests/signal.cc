#include <cassert>
#include <cstdio>
#include <cstring>
#include "../firmware/board/lyoha_signal.h"
using namespace lyoha_signal;
int main() {
    Frame frame{};
    uint16_t still[Area];
    uint16_t small[Frame::Badge * Frame::Badge];
    frame.badge(small);
    int visible = 0;
    for (auto v : small)
        visible += v != 0;
    assert(visible > 100 && visible < 550);
    for (int p = Rest; p <= Speak; ++p) {
        for (int j = 0; j < 360; ++j) {
            frame.draw(p, j / 360.f, (j % 10) / 9.f);
            int bright = 0, lit = 0;
            for (int k = 0; k < Area; ++k) {
                bright += frame.light[k] > 175;
                lit += frame.rgb[k] != 0;
                assert(frame.rgb[k] == frame.palette[frame.light[k]]);
            }
            assert(lit > 800 && lit < Area / 2 && bright > 10);
        }
    }
    frame.draw(Speak, .24f, 0.f);
    memcpy(still, frame.rgb, sizeof still);
    frame.draw(Speak, .24f, 1.f);
    assert(memcmp(still, frame.rgb, sizeof still) != 0);
    frame.draw(Speak, .24f, 0.f);
    assert(memcmp(still, frame.rgb, sizeof still) == 0);
    uint16_t second[Frame::Badge * Frame::Badge];
    frame.badge(second);
    assert(memcmp(small, second, sizeof small) == 0);
    puts("1440 cloud frames, audio response, badge and deterministic redraw verified");
}
