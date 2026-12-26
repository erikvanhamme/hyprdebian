# Tests for the check of the recovery password in the initrd: the script hd-recovery of init-top,
# run with the sh of BusyBox and hd-recovery-check, with stubs of reboot, stty and sleep, and for the
# initramfs-tools hook of hd-base, which copies the hash and hd-recovery-check into the initrd. The
# paths in the scripts are replaced by paths in a temporary directory. The hashes come from
# hd-harden, as on a system. hd-recovery-check is the one of unstable, which make test compiles into
# build/unstable/programs first; the tests that need it are skipped without it, those of hd-recovery
# also without busybox. tests/test_recovery_check.py tests hd-recovery-check itself, and the check of
# the hook at build time, in the build image of each suite.

import importlib.machinery
import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(__file__)
HD_RECOVERY = os.path.join(HERE, '..', 'initramfs', 'hd-recovery')
HOOK = os.path.join(HERE, '..', 'initramfs', 'hd-base')
HD_HARDEN = os.path.join(HERE, '..', 'hd-harden')
BUSYBOX = shutil.which('busybox')
CHECKER = os.path.join(HERE, '..', 'build', 'unstable', 'programs', 'hd-recovery-check')
HAS_CHECKER = os.access(CHECKER, os.X_OK)

PASSWORD = 'right horse'
CMDLINE = 'initrd=\\EFI\\x root=ZFS=rpool/hyprdebian ro panic=0 quiet splash'
STUB = '#!/bin/sh\necho "$(basename "$0")${*:+ $*}" >> "$STUB_DIR/log"\n'
# A checker that cannot check, as one that fails in the initrd.
BROKEN_CHECKER = '#!/bin/sh\ncat > /dev/null\nexit 2\n'


def load_hd_harden():
    loader = importlib.machinery.SourceFileLoader('hd_harden', HD_HARDEN)
    spec = importlib.util.spec_from_loader('hd_harden', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


harden = load_hd_harden()
HASH = harden.yescrypt(PASSWORD)


def script(path, replacements):
    """The text of a script with the lines that set the variables replaced."""
    with open(path, encoding='utf-8') as f:
        lines = f.read().splitlines(keepends=True)
    for name, value in replacements.items():
        found = [i for i, line in enumerate(lines) if line.startswith(f'{name}=')]
        assert len(found) == 1, name
        lines[found[0]] = f'{name}={value}\n'
    return ''.join(lines)


@unittest.skipUnless(BUSYBOX, 'needs busybox')
@unittest.skipUnless(HAS_CHECKER, 'needs build/unstable/programs/hd-recovery-check')
class TestRecoveryCheck(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.bin = os.path.join(self.dir, 'bin')
        os.mkdir(self.bin)
        for name in ('reboot', 'stty', 'sleep'):
            path = os.path.join(self.bin, name)
            with open(path, 'w', encoding='utf-8') as f:
                f.write(STUB)
            os.chmod(path, 0o755)
        self.checker = os.path.join(self.dir, 'hd-recovery-check')
        shutil.copy(CHECKER, self.checker)
        self.cmdline = os.path.join(self.dir, 'cmdline')
        self.password_file = os.path.join(self.dir, 'recovery-password')
        self.param_conf = os.path.join(self.dir, 'param.conf')
        self.script = os.path.join(self.dir, 'hd-recovery')
        with open(self.script, 'w', encoding='utf-8') as f:
            f.write(script(HD_RECOVERY, {'CMDLINE': self.cmdline,
                                         'PASSWORD_FILE': self.password_file,
                                         'PARAM_CONF': self.param_conf,
                                         'CHECKER': self.checker}))

    def run_check(self, typed, recovery=True, hashed=HASH):
        with open(self.cmdline, 'w', encoding='utf-8') as f:
            f.write(CMDLINE + (' hd.recovery vt.global_cursor_default=1' if recovery else '')
                    + '\n')
        if hashed is not None:
            with open(self.password_file, 'w', encoding='utf-8') as f:
                f.write(hashed + '\n')
        env = {'PATH': f'{self.bin}:{os.environ["PATH"]}', 'STUB_DIR': self.dir}
        self.result = subprocess.run([BUSYBOX, 'sh', self.script], input=typed, env=env,
                                     text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     timeout=60)
        self.output = self.result.stdout

    def log(self):
        path = os.path.join(self.dir, 'log')
        if not os.path.exists(path):
            return []
        with open(path, encoding='utf-8') as f:
            return [line.strip() for line in f]

    def param_conf_lines(self):
        if not os.path.exists(self.param_conf):
            return None
        with open(self.param_conf, encoding='utf-8') as f:
            return f.read().splitlines()

    def assert_shell(self):
        self.assertEqual(self.result.returncode, 0)
        self.assertEqual(self.param_conf_lines(), ['break=premount', 'panic='])
        self.assertNotIn('reboot -f', self.log())

    def assert_no_shell(self):
        self.assertIsNone(self.param_conf_lines())

    def test_normal_row(self):
        self.run_check(f'{PASSWORD}\n', recovery=False)
        self.assertEqual(self.result.returncode, 0)
        self.assert_no_shell()
        self.assertEqual(self.output, '')
        self.assertEqual(self.log(), [])

    def test_right_password(self):
        self.run_check(f'{PASSWORD}\n')
        self.assert_shell()
        self.assertEqual(self.output.count('Recovery password: '), 1)
        self.assertNotIn('Wrong', self.output)
        self.assertIn('stty -echo', self.log())
        self.assertEqual(self.log()[-1], 'stty echo')

    def test_wrong_then_right(self):
        self.run_check(f'wrong\n{PASSWORD} \n{PASSWORD}\n')
        self.assert_shell()
        self.assertEqual(self.output.count('Wrong recovery password.'), 2)

    def test_three_wrong(self):
        self.run_check(f'wrong\n\n{PASSWORD}x\n{PASSWORD}\n')
        self.assert_no_shell()
        self.assertEqual(self.output.count('Recovery password: '), 3)
        self.assertEqual(self.output.count('Wrong recovery password.'), 3)
        self.assertIn('3 wrong recovery passwords. Rebooting.', self.output)
        self.assertEqual(self.log()[-1], 'reboot -f')
        self.assertNotEqual(self.result.returncode, 0)

    def test_end_of_input(self):
        self.run_check('')
        self.assert_no_shell()
        self.assertEqual(self.log()[-1], 'reboot -f')

    def test_spaces_count(self):
        password = ' spaced out '
        self.run_check(f'{PASSWORD}\n{password.strip()}\n{password}\n',
                       hashed=harden.yescrypt(password))
        self.assert_shell()
        self.assertEqual(self.output.count('Wrong recovery password.'), 2)

    def test_no_password(self):
        self.run_check('', hashed=None)
        self.assert_shell()
        self.assertNotIn('Recovery password', self.output)

    def test_empty_hash_file(self):
        # The checker cannot check against a file without a hash.
        self.run_check(f'{PASSWORD}\n\n\n', hashed='')
        self.assert_no_shell()
        self.assertEqual(self.output.count('The recovery password cannot be checked.'), 1)
        self.assertEqual(self.output.count('Wrong recovery password.'), 2)
        self.assertEqual(self.log()[-1], 'reboot -f')

    def test_checker_cannot_check(self):
        with open(self.checker, 'w', encoding='utf-8') as f:
            f.write(BROKEN_CHECKER)
        self.run_check(f'{PASSWORD}\n{PASSWORD}\n{PASSWORD}\n')
        self.assert_no_shell()
        self.assertEqual(self.output.count('The recovery password cannot be checked.'), 3)
        self.assertNotIn('Wrong', self.output)
        self.assertIn('3 wrong recovery passwords. Rebooting.', self.output)
        self.assertEqual(self.log()[-1], 'reboot -f')

    def test_checker_missing(self):
        os.remove(self.checker)
        self.run_check(f'{PASSWORD}\nwrong\n{PASSWORD}\n')
        self.assert_no_shell()
        self.assertEqual(self.output.count('The recovery password cannot be checked.'), 3)
        self.assertNotIn('Wrong', self.output)
        self.assertEqual(self.log()[-1], 'reboot -f')


@unittest.skipUnless(HAS_CHECKER, 'needs build/unstable/programs/hd-recovery-check')
class TestHook(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.destdir = os.path.join(self.dir, 'initramfs')
        os.mkdir(self.destdir)
        self.password_file = os.path.join(self.dir, 'recovery-password')
        self.checker = os.path.abspath(CHECKER)
        functions = os.path.join(self.dir, 'hook-functions')
        with open(functions, 'w', encoding='utf-8') as f:
            # copy_exec copies the binary to the same path in the initramfs, without libraries.
            f.write('copy_file() { return 0; }\n'
                    'copy_exec() { mkdir -p "$DESTDIR$(dirname "$1")" && cp "$1" "$DESTDIR$1"; }\n')
        self.hook = os.path.join(self.dir, 'hd-base')
        text = script(HOOK, {'PASSWORD_FILE': self.password_file, 'CHECKER': self.checker})
        text = text.replace('. /usr/share/initramfs-tools/hook-functions', f'. {functions}')
        with open(self.hook, 'w', encoding='utf-8') as f:
            f.write(text)

    def run_hook(self, hashed):
        if hashed is not None:
            with open(self.password_file, 'w', encoding='utf-8') as f:
                f.write(hashed)
        return subprocess.run(['sh', self.hook], env={**os.environ, 'DESTDIR': self.destdir},
                              capture_output=True, text=True)

    def copied(self):
        return self.destdir + self.password_file

    def copied_checker(self):
        return self.destdir + self.checker

    def test_copies_the_hash_and_the_checker(self):
        result = self.run_hook(HASH + '\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(self.copied(), encoding='utf-8') as f:
            self.assertEqual(f.read(), HASH + '\n')
        self.assertEqual(os.stat(self.copied()).st_mode & 0o777, 0o600)
        self.assertTrue(os.access(self.copied_checker(), os.X_OK))

    def test_no_password(self):
        result = self.run_hook(None)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(os.path.exists(self.copied()))
        self.assertFalse(os.path.exists(self.copied_checker()))

    def test_no_yescrypt_hash(self):
        for hashed in ('', 'right horse\n', '$6$salt$hash\n', '$y$\n', HASH + '\nmore\n',
                       HASH + ' x\n'):
            result = self.run_hook(hashed)
            self.assertEqual(result.returncode, 1, hashed)
            self.assertIn('holds no yescrypt hash', result.stderr)
            self.assertFalse(os.path.exists(self.copied()))
            self.assertFalse(os.path.exists(self.copied_checker()))


if __name__ == '__main__':
    unittest.main()
