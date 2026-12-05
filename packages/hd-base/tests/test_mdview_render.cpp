// The tests of the renderer of hd-mdview, through its seam render(text,
// settings): each fixture tests/mdview/<name>.md is rendered with fixed
// settings and compared byte for byte with tests/mdview/<name>.<variant>.out.
// Next to them, checks of properties that matter on their own: no line is
// wider than the width, a justified line fills the width exactly, the output
// has no blank line at its start or end, and text mode and NO_COLOR write no
// escape at all.
//
// make test in the package directory compiles and runs it, in that
// directory; it prints a line for every check that fails and exits with 1
// when one did. With MDVIEW_WRITE_FIXTURES=1 in the environment it writes
// the .out files instead of comparing them, to be read through before they
// are committed.

#include "render.hpp"
#include "settings.hpp"
#include "text.hpp"

#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <string>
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

const std::string fixtures = "tests/mdview/";

std::string read_file(const std::string& path)
{
    std::ifstream file(path, std::ios::binary);
    if (!file) {
        check(false, "cannot read " + path);
        return "";
    }
    std::ostringstream text;
    text << file.rdbuf();
    return text.str();
}

mdview::Settings settings(mdview::Mode mode, int width, bool justify = true, bool styled = false)
{
    mdview::Settings s;
    s.mode = mode;
    s.width = width;
    s.justify = justify;
    s.styled = styled;
    return s;
}

mdview::Settings text_mode(int width, bool justify = true)
{
    return settings(mdview::Mode::text, width, justify, false);
}

/** @brief The lines of the output, without their line ends. */
std::vector<std::string> lines_of(const std::string& out)
{
    std::vector<std::string> lines;
    std::size_t pos = 0;
    while (pos < out.size()) {
        std::size_t end = out.find('\n', pos);
        if (end == std::string::npos) {
            end = out.size();
        }
        lines.push_back(out.substr(pos, end - pos));
        pos = end + 1;
    }
    return lines;
}

/** @brief The cells a line takes, without its escape sequences. */
int visible_width(const std::string& line)
{
    std::string text;
    for (std::size_t i = 0; i < line.size(); i++) {
        if (line[i] == '\x1b' && i + 1 < line.size() && line[i + 1] == '[') {
            i += 2;
            while (i < line.size() && !(line[i] >= '@' && line[i] <= '~')) {
                i++;
            }
        } else {
            text.push_back(line[i]);
        }
    }
    const mdview::WidthLocale locale;
    return mdview::text_width(text);
}

struct Fixture {
    std::string name;
    std::string variant;
    mdview::Settings settings;
};

void test_fixtures()
{
    const bool write = std::getenv("MDVIEW_WRITE_FIXTURES") != nullptr;
    const std::vector<Fixture> list = {
        {"paragraphs", "justified", text_mode(40)},
        {"paragraphs", "ragged", text_mode(40, false)},
        {"paragraphs", "plain", settings(mdview::Mode::plain, 40, true, true)},
        {"paragraphs", "narrow", text_mode(12)},
        {"long-words", "justified", text_mode(20)},
        {"wide", "justified", text_mode(30)},
        {"wide", "ragged", text_mode(30, false)},
        {"front-matter", "text", text_mode(40)},
        {"front-matter-unclosed", "text", text_mode(40)},
        {"blocks", "text", text_mode(40)},
    };
    for (const Fixture& fixture : list) {
        const std::string out = mdview::render(read_file(fixtures + fixture.name + ".md"), fixture.settings);
        const std::string expected_path = fixtures + fixture.name + "." + fixture.variant + ".out";
        if (write) {
            std::ofstream(expected_path, std::ios::binary) << out;
            std::printf("wrote %s\n", expected_path.c_str());
        } else {
            check(out == read_file(expected_path), "fixture " + expected_path + " differs");
        }
    }
}

/** @brief Every fixture fits every width, in every mode. */
void test_width()
{
    const std::vector<std::string> names = {"paragraphs", "long-words", "wide", "front-matter",
                                            "front-matter-unclosed", "blocks"};
    for (const std::string& name : names) {
        const std::string markdown = read_file(fixtures + name + ".md");
        for (int width = 2; width <= 80; width++) {
            for (const bool justify : {true, false}) {
                const auto s = settings(mdview::Mode::plain, width, justify, true);
                for (const std::string& line : lines_of(mdview::render(markdown, s))) {
                    if (visible_width(line) > width) {
                        check(false, name + ": a line wider than " + std::to_string(width) + ": " + line);
                    }
                }
            }
        }
    }
}

/** @brief In a justified paragraph every line but the last fills the width. */
void test_justified()
{
    const std::string markdown = read_file(fixtures + "paragraphs.md");
    for (const int width : {20, 33, 40, 57, 72}) {
        const auto lines = lines_of(mdview::render(markdown, text_mode(width)));
        for (std::size_t i = 0; i + 1 < lines.size(); i++) {
            if (!lines[i].empty() && !lines[i + 1].empty()) {
                check(visible_width(lines[i]) == width,
                      "justified at " + std::to_string(width) + ": a line that does not fill it: " + lines[i]);
            }
        }
        // The last line of each paragraph is ragged: single spaces only.
        for (std::size_t i = 0; i < lines.size(); i++) {
            const bool last = i + 1 == lines.size() || lines[i + 1].empty();
            if (last && !lines[i].empty()) {
                check(lines[i].find("  ") == std::string::npos,
                      "justified at " + std::to_string(width) + ": a last line with wide gaps: " + lines[i]);
            }
        }
    }
    const auto ragged = mdview::render(markdown, text_mode(40, false));
    check(ragged.find("  ") == std::string::npos, "ragged: no wide gaps");
}

/** @brief Blank lines only between blocks, one at a time. */
void test_blank_lines()
{
    const std::vector<std::string> names = {"paragraphs", "long-words", "wide", "front-matter", "blocks"};
    for (const std::string& name : names) {
        const std::string out = mdview::render(read_file(fixtures + name + ".md"), text_mode(40));
        check(!out.empty() && out.front() != '\n', name + ": no blank line at the start");
        check(out.ends_with("\n") && !out.ends_with("\n\n"), name + ": no blank line at the end");
        check(out.find("\n\n\n") == std::string::npos, name + ": at most one blank line between blocks");
    }
    check(mdview::render("", text_mode(40)).empty(), "an empty document renders to nothing");
    check(mdview::render("\n\n   \n", text_mode(40)).empty(), "a blank document renders to nothing");
}

/** @brief No escape in text mode, nor without styles; a reset at the end of every row with styles. */
void test_escapes()
{
    const std::string markdown = read_file(fixtures + "blocks.md");
    check(mdview::render(markdown, text_mode(40)).find('\x1b') == std::string::npos, "text mode: no escapes");
    for (const auto mode : {mdview::Mode::plain, mdview::Mode::kitty}) {
        check(mdview::render(markdown, settings(mode, 40, true, false)).find('\x1b') == std::string::npos,
              "NO_COLOR: no escapes");
        for (const std::string& line : lines_of(mdview::render(markdown, settings(mode, 40, true, true)))) {
            check(line.ends_with("\x1b[0m"), "styled: every row ends in a reset");
        }
    }
    // An escape in the markdown never reaches the terminal.
    const std::string out = mdview::render("a \x1b]0;title\x07 b \x1b[31m c \xc2\x9b d", text_mode(40));
    check(out == "a ]0;title b [31m c d\n", "control characters are taken out: " + out);
}

void test_front_matter()
{
    check(mdview::render("---\na: b\n...\nText\n", text_mode(40)) == "Text\n", "front matter ends with ...");
    check(mdview::render("---\r\na: b\r\n---\r\nText\r\n", text_mode(40)) == "Text\n", "front matter with CRLF");
    check(mdview::render("Text\n\n---\na: b\n---\n", text_mode(40)) == "Text\n\na: b\n",
          "--- later in the file is no front matter");
}

void test_inline_text()
{
    check(mdview::render("a &amp; &lt;b&gt; &#65; &#x42; &copy; &bogus;", text_mode(40)) ==
              "a & <b> A B © &bogus;\n",
          "entities are decoded");
    check(mdview::render("exit <code> and <name>", text_mode(40)) == "exit <code> and <name>\n",
          "inline HTML stays as text");
    check(mdview::render("a <!-- a\nhidden note --> b", text_mode(40)) == "a b\n", "an HTML comment is left out");
    check(mdview::render("one two\\\nthree four five", text_mode(12)) == "one two\nthree   four\nfive\n",
          "a hard break ends a line that is not justified");
    check(mdview::render("Tabs\tare\tspaces", text_mode(40)) == "Tabs are spaces\n", "tabs are spaces");
}

} // namespace

int main()
{
    test_fixtures();
    test_width();
    test_justified();
    test_blank_lines();
    test_escapes();
    test_front_matter();
    test_inline_text();
    if (failures > 0) {
        std::printf("test_mdview_render: %d checks failed\n", failures);
        return 1;
    }
    std::printf("test_mdview_render: all checks passed\n");
    return 0;
}
