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
 * Inline runs get the styles of their flags: bold, italic and
 * strikethrough, inline code in bright yellow (colour 11), and link text
 * underlined in blue (colour 4), also when it is code. The spaces between
 * two words in the same style have that style, so that an underline or a
 * strikethrough goes on over them. The spaces of inline code are part of
 * its word, so it is broken only when it is longer than the line. Widths
 * count the cells of the text only, so styled lines are justified as
 * unstyled ones are.
 *
 * A list puts a marker before the first row of each item: a bullet by its
 * level of nesting, "•", "◦" and "▪", repeating after the third, or its
 * number, right-aligned to the widest of the list and followed by the "."
 * or ")" of the source; a task item has a box, "☐" or "☑", in place of the
 * bullet or after the number. The other rows of an item hang under its
 * text, so a nested list is 2 columns further in. The items of a loose list
 * are a blank row apart, those of a tight list not. A block quote puts a
 * bar "▌ " in grey (colour 8) before each of its rows, blank ones
 * included, one per level. The blocks of lists and quotes are laid out
 * ragged in the width left to them; where that is under 2 columns, an item
 * or a quote has no marker or bar. A thematic break is a line of "─" in
 * grey as wide as the width.
 *
 * A code block keeps its layout: each line of it goes behind a gutter "│ "
 * in grey, indented 2 columns, in the normal colour, never reflowed or
 * justified, with its tabs expanded to stops of 4 columns. A line wider
 * than the width left goes on in the rows after it, each behind a grey "↪";
 * its blank lines keep the gutter. Where the width is too narrow for it,
 * the indent goes first, then the gutter.
 *
 * A table is drawn with box-drawing lines in grey: a frame, a line between
 * its columns and one under its header, which is bold. Its cells are
 * ragged, one column of space at each side, aligned to the left, centre or
 * right as the table says. When the table fits, each column is as wide as
 * its widest cell. When it does not, the columns shrink in proportion to
 * those widths, but not below their widest word while the words fit, nor
 * below 2 columns, the text wraps in the cells, and a line goes between
 * every two rows. A table too wide even for that has each row laid out as a
 * ragged paragraph of its cells.
 *
 * Headings are bold, in a colour per level, and never justified. In kitty
 * mode H1, H2 and H3 are scaled with the text sizing protocol: H1 at 3, H2
 * at 2 and H3 at 3 x 1/2. A line of a scaled heading is broken at the most
 * characters whose cells still fit the width, and is followed by the empty
 * rows that the scaled text takes as well, 2 for H1 and H3, 1 for H2. H3
 * goes out in chunks of at most 2 columns, each with the width in cells that
 * holds it at its scale, so its letter spacing is normal; small chunks keep
 * the space that kitty leaves at the end of each chunk small and even. A
 * heading that does not fit
 * the width at its scale at all is laid out at the normal size. Outside
 * kitty mode H1 gets a line of "═" under it and H2 one of "─", as wide as
 * the width.
 *
 * An image that place_image() places, in a paragraph only, ends the line
 * before it, and the text after it starts on a new line: the image goes at
 * the start of a row, followed by the empty rows that it takes as well.
 * Every other image, and every image in a heading or a table, is
 * "[image: alt text]", or "[image]" without alt text, in grey (colour 8),
 * among the words.
 */
#pragma once

#include "document.hpp"
#include "image.hpp"
#include "settings.hpp"

#include <optional>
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

/**
 * @brief The size of a span with the text sizing protocol of kitty (OSC 66).
 *
 * A scale of 1 is the normal size. A scale above it makes the text that many
 * rows high, at scale x numerator / denominator when there is a fraction,
 * in width x scale cells, or in the cells of its characters times the scale
 * when width is 0.
 */
struct Size {
    int scale = 1;
    int numerator = 0;
    int denominator = 0;
    int width = 0;

    bool operator==(const Size&) const = default;
};

/** @brief Text in one style and size, or an image of kitty mode, whose text is empty. */
struct Span {
    std::string text;
    Style style;
    Size size;
    std::optional<Image> image;
};

/** @brief A row of the output, without its line end; the row under a scaled heading is empty. */
struct Row {
    std::vector<Span> spans;
};

using Rows = std::vector<Row>;

/** @brief Lays the document out in rows for the width and justification of the settings. */
Rows layout(const Document& document, const Settings& settings);

} // namespace mdview
