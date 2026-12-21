#pragma once

#include <cstdint>

enum class Gesture { None, Tap, Up, Down, Left, Right };

// One action per release. Ignore long presses, multi-touch and ambiguous drags.
class GestureTracker {
public:
    constexpr int X() const { return start_x_; }
    constexpr int Y() const { return start_y_; }

    // FT6336G is mounted in portrait. Transform each sample before tracking a tap or swipe.
    static constexpr int Width = 320;
    static constexpr int Height = 240;
    constexpr Gesture FeedTouch(int contacts, int raw_x, int raw_y, int64_t now_us) {
        if (contacts == 1 && (raw_x < 0 || raw_x >= Height || raw_y < 0 || raw_y >= Width))
            return Feed(-1, 0, 0, now_us);
        return Feed(contacts, Width - 1 - raw_y, raw_x, now_us);
    }

    constexpr Gesture Feed(int contacts, int x, int y, int64_t now_us) {
        if (contacts == 0) {
            Gesture result = active_ && !cancelled_ ? Finish(now_us) : Gesture::None;
            active_ = cancelled_ = false;
            return result;
        }
        if (contacts != 1) {
            cancelled_ = true;
            return Gesture::None;
        }
        if (!active_) {
            active_ = true;
            start_x_ = x;
            start_y_ = y;
            started_us_ = now_us;
            moved_ = false;
        }
        dx_ = x - start_x_;
        dy_ = y - start_y_;
        if (dx_ * dx_ + dy_ * dy_ > 18 * 18)
            moved_ = true;
        return Gesture::None;
    }

private:
    bool active_ = false, cancelled_ = false, moved_ = false;
    int start_x_ = 0, start_y_ = 0, dx_ = 0, dy_ = 0;
    int64_t started_us_ = 0;

    constexpr Gesture Finish(int64_t now_us) const {
        const auto duration = now_us - started_us_;
        if (!moved_ && duration <= 600000)
            return Gesture::Tap;
        if (duration > 1500000)
            return Gesture::None;
        int ax = dx_ < 0 ? -dx_ : dx_;
        int ay = dy_ < 0 ? -dy_ : dy_;
        if (ay >= 40 && ay > ax)
            return dy_ < 0 ? Gesture::Up : Gesture::Down;
        if (ax >= 40 && ax > ay)
            return dx_ < 0 ? Gesture::Left : Gesture::Right;
        return Gesture::None;
    }
};
