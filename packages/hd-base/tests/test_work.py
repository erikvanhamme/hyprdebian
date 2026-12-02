# Tests for the work lock, hyprdebian.work, on a lock file in a temporary directory.

import os
import subprocess
import sys
import tempfile
import unittest

from unittest import mock

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib")
sys.dont_write_bytecode = True
sys.path.insert(0, LIB)

from hyprdebian import work

# Holds the lock and says so, then runs a command that outlives a kill of this process.
HOLDER = """
import subprocess, sys
from hyprdebian import work
work.LOCK_FILE = sys.argv[1]
lock = work.hold()
child = subprocess.Popen(["sleep", "60"], stdout=subprocess.DEVNULL)
print(child.pid, flush=True)
child.wait()
"""


class TestWorkLock(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "work.lock")
        open(self.path, "w").close()
        patch = mock.patch.object(work, "LOCK_FILE", self.path)
        patch.start()
        self.addCleanup(patch.stop)

    def test_work_shares_the_lock(self):
        first = work.hold()
        second = work.hold()
        self.assertIsNone(work.take())
        first.close()
        self.assertIsNone(work.take())
        second.close()
        with work.take():
            pass

    def test_work_is_refused_while_a_reboot_job_has_the_lock(self):
        with work.take():
            with self.assertRaisesRegex(work.WorkLockError, "about to reboot"):
                work.hold()
            self.assertIsNone(work.take())
        work.hold().close()

    def test_lock_is_released_after_an_error(self):
        with self.assertRaises(ValueError):
            with work.hold():
                raise ValueError
        work.take().close()

    def test_lock_is_released_by_a_kill_and_not_inherited(self):
        holder = subprocess.Popen([sys.executable, "-c", HOLDER, self.path], text=True,
                                  stdout=subprocess.PIPE, env=dict(os.environ, PYTHONPATH=LIB))
        with holder:
            child = int(holder.stdout.readline())
            try:
                self.assertIsNone(work.take())
                holder.kill()
                holder.wait()
                os.kill(child, 0)
                work.take().close()
            finally:
                os.kill(child, 9)

    def test_missing_lock_file(self):
        os.remove(self.path)
        with self.assertRaisesRegex(work.WorkLockError, "cannot open the work lock"):
            work.hold()

    @unittest.skipIf(os.geteuid() == 0, "root can write every file")
    def test_reader_can_only_share_the_lock(self):
        os.chmod(self.path, 0o444)
        work.hold().close()
        with self.assertRaises(PermissionError):
            work.take()
        with open(self.path, "rb") as f:
            with self.assertRaises(OSError):
                work.set_lock(f, work.fcntl.F_WRLCK)


if __name__ == "__main__":
    unittest.main()
