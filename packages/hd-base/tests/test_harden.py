# Tests for hd-harden, on the parts that decide what it changes and what it shows: the users of
# sudo who can log in with a key, the state of a file it writes, the modules that are loaded
# already, the ZFS dataset of /home and its mounts without nosuid or nodev, the local IPv4
# networks from networkctl, the services that --ufw limits, among them the port of hd-dashboard,
# the rules of ufw that let them in from anywhere, the networks of --network, the options that
# --all takes, and --recpwd: the password it asks for, the hash it writes, which the mkpasswd of
# BusyBox in the initrd must accept, and the rebuild of the initrds.

import argparse
import importlib.machinery
import importlib.util
import ipaddress
import contextlib
import io
import os
import pwd
import shutil
import subprocess
import tempfile
import unittest

HD_HARDEN = os.path.join(os.path.dirname(__file__), '..', 'hd-harden')


def load_hd_harden():
    # hd-harden has no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader('hd_harden', HD_HARDEN)
    spec = importlib.util.spec_from_loader('hd_harden', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


harden = load_hd_harden()
SSH_NAMES = harden.SSH[2]
DEFAULTS = {'listen': '0.0.0.0', 'port': 80, 'stale_minutes': 45}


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


class TestLoadedModules(unittest.TestCase):
    def test_loaded(self):
        proc_modules = ("sctp 507904 2 - Live 0x0000000000000000\n"
                        "zfs 6602752 6 - Live 0x0000000000000000 (POE)\n"
                        "hfs 77824 0 - Live 0x0000000000000000\n")
        self.assertEqual(harden.loaded_modules(proc_modules), ['sctp', 'hfs'])

    def test_none_loaded(self):
        self.assertEqual(harden.loaded_modules("zfs 6602752 6 - Live 0x0\n"), [])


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
                         [harden.SSH, ('dashboard', 80, ('80', '80/tcp', 'http'))])

    def test_dashboard_port_of_config(self):
        config = {'hd-dashboard': {'port': 8080}, 'hd-network': {}}
        self.assertEqual(harden.dashboard_port(config, DEFAULTS), 8080)

    def test_config_without_dashboard(self):
        self.assertEqual(harden.dashboard_port({'hd-dashboard': None}, DEFAULTS), 80)

    def test_wrong_port(self):
        for port in (0, 70000, '80', True, None):
            self.assertIsNone(harden.dashboard_port({'hd-dashboard': {'port': port}}, DEFAULTS))

    def test_dashboard_on_ssh_port(self):
        self.assertEqual(harden.services({'hd-dashboard': {'port': 22}}, DEFAULTS), [harden.SSH])

    def test_port_without_service(self):
        self.assertEqual(harden.service_names(48213), ('48213', '48213/tcp'))


class TestOpenServices(unittest.TestCase):
    FOUND = [harden.SSH, ('dashboard', 80, ('80', '80/tcp', 'http'))]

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
        ask = answers('right horse', 'right horse')
        run = self.recpwd(ask)
        self.assertEqual(len(ask.prompts), 2)
        content = self.read()
        self.assertTrue(content.startswith('$y$'))
        self.assertTrue(content.endswith('\n'))
        self.assertEqual(content.count('\n'), 1)
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        self.assertEqual(run.commands, [['update-initramfs', '-u', '-k', 'all']])

    def test_replaces_the_password(self):
        self.recpwd(answers('first one', 'first one'))
        first = self.read()
        self.recpwd(answers('second one', 'second one'))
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

    def test_passwords_differ(self):
        self.recpwd(answers('first one', 'first one'))
        first = self.read()
        run = Runs()
        with self.assertRaises(SystemExit):
            self.recpwd(answers('second one', 'second oen'), run)
        self.assertEqual(self.read(), first)
        self.assertEqual(run.commands, [])

    def test_update_initramfs_fails(self):
        with self.assertRaises(SystemExit) as stop:
            self.recpwd(answers('right horse', 'right horse'), Runs(1))
        self.assertEqual(stop.exception.code, 1)
        self.assertTrue(self.read().startswith('$y$'))

    def test_state(self):
        self.assertEqual(harden.recpwd_state(self.path)[0], 'off')
        self.recpwd(answers('right horse', 'right horse'))
        self.assertEqual(harden.recpwd_state(self.path), ('on', self.path))

    def test_salt_is_new_each_time(self):
        self.assertNotEqual(harden.yescrypt('same'), harden.yescrypt('same'))

    @unittest.skipUnless(shutil.which('busybox'), 'needs busybox')
    def test_busybox_accepts_the_hash(self):
        # The check in the initrd hashes the password with the hash as salt, with the mkpasswd of
        # BusyBox, and compares.
        for password in ('right horse', ' spaces around ', 'quote\'s and \\', 'été'):
            hashed = harden.yescrypt(password)
            for typed, same in ((password, True), (password + 'x', False)):
                result = subprocess.run(['busybox', 'mkpasswd', '-P', '0', '-S', hashed],
                                        input=(typed + '\n').encode(), capture_output=True,
                                        check=True)
                self.assertEqual(result.stdout.decode().strip() == hashed, same, typed)


if __name__ == '__main__':
    unittest.main()
