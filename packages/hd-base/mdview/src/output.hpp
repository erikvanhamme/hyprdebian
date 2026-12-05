/**
 * @file output.hpp
 * @brief The output: the rows of the layout as the bytes of the mode.
 *
 * With styles, a span in a style of its own is preceded by its SGR sequence,
 * with the foreground colours of the 16-colour palette only and never a
 * background colour, and every row ends in a reset of the styles. Without
 * styles, in text mode or with NO_COLOR, no escape sequence is written.
 */
#pragma once

#include "layout.hpp"
#include "settings.hpp"

#include <string>

namespace mdview {

/** @brief The bytes of the rows, each row ended by a line end. */
std::string write(const Rows& rows, const Settings& settings);

} // namespace mdview
