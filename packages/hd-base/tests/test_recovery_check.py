# Tests for hd-recovery-check, the checker of the recovery password in the initrd, and for the check
# of it at build time in the initramfs-tools hook of hd-base. They use only the standard library, as
# make test runs them in a container of the build image of each suite, hd-build:trixie and
# hd-build:unstable, which have python3 but no busybox or jinja2, each with the hd-recovery-check of
# its own suite from build/<suite>/programs, named by HD_RECOVERY_CHECK. Without it they are
# skipped, so the run of all tests on the computer of make skips them.
#
# The hashes come from crypt(3) of the libxcrypt of the suite, through ctypes, at the default cost 5
# and at cost 11, that of hd-harden --recpwd. The tests of the hook run it with the sh of the image,
# with a copy_exec that copies the binary alone.

import ctypes
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(__file__)
HOOK = os.path.join(HERE, '..', 'initramfs', 'hd-base')
CHECKER = os.environ.get('HD_RECOVERY_CHECK')

PASSWORD = 'correct horse battery'
YESCRYPT = b'$y$'
SETTING_SIZE = 256
# The cost of the recovery password of hd-harden; 1 GiB and about half a second for each hash.
RECOVERY_COST = 11
# The longest password libxcrypt takes, CRYPT_MAX_PASSPHRASE_SIZE - 1.
MAX_PASSWORD = 511
# A checker that says "match" for every password, as one that is broken in that way.
ALWAYS_MATCH = '#!/bin/sh\ncat > /dev/null\nexit 0\n'


def yescrypt(password, cost):
    """The yescrypt hash of the password with a new salt and the cost, from libxcrypt."""
    libcrypt = ctypes.CDLL('libcrypt.so.1')
    libcrypt.crypt_gensalt_rn.restype = ctypes.c_char_p
    libcrypt.crypt_gensalt_rn.argtypes = [ctypes.c_char_p, ctypes.c_ulong, ctypes.c_char_p,
                                          ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    libcrypt.crypt.restype = ctypes.c_char_p
    libcrypt.crypt.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
    buffer = ctypes.create_string_buffer(SETTING_SIZE)
    setting = libcrypt.crypt_gensalt_rn(YESCRYPT, cost, None, 0, buffer, SETTING_SIZE)
    hashed = libcrypt.crypt(password.encode('utf-8'), setting)
    assert hashed.startswith(YESCRYPT), hashed
    return hashed.decode('ascii')


def script(path, replacements):
    """The text of a script with the lines that set the variables replaced."""
    with open(path, encoding='utf-8') as f:
        lines = f.read().splitlines(keepends=True)
    for name, value in replacements.items():
        found = [i for i, line in enumerate(lines) if line.startswith(f'{name}=')]
        assert len(found) == 1, name
        lines[found[0]] = f'{name}={value}\n'
    return ''.join(lines)


@unittest.skipUnless(CHECKER, 'needs HD_RECOVERY_CHECK, the hd-recovery-check of the suite')
class TestRecoveryCheck(unittest.TestCase):
    hashes = {}

    @classmethod
    def setUpClass(cls):
        cls.hashes = {cost: yescrypt(PASSWORD, cost) for cost in (5, RECOVERY_COST)}

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.hash_file = os.path.join(self.dir, 'recovery-password')

    def check(self, typed, content, args=None):
        if content is not None:
            with open(self.hash_file, 'wb') as f:
                f.write(content.encode('utf-8') if isinstance(content, str) else content)
        if args is None:
            args = [self.hash_file]
        typed = typed.encode('utf-8') if isinstance(typed, str) else typed
        return subprocess.run([CHECKER] + args, input=typed, capture_output=True, timeout=60)

    def test_right_and_wrong(self):
        for cost, hashed in self.hashes.items():
            for typed, status in ((f'{PASSWORD}\n', 0), (PASSWORD, 0), (f'{PASSWORD}x\n', 1),
                                  (f'{PASSWORD} \n', 1), ('\n', 1), ('', 1),
                                  (f'{PASSWORD}\nmore\n', 0)):
                with self.subTest(cost=cost, typed=typed):
                    result = self.check(typed, hashed + '\n')
                    self.assertEqual(result.returncode, status, result.stderr)

    def test_hash_without_newline(self):
        self.assertEqual(self.check(f'{PASSWORD}\n', self.hashes[5]).returncode, 0)

    def test_characters(self):
        for password in (' spaces around ', 'quote\'s and \\', 'été', '$y$ and *'):
            hashed = yescrypt(password, 5)
            with self.subTest(password=password):
                self.assertEqual(self.check(f'{password}\n', hashed + '\n').returncode, 0)
                self.assertEqual(self.check(f'{password}x\n', hashed + '\n').returncode, 1)

    def test_longest_password(self):
        password = 'p' * MAX_PASSWORD
        hashed = yescrypt(password, 5)
        self.assertEqual(self.check(f'{password}\n', hashed + '\n').returncode, 0)
        # One that is longer cannot be the one hashed.
        result = self.check(f'{password}p\n', hashed + '\n')
        self.assertEqual(result.returncode, 1, result.stderr)

    def test_nul_byte(self):
        result = self.check(PASSWORD.encode() + b'\0x\n', self.hashes[5] + '\n')
        self.assertEqual(result.returncode, 1, result.stderr)

    def test_no_yescrypt_hash(self):
        for content in ('', '\n', 'garbage\n', '$y$\n', '$6$salt$hash\n', self.hashes[5] + '\nmore\n',
                        self.hashes[5] + ' x\n', 'x' * 1000 + '\n', b'$y$\xff\n'):
            with self.subTest(content=content):
                result = self.check(f'{PASSWORD}\n', content)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(b'no yescrypt hash', result.stderr)

    def test_bad_setting(self):
        # The prefix of yescrypt with parameters libxcrypt does not take.
        result = self.check(f'{PASSWORD}\n', '$y$zzzzzz$salt$hash\n')
        self.assertEqual(result.returncode, 2, result.stderr)

    def test_no_hash_file(self):
        result = self.check(f'{PASSWORD}\n', None)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b'cannot open the hash file', result.stderr)

    def test_bad_call(self):
        for args in ([], ['a', 'b']):
            with self.subTest(args=args):
                self.assertEqual(self.check(f'{PASSWORD}\n', None, args).returncode, 2)


@unittest.skipUnless(CHECKER, 'needs HD_RECOVERY_CHECK, the hd-recovery-check of the suite')
class TestHookCheck(unittest.TestCase):
    """The check at build time of the hook: the checker in the initramfs against its test hash."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.destdir = os.path.join(self.dir, 'initramfs')
        os.mkdir(self.destdir)
        self.password_file = os.path.join(self.dir, 'recovery-password')
        with open(self.password_file, 'w', encoding='utf-8') as f:
            f.write(yescrypt(PASSWORD, 5) + '\n')
        self.functions = os.path.join(self.dir, 'hook-functions')
        with open(self.functions, 'w', encoding='utf-8') as f:
            f.write('copy_file() { return 0; }\n'
                    'copy_exec() { mkdir -p "$DESTDIR$(dirname "$1")" && cp "$1" "$DESTDIR$1"; }\n')

    def run_hook(self, checker):
        hook = os.path.join(self.dir, 'hd-base')
        text = script(HOOK, {'PASSWORD_FILE': self.password_file, 'CHECKER': checker})
        text = text.replace('. /usr/share/initramfs-tools/hook-functions', f'. {self.functions}')
        with open(hook, 'w', encoding='utf-8') as f:
            f.write(text)
        return subprocess.run(['sh', hook], env={**os.environ, 'DESTDIR': self.destdir},
                              capture_output=True, text=True, timeout=60)

    def stub(self, text):
        path = os.path.join(self.dir, 'stub-check')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        os.chmod(path, 0o755)
        return path

    def test_real_checker_passes(self):
        result = self.run_hook(os.path.abspath(CHECKER))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(os.access(self.destdir + os.path.abspath(CHECKER), os.X_OK))

    def test_checker_that_always_matches_fails(self):
        result = self.run_hook(self.stub(ALWAYS_MATCH))
        self.assertEqual(result.returncode, 1)
        self.assertIn('E: hd-base:', result.stderr)
        self.assertIn('gives 0 for the right password of a test hash and 0 for a wrong one',
                      result.stderr)

    def test_checker_that_cannot_check_fails(self):
        result = self.run_hook(self.stub('#!/bin/sh\ncat > /dev/null\nexit 2\n'))
        self.assertEqual(result.returncode, 1)
        self.assertIn('gives 2 for the right password of a test hash and 2 for a wrong one',
                      result.stderr)


if __name__ == '__main__':
    unittest.main()
