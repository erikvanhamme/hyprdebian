/**
 * @file image.cpp
 * @brief The images of a document, see image.hpp.
 */
#include "image.hpp"

#include <algorithm>
#include <cctype>
#include <cstdint>
#include <filesystem>
#include <fstream>

namespace mdview {

namespace {

/** @brief The most rows an image may take; a taller one is not shown. */
constexpr long long max_rows = 1000;

/** @brief The size of a PNG in pixels. */
struct PngSize {
    long long width = 0;
    long long height = 0;
};

/** @brief Whether a source is a URL: a scheme such as https: or file:, or a start of //. */
bool is_remote(std::string_view source)
{
    if (source.starts_with("//")) {
        return true;
    }
    if (source.empty() || !std::isalpha(static_cast<unsigned char>(source[0]))) {
        return false;
    }
    for (const char c : source.substr(1)) {
        if (c == ':') {
            return true;
        }
        if (!std::isalnum(static_cast<unsigned char>(c)) && c != '+' && c != '-' && c != '.') {
            return false;
        }
    }
    return false;
}

int hex_value(char c)
{
    if (c >= '0' && c <= '9') {
        return c - '0';
    }
    if (c >= 'a' && c <= 'f') {
        return c - 'a' + 10;
    }
    if (c >= 'A' && c <= 'F') {
        return c - 'A' + 10;
    }
    return -1;
}

/** @brief Decodes the %XX escapes of a source; nothing when one decodes to a NUL. */
std::optional<std::string> percent_decode(std::string_view source)
{
    std::string out;
    for (std::size_t i = 0; i < source.size(); i++) {
        if (source[i] == '%' && i + 2 < source.size()) {
            const int high = hex_value(source[i + 1]);
            const int low = hex_value(source[i + 2]);
            if (high >= 0 && low >= 0) {
                const char c = static_cast<char>(high * 16 + low);
                if (c == '\0') {
                    return std::nullopt;
                }
                out.push_back(c);
                i += 2;
                continue;
            }
        }
        out.push_back(source[i]);
    }
    return out;
}

std::uint32_t big_endian(const unsigned char* bytes)
{
    return (std::uint32_t{bytes[0]} << 24) | (std::uint32_t{bytes[1]} << 16) | (std::uint32_t{bytes[2]} << 8) |
           std::uint32_t{bytes[3]};
}

/**
 * @brief The size of a PNG file from its IHDR chunk: the signature, then the
 *        chunk of 13 bytes named IHDR, with the width and the height, each
 *        from 1 to 2^31 - 1. Nothing for a file that is not a regular file or
 *        does not start that way.
 */
std::optional<PngSize> png_size(const std::filesystem::path& path)
{
    std::error_code error;
    if (!std::filesystem::is_regular_file(path, error)) {
        return std::nullopt;
    }
    std::ifstream file(path, std::ios::binary);
    unsigned char header[24];
    if (!file.read(reinterpret_cast<char*>(header), sizeof header)) {
        return std::nullopt;
    }
    constexpr unsigned char signature[8] = {0x89, 'P', 'N', 'G', '\r', '\n', 0x1a, '\n'};
    for (std::size_t i = 0; i < sizeof signature; i++) {
        if (header[i] != signature[i]) {
            return std::nullopt;
        }
    }
    if (big_endian(header + 8) != 13 || header[12] != 'I' || header[13] != 'H' || header[14] != 'D' ||
        header[15] != 'R') {
        return std::nullopt;
    }
    const std::uint32_t width = big_endian(header + 16);
    const std::uint32_t height = big_endian(header + 20);
    if (width == 0 || height == 0 || width > 0x7fffffffu || height > 0x7fffffffu) {
        return std::nullopt;
    }
    return PngSize{width, height};
}

/** @brief a / b rounded up, for positive numbers. */
long long ceil_div(long long a, long long b)
{
    return (a + b - 1) / b;
}

} // namespace

std::optional<Image> place_image(std::string_view source, const Settings& settings, int width)
{
    if (settings.mode != Mode::kitty || settings.cell_width <= 0 || settings.cell_height <= 0 || width < 1 ||
        source.empty() || is_remote(source)) {
        return std::nullopt;
    }
    const std::optional<std::string> decoded = percent_decode(source);
    if (!decoded.has_value()) {
        return std::nullopt;
    }
    const std::filesystem::path path = (std::filesystem::path(settings.image_dir) / *decoded).lexically_normal();
    const std::optional<PngSize> size = png_size(path);
    if (!size.has_value()) {
        return std::nullopt;
    }
    const long long cell_width = settings.cell_width;
    const long long cell_height = settings.cell_height;
    Image image{path.string()};
    long long rows = 0;
    if (ceil_div(size->width, cell_width) > width) {
        // Scaled down to the width: kitty keeps the aspect ratio and takes the rows of that height.
        image.columns = width;
        rows = ceil_div(size->height * width * cell_width, size->width * cell_height);
    } else {
        rows = ceil_div(size->height, cell_height);
    }
    if (rows > max_rows) {
        return std::nullopt;
    }
    image.rows = static_cast<int>(std::max(rows, 1LL));
    return image;
}

} // namespace mdview
