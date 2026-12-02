# Tests for hd-rollback, which runs in the initrd. They run the script with stubs of the commands
# that change something on PATH, answer its prompts, and check the calls the stubs logged and what
# the script printed.

import os
import pty
import select
import shutil
import signal
import subprocess
import tempfile
import time
import unittest

HD_ROLLBACK = os.path.join(os.path.dirname(__file__), '..', 'hd-rollback')

# Every stub logs its call, then runs the first rule that matches it: the rules are branches of
# case, matched with the whole call.
STUB = """#!/bin/sh
call="$(basename "$0")${*:+ $*}"
echo "$call" >> "$STUB_DIR/log"
case $call in
%s
esac
exit 0
"""
STUBS = ["zpool", "zfs", "mount", "mount.zfs", "umount", "chroot", "reboot", "modprobe", "udevadm"]

DATASET = "rpool/hyprdebian"
NEWEST = f"{DATASET}@hd-up-2026-11-24_043000"
MIDDLE = f"{DATASET}@hd-up-2026-11-20_180000"
OLDEST = f"{DATASET}@install"
SNAPSHOTS = "\n".join([
    f"{NEWEST}\t1795491000\tunattended",
    f"{MIDDLE}\t1795194000\tmanual",
    f"{OLDEST}\t1793000000\t-",
])

# What the stubs do unless a scenario has a rule before these.
RULES = """
"zpool list "*) exit 1 ;;
"zfs get "*encryptionroot*) echo rpool ;;
"zfs list "*) cat "$STUB_DIR/snapshots" ;;
"""


class RollbackCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.root = os.path.join(self.dir, "root")
        os.makedirs(os.path.join(self.root, "etc/systemd/system"))
        self.add_esp("efi", "AAAA-0001")
        with open(os.path.join(self.dir, "snapshots"), "w") as f:
            f.write(SNAPSHOTS + "\n")

    def add_esp(self, name, uuid):
        path = os.path.join(self.root, f"etc/systemd/system/boot-{name}.mount")
        with open(path, "w") as f:
            f.write(f"[Unit]\nDescription=x\n\n[Mount]\nWhat=UUID={uuid}\nWhere=/boot/{name}\n")

    def prepare(self, rules):
        for name in STUBS:
            path = os.path.join(self.dir, name)
            with open(path, "w") as f:
                f.write(STUB % (rules + RULES))
            os.chmod(path, 0o755)
        return {**os.environ, "PATH": f"{self.dir}:{os.environ['PATH']}", "STUB_DIR": self.dir,
                "rootmnt": self.root}

    def run_rollback(self, answers, rules=""):
        env = self.prepare(rules)
        self.result = subprocess.run(["sh", HD_ROLLBACK], input=answers, env=env, text=True,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
        self.output = self.result.stdout
        return self.log()

    def log(self):
        path = os.path.join(self.dir, "log")
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return [line.strip().replace(self.root, "ROOT") for line in f]

    def clear_log(self):
        path = os.path.join(self.dir, "log")
        if os.path.exists(path):
            os.remove(path)

    def assert_not_rolled_back(self, log):
        self.assertEqual([c for c in log if c.startswith("zfs rollback")], [])
        self.assertEqual([c for c in log if c.startswith("reboot") or "update-esps" in c], [])
        self.assert_mounts_read_only(log)
        self.assert_all_unmounted(log)
        self.assertIn("Nothing was rolled back", self.output)

    def assert_mounts_read_only(self, log):
        for call in log:
            if call.startswith("mount.zfs "):
                self.assertIn(" -o zfsutil,ro ", call)
            if " vfat " in call:
                self.assertIn(" -o ro,", call)

    def assert_all_unmounted(self, log):
        self.assertEqual(log.count(f"mount.zfs -o zfsutil,ro {DATASET} ROOT"),
                         log.count("umount ROOT"))

    def assert_exported_last(self, log):
        self.assertEqual(log[-1], "zpool export rpool")


class TestListing(RollbackCase):
    def test_snapshots_with_time_and_origin(self):
        log = self.run_rollback("\n")
        self.assertIn("zfs list -H -p -t snapshot -d 1 -o name,creation,org.hyprdebian:hd-up "
                      f"-S createtxg {DATASET}", log)
        lines = [" ".join(line.split()) for line in self.output.splitlines()]
        self.assertIn("1 2026-11-24 03:30 hd-up-2026-11-24_043000 (hd-up, unattended)", lines)
        self.assertIn("2 2026-11-20 17:00 hd-up-2026-11-20_180000 (hd-up, manual)", lines)
        self.assertIn("3 2026-10-26 07:33 install", lines)

    def test_imports_without_mounting_then_loads_the_key(self):
        log = self.run_rollback("\n")
        self.assertIn("zpool import -N rpool", log)
        self.assertLess(log.index("zpool import -N rpool"), log.index("zfs load-key rpool"))

    def test_no_key_for_a_pool_without_encryption(self):
        log = self.run_rollback("\n", '"zfs get "*) echo - ;;')
        self.assertNotIn("zfs load-key rpool", log)

    def test_no_snapshots(self):
        log = self.run_rollback("", '"zfs list "*) ;;')
        self.assert_not_rolled_back(log)
        self.assert_exported_last(log)


class TestFailureBefore(RollbackCase):
    def test_import_fails(self):
        log = self.run_rollback("1\ny\n", '"zpool import "*) exit 1 ;;')
        self.assert_not_rolled_back(log)
        self.assertNotIn("zpool export rpool", log)
        self.assertEqual(self.result.returncode, 1)

    def test_pool_that_is_imported_already_is_left_alone(self):
        log = self.run_rollback("1\ny\n", '"zpool list "*) ;;')
        self.assert_not_rolled_back(log)
        self.assertNotIn("zpool export rpool", log)
        self.assertNotIn("zpool import -N rpool", log)

    def test_wrong_passphrase(self):
        log = self.run_rollback("1\ny\n", '"zfs load-key "*) exit 255 ;;')
        self.assert_not_rolled_back(log)
        self.assert_exported_last(log)

    def test_rollback_fails(self):
        log = self.run_rollback("1\ny\n", '"zfs rollback "*) exit 1 ;;')
        self.assertEqual([c for c in log if c.startswith("reboot") or "update-esps" in c], [])
        self.assert_mounts_read_only(log)
        self.assert_exported_last(log)
        self.assertIn("failed", self.output)


class TestCheck(RollbackCase):
    def assert_refused(self, log):
        self.assert_not_rolled_back(log)
        self.assert_exported_last(log)
        self.assertEqual(self.result.returncode, 1)
        self.assertEqual([c for c in log if c.startswith("zfs list ")], [])
        self.assertNotIn("which number", self.output)

    def check_calls(self, log):
        return log[log.index("zfs load-key rpool") + 1:
                   [i for i, c in enumerate(log) if c.startswith("zfs list ")][0]]

    def expected(self, *esps):
        binds = ["dev", "proc", "sys", "run"]
        return [
            f"mount.zfs -o zfsutil,ro {DATASET} ROOT",
            *[f"mount -o bind /{d} ROOT/{d}" for d in binds],
            *[f"chroot ROOT mount -t vfat -o ro,umask=0077 UUID={uuid} /boot/{name}"
              for name, uuid in esps],
            *[f"umount ROOT/boot/{name}" for name, _ in reversed(esps)],
            *[f"umount ROOT/{d}" for d in reversed(binds)],
            "umount ROOT",
        ]

    def test_one_esp(self):
        log = self.run_rollback("\n")
        self.assertEqual(self.check_calls(log), self.expected(("efi", "AAAA-0001")))
        self.assertIn("which number", self.output)

    def test_two_esps(self):
        self.add_esp("efi2", "AAAA-0002")
        log = self.run_rollback("\n")
        self.assertEqual(self.check_calls(log),
                         self.expected(("efi", "AAAA-0001"), ("efi2", "AAAA-0002")))
        self.assertIn("which number", self.output)

    def test_each_missing_esp(self):
        self.add_esp("efi2", "AAAA-0002")
        for name, uuid, other in [("efi", "AAAA-0001", "AAAA-0002"),
                                  ("efi2", "AAAA-0002", "AAAA-0001")]:
            with self.subTest(esp=name):
                self.clear_log()
                log = self.run_rollback("1\ny\n", f'*vfat*"{uuid}"*) exit 32 ;;')
                self.assert_refused(log)
                self.assertIn(f"UUID={uuid} on /boot/{name}\n", self.output)
                self.assertNotIn(other, self.output)
                # Only what was mounted is unmounted.
                self.assertNotIn(f"umount ROOT/boot/{name}", log)

    def test_names_both_missing_esps(self):
        self.add_esp("efi2", "AAAA-0002")
        log = self.run_rollback("1\ny\n", '*vfat*) exit 32 ;;')
        self.assert_refused(log)
        self.assertIn("AAAA-0001", self.output)
        self.assertIn("AAAA-0002", self.output)

    def test_no_mount_unit(self):
        os.remove(os.path.join(self.root, "etc/systemd/system/boot-efi.mount"))
        log = self.run_rollback("1\ny\n")
        self.assert_refused(log)
        self.assertIn("boot-efi.mount does not name one", self.output)

    def test_mount_unit_without_device(self):
        with open(os.path.join(self.root, "etc/systemd/system/boot-efi2.mount"), "w") as f:
            f.write("[Mount]\nWhere=/boot/efi2\n")
        log = self.run_rollback("1\ny\n")
        self.assert_refused(log)
        self.assertIn("boot-efi2.mount does not name one", self.output)

    def test_root_cannot_be_mounted(self):
        log = self.run_rollback("1\ny\n", '"mount.zfs "*) exit 1 ;;')
        self.assertEqual([c for c in log if c.startswith(("zfs rollback", "umount"))], [])
        self.assert_exported_last(log)

    def test_esp_cannot_be_unmounted(self):
        log = self.run_rollback("1\ny\n", '"umount "*/boot/efi) exit 1 ;;')
        self.assert_refused(log)


class TestQuit(RollbackCase):
    def test_at_the_choice(self):
        for answer in ["", "\n", "0\n", "4\n", "-1\n", "x\n", "1 2\n", "99999999999999999999\n"]:
            with self.subTest(answer=answer):
                log = self.run_rollback(answer)
                self.assert_not_rolled_back(log)
                self.assert_exported_last(log)
                self.assertEqual(self.result.returncode, 1)

    def test_at_the_confirmation(self):
        for answer in ["", "\n", "n\n", "Y\n", "yes\n"]:
            with self.subTest(answer=answer):
                log = self.run_rollback("2\n" + answer)
                self.assert_not_rolled_back(log)
                self.assert_exported_last(log)

    def ctrl_c(self, shell, answers, prompt):
        """Runs hd-rollback on a terminal, as in the initrd, and presses Ctrl-C at the prompt."""
        env = self.prepare("")
        pid, fd = pty.fork()
        if pid == 0:
            os.execvpe(shell[0], [*shell, HD_ROLLBACK], env)
        output = b""
        deadline = time.monotonic() + 20
        pressed = False
        typed = False
        while time.monotonic() < deadline:
            ready = select.select([fd], [], [], 0.2)[0]
            if ready:
                try:
                    data = os.read(fd, 4096)
                except OSError:
                    break
                if not data:
                    break
                output += data
            if answers and not typed and b"which number" in output:
                os.write(fd, answers.encode())
                typed = True
            if not pressed and prompt in output:
                time.sleep(0.2)
                os.write(fd, b"\x03")
                pressed = True
        else:
            os.kill(pid, signal.SIGKILL)
            os.waitpid(pid, 0)
            self.fail(f"Ctrl-C did not stop it: {output}")
        os.close(fd)
        os.waitpid(pid, 0)
        self.output = output.decode()
        return self.log()

    def test_ctrl_c(self):
        shells = [["sh"]]
        if shutil.which("busybox"):
            shells.append(["busybox", "sh"])
        for shell in shells:
            for answers, prompt in [("", b"which number"), ("2\n", b"(y/N)?")]:
                with self.subTest(shell=shell, prompt=prompt):
                    log = self.ctrl_c(shell, answers, prompt)
                    self.assert_not_rolled_back(log)
                    self.assert_exported_last(log)


class TestConfirmation(RollbackCase):
    def test_names_only_the_newer_snapshots(self):
        self.run_rollback("2\nn\n")
        destroyed = self.output.split("are destroyed:")[1]
        self.assertIn(f"  {NEWEST}\n", destroyed)
        self.assertNotIn(MIDDLE, destroyed)
        self.assertNotIn(OLDEST, destroyed)

    def test_the_newest_destroys_none(self):
        self.run_rollback("1\nn\n")
        self.assertIn(f"goes back to {NEWEST}", self.output)
        self.assertNotIn("destroyed", self.output)


class TestRollback(RollbackCase):
    # The calls from the rollback on, with one ESP.
    def expected(self, snapshot):
        return [
            f"zfs rollback -r {snapshot}",
            f"mount.zfs -o zfsutil {DATASET} ROOT",
            "mount -o bind /dev ROOT/dev",
            "mount -o bind /proc ROOT/proc",
            "mount -o bind /sys ROOT/sys",
            "mount -o bind /run ROOT/run",
            "chroot ROOT mount -t vfat -o umask=0077 UUID=AAAA-0001 /boot/efi",
            "chroot ROOT /usr/lib/hd-bootloader/update-esps",
            "umount ROOT/boot/efi",
            "umount ROOT/run",
            "umount ROOT/sys",
            "umount ROOT/proc",
            "umount ROOT/dev",
            "umount ROOT",
            "udevadm settle",
            "zpool export rpool",
        ]

    def from_rollback(self, log):
        start = [i for i, c in enumerate(log) if c.startswith("zfs rollback")][0]
        return log[start:]

    def test_newest(self):
        log = self.run_rollback("1\ny\n")
        self.assertEqual(self.from_rollback(log), self.expected(NEWEST) + ["reboot -f"])

    def test_older(self):
        log = self.run_rollback("3\ny\n")
        self.assertEqual(self.from_rollback(log), self.expected(OLDEST) + ["reboot -f"])

    def test_two_esps(self):
        self.add_esp("efi2", "AAAA-0002")
        log = self.run_rollback("1\ny\n")
        log = self.from_rollback(log)
        first = log.index("chroot ROOT mount -t vfat -o umask=0077 UUID=AAAA-0001 /boot/efi")
        self.assertEqual(log[first + 1:first + 3], [
            "chroot ROOT mount -t vfat -o umask=0077 UUID=AAAA-0002 /boot/efi2",
            "chroot ROOT /usr/lib/hd-bootloader/update-esps"])
        self.assertIn("umount ROOT/boot/efi2", log)

    def test_update_esps_fails(self):
        log = self.run_rollback("1\ny\n", '*update-esps) echo no space left; exit 1 ;;')
        self.assertEqual(self.from_rollback(log), self.expected(NEWEST))
        self.assertIn("no space left", self.output)
        self.assertIn("update-esps failed", self.output)
        self.assertEqual(self.result.returncode, 1)

    def test_esp_cannot_be_mounted(self):
        log = self.run_rollback("1\ny\n", '*vfat*" -o umask"*) exit 32 ;;')
        self.assertNotIn("chroot ROOT /usr/lib/hd-bootloader/update-esps", log)
        rolled_back = self.from_rollback(log)
        self.assertNotIn("umount ROOT/boot/efi", rolled_back)
        self.assertIn("UUID=AAAA-0001", self.output)
        self.assert_exported_last(log)

    def test_export_fails(self):
        log = self.run_rollback("1\ny\n", '"zpool export "*) exit 1 ;;')
        self.assertNotIn("reboot -f", log)
        self.assertIn("not rebooting", self.output)


if __name__ == "__main__":
    unittest.main()
