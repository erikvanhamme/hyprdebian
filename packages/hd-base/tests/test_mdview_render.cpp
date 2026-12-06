// The tests of the renderer of hd-mdview, through its seam render(text,
// settings): each fixture tests/mdview/<name>.md is rendered with fixed
// settings and compared byte for byte with tests/mdview/<name>.<variant>.out.
// Next to them, checks of properties that matter on their own: no line is
// wider than the width, also with the scaled headings of kitty mode, a
// justified line fills the width exactly, the output has no blank line at its
// start or end, text mode writes no escape at all and NO_COLOR no style, and
// every chunk of a scaled H3 carries the width that holds it, the
// inline styles have their SGR, use no background colour and do not change
// the layout, and images go to kitty as the paths of PNG files, scaled down
// to the width with their rows reserved, or are a placeholder.
//
// make test in the package directory compiles and runs it, in that
// directory; it prints a line for every check that fails and exits with 1
// when one did. With MDVIEW_WRITE_FIXTURES=1 in the environment it writes
// the .out files instead of comparing them, to be read through before they
// are committed.

#include "render.hpp"
#include "settings.hpp"
#include "text.hpp"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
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

/** @brief A mode with cells of 10x20 pixels and the images in the fixtures; kitty mode by default. */
mdview::Settings with_images(int width, bool styled = true, mdview::Mode mode = mdview::Mode::kitty)
{
    mdview::Settings s = settings(mode, width, true, styled);
    s.cell_width = 10;
    s.cell_height = 20;
    s.image_dir = "tests/mdview";
    return s;
}

/** @brief A text a number of times over. */
std::string repeat(const std::string& text, int times)
{
    std::string out;
    for (int i = 0; i < times; i++) {
        out += text;
    }
    return out;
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

/** @brief An OSC 66 sequence of the text sizing protocol: its metadata and its text. */
struct Scaled {
    int scale = 1;
    int numerator = 0;
    int denominator = 0;
    int width = 0;
    std::string metadata;
    std::string text;
};

/** @brief Reads the value of a key of OSC 66 metadata, 0 when it is not there. */
int metadata_value(const std::string& metadata, const std::string& key)
{
    std::size_t pos = 0;
    while (pos <= metadata.size()) {
        std::size_t end = metadata.find(':', pos);
        if (end == std::string::npos) {
            end = metadata.size();
        }
        const std::string item = metadata.substr(pos, end - pos);
        if (item.starts_with(key + "=")) {
            return std::atoi(item.c_str() + key.size() + 1);
        }
        pos = end + 1;
    }
    return 0;
}

/** @brief The OSC 66 sequences of an output, in order. */
std::vector<Scaled> scaled_of(const std::string& out)
{
    std::vector<Scaled> list;
    const std::string start = "\x1b]66;";
    std::size_t pos = 0;
    while ((pos = out.find(start, pos)) != std::string::npos) {
        const std::size_t meta = pos + start.size();
        const std::size_t semicolon = out.find(';', meta);
        const std::size_t end = out.find("\x1b\\", meta);
        if (semicolon == std::string::npos || end == std::string::npos || semicolon > end) {
            check(false, "a malformed OSC 66 sequence");
            break;
        }
        Scaled scaled;
        scaled.metadata = out.substr(meta, semicolon - meta);
        scaled.text = out.substr(semicolon + 1, end - semicolon - 1);
        scaled.scale = metadata_value(scaled.metadata, "s");
        scaled.numerator = metadata_value(scaled.metadata, "n");
        scaled.denominator = metadata_value(scaled.metadata, "d");
        scaled.width = metadata_value(scaled.metadata, "w");
        list.push_back(scaled);
        pos = end + 2;
    }
    return list;
}

/**
 * @brief The cells a line takes, without its escape sequences; the text of
 *        an OSC 66 sequence takes its width times its scale, or the cells of
 *        its characters times its scale without a width; an image takes
 *        none, as it does not move the cursor.
 */
int visible_width(const std::string& line)
{
    const mdview::WidthLocale locale;
    std::string text;
    int cells = 0;
    for (std::size_t i = 0; i < line.size(); i++) {
        if (line.compare(i, 5, "\x1b]66;") == 0) {
            const std::size_t end = line.find("\x1b\\", i);
            const auto scaled = scaled_of(line.substr(i, end + 2 - i));
            if (!scaled.empty()) {
                const Scaled& s = scaled.front();
                cells += s.width > 0 ? s.scale * s.width : s.scale * mdview::text_width(s.text);
            }
            i = end + 1;
        } else if (line.compare(i, 3, "\x1b_G") == 0) {
            i = line.find("\x1b\\", i) + 1;
        } else if (line[i] == '\x1b' && i + 1 < line.size() && line[i + 1] == '[') {
            i += 2;
            while (i < line.size() && !(line[i] >= '@' && line[i] <= '~')) {
                i++;
            }
        } else {
            text.push_back(line[i]);
        }
    }
    return cells + mdview::text_width(text);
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
        {"headings", "kitty", settings(mdview::Mode::kitty, 40, true, true)},
        {"headings", "kitty-nocolor", settings(mdview::Mode::kitty, 40, true, false)},
        {"headings", "plain", settings(mdview::Mode::plain, 40, true, true)},
        {"headings", "text", text_mode(40)},
        {"inline", "plain", settings(mdview::Mode::plain, 40, true, true)},
        {"inline", "nocolor", settings(mdview::Mode::plain, 40, true, false)},
        {"inline", "text", text_mode(40)},
        {"lists", "plain", settings(mdview::Mode::plain, 40, true, true)},
        {"lists", "text", text_mode(40)},
        {"lists", "narrow", text_mode(16)},
        {"quotes", "plain", settings(mdview::Mode::plain, 40, true, true)},
        {"quotes", "text", text_mode(40)},
        {"quotes", "kitty", settings(mdview::Mode::kitty, 40, true, true)},
        {"code", "plain", settings(mdview::Mode::plain, 40, true, true)},
        {"code", "text", text_mode(40)},
        {"code", "narrow", text_mode(16)},
        {"tables", "plain", settings(mdview::Mode::plain, 60, true, true)},
        {"tables", "text", text_mode(60)},
        {"tables", "narrow", text_mode(30)},
        {"tables", "wide", text_mode(160)},
        {"images", "kitty", with_images(30)},
        {"images", "plain", with_images(30, true, mdview::Mode::plain)},
        {"images", "text", text_mode(30)},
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
                                            "front-matter-unclosed", "blocks", "headings", "inline",
                                            "lists", "quotes", "code", "tables"};
    for (const std::string& name : names) {
        const std::string markdown = read_file(fixtures + name + ".md");
        for (int width = 2; width <= 80; width++) {
            for (const auto mode : {mdview::Mode::plain, mdview::Mode::kitty}) {
                for (const bool justify : {true, false}) {
                    const auto s = settings(mode, width, justify, true);
                    for (const std::string& line : lines_of(mdview::render(markdown, s))) {
                        if (visible_width(line) > width) {
                            check(false, name + ": a line wider than " + std::to_string(width) + ": " + line);
                        }
                    }
                }
            }
        }
    }
}

/** @brief The headings of kitty mode: their OSC 66 metadata, the width of every chunk and the rows they take. */
void test_scaled_headings()
{
    const mdview::WidthLocale locale;
    const std::string markdown = read_file(fixtures + "headings.md");
    for (int width = 1; width <= 80; width++) {
        const std::string out = mdview::render(markdown, settings(mdview::Mode::kitty, width, true, true));
        const std::string at = " at " + std::to_string(width);
        for (const Scaled& s : scaled_of(out)) {
            const bool h1 = s.metadata == "s=3";
            const bool h2 = s.metadata == "s=2";
            const bool h3 = s.metadata.starts_with("s=3:n=1:d=2:w=");
            check(h1 || h2 || h3, "OSC 66 metadata" + at + ": " + s.metadata);
            if (h3) {
                const int columns = mdview::text_width(s.text);
                const int fits = (columns * s.numerator + s.denominator - 1) / s.denominator;
                check(columns <= s.denominator, "a chunk of at most d columns" + at + ": " + s.text);
                check(s.width == fits, "a chunk with the w that fits it" + at + ": " + s.metadata + ";" + s.text);
            }
        }
        // A row with a scaled heading is followed by the empty rows that it takes as well: 2 at
        // scale 3, 1 at scale 2.
        const auto lines = lines_of(out);
        for (std::size_t i = 0; i < lines.size(); i++) {
            const auto scaled = scaled_of(lines[i]);
            if (!scaled.empty()) {
                const int scale = scaled.front().scale;
                for (int row = 1; row < scale; row++) {
                    check(i + row < lines.size() && lines[i + row] == "\x1b[0m",
                          "the empty rows under a scaled heading" + at);
                }
            }
        }
    }
    // A full chunk of H3 holds 2 columns in 1 cell of scale 3; a last chunk of 1 column gets w=1 too.
    const auto h3 = scaled_of(mdview::render("### abcde", settings(mdview::Mode::kitty, 80, true, true)));
    check(h3.size() == 3 && h3[0].text == "ab" && h3[0].width == 1 && h3[1].text == "cd" && h3[1].width == 1 &&
              h3[2].text == "e" && h3[2].width == 1,
          "H3 in chunks of 2 with w=1, the last of 1 with w=1");
    check(mdview::render("# Title", settings(mdview::Mode::kitty, 80, true, true)) ==
              "\x1b[0;1;95m\x1b]66;s=3;Title\x1b\\\x1b[0m\n\x1b[0m\n\x1b[0m\n",
          "H1 as one OSC 66 sequence with s=3, in its style, and 2 empty rows under it");
    check(mdview::render("## Title", settings(mdview::Mode::kitty, 80, true, true)) ==
              "\x1b[0;1;94m\x1b]66;s=2;Title\x1b\\\x1b[0m\n\x1b[0m\n",
          "H2 as one OSC 66 sequence with s=2, in its style, and an empty row under it");
    // H1 at 3 takes 3 cells a character: 10 characters at a width of 30, 11 do not fit.
    check(mdview::render("# abcdefghij klmno", settings(mdview::Mode::kitty, 30, true, false)) ==
              "\x1b]66;s=3;abcdefghij\x1b\\\n\n\n\x1b]66;s=3;klmno\x1b\\\n\n\n",
          "a long H1 wraps at a third of the width");
    // H2 at 2: 10 characters at a width of 20.
    check(mdview::render("## abcdefghij klmno", settings(mdview::Mode::kitty, 20, true, false)) ==
              "\x1b]66;s=2;abcdefghij\x1b\\\n\n\x1b]66;s=2;klmno\x1b\\\n\n",
          "a long H2 wraps at half the width");
    // H3 at 1.5: 10 characters in 5 chunks of 3 cells at a width of 15.
    check(mdview::render("### abcdefghij klmno", settings(mdview::Mode::kitty, 15, true, false)) ==
              "\x1b]66;s=3:n=1:d=2:w=1;ab\x1b\\\x1b]66;s=3:n=1:d=2:w=1;cd\x1b\\\x1b]66;s=3:n=1:d=2:w=1;ef\x1b\\"
              "\x1b]66;s=3:n=1:d=2:w=1;gh\x1b\\\x1b]66;s=3:n=1:d=2:w=1;ij\x1b\\\n\n\n"
              "\x1b]66;s=3:n=1:d=2:w=1;kl\x1b\\\x1b]66;s=3:n=1:d=2:w=1;mn\x1b\\\x1b]66;s=3:n=1:d=2:w=1;o\x1b\\\n\n\n",
          "a long H3 wraps at two thirds of the width");
    // Too narrow for a wide character at scale 3: the normal size.
    check(mdview::render("# 中", settings(mdview::Mode::kitty, 5, true, false)) == "中\n",
          "a heading that does not fit at its scale has the normal size");
}

/** @brief ATX and setext headings render the same, and every heading has a blank row before and after it. */
void test_headings()
{
    for (const auto mode : {mdview::Mode::kitty, mdview::Mode::plain, mdview::Mode::text}) {
        const auto s = settings(mode, 40, true, mode != mdview::Mode::text);
        check(mdview::render("Title\n=====\n", s) == mdview::render("# Title\n", s), "setext H1 as ATX");
        check(mdview::render("Section\n-------\n", s) == mdview::render("## Section\n", s), "setext H2 as ATX");
    }
    for (int level = 1; level <= 6; level++) {
        const std::string hashes(static_cast<std::size_t>(level), '#');
        const std::string out = mdview::render("Before.\n" + hashes + " Heading\nAfter.\n", text_mode(40));
        std::string expected = "Before.\n\nHeading\n";
        if (level == 1) {
            expected += repeat("═", 40) + "\n";
        } else if (level == 2) {
            expected += repeat("─", 40) + "\n";
        }
        expected += "\nAfter.\n";
        check(out == expected, "H" + std::to_string(level) + " in text mode, a blank row around it: " + out);
    }
    // Each level in a colour of its own, bold, in kitty and plain mode alike.
    const std::vector<std::string> colours = {"95", "94", "96", "92", "33", "35"};
    for (const auto mode : {mdview::Mode::kitty, mdview::Mode::plain}) {
        for (int level = 1; level <= 6; level++) {
            const std::string hashes(static_cast<std::size_t>(level), '#');
            const std::string out = mdview::render(hashes + " Heading\n", settings(mode, 40, true, true));
            check(out.starts_with("\x1b[0;1;" + colours[static_cast<std::size_t>(level - 1)] + "m"),
                  "H" + std::to_string(level) + " bold in its colour: " + out);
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
    const std::vector<std::string> names = {"paragraphs", "long-words", "wide", "front-matter", "blocks",
                                            "headings", "inline", "lists", "quotes", "code", "tables"};
    for (const std::string& name : names) {
        const std::string out = mdview::render(read_file(fixtures + name + ".md"), text_mode(40));
        check(!out.empty() && out.front() != '\n', name + ": no blank line at the start");
        check(out.ends_with("\n") && !out.ends_with("\n\n"), name + ": no blank line at the end");
        check(out.find("\n\n\n") == std::string::npos, name + ": at most one blank line between blocks");
    }
    check(mdview::render("", text_mode(40)).empty(), "an empty document renders to nothing");
    check(mdview::render("\n\n   \n", text_mode(40)).empty(), "a blank document renders to nothing");
}

/**
 * @brief No escape in text mode, nor in plain mode without styles; only the
 *        OSC 66 of the headings in kitty mode without styles; a reset at the
 *        end of every row with styles.
 */
void test_escapes()
{
    const std::string markdown = read_file(fixtures + "blocks.md");
    check(mdview::render(markdown, text_mode(40)).find('\x1b') == std::string::npos, "text mode: no escapes");
    check(mdview::render(markdown, settings(mdview::Mode::plain, 40, true, false)).find('\x1b') == std::string::npos,
          "NO_COLOR in plain mode: no escapes");
    const std::string kitty = mdview::render(markdown, settings(mdview::Mode::kitty, 40, true, false));
    check(kitty.find("\x1b[") == std::string::npos, "NO_COLOR in kitty mode: no SGR");
    check(kitty.find("\x1b]66;") != std::string::npos, "NO_COLOR in kitty mode: the headings keep their size");
    for (const auto mode : {mdview::Mode::plain, mdview::Mode::kitty}) {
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
    check(mdview::render("Text\n\n---\na: b\n---\n", text_mode(40)) == "Text\n\n" + repeat("─", 40) + "\n\na: b\n" + repeat("─", 40) + "\n",
          "--- later in the file is no front matter: a rule, and a setext heading");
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

/** @brief The text of an output without its SGR sequences. */
std::string without_sgr(const std::string& out)
{
    std::string text;
    for (std::size_t i = 0; i < out.size(); i++) {
        if (out[i] == '\x1b' && i + 1 < out.size() && out[i + 1] == '[') {
            i += 2;
            while (i < out.size() && !(out[i] >= '@' && out[i] <= '~')) {
                i++;
            }
        } else {
            text.push_back(out[i]);
        }
    }
    return text;
}

/** @brief The parameters of the SGR sequences of an output. */
std::vector<int> sgr_parameters(const std::string& out)
{
    std::vector<int> list;
    std::size_t pos = 0;
    while ((pos = out.find("\x1b[", pos)) != std::string::npos) {
        pos += 2;
        const std::size_t end = out.find('m', pos);
        if (end == std::string::npos) {
            check(false, "an SGR sequence without its end");
            break;
        }
        std::size_t start = pos;
        while (start <= end) {
            std::size_t next = out.find_first_of(";m", start);
            list.push_back(std::atoi(out.substr(start, next - start).c_str()));
            start = next + 1;
        }
        pos = end + 1;
    }
    return list;
}

/** @brief Bold, italic, strikethrough, inline code and links, each in its SGR. */
void test_inline_styles()
{
    const auto plain = settings(mdview::Mode::plain, 40, true, true);
    const auto styled = [&](const std::string& markdown) { return mdview::render(markdown, plain); };
    check(styled("**a**") == "\x1b[0;1ma\x1b[0m\n", "bold is SGR 1");
    check(styled("*a*") == "\x1b[0;3ma\x1b[0m\n", "italic is SGR 3");
    check(styled("~~a~~") == "\x1b[0;9ma\x1b[0m\n", "strikethrough is SGR 9");
    check(styled("***a***") == "\x1b[0;1;3ma\x1b[0m\n", "bold italic combines 1 and 3");
    check(styled("~~**a**~~") == "\x1b[0;1;9ma\x1b[0m\n", "struck bold combines 1 and 9");
    check(styled("x `a b` y") == "x \x1b[0;93ma b\x1b[0m y\x1b[0m\n", "inline code in bright yellow");
    check(styled("[a b](https://example.org/u)") == "\x1b[0;4;34ma b\x1b[0m\n",
          "link text underlined in blue, over its spaces, without the URL");
    check(styled("[`a`](u)") == "\x1b[0;4;34ma\x1b[0m\n", "code in a link has the style of the link");
    check(styled("<https://example.org/a>") == "\x1b[0;4;34mhttps://example.org/a\x1b[0m\n",
          "an autolink shows its URL as a link");
    check(styled("see https://example.org/b") == "see \x1b[0;4;34mhttps://example.org/b\x1b[0m\n",
          "a bare URL is an autolink");
    check(styled("**a** b") == "\x1b[0;1ma\x1b[0m b\x1b[0m\n", "the space after a style is plain");

    // Inline code is broken only when it is longer than the line, and then at the width.
    check(mdview::render("aaaa `b c d` e", text_mode(8)) == "aaaa\nb c d e\n", "inline code is not broken");
    check(mdview::render("`abc def ghi`", text_mode(5)) == "abc d\nef gh\ni\n",
          "inline code longer than the line is broken at the width");
    check(mdview::render("one two `three four`", text_mode(16, false)) == "one two\nthree four\n",
          "inline code at the end of a line goes to the next one whole");

    // HTML: inline HTML literally, HTML blocks and comments not at all.
    check(mdview::render("<div>\nhidden\n</div>\n\nshown", text_mode(40)) == "shown\n", "an HTML block is left out");
    check(mdview::render("<!-- a\nnote -->\n\nshown", text_mode(40)) == "shown\n",
          "an HTML comment on its own is left out");
    check(mdview::render("a <b>raw</b> c", text_mode(40)) == "a <b>raw</b> c\n", "inline HTML is printed literally");

    // No URL, no OSC 8, no background colour; with NO_COLOR and in text mode the same layout without escapes.
    const std::string markdown = read_file(fixtures + "inline.md");
    for (const int width : {12, 25, 40, 61}) {
        const std::string at = " at " + std::to_string(width);
        const std::string out = mdview::render(markdown, settings(mdview::Mode::plain, width, true, true));
        const std::string text = mdview::render(markdown, text_mode(width));
        check(out.find("\x1b]8;") == std::string::npos, "no OSC 8" + at);
        check(text.find("example.org/docs") == std::string::npos, "no URL of a link" + at);
        check(without_sgr(out) == text, "styles do not change the layout" + at);
        check(mdview::render(markdown, settings(mdview::Mode::plain, width, true, false)) == text,
              "NO_COLOR: the layout of text mode" + at);
        for (const int p : sgr_parameters(out)) {
            const bool allowed = p == 0 || p == 1 || p == 3 || p == 4 || p == 9 || (p >= 30 && p <= 37) ||
                                 (p >= 90 && p <= 97);
            check(allowed, "only foreground colours of the palette" + at + ": SGR " + std::to_string(p));
        }
        const auto lines = lines_of(out);
        for (std::size_t i = 0; i + 1 < lines.size(); i++) {
            const std::string plain_line = without_sgr(lines[i]);
            const std::string plain_next = without_sgr(lines[i + 1]);
            const mdview::WidthLocale locale;
            if (!plain_line.empty() && !plain_next.empty() && plain_line.find(' ') != std::string::npos &&
                mdview::text_width(plain_line) < width) {
                check(false, "a styled justified line that does not fill the width" + at + ": " + plain_line);
            }
        }
    }
}

/** @brief Lists, block quotes and thematic breaks. */
void test_blocks()
{
    const auto text = [](const std::string& markdown, int width = 40) {
        return mdview::render(markdown, text_mode(width));
    };
    check(text("- a\n  - b\n    - c\n      - d") == "• a\n  ◦ b\n    ▪ c\n      • d\n",
          "bullets by level, repeating after the third, 2 columns a level");
    check(text("9. a\n10. b") == " 9. a\n10. b\n", "numbers right-aligned to the widest");
    check(text("3) a\n4) b") == "3) a\n4) b\n", "the start number and the delimiter of the source");
    check(text("1. a\n   - b") == "1. a\n   ◦ b\n", "a nested list under the text of a numbered item, at the next level");
    check(text("- aaa bbb ccc", 9) == "• aaa bbb\n  ccc\n", "wrapped lines hang under the text of the item");
    check(text("- one two three four five six", 12) == "• one two\n  three four\n  five six\n",
          "list items are ragged");
    check(text("- a\n- b") == "• a\n• b\n", "a tight list has no blank lines");
    check(text("- a\n\n- b") == "• a\n\n• b\n", "a loose list has a blank line between its items");
    check(text("- [ ] a\n- [x] b\n- c") == "☐ a\n☑ b\n• c\n", "task items have a box in place of the bullet");
    check(text("1. [x] a") == "1. ☑ a\n", "a numbered task item has its box after the number");
    check(text("- a\n-\n- b") == "• a\n•\n• b\n", "an empty item shows its bullet");
    check(text("- a", 3) == "a\n", "too narrow for the bullet and the text: no bullet");
    check(text("> a\n>\n> > b") == "▌ a\n▌\n▌ ▌ b\n", "a bar a level of quotes, also on blank lines");
    check(text("> one two three four five six", 12) == "▌ one two\n▌ three four\n▌ five six\n",
          "quotes are ragged in the width left");
    check(text("> - a\n>   b c", 6) == "▌ • a\n▌   b\n▌   c\n", "a list in a quote");
    check(text("---", 10) == repeat("─", 10) + "\n", "a rule is as wide as the width");
    check(text("> ---", 10) == "▌ " + repeat("─", 8) + "\n", "a rule in a quote is as wide as the width left");

    const auto plain = settings(mdview::Mode::plain, 10, true, true);
    check(mdview::render("> a", plain) == "\x1b[0;90m▌ \x1b[0ma\x1b[0m\n", "the bar of a quote in colour 8");
    check(mdview::render("***", plain) == "\x1b[0;90m" + repeat("─", 10) + "\x1b[0m\n", "a rule in colour 8");
    check(mdview::render("> # T", settings(mdview::Mode::kitty, 40, true, true)) ==
              "\x1b[0;90m▌ \x1b[0;1;95m\x1b]66;s=3;T\x1b\\\x1b[0m\n\x1b[0;90m▌\x1b[0m\n\x1b[0;90m▌\x1b[0m\n",
          "a scaled heading in a quote, with the bar on the rows it takes as well");
    check(mdview::render("- # T", settings(mdview::Mode::kitty, 40, true, false)) == "• \x1b]66;s=3;T\x1b\\\n\n\n",
          "a scaled heading in a list item leaves the rows it takes empty");
}

/** @brief Code blocks: gutter, indent, tabs, long lines and blank lines. */
void test_code()
{
    const auto text = [](const std::string& markdown, int width = 40) {
        return mdview::render(markdown, text_mode(width));
    };
    check(text("```\na  b\n  c\n```") == "  │ a  b\n  │   c\n", "code behind the gutter, indented, not reflowed");
    check(text("    a\n    b") == "  │ a\n  │ b\n", "an indented code block");
    check(text("```\nthe quick brown fox\n```", 12) == "  │ the quic\n  │ ↪k brown\n  │ ↪ fox\n",
          "a long line goes on behind ↪");
    check(text("```\na\tb\n\tc\nabcd\te\n```") == "  │ a   b\n  │     c\n  │ abcd    e\n",
          "tabs expand to stops of 4 columns");
    check(text("```\na\n\n\nb\n```") == "  │ a\n  │\n  │\n  │ b\n", "blank lines keep the gutter");
    check(text("```\n日本語\n```", 9) == "  │ 日本\n  │ ↪語\n", "a wide character that does not fit goes on");
    check(text("- a\n\n  ```\n  x\n  ```") == "• a\n\n    │ x\n", "code in a list, under the text of the item");
    check(text("> ```\n> x\n> ```") == "▌   │ x\n", "code in a quote");
    check(text("```\nabc\n```", 5) == "│ abc\n", "narrow: the indent goes first");
    check(text("```\nabc\n```", 3) == "abc\n", "narrower: the gutter goes too");
    check(text("```\n```") == "  │\n", "an empty code block keeps its gutter");

    const auto plain = settings(mdview::Mode::plain, 10, true, true);
    check(mdview::render("```\nabcdefghi\n```", plain) ==
              "\x1b[0;90m  │ \x1b[0mabcdef\x1b[0m\n\x1b[0;90m  │ ↪\x1b[0mghi\x1b[0m\n",
          "the gutter and the mark in colour 8, the code in the normal colour");
    check(mdview::render("```\na  b\n```", settings(mdview::Mode::plain, 40, true, true)).find("a  b") !=
              std::string::npos,
          "code is not justified");
}

/** @brief Tables: borders, header, alignment, widths that fit and widths that shrink. */
void test_tables()
{
    const auto text = [](const std::string& markdown, int width = 40) {
        return mdview::render(markdown, text_mode(width));
    };
    check(text("| a | bb |\n| - | - |\n| ccc | d |") ==
              "┌─────┬────┐\n│ a   │ bb │\n├─────┼────┤\n│ ccc │ d  │\n└─────┴────┘\n",
          "a table that fits: each column as wide as its widest cell, a line under the header");
    check(text("| a | b | c | d |\n| - | :- | :-: | -: |\n| xxxx | xxxx | xxxx | xxxx |").find(
              "│ a    │ b    │  c   │    d │") != std::string::npos,
          "none and left to the left, center in the middle, right to the right");
    check(text("| a | b |\n| - | - |\n| 1 | 2 |\n| 3 | 4 |") ==
              "┌───┬───┐\n│ a │ b │\n├───┼───┤\n│ 1 │ 2 │\n│ 3 │ 4 │\n└───┴───┘\n",
          "no lines between the rows of a table that does not wrap");
    check(text("| a | b |\n| - | - |\n| one two three | x |\n| y | z |", 15) ==
              "┌─────────┬───┐\n│ a       │ b │\n├─────────┼───┤\n│ one two │ x │\n│ three   │   │\n"
              "├─────────┼───┤\n│ y       │ z │\n└─────────┴───┘\n",
          "a table too wide: its cells wrap ragged, with a line between every two rows");
    check(text("| a | b |\n| - | - |\n| aaaaaaaaaaaaaaaaaaaa | bbbbbbbbbb |", 21) ==
              "┌───────────┬───────┐\n│ a         │ b     │\n├───────────┼───────┤\n│ aaaaaaaaa │ bbbbb │\n"
              "│ aaaaaaaaa │ bbbbb │\n│ aa        │       │\n└───────────┴───────┘\n",
          "the columns shrink in proportion: 20 and 10 into 14 as 9.33 and 4.67, rounded down, the column left "
          "over to the largest fraction");
    check(text("| a | b |\n| - | - |\n| 中文字 | x |", 12) ==
              "┌──────┬───┐\n│ a    │ b │\n├──────┼───┤\n│ 中文 │ x │\n│ 字   │   │\n└──────┴───┘\n",
          "wide characters count as two columns, also when a cell wraps");
    check(text("| a | b |\n| - | - |\n| | |") == "┌───┬───┐\n│ a │ b │\n├───┼───┤\n│   │   │\n└───┴───┘\n",
          "empty cells");
    check(text("| a | b |\n| - | - |\n| x y |", 5) == "a b\n\nx y\n",
          "too narrow for the frame: each row as a paragraph");
    const auto plain = settings(mdview::Mode::plain, 40, true, true);
    check(mdview::render("| a |\n| - |\n| b |", plain) ==
              "\x1b[0;90m┌───┐\x1b[0m\n\x1b[0;90m│ \x1b[0;1ma\x1b[0;90m │\x1b[0m\n\x1b[0;90m├───┤\x1b[0m\n"
              "\x1b[0;90m│ \x1b[0mb\x1b[0;90m │\x1b[0m\n\x1b[0;90m└───┘\x1b[0m\n",
          "the lines in colour 8, the header bold");
    check(mdview::render("| a |\n| - |\n| `x` **y** |", plain).find("\x1b[0;93mx\x1b[0m \x1b[0;1my") !=
              std::string::npos,
          "inline styles in cells");
    // Every line of a table is equally wide, whatever the width, also with wide characters.
    const std::string markdown = read_file(fixtures + "tables.md");
    for (int width = 2; width <= 80; width++) {
        const mdview::WidthLocale locale;
        int frame = -1;
        for (const std::string& line : lines_of(mdview::render(markdown, text_mode(width)))) {
            const bool framed = line.starts_with("┌") || line.starts_with("│") || line.starts_with("├") ||
                                line.starts_with("└");
            if (!framed) {
                frame = -1;
                continue;
            }
            if (line.starts_with("┌")) {
                frame = mdview::text_width(line);
            }
            check(mdview::text_width(line) == frame,
                  "at " + std::to_string(width) + ": a line of a table out of line: " + line);
        }
    }
}

/** @brief A command of the graphics protocol of kitty: its keys, its payload decoded, and the rows after it. */
struct Graphics {
    std::string keys;
    std::string path;
    /** @brief The empty rows after the line it is on, which the image covers, and a blank row after it. */
    std::size_t empty_after = 0;
};

std::string base64_decode(const std::string& text)
{
    const std::string digits = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    std::string out;
    unsigned value = 0;
    int bits = 0;
    for (const char c : text) {
        const std::size_t d = digits.find(c);
        if (d == std::string::npos) {
            break;
        }
        value = (value << 6) | static_cast<unsigned>(d);
        bits += 6;
        if (bits >= 8) {
            bits -= 8;
            out.push_back(static_cast<char>((value >> bits) & 0xff));
        }
    }
    return out;
}

/** @brief The commands of the graphics protocol in an output, in order. */
std::vector<Graphics> graphics_of(const std::string& out)
{
    std::vector<Graphics> list;
    const auto lines = lines_of(out);
    for (std::size_t l = 0; l < lines.size(); l++) {
        std::size_t pos = 0;
        while ((pos = lines[l].find("\x1b_G", pos)) != std::string::npos) {
            const std::size_t semicolon = lines[l].find(';', pos);
            const std::size_t end = lines[l].find("\x1b\\", pos);
            if (semicolon == std::string::npos || end == std::string::npos || semicolon > end) {
                check(false, "a malformed graphics command");
                break;
            }
            Graphics g;
            g.keys = lines[l].substr(pos + 3, semicolon - pos - 3);
            g.path = base64_decode(lines[l].substr(semicolon + 1, end - semicolon - 1));
            for (std::size_t k = l + 1; k < lines.size() && without_sgr(lines[k]).empty(); k++) {
                g.empty_after++;
            }
            list.push_back(g);
            pos = end + 2;
        }
    }
    return list;
}

/** @brief Images: shown in kitty mode only, local PNG files only, scaled down to the width, never up. */
void test_images()
{
    const std::string narrow_png = "tests/mdview/narrow.png";
    const std::string narrow_command = "\x1b_Ga=T,t=f,f=100,q=2,C=1;dGVzdHMvbWR2aWV3L25hcnJvdy5wbmc=\x1b\\";
    const auto kitty = [](const std::string& markdown, int width = 40, bool styled = false) {
        return mdview::render(markdown, with_images(width, styled));
    };

    // The narrow image is 40x20 pixels: 4 columns and 1 row of cells of 10x20, never scaled up.
    check(kitty("![a](narrow.png)", 80) == narrow_command + "\n",
          "a narrow image as a file path in base64, at its own size, in one row");
    // The wide image is 400x100 pixels, 40 columns: at a width of 30 scaled to 30 columns, 4 rows of 20.
    const auto wide = graphics_of(kitty("![a](wide.png)\n\nnext", 30));
    check(wide.size() == 1 && wide[0].keys == "a=T,t=f,f=100,q=2,C=1,c=30" && wide[0].path == "tests/mdview/wide.png",
          "a wide image scaled down to the width");
    check(wide.size() == 1 && wide[0].empty_after == 3 + 1, "the 4 rows it takes, then a blank row");
    const auto exact = graphics_of(kitty("![a](wide.png)"));
    check(exact.size() == 1 && exact[0].keys == "a=T,t=f,f=100,q=2,C=1" && exact[0].empty_after == 4,
          "an image as wide as the width is not scaled: 5 rows");
    const auto tiny = graphics_of(kitty("![a](wide.png)", 1));
    check(tiny.size() == 1 && tiny[0].keys.ends_with(",c=1") && tiny[0].empty_after == 0,
          "an image scaled down to a width of 1, in 1 row");

    // Text around an image: the line before it ends, the text after it starts on a new line.
    check(kitty("one ![a](narrow.png) two") == "one\n" + narrow_command + "\ntwo\n",
          "an image in the text gets a row of its own");
    check(kitty("![a](narrow.png)\\\nb") == narrow_command + "\nb\n", "a hard break after an image adds no row");
    check(kitty("- ![a](narrow.png)") == "• " + narrow_command + "\n", "an image in a list after its bullet");
    check(kitty("> ![a](wide.png)", 20).starts_with("▌ \x1b_G") &&
              kitty("> ![a](wide.png)", 20).ends_with("\n▌\n▌\n"),
          "an image in a quote behind its bar, with the bar on the rows it takes as well");
    check(graphics_of(kitty("![a](../mdview/narrow.png)"))[0].path == narrow_png, "a path with .. is normalized");
    check(graphics_of(kitty("![a](%6Earrow.png)"))[0].path == narrow_png, "the %XX escapes of a path are decoded");
    check(graphics_of(kitty("![a](<./narrow.png>)"))[0].path == narrow_png, "a path in angle brackets");
    auto elsewhere = with_images(40);
    elsewhere.image_dir = "/nonexistent";
    const std::string absolute = std::filesystem::current_path().string() + "/" + narrow_png;
    check(graphics_of(mdview::render("![a](" + absolute + ")", elsewhere)).size() == 1,
          "an absolute path is not relative to the image directory");
    check(kitty("![x](narrow.png)", 40, true).starts_with("\x1b_G") &&
              kitty("![x](narrow.png)", 40, false).starts_with("\x1b_G"),
          "images are shown with and without NO_COLOR");

    // What cannot be shown is [image: alt text] in grey.
    const std::string grey = "\x1b[0;90m[image: x]\x1b[0m\n";
    check(kitty("![x](missing.png)", 40, true) == grey, "a missing file");
    check(kitty("![x](not-png.png)", 40, true) == grey, "a file that is not a PNG");
    check(kitty("![x](.)", 40, true) == grey, "a directory");
    check(kitty("![x](https://example.org/narrow.png)", 40, true) == grey, "a remote URL");
    check(kitty("![x](file:narrow.png)", 40, true) == grey, "a URL with the scheme file");
    check(kitty("![x](//example.org/narrow.png)", 40, true) == grey, "a URL without its scheme");
    check(kitty("![x](narrow%00.png)", 40, true) == grey, "a path with a NUL");
    check(kitty("![](missing.png)", 40, true) == "\x1b[0;90m[image]\x1b[0m\n", "no alt text: [image]");
    check(kitty("![the *alt* text](missing.png)") == "[image: the alt text]\n", "alt text without its styles");
    check(mdview::render("![x](narrow.png)", with_images(40, true, mdview::Mode::plain)) == grey,
          "plain mode shows no image");
    check(mdview::render("![x](narrow.png)", text_mode(40)) == "[image: x]\n", "text mode: without the colour");
    check(kitty("![x](missing.png)") == "[image: x]\n", "NO_COLOR: without the colour");
    auto unknown = with_images(40);
    unknown.cell_width = 0;
    unknown.cell_height = 0;
    check(mdview::render("![x](narrow.png)", unknown) == grey, "kitty mode without the size of a cell");
    check(kitty("#### ![x](narrow.png)") == "[image: x]\n", "an image in a heading is not shown");
    check(kitty("| a |\n| - |\n| ![x](narrow.png) |").find("│ [image: x] │") != std::string::npos,
          "an image in a table is not shown");
    check(mdview::render("**a ![x](missing.png) b**", settings(mdview::Mode::plain, 40, true, true)) ==
              "\x1b[0;1ma\x1b[0m \x1b[0;1;90m[image: x]\x1b[0m \x1b[0;1mb\x1b[0m\n",
          "in bold text, a bold grey placeholder");
    check(mdview::render("[![x](missing.png)](https://example.org)", settings(mdview::Mode::plain, 40, true, true)) ==
              "\x1b[0;90m[image: x]\x1b[0m\n",
          "in a link, a grey placeholder without the underline");
    check(mdview::render("a ![b c](missing.png) d", text_mode(9, false)) == "a [image:\nb c] d\n",
          "a placeholder wraps at its spaces");

    // No line wider than the width, and the rows of each image reserved, at every width.
    const std::string markdown = read_file(fixtures + "images.md");
    for (int width = 1; width <= 80; width++) {
        const std::string out = mdview::render(markdown, with_images(width));
        const std::string at = " at " + std::to_string(width);
        for (const std::string& line : lines_of(out)) {
            check(visible_width(line) <= width, "images: a line wider than the width" + at + ": " + line);
        }
        for (const Graphics& g : graphics_of(out)) {
            const bool is_wide = g.path.ends_with("wide.png");
            // In a list or a quote the width left is less; the columns are those of c, or its own.
            const int natural = is_wide ? 40 : 4;
            const std::size_t c = g.keys.find(",c=");
            const int columns = c == std::string::npos ? natural : std::atoi(g.keys.c_str() + c + 3);
            check(columns <= width && (c == std::string::npos || columns < natural),
                  "images: scaled down to the width, never up" + at + ": " + g.keys);
            const int rows = columns == natural ? (is_wide ? 5 : 1)
                                                : (is_wide ? (columns + 7) / 8 : (columns + 3) / 4);
            check(g.empty_after + 1 >= static_cast<std::size_t>(rows), "images: the rows it takes" + at);
        }
    }
}

} // namespace

int main()
{
    test_fixtures();
    test_width();
    test_scaled_headings();
    test_headings();
    test_justified();
    test_blank_lines();
    test_escapes();
    test_front_matter();
    test_inline_text();
    test_inline_styles();
    test_blocks();
    test_code();
    test_tables();
    test_images();
    if (failures > 0) {
        std::printf("test_mdview_render: %d checks failed\n", failures);
        return 1;
    }
    std::printf("test_mdview_render: all checks passed\n");
    return 0;
}
