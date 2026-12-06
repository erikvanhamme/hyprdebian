/**
 * @file layout.cpp
 * @brief The layout of the document, see layout.hpp.
 */
#include "layout.hpp"

#include "text.hpp"

#include <algorithm>
#include <string_view>
#include <utility>

namespace mdview {

namespace {

/** @brief A part of a word in one style. */
struct Piece {
    std::string text;
    Style style;
};

/** @brief A word: what is between two spaces, in one or more styles. */
struct Word {
    std::vector<Piece> pieces;
    int width = 0;

    bool empty() const { return pieces.empty(); }

    void add(char32_t c, const Style& style)
    {
        if (pieces.empty() || !(pieces.back().style == style)) {
            pieces.push_back(Piece{"", style});
        }
        append_utf8(pieces.back().text, c);
        width += cell_width(c);
    }
};

/** @brief What the line breaker works through: words, the spaces between them, and hard breaks. */
struct Token {
    enum class Kind { word, space, hard_break };
    Kind kind;
    Word word;
};

/** @brief A line of a paragraph, before the spaces between its words are set. */
struct Line {
    std::vector<Word> words;
    int width = 0;
    /** @brief Whether it may be justified: not the last line, nor one before a hard break. */
    bool justify = false;
};

/** @brief The colour of inline code: bright yellow. */
constexpr int code_colour = 11;

/** @brief The colour of the text of a link: blue. */
constexpr int link_colour = 4;

/**
 * @brief The colour of the grey parts of the layout: the bar of a quote, a
 *        thematic break, the gutter of code, the lines of a table and an
 *        image that is not shown.
 */
constexpr int grey_colour = 8;

/**
 * @brief The style of an inline run in a block of the given style: bold,
 *        italic and strikethrough add to it, inline code is bright yellow,
 *        and link text is underlined in blue, also when it is code. An image
 *        that is not shown is grey, with the bold, italic and strikethrough
 *        of the text around it, also in a link.
 */
Style style_of(const Inline& run, const Style& base)
{
    Style style = base;
    if (run.kind != Inline::Kind::text && run.kind != Inline::Kind::image) {
        return style;
    }
    if ((run.flags & bold) != 0) {
        style.bold = true;
    }
    if ((run.flags & italic) != 0) {
        style.italic = true;
    }
    if ((run.flags & strikethrough) != 0) {
        style.strikethrough = true;
    }
    if ((run.flags & code) != 0) {
        style.colour = code_colour;
    }
    if ((run.flags & link) != 0) {
        style.underline = true;
        style.colour = link_colour;
    }
    if (run.kind == Inline::Kind::image) {
        style.underline = false;
        style.colour = grey_colour;
    }
    return style;
}

/**
 * @brief The style of the spaces between two words: that of the end of the
 *        one and the start of the other when it is the same, so that the
 *        underline of a link and a strikethrough go on over them, else the
 *        style given.
 */
Style gap_style(const Word& before, const Word& after, const Style& fallback)
{
    if (!before.empty() && !after.empty() && before.pieces.back().style == after.pieces.front().style) {
        return before.pieces.back().style;
    }
    return fallback;
}

/** @brief The text of an image that is not shown: "[image: alt text]", or "[image]" without alt text. */
std::string placeholder(const std::string& alt)
{
    if (alt.find_first_not_of(' ') == std::string::npos) {
        return "[image]";
    }
    return "[image: " + alt + "]";
}

/**
 * @brief The words, spaces and hard breaks of inline runs. A run of spaces
 *        is one space; soft breaks are spaces; the spaces of inline code
 *        belong to its word, so that it is not broken at them.
 */
std::vector<Token> tokenize(const Inlines& inlines, const Style& base = Style{})
{
    std::vector<Token> tokens;
    Word word;
    const auto flush = [&] {
        if (!word.empty()) {
            tokens.push_back(Token{Token::Kind::word, std::move(word)});
            word = Word{};
        }
    };
    const auto space = [&] {
        flush();
        if (!tokens.empty() && tokens.back().kind == Token::Kind::word) {
            tokens.push_back(Token{Token::Kind::space, {}});
        }
    };
    for (const Inline& run : inlines) {
        switch (run.kind) {
        case Inline::Kind::soft_break:
            space();
            break;
        case Inline::Kind::hard_break:
            flush();
            if (!tokens.empty() && tokens.back().kind == Token::Kind::space) {
                tokens.pop_back();
            }
            tokens.push_back(Token{Token::Kind::hard_break, {}});
            break;
        case Inline::Kind::text:
        case Inline::Kind::image: {
            const Style style = style_of(run, base);
            const bool code_run = run.kind == Inline::Kind::text && (run.flags & code) != 0;
            const std::string text = run.kind == Inline::Kind::image ? placeholder(run.text) : run.text;
            for (const char32_t c : decode_utf8(text)) {
                if (c == U' ' && !code_run) {
                    space();
                } else {
                    word.add(c, style);
                }
            }
            break;
        }
        }
    }
    flush();
    return tokens;
}

/** @brief Breaks a word that is wider than the line into parts of at most the width. */
std::vector<Word> split(const Word& word, int width)
{
    std::vector<Word> parts(1);
    for (const Piece& piece : word.pieces) {
        for (const char32_t c : decode_utf8(piece.text)) {
            const int w = cell_width(c);
            if (w > 0 && parts.back().width > 0 && parts.back().width + w > width) {
                parts.emplace_back();
            }
            parts.back().add(c, piece.style);
        }
    }
    return parts;
}

/** @brief Breaks the tokens into lines of at most the width. */
std::vector<Line> break_lines(const std::vector<Token>& tokens, int width)
{
    std::vector<Line> lines;
    Line line;
    const auto finish = [&](bool justify) {
        line.justify = justify;
        lines.push_back(std::move(line));
        line = Line{};
    };
    const auto put = [&](Word word) {
        line.width += (line.words.empty() ? 0 : 1) + word.width;
        line.words.push_back(std::move(word));
    };
    for (const Token& token : tokens) {
        switch (token.kind) {
        case Token::Kind::space:
            break;
        case Token::Kind::hard_break:
            finish(false);
            break;
        case Token::Kind::word:
            if (token.word.width > width) {
                if (!line.words.empty()) {
                    finish(true);
                }
                std::vector<Word> parts = split(token.word, width);
                for (std::size_t i = 0; i + 1 < parts.size(); i++) {
                    put(std::move(parts[i]));
                    finish(true);
                }
                put(std::move(parts.back()));
            } else if (line.words.empty() || line.width + 1 + token.word.width <= width) {
                put(token.word);
            } else {
                finish(true);
                put(token.word);
            }
            break;
        }
    }
    if (!line.words.empty()) {
        finish(false);
    }
    return lines;
}

/**
 * @brief The row of a line, its spaces in the style given; justified, the
 *        extra spaces go evenly over its gaps, from the left.
 */
Row row_of(const Line& line, int width, bool justify, const Style& space_style)
{
    const std::size_t gaps = line.words.empty() ? 0 : line.words.size() - 1;
    std::size_t extra = 0;
    if (justify && line.justify && gaps > 0 && line.width < width) {
        extra = static_cast<std::size_t>(width - line.width);
    }
    Row row;
    for (std::size_t i = 0; i < line.words.size(); i++) {
        if (i > 0) {
            const std::size_t gap = i - 1;
            const std::size_t spaces = 1 + extra / gaps + (gap < extra % gaps ? 1 : 0);
            row.spans.push_back(
                Span{std::string(spaces, ' '), gap_style(line.words[i - 1], line.words[i], space_style), Size{}});
        }
        for (const Piece& piece : line.words[i].pieces) {
            row.spans.push_back(Span{piece.text, piece.style, Size{}});
        }
    }
    return row;
}

/** @brief Lays out tokens as a paragraph, its spaces in the style given. */
Rows paragraph(const std::vector<Token>& tokens, int width, bool justify, const Style& space_style = Style{})
{
    Rows rows;
    for (const Line& line : break_lines(tokens, width)) {
        rows.push_back(row_of(line, width, justify, space_style));
    }
    return rows;
}

/** @brief Lays out inline runs as a paragraph. */
Rows paragraph(const Inlines& inlines, int width, bool justify)
{
    return paragraph(tokenize(inlines), width, justify);
}

/** @brief The colours of the headings H1 to H6, from the 16-colour palette. */
constexpr int heading_colours[] = {13, 12, 14, 10, 3, 5};

/** @brief The style of a heading of a level: bold, in the colour of the level. */
Style heading_style(int level)
{
    Style style;
    style.bold = true;
    style.colour = heading_colours[std::clamp(level, 1, 6) - 1];
    return style;
}

/** @brief The size of the headings H1 to H3 in kitty mode; the others have the normal size. */
constexpr Size heading_sizes[] = {
    {3, 0, 0, 0},
    {2, 0, 0, 0},
    {3, 1, 2, 0},
};

/** @brief The most bytes of text in one OSC 66 sequence; kitty takes 4096. */
constexpr std::size_t max_scaled_bytes = 4000;

/**
 * @brief The spans of a line of a scaled heading, and the cells they take.
 *
 * The words are one space apart, in the style of the heading. A span holds
 * text of one style; with a fraction, at most denominator columns of it, and
 * its width is the number of cells, at the scale, that holds the text at
 * scale x numerator / denominator.
 */
std::vector<Span> scaled_spans(const Line& line, const Style& space_style, const Size& size, int& cells)
{
    std::vector<Span> spans;
    int columns = 0;
    cells = 0;
    const auto close = [&] {
        if (spans.empty()) {
            return;
        }
        Size& last = spans.back().size;
        if (last.denominator > 0) {
            last.width = (columns * last.numerator + last.denominator - 1) / last.denominator;
            cells += last.scale * last.width;
        } else {
            cells += last.scale * columns;
        }
    };
    const auto add = [&](char32_t c, const Style& style) {
        const int w = cell_width(c);
        const bool fits = size.denominator == 0 || columns + w <= size.denominator;
        if (spans.empty() || !(spans.back().style == style) || !fits ||
            spans.back().text.size() >= max_scaled_bytes) {
            close();
            spans.push_back(Span{"", style, size});
            columns = 0;
        }
        append_utf8(spans.back().text, c);
        columns += w;
    };
    for (std::size_t i = 0; i < line.words.size(); i++) {
        if (i > 0) {
            add(U' ', gap_style(line.words[i - 1], line.words[i], space_style));
        }
        for (const Piece& piece : line.words[i].pieces) {
            for (const char32_t c : decode_utf8(piece.text)) {
                add(c, piece.style);
            }
        }
    }
    close();
    return spans;
}

/**
 * @brief Lays out the tokens of a heading at a scale: lines of the most
 *        columns whose cells fit the width, each followed by the empty rows
 *        that the scale takes. Empty when it does not fit at all.
 */
Rows scaled_heading(const std::vector<Token>& tokens, const Style& style, const Size& size, int width)
{
    for (int columns = width; columns >= 1; columns--) {
        Rows rows;
        bool fits = true;
        for (const Line& line : break_lines(tokens, columns)) {
            int cells = 0;
            std::vector<Span> spans = scaled_spans(line, style, size, cells);
            if (cells > width) {
                fits = false;
                break;
            }
            rows.push_back(Row{std::move(spans)});
            for (int i = 1; i < size.scale; i++) {
                rows.push_back(Row{});
            }
        }
        if (fits) {
            return rows;
        }
    }
    return {};
}

/** @brief The tab stops of code blocks, every so many columns. */
constexpr int tab_stop = 4;

/** @brief The gutter of a code block, with its indent, and the mark of a continued line. */
constexpr std::string_view code_gutter = "  │ ";
constexpr std::string_view code_continued = "↪";

/**
 * @brief Lays out a code block: each line of the code behind a grey gutter,
 *        as it is, its tabs expanded to stops of 4 columns. A line wider
 *        than the width left goes on in the rows after it, each behind a
 *        grey "↪". Blank lines keep the gutter. Where the width is too
 *        narrow, the indent goes first, then the gutter; where fewer than 3
 *        columns are left for the code, a line goes on without "↪".
 */
Rows code_block(const std::string& code, int width)
{
    std::string_view gutter = code_gutter;
    if (width - text_width(gutter) < 2) {
        gutter = gutter.substr(2);
        if (width - text_width(gutter) < 2) {
            gutter = "";
        }
    }
    const int columns = width - text_width(gutter);
    const bool mark = columns >= 3;
    Style grey;
    grey.colour = grey_colour;

    std::vector<std::string> lines;
    std::size_t pos = 0;
    while (pos < code.size()) {
        std::size_t end = code.find('\n', pos);
        if (end == std::string::npos) {
            end = code.size();
        }
        lines.push_back(code.substr(pos, end - pos));
        pos = end + 1;
    }
    if (lines.empty()) {
        lines.emplace_back();
    }

    Rows rows;
    for (const std::string& line : lines) {
        std::vector<std::string> parts(1);
        int cells = 0;
        int column = 0;
        const auto add = [&](char32_t c) {
            const int w = cell_width(c);
            const int limit = parts.size() > 1 && mark ? columns - 1 : columns;
            if (w > 0 && cells > 0 && cells + w > limit) {
                parts.emplace_back();
                cells = 0;
            }
            append_utf8(parts.back(), c);
            cells += w;
        };
        for (const char32_t c : decode_utf8(line)) {
            if (c == U'\t') {
                do {
                    add(U' ');
                    column++;
                } while (column % tab_stop != 0);
            } else {
                add(c);
                column += cell_width(c);
            }
        }
        for (std::size_t i = 0; i < parts.size(); i++) {
            Row row;
            if (parts[i].empty()) {
                // A blank line: the gutter without the space after it.
                const std::string_view bare = gutter.substr(0, gutter.find_last_not_of(' ') + 1);
                if (!bare.empty()) {
                    row.spans.push_back(Span{std::string(bare), grey, Size{}});
                }
                rows.push_back(std::move(row));
                continue;
            }
            std::string lead(gutter);
            if (i > 0 && mark) {
                lead += code_continued;
            }
            if (!lead.empty()) {
                row.spans.push_back(Span{std::move(lead), grey, Size{}});
            }
            row.spans.push_back(Span{std::move(parts[i]), Style{}, Size{}});
            rows.push_back(std::move(row));
        }
    }
    return rows;
}

/** @brief The box-drawing characters of a line of a table: at the left, along a column, between columns and at the right. */
struct Border {
    std::string_view left;
    std::string_view fill;
    std::string_view middle;
    std::string_view right;
};

constexpr Border table_top{"┌", "─", "┬", "┐"};
constexpr Border table_between{"├", "─", "┼", "┤"};
constexpr Border table_bottom{"└", "─", "┴", "┘"};

/** @brief The fewest columns a column of a table shrinks to, so that a wide character fits in it. */
constexpr int min_column = 2;

/** @brief The cells of the widest line of tokens, broken only at their hard breaks. */
int natural_width(const std::vector<Token>& tokens)
{
    int widest = 0;
    int line = -1;
    for (const Token& token : tokens) {
        if (token.kind == Token::Kind::word) {
            line += 1 + token.word.width;
        } else if (token.kind == Token::Kind::hard_break) {
            widest = std::max(widest, line);
            line = -1;
        }
    }
    return std::max(widest, line);
}

/** @brief The cells of the widest word of tokens. */
int widest_word(const std::vector<Token>& tokens)
{
    int widest = 0;
    for (const Token& token : tokens) {
        if (token.kind == Token::Kind::word) {
            widest = std::max(widest, token.word.width);
        }
    }
    return widest;
}

/**
 * @brief The widths of the columns of a table that is too wide, shrunk in
 *        proportion to their natural widths to fill the columns available.
 *
 * A column whose share is under its minimum gets the minimum, and the
 * others share what is left. The columns that the rounding down leaves over
 * go to the columns with the largest fractions, from the left on a tie.
 * Empty when the minimums do not fit.
 */
std::vector<int> shrink(const std::vector<int>& natural, const std::vector<int>& minimum, int available)
{
    const std::size_t count = natural.size();
    int needed = 0;
    for (std::size_t i = 0; i < count; i++) {
        needed += minimum[i];
    }
    if (needed > available) {
        return {};
    }
    std::vector<bool> fixed(count, false);
    for (;;) {
        long long left = available;
        long long total = 0;
        for (std::size_t i = 0; i < count; i++) {
            if (fixed[i]) {
                left -= minimum[i];
            } else {
                total += natural[i];
            }
        }
        bool changed = false;
        for (std::size_t i = 0; i < count && total > 0; i++) {
            if (!fixed[i] && natural[i] * left / total < minimum[i]) {
                fixed[i] = true;
                changed = true;
            }
        }
        if (changed) {
            continue;
        }
        std::vector<int> widths(count);
        std::vector<std::pair<long long, std::size_t>> fractions;
        long long over = left;
        for (std::size_t i = 0; i < count; i++) {
            if (fixed[i] || total == 0) {
                widths[i] = minimum[i];
            } else {
                widths[i] = static_cast<int>(natural[i] * left / total);
                over -= widths[i];
                fractions.emplace_back(natural[i] * left % total, i);
            }
        }
        std::stable_sort(fractions.begin(), fractions.end(),
                         [](const auto& a, const auto& b) { return a.first > b.first; });
        for (std::size_t k = 0; k < fractions.size() && static_cast<long long>(k) < over; k++) {
            widths[fractions[k].second]++;
        }
        return widths;
    }
}

/** @brief The bullets of the levels of nesting of lists, repeating after the third. */
constexpr std::string_view bullets[] = {"•", "◦", "▪"};

/** @brief The boxes of the items of a task list, open and done. */
constexpr std::string_view task_open = "☐";
constexpr std::string_view task_done = "☑";

/** @brief The fewest columns that a list item or a quote leaves for its content; with fewer, it has no marker or bar. */
constexpr int min_content = 2;

/** @brief A text a number of times over. */
std::string repeat(std::string_view text, int times)
{
    std::string out;
    for (int i = 0; i < times; i++) {
        out += text;
    }
    return out;
}

/** @brief Moves rows to the end of others, after a blank row when spaced and both have rows. */
void append(Rows& rows, Rows more, bool spaced)
{
    if (more.empty()) {
        return;
    }
    if (spaced && !rows.empty()) {
        rows.push_back(Row{});
    }
    for (Row& row : more) {
        rows.push_back(std::move(row));
    }
}

/**
 * @brief Lays out blocks in a width, one blank row between those that have
 *        rows, or none in the items of a tight list.
 *
 * A list item puts its marker before its first row and as many spaces
 * before the rows after it, so that they hang under its text; its empty
 * rows, blank rows and the rows that a scaled heading takes, stay empty. A
 * quote puts its bar before every row, its empty rows included. The blocks
 * in a list or a quote are laid out in the width left to them, ragged.
 */
class Layout {
public:
    explicit Layout(const Settings& settings) : settings_(settings) {}

    Rows blocks(const std::vector<Block>& blocks, int width, bool justify, bool spaced = true)
    {
        Rows rows;
        for (const Block& block : blocks) {
            append(rows, this->block(block, width, justify), spaced);
        }
        return rows;
    }

private:
    const Settings& settings_;
    /** @brief The lists that are open, for the bullet of their level. */
    int depth_ = 0;

    Rows block(const Block& block, int width, bool justify)
    {
        switch (block.kind) {
        case Block::Kind::paragraph:
            return text_block(block.inlines, width, justify);
        case Block::Kind::heading:
            return heading(block, width);
        case Block::Kind::list:
            return list(block, width);
        case Block::Kind::item:
            return blocks(block.children, width, false);
        case Block::Kind::quote:
            return quote(block, width);
        case Block::Kind::code:
            return code_block(block.code, width);
        case Block::Kind::table:
            return table(block, width);
        case Block::Kind::rule: {
            Style style;
            style.colour = grey_colour;
            return {Row{{Span{repeat("─", width), style, Size{}}}}};
        }
        }
        return {};
    }

    /**
     * @brief A paragraph with the images that are shown: the text between
     *        them as paragraphs, each image at the start of a row of its own,
     *        followed by the empty rows that it takes.
     */
    Rows text_block(const Inlines& inlines, int width, bool justify)
    {
        Rows rows;
        Inlines text;
        for (const Inline& run : inlines) {
            if (run.kind == Inline::Kind::image) {
                std::optional<Image> image = place_image(run.source, settings_, width);
                if (image.has_value()) {
                    append(rows, paragraph(text, width, justify), false);
                    text.clear();
                    const int taken = image->rows;
                    rows.push_back(Row{{Span{"", Style{}, Size{}, std::move(image)}}});
                    for (int i = 1; i < taken; i++) {
                        rows.push_back(Row{});
                    }
                    continue;
                }
            }
            // The line after an image starts with its text, not with the break that followed the image.
            const bool line_break = run.kind == Inline::Kind::soft_break || run.kind == Inline::Kind::hard_break;
            if (text.empty() && line_break) {
                continue;
            }
            text.push_back(run);
        }
        append(rows, paragraph(text, width, justify), false);
        return rows;
    }

    /**
     * @brief A heading: scaled in kitty mode for H1 to H3, at the normal size
     *        otherwise, with a line under H1 and H2 outside kitty mode.
     */
    Rows heading(const Block& block, int width)
    {
        const Style style = heading_style(block.level);
        const std::vector<Token> tokens = tokenize(block.inlines, style);
        if (settings_.mode == Mode::kitty && block.level >= 1 && block.level <= 3) {
            Rows rows = scaled_heading(tokens, style, heading_sizes[block.level - 1], width);
            if (!rows.empty()) {
                return rows;
            }
        }
        Rows rows = paragraph(tokens, width, false, style);
        if (settings_.mode != Mode::kitty && !rows.empty() && (block.level == 1 || block.level == 2)) {
            Style line_style;
            line_style.colour = style.colour;
            rows.push_back(Row{{Span{repeat(block.level == 1 ? "═" : "─", width), line_style, Size{}}}});
        }
        return rows;
    }

    /**
     * @brief The markers of the items of a list: the bullet of its level, or
     *        the numbers from its start, right-aligned to the widest, with
     *        the delimiter of the source; a task item has its box in place of
     *        the bullet, or after the number. Each ends in a space.
     */
    std::vector<std::string> markers(const Block& list) const
    {
        std::vector<std::string> list_markers;
        const std::size_t count = list.children.size();
        const std::size_t digits =
            std::to_string(static_cast<unsigned long long>(list.start) + (count > 0 ? count - 1 : 0)).size();
        for (std::size_t i = 0; i < count; i++) {
            const Block& item = list.children[i];
            std::string marker;
            if (list.ordered) {
                const std::string number = std::to_string(static_cast<unsigned long long>(list.start) + i);
                marker = std::string(digits - number.size(), ' ') + number + list.delimiter + " ";
            }
            if (item.task != Block::Task::none) {
                marker += std::string(item.task == Block::Task::done ? task_done : task_open) + " ";
            } else if (!list.ordered) {
                marker += std::string(bullets[static_cast<std::size_t>(depth_ - 1) % 3]) + " ";
            }
            list_markers.push_back(std::move(marker));
        }
        return list_markers;
    }

    /**
     * @brief A list: each item behind its marker, its other rows hanging
     *        under its text, with a blank row between the items of a loose
     *        list only. Where the width leaves too little for the content of
     *        an item, it has no marker or indent.
     */
    Rows list(const Block& list, int width)
    {
        depth_++;
        const std::vector<std::string> list_markers = markers(list);
        Rows rows;
        for (std::size_t i = 0; i < list.children.size(); i++) {
            const Block& item = list.children[i];
            const std::string& marker = list_markers[i];
            const int indent = text_width(marker);
            if (width - indent < min_content) {
                append(rows, blocks(item.children, width, false, !list.tight), !list.tight);
                continue;
            }
            Rows content = blocks(item.children, width - indent, false, !list.tight);
            if (content.empty()) {
                content.push_back(Row{{Span{marker.substr(0, marker.size() - 1), Style{}, Size{}}}});
            } else {
                const std::string hang(static_cast<std::size_t>(indent), ' ');
                for (std::size_t r = 0; r < content.size(); r++) {
                    if (r == 0 || !content[r].spans.empty()) {
                        content[r].spans.insert(content[r].spans.begin(),
                                                Span{r == 0 ? marker : hang, Style{}, Size{}});
                    }
                }
            }
            append(rows, std::move(content), !list.tight);
        }
        depth_--;
        return rows;
    }

    /**
     * @brief A table: box-drawing lines in grey around and between its
     *        columns, a line under the header, which is bold, and the cells
     *        ragged in their columns, aligned as the table says, one column
     *        of space at each side. A column is as wide as its widest cell
     *        when the table fits the width; when it does not, the columns
     *        shrink in proportion, but not below their widest word while
     *        the words fit, nor below 2 columns, and the text wraps in the
     *        cells, and then there is a line between every two rows. A table too wide even
     *        for that has each row laid out as a ragged paragraph of its
     *        cells, a blank row apart.
     */
    Rows table(const Block& table, int width)
    {
        std::size_t columns = table.alignments.size();
        for (const auto& cells : table.rows) {
            columns = std::max(columns, cells.size());
        }
        if (columns == 0 || table.rows.empty()) {
            return {};
        }
        Style header;
        header.bold = true;
        Style grey;
        grey.colour = grey_colour;

        // The tokens of each cell, a missing cell empty, and the natural width of each column.
        std::vector<std::vector<std::vector<Token>>> cells;
        std::vector<int> natural(columns, 0);
        std::vector<int> word(columns, 0);
        for (std::size_t r = 0; r < table.rows.size(); r++) {
            const Style& base = r < table.header_rows ? header : Style{};
            std::vector<std::vector<Token>> row(columns);
            for (std::size_t c = 0; c < columns && c < table.rows[r].size(); c++) {
                row[c] = tokenize(table.rows[r][c], base);
                natural[c] = std::max(natural[c], natural_width(row[c]));
                word[c] = std::max(word[c], widest_word(row[c]));
            }
            cells.push_back(std::move(row));
        }

        const int frame = 3 * static_cast<int>(columns) + 1;
        int content = 0;
        for (const int w : natural) {
            content += w;
        }
        std::vector<int> widths = natural;
        if (content + frame > width) {
            // Words stay whole where they can; else a column goes down to 2, which holds a wide character.
            std::vector<int> least(columns);
            for (std::size_t c = 0; c < columns; c++) {
                least[c] = std::min(natural[c], word[c]);
            }
            widths = shrink(natural, least, width - frame);
            if (widths.empty()) {
                for (std::size_t c = 0; c < columns; c++) {
                    least[c] = std::min(natural[c], min_column);
                }
                widths = shrink(natural, least, width - frame);
            }
        }
        if (widths.empty()) {
            Rows rows;
            for (std::size_t r = 0; r < cells.size(); r++) {
                std::vector<Token> tokens;
                for (std::vector<Token>& cell : cells[r]) {
                    if (cell.empty()) {
                        continue;
                    }
                    if (!tokens.empty()) {
                        tokens.push_back(Token{Token::Kind::space, {}});
                    }
                    tokens.insert(tokens.end(), cell.begin(), cell.end());
                }
                append(rows, paragraph(tokens, width, false, r < table.header_rows ? header : Style{}), true);
            }
            return rows;
        }

        // The rows of each row of the table: the lines of its cells side by side.
        std::vector<Rows> lines;
        bool wrapped = false;
        for (std::size_t r = 0; r < cells.size(); r++) {
            const Style& space = r < table.header_rows ? header : Style{};
            std::vector<std::vector<Line>> cell_lines(columns);
            std::size_t height = 1;
            for (std::size_t c = 0; c < columns; c++) {
                cell_lines[c] = break_lines(cells[r][c], widths[c]);
                height = std::max(height, cell_lines[c].size());
            }
            wrapped = wrapped || height > 1;
            Rows block_rows;
            for (std::size_t l = 0; l < height; l++) {
                Row row;
                for (std::size_t c = 0; c < columns; c++) {
                    row.spans.push_back(Span{c == 0 ? "│ " : " │ ", grey, Size{}});
                    int used = 0;
                    Row text;
                    if (l < cell_lines[c].size()) {
                        used = cell_lines[c][l].width;
                        text = row_of(cell_lines[c][l], widths[c], false, space);
                    }
                    const int free = widths[c] - used;
                    int before = 0;
                    const Block::Align align = c < table.alignments.size() ? table.alignments[c] : Block::Align::none;
                    if (align == Block::Align::right) {
                        before = free;
                    } else if (align == Block::Align::center) {
                        before = free / 2;
                    }
                    if (before > 0) {
                        row.spans.push_back(Span{std::string(static_cast<std::size_t>(before), ' '), Style{}, Size{}});
                    }
                    for (Span& span : text.spans) {
                        row.spans.push_back(std::move(span));
                    }
                    if (free - before > 0) {
                        row.spans.push_back(
                            Span{std::string(static_cast<std::size_t>(free - before), ' '), Style{}, Size{}});
                    }
                }
                row.spans.push_back(Span{" │", grey, Size{}});
                block_rows.push_back(std::move(row));
            }
            lines.push_back(std::move(block_rows));
        }

        const auto border = [&](const Border& b) {
            std::string text(b.left);
            for (std::size_t c = 0; c < columns; c++) {
                if (c > 0) {
                    text += b.middle;
                }
                text += repeat(b.fill, widths[c] + 2);
            }
            text += b.right;
            return Row{{Span{std::move(text), grey, Size{}}}};
        };
        Rows rows;
        rows.push_back(border(table_top));
        for (std::size_t r = 0; r < lines.size(); r++) {
            if (r > 0 && (r == table.header_rows || wrapped)) {
                rows.push_back(border(table_between));
            }
            for (Row& row : lines[r]) {
                rows.push_back(std::move(row));
            }
        }
        rows.push_back(border(table_bottom));
        return rows;
    }

    /** @brief A quote: a grey bar before every row of its blocks, laid out ragged in the width left. */
    Rows quote(const Block& quote, int width)
    {
        if (width - 2 < min_content) {
            return blocks(quote.children, width, false);
        }
        Style style;
        style.colour = grey_colour;
        Rows rows = blocks(quote.children, width - 2, false);
        if (rows.empty()) {
            rows.push_back(Row{});
        }
        for (Row& row : rows) {
            row.spans.insert(row.spans.begin(), Span{row.spans.empty() ? "▌" : "▌ ", style, Size{}});
        }
        return rows;
    }
};

} // namespace

Rows layout(const Document& document, const Settings& settings)
{
    Layout layout(settings);
    return layout.blocks(document.blocks, settings.width, settings.justify);
}

} // namespace mdview
