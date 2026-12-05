/**
 * @file output.cpp
 * @brief The output of the rows, see output.hpp.
 */
#include "output.hpp"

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
            if (settings.mode == Mode::kitty && span.size.scale > 1) {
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
