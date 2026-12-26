# Tests for format_size of lib/hd_backup_size.py, which the commands of hd-backup use to show a
# size: the bytes, then from 1024 bytes on the size in the largest binary unit it reaches, rounded up.

import unittest

import helpers  # noqa: F401 (puts lib/ of the checkout first in sys.path)

from hd_backup_size import format_size

KIB = 1024
MIB = KIB ** 2
GIB = KIB ** 3
TIB = KIB ** 4
PIB = KIB ** 5
EIB = KIB ** 6


class TestFormatSize(unittest.TestCase):
    def test_below_1024_bytes_is_a_bare_number(self):
        self.assertEqual(format_size(0), '0')
        self.assertEqual(format_size(1), '1')
        self.assertEqual(format_size(1023), '1023')

    def test_from_1024_bytes_on_the_unit_follows(self):
        self.assertEqual(format_size(1024), '1024 (1 KiB)')
        self.assertEqual(format_size(1025), '1025 (2 KiB)')

    def test_the_word_goes_before_the_parentheses(self):
        self.assertEqual(format_size(432237691780, 'bytes'), '432237691780 bytes (403 GiB)')
        self.assertEqual(format_size(432237691780), '432237691780 (403 GiB)')
        self.assertEqual(format_size(1023, 'bytes'), '1023 bytes')
        self.assertEqual(format_size(0, 'bytes'), '0 bytes')

    def test_rounds_up(self):
        self.assertEqual(format_size(2 * KIB - 1), f'{2 * KIB - 1} (2 KiB)')
        self.assertEqual(format_size(2 * KIB), f'{2 * KIB} (2 KiB)')
        self.assertEqual(format_size(2 * KIB + 1), f'{2 * KIB + 1} (3 KiB)')
        self.assertEqual(format_size(10 * GIB + 1), f'{10 * GIB + 1} (11 GiB)')

    def test_rounding_up_to_1024_gives_the_next_unit(self):
        self.assertEqual(format_size(1048575), '1048575 (1 MiB)')
        self.assertEqual(format_size(1023 * KIB + 1), f'{1023 * KIB + 1} (1 MiB)')
        self.assertEqual(format_size(1023 * KIB), f'{1023 * KIB} (1023 KiB)')

    def test_unit_boundaries(self):
        units = [(MIB, 'MiB', 'KiB'), (GIB, 'GiB', 'MiB'), (TIB, 'TiB', 'GiB'), (PIB, 'PiB', 'TiB'),
                 (EIB, 'EiB', 'PiB')]
        for size, unit, below in units:
            with self.subTest(unit=unit):
                # Just under the unit, rounding up already reaches it.
                self.assertEqual(format_size(size - 1), f'{size - 1} (1 {unit})')
                self.assertEqual(format_size(size), f'{size} (1 {unit})')
                self.assertEqual(format_size(size + 1), f'{size + 1} (2 {unit})')
                # Further under the unit, the unit below shows.
                self.assertEqual(format_size(size - size // KIB), f'{size - size // KIB} (1023 {below})')

    def test_exbibytes_is_the_largest_unit(self):
        self.assertEqual(format_size(KIB * EIB), f'{KIB * EIB} (1024 EiB)')
        self.assertEqual(format_size(2000 * EIB + 1), f'{2000 * EIB + 1} (2001 EiB)')

    def test_negative_is_a_bare_number(self):
        # An overhead below zero is a bug that hd-backup reports; it shows as it is.
        self.assertEqual(format_size(-4096), '-4096')


if __name__ == '__main__':
    unittest.main()
