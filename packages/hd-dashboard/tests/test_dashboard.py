# Tests for hd-dashboard, the hyprdebian dashboard: accepting reports, judging hosts, relaying jobs,
# the pages and the settings, and the server: TLS with the machine certificates of a test estate
# (pki_fixture of hd-base), the checks of a report, the handshake inside the deadline and a new
# CRL file. The jobs are signed with test keys made in a temporary directory.

import importlib.machinery
import importlib.util
import contextlib
import gc
import http.client
import http.server
import io
import json
import os
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock

PACKAGES_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
# The modules of this repository, also when hd-base is installed.
sys.path.insert(0, os.path.join(PACKAGES_DIR, 'hd-base', 'lib'))
sys.path.insert(0, os.path.join(PACKAGES_DIR, 'hd-base', 'tests'))
import pki_fixture  # noqa: E402
HD_DASHBOARD = os.path.join(PACKAGES_DIR, 'hd-dashboard', 'hd-dashboard')

NOW = 1_800_000_000
DOMAIN = pki_fixture.DOMAIN
SERIAL = "1a2b"


def load_hd_dashboard():
    # hd-dashboard has no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader('hd_dashboard', HD_DASHBOARD)
    spec = importlib.util.spec_from_loader('hd_dashboard', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


dash = load_hd_dashboard()
job = dash.job

DEFAULTS = {"listen": "0.0.0.0", "port": 443, "stale_minutes": 45, "offline_days": 14, "history_days": 30,
            "read_seconds": 10, "connection_seconds": 30, "max_connections": 64, "hardening_exceptions": {},
            "manager_keys": []}

KEYS = tempfile.TemporaryDirectory()


def make_key(name):
    """Makes an Ed25519 key without a passphrase. Returns the path of the private key and the
    public key."""
    path = os.path.join(KEYS.name, name)
    subprocess.run([job.SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", path], check=True)
    with open(path + ".pub") as f:
        return path, f.read().strip()


MANAGER, MANAGER_KEY = make_key("manager")
OTHER, OTHER_KEY = make_key("other")


def signed(sequence, host="box", key=MANAGER, not_before=NOW, expires=NOW + 86400, command="upgrade"):
    return job.sign({"sequence": sequence, "host": host, "command": command, "not_before": not_before,
                     "expires": expires}, key)


def healthy(host="box", version="1.3"):
    """A report of a host without issues."""
    return {
        "format": 1,
        "host": host,
        "fqdn": host + ".example.net",
        "hyprdebian": {"version": version, "suite": "unstable"},
        "os": {"debian": "forky/sid", "kernel": "7.2.10", "kernel_newest": "7.2.10", "boot_time": NOW - 3600,
               "secure_boot": "on"},
        "load": [0.5, 0.4, 0.3],
        "cpus": 4,
        "memory": {"total": 1000, "used": 250},
        "pools": [{"name": "rpool", "health": "ONLINE", "size": 1000, "capacity": 30,
                   "scrub": {"repaired": 0, "errors": 0, "time": NOW - 86400}}],
        "arrays": [],
        "units": {"state": "running", "failed": []},
        "updates": {"upgradable": 0, "lists_time": NOW, "last_upgrade": NOW - 86400,
                    "reboot_required": False},
        "snapshot": {"name": "hd-up-2026-10-01_100000", "time": NOW - 86400},
        "timers": [{"unit": "backup-vms.timer", "service": "backup-vms.service", "last": NOW - 3600,
                    "next": NOW + 3600, "result": "success"}],
        "hardening": {"ssh": "on", "sysctl": "on", "modules": "on", "zfs": "on", "ufw": "on"},
    }


def peer(host="box", serial=SERIAL, name=None):
    """A client certificate as getpeercert() gives it, for host in the estate domain."""
    name = name or f"{host}.{DOMAIN}"
    return {"subject": ((("commonName", name),),), "subjectAltName": (("DNS", name),),
            "serialNumber": serial.upper()}


def post(db, report, serial=SERIAL, now=NOW):
    """Accepts a report, with the machine certificate of its host."""
    return dash.accept_report(db, json.dumps(report).encode(), peer(report["host"], serial), DOMAIN,
                              "10.0.0.2", now, 30)


def agent_report(host="box", jobs=()):
    """A report of hd-agent, of format 2, with the states of its jobs."""
    report = healthy(host)
    report.update(format=2, jobs=list(jobs))
    return report


def send_jobs(db, *jobs, keys=None, now=NOW):
    return dash.accept_jobs(db, json.dumps(list(jobs)).encode(), [MANAGER_KEY] if keys is None else keys, now)


def states(db):
    return {row["sequence"]: row["state"] for row in db.execute("SELECT sequence, state FROM jobs")}


class TestAccept(unittest.TestCase):
    def setUp(self):
        self.db = dash.connect(":memory:")

    def test_first_report_registers_the_host(self):
        self.assertEqual(post(self.db, healthy()), {"jobs": [], "open": []})

        row = self.db.execute("SELECT * FROM hosts").fetchone()
        self.assertEqual((row["name"], row["address"], row["last_seen"], row["serial"]),
                         ("box", "10.0.0.2", NOW, SERIAL))

    def test_the_serial_of_each_report_is_recorded(self):
        post(self.db, healthy())
        # A renewed machine certificate, as hd-cert-renew makes one at 8 weeks.
        post(self.db, healthy(), serial="00ff", now=NOW + 900)

        self.assertEqual(self.db.execute("SELECT serial FROM hosts").fetchone()[0], "ff")
        self.assertEqual([row[0] for row in self.db.execute("SELECT serial FROM history ORDER BY time")],
                         [SERIAL, "ff"])
        self.assertEqual(dash.load_hosts(self.db, NOW, 45, 14)[0]["serial"], "ff")

    def test_a_report_for_another_host_is_refused(self):
        post(self.db, healthy())
        with self.assertRaises(dash.Refused) as refused:
            dash.accept_report(self.db, json.dumps(healthy("box")).encode(), peer("other"), DOMAIN, "10.0.0.2",
                               NOW + 900, 30)

        self.assertEqual(refused.exception.status, 403)
        self.assertIn("the report is for box, the machine certificate for other", str(refused.exception))
        self.assertEqual(self.db.execute("SELECT last_seen FROM hosts").fetchone()[0], NOW)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM hosts").fetchone()[0], 1)

    def test_the_client_certificate_must_name_a_system_of_the_domain(self):
        cases = [
            (None, "needs the machine certificate"),
            ({}, "needs the machine certificate"),
            (peer(name="box.example.net"), "is for box.example.net, not for a system of hdtest.internal"),
            (peer(name=DOMAIN), "not for a system of hdtest.internal"),
            (peer(name=f"a.box.{DOMAIN}"), "not for a system of hdtest.internal"),
            (peer(name=f"box.{DOMAIN}.evil"), "not for a system of hdtest.internal"),
            (dict(peer(), subjectAltName=(("DNS", f"box.{DOMAIN}"), ("DNS", f"web.{DOMAIN}"))),
             "does not name one system"),
            (dict(peer(), subject=((("commonName", f"web.{DOMAIN}"),),)), "does not name one system"),
            (dict(peer(), serialNumber="xyz"), "has no serial"),
        ]
        for certificate, message in cases:
            with self.subTest(certificate=certificate):
                with self.assertRaises(dash.Refused) as refused:
                    dash.accept_report(self.db, json.dumps(healthy()).encode(), certificate, DOMAIN, "10.0.0.2",
                                       NOW, 30)
                self.assertEqual(refused.exception.status, 403)
                self.assertIn(message, str(refused.exception))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM hosts").fetchone()[0], 0)

    def test_the_identity_of_a_certificate(self):
        self.assertEqual(dash.report_identity(peer("web", "0A"), DOMAIN), ("web", "a"))
        # The common name alone, without a subjectAltName.
        self.assertEqual(dash.report_identity({"subject": ((("commonName", f"web.{DOMAIN}"),),),
                                               "serialNumber": "01"}, DOMAIN), ("web", "1"))

    def test_malformed_reports_are_refused(self):
        cases = [
            b'not json',
            b'[1, 2]',
            b'{"format": 1, "host": "../etc"}',
            b'{"format": 99, "host": "box"}',
            b'{"format": 2, "host": "box"}',
            b'{"format": 2, "host": "box", "jobs": [{"sequence": 1}]}',
            b'{"format": 2, "host": "box", "jobs": [{"sequence": 1, "state": "ok", "ended": "x"}]}',
            b'{"format": 2, "host": "box", "jobs": [{"sequence": 9223372036854775808, "state": "ok"}]}',
        ]

        for body in cases:
            with self.subTest(body=body):
                with self.assertRaises(dash.Refused) as refused:
                    dash.accept_report(self.db, body, peer(), DOMAIN, "10.0.0.2", NOW, 30)
                self.assertEqual(refused.exception.status, 400)

    def test_a_database_with_tokens_loses_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "dashboard.db")
            old = sqlite3.connect(path)
            old.executescript("""
                CREATE TABLE hosts (name TEXT PRIMARY KEY, token TEXT NOT NULL, first_seen INTEGER NOT NULL,
                                    last_seen INTEGER NOT NULL, address TEXT NOT NULL, report TEXT NOT NULL);
                CREATE TABLE history (host TEXT NOT NULL, time INTEGER NOT NULL, load REAL, memory REAL, pool REAL);
                INSERT INTO hosts VALUES ('box', 'abc', 1, 2, '10.0.0.2', '{"format": 2, "host": "box"}');
                INSERT INTO history VALUES ('box', 2, 0.1, 10, 20);
            """)
            old.commit()
            old.close()

            db = dash.connect(path)
            self.assertEqual([row[1] for row in db.execute("PRAGMA table_info(hosts)")],
                             ["name", "first_seen", "last_seen", "address", "report", "serial", "pin", "pinned"])
            self.assertEqual(db.execute("SELECT name, serial FROM hosts").fetchone()[:], ("box", None))
            post(db, healthy())
            self.assertEqual(db.execute("SELECT serial FROM hosts").fetchone()[0], SERIAL)
            db.close()

    def test_reports_with_numbers_outside_json_are_refused(self):
        for body in [b'{"format": 1, "host": "box", "load": [NaN]}', b'{"format": 1, "host": "box", "cpus": Infinity}',
                     b'{"format": 1, "host": "box", "cpus": -Infinity}', b'{"format": 1, "host": "box", "cpus": 1e400}']:
            with self.subTest(body=body):
                with self.assertRaises(dash.Refused) as refused:
                    dash.accept_report(self.db, body, peer(), DOMAIN, "10.0.0.2", NOW, 30)
                self.assertEqual(refused.exception.status, 400)

    def test_deeply_nested_reports_are_refused(self):
        for levels in [dash.MAX_DEPTH, 100000]:
            body = b'{"format": 1, "host": "box", "x": ' + b"[" * levels + b"]" * levels + b"}"
            with self.subTest(levels=levels):
                with self.assertRaises(dash.Refused) as refused:
                    dash.accept_report(self.db, body, peer(), DOMAIN, "10.0.0.2", NOW, 30)
                self.assertEqual(refused.exception.status, 400)

        report = agent_report()
        report["x"] = [[[[[[[[[[[[[[["deep"]]]]]]]]]]]]]]]
        post(self.db, report)

    def test_history_keeps_the_metrics_and_drops_old_rows(self):
        post(self.db, healthy(), now=NOW - 40 * 86400)
        post(self.db, healthy())

        rows = self.db.execute("SELECT time, load, memory, pool FROM history").fetchall()
        self.assertEqual([tuple(row) for row in rows], [(NOW, 0.125, 25.0, 30)])

    def test_metrics_of_a_sparse_report(self):
        self.assertEqual(dash.metrics({"load": "x", "memory": {"total": 0}, "pools": [{}]}), (None, None, None))
        self.assertEqual(dash.metrics({"load": [1e20], "cpus": 0.5, "memory": {"total": 1e-300, "used": 1e18},
                                       "pools": [1, {"capacity": "x"}]}), (None, None, None))
        self.assertEqual(dash.metrics({"load": [2.0], "cpus": True, "pools": [{"capacity": 40}, None]}), (2.0, None, 40))


def paths(value, path=()):
    """Every path to a field of a report, with a list followed into its first item."""
    yield path
    if isinstance(value, dict):
        for key, child in value.items():
            yield from paths(child, path + (key,))
    elif isinstance(value, list) and value:
        yield from paths(value[0], path + (0,))


def replaced(report, path, value):
    report = json.loads(json.dumps(report))
    parent = report
    for key in path[:-1]:
        parent = parent[key]
    parent[path[-1]] = value
    return report


class TestMalformedReports(unittest.TestCase):
    """A report with fields of the wrong type, which the dashboard stores, breaks neither the pages
    nor /api/hosts, of its own host or of the others."""

    WRONG = [1, -1, 0, "x", "", [1], ["x"], [[]], {"a": 1}, {}, None, True, False, 1e20, -1e20, 10 ** 30, 0.5]

    def setUp(self):
        self.db = dash.connect(":memory:")
        post(self.db, healthy("good"))
        version = unittest.mock.patch.object(dash, "hyprdebian_version", return_value="1.3")
        version.start()
        self.addCleanup(version.stop)

    def check_pages(self):
        overview = dash.overview_page(self.db, NOW, 45, 14)
        self.assertIn('href="/host/good"', overview)
        self.assertIn('href="/host/box"', overview)
        self.assertIsNotNone(dash.host_page(self.db, "box", NOW, 45, 14, 30))
        self.assertIsNotNone(dash.host_page(self.db, "good", NOW, 45, 14, 30))
        hosts = json.loads(json.dumps(dash.load_hosts(self.db, NOW, 45, 14), allow_nan=False))
        self.assertEqual(sorted(host["name"] for host in hosts), ["box", "good"])
        self.assertEqual([host["level"] for host in hosts if host["name"] == "good"], ["ok"])

    def test_the_example_of_the_ticket(self):
        report = agent_report()
        report.update(pools=[1], hyprdebian="x", os={"boot_time": 1e20})
        post(self.db, report)
        self.check_pages()

        host = [host for host in dash.load_hosts(self.db, NOW, 45, 14) if host["name"] == "box"][0]
        self.assertIn(("bad", "Secure Boot not reported"), host["issues"])
        self.assertEqual(host["report"]["pools"], [1])

    def test_every_field_with_every_wrong_type(self):
        report = agent_report()
        report["arrays"] = [{"name": "swap", "state": "clean", "degraded": 0}]
        for path in paths(report):
            if path in [(), ("host",), ("format",)] or path[0] == "jobs":
                continue
            for value in self.WRONG:
                with self.subTest(path=path, value=value):
                    post(self.db, replaced(report, path, value))
                    self.check_pages()

    def test_times_out_of_range(self):
        for value in [1e20, -1e20, 10 ** 18, -(10 ** 18), dash.MAX_INTEGER]:
            report = agent_report()
            report["os"]["boot_time"] = value
            report["updates"].update(last_upgrade=value, lists_time=value)
            report["snapshot"]["time"] = value
            report["timers"][0].update(last=value, next=value)
            with self.subTest(value=value):
                post(self.db, report)
                self.check_pages()

    def test_a_stored_report_with_nan_and_infinity(self):
        # As a dashboard before 0.17 stored them.
        post(self.db, agent_report())
        self.db.execute("UPDATE hosts SET report = ? WHERE name = 'box'",
                        ('{"format": 2, "host": "box", "load": [NaN, Infinity, 1e400], "cpus": -Infinity, '
                         '"os": {"boot_time": NaN}}',))
        self.check_pages()

        host = [host for host in dash.load_hosts(self.db, NOW, 45, 14) if host["name"] == "box"][0]
        self.assertEqual(host["report"]["load"], [None, None, None])

    def test_hosts_command(self):
        report = agent_report()
        report.update(hyprdebian={"version": {"a": 1}})
        post(self.db, report)
        with unittest.mock.patch("sys.stdout") as stdout:
            config = dict(DEFAULTS)
            with tempfile.TemporaryDirectory() as tmp:
                database = os.path.join(tmp, "dashboard.db")
                db = dash.connect(database)
                post(db, report)
                db.close()
                self.assertEqual(dash.list_hosts(config, database), 0)
        self.assertIn("box", "".join(call.args[0] for call in stdout.write.call_args_list))

    def test_when_out_of_range(self):
        self.assertEqual(dash.when(1e18, NOW), '<span class="dim">?</span>')
        self.assertIn("ago", dash.when(NOW - 60, NOW))


class TestAssess(unittest.TestCase):
    def messages(self, report, last_seen=NOW, dashboard_version="1.3"):
        return dash.assess(report, last_seen, NOW, 45, 14, dashboard_version)

    def test_a_healthy_host_has_no_issues(self):
        self.assertEqual(self.messages(healthy()), [])

    def test_problems_are_found(self):
        report = healthy(version="1.2")
        report["units"] = {"state": "degraded", "failed": ["zfs-zed.service"]}
        report["pools"][0].update(health="DEGRADED", capacity=92,
                                  scrub={"repaired": 1572864, "errors": 2, "time": NOW - 86400})
        report["arrays"] = [{"name": "swap", "state": "clean", "degraded": 1}]
        report["timers"][0]["result"] = "exit-code"
        report["os"].update(kernel_newest="7.3.0", secure_boot="setup")
        report["updates"].update(upgradable=3, last_upgrade=NOW - 20 * 86400)

        self.assertEqual(self.messages(report, last_seen=NOW - 15 * 86400), [
            ("bad", "No report for 15 days"),
            ("bad", "1 failed: zfs-zed.service"),
            ("bad", "Pool rpool is DEGRADED"),
            ("bad", "Pool rpool is 92% full"),
            ("bad", "Scrub of rpool found 2 errors"),
            ("warn", "Scrub of rpool repaired 1.5 MiB"),
            ("bad", "Array swap is degraded"),
            ("bad", "backup-vms.service failed: exit-code"),
            ("bad", "Secure Boot is off, firmware in setup mode"),
            ("warn", "Reboot pending"),
            ("warn", "Last upgrade 20 days ago"),
            ("info", "3 upgradable packages"),
            ("warn", "HyprDebian 1.2, dashboard is 1.3"),
        ])

    def test_an_offline_host_is_a_note_for_two_weeks(self):
        self.assertEqual(self.messages(healthy(), last_seen=NOW - 3600), [("info", "Offline, no report for 60 min")])
        self.assertEqual(self.messages(healthy(), last_seen=NOW - 13 * 86400), [("info", "Offline, no report for 13 days")])
        self.assertEqual(self.messages(healthy(), last_seen=NOW - 15 * 86400), [("bad", "No report for 15 days")])

    def test_a_pool_without_a_completed_scrub_has_no_issues(self):
        report = healthy()
        report["pools"][0]["scrub"] = None
        self.assertEqual(self.messages(report), [])

    def test_secure_boot_must_be_on(self):
        for state, message in [("off", "Secure Boot is off"),
                               ("unsupported", "Secure Boot is not supported by the firmware"),
                               ("legacy", "Secure Boot is off, booted without UEFI")]:
            with self.subTest(state=state):
                report = healthy()
                report["os"]["secure_boot"] = state
                self.assertEqual(self.messages(report), [("bad", message)])

    def test_parts_that_are_not_hardened_are_warnings(self):
        report = healthy()
        report["hardening"] = {"ssh": "off", "sysctl": "changed", "modules": "on", "zfs": "off", "ufw": "unknown"}
        self.assertEqual(self.messages(report), [("warn", "Not hardened: ssh, zfs"), ("warn", "Hardening changed: sysctl"),
                                                 ("info", "Hardening unknown: ufw")])

    def test_a_report_without_hardening_is_a_warning(self):
        for hardening in [None, {}]:
            report = healthy()
            report["hardening"] = hardening
            self.assertEqual(self.messages(report), [("warn", "Hardening not reported")])

    def test_exceptions_are_not_judged(self):
        report = healthy()
        report["hardening"] = {"ssh": "on", "sysctl": "off", "ufw": "changed"}
        self.assertEqual(dash.assess(report, NOW, NOW, 45, 14, "1.3", ["sysctl"]), [("warn", "Hardening changed: ufw")])

    def test_exceptions_are_per_host(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = dash.connect(f"{tmp}/dashboard.db")
            for host in ["beast", "box"]:
                report = healthy(host)
                report["hardening"]["sysctl"] = "off"
                post(db, report)
            with unittest.mock.patch.object(dash, "hyprdebian_version", return_value=None):
                issues = {host["name"]: host["issues"] for host in dash.load_hosts(db, NOW, 45, 14, {"beast": ["sysctl"]})}
            db.close()
        self.assertEqual(issues, {"beast": [], "box": [("warn", "Not hardened: sysctl")]})

    def test_a_report_without_secure_boot_is_an_error(self):
        report = healthy()
        del report["os"]["secure_boot"]
        self.assertEqual(self.messages(report), [("bad", "Secure Boot not reported")])

    def test_versions_compare_by_number(self):
        self.assertLess(dash.version_key("v0.99"), dash.version_key("v0.100"))
        self.assertLess(dash.version_key("1.9"), dash.version_key("1.10"))

    def test_a_host_newer_than_the_dashboard_is_not_outdated(self):
        self.assertEqual(self.messages(healthy(version="1.4")), [])

    def test_a_host_without_a_version_is_outdated(self):
        report = healthy()
        del report["hyprdebian"]["version"]
        self.assertEqual(self.messages(report), [("warn", "HyprDebian unknown, dashboard is 1.3")])

    def test_no_version_of_the_dashboard_judges_no_versions(self):
        self.assertEqual(self.messages(healthy(version="1.2"), dashboard_version=None), [])

    def test_hosts_are_compared_to_the_dashboard_not_to_each_other(self):
        db = dash.connect(":memory:")
        post(db, healthy("alpha", version="1.2"))
        post(db, healthy("beta", version="1.3"))
        post(db, healthy("gamma", version="1.4"))

        with unittest.mock.patch.object(dash, "hyprdebian_version", return_value="1.3"):
            issues = {host["name"]: host["issues"] for host in dash.load_hosts(db, NOW, 45, 14)}

        self.assertEqual(issues, {"alpha": [("warn", "HyprDebian 1.2, dashboard is 1.3")], "beta": [], "gamma": []})

    def test_version_of_the_dashboard(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "version.json")
            self.assertIsNone(dash.hyprdebian_version(path))

            with open(path, "w") as f:
                f.write("not json")
            self.assertIsNone(dash.hyprdebian_version(path))

            with open(path, "w") as f:
                json.dump({"major": 1, "minor": 3}, f)
            self.assertEqual(dash.hyprdebian_version(path), "1.3")

    def test_notes_leave_a_host_good(self):
        self.assertEqual(dash.level_of([("info", "3 upgradable packages")]), "ok")
        self.assertEqual(dash.level_of([("info", "x"), ("warn", "y")]), "warn")
        self.assertEqual(dash.level_of([("warn", "x"), ("bad", "y")]), "bad")

    def test_worst_hosts_come_first(self):
        db = dash.connect(":memory:")
        post(db, healthy("alpha"))
        failing = healthy("beta")
        failing["units"]["failed"] = ["x.service"]
        post(db, failing)

        with unittest.mock.patch.object(dash, "hyprdebian_version", return_value="1.3"):
            self.assertEqual([host["name"] for host in dash.load_hosts(db, NOW, 45, 14)], ["beta", "alpha"])


class TestJobs(unittest.TestCase):
    def setUp(self):
        self.db = dash.connect(":memory:")
        post(self.db, healthy())

    def refusal(self, *jobs, keys=None):
        with self.assertRaises(dash.Refused) as refused:
            send_jobs(self.db, *jobs, keys=keys)
        return refused.exception.status

    def test_signed_jobs_are_stored_as_waiting(self):
        self.assertEqual(send_jobs(self.db, signed(2), signed(1)), [1, 2])
        self.assertEqual(states(self.db), {1: "waiting", 2: "waiting"})
        self.assertEqual(dash.load_jobs(self.db)[0]["signed"], signed_job_of(self.db, 1))

    def test_a_job_signed_by_another_key_is_refused(self):
        self.assertEqual(self.refusal(signed(1, key=OTHER)), 403)
        self.assertEqual(states(self.db), {})

    def test_without_manager_keys_every_job_is_refused(self):
        self.assertEqual(self.refusal(signed(1), keys=[]), 403)

    def test_a_changed_job_is_refused(self):
        changed = signed(1)
        changed["job"]["host"] = "other"
        post(self.db, healthy("other"))
        self.assertEqual(self.refusal(changed), 403)

    def test_malformed_jobs_are_refused(self):
        incomplete = signed(1)
        del incomplete["job"]["expires"]
        for body in [b"not json", b"[]", b"{}", b"[1]", json.dumps([incomplete]).encode(),
                     json.dumps([signed(2 ** 63)]).encode()]:
            with self.subTest(body=body):
                with self.assertRaises(dash.Refused) as refused:
                    dash.accept_jobs(self.db, body, [MANAGER_KEY], NOW)
                self.assertEqual(refused.exception.status, 400)

    def test_a_job_for_an_unknown_host_is_refused(self):
        self.assertEqual(self.refusal(signed(1, host="nope")), 422)

    def test_a_taken_sequence_number_is_refused(self):
        send_jobs(self.db, signed(5))
        self.assertEqual(self.refusal(signed(5)), 409)
        self.assertEqual(self.refusal(signed(4)), 409)
        self.assertEqual(self.refusal(signed(7), signed(7)), 409)

    def test_jobs_are_stored_all_or_none(self):
        send_jobs(self.db, signed(5))
        self.assertEqual(self.refusal(signed(6), signed(5)), 409)
        self.assertEqual(self.refusal(signed(6), signed(7, host="nope")), 422)
        self.assertEqual(self.refusal(signed(6), signed(7, key=OTHER)), 403)
        self.assertEqual(states(self.db), {5: "waiting"})

    def test_the_highest_sequence_number_comes_from_the_jobs_alone(self):
        self.assertEqual(dash.highest_sequence(self.db), 0)
        send_jobs(self.db, signed(3))
        self.assertEqual(dash.highest_sequence(self.db), 3)

        # Jobs this dashboard never stored, up to the largest number there is.
        for sequence in (9, 2 ** 63 - 1):
            with self.subTest(sequence=sequence):
                post(self.db, agent_report(jobs=[{"sequence": sequence, "state": "scheduled"}]))
                self.assertEqual(dash.highest_sequence(self.db), 3)
        self.assertEqual(send_jobs(self.db, signed(4)), [4])
        self.assertEqual(states(self.db), {3: "waiting", 4: "waiting"})

    def test_a_job_more_than_5_minutes_ahead_of_the_clock_is_refused(self):
        ahead = job.sequence_at(NOW + 600)
        with self.assertRaises(dash.Refused) as refused:
            send_jobs(self.db, signed(ahead))
        self.assertEqual(refused.exception.status, 400)
        self.assertIn("more than 5 minutes ahead of the clock of the dashboard", str(refused.exception))
        self.assertEqual(states(self.db), {})
        self.assertEqual(dash.highest_sequence(self.db), 0)

    def test_a_job_a_minute_ahead_of_the_clock_is_stored(self):
        ahead = job.sequence_at(NOW + 60)
        self.assertEqual(send_jobs(self.db, signed(ahead)), [ahead])
        self.assertEqual(dash.highest_sequence(self.db), ahead)

    def test_the_sequence_stays_when_jobs_are_removed(self):
        send_jobs(self.db, signed(3))
        self.db.execute("DELETE FROM jobs")
        self.assertEqual(dash.highest_sequence(self.db), 3)

    def test_a_job_is_handed_out_until_it_is_scheduled(self):
        first = signed(1)
        send_jobs(self.db, first)

        self.assertEqual(post(self.db, agent_report()), {"jobs": [first], "open": [1]})
        self.assertEqual(post(self.db, agent_report()), {"jobs": [first], "open": [1]})

        reply = post(self.db, agent_report(jobs=[{"sequence": 1, "state": "scheduled"}]))
        self.assertEqual(reply, {"jobs": [], "open": [1]})
        self.assertEqual(states(self.db), {1: "scheduled"})

        reply = post(self.db, agent_report(jobs=[{"sequence": 1, "state": "ok", "started": NOW + 10, "ended": NOW + 99}]))
        self.assertEqual(reply, {"jobs": [], "open": []})
        value = dash.load_jobs(self.db)[0]
        self.assertEqual((value["state"], value["started"], value["ended"]), ("ok", NOW + 10, NOW + 99))

    def test_a_job_that_ends_between_two_reports_is_no_longer_handed_out(self):
        send_jobs(self.db, signed(1), signed(2))
        reply = post(self.db, agent_report(jobs=[{"sequence": 1, "state": "failed", "started": NOW, "ended": NOW + 5}]))
        self.assertEqual(reply, {"jobs": [signed_job_of(self.db, 2)], "open": [2]})

    def test_jobs_are_handed_out_in_order_of_sequence(self):
        send_jobs(self.db, signed(3), signed(1))
        self.assertEqual([value["job"]["sequence"] for value in post(self.db, agent_report())["jobs"]], [1, 3])

    def test_each_host_gets_its_own_jobs(self):
        post(self.db, healthy("other"))
        send_jobs(self.db, signed(1, host="other"))
        self.assertEqual(post(self.db, agent_report()), {"jobs": [], "open": []})

        # A report cannot change the jobs of another host.
        post(self.db, agent_report(jobs=[{"sequence": 1, "state": "ok"}]))
        self.assertEqual(states(self.db), {1: "waiting"})

    def test_a_report_of_hd_report_changes_no_jobs(self):
        send_jobs(self.db, signed(1))
        report = healthy()
        report["jobs"] = [{"sequence": 1, "state": "ok"}]
        self.assertEqual(post(self.db, report), {"jobs": [signed_job_of(self.db, 1)], "open": [1]})
        self.assertEqual(states(self.db), {1: "waiting"})

    def test_an_ended_job_stays_ended(self):
        send_jobs(self.db, signed(1))
        post(self.db, agent_report(jobs=[{"sequence": 1, "state": "cancelled"}]))
        post(self.db, agent_report(jobs=[{"sequence": 1, "state": "scheduled"}]))
        value = dash.load_jobs(self.db)[0]
        self.assertEqual((value["state"], value["ended"]), ("cancelled", NOW))

    def test_a_waiting_job_expires(self):
        send_jobs(self.db, signed(1, expires=NOW + 3600))
        self.assertEqual(post(self.db, agent_report(), now=NOW + 3601), {"jobs": [], "open": []})
        value = dash.load_jobs(self.db)[0]
        self.assertEqual((value["state"], value["ended"]), ("expired", NOW + 3600))

    def test_a_scheduled_job_does_not_expire_on_the_dashboard(self):
        send_jobs(self.db, signed(1, expires=NOW + 3600))
        post(self.db, agent_report(jobs=[{"sequence": 1, "state": "scheduled"}]))
        self.assertEqual(post(self.db, agent_report(), now=NOW + 3601), {"jobs": [], "open": [1]})

    def test_ended_jobs_are_removed_after_history_days(self):
        send_jobs(self.db, signed(1), signed(2), signed(3))
        post(self.db, agent_report(jobs=[{"sequence": 1, "state": "ok", "started": NOW, "ended": NOW},
                                         {"sequence": 2, "state": "scheduled"}]))

        post(self.db, agent_report(), now=NOW + 29 * 86400)
        self.assertEqual(states(self.db), {1: "ok", 2: "scheduled", 3: "expired"})

        post(self.db, agent_report(), now=NOW + 31 * 86400)
        self.assertEqual(states(self.db), {2: "scheduled", 3: "expired"})

        post(self.db, agent_report(), now=NOW + 32 * 86400)
        self.assertEqual(states(self.db), {2: "scheduled"})


def signed_job_of(db, sequence):
    return json.loads(db.execute("SELECT signed FROM jobs WHERE sequence = ?", (sequence,)).fetchone()[0])


class TestAssessJobs(unittest.TestCase):
    def jobs(self, *jobs):
        return [{"sequence": sequence, "command": command, "state": state, "ended": NOW}
                for sequence, command, state in jobs]

    def report(self, last_upgrade=NOW - 60, lists_time=NOW - 60, upgradable=0, boot_time=NOW - 60):
        """The parts of a report that show what the system did; None leaves a part out."""
        updates = {"last_upgrade": last_upgrade, "lists_time": lists_time, "upgradable": upgradable}
        return {"os": {"boot_time": boot_time}, "updates": updates}

    def assess(self, *jobs, **report):
        return dash.assess_jobs(self.jobs(*jobs), self.report(**report))

    def test_failed_and_expired_jobs(self):
        self.assertEqual(self.assess((1, "upgrade", "failed"), (2, "upgrade", "expired")),
                         [("bad", "Upgrade job 1 failed"), ("warn", "Upgrade job 2 expired")])

    def test_a_newer_job_that_ends_ok_clears_them(self):
        self.assertEqual(self.assess((1, "upgrade", "failed"), (2, "upgrade", "expired"),
                                     (3, "upgrade", "ok")), [])

    def test_an_older_job_that_ended_ok_does_not(self):
        self.assertEqual(self.assess((1, "upgrade", "ok"), (2, "upgrade", "failed")),
                         [("bad", "Upgrade job 2 failed")])

    def test_only_a_job_with_the_same_command_clears_them(self):
        self.assertEqual(self.assess((1, "upgrade", "failed"), (2, "other", "ok")),
                         [("bad", "Upgrade job 1 failed")])

    def test_newer_jobs_that_did_not_end_ok_do_not_clear_them(self):
        self.assertEqual(self.assess((1, "upgrade", "failed"), (2, "upgrade", "cancelled"),
                                     (3, "upgrade", "scheduled")),
                         [("bad", "Upgrade job 1 failed")])

    def test_cancelled_jobs_are_not_judged(self):
        self.assertEqual(self.assess((1, "upgrade", "cancelled")), [])

    def test_an_upgrade_after_the_job_clears_it(self):
        for state in ("failed", "expired"):
            with self.subTest(state=state):
                self.assertEqual(self.assess((1, "upgrade", state), last_upgrade=NOW + 1, lists_time=None,
                                             upgradable=5), [])

    def test_a_system_up_to_date_after_the_job_clears_an_upgrade(self):
        for state in ("failed", "expired"):
            with self.subTest(state=state):
                self.assertEqual(self.assess((1, "upgrade", state), lists_time=NOW + 1), [])

    def test_a_restart_after_the_job_clears_a_reboot(self):
        for state in ("failed", "expired"):
            with self.subTest(state=state):
                self.assertEqual(self.assess((1, "reboot", state), boot_time=NOW + 1), [])

    def test_an_upgrade_is_not_cleared_by_what_does_not_show_one(self):
        for report in ({"last_upgrade": NOW, "lists_time": NOW}, {"lists_time": NOW + 1, "upgradable": 3},
                       {"lists_time": NOW + 1, "upgradable": None}, {"lists_time": NOW + 1, "upgradable": "0"},
                       {"last_upgrade": None, "lists_time": None}, {"last_upgrade": "later", "lists_time": []},
                       {"boot_time": NOW + 1}):
            with self.subTest(report=report):
                self.assertEqual(self.assess((1, "upgrade", "failed"), **report), [("bad", "Upgrade job 1 failed")])

    def test_a_reboot_is_not_cleared_by_what_does_not_show_one(self):
        for report in ({"boot_time": NOW}, {"boot_time": None}, {"boot_time": "later"},
                       {"last_upgrade": NOW + 1, "lists_time": NOW + 1}):
            with self.subTest(report=report):
                self.assertEqual(self.assess((1, "reboot", "expired"), **report), [("warn", "Reboot job 1 expired")])

    def test_a_report_without_the_parts_clears_nothing(self):
        jobs = self.jobs((1, "upgrade", "failed"), (2, "reboot", "failed"))
        for report in ({}, {"os": None, "updates": None}, {"os": [], "updates": "none"}):
            with self.subTest(report=report):
                self.assertEqual(dash.assess_jobs(jobs, report),
                                 [("bad", "Upgrade job 1 failed"), ("bad", "Reboot job 2 failed")])

    def test_only_the_jobs_that_ended_before_it_are_cleared(self):
        jobs = self.jobs((1, "upgrade", "failed"), (2, "upgrade", "failed"))
        jobs[1]["ended"] = NOW + 100
        self.assertEqual(dash.assess_jobs(jobs, self.report(last_upgrade=NOW + 50)), [("bad", "Upgrade job 2 failed")])

    def test_a_later_report_clears_the_host_and_keeps_the_job_in_the_table(self):
        db = dash.connect(":memory:")
        post(db, healthy())
        send_jobs(db, signed(1))
        report = agent_report(jobs=[{"sequence": 1, "state": "failed", "started": NOW, "ended": NOW + 60}])
        post(db, report, now=NOW + 120)
        report["updates"]["last_upgrade"] = NOW + 600
        post(db, report, now=NOW + 900)

        with unittest.mock.patch.object(dash, "hyprdebian_version", return_value=None):
            host = dash.load_hosts(db, NOW + 900, 45, 14)[0]
        self.assertEqual((host["level"], host["issues"]), ("ok", []))
        self.assertIn('<td>1</td><td>upgrade</td><td class="bad">failed</td>',
                      dash.host_page(db, "box", NOW + 900, 45, 14, 30))

    def test_jobs_judge_their_host(self):
        db = dash.connect(":memory:")
        post(db, healthy())
        send_jobs(db, signed(1))
        post(db, agent_report(jobs=[{"sequence": 1, "state": "failed", "started": NOW, "ended": NOW + 60}]))

        with unittest.mock.patch.object(dash, "hyprdebian_version", return_value=None):
            host = dash.load_hosts(db, NOW, 45, 14)[0]
        self.assertEqual((host["level"], host["issues"]), ("bad", [("bad", "Upgrade job 1 failed")]))
        self.assertEqual(host["format"], 2)


    def test_a_reboot_job(self):
        db = dash.connect(":memory:")
        post(db, healthy())
        send_jobs(db, signed(1, command="reboot"))
        for state, issues in (("failed", [("bad", "Reboot job 1 failed")]), ("ok", [])):
            with self.subTest(state=state):
                sequence = dash.load_jobs(db)[-1]["sequence"]
                post(db, agent_report(jobs=[{"sequence": sequence, "state": state, "started": None, "ended": NOW}]))

                with unittest.mock.patch.object(dash, "hyprdebian_version", return_value=None):
                    host = dash.load_hosts(db, NOW, 45, 14)[0]
                self.assertEqual(host["issues"], issues)
                send_jobs(db, signed(sequence + 1, command="reboot"))


class TestPages(unittest.TestCase):
    def setUp(self):
        self.db = dash.connect(":memory:")

    def test_report_values_are_escaped(self):
        report = healthy()
        report["units"]["failed"] = ["<script>alert(1)</script>"]
        post(self.db, report)

        for body in [dash.overview_page(self.db, NOW, 45, 14), dash.host_page(self.db, "box", NOW, 45, 14, 30)]:
            self.assertNotIn("<script>", body)
            self.assertIn("&lt;script&gt;", body)

    def test_hardening_shows_each_part_with_its_state(self):
        report = healthy()
        report["hardening"] = {"ssh": "on", "sysctl": "changed", "zfs": "off", "ufw": "unknown"}
        post(self.db, report)

        for body in [dash.overview_page(self.db, NOW, 45, 14), dash.host_page(self.db, "box", NOW, 45, 14, 30)]:
            self.assertIn('<td>Hardening</td><td><span class="ok">ssh</span> '
                          '<span class="warn">sysctl(changed)</span> <span class="warn">zfs</span> '
                          '<span class="dim">ufw(unknown)</span></td>', body)

    def test_hardening_is_left_out_when_not_reported(self):
        for hardening in [None, {}]:
            report = healthy()
            report["hardening"] = hardening
            post(self.db, report)
            self.assertNotIn("<td>Hardening</td>", dash.overview_page(self.db, NOW, 45, 14))

    def test_an_exception_shows_in_grey(self):
        report = healthy()
        report["hardening"] = {"ssh": "on", "sysctl": "changed", "zfs": "off", "ufw": "unknown"}
        post(self.db, report)

        exceptions = {"box": ["ssh", "sysctl", "zfs", "ufw"]}
        for body in [dash.overview_page(self.db, NOW, 45, 14, exceptions),
                     dash.host_page(self.db, "box", NOW, 45, 14, 30, exceptions)]:
            self.assertIn('<td>Hardening</td><td><span class="ok">ssh</span> '
                          '<span class="dim">sysctl(changed)</span> <span class="dim">zfs</span> '
                          '<span class="dim">ufw(unknown)</span></td>', body)

    def test_a_long_serial_gets_break_points(self):
        serial = "0123456789abcdef0123456789abcdef01234567"
        post(self.db, estate_report(certificates=[certificate(serial=serial, not_after=NOW + 3600)]))

        halves = "0123456789abcdef0123<wbr>456789abcdef01234567"
        for body in [dash.overview_page(self.db, NOW, 45, 14), dash.host_page(self.db, "box", NOW, 45, 14, 30)]:
            self.assertIn(f"<td>machine</td><td>{halves} ", body)
            self.assertIn(f"The machine certificate {halves} ends in", body)

    def test_hex_runs_are_cut_in_equal_pieces(self):
        self.assertEqual(dash.breakable("serial 1a2b, key <" + "a" * 20 + ">"),
                         "serial 1a2b, key &lt;" + "a" * 20 + "&gt;")
        self.assertEqual(dash.breakable("f" * 21), "f" * 11 + "<wbr>" + "f" * 10)
        self.assertEqual(dash.breakable("0" * 64), "<wbr>".join(["0" * 16] * 4))
        self.assertEqual(dash.breakable("g" + "0" * 30), "g" + "0" * 30)

    def test_jobs_show_on_the_page_of_their_host(self):
        post(self.db, healthy())
        send_jobs(self.db, signed(1), signed(2))
        post(self.db, agent_report(jobs=[{"sequence": 1, "state": "failed", "started": NOW, "ended": NOW + 60}]),
             now=NOW + 120)

        body = dash.host_page(self.db, "box", NOW + 120, 45, 14, 30)
        self.assertIn('<td>2</td><td>upgrade</td><td class="info">waiting</td>', body)
        self.assertIn('<td>1</td><td>upgrade</td><td class="bad">failed</td>', body)
        self.assertLess(body.index("<td>2</td>"), body.index("<td>1</td>"))

    def test_a_host_without_jobs(self):
        post(self.db, healthy())
        self.assertIn("No jobs.", dash.host_page(self.db, "box", NOW, 45, 14, 30))

    def test_unknown_host_has_no_page(self):
        self.assertIsNone(dash.host_page(self.db, "nope", NOW, 45, 14, 30))

    def test_empty_dashboard(self):
        self.assertIn("No reports yet", dash.overview_page(self.db, NOW, 45, 14))


class TestConfig(unittest.TestCase):
    def test_the_defaults_of_the_package(self):
        with open(os.path.join(PACKAGES_DIR, 'hd-dashboard', 'defaults.json')) as f:
            self.assertEqual(dash.parse_config(None, json.load(f)), DEFAULTS)

    def test_settings_override_the_defaults(self):
        config = {"hd-network": {}, "hd-dashboard": {"port": 8080}}
        self.assertEqual(dash.parse_config(config, DEFAULTS), dict(DEFAULTS, port=8080))

    def test_wrong_settings_are_refused(self):
        cases = [
            {"hd-dashboard": []},
            {"hd-dashboard": {"port": "80"}},
            {"hd-dashboard": {"port": 70000}},
            {"hd-dashboard": {"port": True}},
            {"hd-dashboard": {"listen": ""}},
            {"hd-dashboard": {"history_days": 0}},
            {"hd-dashboard": {"offline_days": 0}},
            {"hd-dashboard": {"hardening_exceptions": []}},
            {"hd-dashboard": {"hardening_exceptions": {"beast": "sysctl"}}},
            {"hd-dashboard": {"hardening_exceptions": {"beast": ["trace"]}}},
            {"hd-dashboard": {"hardening_exceptions": {"bad name": ["sysctl"]}}},
            {"hd-dashboard": {"manager_keys": MANAGER_KEY}},
            {"hd-dashboard": {"manager_keys": ["ssh-rsa AAAA"]}},
            {"hd-dashboard": {"manager_keys": [MANAGER_KEY + "\nssh-ed25519 AAAA"]}},
            {"hd-dashboard": {"read_seconds": -1}},
            {"hd-dashboard": {"read_seconds": 1.5}},
            {"hd-dashboard": {"read_seconds": "10"}},
            {"hd-dashboard": {"connection_seconds": -1}},
            {"hd-dashboard": {"connection_seconds": False}},
            {"hd-dashboard": {"max_connections": 0}},
            {"hd-dashboard": {"max_connections": None}},
            {"hd-dashboard": {"read_seconds": 20, "connection_seconds": 10}},
        ]

        for config in cases:
            with self.subTest(config=config):
                with self.assertRaises(dash.ConfigError):
                    dash.parse_config(config, DEFAULTS)

    def test_recovery_password_can_be_an_exception(self):
        config = {"hd-dashboard": {"hardening_exceptions": {"beast": ["recpwd", "sysctl"]}}}
        self.assertEqual(dash.parse_config(config, DEFAULTS)["hardening_exceptions"],
                         {"beast": ["recpwd", "sysctl"]})

    def test_manager_keys(self):
        config = {"hd-dashboard": {"manager_keys": [MANAGER_KEY, OTHER_KEY]}}
        self.assertEqual(dash.parse_config(config, DEFAULTS)["manager_keys"], [MANAGER_KEY, OTHER_KEY])

    def test_timings_of_the_connections(self):
        # 0 disables a timing, and then the other may have any value.
        for timings in [{"read_seconds": 0, "connection_seconds": 0}, {"read_seconds": 20, "connection_seconds": 0},
                        {"read_seconds": 0, "connection_seconds": 5}, {"read_seconds": 5, "connection_seconds": 5},
                        {"max_connections": 1}]:
            with self.subTest(timings=timings):
                self.assertEqual(dash.parse_config({"hd-dashboard": timings}, DEFAULTS), dict(DEFAULTS, **timings))


# The test estate of the server tests: a root, an intermediate and the CRL file, the server
# certificate of dash, and a machine certificate per system, made once.
PKI_DIR = tempfile.TemporaryDirectory()
PKI = pki_fixture.Pki(os.path.join(PKI_DIR.name, "ca"))
SERVER_DIR = os.path.join(PKI_DIR.name, "server")
PKI.issue(f"dash.{DOMAIN}", "server").write(SERVER_DIR)
MACHINES = {}


def machine(host):
    """The paths of the key and the machine certificate of a system of the test estate, and its
    serial."""
    if host not in MACHINES:
        issued = PKI.issue(f"{host}.{DOMAIN}")
        MACHINES[host] = (*issued.write(os.path.join(PKI_DIR.name, "machines", host)), issued.serial)
    return MACHINES[host]


def tls_files():
    return dash.TlsFiles(os.path.join(SERVER_DIR, "key.pem"), os.path.join(SERVER_DIR, "certificate.pem"),
                         PKI.root_file(), PKI.crl_file())


def client_context(host=None, files=None):
    """The TLS context of a client of the dashboard: the estate root, and the machine certificate of
    host, or the key and certificate of files, when given."""
    if files is None and host is not None:
        files = machine(host)[:2]
    if files is None:
        return dash.estate.tls_context(PKI.root_file())
    key, certificate = files[:2]
    return dash.estate.tls_context(PKI.root_file(), certificate, key)


def start_server(test, read_seconds=10, connection_seconds=30, max_connections=64, files=None):
    """Starts a dashboard on a free port of localhost with a new database. Returns the server."""
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    database = f"{tmp.name}/dashboard.db"
    dash.connect(database).close()
    dash.Handler.config = dict(DEFAULTS)
    dash.Handler.database_path = database
    server = dash.Server(("127.0.0.1", 0), dash.Handler, read_seconds, connection_seconds, max_connections,
                         files or tls_files(), DOMAIN)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    return server


def https(port, context):
    """A connection to the dashboard at 127.0.0.1, checked by its name dash.<domain>."""
    connection = http.client.HTTPSConnection(f"dash.{DOMAIN}", port, timeout=10, context=context)
    connection._create_connection = lambda address, *args: socket.create_connection(("127.0.0.1", port), *args)
    return connection


def estate_report(host="box", firmware_keys="a" * 64, lists=None, certificates=None, ssh_certificates=(),
                  secure_boot="on"):
    """A report of hd-agent of format 3, with the parts of the estate."""
    report = healthy(host)
    report["os"]["secure_boot"] = secure_boot
    report.update(format=3, jobs=[], firmware_keys=firmware_keys,
                  lists=lists or {"crl": 4, "crl_root": 1, "host_krl": 2, "user_krl": 3},
                  certificates=[] if certificates is None else certificates,
                  ssh_certificates=list(ssh_certificates))
    return report


def certificate(kind="machine", serial="1a2b", not_after=NOW + 12 * 7 * 86400, renewal=None, fingerprint=None):
    return {"type": kind, "path": f"/etc/{kind}.pem", "serial": serial, "fingerprint": fingerprint or serial,
            "not_after": not_after, "renewal": renewal}


def issues_of(db, host="box", now=NOW, revoked=frozenset()):
    """The issues of a host, without the version of the dashboard and with a stale time of a week, so
    only the estate and the report count."""
    with unittest.mock.patch.object(dash, "hyprdebian_version", return_value=None):
        hosts = dash.load_hosts(db, now, 7 * 24 * 60, 14, revoked=revoked)
    for entry in hosts:
        if entry["name"] == host:
            return entry["issues"]
    raise KeyError(host)


class TestFirmwareKeyPin(unittest.TestCase):
    """BOOT-5: the first hash is pinned; another one, or none, is an error until forget."""

    def setUp(self):
        self.db = dash.connect(":memory:")

    def pin(self):
        return tuple(self.db.execute("SELECT pin, pinned FROM hosts WHERE name = 'box'").fetchone())

    def test_the_first_hash_is_pinned_and_never_changed(self):
        post(self.db, estate_report())
        self.assertEqual(self.pin(), ("a" * 64, NOW))
        self.assertEqual(issues_of(self.db), [])

        post(self.db, estate_report(firmware_keys="b" * 64), now=NOW + 900)
        self.assertEqual(self.pin(), ("a" * 64, NOW))
        self.assertIn(("bad", "Firmware keys changed: PK, KEK or db differ from the pin of "
                              f"{dash.show_date(NOW)}"), issues_of(self.db, now=NOW + 900))

        # The pinned hash again is all good again.
        post(self.db, estate_report(), now=NOW + 1800)
        self.assertEqual(issues_of(self.db, now=NOW + 1800), [])

    def test_no_hash_once_one_is_pinned_is_an_error(self):
        post(self.db, estate_report())
        post(self.db, estate_report(firmware_keys=None))
        self.assertIn(("bad", f"Firmware keys not reported, pinned since {dash.show_date(NOW)}"), issues_of(self.db))

        # Nor does a report of an older agent bring one.
        post(self.db, agent_report())
        self.assertIn(("bad", f"Firmware keys not reported, pinned since {dash.show_date(NOW)}"), issues_of(self.db))

    def test_secure_boot_off_pins_nothing(self):
        for state in ("off", "setup", "legacy"):
            with self.subTest(state=state):
                db = dash.connect(":memory:")
                post(db, estate_report(secure_boot=state))
                self.assertEqual(tuple(db.execute("SELECT pin, pinned FROM hosts").fetchone()), (None, None))
                self.assertEqual([message for level, message in issues_of(db) if "Firmware" in message], [])

        post(self.db, estate_report(secure_boot="off"))
        self.assertIn(("bad", "Secure Boot is off"), issues_of(self.db))
        # Once Secure Boot is on, the next report pins.
        post(self.db, estate_report(), now=NOW + 900)
        self.assertEqual(self.pin(), ("a" * 64, NOW + 900))

    def test_a_malformed_hash_pins_nothing(self):
        for value in ("A" * 64, "a" * 63, 5, ["a" * 64]):
            with self.subTest(value=value):
                db = dash.connect(":memory:")
                post(db, estate_report(firmware_keys=value))
                self.assertIsNone(db.execute("SELECT pin FROM hosts").fetchone()[0])

    def test_a_cut_off_leaves_the_pin(self):
        post(self.db, estate_report())
        self.assertIn(("bad", f"Cut off: its machine certificate {SERIAL} is revoked"),
                      issues_of(self.db, revoked={SERIAL}))
        self.assertEqual(self.pin(), ("a" * 64, NOW))
        hosts = dash.load_hosts(self.db, NOW, 45, 14, revoked={SERIAL})
        self.assertTrue(hosts[0]["cut_off"])
        # An older serial of the system in the CRL is not its machine certificate now.
        self.assertEqual(issues_of(self.db, revoked={"ffff"}), [])

    def test_the_page_shows_the_pin(self):
        post(self.db, estate_report())
        self.assertIn("keys pinned", dash.host_page(self.db, "box", NOW, 45, 14, 30))


class TestEstateStates(unittest.TestCase):
    """REV-12 and CRT-7: the lag of the lists and the certificates of a system."""

    def setUp(self):
        self.db = dash.connect(":memory:")

    def test_lists_more_than_an_hour_behind_are_a_warning(self):
        post(self.db, estate_report())
        post(self.db, estate_report("web", lists={"crl": 5, "crl_root": 1, "host_krl": 2, "user_krl": 3}))
        self.assertEqual(dash.newest_lists(self.db)["crl"], (5, NOW))

        self.assertEqual(issues_of(self.db, now=NOW + 3600), [])
        self.assertIn(("warn", "Lists behind for 61 min: CRL 4 of 5"), issues_of(self.db, now=NOW + 3660))
        self.assertEqual(issues_of(self.db, "web", now=NOW + 3660), [])

        # A list the system lacks is behind too.
        post(self.db, estate_report(lists={"crl": 5, "crl_root": 1, "host_krl": None, "user_krl": 3}))
        self.assertIn(("warn", "Lists behind for 2 h: host KRL none of 2"), issues_of(self.db, now=NOW + 7200))

        # Once it has the newest, it is good again.
        post(self.db, estate_report(lists={"crl": 5, "crl_root": 1, "host_krl": 2, "user_krl": 3}), now=NOW + 7200)
        self.assertEqual(issues_of(self.db, now=NOW + 7200), [])

    def test_an_older_version_does_not_lower_the_newest(self):
        post(self.db, estate_report(lists={"crl": 5, "crl_root": 1, "host_krl": 2, "user_krl": 3}))
        post(self.db, estate_report("web"), now=NOW + 60)
        self.assertEqual(dash.newest_lists(self.db)["crl"], (5, NOW))

    def test_a_failed_renewal_is_a_warning_and_a_certificate_due_within_a_day_an_error(self):
        failed = {"time": NOW - 60, "result": "failed", "error": "the issuer refused (403): revoked"}
        post(self.db, estate_report(certificates=[certificate(renewal=failed)]))
        self.assertEqual(issues_of(self.db),
                         [("warn", "The renewal of the machine certificate failed: the issuer refused (403): revoked")])

        post(self.db, estate_report(certificates=[certificate(renewal={"time": NOW, "result": "renewed"})]))
        self.assertEqual(issues_of(self.db), [])

        post(self.db, estate_report(certificates=[certificate("host", "17", NOW + 86400 - 1)]))
        self.assertEqual(issues_of(self.db), [("bad", "The host certificate 17 ends in 24 h")])
        post(self.db, estate_report(certificates=[certificate("server", "2c", NOW - 7200)]))
        self.assertEqual(issues_of(self.db), [("bad", "The server certificate 2c expired 2 h ago")])

        post(self.db, estate_report(certificates=[{"type": "upload", "path": "/x", "error": "no such file"}]))
        self.assertEqual(issues_of(self.db), [("warn", "The upload certificate cannot be read: no such file")])

    def test_an_old_format_is_still_accepted_and_not_judged_for_the_estate(self):
        post(self.db, estate_report(lists={"crl": 9, "crl_root": 1, "host_krl": 2, "user_krl": 3}))
        for report in (healthy("web"), agent_report("web")):
            with self.subTest(format=report["format"]):
                self.assertEqual(post(self.db, report), {"jobs": [], "open": []})
                self.assertEqual(issues_of(self.db, "web", now=NOW + 7200), [])
        self.assertEqual(dict(self.db.execute("SELECT host, since FROM reporting").fetchall()), {"box": 0})
        # web reported format 1 and 2 before; its first report of format 3 is its start.
        post(self.db, estate_report("web"), now=NOW + 60)
        self.assertEqual(self.db.execute("SELECT since FROM reporting WHERE host = 'web'").fetchone()[0], NOW + 60)

    def test_the_certificates_a_report_names_are_recorded_as_used(self):
        report = estate_report(certificates=[certificate(fingerprint="77")],
                               ssh_certificates=[{"path": "/home/erik/.ssh/id-cert.pub", "fingerprint": "f" * 64},
                                                 {"path": "/x", "fingerprint": "not hex"}])
        post(self.db, report)
        self.assertEqual(sorted(row[0] for row in self.db.execute("SELECT fingerprint FROM used")),
                         ["1a2b", "77", "f" * 64])

    def test_the_page_shows_the_lists_and_the_certificates(self):
        post(self.db, estate_report(certificates=[certificate(renewal={"time": NOW, "result": "renewed"})]))
        page = dash.host_page(self.db, "box", NOW, 45, 14, 30)
        self.assertIn("CRL 4 · CRL of the root 1 · host KRL 2 · user KRL 3", page)
        self.assertIn("renewed", page)


class Log:
    """An issuance log as the issuer writes it, entry by entry."""

    def __init__(self):
        self.lines = []

    def data(self):
        return b"".join(line + b"\n" for line in self.lines)

    def add(self, time_, event, **fields):
        chain = dash.issuance.verify(self.data())
        entry, line = dash.issuance.append_entry(chain, time_, event, fields)
        self.lines.append(line)
        return entry

    def issue(self, type_, name, serial, time_=NOW, not_after=None, fingerprint=None, key=None, **fields):
        return self.add(time_, "issue", type=type_, name=name, serial=serial, fingerprint=fingerprint or serial,
                        key=key or "SHA256:" + serial, not_before=time_, not_after=not_after or time_ + 12 * 7 * 86400,
                        **fields)


def log_issues(db, now):
    return dash.assess_log(db, now, DOMAIN, 30)


class TestIssuanceLog(unittest.TestCase):
    """AUD-2: the chain of the log, the certificates nobody reports, and the notes."""

    def setUp(self):
        self.db = dash.connect(":memory:")
        self.log = Log()
        self.log.add(NOW - 100, "request", kind="enrol", name=f"box.{DOMAIN}", authorised_by="manager:SHA256:m")
        self.log.issue("machine", f"box.{DOMAIN}", SERIAL, NOW - 100, system=f"box.{DOMAIN}", authorised_by="manager:SHA256:m")
        # The first fetch, before which no certificate is judged.
        self.assertIsNone(dash.take_log(self.db, self.log.data(), NOW - 200))

    def test_a_good_log_is_kept_with_its_last_hash(self):
        chain = dash.issuance.verify(self.log.data())
        state = dash.log_state(self.db, NOW, DOMAIN, 30)
        self.assertEqual((state["number"], state["hash"], state["since"]), (2, chain.last_hash, NOW - 200))
        self.assertIsNone(state["broken"])
        self.assertEqual(state["level"], "ok")
        self.assertEqual(state["issues"], [("info", f"{dash.show_date(NOW - 100)}: Enrolled box.{DOMAIN} by manager:SHA256:m")])

    def test_a_broken_chain_is_an_error_until_reset(self):
        edited = self.log.data().replace(b"manager:SHA256:m", b"manager:SHA256:x", 1)
        self.assertIn("entry 2 does not hold the hash", dash.take_log(self.db, edited, NOW))
        level, issues = log_issues(self.db, NOW)
        self.assertEqual(level, "bad")
        self.assertTrue(issues[0][1].startswith("The issuance log is broken: entry 2 does not hold the hash"))

        # The log it kept stays, and a good log does not clear it: only reset-log does.
        self.assertEqual(dash.take_log(self.db, self.log.data(), NOW + 900)[:31], "entry 2 does not hold the hash ")
        self.assertEqual(self.db.execute("SELECT number FROM issuance").fetchone()[0], 2)
        self.assertEqual(log_issues(self.db, NOW + 900)[0], "bad")

        self.db.execute("DELETE FROM issuance")
        self.assertIsNone(dash.take_log(self.db, self.log.data(), NOW + 1800))
        self.assertEqual(log_issues(self.db, NOW + 1800)[0], "ok")

    def test_a_log_that_goes_back_is_an_error(self):
        self.log.issue("host", f"box.{DOMAIN}", "5", NOW, fingerprint="c" * 64, system=f"box.{DOMAIN}")
        self.assertIsNone(dash.take_log(self.db, self.log.data(), NOW))
        shortened = b"".join(line + b"\n" for line in self.log.lines[:-1])
        self.assertIn("entries at the end were removed", dash.take_log(self.db, shortened, NOW + 900))
        self.assertEqual(log_issues(self.db, NOW + 900)[0], "bad")

        # Rewritten from an entry on, with the same length: another hash at the last entry seen.
        db = dash.connect(":memory:")
        dash.take_log(db, self.log.data(), NOW)
        other = Log()
        other.lines = self.log.lines[:2]
        other.issue("host", f"box.{DOMAIN}", "6", NOW, fingerprint="d" * 64)
        self.assertIn("has another hash than seen before", dash.take_log(db, other.data(), NOW + 900))

    def test_a_certificate_no_system_reports_is_an_error_after_a_day(self):
        self.log.issue("login", "erik@fido-a", "9", NOW, fingerprint="e" * 64, authorised_by="manager:SHA256:m")
        dash.take_log(self.db, self.log.data(), NOW)
        post(self.db, estate_report(), now=NOW - 50)

        self.assertEqual(log_issues(self.db, NOW + 86400)[0], "ok")
        level, issues = log_issues(self.db, NOW + 86401)
        self.assertEqual(level, "bad")
        self.assertIn(("bad", f"The login certificate 9 of erik@fido-a, issued {dash.show_date(NOW)}, is used by no system"),
                      issues)

        # Once a system reports it, it is in use, also when it no longer reports it later.
        post(self.db, estate_report("mgr", ssh_certificates=[{"path": "/home/erik/.ssh/id-cert.pub",
                                                              "fingerprint": "e" * 64}]), now=NOW + 90000)
        post(self.db, estate_report("mgr"), now=NOW + 91000)
        self.assertEqual(log_issues(self.db, NOW + 92000)[0], "ok")

    def test_a_certificate_replaced_for_the_same_key_is_not_judged(self):
        """enrol-key issues login and upload certificates that hd-ssh-cert renew replaces before
        any report: a later reported certificate of the same type and key excuses them."""
        self.log.issue("login", "erik@fido-a", "20", NOW, fingerprint="4" * 64, key="SHA256:k",
                       authorised_by="manager:SHA256:m")
        self.log.issue("upload", "erik@fido-a", "21", NOW, fingerprint="5" * 64, key="SHA256:k",
                       authorised_by="manager:SHA256:m")
        self.log.issue("login", "erik@fido-a", "22", NOW + 60, fingerprint="6" * 64, key="SHA256:k",
                       authorised_by="machine:" + SERIAL)
        self.log.issue("upload", "erik@fido-a", "23", NOW + 60, fingerprint="7" * 64, key="SHA256:k",
                       authorised_by="machine:" + SERIAL)
        # A login certificate of another key, issued later, excuses nothing.
        self.log.issue("login", "erik@fido-b", "24", NOW + 60, fingerprint="8" * 64, key="SHA256:other",
                       authorised_by="manager:SHA256:m")
        dash.take_log(self.db, self.log.data(), NOW + 60)
        post(self.db, estate_report(ssh_certificates=[{"path": "/home/erik/.ssh/id-cert.pub", "fingerprint": "6" * 64}]),
             now=NOW + 120)
        bad = [message for level, message in log_issues(self.db, NOW + 2 * 86400)[1] if level == "bad"]
        self.assertEqual(bad, [
            f"The upload certificate 21 of erik@fido-a, issued {dash.show_date(NOW)}, is used by no system",
            f"The upload certificate 23 of erik@fido-a, issued {dash.show_date(NOW + 60)}, is used by no system",
            f"The login certificate 24 of erik@fido-b, issued {dash.show_date(NOW + 60)}, is used by no system"])

        # The upload certificate reported too: the first one is replaced, the later one in use.
        post(self.db, estate_report(ssh_certificates=[{"path": "/home/erik/.ssh/id-cert.pub", "fingerprint": "6" * 64},
                                                      {"path": "/home/erik/.ssh/id-upload-cert.pub", "fingerprint": "7" * 64}]),
             now=NOW + 180)
        bad = [message for level, message in log_issues(self.db, NOW + 2 * 86400)[1] if level == "bad"]
        self.assertEqual(bad, [f"The login certificate 24 of erik@fido-b, issued {dash.show_date(NOW + 60)}, is used by no system"])

    def test_revoked_expired_and_earlier_certificates_are_not_judged(self):
        self.log.issue("machine", f"web.{DOMAIN}", "a1", NOW, system=f"web.{DOMAIN}")
        self.log.add(NOW + 10, "revoke", type="machine", name=f"web.{DOMAIN}", serial="a1", key="SHA256:a1")
        self.log.issue("host", f"web.{DOMAIN}", "7", NOW, fingerprint="b" * 64, system=f"web.{DOMAIN}",
                       public_key="ssh-ed25519 AAAA")
        self.log.add(NOW + 10, "revoke", type="host-key", name=f"web.{DOMAIN}", key="SHA256:7", krl="host")
        self.log.issue("server", f"repo.{DOMAIN}", "a2", NOW - 90 * 86400, not_after=NOW - 86400)
        # Issued before the first fetch of the log.
        self.log.issue("machine", f"old.{DOMAIN}", "a3", NOW - 300, system=f"old.{DOMAIN}")
        dash.take_log(self.db, self.log.data(), NOW)
        post(self.db, estate_report(), now=NOW - 50)
        self.assertEqual(log_issues(self.db, NOW + 2 * 86400)[0], "ok")

    def test_certificates_of_a_host_are_judged_from_its_first_report_of_format_3(self):
        # web still runs an older hd-agent: its certificates wait, with a note.
        post(self.db, agent_report("web"), now=NOW - 50)
        self.log.issue("machine", f"web.{DOMAIN}", "b1", NOW, system=f"web.{DOMAIN}")
        # A login certificate asked for with the machine certificate of web is web's to report.
        self.log.issue("login", "erik@fido-a", "11", NOW, fingerprint="1" * 64, authorised_by="machine:b1")
        dash.take_log(self.db, self.log.data(), NOW)
        post(self.db, estate_report(), now=NOW - 50)
        self.assertIn(("info", "Certificates not judged until these report them with hd-agent: web"),
                      log_issues(self.db, NOW + 2 * 86400)[1])
        self.assertEqual(log_issues(self.db, NOW + 2 * 86400)[0], "ok")

        # Its first report of format 3 comes after they were issued: they are not judged.
        post(self.db, estate_report("web"), now=NOW + 3600)
        self.assertEqual(log_issues(self.db, NOW + 2 * 86400)[0], "ok")
        # One issued after that is.
        self.log.issue("host", f"web.{DOMAIN}", "12", NOW + 7200, fingerprint="2" * 64, system=f"web.{DOMAIN}")
        dash.take_log(self.db, self.log.data(), NOW + 7200)
        self.assertEqual(log_issues(self.db, NOW + 7200 + 86401)[0], "bad")

    def test_certificates_of_a_new_system_are_judged_from_its_enrolment(self):
        # Enrolled after the first fetch, its certificates come before its first report.
        self.log.issue("machine", f"new.{DOMAIN}", "d1", NOW, system=f"new.{DOMAIN}")
        self.log.issue("host", f"new.{DOMAIN}", "13", NOW, fingerprint="3" * 64, system=f"new.{DOMAIN}")
        dash.take_log(self.db, self.log.data(), NOW)
        post(self.db, estate_report(), now=NOW - 50)
        post(self.db, estate_report("new", certificates=[certificate(serial="d1")]), now=NOW + 900)
        self.assertEqual(dict(self.db.execute("SELECT host, since FROM reporting").fetchall()), {"box": 0, "new": 0})
        self.assertEqual([message for level, message in log_issues(self.db, NOW + 86401)[1] if level == "bad"],
                         [f"The host certificate 13 of new.{DOMAIN}, issued {dash.show_date(NOW)}, is used by no system"])

    def test_a_certificate_for_a_system_the_dashboard_never_saw_is_judged(self):
        self.log.issue("machine", f"evil.{DOMAIN}", "c1", NOW, system=f"evil.{DOMAIN}", authorised_by="console")
        dash.take_log(self.db, self.log.data(), NOW)
        self.assertIn(("bad", f"The machine certificate c1 of evil.{DOMAIN}, issued {dash.show_date(NOW)}, "
                              "is used by no system"), log_issues(self.db, NOW + 86401)[1])

    def test_notes_for_enrolments_and_cut_offs(self):
        self.log.add(NOW, "request", kind="cut-off", name=f"box.{DOMAIN}", authorised_by="manager:SHA256:m")
        self.log.add(NOW, "request", kind="enrol-key", key_id="erik@fido-a", authorised_by="manager:SHA256:m")
        dash.take_log(self.db, self.log.data(), NOW)
        post(self.db, estate_report(), now=NOW)
        notes = [message for level, message in log_issues(self.db, NOW)[1] if level == "info"]
        self.assertEqual(notes, [f"{dash.show_date(NOW)}: Cut off box.{DOMAIN} by manager:SHA256:m",
                                 f"{dash.show_date(NOW - 100)}: Enrolled box.{DOMAIN} by manager:SHA256:m"])
        # Older than history_days, they are dropped.
        self.assertEqual(log_issues(self.db, NOW + 31 * 86400)[1], [])

    def test_a_log_that_cannot_be_fetched_is_a_warning_after_an_hour(self):
        stop = threading.Event()

        def fetch():
            stop.set()
            raise OSError("Connection refused")

        with tempfile.TemporaryDirectory() as tmp:
            database = os.path.join(tmp, "dashboard.db")
            db = dash.connect(database)
            dash.take_log(db, self.log.data(), NOW)
            dash.watch_log(database, fetch, 0, stop)
            self.assertEqual(db.execute("SELECT failure FROM issuance").fetchone()[0], "Connection refused")
            checked = db.execute("SELECT checked FROM issuance").fetchone()[0]
            self.assertEqual(log_issues(db, checked + 3600)[0], "ok")
            self.assertIn(("warn", "The issuance log was not fetched for 61 min: Connection refused"),
                          log_issues(db, checked + 3660)[1])
            db.close()

    def test_no_log_yet_is_a_note(self):
        self.assertEqual(log_issues(dash.connect(":memory:"), NOW),
                         ("ok", [("info", f"The issuance log of ca.{DOMAIN} has not been fetched yet")]))

    def test_the_overview_shows_the_log_first(self):
        post(self.db, estate_report())
        page = dash.overview_page(self.db, NOW, 45, 14, domain=DOMAIN)
        self.assertLess(page.index("Issuance log"), page.index('href="/host/box"'))


class TestServer(unittest.TestCase):
    def setUp(self):
        # The databases other tests left open warn when they are collected, which would show in the
        # journal.
        gc.collect()
        self.journal = io.StringIO()
        self.enterContext(unittest.mock.patch("sys.stderr", self.journal))
        self.server = start_server(self)

    def request(self, path, data=None, host="box", files=None):
        """A request with the machine certificate of host, or the key and certificate of files, or
        none with host None. Returns the status and the body, or raises the error of the
        connection."""
        connection = https(self.server.server_port, client_context(host, files))
        try:
            connection.request("POST" if data is not None else "GET", path, data)
            response = connection.getresponse()
            return response.status, response.read().decode()
        finally:
            connection.close()

    def hosts(self):
        db = dash.connect(dash.Handler.database_path)
        try:
            return {row["name"]: row["serial"] for row in db.execute("SELECT name, serial FROM hosts")}
        finally:
            db.close()

    def test_a_report_registers_its_host_and_shows_up_on_the_pages(self):
        status, _ = self.request("/report", json.dumps(healthy()).encode())
        self.assertEqual(status, 200)
        self.assertEqual(self.hosts(), {"box": machine("box")[2]})

        # The pages need no client certificate.
        status, body = self.request("/", host=None)
        self.assertEqual(status, 200)
        self.assertIn('href="/host/box"', body)

        status, body = self.request("/api/hosts", host=None)
        self.assertEqual(json.loads(body)[0]["name"], "box")
        self.assertEqual(json.loads(body)[0]["serial"], machine("box")[2])

        self.assertEqual(self.request("/host/box", host=None)[0], 200)
        self.assertEqual(self.request("/host/other", host=None)[0], 404)

    def test_a_report_without_a_machine_certificate_is_refused(self):
        status, body = self.request("/report", json.dumps(healthy()).encode(), host=None)
        self.assertEqual(status, 403)
        self.assertIn("needs the machine certificate", body)
        self.assertEqual(self.hosts(), {})

    def test_a_report_for_another_host_is_refused(self):
        status, body = self.request("/report", json.dumps(healthy("web")).encode(), host="box")
        self.assertEqual((status, body), (403, "the report is for web, the machine certificate for box\n"))
        self.assertEqual(self.hosts(), {})

    def test_large_reports_and_other_paths_are_refused(self):
        status, _ = self.request("/report", b"x" * (dash.MAX_REPORT_SIZE + 1))
        self.assertEqual(status, 413)
        self.assertEqual(self.request("/elsewhere", b"{}")[0], 404)

    def refused_handshake(self, files, hosts=None):
        """A report with the key and certificate of files that the dashboard refuses in the
        handshake, which leaves the hosts as they are, none unless given. Returns the line of the
        journal."""
        with self.assertRaises((ssl.SSLError, ConnectionError)):
            self.request("/report", json.dumps(healthy()).encode(), files=files)
        time.sleep(0.2)
        self.assertEqual(self.hosts(), hosts or {})
        lines = self.journal.getvalue().splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("TLS handshake failed", lines[0])
        return lines[0]

    def test_a_certificate_of_another_root_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            other = pki_fixture.Pki(tmp)
            files = other.issue(f"box.{DOMAIN}").write(os.path.join(tmp, "box"))
            self.refused_handshake(files)

    def test_a_certificate_for_a_name_outside_the_domain_is_refused(self):
        # The name constraint of the root refuses it in the handshake already.
        with tempfile.TemporaryDirectory() as tmp:
            files = PKI.issue("box.example.net").write(tmp)
            self.refused_handshake(files)

    def test_a_certificate_without_client_auth_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = PKI.issue(f"box.{DOMAIN}", "server").write(tmp)
            self.refused_handshake(files)

    def test_an_expired_certificate_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            now = int(time.time())
            files = PKI.issue(f"box.{DOMAIN}", not_before=now - 7200, not_after=now - 3600).write(tmp)
            self.assertIn("expired", self.refused_handshake(files))

    def test_a_revoked_certificate_is_refused_after_the_new_crl(self):
        with tempfile.TemporaryDirectory() as tmp:
            issued = PKI.issue(f"box.{DOMAIN}")
            files = issued.write(tmp)
            self.assertEqual(self.request("/report", json.dumps(healthy()).encode(), files=files)[0], 200)

            PKI.revoke(issued.serial)
            # The context the dashboard has still knows the CRL of before.
            self.assertEqual(self.request("/report", json.dumps(healthy()).encode(), files=files)[0], 200)

            self.assertTrue(self.server.reload())
            self.assertIn("revoked", self.refused_handshake(files, {"box": issued.serial}))
            # Other systems still report, and the pages stay open.
            self.assertEqual(self.request("/report", json.dumps(healthy("web")).encode(), host="web")[0], 200)
            self.assertEqual(self.request("/", host=None)[0], 200)

            # The card of the system stays, cut off, as its own CRL lists its serial (REV-12).
            hosts = {host["name"]: host for host in json.loads(self.request("/api/hosts", host=None)[1])}
            self.assertTrue(hosts["box"]["cut_off"])
            self.assertFalse(hosts["web"]["cut_off"])
            self.assertIn(["bad", f"Cut off: its machine certificate {issued.serial} is revoked"], hosts["box"]["issues"])

    def test_the_serials_in_the_crl_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            pki = pki_fixture.Pki(tmp)
            self.assertEqual(dash.revoked_serials(pki.crl_file()), frozenset())
            serial = pki.issue(f"box.{DOMAIN}").serial
            pki.revoke(serial)
            self.assertEqual(dash.revoked_serials(pki.crl_file()), {serial})
            self.assertEqual(dash.revoked_serials(os.path.join(tmp, "missing.pem")), frozenset())

    def test_the_issuance_log_is_fetched_from_ca_over_tls_and_shown_in_the_api(self):
        log = Log()
        log.add(NOW, "request", kind="enrol", name=f"box.{DOMAIN}", authorised_by="manager:SHA256:m")
        data = log.data()

        class Ca(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200 if self.path == "/log" else 404)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            key, certificate = PKI.issue(f"ca.{DOMAIN}", "server").write(tmp)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(certificate, key)
            ca = http.server.HTTPServer(("127.0.0.1", 0), Ca)
            ca.socket = context.wrap_socket(ca.socket, server_side=True)
            threading.Thread(target=ca.serve_forever, daemon=True).start()
            self.addCleanup(ca.server_close)
            self.addCleanup(ca.shutdown)

            def fetch():
                return dash.estate.Issuer(DOMAIN, dash.estate.tls_context(PKI.root_file()), "127.0.0.1",
                                          ca.server_port).get(dash.LOG_PATH)

            stop = threading.Event()
            dash.watch_log(dash.Handler.database_path, lambda: (stop.set(), fetch())[1], 0, stop)

        state = json.loads(self.request("/api/log", host=None)[1])
        self.assertEqual((state["number"], state["hash"]), (1, dash.issuance.verify(data).last_hash))
        self.assertIn("Issuance log", self.request("/", host=None)[1])

        # A server of another root is never asked: the estate root alone is trusted.
        with tempfile.TemporaryDirectory() as tmp:
            other = pki_fixture.Pki(tmp)
            with self.assertRaises(ssl.SSLCertVerificationError):
                dash.estate.Issuer(DOMAIN, dash.estate.tls_context(other.root_file()), "127.0.0.1",
                                   ca.server_port).get(dash.LOG_PATH)

    def test_a_failed_reload_keeps_the_context(self):
        files = tls_files()
        broken = dash.TlsFiles(files.key, files.certificate, os.path.join(SERVER_DIR, "missing.pem"), files.crl)
        self.server.files = broken
        self.assertFalse(self.server.reload())
        self.assertIn("kept the TLS context", self.journal.getvalue())
        self.assertEqual(self.request("/report", json.dumps(healthy()).encode())[0], 200)

    def test_without_the_crl_file_no_crl_is_checked(self):
        files = tls_files()
        context = dash.make_context(dash.TlsFiles(files.key, files.certificate, files.root,
                                                  os.path.join(SERVER_DIR, "missing.pem")))
        self.assertFalse(context.verify_flags & ssl.VERIFY_CRL_CHECK_CHAIN)
        self.assertTrue(dash.make_context(files).verify_flags & ssl.VERIFY_CRL_CHECK_CHAIN)
        self.assertEqual(dash.make_context(files).minimum_version, ssl.TLSVersion.TLSv1_3)

    def test_jobs_go_from_the_manager_to_the_agent(self):
        dash.Handler.config["manager_keys"] = [MANAGER_KEY]
        status, body = self.request("/report", json.dumps(agent_report()).encode())
        self.assertEqual((status, json.loads(body)), (200, {"jobs": [], "open": []}))

        # A manager sends its jobs without a client certificate (EST-7).
        first = signed(1)
        self.assertEqual(self.request("/jobs", json.dumps([first]).encode(), host=None), (200, "stored jobs 1\n"))
        self.assertEqual(self.request("/jobs", json.dumps([first]).encode(), host=None)[0], 409)
        self.assertEqual(self.request("/jobs", json.dumps([signed(2, key=OTHER)]).encode(), host=None)[0], 403)
        self.assertEqual(self.request("/jobs", b"[", host=None)[0], 400)
        self.assertEqual(self.request("/jobs", json.dumps([signed(2, host="nope")]).encode(), host=None)[0], 422)
        self.assertEqual(self.request("/jobs", json.dumps([signed(job.sequence_at(int(time.time()) + 600))]).encode(),
                                      host=None)[0], 400)
        self.assertEqual(self.request("/sequence", host=None)[0], 404)

        status, body = self.request("/report", json.dumps(agent_report()).encode())
        self.assertEqual(json.loads(body), {"jobs": [first], "open": [1]})

        jobs = json.loads(self.request("/api/jobs", host=None)[1])
        self.assertEqual([(value["sequence"], value["host"], value["state"]) for value in jobs], [(1, "box", "waiting")])
        self.assertEqual(json.loads(self.request("/api/hosts", host=None)[1])[0]["format"], 2)

    def test_a_malformed_report_leaves_the_pages_working(self):
        self.request("/report", json.dumps(healthy("good")).encode(), host="good")
        report = healthy()
        report.update(pools=[1], hyprdebian="x", os={"boot_time": 1e20})
        self.assertEqual(self.request("/report", json.dumps(report).encode())[0], 200)

        status, body = self.request("/", host=None)
        self.assertEqual(status, 200)
        self.assertIn('href="/host/good"', body)
        self.assertEqual(self.request("/host/box", host=None)[0], 200)

        status, body = self.request("/api/hosts", host=None)
        self.assertEqual(status, 200)
        self.assertEqual(sorted(host["name"] for host in json.loads(body)), ["box", "good"])

        nan = b'{"format": 1, "host": "box", "load": [NaN]}'
        self.assertEqual(self.request("/report", nan)[0], 400)

    def test_plain_http_gets_no_answer(self):
        connection = socket.create_connection(("127.0.0.1", self.server.server_port), timeout=10)
        with connection:
            connection.sendall(b"GET / HTTP/1.0\r\n\r\n")
            data = b""
            with contextlib.suppress(ConnectionResetError):
                while chunk := connection.recv(65536):
                    data += chunk
        self.assertNotIn(b"HTTP/", data)


class TestConnections(unittest.TestCase):
    """The read timeout, the deadline and the cap on connections, with small values, over TLS. The
    journal is the standard error of the server, which is captured."""

    def start(self, read_seconds, connection_seconds, max_connections=64):
        gc.collect()
        self.journal = io.StringIO()
        stderr = unittest.mock.patch("sys.stderr", self.journal)
        stderr.start()
        self.addCleanup(stderr.stop)
        self.server = start_server(self, read_seconds, connection_seconds, max_connections)

    def connect_plain(self):
        connection = socket.create_connection(("127.0.0.1", self.server.server_port), timeout=10)
        self.addCleanup(connection.close)
        return connection

    def connect(self):
        """A connection with the machine certificate of box, after the handshake."""
        connection = client_context("box").wrap_socket(self.connect_plain(), server_hostname=f"dash.{DOMAIN}")
        self.addCleanup(connection.close)
        return connection

    def request(self, body=None):
        """A report of a host as an HTTP request, whole."""
        body = json.dumps(healthy()).encode() if body is None else body
        return f"POST /report HTTP/1.0\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body

    def reply(self, connection):
        """Everything the server sends until it closes the connection: b"" when it closes it
        without a reply."""
        data = b""
        try:
            while chunk := connection.recv(65536):
                data += chunk
        except (ConnectionResetError, ssl.SSLError):
            pass

        return data

    def closed_after(self, connection):
        """Waits until the server closes the connection; returns the reply and the seconds it
        took."""
        start = time.monotonic()
        data = self.reply(connection)
        return data, time.monotonic() - start

    def report_arrives(self):
        connection = self.connect()
        connection.sendall(self.request())
        self.assertTrue(self.reply(connection).startswith(b"HTTP/1.0 200 "))

    def journal_lines(self):
        # The handler logs from its own thread; wait until it is done.
        time.sleep(0.2)
        return self.journal.getvalue().splitlines()

    def test_a_connection_that_sends_nothing_is_closed_after_the_read_timeout(self):
        self.start(1, 30)
        data, seconds = self.closed_after(self.connect())

        self.assertEqual(data, b"")
        self.assertTrue(0.8 < seconds < 3, seconds)
        lines = self.journal_lines()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("after 1 s without data", lines[0])
        self.report_arrives()

    def test_a_handshake_that_never_comes_is_cut_off_at_the_deadline(self):
        # Without a read timeout, only the deadline ends the handshake (EST-8).
        self.start(0, 2)
        data, seconds = self.closed_after(self.connect_plain())

        self.assertEqual(data, b"")
        self.assertTrue(1.8 < seconds < 4, seconds)
        lines = self.journal_lines()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("deadline of 2 s", lines[0])
        self.assertNotIn("Traceback", self.journal.getvalue())
        self.report_arrives()

    def test_a_handshake_sent_one_byte_at_a_time_is_cut_off_at_the_deadline(self):
        # ssl gives the whole handshake one read timeout; without one, the deadline ends it.
        self.start(0, 2)
        hello = ssl.MemoryBIO()
        client = client_context("box").wrap_bio(ssl.MemoryBIO(), hello, server_hostname=f"dash.{DOMAIN}")
        with contextlib.suppress(ssl.SSLWantReadError):
            client.do_handshake()
        data = hello.read()

        connection = self.connect_plain()
        start = time.monotonic()
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            for byte in data:
                connection.sendall(bytes([byte]))
                time.sleep(0.2)
                if time.monotonic() - start > 10:
                    break

        self.assertTrue(time.monotonic() - start < 4)
        self.assertEqual(self.reply(connection), b"")
        lines = self.journal_lines()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("deadline of 2 s", lines[0])
        self.report_arrives()

    def test_a_handshake_that_stops_hits_the_read_timeout(self):
        self.start(1, 30)
        connection = self.connect_plain()
        connection.sendall(b"\x16\x03\x01")
        data, seconds = self.closed_after(connection)

        self.assertEqual(data, b"")
        self.assertTrue(0.8 < seconds < 3, seconds)
        lines = self.journal_lines()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("TLS handshake failed", lines[0])

    def test_a_body_sent_one_byte_at_a_time_is_cut_off_at_the_deadline(self):
        self.start(1, 2)
        connection = self.connect()
        request = self.request()
        start = time.monotonic()
        try:
            for byte in request:
                connection.sendall(bytes([byte]))
                time.sleep(0.2)
                if time.monotonic() - start > 10:
                    break
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
            pass

        seconds = time.monotonic() - start
        self.assertEqual(self.reply(connection), b"")
        self.assertTrue(1.8 < seconds < 4, seconds)
        lines = self.journal_lines()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("deadline of 2 s", lines[0])
        self.assertNotIn("Traceback", self.journal.getvalue())

        # Nothing of the cut off report was stored.
        db = dash.connect(dash.Handler.database_path)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM hosts").fetchone()[0], 0)
        db.close()
        self.report_arrives()

    def test_the_deadline_also_cuts_off_slow_headers(self):
        self.start(1, 2)
        connection = self.connect()
        connection.sendall(b"GET / HTTP/1.0\r\n")
        start = time.monotonic()
        try:
            while time.monotonic() - start < 10:
                connection.sendall(b"X")
                time.sleep(0.2)
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
            pass

        self.assertTrue(time.monotonic() - start < 4)
        self.assertEqual(self.reply(connection), b"")
        lines = self.journal_lines()
        self.assertEqual(len(lines), 1, lines)
        self.report_arrives()

    def test_0_disables_the_read_timeout(self):
        self.start(0, 5)
        connection = self.connect()
        time.sleep(2)
        connection.sendall(self.request())

        self.assertTrue(self.reply(connection).startswith(b"HTTP/1.0 200 "))
        self.assertEqual(self.journal_lines(), [])

    def test_0_disables_the_deadline(self):
        self.start(1, 0)
        connection = self.connect()
        request = self.request()
        start = time.monotonic()
        chunk = len(request) // 8 + 1
        for offset in range(0, len(request), chunk):
            connection.sendall(request[offset:offset + chunk])
            time.sleep(0.4)

        self.assertTrue(time.monotonic() - start > 3)
        self.assertTrue(self.reply(connection).startswith(b"HTTP/1.0 200 "))
        self.assertEqual(self.journal_lines(), [])

    def test_connections_beyond_the_cap_are_closed_while_the_others_are_served(self):
        self.start(5, 10, max_connections=2)
        held = [self.connect(), self.connect()]

        data, seconds = self.closed_after(self.connect_plain())
        self.assertEqual(data, b"")
        self.assertTrue(seconds < 1, seconds)

        for connection in held:
            connection.sendall(self.request())
            self.assertTrue(self.reply(connection).startswith(b"HTTP/1.0 200 "))

        # The slots are free again once the threads of the held connections are done.
        time.sleep(0.2)
        self.report_arrives()
        self.report_arrives()
        self.assertEqual(self.journal_lines(), [])


class TestCommands(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = os.path.join(self.tmp.name, "config.json")
        with open(self.config, "w") as f:
            json.dump({"hd-dashboard": {"port": 18080}}, f)
        self.database = os.path.join(self.tmp.name, "dashboard.db")

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, *args):
        argv = sys.argv
        sys.argv = ["hd-dashboard", "--config", self.config, "--database", self.database] + list(args)
        try:
            return dash.main()
        finally:
            sys.argv = argv

    def test_forget_removes_the_host_its_history_and_its_jobs(self):
        db = dash.connect(self.database)
        post(db, healthy())
        send_jobs(db, signed(1))
        db.close()

        self.assertEqual(self.run_main("forget", "box"), 0)
        self.assertEqual(self.run_main("forget", "box"), 1)

        db = dash.connect(self.database)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM hosts").fetchone()[0], 0)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM history").fetchone()[0], 0)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)
        self.assertEqual(dash.highest_sequence(db), 1)

    def test_forget_clears_the_firmware_key_pin(self):
        db = dash.connect(self.database)
        post(db, estate_report())
        post(db, estate_report(firmware_keys="b" * 64))
        self.assertIn("Firmware keys changed", " ".join(message for _, message in issues_of(db)))
        db.close()

        self.assertEqual(self.run_main("forget", "box"), 0)

        db = dash.connect(self.database)
        post(db, estate_report(firmware_keys="b" * 64), now=NOW + 900)
        self.assertEqual(db.execute("SELECT pin FROM hosts").fetchone()[0], "b" * 64)
        self.assertEqual(issues_of(db, now=NOW + 900), [])
        # When it first reported its certificates stays.
        self.assertEqual(db.execute("SELECT since FROM reporting").fetchone()[0], 0)
        db.close()

    def test_reset_log_forgets_the_log(self):
        db = dash.connect(self.database)
        log = Log()
        log.add(NOW, "request", kind="enrol", name=f"box.{DOMAIN}", authorised_by="manager:SHA256:m")
        dash.take_log(db, log.data() + b"not json\n", NOW)
        db.close()

        db = dash.connect(self.database)
        post(db, estate_report())
        db.close()

        self.assertEqual(self.run_main("reset-log"), 0)

        db = dash.connect(self.database)
        self.assertIsNone(db.execute("SELECT 1 FROM issuance").fetchone())
        self.assertEqual(dash.newest_lists(db), {})
        self.assertIsNone(dash.take_log(db, log.data(), NOW + 900))
        db.close()
        self.assertEqual(self.run_main("reset-log"), 0)

    def test_commands_do_not_make_the_database(self):
        self.assertEqual(self.run_main("hosts"), 1)
        self.assertEqual(self.run_main("forget", "box"), 1)
        self.assertFalse(os.path.exists(self.database))

    def test_wrong_settings_stop_the_command(self):
        with open(self.config, "w") as f:
            json.dump({"hd-dashboard": {"port": "x"}}, f)

        self.assertEqual(self.run_main("serve"), 1)


if __name__ == '__main__':
    unittest.main()
