"""Builds the assets of the text-only frontend of the hyprdebian bootloader (text.cpp).

update-bootloader.py adds them to assets.efi when the config has
"frontend": "text":

    .banner   banner_text, unless it is empty
    .labels   the labels of the menu rows, a table of table.py with an
              entry per row: entry N is the label of row N (from 0)

The texts are UCS-2 in little endian without a terminating nul, as the
firmware's text console takes them. The frontend draws the selected row in
inverse video, so a row needs only one label.

The text frontend has no config keys of its own; of those of every frontend
(see update-bootloader.py) it uses banner_text. The postinst of its package
stores them from deb/txt/defaults.json.
"""

import sys

import table

# The config keys of the text frontend, with their defaults.
DEFAULTS = {}
# Those of its keys that are file paths.
PATH_KEYS = []
# The modules that build its sections, besides this one, for the fingerprint of assets.efi in
# update-bootloader.py.
MODULES = [table]


def to_ucs2(text, what):
    """Returns text as UCS-2 little endian. Exits if it holds characters the text console cannot show."""
    for c in text:
        if ord(c) < 0x20 or 0x7F <= ord(c) < 0xA0 or ord(c) > 0xFFFF:
            sys.exit(f"{what} {text!r}: character U+{ord(c):04X} cannot be shown on the text console")
    return text.encode("utf-16-le")


def cmdline(config):
    """Returns the arguments the frontend adds to the kernel command lines: none."""
    return []


def fingerprint(config):
    """What the sections take from outside the config and the labels, for the fingerprint of
    assets.efi in update-bootloader.py: nothing."""
    return {}


def sections(config, labels):
    """Returns the {name: data} sections of the frontend for the menu rows with the given label texts.

    labels holds the text of each row, top to bottom; row N (from 0) gets
    entry N of .labels.
    """
    result = {}
    if config["banner_text"]:
        result[".banner"] = to_ucs2(config["banner_text"], "banner_text")
    result[".labels"] = table.pack([to_ucs2(text, "menu label") for text in labels])
    return result
