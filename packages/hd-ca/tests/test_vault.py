# Tests for hd_ca_vault and hd-ca vault, the commands of a vault session. Each test makes a vault
# in a temporary directory with hd-ca vault init and checks what the steps leave there: the root
# and the intermediates with openssl, the ssh CA keys and the break-glass certificate with
# ssh-keygen and a login to an sshd of the user, the manifest, and that the issuer of hd_ca takes
# over the files of the export of the vault, as hd-ca init does. The export and the paper copy run
# age in a pseudo terminal; the tests that need age, qrencode or zbarimg are skipped without them.

import io
import os
import pty
import re
import select
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest

PACKAGE = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(PACKAGE, '..', 'hd-base', 'lib'))
sys.path.insert(0, os.path.join(PACKAGE, 'lib'))
import hd_ca  # noqa: E402
import hd_ca_vault  # noqa: E402

HD_CA = os.path.join(PACKAGE, 'hd-ca')
DOMAIN = "hdtest.internal"
OPENSSL = hd_ca.OPENSSL
SSH_KEYGEN = hd_ca.SSH_KEYGEN
SSHD = "/usr/sbin/sshd"
DAY = 24 * 3600
PASSPHRASE = "the passphrase of the test vault"
HAVE_PAPER_TOOLS = all(os.path.exists(tool) for tool in
                       (hd_ca_vault.AGE, hd_ca_vault.QRENCODE, hd_ca_vault.ZBARIMG))


def run(command, **kwargs):
    return subprocess.run(command, capture_output=True, text=True, **kwargs)


def run_in_terminal(argv, answer, timeout=120):
    """Runs argv in a pseudo terminal of its own and types answer after every prompt that ends in
    a colon, like the passphrase prompts of age; a list of answers is typed one per prompt, the
    last for the rest. Returns the exit status and what was written on the terminal."""
    answers = list(answer) if isinstance(answer, list) else [answer]
    pid, terminal = pty.fork()
    if pid == 0:
        try:
            os.execv(argv[0], argv)
        finally:
            os._exit(127)
    output = b''
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if select.select([terminal], [], [], 0.1)[0]:
            try:
                data = os.read(terminal, 4096)
            except OSError:
                break
            if not data:
                break
            output += data
            if data.rstrip().endswith(b':'):
                os.write(terminal, (answers.pop(0) if len(answers) > 1 else answers[0]).encode() + b'\n')
    else:
        os.kill(pid, 9)
    os.close(terminal)
    _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status), output.decode(errors='replace')


def make_ssh_key(directory, file_name):
    path = os.path.join(directory, file_name)
    subprocess.run([SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", file_name, "-f", path], check=True)
    with open(path + ".pub") as f:
        return path, f.read().strip()


def x509_text(pem):
    return run([OPENSSL, "x509", "-noout", "-text"], input=pem).stdout


class VaultTestCase(unittest.TestCase):

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="hd-ca-vault-test-")
        self.addCleanup(self.directory.cleanup)
        self.dir = self.directory.name
        self.path = os.path.join(self.dir, "vault")
        self.vault = hd_ca_vault.Vault(self.path)
        self.intermediate = self.vault.init(DOMAIN)

    def hd_ca(self, *arguments):
        return run([sys.executable, HD_CA, "vault"] + list(arguments))

    def read(self, name):
        with open(os.path.join(self.path, name)) as f:
            return f.read()

    def write(self, file_name, data):
        path = os.path.join(self.dir, file_name)
        with open(path, "w") as f:
            f.write(data)
        return path

    def verify(self, pem, untrusted, crl=None):
        """openssl verify of a certificate against the root of the vault, with the
        intermediates untrusted. Returns the result."""
        command = [OPENSSL, "verify", "-CAfile", os.path.join(self.path, "root.pem")]
        if untrusted:
            command += ["-untrusted", self.write("untrusted.pem", "".join(untrusted))]
        if crl:
            command += ["-crl_check", "-CRLfile", self.write("crl.pem", crl)]
        return run(command + [self.write("leaf.pem", pem)])

    def issuer(self):
        """An issuer that takes over the files of the export of the vault, as hd-ca init does."""
        export = hd_ca_vault.Export.from_archive(self.vault.export_archive())
        issuer = hd_ca.Issuer(os.path.join(self.dir, "state"))
        issuer.setup(export.read("root.pem"), export.read("root-crl.pem"))
        for certificate, name in export.intermediates():
            issuer.add_intermediate(export.read(name + ".pem"), export.read(name + ".key"))
        for kind in ("host", "user"):
            issuer.set_ssh_ca(kind, export.files[f"{kind}-ca"])
        return issuer


class TestInit(VaultTestCase):

    def test_files_and_modes(self):
        names = sorted(os.listdir(self.path))
        self.assertEqual(names, sorted(["SHA256SUMS", "history", "root.key", "root.pem", "root-crl.pem",
                                        "intermediates", "host-ca", "host-ca.pub", "user-ca", "user-ca.pub",
                                        "standby-host-ca", "standby-host-ca.pub", "standby-user-ca",
                                        "standby-user-ca.pub"]))
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o700)
        for name in ["root.key", "host-ca", "user-ca", "standby-host-ca", "standby-user-ca",
                     f"intermediates/{self.intermediate.serial}.key"]:
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.path, name)).st_mode), 0o600, name)
        hd_ca_vault.check_folder(self.path)
        self.assertRegex(self.read("history"), rf"^\S+Z init {DOMAIN}: root [0-9a-f]+, intermediate "
                                               rf"{self.intermediate.serial}, ")

    def test_root(self):
        root = hd_ca.Certificate(self.read("root.pem"))
        self.assertTrue(root.ca)
        self.assertEqual(root.path_length, 1)
        self.assertEqual(root.permitted_dns, [DOMAIN])
        self.assertTrue(hd_ca.issued_by(root, root))
        self.assertAlmostEqual(root.not_after - root.not_before, 7305 * DAY + hd_ca.BACKDATE, delta=2)
        text = x509_text(self.read("root.pem"))
        self.assertIn(f"Subject: CN=HyprDebian Estate root {DOMAIN}\n", text)
        self.assertRegex(text, r"X509v3 Name Constraints: critical\n\s+Permitted:\n\s+DNS:hdtest\.internal\n"
                               r"\s+Excluded:\n\s+IP:0\.0\.0\.0/0\.0\.0\.0\n\s+IP:0:0:0:0:0:0:0:0/0:0:0:0:0:0:0:0\n")
        self.assertRegex(text, r"X509v3 Key Usage: critical\n\s+Certificate Sign, CRL Sign\n")
        self.assertIn("NIST CURVE: P-384", text)
        number, revoked = self.vault.root_crl()
        self.assertEqual((number, revoked), (1, []))
        crl = run([OPENSSL, "crl", "-noout", "-text"], input=self.read("root-crl.pem")).stdout
        self.assertIn("Next Update: Dec 31 23:59:59 9999 GMT", crl)

    def test_intermediate(self):
        self.assertTrue(self.intermediate.ca)
        self.assertEqual(self.intermediate.path_length, 0)
        self.assertAlmostEqual(self.intermediate.not_after - self.intermediate.not_before,
                               730 * DAY + hd_ca.BACKDATE, delta=2)
        self.assertTrue(hd_ca.issued_by(self.intermediate, self.vault.root()))
        self.assertEqual(self.verify(self.intermediate.pem, []).returncode, 0)

    def test_ssh_ca_keys(self):
        fingerprints = set()
        for name in ["host-ca", "user-ca", "standby-host-ca", "standby-user-ca"]:
            result = run([SSH_KEYGEN, "-y", "-P", "", "-f", os.path.join(self.path, name)])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(result.stdout.startswith("ssh-ed25519 "))
            self.assertEqual(result.stdout.split()[1], self.read(name + ".pub").split()[1])
            fingerprints.add(hd_ca_vault.ssh_fingerprint(os.path.join(self.path, name + ".pub")))
        self.assertEqual(len(fingerprints), 4)

    def test_refused(self):
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "not empty"):
            hd_ca_vault.Vault(self.path).init(DOMAIN)
        for bad in ["Example.net", "localhost", "a..b", "-a.b", "a_b.c"]:
            with self.assertRaises(hd_ca_vault.VaultError):
                hd_ca_vault.Vault(os.path.join(self.dir, "other")).init(bad)

    def test_lost_and_found_is_ignored(self):
        path = os.path.join(self.dir, "stick")
        os.makedirs(os.path.join(path, "lost+found"))
        vault = hd_ca_vault.Vault(path)
        vault.init(DOMAIN)
        vault.check()

    def test_command(self):
        result = self.hd_ca("init", os.path.join(self.dir, "other"), "--domain", DOMAIN)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"Domain:          {DOMAIN}", result.stdout)
        self.assertRegex(result.stdout, r"Standby user CA: SHA256:\S{43}\n")
        result = self.hd_ca("show", self.path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"Intermediate:    serial {self.intermediate.serial}", result.stdout)
        result = self.hd_ca("init", self.path, "--domain", DOMAIN)
        self.assertEqual(result.returncode, 1)
        self.assertIn("is not empty", result.stderr)


class TestIssuer(VaultTestCase):
    """What hd-ca init takes from the vault."""

    def test_the_issuer_takes_over_the_vault(self):
        issuer = self.issuer()
        self.assertEqual(issuer.domain(), DOMAIN)
        key = hd_ca.openssl(["genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"])
        csr = hd_ca.openssl(["req", "-new", "-key", "{key.pem}", "-subj", "/CN=x"], files={"key.pem": key})
        issued = issuer.issue_x509("machine", f"ca.{DOMAIN}", csr, "console")
        self.assertEqual(issued.entry["issuer"], self.intermediate.serial)
        anchors = os.path.join(self.dir, "anchors")
        self.vault.anchors(anchors)
        result = run([OPENSSL, "verify", "-CAfile", os.path.join(anchors, "estate-root.pem"),
                      "-untrusted", self.write("chain.pem", hd_ca.pem_blocks(issued.certificate, "CERTIFICATE")[1]),
                      "-purpose", "sslclient", self.write("leaf.pem", issued.certificate)])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        # The ssh certificates are signed by the online keys of the vault, the first line of each
        # anchor file.
        _, public = make_ssh_key(self.dir, "host")
        host = issuer.issue_host(f"ca.{DOMAIN}", public, "console")
        listing = run([SSH_KEYGEN, "-L", "-f", self.write("host-cert.pub", host.certificate)]).stdout
        with open(os.path.join(anchors, "host-ca.pub")) as f:
            online, standby = f.read().splitlines()
        fingerprint = hd_ca.ssh_public_key(online, hd_ca.HOST_KEY_TYPES)[2]
        self.assertIn(f"Signing CA: ED25519 {fingerprint}", listing)
        self.assertEqual(standby, self.read("standby-host-ca.pub").strip())

    def test_name_constraint(self):
        """A certificate of the intermediate for a name outside the domain does not verify."""
        name = os.path.join(self.path, "intermediates", self.intermediate.serial)
        with open(name + ".key") as f:
            intermediate_key = f.read()
        key = hd_ca.openssl(["genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"])
        public = hd_ca.openssl(["pkey", "-pubout"], input=key.encode())
        results = {}
        for host in [f"beast.{DOMAIN}", "beast.example.net"]:
            pem = hd_ca.sign_certificate(self.intermediate.pem, intermediate_key, host, public,
                                         hd_ca_vault.random_serial(), time.time() - 60, time.time() + DAY,
                                         ["basicConstraints = critical,CA:FALSE",
                                          "extendedKeyUsage = serverAuth", f"subjectAltName = DNS:{host}"])
            results[host] = self.verify(pem, [self.intermediate.pem])
        self.assertEqual(results[f"beast.{DOMAIN}"].returncode, 0)
        self.assertNotEqual(results["beast.example.net"].returncode, 0)
        self.assertIn("permitted subtree violation", results["beast.example.net"].stdout + results["beast.example.net"].stderr)

    def test_anchors_command(self):
        result = self.hd_ca("anchors", self.path, os.path.join(self.dir, "anchors"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(os.listdir(os.path.join(self.dir, "anchors"))),
                         ["estate-root.pem", "host-ca.pub", "user-ca.pub"])
        with open(os.path.join(self.dir, "anchors", "user-ca.pub")) as f:
            self.assertEqual(f.read(), self.read("user-ca.pub") + self.read("standby-user-ca.pub"))


class TestRenew(VaultTestCase):

    def test_renew(self):
        issuer = self.issuer()
        # A minute later, so the new one is the newest.
        later = hd_ca_vault.Vault(self.path, clock=lambda: time.time() + 60)
        intermediate, removed = later.renew()
        self.assertEqual(removed, [])
        self.assertNotEqual(intermediate.serial, self.intermediate.serial)
        self.assertNotEqual(intermediate.subject, self.intermediate.subject)
        self.assertEqual([certificate.serial for certificate, _ in self.vault.intermediates()],
                         [self.intermediate.serial, intermediate.serial])
        self.assertEqual(self.verify(intermediate.pem, []).returncode, 0)
        self.assertIn(f"renew: intermediate {intermediate.serial}", self.read("history"))
        self.vault.check()
        # The issuer takes the new one and signs with it; the combined CRL has a CRL of each.
        name = os.path.join("intermediates", intermediate.serial)
        issuer.add_intermediate(self.read(name + ".pem"), self.read(name + ".key"))
        key = hd_ca.openssl(["genpkey", "-algorithm", "ED25519"])
        csr = hd_ca.openssl(["req", "-new", "-key", "{key.pem}", "-subj", "/CN=x"], files={"key.pem": key})
        issued = issuer.issue_x509("server", f"repo.{DOMAIN}", csr, "console")
        self.assertEqual(issued.entry["issuer"], intermediate.serial)
        with open(os.path.join(self.dir, "state", "crl.pem")) as f:
            self.assertEqual(f.read().count("BEGIN X509 CRL"), 3)

    def test_expired_intermediates_are_removed(self):
        first = self.intermediate
        later = hd_ca_vault.Vault(self.path, clock=lambda: time.time() + 400 * DAY)
        second, removed = later.renew()
        self.assertEqual(removed, [])
        latest = hd_ca_vault.Vault(self.path, clock=lambda: time.time() + 800 * DAY)
        third, removed = latest.renew()
        self.assertEqual(removed, [first.serial])
        self.assertEqual([certificate.serial for certificate, _ in latest.intermediates()],
                         [second.serial, third.serial])
        self.assertFalse(os.path.exists(os.path.join(self.path, "intermediates", first.serial + ".key")))
        latest.check()

    def test_command(self):
        result = self.hd_ca("renew", self.path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, r"^Signed the intermediate [0-9a-f]+, valid until ")


class TestManifest(VaultTestCase):

    def test_changed_extra_and_missing_files(self):
        with open(os.path.join(self.path, "root.pem"), "a") as f:
            f.write("\n")
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "root.pem has changed"):
            self.vault.renew()
        hd_ca_vault.write_manifest(self.path)
        self.write("vault/stray", "x")
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "stray is not in the manifest"):
            self.vault.check()
        os.unlink(os.path.join(self.path, "stray"))
        os.unlink(os.path.join(self.path, "standby-user-ca.pub"))
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "standby-user-ca.pub is missing"):
            self.vault.break_glass("erik", "fido-a", make_ssh_key(self.dir, "k")[1])
        result = self.hd_ca("check", self.path)
        self.assertEqual(result.returncode, 1)
        self.assertIn("standby-user-ca.pub is missing", result.stderr)

    def test_symlink_refused(self):
        os.symlink("root.pem", os.path.join(self.path, "link"))
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "not a plain file"):
            self.vault.check()

    def test_copy_of_a_stick(self):
        copy = os.path.join(self.dir, "copy")
        shutil.copytree(self.path, copy)
        result = self.hd_ca("check", copy, "--same", self.path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.vault.renew()
        result = self.hd_ca("check", copy, "--same", self.path)
        self.assertEqual(result.returncode, 1)
        self.assertRegex(result.stderr, r"history differs; .*intermediates/[0-9a-f]+\.key is not in ")
        # Every file of the copy is still in the vault but the history.
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "^history differs$"):
            hd_ca_vault.compare(copy, self.path, same=False)


class TestBreakGlass(VaultTestCase):

    def test_certificate(self):
        _, public = make_ssh_key(self.dir, "fido-a")
        certificate, serial = self.vault.break_glass("erik", "fido-a", public)
        listing = run([SSH_KEYGEN, "-L", "-f", self.write("fido-a-cert.pub", certificate)]).stdout
        standby = hd_ca_vault.ssh_fingerprint(os.path.join(self.path, "standby-user-ca.pub"))
        self.assertIn("user certificate", listing)
        self.assertIn(f"Signing CA: ED25519 {standby}", listing)
        self.assertIn('Key ID: "erik@fido-a/break-glass"', listing)
        self.assertIn(f"Serial: {serial}", listing)
        self.assertRegex(listing, r"Principals: \n\s+erik\n\s+Critical Options: \(none\)")
        extensions = re.findall(r"^\s+(permit-\S+|no-\S+)$", listing.split("Extensions:")[1], re.M)
        self.assertEqual(sorted(extensions), sorted(hd_ca.LOGIN_PERMITS))
        start, end = re.search(r"Valid: from (\S+) to (\S+)", listing).groups()
        length = time.mktime(time.strptime(end, "%Y-%m-%dT%H:%M:%S")) - \
            time.mktime(time.strptime(start, "%Y-%m-%dT%H:%M:%S"))
        self.assertEqual(length, 7 * DAY + hd_ca.BACKDATE)
        self.assertRegex(self.read("history"), rf"break-glass: erik@fido-a/break-glass, serial {serial}, ")
        self.vault.check()

    def test_refused(self):
        _, public = make_ssh_key(self.dir, "fido-a")
        for user in ["root", "repo", "hd-repo-upload", "Erik"]:
            with self.assertRaises(hd_ca_vault.VaultError):
                self.vault.break_glass(user, "fido-a", public)
        with self.assertRaises(hd_ca_vault.VaultError):
            self.vault.break_glass("erik", "fido a", public)
        with self.assertRaises(hd_ca.IssuerError):
            self.vault.break_glass("erik", "fido-a", "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQ== x")

    def test_command_writes_next_to_the_key(self):
        path, _ = make_ssh_key(self.dir, "fido-a")
        result = self.hd_ca("break-glass", self.path, "--user", "erik", "--key-name", "fido-a", path + ".pub")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(os.path.exists(path + "-cert.pub"))
        result = self.hd_ca("break-glass", self.path, "--user", "erik", "--key-name", "fido-a", path + ".pub")
        self.assertEqual(result.returncode, 1)
        self.assertIn("exists already", result.stderr)

    @unittest.skipUnless(os.path.exists(SSHD), "sshd is not installed")
    def test_login_to_an_sshd_that_trusts_the_standby_user_ca(self):
        """sshd of the user on a free port, with TrustedUserCAKeys the standby user CA key and no
        authorized_keys: the key logs in with its break-glass certificate, and not without it."""
        user = os.environ.get("USER") or run(["id", "-un"]).stdout.strip()
        host_key, _ = make_ssh_key(self.dir, "host-key")
        key, public = make_ssh_key(self.dir, "fido-a")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        config = self.write("sshd_config", "\n".join([
            f"Port {port}", "ListenAddress 127.0.0.1", f"HostKey {host_key}",
            f"PidFile {self.dir}/sshd.pid", "UsePAM no", "StrictModes no",
            "AuthorizedKeysFile none", "PasswordAuthentication no", "KbdInteractiveAuthentication no",
            f"TrustedUserCAKeys {os.path.join(self.path, 'standby-user-ca.pub')}", "LogLevel VERBOSE", ""]))
        server = subprocess.Popen([SSHD, "-D", "-e", "-f", config], stderr=subprocess.PIPE, text=True)
        self.addCleanup(server.stderr.close)
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with socket.socket() as connection:
                if connection.connect_ex(("127.0.0.1", port)) == 0:
                    break
            if server.poll() is not None:
                self.skipTest(f"sshd does not run as {user}: {server.stderr.read().strip()}")
            time.sleep(0.1)

        def login():
            return run(["ssh", "-F", "none", "-p", str(port), "-i", key, "-o", "IdentitiesOnly=yes",
                        "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no",
                        "-o", f"UserKnownHostsFile={self.dir}/known_hosts", f"{user}@127.0.0.1",
                        "echo logged in"], timeout=30)

        self.assertNotEqual(login().returncode, 0)
        certificate, _ = self.vault.break_glass(user, "fido-a", public)
        self.write("fido-a-cert.pub", certificate)
        result = login()
        self.assertEqual((result.returncode, result.stdout), (0, "logged in\n"), result.stderr)


class TestCompromise(VaultTestCase):

    def test_compromise(self):
        issuer = self.issuer()
        second, _ = self.vault.renew()
        before = {name: self.read(name + ".pub") for name in ["host-ca", "user-ca", "standby-host-ca",
                                                              "standby-user-ca"]}
        root_pem = self.read("root.pem")
        intermediate, revoked, replaced = self.vault.compromise()
        self.assertEqual(sorted(revoked), sorted([self.intermediate.serial, second.serial]))
        self.assertEqual(len(replaced), 4)
        number, revocations = self.vault.root_crl()
        self.assertEqual(number, 2)
        self.assertEqual(sorted(serial for serial, _ in revocations), sorted(revoked))
        self.assertEqual([certificate.serial for certificate, _ in self.vault.intermediates()],
                         [intermediate.serial])
        for name, public in before.items():
            self.assertNotEqual(self.read(name + ".pub"), public, name)
        self.assertEqual(self.read("root.pem"), root_pem)
        # The root CRL refuses the old intermediates, not the new one.
        crl = self.read("root-crl.pem")
        result = self.verify(self.intermediate.pem, [], crl)
        self.assertIn("certificate revoked", result.stdout + result.stderr)
        self.assertEqual(self.verify(intermediate.pem, [], crl).returncode, 0)
        # The issuer takes the new CRL of the root and signs no more with the old intermediate.
        issuer.set_root_crl(crl)
        with self.assertRaisesRegex(hd_ca.IssuerError, "no valid intermediate"):
            issuer.issue_x509("machine", f"ca.{DOMAIN}", hd_ca.openssl(
                ["req", "-new", "-key", "{k}", "-subj", "/CN=x"],
                files={"k": hd_ca.openssl(["genpkey", "-algorithm", "ED25519"])}), "console")
        # A second compromise keeps the revocations and their times.
        time.sleep(1)
        third, revoked, _ = self.vault.compromise()
        number, again = self.vault.root_crl()
        self.assertEqual((number, revoked), (3, [intermediate.serial]))
        again = dict(again)
        self.assertGreaterEqual(again.pop(intermediate.serial), dict(revocations)[self.intermediate.serial] + 1)
        self.assertEqual(again, dict(revocations))
        self.vault.check()

    def test_command_asks(self):
        result = subprocess.run([sys.executable, HD_CA, "vault", "compromise", self.path], input="no\n",
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("nothing changed", result.stderr)
        self.assertEqual(self.vault.root_crl()[0], 1)
        result = subprocess.run([sys.executable, HD_CA, "vault", "compromise", self.path], input=DOMAIN + "\n",
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.vault.root_crl()[0], 2)


def archive_of(files):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
    return data.getvalue()


class TestExport(VaultTestCase):

    def test_archive(self):
        """The export holds what the issuer takes, and the public standby keys: never root.key
        or a standby private key."""
        self.vault.renew()
        archive = self.vault.export_archive()
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            names = tar.getnames()
            self.assertEqual(tar.getmember("host-ca").mode, 0o600)
        intermediates = [name + suffix for _, name in self.vault.intermediates() for suffix in (".pem", ".key")]
        self.assertEqual(sorted(names), sorted(hd_ca_vault.EXPORT_FILES + intermediates))
        for secret in ("root.key", "standby-host-ca", "standby-user-ca"):
            self.assertNotIn(secret, names)
            self.assertNotIn(self.read(secret).strip().encode(), archive)
        export = hd_ca_vault.Export.from_archive(archive)
        self.assertEqual(export.domain(), DOMAIN)
        self.assertEqual([c.serial for c, _ in export.intermediates()],
                         [c.serial for c, _ in self.vault.intermediates()])
        # The anchors are those the vault writes for the first manager.
        anchors = os.path.join(self.dir, "anchors")
        self.vault.anchors(anchors)
        for name, text in export.anchors().items():
            with open(os.path.join(anchors, name)) as f:
                self.assertEqual(f.read(), text, name)

    def test_vault_that_does_not_match_its_manifest(self):
        with open(os.path.join(self.path, "host-ca.pub"), "a") as f:
            f.write("\n")
        with self.assertRaises(hd_ca_vault.VaultError):
            self.vault.export_archive()

    def test_refuses_other_files(self):
        files = hd_ca_vault.Export.from_archive(self.vault.export_archive()).files
        for name in ("root.key", "standby-user-ca", "../evil", "intermediates/x.pem", "history"):
            with self.subTest(name=name), self.assertRaisesRegex(hd_ca_vault.VaultError, "not a file of an export"):
                hd_ca_vault.Export.from_archive(archive_of(dict(files, **{name: b"secret"})))
        for name in ("root.pem", "user-ca"):
            with self.subTest(missing=name), self.assertRaisesRegex(hd_ca_vault.VaultError, "has no"):
                hd_ca_vault.Export.from_archive(archive_of({k: v for k, v in files.items() if k != name}))
        without = {k: v for k, v in files.items() if not k.startswith("intermediates/")}
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "no intermediate"):
            hd_ca_vault.Export.from_archive(archive_of(without))
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "not a tar.gz"):
            hd_ca_vault.Export.from_archive(b"not a tar")

    def test_never_overwrites(self):
        hd_ca_vault.write_export(os.path.join(self.dir, "transfer"), "armour\n")
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "exists already"):
            hd_ca_vault.write_export(os.path.join(self.dir, "transfer"), "armour\n")

    @unittest.skipUnless(os.path.exists(hd_ca_vault.AGE), "age is not installed")
    def test_export_with_the_passphrase_age_makes(self):
        """hd-ca vault export with age -p in a terminal and the passphrase left empty: age makes
        one and prints it, and the export decrypts with it, and with nothing else."""
        transfer = os.path.join(self.dir, "transfer")
        status, output = run_in_terminal([sys.executable, HD_CA, "vault", "export", self.path, transfer], "")
        self.assertEqual(status, 0, output)
        passphrase = re.search(r'autogenerated passphrase "([^"]+)"', output).group(1)
        export = os.path.join(transfer, "issuer.age")
        self.assertEqual(stat.S_IMODE(os.stat(export).st_mode), 0o600)
        reader = ("import sys; sys.path[:0] = sys.argv[1:3]; import hd_ca_vault; "
                  "print(sorted(hd_ca_vault.read_export(sys.argv[3]).files))")
        command = [sys.executable, "-c", reader, os.path.join(PACKAGE, "lib"),
                   os.path.join(PACKAGE, "..", "hd-base", "lib"), export]
        status, output = run_in_terminal(command, passphrase)
        self.assertEqual(status, 0, output)
        self.assertIn("'host-ca'", output)
        self.assertNotIn("root.key", output)
        status, output = run_in_terminal(command, "not the passphrase")
        self.assertNotEqual(status, 0)
        self.assertIn("a wrong passphrase", output)


class TestPaper(VaultTestCase):

    def test_archive(self):
        archive = self.vault.paper_archive()
        self.assertEqual(archive, self.vault.paper_archive())
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            self.assertEqual(tar.getnames(), hd_ca_vault.PAPER_FILES)
            self.assertEqual(tar.getmember("root.key").mode, 0o600)
            self.assertEqual(tar.extractfile("root.key").read().decode(), self.read("root.key"))
        restored = os.path.join(self.dir, "restored")
        self.assertEqual(hd_ca_vault.restore(restored, archive), hd_ca_vault.PAPER_FILES)
        self.assertEqual(hd_ca_vault.compare(restored, self.path, same=False),
                         sorted(set(hd_ca_vault.read_manifest(self.path)) - set(hd_ca_vault.PAPER_FILES)))
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(restored, "root.key")).st_mode), 0o600)
        # A vault from paper alone goes on: it signs a new intermediate.
        restored_vault = hd_ca_vault.Vault(restored)
        restored_vault.renew()
        self.assertIn("Online host CA:  none", restored_vault.summary())

    def test_restore_refuses_other_files(self):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:gz") as tar:
            info = tarfile.TarInfo("../evil")
            info.size = 1
            tar.addfile(info, io.BytesIO(b"x"))
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "not a file of the paper copy"):
            hd_ca_vault.restore(os.path.join(self.dir, "restored"), data.getvalue())
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "not empty"):
            hd_ca_vault.restore(self.path, self.vault.paper_archive())

    def test_typed_text(self):
        lines = [hd_ca_vault.ARMOUR_BEGIN, "YWdlLWVuY3J5cHRpb24ub3JnL3YxCi0+IHNjcnlwdCBabC9ZQ2ZkSm5u", "AbC=",
                 hd_ca_vault.ARMOUR_END]
        text = hd_ca_vault.paper_text(lines, "title")
        armour = "\n".join(lines) + "\n"
        self.assertEqual(hd_ca_vault.armour_from_text(text), armour)
        # Typed without the leading spaces and with other spaces, it still reads.
        self.assertEqual(hd_ca_vault.armour_from_text(
            "\n".join(line.strip().replace("  ", "\t") for line in text.splitlines())), armour)
        typo = text.replace("YWdlLWVuY3J5", "YWdlLWVuY3j5")
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "line 2 fails"):
            hd_ca_vault.armour_from_text(typo)
        missing = "\n".join(line for line in text.splitlines() if not line.startswith("3 "))
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "line 3 is missing"):
            hd_ca_vault.armour_from_text(missing)
        self.assertEqual(hd_ca_vault.armour_from_text(armour), armour)

    def test_qr_payloads(self):
        lines = [hd_ca_vault.ARMOUR_BEGIN] + [f"line{number}" for number in range(23)] + [hd_ca_vault.ARMOUR_END]
        payloads = hd_ca_vault.qr_payloads(lines)
        self.assertEqual(len(payloads), 3)
        self.assertTrue(payloads[0].startswith("HDVAULT 1/3 -----BEGIN AGE ENCRYPTED FILE-----|line0|"))
        parsed = [hd_ca_vault.PAPER_QR.match(payload).group(3).split("|") for payload in payloads]
        self.assertEqual(sum(parsed, []), lines)

    @unittest.skipUnless(HAVE_PAPER_TOOLS, "age, qrencode or zbarimg is not installed")
    def test_paper_copy_restores_the_keys(self):
        """hd-ca vault paper with age -p in a terminal, then hd-ca vault restore from the typed
        text and from the QR codes: the restored vault holds the same keys."""
        paper = os.path.join(self.dir, "paper")
        status, output = run_in_terminal([sys.executable, HD_CA, "vault", "paper", self.path, paper], PASSPHRASE)
        self.assertEqual(status, 0, output)
        files = sorted(os.listdir(paper))
        self.assertIn("paper.age", files)
        self.assertIn("paper.txt", files)
        self.assertIn("paper.html", files)
        images = sorted(os.path.join(paper, name) for name in files if name.endswith(".png"))
        self.assertGreaterEqual(len(images), 2)
        with open(os.path.join(paper, "paper.html")) as f:
            self.assertEqual(f.read().count("data:image/png;base64,"), len(images))
        for source, inputs in (("text", [os.path.join(paper, "paper.txt")]), ("qr", images)):
            restored = os.path.join(self.dir, f"restored-{source}")
            status, output = run_in_terminal([sys.executable, HD_CA, "vault", "restore", restored] + inputs,
                                             PASSPHRASE)
            self.assertEqual(status, 0, output)
            result = self.hd_ca("check", restored, "--part-of", self.path)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(sorted(hd_ca_vault.read_manifest(restored)), sorted(hd_ca_vault.PAPER_FILES))
        status, output = run_in_terminal([sys.executable, HD_CA, "vault", "restore",
                                          os.path.join(self.dir, "wrong"), os.path.join(paper, "paper.age")],
                                         "not the passphrase")
        self.assertEqual(status, 1)
        self.assertIn("could not decrypt", output)


@unittest.skipUnless(os.path.exists(hd_ca_vault.GPG), "gpg is not installed")
class TestRepositoryKeys(VaultTestCase):
    """The OpenPGP keys of the repositories (BLD-1 to BLD-3)."""

    def setUp(self):
        super().setUp()
        self.now = time.time()
        self.vault = hd_ca_vault.Vault(self.path, clock=lambda: self.now)
        self.made = self.vault.repository_init()

    def packets(self, data):
        return subprocess.run(["gpg", "--list-packets"], input=data, capture_output=True).stdout.decode()

    def read_bytes(self, name):
        with open(os.path.join(self.path, name), "rb") as f:
            return f.read()

    def test_init(self):
        self.assertEqual(sorted(self.made), ["repo", "repo-dev"])
        self.assertNotEqual(self.made["repo"][0], self.made["repo-dev"][0])
        for name, (primary, subkey) in self.made.items():
            folder = f"repository/{name}"
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.path, folder)).st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.path, folder, "primary.pgp")).st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.path, folder, "keyring.pgp")).st_mode), 0o644)
            # The primary key alone, secret; the keyring public; the subkey secret, without the primary.
            packets = self.packets(self.read_bytes(f"{folder}/primary.pgp"))
            self.assertIn(":secret key packet:", packets)
            self.assertNotIn("sub key packet", packets)
            self.assertNotIn("secret", self.packets(self.read_bytes(f"{folder}/keyring.pgp")))
            packets = self.packets(self.read_bytes(f"{folder}/subkeys/{subkey['fingerprint']}.pgp"))
            self.assertIn(":secret sub key packet:", packets)
            self.assertIn("gnu-dummy", packets)
            self.assertAlmostEqual(subkey["expires"] - subkey["created"], 365 * DAY, delta=2)
            self.assertEqual(self.vault.repository_keys(name), (primary, [dict(subkey, secret=True)]))
        hd_ca_vault.check_folder(self.path)
        self.assertRegex(self.read("history"), r"repo-init: repo primary [0-9A-F]{40}, subkey [0-9A-F]{40} ")
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "has the keys of repo already"):
            self.vault.repository_init()

    def test_primary_only_certifies_and_the_subkey_only_signs(self):
        keyring = os.path.join(self.path, "repository", "repo", "keyring.pgp")
        with tempfile.TemporaryDirectory() as home:
            records = run(["gpg", "--homedir", home, "--batch", "--with-colons", "--show-keys", keyring]).stdout
        pub = [line.split(":") for line in records.splitlines() if line.startswith(("pub:", "sub:"))]
        self.assertEqual([(record[0], record[11]) for record in pub], [("pub", "cSC"), ("sub", "s")])
        self.assertEqual(pub[0][6], "")

    def test_subkey_rollover(self):
        old = self.made["repo"][1]
        self.now += 300 * DAY
        new, removed, _ = self.vault.repository_subkey("repo")
        self.assertEqual(removed, [])
        primary, subkeys = self.vault.repository_keys("repo")
        self.assertEqual([subkey["fingerprint"] for subkey in subkeys], [old["fingerprint"], new["fingerprint"]])
        self.assertAlmostEqual(new["created"], self.now, delta=5)
        # A year later the old secret goes with the next subkey; the keyring keeps the public part.
        self.now += 360 * DAY
        newest, removed, _ = self.vault.repository_subkey("repo")
        self.assertEqual(removed, [old["fingerprint"]])
        self.assertEqual(sorted(os.listdir(os.path.join(self.path, "repository", "repo", "subkeys"))),
                         sorted([new["fingerprint"] + ".pgp", newest["fingerprint"] + ".pgp"]))
        self.assertEqual(len(self.vault.repository_keys("repo")[1]), 3)
        # repo-dev is not touched.
        self.assertEqual(len(self.vault.repository_keys("repo-dev")[1]), 1)
        hd_ca_vault.check_folder(self.path)

    def test_revoke(self):
        old = self.made["repo"][1]["fingerprint"]
        new, _, _ = self.vault.repository_subkey("repo")
        valid, _ = self.vault.repository_revoke("repo", old.lower())
        self.assertEqual([subkey["fingerprint"] for subkey in valid], [new["fingerprint"]])
        subkeys = {subkey["fingerprint"]: subkey for subkey in self.vault.repository_keys("repo")[1]}
        self.assertTrue(subkeys[old]["revoked"])
        self.assertFalse(os.path.exists(os.path.join(self.path, "repository", "repo", "subkeys", old + ".pgp")))
        self.assertIn("revoked", hd_ca_vault.subkey_text(subkeys[old], self.now))
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "revoked already"):
            self.vault.repository_revoke("repo", old)
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "is not a subkey of repo"):
            self.vault.repository_revoke("repo", self.made["repo-dev"][1]["fingerprint"])
        hd_ca_vault.check_folder(self.path)

    def test_signing_archive(self):
        data, subkeys = self.vault.signing_archive("repo")
        self.assertEqual([subkey["fingerprint"] for subkey in subkeys], [self.made["repo"][1]["fingerprint"]])
        packets = self.packets(data)
        self.assertIn(":secret sub key packet:", packets)
        # The primary key is only a stub in it, never the secret.
        for block in packets.split(":secret key packet:")[1:]:
            self.assertIn("gnu-dummy", block.split(":user ID packet:")[0])
        self.vault.repository_revoke("repo", subkeys[0]["fingerprint"])
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "no valid signing subkey of repo"):
            self.vault.signing_archive("repo")

    def test_anchors_have_the_package(self):
        output = os.path.join(self.dir, "anchors")
        written = self.vault.anchors(output)
        # The stored package, byte for byte: never built again. The keyrings go only in it.
        self.assertEqual(os.path.basename(written[-1]), "hd-archive-keyring_1_all.deb")
        self.assertEqual(self.read_bytes("repository/hd-archive-keyring_1_all.deb"),
                         self.read_bytes(written[-1]))
        self.assertEqual(stat.S_IMODE(os.stat(written[-1]).st_mode), 0o644)
        self.assertEqual(sorted(os.listdir(output)),
                         ["estate-root.pem", "hd-archive-keyring_1_all.deb", "host-ca.pub", "user-ca.pub"])

    def test_signing_export_archive(self):
        archive, subkeys, package = self.vault.signing_export_archive("repo")
        self.assertEqual(package, os.path.join(self.path, "repository", "hd-archive-keyring_1_all.deb"))
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            self.assertEqual(tar.getnames(), ["keys.pgp", "hd-archive-keyring_1_all.deb"])
            self.assertEqual(tar.extractfile("keys.pgp").read(), self.vault.signing_archive("repo")[0])
            # The stored package, byte for byte, the same in the export of repo-dev.
            self.assertEqual(tar.extractfile("hd-archive-keyring_1_all.deb").read(), self.read_bytes(
                "repository/hd-archive-keyring_1_all.deb"))
        with tarfile.open(fileobj=io.BytesIO(self.vault.signing_export_archive("repo-dev")[0]), mode="r:gz") as tar:
            self.assertEqual(tar.extractfile("hd-archive-keyring_1_all.deb").read(), self.read_bytes(
                "repository/hd-archive-keyring_1_all.deb"))
        self.assertEqual([subkey["fingerprint"] for subkey in subkeys], [self.made["repo"][1]["fingerprint"]])

    def test_the_package_next_to_the_export(self):
        output = os.path.join(self.dir, "transfer")
        package = self.vault.keyring_package()[1]
        path = hd_ca_vault.write_keyring_package(output, package)
        self.assertEqual(self.read_bytes("repository/hd-archive-keyring_1_all.deb"), self.read_bytes(path))
        # The export of the other repository writes the same file again.
        self.assertEqual(hd_ca_vault.write_keyring_package(output, package), path)
        with open(path, "ab") as f:
            f.write(b"x")
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "is not the package of the vault"):
            hd_ca_vault.write_keyring_package(output, package)

    def deb(self, *arguments):
        result = run(["dpkg-deb"] + list(arguments))
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_keyring_package(self):
        path = os.path.join(self.path, "repository", "hd-archive-keyring_1_all.deb")
        self.assertEqual(self.vault.keyring_package(), (1, path))
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o644)
        self.assertIn("repo-init: ", self.read("history"))
        self.assertIn("; hd-archive-keyring_1_all.deb\n", self.read("history"))
        self.assertEqual(self.deb("-f", path, "Package", "Version", "Architecture"),
                         "Package: hd-archive-keyring\nVersion: 1\nArchitecture: all\n")
        # The two keyrings and the man page, root's, and no maintainer script.
        files = sorted((line.split()[0], line.split()[1], line.split()[-1])
                       for line in self.deb("-c", path).splitlines() if not line.endswith("/"))
        self.assertEqual(files, [("-rw-r--r--", "root/root", "./usr/share/keyrings/hd-archive-keyring.pgp"),
                                 ("-rw-r--r--", "root/root", "./usr/share/keyrings/hd-dev-archive-keyring.pgp"),
                                 ("-rw-r--r--", "root/root", "./usr/share/man/man7/hd-archive-keyring.7.gz")])
        folders = [line.split()[0] for line in self.deb("-c", path).splitlines() if line.endswith("/")]
        self.assertEqual(set(folders), {"drwxr-xr-x"})
        with tempfile.TemporaryDirectory() as directory:
            run(["dpkg-deb", "-e", path, os.path.join(directory, "control")], check=True)
            self.assertEqual(os.listdir(os.path.join(directory, "control")), ["control"])
            run(["dpkg-deb", "-x", path, os.path.join(directory, "root")], check=True)
            for name, file_name in hd_ca_vault.KEYRING_NAMES.items():
                with open(os.path.join(directory, "root", "usr/share/keyrings", file_name), "rb") as f:
                    data = f.read()
                self.assertEqual(data, self.vault.repository_keyring(name))
                # Nothing secret.
                packets = self.packets(data)
                self.assertNotIn("secret", packets)
                self.assertEqual(packets.count(":public key packet:"), 1)

    def test_every_step_on_a_keyring_makes_the_next_version(self):
        self.now += DAY
        _, _, package = self.vault.repository_subkey("repo-dev")
        self.assertEqual(os.path.basename(package), "hd-archive-keyring_2_all.deb")
        self.assertEqual(self.vault.keyring_package(), (2, package))
        # The keyring of repo-dev in the package has the new subkey.
        with tempfile.TemporaryDirectory() as directory:
            run(["dpkg-deb", "-x", package, directory], check=True)
            with open(os.path.join(directory, "usr/share/keyrings/hd-dev-archive-keyring.pgp"), "rb") as f:
                self.assertEqual(f.read(), self.vault.repository_keyring("repo-dev"))
        _, package = self.vault.repository_revoke("repo-dev", self.made["repo-dev"][1]["fingerprint"])
        self.assertEqual(os.path.basename(package), "hd-archive-keyring_3_all.deb")
        # Only the latest is kept, and the manifest covers it.
        self.assertEqual(sorted(entry for entry in os.listdir(os.path.join(self.path, "repository"))
                                if entry.endswith(".deb")), ["hd-archive-keyring_3_all.deb"])
        self.assertIn("repository/hd-archive-keyring_3_all.deb", hd_ca_vault.check_folder(self.path))
        self.assertIn("Keyring package: hd-archive-keyring_3_all.deb", self.vault.summary())
        self.assertEqual(self.deb("-f", package, "Version"), "3\n")
        # The renewal of the intermediate changes no keyring.
        self.vault.renew()
        self.assertEqual(self.vault.keyring_package()[0], 3)

    def test_two_packages_are_refused(self):
        shutil.copy(os.path.join(self.path, "repository", "hd-archive-keyring_1_all.deb"),
                    os.path.join(self.path, "repository", "hd-archive-keyring_7_all.deb"))
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "holds 2 packages hd-archive-keyring"):
            self.vault.keyring_package()

    def test_without_dpkg_deb_nothing_changes(self):
        before = hd_ca_vault.read_manifest(self.path)
        original = hd_ca_vault.DPKG_DEB
        hd_ca_vault.DPKG_DEB = os.path.join(self.dir, "no-dpkg-deb")
        self.addCleanup(setattr, hd_ca_vault, "DPKG_DEB", original)
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "no-dpkg-deb is not installed"):
            self.vault.repository_subkey("repo")
        self.assertEqual(hd_ca_vault.check_folder(self.path), before)

    def test_summary(self):
        lines = self.vault.summary()
        self.assertIn(f"Key of repo:     {self.made['repo'][0]}", lines)
        self.assertTrue(any(line.strip().startswith(f"subkey {self.made['repo-dev'][1]['fingerprint']} ")
                            for line in lines))

    def test_paper_holds_the_primary_keys(self):
        archive = self.vault.paper_archive()
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            self.assertEqual(tar.getnames(), hd_ca_vault.PAPER_FILES + ["repository/repo/primary.pgp",
                                                                       "repository/repo-dev/primary.pgp"])
        self.assertEqual(hd_ca_vault.paper_repositories(archive), ["repo", "repo-dev"])
        # The version of hd-archive-keyring on the systems is needed, a positive whole number.
        restored = os.path.join(self.dir, "restored")
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "give the version of hd-archive-keyring"):
            hd_ca_vault.restore(restored, archive)
        for wrong in ("0", "-3", "1.5", "x", 0):
            with self.assertRaisesRegex(hd_ca_vault.VaultError, "is not a version of hd-archive-keyring"):
                hd_ca_vault.restore(restored, archive, wrong)
        self.assertFalse(os.path.exists(restored))
        hd_ca_vault.restore(restored, archive, "41")
        self.assertIn("repository/keyring-version", hd_ca_vault.check_folder(restored))
        # It is no key: the check of a restored vault against the stick leaves it out.
        extra = hd_ca_vault.compare(restored, self.path, same=False)
        self.assertIn("repository/hd-archive-keyring_1_all.deb", extra)
        self.assertNotIn("repository/keyring-version", extra)
        vault = hd_ca_vault.Vault(restored, clock=lambda: self.now)
        self.assertIn(f"Key of repo:     {self.made['repo'][0]}", vault.summary())
        self.assertIn("Keyring package: none yet, the next is version 42", vault.summary())
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "no package hd-archive-keyring"):
            vault.anchors(os.path.join(self.dir, "anchors"))
        # The estate is not used: the first subkey makes a keyring from the primary key, with the
        # new subkey alone, and the package waits for the keyring of the other repository.
        new, _, package = vault.repository_subkey("repo")
        self.assertIsNone(package)
        self.assertEqual([subkey["fingerprint"] for subkey in vault.repository_keys("repo")[1]], [new["fingerprint"]])
        with tempfile.TemporaryDirectory() as home:
            records = run(["gpg", "--homedir", home, "--batch", "--with-colons", "--show-keys",
                           os.path.join(restored, "repository", "repo", "keyring.pgp")]).stdout
        self.assertEqual([line.split(":")[0] for line in records.splitlines() if line.startswith(("pub:", "sub:"))],
                         ["pub", "sub"])
        self.assertIn(f"fpr:::::::::{self.made['repo'][0]}:", records)
        _, _, package = vault.repository_subkey("repo-dev")
        self.assertEqual(os.path.basename(package), "hd-archive-keyring_42_all.deb")
        self.assertFalse(os.path.exists(os.path.join(restored, "repository", "keyring-version")))
        hd_ca_vault.check_folder(restored)
        self.assertEqual(vault.next_keyring_version(), 43)

    def test_restore_without_repositories_takes_no_version(self):
        self.addCleanup(shutil.rmtree, os.path.join(self.dir, "other"), True)
        other = hd_ca_vault.Vault(os.path.join(self.dir, "other"))
        other.init(DOMAIN)
        archive = other.paper_archive()
        self.assertEqual(hd_ca_vault.paper_repositories(archive), [])
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "holds no keys of a repository"):
            hd_ca_vault.restore(os.path.join(self.dir, "restored"), archive, 3)
        hd_ca_vault.restore(os.path.join(self.dir, "restored"), archive)

    def test_commands(self):
        result = self.hd_ca("repo-subkey", self.path, "repo-dev")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, r"Made the signing subkey [0-9A-F]{40} of repo-dev, until ")
        self.assertIn("Built hd-archive-keyring_2_all.deb.", result.stdout)
        old = self.made["repo-dev"][1]["fingerprint"]
        result = self.hd_ca("repo-revoke", self.path, "repo-dev", old, "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"subkey {old} ", result.stdout)
        self.assertIn("Built hd-archive-keyring_3_all.deb.", result.stdout)
        # A vault restored from paper builds its keyring from the primary key: --keyring is gone.
        result = self.hd_ca("repo-subkey", self.path, "repo", "--keyring", "keyring.pgp")
        self.assertEqual(result.returncode, 2)
        result = self.hd_ca("repo-init", self.path)
        self.assertEqual(result.returncode, 1)
        self.assertIn("has the keys of repo already", result.stderr)
        result = self.hd_ca("repo-subkey", self.path, "other")
        self.assertEqual(result.returncode, 2)

    @unittest.skipUnless(os.path.exists(hd_ca_vault.AGE), "age is not installed")
    def test_restore_command_asks_for_the_version_of_the_package(self):
        # The armour of the paper copy, as hd-ca vault paper writes it into paper.age.
        paper = os.path.join(self.dir, "paper")
        os.makedirs(paper)
        with open(os.path.join(paper, "paper.tar.gz"), "wb") as f:
            f.write(self.vault.paper_archive())
        status, output = run_in_terminal([hd_ca_vault.AGE, "-p", "-a", "-o", os.path.join(paper, "paper.age"),
                                          os.path.join(paper, "paper.tar.gz")], PASSPHRASE)
        self.assertEqual(status, 0, output)
        restored = os.path.join(self.dir, "given")
        status, output = run_in_terminal([sys.executable, HD_CA, "vault", "restore", restored,
                                          os.path.join(paper, "paper.age"), "--keyring-version", "9"], PASSPHRASE)
        self.assertEqual(status, 0, output)
        self.assertIn("The next hd-archive-keyring is version 10", output)
        result = self.hd_ca("check", restored, "--part-of", self.path)
        self.assertEqual(result.returncode, 0, result.stderr)
        restored = os.path.join(self.dir, "asked")
        status, output = run_in_terminal([sys.executable, HD_CA, "vault", "restore", restored,
                                          os.path.join(paper, "paper.age")], [PASSPHRASE, "12"])
        self.assertEqual(status, 0, output)
        self.assertIn("Version of hd-archive-keyring on the systems:", output)
        self.assertEqual(hd_ca_vault.Vault(restored).next_keyring_version(), 13)

    @unittest.skipUnless(os.path.exists(hd_ca_vault.AGE), "age is not installed")
    def test_export_for_the_repository_host(self):
        transfer = os.path.join(self.dir, "transfer")
        status, output = run_in_terminal([sys.executable, HD_CA, "vault", "repo-export", self.path, "repo",
                                          transfer], PASSPHRASE)
        self.assertEqual(status, 0, output)
        path = os.path.join(transfer, "repo-signing.age")
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        pid, terminal = pty.fork()
        if pid == 0:
            os.execv(hd_ca_vault.AGE, [hd_ca_vault.AGE, "-d", "-o", os.path.join(self.dir, "plain"), path])
        data = b""
        while True:
            try:
                chunk = os.read(terminal, 1024)
            except OSError:
                break
            if not chunk:
                break
            data += chunk
            if chunk.rstrip().endswith(b":"):
                os.write(terminal, PASSPHRASE.encode() + b"\n")
        os.waitpid(pid, 0)
        with open(os.path.join(self.dir, "plain"), "rb") as f:
            self.assertEqual(f.read(), self.vault.signing_export_archive("repo")[0])
        # The package goes next to it, unencrypted; repo-dev of the same session writes the same.
        self.assertEqual(self.read_bytes(os.path.join(transfer, "hd-archive-keyring_1_all.deb")),
                         self.read_bytes("repository/hd-archive-keyring_1_all.deb"))
        self.assertIn("hd-archive-keyring_1_all.deb next to it, unencrypted", output)
        status, output = run_in_terminal([sys.executable, HD_CA, "vault", "repo-export", self.path, "repo",
                                          transfer], PASSPHRASE)
        self.assertEqual(status, 1)
        self.assertIn("exists already", output)
        status, output = run_in_terminal([sys.executable, HD_CA, "vault", "repo-export", self.path, "repo-dev",
                                          transfer], PASSPHRASE)
        self.assertEqual(status, 0, output)
        self.assertEqual(sorted(os.listdir(transfer)),
                         ["hd-archive-keyring_1_all.deb", "repo-dev-signing.age", "repo-signing.age"])


if __name__ == "__main__":
    unittest.main()
