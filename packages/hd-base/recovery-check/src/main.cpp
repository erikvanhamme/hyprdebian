/**
 * @file main.cpp
 * @brief hd-recovery-check: checks the recovery password against its yescrypt hash.
 *
 * hd-recovery, the script of init-top of hd-base, runs it in the initrd for the shell of the
 * recovery rows of the boot menu, and the initramfs-tools hook of hd-base runs it when it builds
 * the initrd, to check that it works there. It hashes the password with crypt(3) of libxcrypt,
 * the library hd-harden --recpwd makes the hash with, so every hash of hd-harden can be checked.
 *
 *     hd-recovery-check HASHFILE
 *
 * It reads one line from standard input, the password, without its newline, hashes it with
 * crypt_rn() with the hash in HASHFILE as the setting, and compares the result with that hash in
 * constant time. Exit status 0 when they match, 1 when they do not, and 2 when the password cannot
 * be checked: a bad call, a HASHFILE that cannot be read or holds no yescrypt hash, or a crypt_rn()
 * that fails. A password longer than libxcrypt takes, or with a NUL byte, cannot be the one hashed,
 * so it does not match.
 *
 * It uses no part of libstdc++ that is not in its headers, so it links to libcrypt and libc alone,
 * which copy_exec puts in the initrd with it.
 */
#include <crypt.h>
#include <fcntl.h>
#include <unistd.h>

#include <array>
#include <cerrno>
#include <cstddef>
#include <cstdio>
#include <cstring>
#include <string_view>

namespace {

constexpr int MATCH = 0;
constexpr int NO_MATCH = 1;
constexpr int ERROR = 2;

// The prefix of a yescrypt hash of crypt(3).
constexpr std::string_view YESCRYPT = "$y$";
// The longest password libxcrypt takes: it refuses one of CRYPT_MAX_PASSPHRASE_SIZE bytes or more.
constexpr std::size_t MAX_PASSWORD = CRYPT_MAX_PASSPHRASE_SIZE - 1;
// The longest hash file: a hash of crypt(3) is at most CRYPT_OUTPUT_SIZE - 1 characters, and the
// file has a newline after it.
constexpr std::size_t HASH_FILE_SIZE = CRYPT_OUTPUT_SIZE;

// The output of crypt_rn and its scratch space; large, so not on the stack.
crypt_data crypt_scratch;

void error(const char* message)
{
    std::fprintf(stderr, "hd-recovery-check: %s\n", message);
}

// Whether the character is one of those of a hash of crypt(3).
bool is_hash_character(char c)
{
    return (c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || c == '.'
        || c == '/' || c == '$';
}

// Reads up to size bytes of the file descriptor into buffer, until the end of the file; returns
// the number read, or -1 on an error.
ssize_t read_all(int fd, char* buffer, std::size_t size)
{
    std::size_t total = 0;
    while (total < size) {
        ssize_t n = read(fd, buffer + total, size - total);
        if (n < 0) {
            if (errno == EINTR) {
                continue;
            }
            return -1;
        }
        if (n == 0) {
            break;
        }
        total += static_cast<std::size_t>(n);
    }
    return static_cast<ssize_t>(total);
}

// Reads the hash of the file into hash, as a string with a NUL after it: one line of the
// characters of crypt(3), which starts with the prefix of yescrypt, with or without a newline.
bool read_hash(const char* path, std::array<char, HASH_FILE_SIZE + 1>& hash)
{
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        error("cannot open the hash file.");
        return false;
    }
    // One byte more than fits, to tell a file that is too long.
    ssize_t n = read_all(fd, hash.data(), hash.size());
    close(fd);
    if (n < 0) {
        error("cannot read the hash file.");
        return false;
    }
    auto length = static_cast<std::size_t>(n);
    if (length > HASH_FILE_SIZE) {
        error("the hash file holds no yescrypt hash.");
        return false;
    }
    if (length > 0 && hash[length - 1] == '\n') {
        length--;
    }
    hash[length] = '\0';
    std::string_view text(hash.data(), length);
    bool valid = text.size() > YESCRYPT.size() && text.starts_with(YESCRYPT);
    for (char c : text) {
        if (!is_hash_character(c)) {
            valid = false;
        }
    }
    if (!valid) {
        error("the hash file holds no yescrypt hash.");
        return false;
    }
    return true;
}

// Reads the password, one line of standard input without its newline, into password, as a string
// with a NUL after it. Returns ERROR when standard input cannot be read, NO_MATCH when the line is
// longer than libxcrypt takes or holds a NUL byte, and MATCH otherwise.
int read_password(std::array<char, MAX_PASSWORD + 1>& password)
{
    std::size_t length = 0;
    bool fits = true;
    for (;;) {
        char c;
        ssize_t n = read(STDIN_FILENO, &c, 1);
        if (n < 0) {
            if (errno == EINTR) {
                continue;
            }
            error("cannot read the password.");
            return ERROR;
        }
        if (n == 0 || c == '\n') {
            break;
        }
        if (c == '\0' || length == MAX_PASSWORD) {
            fits = false;
            continue;
        }
        password[length++] = c;
    }
    password[length] = '\0';
    if (!fits) {
        return NO_MATCH;
    }
    return MATCH;
}

// Whether the two strings are the same, in a time that depends on the length of expected alone.
bool same_in_constant_time(const char* computed, std::string_view expected)
{
    std::size_t computed_length = strnlen(computed, CRYPT_OUTPUT_SIZE);
    unsigned char difference = computed_length == expected.size() ? 0 : 1;
    for (std::size_t i = 0; i < expected.size(); i++) {
        char c = i < computed_length ? computed[i] : '\0';
        difference |= static_cast<unsigned char>(c ^ expected[i]);
    }
    return difference == 0;
}

int check(const char* hash_path)
{
    std::array<char, HASH_FILE_SIZE + 1> hash{};
    if (!read_hash(hash_path, hash)) {
        return ERROR;
    }
    std::array<char, MAX_PASSWORD + 1> password{};
    int status = read_password(password);
    if (status != MATCH) {
        explicit_bzero(password.data(), password.size());
        return status;
    }
    const char* computed
        = crypt_rn(password.data(), hash.data(), &crypt_scratch, sizeof crypt_scratch);
    explicit_bzero(password.data(), password.size());
    if (computed == nullptr || computed[0] == '*') {
        explicit_bzero(&crypt_scratch, sizeof crypt_scratch);
        error("libcrypt cannot hash the password.");
        return ERROR;
    }
    bool same = same_in_constant_time(computed, std::string_view(hash.data()));
    explicit_bzero(&crypt_scratch, sizeof crypt_scratch);
    return same ? MATCH : NO_MATCH;
}

} // namespace

int main(int argc, char** argv)
{
    if (argc != 2) {
        error("usage: hd-recovery-check HASHFILE");
        return ERROR;
    }
    return check(argv[1]);
}
