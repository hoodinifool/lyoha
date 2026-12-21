#pragma once
#include <stdint.h>

// The browser and the board use the same 144 x 144 indexed particle renderer.
// Angles are in turns, with polynomial sine to avoid thousands of libm calls per frame.
namespace lyoha_signal {
constexpr int N = 144;
constexpr int Area = N * N;
enum Phase { Rest, Listen, Think, Speak };
struct Frame {
    uint8_t light[Area];
    uint16_t rgb[Area];
    uint16_t palette[256];
    bool palette_ready = false;
    unsigned seed;
    float t, power, scale;

    static float wave(float a) {
        a -= int(a);
        if (a < 0)
            a += 1.f;
        const float u = a * 4.f - 2.f;
        const float v = u * ((u < 0 ? -u : u) - 2.f);
        return v * (.775f + .225f * (v < 0 ? -v : v));
    }
    static float co(float a) { return wave(a + .25f); }
    float random() {
        seed = seed * 1664525u + 1013904223u;
        return float(seed >> 16) * (1.f / 65536.f);
    }
    float noise() { return random() + random() + random() - 1.5f; }

    void add(int x, int y, int strength) {
        if ((unsigned)x >= N || (unsigned)y >= N || strength < 1)
            return;
        auto& p = light[y * N + x];
        int b = strength + p;
        p = b > 255 ? 255 : b;
    }
    void dot(float x, float y, float b) { add(int(72.f + x), int(72.f + y), int(b)); }
    void glint(float x, float y, float b) {
        dot(x, y, b);
        dot(x + 1, y, b * .26f);
        dot(x - 1, y, b * .26f);
        dot(x, y + 1, b * .26f);
        dot(x, y - 1, b * .26f);
    }

    void setPalette() {
        static constexpr uint32_t colors[] = {0x000000, 0x00434a, 0x00b89c, 0x6fffcc, 0xedffff};
        for (int i = 0; i < 256; ++i) {
            int k = i >> 6, w = i & 63;
            auto mix = [=](int shift) {
                return ((((colors[k] >> shift) & 255) * (64 - w) +
                         ((colors[k + 1] >> shift) & 255) * w) >>
                        6);
            };
            palette[i] = ((mix(16) >> 3) << 11) | ((mix(8) >> 2) << 5) | (mix(0) >> 3);
        }
        palette_ready = true;
    }

    // Strands on an irregular shell. Front and back overlap into bright caustics.
    void swarm() {
        for (int j = 0; j < 68; ++j) {
            const float p = float(j) / 68.f;
            const float az = p + t + .065f * wave(3 * p + t);
            const float seam = co(3 * p + t);
            for (int i = 0; i < 52; ++i) {
                const float v = (float(i) + random() * .8f) / 52.f;
                const float a = az + .16f * wave(2 * v + 2 * t) + .06f * co(3 * v - p - t);
                const float r =
                    scale * (40.f + 6.f * wave(3 * v + 2 * p + t) + 4.f * co(5 * p - 2 * t + v) +
                             noise() * (i % 6 ? 2.f : 14.f));
                const float z = r * wave(v);
                const float x = r * co(v) * co(a);
                const float y = r * co(v) * wave(a);
                const float u = .87f * x + .48f * z;
                const float h = .84f * y - .54f * (.87f * z - .48f * x);
                const float br = 38.f + random() * 74.f + seam * 22.f + 24.f * power;
                dot(u, h, br);
                if (i % 24 == 0)
                    glint(u, h, br * .7f);
            }
        }
        for (int i = 0; i < 430; i++) {
            const float a = random() + t, r = scale * (43.f + noise() * 16.f);
            dot(r * co(a), r * wave(a), random() * 126.f);
        }
    }

    // Make a single small icon for the status bar while animation is paused.
    static constexpr int Badge = 24;
    void badge(uint16_t* out) {
        draw(Rest, .036f, 0);
        constexpr int step = N / Badge;
        for (int y = 0; y < Badge; y++)
            for (int x = 0; x < Badge; x++) {
                int sum = 0, peak = 0;
                for (int j = 0; j < step; j++)
                    for (int i = 0; i < step; i++) {
                        int l = light[(y * step + j) * N + x * step + i];
                        sum += l;
                        if (l > peak)
                            peak = l;
                    }
                int value = peak / 2 + sum / 15;
                out[y * Badge + x] = palette[value > 255 ? 255 : value];
            }
    }

    void draw(int phase, float turns, float voice) {
        if (!palette_ready)
            setPalette();
        for (auto& p : light)
            p = 0;
        seed = 574891;
        t = turns;
        power = phase == Speak ? voice : phase == Listen ? .32f : .12f;
        scale = (phase == Listen  ? .88f
                 : phase == Think ? .95f
                                  : 1.f) +
                .035f * wave(t * 2) + power * .135f;
        swarm();
        for (int i = 0; i < Area; i++)
            rgb[i] = palette[light[i]];
    }
};
}  // namespace lyoha_signal
