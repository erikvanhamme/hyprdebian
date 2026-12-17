# Tests for hd-cert-renew, on the test estate of estate_fixture: the issuer of hd-ca on localhost
# and a system enrolled there, with a server certificate or an upload certificate for a role. The
# clock of the system is moved forward to make certificates due, while the issuer keeps the real
# one. They cover doing nothing without the anchors or without a machine certificate, the moment
# of renewal at two thirds of the lifetime, a new key for X.509 and the same key for ssh, the
# owner and mode of the new files, the reload of the service, the state for the report, an expired
# machine certificate, and a renewal the issuer refuses.

import io
import json
import os
import tempfile
import time
import unittest

import estate_fixture
from estate_fixture import DOMAIN, Estate, Reloads, estate

renew_module = estate_fixture.load_command('hd-cert-renew')
WEEK = 7 * 24 * 3600


class Renewing(Estate):

    def renewal(self, clock=None, anchors=None):
        self.reloads = Reloads()
        self.restarts = Reloads()
        self.out = io.StringIO()
        servers = {}
        if os.path.exists(self.path("client", "server")):
            servers[self.path("client", "server")] = ["nginx.service", "hd-dashboard.service"]
        return renew_module.Renewal(
            anchors or self.anchors, self.client_config, server_certificates=servers,
            host_key=self.path("client", "ssh", "ssh_host_ed25519_key"),
            upload_key=self.path("client", "upload", "id_ed25519"),
            state_file=self.path("client", "state", "state.json"), clock=clock or time.time,
            address="127.0.0.1", port=self.port, reload=self.reloads, restart=self.restarts, out=self.out)

    def run_at(self, offset):
        """One run with the clock of the system offset seconds ahead. Returns the exit code."""
        return self.renewal(lambda: time.time() + offset).run()

    def machine(self):
        return estate.x509_info(self.read("client", "ca", "machine", "certificate.pem").decode())

    def host(self):
        return estate.ssh_certificate_info(
            self.read("client", "ssh", "ssh_host_ed25519_key-cert.pub").decode().strip())

    def state(self):
        with open(self.path("client", "state", "state.json")) as f:
            return json.load(f)["certificates"]

    def issued(self):
        return len(self.issuer.certificates())


class TestWithoutEstate(Renewing):

    def test_without_anchors(self):
        empty = tempfile.mkdtemp(dir=self.dir)
        renewal = self.renewal(anchors=estate.Anchors(empty))
        self.assertEqual(renewal.run(), 0)
        self.assertIn("not in an estate", self.out.getvalue())
        self.assertFalse(os.path.exists(self.path("client", "state")))

    def test_without_a_machine_certificate(self):
        os.remove(self.path("client", "ca", "machine", "certificate.pem"))
        issued = self.issued()
        self.assertEqual(self.run_at(10 * WEEK), 0)
        self.assertIn("not enrolled yet", self.out.getvalue())
        self.assertEqual(self.issued(), issued)


class TestMoment(Renewing):

    def test_two_thirds(self):
        self.assertEqual(renew_module.renew_at(0, 12 * WEEK), 8 * WEEK)
        self.assertEqual(renew_module.renew_at(1000, 1000 + 3 * 3600), 1000 + 2 * 3600)

    def test_not_due(self):
        machine = self.machine()
        moment = renew_module.renew_at(machine["not_before"], machine["not_after"])
        issued = self.issued()
        renewal = self.renewal(lambda: moment - 1)
        self.assertEqual(renewal.run(), 0)
        self.assertEqual(self.issued(), issued)
        self.assertEqual(self.machine()["serial"], machine["serial"])
        self.assertIn("is due on", self.out.getvalue())
        entry = self.state()[self.path("client", "ca", "machine", "certificate.pem")]
        self.assertEqual(entry, {"type": "machine", "serial": machine["serial"],
                                 "not_after": machine["not_after"], "renew_at": moment})
        self.assertEqual(self.reloads.units, [])

    def test_due_at_the_moment(self):
        machine = self.machine()
        moment = renew_module.renew_at(machine["not_before"], machine["not_after"])
        # The host certificate was signed a moment later, so it is due a moment later too.
        host = self.host()
        self.assertEqual(self.renewal(lambda: moment).run(), 0, self.out.getvalue())
        self.assertNotEqual(self.machine()["serial"], machine["serial"])
        if renew_module.renew_at(host["not_before"], host["not_after"]) > moment:
            self.assertEqual(self.host()["serial"], host["serial"])


class TestRenewal(Renewing):

    def test_machine_and_host(self):
        machine, host = self.machine(), self.host()
        old_key = self.read("client", "ca", "machine", "key.pem")
        host_public = self.read("client", "ssh", "ssh_host_ed25519_key.pub")
        self.assertEqual(self.run_at(9 * WEEK), 0, self.out.getvalue())
        # The machine certificate with a new key, which the estate root verifies.
        new_machine = self.machine()
        self.assertNotEqual(new_machine["serial"], machine["serial"])
        self.assertEqual(new_machine["subject"], f"CN=client.{DOMAIN}")
        self.assertNotEqual(self.read("client", "ca", "machine", "key.pem"), old_key)
        for name in ("key.pem", "certificate.pem"):
            self.assertEqual(os.stat(self.path("client", "ca", "machine", name)).st_mode & 0o777, 0o600)
        key_public = estate.openssl(["pkey", "-pubout"], input=self.read("client", "ca", "machine", "key.pem"))
        self.assertEqual(estate.openssl(["x509", "-noout", "-pubkey"],
                                        input=self.read("client", "ca", "machine", "certificate.pem")), key_public)
        # The host certificate for the same key, by the issuer, signed with the new machine
        # certificate, as the machine certificate is renewed first.
        new_host = self.host()
        self.assertNotEqual(new_host["serial"], host["serial"])
        self.assertEqual(new_host["public_key"], estate.ssh_key_line(host_public.decode()))
        self.assertEqual(new_host["principals"], host["principals"])
        self.assertEqual(self.read("client", "ssh", "ssh_host_ed25519_key.pub"), host_public)
        entries = {entry["serial"]: entry for entry in self.issuer.certificates()}
        self.assertEqual(entries[new_host["serial"]]["authorised_by"], f"machine:{new_machine['serial']}")
        self.assertEqual(entries[new_machine["serial"]]["authorised_by"], f"machine:{machine['serial']}")
        self.assertEqual(self.reloads.units, ["ssh.service"])
        # The state: the new certificates and the result of their renewal.
        state = self.state()
        machine_entry = state[self.path("client", "ca", "machine", "certificate.pem")]
        self.assertEqual(machine_entry["serial"], new_machine["serial"])
        self.assertEqual(machine_entry["last_renewal"]["result"], "renewed")
        host_entry = state[self.path("client", "ssh", "ssh_host_ed25519_key-cert.pub")]
        self.assertEqual((host_entry["type"], host_entry["serial"], host_entry["fingerprint"]),
                         ("host", new_host["serial"], new_host["fingerprint"]))
        # Renewed by the issuer now, on its clock: nothing is due at the next run on the same
        # clock, and the last renewal stays in the state.
        issued = self.issued()
        self.assertEqual(self.run_at(0), 0)
        self.assertEqual(self.issued(), issued)
        self.assertEqual(self.state()[self.path("client", "ca", "machine", "certificate.pem")]
                         ["last_renewal"]["result"], "renewed")

    def test_expired_machine_certificate(self):
        machine = self.machine()
        issued = self.issued()
        self.assertEqual(self.run_at(13 * WEEK), 1)
        self.assertIn(f"The machine certificate {machine['serial']} expired", self.out.getvalue())
        self.assertIn("enrolled again", self.out.getvalue())
        self.assertEqual(self.issued(), issued)
        self.assertEqual(self.machine()["serial"], machine["serial"])

    def test_refused_after_a_cut_off(self):
        machine, host = self.machine(), self.host()
        old_key = self.read("client", "ca", "machine", "key.pem")
        self.cut_off()
        self.assertEqual(self.run_at(9 * WEEK), 1)
        self.assertIn("failed: the issuer refused (403)", self.out.getvalue())
        self.assertEqual(self.machine()["serial"], machine["serial"])
        self.assertEqual(self.host()["serial"], host["serial"])
        self.assertEqual(self.read("client", "ca", "machine", "key.pem"), old_key)
        state = self.state()
        for path in (self.path("client", "ca", "machine", "certificate.pem"),
                     self.path("client", "ssh", "ssh_host_ed25519_key-cert.pub")):
            self.assertEqual(state[path]["last_renewal"]["result"], "failed")
            self.assertIn("revoked", state[path]["last_renewal"]["error"])
        self.assertEqual(self.reloads.units, [])
        # The status shows it.
        out = io.StringIO()
        renew_module.Renewal(self.anchors, state_file=self.path("client", "state", "state.json"),
                             out=out).status()
        self.assertRegex(out.getvalue(), r"machine: .*last renewal .*: failed \(the issuer refused")

    def test_a_new_certificate_drops_the_failure_of_the_old(self):
        """After a cut-off and an enrolment with --replace, the new certificates do not carry the
        failed renewal of the revoked ones."""
        self.cut_off()
        self.assertEqual(self.run_at(9 * WEEK), 1)
        path = self.path("client", "ca", "machine", "certificate.pem")
        state_file = self.path("client", "state", "state.json")
        with open(state_file) as f:
            data = json.load(f)
        # The serial of the certificate before: the file now holds another one.
        data["certificates"][path]["serial"] = "0" * 40
        with open(state_file, "w") as f:
            json.dump(data, f)
        self.assertEqual(self.run_at(0), 0, self.out.getvalue())
        state = self.state()
        self.assertEqual(state[path]["serial"], self.machine()["serial"])
        self.assertNotIn("last_renewal", state[path])
        # The host certificate is the same as before: its failure stays.
        host = self.path("client", "ssh", "ssh_host_ed25519_key-cert.pub")
        self.assertEqual(state[host]["last_renewal"]["result"], "failed")

    def test_unreachable(self):
        self.server.shutdown()
        self.server.server_close()
        machine = self.machine()
        self.assertEqual(self.run_at(9 * WEEK), 1)
        self.assertIn("failed", self.out.getvalue())
        self.assertEqual(self.machine()["serial"], machine["serial"])


class TestServer(Renewing):
    roles = ["dash"]

    def test_server_with_a_new_key(self):
        path = self.path("client", "server", "certificate.pem")
        server = estate.x509_info(self.read("client", "server", "certificate.pem").decode())
        old_key = self.read("client", "server", "key.pem")
        self.assertEqual(self.run_at(9 * WEEK), 0, self.out.getvalue())
        new = estate.x509_info(self.read("client", "server", "certificate.pem").decode())
        self.assertNotEqual(new["serial"], server["serial"])
        self.assertEqual(new["subject"], f"CN=client.{DOMAIN}")
        self.assertNotEqual(self.read("client", "server", "key.pem"), old_key)
        # The owner and mode of the old files: only the service reads the key.
        for name in ("key.pem", "certificate.pem"):
            self.assertEqual(os.stat(self.path("client", "server", name)).st_mode & 0o777, 0o640)
        # nginx reloads; the dashboard restarts, as systemd hands it the key at its start alone.
        self.assertEqual(self.reloads.units, ["nginx.service", "ssh.service"])
        self.assertEqual(self.restarts.units, ["hd-dashboard.service"])
        self.assertIn("Restarted hd-dashboard.service.", self.out.getvalue())
        self.assertEqual(self.state()[path]["last_renewal"]["result"], "renewed")


class TestUpload(Renewing):
    roles = ["buildserver"]

    def test_upload_for_the_same_key(self):
        path = self.path("client", "upload", "id_ed25519-cert.pub")
        with open(path) as f:
            old = estate.ssh_certificate_info(f.read().strip())
        self.assertEqual(self.run_at(9 * WEEK), 0, self.out.getvalue())
        with open(path) as f:
            new = estate.ssh_certificate_info(f.read().strip())
        self.assertNotEqual(new["serial"], old["serial"])
        self.assertEqual((new["kind"], new["key_id"], new["principals"], new["public_key"]),
                         ("user", "hd-buildserver@client", ["hd-repo-upload"], old["public_key"]))
        self.assertEqual(self.state()[path]["type"], "upload")


if __name__ == '__main__':
    unittest.main()
