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
            out += span.text;
        }
        if (settings.styled) {
            out += "\x1b[0m";
        }
        out += '\n';
    }
    return out;
}

} // namespace mdview
