# Tests for hd-enrol-system, the system's half of an enrolment: on a fake root (estate_fixture's
# FakeRoot) against the real issuer of packages/hd-ca/lib. The roles from the packages, the checks
# of the host name and the domain, the keys prepare makes and that it changes nothing else, install
# with its checks of the answer and everything it installs, a re-run that asks only for an identity
# of a role added later, --replace, the key handles and push-keys; the checks of the package
# hd-archive-keyring and its install, on packages built with dpkg-deb, and the fingerprints of the
# reader of OpenPGP packets against those of gpg on a test vault.

import contextlib
import io
import json
import os
import shutil
import stat
import tempfile
import unittest

from estate_fixture import (DEV_KEYRING, DOMAIN, KEYRING, Estate, FakeRoot, hd_ca_vault, keyring_deb, load_command,
                            pgp_fingerprint, pgp_key, pgp_keyring, pgp_packet, push_folder)

enrol_system = load_command("hd-enrol-system")


class Enrolment(Estate):
    """The issuer of the fixture, without its enrolled client, and a fake root of a system."""

    def enrol(self):
        pass

    def new_root(self, **arguments):
        root = FakeRoot(tempfile.mkdtemp(dir=self.dir), **arguments)
        folder = push_folder(self, os.path.join(root.home, ".hd-enrol"), [self.manager_public])
        return root, folder

    def run_script(self, root, arguments, hostname=None):
        """Runs main of the script on the root; returns the exit code and what it printed."""
        out = io.StringIO()
        error = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(error):
            code = enrol_system.main(arguments, root.system(enrol_system, hostname))
        return code, out.getvalue() + error.getvalue()

    def prepare(self, root, folder, *extra, hostname=None):
        code, output = self.run_script(root, ["prepare", folder, "--name", root.name, "--domain", DOMAIN]
                                       + list(extra), hostname)
        self.assertEqual(code, 0, output)
        with open(os.path.join(folder, "request.json")) as f:
            return json.load(f)

    def sign(self, request, replace=False):
        fields = {field: request[field] for field in ("name", "roles", "machine", "server", "host", "upload")}
        return self.ask("enrol", dict(fields, replace=replace))

    def install(self, root, folder, answer, *extra):
        with open(os.path.join(folder, "certificates.json"), "w") as f:
            json.dump(answer, f)
        return self.run_script(root, ["install", folder] + list(extra))

    def enrol_root(self, root, folder, *extra):
        request = self.prepare(root, folder)
        code, output = self.install(root, folder, self.sign(request), *extra)
        self.assertEqual(code, 0, output)
        return request


class TestPrepare(Enrolment):
    def test_roles_from_the_packages(self):
        root, _ = self.new_root(packages=["hd-base", "hd-repo", "hd-dashboard", "hd-buildserver", "hd-removed"])
        system = root.system(enrol_system)
        self.assertEqual(system.roles(), ["repo", "dash", "buildserver"])
        self.assertEqual(root.system(enrol_system, "repo-dev").roles(), ["repo-dev", "dash", "buildserver"])
        root.set_packages(["hd-base", "hd-ca"])
        self.assertEqual(system.roles(), ["ca"])
        root.set_packages(["hd-base"])
        self.assertEqual(system.roles(), [])

    def test_another_host_name_is_refused(self):
        root, folder = self.new_root()
        code, output = self.run_script(root, ["prepare", folder, "--name", "client", "--domain", DOMAIN], "other")
        self.assertEqual(code, 1)
        self.assertIn("this system is other, not client", output)
        self.assertFalse(root.exists("etc/hyprdebian/ca"))
        self.assertFalse(os.path.exists(os.path.join(folder, "request.json")))

    def test_another_domain_is_refused(self):
        root, folder = self.new_root(domain="other.example")
        code, output = self.run_script(root, ["prepare", folder, "--name", "client", "--domain", DOMAIN])
        self.assertEqual(code, 1)
        self.assertIn("the estate domain of this system is other.example", output)
        self.assertFalse(root.exists("etc/hyprdebian/ca"))

    def test_the_keys_of_a_new_system(self):
        root, folder = self.new_root()
        old_host_key = root.read("etc/ssh/ssh_host_ed25519_key.pub")
        request = self.prepare(root, folder)
        self.assertEqual(request["name"], f"client.{DOMAIN}")
        self.assertEqual(request["roles"], [])
        self.assertTrue(request["full"])
        self.assertEqual(request["version"], "1.148")
        self.assertFalse(request["desktop"])
        self.assertIn("BEGIN CERTIFICATE REQUEST", request["machine"])
        self.assertTrue(request["host"].startswith("ssh-ed25519 "))
        self.assertIsNone(request["server"])
        self.assertIsNone(request["upload"])
        pending = root.path("etc/hyprdebian/ca/pending")
        self.assertEqual(stat.S_IMODE(os.stat(pending).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(pending, "machine.pem")).st_mode), 0o600)
        # Nothing else changes before the certificates are there: the old host keys, sshd, apt and
        # the anchors stay as they are.
        self.assertEqual(root.read("etc/ssh/ssh_host_ed25519_key.pub"), old_host_key)
        self.assertTrue(root.exists("etc/ssh/ssh_host_rsa_key"))
        self.assertFalse(root.exists("etc/hyprdebian/ca/estate-root.pem"))
        self.assertFalse(root.exists("etc/apt/sources.list.d/hyprdebian.sources"))
        self.assertEqual(root.commands, [])

    def test_the_keys_of_the_roles(self):
        root, folder = self.new_root(name="build", packages=["hd-base", "hd-buildserver", "hd-desktop"])
        request = self.prepare(root, folder)
        self.assertEqual(request["roles"], ["buildserver"])
        self.assertTrue(request["upload"].endswith(" hd-buildserver@build"))
        self.assertIsNone(request["server"])
        self.assertTrue(request["desktop"])
        root, folder = self.new_root(name="repo", packages=["hd-base", "hd-repo"])
        request = self.prepare(root, folder)
        self.assertEqual(request["roles"], ["repo"])
        self.assertIn("BEGIN CERTIFICATE REQUEST", request["server"])
        self.assertNotEqual(request["server"], request["machine"])

    def test_a_second_prepare_makes_new_keys(self):
        root, folder = self.new_root()
        first = self.prepare(root, folder)
        second = self.prepare(root, folder)
        self.assertNotEqual(first["host"], second["host"])
        self.assertNotEqual(first["machine"], second["machine"])


class TestInstall(Enrolment):
    def test_a_whole_enrolment(self):
        root, folder = self.new_root(name="build", packages=["hd-base", "hd-agent", "hd-buildserver"])
        root.add_timers()
        root.write("usr/lib/hd-base/hd-estate-ssh", "#!/bin/sh\n", 0o755)
        request = self.prepare(root, folder)
        code, output = self.install(root, folder, self.sign(request))
        self.assertEqual(code, 0, output)
        name = f"build.{DOMAIN}"
        for file_name in ("estate-root.pem", "host-ca.pub", "user-ca.pub", "crl.pem", "host.krl", "user.krl"):
            with open(root.path(f"etc/hyprdebian/ca/{file_name}"), "rb") as f:
                self.assertEqual(f.read(), self.read("ca-anchors", file_name))
        self.assertEqual(stat.S_IMODE(os.stat(root.path("etc/hyprdebian/ca")).st_mode), 0o755)
        machine = root.path("etc/hyprdebian/ca/machine")
        self.assertEqual(stat.S_IMODE(os.stat(machine).st_mode), 0o700)
        for file_name in ("key.pem", "certificate.pem"):
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(machine, file_name)).st_mode), 0o600)
        certificates = {entry["type"]: entry for entry in self.issuer.certificates(name)}
        self.assertEqual(set(certificates), {"machine", "host"})
        info = enrol_system.openssl(["x509", "-noout", "-subject", "-nameopt", "RFC2253"],
                                    input=root.read("etc/hyprdebian/ca/machine/certificate.pem"))
        self.assertEqual(info.strip(), f"subject=CN={name}")

        # The new host key alone, with its certificate.
        self.assertEqual(sorted(os.listdir(root.path("etc/ssh"))),
                         ["ssh_host_ed25519_key", "ssh_host_ed25519_key-cert.pub", "ssh_host_ed25519_key.pub",
                          "sshd_config"])
        self.assertEqual(" ".join(root.read("etc/ssh/ssh_host_ed25519_key.pub").split()[:2]), request["host"].rsplit(" ", 1)[0])
        self.assertIn(["/usr/bin/systemctl", "try-reload-or-restart", "ssh.service"], root.commands)

        # The upload key of the build server.
        upload = root.read("var/lib/hd-buildserver/.ssh/id_ed25519.pub")
        self.assertEqual(upload.strip(), request["upload"])
        self.assertTrue(root.exists("var/lib/hd-buildserver/.ssh/id_ed25519-cert.pub"))
        self.assertIn("hd-buildserver@build", {entry["name"] for entry in self.issuer.certificates()})

        # The settings, the store, apt and the timers.
        config = json.loads(root.read("etc/hyprdebian/config.json"))
        self.assertEqual(config["hd-agent"], {"read_seconds": 5, "manager_keys": [self.manager_public]})
        self.assertNotIn("hd-dashboard", config)
        self.assertEqual(config["hd-network"]["domain"], DOMAIN)
        self.assertEqual(root.read("usr/local/share/ca-certificates/hyprdebian-estate-root.crt"),
                         self.read("ca-anchors", "estate-root.pem").decode())
        self.assertIn(["/usr/sbin/update-ca-certificates"], root.commands)
        sources = root.read("etc/apt/sources.list.d/hyprdebian.sources")
        self.assertIn(f"URIs: https://repo.{DOMAIN}/\n", sources)
        self.assertIn("Suites: unstable\n", sources)
        self.assertIn("Signed-By: /usr/share/keyrings/hd-archive-keyring.pgp\n", sources)
        # The keyrings are files of the package, installed with dpkg -i before the apt source.
        self.assertEqual(root.read_bytes("usr/share/keyrings/hd-archive-keyring.pgp"), KEYRING)
        self.assertEqual(root.read_bytes("usr/share/keyrings/hd-dev-archive-keyring.pgp"), DEV_KEYRING)
        self.assertIn(["/usr/bin/dpkg", "-i", os.path.join(folder, "hd-archive-keyring_1_all.deb")], root.commands)
        self.assertIn("/usr/share/keyrings/hd-archive-keyring.pgp\n", root.read("var/lib/dpkg/info/hd-archive-keyring.list"))
        self.assertIn("Installed hd-archive-keyring 1.", output)
        # apt trusts only the estate root for both repositories, and checks the CRL file (TLS-4).
        apt_conf = root.read("etc/apt/apt.conf.d/60hyprdebian-estate")
        for host in ("repo", "repo-dev"):
            self.assertIn(f'Acquire::https::{host}.{DOMAIN}::CAInfo "/etc/hyprdebian/ca/estate-root.pem";\n',
                          apt_conf)
            self.assertIn(f'Acquire::https::{host}.{DOMAIN}::CRLFile "/etc/hyprdebian/ca/crl.pem";\n', apt_conf)
        self.assertEqual(stat.S_IMODE(os.stat(root.path("etc/apt/apt.conf.d/60hyprdebian-estate")).st_mode), 0o644)
        self.assertIn(["/usr/bin/systemctl", "enable", "--now", "hd-cert-renew.timer", "hd-revocation-fetch.timer"],
                      root.commands)
        self.assertFalse(root.exists("etc/hyprdebian/ca/pending"))

        # The ssh config of the estate, by hd-estate-ssh of the system, once the host certificate
        # is installed (SSH-1, SSH-2).
        self.assertGreater(root.commands.index(["/usr/lib/hd-base/hd-estate-ssh"]),
                           root.commands.index(["/usr/bin/systemctl", "try-reload-or-restart", "ssh.service"]))
        self.assertIn("The ssh config of the estate is in place.", output)

    def test_dev_and_the_suite_of_the_source(self):
        root, folder = self.new_root(suite="trixie", sources=True)
        self.enrol_root(root, folder, "--dev")
        sources = root.read("etc/apt/sources.list.d/hyprdebian.sources")
        self.assertIn(f"URIs: https://repo-dev.{DOMAIN}/\n", sources)
        self.assertIn("Suites: trixie\n", sources)
        # repo-dev has a primary key and a keyring of its own (BLD-3).
        self.assertIn("Signed-By: /usr/share/keyrings/hd-dev-archive-keyring.pgp\n", sources)

    def test_a_newer_installed_package_stops_prepare(self):
        # A package older than the installed one is refused before the issuer is asked.
        root, folder = self.new_root()
        root.install_deb(keyring_deb(self.dir, 2))
        code, output = self.run_script(root, ["prepare", folder, "--name", "client", "--domain", DOMAIN])
        self.assertEqual(code, 1)
        self.assertIn("older than the installed hd-archive-keyring 2", output)
        self.assertFalse(root.exists("etc/hyprdebian/ca/pending"))
        self.assertFalse(os.path.exists(os.path.join(folder, "request.json")))

    def test_the_keyrings_of_1x_go_when_no_package_owns_them(self):
        # hd-link-repo of 1.x wrote them, and no package owns them.
        old = ["usr/share/keyrings/hyprdebian-archive-keyring.pgp",
               "usr/share/keyrings/hyprdebian-dev-archive-keyring.pgp"]
        root, folder = self.new_root()
        for path in old:
            root.write(path, "1.x keyring\n")
        root.write("var/lib/dpkg/info/hd-base.list", "/.\n/usr\n/usr/share/keyrings\n")
        request = self.prepare(root, folder)
        code, output = self.install(root, folder, self.sign(request))
        self.assertEqual(code, 0, output)
        for path in old:
            self.assertFalse(root.exists(path))
            self.assertIn(f"Removed the keyring of 1.x /{path}.", output)
        self.assertEqual(root.read_bytes("usr/share/keyrings/hd-archive-keyring.pgp"), KEYRING)

    def test_the_keyrings_of_1x_stay_when_a_package_owns_them(self):
        old = ["usr/share/keyrings/hyprdebian-archive-keyring.pgp",
               "usr/share/keyrings/hyprdebian-dev-archive-keyring.pgp"]
        root, folder = self.new_root(packages=["hd-base", "hd-agent", "hyprdebian-archive-keyring"])
        for path in old:
            root.write(path, "owned keyring\n")
        root.write("var/lib/dpkg/info/hyprdebian-archive-keyring.list",
                   "/.\n/usr\n/usr/share\n/usr/share/keyrings\n" + "".join(f"/{path}\n" for path in old))
        request = self.prepare(root, folder)
        code, output = self.install(root, folder, self.sign(request))
        self.assertEqual(code, 0, output)
        for path in old:
            self.assertEqual(root.read(path), "owned keyring\n")
        self.assertNotIn("Removed the keyring of 1.x", output)

    def test_without_the_keyring_package(self):
        root, folder = self.new_root()
        request = self.prepare(root, folder)
        os.remove(os.path.join(folder, "hd-archive-keyring_1_all.deb"))
        code, output = self.install(root, folder, self.sign(request))
        self.assertEqual(code, 1)
        self.assertIn("the folder holds no hd-archive-keyring_<version>_all.deb", output)
        self.assertFalse(root.exists("etc/hyprdebian/ca/estate-root.pem"))

    def test_a_package_that_install_refuses_changes_nothing(self):
        root, folder = self.new_root()
        request = self.prepare(root, folder)
        os.remove(os.path.join(folder, "hd-archive-keyring_1_all.deb"))
        keyring_deb(folder, 1, scripts={"postinst": "#!/bin/sh\n"})
        code, output = self.install(root, folder, self.sign(request))
        self.assertEqual(code, 1)
        self.assertIn("has the maintainer script postinst", output)
        self.assertFalse(root.exists("etc/hyprdebian/ca/estate-root.pem"))
        self.assertTrue(root.exists("etc/hyprdebian/ca/pending"))
        self.assertEqual(root.commands, [])

    def test_the_server_certificate_of_the_repository(self):
        # nginx serves the new certificate at once; the site comes with hd-repo-site.path.
        root, folder = self.new_root(name="repo", packages=["hd-base", "hd-repo"])
        self.enrol_root(root, folder)
        for file_name in ("key.pem", "certificate.pem"):
            self.assertEqual(stat.S_IMODE(os.stat(root.path(f"etc/hyprdebian/ca/server/{file_name}")).st_mode), 0o600)
        self.assertIn(["/usr/bin/systemctl", "try-reload-or-restart", "nginx.service"], root.commands)

    def test_the_server_certificate_of_the_dashboard(self):
        # The dashboard gets its key from systemd at its start, and waits for its first certificate
        # to start at all.
        root, folder = self.new_root(name="dash", packages=["hd-base", "hd-dashboard"])
        self.enrol_root(root, folder)
        self.assertTrue(root.exists("etc/hyprdebian/ca/server/certificate.pem"))
        self.assertIn(["/usr/bin/systemctl", "restart", "hd-dashboard.service"], root.commands)
        self.assertNotIn(["/usr/bin/systemctl", "try-reload-or-restart", "nginx.service"], root.commands)

    def test_without_the_template_of_the_apt_settings(self):
        # A manager that pushes no apt template changes nothing on the system.
        root, folder = self.new_root()
        request = self.prepare(root, folder)
        os.remove(os.path.join(folder, "hyprdebian-estate.apt.conf.j2"))
        code, output = self.install(root, folder, self.sign(request))
        self.assertEqual(code, 1)
        self.assertIn("hyprdebian-estate.apt.conf.j2", output)
        self.assertFalse(root.exists("etc/hyprdebian/ca/estate-root.pem"))
        self.assertFalse(root.exists("etc/apt/apt.conf.d/60hyprdebian-estate"))

    def test_without_timers_and_domain(self):
        # hd-base of 1.x has no timers yet, and may have no domain.
        root, folder = self.new_root(domain=None)
        request = self.prepare(root, folder)
        code, output = self.install(root, folder, self.sign(request))
        self.assertEqual(code, 0, output)
        self.assertIn("they come with the upgrade to 2.x", output)
        self.assertIn("the ssh config of the estate comes with the upgrade to 2.x", output)
        self.assertNotIn(["/usr/lib/hd-base/hd-estate-ssh"], root.commands)
        self.assertFalse(any(command[1:2] == ["enable"] for command in root.commands))
        self.assertEqual(json.loads(root.read("etc/hyprdebian/config.json"))["hd-network"]["domain"], DOMAIN)

    def test_the_manager_keys_of_the_dashboard(self):
        root, folder = self.new_root(name="dash", packages=["hd-base", "hd-agent", "hd-dashboard"])
        self.enrol_root(root, folder)
        config = json.loads(root.read("etc/hyprdebian/config.json"))
        self.assertEqual(config["hd-dashboard"]["manager_keys"], [self.manager_public])
        self.assertEqual(config["hd-agent"]["manager_keys"], [self.manager_public])
        self.assertIn(["/usr/bin/systemctl", "try-restart", "hd-dashboard.service"], root.commands)
        self.assertTrue(root.exists("etc/hyprdebian/ca/server/certificate.pem"))
        self.assertEqual(stat.S_IMODE(os.stat(root.path("etc/hyprdebian/ca/server/key.pem")).st_mode), 0o600)

    def test_an_answer_for_another_key_is_refused(self):
        root, folder = self.new_root()
        self.prepare(root, folder)
        other, other_folder = self.new_root(name="other")
        answer = self.sign(self.prepare(other, other_folder))
        answer["name"] = f"client.{DOMAIN}"
        old = root.read("etc/ssh/ssh_host_ed25519_key.pub")
        code, output = self.install(root, folder, answer)
        self.assertEqual(code, 1)
        self.assertIn("not for the new key", output)
        self.assertEqual(root.read("etc/ssh/ssh_host_ed25519_key.pub"), old)
        self.assertFalse(root.exists("etc/hyprdebian/ca/estate-root.pem"))
        self.assertTrue(root.exists("etc/hyprdebian/ca/pending"))
        self.assertEqual(root.commands, [])

    def test_an_answer_for_another_name_is_refused(self):
        root, folder = self.new_root()
        answer = self.sign(self.prepare(root, folder))
        answer["name"] = f"other.{DOMAIN}"
        code, output = self.install(root, folder, answer)
        self.assertEqual(code, 1)
        self.assertIn("not the answer for client", output)

    def test_another_host_name_is_refused(self):
        root, folder = self.new_root()
        answer = self.sign(self.prepare(root, folder))
        with open(os.path.join(folder, "certificates.json"), "w") as f:
            json.dump(answer, f)
        code, output = self.run_script(root, ["install", folder], "other")
        self.assertEqual(code, 1)
        self.assertIn("this system is other, not client", output)

    def test_key_handles(self):
        root, folder = self.new_root(packages=["hd-base", "hd-desktop"])
        os.makedirs(os.path.join(folder, "keys"))
        for name, text in (("id_a", "handle a\n"), ("id_a.pub", "sk-ssh-ed25519@openssh.com AAAA a\n"),
                           ("id_b", "handle b\n")):
            with open(os.path.join(folder, "keys", name), "w") as f:
                f.write(text)
        root.write("home/rsq/.ssh/id_b", "another key\n", 0o600)
        code, output = self.install(root, folder, self.sign(self.prepare(root, folder)))
        self.assertEqual(code, 0, output)
        self.assertEqual(root.read("home/rsq/.ssh/id_a"), "handle a\n")
        self.assertEqual(stat.S_IMODE(os.stat(root.path("home/rsq/.ssh/id_a")).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(root.path("home/rsq/.ssh/id_a.pub")).st_mode), 0o644)
        self.assertEqual(root.read("home/rsq/.ssh/id_b"), "another key\n")
        self.assertIn("Left", output)


class TestRerun(Enrolment):
    def test_an_enrolled_system_asks_for_nothing(self):
        root, folder = self.new_root()
        self.enrol_root(root, folder)
        machine = root.read("etc/hyprdebian/ca/machine/key.pem")
        request = self.prepare(root, folder)
        self.assertFalse(request["full"])
        self.assertTrue(all(request[type_] is None for type_ in ("machine", "server", "host", "upload")))
        self.assertEqual(root.read("etc/hyprdebian/ca/machine/key.pem"), machine)

    def test_without_new_keys_install_finishes_the_rest(self):
        # ENR-8: a system that holds every certificate of its roles, but not the rest of an
        # enrolment, as ca after hd-ca init: install puts it in place without an answer.
        root, folder = self.new_root()
        self.enrol_root(root, folder)
        machine = root.read("etc/hyprdebian/ca/machine/key.pem")
        host = root.read("etc/ssh/ssh_host_ed25519_key.pub")
        os.remove(root.path("etc/apt/sources.list.d/hyprdebian.sources"))
        os.remove(root.path("etc/hyprdebian/config.json"))
        root.commands.clear()
        _, folder = self.new_root()
        request = self.prepare(root, folder)
        self.assertTrue(all(request[type_] is None for type_ in ("machine", "server", "host", "upload")))
        self.assertTrue(root.exists("etc/hyprdebian/ca/pending/state.json"))
        self.assertFalse(os.path.exists(os.path.join(folder, "certificates.json")))
        code, output = self.run_script(root, ["install", folder])
        self.assertEqual(code, 0, output)
        self.assertIn(f"client.{DOMAIN} is enrolled.", output)
        self.assertEqual(root.read("etc/hyprdebian/ca/machine/key.pem"), machine)
        self.assertEqual(root.read("etc/ssh/ssh_host_ed25519_key.pub"), host)
        self.assertIn(f"https://repo.{DOMAIN}/", root.read("etc/apt/sources.list.d/hyprdebian.sources"))
        # The same version of hd-archive-keyring is pushed again: nothing to install, no error.
        self.assertIn("hd-archive-keyring 1 is installed already.", output)
        self.assertFalse(any(command[:2] == ["/usr/bin/dpkg", "-i"] for command in root.commands))
        config = json.loads(root.read("etc/hyprdebian/config.json"))
        self.assertEqual(config["hd-agent"]["manager_keys"], [self.manager_public])
        self.assertEqual(config["hd-network"]["domain"], DOMAIN)
        self.assertFalse(root.exists("etc/hyprdebian/ca/pending"))
        # No new host key, so sshd is not reloaded.
        self.assertNotIn(["/usr/bin/systemctl", "try-reload-or-restart", "ssh.service"], root.commands)

    def test_a_role_added_later(self):
        root, folder = self.new_root(name="repo")
        self.enrol_root(root, folder)
        machine = root.read("etc/hyprdebian/ca/machine/key.pem")
        host = root.read("etc/ssh/ssh_host_ed25519_key.pub")
        root.set_packages(["hd-base", "hd-agent", "hd-repo"])
        request = self.prepare(root, folder)
        self.assertFalse(request["full"])
        self.assertEqual(request["roles"], ["repo"])
        self.assertIsNone(request["machine"])
        self.assertIsNone(request["host"])
        self.assertIn("BEGIN CERTIFICATE REQUEST", request["server"])
        code, output = self.install(root, folder, self.sign(request))
        self.assertEqual(code, 0, output)
        self.assertTrue(root.exists("etc/hyprdebian/ca/server/certificate.pem"))
        self.assertEqual(root.read("etc/hyprdebian/ca/machine/key.pem"), machine)
        self.assertEqual(root.read("etc/ssh/ssh_host_ed25519_key.pub"), host)
        self.assertEqual({entry["type"] for entry in self.issuer.certificates(f"repo.{DOMAIN}")},
                         {"machine", "host", "server"})

    def test_replace_makes_every_key_new(self):
        root, folder = self.new_root()
        self.enrol_root(root, folder)
        host = root.read("etc/ssh/ssh_host_ed25519_key.pub")
        request = self.prepare(root, folder, "--replace")
        self.assertTrue(request["full"])
        self.assertIsNotNone(request["machine"])
        self.assertNotEqual(request["host"].split()[1], host.split()[1])
        answer = self.sign(request, replace=True)
        self.assertEqual(len(answer["cut_off"]["revoked"]), 2)
        code, output = self.install(root, folder, answer)
        self.assertEqual(code, 0, output)
        states = sorted(entry["state"] for entry in self.issuer.certificates(f"client.{DOMAIN}"))
        self.assertEqual(states, ["revoked", "revoked", "valid", "valid"])


class TestPushKeys(Enrolment):
    def test_push_keys(self):
        root, folder = self.new_root(name="ca", packages=["hd-base", "hd-agent", "hd-ca"])
        with open(os.path.join(folder, "manager_keys"), "w") as f:
            f.write(f"# the managers\n{self.manager_public}\n\nssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIA other\n")
        code, output = self.run_script(root, ["push-keys", folder])
        self.assertEqual(code, 0, output)
        config = json.loads(root.read("etc/hyprdebian/config.json"))
        keys = [self.manager_public, "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIA other"]
        self.assertEqual(config["hd-agent"]["manager_keys"], keys)
        self.assertEqual(config["hd-ca"]["manager_keys"], keys)
        self.assertNotIn("hd-dashboard", config)
        self.assertEqual(root.commands, [["/usr/bin/systemctl", "try-restart", "hd-ca.service"]])

    def test_a_wrong_key_is_refused(self):
        root, folder = self.new_root()
        with open(os.path.join(folder, "manager_keys"), "w") as f:
            f.write("ssh-rsa AAAA x\n")
        code, output = self.run_script(root, ["push-keys", folder])
        self.assertEqual(code, 1)
        self.assertIn("no Ed25519 public key", output)
        self.assertNotIn("manager_keys", root.read("etc/hyprdebian/config.json"))


class TestKeyring(Enrolment):
    """check-keyring and install-keyring on packages built with dpkg-deb."""

    def check(self, root, deb, *extra):
        return self.run_script(root, ["check-keyring", deb] + list(extra))

    def refused(self, deb, message, root=None):
        root = root or FakeRoot(tempfile.mkdtemp(dir=self.dir))
        code, output = self.check(root, deb)
        self.assertEqual(code, 1, output)
        self.assertIn(message, output)
        code, output = self.run_script(root, ["install-keyring", deb])
        self.assertEqual(code, 1, output)
        self.assertEqual(root.commands, [])
        return output

    def folder(self):
        return tempfile.mkdtemp(dir=self.dir)

    def test_a_good_package(self):
        root = FakeRoot(tempfile.mkdtemp(dir=self.dir))
        deb = keyring_deb(self.folder(), 3)
        code, output = self.check(root, deb)
        self.assertEqual(code, 0, output)
        self.assertIn("hd-archive-keyring_3_all.deb passes the checks: hd-archive-keyring 3.", output)
        self.assertIn(f"hd-archive-keyring.pgp      primary key {pgp_fingerprint('repo')}", output)
        self.assertIn("This system has no hd-archive-keyring.", output)
        code, output = self.check(root, deb, "--json")
        self.assertEqual(json.loads(output), {"version": 3, "installed": None,
                                              "keyrings": {"hd-archive-keyring.pgp": pgp_fingerprint("repo"),
                                                           "hd-dev-archive-keyring.pgp": pgp_fingerprint("repo-dev")}})
        self.assertEqual(root.commands, [])
        # Without its man page it passes too.
        self.assertEqual(self.check(root, keyring_deb(self.folder(), 3, manpage=False))[0], 0)

    def test_another_package(self):
        self.refused(keyring_deb(self.folder(), 1, package="hd-base"),
                     "is the package hd-base, not hd-archive-keyring")

    def test_a_version_that_is_no_whole_number(self):
        for version in ("1.0", "0", "2~rc1", "1-1"):
            self.refused(keyring_deb(self.folder(), version), f"has the version {version}, not a whole number")

    def test_an_extra_file(self):
        self.refused(keyring_deb(self.folder(), 1, files={"etc/apt/sources.list.d/x.list": b"deb http://x/ y main\n"}),
                     "holds /etc, and hd-archive-keyring holds only the two keyrings and its man page")
        self.refused(keyring_deb(self.folder(), 1, keyrings={"hd-archive-keyring.pgp": KEYRING}),
                     "has no hd-dev-archive-keyring.pgp")

    def test_a_maintainer_script(self):
        self.refused(keyring_deb(self.folder(), 1, scripts={"postinst": "#!/bin/sh\nexit 0\n"}),
                     "has the maintainer script postinst")

    def test_a_second_primary_key(self):
        keyrings = {"hd-archive-keyring.pgp": KEYRING + pgp_keyring("other"), "hd-dev-archive-keyring.pgp": DEV_KEYRING}
        self.refused(keyring_deb(self.folder(), 1, keyrings=keyrings), "hd-archive-keyring.pgp holds 2 primary keys")
        keyrings = {"hd-archive-keyring.pgp": KEYRING, "hd-dev-archive-keyring.pgp": b""}
        self.refused(keyring_deb(self.folder(), 1, keyrings=keyrings), "hd-dev-archive-keyring.pgp holds 0 primary keys")

    def test_a_secret_key(self):
        for tag, kind in ((5, "secret key"), (7, "secret subkey")):
            keyrings = {"hd-archive-keyring.pgp": KEYRING + pgp_key("secret", tag=tag),
                        "hd-dev-archive-keyring.pgp": DEV_KEYRING}
            self.refused(keyring_deb(self.folder(), 1, keyrings=keyrings), f"hd-archive-keyring.pgp holds a {kind}")

    def test_a_key_that_is_not_v4(self):
        for keyring in (pgp_key("repo", version=6), KEYRING + pgp_key("v5 subkey", tag=14, version=5)):
            keyrings = {"hd-archive-keyring.pgp": keyring, "hd-dev-archive-keyring.pgp": DEV_KEYRING}
            self.refused(keyring_deb(self.folder(), 1, keyrings=keyrings), "holds a key of version")

    def test_data_that_is_no_keyring(self):
        keyrings = {"hd-archive-keyring.pgp": KEYRING[:-3], "hd-dev-archive-keyring.pgp": DEV_KEYRING}
        self.refused(keyring_deb(self.folder(), 1, keyrings=keyrings), "ends in the middle of a packet")
        keyrings = {"hd-archive-keyring.pgp": b"-----BEGIN PGP PUBLIC KEY BLOCK-----\n", "hd-dev-archive-keyring.pgp": DEV_KEYRING}
        self.refused(keyring_deb(self.folder(), 1, keyrings=keyrings), "it is no OpenPGP data")
        with open(os.path.join(self.dir, "hd-archive-keyring_1_all.deb"), "w") as f:
            f.write("no package\n")
        self.refused(os.path.join(self.dir, "hd-archive-keyring_1_all.deb"), "is no package that dpkg-deb can read")

    def installed_root(self, version=2):
        root = FakeRoot(tempfile.mkdtemp(dir=self.dir))
        code, output = self.run_script(root, ["install-keyring", keyring_deb(self.folder(), version)])
        self.assertEqual(code, 0, output)
        root.commands.clear()
        return root

    def test_another_primary_key_than_the_installed_one(self):
        root = self.installed_root()
        keyrings = {"hd-archive-keyring.pgp": pgp_keyring("other"), "hd-dev-archive-keyring.pgp": DEV_KEYRING}
        self.refused(keyring_deb(self.folder(), 3, keyrings=keyrings),
                     f"the primary key {pgp_fingerprint('other')} of hd-archive-keyring.pgp in "
                     f"hd-archive-keyring_3_all.deb is not {pgp_fingerprint('repo')}", root)
        # The keyring of repo-dev in place of that of repo.
        keyrings = {"hd-archive-keyring.pgp": DEV_KEYRING, "hd-dev-archive-keyring.pgp": KEYRING}
        self.refused(keyring_deb(self.folder(), 3, keyrings=keyrings), "is not", root)

    def test_an_older_version(self):
        self.refused(keyring_deb(self.folder(), 1), "is version 1, older than the installed hd-archive-keyring 2",
                     self.installed_root())

    def test_the_same_version_installs_nothing(self):
        root = self.installed_root()
        code, output = self.run_script(root, ["install-keyring", keyring_deb(self.folder(), 2)])
        self.assertEqual(code, 0, output)
        self.assertIn("hd-archive-keyring 2 is installed already.", output)
        self.assertEqual(root.commands, [])
        code, output = self.check(root, keyring_deb(self.folder(), 2))
        self.assertIn("This system has the same version", output)

    def test_a_newer_version_with_a_new_subkey(self):
        root = self.installed_root()
        keyrings = {"hd-archive-keyring.pgp": pgp_keyring("repo", subkeys=("subkey 1", "subkey 2")),
                    "hd-dev-archive-keyring.pgp": DEV_KEYRING}
        deb = keyring_deb(self.folder(), 10, keyrings=keyrings)
        code, output = self.run_script(root, ["install-keyring", deb])
        self.assertEqual(code, 0, output)
        self.assertIn("Installed hd-archive-keyring 10 in place of 2.", output)
        self.assertEqual(root.commands, [["/usr/bin/dpkg", "-i", deb]])
        self.assertEqual(root.read_bytes("usr/share/keyrings/hd-archive-keyring.pgp"), keyrings["hd-archive-keyring.pgp"])
        self.assertEqual(root.system(enrol_system).installed_versions()["hd-archive-keyring"], "10")

    def test_the_keyrings_of_1x_go_with_install_keyring(self):
        root = FakeRoot(tempfile.mkdtemp(dir=self.dir))
        root.write("usr/share/keyrings/hyprdebian-archive-keyring.pgp", "1.x keyring\n")
        code, output = self.run_script(root, ["install-keyring", keyring_deb(self.folder(), 1)])
        self.assertEqual(code, 0, output)
        self.assertFalse(root.exists("usr/share/keyrings/hyprdebian-archive-keyring.pgp"))

    def test_old_packet_headers(self):
        # gpg writes the old format for some packets; both read the same.
        body = pgp_key("repo")[2:]
        old = bytes([0x80 | (6 << 2) | 1]) + len(body).to_bytes(2, "big") + body
        self.assertEqual(enrol_system.keyring_primary(old, "x"), pgp_fingerprint("repo"))
        long_user_id = pgp_packet(13, b"x" * 300) + pgp_packet(13, b"y" * 9000)
        self.assertEqual(enrol_system.keyring_primary(pgp_key("repo") + long_user_id, "x"), pgp_fingerprint("repo"))
        with self.assertRaisesRegex(enrol_system.EnrolError, "indeterminate length"):
            enrol_system.keyring_primary(bytes([0x80 | (6 << 2) | 3]) + body, "x")


@unittest.skipUnless(shutil.which("gpg") and shutil.which("dpkg-deb"), "needs gpg and dpkg-deb")
class TestKeyringOfTheVault(unittest.TestCase):
    """The reader of hd-enrol-system takes the package the vault builds, with the fingerprints
    that gpg gives its primary keys."""

    def test_the_package_of_a_test_vault(self):
        with tempfile.TemporaryDirectory(prefix="hd-base-keyring-") as directory:
            vault = hd_ca_vault.Vault(os.path.join(directory, "vault"))
            vault.init(DOMAIN)
            made = vault.repository_init()
            for name, (primary, _) in made.items():
                self.assertEqual(enrol_system.keyring_primary(vault.repository_keyring(name), name), primary)
            root = FakeRoot(os.path.join(directory, "root"))
            checked = enrol_system.check_keyring(root.system(enrol_system), vault.keyring_package()[1])
            self.assertEqual(checked, {"version": 1, "installed": None,
                                       "keyrings": {"hd-archive-keyring.pgp": made["repo"][0],
                                                    "hd-dev-archive-keyring.pgp": made["repo-dev"][0]}})


if __name__ == "__main__":
    unittest.main()
