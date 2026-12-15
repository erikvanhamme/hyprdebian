"""The issuance log of the Estate CA: its format, and the check of its chain.

The package hd-base installs this as /usr/lib/python3/dist-packages/hyprdebian/issuance.py, since
2.1. The issuer of hd-ca writes the log; hd-dashboard and hd-manager check the copy they fetch
from https://ca.<domain>/log with it:

    import sys
    sys.dont_write_bytecode = True
    from hyprdebian import issuance

The log is a text file with one entry per line, each the canonical JSON of an object: sorted keys,
no spaces, ASCII only. Every entry has

    number  its place in the log, 1 for the first, one more for every next entry
    time    when the issuer wrote it, a Unix timestamp
    event   what happened: "issue" or "revoke", or another event a later issuer adds
    prev    the hash of the entry before it, or GENESIS for the first

and the fields of its event, which this module does not check. The hash of an entry is the SHA-256
of its line, without the newline, in lower-case hex. As every entry holds the hash of the one
before, an entry that is edited or removed breaks the chain at the entry after it. An entry edited
or removed at the end of the log breaks nothing in it: that is found by comparing with a hash seen
before, the known argument of verify.
"""

import hashlib
import json

# The prev of the first entry.
GENESIS = "0" * 64
# The fields every entry has.
FIELDS = ["number", "time", "event", "prev"]


class LogError(Exception):
    """A log whose chain is broken, or that does not hold an entry seen before."""


def is_integer(value):
    # A bool is an int in Python, but true and false are no numbers in JSON.
    return isinstance(value, int) and not isinstance(value, bool)


def canonical(entry):
    """The line of an entry: its canonical JSON, sorted keys, no spaces, ASCII only, as bytes,
    without the newline."""
    return json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def entry_hash(line):
    """The hash of an entry: the SHA-256 of its line, bytes without the newline, in hex."""
    return hashlib.sha256(line).hexdigest()


class Chain:
    """A log whose chain was checked: entries, the entries as dicts, in order, and hashes, the
    hash of each."""

    def __init__(self, entries, hashes):
        self.entries = entries
        self.hashes = hashes

    def __len__(self):
        return len(self.entries)

    @property
    def last_hash(self):
        """The hash of the last entry, or GENESIS for an empty log: the prev of the next entry."""
        if self.hashes:
            return self.hashes[-1]
        return GENESIS

    def hash_at(self, number):
        """The hash of the entry with the number, or None when the log has no such entry."""
        if is_integer(number) and 1 <= number <= len(self.hashes):
            return self.hashes[number - 1]
        return None


def verify(data, known=None):
    """Checks the chain of a log, data as bytes or str. known is an entry seen before, as
    (number, hash), or None. Returns a Chain. Raises LogError, naming the first entry that is
    wrong, when a line is not the canonical JSON of an entry with the fields of FIELDS, a number
    is not one more than the one before, a prev is not the hash of the entry before, or the log
    does not hold the entry known: shorter than its number (entries removed at the end) or
    another hash at that number (entries edited or removed)."""
    if isinstance(data, str):
        data = data.encode()
    if data and not data.endswith(b"\n"):
        raise LogError("the log does not end with a newline: its last entry is cut off")
    entries = []
    hashes = []
    prev = GENESIS
    for number, line in enumerate(data.split(b"\n")[:-1] if data else [], start=1):
        try:
            entry = json.loads(line)
        except ValueError:
            raise LogError(f"entry {number} is not JSON") from None
        if not isinstance(entry, dict):
            raise LogError(f"entry {number} is not a JSON object")
        missing = [field for field in FIELDS if field not in entry]
        if missing:
            raise LogError(f"entry {number} has no {', '.join(missing)}")
        if canonical(entry) != line:
            raise LogError(f"entry {number} is not in canonical JSON")
        if entry["number"] != number or not is_integer(entry["number"]):
            raise LogError(f"entry {number} has the number {json.dumps(entry['number'])}: "
                           "an entry before it was removed or added")
        if not is_integer(entry["time"]) or not isinstance(entry["event"], str):
            raise LogError(f"entry {number} has a malformed time or event")
        if entry["prev"] != prev:
            raise LogError(f"entry {number} does not hold the hash of the entry before it: "
                           "that entry was edited")
        prev = entry_hash(line)
        entries.append(entry)
        hashes.append(prev)
    chain = Chain(entries, hashes)
    if known is not None:
        number, value = known
        if not is_integer(number) or number < 0:
            raise LogError("the entry seen before has no valid number")
        if number == 0:
            if value != GENESIS:
                raise LogError("the empty log seen before has another hash")
        elif number > len(chain):
            raise LogError(f"the log has {len(chain)} entries, but entry {number} was seen before: "
                           "entries at the end were removed")
        elif chain.hash_at(number) != value:
            raise LogError(f"entry {number} has another hash than seen before: "
                           "the log was rewritten up to there")
    return chain


def append_entry(chain, time, event, fields):
    """The next entry after a checked chain, for the issuer: a dict with number, time, event and
    prev, and the other fields of fields, and its line, as bytes without the newline. Raises
    LogError when fields holds one of FIELDS."""
    clash = [field for field in FIELDS if field in fields]
    if clash:
        raise LogError(f"the fields of an entry cannot set {', '.join(clash)}")
    entry = dict(fields)
    entry.update({"number": len(chain) + 1, "time": int(time), "event": event,
                  "prev": chain.last_hash})
    return entry, canonical(entry)
