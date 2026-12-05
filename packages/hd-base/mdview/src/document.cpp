/**
 * @file document.cpp
 * @brief The document model from the callbacks of md4c, see document.hpp.
 */
#include "document.hpp"

#include "text.hpp"

#include <md4c.h>

#include <array>
#include <charconv>
#include <utility>

namespace mdview {

namespace {

/** @brief The named entities that are decoded; others stay as they are written. */
constexpr std::array<std::pair<std::string_view, char32_t>, 40> named_entities{{
    {"amp", U'&'},       {"lt", U'<'},         {"gt", U'>'},         {"quot", U'"'},
    {"apos", U'\''},     {"nbsp", U' '},  {"copy", U'©'},  {"reg", U'®'},
    {"trade", U'™'}, {"deg", U'°'},  {"plusmn", U'±'}, {"times", U'×'},
    {"divide", U'÷'}, {"micro", U'µ'}, {"middot", U'·'}, {"para", U'¶'},
    {"sect", U'§'}, {"laquo", U'«'}, {"raquo", U'»'}, {"lsquo", U'‘'},
    {"rsquo", U'’'}, {"ldquo", U'“'}, {"rdquo", U'”'}, {"ndash", U'–'},
    {"mdash", U'—'}, {"hellip", U'…'}, {"bull", U'•'}, {"euro", U'€'},
    {"pound", U'£'}, {"yen", U'¥'},  {"cent", U'¢'},  {"larr", U'←'},
    {"rarr", U'→'}, {"uarr", U'↑'},  {"darr", U'↓'},  {"harr", U'↔'},
    {"le", U'≤'},   {"ge", U'≥'},    {"ne", U'≠'},    {"shy", U'­'},
}};

/** @brief The text of an entity, &name; &#123; or &#x1F;, or the entity itself when it is unknown. */
std::string decode_entity(std::string_view entity)
{
    std::string out;
    if (entity.size() >= 3 && entity.front() == '&' && entity.back() == ';') {
        const std::string_view body = entity.substr(1, entity.size() - 2);
        if (body.starts_with('#')) {
            const bool hex = body.size() > 1 && (body[1] == 'x' || body[1] == 'X');
            const std::string_view digits = body.substr(hex ? 2 : 1);
            unsigned long value = 0;
            const auto [end, error] =
                std::from_chars(digits.data(), digits.data() + digits.size(), value, hex ? 16 : 10);
            if (error == std::errc{} && end == digits.data() + digits.size()) {
                // CommonMark: 0, surrogates and what is beyond Unicode become U+FFFD.
                char32_t c = static_cast<char32_t>(value);
                if (value == 0 || value > 0x10FFFF || (value >= 0xD800 && value <= 0xDFFF)) {
                    c = U'�';
                }
                if (!is_control(c)) {
                    append_utf8(out, c);
                }
                return out;
            }
        } else {
            for (const auto& [name, c] : named_entities) {
                if (name == body) {
                    append_utf8(out, c);
                    return out;
                }
            }
        }
    }
    return std::string(entity);
}

/**
 * @brief The text without control characters. In inline text, tabs and line
 *        ends become spaces; in code they stay.
 */
std::string clean(std::string_view text, bool keep_lines)
{
    std::string out;
    out.reserve(text.size());
    for (const char32_t c : decode_utf8(text)) {
        if (keep_lines && (c == U'\n' || c == U'\t')) {
            out.push_back(static_cast<char>(c));
        } else if (c == U'\n' || c == U'\t' || c == U'\r') {
            if (!keep_lines) {
                out.push_back(' ');
            }
        } else if (!is_control(c)) {
            append_utf8(out, c);
        }
    }
    return out;
}

/** @brief The text of an attribute of md4c, as the source of an image, with its entities decoded. */
std::string attribute_text(const MD_ATTRIBUTE& attribute)
{
    std::string out;
    if (attribute.text == nullptr) {
        return out;
    }
    for (unsigned i = 0; attribute.substr_offsets[i] < attribute.size; i++) {
        const MD_OFFSET begin = attribute.substr_offsets[i];
        const MD_OFFSET end = attribute.substr_offsets[i + 1];
        const std::string_view part(attribute.text + begin, end - begin);
        switch (attribute.substr_types[i]) {
        case MD_TEXT_ENTITY:
            out += decode_entity(part);
            break;
        case MD_TEXT_NULLCHAR:
            out += "�";
            break;
        default:
            out += clean(part, false);
            break;
        }
    }
    return out;
}

Block::Align align_of(MD_ALIGN align)
{
    switch (align) {
    case MD_ALIGN_LEFT:
        return Block::Align::left;
    case MD_ALIGN_CENTER:
        return Block::Align::center;
    case MD_ALIGN_RIGHT:
        return Block::Align::right;
    default:
        return Block::Align::none;
    }
}

/**
 * @brief Builds the document from the callbacks of md4c.
 *
 * The blocks that are open are on a stack, the document at the bottom; a
 * block that is left moves into the one below it. The text of a tight list
 * item comes without a paragraph, so it gets an implicit one, which the next
 * block or the end of the item closes. Table cells are paragraphs on the
 * stack, whose runs move into the last row of the table.
 */
class Builder {
public:
    Builder() { stack_.push_back({Block{Block::Kind::quote}, false}); }

    Document document()
    {
        close_implicit();
        return Document{std::move(stack_.front().block.children)};
    }

    void enter_block(MD_BLOCKTYPE type, void* detail)
    {
        if (type == MD_BLOCK_DOC) {
            return;
        }
        if (type == MD_BLOCK_HTML) {
            html_block_++;
            return;
        }
        if (html_block_ > 0) {
            return;
        }
        close_implicit();
        Block block;
        switch (type) {
        case MD_BLOCK_QUOTE:
            block.kind = Block::Kind::quote;
            break;
        case MD_BLOCK_UL: {
            const auto* d = static_cast<MD_BLOCK_UL_DETAIL*>(detail);
            block.kind = Block::Kind::list;
            block.tight = d->is_tight != 0;
            break;
        }
        case MD_BLOCK_OL: {
            const auto* d = static_cast<MD_BLOCK_OL_DETAIL*>(detail);
            block.kind = Block::Kind::list;
            block.ordered = true;
            block.tight = d->is_tight != 0;
            block.start = d->start;
            block.delimiter = d->mark_delimiter;
            break;
        }
        case MD_BLOCK_LI: {
            const auto* d = static_cast<MD_BLOCK_LI_DETAIL*>(detail);
            block.kind = Block::Kind::item;
            if (d->is_task != 0) {
                block.task = d->task_mark == ' ' ? Block::Task::open : Block::Task::done;
            }
            break;
        }
        case MD_BLOCK_HR:
            block.kind = Block::Kind::rule;
            break;
        case MD_BLOCK_H:
            block.kind = Block::Kind::heading;
            block.level = static_cast<int>(static_cast<MD_BLOCK_H_DETAIL*>(detail)->level);
            break;
        case MD_BLOCK_CODE:
            block.kind = Block::Kind::code;
            block.info = attribute_text(static_cast<MD_BLOCK_CODE_DETAIL*>(detail)->info);
            break;
        case MD_BLOCK_P:
            block.kind = Block::Kind::paragraph;
            break;
        case MD_BLOCK_TABLE:
            block.kind = Block::Kind::table;
            break;
        case MD_BLOCK_THEAD:
            table_head_ = true;
            return;
        case MD_BLOCK_TBODY:
            table_head_ = false;
            return;
        case MD_BLOCK_TR: {
            Block& table = stack_.back().block;
            table.rows.emplace_back();
            if (table_head_) {
                table.header_rows++;
            }
            return;
        }
        case MD_BLOCK_TH:
        case MD_BLOCK_TD: {
            Block& table = stack_.back().block;
            if (table.rows.size() == 1) {
                table.alignments.push_back(align_of(static_cast<MD_BLOCK_TD_DETAIL*>(detail)->align));
            }
            block.kind = Block::Kind::paragraph;
            break;
        }
        default:
            return;
        }
        stack_.push_back({std::move(block), false});
    }

    void leave_block(MD_BLOCKTYPE type)
    {
        if (type == MD_BLOCK_HTML) {
            html_block_--;
            return;
        }
        if (html_block_ > 0) {
            return;
        }
        switch (type) {
        case MD_BLOCK_DOC:
        case MD_BLOCK_THEAD:
        case MD_BLOCK_TBODY:
        case MD_BLOCK_TR:
            return;
        case MD_BLOCK_TH:
        case MD_BLOCK_TD: {
            Inlines cell = std::move(stack_.back().block.inlines);
            stack_.pop_back();
            stack_.back().block.rows.back().push_back(std::move(cell));
            return;
        }
        default:
            close_implicit();
            close();
            return;
        }
    }

    void enter_span(MD_SPANTYPE type, void* detail)
    {
        if (html_block_ > 0) {
            return;
        }
        unsigned flag = 0;
        switch (type) {
        case MD_SPAN_EM:
            flag = italic;
            break;
        case MD_SPAN_STRONG:
            flag = bold;
            break;
        case MD_SPAN_DEL:
            flag = strikethrough;
            break;
        case MD_SPAN_CODE:
            flag = code;
            break;
        case MD_SPAN_A:
            flag = link;
            if (static_cast<MD_SPAN_A_DETAIL*>(detail)->is_autolink != 0) {
                flag |= autolink;
            }
            break;
        case MD_SPAN_IMG:
            if (image_depth_++ == 0) {
                image_ = Inline{Inline::Kind::image, "", flags(),
                                attribute_text(static_cast<MD_SPAN_IMG_DETAIL*>(detail)->src)};
            }
            break;
        default:
            break;
        }
        spans_.push_back(flag);
    }

    void leave_span(MD_SPANTYPE type)
    {
        if (html_block_ > 0) {
            return;
        }
        spans_.pop_back();
        if (type == MD_SPAN_IMG && --image_depth_ == 0) {
            target().push_back(std::move(image_));
        }
    }

    void text(MD_TEXTTYPE type, std::string_view text)
    {
        if (html_block_ > 0) {
            return;
        }
        if (stack_.back().block.kind == Block::Kind::code) {
            stack_.back().block.code += type == MD_TEXT_NULLCHAR ? "�" : clean(text, true);
            return;
        }
        if (type == MD_TEXT_HTML) {
            // An HTML comment is left out, also when it spans lines; other inline HTML stays as text.
            if (html_comment_) {
                html_comment_ = text.find("-->") == std::string_view::npos;
                return;
            }
            if (text.starts_with("<!--")) {
                html_comment_ = text.find("-->", 4) == std::string_view::npos;
                return;
            }
        } else if (html_comment_) {
            return;
        }
        switch (type) {
        case MD_TEXT_NULLCHAR:
            add_text("�");
            break;
        case MD_TEXT_ENTITY:
            add_text(decode_entity(text));
            break;
        case MD_TEXT_SOFTBR:
            add_break(Inline::Kind::soft_break);
            break;
        case MD_TEXT_BR:
            add_break(Inline::Kind::hard_break);
            break;
        default:
            add_text(clean(text, false));
            break;
        }
    }

private:
    struct Open {
        Block block;
        /** Whether it is the paragraph of the text of a tight list item. */
        bool implicit;
    };

    std::vector<Open> stack_;
    /** The flags of the spans that are open, one entry per span. */
    std::vector<unsigned> spans_;
    int html_block_ = 0;
    bool html_comment_ = false;
    bool table_head_ = false;
    int image_depth_ = 0;
    Inline image_;

    unsigned flags() const
    {
        unsigned all = 0;
        for (const unsigned flag : spans_) {
            all |= flag;
        }
        return all;
    }

    /** @brief Moves the block on top of the stack into the one below. */
    void close()
    {
        Block block = std::move(stack_.back().block);
        stack_.pop_back();
        stack_.back().block.children.push_back(std::move(block));
    }

    void close_implicit()
    {
        if (stack_.back().implicit) {
            close();
        }
    }

    /** @brief The runs that inline text goes to, opening an implicit paragraph when needed. */
    Inlines& target()
    {
        const Block::Kind kind = stack_.back().block.kind;
        if (kind != Block::Kind::paragraph && kind != Block::Kind::heading) {
            stack_.push_back({Block{Block::Kind::paragraph}, true});
        }
        return stack_.back().block.inlines;
    }

    void add_text(const std::string& text)
    {
        if (text.empty()) {
            return;
        }
        if (image_depth_ > 0) {
            image_.text += text;
            return;
        }
        Inlines& inlines = target();
        const unsigned current = flags();
        if (!inlines.empty() && inlines.back().kind == Inline::Kind::text && inlines.back().flags == current) {
            inlines.back().text += text;
        } else {
            inlines.push_back(Inline{Inline::Kind::text, text, current, ""});
        }
    }

    void add_break(Inline::Kind kind)
    {
        if (image_depth_ > 0) {
            image_.text += ' ';
            return;
        }
        target().push_back(Inline{kind, "", flags(), ""});
    }
};

int enter_block(MD_BLOCKTYPE type, void* detail, void* builder)
{
    static_cast<Builder*>(builder)->enter_block(type, detail);
    return 0;
}

int leave_block(MD_BLOCKTYPE type, void*, void* builder)
{
    static_cast<Builder*>(builder)->leave_block(type);
    return 0;
}

int enter_span(MD_SPANTYPE type, void* detail, void* builder)
{
    static_cast<Builder*>(builder)->enter_span(type, detail);
    return 0;
}

int leave_span(MD_SPANTYPE type, void*, void* builder)
{
    static_cast<Builder*>(builder)->leave_span(type);
    return 0;
}

int text(MD_TEXTTYPE type, const MD_CHAR* text, MD_SIZE size, void* builder)
{
    static_cast<Builder*>(builder)->text(type, std::string_view(text, size));
    return 0;
}

/** @brief The line at pos, without its line end, and where the next one starts. */
std::pair<std::string_view, std::size_t> line_at(std::string_view text, std::size_t pos)
{
    std::size_t end = text.find('\n', pos);
    const std::size_t next = end == std::string_view::npos ? text.size() : end + 1;
    if (end == std::string_view::npos) {
        end = text.size();
    }
    std::string_view line = text.substr(pos, end - pos);
    while (!line.empty() && (line.back() == '\r' || line.back() == ' ' || line.back() == '\t')) {
        line.remove_suffix(1);
    }
    return {line, next};
}

} // namespace

std::string_view strip_front_matter(std::string_view text)
{
    if (text.starts_with("\xEF\xBB\xBF")) {
        text.remove_prefix(3);
    }
    auto [first, pos] = line_at(text, 0);
    if (first != "---") {
        return text;
    }
    while (pos < text.size()) {
        const auto [line, next] = line_at(text, pos);
        if (line == "---" || line == "...") {
            return text.substr(next);
        }
        pos = next;
    }
    return text;
}

Document parse(std::string_view markdown)
{
    const std::string_view text = strip_front_matter(markdown);
    MD_PARSER parser{};
    parser.abi_version = 0;
    parser.flags = MD_FLAG_TABLES | MD_FLAG_STRIKETHROUGH | MD_FLAG_TASKLISTS | MD_FLAG_PERMISSIVEAUTOLINKS;
    parser.enter_block = enter_block;
    parser.leave_block = leave_block;
    parser.enter_span = enter_span;
    parser.leave_span = leave_span;
    parser.text = mdview::text;
    Builder builder;
    md_parse(text.data(), static_cast<MD_SIZE>(text.size()), &parser, &builder);
    return builder.document();
}

} // namespace mdview
