/**
 * @file main.cpp
 * @brief hd-mdview: renders a markdown file once for the terminal and exits.
 *
 * main() gathers the facts of the terminal (isatty, TIOCGWINSZ, the
 * environment and the current directory), turns them into the settings
 * with resolve_settings(), reads the input, renders it with render() and
 * writes the bytes. Exit status 0
 * after rendering, 1 when the input cannot be read or the output cannot be
 * written, 2 for a bad option.
 */
#include "render.hpp"
#include "settings.hpp"

#include <sys/ioctl.h>
#include <unistd.h>

#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <filesystem>
#include <optional>
#include <string>

namespace {

std::optional<std::string> environment_value(const char* name)
{
    const char* value = std::getenv(name);
    if (value == nullptr) {
        return std::nullopt;
    }
    return std::string(value);
}

/** @brief Reads a whole file descriptor; false with errno set when a read fails. */
bool read_all(int fd, std::string& out)
{
    char buffer[65536];
    for (;;) {
        const ssize_t n = read(fd, buffer, sizeof buffer);
        if (n == 0) {
            return true;
        }
        if (n < 0) {
            if (errno == EINTR) {
                continue;
            }
            return false;
        }
        out.append(buffer, static_cast<std::size_t>(n));
    }
}

/** @brief Writes all bytes to standard output; false when that fails. */
bool write_all(const std::string& bytes)
{
    std::size_t done = 0;
    while (done < bytes.size()) {
        const ssize_t n = write(STDOUT_FILENO, bytes.data() + done, bytes.size() - done);
        if (n < 0) {
            if (errno == EINTR) {
                continue;
            }
            return false;
        }
        done += static_cast<std::size_t>(n);
    }
    return true;
}

} // namespace

int main(int argc, char** argv)
{
    mdview::Environment environment;
    for (int i = 1; i < argc; i++) {
        environment.args.emplace_back(argv[i]);
    }
    environment.term = environment_value("TERM");
    environment.kitty_window_id = environment_value("KITTY_WINDOW_ID");
    environment.no_color = environment_value("NO_COLOR");
    environment.tty = isatty(STDOUT_FILENO) == 1;
    std::error_code error;
    environment.cwd = std::filesystem::current_path(error).string();
    if (environment.tty) {
        winsize size{};
        if (ioctl(STDOUT_FILENO, TIOCGWINSZ, &size) == 0) {
            environment.window = mdview::Window{size.ws_col, size.ws_row, size.ws_xpixel, size.ws_ypixel};
        }
    }

    const auto settings = mdview::resolve_settings(environment);
    if (!settings.has_value()) {
        std::fputs(settings.error().message.c_str(), settings.error().status == 0 ? stdout : stderr);
        return settings.error().status;
    }

    std::string markdown;
    const std::string& input = settings->input;
    const std::string name = input.empty() ? "standard input" : input;
    int fd = STDIN_FILENO;
    if (!input.empty()) {
        fd = open(input.c_str(), O_RDONLY | O_CLOEXEC);
    }
    if (fd < 0 || !read_all(fd, markdown)) {
        std::fprintf(stderr, "hd-mdview: cannot read %s: %s\n", name.c_str(), std::strerror(errno));
        return 1;
    }
    if (fd != STDIN_FILENO) {
        close(fd);
    }

    if (!write_all(mdview::render(markdown, *settings))) {
        if (errno == EPIPE) {
            return 0;
        }
        std::fprintf(stderr, "hd-mdview: cannot write the output: %s\n", std::strerror(errno));
        return 1;
    }
    return 0;
}
