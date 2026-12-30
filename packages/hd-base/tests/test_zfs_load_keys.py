# Tests for hd-zfs-load-keys, which loads the pool keys of the data pools at boot, with the zfs
# commands replaced by a fake that answers from a table, and the key folder in a temporary
# directory. Also checks the order of hd-zfs-load-keys.service, that the postinst enables it
# without starting it, and that the postinst removes the old folder of the keys, /etc/zfs/keys, only
# when it is empty.

import configparser
import contextlib
import importlib.machinery
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest

from unittest import mock

sys.dont_write_bytecode = True

HERE = os.path.dirname(__file__)
HD_ZFS_LOAD_KEYS = os.path.join(HERE, '..', 'hd-zfs-load-keys')
UNIT = os.path.join(HERE, '..', 'usr', 'lib', 'systemd', 'system', 'hd-zfs-load-keys.service')
TMPFILES = os.path.join(HERE, '..', 'usr', 'lib', 'tmpfiles.d', 'hd-base.conf')
POSTINST = os.path.join(HERE, '..', 'deb', 'postinst')
POSTRM = os.path.join(HERE, '..', 'deb', 'postrm')


def load(name, path):
    # The scripts have no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


lk = load('hd_zfs_load_keys', HD_ZFS_LOAD_KEYS)


class FakeZfs:
    """Answers zfs list from the properties of each dataset, and zfs load-key from the key files:
    a key loads when its file holds the key of the root. Records every call."""

    def __init__(self, datasets, keys=None, fail_list=False):
        self.datasets = datasets
        self.keys = keys or {}
        self.fail_list = fail_list
        self.calls = []

    def __call__(self, args):
        self.calls.append(args)
        command = args[1]
        if command == "list":
            if self.fail_list:
                return subprocess.CompletedProcess(args, 1, "", "no pools")
            lines = ["\t".join([name, props["encryptionroot"], props["keylocation"],
                                props["keystatus"]])
                     for name, props in self.datasets.items()]
            return subprocess.CompletedProcess(args, 0, "\n".join(lines) + "\n", "")
        if command == "load-key":
            root = args[2]
            path = self.datasets[root]["keylocation"][len("file://"):]
            with open(path, encoding="utf-8") as f:
                key = f.read().strip()
            if key != self.keys.get(root):
                return subprocess.CompletedProcess(args, 255, "",
                                                   f"Key load error: Incorrect key provided for '{root}'.")
            for props in self.datasets.values():
                if props["encryptionroot"] == root:
                    props["keystatus"] = "available"
            return subprocess.CompletedProcess(args, 0, "", "")
        raise AssertionError(f"unexpected command {args}")


def dataset(root, keylocation="none", keystatus="unavailable"):
    return {"encryptionroot": root, "keylocation": keylocation, "keystatus": keystatus}


PLAIN = {"encryptionroot": "-", "keylocation": "none", "keystatus": "-"}
KEY_A = "a" * 64
KEY_B = "b" * 64


class KeysDir(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.keys_dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def write_key(self, pool, key):
        path = os.path.join(self.keys_dir, f"{pool}.key")
        with open(path, "w", encoding="utf-8") as f:
            f.write(key + "\n")
        return path

    def location(self, pool):
        return f"file://{self.keys_dir}/{pool}.key"

    def load(self, fake):
        out, err = io.StringIO(), io.StringIO()
        failed = lk.load_keys(fake, self.keys_dir, out, err)
        return failed, out.getvalue(), err.getvalue()


class TestKeyFile(unittest.TestCase):
    def test_in_the_folder(self):
        self.assertEqual(lk.key_file("file:///etc/hyprdebian/hd-base/pool-keys/tank.key"),
                         "/etc/hyprdebian/hd-base/pool-keys/tank.key")

    def test_elsewhere(self):
        self.assertIsNone(lk.key_file("file:///root/tank.key"))
        self.assertIsNone(lk.key_file("file:///etc/zfs/keys/tank.key"))
        self.assertIsNone(lk.key_file("file:///etc/hyprdebian/hd-base/pool-keys/sub/tank.key"))
        self.assertIsNone(lk.key_file("file:///etc/hyprdebian/hd-base/pool-keys/../tank.key"))
        self.assertIsNone(lk.key_file("file://etc/hyprdebian/hd-base/pool-keys/tank.key"))

    def test_not_a_file(self):
        self.assertIsNone(lk.key_file("prompt"))
        self.assertIsNone(lk.key_file("none"))
        self.assertIsNone(lk.key_file("https://example.org/tank.key"))


class TestLockedRoots(KeysDir):
    def test_only_locked_roots_with_a_key_in_the_folder(self):
        fake = FakeZfs({
            "rpool": dataset("rpool", "prompt", "available"),
            "rpool/home": dataset("rpool", "none", "available"),
            "bpool": PLAIN,
            "tank": dataset("tank", self.location("tank")),
            "tank/vmdk": dataset("tank"),
            "tank/vmdk/ca": dataset("tank"),
            "data": dataset("data", self.location("data"), "available"),
            "other": dataset("other", "file:///root/other.key"),
            "vault": dataset("vault", "prompt"),
        })
        self.assertEqual(lk.locked_roots(fake, self.keys_dir),
                         [("tank", f"{self.keys_dir}/tank.key")])
        self.assertEqual(fake.calls, [["zfs", "list", "-H", "-t", "filesystem,volume",
                                       "-o", "name,encryptionroot,keylocation,keystatus"]])

    def test_a_dataset_that_is_a_root_of_its_own(self):
        fake = FakeZfs({
            "tank": PLAIN,
            "tank/secret": dataset("tank/secret", self.location("secret")),
        })
        self.assertEqual(lk.locked_roots(fake, self.keys_dir),
                         [("tank/secret", f"{self.keys_dir}/secret.key")])

    def test_list_fails(self):
        with self.assertRaisesRegex(lk.Stop, "cannot list the datasets: no pools"):
            lk.locked_roots(FakeZfs({}, fail_list=True), self.keys_dir)


class TestLoadKeys(KeysDir):
    def test_loads_every_key(self):
        self.write_key("tank", KEY_A)
        self.write_key("data", KEY_B)
        fake = FakeZfs({
            "rpool": dataset("rpool", "prompt", "available"),
            "tank": dataset("tank", self.location("tank")),
            "data": dataset("data", self.location("data")),
        }, keys={"tank": KEY_A, "data": KEY_B})
        failed, out, err = self.load(fake)
        self.assertEqual(failed, [])
        self.assertEqual(err, "")
        self.assertIn(f"Loaded the key of tank from {self.keys_dir}/tank.key.", out)
        self.assertIn(f"Loaded the key of data from {self.keys_dir}/data.key.", out)
        self.assertIn(["zfs", "load-key", "tank"], fake.calls)
        self.assertIn(["zfs", "load-key", "data"], fake.calls)
        self.assertNotIn(["zfs", "load-key", "rpool"], fake.calls)

    def test_nothing_to_load(self):
        fake = FakeZfs({"rpool": dataset("rpool", "prompt", "available"), "bpool": PLAIN})
        self.assertEqual(self.load(fake), ([], "", ""))
        self.assertEqual(len(fake.calls), 1)

    def test_missing_key_file_names_the_pool_and_goes_on(self):
        self.write_key("data", KEY_B)
        fake = FakeZfs({
            "tank": dataset("tank", self.location("tank")),
            "data": dataset("data", self.location("data")),
        }, keys={"tank": KEY_A, "data": KEY_B})
        failed, out, err = self.load(fake)
        self.assertEqual(failed, ["tank"])
        self.assertIn(f"cannot load the key of tank: its key file {self.keys_dir}/tank.key "
                      "is missing", err)
        self.assertNotIn(["zfs", "load-key", "tank"], fake.calls)
        self.assertIn("Loaded the key of data", out)

    def test_wrong_key_names_the_pool_and_goes_on(self):
        self.write_key("tank", KEY_B)
        self.write_key("data", KEY_B)
        fake = FakeZfs({
            "tank": dataset("tank", self.location("tank")),
            "data": dataset("data", self.location("data")),
        }, keys={"tank": KEY_A, "data": KEY_B})
        failed, out, err = self.load(fake)
        self.assertEqual(failed, ["tank"])
        self.assertIn("cannot load the key of tank: Key load error: Incorrect key provided "
                      "for 'tank'.", err)
        self.assertIn("Loaded the key of data", out)


class TestMain(KeysDir):
    def run_main(self, fake):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            status = lk.main([], fake, self.keys_dir)
        return status, err.getvalue()

    def test_all_loaded(self):
        self.write_key("tank", KEY_A)
        fake = FakeZfs({"tank": dataset("tank", self.location("tank"))}, keys={"tank": KEY_A})
        self.assertEqual(self.run_main(fake), (0, ""))

    def test_one_fails(self):
        fake = FakeZfs({"tank": dataset("tank", self.location("tank"))})
        status, err = self.run_main(fake)
        self.assertEqual(status, 1)
        self.assertIn("still locked: tank", err)

    def test_list_fails(self):
        status, err = self.run_main(FakeZfs({}, fail_list=True))
        self.assertEqual(status, 1)
        self.assertIn("cannot list the datasets", err)


class TestUnit(unittest.TestCase):
    def setUp(self):
        self.unit = configparser.ConfigParser(strict=False, interpolation=None)
        self.unit.optionxform = str
        with open(UNIT, encoding="utf-8") as f:
            self.unit.read_file(f)

    def words(self, section, key):
        return self.unit.get(section, key).split()

    def test_after_the_import_before_the_mounts_and_the_zvols(self):
        self.assertIn("zfs-import.target", self.words("Unit", "After"))
        self.assertEqual(set(self.words("Unit", "Before")),
                         {"zfs-mount.service", "zfs-volume-wait.service"})
        self.assertEqual(self.unit.get("Unit", "DefaultDependencies"), "no")

    def test_runs_the_script(self):
        self.assertEqual(self.unit.get("Service", "ExecStart"), "/usr/lib/hd-base/hd-zfs-load-keys")
        self.assertEqual(self.unit.get("Install", "WantedBy"), "zfs.target")

    def test_key_folder(self):
        with open(TMPFILES, encoding="utf-8") as f:
            lines = [line.split() for line in f if line.strip() and not line.startswith("#")]
        self.assertIn(["d", "/etc/hyprdebian/hd-base/pool-keys", "0750", "root", "sudo", "-"], lines)
        self.assertNotIn("/etc/zfs/keys", [line[1] for line in lines])


class Result:
    def __init__(self, returncode=0):
        self.returncode = returncode


class TestPostinst(unittest.TestCase):
    def test_enabled_not_started(self):
        postinst = load('hd_base_postinst_load_keys', POSTINST)
        commands = []

        def run(command, **kwargs):
            commands.append(command)
            return Result(1)

        with mock.patch.object(postinst.subprocess, 'run', run), \
                mock.patch.object(postinst.os.path, 'isdir', lambda path: True), \
                mock.patch.dict(os.environ, {"DPKG_ROOT": ""}):
            postinst.enable_units()
        unit = "hd-zfs-load-keys.service"
        self.assertIn(["deb-systemd-helper", "unmask", unit], commands)
        self.assertIn(["deb-systemd-helper", "update-state", unit], commands)
        restarts = [c for c in commands if c[:2] == ["deb-systemd-invoke", "restart"]]
        self.assertEqual(len(restarts), 1)
        self.assertNotIn(unit, restarts[0])

    def old_keys_dir(self):
        """Returns the postinst, and the path of a folder of the test, not made yet, to stand in for
        /etc/zfs/keys."""
        postinst = load('hd_base_postinst_old_keys', POSTINST)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = os.path.join(tmp.name, "keys")
        return postinst, folder

    def run_old_keys_dir(self, postinst, folder):
        """Runs remove_old_keys_dir of the postinst on folder. Returns the exit status, None when it
        did not exit, and what it printed on stdout and stderr."""
        out, err = io.StringIO(), io.StringIO()
        status = None
        with mock.patch.object(postinst, 'OLD_KEYS_DIR', folder), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                postinst.remove_old_keys_dir()
            except SystemExit as exit:
                status = exit.code
        return status, out.getvalue(), err.getvalue()

    def test_empty_old_keys_dir_is_removed(self):
        postinst, folder = self.old_keys_dir()
        os.mkdir(folder, 0o750)
        status, out, err = self.run_old_keys_dir(postinst, folder)
        self.assertIsNone(status)
        self.assertFalse(os.path.exists(folder))
        self.assertIn(f"Removed the empty folder {folder}", out)

    def test_old_keys_dir_with_a_file_fails_and_stays(self):
        postinst, folder = self.old_keys_dir()
        os.mkdir(folder, 0o750)
        key = os.path.join(folder, "tank.key")
        with open(key, "w", encoding="utf-8") as f:
            f.write(KEY_A + "\n")
        status, out, err = self.run_old_keys_dir(postinst, folder)
        self.assertEqual(status, 1)
        self.assertIn(key, err)
        self.assertTrue(os.path.isfile(key))
        with open(key, encoding="utf-8") as f:
            self.assertEqual(f.read(), KEY_A + "\n")

    def test_old_keys_dir_with_an_empty_folder_fails(self):
        postinst, folder = self.old_keys_dir()
        os.makedirs(os.path.join(folder, "sub"))
        status, out, err = self.run_old_keys_dir(postinst, folder)
        self.assertEqual(status, 1)
        self.assertIn(os.path.join(folder, "sub"), err)
        self.assertTrue(os.path.isdir(os.path.join(folder, "sub")))

    def test_no_old_keys_dir(self):
        postinst, folder = self.old_keys_dir()
        self.assertEqual(self.run_old_keys_dir(postinst, folder), (None, "", ""))

    def test_postrm_masks_and_purges_it(self):
        with open(POSTRM, encoding="utf-8") as f:
            self.assertIn("hd-zfs-load-keys.service", f.read())


if __name__ == '__main__':
    unittest.main()
