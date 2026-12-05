# The markdown renderer is a compiled part of hd-base

`hd-mdview`, which renders a markdown file once to kitty, with bigger headings through the text sizing protocol (OSC 66), is a part of hd-base, so every system, servers included, can read its documentation in the terminal. It is written in C++23 on top of md4c from Debian, its only library besides libstdc++. This turns hd-base from an `Architecture: all` package of Python and shell into an `amd64` package that is compiled twice, in the build image of trixie and in that of unstable, and that brings `libmd4c0` to every system.

## Considered Options

- **A package of its own, or a part of hd-desktop.** Rejected: the renderer belongs on every system, also those without a desktop.
- **A parser of our own.** Rejected: CommonMark has hundreds of edge cases; md4c is one small C file, CommonMark-compliant, with the GitHub tables, and has no dependencies of its own.
- **cmark or cmark-gfm.** Rejected: bigger than md4c, and the GitHub extensions live in a fork.

## Consequences

- hd-base is built per suite and per architecture, like hd-desktop, instead of once for both repos.
- The trixie build image needs `libmd4c-dev`. Its compiler is GCC 14, so the C++23 of `hd-mdview` stays within what GCC 14 supports.
- The C++ tests of hd-base run on the host, which needs `libmd4c0`.
