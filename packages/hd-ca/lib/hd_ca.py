"""The issuer of the Estate CA: the library it runs on.

The package hd-ca installs this as /usr/lib/hd-ca/hd_ca.py. It issues the certificates of the
estate from the X.509 intermediate and the online ssh CA keys, revokes them, writes the combined
CRL file and the two KRLs, and keeps the issuance log, all in the state folder STATE_DIR, which
only root can read:

    import sys
    sys.dont_write_bytecode = True
    sys.path.insert(0, "/usr/lib/hd-ca")
    import hd_ca

    issuer = hd_ca.Issuer()
    issued = issuer.issue_x509("machine", "beast.example.net", csr, "machine:3f2a...")

X.509 is done with the openssl command, the ssh certificates and the KRLs with ssh-keygen, both
of which hd-base brings, see the doc page of hd-ca. Every method that changes something takes the
lock of the state folder, checks the chain of the issuance log, and reads the certificates and
revocations it needs from it: the log is the issuer's record of what it issued and revoked.
"""

import base64
import collections
import contextlib
import datetime
import fcntl
import hashlib
import os
import re
import secrets
import subprocess
import tempfile
import time

STATE_DIR = "/var/lib/hd-ca"
OPENSSL = "/usr/bin/openssl"
SSH_KEYGEN = "/usr/bin/ssh-keygen"

# The lifetime of every certificate the issuer signs (§7 of the spec), and how far its start lies
# before the time it is signed, for clocks that are a little behind, in seconds.
LIFETIME = 12 * 7 * 24 * 3600
BACKDATE = 5 * 60
# The nextUpdate of every CRL: lists never expire (REV-1).
NEXT_UPDATE = "99991231235959Z"

# The X.509 types, with their extended key usage.
X509_TYPES = {"machine": "clientAuth", "server": "serverAuth"}
# The keys of X.509 certificates: EC on these curves, or Ed25519.
X509_KEY_TYPES = ["P-256", "P-384", "ED25519"]
# The ssh types; host certificates are signed by the host CA, the others by the user CA.
SSH_TYPES = ["host", "login", "upload"]
# The KRL of a revoked ssh key, by the type of the certificates of that key.
KRL_OF = {"host": "host", "login": "user", "upload": "user"}
# The one principal of an upload certificate.
UPLOAD_PRINCIPAL = "hd-repo-upload"
# The permits of a login certificate: the standard ones of ssh-keygen without
# permit-agent-forwarding (SSH-5, SSH-7). Never no-touch-required.
LOGIN_PERMITS = ["permit-X11-forwarding", "permit-port-forwarding", "permit-pty", "permit-user-rc"]
# Login names that never get a login certificate (SSH-5).
REFUSED_LOGINS = ["root", "repo", UPLOAD_PRINCIPAL]

# The key types of ssh keys: the host key is Ed25519, a user key Ed25519 or Ed25519 on a security
# key.
HOST_KEY_TYPES = ["ssh-ed25519"]
USER_KEY_TYPES = ["ssh-ed25519", "sk-ssh-ed25519@openssh.com"]
SSH_PUBLIC_KEY = re.compile(r"^([a-z0-9@.-]+) ([A-Za-z0-9+/]+={0,2})(?: [^\n\r]*)?$")
LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
LOGIN = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
KEY_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
# What authorises an issue or a revocation: the owner at the console of the issuer, the current
# machine certificate of a system by its serial, or a manager key by its fingerprint.
AUTHORISED_BY = re.compile(r"^(console|machine:[0-9a-f]{1,40}|manager:SHA256:[A-Za-z0-9+/]{43})$")
PEM_BLOCK = re.compile(r"-----BEGIN ([A-Z0-9 ]+)-----\n[A-Za-z0-9+/=\n]+-----END \1-----\n")

# The files of the state folder.
ROOT = "root.pem"
ROOT_CRL = "root-crl.pem"
INTERMEDIATES = "intermediates"
SSH_CA = {"host": "host-ca", "user": "user-ca"}
COUNTERS = "counters"
LOG = "log"
CRL = "crl.pem"
KRL = {"host": "host.krl", "user": "user.krl"}
LOCK = "lock"

Issued = collections.namedtuple("Issued", "certificate entry")


class IssuerError(Exception):
    """A request the issuer cannot do: malformed, or missing state."""


class RefusedError(IssuerError):
    """A request the rules of the issuer refuse (CA-10): a key certified before for another
    identity, a revoked key, or an authority whose certificate is revoked or gone."""


def issuance_module():
    """The module hyprdebian.issuance of hd-base, the format of the issuance log. It is imported
    only when the log is read or written: the vault commands of the live ISO, which has hd-ca
    without hd-base, use the rest of this module without it."""
    from hyprdebian import issuance
    return issuance


def generalized_time(timestamp):
    """A time for openssl: YYYYMMDDHHMMSSZ, in UTC."""
    return datetime.datetime.fromtimestamp(int(timestamp), datetime.timezone.utc).strftime("%Y%m%d%H%M%SZ")


def serial_hex(serial):
    """The form of an X.509 serial in the log: lower-case hex without leading zeros."""
    return format(serial, "x")


def openssl_serial(serial):
    """An X.509 serial, in the form of the log, as openssl prints it: upper-case hex with an
    even number of digits."""
    digits = serial.upper()
    if len(digits) % 2:
        digits = "0" + digits
    return digits


def sha256_fingerprint(blob):
    """The fingerprint of a key as ssh-keygen -l prints it: SHA256: and the base64 of its SHA-256,
    without padding."""
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")


def openssl(arguments, input=None, files=None):
    """Runs openssl with the arguments. files maps names to contents, which are written into a
    temporary folder first; an argument {name} becomes the path of that file there. Returns
    its output as text. Raises IssuerError when it fails."""
    with tempfile.TemporaryDirectory(prefix="hd-ca-") as directory:
        for name, data in (files or {}).items():
            path = os.path.join(directory, name)
            with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                f.write(data if isinstance(data, bytes) else data.encode())
        paths = {name: os.path.join(directory, name) for name in (files or {})}
        command = [OPENSSL] + [paths.get(argument[1:-1], argument)
                               if argument.startswith("{") and argument.endswith("}") else argument
                               for argument in arguments]
        result = subprocess.run(command, input=input, capture_output=True)
    if result.returncode != 0:
        message = result.stderr.decode(errors="replace").strip().splitlines()
        raise IssuerError(f"openssl {arguments[0]} failed: {message[0] if message else 'no output'}")
    return result.stdout.decode()


def pem_blocks(text, label):
    """The PEM blocks of a label in text, such as CERTIFICATE, each with its BEGIN and END line."""
    return [match.group(0) for match in PEM_BLOCK.finditer(text) if match.group(1) == label]


def public_key_info(public_pem):
    """The type of an X.509 public key in PEM, P-256, P-384, ED25519 or what else openssl names,
    and its fingerprint: that of its DER SubjectPublicKeyInfo."""
    blocks = pem_blocks(public_pem, "PUBLIC KEY")
    if len(blocks) != 1:
        raise IssuerError("the public key is not one PEM block")
    der = base64.b64decode("".join(blocks[0].splitlines()[1:-1]))
    text = openssl(["pkey", "-pubin", "-noout", "-text"], input=blocks[0].encode())
    if text.startswith("ED25519 Public-Key"):
        key_type = "ED25519"
    else:
        curve = re.search(r"^NIST CURVE: (\S+)$", text, re.M)
        key_type = curve.group(1) if curve else text.split(":", 1)[0]
    return key_type, sha256_fingerprint(der)


class Certificate:
    """An X.509 certificate, as openssl reads it: pem, the certificate alone, serial in the form
    of the log, subject, not_before and not_after as Unix timestamps, ca and path_length of its
    basic constraints, the DNS names its name constraint permits, and its public key, in PEM."""

    def __init__(self, pem):
        if isinstance(pem, str):
            pem = pem.encode()
        text = openssl(["x509", "-serial", "-subject", "-dates", "-dateopt", "iso_8601",
                        "-nameopt", "RFC2253", "-ext", "basicConstraints,nameConstraints", "-pubkey"],
                       input=pem)
        self.pem = pem_blocks(text, "CERTIFICATE")[0]
        self.public_key = pem_blocks(text, "PUBLIC KEY")[0]
        self.serial = serial_hex(int(re.search(r"^serial=([0-9A-F]+)$", text, re.M).group(1), 16))
        self.subject = re.search(r"^subject=(.*)$", text, re.M).group(1)
        self.not_before = self.time(text, "notBefore")
        self.not_after = self.time(text, "notAfter")
        constraints = re.search(r"X509v3 Basic Constraints:.*\n\s+(.*)", text)
        self.ca = bool(constraints and constraints.group(1).startswith("CA:TRUE"))
        path_length = constraints and re.search(r"pathlen:(\d+)", constraints.group(1))
        self.path_length = int(path_length.group(1)) if path_length else None
        # The DNS names under Permitted: of the name constraint, not those under Excluded:.
        self.permitted_dns = []
        constraint = re.search(r"^X509v3 Name Constraints:.*\n((?:[ \t]+.*\n)*)", text, re.M)
        section = None
        for line in (constraint.group(1).splitlines() if constraint else []):
            line = line.strip()
            if line in ("Permitted:", "Excluded:"):
                section = line
            elif section == "Permitted:" and line.startswith("DNS:"):
                self.permitted_dns.append(line[len("DNS:"):])

    @staticmethod
    def time(text, name):
        value = re.search(rf"^{name}=(.*)$", text, re.M).group(1)
        moment = datetime.datetime.strptime(value, "%Y-%m-%d %H:%M:%SZ")
        return int(moment.replace(tzinfo=datetime.timezone.utc).timestamp())

    def key_fingerprint(self):
        return public_key_info(self.public_key)[1]


def issued_by(certificate, ca):
    """True when the certificate, a Certificate, is signed by the certificate ca, whatever the
    time: openssl verify with only ca as trust anchor."""
    files = {"ca.pem": ca.pem, "cert.pem": certificate.pem}
    try:
        openssl(["verify", "-no_check_time", "-check_ss_sig", "-CAfile", "{ca.pem}", "{cert.pem}"],
                files=files)
    except IssuerError:
        return False
    return True


def sign_certificate(ca_pem, ca_key, common_name, public_key, serial, not_before, not_after,
                     extensions):
    """Signs an X.509 certificate with the CA certificate and its private key, both PEM, with
    openssl x509 -new: subject CN=common_name, the public key in PEM, the serial in the form of
    the log, the validity as Unix timestamps, and the extensions, lines of an openssl config
    section. Returns its PEM. The vault session signs the root and the intermediates the same
    way."""
    if not re.match(r"^[A-Za-z0-9 .@-]+$", common_name):
        raise IssuerError(f"{common_name} is not a common name the issuer signs")
    config = "[ext]\n" + "".join(line + "\n" for line in extensions)
    return openssl(["x509", "-new", "-subj", f"/CN={common_name}", "-force_pubkey", "{key.pem}",
                    "-CA", "{ca.pem}", "-CAkey", "{ca.key}", "-set_serial", "0x" + serial,
                    "-not_before", generalized_time(not_before), "-not_after", generalized_time(not_after),
                    "-extfile", "{ext.cnf}", "-extensions", "ext"],
                   files={"key.pem": public_key, "ca.pem": ca_pem, "ca.key": ca_key, "ext.cnf": config})


def sign_crl(ca_pem, ca_key, number, revoked, last_update):
    """Signs a CRL with the CA certificate and its private key, both PEM, with openssl ca
    -gencrl: the CRL Number number, the revoked serials, as (serial in the form of the log,
    Unix timestamp of the revocation), lastUpdate last_update and nextUpdate NEXT_UPDATE. Returns
    its PEM. The openssl ca database it needs is made from revoked in a temporary folder, so the
    issuer keeps none."""
    index = "".join(
        f"R\t491231235959Z\t{datetime.datetime.fromtimestamp(int(moment), datetime.timezone.utc):%y%m%d%H%M%SZ}"
        f"\t{openssl_serial(serial)}\tunknown\t/CN=revoked\n"
        for serial, moment in sorted(revoked))
    with tempfile.TemporaryDirectory(prefix="hd-ca-") as directory:
        database = os.path.join(directory, "index.txt")
        with open(database, "w") as f:
            f.write(index)
        with open(database + ".attr", "w") as f:
            f.write("unique_subject = no\n")
        with open(os.path.join(directory, "crlnumber"), "w") as f:
            f.write(openssl_serial(format(number, "x")) + "\n")
        config = ("[ca]\ndefault_ca = issuer\n[issuer]\n"
                  f"database = {database}\ncrlnumber = {os.path.join(directory, 'crlnumber')}\n"
                  "default_md = default\ncrl_extensions = crl_ext\n"
                  "[crl_ext]\nauthorityKeyIdentifier = keyid:always\n")
        return openssl(["ca", "-batch", "-gencrl", "-config", "{ca.cnf}", "-cert", "{ca.pem}",
                        "-keyfile", "{ca.key}", "-crl_lastupdate", generalized_time(last_update),
                        "-crl_nextupdate", NEXT_UPDATE],
                       files={"ca.cnf": config, "ca.pem": ca_pem, "ca.key": ca_key})


def crl_info(pem, ca):
    """Checks that a CRL in PEM is signed by the certificate ca, a Certificate. Returns its CRL
    Number and its revoked serials, in the form of the log."""
    try:
        text = openssl(["crl", "-noout", "-crlnumber", "-text", "-CAfile", "{ca.pem}"], input=pem,
                       files={"ca.pem": ca.pem})
    except IssuerError:
        raise IssuerError("the CRL is not signed by the root") from None
    number = re.search(r"^crlNumber=0x([0-9A-F]+)$", text, re.M)
    if not number:
        raise IssuerError("the CRL has no CRL Number")
    serials = {serial_hex(int(serial, 16)) for serial in re.findall(r"Serial Number: ([0-9A-F]+)", text)}
    return int(number.group(1), 16), serials


def ssh_string(blob, offset):
    """The SSH wire string at offset in blob, and the offset after it."""
    if offset + 4 > len(blob):
        raise IssuerError("the ssh key is cut off")
    length = int.from_bytes(blob[offset:offset + 4], "big")
    end = offset + 4 + length
    if end > len(blob):
        raise IssuerError("the ssh key is cut off")
    return blob[offset + 4:end], end


def ssh_public_key(text, types):
    """Checks an ssh public key, one line as in a .pub file, of one of the types. Returns the key
    without its comment, its blob and its fingerprint."""
    if not isinstance(text, str):
        raise IssuerError("the ssh public key is not text")
    match = SSH_PUBLIC_KEY.match(text.strip())
    if not match:
        raise IssuerError("the ssh public key is not one line of a key type and base64")
    key_type, data = match.group(1), match.group(2)
    if key_type not in types:
        raise IssuerError(f"the ssh key is of type {key_type}, not {' or '.join(types)}")
    try:
        blob = base64.b64decode(data, validate=True)
    except ValueError:
        raise IssuerError("the ssh public key is not valid base64") from None
    inner, offset = ssh_string(blob, 0)
    if inner.decode(errors="replace") != key_type:
        raise IssuerError("the ssh public key holds another type than it names")
    key, offset = ssh_string(blob, offset)
    if len(key) != 32:
        raise IssuerError("the ssh public key is not an Ed25519 key")
    if key_type.startswith("sk-"):
        application, offset = ssh_string(blob, offset)
        if not application.startswith(b"ssh:"):
            raise IssuerError("the security key is not for ssh")
    if offset != len(blob):
        raise IssuerError("the ssh public key has data after the key")
    return f"{key_type} {data}", blob, sha256_fingerprint(blob)


def write_file(path, data, mode):
    """Writes a file whole or not at all: a temporary file in the same folder with the mode,
    synced, then renamed over path."""
    if isinstance(data, str):
        data = data.encode()
    directory = os.path.dirname(path)
    descriptor, temporary = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", dir=directory)
    try:
        with os.fdopen(descriptor, "wb") as f:
            os.fchmod(f.fileno(), mode)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.rename(temporary, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary)
        raise
    directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


class Index:
    """What the issuance log says: the certificates issued and the revocations, for the rules."""

    def __init__(self, chain):
        self.chain = chain
        # The issue entries, by X.509 serial for X.509.
        self.issued = []
        self.x509 = {}
        self.ssh_serials = set()
        # The identities a key fingerprint was certified for.
        self.identities = collections.defaultdict(set)
        # The revoked X.509 serials, and the keys of the revoked X.509 certificates.
        self.revoked_serials = {}
        self.revoked_x509_keys = set()
        # The revoked ssh keys of each KRL: fingerprint -> public key.
        self.revoked_keys = {"host": {}, "user": {}}
        for entry in chain.entries:
            if entry["event"] == "issue":
                self.issued.append(entry)
                self.identities[entry["key"]].add(identity(entry["type"], entry["name"]))
                if entry["type"] in X509_TYPES:
                    self.x509[entry["serial"]] = entry
                else:
                    self.ssh_serials.add(entry["serial"])
            elif entry["event"] == "revoke":
                if entry["type"] in X509_TYPES:
                    self.revoked_serials[entry["serial"]] = entry
                    self.revoked_x509_keys.add(entry["key"])
                else:
                    self.revoked_keys[entry["krl"]][entry["key"]] = entry["public_key"]

    def key_revoked(self, fingerprint):
        return any(fingerprint in keys for keys in self.revoked_keys.values())


def identity(type_, name):
    """The identity a certificate is for: its type and name, but one for the login and the upload
    certificate of the same user key, by its Key ID."""
    if type_ in ("login", "upload"):
        return ("user", name)
    return (type_, name)


class Issuer:
    """The issuer, on its state folder. clock gives the time, a Unix timestamp."""

    def __init__(self, state_dir=STATE_DIR, clock=time.time):
        self.state_dir = state_dir
        self.clock = clock

    def path(self, *names):
        return os.path.join(self.state_dir, *names)

    def now(self):
        return int(self.clock())

    # The state folder.

    @contextlib.contextmanager
    def locked(self):
        """Holds the lock of the state folder, so one change is made at a time."""
        try:
            descriptor = os.open(self.path(LOCK), os.O_RDWR | os.O_CREAT, 0o600)
        except FileNotFoundError:
            raise IssuerError(f"the issuer has no state folder {self.state_dir}; run setup first") from None
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            yield
        finally:
            os.close(descriptor)

    def setup(self, root_pem, root_crl_pem):
        """Makes the state folder, root only, with the X.509 root and its CRL. The root cannot
        change once it is set: a new root is a new estate."""
        os.makedirs(self.state_dir, mode=0o700, exist_ok=True)
        os.chmod(self.state_dir, 0o700)
        os.makedirs(self.path(INTERMEDIATES), mode=0o700, exist_ok=True)
        with self.locked():
            root = Certificate(root_pem)
            if not root.ca or not issued_by(root, root):
                raise IssuerError("the root is not a self-signed CA")
            if os.path.exists(self.path(ROOT)):
                if self.root().pem != root.pem:
                    raise IssuerError("the issuer has another root")
            else:
                domain_of(root)
                write_file(self.path(ROOT), root.pem, 0o644)
            self._set_root_crl(root_crl_pem)

    def root(self):
        try:
            with open(self.path(ROOT), "rb") as f:
                return Certificate(f.read())
        except FileNotFoundError:
            raise IssuerError("the issuer has no root; run setup first") from None

    def domain(self):
        """The estate domain: the one DNS name the name constraint of the root permits."""
        return domain_of(self.root())

    def root_crl(self):
        """The CRL Number of the CRL of the root and the serials it revokes."""
        try:
            with open(self.path(ROOT_CRL), "rb") as f:
                return crl_info(f.read(), self.root())
        except FileNotFoundError:
            raise IssuerError("the issuer has no CRL of the root") from None

    def set_root_crl(self, pem):
        """Takes a new CRL of the root, signed in the vault, whose CRL Number is not lower than
        that of the one the issuer has, and publishes the lists."""
        with self.locked():
            self._set_root_crl(pem)
            self._publish()

    def _set_root_crl(self, pem):
        if isinstance(pem, str):
            pem = pem.encode()
        blocks = pem_blocks(pem.decode(errors="replace"), "X509 CRL")
        if len(blocks) != 1:
            raise IssuerError("the CRL of the root is not one PEM block")
        number, _ = crl_info(blocks[0].encode(), self.root())
        if os.path.exists(self.path(ROOT_CRL)) and number < self.root_crl()[0]:
            raise IssuerError("the CRL of the root is older than the one the issuer has")
        write_file(self.path(ROOT_CRL), blocks[0], 0o644)

    def add_intermediate(self, certificate_pem, key_pem):
        """Takes an intermediate signed by the root, with pathLenConstraint 0, and its private
        key, and publishes the lists, which then hold its CRL."""
        certificate = Certificate(certificate_pem)
        if isinstance(key_pem, str):
            key_pem = key_pem.encode()
        # Never a prompt for a passphrase: a key with one is refused.
        key = openssl(["pkey", "-passin", "pass:"], input=key_pem)
        public = openssl(["pkey", "-pubout", "-passin", "pass:"], input=key_pem)
        with self.locked():
            if not issued_by(certificate, self.root()):
                raise IssuerError("the intermediate is not signed by the root")
            if not certificate.ca or certificate.path_length != 0:
                raise IssuerError("the intermediate is not a CA with pathLenConstraint 0")
            key_type, fingerprint = public_key_info(public)
            if key_type not in X509_KEY_TYPES:
                raise IssuerError(f"the key of the intermediate is of type {key_type}, not EC or Ed25519")
            if fingerprint != certificate.key_fingerprint():
                raise IssuerError("the key is not the key of the intermediate")
            name = self.path(INTERMEDIATES, certificate.serial)
            write_file(name + ".key", key, 0o600)
            write_file(name + ".pem", certificate.pem, 0o644)
            self._publish()

    def intermediates(self):
        """The intermediates the issuer holds, oldest first, as (Certificate, path of the private
        key)."""
        found = []
        for name in sorted(os.listdir(self.path(INTERMEDIATES))):
            if name.endswith(".pem"):
                with open(self.path(INTERMEDIATES, name), "rb") as f:
                    found.append((Certificate(f.read()), self.path(INTERMEDIATES, name[:-4] + ".key")))
        found.sort(key=lambda pair: pair[0].not_before)
        return found

    def set_ssh_ca(self, kind, private_key):
        """Takes the online ssh CA key of kind, host or user, an Ed25519 private key in the format
        of OpenSSH without a passphrase. No key may be the CA of both kinds (CA-1)."""
        if kind not in SSH_CA:
            raise IssuerError(f"the ssh CA is host or user, not {kind}")
        with self.locked():
            with tempfile.TemporaryDirectory(prefix="hd-ca-") as directory:
                key_file = os.path.join(directory, "key")
                with open(os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                    f.write(private_key)
                result = subprocess.run([SSH_KEYGEN, "-y", "-P", "", "-f", key_file],
                                        capture_output=True, text=True)
            if result.returncode != 0:
                raise IssuerError("the ssh CA key is not a private key without a passphrase")
            public, _, fingerprint = ssh_public_key(result.stdout.strip(), HOST_KEY_TYPES)
            for other in SSH_CA:
                if other != kind and os.path.exists(self.path(SSH_CA[other] + ".pub")):
                    if self.ssh_ca_fingerprint(other) == fingerprint:
                        raise IssuerError(f"the key is the {other} CA already")
            write_file(self.path(SSH_CA[kind]), private_key, 0o600)
            write_file(self.path(SSH_CA[kind] + ".pub"), public + "\n", 0o644)

    def ssh_ca_fingerprint(self, kind):
        try:
            with open(self.path(SSH_CA[kind] + ".pub")) as f:
                return ssh_public_key(f.read().strip(), HOST_KEY_TYPES)[2]
        except FileNotFoundError:
            raise IssuerError(f"the issuer has no {kind} CA key") from None

    # The log.

    def chain(self):
        """The issuance log, its chain checked. Raises issuance.LogError when it is broken."""
        issuance = issuance_module()
        try:
            with open(self.path(LOG), "rb") as f:
                data = f.read()
        except FileNotFoundError:
            data = b""
        return issuance.verify(data)

    def _append(self, chain, event, fields):
        entry, line = issuance_module().append_entry(chain, self.now(), event, fields)
        descriptor = os.open(self.path(LOG), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            os.write(descriptor, line + b"\n")
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        return entry

    def certificates(self, name=None):
        """The issue entries of the log, of one name or of all, each with its state: "valid",
        "expired" or "revoked"."""
        index = Index(self.chain())
        now = self.now()
        found = []
        for entry in index.issued:
            if name is not None and entry["name"] != name:
                continue
            if entry["type"] in X509_TYPES:
                revoked = entry["serial"] in index.revoked_serials
            else:
                revoked = index.key_revoked(entry["key"])
            if revoked:
                state = "revoked"
            elif entry["not_after"] <= now:
                state = "expired"
            else:
                state = "valid"
            found.append(dict(entry, state=state))
        return found

    # The rules.

    def _check_authority(self, index, authorised_by):
        if not isinstance(authorised_by, str) or not AUTHORISED_BY.match(authorised_by):
            raise IssuerError("the authority is not console, machine:<serial> or manager:<fingerprint>")
        if authorised_by.startswith("machine:"):
            serial = authorised_by[len("machine:"):]
            if serial in index.revoked_serials:
                raise RefusedError(f"the machine certificate {serial} is revoked")
            entry = index.x509.get(serial)
            if entry is None or entry["type"] != "machine":
                raise RefusedError(f"the issuer never issued the machine certificate {serial}")
            if entry["not_after"] <= self.now():
                raise RefusedError(f"the machine certificate {serial} has expired")

    def _check_key(self, index, fingerprint, type_, name):
        """CA-10: a key certified before for another identity, or revoked, is refused."""
        others = index.identities.get(fingerprint, set()) - {identity(type_, name)}
        if others:
            other = sorted(others)[0]
            raise RefusedError(f"the key {fingerprint} was certified before for {other[0]} {other[1]}")
        if index.key_revoked(fingerprint) or fingerprint in index.revoked_x509_keys:
            raise RefusedError(f"the key {fingerprint} is revoked")

    def _full_name(self, name):
        """Checks that name is the full name of a host or service: one label and the domain.
        Returns the label."""
        domain = self.domain()
        if not isinstance(name, str) or not name.endswith("." + domain):
            raise IssuerError(f"{name} is not a full name in {domain}")
        label = name[:-len(domain) - 1]
        if not LABEL.match(label):
            raise IssuerError(f"{name} is not a host name and the domain {domain}")
        return label

    # X.509.

    def issue_x509(self, type_, name, csr_pem, authorised_by):
        """Issues a machine certificate (clientAuth) or a server certificate (serverAuth) for
        the full name, for the key of a certificate signing request whose signature checks; the
        rest of the request is ignored. Returns Issued: the certificate followed by its
        intermediate, in PEM, and the log entry."""
        if type_ not in X509_TYPES:
            raise IssuerError(f"the X.509 type is machine or server, not {type_}")
        self._full_name(name)
        if isinstance(csr_pem, str):
            csr_pem = csr_pem.encode()
        try:
            public_key = openssl(["req", "-noout", "-verify", "-pubkey"], input=csr_pem)
        except IssuerError:
            raise IssuerError("the request is not a certificate signing request whose signature "
                              "checks") from None
        key_type, fingerprint = public_key_info(public_key)
        if key_type not in X509_KEY_TYPES:
            raise IssuerError(f"the key is of type {key_type}, not EC on P-256 or P-384 or Ed25519")
        with self.locked():
            index = Index(self.chain())
            self._check_authority(index, authorised_by)
            self._check_key(index, fingerprint, type_, name)
            now = self.now()
            intermediate, key_file = self._current_intermediate(now)
            serial = serial_hex(secrets.randbits(159))
            while serial in index.x509 or serial == "0":
                serial = serial_hex(secrets.randbits(159))
            not_before = now - BACKDATE
            not_after = min(now + LIFETIME, intermediate.not_after)
            with open(key_file, "rb") as f:
                ca_key = f.read()
            pem = sign_certificate(intermediate.pem, ca_key, name, public_key, serial, not_before,
                                   not_after, [
                                       "basicConstraints = critical,CA:FALSE",
                                       "keyUsage = critical,digitalSignature",
                                       f"extendedKeyUsage = {X509_TYPES[type_]}",
                                       f"subjectAltName = DNS:{name}",
                                       "subjectKeyIdentifier = hash",
                                       "authorityKeyIdentifier = keyid:always"])
            entry = self._append(index.chain, "issue", {
                "type": type_, "name": name, "serial": serial, "fingerprint": serial,
                "key": fingerprint, "issuer": intermediate.serial,
                "not_before": not_before, "not_after": not_after,
                "authorised_by": authorised_by})
        return Issued(pem + intermediate.pem, entry)

    def _current_intermediate(self, now):
        """The intermediate to sign with: the newest that is valid now and not revoked by the
        root, and the path of its key."""
        _, revoked = self.root_crl()
        usable = [(certificate, key) for certificate, key in self.intermediates()
                  if certificate.not_before <= now < certificate.not_after
                  and certificate.serial not in revoked]
        if not usable:
            raise IssuerError("the issuer has no valid intermediate")
        return usable[-1]

    def revoke_certificate(self, serial, authorised_by):
        """Revokes an X.509 certificate the issuer issued, by its serial in the form of the log,
        and publishes the lists. Returns the log entry, or None when it was revoked already."""
        with self.locked():
            index = Index(self.chain())
            self._check_revoker(authorised_by)
            issued = index.x509.get(serial)
            if issued is None:
                raise IssuerError(f"the issuer never issued the certificate {serial}")
            if serial in index.revoked_serials:
                return None
            entry = self._append(index.chain, "revoke", {
                "type": issued["type"], "name": issued["name"], "serial": serial,
                "fingerprint": issued["fingerprint"], "key": issued["key"],
                "issuer": issued["issuer"], "authorised_by": authorised_by})
            self._publish()
        return entry

    # ssh.

    def issue_host(self, name, public_key, authorised_by):
        """Signs a host certificate with the host CA for an Ed25519 host key: the short and the
        full name as principals, the full name as Key ID. Returns Issued: the certificate as
        one line, and the log entry."""
        label = self._full_name(name)
        return self._issue_ssh("host", name, name, [label, name], public_key, HOST_KEY_TYPES,
                               [], authorised_by)

    def issue_login(self, user, key_name, public_key, authorised_by):
        """Signs a login certificate with the user CA: the login name as the only principal, Key
        ID <user>@<key name>, the permits of LOGIN_PERMITS."""
        if not isinstance(user, str) or not LOGIN.match(user) or user in REFUSED_LOGINS:
            raise IssuerError(f"{user} is not a login name that gets a login certificate")
        if not isinstance(key_name, str) or not KEY_NAME.match(key_name):
            raise IssuerError(f"{key_name} is not a key name")
        options = ["clear"] + LOGIN_PERMITS
        return self._issue_ssh("login", f"{user}@{key_name}", f"{user}@{key_name}", [user],
                               public_key, USER_KEY_TYPES, options, authorised_by)

    def issue_upload(self, key_id, public_key, authorised_by):
        """Signs an upload certificate with the user CA: UPLOAD_PRINCIPAL as the only principal,
        no permits. key_id is that of the login certificate of the same key for the owner's
        keys."""
        if not isinstance(key_id, str) or "@" not in key_id or not all(
                KEY_NAME.match(part) for part in key_id.split("@", 1)):
            raise IssuerError(f"{key_id} is not a Key ID of the form <user>@<key name>")
        return self._issue_ssh("upload", key_id, key_id, [UPLOAD_PRINCIPAL], public_key,
                               USER_KEY_TYPES, ["clear"], authorised_by)

    def _issue_ssh(self, type_, name, key_id, principals, public_key, types, options, authorised_by):
        public, _, fingerprint = ssh_public_key(public_key, types)
        kind = "host" if type_ == "host" else "user"
        with self.locked():
            index = Index(self.chain())
            self._check_authority(index, authorised_by)
            self._check_key(index, fingerprint, type_, name)
            ca_file = self.path(SSH_CA[kind])
            if not os.path.exists(ca_file):
                raise IssuerError(f"the issuer has no {kind} CA key")
            serial = secrets.randbits(63)
            while serial == 0 or str(serial) in index.ssh_serials:
                serial = secrets.randbits(63)
            now = self.now()
            not_before = now - BACKDATE
            not_after = now + LIFETIME
            command = [SSH_KEYGEN, "-q", "-s", ca_file, "-I", key_id, "-n", ",".join(principals),
                       "-z", str(serial), "-V",
                       f"{generalized_time(not_before)}:{generalized_time(not_after)}"]
            if kind == "host":
                command.append("-h")
            for option in options:
                command += ["-O", option]
            with tempfile.TemporaryDirectory(prefix="hd-ca-") as directory:
                key_file = os.path.join(directory, "key.pub")
                with open(key_file, "w") as f:
                    f.write(public + "\n")
                result = subprocess.run(command + [key_file], capture_output=True, text=True)
                if result.returncode != 0:
                    raise IssuerError(f"ssh-keygen could not sign: {result.stderr.strip()}")
                with open(os.path.join(directory, "key-cert.pub")) as f:
                    certificate = f.read().split()
            blob = base64.b64decode(certificate[1])
            entry = self._append(index.chain, "issue", {
                "type": type_, "name": name, "principals": principals, "serial": str(serial),
                "fingerprint": hashlib.sha256(blob).hexdigest(), "key": fingerprint,
                "public_key": public, "issuer": self.ssh_ca_fingerprint(kind),
                "not_before": not_before, "not_after": not_after,
                "authorised_by": authorised_by})
        return Issued(f"{certificate[0]} {certificate[1]}\n", entry)

    def revoke_key(self, public_key, authorised_by, krl=None):
        """Revokes an ssh key by its public key in the KRL of its certificates, or in krl, host or
        user, for a key the issuer never certified, and publishes the lists. Every certificate
        for the key is revoked with it, also one of another CA. Returns the log entry, or None
        when it was revoked already."""
        public, _, fingerprint = ssh_public_key(public_key, USER_KEY_TYPES)
        with self.locked():
            index = Index(self.chain())
            self._check_revoker(authorised_by)
            kinds = {KRL_OF[entry["type"]] for entry in index.issued
                     if entry["key"] == fingerprint and entry["type"] in KRL_OF}
            if krl is not None:
                if krl not in KRL:
                    raise IssuerError(f"the KRL is host or user, not {krl}")
                kinds = {krl}
            if not kinds:
                raise IssuerError(f"the issuer never certified the key {fingerprint}; name the KRL")
            # The name of the first certificate of the key, in the order of the log.
            names = [entry["name"] for entry in index.issued if entry["key"] == fingerprint]
            entry = None
            for kind in sorted(kinds):
                if fingerprint in index.revoked_keys[kind]:
                    continue
                entry = self._append(index.chain, "revoke", {
                    "type": kind + "-key", "krl": kind, "name": names[0] if names else "",
                    "key": fingerprint, "public_key": public, "authorised_by": authorised_by})
                index = Index(self.chain())
            if entry is not None:
                self._publish()
        return entry

    def _check_revoker(self, authorised_by):
        if not isinstance(authorised_by, str) or not AUTHORISED_BY.match(authorised_by) \
                or authorised_by.startswith("machine:"):
            raise IssuerError("a revocation is authorised by console or manager:<fingerprint>")

    # The lists.

    def publish(self):
        """Writes the combined CRL file and the two KRLs again, with a higher CRL Number and
        krl_version."""
        with self.locked():
            self._publish()

    def counters(self):
        """The CRL Number and the krl_version of the lists last written, (0, 0) before the
        first."""
        try:
            with open(self.path(COUNTERS)) as f:
                crl, krl = f.read().split()
            return int(crl), int(krl)
        except FileNotFoundError:
            return 0, 0

    def _publish(self):
        if not os.path.exists(self.path(ROOT_CRL)):
            return
        index = Index(self.chain())
        crl, krl = self.counters()
        crl, krl = crl + 1, krl + 1
        # The new numbers are written first, so a number is never used twice.
        write_file(self.path(COUNTERS), f"{crl} {krl}\n", 0o644)
        now = self.now()
        with open(self.path(ROOT_CRL)) as f:
            combined = [f.read()]
        for intermediate, key_file in self.intermediates():
            revoked = [(serial, entry["time"]) for serial, entry in index.revoked_serials.items()
                       if entry["issuer"] == intermediate.serial]
            with open(key_file, "rb") as f:
                combined.append(sign_crl(intermediate.pem, f.read(), crl, revoked, now))
        write_file(self.path(CRL), "".join(combined), 0o644)
        for kind, name in KRL.items():
            with tempfile.TemporaryDirectory(prefix="hd-ca-") as directory:
                output = os.path.join(directory, "krl")
                command = [SSH_KEYGEN, "-q", "-k", "-f", output, "-z", str(krl)]
                keys = sorted(index.revoked_keys[kind].values())
                if keys:
                    spec = os.path.join(directory, "keys")
                    with open(spec, "w") as f:
                        f.write("".join(key + "\n" for key in keys))
                    command.append(spec)
                result = subprocess.run(command, capture_output=True, text=True)
                if result.returncode != 0:
                    raise IssuerError(f"ssh-keygen could not write the {kind} KRL: {result.stderr.strip()}")
                with open(output, "rb") as f:
                    write_file(self.path(name), f.read(), 0o644)


def domain_of(root):
    """The estate domain of a root, a Certificate: the one DNS name its name constraint
    permits."""
    if len(root.permitted_dns) != 1:
        raise IssuerError("the name constraint of the root does not permit one DNS name")
    return root.permitted_dns[0].lstrip(".").lower()
