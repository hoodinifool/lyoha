#include "../firmware/board/gesture.h"

constexpr Gesture Swipe(int dx, int dy, int duration = 200000) {
    GestureTracker tracker;
    tracker.Feed(1, 150, 100, 0);
    tracker.Feed(1, 150 + dx, 100 + dy, duration / 2);
    return tracker.Feed(0, 0, 0, duration);
}

static_assert(Swipe(0, 0) == Gesture::Tap);
static_assert(Swipe(-5, 6) == Gesture::Tap);
static_assert(Swipe(0, 0, 800000) == Gesture::None);
static_assert(Swipe(0, -40) == Gesture::Up);
static_assert(Swipe(20, 85) == Gesture::Down);
static_assert(Swipe(80, 5) == Gesture::Right);
static_assert(Swipe(-70, 0) == Gesture::Left);
static_assert(Swipe(-40, 40) == Gesture::None);
static_assert(Swipe(20, 20) == Gesture::None);
static_assert(Swipe(70, 0, 2000000) == Gesture::None);
static_assert([] {
    GestureTracker tracker;
    tracker.Feed(1, 100, 50, 0);
    tracker.Feed(2, 100, 50, 100000);
    tracker.Feed(1, 100, 50, 150000);
    if (tracker.Feed(0, 0, 0, 200000) != Gesture::None)
        return false;
    tracker.Feed(1, 50, 20, 300000);
    if (tracker.Feed(0, 0, 0, 400000) != Gesture::Tap)
        return false;
    return tracker.Feed(0, 0, 0, 500000) == Gesture::None;
}());

#include "../firmware/board/panel.h"
using namespace panel;
static_assert([] {
    GestureTracker g;
    g.Feed(1, 150, 210, 0);
    g.Feed(1, 161, 210, 5000);
    return g.Feed(0, 0, 0, 100000) == Gesture::Tap &&
           Hit(View::Clock, g.X(), g.Y()) == Action::Tasks;
}());
static_assert(Hit(View::Clock, 5, 192) == Action::Quieter);
static_assert(Hit(View::Clock, 60, 239) == Action::Tasks);
static_assert(Hit(View::Clock, 160, 200) == Action::Movies);
static_assert(Hit(View::Clock, 260, 200) == Action::Louder);
static_assert(Hit(View::Clock, 260, 191) == Action::Center);
static_assert(Hit(View::Tasks, 5, 231) == Action::Previous);
static_assert(Hit(View::Tasks, 105, 230) == Action::Filter);
static_assert(Hit(View::Movies, 105, 230) == Action::Tasks);
static_assert(Hit(View::Movies, 205, 230) == Action::Home);
static_assert(Hit(View::Other, 310, 230) == Action::Next);
static_assert(Hit(View::Chat, 30, 120) == Action::Quieter);
static_assert(Hit(View::Chat, 290, 120) == Action::Louder);
static_assert(Hit(View::Chat, 155, 120) == Action::Center);
static_assert(Hit(View::Chat, 290, 160) == Action::Center);
static_assert(Hit(View::Tasks, -1, -1) == Action::Center);

// Exercise the sensor-to-action path with raw FT6336G samples. The release
// register may still hold the previous point, so only use the press location.
constexpr Action RawTap(View view, int raw_x, int raw_y) {
    GestureTracker g;
    g.FeedTouch(1, raw_x, raw_y, 0);
    if (g.FeedTouch(0, 4095, 4095, 100000) != Gesture::Tap)
        return Action::Center;
    return Hit(view, g.X(), g.Y());
}

static_assert(RawTap(View::Chat, 119, 289) == Action::Quieter);
static_assert(RawTap(View::Chat, 119, 29) == Action::Louder);
static_assert(RawTap(View::Chat, 119, 159) == Action::Center);

constexpr Gesture RawSwipe(int x0, int y0, int x1, int y1) {
    GestureTracker g;
    g.FeedTouch(1, x0, y0, 0);
    g.FeedTouch(1, x1, y1, 100000);
    return g.FeedTouch(0, 0, 0, 200000);
}
static_assert(RawSwipe(119, 20, 119, 270) == Gesture::Left);
static_assert(RawSwipe(119, 270, 119, 20) == Gesture::Right);
static_assert([] {
    GestureTracker g;
    g.FeedTouch(1, 100, 320, 0);
    return g.FeedTouch(0, 0, 0, 80000) == Gesture::None;
}());
static_assert(RawSwipe(210, 150, 30, 150) == Gesture::Up);
static_assert(RawSwipe(30, 150, 210, 150) == Gesture::Down);
static_assert(RawTap(View::Clock, 215, 289) == Action::Quieter);
static_assert(RawTap(View::Clock, 215, 209) == Action::Tasks);
static_assert(RawTap(View::Clock, 215, 109) == Action::Movies);
static_assert(RawTap(View::Clock, 215, 29) == Action::Louder);
static_assert(RawTap(View::Clock, 24, 209) == Action::Center);
static_assert(RawTap(View::Clock, 191, 160) == Action::Center);
static_assert(RawTap(View::Clock, 192, 160) == Action::Tasks);
static_assert(RawTap(View::Clock, 192, 159) == Action::Movies);
static_assert(RawTap(View::Clock, 239, 319) == Action::Quieter);
static_assert(RawTap(View::Clock, 239, 0) == Action::Louder);
static_assert(RawTap(View::Tasks, 215, 289) == Action::Previous);
static_assert(RawTap(View::Tasks, 215, 209) == Action::Filter);
static_assert(RawTap(View::Movies, 215, 209) == Action::Tasks);
static_assert(RawTap(View::Tasks, 215, 109) == Action::Home);
static_assert(RawTap(View::Movies, 215, 29) == Action::Next);
