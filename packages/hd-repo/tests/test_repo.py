# Tests for hd-repo: the update that the signing user runs (BLD-1), with subkeys from a test vault
# of hd-ca: which subkey signs, the indices and the signature of the checksums of the live ISO
# (TLS-8) checked with sqv against the keyring of the repository as apt and a download check them,
# packages taken from the inboxes and files there that are not packages refused, and a request
# over the socket; the client hd-repo-update; the checks of hd-repo-key import and its choice of
# the subkey; the package hd-archive-keyring that import takes from the export and holds, which
# every update adds to the pools and an inbox may not bring; the units; the nginx site, on 443 alone with TLS 1.3 alone and without client
# certificates (TLS-1, TLS-2, REV-9). The uploads are in test_upload.py.
#
# The update and hd-repo-key run as the user of the test on copies whose paths lie in a temporary
# folder; they need gpg, sqv, dpkg-deb and apt-ftparchive (apt-utils). The vault comes from
# ../hd-ca/lib, with the modules of ../hd-base/lib.

import configparser
import contextlib
import getpass
import gzip
import importlib.machinery
import importlib.util
import io
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGE = os.path.join(HERE, '..')
UPDATE = os.path.join(PACKAGE, 'update')
HD_REPO_UPDATE = os.path.join(PACKAGE, 'hd-repo-update')
HD_REPO_KEY = os.path.join(PACKAGE, 'hd-repo-key')
ENROL_SYSTEM = os.path.join(PACKAGE, '..', 'hd-base', 'hd-enrol-system')
SITE = os.path.join(PACKAGE, 'deb', 'etc', 'nginx', 'sites-available', 'hd-repo')
sys.path.insert(0, os.path.join(PACKAGE, '..', 'hd-base', 'lib'))
sys.path.insert(0, os.path.join(PACKAGE, '..', 'hd-ca', 'lib'))
import hd_ca_vault  # noqa: E402

TOOLS = ['gpg', 'sqv', 'dpkg-deb', 'apt-ftparchive', 'flock', 'findmnt']
DAY = 24 * 3600
END_MARK = '\0hd-repo-update exit '


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def copy_script(source, target, paths, python=False):
    """A copy of a script with the assignments of paths replaced: NAME="value" in bash, NAME =
    "value" in Python."""
    separator = ' = ' if python else '='
    with open(source) as f:
        script = f.read()
    for name, value in paths.items():
        script, count = re.subn(rf'^{name}{separator}.*$', f'{name}{separator}"{value}"', script, count=1,
                                flags=re.M)
        assert count == 1, name
    with open(target, 'w') as f:
        f.write(script)
    os.chmod(target, 0o755)
    return target


def make_deb(directory, package, version='1.0', arch='all'):
    root = os.path.join(directory, f'{package}-root')
    os.makedirs(os.path.join(root, 'DEBIAN'), exist_ok=True)
    with open(os.path.join(root, 'DEBIAN', 'control'), 'w') as f:
        f.write(f'Package: {package}\nVersion: {version}\nArchitecture: {arch}\n'
                'Maintainer: Test <test@example.org>\nDescription: test\n')
    deb = os.path.join(directory, f'{package}_{version}_{arch}.deb')
    subprocess.run(['dpkg-deb', '--root-owner-group', '--build', root, deb], check=True, capture_output=True)
    return deb


class Repository:
    """A repository in a temporary folder: a test vault with the keys of the repositories, the
    home of the signing user with the subkeys of repo from the export of the vault, and copies of
    the update and of hd-repo-key with their paths there."""

    def __init__(self, clock=time.time):
        self.dir = tempfile.mkdtemp(prefix='hd-repo-test-')
        self.vault = hd_ca_vault.Vault(os.path.join(self.dir, 'vault'), clock=clock)
        self.vault.init('hdtest.internal')
        self.primaries = {name: primary for name, (primary, _) in self.vault.repository_init().items()}
        self.gnupg = os.path.join(self.dir, 'gnupg')
        os.makedirs(self.gnupg, mode=0o700)
        self.srv = os.path.join(self.dir, 'srv')
        self.iso = os.path.join(self.srv, 'iso')
        self.inbox = os.path.join(self.dir, 'inbox')
        for folder in (self.iso, os.path.join(self.inbox, 'trixie'), os.path.join(self.inbox, 'unstable')):
            os.makedirs(folder)
        self.keyring = os.path.join(self.dir, 'hd-archive-keyring.pgp')
        self.keyring_dir = os.path.join(self.dir, 'keyring')
        self.hd_repo_key = copy_script(HD_REPO_KEY, os.path.join(self.dir, 'hd-repo-key'), {
            'SIGN_USER': getpass.getuser(), 'GNUPGHOME': self.gnupg, 'KEYRING_DIR': self.keyring_dir,
            'ENROL_SYSTEM': os.path.abspath(ENROL_SYSTEM)}, python=True)
        self.update = copy_script(UPDATE, os.path.join(self.dir, 'update'), {
            'SIGN_USER': getpass.getuser(),
            'REPO_DIR': self.srv,
            'INBOX_DIR': self.inbox,
            'LOCK_FILE': os.path.join(self.dir, 'update.lock'),
            'GNUPGHOME': self.gnupg,
            'HD_REPO_KEY': self.hd_repo_key,
            'KEYRING_DIR': self.keyring_dir,
        })
        self.take_subkeys()

    def take_subkeys(self, name='repo'):
        """Imports the export of the vault into the home of the signing user, as hd-repo-key import
        does after its checks, and writes the keyring of the repository."""
        data, _ = self.vault.signing_archive(name)
        subprocess.run(['gpg', '--homedir', self.gnupg, '--batch', '--import'], input=data,
                       check=True, capture_output=True)
        with open(self.keyring, 'wb') as f:
            f.write(self.vault.repository_keyring(name))

    def close(self):
        subprocess.run(['gpgconf', '--homedir', self.gnupg, '--kill', 'all'], capture_output=True)
        shutil.rmtree(self.dir, ignore_errors=True)

    def run(self, *arguments, input=None):
        return subprocess.run([self.update, *arguments], input=input, capture_output=True, text=True)

    def current(self):
        result = subprocess.run([self.hd_repo_key, 'current'], capture_output=True, text=True)
        return result.stdout.strip() if result.returncode == 0 else None

    def sqv(self, signature, data, keyring=None):
        """sqv as apt and the check of the download run it. Returns the result."""
        return subprocess.run(['sqv', '--keyring', keyring or self.keyring, '--signature-file', signature, data],
                              capture_output=True, text=True)


@unittest.skipUnless(all(shutil.which(tool) for tool in TOOLS), f"needs {', '.join(TOOLS)}")
class TestUpdate(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.repo = Repository()

    @classmethod
    def tearDownClass(cls):
        cls.repo.close()

    def sign(self, *arguments):
        result = self.repo.run(*(arguments or ['--sign-only']))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def write_sums(self, text):
        with open(os.path.join(self.repo.iso, 'SHA256SUMS'), 'w') as f:
            f.write(text)

    def iso_good(self):
        """The check of docs/Livecd/Overview.md."""
        return self.repo.sqv(os.path.join(self.repo.iso, 'SHA256SUMS.gpg'),
                             os.path.join(self.repo.iso, 'SHA256SUMS')).returncode == 0

    def test_release_signed_by_the_subkey(self):
        subkey = self.repo.current()
        result = self.sign()
        self.assertIn(f'Signing with the subkey {subkey}.', result.stdout)
        dist = os.path.join(self.repo.srv, 'dists', 'sid')
        check = self.repo.sqv(os.path.join(dist, 'Release.gpg'), os.path.join(dist, 'Release'))
        self.assertEqual(check.returncode, 0, check.stderr)
        self.assertIn(self.repo.primaries['repo'], check.stdout)
        packets = subprocess.run(['gpg', '--list-packets', os.path.join(dist, 'Release.gpg')],
                                 capture_output=True, text=True).stdout
        self.assertIn(f'keyid {subkey[-16:]}', packets)
        # The keyring of the dev repository, and a keyring of 1.x, do not take it.
        dev = os.path.join(self.repo.dir, 'dev.pgp')
        with open(dev, 'wb') as f:
            f.write(self.repo.vault.repository_keyring('repo-dev'))
        self.assertNotEqual(self.repo.sqv(os.path.join(dist, 'Release.gpg'), os.path.join(dist, 'Release'),
                                          dev).returncode, 0)
        with open(os.path.join(dist, 'InRelease')) as f:
            self.assertIn('-----BEGIN PGP SIGNED MESSAGE-----', f.read())

    def test_sums_are_signed_and_checked_with_sqv(self):
        self.write_sums('0' * 64 + '  hyprdebian-live-amd64.iso\n')
        self.sign()
        self.assertTrue(self.iso_good())
        self.assertEqual(os.stat(os.path.join(self.repo.iso, 'SHA256SUMS.gpg')).st_mode & 0o777, 0o644)
        self.assertEqual([name for name in os.listdir(self.repo.iso) if name.startswith('.')], [])

    def test_changed_sums_fail(self):
        self.write_sums('1' * 64 + '  hyprdebian-live-amd64.iso\n')
        self.sign()
        self.write_sums('2' * 64 + '  hyprdebian-live-amd64.iso\n')
        self.assertFalse(self.iso_good())
        # The next run signs the new checksums.
        self.sign()
        self.assertTrue(self.iso_good())

    def test_signature_goes_with_the_sums(self):
        self.write_sums('3' * 64 + '  hyprdebian-live-amd64.iso\n')
        self.sign()
        os.remove(os.path.join(self.repo.iso, 'SHA256SUMS'))
        self.sign()
        self.assertFalse(os.path.exists(os.path.join(self.repo.iso, 'SHA256SUMS.gpg')))

    def test_packages_from_the_inbox(self):
        deb = make_deb(self.repo.dir, 'hd-test', '1.0')
        shutil.copy(deb, os.path.join(self.repo.inbox, 'unstable'))
        self.sign('unstable')
        pool = os.path.join(self.repo.srv, 'pool', 'unstable', 'main')
        self.assertEqual(os.listdir(pool), ['hd-test_1.0_all.deb'])
        self.assertEqual(os.listdir(os.path.join(self.repo.inbox, 'unstable')), [])
        with open(os.path.join(self.repo.srv, 'dists', 'sid', 'main', 'binary-amd64', 'Packages')) as f:
            self.assertIn('Package: hd-test\n', f.read())
        # A newer version replaces it; --clean empties the pools.
        shutil.copy(make_deb(self.repo.dir, 'hd-test', '1.1'), os.path.join(self.repo.inbox, 'unstable'))
        self.sign('unstable')
        self.assertEqual(os.listdir(pool), ['hd-test_1.1_all.deb'])
        self.sign('--clean')
        self.assertEqual(os.listdir(pool), [])

    def test_inbox_files_that_are_not_packages(self):
        """A symlink to a file the upload account cannot read, or a file that is not a package,
        stops the update before anything changes."""
        inbox = os.path.join(self.repo.inbox, 'trixie')
        secret = os.path.join(self.repo.dir, 'secret')
        with open(secret, 'w') as f:
            f.write('the subkey\n')
        for name, make in (('link.deb', lambda path: os.symlink(secret, path)),
                           ('text.deb', lambda path: shutil.copy(secret, path))):
            path = os.path.join(inbox, name)
            make(path)
            result = self.repo.run('trixie')
            self.assertEqual(result.returncode, 1)
            self.assertRegex(result.stderr, r'is not a (plain file|valid package)')
            self.assertFalse(os.path.exists(os.path.join(self.repo.srv, 'pool', 'trixie', 'main', name)))
            os.remove(path)

    def test_the_keyring_package_in_an_inbox_is_refused(self):
        inbox = os.path.join(self.repo.inbox, 'unstable')
        shutil.copy(make_deb(self.repo.dir, 'hd-archive-keyring', '9'), inbox)
        result = self.repo.run('unstable')
        self.assertEqual(result.returncode, 1)
        self.assertIn('is hd-archive-keyring, which only comes from the offline vault', result.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.repo.srv, 'pool', 'unstable', 'main',
                                                     'hd-archive-keyring_9_all.deb')))
        os.remove(os.path.join(inbox, 'hd-archive-keyring_9_all.deb'))

    def test_request(self):
        """The request of the socket: one line in, the output and the end mark with the status."""
        result = self.repo.run('--request', input='--sign-only\n')
        self.assertEqual(result.returncode, 0)
        self.assertTrue(result.stdout.endswith(END_MARK + '0\n'), result.stdout)
        self.assertIn('The repository is up to date.', result.stdout)
        for line, status in (('bogus\n', 1), ('--request\n', 2), ('\n', 2), ('--sign-only unstable\n', 1)):
            result = self.repo.run('--request', input=line)
            self.assertTrue(result.stdout.endswith(f'{END_MARK}{status}\n'), (line, result.stdout))

    def test_refuses_another_user(self):
        other = copy_script(UPDATE, os.path.join(self.repo.dir, 'update-other'), {'SIGN_USER': 'repo-sign-other'})
        result = subprocess.run([other, '--sign-only'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn('runs as repo-sign-other', result.stderr)


@unittest.skipUnless(all(shutil.which(tool) for tool in TOOLS), f"needs {', '.join(TOOLS)}")
class TestRollover(unittest.TestCase):
    """A new subkey from the vault: the old one signs until 30 days before it expires; a revoked
    one never signs, and the keyring with the revocation refuses what it signed."""

    def setUp(self):
        self.now = time.time()
        self.repo = Repository(clock=lambda: self.now)
        self.addCleanup(self.repo.close)

    def test_new_subkey_takes_over_30_days_before(self):
        old = self.repo.current()
        # The yearly session, 2 months before the old subkey expires.
        self.now += 300 * DAY
        new, _, _ = self.repo.vault.repository_subkey('repo')
        self.repo.take_subkeys()
        self.assertEqual(self.repo.current(), old)
        key = load('hd_repo_key', self.repo.hd_repo_key)
        result = subprocess.run(['gpg', '--homedir', self.repo.gnupg, '--batch', '--with-colons', '--fixed-list-mode',
                                 '--list-secret-keys'], capture_output=True, text=True, check=True)
        subkeys = key.parse_keys(result.stdout)[0]['subkeys']
        expires = [subkey['expires'] for subkey in subkeys if subkey['fingerprint'] == old][0]
        self.assertEqual(key.choose(subkeys, expires - 31 * DAY)['fingerprint'], old)
        self.assertEqual(key.choose(subkeys, expires - 29 * DAY)['fingerprint'], new['fingerprint'])
        self.assertEqual(key.choose(subkeys, expires + 1)['fingerprint'], new['fingerprint'])

    def test_revoked_subkey(self):
        old = self.repo.current()
        result = self.repo.run('--sign-only')
        self.assertEqual(result.returncode, 0, result.stderr)
        dist = os.path.join(self.repo.srv, 'dists', 'trixie')
        release, signature = os.path.join(dist, 'Release'), os.path.join(dist, 'Release.gpg')
        old_signature = os.path.join(self.repo.dir, 'old.gpg')
        shutil.copy(signature, old_signature)
        new, _, _ = self.repo.vault.repository_subkey('repo')
        self.repo.vault.repository_revoke('repo', old)
        self.repo.take_subkeys()
        self.assertEqual(self.repo.current(), new['fingerprint'])
        result = self.repo.run('--sign-only')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.repo.sqv(signature, release).returncode, 0)
        # What the stolen subkey signed no longer counts.
        self.assertNotEqual(self.repo.sqv(old_signature, release).returncode, 0)

    def test_without_a_subkey_nothing_is_signed(self):
        self.repo.vault.repository_revoke('repo', self.repo.current())
        subprocess.run(['gpg', '--homedir', self.repo.gnupg, '--batch', '--import'],
                       input=self.repo.vault.repository_keyring('repo'), check=True, capture_output=True)
        self.assertIsNone(self.repo.current())
        result = self.repo.run('--sign-only')
        self.assertEqual(result.returncode, 1)
        self.assertIn('holds no valid signing subkey', result.stderr)


def export_archive(members):
    """A tar.gz of the members, {name: bytes}, as hd-ca vault repo-export writes one."""
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode='w') as tar:
        for name, content in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
    return gzip.compress(data.getvalue())


@unittest.skipUnless(all(shutil.which(tool) for tool in TOOLS), f"needs {', '.join(TOOLS)}")
class TestImport(unittest.TestCase):
    """hd-repo-key import after the decryption, take_export: the export of the vault with keys.pgp and
    hd-archive-keyring, checked by hd-enrol-system check-keyring against a fake root of this host,
    the package held by repo-sign and added to the pools by the update it runs."""

    def setUp(self):
        self.now = time.time()
        self.repo = Repository(clock=lambda: self.now)
        self.addCleanup(self.repo.close)
        # A fresh repository host: no subkeys yet.
        shutil.rmtree(self.repo.gnupg)
        os.makedirs(self.repo.gnupg, mode=0o700)
        self.key = load('hd_repo_key_import', self.repo.hd_repo_key)
        self.enrol = load('hd_enrol_system', ENROL_SYSTEM)
        self.root = os.path.join(self.repo.dir, 'root')
        os.makedirs(self.root)
        self.key.repository = lambda: self.hostname
        self.hostname = 'repo'
        self.key.check_keyring = self.check_keyring
        self.key.HD_REPO_UPDATE = os.path.join(self.repo.dir, 'hd-repo-update')
        with open(self.key.HD_REPO_UPDATE, 'w') as f:
            f.write(f'#!/bin/sh\nexec {self.repo.update} "$@"\n')
        os.chmod(self.key.HD_REPO_UPDATE, 0o755)

    def check_keyring(self, deb):
        """check_keyring of hd-repo-key, with hd-enrol-system on the fake root of this host."""
        try:
            return self.enrol.check_keyring(self.enrol.System(root=self.root), deb)
        except self.enrol.EnrolError as error:
            raise self.key.RepoKeyError(f"the package of the export does not pass the checks: {error}")

    def export(self, name='repo'):
        return self.repo.vault.signing_export_archive(name)[0]

    def take(self, data, *answers):
        """take_export with the answers; returns the status or the RepoKeyError, the output and the
        questions."""
        questions = []
        answers = list(answers)

        def ask(question):
            questions.append(question)
            return answers.pop(0)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                result = self.key.take_export(data, ask=ask)
            except self.key.RepoKeyError as error:
                result = error
        return result, out.getvalue(), questions

    def install_on_root(self, deb):
        """The package installed on this host, as hd-enrol-system reads it."""
        subprocess.run(['dpkg-deb', '-x', deb, self.root], check=True)
        version = subprocess.run(['dpkg-deb', '-f', deb, 'Version'], check=True, capture_output=True,
                                 text=True).stdout.strip()
        os.makedirs(os.path.join(self.root, 'var', 'lib', 'dpkg'), exist_ok=True)
        with open(os.path.join(self.root, 'var', 'lib', 'dpkg', 'status'), 'w') as f:
            f.write(f'Package: hd-archive-keyring\nStatus: install ok installed\nVersion: {version}\n')

    def pool(self, suite):
        path = os.path.join(self.repo.srv, 'pool', suite, 'main')
        return sorted(os.listdir(path)) if os.path.isdir(path) else []

    def test_the_old_form_and_an_export_without_a_package_are_refused(self):
        result, _, _ = self.take(self.repo.vault.signing_archive('repo')[0])
        self.assertIsInstance(result, self.key.RepoKeyError)
        self.assertIn('is not a tar.gz of keys.pgp and hd-archive-keyring', str(result))
        result, _, _ = self.take(export_archive({'keys.pgp': self.repo.vault.signing_archive('repo')[0]}))
        self.assertIn('holds no package hd-archive-keyring', str(result))
        result, _, _ = self.take(export_archive({'keys.pgp': b'', 'other': b''}))
        self.assertIn('holds other', str(result))
        self.assertEqual(self.key.signer_keys(), [])

    def test_a_first_import_asks_and_adds_the_package_to_both_pools(self):
        result, output, questions = self.take(self.export(), 'yes')
        self.assertEqual(result, 0, output)
        self.assertIn(f"The primary key of repo in it, and of the subkeys, is {self.repo.primaries['repo']}.", output)
        self.assertEqual(len(questions), 1)
        self.assertEqual(os.listdir(self.repo.keyring_dir), ['hd-archive-keyring_1_all.deb'])
        with open(os.path.join(self.repo.keyring_dir, 'hd-archive-keyring_1_all.deb'), 'rb') as f, \
                open(self.repo.vault.keyring_package()[1], 'rb') as stored:
            self.assertEqual(f.read(), stored.read())
        self.assertIn('repo-sign holds hd-archive-keyring 1, which every update adds to the pools.'.replace(
            'repo-sign', getpass.getuser()), output)
        for suite in ('trixie', 'unstable'):
            self.assertEqual(self.pool(suite), ['hd-archive-keyring_1_all.deb'])
        with open(os.path.join(self.repo.srv, 'dists', 'sid', 'main', 'binary-amd64', 'Packages')) as f:
            packages = f.read()
        self.assertIn('Package: hd-archive-keyring\n', packages)
        self.assertIn('Filename: pool/unstable/main/hd-archive-keyring_1_all.deb\n', packages)
        # Signed with the subkey of the export, which the keyring in the package verifies.
        self.assertEqual(self.repo.current(), self.repo.vault.repository_keys('repo')[1][0]['fingerprint'])
        dist = os.path.join(self.repo.srv, 'dists', 'sid')
        self.assertEqual(self.repo.sqv(os.path.join(dist, 'Release.gpg'), os.path.join(dist, 'Release')).returncode, 0)

    def test_not_confirmed_changes_nothing(self):
        result, _, _ = self.take(self.export(), 'no')
        self.assertIsInstance(result, self.key.RepoKeyError)
        self.assertEqual(self.key.signer_keys(), [])
        self.assertFalse(os.path.exists(self.repo.keyring_dir))

    def test_the_primary_of_the_subkeys_must_be_that_of_the_package(self):
        # The export of repo-dev on repo: its subkeys are not of the keyring of repo in the package.
        result, _, questions = self.take(self.export('repo-dev'), 'yes')
        self.assertIsInstance(result, self.key.RepoKeyError)
        self.assertIn(f"the primary key {self.repo.primaries['repo-dev']} of the subkeys is not that of the keyring "
                      "of this repository", str(result))
        self.assertEqual(questions, [])
        # On repo-dev it is the right one.
        self.hostname = 'repo-dev'
        result, output, _ = self.take(self.export('repo-dev'), 'yes')
        self.assertEqual(result, 0, output)

    def test_an_installed_package_is_the_anchor(self):
        self.install_on_root(self.repo.vault.keyring_package()[1])
        result, output, questions = self.take(self.export())
        self.assertEqual(result, 0, output)
        self.assertEqual(questions, [])
        # A package of another vault does not pass the checks against it.
        other = Repository()
        self.addCleanup(other.close)
        result, _, _ = self.take(other.vault.signing_export_archive('repo')[0])
        self.assertIsInstance(result, self.key.RepoKeyError)
        self.assertIn('does not pass the checks: the primary key', str(result))

    def test_an_older_package_is_refused_and_the_same_adds_nothing(self):
        first = self.export()
        self.now += DAY
        self.repo.vault.repository_subkey('repo')
        second = self.export()
        self.assertEqual(self.take(second, 'yes')[0], 0)
        result, _, _ = self.take(first, 'yes')
        self.assertIsInstance(result, self.key.RepoKeyError)
        self.assertIn('holds hd-archive-keyring 1, older than the 2', str(result))
        result, output, _ = self.take(second, 'yes')
        self.assertEqual(result, 0, output)
        self.assertIn('hd-archive-keyring 2 already: nothing to add.', output)
        self.assertEqual(os.listdir(self.repo.keyring_dir), ['hd-archive-keyring_2_all.deb'])
        for suite in ('trixie', 'unstable'):
            self.assertEqual(self.pool(suite), ['hd-archive-keyring_2_all.deb'])

    def test_a_revocation_signs_with_the_new_subkey_at_once(self):
        old = self.repo.vault.repository_keys('repo')[1][0]['fingerprint']
        self.assertEqual(self.take(self.export(), 'yes')[0], 0)
        self.assertEqual(self.repo.current(), old)
        new, _, _ = self.repo.vault.repository_subkey('repo')
        self.repo.vault.repository_revoke('repo', old)
        result, output, _ = self.take(self.export(), 'yes')
        self.assertEqual(result, 0, output)
        self.assertEqual(self.repo.current(), new['fingerprint'])
        packets = subprocess.run(['gpg', '--list-packets', os.path.join(self.repo.srv, 'dists', 'sid', 'Release.gpg')],
                                 capture_output=True, text=True).stdout
        self.assertIn(f'keyid {new["fingerprint"][-16:]}', packets)
        self.assertEqual(self.pool('trixie'), ['hd-archive-keyring_3_all.deb'])

    def test_clean_keeps_the_package_and_update_puts_it_back(self):
        self.assertEqual(self.take(self.export(), 'yes')[0], 0)
        shutil.copy(make_deb(self.repo.dir, 'hd-test', '1.0'), os.path.join(self.repo.inbox, 'trixie'))
        result = self.repo.run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.pool('trixie'), ['hd-archive-keyring_1_all.deb', 'hd-test_1.0_all.deb'])
        result = self.repo.run('--clean')
        self.assertEqual(result.returncode, 0, result.stderr)
        for suite in ('trixie', 'unstable'):
            self.assertEqual(self.pool(suite), ['hd-archive-keyring_1_all.deb'])
        os.remove(os.path.join(self.repo.srv, 'pool', 'unstable', 'main', 'hd-archive-keyring_1_all.deb'))
        result = self.repo.run('--sign-only')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('==> Adding hd-archive-keyring_1_all.deb to', result.stdout)
        self.assertEqual(self.pool('unstable'), ['hd-archive-keyring_1_all.deb'])
        # A run with the package in place adds nothing.
        result = self.repo.run('--sign-only')
        self.assertNotIn('==> Adding', result.stdout)

    def test_show_prints_the_package_held(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.key.show(None)
        self.assertIn('holds no hd-archive-keyring: it comes with hd-repo-key import.', out.getvalue())


class TestChoose(unittest.TestCase):

    def setUp(self):
        self.key = load('hd_repo_key', HD_REPO_KEY)

    def subkey(self, name, created, expires, revoked=False, secret=True):
        return {'fingerprint': name, 'created': created * DAY, 'expires': expires * DAY, 'revoked': revoked,
                'signs': True, 'secret': secret}

    def test_choose(self):
        a = self.subkey('A', 0, 365)
        b = self.subkey('B', 300, 665)
        self.assertEqual(self.key.choose([a, b], 334 * DAY)['fingerprint'], 'A')
        self.assertEqual(self.key.choose([a, b], 336 * DAY)['fingerprint'], 'B')
        self.assertEqual(self.key.choose([b, a], 100 * DAY)['fingerprint'], 'A')
        # Without a new subkey the old one signs to its end.
        self.assertEqual(self.key.choose([a], 360 * DAY)['fingerprint'], 'A')
        self.assertIsNone(self.key.choose([a], 366 * DAY))
        self.assertEqual(self.key.choose([self.subkey('A', 0, 365, revoked=True), b], 10 * DAY)['fingerprint'], 'B')
        self.assertIsNone(self.key.choose([self.subkey('A', 0, 365, secret=False)], 10 * DAY))


@unittest.skipUnless(shutil.which('gpg'), 'needs gpg')
class TestImportChecks(unittest.TestCase):
    """What hd-repo-key import refuses, on exports of a test vault."""

    @classmethod
    def setUpClass(cls):
        cls.repo = Repository()
        cls.key = load('hd_repo_key', HD_REPO_KEY)

    @classmethod
    def tearDownClass(cls):
        cls.repo.close()

    def check(self, data, trusted):
        return self.key.check_export(self.key.export_keys(data), trusted, int(time.time()))

    def test_export_of_the_vault(self):
        data, subkeys = self.repo.vault.signing_archive('repo')
        primary, found = self.check(data, [self.repo.primaries['repo']])
        self.assertEqual(primary, self.repo.primaries['repo'])
        self.assertEqual([subkey['fingerprint'] for subkey in found], [subkey['fingerprint'] for subkey in subkeys])
        self.assertEqual(self.check(data, None)[0], primary)

    def test_refused(self):
        data, _ = self.repo.vault.signing_archive('repo-dev')
        with self.assertRaisesRegex(self.key.RepoKeyError, 'is not that of the keyring of this repository'):
            self.check(data, [self.repo.primaries['repo']])
        with open(self.repo.vault.path('repository', 'repo', 'primary.pgp'), 'rb') as f:
            primary = f.read()
        with self.assertRaisesRegex(self.key.RepoKeyError, 'secret primary key'):
            self.check(self.repo.vault.repository_keyring('repo') + primary, None)
        with self.assertRaisesRegex(self.key.RepoKeyError, 'no valid signing subkey'):
            self.check(self.repo.vault.repository_keyring('repo'), None)
        both = self.repo.vault.signing_archive('repo')[0] + data
        with self.assertRaisesRegex(self.key.RepoKeyError, 'one primary key'):
            self.check(both, None)


class TestSigner(unittest.TestCase):
    """The subkey that signs, of all the keys of the signing user."""

    def setUp(self):
        self.key = load('hd_repo_key', HD_REPO_KEY)

    def test_signer(self):
        now = int(time.time())
        old = {'fingerprint': 'O' * 40, 'signs': True, 'revoked': False, 'secret': True,
               'created': now - 300 * 86400, 'expires': now + 65 * 86400}
        new = dict(old, fingerprint='N' * 40, created=now - 86400, expires=now + 364 * 86400)
        self.assertIsNone(self.key.signer([], now))
        self.assertEqual(self.key.signer([{'subkeys': [old]}], now), 'O' * 40)
        self.assertEqual(self.key.signer([{'subkeys': [old, new]}], now), 'O' * 40)
        self.assertEqual(self.key.signer([{'subkeys': [dict(old, revoked=True), new]}], now), 'N' * 40)


class TestClient(unittest.TestCase):
    """hd-repo-update against a socket that answers as hd-repo-update@.service does."""

    def setUp(self):
        self.client = load('hd_repo_update', HD_REPO_UPDATE)
        self.dir = tempfile.mkdtemp(prefix='hd-repo-test-')
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = os.path.join(self.dir, 'socket')

    def serve(self, answer):
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        if os.path.exists(self.path):
            os.unlink(self.path)
        server.bind(self.path)
        server.listen(1)
        received = []

        def handle():
            connection, _ = server.accept()
            with connection:
                data = b''
                while not data.endswith(b'\n'):
                    data += connection.recv(1024)
                received.append(data)
                for part in answer:
                    connection.sendall(part)
            server.close()
        thread = threading.Thread(target=handle)
        thread.start()
        return thread, received

    def run_client(self, words, answer):
        thread, received = self.serve(answer)
        output = os.path.join(self.dir, 'out')
        saved = sys.stdout
        with open(output, 'w') as sys.stdout:
            try:
                status = self.client.request(words, self.path)
            finally:
                sys.stdout = saved
        thread.join()
        with open(output) as f:
            return status, f.read(), received[0]

    def test_status_and_output(self):
        status, output, request = self.run_client(['unstable'], [b'==> one\n', b'==> two\n\0hd-repo-update exit 0\n'])
        self.assertEqual((status, output, request), (0, '==> one\n==> two\n', b'unstable\n'))
        status, output, _ = self.run_client(['--sign-only'], [b'Error: x\n\0hd-repo-', b'update exit 3\n'])
        self.assertEqual((status, output), (3, 'Error: x\n'))

    def test_no_status(self):
        status, output, _ = self.run_client(['trixie'], [b'cut off'])
        self.assertEqual((status, output), (1, 'cut off'))

    def test_no_socket(self):
        self.assertEqual(self.client.request(['trixie'], self.path), 1)


class TestUnits(unittest.TestCase):

    def unit(self, name):
        parser = configparser.ConfigParser(strict=False, interpolation=None)
        parser.optionxform = str
        parser.read(os.path.join(PACKAGE, name))
        return parser

    def test_the_signing_user_signs(self):
        for name in ('hd-repo-update@.service', 'hd-repo-update.service'):
            service = self.unit(name)['Service']
            self.assertEqual(service['User'], 'repo-sign', name)
            self.assertTrue(service['ExecStart'].startswith('/usr/lib/hd-repo/update '), name)
            self.assertNotIn('/var/lib/hd-repo ', service['ReadWritePaths'] + ' ', name)
        self.assertEqual(self.unit('hd-repo-update@.service')['Service']['StandardInput'], 'socket')

    def test_socket_for_repo_and_root(self):
        socket_ = self.unit('hd-repo-update.socket')['Socket']
        self.assertEqual((socket_['SocketUser'], socket_['SocketGroup'], socket_['SocketMode'], socket_['Accept']),
                         ('root', 'repo', '0660', 'yes'))
        self.assertEqual(socket_['ListenStream'], load('hd_repo_update', HD_REPO_UPDATE).SOCKET)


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


if __name__ == '__main__':
    unittest.main()
