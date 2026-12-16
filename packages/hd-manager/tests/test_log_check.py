# Tests for the cross-check of the issuance log of hd-manager (AUD-3): against the real issuer of
# packages/hd-ca/lib on a free port of localhost, as test_enrol.py runs it, with dash and web
# enrolled there, and the real hd-dashboard of this repository with the server certificate of dash,
# whose database took the log, or another one. A matching log, a broken chain at ca, a dashboard
# that found the log broken, has not checked it, is ahead of the log, has another hash, is behind
# by entries it should have seen or after a stale check, or cannot be reached; the warnings of all
# for a host left out of /api/hosts and one shown without a certificate; no dashboard to compare
# with before dash is enrolled; and the commands: a failed check stops schedule and enrol-key
# before anything is signed, and only warns for cut-off.

import contextlib
import io
import json
import os
import sys
import threading
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_enrol import Manager, load, manager, PACKAGES_DIR  # noqa: E402
from test_revoke import free_port  # noqa: E402
from estate_fixture import DOMAIN, new_key  # noqa: E402

dash = load('hd_dashboard', os.path.join(PACKAGES_DIR, 'hd-dashboard', 'hd-dashboard'))
issuance = manager.issuance

DASHBOARD_CONFIG = {"listen": "127.0.0.1", "port": 443, "stale_minutes": 45, "offline_days": 14,
                    "history_days": 30, "hardening_exceptions": {}, "manager_keys": []}


def run(function, *arguments, **keywords):
    """Runs a function of hd-manager; returns its result or its Failure, and what it printed."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            result = function(*arguments, **keywords)
        except manager.Failure as error:
            result = error
    return result, out.getvalue()


def lines(data, count):
    """The first count entries of a log, as its data."""
    return b"".join(line + b"\n" for line in data.split(b"\n")[:count])


class LogCheck(Manager):
    """The issuer with dash, enrolled with its server certificate, and web, and the dashboard of
    dash serving on a free port of localhost from a database of its own."""

    def enrol(self):
        pass

    def enrol_system(self, host, roles=()):
        """Enrols a system by a manager request; returns the answer and the server key, if any."""
        _, machine_csr = new_key()
        _, host_public = self.ssh_key(f"{host}_host_key")
        server_key, server_csr = new_key() if "dash" in roles else (None, None)
        answer = self.ask("enrol", {"name": f"{host}.{DOMAIN}", "roles": list(roles), "replace": False,
                                    "machine": machine_csr, "server": server_csr, "host": host_public,
                                    "upload": None})
        return answer, server_key

    def setUp(self):
        super().setUp()
        self.now = int(time.time())
        self.database = self.path("dashboard.db")
        dash.connect(self.database).close()

    def start_dashboard(self):
        answer, server_key = self.enrol_system("dash", ["dash"])
        files = dash.TlsFiles(self.write("dash-key.pem", server_key, 0o600),
                              self.write("dash-certificate.pem", answer["server"]),
                              self.path("ca-anchors", "estate-root.pem"), self.path("ca-anchors", "crl.pem"))
        dash.Handler.config = dict(DASHBOARD_CONFIG, manager_keys=[self.manager_public])
        dash.Handler.database_path = self.database
        patcher = unittest.mock.patch.object(dash.Handler, "log_message", lambda handler, format, *args: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        server = dash.Server(("127.0.0.1", 0), dash.Handler, 10, 30, 64, files, DOMAIN)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.dashboard_port = server.server_port

    def target(self, port=None):
        target = manager.dashboard(self.settings, DOMAIN)
        target.address, target.port = "127.0.0.1", port or self.dashboard_port
        return target

    def log_data(self):
        return self.read("state", "log")

    def take(self, data=None, checked=None):
        """The dashboard takes a log, the one of ca unless given, as checked at a time."""
        db = dash.connect(self.database)
        try:
            return dash.take_log(db, self.log_data() if data is None else data,
                                 self.now if checked is None else checked)
        finally:
            db.close()

    def reports(self, *hosts):
        """Reports of hd-agent from hosts, as if each sent one with its machine certificate."""
        db = dash.connect(self.database)
        try:
            for host in hosts:
                name = f"{host}.{DOMAIN}"
                peer = {"subject": ((("commonName", name),),), "subjectAltName": (("DNS", name),),
                        "serialNumber": "1A"}
                body = json.dumps({"format": 3, "host": host, "jobs": [],
                                   "hyprdebian": {"version": "2.15", "suite": "unstable"}}).encode()
                dash.accept_report(db, body, peer, DOMAIN, "127.0.0.1", self.now, 30)
        finally:
            db.close()

    def check(self, port=None, **keywords):
        return run(manager.check_log, self.issuer_client(), self.target(port), DOMAIN, now=self.now, **keywords)


class TestCrossCheck(LogCheck):
    def setUp(self):
        super().setUp()
        self.start_dashboard()
        self.enrol_system("web")

    def assert_fails(self, message, **keywords):
        result, out = self.check(**keywords)
        self.assertIsInstance(result, manager.Failure, out)
        self.assertIn("The cross-check of the issuance log failed.", str(result))
        self.assertIn(message, str(result))
        self.assertTrue(str(result).endswith("Nothing was signed."))
        return str(result)

    def test_a_matching_log(self):
        self.take()
        chain, out = self.check()
        self.assertNotIsInstance(chain, manager.Failure, out)
        self.assertEqual(out, "")
        self.assertEqual(chain.last_hash, issuance.verify(self.log_data()).last_hash)

    def test_a_broken_chain_at_ca(self):
        self.take()
        data = self.log_data().split(b"\n")
        entry = json.loads(data[1])
        entry["name"] = f"evil.{DOMAIN}"
        data[1] = issuance.canonical(entry)
        self.write(os.path.join("state", "log"), b"\n".join(data))
        result, _ = self.check()
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("The issuance log of the issuer is broken: entry 3 does not hold the hash", str(result))

    def test_a_broken_chain_at_ca_stops_a_cut_off_too(self):
        data = self.log_data().split(b"\n")
        del data[2]
        self.write(os.path.join("state", "log"), b"\n".join(data))
        result, _ = self.check(strict=False)
        self.assertIsInstance(result, manager.Failure)
        self.assertIn("The issuance log of the issuer is broken", str(result))

    def test_a_dashboard_that_found_the_log_broken(self):
        self.take()
        self.take(b"not a log\n", self.now + 60)
        self.assert_fails("The dashboard holds the issuance log as broken since ")

    def test_a_dashboard_that_has_not_checked_the_log(self):
        self.assert_fails("The dashboard has not checked the issuance log yet.")

    def test_a_dashboard_ahead_of_the_log(self):
        # The dashboard saw an entry that ca no longer serves: entries removed at the end.
        chain = issuance.verify(self.log_data())
        _, line = issuance.append_entry(chain, self.now, "revoke", {"type": "host", "key": "SHA256:x"})
        self.take(self.log_data() + line + b"\n")
        self.assert_fails(f"The dashboard has seen {len(chain) + 1} entries of the issuance log, but ca serves "
                          f"{len(chain)}: entries at the end were removed")

    def test_a_dashboard_with_another_history(self):
        data = self.log_data()
        chain = issuance.verify(data)
        count = len(chain)
        _, line = issuance.append_entry(issuance.verify(lines(data, count - 1)), self.now, "revoke",
                                        {"type": "host", "key": "SHA256:x"})
        self.take(lines(data, count - 1) + line + b"\n")
        self.assert_fails(f"Entry {count} of the issuance log has the hash {issuance.entry_hash(line)} at the "
                          f"dashboard, but {chain.last_hash} at ca: one of them was given another history.")

    def test_a_dashboard_behind_by_new_entries(self):
        # It checked before web was enrolled; the entries since are newer than its check.
        data = self.log_data()
        count = len(issuance.verify(data))
        self.take(lines(data, count - 3), self.now - 60)
        chain, out = self.check()
        self.assertNotIsInstance(chain, manager.Failure, out)
        self.assertEqual(out, "")

    def test_a_dashboard_behind_by_entries_it_should_have_seen(self):
        # Its check is two minutes after the last entry was written, but it has not got it.
        data = self.log_data()
        chain = issuance.verify(data)
        self.take(lines(data, len(chain) - 1), chain.entries[-1]["time"] + 120)
        self.assert_fails(f"has {len(chain) - 1} of its {len(chain)} entries, but entry {len(chain)}, written at ")
        self.assert_fails("was in it then: the dashboard was given another log.")

    def test_a_dashboard_behind_after_a_stale_check(self):
        data = self.log_data()
        chain = issuance.verify(data)
        self.take(lines(data, len(chain) - 1), self.now - 60)
        self.now += 2 * 3600
        self.assert_fails(f"The dashboard last checked the issuance log at {manager.show_time(self.now - 2 * 3600 - 60)} "
                          f"and has {len(chain) - 1} of its {len(chain)} entries.")
        # Not behind, a stale check agrees: the log did not change since.
        self.take()
        result, out = self.check()
        self.assertNotIsInstance(result, manager.Failure, out)

    def test_an_unreachable_dashboard(self):
        self.take()
        self.assert_fails(f"Unable to reach the dashboard at https://dash.{DOMAIN}/", port=free_port())

    def test_not_strict_is_a_warning(self):
        chain, out = self.check(strict=False)
        self.assertNotIsInstance(chain, manager.Failure)
        self.assertEqual(out, "Warning: the cross-check of the issuance log failed. The dashboard has not checked "
                              "the issuance log yet.\n")

    def test_the_enrolment_of_dash_compares_nothing(self):
        chain, out = self.check(skip_dashboard=True, port=free_port())
        self.assertNotIsInstance(chain, manager.Failure, out)
        self.assertEqual(out, "")

    def test_all_warns_of_a_host_missing_from_the_dashboard(self):
        self.take()
        self.reports("ca", "dash", "old")
        chain, out = self.check(all_hosts=True)
        self.assertNotIsInstance(chain, manager.Failure, out)
        self.assertEqual(out, "Warning: The issuance log has a valid machine certificate of web, which the dashboard "
                              "leaves out of its hosts.\n"
                              "Warning: The dashboard shows old, without a valid machine certificate in the issuance "
                              "log.\n")
        # Without all, or with every host shown, nothing is said.
        self.assertEqual(self.check()[1], "")
        self.reports("web")
        db = dash.connect(self.database)
        with db:
            db.execute("DELETE FROM hosts WHERE name = 'old'")
        db.close()
        self.assertEqual(self.check(all_hosts=True)[1], "")

    def test_a_host_cut_off_is_no_longer_expected(self):
        self.take()
        self.reports("ca", "dash")
        self.ask("cut-off", {"name": f"web.{DOMAIN}"})
        self.take()
        chain, out = self.check(all_hosts=True)
        self.assertNotIsInstance(chain, manager.Failure, out)
        self.assertEqual(out, "")


class TestWithoutDashboard(LogCheck):
    def test_no_dashboard_enrolled(self):
        self.enrol_system("web")
        chain, out = self.check(port=free_port())
        self.assertNotIsInstance(chain, manager.Failure, out)
        self.assertEqual(out, f"Note: the issuance log holds no valid server certificate of dash.{DOMAIN}, so there "
                              "is no dashboard to compare it with.\n")

    def test_dash_cut_off(self):
        self.start_dashboard()
        self.ask("cut-off", {"name": f"dash.{DOMAIN}"})
        self.assertIn("no valid server certificate", self.check()[1])


class TestCommands(LogCheck):
    """main, with a dashboard that has not checked the log: the commands that sign stop before
    signing, a cut-off goes on with a warning."""

    def setUp(self):
        super().setUp()
        self.start_dashboard()
        self.enrol_system("web")
        self.home = self.path("home")
        os.makedirs(os.path.join(self.home, ".config", "hyprdebian"))
        with open(os.path.join(self.home, ".config", "hyprdebian", "config.json"), "w") as f:
            json.dump({"hd-manager": self.settings}, f)
        target = self.target()
        for patcher in [unittest.mock.patch.dict(os.environ, {"HOME": self.home}),
                        unittest.mock.patch.object(manager, "estate_domain", lambda: DOMAIN),
                        unittest.mock.patch.object(manager, "Issuer", self.issuer_at_localhost),
                        unittest.mock.patch.object(manager, "dashboard", lambda settings, domain=None: target)]:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.signed = []
        sign_all = manager.job.sign_all

        def sign(jobs, key):
            self.signed.append(jobs)
            return sign_all(jobs, key)
        patcher = unittest.mock.patch.object(manager.job, "sign_all", sign)
        patcher.start()
        self.addCleanup(patcher.stop)

    def issuer_at_localhost(self, settings, domain):
        return ISSUER(settings, domain, "127.0.0.1", self.port)

    def main(self, *args):
        """Runs hd-manager with the arguments, saying yes to every question."""
        with unittest.mock.patch.object(sys, "argv", ["hd-manager"] + list(args)), \
                unittest.mock.patch.object(manager, "confirm", lambda ask, question: True):
            return run(manager.main)

    def test_schedule_stops_before_signing(self):
        self.reports("web")
        status, out = self.main("schedule", "upgrade", "web")
        self.assertEqual(status, 1)
        self.assertIn("Error: The cross-check of the issuance log failed. The dashboard has not checked the issuance "
                      "log yet. Nothing was signed.", out)
        self.assertEqual(self.signed, [])

    def test_schedule_all_warns_and_schedules(self):
        self.take()
        self.reports("dash", "web")
        status, out = self.main("schedule", "upgrade", "all")
        self.assertEqual(status, 0, out)
        self.assertIn("Warning: The issuance log has a valid machine certificate of ca, which the dashboard leaves "
                      "out of its hosts.", out)
        self.assertEqual([[value["host"] for value in jobs] for jobs in self.signed], [["dash", "web"]])

    def test_enrol_key_stops_before_signing(self):
        self.ssh_key("owner")
        before = len(self.issuer.chain())
        status, out = self.main("enrol-key", self.path("owner.pub"), "rsq@key1")
        self.assertEqual(status, 1)
        self.assertIn("The dashboard has not checked the issuance log yet.", out)
        self.assertEqual(len(self.issuer.chain()), before)

    def test_cut_off_goes_on_with_a_warning(self):
        status, out = self.main("cut-off", "web")
        self.assertEqual(status, 0, out)
        self.assertIn("Warning: the cross-check of the issuance log failed. The dashboard has not checked the "
                      "issuance log yet.", out)
        self.assertIn(f"Cut off web.{DOMAIN}", out)

    def test_cut_off_without_ca(self):
        self.port = free_port()
        status, out = self.main("cut-off", "web")
        self.assertEqual(status, 1)
        self.assertIn("A cut-off needs the issuer, and ca cannot be reached: restore ca first", out)


ISSUER = manager.Issuer


if __name__ == '__main__':
    unittest.main()
