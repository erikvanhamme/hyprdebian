# Tests for hd-zfs-passphrase, which changes the passphrase of an encrypted ZFS pool, with the zfs
# commands replaced by a fake that answers from a table.

import importlib.machinery
import importlib.util
import os
import subprocess
import unittest

HD_ZFS_PASSPHRASE = os.path.join(os.path.dirname(__file__), '..', 'hd-zfs-passphrase')


def load_hd_zfs_passphrase():
    # hd-zfs-passphrase has no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader('hd_zfs_passphrase', HD_ZFS_PASSPHRASE)
    spec = importlib.util.spec_from_loader('hd_zfs_passphrase', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


zp = load_hd_zfs_passphrase()


class FakeZfs:
    """Answers zfs get and zfs list from the properties of each dataset, and records every call with
    its input."""

    def __init__(self, datasets, passphrase="current-pass", fail=()):
        self.datasets = datasets
        self.passphrase = passphrase
        self.fail = fail
        self.calls = []

    def __call__(self, args, input=None):
        self.calls.append((args, input))
        command = args[1]
        if command in self.fail:
            return subprocess.CompletedProcess(args, 1, "", f"{command} failed")
        if command == "get":
            names, dataset = args[-2].split(","), args[-1]
            if dataset not in self.datasets:
                return subprocess.CompletedProcess(args, 1, "", "dataset does not exist")
            lines = [f"{name}\t{self.datasets[dataset][name]}" for name in names]
            return subprocess.CompletedProcess(args, 0, "\n".join(lines) + "\n", "")
        if command == "list":
            lines = [f"{name}\t{props['encryptionroot']}" for name, props in self.datasets.items()]
            return subprocess.CompletedProcess(args, 0, "\n".join(lines) + "\n", "")
        if command == "load-key":
            status = 0 if input == self.passphrase else 255
            return subprocess.CompletedProcess(args, status, "", "")
        if command == "change-key":
            self.passphrase = input
            return subprocess.CompletedProcess(args, 0, "", "")
        raise AssertionError(f"unexpected command {args}")


def encrypted(root="rpool", keyformat="passphrase", keylocation="prompt", keystatus="available"):
    return {"encryptionroot": root, "keyformat": keyformat, "keylocation": keylocation,
            "keystatus": keystatus}


PLAIN = {"encryptionroot": "-", "keyformat": "none", "keylocation": "none", "keystatus": "-"}


class TestEncryptionRoot(unittest.TestCase):
    def test_encrypted_pool(self):
        fake = FakeZfs({"rpool": encrypted()})
        self.assertEqual(zp.encryption_root("rpool", fake), "rpool")

    def test_not_encrypted(self):
        fake = FakeZfs({"rpool": PLAIN})
        self.assertIsNone(zp.encryption_root("rpool", fake))

    def test_raw_key(self):
        fake = FakeZfs({"rpool": encrypted(keyformat="raw")})
        with self.assertRaisesRegex(zp.Stop, "not a passphrase but raw"):
            zp.encryption_root("rpool", fake)

    def test_key_in_a_file(self):
        fake = FakeZfs({"rpool": encrypted(keylocation="file:///etc/zfs/key")})
        with self.assertRaisesRegex(zp.Stop, "read from file:///etc/zfs/key"):
            zp.encryption_root("rpool", fake)

    def test_key_not_loaded(self):
        fake = FakeZfs({"rpool": encrypted(keystatus="unavailable")})
        with self.assertRaisesRegex(zp.Stop, "not loaded"):
            zp.encryption_root("rpool", fake)

    def test_unknown_pool(self):
        with self.assertRaisesRegex(zp.Stop, "cannot read tank"):
            zp.encryption_root("tank", FakeZfs({}))


class TestOtherRoots(unittest.TestCase):
    def test_only_the_own_roots(self):
        fake = FakeZfs({
            "rpool": encrypted(),
            "rpool/home": encrypted(),
            "rpool/vault": encrypted(root="rpool/vault"),
            "rpool/plain": PLAIN,
        })
        self.assertEqual(zp.other_roots("rpool", "rpool", fake), ["rpool/vault"])


class TestPassphrase(unittest.TestCase):
    def test_lengths(self):
        self.assertIsNotNone(zp.check_passphrase("1234567"))
        self.assertIsNone(zp.check_passphrase("12345678"))
        self.assertIsNone(zp.check_passphrase("x" * 512))
        self.assertIsNotNone(zp.check_passphrase("x" * 513))
        # 512 bytes, not characters: é is two bytes.
        self.assertIsNotNone(zp.check_passphrase("é" * 257))

    def test_verify_current(self):
        fake = FakeZfs({"rpool": encrypted()})
        self.assertTrue(zp.verify_current("rpool", "current-pass", fake))
        self.assertFalse(zp.verify_current("rpool", "wrong-pass", fake))
        self.assertEqual(fake.calls[0], (["zfs", "load-key", "-n", "-L", "prompt", "rpool"],
                                         "current-pass"))

    def test_change(self):
        fake = FakeZfs({"rpool": encrypted()})
        zp.change("rpool", "new-passphrase", fake)
        self.assertEqual(fake.calls, [(["zfs", "change-key", "rpool"], "new-passphrase")])

    def test_change_fails(self):
        fake = FakeZfs({"rpool": encrypted()}, fail=("change-key",))
        with self.assertRaisesRegex(zp.Stop, "cannot change the passphrase of rpool"):
            zp.change("rpool", "new-passphrase", fake)


class TestAskNew(unittest.TestCase):
    def ask(self, answers):
        answers = iter(answers)
        return lambda prompt: next(answers)

    def test_same_twice(self):
        self.assertEqual(zp.ask_new(self.ask(["new-passphrase", "new-passphrase"])),
                         "new-passphrase")

    def test_asks_again_after_a_short_or_different_one(self):
        answers = ["short", "new-passphrase", "other-passphrase", "new-passphrase", "new-passphrase"]
        self.assertEqual(zp.ask_new(self.ask(answers)), "new-passphrase")

    def test_empty(self):
        with self.assertRaisesRegex(zp.Stop, "no new passphrase"):
            zp.ask_new(self.ask([""]))


if __name__ == '__main__':
    unittest.main()
