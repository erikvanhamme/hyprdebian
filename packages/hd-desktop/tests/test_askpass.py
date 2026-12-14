# Tests for hd-askpass, the askpass program of ssh, run as ssh runs it, with a fake notify-send and
# makoctl that write their arguments to a log.

import importlib.machinery
import importlib.util
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest

ASKPASS = os.path.join(os.path.dirname(__file__), '..', 'hd-askpass')
PROMPT = "Confirm user presence for key ED25519-SK SHA256:abcdefghijklmnopqrstuvwxyz0123456789ABCDEFG"
TIMEOUT = 10

# The fake notify-send logs its arguments and prints the id 42, after a pause of NOTIFY_PAUSE
# seconds when that is set; it fails when NOTIFY_FAIL is set.
NOTIFY_SEND = """#!/bin/sh
printf '%s\\n' "$*" >> "$LOG.notify"
if [ -n "$NOTIFY_FAIL" ]; then
    echo "no notification daemon" >&2
    exit 1
fi
if [ -n "$NOTIFY_PAUSE" ]; then
    sleep "$NOTIFY_PAUSE"
fi
echo 42
"""
MAKOCTL = """#!/bin/sh
printf '%s\\n' "$*" >> "$LOG.mako"
"""


def load():
    loader = importlib.machinery.SourceFileLoader('hd_askpass', ASKPASS)
    spec = importlib.util.spec_from_loader('hd_askpass', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Askpass(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        bin_dir = os.path.join(self.dir.name, 'bin')
        os.mkdir(bin_dir)
        for name, text in (('notify-send', NOTIFY_SEND), ('makoctl', MAKOCTL)):
            path = os.path.join(bin_dir, name)
            with open(path, 'w') as f:
                f.write(text)
            os.chmod(path, 0o755)
        self.log = os.path.join(self.dir.name, 'log')
        self.env = {'PATH': f"{bin_dir}:/usr/bin:/bin", 'LOG': self.log,
                    'PYTHONDONTWRITEBYTECODE': '1'}

    def read(self, suffix):
        try:
            with open(self.log + suffix) as f:
                return f.read()
        except FileNotFoundError:
            return ''

    def wait_for(self, suffix):
        deadline = time.monotonic() + TIMEOUT
        while time.monotonic() < deadline:
            text = self.read(suffix)
            if text:
                return text
            time.sleep(0.05)
        self.fail(f"nothing in {self.log}{suffix}")

    def start(self, prompt_kind, prompt=PROMPT, **env):
        env = {**self.env, **env}
        if prompt_kind is not None:
            env['SSH_ASKPASS_PROMPT'] = prompt_kind
        process = subprocess.Popen([sys.executable, ASKPASS, prompt], env=env,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(process.kill)
        return process

    def test_input_prompt_is_refused_without_a_notification(self):
        for kind in (None, '', 'confirm', 'input'):
            with self.subTest(kind=kind):
                process = self.start(kind, "Enter passphrase for key '/home/u/.ssh/id_ed25519': ")
                stdout, _ = process.communicate(timeout=TIMEOUT)
                self.assertNotEqual(process.returncode, 0)
                self.assertEqual(stdout, '')
                self.assertEqual(self.read('.notify'), '')

    def test_notice_shows_until_sigterm_then_closes(self):
        process = self.start('none')
        shown = self.wait_for('.notify')
        self.assertIn('--app-name=hd-askpass', shown)
        self.assertIn('--expire-time=0', shown)
        self.assertIn('ssh waits for a touch of the security key.', shown)
        self.assertIsNone(process.poll())
        self.assertEqual(self.read('.mako'), '')

        process.send_signal(signal.SIGTERM)
        stdout, _ = process.communicate(timeout=TIMEOUT)
        self.assertEqual(process.returncode, 0)
        self.assertEqual(stdout, '')
        self.assertEqual(self.read('.mako'), 'dismiss -n 42 -h\n')

    def test_sigterm_while_notify_send_runs_still_closes(self):
        process = self.start('none', NOTIFY_PAUSE='1')
        self.wait_for('.notify')
        process.send_signal(signal.SIGTERM)
        process.communicate(timeout=TIMEOUT)
        self.assertEqual(process.returncode, 0)
        self.assertEqual(self.read('.mako'), 'dismiss -n 42 -h\n')

    def test_closes_when_ssh_is_gone(self):
        # The shell is ssh: it starts hd-askpass and exits without ending it, once hd-askpass
        # shows the notification.
        script = (f'"{sys.executable}" "{ASKPASS}" "{PROMPT}" >/dev/null 2>&1 & echo $!; '
                  'while [ ! -s "$LOG.notify" ]; do sleep 0.05; done')
        env = {**self.env, 'SSH_ASKPASS_PROMPT': 'none'}
        pid = int(subprocess.run(['sh', '-c', script], env=env, capture_output=True, text=True,
                                 check=True).stdout)
        self.addCleanup(lambda: subprocess.run(['kill', str(pid)], capture_output=True))
        self.assertEqual(self.wait_for('.mako'), 'dismiss -n 42 -h\n')

    def test_notify_send_fails(self):
        process = self.start('none', NOTIFY_FAIL='1')
        stdout, stderr = process.communicate(timeout=TIMEOUT)
        self.assertNotEqual(process.returncode, 0)
        self.assertEqual(stdout, '')
        self.assertIn('no notification daemon', stderr)
        self.assertEqual(self.read('.mako'), '')


class Body(unittest.TestCase):
    def setUp(self):
        self.askpass = load()

    def test_names_the_key(self):
        self.assertEqual(self.askpass.body(PROMPT + "\n"),
                         "ssh waits for a touch of the security key.\n"
                         "Key: ED25519-SK SHA256:abcdefghijklmnopqrstuvwxyz0123456789ABCDEFG")

    def test_states_a_fact_without_a_key(self):
        self.assertEqual(self.askpass.body("You may need to touch your authenticator."),
                         "ssh waits for a touch of the security key.")


if __name__ == '__main__':
    unittest.main()
