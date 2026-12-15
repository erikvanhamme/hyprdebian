# Tests for hd-repo: the signature of the checksums of the live ISO that hd-repo-update makes
# (TLS-8), checked with sqv as a download checks it; the nginx site, on 443 alone with TLS 1.3
# alone and without client certificates (TLS-1, TLS-2, REV-9); and the order of the steps of
# update-repo.py, which has hd-repo-update sign the checksums after the upload of the ISO.
#
# hd-repo-update runs as the user of the test on a copy of it whose paths lie in a temporary folder,
# with a signing key made there; it needs gpg, sqv and apt-ftparchive (apt-utils).

import getpass
import importlib.machinery
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGE = os.path.join(HERE, '..')
HD_REPO_UPDATE = os.path.join(PACKAGE, 'hd-repo-update')
SITE = os.path.join(PACKAGE, 'deb', 'etc', 'nginx', 'sites-available', 'hd-repo')
UPDATE_REPO = os.path.join(PACKAGE, '..', '..', 'update-repo', 'update-repo.py')

TOOLS = ['gpg', 'sqv', 'apt-ftparchive', 'flock', 'findmnt']


def gpg(home, *args):
    return subprocess.run(['gpg', '--homedir', home, '--batch', '--yes', *args],
                          check=True, capture_output=True)


@unittest.skipUnless(all(shutil.which(tool) for tool in TOOLS), f"needs {', '.join(TOOLS)}")
class TestIsoSignature(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix='hd-repo-test-')
        cls.gnupg = os.path.join(cls.dir, 'gnupg')
        os.makedirs(cls.gnupg, mode=0o700)
        gpg(cls.gnupg, '--passphrase', '', '--quick-gen-key',
            'HyprDebian Repository <hd-repo@test>', 'ed25519', 'sign', 'never')
        # The copy of hd-repo-update, with its paths in the temporary folder.
        paths = {
            'REPO_USER': getpass.getuser(),
            'REPO_DIR': os.path.join(cls.dir, 'srv'),
            'INBOX_DIR': os.path.join(cls.dir, 'inbox'),
            'LOCK_FILE': os.path.join(cls.dir, 'update.lock'),
            'GNUPGHOME': cls.gnupg,
            'KEY_FILE': os.path.join(cls.dir, 'hyprdebian-archive-keyring.pgp'),
        }
        with open(HD_REPO_UPDATE) as f:
            script = f.read()
        for name, value in paths.items():
            script, count = re.subn(rf'^{name}=.*$', f'{name}="{value}"', script, count=1, flags=re.M)
            assert count == 1, name
        cls.script = os.path.join(cls.dir, 'hd-repo-update')
        with open(cls.script, 'w') as f:
            f.write(script)
        os.chmod(cls.script, 0o755)
        cls.iso = os.path.join(paths['REPO_DIR'], 'iso')
        cls.keyring = paths['KEY_FILE']
        os.makedirs(cls.iso)

    @classmethod
    def tearDownClass(cls):
        subprocess.run(['gpgconf', '--homedir', cls.gnupg, '--kill', 'gpg-agent'], capture_output=True)
        shutil.rmtree(cls.dir, ignore_errors=True)

    def sign(self):
        result = subprocess.run([self.script, '--sign-only'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def write_sums(self, text):
        with open(os.path.join(self.iso, 'SHA256SUMS'), 'w') as f:
            f.write(text)

    def sqv(self):
        """The check of docs/Livecd/Overview.md: True when the signature is good."""
        return subprocess.run(['sqv', '--keyring', self.keyring,
                               '--signature-file', os.path.join(self.iso, 'SHA256SUMS.gpg'),
                               os.path.join(self.iso, 'SHA256SUMS')],
                              capture_output=True).returncode == 0

    def test_sums_are_signed_and_checked_with_sqv(self):
        self.write_sums('0' * 64 + '  hyprdebian-live-amd64.iso\n')
        self.sign()
        self.assertTrue(self.sqv())
        self.assertEqual(os.stat(os.path.join(self.iso, 'SHA256SUMS.gpg')).st_mode & 0o777, 0o644)

    def test_changed_sums_fail(self):
        self.write_sums('1' * 64 + '  hyprdebian-live-amd64.iso\n')
        self.sign()
        self.write_sums('2' * 64 + '  hyprdebian-live-amd64.iso\n')
        self.assertFalse(self.sqv())
        # The next run signs the new checksums.
        self.sign()
        self.assertTrue(self.sqv())

    def test_signature_goes_with_the_sums(self):
        self.write_sums('3' * 64 + '  hyprdebian-live-amd64.iso\n')
        self.sign()
        os.remove(os.path.join(self.iso, 'SHA256SUMS'))
        self.sign()
        self.assertFalse(os.path.exists(os.path.join(self.iso, 'SHA256SUMS.gpg')))


class TestSite(unittest.TestCase):

    def setUp(self):
        with open(SITE) as f:
            self.directives = [line.split('#', 1)[0].strip() for line in f]
        self.directives = [line for line in self.directives if line]

    def test_listens_on_443_alone(self):
        listens = [line for line in self.directives if line.startswith('listen ')]
        self.assertEqual(listens, ['listen 443 ssl default_server;', 'listen [::]:443 ssl default_server;'])

    def test_tls_13_alone_with_the_server_certificate(self):
        self.assertIn('ssl_protocols TLSv1.3;', self.directives)
        self.assertIn('ssl_certificate /etc/hyprdebian/ca/server/certificate.pem;', self.directives)
        self.assertIn('ssl_certificate_key /etc/hyprdebian/ca/server/key.pem;', self.directives)

    def test_no_client_certificates_and_no_redirect(self):
        for line in self.directives:
            self.assertFalse(line.startswith(('ssl_verify_client', 'ssl_client_certificate', 'ssl_crl', 'return')),
                             line)


def load_update_repo():
    loader = importlib.machinery.SourceFileLoader('update_repo', UPDATE_REPO)
    spec = importlib.util.spec_from_loader('update_repo', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class TestUpdateRepo(unittest.TestCase):

    def setUp(self):
        self.update_repo = load_update_repo()

    def test_iso_before_signing(self):
        steps = self.update_repo.commands('repo', {'unstable': ['a.deb']}, 'live.iso', 'f' * 64)
        self.assertEqual(steps[-1], ['ssh', 'repo@repo', 'hd-repo-update', 'unstable'])
        self.assertTrue(any('SHA256SUMS' in ' '.join(step) for step in steps[:-1]))

    def test_iso_alone_signs(self):
        steps = self.update_repo.commands('repo', {}, 'live.iso', 'f' * 64)
        self.assertEqual(steps[-1], ['ssh', 'repo@repo', 'hd-repo-update', '--sign-only'])

    def test_packages_alone(self):
        steps = self.update_repo.commands('repo', {'trixie': ['a.deb']})
        self.assertEqual(steps[-1], ['ssh', 'repo@repo', 'hd-repo-update', 'trixie'])
        self.assertEqual(len(steps), 2)


if __name__ == '__main__':
    unittest.main()
