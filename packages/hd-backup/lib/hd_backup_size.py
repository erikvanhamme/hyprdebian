"""How the commands of hd-backup show a size, shared by hd-backup, hd-backup-prep and
hd-restore-vm.

The package hd-backup installs this as /usr/lib/hd-backup/hd_backup_size.py.
"""

UNITS = ["KiB", "MiB", "GiB", "TiB", "PiB", "EiB"]


def format_size(size, word=None):
    """Returns size, a number of bytes, followed by the word when there is one, and from 1024 bytes
    on by the size in the largest binary unit it reaches, in parentheses:

        format_size(432237691780, "bytes")  ->  "432237691780 bytes (403 GiB)"
        format_size(432237691780)           ->  "432237691780 (403 GiB)"
        format_size(1023, "bytes")          ->  "1023 bytes"

    The value in the unit is rounded up, as the sizes are used to estimate whether something fits:
    it is never less than the real size. Rounding up to 1024 of a unit gives 1 of the next one."""
    text = str(size) if word is None else f"{size} {word}"
    if size < 1024:
        return text

    exponent = 1
    while exponent < len(UNITS) and size >= 1024 ** (exponent + 1):
        exponent += 1

    value = -(-size // 1024 ** exponent)
    if value == 1024 and exponent < len(UNITS):
        value = 1
        exponent += 1

    return f"{text} ({value} {UNITS[exponent - 1]})"
