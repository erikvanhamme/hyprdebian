# Tests for hd-link-repo, which links the system to a HyprDebian repository of its estate. Without
# the anchors of an estate: what it shows, and that it refuses every switch and changes no file
# (ENR-11). In an estate: the switch between repo and repo-dev of the domain without a URL, the apt
# settings that trust only the estate root for both, and the files put back after a failed check.
# apt-get does not run: the commands are recorded and answered.

import contextlib
import importlib.machinery
import importlib.util
import io
import os
import sys
import tempfile
import unittest

from unittest import mock

import jinja2

sys.dont_write_bytecode = True

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, '..', 'lib'))
HD_LINK_REPO = os.path.join(HERE, '..', 'hd-link-repo')
HD_ISSUE = os.path.join(HERE, '..', 'hd-issue')
TEMPLATES = os.path.join(HERE, '..', 'templates')


def load(name, path):
    # The commands have no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def load_hd_issue():
    return load('hd_issue', HD_ISSUE)


link = load('hd_link_repo', HD_LINK_REPO)

OLD_KEY = b'old key'
OLD_SOURCES = ("Types: deb\nURIs: http://old.example/\nSuites: trixie\nComponents: main\n"
               "Signed-By: /usr/share/keyrings/hd-archive-keyring.pgp\n")


DEBIAN_SOURCES = ("Types: deb\nURIs: http://deb.debian.org/debian/\nSuites: unstable\n"
                  "Components: main\n\nTypes: deb\nURIs: http://security.debian.org/debian-security/\n"
                  "Suites: unstable-security\nComponents: main\n")


class Result:
    def __init__(self, returncode):
        self.returncode = returncode


class LinkRepoCase(unittest.TestCase):
    """The fakes and the files of a run of hd-link-repo, in a temporary folder."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.sources = os.path.join(self.dir.name, 'hyprdebian.sources')
        self.debian_sources = os.path.join(self.dir.name, 'debian.sources')
        self.keyring = os.path.join(self.dir.name, 'keyrings', 'hd-archive-keyring.pgp')
        self.dev_keyring = os.path.join(self.dir.name, 'keyrings', 'hd-dev-archive-keyring.pgp')
        self.commands = []
        # What the check of apt-get does.
        self.check_ok = True
        self.euid = 0
        self.anchors = os.path.join(self.dir.name, 'ca')
        self.config = os.path.join(self.dir.name, 'config.json')
        self.apt_conf = os.path.join(self.dir.name, 'apt.conf.d', '60hyprdebian-estate')
        for name, value in [('SOURCES', self.sources), ('DEBIAN_SOURCES', self.debian_sources),
                            ('KEYRING', self.keyring),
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
        if command[:2] == ['apt-get', 'update'] and '--error-on=any' in command:
            return Result(0 if self.check_ok else 100)
        return Result(0)

    def run_link(self, *args):
        """Runs hd-link-repo with the arguments; returns the exit code and stderr."""
        code, _, stderr = self.run_link_output(*args)
        return code, stderr

    def run_link_output(self, *args):
        """Runs hd-link-repo with the arguments; returns the exit code, stdout and stderr."""
        stdout = io.StringIO()
        stderr = io.StringIO()
        code = 0
        with mock.patch.object(sys, 'argv', ['hd-link-repo', *args]), \
                mock.patch.object(link.os, 'geteuid', return_value=self.euid), \
                mock.patch.object(link.subprocess, 'run', side_effect=self.fake_run), \
                contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            try:
                link.main()
            except SystemExit as exit:
                code = exit.code
        return code, stdout.getvalue(), stderr.getvalue()

    def write_debian_sources(self):
        with open(self.debian_sources, 'w', encoding='utf-8') as f:
            f.write(DEBIAN_SOURCES)

    def read_keyring(self):
        with open(self.keyring, 'rb') as f:
            return f.read()

    def read_sources(self):
        with open(self.sources, encoding='utf-8') as f:
            return f.read()


class TestLinkRepoWithoutAnchors(LinkRepoCase):
    """A system without the anchors of an estate, as a standalone system: hd-link-repo shows the
    source and switches nothing (ENR-11)."""

    def test_every_switch_is_refused_and_changes_nothing(self):
        for args in [('http://repo.example/',), ('--suite', 'unstable'), ('--dev',),
                     ('--no-dev',), ('http://repo.example/', '--suite', 'unstable')]:
            with self.subTest(args=args):
                self.given()
                code, stderr = self.run_link(*args)
                self.assertEqual(code, 1)
                self.assertIn(f'There is no estate root in {self.anchors}: the system is not in '
                              'an estate, and hd-link-repo switches only between the '
                              'repositories of an estate.', stderr)
                self.assertEqual(self.commands, [])
                self.assertEqual(self.read_sources(), OLD_SOURCES)
                self.assertEqual(self.read_keyring(), OLD_KEY)
                self.assertFalse(os.path.exists(self.apt_conf))

    def test_refusal_without_a_source(self):
        self.given(sources=None, key=None)
        code, stderr = self.run_link('--suite', 'trixie')
        self.assertEqual(code, 1)
        self.assertIn('no estate root', stderr)
        self.assertFalse(os.path.exists(self.sources))
        self.assertFalse(os.path.exists(self.keyring))

    def test_refusal_comes_before_the_root_check(self):
        self.given()
        self.euid = 1000
        code, stderr = self.run_link('--dev')
        self.assertEqual(code, 1)
        self.assertIn('no estate root', stderr)

    def test_shows_the_source(self):
        self.given()
        self.write_debian_sources()
        self.euid = 1000
        code, stdout, _ = self.run_link_output()
        self.assertEqual(code, 0)
        self.assertEqual(stdout, 'Repository: http://old.example/\nSuite:      trixie\n')
        self.assertEqual(self.commands, [])

    def test_shows_none_without_a_hyprdebian_source(self):
        self.write_debian_sources()
        code, stdout, _ = self.run_link_output()
        self.assertEqual(code, 0)
        self.assertEqual(stdout, 'Repository: none\nSuite:      unstable\n')

    def test_shows_the_suite_of_hd_issue(self):
        # A source without URIs is no repository; the suite is the one hd-issue shows.
        self.given(sources="Types: deb\n", key=None)
        self.write_debian_sources()
        issue = load_hd_issue()
        code, stdout, _ = self.run_link_output()
        self.assertEqual(code, 0)
        with mock.patch.object(issue, 'SOURCES', self.sources), \
                mock.patch.object(issue, 'DEBIAN_SOURCES', self.debian_sources):
            self.assertEqual(stdout, f'Repository: none\nSuite:      {issue.suite()}\n')

    def test_shows_unknown_without_any_source(self):
        code, stdout, _ = self.run_link_output()
        self.assertEqual(code, 0)
        self.assertEqual(stdout, 'Repository: none\nSuite:      unknown\n')


ESTATE_SOURCES = ("Types: deb\nURIs: https://repo.hdtest.internal/\nSuites: unstable\n"
                  "Components: main\nSigned-By: /usr/share/keyrings/hd-archive-keyring.pgp\n")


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

    def test_dev_switches_to_repo_dev(self):
        self.given_estate()
        code, _ = self.run_link('--dev')
        self.assertEqual(code, 0)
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

    def test_shows_without_root(self):
        self.given_estate()
        self.euid = 1000
        code, stdout, _ = self.run_link_output()
        self.assertEqual(code, 0)
        self.assertEqual(stdout,
                         'Repository: https://repo.hdtest.internal/\nSuite:      unstable\n')

    def test_not_root_stops(self):
        self.given_estate()
        self.euid = 1000
        self.assertEqual(self.run_link('--dev')[0], 1)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.read_sources(), ESTATE_SOURCES)


if __name__ == '__main__':
    unittest.main()
