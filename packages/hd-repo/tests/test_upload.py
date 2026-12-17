# Tests for the uploads of hd-repo (BLD-5, BLD-7): hd-repo-upload, the forced command of the upload
# account repo, which refuses everything but the steps of update-repo.py and carries those out;
# update-repo.py against it over a fake ssh, which runs the forced command as sshd does, with the
# command in SSH_ORIGINAL_COMMAND; the upload certificates update-repo.py picks; the sshd drop-in
# that hd-repo-ssh installs, checked with sshd -t when sshd is there; and the units of hd-repo-ssh.
#
# hd-repo-upload runs as the user of the test, on a copy whose paths lie in a temporary folder,
# with a fake hd-repo-update that writes down its arguments.

import configparser
import getpass
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGE = os.path.join(HERE, '..')
HD_REPO_UPLOAD = os.path.join(PACKAGE, 'hd-repo-upload')
HD_REPO_SSH = os.path.join(PACKAGE, 'hd-repo-ssh')
SSHD_UPLOAD = os.path.join(PACKAGE, 'ssh', 'sshd-upload.conf')
PRINCIPALS = os.path.join(PACKAGE, 'ssh', 'upload-principals')
UPDATE_REPO = os.path.join(PACKAGE, '..', '..', 'update-repo', 'update-repo.py')
SSHD = '/usr/sbin/sshd'

# A fake ssh: the master and its exit do nothing; a step runs the forced command as sshd does,
# without arguments and with the command the client asked for in SSH_ORIGINAL_COMMAND.
FAKE_SSH = '''#!/usr/bin/python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_SSH_LOG"], "a") as f:
    f.write(json.dumps(args) + "\\n")
if "-O" in args or "-N" in args:
    sys.exit(0)
upload = os.environ["FAKE_UPLOAD"]
os.execve(upload, [upload], dict(os.environ, SSH_ORIGINAL_COMMAND=args[-1]))
'''

# A fake ssh to a repository of 1.x: hd-repo-upload is not there, and every other command runs in
# the shell of repo, in its home with the inboxes, with /srv/hd-repo in the temporary folder.
FAKE_SSH_1X = '''#!/usr/bin/python3
import json, os, subprocess, sys
args = sys.argv[1:]
with open(os.environ["FAKE_SSH_LOG"], "a") as f:
    f.write(json.dumps(args) + "\\n")
if "-O" in args or "-N" in args:
    sys.exit(0)
command = args[-1]
if command.split()[0] == "hd-repo-upload":
    sys.exit(127)
command = command.replace("/srv/hd-repo", os.environ["FAKE_SRV"])
home = os.path.dirname(os.environ["FAKE_SRV"])
sys.exit(subprocess.run(["sh", "-c", command], cwd=home).returncode)
'''

FAKE_UPDATE = '''#!/bin/sh
printf '%s\\n' "$*" >> "$FAKE_UPDATE_LOG"
echo "==> updated"
'''


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def write(path, content, mode=0o644):
    with open(path, 'wb' if isinstance(content, bytes) else 'w') as f:
        f.write(content)
    os.chmod(path, mode)
    return path


class Repository:
    """The folders of a repository in a temporary folder, with a copy of hd-repo-upload whose paths
    lie there, and a fake hd-repo-update."""

    def __init__(self, user=None, max_package=None):
        self.dir = tempfile.mkdtemp(prefix='hd-repo-upload-test-')
        self.srv = os.path.join(self.dir, 'srv')
        self.iso = os.path.join(self.srv, 'iso')
        self.inbox = os.path.join(self.dir, 'inbox')
        for folder in (self.iso, os.path.join(self.inbox, 'trixie'), os.path.join(self.inbox, 'unstable'),
                       os.path.join(self.srv, 'pool', 'trixie', 'main')):
            os.makedirs(folder)
        self.update_log = os.path.join(self.dir, 'update.log')
        self.fake_update = write(os.path.join(self.dir, 'hd-repo-update'), FAKE_UPDATE, 0o755)
        with open(HD_REPO_UPLOAD) as f:
            script = f.read()
        values = {'REPO_USER': repr(user or getpass.getuser()), 'REPO_DIR': repr(self.srv),
                  'INBOX_DIR': repr(self.inbox), 'ISO_DIR': repr(self.iso),
                  'HD_REPO_UPDATE': repr(self.fake_update)}
        if max_package is not None:
            values['MAX_PACKAGE'] = str(max_package)
        for name, value in values.items():
            script, count = re.subn(rf'^{name} = .*$', f'{name} = {value}', script, count=1, flags=re.M)
            assert count == 1, name
        self.upload = write(os.path.join(self.dir, 'hd-repo-upload'), script, 0o755)

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def env(self, command=None):
        env = {key: value for key, value in os.environ.items() if key != 'SSH_ORIGINAL_COMMAND'}
        env['FAKE_UPDATE_LOG'] = self.update_log
        if command is not None:
            env['SSH_ORIGINAL_COMMAND'] = command
        return env

    def forced(self, command, data=b''):
        """hd-repo-upload as the forced command of sshd, with the command the client asked for."""
        return subprocess.run([self.upload], input=data, capture_output=True, env=self.env(command))

    def updates(self):
        try:
            with open(self.update_log) as f:
                return f.read().splitlines()
        except FileNotFoundError:
            return []

    def files(self):
        """Every file below the inboxes and the folder of the ISO."""
        found = []
        for top in (self.inbox, self.iso):
            for folder, _, names in os.walk(top):
                found += [os.path.relpath(os.path.join(folder, name), self.dir) for name in names]
        return sorted(found)


class TestRefusals(unittest.TestCase):
    """hd-repo-upload refuses everything but the steps of update-repo.py, and changes nothing."""

    REFUSED = [
        '',
        'bash',
        'sh -c id',
        'id',
        'hd-repo-update unstable',
        'scp -t inbox/trixie/',
        'internal-sftp',
        '/usr/lib/openssh/sftp-server',
        'rsync --server -e.LsfxC . inbox/trixie/',
        'hd-repo-upload',
        'hd-repo-upload --help',
        '/usr/bin/hd-repo-upload list trixie',
        "'hd-repo-upload list trixie'",
        'hd-repo-upload list trixie; id',
        'hd-repo-upload list trixie && id',
        'hd-repo-upload list stable',
        'hd-repo-upload list trixie unstable',
        'hd-repo-upload list ../../etc',
        'hd-repo-upload put trixie',
        'hd-repo-upload put trixie ../a_1_all.deb',
        'hd-repo-upload put trixie .a_1_all.deb',
        'hd-repo-upload put trixie a.deb',
        'hd-repo-upload put trixie a_1_all.iso',
        'hd-repo-upload put trixie a_1_all.deb extra',
        'hd-repo-upload put sid a_1_all.deb',
        'hd-repo-upload put-iso live.iso',
        'hd-repo-upload put-iso live.iso abc',
        'hd-repo-upload put-iso ../live.iso ' + 'f' * 64,
        'hd-repo-upload put-iso SHA256SUMS ' + 'f' * 64,
        'hd-repo-upload put-iso live.iso ' + 'F' * 64,
        'hd-repo-upload update',
        'hd-repo-upload update --sign',
        'hd-repo-upload update --clean trixie',
        'hd-repo-upload update --sign-only --clean',
        'hd-repo-upload update stable',
        'hd-repo-upload update --request',
        'hd-repo-upload clean now',
        'hd-repo-upload "unterminated',
    ]

    def setUp(self):
        self.repo = Repository()
        self.addCleanup(self.repo.close)

    def test_everything_else_is_refused(self):
        for command in self.REFUSED:
            with self.subTest(command=command):
                result = self.repo.forced(command, b'data')
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(b'refused', result.stderr)
                self.assertEqual(result.stdout, b'')
        self.assertEqual(self.repo.files(), [])
        self.assertEqual(self.repo.updates(), [])

    def test_no_shell(self):
        """ssh -t repo@repo, or a login without a command: no shell."""
        result = subprocess.run([self.repo.upload], capture_output=True, env=self.repo.env())
        self.assertEqual(result.returncode, 2)
        self.assertIn(b'no shell', result.stderr)

    def test_another_user(self):
        repo = Repository(user='not-the-user-of-the-test')
        self.addCleanup(repo.close)
        result = repo.forced('hd-repo-upload list trixie')
        self.assertEqual(result.returncode, 2)
        self.assertIn(b'runs as not-the-user-of-the-test', result.stderr)


class TestSteps(unittest.TestCase):

    def setUp(self):
        self.repo = Repository(max_package=1000)
        self.addCleanup(self.repo.close)

    def test_list(self):
        pool = os.path.join(self.repo.srv, 'pool', 'trixie', 'main')
        for name in ('b_1_all.deb', 'a_2_amd64.deb', 'notes.txt'):
            write(os.path.join(pool, name), 'x')
        result = self.repo.forced('hd-repo-upload list trixie')
        self.assertEqual((result.returncode, result.stdout), (0, b'a_2_amd64.deb\nb_1_all.deb\n'))
        result = self.repo.forced('hd-repo-upload list unstable')
        self.assertEqual((result.returncode, result.stdout), (0, b''))

    def test_put(self):
        result = self.repo.forced('hd-repo-upload put unstable hd-base_2.8_amd64.deb', b'package')
        self.assertEqual(result.returncode, 0, result.stderr)
        path = os.path.join(self.repo.inbox, 'unstable', 'hd-base_2.8_amd64.deb')
        with open(path, 'rb') as f:
            self.assertEqual(f.read(), b'package')
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o644)
        self.assertEqual(self.repo.files(), ['inbox/unstable/hd-base_2.8_amd64.deb'])
        # A package of the same name again replaces it.
        result = self.repo.forced('hd-repo-upload put unstable hd-base_2.8_amd64.deb', b'again')
        with open(path, 'rb') as f:
            self.assertEqual(f.read(), b'again')

    def test_put_empty_or_too_large(self):
        for data in (b'', b'x' * 1001):
            result = self.repo.forced('hd-repo-upload put trixie a_1_all.deb', data)
            self.assertEqual(result.returncode, 1, data[:10])
        self.assertEqual(self.repo.files(), [])

    def test_put_iso(self):
        data = b'live iso' * 100
        digest = hashlib.sha256(data).hexdigest()
        result = self.repo.forced(f'hd-repo-upload put-iso hyprdebian-live-amd64.iso {digest}', data)
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(os.path.join(self.repo.iso, 'SHA256SUMS')) as f:
            self.assertEqual(f.read(), f'{digest}  hyprdebian-live-amd64.iso\n')
        self.assertEqual(self.repo.files(), ['srv/iso/SHA256SUMS', 'srv/iso/hyprdebian-live-amd64.iso'])
        result = subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=self.repo.iso, capture_output=True)
        self.assertEqual(result.returncode, 0)

    def test_broken_iso_leaves_the_old_one(self):
        old = b'old iso'
        self.repo.forced(f'hd-repo-upload put-iso live.iso {hashlib.sha256(old).hexdigest()}', old)
        result = self.repo.forced(f'hd-repo-upload put-iso live.iso {hashlib.sha256(b"new").hexdigest()}',
                                  b'broken')
        self.assertEqual(result.returncode, 1)
        self.assertIn(b'does not match its sha256', result.stderr)
        with open(os.path.join(self.repo.iso, 'live.iso'), 'rb') as f:
            self.assertEqual(f.read(), old)
        self.assertEqual(self.repo.files(), ['srv/iso/SHA256SUMS', 'srv/iso/live.iso'])

    def test_update(self):
        for command in ('update unstable trixie', 'update --sign-only', 'update --clean'):
            result = self.repo.forced(f'hd-repo-upload {command}')
            self.assertEqual((result.returncode, result.stdout), (0, b'==> updated\n'), command)
        self.assertEqual(self.repo.updates(), ['unstable trixie', '--sign-only', '--clean'])

    def test_clean(self):
        write(os.path.join(self.repo.inbox, 'trixie', 'a_1_all.deb'), 'x')
        write(os.path.join(self.repo.inbox, 'unstable', '.b_1_all.deb.x.upload'), 'x')
        write(os.path.join(self.repo.iso, 'live.iso'), 'x')
        write(os.path.join(self.repo.iso, 'SHA256SUMS.gpg'), 'x')
        os.makedirs(os.path.join(self.repo.iso, 'old'))
        outside = write(os.path.join(self.repo.dir, 'outside'), 'x')
        os.symlink(outside, os.path.join(self.repo.iso, 'link'))
        result = self.repo.forced('hd-repo-upload clean')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.repo.files(), [])
        self.assertEqual(os.listdir(self.repo.iso), [])
        self.assertTrue(os.path.exists(outside))

    def test_arguments_on_a_repository_of_1x(self):
        """Without the forced command, update-repo.py runs hd-repo-upload as a command."""
        result = subprocess.run([self.repo.upload, 'put', 'trixie', 'a_1_all.deb'], input=b'x',
                                capture_output=True, env=self.repo.env())
        self.assertEqual(result.returncode, 0, result.stderr)
        result = subprocess.run([self.repo.upload, 'bash'], capture_output=True, env=self.repo.env())
        self.assertEqual(result.returncode, 2)


class TestUpdateRepo(unittest.TestCase):
    """update-repo.py: its steps, run over a fake ssh against the forced command."""

    def setUp(self):
        self.update_repo = load('update_repo', UPDATE_REPO)
        self.repo = Repository()
        self.addCleanup(self.repo.close)
        self.bin = os.path.join(self.repo.dir, 'bin')
        os.makedirs(self.bin)
        write(os.path.join(self.bin, 'ssh'), FAKE_SSH, 0o755)
        self.ssh_log = os.path.join(self.repo.dir, 'ssh.log')
        self.home = os.path.join(self.repo.dir, 'home')
        os.makedirs(os.path.join(self.home, '.ssh'))
        self.build = os.path.join(self.repo.dir, 'build')
        os.makedirs(self.build)

    def deb(self, name, content=b'deb'):
        return write(os.path.join(self.build, name), content)

    def run_update_repo(self, *args, input=''):
        env = self.repo.env()
        env.update(PATH=f"{self.bin}:{env['PATH']}", HOME=self.home, FAKE_SSH_LOG=self.ssh_log,
                   FAKE_UPLOAD=self.repo.upload)
        return subprocess.run([sys.executable, UPDATE_REPO, *args], input=input, capture_output=True,
                              text=True, env=env)

    def ssh_calls(self):
        with open(self.ssh_log) as f:
            return [json.loads(line) for line in f]

    def test_steps(self):
        connection = self.update_repo.Connection('repo')
        steps = self.update_repo.commands(
            connection, {'trixie': ['b/a_1_all.deb'], 'unstable': ['b/a_1_all.deb', 'b/c_1_all.deb']},
            'out/live.iso', 'f' * 64)
        self.assertEqual([step.command[-1] for step in steps], [
            'hd-repo-upload put trixie a_1_all.deb',
            'hd-repo-upload put unstable a_1_all.deb',
            'hd-repo-upload put unstable c_1_all.deb',
            'hd-repo-upload put-iso live.iso ' + 'f' * 64,
            'hd-repo-upload update trixie unstable',
        ])
        self.assertEqual([step.input for step in steps],
                         ['b/a_1_all.deb', 'b/a_1_all.deb', 'b/c_1_all.deb', 'out/live.iso', None])
        self.assertEqual(steps[0].command[:2], ['ssh', 'repo@repo'])
        steps = self.update_repo.commands(connection, {}, 'live.iso', 'f' * 64)
        self.assertEqual(steps[-1].command[-1], 'hd-repo-upload update --sign-only')
        steps = self.update_repo.clean_commands(connection)
        self.assertEqual([step.command[-1] for step in steps],
                         ['hd-repo-upload clean', 'hd-repo-upload update --clean'])

    def test_every_step_is_allowed(self):
        """An upload with an ISO and --only-new, then a clean, over one connection."""
        pool = os.path.join(self.repo.srv, 'pool', 'trixie', 'main')
        write(os.path.join(pool, 'old_1_all.deb'), 'x')
        old = self.deb('old_1_all.deb')
        new = self.deb('new_2_amd64.deb', b'new package')
        iso = write(os.path.join(self.build, 'hyprdebian-live-amd64.iso'), b'iso' * 1000)
        result = self.run_update_repo('--host', 'repo', '--yes', '--only-new', '--iso', iso,
                                      f'trixie,unstable:{old}', f'trixie,unstable:{new}')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.repo.files(), ['inbox/trixie/new_2_amd64.deb', 'inbox/unstable/new_2_amd64.deb',
                                             'inbox/unstable/old_1_all.deb', 'srv/iso/SHA256SUMS',
                                             'srv/iso/hyprdebian-live-amd64.iso'])
        self.assertEqual(self.repo.updates(), ['trixie unstable'])
        calls = self.ssh_calls()
        self.assertIn('-N', calls[0])
        self.assertIn('-O', calls[-1])
        control = [arg for arg in calls[0] if arg.startswith('ControlPath=')]
        for call in calls[1:]:
            self.assertIn('ControlMaster=no', call)
            self.assertIn(control[0], call)
        self.assertFalse(os.path.exists(control[0].split('=', 1)[1]))

        result = self.run_update_repo('--clean', '--host', 'repo', input='repo\n')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.repo.files(), [])
        self.assertEqual(self.repo.updates(), ['trixie unstable', '--clean'])

    def test_dry_run_connects_not(self):
        deb = self.deb('a_1_all.deb')
        result = self.run_update_repo('--host', 'repo', '--dry-run', f'trixie:{deb}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"ssh repo@repo 'hd-repo-upload put trixie a_1_all.deb' < {deb}", result.stdout)
        self.assertFalse(os.path.exists(self.ssh_log))

    def test_repository_of_1x(self):
        """A repository of 1.x has no hd-repo-upload, and repo a shell: the steps go as its shell
        commands, the upload to the inbox and hd-repo-update of 1.x, over the one connection."""
        write(os.path.join(self.bin, 'ssh'), FAKE_SSH_1X, 0o755)
        write(os.path.join(self.bin, 'hd-repo-update'), FAKE_UPDATE, 0o755)
        pool = os.path.join(self.repo.srv, 'pool', 'trixie', 'main')
        write(os.path.join(pool, 'old_1_all.deb'), 'x')
        old = self.deb('old_1_all.deb')
        new = self.deb('new_2_amd64.deb', b'new package')
        iso = write(os.path.join(self.build, 'hyprdebian-live-amd64.iso'), b'iso' * 1000)
        env_srv = os.environ.get('FAKE_SRV')
        os.environ['FAKE_SRV'] = self.repo.srv
        try:
            result = self.run_update_repo('--host', 'repo', '--yes', '--only-new', '--iso', iso,
                                          f'trixie,unstable:{old}', f'trixie,unstable:{new}')
        finally:
            if env_srv is None:
                del os.environ['FAKE_SRV']
            else:
                os.environ['FAKE_SRV'] = env_srv
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('runs hd-repo of 1.x', result.stdout)
        self.assertEqual(self.repo.files(), ['inbox/trixie/new_2_amd64.deb', 'inbox/unstable/new_2_amd64.deb',
                                             'inbox/unstable/old_1_all.deb', 'srv/iso/SHA256SUMS',
                                             'srv/iso/hyprdebian-live-amd64.iso'])
        with open(os.path.join(self.repo.inbox, 'unstable', 'new_2_amd64.deb'), 'rb') as f:
            self.assertEqual(f.read(), b'new package')
        with open(os.path.join(self.repo.iso, 'SHA256SUMS')) as f:
            self.assertEqual(f.read().split(), [hashlib.sha256(b'iso' * 1000).hexdigest(),
                                                'hyprdebian-live-amd64.iso'])
        self.assertEqual(self.repo.updates(), ['trixie unstable'])
        self.assertIn('put unstable new_2_amd64.deb', result.stdout)
        calls = self.ssh_calls()
        self.assertIn('-N', calls[0])
        self.assertEqual(calls[1][-1], 'hd-repo-upload list trixie')
        self.assertIn('-O', calls[-1])
        for call in calls[2:-1]:
            self.assertNotIn('hd-repo-upload', call[-1])

    def test_steps_of_1x(self):
        connection = self.update_repo.Connection('repo')
        connection.legacy = True
        steps = self.update_repo.commands(connection, {}, 'live.iso', 'f' * 64)
        self.assertEqual(steps[-1].command[-1], 'true')
        self.assertEqual([step.words for step in self.update_repo.clean_commands(connection)],
                         [['clean'], ['update', '--clean']])
        self.assertEqual(self.update_repo.clean_commands(connection)[-1].command[-1], 'hd-repo-update')

    def test_upload_certificates(self):
        ssh = os.path.join(self.home, '.ssh')
        for name in ('id_ed25519_sk', 'id_ed25519_sk-cert.pub', 'id_ed25519_sk-upload-cert.pub',
                     'second-upload-cert.pub'):
            write(os.path.join(ssh, name), 'x')
        certificates = self.update_repo.upload_certificates(self.home)
        self.assertEqual(certificates, [os.path.join(ssh, 'id_ed25519_sk-upload-cert.pub'),
                                        os.path.join(ssh, 'second-upload-cert.pub')])
        self.assertEqual(self.update_repo.certificate_options(certificates), [
            '-o', f'CertificateFile={ssh}/id_ed25519_sk-upload-cert.pub', '-i', f'{ssh}/id_ed25519_sk',
            '-o', f'CertificateFile={ssh}/second-upload-cert.pub'])
        with self.assertRaises(self.update_repo.UpdateError):
            self.update_repo.certificate_options([os.path.join(ssh, 'none-upload-cert.pub')])

        deb = self.deb('a_1_all.deb')
        result = self.run_update_repo('--host', 'repo', '--yes', f'trixie:{deb}')
        self.assertEqual(result.returncode, 0, result.stderr)
        for call in self.ssh_calls():
            self.assertIn(f'CertificateFile={ssh}/id_ed25519_sk-upload-cert.pub', call)
            self.assertNotIn(f'CertificateFile={ssh}/id_ed25519_sk-cert.pub', call)
        os.remove(self.ssh_log)
        result = self.run_update_repo('--host', 'repo', '--yes', '--certificate', f'{ssh}/second-upload-cert.pub',
                                      f'trixie:{deb}')
        self.assertEqual(result.returncode, 0, result.stderr)
        for call in self.ssh_calls():
            self.assertIn(f'CertificateFile={ssh}/second-upload-cert.pub', call)
            self.assertNotIn(f'CertificateFile={ssh}/id_ed25519_sk-upload-cert.pub', call)


class TestSshd(unittest.TestCase):
    """The drop-in of hd-repo-ssh: repo with upload certificates alone, under the forced command."""

    def test_principals(self):
        with open(PRINCIPALS) as f:
            self.assertEqual(f.read(), 'hd-repo-upload\n')

    def test_hd_repo_ssh_installs_the_shipped_drop_in(self):
        with open(HD_REPO_SSH) as f:
            script = f.read()
        self.assertIn('SOURCE="/usr/share/hd-repo/sshd-upload.conf"', script)
        self.assertIn('USER_KRL="${ANCHORS_DIR}/user.krl"', script)
        with open(SSHD_UPLOAD) as f:
            drop_in = f.read()
        self.assertIn('AuthorizedPrincipalsFile /usr/share/hd-repo/upload-principals', drop_in)
        self.assertIn('ForceCommand /usr/bin/hd-repo-upload', drop_in)

    @unittest.skipUnless(os.access(SSHD, os.X_OK), 'needs sshd')
    def test_sshd_takes_it_for_repo_alone(self):
        directory = tempfile.mkdtemp(prefix='hd-repo-sshd-test-')
        self.addCleanup(shutil.rmtree, directory, True)
        host_key = os.path.join(directory, 'host')
        subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', host_key], check=True)
        with open(SSHD_UPLOAD) as f:
            drop_in = f.read()
        os.makedirs(os.path.join(directory, 'd'))
        write(os.path.join(directory, 'd', '20-hd-repo-upload.conf'), drop_in)
        config = write(os.path.join(directory, 'sshd_config'),
                       f"Include {directory}/d/*.conf\nPasswordAuthentication yes\nX11Forwarding yes\n")

        def effective(user):
            result = subprocess.run([SSHD, '-T', '-f', config, '-h', host_key, '-C',
                                     f'user={user},host=client,addr=192.0.2.1'],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            return {key.lower(): value for key, value in
                    (line.split(' ', 1) for line in result.stdout.splitlines() if ' ' in line)}

        repo = effective('repo')
        self.assertEqual(repo['forcecommand'], '/usr/bin/hd-repo-upload')
        self.assertEqual(repo['authorizedkeysfile'], 'none')
        self.assertEqual(repo['authorizedprincipalsfile'], '/usr/share/hd-repo/upload-principals')
        self.assertEqual(repo['trustedusercakeys'], '/etc/hyprdebian/ca/user-ca.pub')
        self.assertEqual(repo['revokedkeys'], '/etc/hyprdebian/ca/user.krl')
        self.assertEqual(repo['authenticationmethods'], 'publickey')
        for option in ('passwordauthentication', 'permittty', 'permituserrc', 'x11forwarding',
                       'allowagentforwarding', 'disableforwarding'):
            self.assertEqual(repo[option], 'yes' if option == 'disableforwarding' else 'no', option)
        other = effective('owner')
        self.assertEqual((other['forcecommand'], other['passwordauthentication'], other['x11forwarding']),
                         ('none', 'yes', 'yes'))


class TestUnits(unittest.TestCase):

    def unit(self, name):
        parser = configparser.ConfigParser(strict=False, interpolation=None)
        parser.optionxform = str
        parser.read(os.path.join(PACKAGE, name))
        return parser

    def test_path_waits_for_the_user_krl(self):
        self.assertEqual(self.unit('hd-repo-ssh.path')['Path']['PathExists'], '/etc/hyprdebian/ca/user.krl')
        service = self.unit('hd-repo-ssh.service')['Service']
        self.assertEqual((service['ExecStart'], service['RemainAfterExit']),
                         ('/usr/lib/hd-repo/hd-repo-ssh', 'yes'))


if __name__ == '__main__':
    unittest.main()
