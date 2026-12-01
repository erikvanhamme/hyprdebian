#!/usr/bin/env python3
"""Writes a table with table.py for tests/test_table.cpp, which checks that table_entry of
bytes.cpp reads the entries back.

The entries are those of ENTRIES in test_table.cpp: keep the two the same.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True

import table  # noqa: E402

# A slot, an empty entry, a label of one byte and one of 1000.
ENTRIES = [b"HyprDebian-Kernel-7.2.15-hddesktopdbd6cd.efi 1", b"", b"x", bytes(range(256)) * 3 + bytes(232)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="the file to write the table to")
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(table.pack(ENTRIES))


if __name__ == "__main__":
    main()
