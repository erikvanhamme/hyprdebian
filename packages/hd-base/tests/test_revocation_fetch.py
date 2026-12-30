# Tests for hd-revocation-fetch, on the test estate of estate_fixture: the issuer of hd-ca on
# localhost and a system enrolled there. They cover doing nothing without the anchors, the estate
# root in the store of the system, a revocation that reaches the system in one run, the version
# checks (a list replayed by a fake server is not kept, nor a list that is no list), the reload
# after a new CRL file, and the lists that stay when the issuer cannot be reached; and after a new
# user KRL, the end of the ssh connections whose login it revokes (REV-10): what a KRL revokes, the
# logins of sshd, the processes that still hold them, and a connection to a real sshd ended. And the
# list of hosts (SSH-19): taken when it changed, a host cut off gone at the next run, and the list
# held kept when the issuer cannot be reached, answers 404 or sends a line that is no host name.

import io
import json
import os
import pwd
import re
import signal
import socket
import subprocess
import tempfile
import time
import unittest

import estate_fixture
from estate_fixture import DOMAIN, Estate, FakeIssuer, Reloads, estate

fetch_module = estate_fixture.load_command('hd-revocation-fetch')


class Fetching(Estate):

    def fetch(self, port=None, anchors=None, ended=()):
        """One run of hd-revocation-fetch on client, which ends the Logins of ended after a new user
        KRL. Returns the exit code and the output."""
        self.reloads = Reloads()
        self.ended_with = []

        def end_sessions(path):
            self.ended_with.append(path)
            return list(ended)

        out = io.StringIO()
        fetch = fetch_module.Fetch(anchors or self.anchors, self.client_config,
                                   store_file=self.path("client", "store", "estate-root.crt"),
                                   address="127.0.0.1", port=port or self.port, update="/bin/true",
                                   reload=self.reloads, end_sessions=end_sessions, out=out)
        code = fetch.run()
        return code, out.getvalue()

    def lists(self):
        return {name: self.read("client", "ca", name) for name in estate.LISTS}

    def revoked_serials(self):
        serials = set()
        for block in estate.pem_blocks(self.read("client", "ca", "crl.pem"), "X509 CRL"):
            text = estate.openssl(["crl", "-noout", "-text"], input=block)
            serials |= {format(int(serial, 16), "x")
                        for serial in re.findall(r"Serial Number: ([0-9A-F]+)", text)}
        return serials

    def machine_serial(self):
        return estate.x509_info(self.read("client", "ca", "machine", "certificate.pem").decode())["serial"]


class TestWithoutAnchors(Fetching):

    def test_does_nothing(self):
        empty = tempfile.mkdtemp(dir=self.dir)
        code, out = self.fetch(anchors=estate.Anchors(empty))
        self.assertEqual(code, 0)
        self.assertIn("not in an estate", out)
        self.assertEqual(os.listdir(empty), [])
        self.assertFalse(os.path.exists(self.path("client", "store")))
        self.assertEqual(self.reloads.units, [])


class TestFetch(Fetching):

    def test_the_newest_already(self):
        before = self.lists()
        code, out = self.fetch()
        self.assertEqual(code, 0, out)
        self.assertIn("are the newest", out)
        self.assertEqual(self.lists(), before)
        self.assertEqual(self.reloads.units, [])
        self.assertEqual(self.ended_with, [])

    def test_a_new_user_krl_ends_the_sessions_it_revokes(self):
        _, public = self.ssh_key("owner-key")
        self.issuer.revoke_key(public, "console", krl="user")
        login = fetch_module.Login(4242, 0, "rsq", "10.29.0.14", 50000, "SHA256:" + "A" * 43,
                                   "rsq@key-a", 7, "SHA256:" + "B" * 43)
        code, out = self.fetch(ended=[login])
        self.assertEqual(code, 0, out)
        self.assertIn("user.krl: took krl_version", out)
        self.assertEqual(self.ended_with, [self.path("client", "ca", "user.krl")])
        self.assertIn("Ended the ssh connection of rsq from 10.29.0.14 port 50000 (PID 4242, key "
                      f"SHA256:{'A' * 43}, Key ID rsq@key-a, serial 7): the user KRL revokes it.", out)

    def test_root_in_the_store(self):
        self.fetch()
        self.assertEqual(self.read("client", "store", "estate-root.crt"),
                         self.read("client", "ca", "estate-root.pem"))

    def test_a_cut_off_reaches_the_system_in_one_run(self):
        serial = self.machine_serial()
        self.assertNotIn(serial, self.revoked_serials())
        answer = self.cut_off()
        code, out = self.fetch()
        self.assertEqual(code, 0, out)
        self.assertIn(serial, self.revoked_serials())
        self.assertEqual(self.lists(), {name: self.read("state", name) for name in estate.LISTS})
        self.assertIn(f"crl.pem: took CRL Number {answer['crl_number']}", out)
        self.assertIn(f"host.krl: took krl_version {answer['krl_version']}", out)
        # The host key of client is in the host KRL now: ssh-keygen -Q says so.
        result = subprocess.run(["ssh-keygen", "-Q", "-f", self.path("client", "ca", "host.krl"),
                                 self.path("client", "ssh", "ssh_host_ed25519_key.pub")],
                                capture_output=True, text=True)
        self.assertIn("REVOKED", result.stdout)
        self.assertEqual(self.reloads.units, fetch_module.CRL_UNITS)
        # Mode 0644, and no temporary file left.
        self.assertEqual(os.stat(self.path("client", "ca", "crl.pem")).st_mode & 0o777, 0o644)
        self.assertEqual(sorted(os.listdir(self.path("client", "ca"))),
                         sorted(["estate-root.pem", "host-ca.pub", "user-ca.pub", "crl.pem",
                                 "host.krl", "user.krl", "hosts", "machine"]))

    def test_a_replay_is_not_kept(self):
        old = {name: self.read("state", name) for name in estate.LISTS}
        self.cut_off()
        self.assertEqual(self.fetch()[0], 0)
        new = self.lists()
        fake = FakeIssuer(self, old)
        code, out = self.fetch(port=fake.port)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.lists(), new)
        for name in estate.LISTS:
            self.assertRegex(out, rf"{re.escape(name)}: refused .*older than")
        self.assertNotIn("are the newest", out)
        self.assertEqual(self.reloads.units, [])

    def test_a_list_that_is_none_is_refused(self):
        before = self.lists()
        fake = FakeIssuer(self, {"crl.pem": b"not a CRL\n", "host.krl": b"SSHKRL\n\0junk",
                                 "user.krl": self.read("state", "user.krl")})
        code, out = self.fetch(port=fake.port)
        self.assertEqual(code, 1)
        self.assertIn("crl.pem: refused the list", out)
        self.assertIn("host.krl: refused the list", out)
        self.assertEqual(self.lists(), before)

    def test_a_crl_file_of_another_root_is_refused(self):
        other = estate_fixture.hd_ca_vault.Vault(self.path("other-vault"))
        other.init(DOMAIN)
        with open(self.path("other-vault", "root-crl.pem"), "rb") as f:
            foreign = f.read()
        fake = FakeIssuer(self, {"crl.pem": foreign, "host.krl": self.read("state", "host.krl"),
                                 "user.krl": self.read("state", "user.krl")})
        before = self.read("client", "ca", "crl.pem")
        code, out = self.fetch(port=fake.port)
        self.assertEqual(code, 1)
        self.assertIn("no CRL signed by the estate root", out)
        self.assertEqual(self.read("client", "ca", "crl.pem"), before)

    def test_unreachable_keeps_the_lists(self):
        before = self.lists()
        with socket.socket() as closed:
            closed.bind(("127.0.0.1", 0))
            port = closed.getsockname()[1]
        self.write(os.path.join("client", "ca", "hosts"), b"ca\nclient\n")
        code, out = self.fetch(port=port)
        self.assertEqual(code, 0)
        self.assertIn("Kept the lists this system holds", out)
        self.assertEqual(self.lists(), before)
        self.assertEqual(self.read("client", "ca", "hosts"), b"ca\nclient\n")

    def test_a_server_the_root_does_not_trust(self):
        # The issuer, checked against the root of another estate: TLS refuses it, the lists stay.
        before = self.lists()
        vault = estate_fixture.hd_ca_vault.Vault(self.path("other-vault"))
        vault.init(DOMAIN)
        self.write(os.path.join("client", "ca", "estate-root.pem"), self.read("other-vault", "root.pem"))
        code, out = self.fetch()
        self.assertEqual(code, 0)
        self.assertIn("Kept the lists", out)
        self.assertIn("CERTIFICATE_VERIFY_FAILED", out)
        self.assertEqual(self.lists(), before)

    def test_domain_not_set(self):
        self.write(os.path.join("client", "config.json"), "{}")
        code, out = self.fetch()
        self.assertEqual(code, 1)
        self.assertIn("the estate domain is not set", out)


class TestHosts(Fetching):
    """The list of hosts of GET /hosts, in client/ca/hosts (SSH-19)."""

    def hosts_path(self):
        return self.path("client", "ca", "hosts")

    def current_lists(self, **extra):
        files = {name: self.read("state", name) for name in estate.LISTS}
        files.update(extra)
        return files

    def test_the_list_is_taken(self):
        self.assertFalse(os.path.exists(self.hosts_path()))
        code, out = self.fetch()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read("client", "ca", "hosts"), b"ca\nclient\n")
        self.assertEqual(os.stat(self.hosts_path()).st_mode & 0o777, 0o644)
        self.assertIn("hosts: took the list of 2 hosts: added ca, client.", out)
        self.assertIn("are the newest", out)

    def test_the_same_list_changes_nothing(self):
        self.assertEqual(self.fetch()[0], 0)
        inode = os.stat(self.hosts_path()).st_ino
        code, out = self.fetch()
        self.assertEqual(code, 0, out)
        self.assertEqual(os.stat(self.hosts_path()).st_ino, inode)
        self.assertNotIn("hosts:", out)

    def test_a_host_cut_off_is_gone_at_the_next_run(self):
        self.assertEqual(self.fetch()[0], 0)
        self.cut_off()
        code, out = self.fetch()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read("client", "ca", "hosts"), b"ca\n")
        self.assertIn("hosts: took the list of 1 host: removed client.", out)

    def test_an_issuer_without_the_list_keeps_the_list_held(self):
        self.write(os.path.join("client", "ca", "hosts"), b"ca\nclient\n")
        fake = FakeIssuer(self, self.current_lists())
        code, out = self.fetch(port=fake.port)
        self.assertEqual(code, 0, out)
        self.assertIn("answered 404, an issuer older than 2.46", out)
        self.assertEqual(self.read("client", "ca", "hosts"), b"ca\nclient\n")

    def test_no_list_held_and_none_served(self):
        fake = FakeIssuer(self, self.current_lists())
        code, out = self.fetch(port=fake.port)
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.exists(self.hosts_path()))

    def test_a_line_that_is_no_host_name_refuses_the_list(self):
        self.write(os.path.join("client", "ca", "hosts"), b"ca\nclient\n")
        for answer in (b"ca\nmeta bunker\n", b"ca\nHost *\n", b"ca\n\nclient\n", b"ca\nclient",
                       b"ca\r\nclient\r\n", b"-ca\n", b"ca.hdtest.internal\n", b"caf\xc3\xa9\n"):
            fake = FakeIssuer(self, self.current_lists(hosts=answer))
            code, out = self.fetch(port=fake.port)
            self.assertEqual(code, 1, answer)
            self.assertIn("hosts: refused the list of https://ca.hdtest.internal/hosts, kept the list held", out)
            self.assertEqual(self.read("client", "ca", "hosts"), b"ca\nclient\n", answer)

    def test_an_empty_list(self):
        self.write(os.path.join("client", "ca", "hosts"), b"ca\nclient\n")
        fake = FakeIssuer(self, self.current_lists(hosts=b""))
        code, out = self.fetch(port=fake.port)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read("client", "ca", "hosts"), b"")
        self.assertIn("hosts: took the list of 0 hosts: removed ca, client.", out)


class TestStatus(Fetching):

    def test_status(self):
        out = io.StringIO()
        fetch_module.Fetch(self.anchors, self.client_config, out=out).status()
        self.assertRegex(out.getvalue(), r"crl\.pem: CRL Number \d+ \(of the root 1\)")
        self.assertRegex(out.getvalue(), r"host\.krl: krl_version \d+")
        self.assertIn(f"{self.path('client', 'ca', 'hosts')}: none", out.getvalue())
        self.assertEqual(self.fetch()[0], 0)
        out = io.StringIO()
        fetch_module.Fetch(self.anchors, self.client_config, out=out).status()
        self.assertRegex(out.getvalue(), rf"{re.escape(self.path('client', 'ca', 'hosts'))}: 2 hosts, "
                                         r"changed \d{4}-\d\d-\d\d \d\d:\d\d:\d\d \S+\n")


SSHD = "/usr/sbin/sshd"
SSH = "/usr/bin/ssh"
SSH_KEYGEN = "/usr/bin/ssh-keygen"


def keygen(*arguments):
    subprocess.run([SSH_KEYGEN, "-q", *arguments], check=True, capture_output=True)


def fingerprint(path):
    result = subprocess.run([SSH_KEYGEN, "-l", "-E", "sha256", "-f", path], check=True,
                            capture_output=True, text=True)
    return result.stdout.split()[1]


class Keys(unittest.TestCase):
    """Keys and CAs made with ssh-keygen in a temporary folder."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="hd-revocation-")
        self.addCleanup(subprocess.run, ["rm", "-rf", self.dir])

    def path(self, name):
        return os.path.join(self.dir, name)

    def key(self, name):
        keygen("-t", "ed25519", "-N", "", "-f", self.path(name))
        return fingerprint(self.path(name + ".pub"))

    def krl(self, lines, ca=None, version=1):
        with open(self.path("spec"), "w") as f:
            f.write("".join(line + "\n" for line in lines))
        arguments = ["-k", "-f", self.path("krl"), "-z", str(version)]
        if ca is not None:
            arguments += ["-s", self.path(ca + ".pub")]
        keygen(*arguments, self.path("spec"))
        return estate.krl_contents(self.path("krl"))


class TestKrl(Keys):

    def test_empty(self):
        keygen("-k", "-f", self.path("krl"), "-z", "1")
        krl = estate.krl_contents(self.path("krl"))
        self.assertFalse(krl.revokes("SHA256:" + "A" * 43, 1, "rsq@key-a", "SHA256:" + "B" * 43))

    def test_a_key(self):
        key, other, ca = self.key("key"), self.key("other"), self.key("ca")
        with open(self.path("key.pub")) as f:
            krl = self.krl([f.read().strip()])
        # The key itself, so also every certificate of it, of any CA (REV-3).
        self.assertTrue(krl.revokes(key))
        self.assertTrue(krl.revokes(key, 5, "rsq@key-a", ca))
        self.assertFalse(krl.revokes(other, 5, "rsq@key-a", ca))

    def test_a_ca_key(self):
        key, ca = self.key("key"), self.key("ca")
        with open(self.path("ca.pub")) as f:
            krl = self.krl([f.read().strip()])
        self.assertTrue(krl.revokes(key, 5, "rsq@key-a", ca))
        self.assertFalse(krl.revokes(key))

    def test_serials_and_key_ids_of_a_ca(self):
        key, ca, other_ca = self.key("key"), self.key("ca"), self.key("other-ca")
        krl = self.krl(["serial: 7", "serial: 10-20", "id: rsq@key-b"], ca="ca")
        self.assertTrue(krl.revokes(key, 7, "rsq@key-a", ca))
        self.assertTrue(krl.revokes(key, 15, "rsq@key-a", ca))
        self.assertTrue(krl.revokes(key, 1, "rsq@key-b", ca))
        self.assertFalse(krl.revokes(key, 8, "rsq@key-a", ca))
        # Serials and Key IDs count only for their CA, and only for a certificate.
        self.assertFalse(krl.revokes(key, 7, "rsq@key-b", other_ca))
        self.assertFalse(krl.revokes(key))

    def test_not_a_krl(self):
        with open(self.path("krl"), "w") as f:
            f.write("junk\n")
        with self.assertRaises(estate.EstateError):
            estate.krl_contents(self.path("krl"))


CERT_LINE = ("Accepted publickey for rsq from 10.29.0.14 port 51234 ssh2: ED25519-SK-CERT "
             "SHA256:lpQWqg16BlyytdCOi6UdGxsJEFkdTbNEQuK1oDKBOBw ID rsq@fido-a (serial 42) CA ED25519 "
             "SHA256:+sHUV1HLWQIXGekW51xQNsU20oCu96fDwMJU4KiIpB8")


class TestLogins(unittest.TestCase):

    def test_a_certificate(self):
        login = fetch_module.parse_login(CERT_LINE, 99, 1000.5)
        self.assertEqual(login, fetch_module.Login(
            99, 1000.5, "rsq", "10.29.0.14", 51234, "SHA256:lpQWqg16BlyytdCOi6UdGxsJEFkdTbNEQuK1oDKBOBw",
            "rsq@fido-a", 42, "SHA256:+sHUV1HLWQIXGekW51xQNsU20oCu96fDwMJU4KiIpB8"))

    def test_a_key(self):
        login = fetch_module.parse_login(
            "Accepted publickey for rsq from 127.0.0.1 port 54682 ssh2: RSA "
            "SHA256:vS37HSWhLLXxz4XG8oUC9JDTh6zkxB20e9pR/r+n0Lk", 5, 1.0)
        self.assertEqual((login.key, login.key_id, login.serial, login.ca),
                         ("SHA256:vS37HSWhLLXxz4XG8oUC9JDTh6zkxB20e9pR/r+n0Lk", None, None, None))

    def test_other_lines(self):
        for line in ("Accepted password for rsq from 10.29.0.14 port 1 ssh2",
                     "Failed publickey for rsq from 10.29.0.14 port 1 ssh2: ED25519 SHA256:abc",
                     "Disconnected from user rsq 10.29.0.14 port 51234"):
            self.assertIsNone(fetch_module.parse_login(line, 5, 1.0))


class FakeProc:
    """A folder in the form of /proc: the boot time, and per process its name, real uid and start,
    at 100 ticks per second."""

    TICKS = 100
    BOOT = 1_000_000

    def __init__(self, directory):
        self.directory = directory
        with open(os.path.join(directory, "stat"), "w") as f:
            f.write(f"cpu  1 2 3\nbtime {self.BOOT}\nprocesses 5\n")

    def add(self, pid, name, uid, start):
        """A process that started at the Unix time start."""
        folder = os.path.join(self.directory, str(pid))
        os.makedirs(folder)
        ticks = int((start - self.BOOT) * self.TICKS)
        with open(os.path.join(folder, "stat"), "w") as f:
            f.write(f"{pid} ({name}) S 1 " + " ".join(["0"] * 17) + f" {ticks} 0 0\n")
        with open(os.path.join(folder, "status"), "w") as f:
            f.write(f"Name:\t{name}\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\n")


class TestEndSessions(Keys):

    def setUp(self):
        super().setUp()
        self.proc = FakeProc(tempfile.mkdtemp(dir=self.dir))
        self.revoked = self.key("revoked")
        self.kept = self.key("kept")
        with open(self.path("revoked.pub")) as f:
            self.krl([f.read().strip()])
        self.killed = []

    def login(self, pid, key, time=1_000_500):
        return fetch_module.Login(pid, time, "rsq", "10.29.0.14", 50000 + pid, key, "rsq@key-a", 3,
                                  "SHA256:" + "C" * 43)

    def end(self, logins):
        return fetch_module.end_revoked_sessions(
            self.path("krl"), logins=lambda: logins, proc=self.proc.directory,
            kill=lambda pid, sig: self.killed.append((pid, sig)), ticks=FakeProc.TICKS)

    def test_ends_only_the_revoked_logins_that_still_run(self):
        self.proc.add(10, "sshd-session", 0, 1_000_499)
        self.proc.add(11, "sshd-session", 0, 1_000_499)
        self.proc.add(14, "sshd", 0, 1_000_499)
        logins = [self.login(10, self.revoked), self.login(11, self.kept), self.login(12, self.revoked),
                  self.login(14, self.revoked)]
        ended = self.end(logins)
        self.assertEqual([login.pid for login in ended], [10, 14])
        self.assertEqual(self.killed, [(10, signal.SIGTERM), (14, signal.SIGTERM)])

    def test_a_pid_used_again_is_left_alone(self):
        # The process started long after the line: the PID is not the one that logged it.
        self.proc.add(10, "sshd-session", 0, 1_000_500 + fetch_module.START_SLACK + 1)
        self.assertEqual(self.end([self.login(10, self.revoked)]), [])
        self.assertEqual(self.killed, [])

    def test_a_process_of_a_user_or_another_name_is_left_alone(self):
        self.proc.add(10, "sshd-session", 1000, 1_000_499)
        self.proc.add(11, "bash", 0, 1_000_499)
        self.assertEqual(self.end([self.login(10, self.revoked), self.login(11, self.revoked)]), [])
        self.assertEqual(self.killed, [])

    def test_one_process_once(self):
        self.proc.add(10, "sshd-session", 0, 1_000_499)
        self.assertEqual(len(self.end([self.login(10, self.revoked), self.login(10, self.revoked)])), 1)

    def test_the_journal(self):
        # Lines as journalctl --output=json writes them: the logins with a key, and nothing else.
        script = self.path("journalctl")
        lines = [{"MESSAGE": CERT_LINE, "_PID": "77", "__REALTIME_TIMESTAMP": "1000000500000000"},
                 {"MESSAGE": "Server listening on :: port 22.", "_PID": "1", "__REALTIME_TIMESTAMP": "1"},
                 {"MESSAGE": [1, 2, 3], "_PID": "78", "__REALTIME_TIMESTAMP": "2"}]
        with open(script, "w") as f:
            f.write("#!/bin/sh\ncat <<'EOF'\n" + "".join(json.dumps(line) + "\n" for line in lines) + "EOF\n")
        os.chmod(script, 0o755)
        logins = fetch_module.journal_logins(script)
        self.assertEqual([(login.pid, login.time, login.key_id) for login in logins],
                         [(77, 1000000500.0, "rsq@fido-a")])


@unittest.skipUnless(os.path.exists(SSHD), "sshd is not installed")
class TestEndARealSession(Keys):
    """A connection with a certificate to an sshd of the user who runs the tests, ended once its key
    is in the KRL: its login line as sshd writes it, and the sshd-session that holds it."""

    def test_end(self):
        user = pwd.getpwuid(os.getuid()).pw_name
        for name in ("host", "ca", "key"):
            self.key(name)
        keygen("-s", self.path("ca"), "-I", f"{user}@key-a", "-n", user, "-z", "9", "-V", "-5m:+1h",
               self.path("key.pub"))
        keygen("-k", "-f", self.path("krl"), "-z", "1")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with open(self.path("sshd_config"), "w") as f:
            f.write("\n".join([f"Port {port}", "ListenAddress 127.0.0.1", f"HostKey {self.path('host')}",
                               f"PidFile {self.path('sshd.pid')}", "UsePAM no", "StrictModes no",
                               "AuthorizedKeysFile none", f"TrustedUserCAKeys {self.path('ca.pub')}",
                               f"RevokedKeys {self.path('krl')}", "PasswordAuthentication no", ""]))
        server = subprocess.Popen([SSHD, "-D", "-E", self.path("sshd.log"), "-f", self.path("sshd_config")])
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with socket.socket() as connection:
                if connection.connect_ex(("127.0.0.1", port)) == 0:
                    break
            if server.poll() is not None:
                self.skipTest("sshd does not run as this user")
            time.sleep(0.1)
        client = subprocess.Popen([SSH, "-F", "none", "-p", str(port), "-o", "BatchMode=yes",
                                   "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
                                   "-o", "IdentitiesOnly=yes", "-i", self.path("key"), "-o", "LogLevel=ERROR",
                                   f"{user}@127.0.0.1", "sleep 60"], stdin=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
        self.addCleanup(client.wait)
        self.addCleanup(client.kill)

        # The login line, and the sshd-session that sshd started for the connection.
        line = None
        deadline = time.monotonic() + 15
        while line is None and time.monotonic() < deadline:
            with open(self.path("sshd.log")) as f:
                line = next((entry for entry in f.read().splitlines() if entry.startswith("Accepted")), None)
            time.sleep(0.1)
        self.assertIsNotNone(line, "sshd logged no login")
        children = []
        for task in os.listdir(f"/proc/{server.pid}/task"):
            with open(f"/proc/{server.pid}/task/{task}/children") as f:
                children += [int(pid) for pid in f.read().split()]
        self.assertEqual(len(children), 1)
        login = fetch_module.parse_login(line, children[0], time.time())
        self.assertEqual((login.key, login.key_id, login.serial), (fingerprint(self.path("key.pub")), f"{user}@key-a", 9))

        def end():
            return fetch_module.end_revoked_sessions(self.path("krl"), logins=lambda: [login], uid=os.getuid())

        # Not in the KRL: the connection stays.
        self.assertEqual(end(), [])
        self.assertIsNone(client.poll())
        with open(self.path("key.pub")) as f:
            self.krl([f.read().strip()], version=2)
        self.assertEqual(end(), [login])
        client.wait(timeout=15)
        self.assertNotEqual(client.returncode, 0)


class TestReplace(unittest.TestCase):

    def test_atomic_with_the_mode_of_the_old_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "list")
            with open(path, "w") as f:
                f.write("old")
            os.chmod(path, 0o640)
            with open(path) as reader:
                estate.replace_file(path, b"new", 0o644, like=path)
                # A reader of the old file still reads the old one: it was renamed over, not
                # written into.
                self.assertEqual(reader.read(), "old")
            with open(path) as f:
                self.assertEqual(f.read(), "new")
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o640)
            self.assertEqual(os.listdir(directory), ["list"])

    def test_a_failure_leaves_the_old_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "list")
            with open(path, "w") as f:
                f.write("old")
            with self.assertRaises(TypeError):
                estate.replace_file(path, 12345)
            with open(path) as f:
                self.assertEqual(f.read(), "old")
            self.assertEqual(os.listdir(directory), ["list"])


class TestVersions(unittest.TestCase):

    def test_krl_version(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "krl")
            subprocess.run(["ssh-keygen", "-q", "-k", "-f", path, "-z", "42"], check=True)
            with open(path, "rb") as f:
                self.assertEqual(estate.krl_version(f.read()), 42)
        with self.assertRaises(estate.EstateError):
            estate.krl_version(b"SSHKRL\n\0junk")

    def test_newer(self):
        self.assertTrue(estate.newer("host.krl", 5, 4))
        self.assertFalse(estate.newer("host.krl", 4, 4))
        self.assertFalse(estate.newer("host.krl", 3, 4))
        self.assertTrue(estate.newer("host.krl", 0, None))
        # A CRL file: (CRL Number of the issuer, CRL Number of the root). The issuer's must grow,
        # the root's must not go back.
        self.assertTrue(estate.newer("crl.pem", (5, 1), (4, 1)))
        self.assertTrue(estate.newer("crl.pem", (5, 2), (4, 1)))
        self.assertFalse(estate.newer("crl.pem", (4, 2), (4, 1)))
        self.assertFalse(estate.newer("crl.pem", (5, 1), (4, 2)))
        self.assertTrue(estate.newer("crl.pem", (1, 1), None))


if __name__ == '__main__':
    unittest.main()
