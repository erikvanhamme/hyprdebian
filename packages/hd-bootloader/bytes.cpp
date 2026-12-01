// hyprdebian EFI bootloader: views of the bytes in assets.efi and its tables;
// see bytes.hpp.

#include "bytes.hpp"

namespace hd {

namespace {

// The size of the count, and of the offset and size of an entry.
constexpr size_t table_count_size = 4;
constexpr size_t table_entry_size = 8;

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

} // namespace hd
