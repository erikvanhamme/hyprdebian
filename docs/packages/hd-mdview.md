## Introduction
`hd-mdview` shows a markdown file readably in the terminal: the doc pages of the packages, the ADRs, the skills and the other docs of this repository, on every system, servers included. It is a part of [hd-base](hd-base.md), written in C++23 on top of md4c from Debian, its only library besides libstdc++; see [ADR 0003](../adr/0003-markdown-renderer-in-hd-base.md) for why.

```
hd-mdview [--width N] [--ragged] [--plain] [FILE]
```

It reads `FILE`, or standard input when there is none or it is `-`, renders it once for the width of the window, writes it to standard output and exits, as `cat` does. There is no pager, no alternate screen and no key handling: a long document scrolls and stays in the scrollback of kitty. To page through it, use `hd-mdview --plain FILE | less -R`.

`hd-base` comes with the man page `man hd-mdview`.

## Building the package
hd-mdview is part of the package `hd-base`, built from `packages/hd-base`; see [hd-base](hd-base.md#building-the-package). `make deb` compiles it with `build-programs.sh` in a container of the build image of each suite, `hd-build:trixie` and `hd-build:unstable`, with the hardening flags of Debian, strips it and has `dpkg-shlibdeps` find its Depends, so each suite gets a binary for its own libraries. The trixie image has GCC 14, so the code stays within the C++23 that GCC 14 supports.

The files involved are:
```
packages/hd-base/build-programs.sh
packages/hd-base/mdview/src/main.cpp
packages/hd-base/mdview/src/settings.cpp
packages/hd-base/mdview/src/document.cpp
packages/hd-base/mdview/src/layout.cpp
packages/hd-base/mdview/src/output.cpp
packages/hd-base/mdview/src/image.cpp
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
| `main.cpp` | Reads the facts of the terminal (`isatty`, `TIOCGWINSZ`, the environment, the current directory) and the input, calls the two below, writes the bytes and exits with the status. Not tested; it stays thin. |
| `settings.cpp` | The settings resolution: the arguments, the environment and the terminal into the settings of a render, or the exit status and message of a bad call. Tested by `test_mdview_settings.cpp`. |
| `render.cpp` | `render(text, settings)`: the document model, the layout and the output together, without terminal I/O. Tested by `test_mdview_render.cpp`. |
| `document.cpp` | The document model: the parse of md4c as a tree of blocks and inline runs. |
| `layout.cpp` | The layout: the line breaker and justification, headings, lists, quotes, rules, code blocks and tables, into rows of styled text. |
| `output.cpp` | The rows as the bytes of the mode. |
| `image.cpp` | Which images can be shown, from the header of their PNG, and the cells they take. |
| `text.cpp` | UTF-8 and the widths of characters, from `wcwidth` of glibc in the locale `C.UTF-8`. |

`make test` in `packages/hd-base` runs the Python tests, then compiles the C++ tests in a container of `hd-build:unstable` and runs them on the computer itself, which needs `libmd4c0`, see [Build requirements](../HyprDebian/Build%20requirements.md). They test through the two seams only, `render` and the settings resolution, so the modules behind them can change without changing a test:
- `test_mdview_render.cpp` renders each fixture `tests/mdview/<name>.md` with fixed settings and compares it byte for byte with `tests/mdview/<name>.<variant>.out`. Next to that it checks that no line is wider than the width at every width from 2 to 80, in plain and in kitty mode, counting the cells of the scaled headings; that a justified line fills the width exactly; that there is no blank line at the start or the end; that text mode writes no escape and `NO_COLOR` no style; that every chunk of a scaled H3 carries the `w` that holds it, with the empty rows of its scale under every scaled line; that ATX and setext headings render the same; that bold, italic, strikethrough, inline code and links have their SGR, without a URL, an OSC 8 or a background colour; that inline code is broken only when it is longer than the line; that HTML blocks and comments are left out and inline HTML is not; that lists have the bullet of their level, numbers right-aligned with their delimiter, task boxes, hanging lines and blank lines in loose lists only, that quotes have a grey bar a level, also in front of a scaled heading, and rules the width left to them; that code blocks have their gutter and indent, expand tabs to stops of 4, go on behind `↪`, also after a wide character, keep their blank lines and are never justified, in lists and quotes too; that tables have their frame, a bold header, the alignment of each column, columns as wide as their widest cell when they fit and shrunk in proportion when they do not, with every line of a table equally wide at every width from 2 to 80, wide characters included; that the styles do not change the layout, so the styled output without its SGR is that of text mode, and justified styled lines fill the width; and that images are sent to kitty as the path of their PNG file, at their own size or scaled down to the width, never up, with their rows reserved, at every width from 1 to 80, in lists and quotes too, and that a missing file, a file that is not a PNG, a URL, an image in a heading or a table, and every image outside kitty mode or without the size of a cell is a placeholder. The fixtures `wide.png`, 400×100 pixels, `narrow.png`, 40×20, and `not-png.png`, a text file, are next to `images.md`.
- `test_mdview_settings.cpp` checks every rule of the mode, the width, `NO_COLOR`, the input, the directory of its images, the size of a cell and the errors with exit status 2.

After a change to the layout, `MDVIEW_WRITE_FIXTURES=1 build/tests/test_mdview_render` writes the `.out` files anew; read them through before they are committed.

## The markdown
CommonMark as md4c parses it, with the GitHub tables, strikethrough and task lists, and permissive autolinks. YAML front matter at the very start of the file, a first line `---` up to the next line `---` or `...`, is left out, so the skills, which start with it, render from their first heading. Inline HTML stays as it is written, so a placeholder such as `<name>` in prose stays visible; HTML blocks and HTML comments are left out. Entities are decoded: the numeric ones and the common named ones, such as `&amp;`, `&nbsp;` and `&mdash;`; others stay as they are written. Control characters in the file, such as the escape of a terminal sequence, are never written to the terminal.

## Layout
The text is as wide as the window minus 2 columns, and left-aligned; 80 columns when standard output is not a terminal; `--width N` sets it.

Paragraphs are reflowed: the line ends and the runs of spaces of the source do not count. They are justified: in every line but the last, spaces are added between the words until the line fills the width, spread evenly from the left, so the first gaps get one more when they do not divide. A line that ends in a hard break is not justified either. `--ragged` turns justification off.

Lines break only at spaces, without hyphenation. A word that is longer than the line starts on a new line and is broken at the width. Wide characters, those of Chinese and Japanese and most emoji, count as two columns and combining marks as none, from `wcwidth` of glibc, so lines line up with them too.

Blocks are one blank line apart, so every heading has a blank line before and after it; the output does not start or end with a blank line.

## Lists, quotes, rules and code
| Block | Layout |
| --- | --- |
| Bullet list | `•` before each item, `◦` in a list nested in it, `▪` a level further, then `•` again. |
| Ordered list | The number of each item from the start number of the list, right-aligned to the widest number, with the `.` or `)` of the source after it. |
| Task list | `☐` for an open task and `☑` for a done one, in place of the bullet, or after the number in an ordered list. |
| Block quote | `▌ ` in grey, colour 8, before every line of the quote, blank lines included, one more for each level of nesting. |
| Thematic break | A line of `─` in grey, as wide as the text. |
| Code block | Each line behind `│ ` in grey, indented 2 columns, in the normal colour of the text. |

The lines of an item after its first hang under its text, so a nested list starts under the text of its item, 2 columns further in for bullets. Items are a blank line apart only in a loose list, one where CommonMark sees a blank line between items or between the blocks of one; a tight list has none.

The blocks in lists and quotes are laid out in the width left to them: a paragraph wraps under the text of its item or behind the bar, a rule in a quote is as wide as the quote, and a heading in a quote is drawn behind the bar, in kitty mode at its size. They are always ragged, also without `--ragged`, so short lines get no big gaps. When the width leaves less than 2 columns for the text of an item or a quote, it is laid out without its marker or bar.

Code blocks, fenced and indented, keep their layout: they are never reflowed or justified, and there is no syntax highlighting. Tabs expand to stops of 4 columns. A line that is wider than the width left goes on in the next row behind a grey `↪`, broken at the width wherever that falls, so nothing is cut off. Blank lines in the code are kept, with the gutter. A wide character that does not fit at the end of a row goes on in the next. When the width leaves less than 2 columns for the code, the indent goes first and then the gutter; with less than 3, a long line goes on without `↪`.

## Tables
GitHub tables are drawn with box-drawing lines in grey, colour 8: a frame around the table, a line between its columns and one under the header row, which is bold. Each cell has a column of space at each side, and its text is aligned as the line under the header of the source says: `:--` and none to the left, `:-:` in the middle and `--:` to the right. Inline styles in cells are those of the text, and wide characters count as two columns, so the lines stay straight.

```
┌──────┬───────┐
│ Name │ Value │
├──────┼───────┤
│ one  │     1 │
│ two  │    22 │
└──────┴───────┘
```

A table that fits the width is as compact as its content: each column is as wide as its widest cell, and there is no line between the rows. A table that does not fit is made as wide as the width: its columns shrink in proportion to the width of their widest cell, and the text wraps ragged inside the cells, so no line of it is wider than the width. A column does not shrink below its longest word as long as the longest words of all columns fit; when they do not, a word may be broken, and a column goes down to 2 columns at the least, which hold a wide character. The columns that rounding leaves over go to the columns that rounding cut the most. The rows of such a table are a line apart, so a row of several lines is clear. A table too wide even for its frame with columns of 2 is laid out without it: each row as a ragged paragraph of its cells, a blank line apart.

Tables in lists and quotes are drawn in the width left to them.

## Headings
Headings are bold, each level in a colour of its own from the 16-colour palette of the terminal, the same in kitty and in plain mode. They are not justified. ATX headings (`# Title`) and setext headings (a line of `=` or `-` under the text) render the same.

| Level | Colour | kitty mode | plain and text mode |
| --- | --- | --- | --- |
| H1 | 13, bright magenta | 300%, 3 rows | normal size, a line of `═` under it |
| H2 | 12, bright blue | 200%, 2 rows | normal size, a line of `─` under it |
| H3 | 14, bright cyan | 150%, 3 rows | normal size |
| H4 | 10, bright green | normal size | normal size |
| H5 | 3, yellow | normal size | normal size |
| H6 | 5, magenta | normal size | normal size |

In kitty mode H1, H2 and H3 are drawn bigger with the text sizing protocol of kitty, OSC 66, written as `ESC ] 66 ; metadata ; text ESC \`, with the bold and the colour set by SGR around it:
- H1 is sent as `s=3`: every character takes three times its cells, three rows high.
- H2 is sent as `s=2`: every character takes twice its cells, two rows high.
- H3 is sent as `s=3:n=1:d=2`: scale 3 times 1/2. So that its letter spacing stays normal, the text goes out in chunks of 2 columns, each with `w=1`, so a chunk takes 3 cells; a shorter last chunk, or a wide character on its own, gets the `w` that holds it. kitty draws the letters of a fractional scale a little narrower than their cells and leaves the rest empty at the end of each chunk; with chunks of 2 that space is small and even, where longer chunks show it as a gap in the word every few letters.

A line of a scaled heading takes three rows for H1 and H3 and two for H2, and the layout leaves the rows under it empty. A long heading wraps at the most characters whose cells still fit the width at its size, a third of the width for H1, half for H2 and two thirds for H3; it never runs past the width. A heading that does not fit the width at its size at all, such as an H1 of a wide character at a width of 5, is drawn at the normal size. The size is part of the layout, so it stays with `NO_COLOR`; only the bold and the colours go.

Outside kitty mode the headings are all of the normal size. The line under H1 and H2 is as wide as the width, in the colour of the heading, and stays in text mode, without its colour.

## Styles
| Markdown | Style |
| --- | --- |
| `**bold**` | bold, SGR 1 |
| `*italic*` | italic, SGR 3 |
| `~~strikethrough~~` | strikethrough, SGR 9 |
| `***bold italic***` | bold and italic; nested styles combine in the same way |
| `` `inline code` `` | bright yellow, colour 11, without a background |
| `[text](url)` | the text underlined in blue, colour 4, without the URL |
| `<https://…>` and a bare URL | the URL, underlined in blue |

Links are never clickable: there is no OSC 8, and the URL of a link with a text of its own is left out. Code in the text of a link is in the style of the link. The spaces between two words in the same style have that style too, so the underline of a link and a strikethrough go on over them, also when justification widens them.

The spaces of inline code belong to it, so it is never broken across lines; it moves to the next line whole, unless it is longer than the line, and then it is broken at the width as a long word is. Its spaces are not widened by justification.

The widths count only the cells of the text, not the escapes, so styled lines are justified exactly as unstyled ones are. With `NO_COLOR` and in text mode no SGR is written, and the layout is the same.

## Images
In kitty mode a local PNG image is shown in the text, with the graphics protocol of kitty. `hd-mdview` does not decode it: it reads only the size in pixels from the IHDR chunk at the start of the file, and sends kitty the path of the file, `ESC _ G a=T,t=f,f=100,q=2,C=1 ; <path in base64> ESC \`, so kitty reads and decodes it itself, shows it at the start of its row without moving the cursor (`C=1`) and sends no response (`q=2`); an image that is scaled down has `c=N` after `C=1`, the columns kitty scales it to. There is no image library.

The path of an image is relative to the directory of the markdown file, or to the current directory for standard input, as other renderers find it; an absolute path stays as it is. `%XX` escapes in it are decoded, so `my%20diagram.png` is `my diagram.png`. kitty gets the path made absolute, as it reads the file from its own directory.

An image is shown at its own size when it fits the width, and scaled down to the width when it does not, keeping its aspect ratio; it is never scaled up. The size of a cell in pixels comes from the size of the window that the terminal gives, its pixels over its columns and rows. The image starts on a row of its own: the line before it ends, and the text after it goes on in the row under it. The layout leaves the rows the image takes empty, so the text after it does not go over it; in a list the image hangs under the text of the item, and in a quote the bar goes on beside it.

An image that cannot be shown that way is `[image: alt text]` in grey, colour 8, among the words, with the bold, italic and strikethrough of the text around it; without alt text, `[image]`. That is every image:
- outside kitty mode, so in plain and text mode, where it has no colour, and with `NO_COLOR`, also without its colour;
- in kitty mode when the terminal does not give the size of its window in pixels;
- with a URL, a source with a scheme such as `https:` or `file:`, or starting with `//`: nothing is ever fetched, and rendering never touches the network;
- whose file is missing, is not a regular file, or does not start with the signature and the IHDR chunk of a PNG; JPEG, SVG and the other formats are not shown;
- that would take more than 1000 rows;
- in a heading or a table cell.

## Modes
| Mode | When | Output |
| --- | --- | --- |
| kitty | `TERM` is `xterm-kitty` or `KITTY_WINDOW_ID` is set, and standard output is a terminal | The layout with the styles of SGR, H1 to H3 bigger with OSC 66, and local PNG images; see [Headings](#headings) and [Images](#images). |
| plain | Another terminal, or `--plain` | The layout with the styles of the terminal (SGR); every row ends in a reset of the styles. |
| text | Standard output is not a terminal | The same layout, without any escape sequence. |

`--plain` wins over the rest, also into a pipe, for `less -R`. `NO_COLOR`, set and not empty, drops all styles in every mode; the layout stays the same, the bigger headings and the images of kitty mode included. Only the foreground colours of the 16-colour palette are used, never a background colour.

## Exit status
0 when the document was rendered; 1 with a message on standard error when the input cannot be read or the output cannot be written; 2 with the usage line on standard error for an unknown or malformed option, or more than one file.
