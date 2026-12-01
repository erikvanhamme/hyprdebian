// The tests of inflated_size and inflate of bytes.cpp, which inflate the
// compressed images of assets.efi with tinf: a stored block made by hand,
// streams that end early or inflate to more or less than their header says,
// and entries without a header, as on an ESP that someone changed. With the
// path of an image that tests/pack_image.py wrote as the graphical frontend
// writes its images, it also inflates that and checks every pixel.
//
// make test in the package directory compiles and runs it; it prints a line
// for every check that fails and exits with 1 when one did.

#include "bytes.hpp"

#include <cstdio>
#include <cstring>
#include <vector>

using hd::Bytes;
using hd::inflate;
using hd::inflated_size;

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

uint32_t read_u32(const uint8_t* bytes)
{
    return static_cast<uint32_t>(bytes[0]) | static_cast<uint32_t>(bytes[1]) << 8
           | static_cast<uint32_t>(bytes[2]) << 16 | static_cast<uint32_t>(bytes[3]) << 24;
}

// "hello" as a compressed entry: the size 5, then one final stored block of
// deflate: the header bits 1 (final) and 00 (stored), the length 5 and its
// complement, and the bytes.
const uint8_t hello[] = {5, 0, 0, 0, 0x01, 0x05, 0x00, 0xfa, 0xff, 'h', 'e', 'l', 'l', 'o'};

// The bytes after out, which inflate must never write.
constexpr size_t guard_size = 16;
constexpr uint8_t guard = 0xa5;

// Inflates compressed into a buffer of out_size bytes with a guard after it.
// Returns what inflate returns; intact is false when it wrote past out_size.
bool inflate_guarded(Bytes compressed, size_t out_size, std::vector<uint8_t>& out, bool& intact)
{
    out.assign(out_size + guard_size, guard);
    const bool ok = inflate(compressed, {out.data(), out_size});
    intact = true;
    for (size_t i = out_size; i < out.size(); ++i) {
        intact = intact && out[i] == guard;
    }
    return ok;
}

void test_stored()
{
    uint8_t entry[sizeof(hello)];
    std::memcpy(entry, hello, sizeof(hello));
    const Bytes compressed = {entry, sizeof(entry)};
    std::vector<uint8_t> out;
    bool intact = false;

    check(inflated_size(compressed) == 5, "the inflated size of hello is 5");
    check(inflate_guarded(compressed, 5, out, intact) && std::memcmp(out.data(), "hello", 5) == 0,
          "hello inflates to hello");
    check(intact, "hello writes nothing past its 5 bytes");

    entry[0] = 4;
    check(!inflate_guarded(compressed, 4, out, intact), "a stream longer than its header fails");
    check(intact, "a stream longer than its header writes nothing past the out buffer");

    entry[0] = 6;
    check(!inflate_guarded(compressed, 6, out, intact), "a stream shorter than its header fails");
    entry[0] = 5;

    check(!inflate_guarded(compressed, 6, out, intact), "an out buffer larger than the header fails");
    check(!inflate_guarded(compressed, 4, out, intact), "an out buffer smaller than the header fails");
    check(intact, "a small out buffer is not written past");

    check(!inflate_guarded({entry, sizeof(entry) - 2}, 5, out, intact), "a stream that ends early fails");
    check(!inflate_guarded({entry, 4}, 5, out, intact), "a header without a stream fails");

    entry[7] = 0xfb;
    check(!inflate_guarded(compressed, 5, out, intact), "a stored block with a wrong complement fails");
    entry[7] = 0xfa;

    entry[4] = 0x07;
    check(!inflate_guarded(compressed, 5, out, intact), "a block of type 3 fails");
}

void test_no_header()
{
    std::vector<uint8_t> out(8);
    check(inflated_size({}) == 0, "no entry has no inflated size");
    check(inflated_size({const_cast<uint8_t*>(hello), 3}) == 0, "an entry of 3 bytes has no inflated size");
    check(!inflate({}, {out.data(), 0}), "no entry does not inflate");
    check(!inflate({const_cast<uint8_t*>(hello), 3}, {out.data(), 0}), "an entry of 3 bytes does not inflate");
    check(!inflate({const_cast<uint8_t*>(hello), sizeof(hello)}, {nullptr, 5}), "nothing inflates into no memory");
}

// The image of pack_image.py: keep these the same.
constexpr uint32_t width = 640;
constexpr uint32_t height = 360;

// The B, G, R and A of the pixel at x, y, as pixel of pack_image.py makes
// its R, G, B and A and png2bin.py stores them.
void expected_pixel(uint32_t x, uint32_t y, uint8_t (&bgra)[4])
{
    if (y % 90 < 30) {
        bgra[0] = 0x22;
        bgra[1] = 0x14;
        bgra[2] = 0x07;
        bgra[3] = 0xcc;
        return;
    }
    const uint32_t noise = (x * 2654435761u) ^ (y * 40503u);
    bgra[0] = static_cast<uint8_t>(noise >> 13);
    bgra[1] = static_cast<uint8_t>(y);
    bgra[2] = static_cast<uint8_t>(x);
    bgra[3] = static_cast<uint8_t>(x + y);
}

void test_packed(const char* path)
{
    std::FILE* file = std::fopen(path, "rb");
    if (file == nullptr) {
        check(false, "the image of pack_image.py can be opened");
        return;
    }
    std::vector<uint8_t> compressed;
    uint8_t chunk[65536];
    size_t read = 0;
    while ((read = std::fread(chunk, 1, sizeof(chunk), file)) != 0) {
        compressed.insert(compressed.end(), chunk, chunk + read);
    }
    std::fclose(file);

    const Bytes entry = {compressed.data(), compressed.size()};
    const size_t size = inflated_size(entry);
    check(size == 8 + static_cast<size_t>(width) * height * 4, "the packed image inflates to its header and pixels");
    check(compressed.size() < size, "the packed image is compressed");

    std::vector<uint8_t> out;
    bool intact = false;
    if (!inflate_guarded(entry, size, out, intact)) {
        check(false, "the packed image inflates");
        return;
    }
    check(intact, "the packed image writes nothing past its size");
    check(read_u32(out.data()) == width && read_u32(out.data() + 4) == height,
          "the packed image has its width and height");

    size_t wrong = 0;
    for (uint32_t y = 0; y < height; ++y) {
        for (uint32_t x = 0; x < width; ++x) {
            uint8_t bgra[4];
            expected_pixel(x, y, bgra);
            if (std::memcmp(out.data() + 8 + (static_cast<size_t>(y) * width + x) * 4, bgra, 4) != 0) {
                ++wrong;
            }
        }
    }
    check(wrong == 0, "every pixel of the packed image is as pack_image.py made it");

    check(!inflate({compressed.data(), compressed.size() / 2}, {out.data(), size}),
          "half of the packed image does not inflate");
}

} // namespace

int main(int argc, char** argv)
{
    test_stored();
    test_no_header();
    if (argc > 1) {
        test_packed(argv[1]);
    }

    if (failures != 0) {
        std::printf("%d checks failed\n", failures);
        return 1;
    }
    std::printf("test_inflate: all checks passed\n");
    return 0;
}
