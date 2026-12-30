# Tests for hd-ca init and the service of the issuer, hd_ca_init and hd_ca_service. Each test makes a
# test vault with hd_ca_vault in a temporary directory and runs hd-ca init on its export (as
# hd-ca vault export writes it, but not encrypted; test_vault.py covers age), with the paths of
# the system (the anchors, the server certificate, the host key and the configuration) in that
# directory too. The service then runs on a free port of localhost, in a thread, and the tests talk
# to it as the systems of the estate do: with Python's ssl and curl, checking the server against the
# test root by the name ca.hdtest.internal, with a machine certificate as client certificate for a
# renewal, and with requests signed by a test manager key. They cover the open reads, TLS 1.3 only,
# each kind of request, the time and the nonce, a signature in the namespace of the jobs, the
# renewals and their refusals, the session requests signed by a fake FIDO2 key and their refusals,
# the cut-off, the log entries, the lines of the journal, the deadline
# of a connection that covers the handshake, and the cap on connections.

import base64
import http.client
import io
import json
import os
import shutil
import socket
import ssl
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
import hd_ca_init  # noqa: E402
import hd_ca_service  # noqa: E402
import hd_ca_vault  # noqa: E402
from hyprdebian import ca_request, issuance, job, session_request  # noqa: E402
from sk_fixture import FakeSecurityKey  # noqa: E402

DOMAIN = "hdtest.internal"
CA = f"ca.{DOMAIN}"
SSH_KEYGEN = hd_ca.SSH_KEYGEN
CURL = shutil.which("curl")
WEEK = 7 * 24 * 3600
CONFIG = {"listen": "127.0.0.1", "port": 0, "read_seconds": 5, "connection_seconds": 10,
          "max_connections": 8}


def run(command, **kwargs):
    return subprocess.run(command, capture_output=True, text=True, **kwargs)


def new_key():
    """An EC P-256 key in PEM, and a certificate signing request for it."""
    key = hd_ca.openssl(["genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"])
    return key, hd_ca.openssl(["req", "-new", "-key", "{key.pem}", "-subj", "/CN=x"], files={"key.pem": key})


class Estate(unittest.TestCase):
    """A test vault, a system ca set up by hd-ca init from it in a temporary directory, and its
    service on a free port of localhost."""

    start_service = True

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="hd-ca-service-test-")
        self.addCleanup(self.directory.cleanup)
        self.dir = self.directory.name
        self.vault_path = self.path("vault")
        self.vault = hd_ca_vault.Vault(self.vault_path)
        self.vault.init(DOMAIN)
        self.manager_key, self.manager_public = self.ssh_key("manager")
        self.other_key, self.other_public = self.ssh_key("other")
        self.manager = ca_request.key_fingerprint(self.manager_public)
        self.manager_keys_file = self.write("manager_keys", f"# the managers\n{self.manager_public}\n\n")
        self.config_file = self.write("config.json", json.dumps({"hd-network": {"domain": DOMAIN}}))
        os.makedirs(self.path("ssh"))
        self.host_key, self.host_public = self.ssh_key(os.path.join("ssh", "ssh_host_ed25519_key"))
        self.issuer = hd_ca.Issuer(self.path("state"))
        self.init = hd_ca_init.Init(self.issuer, anchors_dir=self.path("etc-ca"),
                                    server_dir=self.path("state", "server"),
                                    host_key=self.path("ssh", "ssh_host_ed25519_key"),
                                    config_file=self.config_file, hostname="ca", start=False)
        if self.start_service:
            # With the umask of the command hd-ca.
            umask = os.umask(0o077)
            try:
                self.init_lines = self.init.run(self.export(), self.manager_keys_file)
            finally:
                os.umask(umask)
            self.start()

    def export(self, vault=None):
        """The export of the vault, as hd-ca vault export writes it and hd-ca init reads it, but
        not encrypted."""
        return hd_ca_vault.Export.from_archive((vault or self.vault).export_archive())

    def start(self, **settings):
        config = dict(CONFIG, manager_keys=self.config()["manager_keys"])
        config.update(settings)
        self.out = io.StringIO()
        self.server = hd_ca_service.Server(("127.0.0.1", 0), self.issuer, config,
                                           self.path("state", "server"), out=self.out)
        self.port = self.server.server_address[1]
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()

        def stop():
            self.server.shutdown()
            self.server.server_close()
            thread.join()
        self.addCleanup(stop)

    def path(self, *names):
        return os.path.join(self.dir, *names)

    def write(self, name, data):
        path = self.path(name)
        with open(path, "wb" if isinstance(data, bytes) else "w") as f:
            f.write(data)
        return path

    def read(self, *names):
        with open(self.path(*names), "rb") as f:
            return f.read()

    def config(self):
        return hd_ca_service.parse_config(json.loads(self.read("config.json")),
                                          dict(CONFIG, port=443, manager_keys=[]))

    def ssh_key(self, name):
        path = self.path(name)
        run([SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", os.path.basename(name), "-f", path],
            check=True)
        with open(path + ".pub") as f:
            return path, f.read().strip()

    # Talking to the service.

    def context(self, certificate=None, key=None):
        context = ssl.create_default_context(cafile=self.path("etc-ca", "estate-root.pem"))
        if certificate:
            chain = self.write("client.pem", certificate)
            key_file = self.write("client.key", key)
            context.load_cert_chain(chain, key_file)
        return context

    def connection(self, context):
        connection = http.client.HTTPSConnection(CA, self.port, context=context, timeout=10)
        connection.sock = context.wrap_socket(socket.create_connection(("127.0.0.1", self.port), timeout=10),
                                              server_hostname=CA)
        return connection

    def call(self, method, path, body=None, certificate=None, key=None):
        """A request to the service. Returns the status and the body, as JSON when it is."""
        connection = self.connection(self.context(certificate, key))
        try:
            data = None if body is None else json.dumps(body).encode()
            connection.request(method, path, body=data)
            response = connection.getresponse()
            content = response.read()
        finally:
            connection.close()
        if response.getheader("Content-Type") == "application/json":
            content = json.loads(content)
        return response.status, content

    def signed(self, kind, fields, key=None, now=None):
        return ca_request.sign(ca_request.new(kind, fields, now=now), key or self.manager_key)

    def ask(self, kind, fields, **kwargs):
        return self.call("POST", "/request", self.signed(kind, fields, **kwargs))

    def renew(self, machine, body):
        """A renewal with a machine certificate, (certificate, key)."""
        return self.call("POST", "/renew", body, *machine)

    def enrol(self, host="client", roles=(), replace=False, server=False, upload=False):
        """Enrols a system by a manager request with new keys. Returns the status, the answer
        and the keys: machine and server (key, csr), host and upload (path, public key)."""
        keys = {"machine": new_key(), "host": self.ssh_key(f"{host}-host-{time.monotonic_ns()}")}
        if server:
            keys["server"] = new_key()
        if upload:
            keys["upload"] = self.ssh_key(f"{host}-upload-{time.monotonic_ns()}")
        status, answer = self.ask("enrol", {
            "name": f"{host}.{DOMAIN}", "roles": list(roles), "replace": replace,
            "machine": keys["machine"][1], "server": keys["server"][1] if server else None,
            "host": keys["host"][1], "upload": keys["upload"][1] if upload else None})
        return status, answer, keys

    def enrolled(self, host="client", **kwargs):
        status, answer, keys = self.enrol(host, **kwargs)
        self.assertEqual(status, 200, answer)
        return answer, keys

    def log(self):
        return issuance.verify(self.read("state", "log")).entries


class TestInit(Estate):

    def test_files(self):
        anchors = self.path("etc-ca")
        self.assertEqual(os.stat(anchors).st_mode & 0o777, 0o755)
        for name in ("estate-root.pem", "host-ca.pub", "user-ca.pub", "crl.pem", "host.krl", "user.krl"):
            self.assertTrue(os.path.exists(os.path.join(anchors, name)), name)
        self.assertEqual(self.read("etc-ca", "estate-root.pem"), self.read("vault", "root.pem"))
        self.assertEqual(self.read("etc-ca", "crl.pem"), self.read("state", "crl.pem"))
        for kind in ("host", "user"):
            lines = self.read("etc-ca", f"{kind}-ca.pub").decode().splitlines()
            self.assertEqual(lines, [self.read("vault", f"{kind}-ca.pub").decode().strip(),
                                     self.read("vault", f"standby-{kind}-ca.pub").decode().strip()])
        for directory in (self.path("etc-ca", "machine"), self.path("state", "server")):
            self.assertEqual(os.stat(directory).st_mode & 0o777, 0o700)
            for name in ("key.pem", "certificate.pem"):
                self.assertEqual(os.stat(os.path.join(directory, name)).st_mode & 0o777, 0o600)
        self.assertEqual(self.config()["manager_keys"], [self.manager_public])

    def test_never_the_key_of_the_root(self):
        root_key = self.read("vault", "root.key")
        for folder, _, files in os.walk(self.path("state")):
            for name in files:
                with open(os.path.join(folder, name), "rb") as f:
                    self.assertNotIn(root_key.strip(), f.read(), name)
        self.assertFalse(os.path.exists(self.path("state", "standby-host-ca")))

    def test_certificates_of_ca(self):
        root = self.path("etc-ca", "estate-root.pem")
        for directory, purpose in ((self.path("etc-ca", "machine"), "sslclient"),
                                   (self.path("state", "server"), "sslserver")):
            pem = self.read(os.path.join(directory, "certificate.pem")).decode()
            leaf, intermediate = hd_ca.pem_blocks(pem, "CERTIFICATE")
            result = run([hd_ca.OPENSSL, "verify", "-CAfile", root, "-untrusted",
                          self.write("i.pem", intermediate), "-purpose", purpose,
                          "-verify_hostname", CA, self.write("l.pem", leaf)])
            self.assertEqual(result.returncode, 0, result.stderr)
        result = run([SSH_KEYGEN, "-L", "-f", self.path("ssh", "ssh_host_ed25519_key-cert.pub")])
        self.assertIn(f"Key ID: \"{CA}\"", result.stdout)
        self.assertRegex(result.stdout, r"Principals: \n\s+ca\n\s+ca\.hdtest\.internal")
        entries = [entry for entry in self.log() if entry["event"] == "issue"]
        self.assertEqual([(entry["type"], entry["authorised_by"], entry["system"]) for entry in entries],
                         [("machine", "console", CA), ("server", "console", CA), ("host", "console", CA)])

    def test_runs_once(self):
        with self.assertRaisesRegex(hd_ca_init.InitError, "runs once"):
            self.init.run(self.export(), self.manager_keys_file)


class TestUpdate(Estate):

    def test_new_intermediate(self):
        newest, _ = self.vault.renew()
        lines = hd_ca_init.update(self.export(), self.issuer, reload=False)
        self.assertIn(f"Took the intermediate {newest.serial}", "\n".join(lines))
        self.assertIn(newest.serial, [certificate.serial for certificate, _ in self.issuer.intermediates()])
        # Its CRL is in the combined CRL file.
        self.assertEqual(len(hd_ca.pem_blocks(self.read("state", "crl.pem").decode(), "X509 CRL")), 3)
        # Once more, nothing is new.
        self.assertIn("every intermediate of the export already",
                      "\n".join(hd_ca_init.update(self.export(), self.issuer, reload=False)))

    def test_vault_of_another_root(self):
        other = hd_ca_vault.Vault(self.path("other-vault"))
        other.init(DOMAIN)
        with self.assertRaisesRegex(hd_ca_init.InitError, "another root"):
            hd_ca_init.update(self.export(other), self.issuer, reload=False)


class TestInitRefusals(Estate):

    start_service = False

    def test_only_on_ca(self):
        self.init.hostname = "client"
        with self.assertRaisesRegex(hd_ca_init.InitError, "on the system ca"):
            self.init.run(self.export(), self.manager_keys_file)

    def test_domain_of_the_system(self):
        for config in ({}, {"hd-network": {"domain": "example.net"}}):
            self.write("config.json", json.dumps(config))
            with self.subTest(config=config), self.assertRaisesRegex(hd_ca_init.InitError, "domain"):
                self.init.run(self.export(), self.manager_keys_file)
        self.assertFalse(os.path.exists(self.path("state")))

    def test_manager_keys(self):
        for content in ("", "# none\n", "not a key\n", f"cert-authority {self.manager_public}\n"):
            self.write("manager_keys", content)
            with self.subTest(content=content), self.assertRaises(hd_ca_init.InitError):
                self.init.run(self.export(), self.manager_keys_file)
        self.assertFalse(os.path.exists(self.path("state")))

    def test_no_export(self):
        with self.assertRaisesRegex(hd_ca_init.InitError, "no export"):
            self.init.run(self.path("issuer.age"), self.manager_keys_file)
        self.assertFalse(os.path.exists(self.path("state")))

    def test_not_an_export(self):
        with self.assertRaisesRegex(hd_ca_vault.VaultError, "not an export"):
            self.init.run(self.write("issuer.age", "hello\n"), self.manager_keys_file)
        self.assertFalse(os.path.exists(self.path("state")))

    def test_no_update_before_init(self):
        with self.assertRaisesRegex(hd_ca_init.InitError, "no root"):
            hd_ca_init.update(self.export(), self.issuer, reload=False)

    def test_two_intermediates(self):
        self.vault.renew()
        self.init.run(self.export(), self.manager_keys_file)
        self.assertEqual(len(self.issuer.intermediates()), 2)
        newest = self.vault.intermediates()[-1][0]
        pem = self.read("state", "server", "certificate.pem").decode()
        self.assertEqual(hd_ca.pem_blocks(pem, "CERTIFICATE")[1], newest.pem)


class TestOpenReads(Estate):

    def test_lists_and_log_without_a_client_certificate(self):
        for path, name in (("/crl.pem", "crl.pem"), ("/host.krl", "host.krl"), ("/user.krl", "user.krl"),
                           ("/log", "log")):
            status, content = self.call("GET", path)
            self.assertEqual(status, 200, path)
            self.assertEqual(content, self.read("state", name), path)
        issuance.verify(self.call("GET", "/log")[1])

    def test_nothing_else(self):
        for path in ("/", "/counters", "/server/key.pem", "/../state/log", "/crl.pem?x", "/hosts?x",
                     "/hosts/"):
            self.assertEqual(self.call("GET", path)[0], 404, path)

    @unittest.skipUnless(CURL, "no curl")
    def test_curl_with_the_estate_root(self):
        result = run([CURL, "-sS", "--fail", "--cacert", self.path("etc-ca", "estate-root.pem"),
                      "--resolve", f"{CA}:{self.port}:127.0.0.1", f"https://{CA}:{self.port}/crl.pem"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.encode(), self.read("state", "crl.pem"))
        # Another name is refused: the certificate is for ca.hdtest.internal alone.
        result = run([CURL, "-sS", "--cacert", self.path("etc-ca", "estate-root.pem"),
                      "--resolve", f"dash.{DOMAIN}:{self.port}:127.0.0.1",
                      f"https://dash.{DOMAIN}:{self.port}/crl.pem"])
        self.assertNotEqual(result.returncode, 0)

    def test_tls_1_3_only(self):
        context = self.context()
        context.maximum_version = ssl.TLSVersion.TLSv1_2
        with self.assertRaises(ssl.SSLError):
            self.connection(context)
        # The thread of the connection logs the failed handshake after the client has its error.
        deadline = time.monotonic() + 5
        while "TLS handshake failed" not in self.out.getvalue() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertIn("TLS handshake failed", self.out.getvalue())


class TestHosts(Estate):
    """GET /hosts: the short names of the hosts with a valid host certificate (CA-16)."""

    def hosts(self):
        status, content = self.call("GET", "/hosts")
        self.assertEqual(status, 200, content)
        return content.decode().splitlines()

    def test_the_hosts_without_a_client_certificate(self):
        self.enrolled("dash", roles=["dash"], server=True)
        self.enrolled("repo-dev")
        connection = self.connection(self.context())
        try:
            connection.request("GET", "/hosts")
            response = connection.getresponse()
            content = response.read()
        finally:
            connection.close()
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader("Content-Type"), "text/plain; charset=utf-8")
        self.assertEqual(content, b"ca\ndash\nrepo-dev\n")

    def test_a_renewed_host_once(self):
        machine, keys = self.enrolled()
        status, _ = self.call("POST", "/renew", {"type": "host", "public_key": keys["host"][1]},
                              machine["machine"], keys["machine"][0])
        self.assertEqual(status, 200)
        self.assertEqual(len([entry for entry in self.log() if entry.get("type") == "host"
                              and entry["name"] == f"client.{DOMAIN}"]), 2)
        self.assertEqual(self.hosts(), ["ca", "client"])

    def test_a_host_cut_off_is_left_out(self):
        self.enrolled("build", roles=["buildserver"], upload=True)
        self.enrolled()
        self.assertEqual(self.hosts(), ["build", "ca", "client"])
        self.assertEqual(self.ask("cut-off", {"name": f"build.{DOMAIN}"})[0], 200)
        self.assertEqual(self.hosts(), ["ca", "client"])

    def test_a_host_key_in_the_host_krl_is_left_out(self):
        _, keys = self.enrolled()
        self.issuer.revoke_key(keys["host"][1], "console")
        self.assertEqual(self.hosts(), ["ca"])

    def test_the_keys_of_the_owner_and_the_upload_certificates_are_left_out(self):
        _, fido = self.ssh_key("fido-a")
        self.assertEqual(self.ask("enrol-key", {"key_id": "rsq@fido-a", "public_key": fido})[0], 200)
        self.enrolled("build", roles=["buildserver"], upload=True)
        types = {entry["type"] for entry in self.log() if entry["event"] == "issue"}
        self.assertLessEqual({"login", "upload", "host", "machine", "server"}, types)
        self.assertEqual(self.hosts(), ["build", "ca"])

    def test_an_expired_host_certificate_is_left_out(self):
        self.enrolled("old")
        # 13 weeks later the host certificates of ca and old have expired; new is enrolled then.
        later = time.time() + 13 * WEEK
        issuer = hd_ca.Issuer(self.path("state"), clock=lambda: later)
        fields = {"name": f"new.{DOMAIN}", "roles": [], "replace": False, "machine": new_key()[1],
                  "server": None, "host": self.ssh_key("new-host")[1], "upload": None}
        issuer.request(ca_request.new("enrol", fields, now=int(later)), self.manager)
        self.assertEqual(issuer.hosts(), ["new"])
        self.assertEqual(self.hosts(), ["ca", "new", "old"])
        server = hd_ca_service.Server(("127.0.0.1", 0), issuer, dict(CONFIG, manager_keys=[self.manager_public]),
                                      self.path("state", "server"), out=io.StringIO())
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_address[1]
        self.assertEqual(self.hosts(), ["new"])

    def test_only_host_labels(self):
        # A host entry in the log with principals the issuer never signs: only a host label is
        # taken, never a name that could carry anything else into an ssh config.
        chain = self.issuer.chain()
        entry = [entry for entry in chain.entries if entry.get("type") == "host"][0]
        fields = {key: value for key, value in entry.items() if key not in issuance.FIELDS}
        fields.update(serial="1", key="SHA256:" + "C" * 43, name=f"odd.{DOMAIN}",
                      principals=[f"odd.{DOMAIN}", "Odd", "odd\nHost *", "-odd", "odd-host"])
        with self.issuer.locked():
            self.issuer._append(chain, "issue", fields)
        self.assertEqual(self.hosts(), ["ca", "odd-host"])

    def test_a_log_that_cannot_be_read(self):
        with open(self.path("state", "log"), "ab") as f:
            f.write(b'{"cut off')
        status, content = self.call("GET", "/hosts")
        self.assertEqual(status, 500)
        self.assertIn("the list of hosts failed", self.out.getvalue())


class TestRenewal(Estate):

    def machine(self, host="client", **kwargs):
        """An enrolled system: its machine certificate and key, and the answer and keys of the
        enrolment."""
        answer, keys = self.enrolled(host, **kwargs)
        return (answer["machine"], keys["machine"][0]), answer, keys

    def test_machine_with_a_new_key(self):
        machine, answer, _ = self.machine()
        key, csr = new_key()
        status, renewed = self.renew(machine, {"type": "machine", "csr": csr})
        self.assertEqual(status, 200, renewed)
        certificate = hd_ca.Certificate(renewed["certificate"])
        self.assertEqual(certificate.subject, f"CN=client.{DOMAIN}")
        self.assertEqual(renewed["serial"], certificate.serial)
        # The renewed certificate renews in turn.
        status, _ = self.renew((renewed["certificate"], key), {"type": "machine", "csr": new_key()[1]})
        self.assertEqual(status, 200)
        old = hd_ca.Certificate(answer["machine"]).serial
        entry = [entry for entry in self.log() if entry.get("serial") == certificate.serial][0]
        self.assertEqual((entry["authorised_by"], entry["system"]), (f"machine:{old}", f"client.{DOMAIN}"))

    def test_machine_with_the_same_key_refused(self):
        machine, _, keys = self.machine()
        status, answer = self.renew(machine, {"type": "machine", "csr": keys["machine"][1]})
        self.assertEqual(status, 403)
        self.assertIn("needs a new key", answer["error"])

    def test_server_only_for_a_system_with_one(self):
        machine, _, _ = self.machine()
        status, answer = self.renew(machine, {"type": "server", "csr": new_key()[1]})
        self.assertEqual(status, 403)
        self.assertIn("holds no server certificate", answer["error"])
        machine, _, _ = self.machine("dash", roles=["dash"], server=True)
        status, answer = self.renew(machine, {"type": "server", "csr": new_key()[1]})
        self.assertEqual(status, 200, answer)
        self.assertEqual(hd_ca.Certificate(answer["certificate"]).subject, f"CN=dash.{DOMAIN}")

    def test_host_for_the_same_key(self):
        machine, _, keys = self.machine()
        status, answer = self.renew(machine, {"type": "host", "public_key": keys["host"][1]})
        self.assertEqual(status, 200, answer)
        listing = run([SSH_KEYGEN, "-L", "-f", self.write("h-cert.pub", answer["certificate"])]).stdout
        self.assertIn(f"Key ID: \"client.{DOMAIN}\"", listing)
        # A new host key, or the host key of another system, is no identity the system holds.
        for public in (self.ssh_key("new-host")[1], self.host_public):
            status, answer = self.renew(machine, {"type": "host", "public_key": public})
            self.assertEqual(status, 403)
            self.assertIn("holds no host certificate", answer["error"])

    def test_upload_of_the_build_server(self):
        machine, _, keys = self.machine("build", roles=["buildserver"], upload=True)
        status, answer = self.renew(machine, {"type": "upload", "public_key": keys["upload"][1]})
        self.assertEqual(status, 200, answer)
        listing = run([SSH_KEYGEN, "-L", "-f", self.write("u-cert.pub", answer["certificate"])]).stdout
        self.assertIn("Key ID: \"hd-buildserver@build\"", listing)
        self.assertIn("hd-repo-upload", listing)
        # Another system cannot renew it, nor log in with it.
        other, _, _ = self.machine()
        for type_ in ("upload", "login"):
            status, _ = self.renew(other, {"type": type_, "public_key": keys["upload"][1]})
            self.assertEqual(status, 403)

    def test_keys_of_the_owner(self):
        _, fido = self.ssh_key("fido-a")
        self.assertEqual(self.ask("enrol-key", {"key_id": "rsq@fido-a", "public_key": fido})[0], 200)
        machine, _, _ = self.machine()
        for type_, principal in (("login", "rsq"), ("upload", "hd-repo-upload")):
            status, answer = self.renew(machine, {"type": type_, "public_key": fido})
            self.assertEqual(status, 200, answer)
            listing = run([SSH_KEYGEN, "-L", "-f", self.write("c-cert.pub", answer["certificate"])]).stdout
            self.assertIn("Key ID: \"rsq@fido-a\"", listing)
            self.assertIn(principal, listing)
        # A key the managers did not enrol is refused.
        status, answer = self.renew(machine, {"type": "login", "public_key": self.ssh_key("fido-c")[1]})
        self.assertEqual(status, 403)
        self.assertIn("holds no login certificate", answer["error"])

    def test_without_a_client_certificate(self):
        status, answer = self.call("POST", "/renew", {"type": "machine", "csr": new_key()[1]})
        self.assertEqual(status, 403)
        self.assertIn("needs the machine certificate", answer["error"])

    def test_with_a_server_certificate(self):
        # The server certificate of ca has no clientAuth: the handshake refuses it.
        certificate = self.read("state", "server", "certificate.pem").decode()
        key = self.read("state", "server", "key.pem").decode()
        with self.assertRaises((ssl.SSLError, ConnectionError)):
            self.renew((certificate, key), {"type": "machine", "csr": new_key()[1]})

    def test_certificate_of_another_root(self):
        other = hd_ca_vault.Vault(self.path("other-vault"))
        other.init(DOMAIN)
        issuer = hd_ca.Issuer(self.path("other-state"))
        issuer.setup(other.read("root.pem"), other.read("root-crl.pem"))
        for _, name in other.intermediates():
            issuer.add_intermediate(other.read(name + ".pem"), other.read(name + ".key"))
        key, csr = new_key()
        foreign = issuer.issue_x509("machine", f"client.{DOMAIN}", csr, "console").certificate
        with self.assertRaises((ssl.SSLError, ConnectionError)):
            self.renew((foreign, key), {"type": "machine", "csr": new_key()[1]})

    def test_revoked_machine_certificate(self):
        machine, answer, _ = self.machine()
        self.assertEqual(self.ask("cut-off", {"name": f"client.{DOMAIN}"})[0], 200)
        # The service took the new CRL at once: the handshake refuses the certificate.
        with self.assertRaises((ssl.SSLError, ConnectionError)):
            self.renew(machine, {"type": "machine", "csr": new_key()[1]})
        # The issuer refuses it too, whatever the TLS context.
        serial = hd_ca.Certificate(answer["machine"]).serial
        with self.assertRaisesRegex(hd_ca.RefusedError, "is revoked"):
            self.issuer.renew(serial, "machine", new_key()[1])

    def test_expired_machine_certificate(self):
        _, answer, _ = self.machine()
        serial = hd_ca.Certificate(answer["machine"]).serial
        later = hd_ca.Issuer(self.path("state"), clock=lambda: time.time() + 13 * WEEK)
        with self.assertRaisesRegex(hd_ca.RefusedError, "has expired"):
            later.renew(serial, "machine", new_key()[1])

    def test_malformed(self):
        machine, _, keys = self.machine()
        for body in ([], {"type": "machine"}, {"type": "machine", "public_key": keys["host"][1]},
                     {"type": "machine", "csr": "x", "extra": 1}, {"type": "root", "public_key": "x"},
                     {"type": "machine", "csr": "not a request"}):
            status, _ = self.renew(machine, body)
            self.assertEqual(status, 400, body)

    def test_journal_names_the_caller(self):
        machine, answer, keys = self.machine()
        serial = hd_ca.Certificate(answer["machine"]).serial
        self.renew(machine, {"type": "host", "public_key": keys["host"][1]})
        self.renew(machine, {"type": "server", "csr": new_key()[1]})
        lines = self.out.getvalue().splitlines()
        self.assertTrue(any(f"127.0.0.1 - renew host of client.{DOMAIN} by machine {serial}: issued" in line
                            for line in lines), lines)
        self.assertTrue(any(f"renew server of client.{DOMAIN} by machine {serial}: refused: " in line
                            for line in lines), lines)


class TestSession(Estate):
    """Session requests over mTLS (ADR 0016)."""

    def setUp(self):
        super().setUp()
        self.fido = FakeSecurityKey("fido-a")
        status, answer = self.ask("enrol-key", {"key_id": "rsq@fido-a", "public_key": self.fido.public_key})
        self.assertEqual(status, 200, answer)
        answer, keys = self.enrolled()
        self.machine = (answer["machine"], keys["machine"][0])
        self.serial = hd_ca.Certificate(answer["machine"]).serial

    def session_signed(self, **sign):
        _, public = self.ssh_key(f"session-{time.monotonic_ns()}")
        request = session_request.new("rsq@fido-a", public)
        return {"request": request,
                "signature": self.fido.sign(session_request.canonical(request),
                                            session_request.namespace(DOMAIN), **sign)}

    def session(self, body, machine=None):
        return self.call("POST", "/session", body, *(machine or self.machine))

    def test_session_certificate(self):
        signed = self.session_signed()
        status, answer = self.session(signed)
        self.assertEqual(status, 200, answer)
        self.assertEqual(sorted(answer), ["certificate", "not_after", "serial", "type"])
        self.assertEqual(answer["type"], "session")
        listing = run([SSH_KEYGEN, "-L", "-f", self.write("s-cert.pub", answer["certificate"])]).stdout
        self.assertIn('Key ID: "session:rsq@fido-a"', listing)
        self.assertIn(f"Serial: {answer['serial']}", listing)
        entry = self.log()[-1]
        self.assertEqual((entry["type"], entry["serial"], entry["counter"], entry["authorised_by"]),
                         ("session", answer["serial"], self.fido.counter, f"machine:{self.serial}"))
        self.assertEqual(entry["not_after"] - entry["time"], 120)
        self.assertTrue(any(f"127.0.0.1 - session of rsq@fido-a on client.{DOMAIN} by machine "
                            f"{self.serial}: issued {answer['serial']}, counter {self.fido.counter}, until "
                            in line for line in self.out.getvalue().splitlines()), self.out.getvalue())

    def test_refusal_names_the_check(self):
        cases = [(self.session_signed(flags=0), "user-presence flag of the signature is not set"),
                 (self.session_signed(counter=0), "counter 0 is not above")]
        self.assertEqual(self.session(self.session_signed(counter=5))[0], 200)
        for signed, message in cases:
            status, answer = self.session(signed)
            self.assertEqual(status, 403, answer)
            self.assertIn(message, answer["error"])
            self.assertTrue(any(f"session of rsq@fido-a on client.{DOMAIN} by machine {self.serial}: "
                                f"refused: " in line and message in line
                                for line in self.out.getvalue().splitlines()), self.out.getvalue())

    def test_counter_after_a_restart(self):
        self.assertEqual(self.session(self.session_signed(counter=7))[0], 200)
        self.server.shutdown()
        self.start()
        status, answer = self.session(self.session_signed(counter=7))
        self.assertEqual(status, 403, answer)
        self.assertIn("counter 7 is not above 7", answer["error"])
        self.assertEqual(self.session(self.session_signed(counter=8))[0], 200)

    def test_without_a_client_certificate(self):
        status, answer = self.call("POST", "/session", self.session_signed())
        self.assertEqual(status, 403)
        self.assertIn("needs the machine certificate", answer["error"])

    def test_malformed(self):
        signed = self.session_signed()
        for body in ([], {"request": signed["request"]}, dict(signed, signature="x"),
                     dict(signed, request=dict(signed["request"], key_id="x\ny"))):
            status, _ = self.session(body)
            self.assertEqual(status, 400, body)
        status, _ = self.session(self.session_signed() | {"signature": self.fido.sign(
            b"x", "hd-session@x\nforged line")})
        self.assertEqual(status, 400)
        self.assertNotIn("forged line", self.out.getvalue())
        # A Key ID that is no Key ID is not written into the journal.
        self.assertNotIn("x\ny", self.out.getvalue())
        self.assertIn("session of ? on", self.out.getvalue())

    def test_renew_refuses_the_session_key(self):
        signed = self.session_signed()
        self.assertEqual(self.session(signed)[0], 200)
        status, answer = self.call("POST", "/renew", {"type": "login", "public_key": signed["request"]["public_key"]},
                                   *self.machine)
        self.assertEqual(status, 403)
        self.assertIn("never renewed", answer["error"])

    def test_cut_off_leaves_the_session_key_out_of_the_krl(self):
        signed = self.session_signed()
        self.assertEqual(self.session(signed)[0], 200)
        status, answer = self.ask("cut-off", {"name": f"client.{DOMAIN}"})
        self.assertEqual(status, 200, answer)
        status, answer = self.ask("revoke-key", {"key_id": "rsq@fido-a"})
        self.assertEqual(status, 200, answer)
        session_key = ca_request.key_fingerprint(signed["request"]["public_key"])
        self.assertNotIn(session_key, [revoked.get("key") for revoked in answer["revoked"]])
        key_file = self.write("session.pub", signed["request"]["public_key"] + "\n")
        result = run([SSH_KEYGEN, "-Q", "-f", self.path("state", "user.krl"), key_file])
        self.assertNotIn("REVOKED", result.stdout)


class TestRequests(Estate):

    def test_enrol(self):
        answer, keys = self.enrolled("dash", roles=["dash"], server=True)
        self.assertEqual(answer["name"], f"dash.{DOMAIN}")
        self.assertIsNone(answer["upload"])
        self.assertEqual(hd_ca.Certificate(answer["machine"]).subject, f"CN=dash.{DOMAIN}")
        self.assertEqual(hd_ca.Certificate(answer["server"]).subject, f"CN=dash.{DOMAIN}")
        self.assertIn("ssh-ed25519-cert-v01@openssh.com", answer["host"])
        request = [entry for entry in self.log() if entry["event"] == "request"][-1]
        self.assertEqual((request["kind"], request["name"], request["roles"], request["replace"],
                          request["authorised_by"]),
                         ("enrol", f"dash.{DOMAIN}", ["dash"], False, f"manager:{self.manager}"))
        issued = [entry for entry in self.log() if entry["number"] > request["number"]]
        self.assertEqual([(entry["type"], entry["authorised_by"], entry["system"]) for entry in issued],
                         [(type_, f"manager:{self.manager}", f"dash.{DOMAIN}")
                          for type_ in ("machine", "server", "host")])
        self.assertIn(f"request enrol of dash.{DOMAIN} by manager {self.manager}: done: issued machine, "
                      "issued server, issued host", self.out.getvalue())

    def test_enrol_refused_while_the_name_holds_valid_certificates(self):
        self.enrolled()
        status, answer, _ = self.enrol()
        self.assertEqual(status, 403)
        self.assertIn("holds valid certificates", answer["error"])

    def test_enrol_with_replace_cuts_off_the_old_certificates(self):
        old, old_keys = self.enrolled()
        status, answer, _ = self.enrol(replace=True)
        self.assertEqual(status, 200, answer)
        self.assertEqual(len(answer["cut_off"]["revoked"]), 2)
        crl = self.read("state", "crl.pem").decode()
        serial = hd_ca.Certificate(old["machine"]).serial
        number, revoked = hd_ca.crl_info(hd_ca.pem_blocks(crl, "X509 CRL")[1].encode(),
                                         self.issuer.intermediates()[-1][0])
        self.assertIn(serial, revoked)
        self.assertEqual(number, answer["cut_off"]["crl_number"])
        result = run([SSH_KEYGEN, "-Q", "-f", self.path("state", "host.krl"), old_keys["host"][0] + ".pub"])
        self.assertIn("REVOKED", result.stdout)

    def test_enrol_after_expiry_without_replace(self):
        self.enrolled()
        later = hd_ca.Issuer(self.path("state"), clock=lambda: time.time() + 13 * WEEK)
        request = ca_request.new("enrol", {
            "name": f"client.{DOMAIN}", "roles": [], "replace": False, "machine": new_key()[1],
            "server": None, "host": self.ssh_key("host-2")[1], "upload": None}, now=later.now())
        answer = later.request(request, self.manager)
        self.assertIsNotNone(answer["machine"])

    def test_enrol_with_old_keys_refused(self):
        _, keys = self.enrolled()
        status, answer = self.ask("enrol", {
            "name": f"client.{DOMAIN}", "roles": [], "replace": True, "machine": new_key()[1],
            "server": None, "host": keys["host"][1], "upload": None})
        self.assertEqual(status, 403)
        self.assertIn("makes new keys", answer["error"])
        # Nothing was cut off.
        self.assertEqual([entry for entry in self.log() if entry["event"] == "revoke"], [])

    def test_enrol_a_role_added_later(self):
        self.enrolled("repo")
        server_key = new_key()
        fields = {"name": f"repo.{DOMAIN}", "roles": ["repo"], "replace": False, "machine": None,
                  "server": server_key[1], "host": None, "upload": None}
        status, answer = self.ask("enrol", fields)
        self.assertEqual(status, 200, answer)
        self.assertIsNone(answer["machine"])
        self.assertEqual(hd_ca.Certificate(answer["server"]).subject, f"CN=repo.{DOMAIN}")
        # Asked again, the role is there already.
        status, answer = self.ask("enrol", dict(fields, server=new_key()[1]))
        self.assertEqual(status, 403)
        self.assertIn("holds a valid server certificate", answer["error"])
        # Without a valid machine certificate there is nothing to add to.
        status, answer = self.ask("enrol", dict(fields, name=f"dash.{DOMAIN}", roles=["dash"],
                                                server=new_key()[1]))
        self.assertEqual(status, 403)
        self.assertIn("holds no valid machine certificate", answer["error"])

    def test_enrol_refusals_of_the_rules(self):
        key = new_key()
        for fields, message in [
                ({"machine": key[1], "server": key[1], "roles": ["dash"]}, "same key"),
                ({"name": "client.example.net"}, "not a full name"),
                ({"host": self.host_public}, "certified before"),
                ({"host": None}, "needs a host key")]:
            body = {"name": f"client.{DOMAIN}", "roles": [], "replace": False, "machine": new_key()[1],
                    "server": None, "host": self.ssh_key(f"h{message[:4]}")[1], "upload": None}
            body.update(fields)
            status, answer = self.ask("enrol", body)
            self.assertIn(status, (400, 403), message)
            self.assertIn(message, answer["error"])

    def test_enrol_key(self):
        _, fido = self.ssh_key("fido-a")
        status, answer = self.ask("enrol-key", {"key_id": "rsq@fido-a", "public_key": fido})
        self.assertEqual(status, 200, answer)
        login = run([SSH_KEYGEN, "-L", "-f", self.write("l-cert.pub", answer["login"])]).stdout
        self.assertIn("Key ID: \"rsq@fido-a\"", login)
        self.assertNotIn("permit-agent-forwarding", login)
        upload = run([SSH_KEYGEN, "-L", "-f", self.write("u-cert.pub", answer["upload"])]).stdout
        self.assertIn("hd-repo-upload", upload)
        # The Key ID is taken, also for another key; the key is taken for another Key ID.
        for fields in ({"key_id": "rsq@fido-a", "public_key": fido},
                       {"key_id": "rsq@fido-a", "public_key": self.ssh_key("fido-b")[1]},
                       {"key_id": "rsq@fido-c", "public_key": fido}):
            self.assertEqual(self.ask("enrol-key", fields)[0], 403, fields)
        self.assertEqual(self.ask("enrol-key", {"key_id": "root@fido-a",
                                                "public_key": self.ssh_key("fido-r")[1]})[0], 400)

    def test_revoke_key(self):
        _, fido_a = self.ssh_key("fido-a")
        fido_b_path, fido_b = self.ssh_key("fido-b")
        self.ask("enrol-key", {"key_id": "rsq@fido-a", "public_key": fido_a})
        self.ask("enrol-key", {"key_id": "rsq@fido-b", "public_key": fido_b})
        counters = self.issuer.counters()
        status, answer = self.ask("revoke-key", {"key_id": "rsq@fido-b"})
        self.assertEqual(status, 200, answer)
        self.assertEqual(answer["revoked"], [{"type": "user-key", "key": ca_request.key_fingerprint(fido_b)}])
        self.assertEqual((answer["crl_number"], answer["krl_version"]),
                         (counters[0] + 1, counters[1] + 1))
        result = run([SSH_KEYGEN, "-Q", "-f", self.path("state", "user.krl"), fido_b_path + ".pub"])
        self.assertIn("REVOKED", result.stdout)
        # The other key still renews; the revoked one does not.
        serial = hd_ca.Certificate(self.enrolled()[0]["machine"]).serial
        self.assertEqual(self.issuer.renew(serial, "login", fido_a).entry["name"], "rsq@fido-a")
        with self.assertRaises(hd_ca.RefusedError):
            self.issuer.renew(serial, "login", fido_b)
        self.assertEqual(self.ask("revoke-key", {"key_id": "rsq@fido-x"})[0], 400)

    def test_cut_off(self):
        build, build_keys = self.enrolled("build", roles=["buildserver"], upload=True)
        _, fido = self.ssh_key("fido-a")
        self.ask("enrol-key", {"key_id": "rsq@fido-a", "public_key": fido})
        client, client_keys = self.enrolled()
        counters = self.issuer.counters()
        status, answer = self.ask("cut-off", {"name": f"build.{DOMAIN}"})
        self.assertEqual(status, 200, answer)
        self.assertEqual(sorted(item["type"] for item in answer["revoked"]), ["host", "machine", "upload"])
        self.assertEqual((answer["crl_number"], answer["krl_version"]), (counters[0] + 1, counters[1] + 1))
        self.assertIn(f"request cut-off of build.{DOMAIN} by manager {self.manager}: done: revoked 3, "
                      f"CRL Number {answer['crl_number']}, krl_version {answer['krl_version']}",
                      self.out.getvalue())
        # The upload key of the build server is in the user KRL, the owner's key is not.
        result = run([SSH_KEYGEN, "-Q", "-f", self.path("state", "user.krl"), build_keys["upload"][0] + ".pub",
                      self.write("fido.pub", fido + "\n")])
        self.assertEqual(result.stdout.count("REVOKED"), 1, result.stdout)
        # build can renew nothing any more; client still can.
        with self.assertRaises((ssl.SSLError, ConnectionError)):
            self.renew((build["machine"], build_keys["machine"][0]), {"type": "machine", "csr": new_key()[1]})
        status, _ = self.renew((client["machine"], client_keys["machine"][0]),
                               {"type": "machine", "csr": new_key()[1]})
        self.assertEqual(status, 200)
        # A second cut-off revokes nothing more.
        status, answer = self.ask("cut-off", {"name": f"build.{DOMAIN}"})
        self.assertEqual((status, answer["revoked"]), (200, []))
        self.assertEqual(self.ask("cut-off", {"name": f"nobody.{DOMAIN}"})[0], 400)

    def test_time_off_the_clock(self):
        for offset in (-301, 301):
            status, answer = self.ask("cut-off", {"name": CA}, now=time.time() + offset)
            self.assertEqual(status, 403, offset)
            self.assertIn("off the clock", answer["error"])
        self.assertEqual(self.ask("cut-off", {"name": f"nobody.{DOMAIN}"}, now=time.time() - 250)[0], 400)

    def test_nonce_seen_before(self):
        _, fido = self.ssh_key("fido-a")
        signed = self.signed("enrol-key", {"key_id": "rsq@fido-a", "public_key": fido})
        self.assertEqual(self.call("POST", "/request", signed)[0], 200)
        status, answer = self.call("POST", "/request", signed)
        self.assertEqual(status, 403)
        self.assertIn("was seen before", answer["error"])
        # A refused request is not carried out when it comes again, by its nonce either.
        refused = self.signed("cut-off", {"name": f"nobody.{DOMAIN}"})
        self.assertEqual(self.call("POST", "/request", refused)[0], 400)
        self.assertIn("was seen before", self.call("POST", "/request", refused)[1]["error"])
        # After a restart of the service the log still knows the nonce of every request it
        # carried out.
        with self.assertRaisesRegex(hd_ca.RefusedError, "was seen before"):
            self.issuer.request(signed["request"], self.manager)

    def test_signed_in_the_namespace_of_the_jobs(self):
        request = ca_request.new("cut-off", {"name": CA})
        data = self.write("request.json", ca_request.canonical(request))
        run([SSH_KEYGEN, "-q", "-Y", "sign", "-n", job.NAMESPACE, "-f", self.manager_key, data], check=True)
        with open(data + ".sig") as f:
            signed = {"request": request, "signature": f.read()}
        status, answer = self.call("POST", "/request", signed)
        self.assertEqual(status, 403)
        self.assertIn("does not verify", answer["error"])
        self.assertEqual([entry for entry in self.log() if entry["event"] in ("request", "revoke")], [])

    def test_key_not_in_manager_keys(self):
        status, answer = self.ask("cut-off", {"name": CA}, key=self.other_key)
        self.assertEqual(status, 403)
        self.assertIn("does not verify", answer["error"])
        self.assertIn("request: refused: the signature does not verify", self.out.getvalue())

    def test_malformed(self):
        signed = self.signed("cut-off", {"name": CA})
        for body in (None, [], {"request": signed["request"]}, dict(signed, extra=1)):
            self.assertEqual(self.call("POST", "/request", body)[0], 400, body)
        connection = self.connection(self.context())
        connection.request("POST", "/request", body=b"x" * (hd_ca_service.MAX_BODY + 1))
        self.assertEqual(connection.getresponse().status, 413)
        connection.close()


class TestConnections(Estate):

    start_service = False

    def setUp(self):
        super().setUp()
        self.init.run(self.export(), self.manager_keys_file)

    def test_deadline_covers_the_handshake(self):
        self.start(read_seconds=0, connection_seconds=1)
        # A client that connects and never starts the handshake.
        started = time.monotonic()
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as raw:
            self.assertEqual(raw.recv(1), b"")
        self.assertLess(time.monotonic() - started, 5)
        self.assertIn("closed the connection after the deadline of 1 s", self.out.getvalue())

    def test_read_timeout_in_the_handshake(self):
        self.start(read_seconds=1, connection_seconds=0)
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as raw:
            self.assertEqual(raw.recv(1), b"")
        self.assertIn("TLS handshake failed", self.out.getvalue())

    def test_cap_on_connections(self):
        self.start(max_connections=1, read_seconds=0, connection_seconds=3)
        with socket.create_connection(("127.0.0.1", self.port), timeout=10):
            time.sleep(0.2)
            # The second connection is closed at once, without a reply.
            with socket.create_connection(("127.0.0.1", self.port), timeout=10) as second:
                self.assertEqual(second.recv(1), b"")
        time.sleep(3.5)
        self.assertEqual(self.call("GET", "/crl.pem")[0], 200)

    def test_reload_takes_a_new_server_certificate(self):
        self.start()
        first = self.connection(self.context()).sock.getpeercert(binary_form=True)
        key, csr = new_key()
        issued = self.issuer.issue_x509("server", CA, csr, "console", CA)
        hd_ca.write_file(self.path("state", "server", "key.pem"), key, 0o600)
        hd_ca.write_file(self.path("state", "server", "certificate.pem"), issued.certificate, 0o600)
        self.assertTrue(self.server.reload())
        second = self.connection(self.context()).sock.getpeercert(binary_form=True)
        self.assertNotEqual(first, second)
        # A broken certificate keeps the old context.
        hd_ca.write_file(self.path("state", "server", "certificate.pem"), "broken", 0o600)
        self.assertFalse(self.server.reload())
        self.assertEqual(self.connection(self.context()).sock.getpeercert(binary_form=True), second)


class TestConfig(unittest.TestCase):

    DEFAULTS = dict(CONFIG, port=443, manager_keys=[])

    def test_defaults_of_the_package(self):
        with open(os.path.join(PACKAGES_DIR, "hd-ca", "defaults.json")) as f:
            settings = hd_ca_service.parse_config(None, json.load(f))
        self.assertEqual((settings["port"], settings["manager_keys"]), (443, []))

    def test_key_of_the_configuration(self):
        settings = hd_ca_service.parse_config({"hd-ca": {"port": 8443}}, self.DEFAULTS)
        self.assertEqual(settings["port"], 8443)

    def test_wrong_values(self):
        for settings in ({"port": 0}, {"port": "443"}, {"read_seconds": -1}, {"max_connections": 0},
                         {"listen": ""}, {"read_seconds": 10, "connection_seconds": 5},
                         {"manager_keys": ["not a key"]}, {"manager_keys": "x"}):
            with self.subTest(settings=settings), self.assertRaises(hd_ca_service.ConfigError):
                hd_ca_service.parse_config({"hd-ca": settings}, self.DEFAULTS)
        with self.assertRaises(hd_ca_service.ConfigError):
            hd_ca_service.parse_config({"hd-ca": []}, self.DEFAULTS)


if __name__ == '__main__':
    unittest.main()
