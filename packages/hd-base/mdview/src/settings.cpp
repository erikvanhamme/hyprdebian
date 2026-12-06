/**
 * @file settings.cpp
 * @brief The settings of a render, see settings.hpp.
 */
#include "settings.hpp"

#include <algorithm>
#include <charconv>
#include <filesystem>
#include <string_view>

namespace mdview {

const char* const usage = "usage: hd-mdview [--width N] [--ragged] [--plain] [FILE]\n";

namespace {

/** The widest text that --width takes. */
constexpr int max_width = 10000;

/** The width when it is not given and standard output is no terminal with a size. */
constexpr int default_width = 80;

/** The columns the window keeps free right of the text. */
constexpr int margin = 2;

/** @brief A bad call: the message, then the usage line. */
std::unexpected<Exit> bad_call(const std::string& message)
{
    return std::unexpected(Exit{2, "hd-mdview: " + message + "\n" + usage});
}

/** @brief Reads the N of --width N: a whole number from 1 to max_width. */
std::optional<int> parse_width(std::string_view text)
{
    int value = 0;
    const auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), value);
    if (error != std::errc{} || end != text.data() + text.size() || value < 1 || value > max_width) {
        return std::nullopt;
    }
    return value;
}

bool set_and_not_empty(const std::optional<std::string>& value)
{
    return value.has_value() && !value->empty();
}

} // namespace

std::expected<Settings, Exit> resolve_settings(const Environment& environment)
{
    std::optional<int> width;
    bool ragged = false;
    bool plain = false;
    std::optional<std::string> input;
    bool options_done = false;

    const auto& args = environment.args;
    for (std::size_t i = 0; i < args.size(); i++) {
        const std::string& arg = args[i];
        std::optional<std::string> width_text;
        if (options_done || arg == "-" || !arg.starts_with("-")) {
            if (input.has_value()) {
                return bad_call("more than one file: " + arg);
            }
            input = arg;
        } else if (arg == "--") {
            options_done = true;
        } else if (arg == "-h" || arg == "--help") {
            return std::unexpected(Exit{0, usage});
        } else if (arg == "--ragged") {
            ragged = true;
        } else if (arg == "--plain") {
            plain = true;
        } else if (arg == "--width") {
            if (i + 1 >= args.size()) {
                return bad_call("--width needs a number");
            }
            width_text = args[++i];
        } else if (arg.starts_with("--width=")) {
            width_text = arg.substr(8);
        } else {
            return bad_call("unknown option: " + arg);
        }
        if (width_text.has_value()) {
            width = parse_width(*width_text);
            if (!width.has_value()) {
                return bad_call("--width needs a number from 1 to " + std::to_string(max_width) + ": " +
                                *width_text);
            }
        }
    }

    Settings settings;
    if (plain) {
        settings.mode = Mode::plain;
    } else if (!environment.tty) {
        settings.mode = Mode::text;
    } else if (environment.term == "xterm-kitty" || set_and_not_empty(environment.kitty_window_id)) {
        settings.mode = Mode::kitty;
    } else {
        settings.mode = Mode::plain;
    }

    const Window& window = environment.window;
    if (width.has_value()) {
        settings.width = *width;
    } else if (environment.tty && window.columns > 0) {
        settings.width = std::max(window.columns - margin, 1);
    } else {
        settings.width = default_width;
    }

    settings.justify = !ragged;
    settings.styled = settings.mode != Mode::text && !set_and_not_empty(environment.no_color);

    std::filesystem::path directory;
    if (input.has_value() && *input != "-") {
        settings.input = *input;
        directory = std::filesystem::path(*input).parent_path();
    }
    if (!environment.cwd.empty()) {
        directory = (std::filesystem::path(environment.cwd) / directory).lexically_normal();
    }
    settings.image_dir = directory.empty() ? "." : directory.string();
    if (settings.image_dir.size() > 1 && settings.image_dir.ends_with('/')) {
        settings.image_dir.pop_back();
    }

    if (environment.tty && window.columns > 0 && window.rows > 0 && window.width_pixels > 0 &&
        window.height_pixels > 0) {
        settings.cell_width = window.width_pixels / window.columns;
        settings.cell_height = window.height_pixels / window.rows;
    }
    return settings;
}

} // namespace mdview
