/**
 * @file render.cpp
 * @brief The renderer, see render.hpp.
 */
#include "render.hpp"

#include "document.hpp"
#include "layout.hpp"
#include "output.hpp"
#include "text.hpp"

namespace mdview {

std::string render(std::string_view markdown, const Settings& settings)
{
    const WidthLocale locale;
    return write(layout(parse(markdown), settings), settings);
}

} // namespace mdview
