#pragma once

#include <string>
#include <vector>

namespace panel {
enum class View { Chat, Clock, Tasks, Movies, Other };
enum class Action { Center, Quieter, Louder, Tasks, Movies, Previous, Next, Filter, Home };
constexpr int kBarY = 192;
constexpr int kEdges[] = {0, 60, 160, 260, 320};
constexpr int kChatTop = 90;
constexpr const char* kFilters[] = {"Все", "Работа", "Личное"};

constexpr Action Hit(View view, int x, int y) {
    if (x < 0 || x >= 320 || y < 0 || y >= 240)
        return Action::Center;
    if (view == View::Chat) {
        if (y >= kChatTop && y < kChatTop + 60) {
            if (x < kEdges[1])
                return Action::Quieter;
            if (x >= kEdges[3])
                return Action::Louder;
        }
        return Action::Center;
    }
    if (y < kBarY)
        return Action::Center;
    if (view == View::Clock) {
        if (x < kEdges[1])
            return Action::Quieter;
        if (x < kEdges[2])
            return Action::Tasks;
        if (x < kEdges[3])
            return Action::Movies;
        return Action::Louder;
    }
    if (x < kEdges[1])
        return Action::Previous;
    if (x < kEdges[2])
        return view == View::Tasks ? Action::Filter : Action::Tasks;
    if (x < kEdges[3])
        return Action::Home;
    return Action::Next;
}

struct Snapshot {
    std::string focus;
    std::vector<std::string> tasks;
    std::vector<std::string> movies;
    std::string Body(View view, int filter) const {
        std::string result;
        const bool films = view == View::Movies;
        for (const auto& row : films ? movies : tasks) {
            if (row.empty())
                continue;
            if (!films && filter && row[0] != (filter == 1 ? 'w' : 'p'))
                continue;
            if (!result.empty())
                result += '\n';
            if (films)
                result += row;
            else
                result.append(row, 1, std::string::npos);
        }
        return result.empty() ? (films ? "Список фильмов пуст" : "Нет дел") : result;
    }
};
}  // namespace panel
