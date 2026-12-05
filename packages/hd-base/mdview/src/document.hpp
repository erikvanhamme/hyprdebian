/**
 * @file document.hpp
 * @brief The document model: the parse of md4c as a small tree of blocks
 *        and inline runs.
 *
 * md4c parses CommonMark with the GitHub tables, strikethrough, task lists
 * and permissive autolinks. Inline HTML becomes literal text, HTML blocks and
 * HTML comments are dropped, entities are decoded, and control characters,
 * which could make the terminal do things, are taken out of every text. YAML
 * front matter at the very start of the input is cut off before the parse.
 */
#pragma once

#include <string>
#include <string_view>
#include <vector>

namespace mdview {

/** @brief The style flags of an inline run. */
enum InlineFlag : unsigned {
    bold = 1u << 0,
    italic = 1u << 1,
    strikethrough = 1u << 2,
    code = 1u << 3,
    link = 1u << 4,
    /** A link whose text is its URL. */
    autolink = 1u << 5,
};

/** @brief An inline run of a paragraph, a heading or a table cell. */
struct Inline {
    enum class Kind {
        text,
        /** A line end in the source that is not a hard break: a space. */
        soft_break,
        hard_break,
        /** An image: its alt text in text, its source in source. */
        image,
    };
    Kind kind = Kind::text;
    /** @brief The text, without control characters; tabs are spaces. */
    std::string text;
    /** @brief The InlineFlag bits of the run. */
    unsigned flags = 0;
    std::string source;
};

using Inlines = std::vector<Inline>;

/** @brief A block of the document. */
struct Block {
    enum class Kind {
        paragraph,
        heading,
        /** The items are its children, each of Kind item. */
        list,
        /** An item of a list, with its blocks as children. */
        item,
        /** A block quote, with its blocks as children. */
        quote,
        code,
        /** A thematic break. */
        rule,
        table,
    };
    enum class Task { none, open, done };
    enum class Align { none, left, center, right };

    Kind kind = Kind::paragraph;
    /** @brief The inline runs of a paragraph or a heading. */
    Inlines inlines;
    /** @brief The level of a heading, 1 to 6. */
    int level = 0;
    /** @brief The items of a list, the blocks of an item or a quote. */
    std::vector<Block> children;

    /** @brief A list: ordered or bullets, tight or loose, the start number and the . or ) after it. */
    bool ordered = false;
    bool tight = false;
    unsigned start = 1;
    char delimiter = '.';
    /** @brief An item of a task list: open or done. */
    Task task = Task::none;

    /** @brief The text of a code block, with its line ends and tabs, and its info string. */
    std::string code;
    std::string info;

    /** @brief A table: the alignment of each column, the rows of cells, the first header_rows of them the header. */
    std::vector<Align> alignments;
    std::vector<std::vector<Inlines>> rows;
    unsigned header_rows = 0;
};

/** @brief The blocks of a document. */
struct Document {
    std::vector<Block> blocks;
};

/**
 * @brief Cuts YAML front matter off the start of the text: a first line
 *        "---", up to and with the next line "---" or "...". Without that
 *        line the text stays whole.
 */
std::string_view strip_front_matter(std::string_view text);

/** @brief Parses markdown into the document model, after strip_front_matter(). */
Document parse(std::string_view markdown);

} // namespace mdview
