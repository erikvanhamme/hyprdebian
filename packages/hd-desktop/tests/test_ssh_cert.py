# Tests for hd-ssh-renew and hd-ssh-cert, the renewal of the owner's ssh certificates, against the
# real issuer of packages/hd-ca/lib on a free port of localhost, as the tests of hd-base run it
# (estate_fixture of hd-base), with the system enrolled there and plain Ed25519 keys of the owner
# enrolled by an enrol-key request. hd-ssh-renew serves a Unix socket of the test, a connection in
# a thread each, as hd-ssh-renew.socket starts it with Accept=yes.
#
# The service: both certificates for an enrolled key, the uid of the caller in the journal, its
# input limits (size, time, one line, the key type), a key the issuer does not know, a system
# without a machine certificate, and an issuer that cannot be reached. The client: both
# certificates written, the keys it finds, the moment of renewal, the checks of a wrong key, an
# untrusted CA, a certificate that is not valid now, a bad signature, a login certificate that
# names the upload principal, the atomic write, and the hook: a renewal within a day of the end,
# giving up within 3 seconds when hd-ssh-renew does not answer, the timer that stops the master,
# and that it never matches. The file with the keys
# that ssh offers. Then the ssh settings of hd-desktop with the real ssh.

import base64
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGES_DIR = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(PACKAGES_DIR, 'hd-base', 'tests'))
from estate_fixture import DOMAIN, Estate, estate  # noqa: E402

SSH = '/usr/bin/ssh'
SSH_KEYGEN = '/usr/bin/ssh-keygen'
WEEK = 7 * 24 * 3600
USER = 'rsq'


def load(name):
    path = os.path.join(HERE, '..', name)
    module_name = name.replace('-', '_')
    loader = importlib.machinery.SourceFileLoader(module_name, path)
    spec = importlib.util.spec_from_loader(module_name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


renew_service = load('hd-ssh-renew')
ssh_cert = load('hd-ssh-cert')


def security_key_line(seed=b'k'):
    """The public key of a made-up Ed25519 key on a security key, of the type the owner's FIDO2
    keys have."""
    def string(data):
        return len(data).to_bytes(4, 'big') + data
    blob = (string(b'sk-ssh-ed25519@openssh.com') + string(seed.ljust(32, b'\0')[:32])
            + string(b'ssh:'))
    return f'sk-ssh-ed25519@openssh.com {base64.b64encode(blob).decode()}'


class Owner(Estate):
    """The issuer and the enrolled system of the fixture, the owner's ~/.ssh with the key id_a
    enrolled as rsq@key-a, and hd-ssh-renew on a socket of the test."""

    def setUp(self):
        super().setUp()
        self.ssh_dir = self.path('home', '.ssh')
        os.makedirs(self.ssh_dir, mode=0o700)
        self.public = self.owner_key('id_a', 'key-a')
        self.journal = io.StringIO()
        self.socket_path = self.path('hd-ssh-renew.sock')
        self.serve_socket()

    def owner_key(self, name, key_name=None):
        """A plain Ed25519 key of the owner in ~/.ssh, enrolled when key_name is given. Returns its
        public key."""
        _, public = self.ssh_key(os.path.join('home', '.ssh', name))
        if key_name is not None:
            self.ask('enrol-key', {'key_id': f'{USER}@{key_name}', 'public_key': public})
        return public

    def renewer(self, **arguments):
        values = dict(anchors=self.anchors, config_file=self.client_config, address='127.0.0.1',
                      port=self.port)
        values.update(arguments)
        return renew_service.Renewer(**values)

    def serve_socket(self):
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(self.socket_path)
        listener.listen(8)
        self.answered = threading.Event()

        def accept():
            while True:
                try:
                    connection, _ = listener.accept()
                except OSError:
                    return
                with connection:
                    renew_service.serve(connection, self.renewer(), log=self.journal)
                self.answered.set()
        thread = threading.Thread(target=accept, daemon=True)
        thread.start()

        def stop():
            listener.shutdown(socket.SHUT_RDWR)
            listener.close()
            thread.join()
        self.addCleanup(stop)

    def certs(self, offset=0, **arguments):
        self.out = io.StringIO()
        values = dict(ssh_dir=self.ssh_dir, socket_path=self.socket_path, anchors=self.anchors,
                      clock=lambda: time.time() + offset, out=self.out)
        values.update(arguments)
        return ssh_cert.Certs(**values)

    def certificate(self, name='id_a', suffix='-cert.pub'):
        with open(os.path.join(self.ssh_dir, name + suffix)) as f:
            return estate.ssh_certificate_info(f.read().strip())

    def leftovers(self):
        return [name for name in os.listdir(self.ssh_dir) if name.startswith('.')]

    def ask_service(self, data, close=True, renewer=None):
        """Sends data to serve over a socket pair; returns the answer and the line of the
        journal."""
        here, there = socket.socketpair()
        journal = io.StringIO()
        with here, there:
            here.sendall(data)
            if close:
                here.shutdown(socket.SHUT_WR)
            renew_service.serve(there, renewer or self.renewer(), log=journal)
            there.shutdown(socket.SHUT_WR)
            answer = json.loads(here.makefile().read())
        return answer, journal.getvalue()


class TestService(Owner):

    def test_both_certificates_of_an_enrolled_key(self):
        answer, journal = self.ask_service((self.public + '\n').encode())
        login = estate.ssh_certificate_info(answer['login']['certificate'])
        upload = estate.ssh_certificate_info(answer['upload']['certificate'])
        self.assertEqual((login['key_id'], login['principals']), (f'{USER}@key-a', [USER]))
        self.assertEqual(upload['principals'], ['hd-repo-upload'])
        for info in (login, upload):
            self.assertEqual(info['public_key'], estate.ssh_key_line(self.public))
        self.assertIn(f'uid {os.getuid()} (pid {os.getpid()})', journal)
        self.assertIn(f'login serial {login["serial"]}; upload serial {upload["serial"]}', journal)

    def test_a_key_without_a_newline_at_the_end(self):
        answer, _ = self.ask_service(self.public.encode())
        self.assertIn('certificate', answer['login'])

    def test_a_key_the_issuer_does_not_know(self):
        public = self.owner_key('id_b')
        answer, journal = self.ask_service((public + '\n').encode())
        for type_ in ('login', 'upload'):
            self.assertEqual(answer[type_]['error'], 'refused')
            self.assertNotIn('certificate', answer[type_])
        self.assertIn('login refused', journal)

    def test_a_host_key_is_no_owner_key(self):
        with open(self.path('client', 'ssh', 'ssh_host_ed25519_key.pub')) as f:
            answer, _ = self.ask_service(f.read().encode())
        self.assertEqual(answer['login']['error'], 'refused')

    def test_too_large(self):
        answer, journal = self.ask_service(b'x' * (renew_service.MAX_LINE + 1))
        self.assertEqual(answer['error'], 'bad-request')
        self.assertIn('larger than', answer['message'])
        self.assertIn('refused', journal)

    def test_too_late(self):
        here, there = socket.socketpair()
        with here, there:
            here.sendall(b'ssh-ed25519 AAAA')
            start = time.monotonic()
            with self.assertRaises(renew_service.Failed) as raised:
                renew_service.read_request(there, seconds=0.3)
            self.assertLess(time.monotonic() - start, 2)
        self.assertEqual(raised.exception.code, 'bad-request')

    def test_one_line_only(self):
        answer, _ = self.ask_service((self.public + '\n' + self.public + '\n').encode())
        self.assertEqual((answer['error'], answer['message']), ('bad-request', 'more than one line'))

    def test_no_key(self):
        for data in (b'', b'hello\n', b'ssh-ed25519 !!!!\n', b'\xff\xfe\n'):
            answer, _ = self.ask_service(data)
            self.assertEqual(answer['error'], 'bad-request', data)
            self.assertNotIn('login', answer)

    def test_another_key_type(self):
        subprocess.run([SSH_KEYGEN, '-q', '-t', 'ecdsa', '-N', '', '-f', self.path('ecdsa')], check=True)
        with open(self.path('ecdsa.pub')) as f:
            answer, _ = self.ask_service(f.read().encode())
        self.assertEqual(answer['error'], 'bad-request')
        self.assertIn('ecdsa-sha2-nistp256', answer['message'])

    def test_without_a_machine_certificate(self):
        os.remove(self.anchors.machine_certificate())
        answer, _ = self.ask_service((self.public + '\n').encode())
        self.assertEqual(answer['error'], 'not-enrolled')

    def test_an_issuer_that_cannot_be_reached(self):
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        answer, _ = self.ask_service((self.public + '\n').encode(), renewer=self.renewer(port=port))
        self.assertEqual(answer['login']['error'], 'unreachable')
        self.assertEqual(answer['upload']['error'], 'unreachable')


class TestRenew(Owner):

    def test_both_certificates_written(self):
        self.assertEqual(self.certs().renew(['id_a']), 0)
        login, upload = self.certificate(), self.certificate(suffix='-upload-cert.pub')
        self.assertEqual(login['principals'], [USER])
        self.assertEqual(upload['principals'], ['hd-repo-upload'])
        for suffix in ('-cert.pub', '-upload-cert.pub'):
            self.assertEqual(os.stat(os.path.join(self.ssh_dir, 'id_a' + suffix)).st_mode & 0o777, 0o644)
        self.assertIn('renewed the login certificate', self.out.getvalue())
        self.assertEqual(self.leftovers(), [])
        # A path, with .pub, names the same key.
        self.assertEqual(self.certs().renew([os.path.join(self.ssh_dir, 'id_a.pub')], force=True), 0)

    def test_the_keys_it_finds(self):
        # A plain key without a certificate is not taken by itself.
        self.assertEqual(self.certs().renew(), 0)
        self.assertIn('nothing to renew', self.out.getvalue())
        self.assertFalse(self.answered.is_set())
        self.assertEqual(self.certs().renew(['id_a']), 0)
        self.assertEqual([key.name for key in self.certs().found()], ['id_a'])

    def test_a_security_key_the_issuer_does_not_know_is_skipped(self):
        for name, data in (('id_sk', 'handle\n'), ('id_sk.pub', security_key_line() + ' me@desk\n')):
            with open(os.path.join(self.ssh_dir, name), 'w') as f:
                f.write(data)
        self.assertEqual(self.certs().renew(), 0)
        self.assertIn('id_sk: the issuer knows no certificate of this key; skipped.', self.out.getvalue())
        # Named, it is an error.
        self.assertEqual(self.certs().renew(['id_sk']), 1)

    def test_an_enrolled_security_key(self):
        for name, data in (('id_sk', 'handle\n'), ('id_sk.pub', security_key_line() + ' me@desk\n')):
            with open(os.path.join(self.ssh_dir, name), 'w') as f:
                f.write(data)
        self.ask('enrol-key', {'key_id': f'{USER}@fido-a', 'public_key': security_key_line()})
        self.assertEqual(self.certs().renew(), 0)
        self.assertEqual(self.certificate('id_sk')['key_id'], f'{USER}@fido-a')
        self.assertTrue(self.certificate('id_sk')['public_key'].startswith('sk-ssh-ed25519@openssh.com '))

    def test_a_named_key_that_is_not_there(self):
        self.assertEqual(self.certs().renew(['id_none']), 1)
        self.assertIn('there is no', self.out.getvalue())

    def test_renewed_at_two_thirds(self):
        self.assertEqual(self.certs().renew(['id_a']), 0)
        first = self.certificate()
        self.assertEqual(self.certs(offset=7 * WEEK).renew(), 0)
        self.assertIn('the certificates are due on', self.out.getvalue())
        self.assertEqual(self.certificate()['serial'], first['serial'])
        self.assertEqual(self.certs(offset=8 * WEEK + 3600).renew(), 0)
        self.assertNotEqual(self.certificate()['serial'], first['serial'])
        self.assertEqual(self.certificate()['key_id'], first['key_id'])

    def test_a_missing_upload_certificate_is_due(self):
        self.assertEqual(self.certs().renew(['id_a']), 0)
        os.remove(os.path.join(self.ssh_dir, 'id_a-upload-cert.pub'))
        self.assertEqual(self.certs().renew(), 0)
        self.assertEqual(self.certificate(suffix='-upload-cert.pub')['principals'], ['hd-repo-upload'])

    def test_a_revoked_key(self):
        self.assertEqual(self.certs().renew(['id_a']), 0)
        before = self.certificate()
        self.ask('revoke-key', {'key_id': f'{USER}@key-a'})
        self.assertEqual(self.certs().renew(force=True), 1)
        self.assertIn('the login certificate was not renewed: refused', self.out.getvalue())
        self.assertEqual(self.certificate(), before)

    def test_without_hd_ssh_renew(self):
        self.assertEqual(self.certs(socket_path=self.path('none.sock')).renew(['id_a']), 1)
        self.assertIn('hd-ssh-renew.socket does not run', self.out.getvalue())


class TestIdentities(Owner):
    """~/.ssh/hd-estate.conf, the keys that ssh offers to the hosts of the estate."""

    def listed(self):
        with open(os.path.join(self.ssh_dir, ssh_cert.IDENTITIES)) as f:
            return [line.split()[1] for line in f if line.startswith('IdentityFile ')]

    def test_every_key_with_a_login_certificate(self):
        self.owner_key('id_b', 'key-b')
        self.owner_key('id_other')
        self.assertEqual(self.certs().renew(['id_a']), 0)
        self.assertEqual(self.listed(), ['~/.ssh/id_a'])
        self.assertEqual(self.certs().renew(['id_b']), 0)
        self.assertEqual(self.listed(), ['~/.ssh/id_a', '~/.ssh/id_b'])
        self.assertEqual(self.leftovers(), [])

    def test_the_default_names_stay_and_come_first(self):
        # A key without a certificate, as the old key that a system of 1.x takes, and a key with one.
        self.owner_key('id_ed25519')
        self.owner_key('id_ed25519_sk', 'key-b')
        self.assertEqual(self.certs().renew(['id_a', 'id_ed25519_sk']), 0)
        self.assertEqual(self.listed(), ['~/.ssh/id_ed25519', '~/.ssh/id_ed25519_sk', '~/.ssh/id_a'])

    def test_written_only_when_it_changes(self):
        self.assertEqual(self.certs().renew(['id_a']), 0)
        path = os.path.join(self.ssh_dir, ssh_cert.IDENTITIES)
        inode = os.stat(path).st_ino
        self.assertEqual(self.certs().renew(), 0)
        self.assertEqual(os.stat(path).st_ino, inode)
        # Also when no certificate is due.
        os.remove(path)
        self.assertEqual(self.certs().renew(), 0)
        self.assertEqual(self.listed(), ['~/.ssh/id_a'])

    def test_a_key_that_is_gone(self):
        self.owner_key('id_b', 'key-b')
        self.assertEqual(self.certs().renew(['id_a', 'id_b']), 0)
        os.remove(os.path.join(self.ssh_dir, 'id_b'))
        self.assertEqual(self.certs().renew(), 0)
        self.assertEqual(self.listed(), ['~/.ssh/id_a'])
        os.remove(os.path.join(self.ssh_dir, 'id_a'))
        self.assertEqual(self.certs().renew(), 0)
        self.assertFalse(os.path.exists(os.path.join(self.ssh_dir, ssh_cert.IDENTITIES)))

    def test_no_certificate_no_file(self):
        self.assertEqual(self.certs(socket_path=self.path('none.sock')).renew(['id_a']), 1)
        self.assertFalse(os.path.exists(os.path.join(self.ssh_dir, ssh_cert.IDENTITIES)))

    def test_a_name_that_ssh_would_expand(self):
        self.owner_key('id %h', 'key-b')
        self.assertEqual(self.certs().renew(['id_a', 'id %h']), 0)
        self.assertEqual(self.listed(), ['~/.ssh/id_a'])
        self.assertIn('id %h: ssh does not offer this key by itself', self.out.getvalue())

    def test_ssh_does_not_run(self):
        def run(command, **arguments):
            if command[0] == SSH:
                raise FileNotFoundError(command[0])
            return subprocess.run(command, **arguments)
        self.assertEqual(self.certs(run=run).renew(['id_a']), 1)
        self.assertIn('cannot be written: ssh does not run', self.out.getvalue())
        self.assertEqual(self.certificate()['principals'], [USER])


class TestChecks(Owner):
    """Answers that do not check: the old certificate stays, and no temporary file is left."""

    def setUp(self):
        super().setUp()
        self.assertEqual(self.certs().renew(['id_a']), 0)
        with open(os.path.join(self.ssh_dir, 'id_a-cert.pub')) as f:
            self.old = f.read()

    def answer_with(self, login, offset=0, upload=None):
        """renew --force with an answer of hd-ssh-renew that holds login. Returns the output."""
        certs = self.certs(offset=offset)
        real = certs.ask(certs.named('id_a'), 10)
        certs.ask = lambda key, seconds: {'login': {'certificate': login},
                                          'upload': {'certificate': upload or real['upload']['certificate']}}
        self.assertEqual(certs.renew(['id_a'], force=True), 1)
        with open(os.path.join(self.ssh_dir, 'id_a-cert.pub')) as f:
            self.assertEqual(f.read(), self.old)
        self.assertEqual(self.leftovers(), [])
        return self.out.getvalue()

    def sign(self, public_path, ca='other-ca', principals=USER, validity='-5m:+1h', key_id=None):
        if not os.path.exists(self.path(ca)):
            subprocess.run([SSH_KEYGEN, '-q', '-t', 'ed25519', '-N', '', '-f', self.path(ca)], check=True)
        work = tempfile.mkdtemp(dir=self.dir)
        shutil.copy(public_path, os.path.join(work, 'key.pub'))
        subprocess.run([SSH_KEYGEN, '-q', '-s', self.path(ca), '-I', key_id or f'{USER}@key-a',
                        '-n', principals, '-V', validity, os.path.join(work, 'key.pub')], check=True)
        with open(os.path.join(work, 'key-cert.pub')) as f:
            return f.read()

    def test_a_certificate_of_another_key(self):
        self.owner_key('id_b', 'key-b')
        certs = self.certs()
        other = certs.ask(certs.named('id_b'), 10)['login']['certificate']
        self.assertIn('is not for the key id_a', self.answer_with(other))

    def test_an_untrusted_ca(self):
        line = self.sign(os.path.join(self.ssh_dir, 'id_a.pub'))
        self.assertIn('not signed by a CA key of', self.answer_with(line))

    def test_a_certificate_that_is_not_valid_now(self):
        certs = self.certs()
        fresh = certs.ask(certs.named('id_a'), 10)
        output = self.answer_with(fresh['login']['certificate'], offset=13 * WEEK,
                                  upload=fresh['upload']['certificate'])
        self.assertIn('it is not valid now', output)

    def test_a_bad_signature(self):
        certs = self.certs()
        line = certs.ask(certs.named('id_a'), 10)['login']['certificate']
        key_type, blob = line.split()[:2]
        data = bytearray(base64.b64decode(blob))
        data[-5] ^= 1
        output = self.answer_with(f'{key_type} {base64.b64encode(bytes(data)).decode()}')
        self.assertIn('ssh-keygen cannot read it', output)

    def test_an_upload_certificate_as_login_certificate(self):
        certs = self.certs()
        upload = certs.ask(certs.named('id_a'), 10)['upload']['certificate']
        self.assertIn('a login certificate is for the login name', self.answer_with(upload))

    def test_no_certificate_at_all(self):
        self.assertIn('ssh-keygen cannot read it', self.answer_with('not a certificate'))

    def test_written_by_a_rename_after_the_check(self):
        """The check reads the temporary file, while the old certificate is still in place; the
        new one then takes its place by a rename."""
        target = os.path.join(self.ssh_dir, 'id_a-cert.pub')
        inode = os.stat(target).st_ino
        seen = []

        def read():
            with open(target) as f:
                return f.read()

        def run(command, **arguments):
            if command[:2] == [SSH_KEYGEN, '-L']:
                seen.append((command[-1], read()))
            return subprocess.run(command, **arguments)
        self.assertEqual(self.certs(run=run).renew(['id_a'], force=True), 0)
        checked, during = seen[0]
        self.assertNotEqual(checked, target)
        self.assertEqual(os.path.dirname(checked), self.ssh_dir)
        self.assertEqual(during, self.old)
        self.assertNotEqual(read(), self.old)
        self.assertNotEqual(os.stat(target).st_ino, inode)
        self.assertEqual(self.leftovers(), [])


class TestHook(Owner):
    HASH = 'a' * 40

    def setUp(self):
        super().setUp()
        self.assertEqual(self.certs().renew(['id_a']), 0)
        self.runtime = self.path('runtime')
        os.makedirs(self.runtime)
        self.commands = []
        patch = unittest.mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': self.runtime})
        patch.start()
        self.addCleanup(patch.stop)

    def run_command(self, command, **arguments):
        if command[0] in (ssh_cert.SYSTEMCTL, ssh_cert.SYSTEMD_RUN):
            self.commands.append(command)
            return subprocess.CompletedProcess(command, 0)
        return subprocess.run(command, **arguments)

    def hook(self, offset, **arguments):
        arguments.setdefault('runtime_dir', self.runtime)
        return self.certs(offset=offset, run=self.run_command, uid=1000, **arguments).hook(self.HASH)

    def test_a_certificate_far_from_its_end_is_left(self):
        serial = self.certificate()['serial']
        self.assertEqual(self.hook(10 * WEEK), 1)
        self.assertEqual(self.certificate()['serial'], serial)

    def test_a_certificate_within_a_day_of_its_end_is_renewed(self):
        serial = self.certificate()['serial']
        self.assertEqual(self.hook(12 * WEEK - 12 * 3600), 1)
        self.assertNotEqual(self.certificate()['serial'], serial)
        self.assertIn('renewed the login certificate', self.out.getvalue())

    def test_gives_up_within_3_seconds(self):
        """hd-ssh-renew that does not answer, as with ca stopped: the old certificate stays."""
        silent = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        silent.bind(self.path('silent.sock'))
        silent.listen(1)
        self.addCleanup(silent.close)
        before = self.certificate()
        start = time.monotonic()
        self.assertEqual(self.hook(12 * WEEK - 3600, socket_path=self.path('silent.sock')), 1)
        self.assertLess(time.monotonic() - start, ssh_cert.HOOK_SECONDS + 0.5)
        self.assertEqual(self.certificate(), before)
        self.assertIn('no answer within', self.out.getvalue())

    def test_the_timer_that_stops_the_master(self):
        self.assertEqual(self.hook(0), 1)
        unit = f'hd-ssh-stop-{self.HASH}'
        self.assertEqual(self.commands[0], [ssh_cert.SYSTEMCTL, '--user', 'stop', f'{unit}.timer'])
        self.assertEqual(self.commands[1][:6], [ssh_cert.SYSTEMD_RUN, '--user', '--quiet', '--collect',
                                                f'--unit={unit}', '--on-active=2m'])
        self.assertIn('--timer-property=AccuracySec=1s', self.commands[1])
        self.assertIn(f'--property=ConditionPathExists=/run/user/1000/ssh-{self.HASH}', self.commands[1])
        self.assertEqual(self.commands[1][-7:], [SSH, '-F', 'none', '-o',
                                                 f'ControlPath=/run/user/1000/ssh-{self.HASH}', '-O', 'stop',
                                                 'hd-ssh-cert'][-7:])

    def test_a_connection_hash_that_is_no_hash(self):
        self.assertEqual(self.certs(run=self.run_command, runtime_dir=self.runtime).hook('../x'), 1)
        self.assertEqual(self.commands, [])


@unittest.skipUnless(os.path.exists(SSH), 'ssh is not installed')
class TestSshConfig(unittest.TestCase):
    """The ssh settings of hd-desktop, after the client config of hd-base as hd-estate-ssh writes
    it, with the real ssh, and a hook that logs its argument in place of hd-ssh-cert."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name
        hook = os.path.join(self.dir, 'hook')
        self.log = os.path.join(self.dir, 'log')
        with open(hook, 'w') as f:
            f.write(f'#!/bin/sh\necho "$@" >> {self.log}\nexit 1\n')
        os.chmod(hook, 0o755)
        import jinja2
        values = {'domain': DOMAIN}
        parts = []
        for directory, name in ((os.path.join(PACKAGES_DIR, 'hd-base', 'templates'), 'hd-estate-ssh.conf.j2'),
                                (os.path.join(HERE, '..', 'usr', 'share', 'hd-estate-ssh', 'client.d'),
                                 'hd-desktop.conf.j2')):
            environment = jinja2.Environment(loader=jinja2.FileSystemLoader(directory),
                                             undefined=jinja2.StrictUndefined, keep_trailing_newline=True,
                                             trim_blocks=True, lstrip_blocks=True)
            parts.append(environment.get_template(name).render(krl=os.path.join(self.dir, 'host.krl'),
                                                               **values))
        self.assertIn('exec "/usr/bin/hd-ssh-cert hook %C"', parts[1])
        self.assertIn('Include %d/.ssh/hd-estate.conf', parts[1])
        self.identities = os.path.join(self.dir, 'hd-estate.conf')
        self.config = os.path.join(self.dir, 'ssh_config')
        with open(self.config, 'w') as f:
            f.write('\n'.join(parts).replace('/usr/bin/hd-ssh-cert', hook)
                    .replace('%d/.ssh/hd-estate.conf', self.identities))

    def options(self, host):
        result = subprocess.run([SSH, '-G', '-F', self.config, host], capture_output=True, text=True, check=True)
        return dict(line.split(' ', 1) for line in result.stdout.splitlines() if ' ' in line)

    def hook_calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return f.read().split()

    def test_a_host_of_the_estate(self):
        options = self.options(f'mgr.{DOMAIN}')
        self.assertEqual(options['controlmaster'], 'auto')
        self.assertEqual(options['controlpersist'], '120')
        self.assertEqual(options['forwardagent'], 'no')
        # The session agent, not the owner's own agent.
        self.assertEqual(options['identityagent'], f'/run/user/{os.getuid()}/hd-session-agent.sock')
        path = options['controlpath']
        self.assertTrue(path.startswith(f'/run/user/{os.getuid()}/ssh-'), path)
        # The hook ran once, with the hash of the ControlPath.
        self.assertEqual(self.hook_calls(), ['hook', path.rsplit('-', 1)[1]])

    def test_the_hook_changes_nothing(self):
        with_hook = self.options(f'mgr.{DOMAIN}')
        with open(self.config) as f:
            text = f.read()
        with open(self.config, 'w') as f:
            f.write('\n'.join(line for line in text.splitlines() if not line.startswith('Match ')))
        self.assertEqual(self.options(f'mgr.{DOMAIN}'), with_hook)

    def identity_files(self, host):
        result = subprocess.run([SSH, '-G', '-F', self.config, host], capture_output=True, text=True, check=True)
        return [line.split(' ', 1)[1] for line in result.stdout.splitlines() if line.startswith('identityfile ')]

    def test_the_keys_that_ssh_offers(self):
        defaults = self.identity_files(f'mgr.{DOMAIN}')
        self.assertIn('~/.ssh/id_ed25519_sk', defaults)
        with open(self.identities, 'w') as f:
            f.write('IdentityFile ~/.ssh/id_ed25519_sk\nIdentityFile ~/.ssh/id_ed25519_sk_b\n')
        self.assertEqual(self.identity_files(f'mgr.{DOMAIN}'),
                         ['~/.ssh/id_ed25519_sk', '~/.ssh/id_ed25519_sk_b'])
        self.assertEqual(self.identity_files('github.com'), defaults)
        # The settings after the Include hold for every host of the estate still.
        self.assertEqual(self.options(f'mgr.{DOMAIN}')['forwardagent'], 'no')

    def test_a_host_outside_the_estate(self):
        options = self.options('github.com')
        self.assertEqual(options['controlmaster'], 'false')
        self.assertNotIn('hd-session-agent', options.get('identityagent', ''))
        self.assertEqual(self.hook_calls(), [])


if __name__ == '__main__':
    unittest.main()
