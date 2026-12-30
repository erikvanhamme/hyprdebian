"""The anchors of the estate on a system, and what the units of hd-base do with them.

The package hd-base installs this as /usr/lib/python3/dist-packages/hyprdebian/estate.py, since
2.3. hd-revocation-fetch and hd-cert-renew import it:

    import sys
    sys.dont_write_bytecode = True
    from hyprdebian import estate

    anchors = estate.Anchors()
    if anchors.installed():
        ...

A system is in the estate once enrolment, or hd-ca init on ca, installed the anchors in
ANCHORS_DIR, /etc/hyprdebian/ca: the X.509 root of the Estate CA, estate-root.pem, switches estate
mode on (DOM-3), not the domain. Next to it are the combined CRL file crl.pem, the KRLs host.krl
and user.krl, and host-ca.pub and user-ca.pub, the online and the standby ssh CA keys; the machine
key and certificate are in its folder machine/, root 0600. Without estate-root.pem the units of
hd-base that use them do nothing.

The issuer serves the lists at https://ca.<domain>/, checked against the estate root alone. The
CRL file holds the CRL of the root, signed in the offline vault, and one CRL of each intermediate,
all with the CRL Number of the issuer; a KRL carries its krl_version. A list is only ever replaced
by a newer one (REV-5), by an atomic rename.
"""

import base64
import datetime
import hashlib
import http.client
import json
import os
import re
import socket
import ssl
import subprocess
import tempfile

ANCHORS_DIR = "/etc/hyprdebian/ca"
ROOT = "estate-root.pem"
CRL = "crl.pem"
KRL = {"host": "host.krl", "user": "user.krl"}
SSH_CA = {"host": "host-ca.pub", "user": "user-ca.pub"}
# The lists of the issuer, in the order they are fetched.
LISTS = [CRL, KRL["host"], KRL["user"]]
# The short names of the hosts of the estate, from GET /hosts of the issuer, for the tab
# completion of bash (SSH-19); and the label a name must be, as the issuer checks it.
HOSTS = "hosts"
HOST_LABEL = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
MACHINE_DIR = "machine"
KEY = "key.pem"
CERTIFICATE = "certificate.pem"
CONFIG_FILE = "/etc/hyprdebian/config.json"
NETWORK_KEY = "hd-network"
# The host name of the issuer (CA-6), and the port it serves on.
CA_HOST = "ca"
CA_PORT = 443
# The estate root in the store of the system (TLS-5), which update-ca-certificates adds to
# /etc/ssl/certs.
STORE_FILE = "/usr/local/share/ca-certificates/hyprdebian-estate-root.crt"
UPDATE_CA_CERTIFICATES = "/usr/sbin/update-ca-certificates"
OPENSSL = "/usr/bin/openssl"
SSH_KEYGEN = "/usr/bin/ssh-keygen"
SYSTEMCTL = "/usr/bin/systemctl"
# How long a connection to the issuer may take, in seconds, and the largest answer read from it.
TIMEOUT = 30
MAX_ANSWER = 16 * 1024 * 1024

PEM_BLOCK = re.compile(r"-----BEGIN ([A-Z0-9 ]+)-----\r?\n[A-Za-z0-9+/=\r\n]+-----END \1-----\r?\n?")


class EstateError(Exception):
    """An anchor, a list, a certificate or an answer of the issuer that is missing or wrong."""


class Anchors:
    """The anchors and the machine key and certificate of a system, in a folder."""

    def __init__(self, directory=ANCHORS_DIR):
        self.directory = directory

    def path(self, *names):
        return os.path.join(self.directory, *names)

    def installed(self):
        """True once the estate root is installed: the system is in the estate."""
        return os.path.isfile(self.path(ROOT))

    def root(self):
        return self.path(ROOT)

    def machine_key(self):
        return self.path(MACHINE_DIR, KEY)

    def machine_certificate(self):
        return self.path(MACHINE_DIR, CERTIFICATE)


def domain(config_file=CONFIG_FILE):
    """The estate domain, the field domain of the key hd-network of the configuration (DOM-1).
    Raises EstateError when it is not set."""
    try:
        with open(config_file, encoding="utf-8") as f:
            config = json.load(f)
    except FileNotFoundError:
        config = {}
    except (OSError, ValueError) as error:
        raise EstateError(f"cannot read {config_file}: {error}") from None
    network = config.get(NETWORK_KEY) if isinstance(config, dict) else None
    value = network.get("domain") if isinstance(network, dict) else None
    if not isinstance(value, str) or not value:
        raise EstateError(f"the estate domain is not set in the key {NETWORK_KEY} of {config_file}; "
                          "set it with hd-network-domain")
    return value


def run(command, input=None):
    """Runs a command. Returns its output; raises EstateError when it fails."""
    result = subprocess.run(command, input=input, capture_output=True)
    if result.returncode != 0:
        message = result.stderr.decode(errors="replace").strip().splitlines()
        raise EstateError(f"{os.path.basename(command[0])} failed: "
                          f"{message[-1] if message else 'exit code ' + str(result.returncode)}")
    return result.stdout


def openssl(arguments, input=None, files=None):
    """Runs openssl with the arguments. files maps names to contents, which are written into a
    temporary folder first; an argument {name} becomes the path of that file there. Returns its
    output, as text."""
    if isinstance(input, str):
        input = input.encode()
    with tempfile.TemporaryDirectory(prefix="hd-estate-") as directory:
        paths = {}
        for name, data in (files or {}).items():
            paths[name] = os.path.join(directory, name)
            with open(paths[name], "wb") as f:
                f.write(data.encode() if isinstance(data, str) else data)
        command = [OPENSSL] + [paths[argument[1:-1]] if argument[1:-1] in paths else argument
                               for argument in arguments]
        return run(command, input).decode()


def pem_blocks(text, label):
    """The PEM blocks of a label in a text, each ending in a newline."""
    if isinstance(text, bytes):
        text = text.decode("ascii", errors="replace")
    return [block.group(0).rstrip("\r\n") + "\n" for block in PEM_BLOCK.finditer(text)
            if block.group(1) == label]


# The lists.

def crl_numbers(data, root_pem):
    """The CRL Numbers of a combined CRL file: (that of the CRL of the root, the highest of the
    other CRLs, those of the intermediates, which the issuer gives its own number). The CRL of the
    root is the one whose signature the root verifies; there must be exactly one. Raises
    EstateError when the file is no combined CRL file of this root."""
    if isinstance(data, bytes):
        try:
            data = data.decode("ascii")
        except UnicodeDecodeError:
            raise EstateError("the CRL file is not PEM") from None
    blocks = pem_blocks(data, "X509 CRL")
    if not blocks or len(blocks) != len(PEM_BLOCK.findall(data)) or PEM_BLOCK.sub("", data).strip():
        raise EstateError("the CRL file is not a list of CRLs in PEM")
    root = None
    numbers = []
    for block in blocks:
        try:
            text = openssl(["crl", "-noout", "-crlnumber"], input=block)
        except EstateError:
            raise EstateError("the CRL file holds a CRL that openssl cannot read") from None
        number = re.search(r"^crlNumber=0x([0-9A-Fa-f]+)$", text, re.M)
        if not number:
            raise EstateError("the CRL file holds a CRL without a CRL Number")
        try:
            openssl(["crl", "-noout", "-CAfile", "{root.pem}"], input=block, files={"root.pem": root_pem})
        except EstateError:
            numbers.append(int(number.group(1), 16))
            continue
        if root is not None:
            raise EstateError("the CRL file holds two CRLs of the root")
        root = int(number.group(1), 16)
    if root is None:
        raise EstateError("the CRL file holds no CRL signed by the estate root")
    return root, max(numbers, default=0)


def krl_version(data):
    """The krl_version of a KRL, as ssh-keygen -Q -l reads it. Raises EstateError when it is no
    KRL."""
    with tempfile.TemporaryDirectory(prefix="hd-estate-") as directory:
        path = os.path.join(directory, "krl")
        with open(path, "wb") as f:
            f.write(data)
        try:
            text = run([SSH_KEYGEN, "-Q", "-l", "-f", path]).decode(errors="replace")
        except EstateError:
            raise EstateError("the KRL cannot be read by ssh-keygen") from None
    version = re.search(r"^# KRL version (\d+)$", text, re.M)
    if not version:
        raise EstateError("the KRL has no krl_version")
    return int(version.group(1))


def ssh_fingerprint(blob):
    """The SHA256 fingerprint of an ssh public key blob, as ssh prints it."""
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")


class Krl:
    """What a KRL revokes, as ssh-keygen -Q -l lists it: keys by their SHA256 fingerprint, and
    certificates of a CA by serial, by a range of serials or by Key ID. A CA of None stands for
    any CA (a wildcard CA)."""

    FINGERPRINT = re.compile(r"\bSHA256:[A-Za-z0-9+/]+")
    CA_HEADER = re.compile(r"^# (?:Wildcard )?CA key(?: \S+ (SHA256:[A-Za-z0-9+/]+))?")
    SERIAL = re.compile(r"^serial: (\d+)(?:-(\d+))?$")

    def __init__(self, listing):
        self.keys = set()
        self.serials = {}
        self.key_ids = {}
        ca = False
        for line in listing.splitlines():
            line = line.strip()
            header = self.CA_HEADER.match(line)
            if header:
                ca = header.group(1)
                self.serials.setdefault(ca, [])
                self.key_ids.setdefault(ca, set())
                continue
            if not line or line.startswith("#"):
                continue
            if line.startswith("hash: "):
                found = self.FINGERPRINT.search(line)
                if found:
                    self.keys.add(found.group(0))
                continue
            serial = self.SERIAL.match(line)
            if serial and ca is not False:
                first = int(serial.group(1))
                self.serials[ca].append((first, int(serial.group(2) or first)))
                continue
            if line.startswith("id: ") and ca is not False:
                self.key_ids[ca].add(line[len("id: "):])
                continue
            try:
                _, blob = ssh_public_blob(line)
            except EstateError:
                continue
            self.keys.add(ssh_fingerprint(blob))

    def revokes(self, key, serial=None, key_id=None, ca=None):
        """True when the KRL revokes a key, by the SHA256 fingerprint of the key, or a certificate
        of it with that serial and Key ID from the CA of that fingerprint."""
        if key in self.keys or (ca is not None and ca in self.keys):
            return True
        if ca is None:
            return False
        for scope in (ca, None):
            if serial is not None and any(first <= serial <= last
                                          for first, last in self.serials.get(scope, [])):
                return True
            if key_id is not None and key_id in self.key_ids.get(scope, set()):
                return True
        return False


def krl_contents(path):
    """What the KRL in path revokes, a Krl. Raises EstateError when it is no KRL."""
    try:
        text = run([SSH_KEYGEN, "-Q", "-l", "-f", path]).decode(errors="replace")
    except EstateError:
        raise EstateError(f"{path} cannot be read by ssh-keygen as a KRL") from None
    return Krl(text)


def list_version(name, data, root_pem):
    """The version of a list, which grows with every new list of the issuer: for the CRL file
    (CRL Number of the issuer, CRL Number of the root), for a KRL its krl_version."""
    if name == CRL:
        root, issuer = crl_numbers(data, root_pem)
        return issuer, root
    return krl_version(data)


def newer(name, new, old):
    """True when the version new of a list is newer than old, None for a list the system does not
    have. A CRL file is newer when the issuer's CRL Number is higher and the root's is not
    lower."""
    if old is None:
        return True
    if name == CRL:
        return new[0] > old[0] and new[1] >= old[1]
    return new > old


def describe(name, version):
    if version is None:
        return "none"
    if name == CRL:
        return f"CRL Number {version[0]} (of the root {version[1]})"
    return f"krl_version {version}"


def host_names(data):
    """The names of a list of hosts, bytes with one short host name per line, in their order.
    Raises EstateError when a line is no host label, so nothing else can reach an ssh config."""
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        raise EstateError("the list of hosts is not ASCII") from None
    if text and not text.endswith("\n"):
        raise EstateError("the list of hosts does not end with a newline")
    names = text[:-1].split("\n") if text else []
    for number, name in enumerate(names, 1):
        if not HOST_LABEL.fullmatch(name):
            raise EstateError(f"line {number} of the list of hosts is no host name: {name[:70]!r}")
    return names


# Files.

def replace_file(path, data, mode=0o644, like=None):
    """Writes data to path by an atomic rename: a reader sees the old file or the new one, never
    a part. The new file gets the owner, the group and the mode of the file like when it exists,
    otherwise root's and mode."""
    if isinstance(data, str):
        data = data.encode()
    directory = os.path.dirname(path) or "."
    uid = gid = None
    if like is not None and os.path.exists(like):
        status = os.stat(like)
        uid, gid, mode = status.st_uid, status.st_gid, status.st_mode & 0o7777
    descriptor, temporary = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", dir=directory)
    try:
        with os.fdopen(descriptor, "wb") as f:
            os.fchmod(f.fileno(), mode)
            if uid is not None and (uid, gid) != (os.geteuid(), os.getegid()):
                os.fchown(f.fileno(), uid, gid)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def read_file(path):
    """The bytes of a file, or None when it does not exist."""
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


def install_root_in_store(root_file, store_file=STORE_FILE, update=UPDATE_CA_CERTIFICATES):
    """Puts the estate root in the store of the system, with update-ca-certificates (TLS-5), when
    it is not there or another one is. Returns True when it did."""
    root = read_file(root_file)
    if root is None or read_file(store_file) == root:
        return False
    os.makedirs(os.path.dirname(store_file), mode=0o755, exist_ok=True)
    replace_file(store_file, root, 0o644)
    run([update])
    return True


# Units.

def reload_units(units, systemctl=SYSTEMCTL):
    """Reloads each of the units that runs and can reload; one that does not run, or cannot
    reload, is left alone. Returns the units it reloaded; raises EstateError when a reload
    failed."""
    reloaded = []
    for unit in units:
        result = subprocess.run([systemctl, "show", "--property=ActiveState,CanReload", unit],
                                capture_output=True, text=True)
        properties = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
        if properties.get("ActiveState") != "active" or properties.get("CanReload") != "yes":
            continue
        run([systemctl, "reload", unit])
        reloaded.append(unit)
    return reloaded


def restart_units(units, systemctl=SYSTEMCTL):
    """Restarts each of the units that runs; one that does not run is left alone. For a service
    that reads its files at its start alone. Returns the units it restarted; raises EstateError
    when a restart failed."""
    restarted = []
    for unit in units:
        result = subprocess.run([systemctl, "show", "--property=ActiveState", unit],
                                capture_output=True, text=True)
        if result.stdout.strip() != "ActiveState=active":
            continue
        run([systemctl, "restart", unit])
        restarted.append(unit)
    return restarted


# The issuer.

def tls_context(root_file, certificate=None, key=None):
    """The TLS context of a connection to an estate server: TLS 1.3, the server checked against
    the estate root alone, by its full name (TLS-4), and, for a renewal, the machine certificate
    as client certificate."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_verify_locations(cafile=root_file)
    context.verify_flags |= ssl.VERIFY_X509_STRICT
    if certificate is not None:
        context.load_cert_chain(certificate, key)
    return context


class Issuer:
    """The issuer at https://ca.<domain>/, over a TLS context. address and port are for the tests:
    the address connected to instead of the name, which TLS still checks."""

    def __init__(self, domain_name, context, address=None, port=CA_PORT, timeout=TIMEOUT):
        self.host = f"{CA_HOST}.{domain_name}"
        self.context = context
        self.address = address
        self.port = port
        self.timeout = timeout

    def url(self, path=""):
        return f"https://{self.host}/{path}"

    def call(self, method, path, body=None):
        """A request to the issuer. Returns the status and the body; raises OSError,
        ssl.SSLError or http.client.HTTPException when it cannot be reached, and EstateError for
        an answer that is too large."""
        sock = socket.create_connection((self.address or self.host, self.port), timeout=self.timeout)
        try:
            sock = self.context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise
        connection = http.client.HTTPSConnection(self.host, self.port, context=self.context,
                                                 timeout=self.timeout)
        connection.sock = sock
        try:
            headers = {}
            if body is not None:
                body = json.dumps(body).encode()
                headers["Content-Type"] = "application/json"
            connection.request(method, "/" + path, body=body, headers=headers)
            response = connection.getresponse()
            data = response.read(MAX_ANSWER + 1)
        finally:
            connection.close()
        if len(data) > MAX_ANSWER:
            raise EstateError(f"the answer of {self.url(path)} is larger than {MAX_ANSWER} bytes")
        return response.status, data

    def get(self, path):
        """An open read of the issuer. Returns the body; raises EstateError for another status
        than 200."""
        status, data = self.call("GET", path)
        if status != 200:
            raise EstateError(f"{self.url(path)} answered {status}")
        return data

    def post(self, path, body):
        """A POST with a JSON body. Returns the answer, a JSON object; raises EstateError with
        the error of the issuer for another status than 200."""
        status, data = self.call("POST", path, body)
        try:
            answer = json.loads(data)
        except ValueError:
            answer = None
        if status != 200:
            error = answer.get("error") if isinstance(answer, dict) else None
            raise EstateError(f"the issuer refused ({status}): {error or 'no reason given'}")
        if not isinstance(answer, dict):
            raise EstateError("the answer of the issuer is not a JSON object")
        return answer


# Certificates.

def x509_info(pem):
    """The serial (lower-case hex without leading zeros, as the issuance log has it), the subject,
    the start and the end (Unix timestamps) of the first certificate in a PEM text."""
    blocks = pem_blocks(pem, "CERTIFICATE")
    if not blocks:
        raise EstateError("no certificate in PEM")
    text = openssl(["x509", "-noout", "-serial", "-subject", "-dates", "-dateopt", "iso_8601",
                    "-nameopt", "RFC2253"], input=blocks[0])

    def moment(name):
        value = re.search(rf"^{name}=(.*)$", text, re.M).group(1)
        parsed = datetime.datetime.strptime(value, "%Y-%m-%d %H:%M:%SZ")
        return int(parsed.replace(tzinfo=datetime.timezone.utc).timestamp())
    serial = int(re.search(r"^serial=([0-9A-Fa-f]+)$", text, re.M).group(1), 16)
    return {"serial": format(serial, "x"), "subject": re.search(r"^subject=(.*)$", text, re.M).group(1),
            "not_before": moment("notBefore"), "not_after": moment("notAfter")}


def ssh_string(blob, offset):
    """The SSH wire string at offset in blob, and the offset after it."""
    if offset + 4 > len(blob):
        raise EstateError("the ssh certificate is cut off")
    length = int.from_bytes(blob[offset:offset + 4], "big")
    end = offset + 4 + length
    if end > len(blob):
        raise EstateError("the ssh certificate is cut off")
    return blob[offset + 4:end], end


def ssh_uint(blob, offset, size):
    if offset + size > len(blob):
        raise EstateError("the ssh certificate is cut off")
    return int.from_bytes(blob[offset:offset + size], "big"), offset + size


# The certificate types of ssh keys, and the fields of the key in them before the serial.
SSH_CERT_TYPES = {
    "ssh-ed25519-cert-v01@openssh.com": ("ssh-ed25519", 1),
    "sk-ssh-ed25519-cert-v01@openssh.com": ("sk-ssh-ed25519@openssh.com", 2),
}
SSH_CERT_KIND = {1: "user", 2: "host"}


def ssh_public_blob(line):
    """The key type and the blob of an ssh public key, one line of a .pub file."""
    parts = line.split()
    if len(parts) < 2:
        raise EstateError("not an ssh public key")
    try:
        blob = base64.b64decode(parts[1], validate=True)
    except ValueError:
        raise EstateError("not an ssh public key") from None
    return parts[0], blob


def ssh_certificate_info(line):
    """What an ssh certificate, one line of a -cert.pub file, says: its kind (user or host), the
    public key it certifies and the key of the CA that signed it, each as a .pub line without a
    comment, its serial (as text, as the issuance log has it), its Key ID, its principals, its
    start and end (Unix timestamps), and its fingerprint, the SHA-256 of its blob in hex."""
    cert_type, blob = ssh_public_blob(line)
    if cert_type not in SSH_CERT_TYPES:
        raise EstateError(f"{cert_type} is not an ssh certificate of an Ed25519 key")
    key_type, key_fields = SSH_CERT_TYPES[cert_type]
    name, offset = ssh_string(blob, 0)
    if name.decode(errors="replace") != cert_type:
        raise EstateError("the ssh certificate has another type inside than outside")
    _, offset = ssh_string(blob, offset)  # nonce
    key_start = offset
    for _ in range(key_fields):
        _, offset = ssh_string(blob, offset)
    key_body = blob[key_start:offset]
    serial, offset = ssh_uint(blob, offset, 8)
    kind, offset = ssh_uint(blob, offset, 4)
    key_id, offset = ssh_string(blob, offset)
    principals_blob, offset = ssh_string(blob, offset)
    valid_after, offset = ssh_uint(blob, offset, 8)
    valid_before, offset = ssh_uint(blob, offset, 8)
    for _ in range(3):  # critical options, extensions, reserved
        _, offset = ssh_string(blob, offset)
    signature_key, offset = ssh_string(blob, offset)
    principals = []
    position = 0
    while position < len(principals_blob):
        principal, position = ssh_string(principals_blob, position)
        principals.append(principal.decode(errors="replace"))
    if kind not in SSH_CERT_KIND:
        raise EstateError(f"the ssh certificate has the unknown type {kind}")
    key_blob = len(key_type).to_bytes(4, "big") + key_type.encode() + key_body
    ca_type, _ = ssh_string(signature_key, 0)
    return {"kind": SSH_CERT_KIND[kind],
            "public_key": f"{key_type} {base64.b64encode(key_blob).decode()}",
            "ca": f"{ca_type.decode(errors='replace')} {base64.b64encode(signature_key).decode()}",
            "serial": str(serial), "key_id": key_id.decode(errors="replace"),
            "principals": principals, "not_before": valid_after, "not_after": valid_before,
            "fingerprint": hashlib.sha256(blob).hexdigest()}


def ssh_key_line(line):
    """An ssh public key without its comment."""
    key_type, blob = ssh_public_blob(line)
    return f"{key_type} {base64.b64encode(blob).decode()}"
