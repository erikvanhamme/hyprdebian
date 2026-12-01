// The tests of table_entry of bytes.cpp, which reads the tables of assets.efi:
// the entries of a valid table, an empty entry, an index past the count, and
// tables whose header or entries do not lie within them, as on an ESP that
// someone changed. With the path of a table that tests/pack_table.py wrote
// with table.py, it also checks that it reads back the entries of that table.
//
// make test in the package directory compiles and runs it; it prints a line
// for every check that fails and exits with 1 when one did.

#include "bytes.hpp"

#include <cstdio>
#include <cstring>

using hd::Bytes;
using hd::table_entry;

namespace {

int failures = 0;

// Counts and prints a check that fails.
void check(bool ok, const char* what)
{
    if (!ok) {
        ++failures;
        std::printf("FAIL: %s\n", what);
    }
}

// True if the entry holds exactly size bytes equal to data.
bool holds(Bytes entry, const void* data, size_t size)
{
    return entry.data != nullptr && entry.size == size && std::memcmp(entry.data, data, size) == 0;
}

void put_u32(uint8_t* out, uint32_t value)
{
    out[0] = static_cast<uint8_t>(value);
    out[1] = static_cast<uint8_t>(value >> 8);
    out[2] = static_cast<uint8_t>(value >> 16);
    out[3] = static_cast<uint8_t>(value >> 24);
}

// A table of 3 entries, "ab", empty and "cde", built by hand as table.py
// writes it: the header of 28 bytes, then the entries at multiples of 8.
struct Table {
    uint8_t bytes[48] = {};

    Table()
    {
        put_u32(bytes, 3);
        put_u32(bytes + 4, 32);
        put_u32(bytes + 8, 2);
        put_u32(bytes + 12, 40);
        put_u32(bytes + 16, 0);
        put_u32(bytes + 20, 40);
        put_u32(bytes + 24, 3);
        std::memcpy(bytes + 32, "ab", 2);
        std::memcpy(bytes + 40, "cde", 3);
    }

    Bytes view(size_t size = 43) { return {bytes, size}; }
};

void test_valid()
{
    Table table;
    check(holds(table_entry(table.view(), 0), "ab", 2), "entry 0 is ab");
    check(table_entry(table.view(), 1).size == 0, "entry 1 is empty");
    check(holds(table_entry(table.view(), 2), "cde", 3), "entry 2 is cde");
    check(table_entry(table.view(), 3).size == 0, "there is no entry 3");
    check(table_entry(table.view(), static_cast<size_t>(-1)).size == 0, "there is no entry SIZE_MAX");
    check(holds(table_entry(table.view(sizeof(table.bytes)), 2), "cde", 3), "padding after the entries is ignored");
}

void test_no_table()
{
    Table table;
    check(table_entry({}, 0).size == 0, "no section has no entries");
    check(table_entry({nullptr, 8}, 0).size == 0, "a null section has no entries");
    check(table_entry(table.view(3), 0).size == 0, "a section shorter than the count has no entries");

    uint8_t empty[4] = {};
    check(table_entry({empty, sizeof(empty)}, 0).size == 0, "a table of 0 entries has no entry 0");
}

void test_bad_header()
{
    // The header of 3 entries needs 28 bytes.
    Table table;
    check(table_entry(table.view(27), 0).size == 0, "a header past the end gives no entries");

    // A count so large that count * 8 would overflow 32 bits.
    Table huge;
    put_u32(huge.bytes, 0xffffffff);
    check(table_entry(huge.view(), 0).size == 0, "a count past the end gives no entries");
    check(table_entry(huge.view(), 0x20000001).size == 0, "an index past the end gives no entry");
}

void test_bad_entries()
{
    Table table;
    check(table_entry(table.view(42), 2).size == 0, "an entry that ends past the end is not read");
    check(holds(table_entry(table.view(42), 0), "ab", 2), "the entries before it still are");

    Table offset;
    put_u32(offset.bytes + 4, 44);
    check(table_entry(offset.view(), 0).size == 0, "an entry that starts past the end is not read");

    Table wrap;
    put_u32(wrap.bytes + 4, 32);
    put_u32(wrap.bytes + 8, 0xfffffff0);
    check(table_entry(wrap.view(), 0).size == 0, "a size that wraps around is not read");
}

// The entries of ENTRIES in tests/pack_table.py.
void test_packed(const char* path)
{
    std::FILE* file = std::fopen(path, "rb");
    if (file == nullptr) {
        check(false, "the table of pack_table.py can be opened");
        return;
    }
    static uint8_t data[4096];
    const size_t size = std::fread(data, 1, sizeof(data), file);
    const bool whole = std::feof(file) != 0;
    std::fclose(file);
    check(whole, "the table of pack_table.py fits in the buffer");

    const Bytes table = {data, size};
    const char slot[] = "HyprDebian-Kernel-7.2.15-hddesktopdbd6cd.efi 1";
    check(holds(table_entry(table, 0), slot, sizeof(slot) - 1), "packed entry 0 is the slot");
    check(table_entry(table, 1).size == 0, "packed entry 1 is empty");
    check(holds(table_entry(table, 2), "x", 1), "packed entry 2 is x");

    uint8_t label[1000] = {};
    for (size_t i = 0; i < 768; ++i) {
        label[i] = static_cast<uint8_t>(i);
    }
    check(holds(table_entry(table, 3), label, sizeof(label)), "packed entry 3 is the label of 1000 bytes");
    check(table_entry(table, 4).size == 0, "there is no packed entry 4");

    const size_t filled[] = {0, 2, 3};
    for (size_t index : filled) {
        check((table_entry(table, index).data - data) % 8 == 0, "packed entries start at multiples of 8");
    }
}

} // namespace

int main(int argc, char** argv)
{
    test_valid();
    test_no_table();
    test_bad_header();
    test_bad_entries();
    if (argc > 1) {
        test_packed(argv[1]);
    }

    if (failures != 0) {
        std::printf("%d checks failed\n", failures);
        return 1;
    }
    std::printf("test_table: all checks passed\n");
    return 0;
}
