#include <cassert>
#include "gestures.cc"
// Include the portrait sensor and the release handling in the hit tests.
// Each physical touch point must resolve exactly once on the landscape screen.
static void CheckTouchMap() {
    bool visited[240][320]{};
    for (int raw_x = 0; raw_x < 240; ++raw_x) {
        for (int raw_y = 0; raw_y < 320; ++raw_y) {
            GestureTracker g;
            g.FeedTouch(1, raw_x, raw_y, 0);
            assert(g.FeedTouch(0, 0, 0, 100000) == Gesture::Tap);
            assert(g.X() >= 0 && g.X() < 320 && g.Y() >= 0 && g.Y() < 240);
            assert(!visited[g.Y()][g.X()]);
            visited[g.Y()][g.X()] = true;
            const int x = 319 - raw_y;
            const int y = raw_x;
            assert(g.X() == x && g.Y() == y);
            for (auto view : {View::Clock, View::Chat, View::Tasks, View::Movies, View::Other})
                assert(Hit(view, g.X(), g.Y()) == Hit(view, x, y));
        }
    }
}

int main() {
    CheckTouchMap();
    Snapshot data{"", {"w** First", "p!Second", "-~Third"}, {"1. Film"}};
    assert(data.Body(View::Tasks, 0) == "** First\n!Second\n~Third");
    assert(data.Body(View::Tasks, 1) == "** First");
    assert(data.Body(View::Tasks, 2) == "!Second");
    assert(data.Body(View::Movies, 0) == "1. Film");
    assert(Snapshot{}.Body(View::Tasks, 0) == "Нет дел");
}
