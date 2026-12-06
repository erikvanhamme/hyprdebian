/**
 * @file image.hpp
 * @brief The images of a document: which can be shown in kitty, and the
 *        cells they take.
 *
 * Only local PNG files are shown, and only in kitty mode, with the graphics
 * protocol of kitty, which reads and decodes the file itself. The renderer
 * reads no more of a file than the header of its PNG: the signature and the
 * size in pixels of the IHDR chunk. Nothing is ever fetched over the network.
 */
#pragma once

#include "settings.hpp"

#include <optional>
#include <string>
#include <string_view>

namespace mdview {

/** @brief An image placed in the layout, for the graphics protocol of kitty. */
struct Image {
    /** @brief The path of the PNG file, as kitty reads it. */
    std::string path;
    /** @brief The columns it is scaled down to, or 0 when it is shown at its own size. */
    int columns = 0;
    /** @brief The rows it takes. */
    int rows = 1;

    bool operator==(const Image&) const = default;
};

/**
 * @brief Places the image of a source, or nothing when it cannot be shown.
 *
 * It is shown in kitty mode only, when the size of a cell is known, and the
 * source is the path of a PNG file, relative to the image directory of the
 * settings, with its %XX escapes decoded. A source with a scheme, such as
 * https:, or one that starts with //, is never shown. An image wider than the
 * width is scaled down to it, never up; one that would take more than 1000
 * rows is not shown.
 */
std::optional<Image> place_image(std::string_view source, const Settings& settings, int width);

} // namespace mdview
