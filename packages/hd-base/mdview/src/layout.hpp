/**
 * @file layout.hpp
 * @brief The layout: the document model and the settings into rows of
 *        styled text, each row at most the width of the settings.
 *
 * The line breaker breaks at spaces only, never hyphenates, and breaks a
 * word that is longer than the line at the width. A justified paragraph
 * gets spaces between its words, spread evenly from the left, so that every
 * line but the last, and but one that ends in a hard break, fills the
 * width. Blocks are one blank row apart, with none before the first or after
 * the last.
 *
 * Paragraphs have their layout here. The other blocks fall back to their
 * text, laid out as a paragraph: headings, the paragraphs of lists and
 * quotes, the lines of code, each row of a table. A thematic break has no
 * text, and no rows.
 */
#pragma once

#include "document.hpp"
#include "settings.hpp"

#include <string>
#include <vector>

namespace mdview {

/** @brief The style of a span: SGR attributes and a colour of the 16-colour palette. */
struct Style {
    bool bold = false;
    bool italic = false;
    bool strikethrough = false;
    bool underline = false;
    /** @brief A foreground colour from 0 to 15, or -1 for that of the terminal. */
    int colour = -1;

    bool operator==(const Style&) const = default;
};

/** @brief Text in one style. */
struct Span {
    std::string text;
    Style style;
};

/** @brief A row of the output, without its line end. */
struct Row {
    std::vector<Span> spans;
};

using Rows = std::vector<Row>;

/** @brief Lays the document out in rows for the width and justification of the settings. */
Rows layout(const Document& document, const Settings& settings);

} // namespace mdview
