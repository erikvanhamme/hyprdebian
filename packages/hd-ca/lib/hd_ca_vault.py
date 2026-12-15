"""The offline vault of the Estate CA: what the commands of a vault session do.

The package hd-ca installs this as /usr/lib/hd-ca/hd_ca_vault.py, and hd-ca vault runs it, see
hd-ca(8). The live ISO has it too, for the vault sessions, with the rest of hd-ca but without
hd-base: nothing here reads or writes the issuance log.

Everything works on a folder: the mounted LUKS2 stick of the vault, or the test vault of the test
estate. Its files have the names of the state folder of the issuer where the issuer has the same
file, so hd-ca init takes them over as they are:

    root.key, root.pem, root-crl.pem        the X.509 root, its key and its CRL
    intermediates/<serial>.pem, .key        the intermediates that have not expired
    host-ca, user-ca (and .pub)             the online ssh CA keys, the copy for the issuer
    standby-host-ca, standby-user-ca (.pub) the standby ssh CA keys
    history                                 one line per change of the vault
    SHA256SUMS                              the manifest of every other file

Every command checks the vault against its manifest first and refuses a vault that does not
match it; a command that changes the vault writes the manifest again at its end.

The vault is opened only on the live ISO with the network unplugged (VLT-2). What the issuer on
ca takes from it leaves the session as the export, issuer.age: a tar.gz of EXPORT_FILES and the
intermediates, never root.key or a standby private key, encrypted with age -p under a passphrase
used for this one transfer, which age makes when it is left empty. hd-ca init and hd-ca update
decrypt it on the console of ca, in memory, see Export.
"""

import base64
import datetime
import hashlib
import html
import io
import os
import re
import secrets
import stat
import subprocess
import tarfile
import tempfile
import time

import hd_ca

AGE = "/usr/bin/age"
QRENCODE = "/usr/bin/qrencode"
ZBARIMG = "/usr/bin/zbarimg"

DAY = 24 * 3600
# The lifetimes of the root, an intermediate and a break-glass certificate (CA-2, CA-3, §18.4).
ROOT_LIFETIME = 7305 * DAY
INTERMEDIATE_LIFETIME = 730 * DAY
BREAK_GLASS_LIFETIME = 7 * DAY

MANIFEST = "SHA256SUMS"
HISTORY = "history"
ROOT_KEY = "root.key"
ROOT = hd_ca.ROOT
ROOT_CRL = hd_ca.ROOT_CRL
INTERMEDIATES = hd_ca.INTERMEDIATES
ONLINE_CA = hd_ca.SSH_CA
STANDBY_CA = {"host": "standby-host-ca", "user": "standby-user-ca"}
# What the file system of a stick has besides the vault.
IGNORED = {"lost+found"}
# The long-lived keys on the paper copy (VLT-5), with what a vault needs to go on from them: the
# root and its CRL, and the standby ssh CA keys.
PAPER_FILES = [ROOT_KEY, ROOT, ROOT_CRL,
               STANDBY_CA["host"], STANDBY_CA["host"] + ".pub",
               STANDBY_CA["user"], STANDBY_CA["user"] + ".pub"]

# The export for the issuer on ca: these files and every intermediate with its key. The online ssh
# CA keys, which the issuer holds anyway (CA-7), and only the public standby keys, for the anchors.
EXPORT = "issuer.age"
EXPORT_FILES = [ROOT, ROOT_CRL,
                ONLINE_CA["host"], ONLINE_CA["host"] + ".pub",
                ONLINE_CA["user"], ONLINE_CA["user"] + ".pub",
                STANDBY_CA["host"] + ".pub", STANDBY_CA["user"] + ".pub"]
EXPORT_INTERMEDIATE = re.compile(r"^intermediates/[0-9a-f]{1,40}\.(pem|key)$")
# The most an export may hold once unpacked, in bytes.
EXPORT_MAX = 1024 * 1024

# The extensions of the root: a CA above one level of intermediates, for the estate domain only,
# with no IP addresses (CA-2).
ROOT_EXTENSIONS = [
    "basicConstraints = critical,CA:TRUE,pathlen:1",
    "keyUsage = critical,keyCertSign,cRLSign",
    "nameConstraints = critical,permitted;DNS:{domain},excluded;IP:0.0.0.0/0.0.0.0,excluded;IP:::/::",
    "subjectKeyIdentifier = hash"]
# The extensions of an intermediate: pathLenConstraint 0 (CA-3).
INTERMEDIATE_EXTENSIONS = [
    "basicConstraints = critical,CA:TRUE,pathlen:0",
    "keyUsage = critical,keyCertSign,cRLSign",
    "subjectKeyIdentifier = hash",
    "authorityKeyIdentifier = keyid:always"]
# The curve of the keys of the root and the intermediates.
X509_CURVE = "P-384"

# The paper copy: lines of the armour of age, each with its number and a check of 4 hex digits,
# and QR codes of at most PAPER_QR_LINES lines each, as one line of text.
PAPER_TEXT_LINE = re.compile(r"^\s*(\d+)\s+(\S.*?)\s+([0-9a-f]{4})\s*$")
PAPER_QR = re.compile(r"^HDVAULT (\d+)/(\d+) (.+)$")
PAPER_QR_LINES = 10
ARMOUR_BEGIN = "-----BEGIN AGE ENCRYPTED FILE-----"
ARMOUR_END = "-----END AGE ENCRYPTED FILE-----"
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff", ".bmp")


class VaultError(Exception):
    """A vault command that cannot be done."""


def line_check(line):
    """The check of a line of the paper copy: the first 4 hex digits of its SHA-256."""
    return hashlib.sha256(line.encode()).hexdigest()[:4]


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def check_domain(domain):
    if not isinstance(domain, str) or len(domain) > 253 or "." not in domain \
            or not all(hd_ca.LABEL.match(label) for label in domain.split(".")):
        raise VaultError(f"{domain} is not a domain name of lower-case labels")
    return domain


def read_manifest(path):
    """The manifest of a folder: path -> SHA-256 in hex."""
    entries = {}
    try:
        with open(os.path.join(path, MANIFEST)) as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        raise VaultError(f"{path} has no {MANIFEST}") from None
    for line in lines:
        match = re.match(r"^([0-9a-f]{64})  (.+)$", line)
        if not match:
            raise VaultError(f"{MANIFEST} of {path} has a line that is not a SHA-256 and a path")
        entries[match.group(2)] = match.group(1)
    return entries


def files_of(path):
    """The files of a folder, as paths relative to it, without the manifest and lost+found.
    Anything that is not a plain file or folder is refused."""
    found = []
    for directory, folders, files in os.walk(path):
        relative = os.path.relpath(directory, path)
        if relative == ".":
            folders[:] = [folder for folder in folders if folder not in IGNORED]
            relative = ""
        for name in files:
            full = os.path.join(directory, name)
            if not stat.S_ISREG(os.lstat(full).st_mode):
                raise VaultError(f"{os.path.join(relative, name)} is not a plain file")
            if relative == "" and name == MANIFEST:
                continue
            found.append(os.path.join(relative, name))
        for name in folders:
            if os.path.islink(os.path.join(directory, name)):
                raise VaultError(f"{os.path.join(relative, name)} is a symlink")
    return sorted(found)


def check_folder(path):
    """Checks a folder against its manifest: every file in it with the same SHA-256, and no other
    file. Returns the manifest."""
    entries = read_manifest(path)
    files = files_of(path)
    problems = []
    for name in sorted(set(entries) - set(files)):
        problems.append(f"{name} is missing")
    for name in files:
        if name not in entries:
            problems.append(f"{name} is not in the manifest")
        elif sha256_file(os.path.join(path, name)) != entries[name]:
            problems.append(f"{name} has changed")
    if problems:
        raise VaultError(f"{path} does not match its {MANIFEST}: " + "; ".join(problems))
    return entries


def write_manifest(path):
    lines = "".join(f"{sha256_file(os.path.join(path, name))}  {name}\n" for name in files_of(path))
    hd_ca.write_file(os.path.join(path, MANIFEST), lines, 0o600)


def certificate_fingerprint(pem):
    """The SHA-256 fingerprint of an X.509 certificate, as openssl x509 -fingerprint prints it."""
    text = hd_ca.openssl(["x509", "-noout", "-fingerprint", "-sha256"], input=pem.encode())
    return text.strip().split("=", 1)[1]


def ssh_fingerprint(public_key_file):
    """The fingerprint of an ssh public key file, or None when there is none, as in a vault
    restored from paper, which has no online ssh CA keys."""
    try:
        with open(public_key_file) as f:
            return hd_ca.ssh_public_key(f.read().strip(), hd_ca.HOST_KEY_TYPES)[2]
    except FileNotFoundError:
        return None


def random_serial():
    """A random positive serial of 159 bits, in the form of the log."""
    serial = 0
    while serial == 0:
        serial = secrets.randbits(159)
    return hd_ca.serial_hex(serial)


def crl_revocations(pem, ca):
    """The revoked serials of a CRL signed by ca, a Certificate, each with the Unix timestamp of
    its revocation, and its CRL Number."""
    number, _ = hd_ca.crl_info(pem.encode(), ca)
    text = hd_ca.openssl(["crl", "-noout", "-text"], input=pem.encode())
    revoked = []
    for serial, moment in re.findall(r"Serial Number: ([0-9A-F]+)\s+Revocation Date: ([^\n]+) GMT", text):
        when = datetime.datetime.strptime(" ".join(moment.split()), "%b %d %H:%M:%S %Y")
        revoked.append((hd_ca.serial_hex(int(serial, 16)),
                        int(when.replace(tzinfo=datetime.timezone.utc).timestamp())))
    return number, revoked


class Vault:
    """A vault on a folder. clock gives the time, a Unix timestamp."""

    def __init__(self, path, clock=time.time):
        self.path_ = os.path.abspath(path)
        self.clock = clock

    def path(self, *names):
        return os.path.join(self.path_, *names)

    def now(self):
        return int(self.clock())

    def read(self, name):
        with open(self.path(name)) as f:
            return f.read()

    # What is in it.

    def root(self):
        return hd_ca.Certificate(self.read(ROOT))

    def domain(self):
        return hd_ca.domain_of(self.root())

    def intermediates(self):
        """The intermediates in the vault, oldest first, as (Certificate, file name without
        .pem)."""
        found = []
        if not os.path.isdir(self.path(INTERMEDIATES)):
            return found
        for name in sorted(os.listdir(self.path(INTERMEDIATES))):
            if name.endswith(".pem"):
                found.append((hd_ca.Certificate(self.read(os.path.join(INTERMEDIATES, name))),
                              os.path.join(INTERMEDIATES, name[:-4])))
        found.sort(key=lambda pair: pair[0].not_before)
        return found

    def root_crl(self):
        """The CRL Number of the CRL of the root, and its revocations."""
        return crl_revocations(self.read(ROOT_CRL), self.root())

    def check(self):
        check_folder(self.path_)
        for name in (ROOT_KEY, ROOT, ROOT_CRL):
            if not os.path.exists(self.path(name)):
                raise VaultError(f"{self.path_} is not a vault: it has no {name}")

    def summary(self):
        """What the vault holds, as lines of text."""
        root = self.root()
        number, revoked = self.root_crl()
        lines = [f"Domain:          {self.domain()}",
                 f"Root:            {root.subject}, serial {root.serial}",
                 f"                 {date(root.not_before)} to {date(root.not_after)}",
                 f"                 SHA-256 {certificate_fingerprint(root.pem)}",
                 f"CRL of the root: CRL Number {number}, "
                 + (f"{len(revoked)} revoked: " + ", ".join(serial for serial, _ in revoked)
                    if revoked else "nothing revoked")]
        for certificate, _ in self.intermediates():
            lines.append(f"Intermediate:    serial {certificate.serial}, "
                         f"{date(certificate.not_before)} to {date(certificate.not_after)}")
        for label, names in (("Online", ONLINE_CA), ("Standby", STANDBY_CA)):
            for kind in ("host", "user"):
                fingerprint = ssh_fingerprint(self.path(names[kind] + ".pub"))
                lines.append(f"{label + ' ' + kind + ' CA:':<17}{fingerprint or 'none'}")
        return lines

    # The steps.

    def init(self, domain):
        """Makes a new vault in an empty folder: the X.509 root of the domain and its first CRL,
        the first intermediate, and the online and standby ssh host CA and user CA keys
        (ENR-1)."""
        domain = check_domain(domain)
        os.makedirs(self.path_, exist_ok=True)
        if [name for name in os.listdir(self.path_) if name not in IGNORED]:
            raise VaultError(f"{self.path_} is not empty")
        os.chmod(self.path_, 0o700)
        now = self.now()
        root_key = make_x509_key()
        extensions = [line.format(domain=domain) for line in ROOT_EXTENSIONS]
        root_pem = hd_ca.openssl(
            ["x509", "-new", "-subj", f"/CN=HyprDebian Estate root {domain}", "-key", "{root.key}",
             "-set_serial", "0x" + random_serial(),
             "-not_before", hd_ca.generalized_time(now - hd_ca.BACKDATE),
             "-not_after", hd_ca.generalized_time(now + ROOT_LIFETIME),
             "-extfile", "{ext.cnf}", "-extensions", "ext"],
            files={"root.key": root_key, "ext.cnf": "[ext]\n" + "\n".join(extensions) + "\n"})
        hd_ca.write_file(self.path(ROOT_KEY), root_key, 0o600)
        hd_ca.write_file(self.path(ROOT), root_pem, 0o644)
        hd_ca.write_file(self.path(ROOT_CRL), hd_ca.sign_crl(root_pem, root_key, 1, [], now), 0o644)
        intermediate = self._new_intermediate(now)
        for kind in ("host", "user"):
            self._new_ssh_ca(ONLINE_CA[kind], f"HyprDebian Estate online {kind} CA {domain}")
            self._new_ssh_ca(STANDBY_CA[kind], f"HyprDebian Estate standby {kind} CA {domain}")
        self._record(f"init {domain}: root {hd_ca.Certificate(root_pem).serial}, "
                     f"intermediate {intermediate.serial}, online and standby ssh CA keys")
        return intermediate

    def renew(self):
        """Signs a new intermediate, for the yearly renewal (CA-3), and removes the intermediates
        that have expired. Returns the new one and the serials of those removed."""
        self.check()
        now = self.now()
        removed = []
        for certificate, name in self.intermediates():
            if certificate.not_after <= now:
                self._remove_intermediate(name)
                removed.append(certificate.serial)
        intermediate = self._new_intermediate(now)
        self._record(f"renew: intermediate {intermediate.serial}"
                     + (f", removed the expired {', '.join(removed)}" if removed else ""))
        return intermediate, removed

    def compromise(self):
        """The issuer is compromised (CA-12): the root revokes every intermediate in the vault in
        a new CRL and signs a new intermediate, and new online and standby ssh CA keys replace
        the old ones. Returns the new intermediate, the revoked serials and the fingerprints of
        the ssh CA keys that were replaced."""
        self.check()
        now = self.now()
        root = self.root()
        root_key = self.read(ROOT_KEY)
        number, revoked = self.root_crl()
        known = {serial for serial, _ in revoked}
        newly = []
        for certificate, name in self.intermediates():
            if certificate.serial not in known:
                revoked.append((certificate.serial, now))
                newly.append(certificate.serial)
        hd_ca.write_file(self.path(ROOT_CRL), hd_ca.sign_crl(root.pem, root_key, number + 1, revoked, now),
                         0o644)
        for _, name in self.intermediates():
            self._remove_intermediate(name)
        intermediate = self._new_intermediate(now)
        replaced = {}
        domain = self.domain()
        for label, names in (("online", ONLINE_CA), ("standby", STANDBY_CA)):
            for kind in ("host", "user"):
                old = ssh_fingerprint(self.path(names[kind] + ".pub"))
                if old is not None:
                    replaced[f"{label} {kind} CA"] = old
                self._new_ssh_ca(names[kind], f"HyprDebian Estate {label} {kind} CA {domain}")
        self._record(f"compromise: root CRL {number + 1} revokes {', '.join(newly) or 'nothing new'}; "
                     f"intermediate {intermediate.serial}; new online and standby ssh CA keys, "
                     "replacing " + (", ".join(replaced.values()) or "none"))
        return intermediate, newly, replaced

    def break_glass(self, user, key_name, public_key):
        """Signs a break-glass certificate with the standby user CA key (SSH-15, §18.4): a login
        certificate as the issuer makes it, for 1 week, Key ID <user>@<key name>/break-glass.
        Returns the certificate, one line, and its serial."""
        self.check()
        if not isinstance(user, str) or not hd_ca.LOGIN.match(user) or user in hd_ca.REFUSED_LOGINS:
            raise VaultError(f"{user} is not a login name that gets a login certificate")
        if not isinstance(key_name, str) or not hd_ca.KEY_NAME.match(key_name):
            raise VaultError(f"{key_name} is not a key name")
        public, _, fingerprint = hd_ca.ssh_public_key(public_key, hd_ca.USER_KEY_TYPES)
        now = self.now()
        serial = 0
        while serial == 0:
            serial = secrets.randbits(63)
        key_id = f"{user}@{key_name}/break-glass"
        not_before, not_after = now - hd_ca.BACKDATE, now + BREAK_GLASS_LIFETIME
        command = [hd_ca.SSH_KEYGEN, "-q", "-s", self.path(STANDBY_CA["user"]), "-I", key_id,
                   "-n", user, "-z", str(serial),
                   "-V", f"{hd_ca.generalized_time(not_before)}:{hd_ca.generalized_time(not_after)}",
                   "-O", "clear"]
        for option in hd_ca.LOGIN_PERMITS:
            command += ["-O", option]
        with tempfile.TemporaryDirectory(prefix="hd-ca-") as directory:
            key_file = os.path.join(directory, "key.pub")
            with open(key_file, "w") as f:
                f.write(public + "\n")
            result = subprocess.run(command + [key_file], capture_output=True, text=True)
            if result.returncode != 0:
                raise VaultError(f"ssh-keygen could not sign: {result.stderr.strip()}")
            with open(os.path.join(directory, "key-cert.pub")) as f:
                certificate = " ".join(f.read().split()[:2]) + "\n"
        self._record(f"break-glass: {key_id}, serial {serial}, key {fingerprint}, "
                     f"until {date(not_after)}")
        return certificate, serial

    def anchors(self, output):
        """Writes the public anchors for the first manager into the folder output:
        estate-root.pem, host-ca.pub and user-ca.pub, each of these with the online key and then
        the standby key. Returns the paths."""
        self.check()
        os.makedirs(output, exist_ok=True)
        written = [os.path.join(output, "estate-root.pem")]
        hd_ca.write_file(written[0], self.root().pem, 0o644)
        for kind in ("host", "user"):
            lines = "".join(self.read(names[kind] + ".pub") for names in (ONLINE_CA, STANDBY_CA))
            written.append(os.path.join(output, f"{kind}-ca.pub"))
            hd_ca.write_file(written[-1], lines, 0o644)
        return written

    # The paper copy and the export.

    def paper_archive(self):
        """The files of the paper copy as a tar.gz, the same bytes for the same files."""
        self.check()
        return self._archive(PAPER_FILES)

    def export_archive(self):
        """The files of the export for the issuer as a tar.gz: EXPORT_FILES and every
        intermediate with its key."""
        self.check()
        names = list(EXPORT_FILES)
        for _, name in self.intermediates():
            names += [name + ".pem", name + ".key"]
        return self._archive(names)

    def _archive(self, names):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:gz", format=tarfile.PAX_FORMAT) as archive:
            for name in names:
                path = self.path(name)
                if not os.path.exists(path):
                    raise VaultError(f"the vault has no {name}")
                with open(path, "rb") as f:
                    content = f.read()
                info = tarfile.TarInfo(name)
                info.size = len(content)
                info.mode = stat.S_IMODE(os.stat(path).st_mode)
                info.mtime = 0
                archive.addfile(info, io.BytesIO(content))
        return data.getvalue()

    # Helpers.

    def _new_intermediate(self, now):
        root = self.root()
        os.makedirs(self.path(INTERMEDIATES), mode=0o700, exist_ok=True)
        key = make_x509_key()
        public = hd_ca.openssl(["pkey", "-pubout"], input=key.encode())
        not_after = min(now + INTERMEDIATE_LIFETIME, root.not_after)
        if not_after <= now:
            raise VaultError("the root has expired")
        stamp = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).strftime("%Y-%m-%d")
        # The serial is in the name, so two intermediates of one day have different names.
        serial = random_serial()
        pem = hd_ca.sign_certificate(root.pem, self.read(ROOT_KEY),
                                     f"HyprDebian Estate intermediate {stamp} {serial[:8]}", public, serial,
                                     now - hd_ca.BACKDATE, not_after, INTERMEDIATE_EXTENSIONS)
        certificate = hd_ca.Certificate(pem)
        name = self.path(INTERMEDIATES, certificate.serial)
        hd_ca.write_file(name + ".key", key, 0o600)
        hd_ca.write_file(name + ".pem", certificate.pem, 0o644)
        return certificate

    def _remove_intermediate(self, name):
        for suffix in (".key", ".pem"):
            os.unlink(self.path(name + suffix))

    def _new_ssh_ca(self, name, comment):
        """Makes an Ed25519 ssh CA key without a passphrase, and puts it in place of name."""
        with tempfile.TemporaryDirectory(prefix=".new-", dir=self.path_) as directory:
            key = os.path.join(directory, "key")
            result = subprocess.run([hd_ca.SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", comment,
                                     "-f", key], capture_output=True, text=True)
            if result.returncode != 0:
                raise VaultError(f"ssh-keygen could not make a key: {result.stderr.strip()}")
            os.chmod(key + ".pub", 0o644)
            os.rename(key + ".pub", self.path(name + ".pub"))
            os.rename(key, self.path(name))

    def _record(self, text):
        """Appends a line to the history and writes the manifest again."""
        stamp = datetime.datetime.fromtimestamp(self.now(), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        descriptor = os.open(self.path(HISTORY), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(descriptor, f"{stamp} {text}\n".encode())
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        write_manifest(self.path_)


def make_x509_key():
    return hd_ca.openssl(["genpkey", "-algorithm", "EC", "-pkeyopt", f"ec_paramgen_curve:{X509_CURVE}"])


def date(timestamp):
    return datetime.datetime.fromtimestamp(timestamp, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def compare(path, other, same):
    """Checks the folders path and other against their manifests, then that every file of path is
    in other with the same SHA-256, and with same, that other has no other file. Returns the
    files of other that path does not have."""
    mine = check_folder(path)
    theirs = check_folder(other)
    problems = [f"{name} differs" if name in theirs else f"{name} is not in {other}"
                for name, digest in sorted(mine.items()) if theirs.get(name) != digest]
    extra = sorted(set(theirs) - set(mine))
    if same:
        problems += [f"{name} is not in {path}" for name in extra]
    if problems:
        raise VaultError("; ".join(problems))
    return extra


# The paper copy (VLT-5).

def encrypt(archive, what="the paper copy"):
    """Encrypts the archive with age -p, which asks for the passphrase twice on the terminal, or
    makes one when it is left empty. Returns the armour of age, as text."""
    result = subprocess.run([AGE, "-p", "-a"], input=archive, stdout=subprocess.PIPE)
    if result.returncode != 0:
        raise VaultError(f"age could not encrypt {what}")
    return result.stdout.decode()


def decrypt(armour, what="the paper copy: a wrong passphrase, or a line typed wrong"):
    """Decrypts the armour of age with age -d, which asks for the passphrase on the terminal."""
    result = subprocess.run([AGE, "-d"], input=armour.encode(), stdout=subprocess.PIPE)
    if result.returncode != 0:
        raise VaultError(f"age could not decrypt {what}")
    return result.stdout


# The export for the issuer.

def write_export(output, armour):
    """Writes the encrypted export into the folder output as EXPORT, 0600. Returns its path."""
    os.makedirs(output, exist_ok=True)
    path = os.path.join(output, EXPORT)
    if os.path.lexists(path):
        raise VaultError(f"{path} exists already")
    hd_ca.write_file(path, armour, 0o600)
    return path


def read_export(path):
    """Reads the export at path, which age decrypts with the passphrase typed on the terminal,
    into memory: nothing decrypted is written to a disk. Returns an Export."""
    with open(path) as f:
        armour = f.read()
    if not armour.lstrip().startswith(ARMOUR_BEGIN):
        raise VaultError(f"{path} is not an export of hd-ca vault export")
    return Export.from_archive(decrypt(armour, "the export: a wrong passphrase"))


class Export:
    """The files of an export for the issuer, in memory, by name."""

    def __init__(self, files):
        missing = [name for name in EXPORT_FILES if name not in files]
        if missing:
            raise VaultError(f"the export has no {', '.join(missing)}")
        self.files = files
        if not self.intermediates():
            raise VaultError("the export has no intermediate")

    @classmethod
    def from_archive(cls, archive):
        """The files of the tar.gz of an export. Refuses anything but the files of an export:
        root.key or a standby private key never comes through here."""
        files = {}
        size = 0
        try:
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
                for member in tar.getmembers():
                    if not member.isfile() or not (member.name in EXPORT_FILES
                                                   or EXPORT_INTERMEDIATE.match(member.name)):
                        raise VaultError(f"the export holds {member.name}, which is not a file of an export")
                    size += member.size
                    if size > EXPORT_MAX:
                        raise VaultError("the export is too large")
                    files[member.name] = tar.extractfile(member).read()
        except (tarfile.TarError, EOFError, OSError):
            raise VaultError("the export is not a tar.gz") from None
        return cls(files)

    def read(self, name):
        return self.files[name].decode()

    def root(self):
        return hd_ca.Certificate(self.read(ROOT))

    def domain(self):
        return hd_ca.domain_of(self.root())

    def intermediates(self):
        """The intermediates with their keys, oldest first, as (Certificate, name without
        .pem)."""
        found = []
        for name in sorted(self.files):
            if name.startswith(INTERMEDIATES + "/") and name.endswith(".pem"):
                base = name[:-4]
                if base + ".key" not in self.files:
                    raise VaultError(f"the export has no key of {name}")
                found.append((hd_ca.Certificate(self.read(name)), base))
        found.sort(key=lambda pair: pair[0].not_before)
        return found

    def anchors(self):
        """The public anchors, as the vault writes them for the first manager: estate-root.pem,
        and host-ca.pub and user-ca.pub with the online and then the standby key. Returns
        {name: text}."""
        anchors = {"estate-root.pem": self.root().pem}
        for kind in ("host", "user"):
            anchors[f"{kind}-ca.pub"] = "".join(self.read(names[kind] + ".pub")
                                               for names in (ONLINE_CA, STANDBY_CA))
        return anchors


def paper_text(lines, title):
    """The text of the paper copy: a title, and each line of the armour with its number and its
    check."""
    width = len(str(len(lines)))
    return title + "\n\n" + "".join(f"{number:>{width}}  {line}  {line_check(line)}\n"
                                    for number, line in enumerate(lines, 1))


def qr_payloads(lines):
    """The text of each QR code: HDVAULT <n>/<count> and its lines, separated by |."""
    chunks = [lines[start:start + PAPER_QR_LINES] for start in range(0, len(lines), PAPER_QR_LINES)]
    return [f"HDVAULT {number}/{len(chunks)} " + "|".join(chunk) for number, chunk in enumerate(chunks, 1)]


def write_paper(vault, output, armour):
    """Writes the paper copy of the armour into the folder output: paper.age, the armour itself;
    paper.txt, its lines numbered and checked; paper-<n>.png, the QR codes; and paper.html, all
    of it on pages to print. Returns the paths."""
    lines = armour.strip().splitlines()
    os.makedirs(output, exist_ok=True)
    domain = vault.domain()
    stamp = datetime.datetime.fromtimestamp(vault.now(), datetime.timezone.utc).strftime("%Y-%m-%d")
    title = (f"HyprDebian offline vault of {domain}: paper copy of {stamp}\n"
             f"Encrypted with age -p under the vault passphrase. Files: {' '.join(PAPER_FILES)}\n"
             "Restore with: hd-ca vault restore <folder> <this text or photos of the QR codes>\n"
             "Each line: its number, the line, and the first 4 hex digits of its SHA-256.")
    written = []
    path = os.path.join(output, "paper.age")
    hd_ca.write_file(path, armour, 0o600)
    written.append(path)
    path = os.path.join(output, "paper.txt")
    hd_ca.write_file(path, paper_text(lines, title), 0o600)
    written.append(path)
    images = []
    for number, payload in enumerate(qr_payloads(lines), 1):
        path = os.path.join(output, f"paper-{number}.png")
        result = subprocess.run([QRENCODE, "-l", "M", "-s", "4", "-m", "4", "-t", "PNG", "-o", path],
                                input=payload.encode(), capture_output=True)
        if result.returncode != 0:
            raise VaultError(f"qrencode failed: {result.stderr.decode(errors='replace').strip()}")
        os.chmod(path, 0o600)
        written.append(path)
        with open(path, "rb") as f:
            images.append(base64.b64encode(f.read()).decode())
    path = os.path.join(output, "paper.html")
    hd_ca.write_file(path, paper_html(title, lines, images), 0o600)
    written.append(path)
    return written


def paper_html(title, lines, images):
    width = len(str(len(lines)))
    text = "".join(f"{number:>{width}}  {html.escape(line)}  {line_check(line)}\n"
                   for number, line in enumerate(lines, 1))
    codes = "".join(f'<figure><img src="data:image/png;base64,{image}" alt="QR code {number}">'
                    f"<figcaption>{number}/{len(images)}</figcaption></figure>\n"
                    for number, image in enumerate(images, 1))
    return ("<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><title>Paper copy</title>\n"
            "<style>body{font-family:sans-serif;margin:1.5cm}"
            "pre{font-family:'DejaVu Sans Mono',monospace;font-size:9pt;line-height:1.35}"
            "figure{display:inline-block;margin:0.4cm;text-align:center;break-inside:avoid}"
            "img{width:7cm;image-rendering:pixelated}"
            ".codes{break-before:page}</style></head><body>\n"
            f"<pre>{html.escape(title)}</pre>\n<pre>{text}</pre>\n"
            f"<div class=\"codes\">{codes}</div>\n</body></html>\n")


def armour_from_text(text):
    """The armour of age from a typed paper copy, or the armour itself. Raises VaultError for
    lines whose check fails, and for lines that are missing."""
    if text.lstrip().startswith(ARMOUR_BEGIN):
        return text.strip() + "\n"
    numbered = {}
    bad = []
    for line in text.splitlines():
        match = PAPER_TEXT_LINE.match(line)
        if not match:
            continue
        number, content, check = int(match.group(1)), match.group(2), match.group(3)
        if line_check(content) != check:
            bad.append(number)
        numbered[number] = content
    if bad:
        raise VaultError("the check of line " + ", ".join(map(str, bad)) + " fails: it is typed wrong")
    return join_armour(numbered, "line")


def join_armour(numbered, what):
    if not numbered:
        raise VaultError("no lines of a paper copy found")
    missing = [number for number in range(1, max(numbered) + 1) if number not in numbered]
    if missing:
        raise VaultError(f"{what} " + ", ".join(map(str, missing)) + " is missing")
    lines = [numbered[number] for number in range(1, max(numbered) + 1)]
    if lines[0] != ARMOUR_BEGIN or lines[-1] != ARMOUR_END:
        raise VaultError("the paper copy does not begin and end as the armour of age")
    return "\n".join(lines) + "\n"


def armour_from_images(paths):
    """The armour of age from photos or scans of the QR codes, read with zbarimg."""
    chunks = {}
    count = None
    for path in paths:
        result = subprocess.run([ZBARIMG, "-q", "--raw", path], capture_output=True, text=True)
        found = [line for line in result.stdout.splitlines() if PAPER_QR.match(line)]
        if not found:
            raise VaultError(f"no QR code of a paper copy found in {path}")
        for line in found:
            match = PAPER_QR.match(line)
            number, total = int(match.group(1)), int(match.group(2))
            if count is not None and total != count:
                raise VaultError("the QR codes are of different paper copies")
            count = total
            chunks[number] = match.group(3).split("|")
    missing = [number for number in range(1, count + 1) if number not in chunks]
    if missing:
        raise VaultError("QR code " + ", ".join(map(str, missing)) + " is missing")
    lines = [line for number in range(1, count + 1) for line in chunks[number]]
    return join_armour(dict(enumerate(lines, 1)), "line")


def armour_from_files(paths):
    images = [path for path in paths if path.lower().endswith(IMAGE_SUFFIXES)]
    texts = [path for path in paths if path not in images]
    if images and texts:
        raise VaultError("give the typed text or the photos of the QR codes, not both")
    if images:
        return armour_from_images(images)
    text = ""
    for path in texts:
        with open(path) as f:
            text += f.read() + "\n"
    return armour_from_text(text)


def restore(output, archive):
    """Unpacks the files of a decrypted paper copy into the empty folder output and writes its
    manifest. Returns the names of the files."""
    os.makedirs(output, exist_ok=True)
    if [name for name in os.listdir(output) if name not in IGNORED]:
        raise VaultError(f"{output} is not empty")
    os.chmod(output, 0o700)
    names = []
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile() or member.name not in PAPER_FILES:
                raise VaultError(f"the paper copy holds {member.name}, which is not a file of the paper copy")
            content = tar.extractfile(member).read()
            hd_ca.write_file(os.path.join(output, member.name), content, member.mode & 0o644)
            names.append(member.name)
    write_manifest(output)
    return names

