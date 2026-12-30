# Tests for hd-issue, which writes the login banner, on the parts that find the suite, that of the
# HyprDebian packages, or else the first one of Debian, and the fingerprint of the Ed25519 host
# key, which must be the one of ssh-keygen -l, and the banner with both.

import importlib.machinery
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, '..', 'lib'))
HD_ISSUE = os.path.join(HERE, '..', 'hd-issue')


def load_hd_issue():
    # hd-issue has no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader('hd_issue', HD_ISSUE)
    spec = importlib.util.spec_from_loader('hd_issue', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


issue = load_hd_issue()

HYPRDEBIAN = """Types: deb
URIs: http://repo.example/
Suites: trixie
Components: main
"""

DEBIAN = """Types: deb
URIs: http://deb.debian.org/debian/
Suites: unstable
Components: main contrib non-free non-free-firmware

Types: deb
URIs: http://security.debian.org/debian-security/
Suites: unstable-security
Components: main
"""


class TestSuite(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.sources = os.path.join(self.dir.name, 'hyprdebian.sources')
        self.debian_sources = os.path.join(self.dir.name, 'debian.sources')
        self.saved = (issue.SOURCES, issue.DEBIAN_SOURCES)
        issue.SOURCES = self.sources
        issue.DEBIAN_SOURCES = self.debian_sources

    def tearDown(self):
        issue.SOURCES, issue.DEBIAN_SOURCES = self.saved
        self.dir.cleanup()

    def write(self, path, text):
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)

    def test_hyprdebian_source(self):
        self.write(self.sources, HYPRDEBIAN)
        self.write(self.debian_sources, DEBIAN)
        self.assertEqual(issue.suite(), 'trixie')

    def test_debian_source(self):
        self.write(self.debian_sources, DEBIAN)
        self.assertEqual(issue.suite(), 'unstable')

    def test_hyprdebian_source_without_suites(self):
        self.write(self.sources, "Types: deb\n")
        self.write(self.debian_sources, DEBIAN)
        self.assertEqual(issue.suite(), 'unstable')

    def test_no_source(self):
        self.assertEqual(issue.suite(), 'unknown')


@unittest.skipUnless(shutil.which('ssh-keygen'), 'needs ssh-keygen')
class TestFingerprint(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def key(self, key_type='ed25519'):
        path = os.path.join(self.dir.name, f'ssh_host_{key_type}_key')
        subprocess.run(['ssh-keygen', '-q', '-t', key_type, '-N', '', '-C', 'root@host', '-f', path],
                       check=True)
        return path + '.pub'

    def test_same_as_ssh_keygen(self):
        for _ in range(5):
            path = self.key()
            listed = subprocess.run(['ssh-keygen', '-lf', path], capture_output=True, text=True,
                                    check=True).stdout.split()
            value = issue.fingerprint(path)
            self.assertEqual(value, listed[1])
            self.assertRegex(value, r'^SHA256:[A-Za-z0-9+/]{43}$')
            os.remove(path)
            os.remove(path[:-len('.pub')])

    def test_other_key_type(self):
        self.assertIsNone(issue.fingerprint(self.key('ecdsa')))

    def test_no_key(self):
        path = os.path.join(self.dir.name, 'missing.pub')
        self.assertIsNone(issue.fingerprint(path))
        for text in ('', 'ssh-ed25519\n', 'ssh-ed25519 not*base64\n',
                     'ssh-ed25519 AAAAB3NzaC1yc2EAAAADAQAB\n'):
            with open(path, 'w') as f:
                f.write(text)
            self.assertIsNone(issue.fingerprint(path), text)


class TestBanner(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        saved = (issue.HOST_KEY, issue.VERSION, issue.SOURCES, issue.DEBIAN_SOURCES)
        self.addCleanup(self.restore, saved)
        issue.VERSION = issue.SOURCES = issue.DEBIAN_SOURCES = os.path.join(self.dir.name, 'missing')
        issue.HOST_KEY = os.path.join(self.dir.name, 'ssh_host_ed25519_key.pub')

    def restore(self, saved):
        issue.HOST_KEY, issue.VERSION, issue.SOURCES, issue.DEBIAN_SOURCES = saved

    @unittest.skipUnless(shutil.which('ssh-keygen'), 'needs ssh-keygen')
    def test_host_key_line(self):
        subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', issue.HOST_KEY[:-len('.pub')]],
                       check=True)
        lines = issue.banner().split('\n')
        self.assertTrue(lines[0].endswith('HyprDebian\\e{reset} unknown · unknown · \\l'))
        self.assertRegex(lines[1], r'^Host key SHA256:[A-Za-z0-9+/]{43} \(ED25519\)$')
        self.assertEqual(lines[1].split()[2], issue.fingerprint())
        self.assertEqual(lines[2:], ['', ''])

    def test_no_host_key(self):
        self.assertEqual(issue.banner().split('\n')[1], 'Host key unknown (ED25519)')


if __name__ == '__main__':
    unittest.main()
