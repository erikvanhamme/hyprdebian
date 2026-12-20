# Tests for hd-manager enrol, enrol-key and push-keys: against the real issuer of
# packages/hd-ca/lib on a free port of localhost, as the tests of hd-base run it (estate_fixture),
# with a FakeRemote in place of ssh, which runs the copy of hd-enrol-system that enrol pushed on a
# fake root. The host key check, the summary, the refusal of a name with valid certificates and
# --replace, a re-run for a role added later and one with every certificate held (ENR-8), the signing of the requests, hd-ssh-cert renew on a desktop, the login with a
# certificate before hd-harden --ssh (step 9), and push-keys. The command of that login, with the real
# ssh against an sshd of the user.

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pwd
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

PACKAGES_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
# What step 7 of enrol installs after apt-get update: the package that keeps the keyrings up to date.
INSTALL_KEYRING = ["apt-get", "install", "--yes", "hyprdebian-archive-keyring"]
sys.path.insert(0, os.path.join(PACKAGES_DIR, 'hd-base', 'tests'))
from estate_fixture import DOMAIN, Estate, FakeRoot  # noqa: E402


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


manager = load('hd_manager', os.path.join(PACKAGES_DIR, 'hd-manager', 'hd-manager'))


class FakeRemote:
    """Stands in for manager.Remote: the folders are local, and the script is the copy pushed into
    the folder, run on the fake root of the test."""

    def __init__(self, test, address, alias, host_key=None):
        self.test = test
        self.root = test.roots[alias]
        self.address = address
        self.host_key = host_key
        self.sudo_commands = []
        self.commands = []
        test.remotes.append(self)

    def open(self):
        if self.host_key is not None and self.host_key != self.root.host_key():
            raise manager.Failure("Host key verification failed.")

    def make_folder(self):
        return tempfile.mkdtemp(prefix=".hd-enrol.", dir=self.root.home)

    def put(self, paths, folder):
        for path in paths:
            target = os.path.join(folder, os.path.basename(path))
            if os.path.isdir(path):
                shutil.copytree(path, target)
            else:
                shutil.copyfile(path, target)

    def get(self, path, local):
        shutil.copyfile(path, local)

    def script(self, folder, arguments):
        module = load("pushed_enrol_system", os.path.join(folder, "hd-enrol-system"))
        return module.main(list(arguments) + [folder], self.root.system(module, self.test.hostnames.get(self.root.name)))

    def sudo(self, arguments):
        self.sudo_commands.append(arguments)
        return 0

    def run(self, arguments, tty=False):
        self.commands.append(arguments)
        return self.test.run_result

    def certificate_login(self, alias, host_ca_keys, host_krl, key_handles):
        self.test.logins.append((alias, host_ca_keys, host_krl, key_handles))
        return self.test.login_result

    def remove(self, folder):
        shutil.rmtree(folder)

    def ssh_state(self):
        return self.test.ssh_state

    def close(self):
        pass


class Answers:
    """Stands in for input: the answers in order, and the questions it was asked."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.questions = []

    def __call__(self, question):
        self.questions.append(question)
        return self.answers.pop(0)


class Manager(Estate):
    """The issuer of the fixture, without its enrolled client, and the settings of a manager."""

    def enrol(self):
        pass

    def setUp(self):
        super().setUp()
        self.roots = {}
        self.hostnames = {}
        self.remotes = []
        self.run_result = 0
        self.logins = []
        self.login_result = 0
        self.ssh_state = "off"
        with open(self.path("ca-anchors", "hyprdebian-archive-keyring.pgp"), "wb") as f:
            f.write(b"keyring\n")
        with open(self.path("ca-anchors", "hyprdebian-dev-archive-keyring.pgp"), "wb") as f:
            f.write(b"dev keyring\n")
        self.settings = {"url": "http://dash/", "key": self.manager_key, "manager_keys": [self.manager_public],
                         "anchors": self.path("ca-anchors"), "key_handles": []}

    def new_root(self, name="client", **arguments):
        root = FakeRoot(tempfile.mkdtemp(dir=self.dir), name=name, **arguments)
        self.roots[name] = root
        return root

    def issuer_client(self):
        return manager.Issuer(self.settings, DOMAIN, "127.0.0.1", self.port)

    def run_enrol(self, host="client", *answers, **arguments):
        """Runs enrol with the answers; returns the exit code, or the Failure, the output and the
        questions."""
        ask = Answers(*answers)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                result = manager.enrol(self.settings, host, ask=ask, scan=lambda address: self.roots[host].host_key(),
                                       remote_class=lambda *a, **k: FakeRemote(self, *a, **k),
                                       issuer=self.issuer_client(), domain=DOMAIN, **arguments)
            except manager.Failure as error:
                result = error
        return result, out.getvalue(), ask.questions


class TestEnrol(Manager):
    def test_enrol_a_1x_system(self):
        root = self.new_root()
        result, output, questions = self.run_enrol("client", "yes", "yes")
        self.assertEqual(result, 0, output)
        fingerprint = manager.ca_request.key_fingerprint(" ".join(root.host_key().split()[:2]))
        # The old host key is shown, and the new keys in the summary.
        self.assertIn(f"The Ed25519 host key of client at client.{DOMAIN} is\n\n    SHA256:", output)
        self.assertEqual(len(questions), 2)
        self.assertIn("Compare the whole string", questions[0])
        self.assertIn(f"Enrolment of client.{DOMAIN}\n", output)
        self.assertIn("System:     HyprDebian 1.148, upgraded with hd-up after the enrolment", output)
        self.assertIn(f"The issuer holds no certificate for client.{DOMAIN}.", output)
        self.assertIn(f"host      {fingerprint}", output)
        self.assertTrue(root.exists("etc/hyprdebian/ca/machine/certificate.pem"))
        self.assertEqual({entry["type"]: entry["state"] for entry in self.issuer.certificates(f"client.{DOMAIN}")},
                         {"machine": "valid", "host": "valid"})
        self.assertEqual(self.remotes[0].sudo_commands, [["apt-get", "update", "--error-on=any"], INSTALL_KEYRING,
                                                         ["hd-up"]])
        # The request is signed by the manager key and written into the log.
        requests = [entry for entry in self.issuer.chain().entries if entry["event"] == "request"]
        self.assertEqual(requests[-1]["kind"], "enrol")
        self.assertEqual(requests[-1]["authorised_by"], f"manager:{self.manager}")
        # The temporary folder is gone.
        self.assertEqual([name for name in os.listdir(root.home) if name.startswith(".hd-enrol")], [])

    def key_handles(self, certificates=("id_ed25519_sk_a",), names=("id_ed25519_sk_a",)):
        """Key handles in key_handles, with a certificate for those of certificates."""
        handles = os.path.join(self.dir, "handles")
        os.makedirs(handles, exist_ok=True)
        for name in names:
            files = [name, name + ".pub"] + ([name + "-cert.pub"] if name in certificates else [])
            for file_name in files:
                with open(os.path.join(handles, file_name), "w") as f:
                    f.write(f"{file_name}\n")
        self.settings["key_handles"] = [os.path.join(handles, name) for name in names]
        return [os.path.join(handles, name) for name in certificates]

    def test_hardened_after_a_login_with_a_certificate(self):
        handles = self.key_handles(certificates=("b",), names=("a", "b"))
        self.new_root(version="2.3")
        result, output, _ = self.run_enrol("client", "yes", "yes")
        self.assertEqual(result, 0, output)
        # 9. The login with the key handle that has a certificate, the host through the host CA of
        # the anchors and the host KRL of the issuer; then hd-harden --ssh.
        with open(self.path("ca-anchors", "host-ca.pub")) as f:
            ca_keys = [" ".join(line.split()[:2]) for line in f.read().splitlines() if line.strip()]
        self.assertEqual(len(self.logins), 1)
        alias, keys, krl, used = self.logins[0]
        self.assertEqual((alias, keys, used), (f"client.{DOMAIN}", ca_keys, handles))
        self.assertEqual(os.path.basename(krl), "host.krl")
        self.assertEqual(self.remotes[0].sudo_commands[-1], ["hd-harden", "--ssh"])
        self.assertIn("takes ssh logins only with a certificate", output)

    def test_a_failed_login_hardens_nothing(self):
        self.key_handles()
        self.new_root(version="2.3")
        self.login_result = 255
        result, output, _ = self.run_enrol("client", "yes", "yes")
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("client is enrolled, but the login with the owner's certificate failed; nothing is "
                      "hardened and the old login stays", str(result))
        self.assertNotIn(["hd-harden", "--ssh"], self.remotes[0].sudo_commands)
        # The enrolment itself stands.
        self.assertEqual({entry["state"] for entry in self.issuer.certificates(f"client.{DOMAIN}")}, {"valid"})

    def test_key_handles_without_certificates(self):
        self.key_handles(certificates=())
        self.new_root(version="2.3")
        result, _, _ = self.run_enrol("client", "yes", "yes")
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("no key handle of key_handles has a certificate", str(result))
        self.assertEqual(self.logins, [])
        self.assertNotIn(["hd-harden", "--ssh"], self.remotes[0].sudo_commands)

    def test_without_key_handles_nothing_is_hardened(self):
        self.new_root(version="2.3")
        result, output, _ = self.run_enrol("client", "yes", "yes")
        self.assertEqual(result, 0, output)
        self.assertIn("client is not hardened: key_handles is empty", output)
        self.assertEqual(self.logins, [])
        self.assertNotIn(["hd-harden", "--ssh"], self.remotes[0].sudo_commands)

    def test_a_failed_hardening(self):
        self.key_handles()
        self.new_root(version="2.3")
        with unittest.mock.patch.object(FakeRemote, "sudo", lambda remote, arguments: 1 if arguments[0] == "hd-harden" else 0):
            result, _, _ = self.run_enrol("client", "yes", "yes")
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("hd-harden --ssh failed", str(result))

    def test_a_2x_system_is_not_upgraded(self):
        self.new_root(version="2.3")
        result, output, _ = self.run_enrol("client", "yes", "yes")
        self.assertEqual(result, 0, output)
        self.assertEqual(self.remotes[0].sudo_commands, [["apt-get", "update", "--error-on=any"], INSTALL_KEYRING])

    def test_a_fingerprint_that_is_not_confirmed_stops(self):
        root = self.new_root()
        result, output, questions = self.run_enrol("client", "no")
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("nothing changed", str(result))
        self.assertEqual(len(questions), 1)
        self.assertEqual(self.remotes, [])
        self.assertFalse(root.exists("etc/hyprdebian/ca"))

    def test_another_key_than_the_one_confirmed_is_refused(self):
        root = self.new_root()
        scanned = root.host_key()
        os.remove(root.path("etc/ssh/ssh_host_ed25519_key"))
        os.remove(root.path("etc/ssh/ssh_host_ed25519_key.pub"))
        manager.subprocess.run(["/usr/bin/ssh-keygen", "-q", "-t", "ed25519", "-N", "",
                                "-f", root.path("etc/ssh/ssh_host_ed25519_key")], check=True)
        ask = Answers("yes", "yes")
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(manager.Failure):
            manager.enrol(self.settings, "client", ask=ask, scan=lambda address: scanned,
                          remote_class=lambda *a, **k: FakeRemote(self, *a, **k), issuer=self.issuer_client(),
                          domain=DOMAIN)
        self.assertFalse(root.exists("etc/hyprdebian/ca/pending"))

    def test_a_wrong_host_name_stops_the_script(self):
        root = self.new_root()
        self.hostnames["client"] = "other"
        result, output, questions = self.run_enrol("client", "yes")
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("nothing was sent to the issuer", str(result))
        self.assertIn("this system is other, not client", output)
        self.assertEqual(self.issuer.certificates(f"client.{DOMAIN}"), [])
        self.assertFalse(root.exists("etc/hyprdebian/ca"))

    def test_the_summary_not_confirmed_sends_nothing(self):
        root = self.new_root()
        result, output, _ = self.run_enrol("client", "yes", "no")
        self.assertIsInstance(result, manager.Failure)
        self.assertEqual(self.issuer.certificates(f"client.{DOMAIN}"), [])
        self.assertFalse(root.exists("etc/hyprdebian/ca/estate-root.pem"))

    def test_a_name_with_valid_certificates_is_refused_without_replace(self):
        self.new_root()
        self.assertEqual(self.run_enrol("client", "yes", "yes")[0], 0)
        # The same name, installed again: a system without its certificates.
        root = self.new_root()
        result, output, questions = self.run_enrol("client", "yes")
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("--replace", str(result))
        self.assertEqual(len(questions), 1)
        self.assertFalse(root.exists("etc/hyprdebian/ca/estate-root.pem"))

        result, output, _ = self.run_enrol("client", "yes", "yes", replace=True)
        self.assertEqual(result, 0, output)
        self.assertIn("The issuer holds for client.hdtest.internal: 2 valid", output)
        self.assertIn("--replace cuts off every one of them in the same request.", output)
        self.assertIn("Cut off 2 certificates", output)
        states = sorted(entry["state"] for entry in self.issuer.certificates(f"client.{DOMAIN}"))
        self.assertEqual(states, ["revoked", "revoked", "valid", "valid"])
        # The new lists, with the cut-off, reach the system.
        with open(root.path("etc/hyprdebian/ca/crl.pem"), "rb") as f, \
                open(self.issuer.path("crl.pem"), "rb") as current:
            self.assertEqual(f.read(), current.read())

    def test_expired_and_revoked_certificates_do_not_stop_an_enrolment(self):
        self.new_root()
        self.assertEqual(self.run_enrol("client", "yes", "yes")[0], 0)
        self.cut_off(f"client.{DOMAIN}")
        self.new_root()
        result, output, _ = self.run_enrol("client", "yes", "yes")
        self.assertEqual(result, 0, output)
        self.assertIn("All of them are expired or revoked: the enrolment goes ahead.", output)

    def requests(self):
        return [entry for entry in self.issuer.chain().entries if entry["event"] == "request"]

    def test_a_rerun_with_every_certificate_does_the_rest(self):
        # ENR-8: no new keys and no request to the issuer, but steps 6 to 9 again.
        root = self.new_root(version="2.3")
        self.assertEqual(self.run_enrol("client", "yes", "yes")[0], 0)
        machine = root.read("etc/hyprdebian/ca/machine/certificate.pem")
        host = root.read("etc/ssh/ssh_host_ed25519_key.pub")
        requests = len(self.requests())
        os.remove(root.path("etc/apt/sources.list.d/hyprdebian.sources"))
        result, output, questions = self.run_enrol("client", "yes", "yes")
        self.assertEqual(result, 0, output)
        self.assertIn(f"Enrolment of client.{DOMAIN}, every certificate of its roles held already (ENR-8)", output)
        self.assertIn("nothing goes to the issuer", output)
        self.assertEqual(questions[1], "Go on with the rest of the enrolment? Type yes: ")
        self.assertEqual(len(self.requests()), requests)
        self.assertEqual(root.read("etc/hyprdebian/ca/machine/certificate.pem"), machine)
        self.assertEqual(root.read("etc/ssh/ssh_host_ed25519_key.pub"), host)
        self.assertTrue(root.exists("etc/apt/sources.list.d/hyprdebian.sources"))
        self.assertFalse(root.exists("etc/hyprdebian/ca/pending"))
        self.assertEqual(self.remotes[-1].sudo_commands, [["apt-get", "update", "--error-on=any"], INSTALL_KEYRING])
        self.assertIn(f"Enrolled client.{DOMAIN}.", output)

    def test_a_rerun_not_confirmed_changes_nothing(self):
        root = self.new_root(version="2.3")
        self.assertEqual(self.run_enrol("client", "yes", "yes")[0], 0)
        os.remove(root.path("etc/apt/sources.list.d/hyprdebian.sources"))
        result, _, _ = self.run_enrol("client", "yes", "no")
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("nothing changed", str(result))
        self.assertFalse(root.exists("etc/apt/sources.list.d/hyprdebian.sources"))
        self.assertEqual(self.remotes[-1].sudo_commands, [])

    def test_a_rerun_hardens_a_system_enrolled_before_the_key_handles(self):
        # Ticket 50: repo, dash and the first manager are enrolled before enrol-key.
        self.new_root(name="repo", packages=["hd-base", "hd-agent", "hd-repo"], version="2.3")
        result, output, _ = self.run_enrol("repo", "yes", "yes")
        self.assertEqual(result, 0, output)
        self.assertIn("repo is not hardened: key_handles is empty", output)
        self.key_handles()
        result, output, _ = self.run_enrol("repo", "yes", "yes")
        self.assertEqual(result, 0, output)
        self.assertEqual(len(self.logins), 1)
        self.assertEqual(self.remotes[-1].sudo_commands[-1], ["hd-harden", "--ssh"])
        # Once ssh is on, step 9 is left out.
        self.ssh_state = "on"
        result, output, _ = self.run_enrol("repo", "yes", "yes")
        self.assertEqual(result, 0, output)
        self.assertIn("takes ssh logins only with a certificate of the user CA already", output)
        self.assertEqual(len(self.logins), 1)
        self.assertNotIn(["hd-harden", "--ssh"], self.remotes[-1].sudo_commands)

    def test_ca_joins_the_estate(self):
        # Ticket 49: ca holds its certificates from hd-ca init, but no apt source of the estate.
        # The issuer of the fixture holds the name ca itself; the role comes from the package.
        root = self.new_root(name="issuer", packages=["hd-base", "hd-ca"], version="2.3")
        self.assertEqual(self.run_enrol("issuer", "yes", "yes")[0], 0)
        self.assertTrue(root.exists("var/lib/hd-ca/server/certificate.pem"))
        os.remove(root.path("etc/apt/sources.list.d/hyprdebian.sources"))
        os.remove(root.path("usr/share/keyrings/hyprdebian-archive-keyring.pgp"))
        self.key_handles()
        requests = len(self.requests())
        result, output, _ = self.run_enrol("issuer", "yes", "yes")
        self.assertEqual(result, 0, output)
        self.assertEqual(len(self.requests()), requests)
        self.assertIn(f"https://repo.{DOMAIN}/", root.read("etc/apt/sources.list.d/hyprdebian.sources"))
        self.assertTrue(root.exists("usr/share/keyrings/hyprdebian-archive-keyring.pgp"))
        self.assertEqual(self.remotes[-1].sudo_commands,
                         [["apt-get", "update", "--error-on=any"], INSTALL_KEYRING, ["hd-harden", "--ssh"]])

    def test_a_rerun_asks_for_a_role_added_later(self):
        root = self.new_root(name="repo")
        self.assertEqual(self.run_enrol("repo", "yes", "yes")[0], 0)
        root.set_packages(["hd-base", "hd-agent", "hd-repo"])
        result, output, _ = self.run_enrol("repo", "yes", "yes")
        self.assertEqual(result, 0, output)
        self.assertIn("identities added later", output)
        self.assertIn("server    SHA256:", output)
        self.assertNotIn("machine   SHA256:", output)
        self.assertTrue(root.exists("etc/hyprdebian/ca/server/certificate.pem"))

    def test_key_handles_go_only_to_a_desktop(self):
        self.key_handles()
        server = self.new_root(name="server")
        self.assertEqual(self.run_enrol("server", "yes", "yes")[0], 0)
        self.assertFalse(server.exists("home/rsq/.ssh/id_ed25519_sk_a"))
        self.assertEqual(self.remotes[-1].commands, [])
        desktop = self.new_root(name="desk", packages=["hd-base", "hd-desktop"])
        self.assertEqual(self.run_enrol("desk", "yes", "yes")[0], 0)
        self.assertEqual(desktop.read("home/rsq/.ssh/id_ed25519_sk_a.pub"), "id_ed25519_sk_a.pub\n")
        # 8. The owner's certificates of the key handles, as the owner, after the upgrade.
        self.assertEqual(self.remotes[-1].commands, [["hd-ssh-cert", "renew", "id_ed25519_sk_a"]])

    def test_a_desktop_whose_certificates_fail(self):
        self.key_handles()
        self.new_root(name="desk", packages=["hd-base", "hd-desktop"])
        self.run_result = 1
        result, _, _ = self.run_enrol("desk", "yes", "yes")
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("hd-ssh-cert renew failed", str(result))

    def test_a_desktop_without_key_handles(self):
        self.new_root(name="desk", packages=["hd-base", "hd-desktop"])
        self.assertEqual(self.run_enrol("desk", "yes", "yes")[0], 0)
        self.assertEqual(self.remotes[-1].commands, [])

    def test_without_manager_keys(self):
        self.settings["manager_keys"] = []
        self.new_root()
        result, _, _ = self.run_enrol("client", "yes", "yes")
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("manager_keys", str(result))


class TestSshState(unittest.TestCase):
    """Remote.ssh_state: hd-harden --json by its full path, as /usr/sbin is not on the PATH of a
    user over ssh, and None when it cannot tell."""

    def state(self, returncode, stdout):
        remote = manager.Remote("client.example", "client")
        calls = []

        def run(command, **arguments):
            calls.append(command)
            return subprocess.CompletedProcess(command, returncode, stdout=stdout)
        try:
            with unittest.mock.patch.object(manager.subprocess, "run", run):
                return remote.ssh_state(), calls
        finally:
            remote.close()

    def test_on(self):
        state, calls = self.state(0, '{"ssh": "on", "ufw": "unknown"}\n')
        self.assertEqual(state, "on")
        self.assertEqual(calls[0][-1], "/usr/sbin/hd-harden --json")

    def test_off_and_unknown(self):
        self.assertEqual(self.state(0, '{"ssh": "off"}')[0], "off")
        self.assertIsNone(self.state(2, "")[0])
        self.assertIsNone(self.state(0, "not json")[0])


SSHD = "/usr/sbin/sshd"
SSH_KEYGEN = "/usr/bin/ssh-keygen"


def keygen(*arguments):
    subprocess.run([SSH_KEYGEN, "-q", *arguments], check=True, capture_output=True)


@unittest.skipUnless(os.path.exists(SSHD), "sshd is not installed")
class TestCertificateLogin(unittest.TestCase):
    """The command of the login of step 9 with the real ssh, to an sshd of the user that takes the
    certificates of the user CA and, as before hd-harden --ssh, the keys of an authorized_keys."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="hd-manager-login-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.user = pwd.getpwuid(os.getuid()).pw_name
        for name in ("host-ca", "other-ca", "user-ca", "host", "key"):
            keygen("-t", "ed25519", "-N", "", "-f", self.path(name))
        self.alias = f"client.{DOMAIN}"
        keygen("-s", self.path("host-ca"), "-h", "-I", self.alias, "-n", f"client,{self.alias}", "-V", "-5m:+1h",
               self.path("host.pub"))
        keygen("-s", self.path("user-ca"), "-I", f"{self.user}@key-a", "-n", self.user, "-V", "-5m:+1h",
               self.path("key.pub"))
        keygen("-k", "-f", self.path("host.krl"), "-z", "1")
        keygen("-k", "-f", self.path("user.krl"), "-z", "1")
        # The same key in the authorized_keys, as on a system of 1.x: the login must not use it.
        shutil.copyfile(self.path("key.pub"), self.path("authorized_keys"))
        self.port = self.sshd()

    def path(self, name):
        return os.path.join(self.dir, name)

    def sshd(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with open(self.path("sshd_config"), "w") as f:
            f.write("\n".join([f"Port {port}", "ListenAddress 127.0.0.1", f"HostKey {self.path('host')}",
                               f"HostCertificate {self.path('host-cert.pub')}", f"PidFile {self.path('sshd.pid')}",
                               "UsePAM no", "StrictModes no", f"AuthorizedKeysFile {self.path('authorized_keys')}",
                               f"TrustedUserCAKeys {self.path('user-ca.pub')}",
                               f"RevokedKeys {self.path('user.krl')}", "PasswordAuthentication no", ""]))
        server = subprocess.Popen([SSHD, "-D", "-e", "-f", self.path("sshd_config")], stderr=subprocess.DEVNULL)
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with socket.socket() as connection:
                if connection.connect_ex(("127.0.0.1", port)) == 0:
                    return port
            if server.poll() is not None:
                self.skipTest("sshd does not run as this user")
            time.sleep(0.1)
        self.fail("sshd did not start")

    def ca_keys(self, name="host-ca"):
        with open(self.path(name + ".pub")) as f:
            return [" ".join(f.read().split()[:2])]

    def login(self, ca="host-ca", alias=None):
        command = manager.certificate_login_command("127.0.0.1", alias or self.alias, self.dir, self.ca_keys(ca),
                                                    self.path("host.krl"), [self.path("key")], port=self.port)
        command[1:1] = ["-o", "BatchMode=yes", "-o", "LogLevel=ERROR"]
        return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=30).returncode

    def test_with_the_certificate(self):
        self.assertEqual(self.login(), 0)

    def test_the_key_alone_is_not_used(self):
        os.remove(self.path("key-cert.pub"))
        self.assertNotEqual(self.login(), 0)

    def test_a_certificate_of_another_ca_with_the_key_in_authorized_keys(self):
        # sshd matches a certificate only against the user CA, never against the plain key of an
        # authorized_keys, so the login proves the certificate path.
        keygen("-s", self.path("other-ca"), "-I", f"{self.user}@key-a", "-n", self.user, "-V", "-5m:+1h",
               self.path("key.pub"))
        self.assertNotEqual(self.login(), 0)

    def test_the_host_only_through_its_ca(self):
        self.assertNotEqual(self.login(ca="other-ca"), 0)
        self.assertNotEqual(self.login(alias=f"dash.{DOMAIN}"), 0)

    def test_a_revoked_host_key(self):
        keygen("-k", "-u", "-f", self.path("host.krl"), self.path("host.pub"))
        self.assertNotEqual(self.login(), 0)


class TestSummary(unittest.TestCase):
    REQUEST = {"fields": {"name": "web.example.net", "roles": ["dash"]}, "full": True, "version": "2.4",
               "fingerprints": {"machine": "SHA256:m", "host": "SHA256:h", "server": "SHA256:s"}}

    def test_new_name(self):
        lines = manager.summary(self.REQUEST, [], False)
        self.assertEqual(lines, ["Enrolment of web.example.net", "  Roles:      dash", "  System:     HyprDebian 2.4",
                                 "  New keys:", "    machine   SHA256:m", "    host      SHA256:h",
                                 "    server    SHA256:s", "  The issuer holds no certificate for web.example.net."])

    def test_what_the_issuer_holds(self):
        held = [{"type": "machine", "serial": "1a", "not_after": 2000000000, "state": "valid"},
                {"type": "host", "serial": "7", "not_after": 1000, "state": "expired"},
                {"type": "host", "serial": "8", "not_after": 2000000000, "state": "revoked"}]
        lines = manager.summary(self.REQUEST, held, True)
        self.assertIn("  The issuer holds for web.example.net: 1 valid, 1 expired, 1 revoked", lines)
        self.assertIn("    machine   1a, valid until " + manager.show_time(2000000000), lines)
        self.assertIn("    --replace cuts off every one of them in the same request.", lines)


class TestEnrolKey(Manager):
    def test_enrol_key(self):
        _, public = self.ssh_key("owner-key")
        ask = Answers("yes")
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            answer = manager.enrol_key(self.settings, self.path("owner-key.pub"), "rsq@key1", ask=ask,
                                       issuer=self.issuer_client(), domain=DOMAIN)
        self.assertIn("Issued the login certificate", out.getvalue())
        self.assertEqual(answer["key_id"], "rsq@key1")
        self.assertEqual({entry["type"] for entry in self.issuer.certificates("rsq@key1")}, {"login", "upload"})

    def test_not_confirmed(self):
        self.ssh_key("owner-key")
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(manager.Failure):
            manager.enrol_key(self.settings, self.path("owner-key.pub"), "rsq@key1", ask=Answers("no"),
                              issuer=self.issuer_client(), domain=DOMAIN)
        self.assertEqual(self.issuer.certificates("rsq@key1"), [])

    def test_a_key_id_used_before_is_refused(self):
        self.ssh_key("owner-key")
        self.ssh_key("other-key")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            manager.enrol_key(self.settings, self.path("owner-key.pub"), "rsq@key1", ask=Answers("yes"),
                              issuer=self.issuer_client(), domain=DOMAIN)
            with self.assertRaises(manager.Failure) as raised:
                manager.enrol_key(self.settings, self.path("other-key.pub"), "rsq@key1", ask=Answers("yes"),
                                  issuer=self.issuer_client(), domain=DOMAIN)
        self.assertIn("was enrolled before", str(raised.exception))


class TestPushKeys(Manager):
    def test_push_keys_to_hosts_and_all(self):
        # ca, enrolled by hd-ca init, gets them into the settings of the issuer too.
        self.new_root(name="ca", packages=["hd-base", "hd-agent", "hd-ca"])
        for name in ("client", "web"):
            self.new_root(name=name)
            self.assertEqual(self.run_enrol(name, "yes", "yes")[0], 0)
        self.new_root(name="gone")
        self.assertEqual(self.run_enrol("gone", "yes", "yes")[0], 0)
        self.cut_off(f"gone.{DOMAIN}")
        other = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIA other"
        self.settings["manager_keys"] = [self.manager_public, other]
        self.remotes = []
        with contextlib.redirect_stdout(io.StringIO()):
            code = manager.push_keys(self.settings, ["all"], remote_class=lambda *a, **k: FakeRemote(self, *a, **k),
                                     issuer=self.issuer_client(), domain=DOMAIN, now=int(time.time()))
        self.assertEqual(code, 0)
        self.assertEqual([remote.address for remote in self.remotes], ["ca", "client", "web"])
        self.assertEqual(json.loads(self.roots["ca"].read("etc/hyprdebian/config.json"))["hd-ca"]["manager_keys"],
                         [self.manager_public, other])
        for name in ("client", "web"):
            config = json.loads(self.roots[name].read("etc/hyprdebian/config.json"))
            self.assertEqual(config["hd-agent"]["manager_keys"], [self.manager_public, other])
        config = json.loads(self.roots["gone"].read("etc/hyprdebian/config.json"))
        self.assertEqual(config["hd-agent"]["manager_keys"], [self.manager_public])

    def test_a_host_that_fails(self):
        self.new_root(name="client")
        self.hostnames["client"] = "client"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                unittest.mock.patch.object(FakeRemote, "script", lambda *a: 1):
            code = manager.push_keys(self.settings, ["client"], remote_class=lambda *a, **k: FakeRemote(self, *a, **k))
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
