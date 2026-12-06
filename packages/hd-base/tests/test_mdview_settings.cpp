// The tests of the settings resolution of hd-mdview, through its seam
// resolve_settings(): the mode from TERM, KITTY_WINDOW_ID, the terminal and
// --plain, the width from the window and --width, the justification, the
// styles and NO_COLOR, the input and the directory of its images, absolute
// from the current directory, the size of a cell from the size of the
// window, and the exit status and message of --help and of bad options.
//
// make test in the package directory compiles and runs it; it prints a line
// for every check that fails and exits with 1 when one did.

#include "settings.hpp"

#include <cstdio>
#include <optional>
#include <string>
#include <utility>
#include <vector>

namespace {

int failures = 0;

/** @brief Counts and prints a check that fails. */
void check(bool ok, const std::string& what)
{
    if (!ok) {
        failures++;
        std::printf("FAIL: %s\n", what.c_str());
    }
}

using mdview::Environment;
using mdview::Mode;

/** @brief A kitty window of 100x40 cells of 10x20 pixels, in the directory /work. */
Environment kitty(std::vector<std::string> args = {})
{
    Environment environment;
    environment.args = std::move(args);
    environment.term = "xterm-kitty";
    environment.kitty_window_id = "1";
    environment.tty = true;
    environment.window = mdview::Window{100, 40, 1000, 800};
    environment.cwd = "/work";
    return environment;
}

/** @brief Another terminal, of 80x24 cells, which does not give its size in pixels. */
Environment other_terminal(std::vector<std::string> args = {})
{
    Environment environment;
    environment.args = std::move(args);
    environment.term = "xterm-256color";
    environment.tty = true;
    environment.window = mdview::Window{80, 24, 0, 0};
    return environment;
}

/** @brief Standard output is a pipe or a file; the environment is that of kitty. */
Environment pipe(std::vector<std::string> args = {})
{
    Environment environment = kitty(std::move(args));
    environment.tty = false;
    environment.window = mdview::Window{};
    return environment;
}

mdview::Settings resolve(const Environment& environment)
{
    const auto settings = mdview::resolve_settings(environment);
    check(settings.has_value(), "resolves without an error");
    return settings.value_or(mdview::Settings{});
}

bool contains(const std::string& text, const std::string& part)
{
    return text.find(part) != std::string::npos;
}

void test_mode()
{
    check(resolve(kitty()).mode == Mode::kitty, "mode: kitty for TERM and KITTY_WINDOW_ID");

    Environment term_only = kitty();
    term_only.kitty_window_id.reset();
    check(resolve(term_only).mode == Mode::kitty, "mode: kitty for TERM=xterm-kitty alone");

    Environment id_only = kitty();
    id_only.term = "xterm-256color";
    check(resolve(id_only).mode == Mode::kitty, "mode: kitty for KITTY_WINDOW_ID alone, as in tmux");

    Environment empty_id = kitty();
    empty_id.term = "screen";
    empty_id.kitty_window_id = "";
    check(resolve(empty_id).mode == Mode::plain, "mode: an empty KITTY_WINDOW_ID is not kitty");

    Environment no_term = other_terminal();
    no_term.term.reset();
    check(resolve(no_term).mode == Mode::plain, "mode: plain without TERM");
    check(resolve(other_terminal()).mode == Mode::plain, "mode: plain in another terminal");
    check(resolve(pipe()).mode == Mode::text, "mode: text when standard output is not a terminal");

    check(resolve(kitty({"--plain"})).mode == Mode::plain, "mode: --plain in kitty");
    check(resolve(pipe({"--plain"})).mode == Mode::plain, "mode: --plain into a pipe, for less -R");
}

void test_styles()
{
    check(resolve(kitty()).styled, "styles: on in kitty");
    check(resolve(other_terminal()).styled, "styles: on in another terminal");
    check(!resolve(pipe()).styled, "styles: off in text mode");
    check(resolve(pipe({"--plain"})).styled, "styles: on with --plain into a pipe");

    for (Environment environment : {kitty(), other_terminal(), pipe({"--plain"})}) {
        environment.no_color = "1";
        const auto settings = resolve(environment);
        check(!settings.styled, "NO_COLOR: no styles");
        check(settings.mode == resolve(Environment{environment.args, environment.term, environment.kitty_window_id,
                                                   std::nullopt, environment.tty, environment.window})
                                   .mode,
              "NO_COLOR: the mode stays");
    }
    Environment empty = kitty();
    empty.no_color = "";
    check(resolve(empty).styled, "NO_COLOR: an empty one does not count");
}

void test_width()
{
    check(resolve(kitty()).width == 98, "width: the columns of the window minus 2");
    check(resolve(other_terminal()).width == 78, "width: the same in another terminal");
    check(resolve(pipe()).width == 80, "width: 80 when standard output is not a terminal");
    check(resolve(pipe({"--plain"})).width == 80, "width: 80 into a pipe with --plain");

    Environment unknown = kitty();
    unknown.window = mdview::Window{};
    check(resolve(unknown).width == 80, "width: 80 when the terminal gives no size");

    Environment tiny = kitty();
    tiny.window.columns = 2;
    check(resolve(tiny).width == 1, "width: at least 1 in a window of 2 columns");

    check(resolve(kitty({"--width", "50"})).width == 50, "width: --width N");
    check(resolve(kitty({"--width=60"})).width == 60, "width: --width=N");
    check(resolve(pipe({"--width", "120"})).width == 120, "width: --width into a pipe");
    check(resolve(kitty({"--width", "30", "--width", "40"})).width == 40, "width: the last --width wins");
}

void test_justify()
{
    check(resolve(kitty()).justify, "justify: on by default");
    check(!resolve(kitty({"--ragged"})).justify, "justify: off with --ragged");
}

void test_input()
{
    const auto stdin_settings = resolve(kitty());
    check(stdin_settings.input.empty(), "input: standard input without a file");
    check(stdin_settings.image_dir == "/work",
          "input: images of standard input are relative to the current directory");

    const auto dash = resolve(kitty({"-"}));
    check(dash.input.empty() && dash.image_dir == "/work", "input: - is standard input");

    const auto file = resolve(kitty({"docs/packages/hd-base.md"}));
    check(file.input == "docs/packages/hd-base.md", "input: the file");
    check(file.image_dir == "/work/docs/packages", "input: images are relative to the directory of the file");

    check(resolve(kitty({"README.md"})).image_dir == "/work", "input: a file in the current directory");
    check(resolve(kitty({"./README.md"})).image_dir == "/work", "input: a file in ./");
    check(resolve(kitty({"../other/a.md"})).image_dir == "/other", "input: a file in a directory above");
    check(resolve(kitty({"/usr/share/doc/x.md"})).image_dir == "/usr/share/doc", "input: an absolute path");

    Environment root = kitty({"a.md"});
    root.cwd = "/";
    check(resolve(root).image_dir == "/", "input: a file in the root directory");

    Environment unknown = kitty({"docs/a.md"});
    unknown.cwd.clear();
    check(resolve(unknown).image_dir == "docs", "input: relative to the file when the current directory is unknown");
    unknown.args.clear();
    check(resolve(unknown).image_dir == ".", "input: . for standard input when the current directory is unknown");

    const auto after = resolve(kitty({"README.md", "--ragged", "--width", "30"}));
    check(after.input == "README.md" && !after.justify && after.width == 30, "input: options after the file");

    const auto dashed = resolve(kitty({"--", "--plain"}));
    check(dashed.input == "--plain" && dashed.mode == Mode::kitty, "input: a file named like an option after --");
}

void test_cell_size()
{
    const auto settings = resolve(kitty());
    check(settings.cell_width == 10 && settings.cell_height == 20, "cell: the size of the window over its cells");
    const auto none = resolve(other_terminal());
    check(none.cell_width == 0 && none.cell_height == 0, "cell: 0 when the terminal gives no pixels");
    check(resolve(pipe()).cell_width == 0, "cell: 0 when standard output is not a terminal");

    Environment uneven = kitty();
    uneven.window = mdview::Window{120, 30, 1925, 1001};
    const auto rounded = resolve(uneven);
    check(rounded.cell_width == 16 && rounded.cell_height == 33,
          "cell: rounded down when the window has pixels left over");

    Environment half = kitty();
    half.window = mdview::Window{100, 40, 1000, 0};
    check(resolve(half).cell_width == 0 && resolve(half).cell_height == 0,
          "cell: 0 when the terminal gives only its width in pixels");

    Environment plain = kitty({"--plain"});
    check(resolve(plain).cell_width == 10, "cell: the size also with --plain, which shows no images");
}

/** @brief A bad call: exit status 2, the reason and the usage line, for standard error. */
void check_bad(const std::vector<std::string>& args, const std::string& reason)
{
    std::string what = "bad call:";
    for (const auto& arg : args) {
        what += " " + arg;
    }
    const auto settings = mdview::resolve_settings(kitty(args));
    check(!settings.has_value(), what + ": is refused");
    if (!settings.has_value()) {
        check(settings.error().status == 2, what + ": exit status 2");
        check(contains(settings.error().message, reason), what + ": says " + reason);
        check(contains(settings.error().message, "usage: hd-mdview"), what + ": shows the usage");
    }
}

void test_errors()
{
    check_bad({"--bogus"}, "unknown option: --bogus");
    check_bad({"-x"}, "unknown option: -x");
    check_bad({"--width"}, "--width needs a number");
    check_bad({"--width", "abc"}, "--width needs a number");
    check_bad({"--width", "0"}, "--width needs a number");
    check_bad({"--width", "-5"}, "--width needs a number");
    check_bad({"--width", "12x"}, "--width needs a number");
    check_bad({"--width", "100000"}, "--width needs a number");
    check_bad({"--width="}, "--width needs a number");
    check_bad({"--ragged=yes"}, "unknown option");
    check_bad({"a.md", "b.md"}, "more than one file: b.md");
    check_bad({"-", "b.md"}, "more than one file");

    const auto help = mdview::resolve_settings(kitty({"--help"}));
    check(!help.has_value() && help.error().status == 0, "--help: exit status 0");
    check(!help.has_value() && contains(help.error().message, "usage: hd-mdview"), "--help: the usage");
    const auto h = mdview::resolve_settings(kitty({"-h"}));
    check(!h.has_value() && h.error().status == 0, "-h: exit status 0");
}

} // namespace

int main()
{
    test_mode();
    test_styles();
    test_width();
    test_justify();
    test_input();
    test_cell_size();
    test_errors();
    if (failures > 0) {
        std::printf("test_mdview_settings: %d checks failed\n", failures);
        return 1;
    }
    std::printf("test_mdview_settings: all checks passed\n");
    return 0;
}
