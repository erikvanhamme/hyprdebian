// hyprdebian EFI bootloader: views of the bytes in assets.efi, its tables and
// its compressed entries; see bytes.hpp.

#include "bytes.hpp"

#include "tinf/tinf.h"

namespace hd {

namespace {

// The size of the count, and of the offset and size of an entry.
constexpr size_t table_count_size = 4;
constexpr size_t table_entry_size = 8;

// The size of the header of a compressed entry: the inflated size.
constexpr size_t compressed_header_size = 4;

} // namespace

uint32_t read_u32_le(const uint8_t* bytes)
{
    return static_cast<uint32_t>(bytes[0]) | static_cast<uint32_t>(bytes[1]) << 8
           | static_cast<uint32_t>(bytes[2]) << 16 | static_cast<uint32_t>(bytes[3]) << 24;
}

Bytes table_entry(Bytes table, size_t index)
{
    if (table.data == nullptr || table.size < table_count_size) {
        return {};
    }
    const size_t count = read_u32_le(table.data);
    if (index >= count || (table.size - table_count_size) / table_entry_size < count) {
        return {};
    }

    const uint8_t* entry = table.data + table_count_size + index * table_entry_size;
    const size_t offset = read_u32_le(entry);
    const size_t size = read_u32_le(entry + 4);
    if (size == 0 || offset > table.size || size > table.size - offset) {
        return {};
    }
    return {table.data + offset, size};
}

size_t inflated_size(Bytes compressed)
{
    if (compressed.data == nullptr || compressed.size < compressed_header_size) {
        return 0;
    }
    return read_u32_le(compressed.data);
}

bool inflate(Bytes compressed, Bytes out)
{
    if (compressed.data == nullptr || compressed.size < compressed_header_size || out.data == nullptr) {
        return false;
    }
    if (inflated_size(compressed) != out.size || out.size > UINT32_MAX
        || compressed.size - compressed_header_size > UINT32_MAX) {
        return false;
    }
    // tinf takes the sizes as unsigned int, which is 32 bits on both targets.
    unsigned int out_size = static_cast<unsigned int>(out.size);
    const int status = tinf_uncompress(out.data, &out_size, compressed.data + compressed_header_size,
                                       static_cast<unsigned int>(compressed.size - compressed_header_size));
    return status == TINF_OK && out_size == out.size;
}

} // namespace hd
