# Tests for the postinst of hd-base, which moves the Debian mirrors of debian.sources from http:// to
# https:// once, on an upgrade from a version before HTTPS_SINCE, and leaves every other URI and
# source alone, and that it runs hd-estate-ssh on every installation, without failing on it. The file
# is one in a temporary folder; no command runs.

import contextlib
import importlib.machinery
import importlib.util
import io
import os
import stat
import sys
import tempfile
import unittest

from unittest import mock

sys.dont_write_bytecode = True

HERE = os.path.dirname(__file__)


def load(name, path):
    # The postinst has no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


postinst = load('hd_base_postinst', os.path.join(HERE, '..', 'deb', 'postinst'))

# debian.sources as the installer wrote it before the mirrors moved to https.
HTTP_SOURCES = """# Modernized from /etc/apt/sources.list
Types: deb
URIs: http://deb.debian.org/debian/
Suites: trixie trixie-updates
Components: main  contrib non-free non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg

Types: deb
URIs: http://security.debian.org/debian-security/
Suites: trixie-security
Components: main contrib non-free non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
"""

HTTPS_SOURCES = HTTP_SOURCES.replace('http://', 'https://')


class Result:
    def __init__(self, returncode=0):
        self.returncode = returncode


class TestHttpsSources(unittest.TestCase):
    """https_sources moves the Debian mirrors to https and leaves the rest alone."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.sources = os.path.join(self.dir.name, 'debian.sources')
        patcher = mock.patch.object(postinst, 'DEBIAN_SOURCES', self.sources)
        patcher.start()
        self.addCleanup(patcher.stop)

    def given(self, text, mode=0o644):
        with open(self.sources, 'w', encoding='utf-8') as f:
            f.write(text)
        os.chmod(self.sources, mode)

    def rewrite(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            postinst.https_sources()
        with open(self.sources, encoding='utf-8') as f:
            return f.read(), out.getvalue()

    def test_installer_sources(self):
        self.given(HTTP_SOURCES)
        text, out = self.rewrite()
        self.assertEqual(text, HTTPS_SOURCES)
        self.assertIn('https', out)

    def test_unstable(self):
        self.given('Types: deb\nURIs: http://deb.debian.org/debian/\nSuites: unstable\n')
        text, _ = self.rewrite()
        self.assertEqual(text, 'Types: deb\nURIs: https://deb.debian.org/debian/\nSuites: unstable\n')

    def test_without_slash(self):
        self.given('URIs: http://deb.debian.org/debian\n')
        self.assertEqual(self.rewrite()[0], 'URIs: https://deb.debian.org/debian\n')

    def test_other_mirrors_left_alone(self):
        text = ('URIs: http://ftp.be.debian.org/debian/ http://deb.debian.org/debian/ '
                'http://deb.debian.org.example/debian/\n'
                '# URIs: http://deb.debian.org/debian/\n'
                'X-Note: http://deb.debian.org/debian/\n')
        self.given(text)
        self.assertEqual(self.rewrite()[0],
                         'URIs: http://ftp.be.debian.org/debian/ https://deb.debian.org/debian/ '
                         'http://deb.debian.org.example/debian/\n'
                         '# URIs: http://deb.debian.org/debian/\n'
                         'X-Note: http://deb.debian.org/debian/\n')

    def test_already_https_untouched(self):
        self.given(HTTPS_SOURCES)
        before = os.stat(self.sources).st_ino
        text, out = self.rewrite()
        self.assertEqual(text, HTTPS_SOURCES)
        self.assertEqual(out, '')
        self.assertEqual(os.stat(self.sources).st_ino, before)

    def test_keeps_mode(self):
        self.given(HTTP_SOURCES, 0o640)
        self.rewrite()
        self.assertEqual(stat.S_IMODE(os.stat(self.sources).st_mode), 0o640)
        self.assertEqual(os.listdir(self.dir.name), ['debian.sources'])

    def test_missing_file(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            postinst.https_sources()
        self.assertEqual(out.getvalue(), '')
        self.assertFalse(os.path.exists(self.sources))


class TestHttpsSourcesOnce(unittest.TestCase):
    """main moves the sources on an upgrade from a version before HTTPS_SINCE only."""

    estate_ssh_code = 0

    def configure(self, previous):
        steps = ['mask_units', 'empty_motd', 'unmask_units', 'rename_sources', 'remove_excluded',
                 'fix_modes', 'link_resolv_conf', 'divert', 'enable_units', 'fill_domain',
                 'https_sources', 'mask_sysupdate', 'remove_old_keys_dir']
        mocks = {}
        with contextlib.ExitStack() as stack:
            for step in steps:
                mocks[step] = stack.enter_context(mock.patch.object(postinst, step))
            stack.enter_context(mock.patch.object(postinst.subprocess, 'run', self.fake_run))
            self.out = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            argv = ['postinst', 'configure'] + ([previous] if previous else [])
            stack.enter_context(mock.patch.object(sys, 'argv', argv))
            postinst.main()
        self.mocks = mocks
        return mocks['https_sources'].called

    def fake_run(self, command, **kwargs):
        self.commands.append(command)
        if command == [postinst.ESTATE_SSH]:
            return Result(self.estate_ssh_code)
        if command[:2] == ['dpkg', '--compare-versions']:
            older = tuple(map(int, command[2].split('.'))) < tuple(map(int, command[4].split('.')))
            return Result(0 if older else 1)
        return Result()

    def test_upgrade_from_before(self):
        self.assertTrue(self.configure('1.145'))

    def test_upgrade_from_since(self):
        self.assertFalse(self.configure(postinst.HTTPS_SINCE))

    def setUp(self):
        self.commands = []

    def test_first_installation(self):
        self.assertFalse(self.configure(''))

    def test_the_ssh_config_of_the_estate_on_every_installation(self):
        for previous in ('', '2.8', postinst.HTTPS_SINCE):
            self.commands = []
            self.configure(previous)
            self.assertIn([postinst.ESTATE_SSH], self.commands, previous)

    def test_the_old_folder_of_the_pool_keys_on_every_installation(self):
        for previous in ('', '2.39', '2.40'):
            self.configure(previous)
            self.assertTrue(self.mocks['remove_old_keys_dir'].called, previous)

    def test_a_failure_of_hd_estate_ssh_does_not_fail_the_installation(self):
        self.estate_ssh_code = 1
        self.configure('2.8')
        self.assertIn('hd-estate-ssh failed', self.out.getvalue())


if __name__ == '__main__':
    unittest.main()
