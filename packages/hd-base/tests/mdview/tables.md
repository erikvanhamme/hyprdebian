A table that fits, as compact as its content:

| Name | Value |
| --- | ---: |
| one | 1 |
| two | 22 |

Every alignment:

| None | Left | Center | Right |
| ---- | :--- | :----: | ----: |
| a | b | c | d |
| longer | longer | longer | longer |
| x | | yy | |

Empty cells, and a row with fewer cells than the header:

| A | B | C |
| --- | --- | --- |
| | b | |
| only a |

Styled cells:

| Style | Example |
| --- | --- |
| **Bold** | *italic* and ~~struck~~ |
| `code with spaces` | [a link](https://example.org/docs) |

Wide characters:

| Word | 日本語 | Emoji |
| :-: | --- | ---: |
| 中文 | テキスト | 🙂🙂 |
| ascii | 漢字かな交じり文 | x |

A table that is too wide, whose columns shrink and whose cells wrap:

| Option | Effect | Default |
| --- | --- | :-: |
| `--width N` | The width of the text in columns, in place of the width of the window. | the window |
| `--ragged` | No justification: one space between words, and a ragged right edge. | off |
| `--plain` | Plain mode, styles without OSC 66 or images. | off |

From the doc of hd-mdview:

| Mode | When | Output |
| --- | --- | --- |
| kitty | `TERM` is `xterm-kitty` or `KITTY_WINDOW_ID` is set, and standard output is a terminal | The layout with the styles of SGR, and H1 to H3 bigger with OSC 66; see [Headings](#headings). |
| plain | Another terminal, or `--plain` | The layout with the styles of the terminal (SGR); every row ends in a reset of the styles. |
| text | Standard output is not a terminal | The same layout, without any escape sequence. |

From the triage labels of the repository, padded in the source:

| Label in mattpocock/skills | Label in our tracker | Meaning                                  |
| -------------------------- | -------------------- | ---------------------------------------- |
| `needs-triage`             | `needs-triage`       | Maintainer needs to evaluate this issue  |
| `needs-info`               | `needs-info`         | Waiting on reporter for more information |
| `wontfix`                  | `wontfix`            | Will not be actioned                     |

- A table in a list:

  | a | b |
  | - | - |
  | 1 | 2 |

> | In | a quote |
> | -- | ------- |
> | x  | y       |
