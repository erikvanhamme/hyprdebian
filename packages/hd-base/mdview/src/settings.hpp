/**
 * @file settings.hpp
 * @brief The settings of a render, from the arguments, the environment and
 *        the terminal.
 *
 * resolve_settings() is the seam between the world and the renderer: main()
 * gathers the facts (the arguments, TERM, KITTY_WINDOW_ID, NO_COLOR, whether
 * standard output is a terminal and the size of its window), and it turns
 * them into the Settings of render(), or into the exit status and the
 * message of a bad call. It does no I/O of its own.
 */
#pragma once

#include <expected>
#include <optional>
#include <string>
#include <vector>

namespace mdview {

/** @brief Where the output goes, and so which escapes it may hold. */
enum class Mode {
    /** kitty: the styles, the bigger headings of OSC 66 and the images. */
    kitty,
    /** Another terminal, or --plain: the styles of SGR only. */
    plain,
    /** Not a terminal: no escape sequences at all. */
    text,
};

/** @brief The settings of a render. */
struct Settings {
    Mode mode = Mode::text;
    /** @brief The width of the text in columns, at least 1. */
    int width = 80;
    /** @brief Whether paragraphs are justified; --ragged turns it off. */
    bool justify = true;
    /** @brief Whether SGR styles are written: not in text mode, nor with NO_COLOR. */
    bool styled = false;
    /** @brief The markdown file, or empty for standard input. */
    std::string input;
    /**
     * @brief The directory that the paths of images are relative to: that of
     *        the input file, or the current directory for standard input;
     *        absolute when the current directory is known, as kitty reads the
     *        images from their paths.
     */
    std::string image_dir = ".";
    /** @brief The size of a cell of the window in pixels, or 0 when unknown. */
    int cell_width = 0;
    int cell_height = 0;
};

/** @brief The size of the window, from TIOCGWINSZ; 0 for what is unknown. */
struct Window {
    int columns = 0;
    int rows = 0;
    int width_pixels = 0;
    int height_pixels = 0;
};

/** @brief The facts that the settings are made of. */
struct Environment {
    /** @brief The arguments, without the name of the program. */
    std::vector<std::string> args;
    std::optional<std::string> term;
    std::optional<std::string> kitty_window_id;
    std::optional<std::string> no_color;
    /** @brief Whether standard output is a terminal. */
    bool tty = false;
    /** @brief The size of the window, when standard output is a terminal. */
    Window window;
    /** @brief The current directory, absolute, or empty when it is unknown. */
    std::string cwd;
};

/** @brief How the program ends without rendering. */
struct Exit {
    /** @brief 0 after --help, 2 after a bad option. */
    int status = 2;
    /** @brief The message: for standard output with status 0, standard error otherwise. */
    std::string message;
};

/** @brief The usage line of hd-mdview. */
extern const char* const usage;

/**
 * @brief Turns the facts into the settings of a render.
 *
 * The mode is plain for --plain, text when standard output is not a
 * terminal, kitty when TERM is xterm-kitty or KITTY_WINDOW_ID is set, plain
 * otherwise. The width is --width N, else the columns of the window minus 2,
 * else 80. A NO_COLOR that is set and not empty turns the styles off. The
 * size of a cell in pixels is that of the window over its columns and rows,
 * when the terminal gives both.
 *
 * @return The settings, or the Exit of --help or of a bad option.
 */
std::expected<Settings, Exit> resolve_settings(const Environment& environment);

} // namespace mdview
