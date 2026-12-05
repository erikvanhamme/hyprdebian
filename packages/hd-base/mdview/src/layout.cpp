/**
 * @file layout.cpp
 * @brief The layout of the document, see layout.hpp.
 */
#include "layout.hpp"

#include "text.hpp"

#include <algorithm>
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
 * @brief The style of an inline run in a block of the given style: bold,
 *        italic and strikethrough add to it, inline code is bright yellow,
 *        and link text is underlined in blue, also when it is code. The alt
 *        text of an image keeps the style of the block.
 */
Style style_of(const Inline& run, const Style& base)
{
    Style style = base;
    if (run.kind != Inline::Kind::text) {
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
            const bool code_run = (run.flags & code) != 0;
            for (const char32_t c : decode_utf8(run.text)) {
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
    {2, 0, 0, 0},
    {2, 5, 6, 0},
    {2, 2, 3, 0},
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

/** @brief The runs of a code block for its fallback: its lines as plain text, one line end a space. */
Inlines code_text(const std::string& code)
{
    Inlines inlines;
    std::size_t pos = 0;
    while (pos < code.size()) {
        std::size_t end = code.find('\n', pos);
        if (end == std::string::npos) {
            end = code.size();
        }
        std::string text = code.substr(pos, end - pos);
        for (char& c : text) {
            if (c == '\t') {
                c = ' ';
            }
        }
        if (!inlines.empty()) {
            inlines.push_back(Inline{Inline::Kind::soft_break, "", 0, ""});
        }
        inlines.push_back(Inline{Inline::Kind::text, std::move(text), 0, ""});
        pos = end + 1;
    }
    return inlines;
}

/** @brief Lays out the blocks, one blank row between those that have rows. */
class Layout {
public:
    explicit Layout(const Settings& settings) : settings_(settings) {}

    Rows take() { return std::move(rows_); }

    void blocks(const std::vector<Block>& blocks)
    {
        for (const Block& block : blocks) {
            this->block(block);
        }
    }

private:
    const Settings& settings_;
    Rows rows_;

    void add(Rows rows)
    {
        if (rows.empty()) {
            return;
        }
        if (!rows_.empty()) {
            rows_.push_back(Row{});
        }
        for (Row& row : rows) {
            rows_.push_back(std::move(row));
        }
    }

    void text(const Inlines& inlines) { add(paragraph(inlines, settings_.width, settings_.justify)); }

    /**
     * @brief A heading: scaled in kitty mode for H1 to H3, at the normal size
     *        otherwise, with a line under H1 and H2 outside kitty mode.
     */
    void heading(const Block& block)
    {
        const Style style = heading_style(block.level);
        const std::vector<Token> tokens = tokenize(block.inlines, style);
        const int width = settings_.width;
        if (settings_.mode == Mode::kitty && block.level >= 1 && block.level <= 3) {
            Rows rows = scaled_heading(tokens, style, heading_sizes[block.level - 1], width);
            if (!rows.empty()) {
                add(std::move(rows));
                return;
            }
        }
        Rows rows = paragraph(tokens, width, false, style);
        if (settings_.mode != Mode::kitty && !rows.empty() && (block.level == 1 || block.level == 2)) {
            std::string line;
            for (int i = 0; i < width; i++) {
                line += block.level == 1 ? "═" : "─";
            }
            Style line_style;
            line_style.colour = style.colour;
            rows.push_back(Row{{Span{std::move(line), line_style, Size{}}}});
        }
        add(std::move(rows));
    }

    void block(const Block& block)
    {
        switch (block.kind) {
        case Block::Kind::paragraph:
            text(block.inlines);
            break;
        case Block::Kind::heading:
            heading(block);
            break;
        case Block::Kind::list:
        case Block::Kind::item:
        case Block::Kind::quote:
            blocks(block.children);
            break;
        case Block::Kind::code:
            text(code_text(block.code));
            break;
        case Block::Kind::table:
            for (const auto& cells : block.rows) {
                Inlines row;
                for (const Inlines& cell : cells) {
                    if (!row.empty()) {
                        row.push_back(Inline{Inline::Kind::text, " ", 0, ""});
                    }
                    row.insert(row.end(), cell.begin(), cell.end());
                }
                text(row);
            }
            break;
        case Block::Kind::rule:
            break;
        }
    }
};

} // namespace

Rows layout(const Document& document, const Settings& settings)
{
    Layout layout(settings);
    layout.blocks(document.blocks);
    return layout.take();
}

} // namespace mdview
