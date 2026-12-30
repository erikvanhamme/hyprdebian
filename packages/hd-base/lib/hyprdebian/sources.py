"""The apt sources of a system, and the suite of HyprDebian it follows.

The package hd-base installs this as /usr/lib/python3/dist-packages/hyprdebian/sources.py, since
2.42. hd-issue and hd-link-repo import it:

    import sys
    sys.dont_write_bytecode = True
    from hyprdebian import sources

    print(sources.suite() or "unknown")

The suite is that of the apt source of the HyprDebian packages, SOURCES, which hd-link-repo
writes. A system without it, as after an installation or a standalone system, follows the suite of
Debian: then it is the first suite of DEBIAN_SOURCES. Both are in the deb822 format.
"""

import re

SOURCES = "/etc/apt/sources.list.d/hyprdebian.sources"
DEBIAN_SOURCES = "/etc/apt/sources.list.d/debian.sources"


def first_suite(path):
    """The first suite of an apt source in the deb822 format, or None."""
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                match = re.match(r"Suites:\s*(\S+)", line)
                if match:
                    return match.group(1)
    except OSError:
        pass
    return None


def suite(hyprdebian_sources=None, debian_sources=None):
    """The suite of the HyprDebian packages, or else the first suite of Debian, or None.

    The paths of the two sources are SOURCES and DEBIAN_SOURCES when left out."""
    for path in (hyprdebian_sources or SOURCES, debian_sources or DEBIAN_SOURCES):
        value = first_suite(path)
        if value:
            return value
    return None
