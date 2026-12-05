/**
 * @file text.cpp
 * @brief UTF-8 and the width of characters, see text.hpp.
 */
#include "text.hpp"

#include <wchar.h>

namespace mdview {

WidthLocale::WidthLocale()
{
    utf8_ = newlocale(LC_CTYPE_MASK, "C.UTF-8", static_cast<locale_t>(0));
    if (utf8_ != static_cast<locale_t>(0)) {
        previous_ = uselocale(utf8_);
    }
}

WidthLocale::~WidthLocale()
{
    if (utf8_ != static_cast<locale_t>(0)) {
        uselocale(previous_);
        freelocale(utf8_);
    }
}

std::u32string decode_utf8(std::string_view text)
{
    std::u32string out;
    out.reserve(text.size());
    std::size_t i = 0;
    while (i < text.size()) {
        const auto byte = static_cast<unsigned char>(text[i]);
        int length = 0;
        char32_t c = 0;
        char32_t minimum = 0;
        if (byte < 0x80) {
            out.push_back(byte);
            i++;
            continue;
        } else if ((byte & 0xE0) == 0xC0) {
            length = 2;
            c = byte & 0x1F;
            minimum = 0x80;
        } else if ((byte & 0xF0) == 0xE0) {
            length = 3;
            c = byte & 0x0F;
            minimum = 0x800;
        } else if ((byte & 0xF8) == 0xF0) {
            length = 4;
            c = byte & 0x07;
            minimum = 0x10000;
        }
        bool valid = length > 0 && i + length <= text.size();
        for (int k = 1; valid && k < length; k++) {
            const auto next = static_cast<unsigned char>(text[i + k]);
            if ((next & 0xC0) != 0x80) {
                valid = false;
            } else {
                c = (c << 6) | (next & 0x3F);
            }
        }
        if (valid && (c < minimum || c > 0x10FFFF || (c >= 0xD800 && c <= 0xDFFF))) {
            valid = false;
        }
        if (valid) {
            out.push_back(c);
            i += length;
        } else {
            out.push_back(U'�');
            i++;
        }
    }
    return out;
}

void append_utf8(std::string& out, char32_t c)
{
    if (c < 0x80) {
        out.push_back(static_cast<char>(c));
    } else if (c < 0x800) {
        out.push_back(static_cast<char>(0xC0 | (c >> 6)));
        out.push_back(static_cast<char>(0x80 | (c & 0x3F)));
    } else if (c < 0x10000) {
        out.push_back(static_cast<char>(0xE0 | (c >> 12)));
        out.push_back(static_cast<char>(0x80 | ((c >> 6) & 0x3F)));
        out.push_back(static_cast<char>(0x80 | (c & 0x3F)));
    } else {
        out.push_back(static_cast<char>(0xF0 | (c >> 18)));
        out.push_back(static_cast<char>(0x80 | ((c >> 12) & 0x3F)));
        out.push_back(static_cast<char>(0x80 | ((c >> 6) & 0x3F)));
        out.push_back(static_cast<char>(0x80 | (c & 0x3F)));
    }
}

bool is_control(char32_t c)
{
    return c < 0x20 || (c >= 0x7F && c < 0xA0);
}

int cell_width(char32_t c)
{
    if (is_control(c)) {
        return 0;
    }
    const int width = wcwidth(static_cast<wchar_t>(c));
    // wcwidth knows nothing of characters that are not assigned yet; terminals give them a cell.
    if (width < 0) {
        return 1;
    }
    return width;
}

int text_width(std::string_view text)
{
    int width = 0;
    for (const char32_t c : decode_utf8(text)) {
        width += cell_width(c);
    }
    return width;
}

} // namespace mdview
