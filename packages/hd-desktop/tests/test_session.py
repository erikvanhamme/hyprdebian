# Tests for the session certificate (ADR 0016): hd-ssh-renew, which checks that the issuer answers
# and passes a session request to the real issuer of packages/hd-ca/lib, and the hook of
# hd-ssh-cert, which gets the session certificate with one touch into a real ssh-agent, the session
# agent, as the fixture of test_ssh_cert runs them.
#
# No hardware: the FIDO2 keys of the owner are the fake keys of sk_fixture of hd-base, enrolled at
# the issuer, and a fake ssh-keygen signs with them, one call per touch, which the tests count. It
# can also fail as a key that is not plugged in, or wait for a touch that never comes. A fake
# hd-askpass logs the notice.
#
# The service: the check, a session certificate, a malformed request and a refused one. The hook:
# one touch for new connections to several hosts, none while the agent holds a session certificate
# or a master carries the connection or ssh logs in nowhere, the order of the keys and a key that
# is not plugged in, the issuer down, no touch in time, the lock for connections that start
# together, the fallback one at a time after a failure, a lock held too long, an agent that does
# not run, the checks of the session certificate, its lifetime in the agent, and a private key
# that only the agent holds and that signs as the certificate says.

import base64
import json
import os
import pickle
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_ssh_cert as base  # noqa: E402
from sk_fixture import FakeSecurityKey  # noqa: E402

from hyprdebian import ca_request, session_request  # noqa: E402

estate = base.estate
ssh_cert = base.ssh_cert
renew_service = base.renew_service
DOMAIN = base.DOMAIN
USER = base.USER
SSH_KEYGEN = base.SSH_KEYGEN
SSH_AGENT = '/usr/bin/ssh-agent'
SSH_ADD = '/usr/bin/ssh-add'
SK_FIXTURE_DIR = os.path.join(base.PACKAGES_DIR, 'hd-base', 'tests')

# The fake ssh-keygen -Y sign: it signs stdin with the fake key pickled in <dir>/<key name>.key,
# whose counter it keeps there, and logs the name of the key. The file <dir>/<key name>.mode makes
# it fail as a key that is not plugged in (absent), or wait for a touch that never comes (untouched),
# in a child as ssh-keygen waits in ssh-sk-helper, whose pid it writes into <dir>/helper.pid.
FAKE_KEYGEN = """#!{python}
import fcntl, os, pickle, subprocess, sys, time
sys.path.insert(0, {fixture!r})
directory = {directory!r}
arguments = sys.argv[1:]
assert arguments[:2] == ["-Y", "sign"], arguments
path = arguments[arguments.index("-f") + 1]
namespace = arguments[arguments.index("-n") + 1]
name = os.path.basename(path)
message = sys.stdin.buffer.read()
with open(os.path.join(directory, "calls"), "a") as f:
    environment = [str(os.environ.get("SSH_AUTH_SOCK")), repr(os.environ.get("SSH_ASKPASS"))]
    f.write(" ".join([name] + environment) + "\\n")
mode = ""
if os.path.exists(os.path.join(directory, name + ".mode")):
    mode = open(os.path.join(directory, name + ".mode")).read().strip()
if mode == "absent":
    print("Signing failed: device not found", file=sys.stderr)
    sys.exit(255)
if mode == "untouched":
    helper = subprocess.Popen(["sleep", "60"])
    open(os.path.join(directory, "helper.pid"), "w").write(str(helper.pid))
    helper.wait()
    sys.exit(255)
time.sleep(float(os.environ.get("FAKE_TOUCH_SECONDS", "0")))
with open(os.path.join(directory, name + ".key"), "rb+") as f:
    fcntl.flock(f, fcntl.LOCK_EX)
    key = pickle.load(f)
    signature = key.sign(message, namespace)
    f.seek(0)
    f.truncate()
    pickle.dump(key, f)
sys.stdout.write(signature)
"""

FAKE_ASKPASS = """#!/bin/sh
echo "$SSH_ASKPASS_PROMPT $*" >> {log}
"""


class Session(base.Owner):
    """The owner's ~/.ssh with the FIDO2 key id_sk, a fake key enrolled as rsq@fido-a with its
    login certificate, the session agent in runtime/, and the fakes."""

    HASHES = ['%040x' % number for number in range(1, 17)]

    def setUp(self):
        super().setUp()
        self.fakes = self.path('fakes')
        os.makedirs(self.fakes)
        self.keygen = self.path('fakes', 'ssh-keygen')
        with open(self.keygen, 'w') as f:
            f.write(FAKE_KEYGEN.format(python=sys.executable, fixture=SK_FIXTURE_DIR, directory=self.fakes))
        os.chmod(self.keygen, 0o755)
        self.askpass_log = self.path('fakes', 'askpass.log')
        self.askpass = self.path('fakes', 'hd-askpass')
        with open(self.askpass, 'w') as f:
            f.write(FAKE_ASKPASS.format(log=self.askpass_log))
        os.chmod(self.askpass, 0o755)
        self.keys = {}
        self.fido_key('id_sk', 'fido-a')
        self.assertEqual(self.certs().renew(['id_sk']), 0)
        # A short path: the path of a Unix socket has at most 107 bytes.
        self.runtime_tmp = tempfile.TemporaryDirectory(prefix='hd-rt-')
        self.addCleanup(self.runtime_tmp.cleanup)
        self.runtime = self.runtime_tmp.name
        self.agent_socket = os.path.join(self.runtime, ssh_cert.AGENT_SOCKET)
        self.agent = self.start_agent(self.agent_socket)

    def fido_key(self, name, key_name):
        """A fake FIDO2 key in ~/.ssh: a key handle, its public key, and the key for the fake
        ssh-keygen; enrolled as rsq@<key_name>."""
        key = FakeSecurityKey(comment=f'{USER}@{key_name}')
        self.keys[name] = key
        with open(os.path.join(self.ssh_dir, name), 'w') as f:
            f.write('a key handle\n')
        with open(os.path.join(self.ssh_dir, name + '.pub'), 'w') as f:
            f.write(key.public_key + '\n')
        with open(os.path.join(self.fakes, name + '.key'), 'wb') as f:
            pickle.dump(key, f)
        self.ask('enrol-key', {'key_id': f'{USER}@{key_name}', 'public_key': key.public_key})
        return key

    def mode(self, name, mode):
        with open(os.path.join(self.fakes, name + '.mode'), 'w') as f:
            f.write(mode)

    def start_agent(self, path):
        agent = subprocess.Popen([SSH_AGENT, '-D', '-a', path], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)

        def stop():
            agent.terminate()
            agent.wait()
        self.addCleanup(stop)
        for _ in range(100):
            if os.path.exists(path):
                break
            time.sleep(0.05)
        return agent

    def run_command(self, command, **arguments):
        if command[0] in (ssh_cert.SYSTEMCTL, ssh_cert.SYSTEMD_RUN):
            return subprocess.CompletedProcess(command, 0)
        return subprocess.run(command, **arguments)

    def session_certs(self, ssh=None, **arguments):
        values = dict(run=self.run_command, runtime_dir=self.runtime, ssh_keygen=self.keygen,
                      askpass=self.askpass, config_file=self.client_config)
        values.update(arguments)
        certs = self.certs(**values)
        certs.ssh_process = lambda: ssh
        return certs

    def hook(self, number=0, **arguments):
        certs = self.session_certs(**arguments)
        self.assertEqual(certs.hook(self.HASHES[number]), 1)
        return certs.out.getvalue()

    def signs(self):
        """The keys the fake ssh-keygen was asked to sign with, one per touch."""
        try:
            with open(os.path.join(self.fakes, 'calls')) as f:
                return [line.split()[0] for line in f]
        except FileNotFoundError:
            return []

    def held(self, path=None):
        """The certificates the agent holds, as ssh-add -L lists them."""
        environment = dict(os.environ, SSH_AUTH_SOCK=path or self.agent_socket)
        result = subprocess.run([SSH_ADD, '-L'], env=environment, capture_output=True, text=True)
        if result.returncode != 0:
            return []
        return [estate.ssh_certificate_info(line) for line in result.stdout.splitlines()
                if '-cert-v01@openssh.com ' in line]

    @staticmethod
    def issue(certs, request, signature):
        """The answer of hd-ssh-renew to a signed session request."""
        return certs.ask_line(json.dumps({'type': 'session', 'request': request, 'signature': signature}), 10)

    def signed_request(self, name='id_sk', key_name='fido-a', public_key=None, **sign):
        if public_key is None:
            public_key = ssh_cert.SessionKey().line
        request = session_request.new(f'{USER}@{key_name}', public_key)
        signature = self.keys[name].sign(session_request.canonical(request),
                                         session_request.namespace(DOMAIN), **sign)
        return request, signature


class TestSessionService(Session):

    def test_the_check(self):
        answer, journal = self.ask_service(b'{"type": "check"}\n')
        self.assertEqual(answer, {'check': 'ok'})
        self.assertIn(f'uid {os.getuid()}', journal)
        self.assertIn('check of the issuer: ok', journal)

    def test_the_check_of_an_issuer_that_cannot_be_reached(self):
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        answer, _ = self.ask_service(b'{"type": "check"}\n', renewer=self.renewer(port=port))
        self.assertEqual(answer['error'], 'unreachable')

    def test_a_session_certificate(self):
        request, signature = self.signed_request()
        line = json.dumps({'type': 'session', 'request': request, 'signature': signature})
        answer, journal = self.ask_service((line + '\n').encode())
        info = estate.ssh_certificate_info(answer['certificate'])
        self.assertEqual((info['key_id'], info['principals']), (f'session:{USER}@fido-a', [USER]))
        self.assertEqual(info['public_key'], request['public_key'])
        self.assertEqual(answer['not_after'], info['not_after'])
        self.assertLessEqual(info['not_after'] - time.time(), 121)
        self.assertIn(f'session of {USER}@fido-a for SHA256:', journal)
        self.assertIn(f'serial {answer["serial"]}', journal)

    def test_a_refused_session_request(self):
        request, signature = self.signed_request(flags=0)
        line = json.dumps({'type': 'session', 'request': request, 'signature': signature})
        answer, journal = self.ask_service((line + '\n').encode())
        self.assertEqual(answer['error'], 'refused')
        self.assertIn('user-presence flag', answer['message'])
        self.assertIn('refused', journal)

    def test_malformed(self):
        request, signature = self.signed_request()
        for data in ({'type': 'session', 'request': request},
                     {'type': 'session', 'request': dict(request, extra=1), 'signature': signature},
                     {'type': 'session', 'request': request, 'signature': 'no signature'},
                     {'type': 'check', 'more': 1}, {'type': 'other'}, [1]):
            answer, _ = self.ask_service((json.dumps(data) + '\n').encode())
            self.assertEqual(answer['error'], 'bad-request', data)
        answer, _ = self.ask_service(b'{not json\n')
        self.assertEqual(answer['error'], 'bad-request')


class TestSessionKey(unittest.TestCase):

    def test_an_ed25519_key_of_ssh(self):
        key = ssh_cert.SessionKey()
        self.assertEqual((len(key.seed), len(key.public)), (32, 32))
        result = subprocess.run([SSH_KEYGEN, '-l', '-f', '/dev/stdin'], input=key.line + '\n',
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('(ED25519)', result.stdout)
        self.assertNotEqual(ssh_cert.SessionKey().line, key.line)


class TestSshQuery(unittest.TestCase):

    def test_logins_and_queries(self):
        for arguments in (['-G', 'mgr'], ['mgr', '-G'], ['-qG', 'mgr'], ['-O', 'stop', 'mgr'],
                          ['-Ostop', 'mgr'], ['-v', '-O', 'check', 'mgr']):
            self.assertTrue(ssh_cert.ssh_query(arguments), arguments)
        for arguments in (['mgr'], ['-v', 'mgr', 'ls', '-G'], ['-o', 'ControlMaster=no', 'mgr'],
                          ['-i', '-G', 'mgr'], ['-l', 'O', 'mgr'], ['-oGlobalKnownHostsFile=x', 'mgr'],
                          ['-J', 'ca', 'mgr', 'uptime'], ['--', '-G']):
            self.assertFalse(ssh_cert.ssh_query(arguments), arguments)


class TestHookSession(Session):

    def test_one_touch_for_several_hosts(self):
        output = self.hook(0)
        self.assertEqual(self.signs(), ['id_sk'])
        self.assertIn('waits for a touch of the security key id_sk', output)
        self.assertIn('session certificate serial', output)
        held = self.held()
        self.assertEqual(len(held), 1)
        self.assertEqual((held[0]['key_id'], held[0]['principals']), (f'session:{USER}@fido-a', [USER]))
        # The notice of hd-askpass, with the fingerprint of the key.
        with open(self.askpass_log) as f:
            notice = f.read()
        fingerprint = ca_request.key_fingerprint(self.keys['id_sk'].public_key)
        self.assertEqual(notice, f'none Confirm user presence for key ED25519-SK {fingerprint}\n')
        # New connections to other hosts cost no touch: never extended, never asked for again.
        for number in (1, 2, 3):
            self.assertEqual(self.hook(number), '')
        self.assertEqual(self.signs(), ['id_sk'])
        self.assertEqual(len(self.held()), 1)
        # The key handle signs, not a key of an agent, and ssh-keygen shows no notice of its own.
        with open(os.path.join(self.fakes, 'calls')) as f:
            self.assertEqual(f.read().split()[1:], ['None', "''"])

    def test_the_key_only_in_the_session_agent(self):
        owner_socket = os.path.join(self.runtime, 'owner-agent.sock')
        self.start_agent(owner_socket)
        before = sorted(os.listdir(self.ssh_dir))
        with unittest.mock.patch.dict(os.environ, {'SSH_AUTH_SOCK': owner_socket}):
            self.hook(0)
        self.assertEqual(len(self.held()), 1)
        self.assertEqual(self.held(owner_socket), [])
        self.assertEqual(sorted(os.listdir(self.ssh_dir)), before)
        self.assertEqual(sorted(os.listdir(self.runtime)),
                         sorted([ssh_cert.AGENT_SOCKET, ssh_cert.LOCK_FILE, 'owner-agent.sock']))

    def test_the_key_signs_as_the_certificate_says(self):
        """The agent signs with the certificate, and the signature verifies by the user CA for the
        principal of the owner, so the key it holds is the key of the certificate."""
        self.hook(0)
        result = subprocess.run([SSH_ADD, '-L'], env=dict(os.environ, SSH_AUTH_SOCK=self.agent_socket),
                                capture_output=True, text=True, check=True)
        certificate = self.path('session-cert.pub')
        with open(certificate, 'w') as f:
            f.write(result.stdout)
        message = self.path('message')
        with open(message, 'w') as f:
            f.write('hello')
        subprocess.run([SSH_KEYGEN, '-q', '-Y', 'sign', '-f', certificate, '-n', 'test', message],
                       env=dict(os.environ, SSH_AUTH_SOCK=self.agent_socket), check=True,
                       capture_output=True)
        signers = self.path('allowed_signers')
        with open(self.anchors.path(estate.SSH_CA['user'])) as f, open(signers, 'w') as out:
            for line in f:
                if line.strip() and not line.startswith('#'):
                    out.write(f'{USER} cert-authority {line}')
        with open(message, 'rb') as f:
            subprocess.run([SSH_KEYGEN, '-Y', 'verify', '-f', signers, '-I', USER, '-n', 'test', '-s',
                            message + '.sig'], stdin=f, check=True, capture_output=True)

    def test_gone_from_the_agent_when_its_time_is_up(self):
        """A session certificate added for a second, as the hook adds one for the time left."""
        certs = self.session_certs()
        session_key = ssh_cert.SessionKey()
        request, signature = self.signed_request(public_key=session_key.line)
        answer = self.issue(certs, request, signature)
        blob = base64.b64decode(answer['certificate'].split()[1])
        ssh_cert.Agent(self.agent_socket).add_certificate(blob, session_key.public, session_key.seed,
                                                          'test', 1)
        self.assertEqual(len(self.held()), 1)
        time.sleep(2.2)
        self.assertEqual(self.held(), [])

    def test_the_lifetime_is_the_time_left(self):
        added = []
        real = ssh_cert.Agent.add_certificate

        def add_certificate(agent, blob, public, seed, comment, lifetime):
            added.append(lifetime)
            return real(agent, blob, public, seed, comment, lifetime)
        with unittest.mock.patch.object(ssh_cert.Agent, 'add_certificate', add_certificate):
            self.hook(0)
        info = self.held()[0]
        self.assertLessEqual(abs(added[0] - (info['not_after'] - time.time())), 2)
        self.assertLessEqual(added[0], 120)

    def test_none_when_a_master_carries_the_connection(self):
        with open(os.path.join(self.runtime, f'ssh-{self.HASHES[0]}'), 'w'):
            pass
        self.assertEqual(self.hook(0), '')
        self.assertEqual(self.signs(), [])

    def test_none_when_ssh_logs_in_nowhere(self):
        for arguments in (['-G', f'mgr.{DOMAIN}'], ['-O', 'check', f'mgr.{DOMAIN}']):
            self.assertEqual(self.hook(0, ssh=(os.getpid(), arguments)), '')
        self.assertEqual(self.signs(), [])
        self.hook(0, ssh=(os.getpid(), [f'mgr.{DOMAIN}']))
        self.assertEqual(self.signs(), ['id_sk'])

    def test_none_without_a_fido2_key_with_a_login_certificate(self):
        os.remove(os.path.join(self.ssh_dir, 'id_sk-cert.pub'))
        self.assertEqual(self.hook(0), '')
        self.assertEqual(self.signs(), [])

    def test_the_first_key_that_is_plugged_in(self):
        self.fido_key('id_sk_b', 'fido-b')
        self.assertEqual(self.certs().renew(['id_sk_b']), 0)
        with open(os.path.join(self.ssh_dir, ssh_cert.IDENTITIES), 'w') as f:
            f.write('IdentityFile ~/.ssh/id_sk_b\nIdentityFile ~/.ssh/id_sk\n')
        self.mode('id_sk_b', 'absent')
        output = self.hook(0)
        self.assertEqual(self.signs(), ['id_sk_b', 'id_sk'])
        self.assertEqual(self.held()[0]['key_id'], f'session:{USER}@fido-a')
        self.assertIn('session certificate serial', output)

    def test_no_key_plugged_in(self):
        self.mode('id_sk', 'absent')
        output = self.hook(0)
        self.assertIn('no security key signed: id_sk: Signing failed: device not found', output)
        self.assertIn('ssh uses the security key', output)
        self.assertEqual(self.held(), [])

    def test_the_issuer_down(self):
        """hd-ssh-renew that does not answer, as with ca stopped: no touch is asked for."""
        silent = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        silent.bind(self.path('silent.sock'))
        silent.listen(1)
        self.addCleanup(silent.close)
        start = time.monotonic()
        output = self.hook(0, socket_path=self.path('silent.sock'))
        self.assertLess(time.monotonic() - start, ssh_cert.HOOK_SECONDS + 0.5)
        self.assertIn('no session certificate: hd-ssh-renew gave no answer within', output)
        self.assertEqual(self.signs(), [])
        self.assertTrue(os.path.exists(os.path.join(self.runtime, ssh_cert.FAILED_FILE)))

    def test_an_issuer_that_cannot_be_reached(self):
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            self.port = probe.getsockname()[1]
        output = self.hook(0)
        self.assertIn('the issuer does not answer: unreachable', output)
        self.assertEqual(self.signs(), [])

    def test_no_touch_in_time(self):
        self.mode('id_sk', 'untouched')
        with unittest.mock.patch.object(ssh_cert, 'TOUCH_SECONDS', 1):
            start = time.monotonic()
            output = self.hook(0)
        self.assertLess(time.monotonic() - start, 5)
        self.assertIn('no touch of the security key within 1 seconds', output)
        self.assertEqual(self.held(), [])
        # The process that waited for the key is gone with ssh-keygen.
        with open(os.path.join(self.fakes, 'helper.pid')) as f:
            helper = int(f.read())
        for _ in range(50):
            if not os.path.exists(f'/proc/{helper}') or open(f'/proc/{helper}/stat').read().split()[2] == 'Z':
                break
            time.sleep(0.05)
        else:
            self.fail('the helper of ssh-keygen still runs')

    def test_a_session_certificate_after_a_failure(self):
        """A failure is no reason to fail the connections that start after it."""
        self.mode('id_sk', 'absent')
        self.hook(0)
        os.remove(os.path.join(self.fakes, 'id_sk.mode'))
        time.sleep(0.05)
        self.hook(1)
        self.assertEqual(self.signs(), ['id_sk', 'id_sk'])
        self.assertEqual(len(self.held()), 1)
        self.assertFalse(os.path.exists(os.path.join(self.runtime, ssh_cert.FAILED_FILE)))

    def test_without_the_session_agent(self):
        self.agent.terminate()
        self.agent.wait()
        output = self.hook(0)
        self.assertIn('hd-session-agent.service does not run', output)
        self.assertEqual(self.signs(), [])


class TestLock(Session):
    """Connections that start together."""

    def together(self, count, **arguments):
        outputs = [None] * count
        start = threading.Barrier(count)

        def connect(number):
            certs = self.session_certs(**arguments)
            start.wait()
            certs.hook(self.HASHES[number])
            outputs[number] = certs.out.getvalue()
        threads = [threading.Thread(target=connect, args=(number,)) for number in range(count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return outputs

    def test_one_touch_for_many_hosts_at_once(self):
        with unittest.mock.patch.dict(os.environ, {'FAKE_TOUCH_SECONDS': '1'}):
            outputs = self.together(8)
        self.assertEqual(self.signs(), ['id_sk'])
        self.assertEqual(len(self.held()), 1)
        self.assertEqual(sum('session certificate serial' in output for output in outputs), 1)
        self.assertEqual([output for output in outputs if 'no session certificate' in output], [])

    def test_after_a_failure_the_others_fall_back(self):
        self.mode('id_sk', 'absent')
        # Without the pid of ssh, as here, each lets the lock go at once.
        outputs = self.together(4)
        # One asked the key; the others saw it fail, and asked nothing.
        self.assertEqual(self.signs(), ['id_sk'])
        self.assertEqual(sum('no session certificate' in output for output in outputs), 1)

    def test_one_at_a_time(self):
        """A connection that falls back keeps the lock until its master is there, or its ssh is
        gone."""
        sleeper = subprocess.Popen(['sleep', '30'])
        self.addCleanup(sleeper.wait)
        self.addCleanup(sleeper.kill)
        certs = self.session_certs()
        control = os.path.join(self.runtime, 'ssh-master')
        certs.hold(certs.lock(1), control, sleeper.pid)
        self.assertIsNone(certs.lock(0.3))
        with open(control, 'w'):
            pass
        descriptor = certs.lock(2)
        self.assertIsNotNone(descriptor)
        os.close(descriptor)
        os.remove(control)
        certs.hold(certs.lock(1), control, sleeper.pid)
        self.assertIsNone(certs.lock(0.3))
        sleeper.kill()
        sleeper.wait()
        descriptor = certs.lock(2)
        self.assertIsNotNone(descriptor)
        os.close(descriptor)

    def test_without_ssh_the_lock_is_let_go(self):
        certs = self.session_certs()
        certs.hold(certs.lock(1), os.path.join(self.runtime, 'ssh-master'), None)
        descriptor = certs.lock(0.1)
        self.assertIsNotNone(descriptor)
        os.close(descriptor)

    def test_a_lock_held_too_long(self):
        certs = self.session_certs()
        descriptor = certs.lock(1)
        self.addCleanup(os.close, descriptor)
        with unittest.mock.patch.object(ssh_cert, 'LOCK_SECONDS', 0.3):
            output = self.hook(0)
        self.assertIn('another connection held the lock for 0.3 seconds', output)
        self.assertEqual(self.signs(), [])


class TestSessionChecks(Session):
    """Session certificates that do not check: nothing goes into the agent."""

    def answer_with(self, make):
        """The hook, with an answer of hd-ssh-renew to the session request made by make from the
        real one and the request. Returns the output."""
        certs = self.session_certs()
        real = certs.ask_line

        def ask_line(line, seconds):
            answer = real(line, seconds)
            asked = json.loads(line)
            if asked.get('type') == 'session':
                answer = {'certificate': make(answer['certificate'], asked['request'])}
            return answer
        certs.ask_line = ask_line
        certs.hook(self.HASHES[0])
        self.assertEqual(self.held(), [])
        return certs.out.getvalue()

    def sign(self, public_key, ca='other-ca', key_id=f'session:{USER}@fido-a', principals=USER):
        if not os.path.exists(self.path(ca)):
            subprocess.run([SSH_KEYGEN, '-q', '-t', 'ed25519', '-N', '', '-f', self.path(ca)], check=True)
        work = tempfile.mkdtemp(dir=self.dir)
        with open(os.path.join(work, 'key.pub'), 'w') as f:
            f.write(public_key + '\n')
        subprocess.run([SSH_KEYGEN, '-q', '-s', self.path(ca), '-I', key_id, '-n', principals,
                        '-V', '-1m:+2m', os.path.join(work, 'key.pub')], check=True)
        with open(os.path.join(work, 'key-cert.pub')) as f:
            return f.read().strip()

    def test_an_untrusted_ca(self):
        output = self.answer_with(lambda real, request: self.sign(request['public_key']))
        self.assertIn('not signed by a CA key of', output)

    def test_a_certificate_of_another_key(self):
        output = self.answer_with(lambda real, request: self.sign(ssh_cert.SessionKey().line))
        self.assertIn('not for the session key', output)

    def test_the_login_certificate_is_no_session_certificate(self):
        def login(real, request):
            with open(os.path.join(self.ssh_dir, 'id_sk-cert.pub')) as f:
                return f.read().strip()
        self.assertIn('not for the session key', self.answer_with(login))

    def test_no_certificate_at_all(self):
        self.assertIn('ssh-keygen cannot read the session certificate',
                      self.answer_with(lambda real, request: 'not a certificate'))

    def test_not_valid_now(self):
        certs = self.session_certs(offset=3600)
        session_key = ssh_cert.SessionKey()
        request, signature = self.signed_request(public_key=session_key.line)
        answer = self.issue(certs, request, signature)
        login = self.certificate('id_sk')
        with self.assertRaises(ssh_cert.CertError) as raised:
            certs.check_session(answer['certificate'], session_key, login)
        self.assertIn('not valid now', str(raised.exception))

    def test_checked_as_the_login_certificate_says(self):
        certs = self.session_certs()
        session_key = ssh_cert.SessionKey()
        request, signature = self.signed_request(public_key=session_key.line)
        answer = self.issue(certs, request, signature)
        login = self.certificate('id_sk')
        self.assertEqual(certs.check_session(answer['certificate'], session_key, login)['key_id'],
                         f'session:{USER}@fido-a')
        with self.assertRaises(ssh_cert.CertError) as raised:
            certs.check_session(answer['certificate'], session_key, dict(login, key_id=f'{USER}@fido-b'))
        self.assertIn(f'not session:{USER}@fido-b', str(raised.exception))


if __name__ == '__main__':
    unittest.main()
