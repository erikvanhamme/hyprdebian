# Tests how hd-backup, hd-backup-vm, hd-backup-vms and hd-restore-vm hold the work lock of hd-base, on
# a lock file in a temporary directory. The tools run as programs, with a command they run made to hang.

import contextlib
import getpass
import json
import os
import signal
import subprocess
import sys
import time
import unittest

from unittest import mock

from helpers import CliTestCase, PACKAGE, RUN_TOOL, snapshot, write_file, write_stub
from test_vm import RESTORE_XML, FakeSystem, work

# A program that says it runs, and hangs.
HANG = '#!/bin/sh\ntouch "$FAKE_STATE/hanging"\nexec sleep 60\n'


class WorkLockTests:
    """The tests, for each of the tools. A class with them sets self.command, the command line of
    the tool, self.env, its environment, self.hang, a function that makes it hang in its work, and
    self.root, the folder where it would change something."""

    def start(self):
        process = subprocess.Popen(self.command, env=self.env, text=True, stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        self.addCleanup(self.end, process)
        process.stdin.write('\n' * 5)
        process.stdin.flush()
        return process

    def end(self, process):
        # The command that hangs too, also when the tool is gone already.
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.communicate()

    def start_hanging(self):
        self.hang()
        process = self.start()
        deadline = time.monotonic() + 20
        while not os.path.exists(os.path.join(self.state, 'hanging')):
            self.assertIsNone(process.poll(), 'the tool ended before its work')
            self.assertLess(time.monotonic(), deadline, 'the tool did not start its work')
            time.sleep(0.02)
        return process

    def assert_free(self):
        lock = work.take()
        self.assertIsNotNone(lock)
        lock.close()

    def test_holds_the_lock_and_shares_it(self):
        self.start_hanging()
        self.assertIsNone(work.take())
        work.hold().close()

    def test_runs_next_to_other_work_and_releases_the_lock(self):
        with work.hold():
            process = self.start()
            out = process.communicate()[0]
        self.assertEqual(process.returncode, 0, out)
        self.assert_free()

    def test_releases_the_lock_when_it_fails(self):
        self.fail_work()
        process = self.start()
        out = process.communicate()[0]
        self.assertEqual(process.returncode, 1, out)
        self.assertNotIn('about to reboot', out)
        self.assert_free()

    def test_releases_the_lock_when_it_is_killed(self):
        process = self.start_hanging()
        process.kill()
        process.wait()
        # The command that hangs still runs, and does not hold the lock.
        os.killpg(process.pid, 0)
        self.assert_free()

    def test_stops_with_nothing_changed_when_the_system_is_about_to_reboot(self):
        before = snapshot(self.root)
        with work.take():
            process = self.start()
            out = process.communicate()[0]
        self.assertEqual(process.returncode, 1, out)
        self.assertIn('Error: the system is about to reboot.', out)
        self.assertEqual(snapshot(self.root), before)


class VmWorkLockTests(WorkLockTests):
    def setUp(self):
        self.system = FakeSystem(self)
        self.root = self.system.root
        self.state = self.system.state
        self.env = dict(os.environ)

    def set_command(self, name, *args, **overrides):
        overrides['LOCK_FILE'] = self.system.work_lock
        self.command = [sys.executable, RUN_TOOL, os.path.join(PACKAGE, name), json.dumps(overrides), *args]

    def hang_call(self, command, subcommand):
        write_file(os.path.join(self.state, f'hang-{command}-{subcommand}'))


class TestBackupVm(VmWorkLockTests, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.set_command('hd-backup-vm', 'git', self.system.backups, getpass.getuser(), LOCK_DIR=self.root)

    def hang(self):
        self.hang_call('zfs', 'send')

    def fail_work(self):
        self.system.fail('zfs', 'send')


class TestBackupVms(VmWorkLockTests, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.script = write_stub(self.system.bin, 'hd-backup-vm', '#!/bin/sh\ntouch "$FAKE_STATE/ran"\n')
        config = os.path.join(self.root, 'config.json')
        write_file(config, json.dumps({'hd-backup': [{'vm': 'git', 'dir': '/b', 'owner': 'erik'}]}))
        self.set_command('hd-backup-vms', CONFIG_FILE=config, BACKUP_VM=self.script)

    def hang(self):
        write_file(self.script, HANG)

    def fail_work(self):
        write_file(self.script, '#!/bin/sh\nexit 1\n')


class TestRestoreVm(VmWorkLockTests, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.system.set_xml(RESTORE_XML.format(nvram=self.system.nvram))
        self.assertEqual(self.system.backup()[0], 0)
        self.set_command('hd-restore-vm', os.path.join(self.system.backups, 'git'),
                         NVRAM_DIR=os.path.join(self.root, 'libvirt-nvram'))

    def hang(self):
        self.hang_call('zfs', 'receive')

    def fail_work(self):
        self.system.fail('zfs', 'receive')


class TestBackup(WorkLockTests, CliTestCase):
    def setUp(self):
        super().setUp()
        self.use_lock()
        write_file(os.path.join(self.data, 'f'), 'x')
        self.target = self.path('target')
        self.state = self.path('state')
        self.bin = self.path('bin')
        for path in (self.target, self.state, self.bin):
            os.makedirs(path)
        self.run_cli('add-fileset', 'fs', self.data)
        self.run_cli('add-backup', 'bk', 'fs')
        self.run_cli('add-carrier', 'bk', 'c1')
        self.root = self.tmp
        self.command = self.tool('write', 'bk', self.target)
        self.env = dict(os.environ, HOME=self.home, TMPDIR=self.tempdir, FAKE_STATE=self.state,
                        PATH=self.bin + os.pathsep + os.environ['PATH'])

    def use_lock(self):
        patch = mock.patch.object(work, 'LOCK_FILE', self.work_lock)
        patch.start()
        self.addCleanup(patch.stop)

    def hang(self):
        write_stub(self.bin, 'tar', HANG)

    def fail_work(self):
        write_stub(self.bin, 'tar', '#!/bin/sh\nexit 2\n')

    def test_write_tape_is_refused_too(self):
        with work.take():
            result = self.run_cli('write-tape', 'bk', '/dev/null', expect=1)
        self.assertIn('Error: the system is about to reboot.', result.stdout)

    def test_other_commands_do_not_need_the_lock(self):
        with work.take():
            self.run_cli('summary')
            self.run_cli('update-filesets', 'fs')


if __name__ == '__main__':
    unittest.main()
