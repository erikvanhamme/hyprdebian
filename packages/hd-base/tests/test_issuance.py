# Tests for hyprdebian.issuance: the chain of the issuance log of the Estate CA. A log made here is
# checked whole, and with an entry edited, removed, added or reformatted, and against an entry seen
# before, as hd-dashboard and hd-manager check the copy they fetch.

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lib'))
from hyprdebian import issuance  # noqa: E402


def make_log(count):
    """A log of count entries. Returns its data and its chain."""
    chain = issuance.verify(b"")
    data = b""
    for number in range(count):
        _, line = issuance.append_entry(chain, 1795000000 + number, "issue",
                                        {"type": "machine", "name": f"host{number}.example.net"})
        data += line + b"\n"
        chain = issuance.verify(data)
    return data, chain


class TestChain(unittest.TestCase):

    def test_empty(self):
        chain = issuance.verify(b"")
        self.assertEqual(len(chain), 0)
        self.assertEqual(chain.last_hash, issuance.GENESIS)
        issuance.verify("", (0, issuance.GENESIS))

    def test_valid(self):
        data, chain = make_log(4)
        self.assertEqual(len(chain), 4)
        self.assertEqual([entry["number"] for entry in chain.entries], [1, 2, 3, 4])
        self.assertEqual(chain.entries[0]["prev"], issuance.GENESIS)
        lines = data.split(b"\n")
        for number in range(1, 4):
            self.assertEqual(chain.entries[number]["prev"], issuance.entry_hash(lines[number - 1]))
        self.assertEqual(chain.last_hash, issuance.entry_hash(lines[3]))
        self.assertEqual(chain.hash_at(2), issuance.entry_hash(lines[1]))
        self.assertIsNone(chain.hash_at(5))
        issuance.verify(data.decode(), (2, chain.hash_at(2)))
        issuance.verify(data, (4, chain.last_hash))

    def test_edited(self):
        data, _ = make_log(4)
        edited = data.replace(b"host1.", b"hostX.")
        with self.assertRaisesRegex(issuance.LogError, "entry 3 does not hold the hash"):
            issuance.verify(edited)

    def test_removed(self):
        data, _ = make_log(4)
        lines = data.split(b"\n")
        del lines[1]
        with self.assertRaisesRegex(issuance.LogError, "entry 2 has the number 3"):
            issuance.verify(b"\n".join(lines))

    def test_reformatted(self):
        data, _ = make_log(2)
        lines = data.split(b"\n")
        lines[1] = json.dumps(json.loads(lines[1]), indent=None).encode()
        with self.assertRaisesRegex(issuance.LogError, "canonical"):
            issuance.verify(b"\n".join(lines))

    def test_end_removed_or_rewritten(self):
        data, chain = make_log(4)
        known = (4, chain.last_hash)
        lines = data.split(b"\n")
        shorter = b"\n".join(lines[:2] + [b""])
        issuance.verify(shorter)
        with self.assertRaisesRegex(issuance.LogError, "removed"):
            issuance.verify(shorter, known)
        rewritten = b"\n".join(lines[:3] + [lines[3].replace(b"host3.", b"hostY."), b""])
        issuance.verify(rewritten)
        with self.assertRaisesRegex(issuance.LogError, "rewritten"):
            issuance.verify(rewritten, known)

    def test_malformed(self):
        data, _ = make_log(2)
        for bad in [data[:-1], b"not json\n", b"[]\n", b'{"number":1}\n']:
            with self.assertRaises(issuance.LogError):
                issuance.verify(bad)

    def test_fields_of_the_chain_cannot_be_set(self):
        _, chain = make_log(1)
        with self.assertRaises(issuance.LogError):
            issuance.append_entry(chain, 1795000000, "issue", {"prev": issuance.GENESIS})


if __name__ == "__main__":
    unittest.main()
