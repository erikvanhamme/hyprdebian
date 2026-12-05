/**
 * @file layout.cpp
 * @brief The layout of the document, see layout.hpp.
 */
#include "layout.hpp"

#include "text.hpp"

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

/** @brief The style of an inline run. The flags get their styles in a later layout. */
Style style_of(const Inline&)
{
    return Style{};
}

/**
 * @brief The words, spaces and hard breaks of inline runs. A run of spaces
 *        is one space; soft breaks are spaces; the spaces of inline code
 *        belong to its word, so that it is not broken at them.
 */
std::vector<Token> tokenize(const Inlines& inlines)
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
            const Style style = style_of(run);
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

/** @brief The row of a line; justified, the extra spaces go evenly over its gaps, from the left. */
Row row_of(const Line& line, int width, bool justify)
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
            row.spans.push_back(Span{std::string(spaces, ' '), Style{}});
        }
        for (const Piece& piece : line.words[i].pieces) {
            row.spans.push_back(Span{piece.text, piece.style});
        }
    }
    return row;
}

/** @brief Lays out inline runs as a paragraph. */
Rows paragraph(const Inlines& inlines, int width, bool justify)
{
    Rows rows;
    for (const Line& line : break_lines(tokenize(inlines), width)) {
        rows.push_back(row_of(line, width, justify));
    }
    return rows;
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

    void block(const Block& block)
    {
        switch (block.kind) {
        case Block::Kind::paragraph:
        case Block::Kind::heading:
            text(block.inlines);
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
