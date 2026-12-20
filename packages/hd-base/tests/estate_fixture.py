# A test estate for the tests of hd-revocation-fetch and hd-cert-renew: a test vault and the issuer
# of hd-ca, set up with hd-ca init in a temporary directory and served on a free port of localhost
# in a thread, as the tests of hd-ca do, and a system enrolled there by a request of a test manager
# key, with its anchors, lists, machine key and certificate, host key and certificate and the
# configuration with the domain in a folder of its own. The commands reach the issuer at
# 127.0.0.1 and check it by the name ca.hdtest.internal against the estate root.
#
# The issuer is the one of packages/hd-ca/lib in this repository, so the tests of hd-base run
# against the real renewal and the real lists.

import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PACKAGES_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.join(PACKAGES_DIR, 'hd-base', 'lib'))
sys.path.insert(0, os.path.join(PACKAGES_DIR, 'hd-ca', 'lib'))
import hd_ca  # noqa: E402
import hd_ca_init  # noqa: E402
import hd_ca_service  # noqa: E402
import hd_ca_vault  # noqa: E402
from hyprdebian import ca_request, estate  # noqa: E402

DOMAIN = "hdtest.internal"
CA = f"ca.{DOMAIN}"
SSH_KEYGEN = "/usr/bin/ssh-keygen"
CONFIG = {"listen": "127.0.0.1", "port": 0, "read_seconds": 5, "connection_seconds": 10,
          "max_connections": 8}


def load_command(name):
    """A command of hd-base without a .py extension, as a module."""
    path = os.path.join(os.path.dirname(__file__), '..', name)
    module_name = name.replace('-', '_')
    loader = importlib.machinery.SourceFileLoader(module_name, path)
    spec = importlib.util.spec_from_loader(module_name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def new_key():
    """An EC P-256 key in PEM, and a certificate signing request for it."""
    key = hd_ca.openssl(["genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"])
    return key, hd_ca.openssl(["req", "-new", "-key", "{key.pem}", "-subj", "/CN=x"],
                              files={"key.pem": key})


class Reloads:
    """Stands in for estate.reload_units: records the units, and reloads them all."""

    def __init__(self):
        self.units = []

    def __call__(self, units):
        self.units.extend(units)
        return list(units)


class Estate(unittest.TestCase):
    """The issuer, running, and a system client enrolled there, in client/."""

    roles = []

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="hd-base-estate-test-")
        self.addCleanup(self.directory.cleanup)
        self.dir = self.directory.name
        self.vault = hd_ca_vault.Vault(self.path("vault"))
        self.vault.init(DOMAIN)
        self.manager_key, manager_public = self.ssh_key("manager")
        self.manager_public = manager_public
        self.manager = ca_request.key_fingerprint(manager_public)
        manager_keys = self.write("manager_keys", manager_public + "\n")
        self.ca_config = self.write("ca-config.json", json.dumps({"hd-network": {"domain": DOMAIN}}))
        os.makedirs(self.path("ca-ssh"))
        self.ssh_key(os.path.join("ca-ssh", "ssh_host_ed25519_key"))
        self.issuer = hd_ca.Issuer(self.path("state"))
        init = hd_ca_init.Init(self.issuer, anchors_dir=self.path("ca-anchors"),
                               server_dir=self.path("state", "server"),
                               host_key=self.path("ca-ssh", "ssh_host_ed25519_key"),
                               config_file=self.ca_config, hostname="ca", start=False)
        init.run(hd_ca_vault.Export.from_archive(self.vault.export_archive()), manager_keys)
        self.start_issuer(manager_public)
        self.enrol()

    def start_issuer(self, manager_public):
        config = dict(CONFIG, manager_keys=[manager_public])
        self.issuer_out = io.StringIO()
        self.server = hd_ca_service.Server(("127.0.0.1", 0), self.issuer, config,
                                           self.path("state", "server"), out=self.issuer_out)
        self.port = self.server.server_address[1]
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()

        def stop():
            self.server.shutdown()
            self.server.server_close()
            thread.join()
        self.addCleanup(stop)

    def enrol(self):
        """Enrols client by a manager request, and installs what enrolment installs in
        client/: the anchors and lists of ca, the machine key and certificate, the host key and
        certificate, and for a role its server or upload key and certificate."""
        name = f"client.{DOMAIN}"
        machine_key, machine_csr = new_key()
        os.makedirs(self.path("client", "ssh"))
        host_key, host_public = self.ssh_key(os.path.join("client", "ssh", "ssh_host_ed25519_key"))
        fields = {"name": name, "roles": list(self.roles), "replace": False, "machine": machine_csr,
                  "server": None, "host": host_public, "upload": None}
        keys = {}
        if set(self.roles) & set(ca_request.SERVER_ROLES):
            keys["server"], fields["server"] = new_key()
        if "buildserver" in self.roles:
            os.makedirs(self.path("client", "upload"))
            keys["upload"], fields["upload"] = self.ssh_key(os.path.join("client", "upload", "id_ed25519"))
        answer = self.ask("enrol", fields)
        anchors = self.path("client", "ca")
        os.makedirs(os.path.join(anchors, "machine"), mode=0o700)
        for file_name in ("estate-root.pem", "host-ca.pub", "user-ca.pub", "crl.pem", "host.krl",
                          "user.krl"):
            shutil.copy(self.path("ca-anchors", file_name), os.path.join(anchors, file_name))
        self.write(os.path.join("client", "ca", "machine", "key.pem"), machine_key, 0o600)
        self.write(os.path.join("client", "ca", "machine", "certificate.pem"), answer["machine"], 0o600)
        self.write(os.path.join("client", "ssh", "ssh_host_ed25519_key-cert.pub"), answer["host"])
        if "server" in keys:
            os.makedirs(self.path("client", "server"), mode=0o700)
            self.write(os.path.join("client", "server", "key.pem"), keys["server"], 0o640)
            self.write(os.path.join("client", "server", "certificate.pem"), answer["server"], 0o640)
        if "upload" in keys:
            self.write(os.path.join("client", "upload", "id_ed25519-cert.pub"), answer["upload"])
        self.client_config = self.write(os.path.join("client", "config.json"),
                                        json.dumps({"hd-network": {"domain": DOMAIN}}))
        self.anchors = estate.Anchors(anchors)

    def path(self, *names):
        return os.path.join(self.dir, *names)

    def write(self, name, data, mode=0o644):
        path = self.path(name)
        with open(path, "wb" if isinstance(data, bytes) else "w") as f:
            f.write(data)
        os.chmod(path, mode)
        return path

    def read(self, *names):
        with open(self.path(*names), "rb") as f:
            return f.read()

    def ssh_key(self, name):
        path = self.path(name)
        subprocess.run([SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", os.path.basename(name),
                        "-f", path], check=True)
        with open(path + ".pub") as f:
            return path, f.read().strip()

    def ask(self, kind, fields):
        """A manager request, carried out by the issuer as its service does once the signature
        verified. Returns the answer."""
        return self.issuer.request(ca_request.new(kind, fields), self.manager)

    def cut_off(self, name=f"client.{DOMAIN}"):
        return self.ask("cut-off", {"name": name})


class FakeIssuer:
    """An HTTPS server with the server certificate of ca that serves fixed files, as a server
    that replays old lists would. Stopped by the test that starts it."""

    def __init__(self, test, files):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(test.path("state", "server", "certificate.pem"),
                                test.path("state", "server", "key.pem"))
        served = files

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                data = served.get(self.path.lstrip("/"))
                self.send_response(200 if data is not None else 404)
                self.send_header("Content-Length", str(len(data or b"")))
                self.end_headers()
                self.wfile.write(data or b"")

            def log_message(self, format, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()

        def stop():
            self.server.shutdown()
            self.server.server_close()
            thread.join()
        test.addCleanup(stop)


# A system for hd-enrol-system: a root folder with what the script reads and writes, and the
# folder the manager pushes.

ENROL_SCRIPT = os.path.join(PACKAGES_DIR, 'hd-base', 'hd-enrol-system')
SOURCES_TEMPLATE = os.path.join(PACKAGES_DIR, 'hd-base', 'templates', 'hyprdebian.sources.j2')
APT_TEMPLATE = os.path.join(PACKAGES_DIR, 'hd-base', 'templates', 'hyprdebian-estate.apt.conf.j2')


def dpkg_status(packages):
    """The text of /var/lib/dpkg/status with the packages installed, and one removed. packages are
    names, or (name, version)."""
    paragraphs = []
    for package in packages:
        name, version = package if isinstance(package, tuple) else (package, "1")
        paragraphs.append(f"Package: {name}\nStatus: install ok installed\nVersion: {version}\n")
    paragraphs.append("Package: hd-removed\nStatus: deinstall ok config-files\nVersion: 1\n")
    return "\n".join(paragraphs)


# The package hd-archive-keyring, with keyrings of OpenPGP packets made up for the tests: the reader
# of hd-enrol-system reads the packets and fingerprints the primary key, and checks nothing of the
# key material. The tests of hd-repo and hd-manager take real keyrings of a test vault.

def pgp_packet(tag, body):
    """An OpenPGP packet in the new format."""
    length = len(body)
    if length < 192:
        header = bytes([length])
    elif length < 8384:
        header = bytes([((length - 192) >> 8) + 192, (length - 192) & 0xFF])
    else:
        header = b"\xff" + length.to_bytes(4, "big")
    return bytes([0xC0 | tag]) + header + body


def pgp_key(seed, tag=6, version=4):
    """A public key packet, or of another tag, such as 14 for a public subkey or 5 for a secret key:
    the version, a time, EdDSA and made-up key material."""
    return pgp_packet(tag, bytes([version]) + (1767225600).to_bytes(4, "big") + bytes([22])
                      + hashlib.sha256(seed.encode()).digest())


def pgp_fingerprint(seed):
    """The fingerprint of the primary key of pgp_key(seed), as RFC 9580 has it for version 4."""
    body = pgp_key(seed)[2:]
    return hashlib.sha1(b"\x99" + len(body).to_bytes(2, "big") + body).hexdigest().upper()


def pgp_keyring(seed, subkeys=("subkey 1",)):
    """A keyring: a primary key, a user ID and subkeys."""
    return (pgp_key(seed) + pgp_packet(13, f"{seed} <repo@example.net>".encode())
            + b"".join(pgp_key(f"{seed} {subkey}", tag=14) for subkey in subkeys))


KEYRING = pgp_keyring("repo")
DEV_KEYRING = pgp_keyring("repo-dev")


def keyring_deb(directory, version=1, keyrings=None, package="hd-archive-keyring", files=None, scripts=None,
                manpage=True):
    """Builds a package hd-archive-keyring_<version>_all.deb in the folder with dpkg-deb: the
    keyrings, {file name in /usr/share/keyrings: bytes}, those of repo and repo-dev by default, the
    man page, other files {path: bytes} and maintainer scripts {name: text}. Returns its path."""
    if keyrings is None:
        keyrings = {"hd-archive-keyring.pgp": KEYRING, "hd-dev-archive-keyring.pgp": DEV_KEYRING}
    stage = tempfile.mkdtemp(prefix="keyring-stage-", dir=directory)
    content = {f"usr/share/keyrings/{name}": data for name, data in keyrings.items()}
    if manpage:
        content["usr/share/man/man7/hd-archive-keyring.7.gz"] = b"man page\n"
    content.update(files or {})
    for path, data in content.items():
        os.makedirs(os.path.dirname(os.path.join(stage, path)), exist_ok=True)
        with open(os.path.join(stage, path), "wb") as f:
            f.write(data)
    os.makedirs(os.path.join(stage, "DEBIAN"))
    with open(os.path.join(stage, "DEBIAN", "control"), "w") as f:
        f.write(f"Package: {package}\nVersion: {version}\nArchitecture: all\nMaintainer: Test <test@example.net>\n"
                "Description: keyrings\n")
    for name, text in (scripts or {}).items():
        with open(os.path.join(stage, "DEBIAN", name), "w") as f:
            f.write(text)
        os.chmod(os.path.join(stage, "DEBIAN", name), 0o755)
    for folder, _, _ in os.walk(stage):
        os.chmod(folder, 0o755)
    path = os.path.join(directory, f"hd-archive-keyring_{version}_all.deb")
    subprocess.run(["dpkg-deb", "--root-owner-group", "--build", stage, path], check=True, capture_output=True)
    shutil.rmtree(stage)
    return path


class FakeRoot:
    """The root folder of a system: dpkg status, version, configuration with the domain, apt
    sources, ssh host keys of three types, the templates folder, and the commands the script runs,
    recorded."""

    def __init__(self, directory, name="client", packages=("hd-base", "hd-agent"), version="1.148",
                 domain=DOMAIN, suite="unstable", sources=False):
        self.root = directory
        self.name = name
        self.commands = []
        self.home = os.path.join(directory, "home", "rsq")
        os.makedirs(self.home)
        self.set_packages(packages)
        major, minor = version.split(".")
        self.write("etc/hyprdebian/version.json", json.dumps({"major": int(major), "minor": int(minor)}))
        network = {"interfaces": {}}
        if domain is not None:
            network["domain"] = domain
        self.write("etc/hyprdebian/config.json", json.dumps({"hd-network": network, "hd-agent": {"read_seconds": 5}}))
        self.write("etc/apt/sources.list.d/debian.sources", f"Types: deb\nURIs: https://deb.debian.org/debian/\n"
                   f"Suites: {suite}\nComponents: main\n")
        if sources:
            self.write("etc/apt/sources.list.d/hyprdebian.sources", f"Types: deb\nURIs: http://repo/\n"
                       f"Suites: {suite}\nComponents: main\n")
        os.makedirs(self.path("etc/ssh"))
        subprocess.run([SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", "old",
                        "-f", self.path("etc/ssh/ssh_host_ed25519_key")], check=True)
        # OpenSSH 10 of unstable also makes an ML-DSA hybrid host key.
        for key_type in ("rsa", "ecdsa", "mldsa44_ed25519"):
            self.write(f"etc/ssh/ssh_host_{key_type}_key", "old private key\n")
            self.write(f"etc/ssh/ssh_host_{key_type}_key.pub", "old public key\n")
        self.write("etc/ssh/sshd_config", "# sshd\n")

    def path(self, relative):
        return os.path.join(self.root, relative)

    def write(self, relative, data, mode=0o644):
        path = self.path(relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb" if isinstance(data, bytes) else "w") as f:
            f.write(data)
        os.chmod(path, mode)
        return path

    def read(self, relative):
        with open(self.path(relative)) as f:
            return f.read()

    def read_bytes(self, relative):
        with open(self.path(relative), "rb") as f:
            return f.read()

    def exists(self, relative):
        return os.path.exists(self.path(relative))

    def set_packages(self, packages):
        self.write("var/lib/dpkg/status", dpkg_status(packages))

    def add_timers(self):
        for timer in ("hd-cert-renew.timer", "hd-revocation-fetch.timer"):
            self.write(f"usr/lib/systemd/system/{timer}", "[Timer]\n")

    def host_key(self):
        with open(self.path("etc/ssh/ssh_host_ed25519_key.pub")) as f:
            return " ".join(f.read().split()[:2])

    def install_deb(self, deb):
        """What dpkg -i does here: unpacks the package into the root, and adds it to the status
        and the lists of the files of the packages."""
        fields = subprocess.run(["dpkg-deb", "-f", deb, "Package", "Version"], check=True, capture_output=True,
                                text=True).stdout
        name = re.search(r"^Package: (\S+)$", fields, re.M).group(1)
        version = re.search(r"^Version: (\S+)$", fields, re.M).group(1)
        subprocess.run(["dpkg-deb", "-x", deb, self.root], check=True, capture_output=True)
        listing = subprocess.run(["dpkg-deb", "-c", deb], check=True, capture_output=True, text=True).stdout
        paths = ["/" + line.split()[-1].lstrip("./").rstrip("/") for line in listing.splitlines()]
        self.write(f"var/lib/dpkg/info/{name}.list", "".join(path + "\n" for path in paths))
        status = self.read("var/lib/dpkg/status")
        paragraphs = [paragraph for paragraph in status.split("\n\n")
                      if paragraph.strip() and not paragraph.startswith(f"Package: {name}\n")]
        paragraphs.append(f"Package: {name}\nStatus: install ok installed\nVersion: {version}\n")
        self.write("var/lib/dpkg/status", "\n\n".join(paragraph.strip("\n") + "\n" for paragraph in paragraphs))

    def system(self, module, hostname=None):
        """The System of the script module on this root. dpkg -i installs a package here."""
        def command(arguments):
            self.commands.append(arguments)
            if arguments[:2] == ["/usr/bin/dpkg", "-i"]:
                self.install_deb(arguments[2])
            return ""
        return module.System(root=self.root, hostname=hostname or self.name, user="rsq", home=self.home,
                             command=command, owner=lambda user: (os.getuid(), os.getgid()))


def push_folder(test, directory, manager_keys, version=1):
    """Fills the folder the manager pushes, from the anchors and lists of the test estate, with a
    package hd-archive-keyring of the version."""
    os.makedirs(directory, exist_ok=True)
    for file_name in ("estate-root.pem", "host-ca.pub", "user-ca.pub", "crl.pem", "host.krl", "user.krl"):
        shutil.copy(test.path("ca-anchors", file_name), os.path.join(directory, file_name))
    with open(os.path.join(directory, "manager_keys"), "w") as f:
        f.write("".join(key + "\n" for key in manager_keys))
    keyring_deb(directory, version)
    shutil.copy(SOURCES_TEMPLATE, os.path.join(directory, "hyprdebian.sources.j2"))
    shutil.copy(APT_TEMPLATE, os.path.join(directory, "hyprdebian-estate.apt.conf.j2"))
    shutil.copy(ENROL_SCRIPT, os.path.join(directory, "hd-enrol-system"))
    return directory
