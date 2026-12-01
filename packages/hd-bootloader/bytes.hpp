// hyprdebian EFI bootloader: views of the bytes in assets.efi and the tables
// that hold the data of the menu rows.
//
// Nothing here uses UEFI, so tests/test_table.cpp compiles it for the
// computer that runs make test.
//
// A table is a section of assets.efi that holds several entries, such as
// .slots with the UKI of each menu row and .labels with the labels of the
// frontend; table.py writes them. With one section per kind of data, the
// number of sections of assets.efi stays the same whatever the number of
// kernels: the firmware of a Dell laptop refused assets.efi under Secure
// Boot with 31 sections. All numbers are 32-bit little-endian unsigned
// integers:
//
//     count                     the number of entries
//     count x (offset, size)    where each entry is, offset from the start
//                               of the section
//     the entries
//
// An entry can be empty, as when a frontend has nothing for a row.

#pragma once

#include <stddef.h>
#include <stdint.h>

namespace hd {

// A view of a block of bytes in memory.
struct Bytes {
    uint8_t* data = nullptr;
    size_t size = 0;
};

uint32_t read_u32_le(const uint8_t* bytes);

// Returns entry index of a table. Returns empty Bytes if the table has no
// such entry, if it is empty, or if its header or the place of that entry does not lie
// within it. The assets come from a partition anyone with root or physical
// access can write, so every number is checked against the size of the
// table.
Bytes table_entry(Bytes table, size_t index);

} // namespace hd
