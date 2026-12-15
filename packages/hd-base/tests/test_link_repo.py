# Tests for hd-link-repo, which links the system to a HyprDebian repository. Without the anchors of
# an estate: when it copies the repository key with scp and as whom, when it keeps the key, when it
# stops, and that it puts the old key and source back when apt cannot use the new source. In an
# estate: the switch between repo and repo-dev of the domain without a URL or scp, the apt settings
# that trust only the estate root for both, and the files put back after a failed check. scp and
# apt-get do not run: the commands are recorded and answered.

import contextlib
import importlib.machinery
import importlib.util
import io
import os
import pwd
import sys
import tempfile
import unittest

from unittest import mock

import jinja2

sys.dont_write_bytecode = True

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, '..', 'lib'))
HD_LINK_REPO = os.path.join(HERE, '..', 'hd-link-repo')
TEMPLATES = os.path.join(HERE, '..', 'templates')


def load_hd_link_repo():
    # hd-link-repo has no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader('hd_link_repo', HD_LINK_REPO)
    spec = importlib.util.spec_from_loader('hd_link_repo', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


link = load_hd_link_repo()

OLD_KEY = b'old key'
NEW_KEY = b'new key'
OLD_SOURCES = ("Types: deb\nURIs: http://old.example/\nSuites: trixie\nComponents: main\n"
               "Signed-By: /usr/share/keyrings/hyprdebian-archive-keyring.pgp\n")


class Result:
    def __init__(self, returncode):
        self.returncode = returncode


class LinkRepoCase(unittest.TestCase):
    """The fakes and the files of a run of hd-link-repo, in a temporary folder."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.sources = os.path.join(self.dir.name, 'hyprdebian.sources')
        self.keyring = os.path.join(self.dir.name, 'keyrings', 'hyprdebian-archive-keyring.pgp')
        self.dev_keyring = os.path.join(self.dir.name, 'keyrings', 'hyprdebian-dev-archive-keyring.pgp')
        self.commands = []
        # What the fakes of scp and the check of apt-get do.
        self.scp_ok = True
        self.check_ok = True
        self.env = {'SUDO_USER': 'alice'}
        self.euid = 0
        self.anchors = os.path.join(self.dir.name, 'ca')
        self.config = os.path.join(self.dir.name, 'config.json')
        self.apt_conf = os.path.join(self.dir.name, 'apt.conf.d', '60hyprdebian-estate')
        for name, value in [('SOURCES', self.sources), ('KEYRING', self.keyring),
                            ('DEV_KEYRING', self.dev_keyring),
                            ('ANCHORS_DIR', self.anchors), ('CONFIG_FILE', self.config),
                            ('APT_CONF', self.apt_conf)]:
            patcher = mock.patch.object(link, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(link.TEMPLATES, 'loader', jinja2.FileSystemLoader(TEMPLATES))
        patcher.start()
        self.addCleanup(patcher.stop)

    def given(self, sources=OLD_SOURCES, key=OLD_KEY):
        if sources is not None:
            with open(self.sources, 'w', encoding='utf-8') as f:
                f.write(sources)
        if key is not None:
            os.makedirs(os.path.dirname(self.keyring), exist_ok=True)
            with open(self.keyring, 'wb') as f:
                f.write(key)

    def fake_run(self, command, check=False):
        self.commands.append(command)
        if command[0] == 'runuser':
            if not self.scp_ok:
                return Result(1)
            with open(command[-1], 'wb') as f:
                f.write(NEW_KEY)
            return Result(0)
        if command[:2] == ['apt-get', 'update'] and '--error-on=any' in command:
            return Result(0 if self.check_ok else 100)
        return Result(0)

    def run_link(self, *args):
        """Runs hd-link-repo with the arguments; returns the exit code and stderr."""
        me = pwd.getpwuid(os.getuid())
        alice = pwd.struct_passwd(('alice', 'x', me.pw_uid, me.pw_gid, '', '/home/alice', ''))
        stderr = io.StringIO()
        code = 0
        with mock.patch.object(sys, 'argv', ['hd-link-repo', *args]), \
                mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch.object(link.os, 'geteuid', return_value=self.euid), \
                mock.patch.object(link.pwd, 'getpwnam', return_value=alice), \
                mock.patch.object(link.subprocess, 'run', side_effect=self.fake_run), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(stderr):
            try:
                link.main()
            except SystemExit as exit:
                code = exit.code
        return code, stderr.getvalue()

    def scp_commands(self):
        return [command for command in self.commands if command[0] == 'runuser']

    def read_keyring(self):
        with open(self.keyring, 'rb') as f:
            return f.read()

    def read_sources(self):
        with open(self.sources, encoding='utf-8') as f:
            return f.read()


class TestLinkRepo(LinkRepoCase):
    """A system without the anchors of an estate, as in 1.x (ENR-11)."""

    def test_url_copies_key_with_scp_as_sudo_user(self):
        self.given()
        code, _ = self.run_link('http://repo.example/', '--suite', 'unstable')
        self.assertEqual(code, 0)
        [scp] = self.scp_commands()
        self.assertEqual(scp[:6], ['runuser', '-u', 'alice', '--', 'scp',
                                   'alice@repo.example:/var/lib/hd-repo/'
                                   'hyprdebian-archive-keyring.pgp'])
        self.assertEqual(len(scp), 7)
        self.assertEqual(self.read_keyring(), NEW_KEY)
        self.assertEqual(os.stat(self.keyring).st_mode & 0o777, 0o644)
        self.assertIn('URIs: http://repo.example/\n', self.read_sources())
        self.assertIn('Suites: unstable\n', self.read_sources())

    def test_url_of_current_repository_copies_key_again(self):
        self.given()
        code, _ = self.run_link('http://old.example')
        self.assertEqual(code, 0)
        self.assertEqual(len(self.scp_commands()), 1)
        self.assertEqual(self.read_keyring(), NEW_KEY)
        self.assertIn('Suites: trixie\n', self.read_sources())

    def test_url_with_port_and_ipv6_host(self):
        self.given()
        self.assertEqual(self.run_link('http://repo.example:8080/hd/')[0], 0)
        self.assertEqual(self.scp_commands()[-1][5],
                         'alice@repo.example:/var/lib/hd-repo/hyprdebian-archive-keyring.pgp')
        self.assertEqual(self.run_link('http://[fd00::1]/')[0], 0)
        self.assertEqual(self.scp_commands()[-1][5],
                         'alice@[fd00::1]:/var/lib/hd-repo/hyprdebian-archive-keyring.pgp')

    def test_url_with_user_or_option_host_is_refused(self):
        self.given()
        for url in ['http://bob@repo.example/', 'http://-oProxyCommand=x/', 'ftp://repo/']:
            code, _ = self.run_link(url)
            self.assertEqual(code, 1, url)
        self.assertEqual(self.commands, [])

    def test_suite_only_keeps_key(self):
        self.given()
        code, _ = self.run_link('--suite', 'unstable')
        self.assertEqual(code, 0)
        self.assertEqual(self.scp_commands(), [])
        self.assertEqual(self.read_keyring(), OLD_KEY)
        self.assertIn('URIs: http://old.example/\n', self.read_sources())
        self.assertIn('Suites: unstable\n', self.read_sources())

    def test_suite_only_needs_no_sudo(self):
        self.given()
        self.env = {}
        self.assertEqual(self.run_link('--suite', 'unstable')[0], 0)

    def test_suite_only_without_key_fails(self):
        self.given(key=None)
        code, stderr = self.run_link('--suite', 'unstable')
        self.assertEqual(code, 1)
        self.assertIn('give the URL', stderr)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.read_sources(), OLD_SOURCES)
        self.assertFalse(os.path.exists(self.keyring))

    def test_root_without_sudo_stops(self):
        self.given()
        for env in [{}, {'SUDO_USER': 'root'}]:
            self.env = env
            code, stderr = self.run_link('http://repo.example/')
            self.assertEqual(code, 1)
            self.assertIn('with sudo', stderr)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.read_keyring(), OLD_KEY)
        self.assertEqual(self.read_sources(), OLD_SOURCES)

    def test_not_root_stops(self):
        self.given()
        self.euid = 1000
        self.assertEqual(self.run_link('http://repo.example/')[0], 1)
        self.assertEqual(self.commands, [])

    def test_failed_scp_changes_nothing(self):
        self.given()
        self.scp_ok = False
        code, stderr = self.run_link('http://repo.example/', '--suite', 'unstable')
        self.assertEqual(code, 1)
        self.assertIn('nothing changed', stderr)
        self.assertEqual(len(self.commands), 1)
        self.assertEqual(self.read_keyring(), OLD_KEY)
        self.assertEqual(self.read_sources(), OLD_SOURCES)

    def test_failed_check_puts_old_key_and_source_back(self):
        self.given()
        self.check_ok = False
        code, stderr = self.run_link('http://repo.example/', '--suite', 'unstable')
        self.assertEqual(code, 1)
        self.assertIn('the old source is back', stderr)
        self.assertEqual(self.read_keyring(), OLD_KEY)
        self.assertEqual(self.read_sources(), OLD_SOURCES)

    def test_failed_check_removes_key_of_first_link(self):
        self.given(sources=None, key=None)
        self.check_ok = False
        code, _ = self.run_link('http://repo.example/', '--suite', 'unstable')
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(self.keyring))
        self.assertFalse(os.path.exists(self.sources))

    def test_nothing_is_downloaded_over_http(self):
        self.given()
        self.run_link('http://repo.example/')
        for command in self.commands:
            self.assertNotIn('download-file', command)
            self.assertFalse(any(arg.startswith('http') for arg in command[:5]), command)



ESTATE_SOURCES = ("Types: deb\nURIs: https://repo.hdtest.internal/\nSuites: unstable\n"
                  "Components: main\nSigned-By: /usr/share/keyrings/hyprdebian-archive-keyring.pgp\n")


class TestLinkRepoInEstate(LinkRepoCase):
    """A system with the estate root in its anchors: hd-link-repo switches locally (BLD-4)."""

    def given_estate(self, sources=ESTATE_SOURCES, key=OLD_KEY, domain='hdtest.internal', dev_key=b'dev key\n'):
        self.given(sources, key)
        if dev_key is not None:
            with open(self.dev_keyring, 'wb') as f:
                f.write(dev_key)
        os.makedirs(self.anchors)
        with open(os.path.join(self.anchors, 'estate-root.pem'), 'w') as f:
            f.write('root\n')
        if domain is not None:
            with open(self.config, 'w') as f:
                f.write('{"hd-network": {"domain": "%s"}}' % domain)

    def read_apt_conf(self):
        with open(self.apt_conf, encoding='utf-8') as f:
            return f.read()

    def test_dev_switches_to_repo_dev_without_scp(self):
        self.given_estate()
        self.env = {}
        code, _ = self.run_link('--dev')
        self.assertEqual(code, 0)
        self.assertEqual(self.scp_commands(), [])
        self.assertEqual(self.read_keyring(), OLD_KEY)
        self.assertIn('URIs: https://repo-dev.hdtest.internal/\n', self.read_sources())
        self.assertIn('Suites: unstable\n', self.read_sources())
        # repo-dev has a keyring of its own (BLD-3).
        self.assertIn(f'Signed-By: {self.dev_keyring}\n', self.read_sources())

    def test_no_dev_switches_back(self):
        self.given_estate(sources=ESTATE_SOURCES.replace('//repo.', '//repo-dev.'))
        self.assertEqual(self.run_link('--no-dev')[0], 0)
        self.assertIn('URIs: https://repo.hdtest.internal/\n', self.read_sources())
        self.assertIn(f'Signed-By: {self.keyring}\n', self.read_sources())

    def test_suite_keeps_repo_dev(self):
        self.given_estate(sources=ESTATE_SOURCES.replace('//repo.', '//repo-dev.'))
        self.assertEqual(self.run_link('--suite', 'trixie')[0], 0)
        self.assertIn('URIs: https://repo-dev.hdtest.internal/\n', self.read_sources())
        self.assertIn('Suites: trixie\n', self.read_sources())

    def test_suite_moves_an_old_url_to_repo(self):
        # A source of 1.x, as http://repo/, becomes https://repo.<domain>/.
        self.given_estate(sources=OLD_SOURCES)
        self.assertEqual(self.run_link('--suite', 'unstable')[0], 0)
        self.assertIn('URIs: https://repo.hdtest.internal/\n', self.read_sources())

    def test_apt_trusts_only_the_estate_root_for_both_names(self):
        self.given_estate()
        self.assertEqual(self.run_link('--dev')[0], 0)
        root = os.path.join(self.anchors, 'estate-root.pem')
        crl = os.path.join(self.anchors, 'crl.pem')
        lines = [line for line in self.read_apt_conf().splitlines() if not line.startswith('//')]
        self.assertEqual(lines, [
            f'Acquire::https::repo.hdtest.internal::CAInfo "{root}";',
            f'Acquire::https::repo.hdtest.internal::CRLFile "{crl}";',
            f'Acquire::https::repo-dev.hdtest.internal::CAInfo "{root}";',
            f'Acquire::https::repo-dev.hdtest.internal::CRLFile "{crl}";',
        ])
        self.assertEqual(os.stat(self.apt_conf).st_mode & 0o777, 0o644)

    def test_url_is_refused(self):
        self.given_estate()
        code, stderr = self.run_link('https://repo.example/')
        self.assertEqual(code, 1)
        self.assertIn('takes no URL', stderr)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.read_sources(), ESTATE_SOURCES)
        self.assertFalse(os.path.exists(self.apt_conf))

    def test_without_keyring_stops(self):
        self.given_estate(dev_key=None)
        code, stderr = self.run_link('--dev')
        self.assertEqual(code, 1)
        self.assertIn('enrolment', stderr)
        self.assertIn(self.dev_keyring, stderr)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.read_sources(), ESTATE_SOURCES)

    def test_without_domain_stops(self):
        self.given_estate(domain=None)
        code, stderr = self.run_link('--dev')
        self.assertEqual(code, 1)
        self.assertIn('domain', stderr)
        self.assertEqual(self.read_sources(), ESTATE_SOURCES)

    def test_failed_check_puts_files_back(self):
        self.given_estate()
        self.check_ok = False
        code, stderr = self.run_link('--dev')
        self.assertEqual(code, 1)
        self.assertIn('the old source is back', stderr)
        self.assertEqual(self.read_sources(), ESTATE_SOURCES)
        self.assertFalse(os.path.exists(self.apt_conf))
        self.assertEqual(self.read_keyring(), OLD_KEY)

    def test_dev_without_anchors_is_refused(self):
        self.given()
        code, stderr = self.run_link('--dev')
        self.assertEqual(code, 1)
        self.assertIn('no estate root', stderr)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.read_sources(), OLD_SOURCES)

    def test_without_anchors_writes_no_apt_settings(self):
        self.given()
        self.assertEqual(self.run_link('http://repo.example/')[0], 0)
        self.assertFalse(os.path.exists(self.apt_conf))

    def test_shows_without_root(self):
        self.given_estate()
        self.euid = 1000
        self.assertEqual(self.run_link()[0], 0)


if __name__ == '__main__':
    unittest.main()
