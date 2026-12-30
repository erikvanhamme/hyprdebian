# Fake commands for the tests of update-bootloader.py: ukify, sbsign, sbverify and lsinitramfs, as
# scripts in a folder that the tests make all of PATH. Each logs what it does to the file in
# FAKE_LOG, one line per call: the name of the command and the name of the file it writes or reads.
#
# The fake ukify writes a small PE32+ file whose contents follow from its options: the files that
# it is given count by their contents, not their paths, so two builds of the same inputs give the
# same file, as with ukify. The fake sbsign signs as sbsign does, enough for without_signature of
# update-bootloader.py: it appends a signature, padded to 8 bytes, and points the security entry
# at it; the signature names the certificate. The fake sbverify checks that the signature names
# the certificate it is given.

import hashlib
import struct
import sys
from pathlib import Path

# The offsets of a PE32+ file as make_pe writes it, as update-bootloader.py reads them.
PE_OFFSET = 64
OPTIONAL_HEADER = PE_OFFSET + 24
SECURITY = OPTIONAL_HEADER + 112 + 4 * 8
OPTIONAL_HEADER_SIZE = 240

FAKE_UKIFY = """#!{python}
import hashlib, os, sys
sys.path.insert(0, {tests!r})
import fakes

options = sys.argv[2:]
output = None
words = []
for option in options:
    name, _, value = option.partition("=")
    if name == "--output":
        output = value
    elif name in ("--linux", "--initrd", "--join-profile", "--stub"):
        words.append(name + "=" + fakes.digest(value))
    elif name == "--section":
        section, _, path = value.partition(":@")
        words.append(name + "=" + section + ":" + fakes.digest(path))
    else:
        words.append(option)
fakes.log("ukify", os.path.basename(output))
with open(output, "wb") as f:
    f.write(fakes.make_pe("\\n".join(words).encode()))
"""

FAKE_SBSIGN = """#!{python}
import sys
sys.path.insert(0, {tests!r})
import fakes

arguments = sys.argv[1:]
cert = arguments[arguments.index("--cert") + 1]
output = arguments[arguments.index("--output") + 1]
source = arguments[-1]
fakes.log("sbsign", source)
fakes.sign(source, output, cert)
"""

FAKE_SBVERIFY = """#!{python}
import sys
sys.path.insert(0, {tests!r})
import fakes

arguments = sys.argv[1:]
cert = arguments[arguments.index("--cert") + 1]
path = arguments[-1]
fakes.log("sbverify", path)
sys.exit(0 if fakes.verifies(path, cert) else 1)
"""

FAKE_LSINITRAMFS = """#!{python}
import sys
sys.path.insert(0, {tests!r})
import fakes

fakes.log("lsinitramfs", sys.argv[1])
with open(sys.argv[1]) as f:
    sys.stdout.write(f.read())
"""


def digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def log(command, what):
    import os

    with open(os.environ["FAKE_LOG"], "a") as f:
        f.write(f"{command} {what}\n")


def make_pe(payload):
    """A PE32+ file with no sections and payload after the headers."""
    header = bytearray(PE_OFFSET)
    header[0:2] = b"MZ"
    struct.pack_into("<I", header, 0x3C, PE_OFFSET)
    optional = bytearray(OPTIONAL_HEADER_SIZE)
    struct.pack_into("<H", optional, 0, 0x20B)
    return bytes(header) + b"PE\0\0" + bytes(20) + bytes(optional) + payload


def signature(cert):
    return b"signed with " + digest(cert).encode()


def sign(source, output, cert):
    data = bytearray(Path(source).read_bytes())
    data += bytes(-len(data) % 8)
    table = signature(cert)
    struct.pack_into("<II", data, SECURITY, len(data), len(table))
    Path(output).write_bytes(bytes(data) + table)


def verifies(path, cert):
    data = Path(path).read_bytes()
    offset, size = struct.unpack_from("<II", data, SECURITY)
    return offset != 0 and data[offset:offset + size] == signature(cert)


def install(folder):
    """Writes the fake commands to folder."""
    tests = str(Path(__file__).resolve().parent)
    for name, script in (("ukify", FAKE_UKIFY), ("sbsign", FAKE_SBSIGN), ("sbverify", FAKE_SBVERIFY),
                         ("lsinitramfs", FAKE_LSINITRAMFS)):
        path = Path(folder) / name
        path.write_text(script.format(python=sys.executable, tests=tests))
        path.chmod(0o755)
