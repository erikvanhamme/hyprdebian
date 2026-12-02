# Tests for hd-up, which upgrades the system after a ZFS snapshot, on the parts that read the
# simulation of apt-get, the configuration and the list of snapshots.

import contextlib
import importlib.machinery
import importlib.util
import io
import os
import sys
import tempfile
import unittest

from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))

from hyprdebian import work

HD_UP = os.path.join(os.path.dirname(__file__), '..', 'hd-up')


def load_hd_up():
    # hd-up has no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader('hd_up', HD_UP)
    spec = importlib.util.spec_from_loader('hd_up', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


up = load_hd_up()

SIMULATION = """NOTE: This is only a simulation!
Reading package lists...
The following packages will be upgraded:
  bash libc6
Remv old-tool [1.0-1]
Inst libc6 [2.41-1] (2.41-2 Debian:13 [amd64])
Inst bash [5.2-1] (5.2-2 Debian:13 [amd64])
Inst linux-image-6.12.9 (6.12.9-1 Debian:13 [amd64])
Conf libc6 (2.41-2 Debian:13 [amd64])
Conf bash (5.2-2 Debian:13 [amd64])
"""


class TestSimulation(unittest.TestCase):
    def test_installs_and_removals(self):
        self.assertEqual(up.parse_simulation(SIMULATION),
                         (["libc6", "bash", "linux-image-6.12.9"], ["old-tool"]))

    def test_nothing_to_do(self):
        self.assertEqual(up.parse_simulation("Reading package lists...\n0 upgraded\n"), ([], []))


class TestKeep(unittest.TestCase):
    def keep(self, config):
        with contextlib.redirect_stderr(io.StringIO()):
            return up.keep_count(config)

    def test_default(self):
        self.assertEqual(self.keep({}), up.KEEP_DEFAULT)
        self.assertEqual(self.keep({"hd-up": {}}), up.KEEP_DEFAULT)

    def test_configured(self):
        self.assertEqual(self.keep({"hd-up": {"keep": 3}}), 3)

    def test_invalid_falls_back(self):
        for value in [0, -1, "4", 2.5, True, None]:
            self.assertEqual(self.keep({"hd-up": {"keep": value}}), up.KEEP_DEFAULT)
        self.assertEqual(self.keep({"hd-up": 5}), up.KEEP_DEFAULT)


LISTING = "\n".join([
    "rpool/hyprdebian@install\t100",
    "rpool/hyprdebian@hd-up-2026-10-20_043000\t400",
    "rpool/hyprdebian@hd-up-2026-10-06_043000\t200",
    "rpool/hyprdebian@before-test\t250",
    "rpool/hyprdebian@hd-up-test\t260",
    "rpool/hyprdebian@hd-up-2026-10-13_043000\t300",
]) + "\n"


class TestPrune(unittest.TestCase):
    def test_oldest_beyond_keep(self):
        self.assertEqual(up.snapshots_to_prune(LISTING, 1), [
            "rpool/hyprdebian@hd-up-2026-10-06_043000",
            "rpool/hyprdebian@hd-up-2026-10-13_043000",
        ])

    def test_other_snapshots_stay(self):
        self.assertEqual(up.snapshots_to_prune(LISTING, 2),
                         ["rpool/hyprdebian@hd-up-2026-10-06_043000"])
        self.assertEqual(up.snapshots_to_prune(LISTING, 3), [])
        self.assertEqual(up.snapshots_to_prune("", 1), [])


class TestAptOptions(unittest.TestCase):
    def test_unattended_keeps_conffiles(self):
        self.assertIn("Dpkg::Options::=--force-confold", up.apt_options(True))
        self.assertNotIn("Dpkg::Options::=--force-confold", up.apt_options(False))


class TestWorkLock(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, "work.lock")
        open(path, "w").close()
        for patch in (mock.patch.object(work, "LOCK_FILE", path),
                      mock.patch.object(up, "LOCK_FILE", os.path.join(tmp.name, "up.lock")),
                      mock.patch.object(up.os, "geteuid", return_value=0),
                      mock.patch.object(up.sys, "argv", ["hd-up"])):
            patch.start()
            self.addCleanup(patch.stop)

    def run_main(self, upgrade):
        """Runs main() with another upgrade(). Returns its exit status and its errors."""
        # In a child, as hd-up keeps its own lock until the process ends.
        read, write = os.pipe()
        pid = os.fork()
        if pid == 0:
            code = 99
            try:
                os.close(read)
                os.dup2(write, 2)
                sys.stderr = os.fdopen(2, "w", closefd=False)
                sys.stdout = io.TextIOWrapper(io.BytesIO())
                up.upgrade = upgrade
                up.main()
            except SystemExit as e:
                code = e.code
            finally:
                sys.stderr.flush()
                os._exit(code)
        os.close(write)
        with os.fdopen(read) as f:
            errors = f.read()
        return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), errors

    def assert_free(self):
        lock = work.take()
        self.assertIsNotNone(lock)
        lock.close()

    def test_holds_the_lock_while_it_upgrades(self):
        status, errors = self.run_main(lambda unattended: 7 if work.take() is None else 8)
        self.assertEqual((status, errors), (7, ""))
        self.assert_free()

    def test_runs_next_to_other_work(self):
        with work.hold():
            self.assertEqual(self.run_main(lambda unattended: 0), (0, ""))

    def test_releases_the_lock_when_it_is_killed(self):
        status, _ = self.run_main(lambda unattended: os.kill(os.getpid(), 9))
        self.assertEqual(status, -9)
        self.assert_free()

    def test_stops_when_the_system_is_about_to_reboot(self):
        with work.take():
            status, errors = self.run_main(lambda unattended: 7)
        self.assertEqual(status, 1)
        self.assertIn("the system is about to reboot", errors)


if __name__ == '__main__':
    unittest.main()
