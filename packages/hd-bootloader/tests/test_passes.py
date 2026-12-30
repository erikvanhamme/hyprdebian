# Tests for whole runs of update-bootloader.py, hd-bootloader-update: which files a run builds,
# signs and writes, by the manifest on each ESP, with ukify, sbsign, sbverify and lsinitramfs
# replaced by the scripts of fakes.py, in a folder that is all of PATH, and the text frontend. Also
# the listings of the initrds that it keeps, and that update-esps passes every ESP in one call.

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import fakes  # noqa: E402


def load(name, path):
    # The scripts have a - in their name, or none, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


ub = load("update_bootloader", TESTS.parent / "update-bootloader.py")

OLD = "6.12.120+deb13-hdvm-6adb5f-7a6e-amd64"
NEW = "6.12.121+deb13-hdvm-6adb5f-7a6e-amd64"
ZFS = "usr/lib/modules/x/extra/zfs/zfs.ko\n"


class Pass(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        for name in ("bin", "boot", "modules", "dpkg-info", "var-tmp", "lib"):
            (self.dir / name).mkdir()
        fakes.install(self.dir / "bin")
        self.log = self.dir / "log"
        self.log.touch()
        self.esps = [self.dir / "esp", self.dir / "esp2"]
        for esp in self.esps:
            esp.mkdir()
        self.config = self.dir / "config.json"
        self.settings({"frontend": "text"})
        (self.dir / "lib" / "bootx64-text.efi").write_bytes(fakes.make_pe(b"the bootloader"))
        (self.dir / "lib" / "assets.efi").write_bytes(fakes.make_pe(b"the assets stub"))
        self.stub = self.dir / "linuxx64.efi.stub"
        self.stub.write_text("the stub")
        self.os_release = self.dir / "os-release"
        self.os_release.write_text('ID=debian\nVERSION_CODENAME=trixie\n')
        self.db_key = self.dir / "db.key"
        self.db_cert = self.dir / "db.crt"
        self.db_key.write_text("the key")
        self.db_cert.write_text("the certificate")
        for patcher in (
            mock.patch.dict(os.environ, {"PATH": str(self.dir / "bin"), "FAKE_LOG": str(self.log)}),
            mock.patch.object(ub, "SBIN", str(self.dir / "bin")),
            mock.patch.object(ub, "UKI_STUB", self.stub),
            mock.patch.object(ub, "OS_RELEASE", [self.os_release]),
            mock.patch.object(ub, "UKIFY_CONFIGS", [self.dir / "ukify.conf"]),
            mock.patch.object(ub, "WORK_PARENT", self.dir / "var-tmp"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.kernel(OLD)
        self.kernel(NEW)

    def tearDown(self):
        self.tmp.cleanup()

    def settings(self, settings):
        self.config.write_text(json.dumps(settings))

    def kernel(self, version, initrd=ZFS):
        """A kernel in boot, installed after the ones before."""
        time.sleep(0.01)
        (self.dir / "boot" / f"vmlinuz-{version}").write_text(f"the kernel {version}")
        (self.dir / "boot" / f"initrd.img-{version}").write_text(initrd)

    def run_update(self, esps=None, signed=True):
        """Runs hd-bootloader-update as a new process would, and returns what it printed."""
        for cached in (ub.file_sha256, ub.initrd_files, ub.ukify):
            cached.cache_clear()
        self.log.write_text("")
        argv = ["hd-bootloader-update", "--config", str(self.config), "--bootloader-dir", str(self.dir / "lib"),
                "--assets-stub", str(self.dir / "lib" / "assets.efi"), "--boot-dir", str(self.dir / "boot"),
                "--modules-dir", str(self.dir / "modules"), "--mok", str(self.dir / "no-mok"),
                "--dpkg-info", str(self.dir / "dpkg-info"), "--cache-dir", str(self.dir / "cache"),
                "--db-key", str(self.db_key if signed else self.dir / "no-key"),
                "--db-cert", str(self.db_cert)]
        for esp in self.esps if esps is None else esps:
            argv += ["--esp", str(esp)]
        output = io.StringIO()
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(output):
            ub.main()
        return output.getvalue()

    def calls(self, command=None):
        lines = [line.split(" ", 1) for line in self.log.read_text().splitlines()]
        if command is None:
            return [" ".join(line) for line in lines]
        return [what for name, what in lines if name == command]

    def built(self):
        """The names of the files that ukify built, but the extra profiles."""
        return sorted(name for name in self.calls("ukify") if "profile" not in name)

    def files(self):
        """{path: (contents, mtime)} of every file on the ESPs."""
        result = {}
        for esp in self.esps:
            for path in sorted(esp.rglob("*")):
                if path.is_file():
                    result[str(path)] = (path.read_bytes(), path.stat().st_mtime_ns)
        return result

    def manifest(self, esp):
        return json.loads((esp / ub.MANIFEST).read_text())["files"]

    @staticmethod
    def uki(version):
        return ub.uki_name(version)


class TestFirstRun(Pass):
    def test_each_file_is_built_and_signed_once_and_written_to_both_esps(self):
        output = self.run_update()
        self.assertEqual(self.built(), sorted([self.uki(OLD), self.uki(NEW), "assets.efi", "BOOTX64.EFI"]))
        self.assertEqual(len([name for name in self.calls("ukify") if "profile" in name]), 1)
        self.assertEqual(len(self.calls("sbsign")), 4)
        for path in (f"EFI/Linux/{self.uki(OLD)}", f"EFI/Linux/{self.uki(NEW)}", ub.ASSETS, ub.BOOTLOADER):
            first = (self.esps[0] / path).read_bytes()
            self.assertEqual(first, (self.esps[1] / path).read_bytes())
            self.assertTrue(fakes.verifies(self.esps[0] / path, self.db_cert))
            for esp in self.esps:
                self.assertIn(f"Wrote signed {esp / path}", output)
        for esp in self.esps:
            manifest = self.manifest(esp)
            self.assertEqual(sorted(manifest), sorted([f"EFI/Linux/{self.uki(OLD)}", f"EFI/Linux/{self.uki(NEW)}",
                                                       ub.ASSETS, ub.BOOTLOADER]))
            for path, entry in manifest.items():
                self.assertEqual(entry["size"], (esp / path).stat().st_size)
                self.assertTrue(entry["signed"].startswith("db "))

    def test_unsigned(self):
        output = self.run_update(signed=False)
        self.assertEqual(self.calls("sbsign"), [])
        self.assertIn(f"Wrote unsigned {self.esps[0] / ub.ASSETS}", output)
        self.assertEqual(self.manifest(self.esps[0])[ub.ASSETS]["signed"], "unsigned")

    def test_the_kernel_version_is_given_to_ukify(self):
        self.run_update()
        uki = (self.esps[0] / "EFI" / "Linux" / self.uki(NEW)).read_bytes()
        self.assertIn(f"--uname={NEW}".encode(), uki)


class TestNothingChanged(Pass):
    def test_second_run_builds_writes_and_verifies_nothing(self):
        self.run_update()
        before = self.files()
        output = self.run_update()
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.files(), before)
        self.assertNotIn("Wrote", output)

    def test_without_signing(self):
        self.run_update(signed=False)
        before = self.files()
        self.run_update(signed=False)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.files(), before)


class TestChanges(Pass):
    """A change of an input builds exactly the files that it goes into."""

    def setUp(self):
        super().setUp()
        self.run_update()

    def assert_built(self, expected, changed=True):
        """Runs, and checks that the files expected were built. When changed, the fake ukify builds them
        with other contents, and each is signed once and written to both ESPs; else it builds them as
        they are, and none is written. Either way the next run builds nothing."""
        output = self.run_update()
        self.assertEqual(self.built(), sorted(expected))
        self.assertEqual(len(self.calls("sbsign")), len(expected) if changed else 0)
        self.assertEqual(output.count("Wrote signed"), 2 * len(expected) if changed else 0)
        self.run_update()
        self.assertEqual(self.calls(), [])

    def test_initrd(self):
        (self.dir / "boot" / f"initrd.img-{OLD}").write_text(ZFS + "etc/recovery-hash\n")
        self.assert_built([self.uki(OLD)])

    def test_kernel_image(self):
        (self.dir / "boot" / f"vmlinuz-{NEW}").write_text("another kernel")
        self.assert_built([self.uki(NEW)])

    def test_command_line(self):
        self.settings({"frontend": "text", "cmdline": {"extra": ["mitigations=auto"]}})
        self.assert_built([self.uki(OLD), self.uki(NEW)])

    def test_stub(self):
        self.stub.write_text("another stub")
        # The fake ukify does not read the stub, as ukify does.
        self.assert_built([self.uki(OLD), self.uki(NEW)], changed=False)

    def test_os_release(self):
        self.os_release.write_text('ID=debian\nVERSION_CODENAME=forky\n')
        self.assert_built([self.uki(OLD), self.uki(NEW)], changed=False)

    def test_db_certificate(self):
        self.db_cert.write_text("another certificate")
        self.assert_built([self.uki(OLD), self.uki(NEW), "assets.efi", "BOOTX64.EFI"])
        self.assertTrue(fakes.verifies(self.esps[1] / ub.BOOTLOADER, self.db_cert))

    def test_settings_of_the_menu(self):
        self.settings({"frontend": "text", "timeout": 3})
        self.assert_built(["assets.efi"])

    def test_menu_rows(self):
        (self.dir / "boot" / f"vmlinuz-{OLD}").unlink()
        (self.dir / "boot" / f"initrd.img-{OLD}").unlink()
        self.assert_built(["assets.efi"])
        for esp in self.esps:
            self.assertFalse((esp / "EFI" / "Linux" / self.uki(OLD)).exists())
            self.assertNotIn(f"EFI/Linux/{self.uki(OLD)}", self.manifest(esp))

    def test_new_kernel(self):
        newer = "6.12.122+deb13-hdvm-6adb5f-7a6e-amd64"
        self.kernel(newer)
        self.assert_built([self.uki(newer), "assets.efi"])

    def test_bootloader(self):
        (self.dir / "lib" / "bootx64-text.efi").write_bytes(fakes.make_pe(b"another bootloader"))
        self.assert_built(["BOOTX64.EFI"])

    def test_assets_stub(self):
        (self.dir / "lib" / "assets.efi").write_bytes(fakes.make_pe(b"another assets stub"))
        self.assert_built(["assets.efi"])

    def test_ukify(self):
        with open(self.dir / "bin" / "ukify", "a") as f:
            f.write("# another version\n")
        self.assert_built([self.uki(OLD), self.uki(NEW), "assets.efi", "BOOTX64.EFI"], changed=False)

    def test_ukify_config(self):
        (self.dir / "ukify.conf").write_text("[UKI]\n")
        self.assert_built([self.uki(OLD), self.uki(NEW), "assets.efi", "BOOTX64.EFI"], changed=False)

    def test_one_esp_out_of_date(self):
        """A file that differs on one ESP only is built once and written to that one."""
        (self.esps[1] / ub.ASSETS).write_bytes(b"a broken file")
        before = (self.esps[0] / ub.ASSETS).stat().st_mtime_ns
        self.run_update()
        self.assertEqual(self.built(), ["assets.efi"])
        self.assertEqual((self.esps[0] / ub.ASSETS).stat().st_mtime_ns, before)
        self.assertEqual((self.esps[0] / ub.ASSETS).read_bytes(), (self.esps[1] / ub.ASSETS).read_bytes())


class TestManifest(Pass):
    def setUp(self):
        super().setUp()
        self.run_update()

    def test_missing_manifest_builds_everything_and_rewrites_nothing(self):
        for esp in self.esps:
            (esp / ub.MANIFEST).unlink()
        before = {path: state for path, state in self.files().items() if not path.endswith("manifest.json")}
        output = self.run_update()
        self.assertEqual(self.built(), sorted([self.uki(OLD), self.uki(NEW), "assets.efi", "BOOTX64.EFI"]))
        # Compared with the files on the ESPs, which verify: nothing is signed or written.
        self.assertEqual(self.calls("sbsign"), [])
        self.assertEqual(len(self.calls("sbverify")), 8)
        self.assertNotIn("Wrote", output)
        after = {path: state for path, state in self.files().items() if not path.endswith("manifest.json")}
        self.assertEqual(after, before)
        # The next run builds nothing again.
        self.run_update()
        self.assertEqual(self.calls(), [])

    def test_unreadable_manifest(self):
        (self.esps[0] / ub.MANIFEST).write_text("{not json")
        output = self.run_update()
        self.assertIn("Cannot read", output)
        self.assertEqual(self.built(), sorted([self.uki(OLD), self.uki(NEW), "assets.efi", "BOOTX64.EFI"]))
        self.assertNotIn("Wrote", output)
        self.run_update()
        self.assertEqual(self.calls(), [])

    def test_replaced_file_is_built_and_written_again(self):
        uki = self.esps[0] / "EFI" / "Linux" / self.uki(NEW)
        good = uki.read_bytes()
        uki.write_bytes(b"an older UKI")
        output = self.run_update()
        self.assertEqual(self.built(), [self.uki(NEW)])
        self.assertIn(f"Wrote signed {uki}", output)
        self.assertNotIn(f"Wrote signed {self.esps[1] / 'EFI' / 'Linux' / self.uki(NEW)}", output)
        self.assertEqual(uki.read_bytes(), good)

    def test_missing_file_is_written_again(self):
        (self.esps[1] / ub.BOOTLOADER).unlink()
        self.run_update()
        self.assertEqual(self.built(), ["BOOTX64.EFI"])
        self.assertTrue((self.esps[1] / ub.BOOTLOADER).is_file())

    def test_interrupted_run(self):
        """A run that stops after a file was written and before its entry was leaves the old entry,
        so the next run builds the file again, and writes it only where it differs."""
        (self.dir / "boot" / f"initrd.img-{OLD}").write_text(ZFS + "etc/recovery-hash\n")
        name = f"EFI/Linux/{self.uki(OLD)}"
        old_entry = self.manifest(self.esps[0])[name]
        with mock.patch.object(ub.Esp, "record", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_update()
        self.assertEqual(self.manifest(self.esps[0])[name], old_entry)
        written = (self.esps[0] / name).stat().st_mtime_ns
        output = self.run_update()
        self.assertEqual(self.built(), [self.uki(OLD)])
        self.assertIn(f"Unchanged {self.esps[0] / name}", output)
        self.assertIn(f"Wrote signed {self.esps[1] / name}", output)
        self.assertEqual((self.esps[0] / name).stat().st_mtime_ns, written)
        self.run_update()
        self.assertEqual(self.calls(), [])

    def test_one_esp_at_a_time(self):
        """Runs for one ESP keep the manifest of that one."""
        self.run_update(esps=[self.esps[0]])
        self.assertEqual(self.calls(), [])


class TestKeptUki(Pass):
    """A UKI that is not built again, as one of a refused kernel, is verified only when its entry
    does not say it is signed with the db certificate of now."""

    def test_verified_once(self):
        esp = ub.Esp(self.esps[0])
        name = "EFI/Linux/HyprDebian-Kernel-6.12.100.efi"
        uki = self.esps[0] / name
        uki.parent.mkdir(parents=True)
        uki.write_bytes(fakes.make_pe(b"an old UKI"))
        signing = (self.db_key, self.db_cert)
        with contextlib.redirect_stdout(io.StringIO()):
            ub.keep_signed(esp, name, signing)
        self.assertEqual(self.calls("sbverify"), [str(uki)])
        self.assertEqual(self.calls("sbsign"), [str(uki)])
        self.assertTrue(fakes.verifies(uki, self.db_cert))
        self.log.write_text("")
        with contextlib.redirect_stdout(io.StringIO()):
            ub.keep_signed(ub.Esp(self.esps[0]), name, signing)
        self.assertEqual(self.calls(), [])
        self.assertIsNone(self.manifest(self.esps[0])[name]["fingerprint"])


class TestListings(Pass):
    """The listing of an initrd is kept by its sha256."""

    def listed(self):
        return sorted(Path(path).name for path in self.calls("lsinitramfs"))

    def test_listed_once_while_it_does_not_change(self):
        self.run_update()
        self.assertEqual(self.listed(), [f"initrd.img-{OLD}", f"initrd.img-{NEW}"])
        self.run_update()
        self.assertEqual(self.listed(), [])
        (self.dir / "boot" / f"initrd.img-{OLD}").write_text(ZFS + "etc/recovery-hash\n")
        self.run_update()
        self.assertEqual(self.listed(), [f"initrd.img-{OLD}"])

    def test_checks_run_on_the_kept_listing(self):
        """A pool key in the kept listing still refuses the kernel, once its keylocation names it."""
        key = "etc/zfs/keys/tank.key"
        (self.dir / "boot" / f"initrd.img-{NEW}").write_text(ZFS + key + "\n")
        self.run_update()
        zfs = self.dir / "bin" / "zfs"
        zfs.write_text(f"#!/bin/sh\nprintf 'tank\\ttank\\tfile:///{key}\\n'\n")
        zfs.chmod(0o755)
        with self.assertRaises(SystemExit) as raised:
            self.run_update()
        self.assertIn(f"/{key} of tank", str(raised.exception))
        self.assertEqual(self.listed(), [])

    def test_listing_of_a_removed_initrd_is_removed(self):
        self.run_update()
        kept = self.dir / "cache" / f"initrd.img-{OLD}.json"
        self.assertTrue(kept.is_file())
        (self.dir / "boot" / f"vmlinuz-{OLD}").unlink()
        (self.dir / "boot" / f"initrd.img-{OLD}").unlink()
        self.run_update()
        self.assertFalse(kept.exists())
        self.assertTrue((self.dir / "cache" / f"initrd.img-{NEW}.json").is_file())

    def test_without_a_cache_folder_that_can_be_written(self):
        (self.dir / "cache").write_text("not a folder")
        output = self.run_update()
        self.assertIn("Not keeping the listing", output)
        self.run_update()
        self.assertEqual(self.listed(), [f"initrd.img-{OLD}", f"initrd.img-{NEW}"])


class TestUpdateEsps(unittest.TestCase):
    """update-esps passes every ESP to one hd-bootloader-update."""

    def test_one_call_with_both_esps(self):
        ue = load("update_esps", TESTS.parent / "update-esps")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            log = tmp / "log"
            update = tmp / "hd-bootloader-update"
            update.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> {log}\n")
            update.chmod(0o755)
            (tmp / "efi").mkdir()
            (tmp / "efi2").mkdir()
            checked = []
            with mock.patch.object(ue, "UPDATE", str(update)), \
                    mock.patch.object(ue, "ESP", str(tmp / "efi")), \
                    mock.patch.object(ue, "ESP2", str(tmp / "efi2")), \
                    mock.patch.object(ue, "check", checked.append), \
                    mock.patch.object(ue, "switching_frontend", return_value=False), \
                    mock.patch.object(ue.os, "geteuid", return_value=0), \
                    mock.patch.object(sys, "argv", ["update-esps"]), \
                    contextlib.redirect_stderr(io.StringIO()):
                ue.main()
            self.assertEqual(checked, [str(tmp / "efi"), str(tmp / "efi2")])
            self.assertEqual(log.read_text().splitlines(), [f"--esp {tmp / 'efi'} --esp {tmp / 'efi2'}"])

    def test_a_missing_esp_fails_before_any_is_written(self):
        ue = load("update_esps", TESTS.parent / "update-esps")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "efi").mkdir()
            (tmp / "efi2").mkdir()
            with mock.patch.object(ue, "UPDATE", str(tmp / "never-run")), \
                    mock.patch.object(ue, "ESP", str(tmp / "efi")), \
                    mock.patch.object(ue, "ESP2", str(tmp / "efi2")), \
                    mock.patch.object(ue, "switching_frontend", return_value=False), \
                    mock.patch.object(ue.os, "geteuid", return_value=0), \
                    mock.patch.object(sys, "argv", ["update-esps"]), \
                    contextlib.redirect_stderr(io.StringIO()) as stderr:
                with self.assertRaises(SystemExit) as raised:
                    ue.main()
            self.assertEqual(raised.exception.code, 1)
            self.assertIn("is not mounted", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
