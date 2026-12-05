/**
 * @file render.hpp
 * @brief The renderer: markdown in, the bytes for the terminal out.
 *
 * render() is the seam that the tests drive: it parses the markdown into the
 * document model, lays it out and writes the rows in the mode of the
 * settings. It does no terminal I/O.
 */
#pragma once

#include "settings.hpp"

#include <string>
#include <string_view>

namespace mdview {

/** @brief Renders markdown for the settings. */
std::string render(std::string_view markdown, const Settings& settings);

} // namespace mdview
