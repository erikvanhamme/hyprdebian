# Tests for hd-agent, the agent of the package hd-agent: parsing what the system tools print for
# the report, the settings, sending a report over TLS with the machine certificate, the refusals of
# the agent (no machine certificate, one that expired, a dashboard of another root or name), the
# limits of the exchange with the dashboard (the size of the reply, the read timeout and the
# deadline), and the jobs: accepting and refusing them, the cap on the jobs of a reply, the start of
# the sequence from the clock, cancelling, expiry, running them one at a time, the reboot job, and
# the jobs in the report, also against the hd-dashboard of this repository, which registers the
# system by its first report and refuses it once its certificate is revoked. The certificates come
# from a test estate (pki_fixture of hd-base), and the jobs are signed with test keys, both made in
# a temporary directory; the store of the jobs is a temporary directory too; the transient units
# are faked, and so is the reboot.

import base64
import contextlib
import gzip
import hashlib
import http.server
import importlib.machinery
import importlib.util
import io
import json
import os
import socket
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
HD_AGENT = os.path.join(PACKAGES_DIR, 'hd-agent', 'hd-agent')


def load_hd_agent():
    # hd-agent has no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader('hd_agent', HD_AGENT)
    spec = importlib.util.spec_from_loader('hd_agent', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


agent = load_hd_agent()
job = agent.job
work = agent.work
estate = agent.estate

# The test estate: the root, the server certificate of dash, the machine certificate of the system
# box with its anchors, and the configuration with the estate domain.
DOMAIN = pki_fixture.DOMAIN
PKI_DIR = tempfile.TemporaryDirectory()
PKI = pki_fixture.Pki(os.path.join(PKI_DIR.name, "ca"))
SERVER_FILES = PKI.issue(f"dash.{DOMAIN}", "server").write(os.path.join(PKI_DIR.name, "server"))
MACHINE = PKI.issue(f"box.{DOMAIN}")
ANCHORS = estate.Anchors(PKI.anchors(os.path.join(PKI_DIR.name, "anchors"), MACHINE))
CONFIG_FILE = os.path.join(PKI_DIR.name, "config.json")
with open(CONFIG_FILE, "w") as f:
    json.dump({"hd-network": {"domain": DOMAIN}}, f)


def server_context(files=SERVER_FILES):
    """The TLS context of a test dashboard: the server key and certificate of files, and a
    machine certificate of the estate required of the client."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(files[1], files[0])
    context.verify_mode = ssl.CERT_REQUIRED
    context.load_verify_locations(cafile=PKI.root_file())
    return context


def target(port):
    """The dashboard of the test estate at 127.0.0.1, for agent.send."""
    return agent.Dashboard(DOMAIN, agent.machine_context(ANCHORS, int(time.time())), "127.0.0.1", port)


def peer(host="box", serial="1a"):
    """A client certificate as getpeercert() gives it to hd-dashboard, for host."""
    name = f"{host}.{DOMAIN}"
    return {"subject": ((("commonName", name),),), "subjectAltName": (("DNS", name),), "serialNumber": serial}


def load_hd_dashboard():
    loader = importlib.machinery.SourceFileLoader('hd_dashboard', os.path.join(PACKAGES_DIR, 'hd-dashboard', 'hd-dashboard'))
    spec = importlib.util.spec_from_loader('hd_dashboard', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class TestParsing(unittest.TestCase):
    def test_version_and_suite(self):
        with tempfile.TemporaryDirectory() as tmp:
            version = os.path.join(tmp, "version.json")
            with open(version, "w") as f:
                json.dump({"major": 1, "minor": 1}, f)

            self.assertEqual(agent.hyprdebian_version(version), "1.1")
            self.assertEqual(agent.hyprdebian_version(os.path.join(tmp, "missing")), "")

        sources = "Types: deb\nURIs: http://repo.example/\nSuites: trixie\nComponents: main\n"
        self.assertEqual(agent.parse_suite(sources), "trixie")
        self.assertEqual(agent.parse_suite(None), "")

    def test_meminfo_gives_used_memory_in_bytes(self):
        memory = agent.parse_meminfo("MemTotal: 1000 kB\nMemAvailable: 400 kB\n"
                                      "SwapTotal: 200 kB\nSwapFree: 150 kB\n")

        self.assertEqual(memory, {"total": 1024000, "used": 614400})

    def test_pools_get_their_last_completed_scrub(self):
        listing = "bpool\tONLINE\t1000\t25%\nrpool\tDEGRADED\t2000\t90\n"
        status = ("  pool: bpool\n state: ONLINE\n"
                  "  scan: scrub repaired 1.50M in 00:12:01 with 2 errors on Sun Oct 11 00:36:02 2026\n"
                  "  pool: rpool\n state: DEGRADED\n  scan: resilvered 1.2G in 00:10:00 with 0 errors on Sun Oct 11 00:30:00 2026\n")

        self.assertEqual(agent.parse_pools(listing, status), [
            {"name": "bpool", "health": "ONLINE", "size": 1000, "capacity": 25,
             "scrub": {"repaired": 1572864, "errors": 2, "time": int(time.mktime((2026, 10, 11, 0, 36, 2, 0, 0, -1)))}},
            {"name": "rpool", "health": "DEGRADED", "size": 2000, "capacity": 90, "scrub": None},
        ])

    def test_only_completed_scrubs_count(self):
        for line in ["scrub in progress since Sun Oct 11 00:24:01 2026",
                     "scrub paused since Sun Oct 11 00:24:01 2026",
                     "scrub canceled on Sun Oct 11 00:30:00 2026",
                     "none requested"]:
            with self.subTest(line=line):
                self.assertEqual(agent.parse_scrubs(f"  pool: rpool\n  scan: {line}\n"), {})

    def test_sizes_of_zpool(self):
        self.assertEqual([agent.parse_size(text) for text in ["0B", "512B", "12K", "1.50M", "2048", "x"]],
                         [0, 512, 12288, 1572864, 2048, None])

    def test_no_zpool_gives_no_pools(self):
        self.assertEqual(agent.parse_pools(None, None), [])

    def test_failed_units(self):
        text = "zfs-zed.service loaded failed failed ZFS Event Daemon\nfoo.mount loaded failed failed Foo\n"

        self.assertEqual(agent.parse_failed_units(text), ["zfs-zed.service", "foo.mount"])
        self.assertEqual(agent.parse_failed_units(""), [])

    def test_history_finds_the_last_upgrade(self):
        text = ("Start-Date: 2026-10-01  10:00:00\nCommandline: apt full-upgrade -y\nEnd-Date: 2026-10-01  10:05:00\n\n"
                "Start-Date: 2026-10-02  11:00:00\nCommandline: apt install foo\nEnd-Date: 2026-10-02  11:01:00\n")

        self.assertEqual(agent.parse_history(text), int(time.mktime((2026, 10, 1, 10, 5, 0, 0, 0, -1))))
        self.assertIsNone(agent.parse_history("Commandline: apt install foo\nEnd-Date: 2026-10-02  11:01:00\n"))

    def history_run(self, day, command="apt-get full-upgrade -y", error=False, end=True):
        """An entry of the apt history, as apt writes it."""
        return (f"\nStart-Date: 2026-10-{day:02}  10:00:00\nCommandline: {command}\nUpgrade: foo:amd64 (1, 2)\n"
                + ("Error: Sub-process /usr/bin/dpkg returned an error code (1)\n" if error else "")
                + (f"End-Date: 2026-10-{day:02}  10:05:00\n" if end else ""))

    def history_end(self, day):
        return int(time.mktime((2026, 10, day, 10, 5, 0, 0, 0, -1)))

    def test_a_failed_upgrade_is_not_the_last_upgrade(self):
        worked, failed = self.history_run(1), self.history_run(2, error=True)

        self.assertEqual(agent.parse_history(worked + failed), self.history_end(1))
        self.assertEqual(agent.parse_history(failed + self.history_run(3)), self.history_end(3))
        self.assertIsNone(agent.parse_history(failed))

    def test_an_upgrade_cut_short_does_not_count_for_the_next_run(self):
        cut = self.history_run(2, end=False)

        # The run after it has no command line, as one of a program that uses the library of apt.
        self.assertIsNone(agent.parse_history(cut + "\nStart-Date: 2026-10-03  10:00:00\nInstall: bar:amd64 (1)\n"
                                              "End-Date: 2026-10-03  10:05:00\n"))

    def test_an_upgrade_that_worked_is_found_behind_failed_ones_in_a_rotated_log(self):
        failed = self.history_run(9, error=True)

        self.assertEqual(agent.last_upgrade([failed, failed, self.history_run(4)]), self.history_end(4))
        self.assertIsNone(agent.last_upgrade([failed, None, failed]))

    def test_upgrade_is_found_in_a_rotated_history_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "history.log")
            with open(path, "w") as f:
                f.write("Commandline: apt install foo\nEnd-Date: 2026-10-02  11:01:00\n")
            for number, day in [(1, 20), (2, 10)]:
                with gzip.open(f"{path}.{number}.gz", "wt") as f:
                    f.write(f"Commandline: apt upgrade\nEnd-Date: 2026-09-{day}  09:00:00\n")

            logs = agent.read_history(path)

        self.assertEqual(agent.last_upgrade(logs),
                         int(time.mktime((2026, 9, 20, 9, 0, 0, 0, 0, -1))))

    def install_kernels(self, boot, kernels):
        # Makes a vmlinuz for each (build time, version), in the order given, as dpkg installs them:
        # the build time is the modification time, and utime sets the change time to now.
        for built, version in kernels:
            path = os.path.join(boot, "vmlinuz-" + version)
            open(path, "w").close()
            os.utime(path, (built, built))
            time.sleep(0.02)

        ctimes = [os.stat(os.path.join(boot, "vmlinuz-" + version)).st_ctime_ns for _, version in kernels]
        self.assertEqual(ctimes, sorted(set(ctimes)))

    def test_newest_kernel_is_installed_last(self):
        # Two builds of hd-kernel of the same linux: the hash of the newer one sorts first.
        with tempfile.TemporaryDirectory() as tmp:
            self.install_kernels(tmp, [(1000, "7.2.13+deb14-amd64"), (2000, "7.2.12+deb14-hdf00000-amd64"),
                                       (3000, "7.2.12+deb14-hd000000-amd64")])

            self.assertEqual(agent.newest_kernel(tmp), "7.2.12+deb14-hd000000-amd64")

        # The kernel installed last is the newest, also when it was built before the other one.
        with tempfile.TemporaryDirectory() as tmp:
            self.install_kernels(tmp, [(3000, "6.12.118+deb13-hdvm8f1b98-amd64"),
                                       (2000, "6.12.118+deb13-hdvm1cd327-amd64")])

            self.assertEqual(agent.newest_kernel(tmp), "6.12.118+deb13-hdvm1cd327-amd64")

        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(agent.newest_kernel(tmp))

    def test_only_snapshots_of_hd_up_count(self):
        text = ("rpool/hyprdebian@install\t100\nrpool/hyprdebian@hd-up-2026-10-01_100000\t200\n"
                "rpool/hyprdebian@hd-up-2026-10-02_100000\t300\nrpool/hyprdebian@manual\t400\n")

        self.assertEqual(agent.parse_snapshots(text), {"name": "hd-up-2026-10-02_100000", "time": 300})
        self.assertIsNone(agent.parse_snapshots(None))

    def test_timer_times_of_systemd_257(self):
        # systemctl list-timers --all -o json of systemd 257, on trixie (git).
        output = ('[{"next":1796095800000000,"left":1796095800000000,"last":1795491006553644,'
                  '"passed":551925213438,"unit":"hd-up.timer","activates":"hd-up.service"}]\n')

        self.assertEqual(agent.parse_list_timers(output),
                         {"hd-up.timer": {"last": 1795491006, "next": 1796095800}})

    def test_timer_times_of_systemd_262(self):
        # systemctl list-timers --all -o json of systemd 262, on unstable (beast).
        output = ('[{"next":1796095800000000,"left":1796095800000000,"last":1795537736292753,'
                  '"passed":0,"unit":"hd-up.timer","activates":"hd-up.service"}]\n')

        self.assertEqual(agent.parse_list_timers(output),
                         {"hd-up.timer": {"last": 1795537736, "next": 1796095800}})

    def test_timer_that_never_ran(self):
        output = ('[{"next":1796095800000000,"left":1796095800000000,"last":null,"passed":null,'
                  '"unit":"backup.timer","activates":"backup.service"},'
                  '{"next":null,"left":null,"last":1795491006553644,"passed":551925213438,'
                  '"unit":"once.timer","activates":"once.service"}]')

        self.assertEqual(agent.parse_list_timers(output),
                         {"backup.timer": {"last": None, "next": 1796095800},
                          "once.timer": {"last": 1795491006, "next": None}})

    def test_no_timer_times(self):
        for output in (None, "", "not json", "{}", '[1, {"next": 1}]'):
            with self.subTest(output=output):
                self.assertEqual(agent.parse_list_timers(output), {})

    def test_collect_timers(self):
        def fake_run(*args, check=True):
            if args[:2] == ("systemctl", "list-timers"):
                return ('[{"next":1796095800000000,"last":1795491006553644,"unit":"hd-up.timer",'
                        '"activates":"hd-up.service"}]')
            if args[:3] == ("systemctl", "show", "hd-up.timer"):
                return "UnitFileState=enabled\nTriggers=hd-up.service\n"
            if args[:3] == ("systemctl", "show", "hd-up.service"):
                return "Result=success\n"
            if args[:3] == ("systemctl", "show", "off.timer"):
                return "UnitFileState=disabled\nTriggers=off.service\n"
            return None

        with tempfile.TemporaryDirectory() as tmp:
            for name in ("hd-up.timer", "off.timer", agent.OWN_TIMER):
                open(os.path.join(tmp, name), "w").close()
            with unittest.mock.patch.object(agent, "run", fake_run):
                timers = agent.collect_timers([os.path.join(tmp, "*.timer")])

        self.assertEqual(timers, [{"unit": "hd-up.timer", "service": "hd-up.service", "last": 1795491006,
                                   "next": 1796095800, "result": "success"}])

    def test_arrays_use_the_name_in_dev_md(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = os.path.join(tmp, "block", "md127", "md")
            os.makedirs(md)
            with open(os.path.join(md, "degraded"), "w") as f:
                f.write("1\n")
            with open(os.path.join(md, "array_state"), "w") as f:
                f.write("clean\n")
            os.makedirs(os.path.join(tmp, "dev", "md"))
            os.symlink(os.path.join(tmp, "block", "md127"), os.path.join(tmp, "dev", "md", "swap"))

            arrays = agent.collect_arrays(os.path.join(tmp, "block"), os.path.join(tmp, "dev", "md"))

        self.assertEqual(arrays, [{"name": "swap", "state": "clean", "degraded": 1}])

    def test_hardening(self):
        output = '{"ssh": "on", "sysctl": "off", "modules": "changed", "zfs": "on", "ufw": "unknown"}\n'
        self.assertEqual(agent.parse_hardening(output),
                         {"ssh": "on", "sysctl": "off", "modules": "changed", "zfs": "on", "ufw": "unknown"})

    def test_no_hardening(self):
        for output in (None, "", "not json", "[]", '"on"'):
            with self.subTest(output=output):
                self.assertIsNone(agent.parse_hardening(output))

    def test_hardening_leaves_out_what_is_not_a_state(self):
        self.assertEqual(agent.parse_hardening('{"ssh": "on", "zfs": 1, "ufw": null}'), {"ssh": "on"})

    def test_secure_boot_state(self):
        cases = [
            ({"SecureBoot": b"\x01", "SetupMode": b"\x00"}, "on"),
            ({"SecureBoot": b"\x00", "SetupMode": b"\x00"}, "off"),
            ({"SecureBoot": b"\x00", "SetupMode": b"\x01"}, "setup"),
            ({}, "unsupported"),
        ]

        for variables, state in cases:
            with self.subTest(state=state), tempfile.TemporaryDirectory() as tmp:
                for name, value in variables.items():
                    with open(os.path.join(tmp, f"{name}-{agent.GLOBAL_GUID}"), "wb") as f:
                        f.write(b"\x06\x00\x00\x00" + value)

                self.assertEqual(agent.secure_boot_state(tmp), state)

        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(agent.secure_boot_state(os.path.join(tmp, "missing")), "legacy")


class TestEstateParts(unittest.TestCase):
    """The parts of format 3 (EST-4): the firmware key pin, the lists, the certificates of the
    system and the ssh certificates of its users."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def write_var(self, name, guid, value, attributes=b"\x27\x00\x00\x00"):
        with open(os.path.join(self.dir, f"{name}-{guid}"), "wb") as f:
            f.write(attributes + value)

    def test_the_firmware_key_pin_hashes_pk_kek_and_db_in_that_order(self):
        self.write_var("PK", agent.GLOBAL_GUID, b"pk")
        self.write_var("KEK", agent.GLOBAL_GUID, b"kek")
        self.write_var("db", agent.DB_GUID, b"db")
        # dbx, which firmware updates change, is left out.
        self.write_var("dbx", agent.DB_GUID, b"dbx")
        expected = hashlib.sha256(b"pkkekdb").hexdigest()
        self.assertEqual(agent.firmware_keys(self.dir), expected)

        # The attributes are not part of it; the contents are.
        self.write_var("PK", agent.GLOBAL_GUID, b"pk", attributes=b"\x07\x00\x00\x00")
        self.assertEqual(agent.firmware_keys(self.dir), expected)
        self.write_var("db", agent.DB_GUID, b"db2")
        self.assertNotEqual(agent.firmware_keys(self.dir), expected)

    def test_no_firmware_key_pin_without_one_of_the_variables(self):
        self.write_var("KEK", agent.GLOBAL_GUID, b"kek")
        self.write_var("db", agent.DB_GUID, b"db")
        # No PK: the firmware is in setup mode.
        self.assertIsNone(agent.firmware_keys(self.dir))
        self.assertIsNone(agent.firmware_keys(os.path.join(self.dir, "missing")))

    def test_the_versions_of_the_lists(self):
        anchors = estate.Anchors(PKI.anchors(os.path.join(self.dir, "anchors")))
        self.assertEqual(agent.list_versions(anchors), {"crl": PKI.crl_number, "crl_root": PKI.crl_number,
                                                        "host_krl": None, "user_krl": None})

        for kind, version in (("host", 3), ("user", 5)):
            krl = os.path.join(self.dir, f"{kind}.krl")
            subprocess.run([estate.SSH_KEYGEN, "-q", "-k", "-z", str(version), "-f", krl, "/dev/null"], check=True)
            os.replace(krl, anchors.path(estate.KRL[kind]))
        with open(anchors.path(estate.CRL), "w") as f:
            f.write("not a CRL")
        self.assertEqual(agent.list_versions(anchors), {"crl": None, "crl_root": None, "host_krl": 3, "user_krl": 5})

        # Out of the estate there are no lists.
        self.assertIsNone(agent.list_versions(estate.Anchors(os.path.join(self.dir, "none"))))

    def ssh_certificate(self, name, kind="user"):
        """An ssh certificate of a new key, signed by a CA key made here. Returns the path of the
        -cert.pub file and the SHA-256 of its blob."""
        ca = os.path.join(self.dir, "ssh-ca")
        if not os.path.exists(ca):
            subprocess.run([job.SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-f", ca], check=True)
        key = os.path.join(self.dir, name)
        subprocess.run([job.SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-f", key], check=True)
        subprocess.run([job.SSH_KEYGEN, "-q", "-s", ca, "-I", name, "-n", "erik", "-V", "-5m:+1h"]
                       + (["-h"] if kind == "host" else []) + [key + ".pub"], check=True)
        with open(key + "-cert.pub") as f:
            blob = base64.b64decode(f.read().split()[1])
        return key + "-cert.pub", hashlib.sha256(blob).hexdigest()

    def test_the_certificates_of_the_state_of_hd_cert_renew(self):
        machine = PKI.issue(f"box.{DOMAIN}")
        machine_path = machine.write(os.path.join(self.dir, "machine"))[1]
        host_path, host_fingerprint = self.ssh_certificate("ssh_host_ed25519_key", "host")
        state = os.path.join(self.dir, "state.json")
        failed = {"time": 1800000000, "result": "failed", "error": "the issuer refused"}
        with open(state, "w") as f:
            json.dump({"certificates": {
                machine_path: {"type": "machine", "serial": "old", "last_renewal": {"time": 1800000000,
                                                                                    "result": "renewed"}},
                host_path: {"type": "host", "last_renewal": failed},
                os.path.join(self.dir, "gone.pem"): {"type": "server"}}}, f)

        certificates = {entry["path"]: entry for entry in agent.collect_certificates(state)}
        info = estate.x509_info(machine.chain)
        # The serial is read from the file, not from the state: the certificate the system holds now.
        self.assertEqual(certificates[machine_path], {
            "type": "machine", "path": machine_path, "serial": machine.serial, "fingerprint": machine.serial,
            "not_after": info["not_after"], "renewal": {"time": 1800000000, "result": "renewed"}})
        self.assertEqual(certificates[host_path]["fingerprint"], host_fingerprint)
        self.assertEqual(certificates[host_path]["renewal"], failed)
        self.assertIn("error", certificates[os.path.join(self.dir, "gone.pem")])

        self.assertIsNone(agent.collect_certificates(os.path.join(self.dir, "missing.json")))

    def test_the_ssh_certificates_of_the_homes(self):
        path, fingerprint = self.ssh_certificate("id_ed25519_sk")
        homes = os.path.join(self.dir, "home")
        ssh = os.path.join(homes, "erik", ".ssh")
        os.makedirs(ssh)
        os.replace(path, os.path.join(ssh, "id_ed25519_sk-cert.pub"))
        # A public key, a link and a file that is no certificate are left out.
        with open(os.path.join(ssh, "broken-cert.pub"), "w") as f:
            f.write("no certificate\n")
        os.symlink(os.path.join(ssh, "id_ed25519_sk-cert.pub"), os.path.join(ssh, "link-cert.pub"))
        with open(os.path.join(self.dir, "id_ed25519_sk.pub")) as f, \
                open(os.path.join(ssh, "plain-cert.pub"), "w") as out:
            out.write(f.read())

        self.assertEqual(agent.collect_ssh_certificates(homes),
                         [{"path": os.path.join(ssh, "id_ed25519_sk-cert.pub"), "fingerprint": fingerprint}])

        with unittest.mock.patch.object(agent, "MAX_SSH_CERTIFICATES", 1):
            for name in ("a", "b"):
                other, _ = self.ssh_certificate(name)
                os.replace(other, os.path.join(ssh, f"{name}-cert.pub"))
            self.assertEqual(len(agent.collect_ssh_certificates(homes)), 1)


class TestSettings(unittest.TestCase):
    def test_the_settings_override_the_defaults(self):
        with open(os.path.join(PACKAGES_DIR, 'hd-agent', 'defaults.json')) as f:
            defaults = json.load(f)

        self.assertEqual(agent.read_settings(None, defaults), defaults)
        self.assertEqual(defaults["manager_keys"], [])
        # The URL of the dashboard comes from the estate domain, not from the settings (DOM-5).
        self.assertNotIn("url", defaults)
        settings = agent.read_settings({"hd-agent": {"read_seconds": 5}}, defaults)
        self.assertEqual((settings["read_seconds"], settings["manager_keys"]), (5, []))

    def test_the_dashboard_of_the_domain(self):
        self.assertEqual(agent.Dashboard("example.net", None).url(), "https://dash.example.net/")
        self.assertEqual(agent.Dashboard("example.net", None).port, 443)

    def test_the_times_of_the_exchange(self):
        with open(os.path.join(PACKAGES_DIR, 'hd-agent', 'defaults.json')) as f:
            defaults = json.load(f)

        self.assertEqual(agent.exchange_times(defaults), (30, 60))
        for times in ((0, 0), (0, 5), (5, 0), (5, 5), (5, 6)):
            with self.subTest(times=times):
                self.assertEqual(agent.exchange_times(dict(zip(("read_seconds", "connection_seconds"), times))), times)

    def test_wrong_times_are_refused(self):
        for key in ("read_seconds", "connection_seconds"):
            for value in (-1, 1.5, "30", True, None, [30]):
                with self.subTest(key=key, value=value):
                    settings = {"read_seconds": 30, "connection_seconds": 60, key: value}
                    with self.assertRaisesRegex(agent.SettingsError, f"whole number from 0 up for {key}"):
                        agent.exchange_times(settings)

        with self.assertRaisesRegex(agent.SettingsError, "connection_seconds not below read_seconds"):
            agent.exchange_times({"read_seconds": 30, "connection_seconds": 29})


class TestCollect(unittest.TestCase):
    def test_the_report_of_this_system_is_json(self):
        collected = agent.collect(anchors=ANCHORS)

        self.assertEqual(collected["format"], agent.FORMAT)
        self.assertTrue(collected["host"])
        self.assertEqual(collected["jobs"], [])
        self.assertIsInstance(collected["lists"]["crl"], int)
        for key in ("firmware_keys", "certificates", "ssh_certificates"):
            self.assertIn(key, collected)
        json.dumps(collected)

    def test_hd_dashboard_accepts_the_report(self):
        dashboard = load_hd_dashboard()

        collected = agent.collect(anchors=ANCHORS)
        db = dashboard.connect(":memory:")
        reply = dashboard.accept_report(db, json.dumps(collected).encode(), peer(collected["host"]), DOMAIN,
                                        "127.0.0.1", int(time.time()), 30)

        self.assertEqual(reply, {"jobs": [], "open": []})
        self.assertEqual(db.execute("SELECT name FROM hosts").fetchone()[0], collected["host"])
        # The dashboard is updated before the systems, so it may know a newer format.
        self.assertLessEqual(agent.FORMAT, dashboard.FORMAT)


class TestSend(unittest.TestCase):
    def test_report_is_posted_with_the_machine_certificate(self):
        received = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                received["path"] = self.path
                received["authorization"] = self.headers["Authorization"]
                received["peer"] = self.connection.getpeercert()
                received["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        server.socket = server_context().wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.handle_request)
        thread.start()

        reply = agent.send({"host": "box"}, target(server.server_port))

        thread.join()
        server.server_close()
        self.assertEqual((received["path"], received["authorization"], received["body"]),
                         ("/report", None, {"host": "box"}))
        self.assertEqual(received["peer"]["subjectAltName"], (("DNS", f"box.{DOMAIN}"),))
        self.assertEqual(int(received["peer"]["serialNumber"], 16), int(MACHINE.serial, 16))
        self.assertEqual(reply, b"")


class TestMachineCertificate(unittest.TestCase):
    """What the agent needs before it sends: the anchors and a valid machine certificate."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def refused(self, anchors, message, now=None):
        with self.assertRaisesRegex(agent.NotSending, message):
            agent.machine_context(anchors, int(time.time()) if now is None else now)

    def test_the_context_checks_the_dashboard_against_the_root(self):
        context = agent.machine_context(ANCHORS, int(time.time()))
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.minimum_version, ssl.TLSVersion.TLSv1_3)

    def test_without_anchors(self):
        self.refused(estate.Anchors(self.dir), "There is no estate root .*: this system is not enrolled")

    def test_without_a_machine_certificate(self):
        anchors = estate.Anchors(PKI.anchors(self.dir))
        self.refused(anchors, "There is no machine certificate .*certificate.pem: this system is not enrolled")

    def test_an_expired_machine_certificate(self):
        info = estate.x509_info(MACHINE.chain)
        self.refused(ANCHORS, f"The machine certificate {MACHINE.serial} expired on .*: this system sends no "
                              "report until it is enrolled again", now=info["not_after"])
        now = int(time.time())
        expired = PKI.issue(f"box.{DOMAIN}", not_before=now - 7200, not_after=now - 60)
        self.refused(estate.Anchors(PKI.anchors(self.dir, expired)), "expired on")

    def test_a_machine_certificate_not_valid_yet(self):
        info = estate.x509_info(MACHINE.chain)
        self.refused(ANCHORS, "is not valid before", now=info["not_before"] - 1)

    def test_a_machine_certificate_that_cannot_be_read(self):
        anchors = estate.Anchors(PKI.anchors(self.dir))
        os.makedirs(os.path.dirname(anchors.machine_certificate()))
        with open(anchors.machine_certificate(), "w") as f:
            f.write("no certificate\n")
        self.refused(anchors, "cannot be read")


def read_request(conn):
    """Reads an HTTP request with a Content-Length from a socket."""
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = conn.recv(65536)
        if not chunk:
            return
        data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    length = 0
    for line in head.split(b"\r\n")[1:]:
        name, _, value = line.partition(b":")
        if name.strip().lower() == b"content-length":
            length = int(value)
    while len(body) < length:
        chunk = conn.recv(65536)
        if not chunk:
            return
        body += chunk


class TestExchange(unittest.TestCase):
    """The exchange with a dashboard that answers as the test tells it, byte by byte if need be,
    with small limits."""

    def setUp(self):
        self.enterContext(unittest.mock.patch.object(agent, "MAX_REPLY_SIZE", 100))
        self.stop = threading.Event()

    def dashboard(self, serve):
        """Starts a dashboard that reads one request over TLS and then calls serve with the
        socket. Returns where it is, for agent.send."""
        listener = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listener.close)

        def run():
            conn, _ = listener.accept()
            with conn, server_context().wrap_socket(conn, server_side=True) as tls:
                read_request(tls)
                with contextlib.suppress(OSError):
                    serve(tls)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        # The cleanups run in reverse: stop the dashboard, wait for it, and close its socket.
        self.addCleanup(thread.join, 10)
        self.addCleanup(self.stop.set)
        return target(listener.getsockname()[1])

    def send(self, url, read_seconds=5, connection_seconds=10):
        """Sends a report. Returns the reply and how long it took."""
        start = time.monotonic()
        reply = agent.send({"host": "box"}, url, read_seconds, connection_seconds)
        return reply, time.monotonic() - start

    def refused(self, url, message, read_seconds=5, connection_seconds=10):
        """Sends a report that must fail with an ExchangeError. Returns how long it took."""
        start = time.monotonic()
        with self.assertRaisesRegex(agent.ExchangeError, message):
            agent.send({"host": "box"}, url, read_seconds, connection_seconds)
        return time.monotonic() - start

    def reply(self, body, length=True, status="200 OK"):
        """A dashboard that sends body, with or without its Content-Length, and closes."""
        def serve(conn):
            head = f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\nConnection: close\r\n"
            if length:
                head += f"Content-Length: {len(body)}\r\n"
            conn.sendall(head.encode() + b"\r\n" + body)
        return self.dashboard(serve)

    def test_a_reply_up_to_the_limit_is_read(self):
        for length in (True, False):
            with self.subTest(length=length):
                self.assertEqual(self.send(self.reply(b"x" * 100, length))[0], b"x" * 100)

    def test_a_reply_above_the_limit_is_refused(self):
        for length in (True, False):
            with self.subTest(length=length):
                self.refused(self.reply(b"x" * 101, length), "is larger than 100 bytes")

    def test_a_content_length_above_the_limit_is_refused_before_the_body(self):
        def serve(conn):
            # The body never comes: reading it would wait for the read timeout.
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 101\r\n\r\n")
            self.stop.wait(10)

        self.assertLess(self.refused(self.dashboard(serve), "is larger than 100 bytes"), 2)

    def test_a_refusal_names_its_status(self):
        self.refused(self.reply(b"", status="403 Forbidden"), "refused the report: 403 Forbidden")

    def test_a_dashboard_that_sends_nothing_hits_the_read_timeout(self):
        url = self.dashboard(lambda conn: self.stop.wait(10))

        start = time.monotonic()
        with self.assertRaises(TimeoutError):
            agent.send({"host": "box"}, url, 1, 0)
        self.assertLess(time.monotonic() - start, 3)

    def dribble(self, body, interval=0.2, length=False):
        """A dashboard that sends a reply one byte every interval seconds; without a length, it
        sends body over and over until it is stopped."""
        def serve(conn):
            head = "HTTP/1.1 200 OK\r\nConnection: close\r\n"
            if length:
                head += f"Content-Length: {len(body)}\r\n"
            data = (head + "\r\n").encode() + body
            while not self.stop.is_set():
                for i in range(len(data)):
                    conn.sendall(data[i:i + 1])
                    if self.stop.wait(interval):
                        return
                if length:
                    return
                data = body
        return self.dashboard(serve)

    def test_a_reply_sent_one_byte_at_a_time_is_cut_off_at_the_deadline(self):
        duration = self.refused(self.dribble(b"x"), "took longer than connection_seconds, 2 s", 1, 2)

        self.assertGreater(duration, 1.9)
        self.assertLess(duration, 4)

    def test_0_disables_the_read_timeout(self):
        def serve(conn):
            self.stop.wait(1.5)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}")

        reply, duration = self.send(self.dashboard(serve), 0, 5)

        self.assertEqual(reply, b"{}")
        self.assertGreater(duration, 1.4)

    def test_0_disables_the_deadline(self):
        # About 2 s for the whole reply, longer than the read timeout.
        body = b'{"jobs": [], "open": []}'
        reply, duration = self.send(self.dribble(body, interval=0.03, length=True), 1, 0)

        self.assertEqual(reply, body)
        self.assertGreater(duration, 1.2)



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
HOST = "box"
NOW = int(time.time())


def signed_jobs(*jobs, key=MANAGER):
    """Signs jobs given as (sequence, not_before, expires), for HOST and the command upgrade."""
    return job.sign_all([{"sequence": sequence, "host": HOST, "command": "upgrade",
                          "not_before": not_before, "expires": expires}
                         for sequence, not_before, expires in jobs], key)


# The real ones, which the tests of the jobs fake.
COMMANDS = dict(agent.COMMANDS)
BOOT_ID = agent.boot_id
BOOT_TIME = agent.boot_time
CLOCK_SYNCHRONISED = agent.clock_synchronised


class FakeUnits:
    """The transient units of the jobs: the times of the waiting timers, the jobs started at once,
    and the running services."""

    def __init__(self):
        self.timers = {}
        self.started = []
        self.running = set()

    def active(self, sequence):
        return sequence in self.timers or sequence in self.running

    def start(self, sequence, command, at):
        if at is None:
            self.started.append(sequence)
        else:
            self.timers[sequence] = at

    def stop(self, sequence):
        self.timers.pop(sequence, None)


class Jobs(unittest.TestCase):
    """A store of jobs in a temporary directory, and fake units."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = agent.Store(tmp.name)
        self.units = FakeUnits()
        self.log = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.log))
        self.enterContext(contextlib.redirect_stderr(self.log))
        # No test reboots the system it runs on, and what that system booted as does not matter.
        self.enterContext(unittest.mock.patch.dict(agent.COMMANDS, {"reboot": ["false"]}))
        self.enterContext(unittest.mock.patch.object(agent, "boot_id", side_effect=lambda: self.boot_id))
        self.enterContext(unittest.mock.patch.object(agent, "boot_time", side_effect=lambda: self.boot_time))
        self.boot_id = "first"
        self.boot_time = NOW - 7200
        self.enterContext(unittest.mock.patch.object(work, "LOCK_FILE", os.path.join(tmp.name, "work.lock")))
        with open(work.LOCK_FILE, "w"):
            pass
        # An agent that accepted jobs before, with the small numbers of the tests; the tests of
        # the start of the sequence remove it.
        self.store.set_highest(0)

    def take(self, jobs, open=None, manager_keys=(MANAGER_KEY,), now=NOW):
        """Takes a reply with jobs; open has the sequence numbers of the jobs, unless it is given."""
        if open is None:
            open = [signed["job"]["sequence"] for signed in jobs]
        with self.store.lock():
            return agent.take_reply(self.store, self.units, {"jobs": jobs, "open": open},
                                    list(manager_keys), HOST, now)

    def states(self):
        return {sequence: entry["state"] for sequence, entry in self.store.jobs().items()}

    def run_job(self, sequence, command=("true",), manager_keys=(MANAGER_KEY,)):
        with unittest.mock.patch.dict(agent.COMMANDS, {"upgrade": list(command)}):
            return agent.run_job(self.store, self.units, sequence, lambda: list(manager_keys))


class TestAccepting(Jobs):
    def test_a_job_is_accepted_and_gets_its_timer(self):
        jobs = signed_jobs((5, NOW + 3600, NOW + 7200))

        self.assertTrue(self.take(jobs))

        self.assertEqual(self.states(), {5: "scheduled"})
        self.assertEqual(self.store.jobs()[5]["signed"], jobs[0])
        self.assertEqual(self.store.highest(), 5)
        self.assertEqual(self.units.timers, {5: NOW + 3600})
        self.assertIn("Accepted job 5", self.log.getvalue())

    def test_the_commands_are_those_of_the_jobs(self):
        self.assertEqual(sorted(agent.COMMANDS), sorted(job.COMMANDS))

    def test_a_job_signed_by_another_key_is_ignored_and_logged(self):
        self.assertTrue(self.take(signed_jobs((5, NOW, NOW + 60), key=OTHER)))

        self.assertEqual(self.states(), {})
        self.assertEqual(self.store.highest(), 0)
        self.assertIn("does not verify", self.log.getvalue())

    def test_a_job_with_a_changed_field_is_ignored(self):
        jobs = signed_jobs((5, NOW, NOW + 60))
        jobs[0]["job"]["expires"] += 3600

        self.take(jobs)

        self.assertEqual(self.states(), {})

    def test_a_job_for_another_host_is_ignored(self):
        jobs = job.sign_all([{"sequence": 5, "host": "other", "command": "upgrade",
                              "not_before": NOW, "expires": NOW + 60}], MANAGER)

        self.take(jobs)

        self.assertEqual(self.states(), {})
        self.assertIn("it is for other", self.log.getvalue())

    def test_a_job_not_above_the_last_accepted_is_ignored(self):
        self.take(signed_jobs((7, NOW + 60, NOW + 120)))

        self.take(signed_jobs((6, NOW + 60, NOW + 120)), open=[7, 6])

        self.assertEqual(self.states(), {7: "scheduled"})
        self.assertEqual(self.store.highest(), 7)
        self.assertIn("not above 7", self.log.getvalue())

    def test_a_job_accepted_before_is_no_error(self):
        jobs = signed_jobs((5, NOW + 60, NOW + 120))
        self.take(jobs)
        self.log.truncate(0)

        self.take(jobs)

        self.assertEqual(self.states(), {5: "scheduled"})
        self.assertEqual(self.log.getvalue(), "")

    def test_without_manager_keys_no_job_is_accepted(self):
        self.assertTrue(self.take(signed_jobs((5, NOW, NOW + 60)), manager_keys=()))

        self.assertEqual(self.states(), {})
        self.assertIn("no manager_keys", self.log.getvalue())

    def test_malformed_manager_keys_accept_no_job(self):
        self.assertFalse(self.take(signed_jobs((5, NOW, NOW + 60)), manager_keys=("not a key",)))

        self.assertEqual(self.states(), {})

    def test_no_more_jobs_than_the_cap_are_looked_at(self):
        jobs = job.sign_all([{"sequence": sequence, "host": HOST, "command": command,
                              "not_before": NOW + 60, "expires": NOW + 3600}
                             for sequence, command in ((5, "upgrade"), (6, "reboot"), (7, "upgrade"))], MANAGER)

        with unittest.mock.patch.object(agent, "MAX_REPLY_JOBS", 2):
            self.assertTrue(self.take(jobs))

        self.assertEqual(self.states(), {5: "scheduled", 6: "scheduled"})
        self.assertIn("Ignoring 1 more jobs of the dashboard until the next run.", self.log.getvalue())

        # The next reply has the rest.
        self.take(jobs[2:], open=[5, 6, 7])
        self.assertEqual(self.states(), {5: "cancelled", 6: "scheduled", 7: "scheduled"})

    def test_the_signature_is_checked_last(self):
        self.take(signed_jobs((7, NOW + 60, NOW + 120)))
        refused = [
            # For another host.
            job.sign_all([{"sequence": 8, "host": "other", "command": "upgrade",
                           "not_before": NOW, "expires": NOW + 60}], MANAGER)[0],
            # Not above the last accepted.
            signed_jobs((6, NOW, NOW + 60))[0],
            # More than 5 minutes ahead of the clock.
            signed_jobs((job.sequence_at(NOW + 600), NOW, NOW + 60))[0],
            # Accepted before.
            self.store.jobs()[7]["signed"],
            # Malformed.
            {"job": {"sequence": 9}, "signature": "x"},
            "not a job",
        ]
        self.log.truncate(0)

        with unittest.mock.patch.object(job, "verify", wraps=job.verify) as verify:
            self.take(refused, open=[7])

        verify.assert_not_called()
        self.assertEqual(self.states(), {7: "scheduled"})
        log = self.log.getvalue()
        self.assertIn("Ignoring job 8: it is for other", log)
        self.assertIn("Ignoring job 6: its sequence number is not above 7", log)
        self.assertIn("more than 5 minutes ahead of the clock", log)
        self.assertIn("Ignoring a job of the dashboard: the job has no host", log)
        self.assertIn("Ignoring a job of the dashboard: the signed job is not a JSON object", log)
        self.assertNotIn("Ignoring job 7", log)

    def test_an_entry_of_open_that_is_not_an_integer_is_an_error(self):
        self.take(signed_jobs((5, NOW - 60, NOW + 3600)))
        entry = self.store.jobs()[5]
        entry.update(state="ok", ended=NOW)
        self.store.save(entry)

        for value in ("5", 5.0, True, None, [5]):
            with self.subTest(value=value), self.store.lock():
                self.assertFalse(agent.take_reply(self.store, self.units, {"jobs": [], "open": [value]},
                                                  [MANAGER_KEY], HOST, NOW))
        self.assertIn("an entry in open that is not an integer", self.log.getvalue())
        # Nothing was taken from the reply.
        self.assertEqual(self.states(), {5: "ok"})

    def test_a_malformed_reply_is_an_error(self):
        for reply in (None, [], {"jobs": []}, {"jobs": {}, "open": []}):
            with self.subTest(reply=reply), self.store.lock():
                self.assertFalse(agent.take_reply(self.store, self.units, reply, [MANAGER_KEY], HOST, NOW))


class TestSequenceFromTheClock(Jobs):
    def setUp(self):
        super().setUp()
        self.synchronised = True
        self.enterContext(unittest.mock.patch.object(agent, "clock_synchronised", side_effect=lambda: self.synchronised))
        self.sequence_file = os.path.join(self.store.directory, "sequence")

    def test_a_job_more_than_5_minutes_ahead_of_the_clock_is_ignored(self):
        ahead = job.sequence_at(NOW + 600)

        self.assertTrue(self.take(signed_jobs((ahead, NOW, NOW + 3600))))

        self.assertEqual(self.states(), {})
        self.assertEqual(self.store.highest(), 0)
        self.assertIn(f"Ignoring job {ahead}: its sequence number is more than 5 minutes ahead of the clock.",
                      self.log.getvalue())

    def test_a_job_a_minute_ahead_of_the_clock_is_accepted(self):
        ahead = job.sequence_at(NOW + 60)

        self.take(signed_jobs((ahead, NOW, NOW + 3600)))

        self.assertEqual(self.states(), {ahead: "scheduled"})

    def test_without_a_sequence_the_agent_starts_at_the_current_time(self):
        os.remove(self.sequence_file)
        before = job.sequence_at(NOW - 60)
        after = job.sequence_at(NOW + 1)

        self.assertTrue(self.take(signed_jobs((before, NOW, NOW + 3600), (after, NOW, NOW + 3600))))

        self.assertEqual(self.store.highest(), after)
        self.assertEqual(self.states(), {after: "scheduled"})
        self.assertIn(f"Ignoring job {before}: its sequence number is not above {job.sequence_at(NOW)}",
                      self.log.getvalue())

    def test_the_start_is_taken_also_without_jobs(self):
        os.remove(self.sequence_file)

        self.assertTrue(self.take([]))

        self.assertEqual(self.store.highest(), job.sequence_at(NOW))

    def test_with_an_unsynchronised_clock_no_job_is_accepted(self):
        os.remove(self.sequence_file)
        self.synchronised = False

        self.assertTrue(self.take(signed_jobs((job.sequence_at(NOW + 1), NOW, NOW + 3600))))

        self.assertEqual(self.states(), {})
        self.assertFalse(os.path.exists(self.sequence_file))
        self.assertIn("Accepting no jobs: the clock is not synchronised yet", self.log.getvalue())

        self.synchronised = True
        self.take(signed_jobs((job.sequence_at(NOW + 1), NOW, NOW + 3600)))
        self.assertEqual(self.states(), {job.sequence_at(NOW + 1): "scheduled"})

    def test_an_existing_sequence_stays_as_it_is(self):
        self.store.set_highest(7)
        self.synchronised = False

        self.take(signed_jobs((8, NOW, NOW + 3600)))

        self.assertEqual(self.states(), {8: "scheduled"})
        with open(self.sequence_file) as f:
            self.assertEqual(f.read(), "8\n")

    def test_the_clock_is_synchronised_when_timedatectl_says_yes(self):
        for output, synchronised in (("yes\n", True), ("no\n", False), (None, False)):
            with self.subTest(output=output), \
                    unittest.mock.patch.object(agent, "run", return_value=output) as run:
                self.assertEqual(CLOCK_SYNCHRONISED(), synchronised)
                run.assert_called_once_with("timedatectl", "show", "--property=NTPSynchronized", "--value")


class TestCancelling(Jobs):
    def test_a_newer_job_cancels_a_scheduled_one(self):
        self.take(signed_jobs((5, NOW + 3600, NOW + 7200)))

        self.take(signed_jobs((6, NOW + 600, NOW + 7200)), open=[5, 6])

        self.assertEqual(self.states(), {5: "cancelled", 6: "scheduled"})
        self.assertEqual(self.store.jobs()[5]["ended"], NOW)
        self.assertEqual(self.units.timers, {6: NOW + 600})

    def test_two_jobs_in_one_reply_leave_the_newest(self):
        self.take(signed_jobs((5, NOW + 3600, NOW + 7200), (6, NOW + 600, NOW + 7200)))

        self.assertEqual(self.states(), {5: "cancelled", 6: "scheduled"})

    def test_a_running_job_is_not_cancelled(self):
        self.take(signed_jobs((5, NOW, NOW + 7200)))
        entry = self.store.jobs()[5]
        entry["state"] = agent.RUNNING
        self.store.save(entry)

        with self.store.job_lock(5):
            self.take(signed_jobs((6, NOW + 600, NOW + 7200)), open=[5, 6])

        self.assertEqual(self.states(), {5: "running", 6: "scheduled"})


class TestScheduling(Jobs):
    def schedule(self, now=NOW):
        with self.store.lock():
            agent.schedule(self.store, self.units, now)

    def test_a_job_whose_time_passed_runs_at_once(self):
        self.take(signed_jobs((5, NOW - 600, NOW + 3600)))

        self.assertEqual(self.units.started, [5])
        self.assertEqual(self.units.timers, {})

    def test_the_timers_are_made_again_after_a_reboot(self):
        self.take(signed_jobs((5, NOW + 3600, NOW + 7200)))
        self.units = FakeUnits()

        self.schedule()

        self.assertEqual(self.units.timers, {5: NOW + 3600})

    def test_a_waiting_timer_is_not_made_again(self):
        self.take(signed_jobs((5, NOW + 3600, NOW + 7200)))
        self.units.timers[5] = "the first"

        self.schedule()

        self.assertEqual(self.units.timers, {5: "the first"})

    def test_a_job_passed_while_the_system_was_off_runs_at_once(self):
        self.take(signed_jobs((5, NOW + 3600, NOW + 7200)))
        self.units = FakeUnits()

        self.schedule(NOW + 3700)

        self.assertEqual(self.units.started, [5])

    def test_a_job_whose_expiry_passed_is_expired(self):
        self.take(signed_jobs((5, NOW + 3600, NOW + 7200)))

        self.schedule(NOW + 7300)

        self.assertEqual(self.states(), {5: "expired"})
        self.assertEqual(self.store.jobs()[5]["ended"], NOW + 7300)
        self.assertEqual(self.units.timers, {})

    def test_a_job_that_expired_before_it_was_accepted_is_expired(self):
        self.take(signed_jobs((5, NOW - 7200, NOW - 3600)))

        self.assertEqual(self.states(), {5: "expired"})
        self.assertEqual(self.units.started, [])

    def test_a_running_job_that_was_broken_off_failed(self):
        self.take(signed_jobs((5, NOW + 3600, NOW + 7200)))
        entry = self.store.jobs()[5]
        entry["state"] = agent.RUNNING
        self.store.save(entry)

        with self.store.job_lock(5):
            self.schedule()
        self.assertEqual(self.states(), {5: "running"})

        self.schedule()
        self.assertEqual(self.states(), {5: "failed"})


class TestRunning(Jobs):
    def test_a_job_that_ends_with_0_is_ok(self):
        self.take(signed_jobs((5, NOW - 60, NOW + 3600)))

        self.assertEqual(self.run_job(5), 0)

        entry = self.store.jobs()[5]
        self.assertEqual(entry["state"], "ok")
        self.assertGreaterEqual(entry["started"], NOW)
        self.assertGreaterEqual(entry["ended"], entry["started"])

    def test_a_job_that_does_not_end_with_0_failed(self):
        self.take(signed_jobs((5, NOW - 60, NOW + 3600)))

        self.assertEqual(self.run_job(5, command=("false",)), 1)

        self.assertEqual(self.states(), {5: "failed"})

    def test_the_command_runs_while_the_job_is_running(self):
        self.take(signed_jobs((5, NOW - 60, NOW + 3600)))
        script = (f"import json, sys; sys.exit(0 if json.load(open({os.path.join(self.store.jobs_dir, '5.json')!r}))"
                  "['state'] == 'running' else 1)")

        self.assertEqual(self.run_job(5, command=(sys.executable, "-c", script)), 0)

    def test_the_signature_is_checked_again(self):
        self.take(signed_jobs((5, NOW - 60, NOW + 3600)))

        self.assertEqual(self.run_job(5, manager_keys=(OTHER_KEY,)), 1)

        entry = self.store.jobs()[5]
        self.assertEqual(entry["state"], "failed")
        self.assertIsNone(entry["started"])

    def test_the_expiry_is_checked_again(self):
        self.take(signed_jobs((5, NOW - 60, NOW + 3600)))
        with unittest.mock.patch.object(agent.time, "time", return_value=NOW + 3700):
            self.assertEqual(self.run_job(5), 1)

        self.assertEqual(self.states(), {5: "expired"})

    def test_a_job_does_not_run_before_its_time(self):
        self.take(signed_jobs((5, NOW + 3600, NOW + 7200)))

        self.assertEqual(self.run_job(5), 1)

        self.assertEqual(self.states(), {5: "scheduled"})

    def test_only_a_scheduled_job_runs(self):
        self.take(signed_jobs((5, NOW - 60, NOW + 3600), (6, NOW - 60, NOW + 3600)))

        self.assertEqual(self.run_job(5), 1)
        self.assertEqual(self.run_job(7), 1)
        self.assertEqual(self.states(), {5: "cancelled", 6: "scheduled"})

    def test_a_job_runs_once_at_a_time(self):
        self.take(signed_jobs((5, NOW - 60, NOW + 3600)))

        with self.store.job_lock(5):
            self.assertEqual(self.run_job(5), 1)

        self.assertEqual(self.states(), {5: "scheduled"})


class Runs(Jobs):
    """Jobs of the commands upgrade, other and reboot, as a newer job cancels one with the same
    command. The runs are threads, each job with a command that logs its start and end."""

    def setUp(self):
        super().setUp()
        self.record = os.path.join(self.store.directory, "record")
        self.gate = os.path.join(self.store.directory, "gate")
        self.enterContext(unittest.mock.patch.object(agent, "TURN_INTERVAL", 0.02))
        self.enterContext(unittest.mock.patch.object(job, "COMMANDS", ["upgrade", "other", "reboot"]))
        self.commands(upgrade=self.command("upgrade"), other=self.command("other"))

    def commands(self, **commands):
        self.enterContext(unittest.mock.patch.dict(agent.COMMANDS, commands))

    def command(self, name, gated=False, status=0):
        """A command that records its start and its end, in between waits for the gate."""
        wait = f"while [ ! -e {self.gate} ]; do sleep 0.02; done; " if gated else ""
        return ["sh", "-c", f"echo {name} start >> {self.record}; {wait}"
                            f"echo {name} end >> {self.record}; exit {status}"]

    def open_gate(self):
        with open(self.gate, "w"):
            pass

    def recorded(self):
        return (agent.read_file(self.record) or "").splitlines()

    def add(self, sequence, command, not_before=NOW - 60, expires=NOW + 3600):
        """Accepts a job, whose timer is gone as it elapsed."""
        signed = job.sign_all([{"sequence": sequence, "host": HOST, "command": command,
                                "not_before": not_before, "expires": expires}], MANAGER)
        self.take(signed)

    def start(self, sequence, manager_keys=None):
        """Starts a run in a thread, as its service."""
        keys = [MANAGER_KEY] if manager_keys is None else manager_keys
        self.units.running.add(sequence)

        def target():
            agent.run_job(self.store, self.units, sequence, lambda: list(keys))
            self.units.running.discard(sequence)

        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        return thread

    def wait(self, condition):
        deadline = time.monotonic() + 20
        while not condition():
            self.assertLess(time.monotonic(), deadline, self.log.getvalue())
            time.sleep(0.01)

    def join(self, *threads):
        for thread in threads:
            thread.join(20)
            self.assertFalse(thread.is_alive(), self.log.getvalue())


class TestOneAtATime(Runs):
    def test_the_next_job_starts_when_the_one_before_it_ends(self):
        for status, result in ((0, "ok"), (3, "failed")):
            with self.subTest(result=result):
                self.commands(upgrade=self.command("upgrade", gated=True, status=status))
                base = self.store.highest()
                self.add(base + 1, "upgrade")
                self.add(base + 2, "other")
                first = self.start(base + 1)
                self.wait(lambda: self.recorded() == ["upgrade start"])
                second = self.start(base + 2)
                self.wait(lambda: f"Job {base + 2} waits for job {base + 1}." in self.log.getvalue())
                time.sleep(0.1)
                self.assertEqual(self.recorded(), ["upgrade start"])
                self.assertEqual(self.states()[base + 2], "scheduled")

                self.open_gate()
                self.join(first, second)

                self.assertEqual(self.recorded(), ["upgrade start", "upgrade end", "other start", "other end"])
                self.assertEqual(self.states(), {base + 1: result, base + 2: "ok"})
                os.remove(self.gate)
                os.remove(self.record)
                for sequence in (base + 1, base + 2):
                    self.store.remove(sequence)

    def test_the_lower_number_runs_first_also_when_it_starts_later(self):
        self.add(5, "upgrade")
        self.add(6, "other")
        # The timer of job 5 is there, but has not started its service yet.
        self.units.timers[5] = NOW - 60
        second = self.start(6)
        self.wait(lambda: "Job 6 waits for job 5." in self.log.getvalue())

        first = self.start(5)
        self.units.stop(5)
        self.join(first, second)

        self.assertEqual(self.recorded(), ["upgrade start", "upgrade end", "other start", "other end"])

    def test_a_running_job_with_a_higher_number_is_waited_for(self):
        self.commands(other=self.command("other", gated=True))
        self.add(5, "upgrade")
        self.add(6, "other")
        second = self.start(6)
        self.wait(lambda: self.recorded() == ["other start"])
        first = self.start(5)
        self.wait(lambda: "Job 5 waits for job 6." in self.log.getvalue())

        self.open_gate()
        self.join(first, second)

        self.assertEqual(self.recorded(), ["other start", "other end", "upgrade start", "upgrade end"])

    def test_a_job_that_is_not_due_holds_up_none(self):
        soon = int(time.time()) + 3600
        self.add(5, "upgrade", not_before=soon, expires=soon + 3600)
        self.add(6, "other")

        self.join(self.start(6))

        self.assertEqual(self.states(), {5: "scheduled", 6: "ok"})

    def test_a_job_that_expires_while_it_waits_is_expired(self):
        self.commands(upgrade=self.command("upgrade", gated=True))
        self.add(5, "upgrade")
        self.add(6, "other", expires=NOW + 1800)
        first = self.start(5)
        self.wait(lambda: self.recorded() == ["upgrade start"])
        second = self.start(6)
        self.wait(lambda: "Job 6 waits for job 5." in self.log.getvalue())

        with unittest.mock.patch.object(agent.time, "time", return_value=NOW + 1801):
            self.join(second)

        self.assertEqual(self.states(), {5: "running", 6: "expired"})
        self.open_gate()
        self.join(first)
        self.assertEqual(self.recorded(), ["upgrade start", "upgrade end"])

    def test_an_expired_job_holds_up_none(self):
        # Its timer is still there, and no run has stored yet that it expired.
        self.add(5, "upgrade", expires=NOW + 60)
        self.add(6, "other")
        self.units.timers[5] = NOW - 60

        with unittest.mock.patch.object(agent.time, "time", return_value=NOW + 120):
            self.join(self.start(6))

        self.assertEqual(self.states()[6], "ok")

    def test_a_run_that_was_broken_off_holds_up_none(self):
        self.add(5, "upgrade")
        self.add(6, "other")
        for state in (agent.RUNNING, agent.SCHEDULED):
            # A run, or a wait for its turn, whose process is gone.
            entry = self.store.jobs()[5]
            entry["state"] = state
            self.store.save(entry)
            entry = self.store.jobs()[6]
            entry["state"] = agent.SCHEDULED
            self.store.save(entry)

            self.join(self.start(6))

            self.assertEqual(self.states(), {5: state, 6: "ok"})

    def test_a_run_that_is_killed_lets_the_next_job_start(self):
        self.add(5, "upgrade")
        self.add(6, "other")
        # The lock of a real process, which the kernel frees when it is killed.
        entry = self.store.jobs()[5]
        entry["state"] = agent.RUNNING
        self.store.save(entry)
        script = ("import fcntl, sys, time; f = open(sys.argv[1], 'a'); fcntl.flock(f, fcntl.LOCK_EX); "
                  "print('locked', flush=True); time.sleep(60)")
        process = subprocess.Popen(
            [sys.executable, "-c", script, os.path.join(self.store.jobs_dir, "5.lock")], stdout=subprocess.PIPE)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        process.stdout.readline()
        second = self.start(6)
        self.wait(lambda: "Job 6 waits for job 5." in self.log.getvalue())

        process.kill()
        self.join(second)

        self.assertEqual(self.states(), {5: "running", 6: "ok"})

    def test_a_waiting_job_can_be_cancelled(self):
        self.commands(upgrade=self.command("upgrade", gated=True))
        self.add(5, "upgrade")
        self.add(6, "other")
        first = self.start(5)
        self.wait(lambda: self.recorded() == ["upgrade start"])
        second = self.start(6)
        self.wait(lambda: "Job 6 waits for job 5." in self.log.getvalue())

        self.add(7, "other")
        self.join(second)

        self.assertEqual(self.states(), {5: "running", 6: "cancelled", 7: "scheduled"})
        self.open_gate()
        self.join(first)

    def test_a_key_taken_off_the_list_while_the_job_waits_fails_it(self):
        keys = [MANAGER_KEY]
        self.commands(upgrade=self.command("upgrade", gated=True))
        self.add(5, "upgrade")
        self.add(6, "other")
        first = self.start(5)
        self.wait(lambda: self.recorded() == ["upgrade start"])
        second = self.start(6, manager_keys=keys)
        self.wait(lambda: "Job 6 waits for job 5." in self.log.getvalue())

        keys[0] = OTHER_KEY
        self.open_gate()
        self.join(first, second)

        self.assertEqual(self.states(), {5: "ok", 6: "failed"})
        self.assertEqual(self.recorded(), ["upgrade start", "upgrade end"])

    def test_a_waiting_job_does_not_run_once_the_package_is_removed(self):
        self.commands(upgrade=self.command("upgrade", gated=True))
        self.add(5, "upgrade")
        self.add(6, "other")
        first = self.start(5)
        self.wait(lambda: self.recorded() == ["upgrade start"])

        with unittest.mock.patch.object(agent, "__file__", os.path.join(self.store.directory, "removed")):
            self.join(self.start(6))

        self.assertEqual(self.states(), {5: "running", 6: "scheduled"})
        self.open_gate()
        self.join(first)


class TestReboot(Runs):
    def setUp(self):
        super().setUp()
        # A reboot that starts and goes wrong is over in no time.
        self.enterContext(unittest.mock.patch.object(agent, "REBOOT_LIMIT", 0.3))
        self.commands(reboot=self.command("reboot"))

    def schedule(self, now=NOW):
        with self.store.lock():
            agent.schedule(self.store, self.units, now)

    def started_reboot(self, sequence=5, started=NOW, **times):
        """A job whose process started the reboot and was stopped by the shutdown."""
        self.enterContext(unittest.mock.patch.object(agent, "REBOOT_LIMIT", 900))
        self.add(sequence, "reboot", **times)
        entry = self.store.jobs()[sequence]
        entry.update(state=agent.RUNNING, started=started, boot_id=self.boot_id)
        self.store.save(entry)

    def hold_work(self):
        held = work.hold()
        self.addCleanup(held.close)
        return held

    def waits_for_work(self, sequence):
        return f"Job {sequence} waits for an upgrade, a backup or a restore." in self.log.getvalue()

    def test_the_boot_of_this_system(self):
        with unittest.mock.patch.object(agent, "boot_id", BOOT_ID), \
                unittest.mock.patch.object(agent, "boot_time", BOOT_TIME):
            self.assertRegex(agent.boot_id(), "^[0-9a-f-]{36}$")
            self.assertLess(agent.boot_time(), time.time())

    def test_the_command(self):
        self.assertEqual(COMMANDS["reboot"], ["/usr/bin/systemctl", "start", "--no-block",
                                              "--job-mode=replace-irreversibly", "reboot.target"])

    def test_the_boot_id_is_stored_before_the_reboot_starts(self):
        path = os.path.join(self.store.jobs_dir, "5.json")
        self.commands(reboot=["cp", path, self.record])
        self.add(5, "reboot")

        self.join(self.start(5))

        stored = agent.read_json(self.record)
        self.assertEqual((stored["state"], stored["boot_id"]), ("running", "first"))
        self.assertGreaterEqual(stored["started"], NOW)

    def test_the_work_lock_is_kept_after_the_reboot_started(self):
        self.enterContext(unittest.mock.patch.object(agent, "REBOOT_LIMIT", 1.5))
        self.add(5, "reboot")
        run = self.start(5)
        self.wait(lambda: self.recorded() == ["reboot start", "reboot end"])

        with self.assertRaisesRegex(work.WorkLockError, "about to reboot"):
            work.hold()
        self.assertEqual(agent.reported_jobs(self.store.jobs()), [{"sequence": 5, "state": "scheduled"}])

        self.join(run)
        work.hold().close()

    def test_it_waits_for_the_work_lock(self):
        held = self.hold_work()
        other = self.hold_work()
        self.add(5, "reboot")
        run = self.start(5)
        self.wait(lambda: self.waits_for_work(5))
        held.close()
        time.sleep(0.1)
        self.assertEqual(self.recorded(), [])
        self.assertEqual(self.states(), {5: "scheduled"})

        other.close()
        self.join(run)

        self.assertEqual(self.recorded(), ["reboot start", "reboot end"])

    def test_a_later_job_stays_behind_one_that_waits(self):
        held = self.hold_work()
        self.add(5, "reboot")
        self.add(6, "other")
        first = self.start(5)
        self.wait(lambda: self.waits_for_work(5))
        second = self.start(6)
        self.wait(lambda: "Job 6 waits for job 5." in self.log.getvalue())
        self.assertEqual(self.recorded(), [])

        held.close()
        self.join(first, second)

        self.assertEqual(self.recorded(), ["reboot start", "reboot end", "other start", "other end"])

    def test_a_newer_reboot_job_cancels_one_that_waits(self):
        held = self.hold_work()
        self.add(5, "reboot")
        run = self.start(5)
        self.wait(lambda: self.waits_for_work(5))

        self.add(6, "reboot")
        self.join(run)

        self.assertEqual(self.states(), {5: "cancelled", 6: "scheduled"})
        held.close()
        self.assertEqual(self.recorded(), [])

    def test_the_expiry_passes_while_it_waits(self):
        self.hold_work()
        self.add(5, "reboot")
        run = self.start(5)
        self.wait(lambda: self.waits_for_work(5))

        with unittest.mock.patch.object(agent.time, "time", return_value=NOW + 3601):
            self.join(run)

        self.assertEqual(self.states(), {5: "expired"})
        self.assertEqual(self.recorded(), [])

    def test_a_signature_that_no_longer_verifies_frees_the_work_lock(self):
        self.add(5, "reboot")

        self.join(self.start(5, manager_keys=[OTHER_KEY]))

        self.assertEqual(self.states(), {5: "failed"})
        self.assertEqual(self.recorded(), [])
        work.hold().close()

    def test_a_missing_work_lock_fails(self):
        os.remove(work.LOCK_FILE)
        self.add(5, "reboot")

        self.join(self.start(5))

        self.assertEqual(self.states(), {5: "failed"})
        self.assertEqual(self.recorded(), [])

    def test_it_is_ok_when_the_system_has_restarted(self):
        self.started_reboot()
        self.boot_id, self.boot_time = "second", NOW + 60

        self.schedule(NOW + 180)

        self.assertEqual(self.states(), {5: "ok"})
        self.assertEqual(self.store.jobs()[5]["started"], NOW)

    def test_it_is_ok_when_the_boot_ended_after_the_expiry(self):
        self.started_reboot(expires=NOW + 60)
        self.boot_id, self.boot_time = "second", NOW + 7200

        self.schedule(NOW + 7300)

        self.assertEqual(self.states(), {5: "ok"})

    def test_a_boot_after_its_time_counts_as_the_reboot(self):
        self.add(5, "reboot")
        self.boot_id, self.boot_time = "second", NOW + 60
        self.units.started.clear()

        self.schedule(NOW + 180)

        self.assertEqual(self.states(), {5: "ok"})
        self.assertIsNone(self.store.jobs()[5]["started"])
        self.assertEqual(self.units.started, [])

    def test_a_boot_after_its_time_counts_when_its_turn_comes(self):
        self.add(5, "reboot")
        self.boot_time = NOW - 30

        self.join(self.start(5))

        self.assertEqual(self.states(), {5: "ok"})
        self.assertEqual(self.recorded(), [])

    def test_a_boot_after_its_time_counts_also_before_it_is_accepted(self):
        self.boot_time = NOW - 30
        self.add(5, "reboot")

        self.assertEqual(self.states(), {5: "ok"})
        self.assertEqual(self.units.started, [])

    def test_a_boot_before_its_time_does_not_count(self):
        self.add(5, "reboot", not_before=NOW + 600)
        self.units = FakeUnits()
        self.boot_id, self.boot_time = "second", NOW + 60

        self.schedule(NOW + 180)

        self.assertEqual(self.states(), {5: "scheduled"})
        self.assertEqual(self.units.timers, {5: NOW + 600})

    def test_a_boot_does_not_count_for_an_upgrade(self):
        self.add(5, "upgrade")
        self.boot_time = NOW + 60
        self.units.started.clear()

        self.schedule(NOW + 180)

        self.assertEqual(self.states(), {5: "scheduled"})
        self.assertEqual(self.units.started, [5])

    def test_a_boot_after_the_expiry_is_expired(self):
        self.add(5, "reboot", expires=NOW + 3600)
        self.boot_id, self.boot_time = "second", NOW + 4000

        self.schedule(NOW + 4100)

        self.assertEqual(self.states(), {5: "expired"})

    def test_an_error_of_systemctl_fails_at_once(self):
        self.enterContext(unittest.mock.patch.object(agent, "REBOOT_LIMIT", 900))
        for command in (["sh", "-c", "exit 1"], ["/nonexistent/systemctl"]):
            with self.subTest(command=command):
                self.commands(reboot=command)
                sequence = self.store.highest() + 1
                self.add(sequence, "reboot")

                self.join(self.start(sequence))

                self.assertEqual(self.states()[sequence], "failed")
                work.hold().close()

    def test_a_signal_of_the_shutdown_is_no_error(self):
        self.enterContext(unittest.mock.patch.object(agent, "REBOOT_LIMIT", 1.5))
        self.commands(reboot=["sh", "-c", f"echo killed >> {self.record}; kill -TERM $$"])
        self.add(5, "reboot")
        run = self.start(5)
        self.wait(lambda: self.recorded() == ["killed"])
        time.sleep(0.2)

        self.assertEqual(self.states(), {5: "running"})
        self.join(run)

    def test_it_fails_when_the_system_does_not_restart(self):
        for command in (["true"], ["sleep", "30"]):
            with self.subTest(command=command):
                self.commands(reboot=command)
                sequence = self.store.highest() + 1
                self.add(sequence, "reboot")

                self.join(self.start(sequence))

                self.assertEqual(self.states()[sequence], "failed")
                work.hold().close()
        self.assertIn("has not restarted", self.log.getvalue())

    def test_it_fails_when_its_process_is_gone_and_the_system_does_not_restart(self):
        self.started_reboot()

        self.schedule(NOW + 899)
        self.assertEqual(self.states(), {5: "running"})

        self.units.started.clear()
        self.schedule(NOW + 900)
        self.assertEqual(self.states(), {5: "failed"})
        self.assertEqual(self.units.started, [])

    def test_the_next_job_waits_while_the_reboot_is_under_way(self):
        self.started_reboot(started=int(time.time()))
        self.add(6, "other")
        run = self.start(6)
        self.wait(lambda: "Job 6 waits for job 5." in self.log.getvalue())
        self.assertEqual(self.recorded(), [])

        with unittest.mock.patch.object(agent.time, "time", return_value=NOW + 1000):
            self.join(run)

        self.assertEqual(self.recorded(), ["other start", "other end"])

    def test_a_newer_reboot_job_does_not_cancel_one_that_is_under_way(self):
        self.started_reboot()

        self.add(6, "reboot", not_before=NOW + 600)

        self.assertEqual(self.states(), {5: "running", 6: "scheduled"})

    def test_the_dashboard_learns_the_result_of_the_first_report_after_the_boot(self):
        self.started_reboot()
        self.assertEqual(agent.reported_jobs(self.store.jobs()), [{"sequence": 5, "state": "scheduled"}])
        self.boot_id, self.boot_time = "second", NOW + 60

        self.schedule(NOW + 180)

        self.assertEqual(agent.reported_jobs(self.store.jobs()),
                         [{"sequence": 5, "state": "ok", "started": NOW, "ended": NOW + 180}])


class TestReportAndTakeJobs(Jobs):
    """A run of the agent against a dashboard on a local port, with small limits."""

    def setUp(self):
        super().setUp()
        self.enterContext(unittest.mock.patch.object(agent, "collect", side_effect=lambda jobs, anchors=None: {"host": HOST, "jobs": jobs}))
        self.enterContext(unittest.mock.patch.object(agent, "MAX_REPLY_SIZE", 2000))
        self.received = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def dashboard(self, reply, files=SERVER_FILES):
        """A dashboard with the server key and certificate of files that answers one report with
        reply. Returns its port."""
        received = self.received

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        listener = server.socket
        context = server_context(files)

        def handle():
            # The handshake fails when the agent refuses the dashboard.
            with contextlib.suppress(OSError):
                conn, address = listener.accept()
                server.process_request(context.wrap_socket(conn, server_side=True), address)

        thread = threading.Thread(target=handle, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 10)
        return server.server_port

    def settings(self, **settings):
        return {"manager_keys": [MANAGER_KEY], "read_seconds": 5, "connection_seconds": 10, **settings}

    def run_agent(self, port, anchors=ANCHORS, **settings):
        return agent.report_and_take_jobs(self.store, self.units, self.settings(**settings), anchors, CONFIG_FILE,
                                          "127.0.0.1", port)

    def test_the_jobs_of_the_reply_are_accepted(self):
        reply = json.dumps({"jobs": signed_jobs((5, NOW + 60, NOW + 3600)), "open": [5]}).encode()

        self.assertEqual(self.run_agent(self.dashboard(reply)), 0)

        self.assertEqual(self.received, [{"host": HOST, "jobs": []}])
        self.assertEqual(self.states(), {5: "scheduled"})

    def test_a_reply_above_the_limit_takes_no_job(self):
        reply = json.dumps({"jobs": signed_jobs((5, NOW + 60, NOW + 3600)), "open": [5], "pad": "x" * 2000}).encode()

        self.assertEqual(self.run_agent(self.dashboard(reply)), 1)

        self.assertEqual(self.states(), {})
        self.assertIn("is larger than 2000 bytes", self.log.getvalue())

    def test_a_wrong_time_is_an_error_before_the_report_but_after_the_jobs_are_scheduled(self):
        self.take(signed_jobs((5, NOW + 60, NOW + 3600)))
        self.units.timers.clear()

        for settings, message in (({"read_seconds": -1}, "needs a whole number from 0 up for read_seconds"),
                                  ({"connection_seconds": "60"}, "needs a whole number from 0 up for connection_seconds"),
                                  ({"read_seconds": 30, "connection_seconds": 20},
                                   "needs connection_seconds not below read_seconds when both are above 0")):
            with self.subTest(settings=settings):
                self.assertEqual(self.run_agent(9, **settings), 1)
                self.assertIn(f"Error: The key hd-agent in /etc/hyprdebian/config.json {message}.", self.log.getvalue())

        self.assertEqual(self.received, [])
        self.assertEqual(self.units.timers, {5: NOW + 60})

    def sends_nothing(self, port, anchors=ANCHORS):
        """A run that sends no report and ends with exit status 0, while the stored jobs keep
        their timers (EST-2). Returns the log."""
        self.take(signed_jobs((5, NOW + 60, NOW + 3600)))
        self.units.timers.clear()

        self.assertEqual(self.run_agent(port, anchors), 0)

        self.assertEqual(self.received, [])
        self.assertEqual(self.units.timers, {5: NOW + 60})
        self.assertNotIn("Error", self.log.getvalue())
        return self.log.getvalue()

    def test_without_enrolment_nothing_is_sent(self):
        self.assertIn("this system is not enrolled, so it sends no report",
                      self.sends_nothing(9, estate.Anchors(self.dir)))

    def test_without_a_machine_certificate_nothing_is_sent(self):
        self.assertIn("There is no machine certificate", self.sends_nothing(9, estate.Anchors(PKI.anchors(self.dir))))

    def test_with_an_expired_machine_certificate_nothing_is_sent(self):
        now = int(time.time())
        expired = PKI.issue(f"{HOST}.{DOMAIN}", not_before=now - 7200, not_after=now - 60)
        self.assertIn("expired on", self.sends_nothing(9, estate.Anchors(PKI.anchors(self.dir, expired))))

    def test_a_dashboard_of_another_root_gets_nothing(self):
        files = pki_fixture.self_signed(f"dash.{DOMAIN}", self.dir)
        log = self.sends_nothing(self.dashboard(b"{}", files))
        self.assertIn(f"The dashboard at https://dash.{DOMAIN}/ has a certificate that the estate root does not "
                      "verify", log)

    def test_a_dashboard_with_the_certificate_of_another_name_gets_nothing(self):
        files = PKI.issue(f"web.{DOMAIN}", "server").write(self.dir)
        self.assertIn("does not verify", self.sends_nothing(self.dashboard(b"{}", files)))

    def test_an_unreachable_dashboard_is_an_error(self):
        listener = socket.create_server(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        listener.close()
        self.assertEqual(self.run_agent(port), 1)
        self.assertIn(f"Error: Unable to reach the dashboard at https://dash.{DOMAIN}/", self.log.getvalue())

    def test_without_an_estate_domain_it_is_an_error(self):
        config = os.path.join(self.dir, "config.json")
        with open(config, "w") as f:
            json.dump({}, f)
        self.assertEqual(agent.report_and_take_jobs(self.store, self.units, self.settings(), ANCHORS, config,
                                                    "127.0.0.1", 9), 1)
        self.assertIn("the estate domain is not set", self.log.getvalue())


class TestAgainstTheDashboard(Jobs):
    """The agent against the hd-dashboard of this repository, over TLS with the test estate."""

    def setUp(self):
        super().setUp()
        self.dashboard = load_hd_dashboard()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.database = os.path.join(tmp.name, "dashboard.db")
        self.dashboard.connect(self.database).close()
        self.dashboard.Handler.config = {"history_days": 30, "manager_keys": [MANAGER_KEY]}
        self.dashboard.Handler.database_path = self.database
        files = self.dashboard.TlsFiles(*SERVER_FILES, PKI.root_file(), PKI.crl_file())
        self.server = self.dashboard.Server(("127.0.0.1", 0), self.dashboard.Handler, 5, 10, 8, files, DOMAIN)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.enterContext(unittest.mock.patch.object(agent, "collect", side_effect=lambda jobs, anchors=None: {
            "format": agent.FORMAT, "host": HOST, "jobs": jobs}))

    def run_agent(self, anchors):
        return agent.report_and_take_jobs(self.store, self.units, {"manager_keys": [MANAGER_KEY], "read_seconds": 5,
                                                                   "connection_seconds": 10},
                                          anchors, CONFIG_FILE, "127.0.0.1", self.server.server_port)

    def hosts(self):
        db = self.dashboard.connect(self.database)
        try:
            return {row["name"]: row["serial"] for row in db.execute("SELECT name, serial FROM hosts")}
        finally:
            db.close()

    def test_the_first_report_registers_the_system_and_a_revoked_one_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            machine = PKI.issue(f"{HOST}.{DOMAIN}")
            anchors = estate.Anchors(PKI.anchors(tmp, machine))
            self.assertEqual(self.run_agent(anchors), 0, self.log.getvalue())
            self.assertEqual(self.hosts(), {HOST: machine.serial})

            # A cut-off: the next fetch brings the new CRL file and reloads the dashboard.
            PKI.revoke(machine.serial)
            self.assertTrue(self.server.reload())
            self.assertEqual(self.run_agent(anchors), 1)
            self.assertIn("refused the TLS connection", self.log.getvalue())

    def test_a_system_takes_the_jobs_of_a_manager(self):
        self.assertEqual(self.run_agent(ANCHORS), 0, self.log.getvalue())
        db = self.dashboard.connect(self.database)
        try:
            self.dashboard.accept_jobs(db, json.dumps(signed_jobs((5, NOW - 60, NOW + 3600))).encode(),
                                       [MANAGER_KEY], NOW)
        finally:
            db.close()

        self.assertEqual(self.run_agent(ANCHORS), 0, self.log.getvalue())
        self.assertEqual(self.states(), {5: "scheduled"})


class TestReportedJobs(Jobs):
    def test_the_report_has_the_scheduled_and_the_ended_jobs(self):
        self.take(signed_jobs((5, NOW - 60, NOW + 3600), (6, NOW + 60, NOW + 3600),
                              (7, NOW - 60, NOW + 3600)))
        entry = self.store.jobs()[7]
        entry.update(state=agent.RUNNING, started=NOW)
        self.store.save(entry)

        self.assertEqual(agent.reported_jobs(self.store.jobs()), [
            {"sequence": 5, "state": "cancelled", "started": None, "ended": NOW},
            {"sequence": 6, "state": "cancelled", "started": None, "ended": NOW},
            {"sequence": 7, "state": "scheduled"},
        ])

    def test_ended_jobs_are_removed_once_they_are_not_open(self):
        self.take(signed_jobs((5, NOW + 60, NOW + 3600)))
        self.take(signed_jobs((6, NOW + 60, NOW + 3600)), open=[5, 6])
        self.take(signed_jobs((7, NOW + 60, NOW + 3600)), open=[5, 6, 7])

        self.take([], open=[5, 7])

        self.assertEqual(self.states(), {5: "cancelled", 7: "scheduled"})

    def test_a_scheduled_job_stays_when_it_is_not_open(self):
        self.take(signed_jobs((5, NOW + 60, NOW + 3600)))

        self.take([], open=[])

        self.assertEqual(self.states(), {5: "scheduled"})

    def test_the_dashboard_learns_the_states_of_the_jobs(self):
        dashboard = load_hd_dashboard()
        db = dashboard.connect(":memory:")

        def report():
            body = json.dumps({"format": agent.FORMAT, "host": HOST,
                               "jobs": agent.reported_jobs(self.store.jobs())}).encode()
            reply = dashboard.accept_report(db, body, peer(HOST), DOMAIN, "127.0.0.1", int(time.time()), 30)
            # As it goes over the wire.
            reply = json.loads(json.dumps(reply))
            self.take(reply["jobs"], open=reply["open"])
            return {value["sequence"]: value["state"] for value in dashboard.load_jobs(db)}

        report()
        dashboard.accept_jobs(db, json.dumps(signed_jobs((5, NOW - 60, NOW + 3600))).encode(),
                              [MANAGER_KEY], NOW)
        self.assertEqual(report(), {5: "waiting"})
        self.assertEqual(self.states(), {5: "scheduled"})
        self.assertEqual(report(), {5: "scheduled"})

        self.run_job(5)
        self.assertEqual(report(), {5: "ok"})
        self.assertEqual(self.states(), {})
        self.assertEqual(report(), {5: "ok"})

if __name__ == '__main__':
    unittest.main()
