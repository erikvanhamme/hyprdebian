# Tests for hd-manager cut-off and revoke-key, against the real issuer of packages/hd-ca/lib on a
# free port of localhost, as test_enrol.py runs it: the summary that names what is revoked and that
# there is no undo, the yes, the requests and what the issuer revoked, the counters printed, the
# owner's keys left alone by a cut-off, the refusals, and an issuer that cannot be reached (REV-14).

import contextlib
import io
import os
import socket
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_enrol import Answers, Manager, manager  # noqa: E402
from estate_fixture import DOMAIN, Estate  # noqa: E402

import hd_ca  # noqa: E402
from hyprdebian import estate  # noqa: E402

SSH_KEYGEN = "/usr/bin/ssh-keygen"
CLIENT = f"client.{DOMAIN}"


def run(function, *arguments, **keywords):
    """Runs a command of hd-manager; returns its result or its Failure, and what it printed."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            result = function(*arguments, **keywords)
        except manager.Failure as error:
            result = error
    return result, out.getvalue()


def free_port():
    """A port of localhost that nothing listens on."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Revoke(Manager):
    """The issuer with client enrolled as a build server, and the settings of a manager."""

    roles = ["buildserver"]
    enrol = Estate.enrol

    def in_krl(self, krl, public):
        """True when the key is in the KRL of the issuer, as ssh-keygen -Q checks it."""
        key = self.write("checked.pub", public + "\n")
        result = subprocess.run([SSH_KEYGEN, "-Q", "-f", self.issuer.path(krl), key], capture_output=True)
        return result.returncode != 0

    def enrol_key(self, name, key_id):
        _, public = self.ssh_key(name)
        result, _ = run(manager.enrol_key, self.settings, self.path(name + ".pub"), key_id, ask=Answers("yes"),
                        issuer=self.issuer_client(), domain=DOMAIN)
        self.assertNotIsInstance(result, manager.Failure)
        return public

    def unreachable(self):
        return manager.Issuer(self.settings, DOMAIN, "127.0.0.1", free_port())


class TestCutOff(Revoke):
    def cut_off(self, host="client", *answers, issuer=None):
        ask = Answers(*answers)
        result, out = run(manager.cut_off, self.settings, host, ask=ask, issuer=issuer or self.issuer_client(),
                          domain=DOMAIN)
        return result, out, ask.questions

    def test_cut_off(self):
        owner = self.enrol_key("owner-key", "rsq@key1")
        before = self.issuer.counters()
        answer, out, questions = self.cut_off("client", "yes")
        self.assertNotIsInstance(answer, manager.Failure, out)

        # The summary names each certificate, and says there is no undo.
        self.assertIn(f"Cut-off of {CLIENT}", out)
        for type_ in ("machine", "host", "upload"):
            self.assertRegex(out, rf"\n    {type_} +(serial|key) ")
        self.assertIn("of hd-buildserver@client, its certificate valid until", out)
        self.assertIn("There is no undo (ADR 0010): client comes back only by hd-manager enrol client --replace", out)
        self.assertEqual(questions, ["Sign this cut-off of client and send it to the issuer? Type yes: "])

        # The issuer revoked them all and wrote new lists, whose counters are printed.
        crl, krl = self.issuer.counters()
        self.assertEqual((crl, krl), (before[0] + 1, before[1] + 1))
        self.assertEqual({entry["type"] for entry in answer["revoked"]}, {"machine", "host", "upload"})
        self.assertIn(f"Cut off {CLIENT}: revoked 1 certificate by serial and 2 keys; CRL Number {crl}, "
                      f"krl_version {krl}.", out)
        states = {entry["type"]: entry["state"] for entry in self.issuer.certificates(CLIENT)}
        self.assertEqual(states, {"machine": "revoked", "host": "revoked"})
        with open(self.path("client", "ssh", "ssh_host_ed25519_key.pub")) as f:
            self.assertTrue(self.in_krl("host.krl", f.read().strip()))
        with open(self.path("client", "upload", "id_ed25519.pub")) as f:
            self.assertTrue(self.in_krl("user.krl", f.read().strip()))

        # The owner's key is not touched.
        self.assertFalse(self.in_krl("user.krl", owner))
        self.assertEqual({entry["state"] for entry in self.issuer.certificates("rsq@key1")}, {"valid"})

        # client renews nothing.
        with open(self.path("client", "ca", "machine", "certificate.pem")) as f:
            serial = estate.x509_info(f.read())["serial"]
        with open(self.path("client", "ssh", "ssh_host_ed25519_key.pub")) as f:
            host_public = f.read().strip()
        with self.assertRaises((hd_ca.RefusedError, hd_ca.IssuerError)):
            self.issuer.renew(serial, "host", host_public)

        # A second one finds nothing left.
        result, out, _ = self.cut_off("client", "yes")
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("expired or revoked already: nothing to cut off", str(result))

    def test_a_key_with_two_certificates_is_named_once(self):
        with open(self.path("client", "ca", "machine", "certificate.pem")) as f:
            serial = estate.x509_info(f.read())["serial"]
        with open(self.path("client", "ssh", "ssh_host_ed25519_key.pub")) as f:
            self.issuer.renew(serial, "host", f.read().strip())
        answer, out, _ = self.cut_off("client", "yes")
        self.assertNotIsInstance(answer, manager.Failure, out)
        self.assertEqual(len([line for line in out.splitlines() if line.startswith("    host ")]), 1)
        self.assertIn(", 2 certificates, the last valid until", out)
        self.assertIn("revoked 1 certificate by serial and 2 keys", out)

    def test_not_confirmed(self):
        before = self.issuer.counters()
        result, _, _ = self.cut_off("client", "y")
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("nothing was sent to the issuer", str(result))
        self.assertEqual(self.issuer.counters(), before)
        self.assertEqual({entry["state"] for entry in self.issuer.certificates(CLIENT)}, {"valid"})

    def test_refusals(self):
        for host, message in (("ca", "path of CA-12"), ("Client", "is not a host name"),
                              (f"client.{DOMAIN}", "is not a host name"),
                              ("nobody", f"never issued a certificate for nobody.{DOMAIN}")):
            result, _, questions = self.cut_off(host, "yes")
            self.assertIsInstance(result, manager.Failure, host)
            self.assertIn(message, str(result))
            self.assertEqual(questions, [])

    def test_issuer_unreachable(self):
        result, _, questions = self.cut_off("client", "yes", issuer=self.unreachable())
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("A cut-off needs the issuer, and ca cannot be reached: restore ca first", str(result))
        self.assertEqual(questions, [])

    def test_issuer_gone_before_the_request(self):
        issuer = self.issuer_client()
        issuer.port = free_port()
        ask = Answers("yes")
        log = self.issuer_client().log()
        issuer.log = lambda: log
        result, _ = run(manager.cut_off, self.settings, "client", ask=ask, issuer=issuer, domain=DOMAIN)
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("restore ca first", str(result))
        self.assertEqual({entry["state"] for entry in self.issuer.certificates(CLIENT)}, {"valid"})


class TestComeBack(Manager):
    """A system that was cut off comes back only by enrol --replace with new keys (REV-13)."""

    def test_only_with_a_new_host_key(self):
        root = self.new_root()
        self.assertEqual(self.run_enrol("client", "yes", "yes")[0], 0)
        result, out = run(manager.cut_off, self.settings, "client", ask=Answers("yes"), issuer=self.issuer_client(),
                          domain=DOMAIN)
        self.assertNotIsInstance(result, manager.Failure, out)
        old = root.host_key()

        # The old host key is refused before the question.
        result, out, questions = self.run_enrol("client", "yes", "yes", replace=True)
        self.assertIsInstance(result, manager.Failure)
        self.assertIn(f"The host key {manager.ca_request.key_fingerprint(old)} of client is in the host KRL", str(result))
        self.assertIn("sudo ssh-keygen -q -t ed25519 -N '' -f /etc/ssh/ssh_host_ed25519_key", str(result))
        self.assertEqual(questions, [])

        # A new one, as on the console, and every key new.
        for name in ("ssh_host_ed25519_key", "ssh_host_ed25519_key.pub", "ssh_host_ed25519_key-cert.pub"):
            if root.exists("etc/ssh/" + name):
                os.remove(root.path("etc/ssh/" + name))
        subprocess.run([SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-f", root.path("etc/ssh/ssh_host_ed25519_key")],
                       check=True)
        result, out, _ = self.run_enrol("client", "yes", "yes", replace=True)
        self.assertEqual(result, 0, out)
        states = [entry["state"] for entry in self.issuer.certificates(CLIENT)]
        self.assertEqual(sorted(states), ["revoked", "revoked", "valid", "valid"])


class TestRevokeKey(Revoke):
    def revoke(self, key_id, *answers, issuer=None):
        ask = Answers(*answers)
        result, out = run(manager.revoke_key, self.settings, key_id, ask=ask,
                          issuer=issuer or self.issuer_client(), domain=DOMAIN)
        return result, out, ask.questions

    def test_revoke_one_of_two_keys(self):
        first = self.enrol_key("key-a", "rsq@key-a")
        second = self.enrol_key("key-b", "rsq@key-b")
        self.settings["key_handles"] = [self.path("key-a"), self.path("key-b")]
        before = self.issuer.counters()
        answer, out, questions = self.revoke("rsq@key-a", "yes")
        self.assertNotIsInstance(answer, manager.Failure, out)

        self.assertIn("Revocation of the key rsq@key-a", out)
        self.assertIn(f"  Key: ssh-ed25519 {manager.ca_request.key_fingerprint(first)}\n", out)
        self.assertIn("There is no undo (ADR 0010): a replacement key is enrolled with hd-manager enrol-key", out)
        self.assertEqual(questions, ["Sign this revocation of rsq@key-a and send it to the issuer? Type yes: "])

        crl, krl = self.issuer.counters()
        self.assertEqual(krl, before[1] + 1)
        self.assertIn(f"Revoked the key rsq@key-a; CRL Number {crl}, krl_version {krl}.", out)
        self.assertIn(f"{self.path('key-a')} of key_handles is that key: take it out of key_handles.", out)
        self.assertNotIn(self.path("key-b") + " of key_handles", out)
        self.assertTrue(self.in_krl("user.krl", first))
        self.assertFalse(self.in_krl("user.krl", second))

        # Its renewal is refused, that of the other key is not.
        with open(self.path("client", "ca", "machine", "certificate.pem")) as f:
            serial = estate.x509_info(f.read())["serial"]
        with self.assertRaises(hd_ca.RefusedError):
            self.issuer.renew(serial, "login", first)
        self.issuer.renew(serial, "login", second)

        # Machines are not touched.
        self.assertEqual({entry["state"] for entry in self.issuer.certificates(CLIENT)}, {"valid"})

        result, _, _ = self.revoke("rsq@key-a", "yes")
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("rsq@key-a is revoked already", str(result))

    def test_not_confirmed(self):
        public = self.enrol_key("key-a", "rsq@key-a")
        result, _, _ = self.revoke("rsq@key-a", "no")
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("nothing was sent to the issuer", str(result))
        self.assertFalse(self.in_krl("user.krl", public))

    def test_refusals(self):
        self.enrol_key("key-a", "rsq@key-a")
        for key_id in ("rsq@nothing", "hd-buildserver@client"):
            result, _, questions = self.revoke(key_id, "yes")
            self.assertIsInstance(result, manager.Failure, key_id)
            self.assertIn(f"never certified a key of the owner with the Key ID {key_id}", str(result))
            self.assertEqual(questions, [])

    def test_issuer_unreachable(self):
        self.enrol_key("key-a", "rsq@key-a")
        result, _, _ = self.revoke("rsq@key-a", "yes", issuer=self.unreachable())
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("A revocation needs the issuer, and ca cannot be reached: restore ca first", str(result))


class TestCommandLine(unittest.TestCase):
    def test_help(self):
        result = subprocess.run([sys.executable, manager.__file__, "--help"], capture_output=True, text=True,
                                env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("cut-off", result.stdout)
        self.assertIn("revoke-key", result.stdout)


if __name__ == "__main__":
    unittest.main()
