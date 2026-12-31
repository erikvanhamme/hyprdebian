# Tests for hd-backup-vm, hd-backup-vms and hd-restore-vm of the package hd-backup. virsh, zfs and
# zstd are replaced by tests/fake-command, which logs its calls and keeps the snapshots, the
# datasets and the defined VMs in a temporary folder.

import contextlib
import getpass
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import stat
import sys
import tempfile
import unittest

from unittest import mock

from helpers import snapshot

PACKAGE = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
# hyprdebian.work of this checkout, before that of an installed hd-base.
sys.path.insert(0, os.path.join(PACKAGE, '..', 'hd-base', 'lib'))

from hyprdebian import work

FAKE_COMMAND = os.path.join(PACKAGE, 'tests', 'fake-command')


def load(name):
    # The scripts have no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader(name.replace('-', '_'), os.path.join(PACKAGE, name))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


backup_vm = load('hd-backup-vm')
backup_vms = load('hd-backup-vms')
restore_vm = load('hd-restore-vm')

VM_XML = """<domain type='kvm' xmlns:qemu='http://libvirt.org/schemas/domain/qemu/1.0'>
  <name>git</name>
  <uuid>8a1c6d36-0d43-4b8e-9f4e-3f6a3d1d2c11</uuid>
  <os>
    <type arch='x86_64' machine='q35'>hvm</type>
    <nvram>{nvram}</nvram>
  </os>
  <devices>
    <disk type='block' device='disk'>
      <source dev='/dev/zvol/rpool/vm/git'/>
      <target dev='vda' bus='virtio'/>
    </disk>
    <disk type='block'>
      <source dev='/dev/zvol/dpool/vm/git-data'/>
      <target dev='vdb' bus='virtio'/>
    </disk>
    <disk type='file' device='cdrom'>
      <source file='/srv/iso/debian.iso'/>
      <target dev='sda' bus='sata'/>
    </disk>
    <interface type='bridge'>
      <mac address='52:54:00:12:34:56'/>
      <source bridge='br0'/>
    </interface>
  </devices>
  <qemu:commandline>
    <qemu:arg value='-no-hpet'/>
  </qemu:commandline>
</domain>
"""


def make_work_lock(test, directory):
    """Has the tools use a work lock in this directory. Returns its path."""
    path = os.path.join(directory, 'work.lock')
    open(path, 'w').close()
    patch = mock.patch.object(work, 'LOCK_FILE', path)
    patch.start()
    test.addCleanup(patch.stop)
    return path


class FakeSystem:
    """A temporary folder with the fake commands first on PATH, the XML of the VM, its NVRAM and
    the backup folder."""

    def __init__(self, test):
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.work_lock = make_work_lock(test, self.root)
        self.state = os.path.join(self.root, 'state')
        self.bin = os.path.join(self.root, 'bin')
        self.backups = os.path.join(self.root, 'backups')
        self.nvram = os.path.join(self.root, 'nvram', 'git_VARS.fd')
        for path in (self.state, self.bin, self.backups, os.path.dirname(self.nvram)):
            os.makedirs(path)
        for name in ('virsh', 'zfs', 'zstd'):
            os.symlink(FAKE_COMMAND, os.path.join(self.bin, name))

        with open(self.nvram, 'w') as f:
            f.write('nvram 1')
        self.set_xml(VM_XML.format(nvram=self.nvram))
        # The backup folder is an encrypted dataset that is not shared.
        self.mount(self.backups, 'fpool/backups/vm', encryption='aes-256-gcm')

        patches = [
            mock.patch.dict(os.environ, {'FAKE_STATE': self.state,
                                         'PATH': self.bin + os.pathsep + os.environ['PATH']}),
            mock.patch.object(backup_vm, 'LOCK_DIR', self.root),
        ]
        for patch in patches:
            patch.start()
            test.addCleanup(patch.stop)

        # Every run gets a timestamp of its own, also within the same second.
        seconds = itertools.count()
        patch = mock.patch.object(backup_vm.time, 'strftime',
                                  side_effect=lambda fmt: f'20261017_0330{next(seconds):02d}')
        patch.start()
        test.addCleanup(patch.stop)

    def set_xml(self, xml):
        with open(os.path.join(self.state, 'vm.xml'), 'w') as f:
            f.write(xml)

    def mount(self, folder, dataset, **properties):
        """Makes folder the mountpoint of dataset, with properties; the others are off."""
        with open(os.path.join(self.state, 'mounts'), 'a') as f:
            f.write(f'{folder} {dataset}\n')
        with open(os.path.join(self.state, 'properties'), 'a') as f:
            for name, value in properties.items():
                f.write(f'{dataset} {name} {value}\n')

    def unmount_all(self):
        os.remove(os.path.join(self.state, 'mounts'))

    def set_state(self, vm_state):
        with open(os.path.join(self.state, 'domstate'), 'w') as f:
            f.write(vm_state + '\n')

    def fail(self, command, subcommand):
        open(os.path.join(self.state, f'fail-{command}-{subcommand}'), 'w').close()

    def snapshots(self):
        path = os.path.join(self.state, 'snapshots')
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return f.read().split()

    def calls(self):
        with open(os.path.join(self.state, 'log')) as f:
            return [json.loads(line) for line in f]

    def backup(self, vm='git', backups=None, owner=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            status = backup_vm.main([vm, backups or self.backups, owner or getpass.getuser()])
        return status, out.getvalue()

    def files(self):
        return sorted(os.listdir(os.path.join(self.backups, 'git')))

    def read(self, name):
        with open(os.path.join(self.backups, 'git', name)) as f:
            return f.read()


class TestBackupVmParsing(unittest.TestCase):
    def test_datasets_are_the_zvols_without_cdroms(self):
        xml = VM_XML.format(nvram='/var/lib/libvirt/qemu/nvram/git_VARS.fd')
        self.assertEqual(backup_vm.vm_datasets(xml), ['rpool/vm/git', 'dpool/vm/git-data'])
        self.assertEqual(backup_vm.nvram_path(xml), '/var/lib/libvirt/qemu/nvram/git_VARS.fd')

    def test_other_disks_are_refused(self):
        image = "<domain><devices><disk type='file' device='disk'><source file='/a.qcow2'/></disk></devices></domain>"
        block = "<domain><devices><disk type='block'><source dev='/dev/sdb'/></disk></devices></domain>"
        empty = "<domain><devices/></domain>"
        for xml in (image, block, empty):
            with self.assertRaises(backup_vm.BackupError):
                backup_vm.vm_datasets(xml)
        self.assertEqual(backup_vm.nvram_path(empty), '')

    def test_snapshots_are_grouped_per_pool(self):
        self.assertEqual(backup_vm.pool_snapshots(['rpool/a', 'dpool/b', 'rpool/c'], 's'),
                         {'rpool': ['rpool/a@s', 'rpool/c@s'], 'dpool': ['dpool/b@s']})

    def open_folder(self, path):
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        return fd

    def test_sequence_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.open_folder(tmp)
            path = os.path.join(tmp, 'git.sequence')
            self.assertEqual(backup_vm.read_sequence(folder, 'git.sequence', path), (0, ''))
            with open(path, 'w') as f:
                f.write('3\n')
            self.assertEqual(backup_vm.read_sequence(folder, 'git.sequence', path), (3, ''))
            with open(path, 'w') as f:
                f.write('4 backup-20261017_033000\n')
            self.assertEqual(backup_vm.read_sequence(folder, 'git.sequence', path),
                             (4, 'backup-20261017_033000'))

    def test_malformed_sequence_file_is_an_error(self):
        for text in ('', 'x\n', '-1\n', '1 2 3\n', '1 ../../etc\n', '1 backup-x\n',
                     '1 backup-20261017_0330001\n', '\u0663\n'):
            with self.assertRaises(backup_vm.BackupError, msg=text) as raised:
                backup_vm.parse_sequence(text, '/b/git/git.sequence')
            self.assertIn('/b/git/git.sequence cannot be read', str(raised.exception))

    def test_earlier_streams(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ('rpool_vm_git.0000.zst', 'rpool_vm_git.0001.zst', 'rpool_vm_git2.0000.zst',
                         'rpool_vm_git.0000.zst.0a1b2c3d.tmp'):
                open(os.path.join(tmp, name), 'w').close()
            folder = self.open_folder(tmp)
            self.assertFalse(backup_vm.has_earlier_streams(folder, 'rpool_vm_git', 0))
            self.assertTrue(backup_vm.has_earlier_streams(folder, 'rpool_vm_git', 1))
            self.assertFalse(backup_vm.has_earlier_streams(folder, 'rpool_vm', 5))


class TestBackupVm(unittest.TestCase):
    def setUp(self):
        self.system = FakeSystem(self)

    def test_first_backup_is_full_then_incremental(self):
        status, out = self.system.backup()
        self.assertEqual(status, 0, out)
        self.assertEqual(self.system.files(), [
            'dpool_vm_git-data.0000.zst', 'git.sequence', 'git.xml', 'git_VARS.fd',
            'rpool_vm_git.0000.zst'])
        self.assertEqual(self.system.read('rpool_vm_git.0000.zst'),
                         'send rpool/vm/git@backup-20261017_033000\n')
        self.assertEqual(self.system.read('git.sequence'), '1 backup-20261017_033000\n')
        self.assertEqual(self.system.read('git_VARS.fd'), 'nvram 1')
        self.assertIn('<name>git</name>', self.system.read('git.xml'))
        self.assertEqual(sorted(self.system.snapshots()), [
            'dpool/vm/git-data@backup-20261017_033000', 'rpool/vm/git@backup-20261017_033000'])

        status, out = self.system.backup()
        self.assertEqual(status, 0, out)
        self.assertEqual(self.system.read('rpool_vm_git.0001.zst'),
                         'send -i @backup-20261017_033000 rpool/vm/git@backup-20261017_033001\n')
        self.assertEqual(self.system.read('git.sequence'), '2 backup-20261017_033001\n')
        # Only the snapshot of the last backup stays, as the base of the next one.
        self.assertEqual(sorted(self.system.snapshots()), [
            'dpool/vm/git-data@backup-20261017_033001', 'rpool/vm/git@backup-20261017_033001'])

    def test_guest_is_frozen_around_the_snapshots(self):
        self.system.backup()
        # The name of the VM is left out of the calls of virsh.
        calls = [call[:2] + call[3:4] if call[0] == 'virsh' else call
                 for call in self.system.calls() if call[1] in ('qemu-agent-command', 'snapshot')]
        self.assertEqual(calls, [
            ['virsh', 'qemu-agent-command', '{"execute":"guest-fsfreeze-freeze"}'],
            ['zfs', 'snapshot', 'rpool/vm/git@backup-20261017_033000'],
            ['zfs', 'snapshot', 'dpool/vm/git-data@backup-20261017_033000'],
            ['virsh', 'qemu-agent-command', '{"execute":"guest-fsfreeze-thaw"}'],
        ])

    def test_failed_freeze_takes_a_crash_consistent_backup(self):
        self.system.fail('virsh', 'qemu-agent-command')
        status, out = self.system.backup()
        self.assertEqual(status, 0, out)
        self.assertIn('crash-consistent', out)

    def test_shut_off_vm_is_not_frozen(self):
        self.system.set_state('shut off')
        status, out = self.system.backup()
        self.assertEqual(status, 0, out)
        self.assertIn('git is shut off, its disks are consistent.', out)
        self.assertNotIn('qemu-agent-command', json.dumps(self.system.calls()))
        self.assertEqual(self.system.read('git.sequence'), '1 backup-20261017_033000\n')
        self.assertEqual(self.system.read('git_VARS.fd'), 'nvram 1')

    def test_failed_shut_off_backup_does_not_thaw(self):
        self.system.set_state('shut off')
        self.system.fail('zfs', 'send')
        status, out = self.system.backup()
        self.assertEqual(status, 1)
        self.assertNotIn('qemu-agent-command', json.dumps(self.system.calls()))
        self.assertEqual(self.system.snapshots(), [])

    def test_paused_vm_takes_a_crash_consistent_backup(self):
        self.system.set_state('paused')
        status, out = self.system.backup()
        self.assertEqual(status, 0, out)
        self.assertIn('Warning: git is paused, taking crash-consistent snapshot.', out)
        self.assertNotIn('qemu-agent-command', json.dumps(self.system.calls()))

    def test_new_disk_starts_with_a_full_stream(self):
        self.system.backup()
        xml = VM_XML.format(nvram=self.system.nvram).replace(
            '</devices>', "<disk type='block'><source dev='/dev/zvol/rpool/vm/git-new'/></disk></devices>")
        self.system.set_xml(xml)
        status, out = self.system.backup()
        self.assertEqual(status, 0, out)
        self.assertEqual(self.system.read('rpool_vm_git-new.0001.zst'),
                         'send rpool/vm/git-new@backup-20261017_033001\n')

    def test_failed_backup_leaves_the_last_finished_one(self):
        self.system.backup()
        self.system.fail('zfs', 'send')
        nvram_before = self.system.read('git_VARS.fd')
        with open(self.system.nvram, 'w') as f:
            f.write('nvram 2')

        status, out = self.system.backup()
        self.assertEqual(status, 1)
        self.assertEqual(self.system.files(), [
            'dpool_vm_git-data.0000.zst', 'git.sequence', 'git.xml', 'git_VARS.fd',
            'rpool_vm_git.0000.zst'])
        self.assertEqual(self.system.read('git.sequence'), '1 backup-20261017_033000\n')
        self.assertEqual(self.system.read('git_VARS.fd'), nvram_before)
        self.assertEqual(sorted(self.system.snapshots()), [
            'dpool/vm/git-data@backup-20261017_033000', 'rpool/vm/git@backup-20261017_033000'])
        # The guest is thawed after the snapshots, not again in the cleanup.
        thaws = [call for call in self.system.calls() if 'guest-fsfreeze-thaw' in ' '.join(call)]
        self.assertEqual(len(thaws), 2)

    def test_failed_snapshot_thaws_the_guest(self):
        self.system.fail('zfs', 'snapshot')
        status, out = self.system.backup()
        self.assertEqual(status, 1)
        self.assertIn('guest-fsfreeze-thaw', json.dumps(self.system.calls()[-1]))
        self.assertEqual(self.system.files(), [])

    def test_missing_base_snapshot_is_refused(self):
        self.system.backup()
        os.remove(os.path.join(self.system.state, 'snapshots'))
        status, out = self.system.backup()
        self.assertEqual(status, 1)
        self.assertIn('the base snapshot of rpool/vm/git is gone', out)
        self.assertEqual(self.system.read('git.sequence'), '1 backup-20261017_033000\n')

    def test_old_sequence_file_takes_the_newest_backup_snapshot(self):
        self.system.backup()
        with open(os.path.join(self.system.backups, 'git', 'git.sequence'), 'w') as f:
            f.write('1\n')
        status, out = self.system.backup()
        self.assertEqual(status, 0, out)
        self.assertEqual(self.system.read('rpool_vm_git.0001.zst'),
                         'send -i @backup-20261017_033000 rpool/vm/git@backup-20261017_033001\n')

    def test_vm_with_an_image_file_is_refused_before_the_snapshots(self):
        self.system.set_xml("<domain><devices><disk type='file' device='disk'>"
                            "<source file='/a.qcow2'/></disk></devices></domain>")
        status, out = self.system.backup()
        self.assertEqual(status, 1)
        self.assertIn('not ZFS volumes', out)
        self.assertEqual(self.system.snapshots(), [])

    def test_unknown_owner_is_refused(self):
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            status = backup_vm.main(['git', self.system.backups, 'no-such-user-hd-backup'])
        self.assertEqual(status, 1)
        self.assertIn('does not exist', out.getvalue())

    def test_files_belong_to_the_owner_with_mode_0644(self):
        status, out = self.system.backup()
        self.assertEqual(status, 0, out)
        folder = os.path.join(self.system.backups, 'git')
        for name in self.system.files():
            info = os.lstat(os.path.join(folder, name))
            self.assertTrue(stat.S_ISREG(info.st_mode), name)
            self.assertEqual(stat.S_IMODE(info.st_mode), 0o644, name)
            self.assertEqual(info.st_uid, os.getuid(), name)

    def test_second_backup_of_the_same_vm_is_refused(self):
        lock_file = backup_vm.lock('git')
        try:
            status, out = self.system.backup()
        finally:
            lock_file.close()
        self.assertEqual(status, 1)
        self.assertIn('already running', out)


class TestBackupVmFolder(unittest.TestCase):
    """The owner controls everything below <dir>/<vm>: root never follows a symlink there or in
    the path to it, and changes no file it did not create."""

    def setUp(self):
        self.system = FakeSystem(self)
        self.folder = os.path.join(self.system.backups, 'git')
        # A file of the system that a symlink of the owner points at.
        self.outside = os.path.join(self.system.root, 'outside')
        os.makedirs(self.outside)
        self.victim = os.path.join(self.outside, 'victim')
        with open(self.victim, 'w') as f:
            f.write('system file')

    def assert_failed(self, status, out, message):
        self.assertEqual(status, 1, out)
        self.assertIn(message, out)
        self.assertNotIn('Traceback', out)
        self.assertEqual(self.system.snapshots(), [])

    def test_symlink_at_a_stream_name_fails_the_backup(self):
        os.makedirs(self.folder)
        os.symlink(self.victim, os.path.join(self.folder, 'rpool_vm_git.0000.zst'))
        before = snapshot(self.outside)
        status, out = self.system.backup()
        self.assert_failed(status, out, f'{self.folder}/rpool_vm_git.0000.zst is a symlink.')
        self.assertEqual(snapshot(self.outside), before)
        # The symlink is left alone, and the files of the run are gone again.
        self.assertEqual(self.system.files(), ['rpool_vm_git.0000.zst'])
        self.assertTrue(os.path.islink(os.path.join(self.folder, 'rpool_vm_git.0000.zst')))

    def test_symlink_at_the_sequence_file_fails_the_backup(self):
        self.system.backup()
        os.remove(os.path.join(self.folder, 'git.sequence'))
        os.symlink(self.victim, os.path.join(self.folder, 'git.sequence'))
        before = snapshot(self.outside)
        status, out = self.system.backup()
        self.assertEqual(status, 1, out)
        self.assertIn('git.sequence is a symlink.', out)
        self.assertEqual(snapshot(self.outside), before)

    def test_backup_folder_that_is_a_symlink_fails_the_backup(self):
        os.symlink(self.outside, self.folder)
        before = snapshot(self.outside)
        status, out = self.system.backup()
        self.assert_failed(status, out, f'{self.folder} is a symlink')
        self.assertEqual(snapshot(self.outside), before)

    def test_symlink_in_dir_fails_the_backup(self):
        link = os.path.join(self.system.root, 'link')
        os.symlink(self.system.backups, link)
        status, out = self.system.backup(backups=os.path.join(link, '.'))
        self.assert_failed(status, out, f'{link} is a symlink; give the real path.')
        self.assertEqual(os.listdir(self.system.backups), [])

    def test_missing_dir_fails_the_backup(self):
        os.rmdir(self.system.backups)
        status, out = self.system.backup()
        self.assert_failed(status, out, f'the folder {self.system.backups} does not exist.')
        self.assertFalse(os.path.exists(self.system.backups))

    @unittest.skipIf(os.getuid() == 0, 'root is the owner every folder may have')
    def test_folder_of_another_user_fails_the_backup(self):
        # The folder belongs to the user of the tests, the owner of the backup is root.
        os.makedirs(self.folder)
        status, out = self.system.backup(owner='root')
        self.assert_failed(status, out, f'{self.folder} belongs to another user.')
        self.assertEqual(self.system.files(), [])

    def test_malformed_sequence_file_fails_the_backup(self):
        self.system.backup()
        for text in ('x\n', '2 ../../etc/passwd\n'):
            with open(os.path.join(self.folder, 'git.sequence'), 'w') as f:
                f.write(text)
            files = self.system.files()
            status, out = self.system.backup()
            self.assertEqual(status, 1, out)
            self.assertIn('git.sequence cannot be read', out)
            self.assertNotIn('Traceback', out)
            self.assertEqual(self.system.files(), files)

    def test_leftover_regular_stream_is_replaced(self):
        self.system.backup()
        with open(os.path.join(self.folder, 'rpool_vm_git.0001.zst'), 'w') as f:
            f.write('stream of a run that was killed')
        status, out = self.system.backup()
        self.assertEqual(status, 0, out)
        self.assertEqual(self.system.read('rpool_vm_git.0001.zst'),
                         'send -i @backup-20261017_033000 rpool/vm/git@backup-20261017_033001\n')

    def test_no_temporary_files_stay_behind(self):
        self.system.backup()
        self.system.fail('zfs', 'send')
        self.system.backup()
        self.assertFalse([name for name in self.system.files() if name.endswith('.tmp')])

    def test_name_of_a_vm_is_not_a_path(self):
        for vm in ('', '.', '..', '../etc', 'a/b'):
            status, out = self.system.backup(vm=vm)
            self.assertEqual(status, 1, vm)
            self.assertIn('is not the name of a VM', out)
        self.assertEqual(os.listdir(self.system.backups), [])

    def test_lock_is_in_a_folder_of_root(self):
        # FakeSystem replaces LOCK_DIR, so the folder of the installed tool is read from its source.
        with open(os.path.join(PACKAGE, 'hd-backup-vm')) as f:
            self.assertIn('\nLOCK_DIR = "/run/hd-backup-vm"\n', f.read())
        lock_dir = os.path.join(self.system.root, 'run', 'hd-backup-vm')
        with mock.patch.object(backup_vm, 'LOCK_DIR', lock_dir):
            status, out = self.system.backup()
        self.assertEqual(status, 0, out)
        self.assertEqual(os.listdir(lock_dir), ['git.lock'])

    def test_symlink_at_the_lock_fails_the_backup(self):
        os.symlink(self.victim, os.path.join(self.system.root, 'git.lock'))
        before = snapshot(self.outside)
        status, out = self.system.backup()
        self.assertEqual(status, 1, out)
        self.assertEqual(snapshot(self.outside), before)
        self.assertFalse(os.path.exists(self.folder))


class TestBackupVmDataset(unittest.TestCase):
    """The streams hold the disks of the VM, keys among them: they only go to an encrypted dataset
    that is not shared over the network."""

    def setUp(self):
        self.system = FakeSystem(self)
        self.folder = os.path.join(self.system.backups, 'git')

    def assert_refused(self, message, folder_made=False):
        status, out = self.system.backup()
        self.assertEqual(status, 1, out)
        self.assertIn(message, out)
        self.assertNotIn('Traceback', out)
        self.assertEqual(self.system.snapshots(), [])
        # Nothing of the VM is asked before the check.
        self.assertFalse([call for call in self.system.calls() if call[0] == 'virsh'])
        self.assertEqual(os.path.exists(self.folder), folder_made)

    def use_dataset(self, **properties):
        self.system.unmount_all()
        self.system.mount(self.system.backups, 'dpool/backups/vm', **properties)

    def test_dataset_is_read_through_the_fd_of_the_folder(self):
        status, out = self.system.backup()
        self.assertEqual(status, 0, out)
        gets = [call for call in self.system.calls() if call[:2] == ['zfs', 'get']]
        self.assertEqual(len(gets), 1)
        self.assertEqual(gets[0][2:-1], ['-H', '-o', 'name,property,value',
                                         'encryption,sharenfs,sharesmb'])
        self.assertRegex(gets[0][-1], r'^/proc/self/fd/[0-9]+$')

    def test_dataset_that_is_not_encrypted_is_refused(self):
        self.use_dataset()
        self.assert_refused(f'{self.system.backups} is on the dataset dpool/backups/vm, '
                            'which is not encrypted;')

    def test_dataset_shared_over_nfs_is_refused(self):
        self.use_dataset(encryption='aes-256-gcm', sharenfs='rw=@192.168.1.0/24')
        self.assert_refused('which is shared over NFS (sharenfs=rw=@192.168.1.0/24);')

    def test_dataset_shared_over_smb_is_refused(self):
        self.use_dataset(encryption='aes-256-gcm', sharesmb='on')
        self.assert_refused('which is shared over SMB (sharesmb=on);')

    def test_every_reason_is_named(self):
        self.use_dataset(sharenfs='on')
        self.assert_refused('which is not encrypted and is shared over NFS (sharenfs=on);')

    def test_folder_that_is_not_on_zfs_is_refused(self):
        self.system.unmount_all()
        self.assert_refused(f'{self.system.backups} is not on a ZFS dataset.')

    def test_backup_folder_that_is_a_dataset_of_its_own_is_checked(self):
        # <dir>/<vm> is a dataset of its own when it is on another device than <dir>.
        os.makedirs(self.folder)
        self.system.mount(self.folder, 'fpool/backups/vm/git', encryption='aes-256-gcm',
                          sharesmb='on')
        real_fstat = os.fstat
        folder_dev = os.stat(self.system.backups).st_dev + 1

        def fstat(fd):
            result = real_fstat(fd)
            if os.path.realpath(f'/proc/self/fd/{fd}') == self.folder:
                fields = list(result)
                fields[stat.ST_DEV] = folder_dev
                return os.stat_result(fields)
            return result

        with mock.patch.object(backup_vm.os, 'fstat', side_effect=fstat):
            self.assert_refused('fpool/backups/vm/git, which is shared over SMB (sharesmb=on);',
                                folder_made=True)


class TestBackupVms(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = os.path.join(tmp.name, 'config.json')
        self.log = os.path.join(tmp.name, 'log')
        make_work_lock(self, tmp.name)
        script = os.path.join(tmp.name, 'hd-backup-vm')
        with open(script, 'w') as f:
            f.write('#!/bin/sh\necho "$@" >> %s\n[ "$1" != bad ]\n' % self.log)
        os.chmod(script, stat.S_IRWXU)

        for patch in (mock.patch.object(backup_vms, 'CONFIG_FILE', self.config),
                      mock.patch.object(backup_vms, 'BACKUP_VM', script)):
            patch.start()
            self.addCleanup(patch.stop)

    def run_with(self, config):
        with open(self.config, 'w') as f:
            json.dump(config, f)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            status = backup_vms.main([])
        calls = []
        if os.path.exists(self.log):
            with open(self.log) as f:
                calls = f.read().splitlines()
        return status, calls, out.getvalue()

    def test_every_vm_is_backed_up(self):
        status, calls, out = self.run_with({'hd-backup': [
            {'vm': 'git', 'dir': '/dpool/backups/vm', 'owner': 'erik'},
            {'vm': 'web', 'dir': '/dpool/backups/vm', 'owner': 'erik'},
        ]})
        self.assertEqual(status, 0, out)
        self.assertEqual(calls, ['git /dpool/backups/vm erik', 'web /dpool/backups/vm erik'])

    def test_a_failure_does_not_stop_the_others(self):
        status, calls, out = self.run_with({'hd-backup': [
            {'vm': 'bad', 'dir': '/b', 'owner': 'erik'},
            {'vm': 'git', 'dir': '/b'},
            {'vm': 'web', 'dir': '/b', 'owner': 'erik'},
        ]})
        self.assertEqual(status, 1)
        self.assertEqual(calls, ['bad /b erik', 'web /b erik'])
        self.assertIn('Invalid entry', out)
        self.assertIn('Backups failed for: bad', out)

    def test_empty_list_does_nothing(self):
        status, calls, out = self.run_with({'hd-backup': []})
        self.assertEqual(status, 0)
        self.assertEqual(calls, [])

    def test_missing_or_wrong_key_fails(self):
        for config in ({}, {'hd-backup': {'vm': 'git'}}, []):
            status, calls, out = self.run_with(config)
            self.assertEqual(status, 1, config)
            self.assertIn('Error:', out)

    def test_missing_configuration_fails(self):
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            self.assertEqual(backup_vms.main([]), 1)
        self.assertIn('Cannot read', out.getvalue())


# The XML of a VM as a restore accepts it: the original of the backups of TestRestoreVm.
RESTORE_XML = """<domain type='kvm'>
  <name>git</name>
  <uuid>8a1c6d36-0d43-4b8e-9f4e-3f6a3d1d2c11</uuid>
  <metadata>
    <libosinfo:libosinfo xmlns:libosinfo='http://libosinfo.org/xmlns/libvirt/domain/1.0'>
      <libosinfo:os id='http://debian.org/debian/13'/>
    </libosinfo:libosinfo>
  </metadata>
  <memory unit='KiB'>2097152</memory>
  <resource>
    <partition>/machine</partition>
  </resource>
  <os>
    <type arch='x86_64' machine='q35'>hvm</type>
    <loader readonly='yes' type='pflash'>/usr/share/OVMF/OVMF_CODE_4M.fd</loader>
    <nvram template='/usr/share/OVMF/OVMF_VARS_4M.fd'>{nvram}</nvram>
  </os>
  <devices>
    <emulator>/usr/bin/qemu-system-x86_64</emulator>
    <disk type='block' device='disk'>
      <source dev='/dev/zvol/rpool/vm/git'/>
      <target dev='vda' bus='virtio'/>
    </disk>
    <disk type='block'>
      <source dev='/dev/zvol/dpool/vm/git-data'/>
      <target dev='vdb' bus='virtio'/>
    </disk>
    <disk type='file' device='cdrom'>
      <source file='/srv/iso/debian.iso'/>
      <target dev='sda' bus='sata'/>
    </disk>
    <interface type='bridge'>
      <mac address='52:54:00:12:34:56'/>
      <source bridge='br0'/>
      <model type='virtio'/>
    </interface>
    <serial type='pty'>
      <source path='/dev/pts/3'/>
      <target port='0'/>
    </serial>
    <console type='pty' tty='/dev/pts/3'>
      <source path='/dev/pts/3'/>
      <target type='serial' port='0'/>
    </console>
    <channel type='unix'>
      <source mode='bind'/>
      <target type='virtio' name='org.qemu.guest_agent.0'/>
    </channel>
    <graphics type='spice' autoport='yes'/>
    <rng model='virtio'>
      <backend model='random'>/dev/urandom</backend>
    </rng>
    <tpm model='tpm-crb'>
      <backend type='emulator' version='2.0'/>
    </tpm>
  </devices>
</domain>
"""

QEMU_COMMANDLINE = ("<qemu:commandline xmlns:qemu='http://libvirt.org/schemas/domain/qemu/1.0'>"
                    "<qemu:arg value='-no-hpet'/></qemu:commandline>")

# The XML that a restore refuses: a replacement in RESTORE_XML, and what the error names.
REFUSED_XML = [
    ("<domain type='kvm'>", "<domain type='qemu'>", "/domain has type 'qemu', not 'kvm'"),
    ("</domain>", QEMU_COMMANDLINE + "</domain>",
     "/domain/{http://libvirt.org/schemas/domain/qemu/1.0}commandline is not allowed"),
    ("<memory unit='KiB'>", "<memory xmlns:x='urn:x' x:a='1' unit='KiB'>",
     "the attribute {urn:x}a of /domain/memory is not allowed"),
    ("</domain>", "<bootloader>/usr/bin/pygrub</bootloader></domain>",
     "/domain/bootloader is not allowed"),
    ("</devices>", "</devices><seclabel type='none'/>", "/domain/seclabel is not allowed"),
    ("/usr/share/OVMF/OVMF_CODE_4M.fd", "/srv/evil.fd",
     "/domain/os/loader /srv/evil.fd is not in /usr/share/OVMF/"),
    ("/usr/share/OVMF/OVMF_CODE_4M.fd", "/usr/share/OVMF/../../../etc/shadow",
     "/domain/os/loader /usr/share/OVMF/../../../etc/shadow is not in /usr/share/OVMF/"),
    ("template='/usr/share/OVMF/OVMF_VARS_4M.fd'", "template='/etc/shadow'",
     "the template /etc/shadow of /domain/os/nvram is not in /usr/share/OVMF/"),
    ("</os>", "<kernel>/boot/vmlinuz</kernel></os>", "/domain/os/kernel is not allowed"),
    ("</os>", "<initrd>/boot/initrd.img</initrd></os>", "/domain/os/initrd is not allowed"),
    ("</os>", "<dtb>/boot/x.dtb</dtb></os>", "/domain/os/dtb is not allowed"),
    ("</os>", "<acpi><table type='slic'>/etc/shadow</table></acpi></os>",
     "/domain/os/acpi is not allowed"),
    ("<emulator>/usr/bin/qemu-system-x86_64</emulator>", "<emulator>/srv/evil</emulator>",
     "/domain/devices/emulator /srv/evil is not /usr/bin/qemu-system-x86_64"),
    ("</devices>", "<disk type='block' device='disk'><source dev='/dev/nvme0n1'/>"
     "<target dev='vdc'/></disk></devices>", "the disk vdc in /domain/devices is not a ZFS volume"),
    ("</devices>", "<disk type='file' device='disk'><source file='/etc/shadow'/>"
     "<target dev='vdc'/></disk></devices>", "the disk vdc in /domain/devices is not a ZFS volume"),
    ("</devices>", "<disk type='block' device='disk'><source dev='/dev/zvol/rpool/../sda'/>"
     "<target dev='vdc'/></disk></devices>", "the disk vdc in /domain/devices is not a ZFS volume"),
    ("</devices>", "<disk type='block' device='lun'><source dev='/dev/zvol/rpool/vm/x'/>"
     "<target dev='sdc'/></disk></devices>", "/domain/devices/disk with device 'lun' is not allowed"),
    ("<source dev='/dev/zvol/rpool/vm/git'/>",
     "<source dev='/dev/zvol/rpool/vm/git'><seclabel model='dac' relabel='no'/></source>",
     "/domain/devices/disk/source/seclabel is not allowed"),
    ("<interface type='bridge'>", "<interface type='ethernet'>",
     "/domain/devices/interface of type 'ethernet' is not allowed"),
    ("<source bridge='br0'/>", "<source bridge='br0'/><script path='/srv/evil'/>",
     "/domain/devices/interface/script is not allowed"),
    ("<model type='virtio'/>", "<model type='virtio'/><rom file='/etc/shadow'/>",
     "the attribute file of /domain/devices/interface/rom holds the path /etc/shadow"),
    ("</devices>", "<filesystem type='mount'>"
     "<source dir='/'/><target dir='host'/></filesystem></devices>",
     "/domain/devices/filesystem is not allowed"),
    ("</devices>", "<smartcard mode='passthrough' type='spicevmc'/></devices>",
     "/domain/devices/smartcard is not allowed"),
    ("</devices>", "<shmem name='x'/></devices>", "/domain/devices/shmem is not allowed"),
    ("</devices>", "<serial type='file'><source path='/etc/cron.d/x'/></serial></devices>",
     "/domain/devices/serial of type 'file' is not allowed"),
    ("</devices>", "<parallel type='dev'><source path='/dev/parport0'/></parallel></devices>",
     "/domain/devices/parallel of type 'dev' is not allowed"),
    ("<channel type='unix'>", "<channel type='tcp'>",
     "/domain/devices/channel of type 'tcp' is not allowed"),
    ("<source mode='bind'/>", "<source mode='bind' path='/etc/cron.d/x'/>",
     "/domain/devices/channel of type 'unix' with a path is not allowed"),
    ("<target port='0'/>", "<target port='0'/><log file='/etc/cron.d/x'/>",
     "the attribute file of /domain/devices/serial/log holds the path /etc/cron.d/x"),
    ("</devices>", "<input type='evdev'><source dev='/dev/input/event0'/></input></devices>",
     "/domain/devices/input of type 'evdev' is not allowed"),
    ("<graphics type='spice' autoport='yes'/>", "<graphics type='sdl' display=':0'/>",
     "/domain/devices/graphics of type 'sdl' is not allowed"),
    ("/dev/urandom", "/dev/sda", "/domain/devices/rng with backend /dev/sda is not allowed"),
    ("<backend type='emulator' version='2.0'/>",
     "<backend type='passthrough'><device path='/dev/tpm0'/></backend>",
     "/domain/devices/tpm with backend 'passthrough' is not allowed"),
    ("<name>git</name>", "<name>web</name>",
     "/domain/name is 'web', not 'git', the name of the backup folder"),
]


class TestRestoreVm(unittest.TestCase):
    def setUp(self):
        self.system = FakeSystem(self)
        self.system.set_xml(RESTORE_XML.format(nvram=self.system.nvram))
        self.assertEqual(self.system.backup()[0], 0)
        self.assertEqual(self.system.backup()[0], 0)
        self.backup_dir = os.path.join(self.system.backups, 'git') + '/'
        # A stream of a disk that was removed from the VM.
        self.write_file('rpool_vm_old.0000.zst', '')
        self.nvram_dir = os.path.join(self.system.root, 'libvirt-nvram')
        patch = mock.patch.object(restore_vm, 'NVRAM_DIR', self.nvram_dir)
        patch.start()
        self.addCleanup(patch.stop)

    def write_file(self, name, content):
        with open(os.path.join(self.system.backups, 'git', name), 'w') as f:
            f.write(content)

    def set_backup_xml(self, xml):
        self.write_file('git.xml', xml)

    def restore(self, answers, *args):
        out = io.StringIO()
        with mock.patch('builtins.input', side_effect=answers), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            status = restore_vm.main([self.backup_dir, *args])
        return status, out.getvalue()

    def received(self, dataset):
        with open(os.path.join(self.system.state, 'received-' + dataset.replace('/', '_'))) as f:
            return f.read()

    def receives(self):
        return [call[1:] for call in self.system.calls() if call[:2] == ['zfs', 'receive']]

    def defined(self):
        with open(os.path.join(self.system.state, 'defined.xml')) as f:
            return f.read()

    def set_lines(self, name, lines):
        with open(os.path.join(self.system.state, name), 'w') as f:
            f.write(''.join(line + '\n' for line in lines))

    def datasets(self):
        path = os.path.join(self.system.state, 'datasets')
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return f.read().split()

    def assert_refused(self, message, answers=('', '', '')):
        status, out = self.restore(list(answers))
        self.assertEqual(status, 1, out)
        self.assertIn(message, out)
        self.assertNotIn('Traceback', out)
        self.assertEqual(self.receives(), [])
        self.assertFalse(os.path.exists(os.path.join(self.system.state, 'defined.xml')))
        self.assertFalse(os.path.exists(self.nvram_dir) and os.listdir(self.nvram_dir))
        return out

    def test_restore_in_place(self):
        status, out = self.restore(['', '', ''])
        self.assertEqual(status, 0, out)
        self.assertEqual(self.received('rpool/vm/git'),
                         'send rpool/vm/git@backup-20261017_033000\n'
                         'send -i @backup-20261017_033000 rpool/vm/git@backup-20261017_033001\n')
        # The full stream without -F, nothing mounted.
        self.assertEqual(self.receives(), [
            ['receive', '-u', 'rpool/vm/git'], ['receive', '-u', '-F', 'rpool/vm/git'],
            ['receive', '-u', 'dpool/vm/git-data'], ['receive', '-u', '-F', 'dpool/vm/git-data']])
        self.assertIn('Skipping the streams of rpool_vm_old: it is not a disk of git.', out)
        xml = self.defined()
        self.assertIn('<name>git</name>', xml)
        self.assertIn('<uuid>', xml)
        self.assertIn("52:54:00:12:34:56", xml)
        self.assertIn('/dev/zvol/rpool/vm/git"', xml)
        self.assertIn('libosinfo:os id="http://debian.org/debian/13"', xml)
        nvram = os.path.join(self.nvram_dir, 'git_VARS.fd')
        self.assertIn(f'<nvram template="/usr/share/OVMF/OVMF_VARS_4M.fd">{nvram}</nvram>', xml)
        with open(nvram) as f:
            self.assertEqual(f.read(), 'nvram 1')
        self.assertEqual(stat.S_IMODE(os.stat(nvram).st_mode), 0o600)

    def test_cdrom_is_ejected_and_ptys_are_new(self):
        status, out = self.restore(['', '', ''])
        self.assertEqual(status, 0, out)
        self.assertIn('Ejecting /srv/iso/debian.iso from the cdrom drive sda.', out)
        xml = self.defined()
        self.assertNotIn('debian.iso', xml)
        self.assertIn('<disk type="file" device="cdrom">', xml)
        self.assertNotIn('/dev/pts', xml)

    def test_restore_as_a_copy(self):
        status, out = self.restore(['rpool/vm/git-copy', 'dpool/vm/git-copy-data', 'y'], 'git-copy')
        self.assertEqual(status, 0, out)
        self.assertIn('backup-20261017_033001', self.received('rpool/vm/git-copy'))
        self.assertIn('backup-20261017_033001', self.received('dpool/vm/git-copy-data'))
        xml = self.defined()
        new_nvram = os.path.join(self.nvram_dir, 'git-copy_VARS.fd')
        self.assertIn('<name>git-copy</name>', xml)
        self.assertNotIn('<uuid>', xml)
        self.assertNotIn('<mac', xml)
        self.assertIn(f'>{new_nvram}</nvram>', xml)
        self.assertIn('/dev/zvol/rpool/vm/git-copy"', xml)
        self.assertIn('/dev/zvol/dpool/vm/git-copy-data"', xml)
        self.assertNotIn('/dev/zvol/rpool/vm/git"', xml)
        with open(new_nvram) as f:
            self.assertEqual(f.read(), 'nvram 1')
        self.assertEqual(os.listdir(self.nvram_dir), ['git-copy_VARS.fd'])

    def test_streams_at_or_beyond_the_sequence_number_are_skipped(self):
        self.write_file('rpool_vm_git.0002.zst', 'send junk\n')
        self.write_file('rpool_vm_git.0007.zst', 'send junk\n')
        status, out = self.restore(['', '', ''])
        self.assertEqual(status, 0, out)
        self.assertIn('Skipping rpool_vm_git.0002.zst: no finished backup wrote it, the next '
                      'sequence number is 0002.', out)
        self.assertIn('Skipping rpool_vm_git.0007.zst', out)
        self.assertNotIn('junk', self.received('rpool/vm/git'))

    def test_gap_in_the_streams_is_refused(self):
        self.assertEqual(self.system.backup()[0], 0)
        os.remove(os.path.join(self.backup_dir, 'rpool_vm_git.0001.zst'))
        self.assert_refused('the streams of rpool/vm/git in '
                            f'{self.system.backups}/git have a gap: rpool_vm_git.0001.zst is missing.')

    def test_missing_last_stream_is_refused(self):
        os.remove(os.path.join(self.backup_dir, 'dpool_vm_git-data.0001.zst'))
        self.assert_refused('dpool_vm_git-data.0001.zst is missing.')

    def test_missing_sequence_file_is_refused(self):
        os.remove(os.path.join(self.backup_dir, 'git.sequence'))
        self.assert_refused('git.sequence does not exist')

    def test_malformed_sequence_file_is_refused(self):
        for text in ('x\n', '2 ../../etc\n', '٣\n', '9' * 5000):
            self.write_file('git.sequence', text)
            self.assert_refused('git.sequence', [])

    def test_existing_target_dataset_is_refused(self):
        self.set_lines('datasets', ['dpool/vm/git-data'])
        self.assert_refused('the dataset dpool/vm/git-data exists')

    def test_defined_vm_of_the_target_name_is_refused(self):
        self.set_lines('domains', ['git 00000000-0000-0000-0000-000000000000'])
        self.assert_refused('a VM git is defined')

    def test_defined_vm_with_the_uuid_is_refused(self):
        self.set_lines('domains', ['web 8a1c6d36-0d43-4b8e-9f4e-3f6a3d1d2c11'])
        self.assert_refused('a VM with the UUID 8a1c6d36-0d43-4b8e-9f4e-3f6a3d1d2c11 of the backup '
                            'is defined')

    def test_existing_nvram_file_is_refused(self):
        os.makedirs(self.nvram_dir)
        nvram = os.path.join(self.nvram_dir, 'git_VARS.fd')
        with open(nvram, 'w') as f:
            f.write('other VM')
        status, out = self.restore(['', '', ''])
        self.assertEqual(status, 1, out)
        self.assertIn(f'{nvram} exists', out)
        self.assertEqual(self.receives(), [])
        with open(nvram) as f:
            self.assertEqual(f.read(), 'other VM')

    def test_nvram_path_of_the_backup_is_ignored(self):
        elsewhere = os.path.join(self.system.root, 'cron.d', 'evil')
        self.set_backup_xml(RESTORE_XML.format(nvram=elsewhere))
        status, out = self.restore(['', '', ''])
        self.assertEqual(status, 0, out)
        self.assertFalse(os.path.exists(os.path.dirname(elsewhere)))
        self.assertNotIn(elsewhere, self.defined())
        self.assertTrue(os.path.exists(os.path.join(self.nvram_dir, 'git_VARS.fd')))

    def test_stream_that_is_not_a_volume_is_destroyed(self):
        self.write_file('rpool_vm_git.0000.zst', 'filesystem with mountpoint=/etc/cron.d\n')
        status, out = self.restore(['', '', ''])
        self.assertEqual(status, 1, out)
        self.assertIn('rpool_vm_git.0000.zst is a stream of a filesystem, not of a volume; '
                      'rpool/vm/git was destroyed again.', out)
        self.assertEqual(self.receives(), [['receive', '-u', 'rpool/vm/git']])
        self.assertIn(['zfs', 'destroy', '-r', 'rpool/vm/git'], self.system.calls())
        self.assertEqual(self.datasets(), [])
        self.assertFalse(os.path.exists(os.path.join(self.system.state, 'defined.xml')))

    def test_refused_xml(self):
        for old, new, message in REFUSED_XML:
            with self.subTest(new=new):
                xml = RESTORE_XML.format(nvram=self.system.nvram)
                self.assertIn(old, xml)
                self.set_backup_xml(xml.replace(old, new, 1))
                out = self.assert_refused(f'{self.backup_dir}git.xml is refused: {message}.')
                self.assertNotIn('Removing', out)

    def test_passthrough_devices_are_removed(self):
        xml = RESTORE_XML.format(nvram=self.system.nvram).replace('</devices>', (
            "<hostdev mode='subsystem' type='pci' managed='yes'><source>"
            "<address domain='0x0000' bus='0x03' slot='0x00' function='0x0'/></source></hostdev>"
            "<redirdev bus='usb' type='spicevmc'/></devices>"))
        self.set_backup_xml(xml)
        status, out = self.restore(['', '', ''])
        self.assertEqual(status, 0, out)
        self.assertIn('Removing the passthrough device <hostdev mode="subsystem" type="pci"', out)
        self.assertIn('Removing the passthrough device <redirdev bus="usb" type="spicevmc" />', out)
        xml = self.defined()
        self.assertNotIn('hostdev', xml)
        self.assertNotIn('redirdev', xml)

    def test_names_from_the_folder_are_escaped(self):
        self.write_file('\x1b[2Jx.0000.zst', '')
        status, out = self.restore(['', '', ''])
        self.assertEqual(status, 0, out)
        self.assertNotIn('\x1b', out)
        self.assertIn('\\x1b[2Jx', out)

    def test_wrong_names_are_refused(self):
        for name in ('', '.', '..', 'a/b'):
            status, out = self.restore([], name)
            self.assertEqual(status, 1, name)
            self.assertIn('is not the name of a VM', out)
        status, out = self.restore(['rpool/../etc'])
        self.assertEqual(status, 1)
        self.assertIn('rpool/../etc is not the name of a ZFS volume', out)
        status, out = self.restore(['rpool/vm/x', 'rpool/vm/x'])
        self.assertEqual(status, 1)
        self.assertIn('rpool/vm/x is the target of more than one disk', out)
        self.assertEqual(self.receives(), [])

    def test_missing_streams_are_refused(self):
        os.remove(os.path.join(self.backup_dir, 'dpool_vm_git-data.0000.zst'))
        os.remove(os.path.join(self.backup_dir, 'dpool_vm_git-data.0001.zst'))
        self.assert_refused('No stream files found for dpool/vm/git-data', [])

    def test_missing_xml_is_refused(self):
        os.remove(os.path.join(self.backup_dir, 'git.xml'))
        self.assert_refused('XML config file not found', [])

    def test_huge_xml_is_refused(self):
        self.set_backup_xml(' ' * (2 * 1024 * 1024))
        self.assert_refused('git.xml is larger than', [])

    def replace_with_symlink(self, name):
        """Moves a file of the backup out of the folder and puts a symlink to it in its place."""
        path = os.path.join(self.backup_dir, name)
        moved = os.path.join(self.system.root, name)
        os.rename(path, moved)
        os.symlink(moved, path)
        return path

    def test_symlinked_xml_is_refused(self):
        path = self.replace_with_symlink('git.xml')
        self.assert_refused(f'{path} is a symlink.')

    def test_symlinked_vars_file_is_refused_before_a_receive(self):
        path = self.replace_with_symlink('git_VARS.fd')
        self.assert_refused(f'{path} is a symlink.')

    def test_symlinked_sequence_file_is_refused(self):
        path = self.replace_with_symlink('git.sequence')
        self.assert_refused(f'{path} is a symlink.')

    def test_symlinked_stream_is_refused(self):
        path = self.replace_with_symlink('rpool_vm_git.0001.zst')
        status, out = self.restore(['', '', ''])
        self.assertEqual(status, 1, out)
        self.assertIn(f'{path} is a symlink.', out)
        self.assertFalse(os.path.exists(os.path.join(self.system.state, 'defined.xml')))

    def test_symlinked_backup_dir_is_refused(self):
        link = os.path.join(self.system.root, 'git')
        os.symlink(os.path.join(self.system.backups, 'git'), link)
        self.backup_dir = link
        self.assert_refused(f'{link} is a symlink; give the real path.')

    def test_symlink_in_the_path_of_backup_dir_is_refused(self):
        link = os.path.join(self.system.root, 'link')
        os.symlink(self.system.backups, link)
        self.backup_dir = os.path.join(link, 'git')
        self.assert_refused(f'{link} is a symlink; give the real path.')

    def test_zstd_reads_the_stream_from_its_fd(self):
        status, out = self.restore(['', '', ''])
        self.assertEqual(status, 0, out)
        zstd = [call for call in self.system.calls() if call[0] == 'zstd' and '-dc' in call]
        self.assertTrue(zstd)
        self.assertTrue(all(call == ['zstd', '-q', '-dc'] for call in zstd), zstd)

    def test_failed_receive_stops_the_restore(self):
        self.system.fail('zfs', 'receive')
        status, out = self.restore(['', '', ''])
        self.assertEqual(status, 1)
        self.assertIn('failed', out)
        self.assertFalse(os.path.exists(os.path.join(self.system.state, 'defined.xml')))


if __name__ == '__main__':
    unittest.main()
