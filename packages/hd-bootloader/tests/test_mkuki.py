# Tests for mkuki.py with the ukify of the computer: the version of the kernel goes into .uname,
# without the autodetection of ukify, and the extra profiles in --profile-dir are built once. The
# kernel and the initrd are files of the test, which ukify takes as they are. Skipped without
# ukify (systemd-ukify) and the stub of systemd-boot-efi.

import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

MKUKI = Path(__file__).resolve().parent.parent / "mkuki.py"
STUB = Path("/usr/lib/systemd/boot/efi/linuxx64.efi.stub")
VERSION = "6.12.122+deb13-hdvm-6adb5f-7a6e-amd64"


def sections(path):
    """{name: data} of the sections of the PE file path."""
    data = path.read_bytes()
    (pe,) = struct.unpack_from("<I", data, 0x3C)
    count, _, _, _, optional_size = struct.unpack_from("<HIIIH", data, pe + 6)
    table = pe + 24 + optional_size
    result = {}
    for n in range(count):
        name, virtual_size, _, raw_size, raw_offset = struct.unpack_from("<8sIIII", data, table + 40 * n)
        result[name.rstrip(b"\0").decode()] = data[raw_offset:raw_offset + min(virtual_size, raw_size)]
    return result


@unittest.skipUnless(shutil.which("ukify") and STUB.is_file(), "needs ukify and systemd-boot-efi")
class TestMkuki(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.kernel = self.dir / f"vmlinuz-{VERSION}"
        self.kernel.write_bytes(b"not a real kernel" * 100)
        self.initrd = self.dir / f"initrd.img-{VERSION}"
        self.initrd.write_bytes(b"not a real initrd" * 100)

    def tearDown(self):
        self.tmp.cleanup()

    def mkuki(self, output, *options):
        return subprocess.run([sys.executable, MKUKI, self.kernel, self.initrd, "--output", output, *options],
                              check=True, capture_output=True, text=True)

    def test_uname_from_the_name_of_the_kernel(self):
        uki = self.dir / "uki.efi"
        result = self.mkuki(uki)
        self.assertNotIn("Kernel version not specified", result.stdout + result.stderr)
        self.assertEqual(sections(uki)[".uname"].rstrip(b"\0").decode(), VERSION)

    def test_uname_given(self):
        uki = self.dir / "uki.efi"
        result = self.mkuki(uki, "--uname", "7.3.1-test")
        self.assertNotIn("Kernel version not specified", result.stdout + result.stderr)
        self.assertEqual(sections(uki)[".uname"].rstrip(b"\0").decode(), "7.3.1-test")

    def test_profiles_built_once(self):
        profiles = self.dir / "profiles"
        first = self.mkuki(self.dir / "first.efi", "--profile-dir", profiles)
        second = self.mkuki(self.dir / "second.efi", "--profile-dir", profiles)
        self.assertEqual(first.stdout.count("--profile=ID=recovery"), 1)
        self.assertEqual(second.stdout.count("--profile=ID=recovery"), 0)
        self.assertTrue((profiles / "profile1.efi").is_file())
        self.assertEqual((self.dir / "first.efi").read_bytes(), (self.dir / "second.efi").read_bytes())


if __name__ == "__main__":
    unittest.main()
