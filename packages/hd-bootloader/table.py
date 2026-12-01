"""Writes the tables of assets.efi, the sections with an entry per menu row, which the bootloader
reads with table_entry of bytes.cpp: .slots, and .labels of the frontends.

With one section per kind of data, the number of sections of assets.efi stays the same whatever
the number of kernels: the firmware of a Dell laptop refused assets.efi under Secure Boot with 31
sections. All numbers are 32-bit little-endian unsigned integers:

    count                     the number of entries
    count x (offset, size)    where each entry is, offset from the start of the section
    the entries               each starting at a multiple of ALIGNMENT

An entry can be empty; the bootloader then takes it as missing.
"""

import struct

# The entries start at a multiple of this, so that the numbers in their headers are aligned.
ALIGNMENT = 8


def pack(entries):
    """Returns the table with the given entries, a list of bytes, in that order."""
    header_size = 4 + 8 * len(entries)
    offset = header_size
    places = []
    data = bytearray()
    for entry in entries:
        offset += -offset % ALIGNMENT
        places.append((offset, len(entry)))
        data += bytes(offset - header_size - len(data))
        data += entry
        offset += len(entry)
    header = struct.pack("<I", len(entries))
    for place in places:
        header += struct.pack("<II", *place)
    return header + bytes(data)
