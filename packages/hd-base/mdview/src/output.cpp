/**
 * @file output.cpp
 * @brief The output of the rows, see output.hpp.
 */
#include "output.hpp"

#include <string_view>

namespace mdview {

namespace {

/** @brief The SGR sequence of a style, which resets the attributes of the one before. */
std::string sgr(const Style& style)
{
    std::string out = "\x1b[0";
    if (style.bold) {
        out += ";1";
    }
    if (style.italic) {
        out += ";3";
    }
    if (style.underline) {
        out += ";4";
    }
    if (style.strikethrough) {
        out += ";9";
    }
    if (style.colour >= 0 && style.colour < 8) {
        out += ";" + std::to_string(30 + style.colour);
    } else if (style.colour >= 8 && style.colour < 16) {
        out += ";" + std::to_string(90 + style.colour - 8);
    }
    out += "m";
    return out;
}

/** @brief The OSC 66 sequence of the text sizing protocol for a scaled span. */
std::string scaled(const Span& span)
{
    std::string out = "\x1b]66;s=" + std::to_string(span.size.scale);
    if (span.size.denominator > 0) {
        out += ":n=" + std::to_string(span.size.numerator) + ":d=" + std::to_string(span.size.denominator);
    }
    if (span.size.width > 0) {
        out += ":w=" + std::to_string(span.size.width);
    }
    out += ";" + span.text + "\x1b\\";
    return out;
}

/** @brief Base64 of bytes, as the payload of the graphics protocol. */
std::string base64(std::string_view bytes)
{
    static constexpr char digits[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    std::string out;
    std::size_t i = 0;
    for (; i + 2 < bytes.size(); i += 3) {
        const unsigned v = (static_cast<unsigned char>(bytes[i]) << 16) |
                           (static_cast<unsigned char>(bytes[i + 1]) << 8) | static_cast<unsigned char>(bytes[i + 2]);
        out += digits[(v >> 18) & 63];
        out += digits[(v >> 12) & 63];
        out += digits[(v >> 6) & 63];
        out += digits[v & 63];
    }
    if (i < bytes.size()) {
        unsigned v = static_cast<unsigned char>(bytes[i]) << 16;
        if (i + 1 < bytes.size()) {
            v |= static_cast<unsigned char>(bytes[i + 1]) << 8;
        }
        out += digits[(v >> 18) & 63];
        out += digits[(v >> 12) & 63];
        out += i + 1 < bytes.size() ? digits[(v >> 6) & 63] : '=';
        out += '=';
    }
    return out;
}

/**
 * @brief The command of the graphics protocol that shows an image: kitty
 *        reads the PNG from its path (t=f, f=100), and shows it at the cursor
 *        (a=T), scaled to its columns when it has them, without moving the
 *        cursor (C=1) and without a response (q=2).
 */
std::string graphics(const Image& image)
{
    std::string out = "\x1b_Ga=T,t=f,f=100,q=2,C=1";
    if (image.columns > 0) {
        out += ",c=" + std::to_string(image.columns);
    }
    out += ";" + base64(image.path) + "\x1b\\";
    return out;
}

} // namespace

std::string write(const Rows& rows, const Settings& settings)
{
    std::string out;
    for (const Row& row : rows) {
        Style current;
        for (const Span& span : row.spans) {
            if (settings.styled && !(span.style == current)) {
                out += sgr(span.style);
                current = span.style;
            }
            if (span.image.has_value()) {
                if (settings.mode == Mode::kitty) {
                    out += graphics(*span.image);
                }
            } else if (settings.mode == Mode::kitty && span.size.scale > 1) {
                out += scaled(span);
            } else {
                out += span.text;
            }
        }
        if (settings.styled) {
            out += "\x1b[0m";
        }
        out += '\n';
    }
    return out;
}

} // namespace mdview
