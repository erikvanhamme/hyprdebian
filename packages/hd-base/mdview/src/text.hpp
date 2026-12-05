/**
 * @file text.hpp
 * @brief UTF-8 and the width of characters in the cells of a terminal.
 *
 * The widths come from wcwidth() of glibc in the locale C.UTF-8, whatever
 * the locale of the user is: a wide character (CJK, most emoji) takes two
 * cells, a combining mark none. A WidthLocale must be alive while
 * cell_width() and text_width() are called.
 */
#pragma once

#include <locale.h>

#include <string>
#include <string_view>

namespace mdview {

/** @brief Makes C.UTF-8 the locale of the thread while it lives. */
class WidthLocale {
public:
    WidthLocale();
    ~WidthLocale();
    WidthLocale(const WidthLocale&) = delete;
    WidthLocale& operator=(const WidthLocale&) = delete;

private:
    locale_t utf8_ = nullptr;
    locale_t previous_ = nullptr;
};

/** @brief Decodes UTF-8; each byte of an invalid sequence becomes U+FFFD. */
std::u32string decode_utf8(std::string_view text);

/** @brief Appends a character as UTF-8. */
void append_utf8(std::string& out, char32_t c);

/** @brief Whether a character is a control character, C0, DEL or C1. */
bool is_control(char32_t c);

/** @brief The cells a character takes: 0, 1 or 2. */
int cell_width(char32_t c);

/** @brief The cells a UTF-8 text takes. */
int text_width(std::string_view text);

} // namespace mdview
