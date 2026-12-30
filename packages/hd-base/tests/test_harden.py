# Tests for hd-harden, on the parts that decide what it changes and what it shows: the users of
# sudo who can log in with a key, the ~/.ssh of the users below /home that --ssh sets to 0700
# without following a symlink and the state of ssh they give, the state of a file it writes, the modules that are loaded
# already, those of AF_VSOCK in the file of --modules, the ZFS dataset of /home and its mounts without nosuid or nodev, the local IPv4
# networks from networkctl, the services that --ufw limits, among them the ports of hd-dashboard
# and hd-ca, the rules of ufw that let them in from anywhere, the networks of --network, the options that
# --all takes, and --recpwd: the password of at least 16 characters it asks for, the hash with
# cost 11 it writes, which hd-recovery-check in the initrd must accept, the one of unstable that
# make test compiles into build/unstable/programs, and the rebuild of the initrds.

import argparse
import importlib.machinery
import importlib.util
import ipaddress
import contextlib
import io
import os
import pwd
import socket
import subprocess
import tempfile
import time
import unittest

from unittest import mock

HD_HARDEN = os.path.join(os.path.dirname(__file__), '..', 'hd-harden')
RECOVERY_CHECK = os.path.join(os.path.dirname(__file__), '..', 'build', 'unstable', 'programs',
                              'hd-recovery-check')


def load_hd_harden():
    # hd-harden has no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader('hd_harden', HD_HARDEN)
    spec = importlib.util.spec_from_loader('hd_harden', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


harden = load_hd_harden()
SSH_NAMES = harden.SSH[2]
DEFAULTS = {'listen': '0.0.0.0', 'port': 443, 'stale_minutes': 45}
ISSUER_DEFAULTS = {'listen': '0.0.0.0', 'port': 443, 'manager_keys': []}


def address(text, prefix, family=2, scope='global'):
    return {'Family': family, 'Address': list(ipaddress.ip_address(text).packed),
            'PrefixLength': prefix, 'ScopeString': scope}


class TestAdminsWithKeys(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.dir.cleanup()

    def user(self, name, uid, keys=None, gid=None):
        home = os.path.join(self.dir.name, name)
        if keys is not None:
            os.makedirs(os.path.join(home, '.ssh'))
            with open(os.path.join(home, '.ssh', 'authorized_keys'), 'w', encoding='utf-8') as f:
                f.write(keys)
        return pwd.struct_passwd((name, 'x', uid, uid if gid is None else gid, '', home,
                                  '/bin/bash'))

    def test_admins_with_keys(self):
        users = [self.user('root', 0, 'ssh-ed25519 AAAA root\n'),
                 self.user('rsq', 1000, 'ssh-ed25519 AAAA rsq\n'),
                 self.user('other', 1001, 'ssh-ed25519 AAAA other\n'),
                 self.user('nokey', 1002)]
        self.assertEqual(harden.admins_with_keys(users, (['rsq', 'nokey'], 27)), ['rsq'])

    def test_admin_by_own_group(self):
        users = [self.user('admin', 1000, 'ssh-ed25519 AAAA admin\n', gid=27)]
        self.assertEqual(harden.admins_with_keys(users, ([], 27)), ['admin'])

    def test_root_alone(self):
        users = [self.user('root', 0, 'ssh-ed25519 AAAA root\n')]
        self.assertEqual(harden.admins_with_keys(users, (['root'], 27)), [])

    def test_empty_keys(self):
        users = [self.user('rsq', 1000, '')]
        self.assertEqual(harden.admins_with_keys(users, (['rsq'], 27)), [])

    def test_no_group(self):
        users = [self.user('rsq', 1000, 'ssh-ed25519 AAAA rsq\n')]
        self.assertEqual(harden.admins_with_keys(users, ([], None)), [])


class TestSshDirs(unittest.TestCase):
    """The homes are in a temporary directory that stands for /home, and belong to the user who
    runs the tests; a user of another uid stands for a ~/.ssh of another owner."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = self.dir.name
        self.other = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.dir.cleanup()
        self.other.cleanup()

    def user(self, name, uid=None, home=None):
        home = home or os.path.join(self.root, name)
        uid = os.getuid() if uid is None else uid
        return pwd.struct_passwd((name, 'x', uid, uid, '', home, '/bin/bash'))

    def home(self, name, ssh_mode=None):
        home = os.path.join(self.root, name)
        os.mkdir(home)
        if ssh_mode is not None:
            os.mkdir(os.path.join(home, '.ssh'))
            os.chmod(os.path.join(home, '.ssh'), ssh_mode)
        return home

    def mode(self, path):
        return os.stat(path).st_mode & 0o7777

    def harden(self, users):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            harden.harden_ssh_dirs(users, self.root)
        return out.getvalue(), err.getvalue()

    def state(self, users, drop_in='on'):
        return harden.ssh_state(drop_in, users, self.root)

    def test_homes_under(self):
        users = [self.user('a', home='/home/a'), self.user('b', home='/var/lib/b'),
                 self.user('c', home='/home'), self.user('d', home='/home/../etc/d'),
                 self.user('e', home='/homework/e')]
        self.assertEqual([user.pw_name for user in harden.homes_under(users, '/home')], ['a'])

    def test_open_ssh_dir(self):
        home = self.home('rsq', 0o775)
        out, err = self.harden([self.user('rsq')])
        self.assertEqual(self.mode(os.path.join(home, '.ssh')), 0o700)
        self.assertIn('.ssh is 0700', out)
        self.assertEqual(err, '')
        self.assertEqual(self.state([self.user('rsq')]), ('on', harden.SSHD_CONF))

    def test_closed_ssh_dir(self):
        self.home('rsq', 0o700)
        self.assertEqual(self.harden([self.user('rsq')]), ('', ''))

    def test_setgid_bit(self):
        home = self.home('rsq', 0o700)
        os.chmod(os.path.join(home, '.ssh'), 0o2700)
        self.assertEqual(self.state([self.user('rsq')])[0], 'off')
        self.harden([self.user('rsq')])
        self.assertEqual(self.mode(os.path.join(home, '.ssh')), 0o700)

    def test_no_ssh_dir(self):
        self.home('rsq')
        self.assertEqual(self.harden([self.user('rsq')]), ('', ''))
        self.assertEqual(self.state([self.user('rsq')], 'changed'),
                         ('changed', harden.SSHD_CONF))

    def test_no_home(self):
        self.assertEqual(self.harden([self.user('gone')]), ('', ''))
        self.assertEqual(self.state([self.user('gone')]), ('on', harden.SSHD_CONF))

    def test_symlink_to_directory(self):
        # The directory the link points to keeps its mode, as for one of root.
        target = self.other.name
        os.chmod(target, 0o755)
        home = self.home('rsq')
        os.symlink(target, os.path.join(home, '.ssh'))
        out, err = self.harden([self.user('rsq')])
        self.assertEqual(self.mode(target), 0o755)
        self.assertEqual(out, '')
        self.assertIn(f'{home}/.ssh is a symlink; skipped.', err)
        self.assertEqual(self.state([self.user('rsq')]),
                         ('off', f'{home}/.ssh is a symlink'))

    def test_symlink_to_root_directory(self):
        home = self.home('rsq')
        os.symlink('/usr', os.path.join(home, '.ssh'))
        before = self.mode('/usr')
        _, err = self.harden([self.user('rsq')])
        self.assertEqual(self.mode('/usr'), before)
        self.assertIn('is a symlink; skipped.', err)

    def test_symlink_to_file(self):
        home = self.home('rsq')
        target = os.path.join(self.other.name, 'file')
        with open(target, 'w', encoding='utf-8'):
            pass
        os.chmod(target, 0o644)
        os.symlink(target, os.path.join(home, '.ssh'))
        _, err = self.harden([self.user('rsq')])
        self.assertEqual(self.mode(target), 0o644)
        self.assertIn('is a symlink; skipped.', err)

    def test_not_a_directory(self):
        home = self.home('rsq')
        with open(os.path.join(home, '.ssh'), 'w', encoding='utf-8'):
            pass
        os.chmod(os.path.join(home, '.ssh'), 0o644)
        _, err = self.harden([self.user('rsq')])
        self.assertEqual(self.mode(os.path.join(home, '.ssh')), 0o644)
        self.assertIn(f'{home}/.ssh is not a directory; skipped.', err)
        self.assertEqual(self.state([self.user('rsq')]),
                         ('off', f'{home}/.ssh is not a directory'))

    def test_fifo(self):
        # A fifo is not opened for reading, which would wait for a writer.
        home = self.home('rsq')
        os.mkfifo(os.path.join(home, '.ssh'))
        _, err = self.harden([self.user('rsq')])
        self.assertIn('is not a directory; skipped.', err)

    def test_other_owner(self):
        home = self.home('rsq', 0o775)
        user = self.user('rsq', uid=os.getuid() + 1)
        _, err = self.harden([user])
        self.assertEqual(self.mode(os.path.join(home, '.ssh')), 0o775)
        self.assertIn(f'{home}/.ssh is not owned by rsq; skipped.', err)
        self.assertEqual(self.state([user]), ('off', f'{home}/.ssh is not owned by rsq'))

    def test_home_is_a_symlink(self):
        real = self.home('real', 0o775)
        home = os.path.join(self.root, 'rsq')
        os.symlink(real, home)
        user = self.user('rsq')
        _, err = self.harden([user])
        self.assertEqual(self.mode(os.path.join(real, '.ssh')), 0o775)
        self.assertIn(f'the home {home} is a symlink; skipped.', err)
        # The home is named, but does not make the state off.
        self.assertEqual(self.state([user]),
                         ('on', f'{harden.SSHD_CONF}, the home {home} is a symlink'))

    def test_others_go_ahead(self):
        bad = self.home('bad')
        os.symlink(self.other.name, os.path.join(bad, '.ssh'))
        good = self.home('good', 0o775)
        out, err = self.harden([self.user('bad'), self.user('good')])
        self.assertIn('is a symlink; skipped.', err)
        self.assertEqual(self.mode(os.path.join(good, '.ssh')), 0o700)
        self.assertIn(f'{good}/.ssh is 0700', out)

    def test_open_ssh_dir_state(self):
        home = self.home('rsq', 0o775)
        self.home('other', 0o700)
        self.assertEqual(self.state([self.user('rsq'), self.user('other')]),
                         ('off', f'{home}/.ssh has mode 0775'))

    def test_several_bad(self):
        one = self.home('one', 0o750)
        two = self.home('two')
        os.symlink(self.other.name, os.path.join(two, '.ssh'))
        self.assertEqual(self.state([self.user('one'), self.user('two')]),
                         ('off', f'{one}/.ssh has mode 0750, {two}/.ssh is a symlink'))


class TestFileState(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'hd-harden.conf')

    def tearDown(self):
        self.dir.cleanup()

    def write(self, content):
        with open(self.path, 'wb') as f:
            f.write(content)

    def test_missing(self):
        self.assertEqual(harden.file_state(self.path, b'a\n'), 'off')

    def test_same(self):
        self.write(b'a\n')
        self.assertEqual(harden.file_state(self.path, b'a\n'), 'on')

    def test_other(self):
        self.write(b'b\n')
        self.assertEqual(harden.file_state(self.path, b'a\n'), 'changed')


TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), '..', 'templates')
SSHD = '/usr/sbin/sshd'
SSH = '/usr/bin/ssh'
SSH_KEYGEN = '/usr/bin/ssh-keygen'


def use_templates_of_the_package(test):
    """Renders from the templates of this checkout, not those of an installed hd-base."""
    templates = harden.jinja2.Environment(
        loader=harden.jinja2.FileSystemLoader(TEMPLATE_DIR), undefined=harden.jinja2.StrictUndefined,
        keep_trailing_newline=True, trim_blocks=True, lstrip_blocks=True)
    patcher = mock.patch.object(harden, 'TEMPLATES', templates)
    patcher.start()
    test.addCleanup(patcher.stop)


def keygen(*arguments):
    subprocess.run([SSH_KEYGEN, '-q', *arguments], check=True, capture_output=True)


class TestSshdDropIn(unittest.TestCase):
    """The drop-in of --ssh with and without the user CA of the estate (SSH-13, SSH-14), and its
    state."""

    def setUp(self):
        use_templates_of_the_package(self)
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.conf = self.path('10-hd-harden.conf')
        self.user_ca = self.path('user-ca.pub')
        self.user_krl = self.path('user.krl')

    def path(self, name):
        return os.path.join(self.dir.name, name)

    def write(self, path, text):
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)

    def install_ca(self):
        self.write(self.user_ca, 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOnline online\n'
                                 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIStandby standby\n')
        self.write(self.user_krl, 'krl')

    def drop_in(self):
        content, problem = harden.sshd_drop_in(self.user_ca, self.user_krl)
        return content.decode(), problem

    def state(self):
        return harden.sshd_state(self.conf, self.user_ca, self.user_krl)

    def test_without_a_ca(self):
        content, problem = self.drop_in()
        self.assertIsNone(problem)
        self.assertIn('PasswordAuthentication no\n', content)
        self.assertIn('PermitRootLogin no\n', content)
        for option in ('TrustedUserCAKeys', 'RevokedKeys', 'AuthorizedKeysFile'):
            self.assertNotIn(option, content)

    def test_with_the_ca(self):
        self.install_ca()
        content, problem = self.drop_in()
        self.assertIsNone(problem)
        lines = content.splitlines()
        for line in ('PasswordAuthentication no', 'KbdInteractiveAuthentication no', 'PermitRootLogin no',
                     f'TrustedUserCAKeys {self.user_ca}', f'RevokedKeys {self.user_krl}',
                     'AuthorizedKeysFile none'):
            self.assertIn(line, lines)

    def test_a_ca_without_the_krl(self):
        self.install_ca()
        os.remove(self.user_krl)
        self.assertEqual(self.drop_in()[1], f'there is no user KRL {self.user_krl}')
        self.assertEqual(self.state(), ('off', f'there is no user KRL {self.user_krl}'))

    def test_a_ca_file_without_a_key(self):
        self.install_ca()
        self.write(self.user_ca, '# none yet\n')
        self.assertEqual(self.drop_in()[1], f'{self.user_ca} holds no CA key')
        self.assertEqual(self.state()[0], 'off')

    def test_state(self):
        self.assertEqual(self.state(), ('off', self.conf))
        self.write(self.conf, self.drop_in()[0])
        self.assertEqual(self.state(), ('on', self.conf))
        # The user CA came with enrolment after the hardening of 1.x: changed, until --ssh again.
        self.install_ca()
        self.assertEqual(self.state(), ('changed', f'{self.conf}, certificates of {self.user_ca}'))
        self.write(self.conf, self.drop_in()[0])
        self.assertEqual(self.state(), ('on', f'{self.conf}, certificates of {self.user_ca}'))

    def test_state_in_json(self):
        self.install_ca()
        self.write(self.conf, self.drop_in()[0])
        out = io.StringIO()
        with mock.patch.object(harden, 'SSHD_CONF', self.conf), \
                mock.patch.object(harden, 'USER_CA', self.user_ca), \
                mock.patch.object(harden, 'USER_KRL', self.user_krl), \
                mock.patch.object(harden, 'HOME', self.path('home')), \
                mock.patch.object(harden, 'ssh_state', lambda drop_in, detail: (drop_in, detail)), \
                mock.patch.object(harden, 'zfs_state', return_value=('off', '')), \
                mock.patch.object(harden, 'ufw_state', return_value=('unknown', '')), \
                mock.patch.object(harden, 'recpwd_state', return_value=('off', '')), \
                contextlib.redirect_stdout(out):
            harden.show_state(True)
            self.assertEqual(harden.json.loads(out.getvalue())['ssh'], 'on')
            os.remove(self.user_krl)
            out.truncate(0)
            out.seek(0)
            harden.show_state(True)
            self.assertEqual(harden.json.loads(out.getvalue())['ssh'], 'off')


@unittest.skipUnless(os.path.exists(SSHD), 'sshd is not installed')
class TestSshdWithTheDropIn(unittest.TestCase):
    """The drop-in in a real sshd of the user who runs the tests: with the user CA, a certificate
    logs in, a key of an authorized_keys does not, and a key in the user KRL does not; without
    it, the authorized_keys does."""

    def setUp(self):
        use_templates_of_the_package(self)
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.user = pwd.getpwuid(os.getuid()).pw_name
        keygen('-t', 'ed25519', '-N', '', '-f', self.path('host'))
        keygen('-t', 'ed25519', '-N', '', '-f', self.path('ca'))
        keygen('-t', 'ed25519', '-N', '', '-f', self.path('standby'))
        keygen('-t', 'ed25519', '-N', '', '-f', self.path('key'))
        keygen('-t', 'ed25519', '-N', '', '-f', self.path('plain'))
        with open(self.path('authorized_keys'), 'w') as f, open(self.path('plain.pub')) as plain:
            f.write(plain.read())
        self.user_ca = self.path('user-ca.pub')
        self.user_krl = self.path('user.krl')
        self.conf = self.path('10-hd-harden.conf')

    def path(self, name):
        return os.path.join(self.dir.name, name)

    def install_ca(self):
        with open(self.user_ca, 'w') as f:
            for name in ('ca', 'standby'):
                with open(self.path(name + '.pub')) as key:
                    f.write(key.read())
        keygen('-k', '-f', self.user_krl, '-z', '1')

    def certify(self, key, ca='ca', principal=None):
        keygen('-s', self.path(ca), '-I', f'{self.user}@test', '-n', principal or self.user,
               '-V', '-5m:+1h', self.path(key + '.pub'))

    def sshd(self):
        content, problem = harden.sshd_drop_in(self.user_ca, self.user_krl)
        self.assertIsNone(problem)
        with open(self.conf, 'wb') as f:
            f.write(content)
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        # The authorized_keys after the drop-in, as in sshd_config: the drop-in comes first and
        # wins.
        lines = [f'Include {self.conf}', f'Port {port}', 'ListenAddress 127.0.0.1',
                 f'HostKey {self.path("host")}', f'PidFile {self.path("sshd.pid")}', 'UsePAM no',
                 'StrictModes no', f'AuthorizedKeysFile {self.path("authorized_keys")}']
        with open(self.path('sshd_config'), 'w') as f:
            f.write('\n'.join(lines) + '\n')
        server = subprocess.Popen([SSHD, '-D', '-e', '-f', self.path('sshd_config')],
                                  stderr=subprocess.DEVNULL)
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with socket.socket() as connection:
                if connection.connect_ex(('127.0.0.1', port)) == 0:
                    return port
            if server.poll() is not None:
                self.skipTest('sshd does not run as this user')
            time.sleep(0.1)
        self.fail('sshd did not start')

    def login(self, port, key):
        result = subprocess.run([SSH, '-F', 'none', '-p', str(port), '-o', 'BatchMode=yes',
                                 '-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null',
                                 '-o', 'IdentitiesOnly=yes', '-i', self.path(key), '-o', 'LogLevel=ERROR',
                                 f'{self.user}@127.0.0.1', 'echo in'], capture_output=True, text=True,
                                timeout=30)
        return result.stdout.strip() == 'in'

    def test_without_a_ca_the_authorized_keys_logs_in(self):
        port = self.sshd()
        self.assertTrue(self.login(port, 'plain'))

    def test_with_the_ca_only_certificates(self):
        self.install_ca()
        self.certify('key')
        port = self.sshd()
        self.assertTrue(self.login(port, 'key'))
        # The key of the authorized_keys is not taken, nor a certificate for another login name.
        self.assertFalse(self.login(port, 'plain'))
        self.certify('plain', principal='someone-else')
        self.assertFalse(self.login(port, 'plain'))

    def test_the_standby_ca(self):
        self.install_ca()
        self.certify('key', ca='standby')
        port = self.sshd()
        self.assertTrue(self.login(port, 'key'))

    def test_a_key_in_the_user_krl(self):
        self.install_ca()
        self.certify('key')
        port = self.sshd()
        keygen('-k', '-f', self.user_krl, '-z', '2', self.path('key.pub'))
        self.assertFalse(self.login(port, 'key'))


class TestLoadedModules(unittest.TestCase):
    def test_loaded(self):
        proc_modules = ("sctp 507904 2 - Live 0x0000000000000000\n"
                        "zfs 6602752 6 - Live 0x0000000000000000 (POE)\n"
                        "hfs 77824 0 - Live 0x0000000000000000\n")
        self.assertEqual(harden.loaded_modules(proc_modules), ['sctp', 'hfs'])

    def test_none_loaded(self):
        self.assertEqual(harden.loaded_modules("zfs 6602752 6 - Live 0x0\n"), [])

    def test_vsock_loaded(self):
        # The modules that a socket of AF_VSOCK loaded in a trixie VM without a <vsock> device.
        proc_modules = ("vsock_loopback 12288 0 - Live 0x0\n"
                        "vmw_vsock_vmci_transport 45056 0 - Live 0x0\n"
                        "vmw_vmci 110592 1 vmw_vsock_vmci_transport, Live 0x0\n"
                        "vsock 61440 3 vmw_vsock_vmci_transport,vsock_loopback, Live 0x0\n")
        self.assertEqual(harden.loaded_modules(proc_modules),
                         ['vsock', 'vsock_loopback', 'vmw_vsock_vmci_transport'])


class TestModprobeConf(unittest.TestCase):
    def setUp(self):
        use_templates_of_the_package(self)

    def test_vsock(self):
        conf = harden.render("hd-harden-modprobe.conf.j2", modules=harden.MODULES).decode()
        for module in ("vsock", "vsock_loopback", "vmw_vsock_vmci_transport",
                       "vmw_vsock_virtio_transport", "hv_sock", "vhost_vsock"):
            self.assertIn(f"install {module} /bin/false\n", conf)


class TestHomeDataset(unittest.TestCase):
    def test_home(self):
        zfs_list = ("rpool\t/\n"
                    "rpool/home\t/home\n"
                    "rpool/home/rsq\t/home/rsq\n"
                    "rpool/hyprdebian\t/\n")
        self.assertEqual(harden.home_dataset(zfs_list), 'rpool/home')

    def test_no_home(self):
        self.assertIsNone(harden.home_dataset("rpool\t/\nrpool/hyprdebian\t/\n"))


class TestUnhardenedMounts(unittest.TestCase):
    MOUNTINFO = (
        "32 1 0:46 / / rw,noatime shared:1 - zfs rpool/hyprdebian rw,xattr,posixacl\n"
        "56 32 0:48 / /home rw,nosuid,nodev,noatime shared:124 - zfs rpool/home rw,xattr\n"
        "60 56 0:49 / /home/rsq rw,noatime shared:128 - zfs rpool/home/rsq rw,xattr\n"
        "61 56 0:50 / /home/two\\040words rw,nodev shared:129 - zfs rpool/home/two\\040words rw\n"
        "62 32 0:51 / /homework rw shared:130 - zfs rpool/homework rw\n"
        "70 32 0:30 / /home rw,nosuid,nodev - tmpfs tmpfs rw\n")

    def test_unhardened(self):
        self.assertEqual(harden.unhardened_mounts(self.MOUNTINFO, 'rpool/home'),
                         ['/home/rsq', '/home/two words'])

    def test_hardened(self):
        mountinfo = "56 32 0:48 / /home rw,nosuid,nodev,noatime shared:124 - zfs rpool/home rw\n"
        self.assertEqual(harden.unhardened_mounts(mountinfo, 'rpool/home'), [])

    def test_not_mounted(self):
        self.assertEqual(harden.unhardened_mounts('', 'rpool/home'), [])


class TestLocalNetworks(unittest.TestCase):
    def test_configured_link(self):
        links = [{'Name': 'enp7s0f3', 'AdministrativeState': 'configured',
                  'Addresses': [address('172.16.1.110', 16),
                                address('2a02:1811::1', 64, family=10),
                                address('fe80::1', 64, family=10, scope='link')]}]
        self.assertEqual(harden.local_networks(links), ['172.16.0.0/16'])

    def test_unmanaged_link(self):
        links = [{'Name': 'lo', 'AdministrativeState': 'unmanaged',
                  'Addresses': [address('127.0.0.1', 8, scope='host')]},
                 {'Name': 'docker0', 'AdministrativeState': 'unmanaged',
                  'Addresses': [address('172.17.0.1', 16)]}]
        self.assertEqual(harden.local_networks(links), [])

    def test_docker_bridges(self):
        links = [{'Name': 'br0', 'AdministrativeState': 'configured',
                  'Addresses': [address('172.16.1.110', 16)]},
                 {'Name': 'docker0', 'AdministrativeState': 'unmanaged',
                  'Addresses': [address('192.168.253.1', 24)]},
                 {'Name': 'br-3f2a9c1d7e4b', 'AdministrativeState': 'unmanaged',
                  'Addresses': [address('192.168.240.1', 24)]}]
        self.assertEqual(harden.local_networks(links), ['172.16.0.0/16'])

    def test_several_networks(self):
        links = [{'Name': 'br0', 'AdministrativeState': 'configured',
                  'Addresses': [address('192.168.1.5', 24), address('10.0.0.5', 8)]},
                 {'Name': 'wlan0', 'AdministrativeState': 'configured',
                  'Addresses': [address('192.168.1.6', 24)]}]
        self.assertEqual(harden.local_networks(links), ['10.0.0.0/8', '192.168.1.0/24'])

    def test_link_without_addresses(self):
        links = [{'Name': 'enp7s0f2', 'AdministrativeState': 'configured', 'Addresses': None}]
        self.assertEqual(harden.local_networks(links), [])


class TestOpenSshRules(unittest.TestCase):
    def test_rules_from_anywhere(self):
        added = ("Added user rules (see 'ufw status' for running firewall):\n"
                 "ufw allow SSH\n"
                 "ufw limit 22/tcp\n"
                 "ufw allow in OpenSSH\n"
                 "ufw allow 22\n")
        self.assertEqual(harden.open_rules(added, SSH_NAMES),
                         [['allow', 'SSH'], ['limit', '22/tcp'], ['allow', 'in', 'OpenSSH'],
                          ['allow', '22']])

    def test_other_rules(self):
        added = ("Added user rules (see 'ufw status' for running firewall):\n"
                 "ufw allow from 172.16.0.0/16 to any port 22 proto tcp\n"
                 "ufw allow 80/tcp\n"
                 "ufw deny SSH\n")
        self.assertEqual(harden.open_rules(added, SSH_NAMES), [])

    def test_docker_rules(self):
        # The route rules of the containers of hd-docker, and the rules for the networks of
        # Docker, are not rules that let ssh in from anywhere.
        added = ("Added user rules (see 'ufw status' for running firewall):\n"
                 "ufw route allow proto tcp to any port 22\n"
                 "ufw route allow 22/tcp\n"
                 "ufw allow in on docker0 to any port 22 proto tcp\n"
                 "ufw allow from 192.168.240.0/20 to any port 22 proto tcp\n")
        self.assertEqual(harden.open_rules(added, SSH_NAMES), [])

    def test_duplicates(self):
        self.assertEqual(harden.open_rules("ufw allow SSH\nufw allow SSH\n", SSH_NAMES),
                         [['allow', 'SSH']])


class TestServices(unittest.TestCase):
    def test_no_dashboard(self):
        self.assertEqual(harden.services({'hd-dashboard': {'port': 8080}}, None), [harden.SSH])

    def test_dashboard_default(self):
        self.assertEqual(harden.services(None, DEFAULTS),
                         [harden.SSH, ('dashboard', 443, ('443', '443/tcp', 'https'))])

    def test_dashboard_never_on_80(self):
        # A dashboard still set to 80, as before 2.0, is not let in at all.
        self.assertEqual(harden.services({'hd-dashboard': {'port': 80}}, DEFAULTS), [harden.SSH])

    def test_dashboard_port_of_config(self):
        config = {'hd-dashboard': {'port': 8080}, 'hd-network': {}}
        self.assertEqual(harden.service_port(config, DEFAULTS, 'hd-dashboard'), 8080)

    def test_config_without_dashboard(self):
        self.assertEqual(harden.service_port({'hd-dashboard': None}, DEFAULTS, 'hd-dashboard'), 443)

    def test_wrong_port(self):
        for port in (0, 70000, '80', True, None):
            self.assertIsNone(harden.service_port({'hd-dashboard': {'port': port}}, DEFAULTS, 'hd-dashboard'))

    def test_dashboard_on_ssh_port(self):
        self.assertEqual(harden.services({'hd-dashboard': {'port': 22}}, DEFAULTS), [harden.SSH])

    def test_port_without_service(self):
        self.assertEqual(harden.service_names(48213), ('48213', '48213/tcp'))

    def test_issuer(self):
        # hd-ca installed: its port 443, and never 80.
        self.assertEqual(harden.services(None, None, ISSUER_DEFAULTS),
                         [harden.SSH, ('issuer', 443, ('443', '443/tcp', 'https'))])
        self.assertEqual(harden.services({'hd-ca': {'port': 8443}}, None, ISSUER_DEFAULTS),
                         [harden.SSH, ('issuer', 8443, ('8443', '8443/tcp'))])

    def test_no_issuer(self):
        self.assertEqual(harden.services({'hd-ca': {'port': 443}}, None, None), [harden.SSH])

    def test_dashboard_and_issuer(self):
        # Both on 443: one rule.
        self.assertEqual(harden.services(None, DEFAULTS, ISSUER_DEFAULTS),
                         [harden.SSH, ('dashboard', 443, ('443', '443/tcp', 'https'))])

    def test_repository(self):
        # hd-repo installed: 443, and never 80.
        self.assertEqual(harden.services(None, None, None, repository=True),
                         [harden.SSH, ('repository', 443, ('443', '443/tcp', 'https'))])
        self.assertEqual(harden.services(None, None, None), [harden.SSH])

    def test_repository_and_dashboard_on_80(self):
        self.assertEqual(harden.services({'hd-dashboard': {'port': 80}}, DEFAULTS, None, repository=True),
                         [harden.SSH, ('repository', 443, ('443', '443/tcp', 'https'))])

    def test_installed_repository(self):
        with mock.patch.object(harden, 'read_json', return_value=None), \
                mock.patch.object(harden.os.path, 'exists',
                                  side_effect=lambda path: path == harden.REPOSITORY_COMMAND):
            self.assertEqual([service[:2] for service in harden.installed_services()],
                             [('ssh', 22), ('repository', 443)])

    def test_issuer_on_another_port_than_the_dashboard(self):
        config = {'hd-ca': {'port': 8443}}
        self.assertEqual(harden.services(config, DEFAULTS, ISSUER_DEFAULTS),
                         [harden.SSH, ('dashboard', 443, ('443', '443/tcp', 'https')),
                          ('issuer', 8443, ('8443', '8443/tcp'))])


class TestOpenServices(unittest.TestCase):
    FOUND = [harden.SSH, ('dashboard', 80, ('80', '80/tcp', 'http'))]
    WITH_ISSUER = [harden.SSH, ('issuer', 443, ('443', '443/tcp', 'https'))]

    def test_issuer_from_anywhere(self):
        added = ("ufw allow from 172.16.0.0/16 to any port 22 proto tcp\n"
                 "ufw allow https\n"
                 "ufw allow 80/tcp\n")
        self.assertEqual(harden.open_services(added, self.WITH_ISSUER), ['issuer'])
        self.assertEqual(harden.open_rules(added, self.WITH_ISSUER[1][2]), [['allow', 'https']])

    def test_dashboard_from_anywhere(self):
        added = ("ufw allow from 172.16.0.0/16 to any port 22 proto tcp\n"
                 "ufw allow 80/tcp\n")
        self.assertEqual(harden.open_services(added, self.FOUND), ['dashboard'])
        self.assertEqual(harden.open_rules(added, self.FOUND[1][2]), [['allow', '80/tcp']])

    def test_by_service_name(self):
        added = "ufw allow SSH\nufw allow http\n"
        self.assertEqual(harden.open_services(added, self.FOUND), ['ssh', 'dashboard'])

    def test_local_networks_alone(self):
        added = ("ufw allow from 172.16.0.0/16 to any port 22 proto tcp\n"
                 "ufw allow from 172.16.0.0/16 to any port 80 proto tcp\n"
                 "ufw allow 443/tcp\n")
        self.assertEqual(harden.open_services(added, self.FOUND), [])


class TestClosedServices(unittest.TestCase):
    def test_port_80_on_a_repository(self):
        self.assertEqual(harden.closed_services(True), [('http', 80, ('80', '80/tcp', 'http'))])

    def test_port_80_on_a_dashboard(self):
        self.assertEqual(harden.closed_services(False, True), [('http', 80, ('80', '80/tcp', 'http'))])

    def test_nothing_without_a_repository_or_dashboard(self):
        self.assertEqual(harden.closed_services(False), [])


class FakeUfw:
    """ufw with its added rules as `ufw show added` prints them."""

    def __init__(self, rules):
        self.rules = list(rules)

    def __call__(self, command, capture_output=False, text=False, check=False):
        args = command[1:]
        if args == ['show', 'added']:
            output = 'Added user rules (see \'ufw status\' for running firewall):\n'
            return subprocess.CompletedProcess(command, 0, output + ''.join(f'ufw {rule}\n' for rule in self.rules), '')
        if args[0] == 'delete':
            self.rules.remove(' '.join(args[1:]))
        else:
            rule = ' '.join(args)
            if rule not in self.rules:
                self.rules.append(rule)
        return subprocess.CompletedProcess(command, 0, '', '')


class TestUfwOnARepository(unittest.TestCase):
    """--ufw on a repository host of 1.x, which let 80 in from anywhere (TLS-1)."""

    def run_ufw(self, rules, repository=True):
        fake = FakeUfw(rules)
        exists = lambda path: repository and path == harden.REPOSITORY_COMMAND
        with mock.patch.object(harden, 'read_json', return_value=None), \
                mock.patch.object(harden.os.path, 'exists', side_effect=exists), \
                mock.patch.object(harden.subprocess, 'run', side_effect=fake), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            harden.harden_ufw(['10.29.0.0/24'])
        return fake.rules, out.getvalue()

    def test_port_80_from_anywhere_goes(self):
        rules, out = self.run_ufw(['allow 80/tcp', 'allow http', 'allow SSH'])
        self.assertEqual(rules, ['allow from 10.29.0.0/24 to any port 22 proto tcp',
                                 'allow from 10.29.0.0/24 to any port 443 proto tcp'])
        self.assertIn('http (port 80) no longer comes in, from anywhere or from a network', out)

    def test_nothing_to_close(self):
        rules, out = self.run_ufw(['allow SSH'])
        self.assertNotIn('port 80', out)
        self.assertNotIn('port 80', ' '.join(rules))

    def test_port_80_stays_without_a_repository(self):
        rules, _ = self.run_ufw(['allow 80/tcp'], repository=False)
        self.assertIn('allow 80/tcp', rules)

    def test_port_80_from_a_network_goes(self):
        # The rule --ufw of 1.x added for a dashboard on 80; one for another port stays.
        rules, out = self.run_ufw(['allow from 10.29.0.0/24 to any port 80 proto tcp',
                                   'allow from 10.29.0.0/24 to any port 8080 proto tcp', 'allow SSH'])
        self.assertEqual(rules, ['allow from 10.29.0.0/24 to any port 8080 proto tcp',
                                 'allow from 10.29.0.0/24 to any port 22 proto tcp',
                                 'allow from 10.29.0.0/24 to any port 443 proto tcp'])
        self.assertIn('http (port 80) no longer comes in, from anywhere or from a network', out)

    def test_network_rules(self):
        added = ("ufw allow from 10.29.0.0/24 to any port 80 proto tcp\n"
                 "ufw allow in from 192.168.1.0/24 to any port 80\n"
                 "ufw limit from 10.0.0.0/8 to any port 80 proto udp\n"
                 "ufw allow from 10.29.0.0/24 to any port 8080 proto tcp\n"
                 "ufw allow from 10.29.0.0/24 to 10.29.0.12 port 80 proto tcp\n"
                 "ufw route allow from 10.29.0.0/24 to any port 80 proto tcp\n"
                 "ufw allow 80/tcp\n")
        self.assertEqual(harden.network_rules(added, 80),
                         [['allow', 'from', '10.29.0.0/24', 'to', 'any', 'port', '80', 'proto', 'tcp'],
                          ['allow', 'in', 'from', '192.168.1.0/24', 'to', 'any', 'port', '80'],
                          ['limit', 'from', '10.0.0.0/8', 'to', 'any', 'port', '80', 'proto', 'udp']])

    def test_port_80_from_anywhere_goes_on_a_dashboard(self):
        # A dashboard host of 1.x, which served its reports on 80 (§18.7), with the rule its
        # --ufw added for the local network too.
        fake = FakeUfw(['allow 80/tcp', 'allow from 10.29.0.0/24 to any port 80 proto tcp', 'allow SSH'])
        defaults = {harden.DASHBOARD_DEFAULTS: DEFAULTS}
        with mock.patch.object(harden, 'read_json', side_effect=lambda path: defaults.get(path)), \
                mock.patch.object(harden.os.path, 'exists', side_effect=lambda path: path in defaults), \
                mock.patch.object(harden.subprocess, 'run', side_effect=fake), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            harden.harden_ufw(['10.29.0.0/24'])
        self.assertEqual(fake.rules, ['allow from 10.29.0.0/24 to any port 22 proto tcp',
                                      'allow from 10.29.0.0/24 to any port 443 proto tcp'])
        self.assertIn('dashboard (port 443) comes in from 10.29.0.0/24 alone', out.getvalue())
        self.assertIn('http (port 80) no longer comes in, from anywhere or from a network', out.getvalue())

    def test_state_is_off_while_80_is_open(self):
        fake = FakeUfw(['allow from 10.29.0.0/24 to any port 22 proto tcp',
                        'allow from 10.29.0.0/24 to any port 443 proto tcp', 'allow 80/tcp'])
        with mock.patch.object(harden, 'read_json', return_value=None), \
                mock.patch.object(harden.os.path, 'exists',
                                  side_effect=lambda path: path == harden.REPOSITORY_COMMAND), \
                mock.patch.object(harden.os, 'geteuid', return_value=0), \
                mock.patch.object(harden.subprocess, 'run', side_effect=fake):
            self.assertEqual(harden.ufw_state(), ('off', 'http from anywhere'))
            fake.rules.remove('allow 80/tcp')
            fake.rules.append('allow from 10.29.0.0/24 to any port 80 proto tcp')
            self.assertEqual(harden.ufw_state(), ('off', 'http from a network'))
            fake.rules.pop()
            self.assertEqual(harden.ufw_state(), ('on', 'ssh, repository'))


class TestNetwork(unittest.TestCase):
    def test_network(self):
        self.assertEqual(harden.network('192.168.1.0/24'), '192.168.1.0/24')

    def test_host_bits(self):
        self.assertEqual(harden.network('172.16.1.110/16'), '172.16.0.0/16')

    def test_not_ipv4(self):
        for value in ('fd00::/8', 'lan', '300.1.1.0/24'):
            with self.assertRaises(argparse.ArgumentTypeError):
                harden.network(value)


class TestParseArgs(unittest.TestCase):
    def test_all_leaves_out_recpwd(self):
        args = harden.parse_args(['--all'])
        self.assertTrue(args.ssh and args.sysctl and args.modules and args.zfs and args.ufw)
        self.assertFalse(args.recpwd)

    def test_recpwd_hardens(self):
        args = harden.parse_args(['--recpwd'])
        self.assertTrue(args.harden)
        self.assertFalse(args.ssh)

    def test_no_options_show_the_state(self):
        self.assertFalse(harden.parse_args([]).harden)
        self.assertFalse(harden.parse_args(['--json']).harden)

    def test_json_with_recpwd(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            harden.parse_args(['--json', '--recpwd'])


# A recovery password of 16 characters, the fewest that --recpwd takes.
SIXTEEN = 'right horse batt'


def answers(*values):
    """An ask for getpass that answers the values in turn, and notes the prompts."""
    prompts = []

    def ask(prompt):
        prompts.append(prompt)
        return values[len(prompts) - 1]
    ask.prompts = prompts
    return ask


class Runs:
    """A run for subprocess.run that notes the commands and returns the code."""

    def __init__(self, code=0):
        self.code = code
        self.commands = []

    def __call__(self, command, check=False):
        self.commands.append(command)
        return subprocess.CompletedProcess(command, self.code)


class TestRecoveryPassword(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'hd-base', 'recovery-password')

    def tearDown(self):
        self.dir.cleanup()

    def recpwd(self, ask, run=None):
        run = run or Runs()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            harden.harden_recpwd(ask=ask, path=self.path, run=run)
        return run

    def read(self):
        with open(self.path, encoding='ascii') as f:
            return f.read()

    def test_sets_the_password(self):
        ask = answers(SIXTEEN, SIXTEEN)
        run = self.recpwd(ask)
        self.assertEqual(len(ask.prompts), 2)
        content = self.read()
        # yescrypt with cost 11: N of 2^21 blocks, written as F.
        self.assertTrue(content.startswith('$y$jFT$'))
        self.assertTrue(content.endswith('\n'))
        self.assertEqual(content.count('\n'), 1)
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        self.assertEqual(run.commands, [['update-initramfs', '-u', '-k', 'all']])

    def test_replaces_the_password(self):
        self.recpwd(answers(SIXTEEN, SIXTEEN))
        first = self.read()
        self.recpwd(answers(SIXTEEN + 'x', SIXTEEN + 'x'))
        self.assertNotEqual(self.read(), first)
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ['recovery-password'])

    def test_empty_password(self):
        ask = answers('')
        run = Runs()
        with self.assertRaises(SystemExit):
            self.recpwd(ask, run)
        self.assertEqual(ask.prompts, ['New recovery password: '])
        self.assertFalse(os.path.exists(self.path))
        self.assertEqual(run.commands, [])

    def test_fifteen_characters(self):
        ask = answers(SIXTEEN[:15])
        run = Runs()
        with self.assertRaises(SystemExit):
            self.recpwd(ask, run)
        self.assertEqual(ask.prompts, ['New recovery password: '])
        self.assertFalse(os.path.exists(self.path))
        self.assertEqual(run.commands, [])

    def test_sixteen_characters_not_bytes(self):
        # Characters count, not bytes: 16 of them that take more bytes in UTF-8 are enough.
        self.recpwd(answers('é' * 16, 'é' * 16))
        self.assertTrue(self.read().startswith('$y$'))

    def test_short_password_keeps_the_old(self):
        self.recpwd(answers(SIXTEEN, SIXTEEN))
        first = self.read()
        with self.assertRaises(SystemExit):
            self.recpwd(answers('short'))
        self.assertEqual(self.read(), first)

    def test_passwords_differ(self):
        self.recpwd(answers(SIXTEEN, SIXTEEN))
        first = self.read()
        run = Runs()
        with self.assertRaises(SystemExit):
            self.recpwd(answers(SIXTEEN + 'x', SIXTEEN + 'y'), run)
        self.assertEqual(self.read(), first)
        self.assertEqual(run.commands, [])

    def test_update_initramfs_fails(self):
        with self.assertRaises(SystemExit) as stop:
            self.recpwd(answers(SIXTEEN, SIXTEEN), Runs(1))
        self.assertEqual(stop.exception.code, 1)
        self.assertTrue(self.read().startswith('$y$'))

    def test_state(self):
        self.assertEqual(harden.recpwd_state(self.path)[0], 'off')
        self.recpwd(answers(SIXTEEN, SIXTEEN))
        self.assertEqual(harden.recpwd_state(self.path), ('on', self.path))

    def test_salt_is_new_each_time(self):
        self.assertNotEqual(harden.yescrypt('same', 0), harden.yescrypt('same', 0))

    def test_default_cost(self):
        # 0 is the default cost of libxcrypt, 5: N of 2^14 blocks, written as 9.
        self.assertTrue(harden.yescrypt('same', 0).startswith('$y$j9T$'))

    @unittest.skipUnless(os.access(RECOVERY_CHECK, os.X_OK),
                         'needs build/unstable/programs/hd-recovery-check')
    def test_checker_accepts_the_hash(self):
        # The check in the initrd is hd-recovery-check, which hashes the password with the hash as
        # setting, with crypt(3) of libxcrypt, and compares.
        # The cost of the recovery password once, as it takes 1 GiB and a second; the characters
        # with the default cost.
        cases = [(SIXTEEN, harden.RECOVERY_COST)] + [
            (password, 0) for password in (' spaces around ', 'quote\'s and \\', 'été')]
        for password, cost in cases:
            hashed = harden.yescrypt(password, cost)
            with tempfile.NamedTemporaryFile('w', encoding='ascii') as f:
                f.write(hashed + '\n')
                f.flush()
                for typed, status in ((password, 0), (password + 'x', 1)):
                    result = subprocess.run([RECOVERY_CHECK, f.name],
                                            input=(typed + '\n').encode(), capture_output=True)
                    self.assertEqual(result.returncode, status, typed)

if __name__ == '__main__':
    unittest.main()
