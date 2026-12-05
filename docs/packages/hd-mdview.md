## Introduction
`hd-mdview` shows a markdown file readably in the terminal: the doc pages of the packages, the ADRs, the skills and the other docs of this repository, on every system, servers included. It is a part of [hd-base](hd-base.md), written in C++23 on top of md4c from Debian, its only library besides libstdc++; see [ADR 0003](../adr/0003-markdown-renderer-in-hd-base.md) for why.

```
hd-mdview [--width N] [--ragged] [--plain] [FILE]
```

It reads `FILE`, or standard input when there is none or it is `-`, renders it once for the width of the window, writes it to standard output and exits, as `cat` does. There is no pager, no alternate screen and no key handling: a long document scrolls and stays in the scrollback of kitty. To page through it, use `hd-mdview --plain FILE | less -R`.

`hd-base` comes with the man page `man hd-mdview`.

## Building the package
hd-mdview is part of the package `hd-base`, built from `packages/hd-base`; see [hd-base](hd-base.md#building-the-package). `make deb` compiles it with `mdview/build.sh` in a container of the build image of each suite, `hd-build:trixie` and `hd-build:unstable`, with the hardening flags of Debian, strips it and has `dpkg-shlibdeps` find its Depends, so each suite gets a binary for its own libraries. The trixie image has GCC 14, so the code stays within the C++23 that GCC 14 supports.

The files involved are:
```
packages/hd-base/mdview/build.sh
packages/hd-base/mdview/src/main.cpp
packages/hd-base/mdview/src/settings.cpp
packages/hd-base/mdview/src/document.cpp
packages/hd-base/mdview/src/layout.cpp
packages/hd-base/mdview/src/output.cpp
packages/hd-base/mdview/src/render.cpp
packages/hd-base/mdview/src/text.cpp
packages/hd-base/tests/test_mdview_settings.cpp
packages/hd-base/tests/test_mdview_render.cpp
packages/hd-base/tests/mdview/
packages/hd-base/man/hd-mdview.1
buildenv/Dockerfile
```

| File | |
| --- | --- |
| `main.cpp` | Reads the facts of the terminal (`isatty`, `TIOCGWINSZ`, the environment) and the input, calls the two below, writes the bytes and exits with the status. Not tested; it stays thin. |
| `settings.cpp` | The settings resolution: the arguments, the environment and the terminal into the settings of a render, or the exit status and message of a bad call. Tested by `test_mdview_settings.cpp`. |
| `render.cpp` | `render(text, settings)`: the document model, the layout and the output together, without terminal I/O. Tested by `test_mdview_render.cpp`. |
| `document.cpp` | The document model: the parse of md4c as a tree of blocks and inline runs. |
| `layout.cpp` | The layout: the line breaker and justification, into rows of styled text. |
| `output.cpp` | The rows as the bytes of the mode. |
| `text.cpp` | UTF-8 and the widths of characters, from `wcwidth` of glibc in the locale `C.UTF-8`. |

`make test` in `packages/hd-base` runs the Python tests, then compiles the C++ tests in a container of `hd-build:unstable` and runs them on the computer itself, which needs `libmd4c0`, see [Build requirements](../HyprDebian/Build%20requirements.md). They test through the two seams only, `render` and the settings resolution, so the modules behind them can change without changing a test:
- `test_mdview_render.cpp` renders each fixture `tests/mdview/<name>.md` with fixed settings and compares it byte for byte with `tests/mdview/<name>.<variant>.out`. Next to that it checks that no line is wider than the width at every width from 2 to 80, that a justified line fills the width exactly, that there is no blank line at the start or the end, and that text mode and `NO_COLOR` write no escape.
- `test_mdview_settings.cpp` checks every rule of the mode, the width, `NO_COLOR`, the input and the errors with exit status 2.

After a change to the layout, `MDVIEW_WRITE_FIXTURES=1 build/tests/test_mdview_render` writes the `.out` files anew; read them through before they are committed.

## The markdown
CommonMark as md4c parses it, with the GitHub tables, strikethrough and task lists, and permissive autolinks. YAML front matter at the very start of the file, a first line `---` up to the next line `---` or `...`, is left out, so the skills, which start with it, render from their first heading. Inline HTML stays as it is written, so a placeholder such as `<name>` in prose stays visible; HTML blocks and HTML comments are left out. Entities are decoded: the numeric ones and the common named ones, such as `&amp;`, `&nbsp;` and `&mdash;`; others stay as they are written. Control characters in the file, such as the escape of a terminal sequence, are never written to the terminal.

## Layout
The text is as wide as the window minus 2 columns, and left-aligned; 80 columns when standard output is not a terminal; `--width N` sets it.

Paragraphs are reflowed: the line ends and the runs of spaces of the source do not count. They are justified: in every line but the last, spaces are added between the words until the line fills the width, spread evenly from the left, so the first gaps get one more when they do not divide. A line that ends in a hard break is not justified either. `--ragged` turns justification off.

Lines break only at spaces, without hyphenation. A word that is longer than the line starts on a new line and is broken at the width. Wide characters, those of Chinese and Japanese and most emoji, count as two columns and combining marks as none, from `wcwidth` of glibc, so lines line up with them too.

Blocks are one blank line apart; the output does not start or end with a blank line.

Headings, lists, block quotes, code blocks and tables do not have a layout of their own yet: their text is laid out as a paragraph, each row of a table as one, so a document renders without loss. A thematic break shows nothing yet, and an image its alt text.

## Modes
| Mode | When | Output |
| --- | --- | --- |
| kitty | `TERM` is `xterm-kitty` or `KITTY_WINDOW_ID` is set, and standard output is a terminal | For now the same as plain. |
| plain | Another terminal, or `--plain` | The layout with the styles of the terminal (SGR); every row ends in a reset of the styles. |
| text | Standard output is not a terminal | The same layout, without any escape sequence. |

`--plain` wins over the rest, also into a pipe, for `less -R`. `NO_COLOR`, set and not empty, drops all styles in every mode; the layout stays the same. Only the foreground colours of the 16-colour palette are used, never a background colour.

## Exit status
0 when the document was rendered; 1 with a message on standard error when the input cannot be read or the output cannot be written; 2 with the usage line on standard error for an unknown or malformed option, or more than one file.
