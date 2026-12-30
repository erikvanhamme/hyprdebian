# Tests for hd_ca, the library of the issuer of the package hd-ca. Each test makes a test vault in
# a temporary directory, with openssl and ssh-keygen: an X.509 root for the domain hdtest.internal
# with its CRL, an intermediate, and the online and standby ssh host CA and user CA keys; and an
# issuer on a state folder there. The certificates it issues are checked with openssl verify
# against the test root and with ssh-keygen -L, the combined CRL with openssl crl, openssl verify
# -crl_check_all and curl --crlfile against a local TLS server, the KRLs with ssh-keygen -Q, and the
# issuance log with hyprdebian.issuance. Also the refusals of CA-10, and the session certificates of
# ADR 0016 on signatures of the fake FIDO2 key of hd-base/tests/sk_fixture.py, with every check of
# a session request.

import base64
import hashlib
import http.server
import os
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest

PACKAGES_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
# The modules of this repository, also when hd-base or hd-ca is installed.
sys.path.insert(0, os.path.join(PACKAGES_DIR, 'hd-base', 'lib'))
sys.path.insert(0, os.path.join(PACKAGES_DIR, 'hd-ca', 'lib'))
sys.path.insert(0, os.path.join(PACKAGES_DIR, 'hd-base', 'tests'))
import hd_ca  # noqa: E402
from hyprdebian import issuance, session_request  # noqa: E402
from sk_fixture import FakeSecurityKey  # noqa: E402

DOMAIN = "hdtest.internal"
SSH_KEYGEN = hd_ca.SSH_KEYGEN
OPENSSL = hd_ca.OPENSSL
CURL = shutil.which("curl")
DAY = 24 * 3600

# The extensions of the root, as a vault session gives them: the name constraint of the domain,
# no IP addresses.
ROOT_EXTENSIONS = [
    "basicConstraints = critical,CA:TRUE",
    "keyUsage = critical,keyCertSign,cRLSign",
    f"nameConstraints = critical,permitted;DNS:{DOMAIN},excluded;IP:0.0.0.0/0.0.0.0,excluded;IP:::/::",
    "subjectKeyIdentifier = hash"]
INTERMEDIATE_EXTENSIONS = [
    "basicConstraints = critical,CA:TRUE,pathlen:0",
    "keyUsage = critical,keyCertSign,cRLSign",
    "subjectKeyIdentifier = hash",
    "authorityKeyIdentifier = keyid:always"]


def make_key(key_type="P-256"):
    """A private key in PEM: EC on a curve, ED25519 or RSA."""
    if key_type == "ED25519":
        arguments = ["-algorithm", "ED25519"]
    elif key_type == "RSA":
        arguments = ["-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048"]
    else:
        arguments = ["-algorithm", "EC", "-pkeyopt", f"ec_paramgen_curve:{key_type}"]
    return hd_ca.openssl(["genpkey"] + arguments)


def public_of(key):
    return hd_ca.openssl(["pkey", "-pubout"], input=key.encode())


def key_fingerprint(key):
    """The SHA256: fingerprint of the DER public key of a private key."""
    der = subprocess.run([OPENSSL, "pkey", "-pubout", "-outform", "DER"], input=key.encode(),
                         capture_output=True, check=True).stdout
    return "SHA256:" + base64.b64encode(hashlib.sha256(der).digest()).decode().rstrip("=")


def serial_of(pem):
    """The serial of a certificate, in the form of the log."""
    out = hd_ca.openssl(["x509", "-noout", "-serial"], input=pem.encode())
    return format(int(out.strip().split("=")[1], 16), "x")


def make_root():
    """A root as a vault session makes it: 20 years. Returns its PEM and its key."""
    key = make_key("P-384")
    pem = hd_ca.openssl(["x509", "-new", "-subj", "/CN=HyprDebian Estate test root", "-key", "{root.key}",
                         "-not_before", hd_ca.generalized_time(time.time() - DAY),
                         "-not_after", hd_ca.generalized_time(time.time() + 20 * 365 * DAY),
                         "-extfile", "{ext.cnf}", "-extensions", "ext"],
                        files={"root.key": key, "ext.cnf": "[ext]\n" + "\n".join(ROOT_EXTENSIONS) + "\n"})
    return pem, key


def make_root_crl(root, key, number, revoked=()):
    return hd_ca.sign_crl(root, key, number, [(serial, time.time()) for serial in revoked], time.time())


def make_intermediate(root, root_key, label, not_before=None):
    """An intermediate as a vault session makes it: 2 years, pathLenConstraint 0. Returns its PEM
    and its key."""
    key = make_key("P-384")
    start = not_before or time.time() - 3600
    pem = hd_ca.sign_certificate(root, root_key, f"HyprDebian Estate test {label}", public_of(key),
                                 format(int.from_bytes(os.urandom(19), "big") | 1, "x"),
                                 start, start + 730 * DAY, INTERMEDIATE_EXTENSIONS)
    return pem, key


def make_ssh_key(directory, file_name, key_type="ed25519"):
    """An ssh key without a passphrase. Returns the path of the private key and the public key."""
    path = os.path.join(directory, file_name)
    subprocess.run([SSH_KEYGEN, "-q", "-t", key_type, "-N", "", "-C", file_name, "-f", path], check=True)
    with open(path + ".pub") as f:
        return path, f.read().strip()


def sk_public_key():
    """The public key of an Ed25519 key on a security key, made up: its type, 32 bytes of key and
    the application ssh:."""
    def string(data):
        return len(data).to_bytes(4, "big") + data
    blob = string(b"sk-ssh-ed25519@openssh.com") + string(os.urandom(32)) + string(b"ssh:")
    return "sk-ssh-ed25519@openssh.com " + base64.b64encode(blob).decode() + " fido-a"


def csr_for(key, common_name="anything"):
    return hd_ca.openssl(["req", "-new", "-key", "{key.pem}", "-subj", f"/CN={common_name}"],
                         files={"key.pem": key})


def run(command, **kwargs):
    return subprocess.run(command, capture_output=True, text=True, **kwargs)


def split_pem(data, label):
    return re.findall(rf"-----BEGIN {label}-----\n.*?-----END {label}-----\n", data, re.S)


class Vault(unittest.TestCase):
    """A test vault and an issuer on a state folder in a temporary directory."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="hd-ca-test-")
        self.addCleanup(self.directory.cleanup)
        self.dir = self.directory.name
        self.root, self.root_key = make_root()
        self.root_file = self.write("root.pem", self.root)
        self.intermediate, intermediate_key = make_intermediate(self.root, self.root_key, "intermediate 1")
        self.intermediate_file = self.write("intermediate.pem", self.intermediate)
        self.intermediate_serial = serial_of(self.intermediate)
        self.host_ca, self.host_ca_pub = make_ssh_key(self.dir, "host-ca")
        self.user_ca, self.user_ca_pub = make_ssh_key(self.dir, "user-ca")
        self.standby_host_ca, _ = make_ssh_key(self.dir, "standby-host-ca")
        self.state = os.path.join(self.dir, "state")
        self.issuer = hd_ca.Issuer(self.state)
        self.issuer.setup(self.root, make_root_crl(self.root, self.root_key, 1))
        self.issuer.add_intermediate(self.intermediate, intermediate_key)
        for kind, path in (("host", self.host_ca), ("user", self.user_ca)):
            with open(path, "rb") as f:
                self.issuer.set_ssh_ca(kind, f.read())

    def write(self, file_name, data):
        path = os.path.join(self.dir, file_name)
        with open(path, "wb" if isinstance(data, bytes) else "w") as f:
            f.write(data)
        return path

    def machine(self, host="beast", type_="machine", key=None, authorised_by="console"):
        """Issues an X.509 certificate for host. Returns the Issued and the key."""
        key = key or make_key()
        return self.issuer.issue_x509(type_, f"{host}.{DOMAIN}", csr_for(key), authorised_by), key

    def verify(self, pem, purpose, crl=False):
        """Runs openssl verify on a certificate, followed by its intermediate, against the test
        root. Returns the result."""
        leaf = self.write("leaf.pem", split_pem(pem, "CERTIFICATE")[0])
        command = [OPENSSL, "verify", "-CAfile", self.root_file, "-untrusted", self.intermediate_file,
                   "-purpose", purpose]
        if crl:
            command += ["-crl_check_all", "-CRLfile", os.path.join(self.state, "crl.pem")]
        return run(command + [leaf])

    def ssh_certificate(self, issued, file_name="key-cert.pub"):
        """ssh-keygen -L of an ssh certificate. Returns its output."""
        path = self.write(file_name, issued.certificate)
        result = run([SSH_KEYGEN, "-L", "-f", path])
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout


def der_of(pem):
    """The DER of the first certificate in a PEM text."""
    return subprocess.run([OPENSSL, "x509", "-outform", "DER"], input=pem.encode(),
                          capture_output=True, check=True).stdout


class TestCertificate(unittest.TestCase):
    """Certificate keeps the certificate as it was signed: OpenSSL 4.0 prints a certificate read
    with -ext with only the extensions it names, and with a signature that no longer verifies."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="hd-ca-test-")
        self.addCleanup(self.directory.cleanup)
        self.root, self.root_key = make_root()

    def test_keeps_every_extension(self):
        certificate = hd_ca.Certificate(self.root)
        self.assertEqual(der_of(certificate.pem), der_of(self.root))
        text = run([OPENSSL, "x509", "-noout", "-text"], input=certificate.pem).stdout
        self.assertIn("X509v3 Key Usage: critical", text)
        self.assertIn("X509v3 Subject Key Identifier:", text)
        self.assertIn("X509v3 Name Constraints: critical", text)
        self.assertIn("X509v3 Basic Constraints: critical", text)

    def test_still_verifies(self):
        certificate = hd_ca.Certificate(self.root)
        path = os.path.join(self.directory.name, "root.pem")
        with open(path, "w") as f:
            f.write(certificate.pem)
        result = run([OPENSSL, "verify", "-check_ss_sig", "-CAfile", path, path])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_signs_an_intermediate(self):
        root = hd_ca.Certificate(self.root)
        intermediate, _ = make_intermediate(root.pem, self.root_key, "intermediate 1")
        self.assertTrue(hd_ca.issued_by(hd_ca.Certificate(intermediate), root))

    def test_fields(self):
        certificate = hd_ca.Certificate(self.root)
        self.assertTrue(certificate.ca)
        self.assertIsNone(certificate.path_length)
        self.assertEqual(certificate.permitted_dns, [DOMAIN])
        self.assertEqual(certificate.serial, serial_of(self.root))
        self.assertEqual(certificate.subject, "CN=HyprDebian Estate test root")
        self.assertEqual(certificate.public_key,
                         hd_ca.openssl(["x509", "-noout", "-pubkey"], input=self.root.encode()))

    def test_normalised_pem(self):
        """Text around the certificate, a second certificate after it and other line lengths give
        the same PEM as the certificate alone."""
        der = der_of(self.root)
        body = base64.b64encode(der).decode()
        long_lines = "\n".join(body[i:i + 76] for i in range(0, len(body), 76))
        other, _ = make_root()
        pem = ("subject=CN=HyprDebian Estate test root\n-----BEGIN CERTIFICATE-----\n" + long_lines
               + "\n-----END CERTIFICATE-----\n" + other)
        self.assertEqual(hd_ca.Certificate(pem).pem, hd_ca.Certificate(self.root).pem)
        self.assertEqual(hd_ca.Certificate(self.root).pem, self.root)


class TestX509(Vault):

    def test_machine_certificate(self):
        issued, key = self.machine()
        self.assertEqual(self.verify(issued.certificate, "sslclient").returncode, 0)
        self.assertNotEqual(self.verify(issued.certificate, "sslserver").returncode, 0)
        text = run([OPENSSL, "x509", "-noout", "-text"], input=issued.certificate).stdout
        self.assertIn(f"Subject: CN=beast.{DOMAIN}\n", text)
        self.assertRegex(text, rf"X509v3 Subject Alternative Name: \n\s+DNS:beast\.{DOMAIN}\n")
        self.assertRegex(text, r"X509v3 Extended Key Usage: \n\s+TLS Web Client Authentication\n")
        self.assertRegex(text, r"X509v3 Basic Constraints: critical\n\s+CA:FALSE\n")
        self.assertEqual(issued.entry["not_after"] - issued.entry["not_before"],
                         hd_ca.LIFETIME + hd_ca.BACKDATE)
        dates = run([OPENSSL, "x509", "-noout", "-dates", "-dateopt", "iso_8601"],
                    input=issued.certificate).stdout
        for field in ("not_before", "not_after"):
            self.assertIn(time.strftime("%Y-%m-%d %H:%M:%SZ", time.gmtime(issued.entry[field])), dates)
        self.assertEqual(issued.entry["serial"], serial_of(issued.certificate))
        self.assertEqual(issued.entry["fingerprint"], issued.entry["serial"])
        self.assertEqual(issued.entry["key"], key_fingerprint(key))
        self.assertEqual(issued.entry["issuer"], self.intermediate_serial)
        self.assertEqual(issued.entry["authorised_by"], "console")
        # The intermediate follows the certificate, the chain a server presents.
        self.assertEqual(split_pem(issued.certificate, "CERTIFICATE")[1], self.intermediate)

    def test_server_certificate(self):
        issued, _ = self.machine("dash", "server")
        self.assertEqual(self.verify(issued.certificate, "sslserver").returncode, 0)
        self.assertNotEqual(self.verify(issued.certificate, "sslclient").returncode, 0)

    def test_serials_random_and_unique(self):
        serials = {self.machine(f"host{number}")[0].entry["serial"] for number in range(20)}
        self.assertEqual(len(serials), 20)
        for serial in serials:
            self.assertGreater(len(serial), 30)

    def test_names_outside_the_domain(self):
        key = make_key()
        for bad in ["beast", "beast.example.net", f"a.b.{DOMAIN}", f"Beast.{DOMAIN}", DOMAIN,
                    f"-x.{DOMAIN}"]:
            with self.assertRaises(hd_ca.IssuerError):
                self.issuer.issue_x509("machine", bad, csr_for(key), "console")

    def test_key_types(self):
        for key_type in ["RSA", "P-521"]:
            with self.assertRaises(hd_ca.IssuerError):
                self.issuer.issue_x509("machine", f"beast.{DOMAIN}", csr_for(make_key(key_type)), "console")
        for number, key_type in enumerate(["P-384", "ED25519"]):
            issued, _ = self.machine(f"host{number}", key=make_key(key_type))
            self.assertEqual(self.verify(issued.certificate, "sslclient").returncode, 0)

    def test_request_whose_signature_does_not_check(self):
        csr = csr_for(make_key())
        lines = csr.splitlines()
        der = bytearray(base64.b64decode("".join(lines[1:-1])))
        der[-5] ^= 1
        bad = lines[0] + "\n" + base64.encodebytes(bytes(der)).decode() + lines[-1] + "\n"
        with self.assertRaisesRegex(hd_ca.IssuerError, "signature"):
            self.issuer.issue_x509("machine", f"beast.{DOMAIN}", bad, "console")

    def test_bad_authority(self):
        for bad in ["owner", "manager:abc", "machine:XYZ", ""]:
            with self.assertRaises(hd_ca.IssuerError):
                self.machine(authorised_by=bad)

    def test_newest_intermediate_signs(self):
        newer, key = make_intermediate(self.root, self.root_key, "intermediate 2",
                                       time.time() - 1800)
        self.issuer.add_intermediate(newer, key)
        issued, _ = self.machine()
        self.assertEqual(issued.entry["issuer"], serial_of(newer))
        # Revoked by the root, it signs no more, and the older one takes over.
        self.issuer.set_root_crl(make_root_crl(self.root, self.root_key, 2, [serial_of(newer)]))
        issued, _ = self.machine("box")
        self.assertEqual(issued.entry["issuer"], self.intermediate_serial)

    def test_older_root_crl_refused(self):
        self.issuer.set_root_crl(make_root_crl(self.root, self.root_key, 5))
        with self.assertRaises(hd_ca.IssuerError):
            self.issuer.set_root_crl(make_root_crl(self.root, self.root_key, 4))

    def test_intermediate_of_another_root_refused(self):
        other, other_key = make_root()
        intermediate, key = make_intermediate(other, other_key, "stray")
        with self.assertRaises(hd_ca.IssuerError):
            self.issuer.add_intermediate(intermediate, key)

    def test_another_root_refused(self):
        other, other_key = make_root()
        with self.assertRaises(hd_ca.IssuerError):
            self.issuer.setup(other, make_root_crl(other, other_key, 1))


class TestSsh(Vault):

    def test_host_certificate(self):
        _, public = make_ssh_key(self.dir, "host")
        issued = self.issuer.issue_host(f"beast.{DOMAIN}", public, "console")
        listing = self.ssh_certificate(issued)
        self.assertIn("host certificate", listing)
        self.assertRegex(listing, rf'Key ID: "beast\.{DOMAIN}"')
        self.assertRegex(listing, rf"Principals: \n\s+beast\n\s+beast\.{DOMAIN}\n")
        self.assertIn(f"Signing CA: ED25519 {self.issuer.ssh_ca_fingerprint('host')}", listing)
        self.assertIn(f"Serial: {issued.entry['serial']}", listing)
        self.assertEqual(issued.entry["not_after"] - issued.entry["not_before"],
                         hd_ca.LIFETIME + hd_ca.BACKDATE)
        self.assertEqual(issued.entry["principals"], ["beast", f"beast.{DOMAIN}"])
        blob = base64.b64decode(issued.certificate.split()[1])
        self.assertEqual(issued.entry["fingerprint"], hashlib.sha256(blob).hexdigest())

    def test_host_key_must_be_ed25519(self):
        _, public = make_ssh_key(self.dir, "host-ecdsa", "ecdsa")
        with self.assertRaises(hd_ca.IssuerError):
            self.issuer.issue_host(f"beast.{DOMAIN}", public, "console")

    def test_login_certificate(self):
        _, public = make_ssh_key(self.dir, "fido-a")
        issued = self.issuer.issue_login("erik", "fido-a", public, "manager:SHA256:" + "A" * 43)
        listing = self.ssh_certificate(issued)
        self.assertIn("user certificate", listing)
        self.assertIn('Key ID: "erik@fido-a"', listing)
        self.assertRegex(listing, r"Principals: \n\s+erik\n\s+Critical Options: \(none\)")
        self.assertIn(f"Signing CA: ED25519 {self.issuer.ssh_ca_fingerprint('user')}", listing)
        extensions = re.findall(r"^\s+(permit-\S+|no-\S+)$", listing.split("Extensions:")[1], re.M)
        self.assertEqual(sorted(extensions), sorted(hd_ca.LOGIN_PERMITS))
        self.assertNotIn("permit-agent-forwarding", listing)

    def test_login_certificate_of_a_security_key(self):
        issued = self.issuer.issue_login("erik", "fido-b", sk_public_key(), "console")
        listing = self.ssh_certificate(issued)
        self.assertIn("Type: sk-ssh-ed25519-cert-v01@openssh.com user certificate", listing)
        self.assertNotIn("no-touch-required", listing)

    def test_upload_certificate(self):
        _, public = make_ssh_key(self.dir, "fido-a")
        issued = self.issuer.issue_upload("erik@fido-a", public, "console")
        listing = self.ssh_certificate(issued)
        self.assertRegex(listing, r"Principals: \n\s+hd-repo-upload\n\s+Critical Options: \(none\)\n"
                                  r"\s+Extensions: \(none\)")

    def test_login_and_upload_of_one_key(self):
        _, public = make_ssh_key(self.dir, "fido-a")
        self.issuer.issue_login("erik", "fido-a", public, "console")
        self.issuer.issue_upload("erik@fido-a", public, "console")
        # And renewed.
        self.issuer.issue_login("erik", "fido-a", public, "console")

    def test_refused_logins(self):
        _, public = make_ssh_key(self.dir, "fido-a")
        for user in ["root", "repo", "hd-repo-upload", "Erik", "a b"]:
            with self.assertRaises(hd_ca.IssuerError):
                self.issuer.issue_login(user, "fido-a", public, "console")
        with self.assertRaises(hd_ca.IssuerError):
            self.issuer.issue_login("erik", "fido a", public, "console")

    def test_ssh_serials_unique(self):
        serials = set()
        for number in range(10):
            _, public = make_ssh_key(self.dir, f"host{number}")
            serials.add(self.issuer.issue_host(f"host{number}.{DOMAIN}", public, "console").entry["serial"])
        self.assertEqual(len(serials), 10)

    def test_ca_key_for_one_kind_only(self):
        with open(self.host_ca, "rb") as f:
            with self.assertRaises(hd_ca.IssuerError):
                self.issuer.set_ssh_ca("user", f.read())


class TestLists(Vault):

    def crls(self):
        with open(os.path.join(self.state, "crl.pem")) as f:
            return split_pem(f.read(), "X509 CRL")

    def crl_text(self, pem):
        result = run([OPENSSL, "crl", "-noout", "-text"], input=pem)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def krl_listing(self, kind):
        result = run([SSH_KEYGEN, "-Q", "-l", "-f", os.path.join(self.state, f"{kind}.krl")])
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def krl_query(self, kind, *files):
        return run([SSH_KEYGEN, "-Q", "-f", os.path.join(self.state, f"{kind}.krl")] + list(files))

    def test_combined_crl(self):
        crls = self.crls()
        self.assertEqual(len(crls), 2)
        root_text, intermediate_text = (self.crl_text(crl) for crl in crls)
        self.assertIn("Issuer: CN=HyprDebian Estate test root", root_text)
        self.assertIn("Issuer: CN=HyprDebian Estate test intermediate 1", intermediate_text)
        self.assertIn("Next Update: Dec 31 23:59:59 9999 GMT", intermediate_text)
        number = int(re.search(r"X509v3 CRL Number: \n\s+(\d+)", intermediate_text).group(1))
        self.assertEqual((number, number), self.issuer.counters())
        issued, _ = self.machine()
        self.issuer.revoke_certificate(issued.entry["serial"], "console")
        text = self.crl_text(self.crls()[1])
        self.assertEqual(int(re.search(r"X509v3 CRL Number: \n\s+(\d+)", text).group(1)), number + 1)
        # openssl prints the serial in upper case, with an even number of digits.
        serial = issued.entry["serial"].upper()
        if len(serial) % 2:
            serial = "0" + serial
        self.assertIn(f"Serial Number: {serial}", text)

    def test_openssl_verify_refuses_a_revoked_certificate(self):
        issued, _ = self.machine()
        other, _ = self.machine("box")
        self.assertEqual(self.verify(issued.certificate, "sslclient", crl=True).returncode, 0)
        self.issuer.revoke_certificate(issued.entry["serial"], "manager:SHA256:" + "B" * 43)
        result = self.verify(issued.certificate, "sslclient", crl=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("certificate revoked", result.stdout + result.stderr)
        self.assertEqual(self.verify(other.certificate, "sslclient", crl=True).returncode, 0)

    def test_nothing_is_taken_off(self):
        first, _ = self.machine()
        second, _ = self.machine("box")
        self.issuer.revoke_certificate(first.entry["serial"], "console")
        self.assertIsNone(self.issuer.revoke_certificate(first.entry["serial"], "console"))
        self.issuer.revoke_certificate(second.entry["serial"], "console")
        text = self.crl_text(self.crls()[1])
        self.assertEqual(text.count("Serial Number:"), 2)

    def test_revocation_by_a_machine_refused(self):
        issued, _ = self.machine()
        with self.assertRaises(hd_ca.IssuerError):
            self.issuer.revoke_certificate(issued.entry["serial"], "machine:" + issued.entry["serial"])
        with self.assertRaises(hd_ca.IssuerError):
            self.issuer.revoke_certificate("abc", "console")

    @unittest.skipUnless(CURL, "curl is not installed")
    def test_curl_refuses_a_revoked_server(self):
        issued, key = self.machine("dash", "server")
        chain = self.write("server.pem", issued.certificate)
        key_file = self.write("server.key", key)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_3
        context.load_cert_chain(chain, key_file)

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port = server.server_address[1]

        def curl():
            return run([CURL, "--silent", "--show-error", "--max-time", "10",
                        "--resolve", f"dash.{DOMAIN}:{port}:127.0.0.1", "--cacert", self.root_file,
                        "--crlfile", os.path.join(self.state, "crl.pem"),
                        f"https://dash.{DOMAIN}:{port}/"])

        result = curl()
        self.assertEqual((result.returncode, result.stdout), (0, "ok"), result.stderr)
        self.issuer.revoke_certificate(issued.entry["serial"], "console")
        result = curl()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("revoked", result.stderr)

    def test_host_krl(self):
        _, public = make_ssh_key(self.dir, "host")
        _, other = make_ssh_key(self.dir, "other")
        issued = self.issuer.issue_host(f"beast.{DOMAIN}", public, "console")
        kept = self.issuer.issue_host(f"box.{DOMAIN}", other, "console")
        certificate = self.write("host-cert.pub", issued.certificate)
        kept_certificate = self.write("other-cert.pub", kept.certificate)
        # A certificate of the standby CA for the same key.
        subprocess.run([SSH_KEYGEN, "-q", "-s", self.standby_host_ca, "-I", "standby", "-h", "-n", "beast",
                        "-V", "+1d", os.path.join(self.dir, "host.pub")], check=True)
        standby = os.path.join(self.dir, "host-cert.pub")
        _, version = self.issuer.counters()
        self.assertIn(f"# KRL version {version}", self.krl_listing("host"))
        self.assertEqual(self.krl_query("host", certificate).returncode, 0)
        self.issuer.revoke_key(public, "console")
        self.assertIn(f"# KRL version {version + 1}", self.krl_listing("host"))
        self.assertIn(f"# KRL version {version + 1}", self.krl_listing("user"))
        for path in (certificate, standby, os.path.join(self.dir, "host.pub")):
            result = self.krl_query("host", path)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("REVOKED", result.stdout)
        self.assertEqual(self.krl_query("host", kept_certificate).returncode, 0)
        self.assertEqual(self.krl_query("user", certificate).returncode, 0)
        # Nothing is taken off by a later revocation.
        self.issuer.revoke_key(other, "console")
        self.assertIn("REVOKED", self.krl_query("host", certificate).stdout)

    def test_user_krl(self):
        _, public = make_ssh_key(self.dir, "fido-a")
        login = self.issuer.issue_login("erik", "fido-a", public, "console")
        upload = self.issuer.issue_upload("erik@fido-a", public, "console")
        entry = self.issuer.revoke_key(public, "manager:SHA256:" + "C" * 43)
        self.assertEqual((entry["type"], entry["krl"], entry["name"]), ("user-key", "user", "erik@fido-a"))
        for issued in (login, upload):
            path = self.write("fido-a-cert.pub", issued.certificate)
            self.assertIn("REVOKED", self.krl_query("user", path).stdout)
            self.assertEqual(self.krl_query("host", path).returncode, 0)
        self.assertIsNone(self.issuer.revoke_key(public, "console"))

    def test_revoke_a_key_never_certified(self):
        _, public = make_ssh_key(self.dir, "stray")
        with self.assertRaises(hd_ca.IssuerError):
            self.issuer.revoke_key(public, "console")
        self.issuer.revoke_key(public, "console", krl="user")
        self.assertIn("REVOKED", self.krl_query("user", os.path.join(self.dir, "stray.pub")).stdout)

    def test_empty_krls(self):
        for kind in ("host", "user"):
            self.assertNotIn("hash:", self.krl_listing(kind))


class TestRules(Vault):
    """CA-10."""

    def test_host_key_of_another_host(self):
        _, public = make_ssh_key(self.dir, "host")
        self.issuer.issue_host(f"beast.{DOMAIN}", public, "console")
        self.issuer.issue_host(f"beast.{DOMAIN}", public, "console")
        with self.assertRaises(hd_ca.RefusedError):
            self.issuer.issue_host(f"box.{DOMAIN}", public, "console")
        with self.assertRaises(hd_ca.RefusedError):
            self.issuer.issue_login("erik", "fido-a", public, "console")

    def test_user_key_of_another_key_id(self):
        _, public = make_ssh_key(self.dir, "fido-a")
        self.issuer.issue_login("erik", "fido-a", public, "console")
        with self.assertRaises(hd_ca.RefusedError):
            self.issuer.issue_login("erik", "fido-b", public, "console")
        with self.assertRaises(hd_ca.RefusedError):
            self.issuer.issue_upload("hd-buildserver@build", public, "console")

    def test_x509_key_of_another_identity(self):
        _, key = self.machine()
        with self.assertRaises(hd_ca.RefusedError):
            self.machine("box", key=key)
        with self.assertRaises(hd_ca.RefusedError):
            self.machine("beast", "server", key=key)

    def test_revoked_ssh_key_not_renewed(self):
        _, public = make_ssh_key(self.dir, "host")
        self.issuer.issue_host(f"beast.{DOMAIN}", public, "console")
        self.issuer.revoke_key(public, "console")
        with self.assertRaises(hd_ca.RefusedError):
            self.issuer.issue_host(f"beast.{DOMAIN}", public, "console")

    def test_key_of_a_revoked_certificate(self):
        issued, key = self.machine()
        self.issuer.revoke_certificate(issued.entry["serial"], "console")
        with self.assertRaises(hd_ca.RefusedError):
            self.machine(key=key)

    def test_renewal_by_a_machine_certificate(self):
        machine, _ = self.machine()
        authority = "machine:" + machine.entry["serial"]
        renewed, _ = self.machine(authorised_by=authority)
        self.assertEqual(renewed.entry["authorised_by"], authority)
        _, public = make_ssh_key(self.dir, "host")
        self.issuer.issue_host(f"beast.{DOMAIN}", public, authority)

    def test_renewal_by_a_revoked_machine_certificate(self):
        machine, _ = self.machine()
        _, public = make_ssh_key(self.dir, "host")
        self.issuer.revoke_certificate(machine.entry["serial"], "console")
        with self.assertRaises(hd_ca.RefusedError):
            self.machine(authorised_by="machine:" + machine.entry["serial"])
        with self.assertRaises(hd_ca.RefusedError):
            self.issuer.issue_host(f"beast.{DOMAIN}", public, "machine:" + machine.entry["serial"])

    def test_renewal_by_an_unknown_or_expired_certificate(self):
        server, _ = self.machine("dash", "server")
        with self.assertRaises(hd_ca.RefusedError):
            self.machine(authorised_by="machine:" + server.entry["serial"])
        with self.assertRaises(hd_ca.RefusedError):
            self.machine(authorised_by="machine:abc")
        machine, _ = self.machine()
        later = hd_ca.Issuer(self.state, clock=lambda: machine.entry["not_after"] + 1)
        key = make_key()
        with self.assertRaises(hd_ca.RefusedError):
            later.issue_x509("machine", f"beast.{DOMAIN}", csr_for(key), "machine:" + machine.entry["serial"])


class TestSession(Vault):
    """Session certificates (ADR 0016)."""

    def setUp(self):
        super().setUp()
        self.fido = FakeSecurityKey("fido-a")
        self.login = self.issuer.issue_login("rsq", "fido-a", self.fido.public_key, "console")
        machine, _ = self.machine()
        self.serial = machine.entry["serial"]
        self.namespace = session_request.namespace(DOMAIN)

    def session_key(self):
        return make_ssh_key(self.dir, f"session-{time.monotonic_ns()}")[1]

    def signed(self, key_id="rsq@fido-a", fido=None, public_key=None, now=None, namespace=None,
               message=None, **sign):
        """A session request signed by the FIDO2 key; message is what is signed in place of the
        request."""
        request = session_request.new(key_id, public_key or self.session_key(),
                                      time.time() if now is None else now)
        signature = (fido or self.fido).sign(message or session_request.canonical(request),
                                             namespace or self.namespace, **sign)
        return {"request": request, "signature": signature}

    def log_entries(self):
        with open(os.path.join(self.state, "log"), "rb") as f:
            return issuance.verify(f.read()).entries

    def refused(self, signed, message, issuer=None):
        with self.assertRaisesRegex(hd_ca.RefusedError, message):
            (issuer or self.issuer).session(self.serial, signed)

    def test_session_certificate(self):
        signed = self.signed()
        issued = self.issuer.session(self.serial, signed)
        listing = self.ssh_certificate(issued)
        self.assertIn("Type: ssh-ed25519-cert-v01@openssh.com user certificate", listing)
        self.assertIn('Key ID: "session:rsq@fido-a"', listing)
        self.assertRegex(listing, r"Principals: \n\s+rsq\n\s+Critical Options: \(none\)")
        extensions = re.findall(r"^\s+(permit-\S+|no-\S+)$", listing.split("Extensions:")[1], re.M)
        self.assertEqual(sorted(extensions), sorted(hd_ca.LOGIN_PERMITS))
        self.assertNotIn("permit-agent-forwarding", listing)
        self.assertIn(f"Signing CA: ED25519 {self.issuer.ssh_ca_fingerprint('user')}", listing)
        entry = issued.entry
        self.assertEqual(entry["not_after"] - entry["time"], 120)
        self.assertEqual(entry["time"] - entry["not_before"], hd_ca.SESSION_BACKDATE)
        self.assertLessEqual(hd_ca.SESSION_BACKDATE, hd_ca.BACKDATE)
        self.assertEqual((entry["type"], entry["name"], entry["principals"]),
                         ("session", "session:rsq@fido-a", ["rsq"]))
        self.assertEqual(entry["signed_by"], self.login.entry["key"])
        self.assertEqual(entry["counter"], self.fido.counter)
        self.assertEqual(entry["authorised_by"], "machine:" + self.serial)
        self.assertNotIn("system", entry)
        self.assertEqual(entry["public_key"], signed["request"]["public_key"])
        # It is in the issuance log, as the last entry.
        self.assertEqual(self.log_entries()[-1], entry)

    def test_key_id_never_that_of_a_login_identity(self):
        with self.assertRaises(hd_ca.IssuerError):
            self.issuer.issue_login("session:rsq", "fido-a", self.session_key(), "console")
        self.assertNotRegex("session:rsq@fido-a", hd_ca.KEY_ID)

    def test_signing_key_not_enrolled_for_the_key_id(self):
        other = FakeSecurityKey("fido-b")
        # A FIDO2 key the managers never enrolled.
        self.refused(self.signed(fido=other), "is no FIDO2 key enrolled with the Key ID rsq@fido-a")
        # One enrolled with another Key ID.
        self.issuer.issue_login("rsq", "fido-b", other.public_key, "console")
        self.refused(self.signed(fido=other), "is no FIDO2 key enrolled with the Key ID rsq@fido-a")
        self.refused(self.signed("rsq@fido-b"), "is no FIDO2 key enrolled with the Key ID rsq@fido-b")
        self.issuer.session(self.serial, self.signed("rsq@fido-b", fido=other))
        # An upload certificate alone, as the build server has, is no login certificate.
        build = FakeSecurityKey("build")
        self.issuer.issue_upload("hd-buildserver@build", build.public_key, "console", f"build.{DOMAIN}")
        self.refused(self.signed("hd-buildserver@build", fido=build), "is no FIDO2 key enrolled")

    def test_signing_key_not_a_fido2_key(self):
        path, public = make_ssh_key(self.dir, "plain")
        self.issuer.issue_login("rsq", "plain", public, "console")
        request = session_request.new("rsq@plain", self.session_key())
        data = self.write("request.json", session_request.canonical(request))
        run([SSH_KEYGEN, "-Y", "sign", "-n", self.namespace, "-f", path, data], check=True)
        with open(data + ".sig") as f:
            self.refused({"request": request, "signature": f.read()}, "is of type ssh-ed25519, not a FIDO2 key")

    def test_revoked_login_certificate(self):
        self.issuer.revoke_key(self.fido.public_key, "console")
        self.refused(self.signed(), "the login certificate of rsq@fido-a is revoked")

    def test_another_namespace(self):
        for namespace in ("hd-ca", "hd-job", "hd-session@other.internal", "file"):
            with self.subTest(namespace=namespace):
                self.refused(self.signed(namespace=namespace), f"namespace {namespace}, not {self.namespace}")

    def test_another_message(self):
        signed = self.signed()
        # The signature over another session key, or another time, does not certify this one.
        for field, value in (("public_key", self.session_key()), ("time", signed["request"]["time"] - 1)):
            with self.subTest(field=field):
                changed = dict(signed, request=dict(signed["request"], **{field: value}))
                self.refused(changed, "does not verify over the session request")
        self.refused(self.signed(message=b"something else"), "does not verify")
        # A signature of another FIDO2 key, with the public key of this one put in its place,
        # does not verify either.
        forger = FakeSecurityKey()
        other = self.signed(fido=forger)
        armored = other["signature"].splitlines()
        blob = bytearray(base64.b64decode("".join(armored[1:-1])))
        old = base64.b64decode(forger.public_key.split()[1])
        new = base64.b64decode(self.fido.public_key.split()[1])
        # The key follows the magic SSHSIG, the version and the length of the key.
        start = 6 + 4 + 4
        self.assertEqual(bytes(blob[start:start + len(old)]), old)
        blob[start:start + len(old)] = new
        text = base64.b64encode(bytes(blob)).decode()
        forged = "-----BEGIN SSH SIGNATURE-----\n" + text + "\n-----END SSH SIGNATURE-----\n"
        self.refused(dict(other, signature=forged), "does not verify")

    def test_user_presence_not_set(self):
        for flags in (0x00, 0x04):
            with self.subTest(flags=flags):
                self.refused(self.signed(flags=flags), "user-presence flag of the signature is not set")
        self.issuer.session(self.serial, self.signed(flags=0x05))

    def test_timestamp(self):
        now = time.time()
        for offset in (-62, 62, -3600):
            with self.subTest(offset=offset):
                self.refused(self.signed(now=now + offset), "more than 60 seconds off the clock")
        fixed = hd_ca.Issuer(self.state, clock=lambda: now)
        for offset in (-60, 60):
            fixed.session(self.serial, self.signed(now=now + offset))

    def test_counter(self):
        self.issuer.session(self.serial, self.signed(counter=10))
        for counter in (10, 9, 0):
            with self.subTest(counter=counter):
                self.refused(self.signed(counter=counter), f"counter {counter} is not above 10")
        self.issuer.session(self.serial, self.signed(counter=11))
        # The last counter is in the log: a new issuer on the same state, as after a restart,
        # refuses it too.
        restarted = hd_ca.Issuer(self.state)
        self.refused(self.signed(counter=11), "is not above 11", restarted)
        restarted.session(self.serial, self.signed(counter=4294967295))
        # The counter is per FIDO2 key.
        other = FakeSecurityKey("fido-b")
        self.issuer.issue_login("rsq", "fido-b", other.public_key, "console")
        self.issuer.session(self.serial, self.signed("rsq@fido-b", fido=other, counter=1))

    def test_refused_request_leaves_the_counter(self):
        self.refused(self.signed(counter=50, namespace="hd-ca"), "namespace")
        self.issuer.session(self.serial, self.signed(counter=20))

    def test_session_key_certified_before(self):
        public = self.session_key()
        self.issuer.session(self.serial, self.signed(public_key=public))
        self.refused(self.signed(public_key=public), "was certified before")
        host = self.session_key()
        self.issuer.issue_host(f"beast.{DOMAIN}", host, "console")
        self.refused(self.signed(public_key=host), "was certified before")

    def test_machine_certificate(self):
        signed = self.signed()
        with self.assertRaisesRegex(hd_ca.RefusedError, "never issued"):
            self.issuer.session("abc", signed)
        self.issuer.revoke_certificate(self.serial, "console")
        self.refused(signed, "is revoked")

    def test_malformed(self):
        signed = self.signed()
        for wrong in (None, {"request": signed["request"]}, dict(signed, signature="x"),
                      dict(signed, request=dict(signed["request"], public_key=self.fido.public_key)),
                      dict(signed, request=dict(signed["request"], key_id="root@fido-a")),
                      dict(signed, request=dict(signed["request"], key_id="rsq"))):
            with self.subTest(signed=wrong), self.assertRaises(hd_ca.IssuerError) as caught:
                self.issuer.session(self.serial, wrong)
            self.assertNotIsInstance(caught.exception, hd_ca.RefusedError)

    def test_never_renewed(self):
        issued = self.issuer.session(self.serial, self.signed())
        for type_ in ("login", "upload", "host"):
            with self.subTest(type=type_), \
                    self.assertRaisesRegex(hd_ca.RefusedError, "session certificate, which is never renewed"):
                self.issuer.renew(self.serial, type_, issued.entry["public_key"])
        # The FIDO2 key itself still renews.
        self.issuer.renew(self.serial, "login", self.fido.public_key)

    def test_never_in_a_krl(self):
        issued = self.issuer.session(self.serial, self.signed())
        for krl in (None, "user", "host"):
            with self.subTest(krl=krl), \
                    self.assertRaisesRegex(hd_ca.RefusedError, "never put in a KRL"):
                self.issuer.revoke_key(issued.entry["public_key"], "console", krl)
        # Revoking the FIDO2 key does not put the session key in the KRL.
        self.issuer.revoke_key(self.fido.public_key, "console")
        key_file = self.write("session.pub", issued.entry["public_key"] + "\n")
        result = run([SSH_KEYGEN, "-Q", "-f", os.path.join(self.state, "user.krl"), key_file])
        self.assertIn("ok", result.stdout)
        self.assertNotIn("REVOKED", result.stdout)
        self.assertFalse(any(entry["event"] == "revoke" and entry["key"] == issued.entry["key"]
                             for entry in self.log_entries()))

    def test_certificates_lists_it(self):
        issued = self.issuer.session(self.serial, self.signed())
        found = self.issuer.certificates("session:rsq@fido-a")
        self.assertEqual([entry["state"] for entry in found], ["valid"])
        later = hd_ca.Issuer(self.state, clock=lambda: issued.entry["not_after"])
        self.assertEqual([entry["state"] for entry in later.certificates("session:rsq@fido-a")], ["expired"])


class TestLog(Vault):

    def fill(self):
        machine, _ = self.machine()
        _, public = make_ssh_key(self.dir, "host")
        self.issuer.issue_host(f"beast.{DOMAIN}", public, "machine:" + machine.entry["serial"])
        _, user = make_ssh_key(self.dir, "fido-a")
        self.issuer.issue_login("erik", "fido-a", user, "console")
        self.issuer.revoke_certificate(machine.entry["serial"], "console")
        self.issuer.revoke_key(public, "console")

    def log(self):
        with open(os.path.join(self.state, "log"), "rb") as f:
            return f.read()

    def test_entries(self):
        self.fill()
        chain = issuance.verify(self.log())
        self.assertEqual([(entry["event"], entry["type"]) for entry in chain.entries],
                         [("issue", "machine"), ("issue", "host"), ("issue", "login"),
                          ("revoke", "machine"), ("revoke", "host-key")])
        self.assertEqual(chain.entries[1]["authorised_by"], "machine:" + chain.entries[0]["serial"])
        self.assertEqual([entry["state"] for entry in self.issuer.certificates()],
                         ["revoked", "revoked", "valid"])
        self.assertEqual(len(self.issuer.certificates(f"beast.{DOMAIN}")), 2)

    def test_edited_entry_found(self):
        self.fill()
        lines = self.log().split(b"\n")
        lines[1] = lines[1].replace(b'"beast.', b'"boxxx.')
        with self.assertRaisesRegex(issuance.LogError, "entry 3"):
            issuance.verify(b"\n".join(lines))

    def test_removed_entry_found(self):
        self.fill()
        lines = self.log().split(b"\n")
        del lines[2]
        with self.assertRaisesRegex(issuance.LogError, "entry 3"):
            issuance.verify(b"\n".join(lines))

    def test_removed_or_edited_last_entry_found(self):
        self.fill()
        chain = issuance.verify(self.log())
        known = (len(chain), chain.last_hash)
        lines = self.log().split(b"\n")
        with self.assertRaisesRegex(issuance.LogError, "removed"):
            issuance.verify(b"\n".join(lines[:-2] + [b""]), known)
        lines[-2] = lines[-2].replace(b'"console"', b'"manager:SHA256:' + b"D" * 43 + b'"')
        issuance.verify(b"\n".join(lines))
        with self.assertRaisesRegex(issuance.LogError, "rewritten"):
            issuance.verify(b"\n".join(lines), known)

    def test_issuer_refuses_a_broken_log(self):
        self.fill()
        lines = self.log().split(b"\n")
        del lines[0]
        with open(os.path.join(self.state, "log"), "wb") as f:
            f.write(b"\n".join(lines))
        with self.assertRaises(issuance.LogError):
            self.machine("box")

    def test_modes(self):
        self.assertEqual(stat.S_IMODE(os.stat(self.state).st_mode), 0o700)
        for path in ["host-ca", "user-ca",
                     os.path.join("intermediates", self.intermediate_serial + ".key")]:
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.state, path)).st_mode), 0o600, path)


if __name__ == "__main__":
    unittest.main()
