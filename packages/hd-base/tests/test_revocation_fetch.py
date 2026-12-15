# Tests for hd-revocation-fetch, on the test estate of estate_fixture: the issuer of hd-ca on
# localhost and a system enrolled there. They cover doing nothing without the anchors, the estate
# root in the store of the system, a revocation that reaches the system in one run, the version
# checks (a list replayed by a fake server is not kept, nor a list that is no list), the reload
# after a new CRL file, and the lists that stay when the issuer cannot be reached.

import io
import os
import re
import socket
import subprocess
import tempfile
import unittest

import estate_fixture
from estate_fixture import DOMAIN, Estate, FakeIssuer, Reloads, estate

fetch_module = estate_fixture.load_command('hd-revocation-fetch')


class Fetching(Estate):

    def fetch(self, port=None, anchors=None):
        """One run of hd-revocation-fetch on client. Returns the exit code and the output."""
        self.reloads = Reloads()
        out = io.StringIO()
        fetch = fetch_module.Fetch(anchors or self.anchors, self.client_config,
                                   store_file=self.path("client", "store", "estate-root.crt"),
                                   address="127.0.0.1", port=port or self.port, update="/bin/true",
                                   reload=self.reloads, out=out)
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
                                 "host.krl", "user.krl", "machine"]))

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
        code, out = self.fetch(port=port)
        self.assertEqual(code, 0)
        self.assertIn("Kept the lists this system holds", out)
        self.assertEqual(self.lists(), before)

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


class TestStatus(Fetching):

    def test_status(self):
        out = io.StringIO()
        fetch_module.Fetch(self.anchors, self.client_config, out=out).status()
        self.assertRegex(out.getvalue(), r"crl\.pem: CRL Number \d+ \(of the root 1\)")
        self.assertRegex(out.getvalue(), r"host\.krl: krl_version \d+")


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
