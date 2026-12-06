#!/usr/bin/python3
"""PROTOTYPE, throwaway: H1 to H3 of hd-mdview at 300%, 200% and 150% in kitty, to see whether
the gaps at the chunk boundaries of ticket 09 are there too. Not part of the package.

    python3 prototype-heading-sizes.py [TEXT]

Prints each variant with a label line above it, in the colours of hd-mdview (H1 95, H2 94, H3 96).
The current sizes (166% and 133%) come last for comparison.
"""

import sys

TEXT = sys.argv[1] if len(sys.argv) > 1 else "Building the package section"


def chunked(text, s, n, d):
    """The text in chunks of d characters, each n cells wide at scale s, so s*n/d per character."""
    out = ""
    for i in range(0, len(text), d):
        chunk = text[i:i + d]
        # A last chunk that is shorter gets the w that fits it, rounded up.
        w = -(-len(chunk) * n // d)
        out += f"\x1b]66;s={s}:n={n}:d={d}:w={w};{chunk}\x1b\\"
    return out


def whole(text, s):
    """The text at an integer scale s, as H1 is drawn today: no fraction, so no chunks."""
    return f"\x1b]66;s={s};{text}\x1b\\"


VARIANTS = [
    ("H1 300%  s=3", 95, 3, whole(TEXT, 3)),
    ("H2 200%  s=2", 94, 2, whole(TEXT, 2)),
    ("H3 150%  s=2:n=3:d=4 (chunks of 4, 2 rows)", 96, 2, chunked(TEXT, 2, 3, 4)),
    ("H3 150%  s=3:n=1:d=2 (chunks of 2, 3 rows)", 96, 3, chunked(TEXT, 3, 1, 2)),
    ("now: H1 200%  s=2", 95, 2, whole(TEXT, 2)),
    ("now: H2 166%  s=2:n=5:d=6", 94, 2, chunked(TEXT, 2, 5, 6)),
    ("now: H3 133%  s=2:n=2:d=3", 96, 2, chunked(TEXT, 2, 2, 3)),
]

for label, colour, rows, line in VARIANTS:
    print(f"\x1b[90m{label}\x1b[0m")
    # A scaled line takes `rows` rows; the newlines after it reserve them.
    print(f"\x1b[1;{colour}m{line}\x1b[0m" + "\n" * rows, end="")
