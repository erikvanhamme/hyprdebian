# Tests for hd-manager, the manager of the jobs of the package hd-manager: the settings, the times
# of --at and --expires, picking the hosts, and scheduling jobs against a local test dashboard, the
# hd-dashboard of this repository on a free local port: for hosts and for all, sequence numbers
# from the clock, a sequence number that another manager takes, and a dashboard that has seen a
# number ahead of the clock. The jobs are signed with test keys made in a temporary directory, and
# HOME is a temporary directory too. Also the passphrase of the manager key: hd-manager key refuses
# a new key without one, and a key that opens without one, but for a key on a security key, gives a
# warning.

import contextlib
import datetime
import importlib.machinery
import importlib.util
import base64
import io
import json
import os
import socket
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
HD_MANAGER = os.path.join(PACKAGES_DIR, 'hd-manager', 'hd-manager')
HD_DASHBOARD = os.path.join(PACKAGES_DIR, 'hd-dashboard', 'hd-dashboard')

DOMAIN = pki_fixture.DOMAIN


def load(name, path):
    # The programs have no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


manager = load('hd_manager', HD_MANAGER)
dash = load('hd_dashboard', HD_DASHBOARD)
job = manager.job

KEYS = tempfile.TemporaryDirectory()


def make_key(name):
    """Makes an Ed25519 key without a passphrase. Returns the path of the private key and the
    public key."""
    path = os.path.join(KEYS.name, name)
    subprocess.run([job.SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", path], check=True)
    with open(path + ".pub") as f:
        return path, f.read().strip()


MANAGER, MANAGER_KEY = make_key("manager")
# The signing itself, for the jobs of the other manager, when a test replaces job.sign_all.
SIGN_ALL = job.sign_all
# The clock of the sequence numbers, which the tests of scheduling replace.
CLOCK = manager.clock
OTHER, OTHER_KEY = make_key("other")

DASHBOARD_DEFAULTS = {"listen": "127.0.0.1", "port": 443, "stale_minutes": 45, "offline_days": 14,
                      "history_days": 30, "hardening_exceptions": {}, "manager_keys": [MANAGER_KEY, OTHER_KEY]}


# The test estate: the root, the server certificate of dash, and the files of the TLS context of
# the test dashboard.
PKI_DIR = tempfile.TemporaryDirectory()
PKI = pki_fixture.Pki(os.path.join(PKI_DIR.name, "ca"))
SERVER_KEY, SERVER_CERTIFICATE = PKI.issue(f"dash.{DOMAIN}", "server").write(os.path.join(PKI_DIR.name, "server"))
TLS_FILES = dash.TlsFiles(SERVER_KEY, SERVER_CERTIFICATE, PKI.root_file(), PKI.crl_file())


def peer(host):
    """The machine certificate of host, as getpeercert() gives it to the dashboard."""
    name = f"{host}.{DOMAIN}"
    return {"subject": ((("commonName", name),),), "subjectAltName": (("DNS", name),), "serialNumber": "1A"}


def report(host, format=2):
    """A short report of hd-agent, format 2, or of hd-report, format 1."""
    value = {"format": format, "host": host, "hyprdebian": {"version": "1.93", "suite": "unstable"}}
    if format >= 2:
        value["jobs"] = []
    return value


class Home(unittest.TestCase):
    """A temporary HOME, for the settings."""

    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        patcher = unittest.mock.patch.dict(os.environ, {"HOME": self.home.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.home.cleanup)

    def write_config(self, settings):
        os.makedirs(os.path.dirname(manager.config_file()))
        with open(manager.config_file(), "w") as f:
            json.dump({"hd-manager": settings}, f)


class TestSettings(Home):
    def test_defaults(self):
        self.assertEqual(manager.load_config(),
                         {"key": f"{self.home.name}/.ssh/hd-manager", "manager_keys": [], "anchors": "/etc/hyprdebian/ca",
                          "key_handles": []})

    def test_settings_of_the_user(self):
        # A url of older settings is left alone: the dashboard comes from the estate domain.
        self.write_config({"url": "http://dash.example/", "key": "~/keys/manager", "manager_keys": [MANAGER_KEY],
                           "anchors": "~/anchors", "key_handles": ["~/.ssh/id_ed25519_sk"]})
        self.assertEqual(manager.load_config(), {"key": f"{self.home.name}/keys/manager",
                                                 "manager_keys": [MANAGER_KEY], "anchors": f"{self.home.name}/anchors",
                                                 "key_handles": [f"{self.home.name}/.ssh/id_ed25519_sk"]})

    def test_the_dashboard_of_the_domain(self):
        with tempfile.TemporaryDirectory() as tmp:
            pki_fixture.Pki(tmp)
            target = manager.dashboard({"anchors": tmp}, "example.net")
            self.assertEqual((target.url(), target.port), ("https://dash.example.net/", 443))
            self.assertEqual(target.context.minimum_version, manager.ssl.TLSVersion.TLSv1_3)
            with self.assertRaisesRegex(manager.Failure, "has no estate-root.pem"):
                manager.dashboard({"anchors": os.path.join(tmp, "missing")}, "example.net")

    def test_wrong_settings(self):
        defaults = {"key": "~/.ssh/hd-manager"}
        for config in [{"hd-manager": []}, {"hd-manager": {"key": ""}},
                       {"hd-manager": {"key": None}}, {"hd-manager": {"manager_keys": "x"}},
                       {"hd-manager": {"manager_keys": ["ssh-rsa AAAA"]}}, {"hd-manager": {"anchors": ""}},
                       {"hd-manager": {"key_handles": "x"}}, {"hd-manager": {"key_handles": [""]}}]:
            with self.subTest(config=config), self.assertRaises(manager.Failure):
                manager.parse_config(config, defaults)


class TestTimes(unittest.TestCase):
    NOW = int(datetime.datetime(2026, 11, 18, 12, 0).timestamp())

    def test_time_of_day_is_the_next_one(self):
        self.assertEqual(manager.parse_time("13:30", self.NOW), int(datetime.datetime(2026, 11, 18, 13, 30).timestamp()))
        self.assertEqual(manager.parse_time("3:00", self.NOW), int(datetime.datetime(2026, 11, 19, 3, 0).timestamp()))
        self.assertEqual(manager.parse_time("12:00", self.NOW), int(datetime.datetime(2026, 11, 19, 12, 0).timestamp()))

    def test_dates(self):
        self.assertEqual(manager.parse_time("2026-11-20 03:00", self.NOW),
                         int(datetime.datetime(2026, 11, 20, 3, 0).timestamp()))
        self.assertEqual(manager.parse_time("2026-11-20", self.NOW), int(datetime.datetime(2026, 11, 20).timestamp()))
        self.assertEqual(manager.parse_time("2026-11-20T03:00+00:00", self.NOW),
                         int(datetime.datetime(2026, 11, 20, 3, 0, tzinfo=datetime.timezone.utc).timestamp()))

    def test_no_times(self):
        for text in ["25:00", "12:60", "tomorrow", "", "+2h"]:
            with self.subTest(text=text), self.assertRaises(manager.Failure):
                manager.parse_time(text, self.NOW)


class TestPickHosts(unittest.TestCase):
    # web runs the hd-agent of format 3, with the parts of the estate.
    HOSTS = [{"name": "web", "format": 3}, {"name": "box", "format": 2}, {"name": "old", "format": 1}]

    def test_all_is_every_host_of_hd_agent(self):
        self.assertEqual(manager.pick_hosts(self.HOSTS, ["all"]), ["box", "web"])
        self.assertEqual(manager.pick_hosts(self.HOSTS + [{"name": "odd", "format": "3"}], ["all"]), ["box", "web"])

    def test_named_hosts(self):
        self.assertEqual(manager.pick_hosts(self.HOSTS, ["web", "box", "web"]), ["web", "box"])

    def test_refused_hosts(self):
        for targets, message in [(["old"], "still runs hd-report"), (["box", "nope"], "does not know nope"),
                                 (["all", "box"], "all cannot")]:
            with self.subTest(targets=targets), self.assertRaisesRegex(manager.Failure, message):
                manager.pick_hosts(self.HOSTS, targets)

        with self.assertRaisesRegex(manager.Failure, "no system that runs hd-agent"):
            manager.pick_hosts([{"name": "old", "format": 1}], ["all"])


class TestScheduling(Home):
    """Scheduling against a local test dashboard, which knows box and web, which run hd-agent,
    and old, which still runs hd-report."""

    def setUp(self):
        super().setUp()
        self.database = os.path.join(self.home.name, "dashboard.db")
        db = dash.connect(self.database)
        for value in [report("box"), report("web"), report("old", format=1)]:
            dash.accept_report(db, json.dumps(value).encode(), peer(value["host"]), DOMAIN, "127.0.0.1",
                               int(time.time()), 30)
        db.close()

        dash.Handler.config = dict(DASHBOARD_DEFAULTS)
        dash.Handler.database_path = self.database
        # The lines of the dashboard for the jobs it stores and refuses stay out of the output.
        patcher = unittest.mock.patch.object(dash.Handler, "log_message", lambda handler, format, *args: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        # The read timeout, the deadline and the most connections of the defaults of hd-dashboard.
        server = dash.Server(("127.0.0.1", 0), dash.Handler, 10, 30, 64, TLS_FILES, DOMAIN)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_port
        self.settings = {"key": MANAGER, "anchors": PKI.directory}
        # The dashboard of the estate domain, at 127.0.0.1, checked by its name against the root.
        self.target = manager.dashboard(self.settings, DOMAIN)
        self.target.address, self.target.port = "127.0.0.1", self.port
        patcher = unittest.mock.patch.object(manager, "dashboard", lambda settings, domain=None: self.target)
        patcher.start()
        self.addCleanup(patcher.stop)
        # The clock of the manager, in microseconds, stands still unless a test moves it.
        self.now = job.sequence_at(int(time.time()))
        patcher = unittest.mock.patch.object(manager, "clock", lambda: self.now)
        patcher.start()
        self.addCleanup(patcher.stop)
        # The test keys have no passphrase, as ssh-keygen would ask for it; the warnings about that
        # are noted here, not printed.
        self.warn = unittest.mock.Mock()
        patcher = unittest.mock.patch.object(manager, "warn_without_passphrase", self.warn)
        patcher.start()
        self.addCleanup(patcher.stop)

    def stored(self):
        """The jobs on the dashboard, as (sequence, host, state)."""
        db = dash.connect(self.database)
        try:
            return [(value["sequence"], value["host"], value["state"]) for value in dash.load_jobs(db)]
        finally:
            db.close()

    def store_other(self, sequence, host="box"):
        """Stores a job of another manager on the dashboard."""
        now = int(time.time())
        signed = SIGN_ALL([{"sequence": sequence, "host": host, "command": "upgrade", "not_before": now,
                            "expires": now + 3600}], OTHER)[0]
        db = dash.connect(self.database)
        try:
            dash.accept_jobs(db, json.dumps([signed]).encode(), [OTHER_KEY], now)
        finally:
            db.close()

    def test_scheduling_for_hosts(self):
        before = int(time.time())
        now = self.now
        jobs = manager.schedule(self.settings, "upgrade", ["web", "box"])

        self.assertEqual([(value["sequence"], value["host"]) for value in jobs], [(now, "web"), (now + 1, "box")])
        self.assertEqual(self.stored(), [(now, "web", "waiting"), (now + 1, "box", "waiting")])
        self.assertGreaterEqual(jobs[0]["not_before"], before)
        self.assertEqual(jobs[0]["expires"], jobs[0]["not_before"] + 86400)

    def test_the_numbers_are_the_time_of_signing_in_microseconds(self):
        times = []

        def sign(jobs, key):
            times.append(time.time_ns() // 1000)
            return SIGN_ALL(jobs, key)

        before = time.time_ns() // 1000
        with unittest.mock.patch.object(manager, "clock", CLOCK), unittest.mock.patch.object(job, "sign_all", sign):
            jobs = manager.schedule(self.settings, "upgrade", ["web", "box"])

        self.assertGreaterEqual(jobs[0]["sequence"], before)
        self.assertLessEqual(jobs[0]["sequence"], times[0])
        self.assertEqual(jobs[1]["sequence"], jobs[0]["sequence"] + 1)

    def test_signing_checks_the_passphrase(self):
        manager.schedule(self.settings, "upgrade", ["web", "box"])
        self.warn.assert_called_once_with(MANAGER)

    def test_scheduling_at_a_time(self):
        now = int(time.time())
        at = time.strftime("%Y-%m-%d %H:%M", time.localtime(now + 7200))
        until = time.strftime("%Y-%m-%d %H:%M", time.localtime(now + 3 * 86400))
        jobs = manager.schedule(self.settings, "upgrade", ["box"], at=at, expires=until)

        self.assertEqual(jobs[0]["not_before"], int(datetime.datetime.fromisoformat(at).timestamp()))
        self.assertEqual(jobs[0]["expires"], int(datetime.datetime.fromisoformat(until).timestamp()))

        with self.assertRaisesRegex(manager.Failure, "is in the past"):
            manager.schedule(self.settings, "upgrade", ["box"], at="2026-01-01 03:00")
        with self.assertRaisesRegex(manager.Failure, "is not after"):
            manager.schedule(self.settings, "upgrade", ["box"], at=until, expires=at)

    def test_scheduling_for_all_leaves_out_hd_report(self):
        jobs = manager.schedule(self.settings, "upgrade", ["all"])

        self.assertEqual(self.stored(), [(self.now, "box", "waiting"), (self.now + 1, "web", "waiting")])
        self.assertEqual([value["host"] for value in jobs], ["box", "web"])

    def test_scheduling_a_reboot(self):
        first = self.now
        for targets, hosts in ((["web"], ["web"]), (["all"], ["box", "web"])):
            with self.subTest(targets=targets):
                self.now += 1000000
                jobs = manager.schedule(self.settings, "reboot", targets)

                self.assertEqual([(value["host"], value["command"]) for value in jobs],
                                 [(host, "reboot") for host in hosts])
                self.assertEqual(jobs[0]["expires"], jobs[0]["not_before"] + 86400)

        self.assertEqual(self.stored(), [(first + 1000000, "web", "waiting"), (first + 2000000, "box", "waiting"),
                                         (first + 2000001, "web", "waiting")])

    def test_host_with_hd_report_is_refused(self):
        with self.assertRaisesRegex(manager.Failure, "old still runs hd-report"):
            manager.schedule(self.settings, "upgrade", ["box", "old"])

        self.assertEqual(self.stored(), [])

    def test_taken_sequence_number_is_signed_again(self):
        calls = []
        now = self.now

        def sign_and_collide(jobs, key):
            # Another manager stores a job with the first number while this one signs; then the
            # clock moves on by a millisecond.
            calls.append([value["sequence"] for value in jobs])
            if len(calls) == 1:
                self.store_other(jobs[0]["sequence"])
                self.now += 1000
            return SIGN_ALL(jobs, key)

        with unittest.mock.patch.object(job, "sign_all", sign_and_collide), \
                contextlib.redirect_stderr(io.StringIO()) as stderr:
            jobs = manager.schedule(self.settings, "upgrade", ["box", "web"])

        self.assertEqual(calls, [[now, now + 1], [now + 1000, now + 1001]])
        self.assertEqual([value["sequence"] for value in jobs], [now + 1000, now + 1001])
        self.assertEqual(self.stored(), [(now, "box", "waiting"), (now + 1000, "box", "waiting"),
                                         (now + 1001, "web", "waiting")])
        self.assertIn("Signing again with new numbers", stderr.getvalue())

    def test_a_number_ahead_of_the_clock_stops(self):
        # Another manager, whose clock is a minute ahead of this one, stored a job.
        self.store_other(self.now + 60000000)
        calls = []

        def sign(jobs, key):
            calls.append(jobs)
            return SIGN_ALL(jobs, key)

        with unittest.mock.patch.object(job, "sign_all", sign), \
                self.assertRaisesRegex(manager.Failure, f"has seen sequence number {self.now + 60000000}, which is "
                                       "ahead of the clock of this system: its clock is behind"):
            manager.schedule(self.settings, "upgrade", ["box"])

        self.assertEqual(len(calls), 1)
        self.assertEqual(self.stored(), [(self.now + 60000000, "box", "waiting")])

    def test_the_counter_of_before_is_neither_read_nor_written(self):
        counter = os.path.join(self.home.name, ".local", "state", "hd-manager", "sequence")
        os.makedirs(os.path.dirname(counter))
        with open(counter, "w") as f:
            f.write("not a number\n")

        jobs = manager.schedule(self.settings, "upgrade", ["box"])

        self.assertEqual(jobs[0]["sequence"], self.now)
        with open(counter) as f:
            self.assertEqual(f.read(), "not a number\n")

    def test_without_a_counter_none_is_written(self):
        manager.schedule(self.settings, "upgrade", ["box"])

        self.assertFalse(os.path.exists(os.path.join(self.home.name, ".local")))

    def test_dashboard_refusal_stops(self):
        # A dashboard without the key of this manager.
        dash.Handler.config["manager_keys"] = [OTHER_KEY]

        with self.assertRaisesRegex(manager.Failure, "403"):
            manager.schedule(self.settings, "upgrade", ["box"])

    def test_a_dashboard_of_another_root_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            other = pki_fixture.Pki(tmp)
            self.target = manager.Dashboard(DOMAIN, manager.estate.tls_context(other.root_file()), "127.0.0.1", self.port)
            with self.assertRaisesRegex(manager.Failure, "has a certificate that the estate root does not verify"):
                manager.schedule(self.settings, "upgrade", ["box"])
        self.assertEqual(self.stored(), [])

    def test_an_unreachable_dashboard(self):
        listener = socket.create_server(("127.0.0.1", 0))
        self.target.port = listener.getsockname()[1]
        listener.close()
        with self.assertRaisesRegex(manager.Failure, f"Unable to reach the dashboard at https://dash.{DOMAIN}/"):
            manager.list_jobs(self.settings)

    def test_jobs_are_listed(self):
        manager.schedule(self.settings, "upgrade", ["all"])

        with contextlib.redirect_stdout(io.StringIO()) as out:
            manager.list_jobs(self.settings, "web")
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].split()[:4] == ["SEQUENCE", "HOST", "COMMAND", "STATE"])
        self.assertEqual(lines[1].split()[:4], [str(self.now + 1), "web", "upgrade", "waiting"])

        with contextlib.redirect_stdout(io.StringIO()) as out:
            manager.list_jobs(self.settings, "old")
        self.assertEqual(out.getvalue(), "No jobs.\n")

    def test_commands(self):
        self.write_config({"key": MANAGER, "anchors": PKI.directory})

        def run_main(*args):
            with unittest.mock.patch.object(sys, "argv", ["hd-manager"] + list(args)), \
                    contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                return manager.main(), out.getvalue(), err.getvalue()

        # The cross-check of the issuance log, which test_log_check.py tests against an issuer,
        # runs before schedule, and not before jobs or key.
        check = unittest.mock.Mock()
        for patcher in [unittest.mock.patch.object(manager, "check_log", check),
                        unittest.mock.patch.object(manager, "estate_domain", lambda: DOMAIN),
                        unittest.mock.patch.object(manager, "Issuer", unittest.mock.Mock())]:
            patcher.start()
            self.addCleanup(patcher.stop)

        status, out, _ = run_main("schedule", "upgrade", "box")
        self.assertEqual(status, 0)
        self.assertEqual(check.call_count, 1)
        self.assertEqual(check.call_args.kwargs, {"strict": True, "all_hosts": False, "skip_dashboard": False})
        self.assertTrue(out.startswith(f"Stored job {self.now}: upgrade on box, from "))

        status, _, err = run_main("schedule", "upgrade", "old")
        self.assertEqual((status, err), (1, "Error: old still runs hd-report, which runs no jobs.\n"))

        status, out, _ = run_main("jobs")
        self.assertEqual(status, 0)
        self.assertIn("box", out)

        status, out, _ = run_main("key")
        self.assertEqual((status, out), (0, MANAGER_KEY + "\n"))
        self.assertEqual(check.call_count, 2)


def wire_string(data):
    return len(data).to_bytes(4, "big") + data


def security_key_file(path):
    """Writes a private key file of OpenSSH for a key on a security key, without a passphrase, as
    ssh-keygen -t ed25519-sk makes them; only its header matters here."""
    key_type = b"sk-ssh-ed25519@openssh.com"
    public = wire_string(key_type) + wire_string(b"k" * 32) + wire_string(b"ssh:")
    data = (b"openssh-key-v1\0" + wire_string(b"none") + wire_string(b"none") + wire_string(b"")
            + (1).to_bytes(4, "big") + wire_string(public) + wire_string(b"private part"))
    with open(path, "w") as f:
        f.write("-----BEGIN OPENSSH PRIVATE KEY-----\n")
        encoded = base64.b64encode(data).decode()
        for start in range(0, len(encoded), 70):
            f.write(encoded[start:start + 70] + "\n")
        f.write("-----END OPENSSH PRIVATE KEY-----\n")


class TestPassphrase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def key(self, name, passphrase, key_type="ed25519"):
        path = os.path.join(self.dir.name, name)
        subprocess.run([job.SSH_KEYGEN, "-q", "-t", key_type, "-N", passphrase, "-C", name, "-f", path],
                       check=True)
        return path

    def test_key_without_passphrase(self):
        path = self.key("open", "")
        self.assertEqual(manager.private_key_header(path), (b"none", b"ssh-ed25519"))
        self.assertTrue(manager.opens_without_passphrase(path))

    def test_key_with_passphrase(self):
        path = self.key("closed", "a passphrase")
        self.assertEqual(manager.private_key_header(path)[1], b"ssh-ed25519")
        self.assertNotEqual(manager.private_key_header(path)[0], b"none")
        self.assertFalse(manager.opens_without_passphrase(path))

    def test_other_key_type(self):
        self.assertTrue(manager.opens_without_passphrase(self.key("ecdsa", "", "ecdsa")))

    def test_security_key(self):
        path = os.path.join(self.dir.name, "sk")
        security_key_file(path)
        self.assertEqual(manager.private_key_header(path), (b"none", b"sk-ssh-ed25519@openssh.com"))
        self.assertFalse(manager.opens_without_passphrase(path))

    def test_no_key(self):
        path = os.path.join(self.dir.name, "nothing")
        self.assertIsNone(manager.private_key_header(path))
        with open(path, "w") as f:
            f.write("no key\n")
        self.assertIsNone(manager.private_key_header(path))
        with open(path, "w") as f:
            f.write("-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEA\n-----END OPENSSH PRIVATE KEY-----\n")
        self.assertIsNone(manager.private_key_header(path))
        self.assertFalse(manager.opens_without_passphrase(path))

    def test_warning(self):
        path = self.key("open", "")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            manager.warn_without_passphrase(path)
        self.assertEqual(err.getvalue(), f"Warning: the manager key {path} opens without a passphrase.\n")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            manager.warn_without_passphrase(self.key("closed", "a passphrase"))
        self.assertEqual(err.getvalue(), "")

    def make_key(self, path, passphrase):
        """Runs make_key with an ssh-keygen that is given the passphrase in place of asking."""
        run = subprocess.run

        def keygen(command, stdout=None):
            return run(command + ["-q", "-N", passphrase], stdout=subprocess.DEVNULL)
        with unittest.mock.patch.object(manager.subprocess, "run", keygen), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            return manager.make_key(path), err.getvalue()

    def test_new_key_without_passphrase_is_refused(self):
        path = os.path.join(self.dir.name, "ssh", "manager")
        with self.assertRaises(manager.Failure) as failure:
            self.make_key(path, "")
        self.assertEqual(str(failure.exception), f"The manager key needs a passphrase; {path} was removed.")
        self.assertEqual(os.listdir(os.path.dirname(path)), [])

    def test_new_key_with_passphrase(self):
        path = os.path.join(self.dir.name, "ssh", "manager")
        public, err = self.make_key(path, "a passphrase")
        self.assertTrue(public.startswith("ssh-ed25519 "))
        self.assertEqual(err, "")
        self.assertFalse(manager.opens_without_passphrase(path))

    def test_existing_key_without_passphrase_warns(self):
        path = self.key("open", "")
        public, err = self.make_key(path, "unused")
        self.assertTrue(public.startswith("ssh-ed25519 "))
        self.assertIn("opens without a passphrase", err)


if __name__ == '__main__':
    unittest.main()
