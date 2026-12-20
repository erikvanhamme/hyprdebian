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
    repository/<name>/primary.pgp          the OpenPGP primary key of a repository, secret,
                                            alone, for repo and repo-dev (BLD-1, BLD-3)
    repository/<name>/keyring.pgp          its public keyring: the primary with every subkey
                                            and revocation, what hd-archive-keyring ships
    repository/<name>/subkeys/<fpr>.pgp    the secret signing subkeys that have not expired
    repository/hd-archive-keyring_<version>_all.deb
                                            the package of the keyrings of both repositories,
                                            the latest only; its name is the record of the
                                            version
    repository/keyring-version              after a restore from paper, until the next package:
                                            the version of hd-archive-keyring on the systems
    history                                 one line per change of the vault
    SHA256SUMS                              the manifest of every other file

Every command checks the vault against its manifest first and refuses a vault that does not
match it; a command that changes the vault writes the manifest again at its end.

The vault is opened only on the live ISO with the network unplugged (VLT-2). What the issuer on
ca takes from it leaves the session as the export, issuer.age: a tar.gz of EXPORT_FILES and the
intermediates, never root.key or a standby private key, encrypted with age -p under a passphrase
used for this one transfer, which age makes when it is left empty. hd-ca init and hd-ca update
decrypt it on the console of ca, in memory, see Export.

The signing subkeys of the repositories leave the session the same way, as <name>-signing.age
(repo-signing.age, repo-dev-signing.age): a tar.gz of keys.pgp, the public keyring and the secret
subkeys that have not expired, without the primary, and the stored package hd-archive-keyring,
which hd-repo-key import takes on the repository host. The same package goes unencrypted next to
it, as it holds only public keys: the manager pushes it from there after a revocation. The OpenPGP
steps run gpg on a home of their own in a temporary folder of the vault, removed at their end.

Every step that changes a keyring (repo-init, repo-subkey, repo-revoke) builds a new version of the
package hd-archive-keyring with dpkg-deb, from the public keyrings of both repositories, and keeps
it in the vault in place of the one before. Nothing else builds it: the anchors and the exports copy
the stored file, as a rebuild of the same version gives other bytes, which reprepro refuses, and
both repositories serve the same file. Its control file and man page are data of hd-ca, in
KEYRING_DATA.
"""

import base64
import datetime
import gzip
import hashlib
import html
import io
import os
import re
import secrets
import shutil
import stat
import subprocess
import tarfile
import tempfile
import time

import hd_ca

AGE = "/usr/bin/age"
QRENCODE = "/usr/bin/qrencode"
ZBARIMG = "/usr/bin/zbarimg"
GPG = "/usr/bin/gpg"
GPGCONF = "/usr/bin/gpgconf"
DPKG_DEB = "/usr/bin/dpkg-deb"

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

# The OpenPGP keys of the repositories (BLD-1 to BLD-3): a primary key without expiry that only
# certifies, and signing subkeys of 1 year, each repository with its own, by the name of its role.
REPOSITORY_DIR = "repository"
REPOSITORIES = {"repo": "HyprDebian Repository", "repo-dev": "HyprDebian Dev Repository"}
REPOSITORY_PRIMARY = "primary.pgp"
REPOSITORY_KEYRING = "keyring.pgp"
REPOSITORY_SUBKEYS = "subkeys"
SUBKEY_LIFETIME = 365 * DAY
# The public keyrings, by the names they have in /usr/share/keyrings and in the anchors.
KEYRING_NAMES = {"repo": "hd-archive-keyring.pgp", "repo-dev": "hd-dev-archive-keyring.pgp"}
# The package of the keyrings (BLD-2, BLD-3): its versions are the plain integers 1, 2, 3 and so on.
# The vault keeps the latest one in REPOSITORY_DIR. Its control file and man page come with hd-ca,
# from KEYRING_DATA, or from keyring/ of the package folder when hd-ca runs from the repository.
KEYRING_PACKAGE = "hd-archive-keyring"
KEYRING_DEB = re.compile(r"^hd-archive-keyring_([1-9][0-9]*)_all\.deb$")
KEYRING_VERSION = "keyring-version"
KEYRING_DIR = "/usr/share/keyrings"
KEYRING_MANPAGE = "hd-archive-keyring.7"
KEYRING_DATA = "/usr/share/hd-ca/keyring"
_SOURCE_KEYRING_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "keyring")
if os.path.isfile(os.path.join(_SOURCE_KEYRING_DATA, "control")):
    KEYRING_DATA = os.path.normpath(_SOURCE_KEYRING_DATA)
SIGNING_EXPORT = "{name}-signing.age"
# The keyring and the secret subkeys in the export of a repository.
SIGNING_KEYS = "keys.pgp"
FINGERPRINT = re.compile(r"^[0-9A-F]{40}$")


def repository_paper_files(names):
    """The files of the primary keys of the repositories on the paper copy."""
    return [f"{REPOSITORY_DIR}/{name}/{REPOSITORY_PRIMARY}" for name in names]


def is_paper_file(name):
    return name in PAPER_FILES or name in repository_paper_files(REPOSITORIES)


def keyring_deb_name(version):
    return f"{KEYRING_PACKAGE}_{version}_all.deb"


def check_keyring_version(version):
    """A version of hd-archive-keyring: a plain positive integer."""
    if isinstance(version, str) and re.fullmatch(r"[1-9][0-9]*", version.strip()):
        version = int(version.strip())
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise VaultError(f"{version} is not a version of {KEYRING_PACKAGE}: give a positive whole number")
    return version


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
        for name in self.repositories():
            primary, subkeys = self.repository_keys(name)
            lines.append(f"{'Key of ' + name + ':':<17}{primary}")
            for subkey in subkeys:
                lines.append(f"{'':<17}subkey {subkey_text(subkey, self.now())}")
        if self.repositories():
            package = self.keyring_package()
            if package is not None:
                lines.append(f"Keyring package: {os.path.basename(package[1])}")
            else:
                lines.append(f"Keyring package: none yet, the next is version {self.next_keyring_version()}")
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
        the standby key, and when the vault has the keys of the repositories, the stored package
        hd-archive-keyring, byte for byte, which the manager pushes until it has the package
        itself. Returns the paths."""
        self.check()
        package = self._stored_package() if self.repositories() else None
        os.makedirs(output, exist_ok=True)
        written = [os.path.join(output, "estate-root.pem")]
        hd_ca.write_file(written[0], self.root().pem, 0o644)
        for kind in ("host", "user"):
            lines = "".join(self.read(names[kind] + ".pub") for names in (ONLINE_CA, STANDBY_CA))
            written.append(os.path.join(output, f"{kind}-ca.pub"))
            hd_ca.write_file(written[-1], lines, 0o644)
        if package is not None:
            written.append(write_keyring_package(output, package))
        return written

    # The paper copy and the export.

    def paper_archive(self):
        """The files of the paper copy as a tar.gz, the same bytes for the same files. The
        primary keys of the repositories are on it, not their subkeys or keyrings: the subkeys
        change every year, and the keyring is on every system."""
        self.check()
        return self._archive(self.paper_files())

    def paper_files(self):
        """The files of the paper copy: PAPER_FILES and the primary keys of the repositories."""
        return PAPER_FILES + repository_paper_files(self.repositories())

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

    # The OpenPGP keys of the repositories.

    def repositories(self):
        """The repositories the vault has a primary key of, in the order of REPOSITORIES."""
        return [name for name in REPOSITORIES
                if os.path.exists(self.path(REPOSITORY_DIR, name, REPOSITORY_PRIMARY))]

    def repository_init(self):
        """Makes the primary key of the repository and of the dev repository, each with a first
        signing subkey of 1 year (BLD-1, BLD-3), and the first hd-archive-keyring, version 1.
        Returns {name: (primary fingerprint, subkey)}."""
        self.check()
        check_keyring_tools()
        domain = self.domain()
        for name in REPOSITORIES:
            if os.path.lexists(self.path(REPOSITORY_DIR, name)):
                raise VaultError(f"the vault has the keys of {name} already")
        os.makedirs(self.path(REPOSITORY_DIR), mode=0o700, exist_ok=True)
        made = {}
        for name, label in REPOSITORIES.items():
            # The keys of a repository come into place whole, or not at all.
            folder = tempfile.mkdtemp(prefix=".new-", dir=self.path(REPOSITORY_DIR))
            try:
                os.makedirs(os.path.join(folder, REPOSITORY_SUBKEYS), mode=0o700)
                with GpgHome(self.path_, self.now()) as gpg:
                    gpg.run(["--quick-gen-key", f"{label} {name}.{domain}", "ed25519", "cert", "never"])
                    primary = gpg.primaries()[0]
                    subkey = gpg.add_subkey(primary, self.now())
                    hd_ca.write_file(os.path.join(folder, REPOSITORY_PRIMARY),
                                     gpg.run(["--export-secret-keys", primary + "!"]), 0o600)
                    hd_ca.write_file(os.path.join(folder, REPOSITORY_KEYRING),
                                     gpg.run(["--export", primary]), 0o644)
                    hd_ca.write_file(os.path.join(folder, REPOSITORY_SUBKEYS, subkey["fingerprint"] + ".pgp"),
                                     gpg.run(["--export-secret-subkeys", subkey["fingerprint"] + "!"]), 0o600)
                os.rename(folder, self.path(REPOSITORY_DIR, name))
            except BaseException:
                shutil.rmtree(folder, ignore_errors=True)
                raise
            made[name] = (primary, subkey)
        package = self._new_keyring_package()
        self._record("repo-init: " + "; ".join(f"{name} primary {primary}, subkey {subkey['fingerprint']} "
                                                f"until {date(subkey['expires'])}"
                                                for name, (primary, subkey) in made.items())
                     + f"; {os.path.basename(package)}")
        return made

    def repository_keys(self, name):
        """The fingerprint of the primary key of a repository and its subkeys, oldest first, each
        a dict with fingerprint, created, expires (Unix timestamps), revoked and secret (whether
        the vault holds its secret key)."""
        with self._repository_home(name) as (gpg, primary):
            subkeys = gpg.subkeys(primary)
        for subkey in subkeys:
            subkey["secret"] = os.path.exists(self._subkey_file(name, subkey["fingerprint"]))
        return primary, subkeys

    def repository_keyring(self, name):
        """The public keyring of a repository, as bytes."""
        self._check_repository(name)
        with open(self.path(REPOSITORY_DIR, name, REPOSITORY_KEYRING), "rb") as f:
            return f.read()

    def repository_subkey(self, name):
        """Makes a new signing subkey of 1 year for a repository (BLD-2), removes the secret
        subkeys that have expired or are revoked, and builds a new hd-archive-keyring. A vault
        restored from paper has no public keyring: its keyring is made from the primary key, with
        the new subkey alone, and the package waits until both repositories have a keyring.
        Returns the new subkey, the fingerprints of those removed and the path of the new package,
        or None."""
        self.check()
        check_keyring_tools()
        now = self.now()
        with self._repository_home(name) as (gpg, primary):
            subkey = gpg.add_subkey(primary, now)
            keyring_data = gpg.run(["--export", primary])
            secret = gpg.run(["--export-secret-subkeys", subkey["fingerprint"] + "!"])
            subkeys = gpg.subkeys(primary)
        os.makedirs(self.path(REPOSITORY_DIR, name, REPOSITORY_SUBKEYS), mode=0o700, exist_ok=True)
        hd_ca.write_file(self._subkey_file(name, subkey["fingerprint"]), secret, 0o600)
        hd_ca.write_file(self.path(REPOSITORY_DIR, name, REPOSITORY_KEYRING), keyring_data, 0o644)
        removed = self._remove_old_subkeys(name, subkeys, now)
        package = self._new_keyring_package() if self._has_keyrings() else None
        self._record(f"repo-subkey {name}: subkey {subkey['fingerprint']} until {date(subkey['expires'])}"
                     + (f", removed the secret of {', '.join(removed)}" if removed else "")
                     + (f"; {os.path.basename(package)}" if package else ""))
        return subkey, removed, package

    def repository_revoke(self, name, fingerprint):
        """Revokes a subkey of a repository as compromised, so no signature of it counts any more,
        whatever time it gives (BLD-2), removes its secret and builds a new hd-archive-keyring.
        Returns the subkeys that are still valid and the path of the new package, or None when the
        other repository has no keyring yet, as after a restore from paper."""
        self.check()
        check_keyring_tools()
        fingerprint = fingerprint.replace(" ", "").upper()
        now = self.now()
        with self._repository_home(name) as (gpg, primary):
            subkeys = {subkey["fingerprint"]: subkey for subkey in gpg.subkeys(primary)}
            if fingerprint not in subkeys:
                raise VaultError(f"{fingerprint} is not a subkey of {name}")
            if subkeys[fingerprint]["revoked"]:
                raise VaultError(f"the subkey {fingerprint} of {name} is revoked already")
            gpg.revoke_subkey(primary, fingerprint)
            keyring_data = gpg.run(["--export", primary])
            subkeys = gpg.subkeys(primary)
        hd_ca.write_file(self.path(REPOSITORY_DIR, name, REPOSITORY_KEYRING), keyring_data, 0o644)
        self._remove_old_subkeys(name, subkeys, now)
        valid = [subkey for subkey in subkeys if subkey_valid(subkey, now)]
        package = self._new_keyring_package() if self._has_keyrings() else None
        self._record(f"repo-revoke {name}: subkey {fingerprint} revoked as compromised"
                     + (f"; {os.path.basename(package)}" if package else ""))
        return valid, package

    def signing_archive(self, name):
        """What the repository host takes: the public keyring of the repository followed by every
        secret subkey that is valid, as gpg --import reads them. Never the primary."""
        self.check()
        primary, subkeys = self.repository_keys(name)
        valid = [subkey for subkey in subkeys if subkey_valid(subkey, self.now()) and subkey["secret"]]
        if not valid:
            raise VaultError(f"the vault holds no valid signing subkey of {name}: make one with repo-subkey")
        data = self.repository_keyring(name)
        for subkey in valid:
            with open(self._subkey_file(name, subkey["fingerprint"]), "rb") as f:
                data += f.read()
        return data, valid

    def signing_export_archive(self, name):
        """The export of a repository as a tar.gz: SIGNING_KEYS, what signing_archive gives, and the
        stored package hd-archive-keyring, byte for byte. Returns it, the subkeys and the path of
        the package."""
        data, valid = self.signing_archive(name)
        package = self._stored_package()
        with open(package, "rb") as f:
            deb = f.read()
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for member, content in ((SIGNING_KEYS, data), (os.path.basename(package), deb)):
                info = tarfile.TarInfo(member)
                info.size = len(content)
                info.mode = 0o600 if member == SIGNING_KEYS else 0o644
                info.mtime = 0
                tar.addfile(info, io.BytesIO(content))
        # The same bytes for the same files: gzip without a time.
        return gzip.compress(archive.getvalue(), 9, mtime=0), valid, package

    def _stored_package(self):
        """The path of the stored package hd-archive-keyring. Raises VaultError without one."""
        package = self.keyring_package()
        if package is None:
            raise VaultError(f"the vault has no package {KEYRING_PACKAGE}: after a restore from paper "
                             "it comes with repo-subkey of both repositories")
        return package[1]

    def _check_repository(self, name):
        if name not in REPOSITORIES:
            raise VaultError(f"{name} is not a repository: give {' or '.join(REPOSITORIES)}")
        if name not in self.repositories():
            raise VaultError(f"the vault has no keys of {name}: make them with repo-init")

    # The package of the keyrings.

    def keyring_package(self):
        """The version and the path of the package hd-archive-keyring the vault holds, or None."""
        folder = self.path(REPOSITORY_DIR)
        found = []
        if os.path.isdir(folder):
            for entry in os.listdir(folder):
                match = KEYRING_DEB.match(entry)
                if match:
                    found.append((int(match.group(1)), os.path.join(folder, entry)))
        if len(found) > 1:
            raise VaultError(f"the vault holds {len(found)} packages {KEYRING_PACKAGE}, and keeps only one")
        return found[0] if found else None

    def next_keyring_version(self):
        """The version of the next hd-archive-keyring: one more than the stored package, or than
        the version given at a restore from paper; 1 for the first."""
        package = self.keyring_package()
        current = package[0] if package else 0
        try:
            current = max(current, check_keyring_version(self.read(os.path.join(REPOSITORY_DIR,
                                                                                KEYRING_VERSION))))
        except FileNotFoundError:
            pass
        return current + 1

    def _has_keyrings(self):
        return all(os.path.exists(self.path(REPOSITORY_DIR, name, REPOSITORY_KEYRING)) for name in REPOSITORIES)

    def _new_keyring_package(self):
        """Builds the next version of hd-archive-keyring from the keyrings of the vault and puts it
        in place of the one before, and of the version of a restore. Returns its path."""
        version = self.next_keyring_version()
        keyrings = {}
        for name in REPOSITORIES:
            keyrings[KEYRING_NAMES[name]] = self.repository_keyring(name)
        path = self.path(REPOSITORY_DIR, keyring_deb_name(version))
        hd_ca.write_file(path, build_keyring_package(version, keyrings, self.now()), 0o644)
        for entry in os.listdir(self.path(REPOSITORY_DIR)):
            full = self.path(REPOSITORY_DIR, entry)
            if full != path and (KEYRING_DEB.match(entry) or entry == KEYRING_VERSION):
                os.unlink(full)
        return path

    def _subkey_file(self, name, fingerprint):
        return self.path(REPOSITORY_DIR, name, REPOSITORY_SUBKEYS, fingerprint + ".pgp")

    def _repository_home(self, name):
        """A gpg home with the primary key of a repository, its public keyring and the secret
        subkeys of the vault, as a context of (GpgHome, primary fingerprint). A vault without a
        keyring, as after a restore from paper, gives the primary key alone."""
        self._check_repository(name)
        folder = self.path(REPOSITORY_DIR, name)
        keyring = None
        if os.path.exists(os.path.join(folder, REPOSITORY_KEYRING)):
            keyring = os.path.join(folder, REPOSITORY_KEYRING)
        subkeys = os.path.join(folder, REPOSITORY_SUBKEYS)
        files = [os.path.join(folder, REPOSITORY_PRIMARY)]
        if os.path.isdir(subkeys):
            files += [os.path.join(subkeys, entry) for entry in sorted(os.listdir(subkeys))]
        return RepositoryHome(self.path_, self.now(), keyring, files)

    def _remove_old_subkeys(self, name, subkeys, now):
        removed = []
        for subkey in subkeys:
            path = self._subkey_file(name, subkey["fingerprint"])
            if not subkey_valid(subkey, now) and os.path.exists(path):
                os.unlink(path)
                removed.append(subkey["fingerprint"])
        return removed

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


class GpgHome:
    """A home of gpg of its own in a temporary folder of the vault, so a secret key never leaves
    the stick, removed with its agent at the end. gpg takes the time of the vault."""

    def __init__(self, parent, now):
        self.parent = parent
        self.now = now
        self.path = None

    def __enter__(self):
        if not os.path.exists(GPG):
            raise VaultError(f"{GPG} is not installed")
        self.path = tempfile.mkdtemp(prefix=".gpg-", dir=self.parent)
        return self

    def __exit__(self, *exception):
        subprocess.run([GPGCONF, "--homedir", self.path, "--kill", "all"], capture_output=True)
        shutil.rmtree(self.path, ignore_errors=True)

    def run(self, arguments, input=None):
        command = [GPG, "--homedir", self.path, "--batch", "--no-tty", "--yes", "--pinentry-mode", "loopback",
                   "--passphrase", "", "--faked-system-time", str(self.now)]
        result = subprocess.run(command + arguments, input=input, capture_output=True)
        if result.returncode != 0:
            errors = [line for line in result.stderr.decode(errors="replace").splitlines()
                      if "faked system time" not in line]
            raise VaultError(f"gpg {arguments[0]} failed: {' '.join(errors).strip()}")
        return result.stdout

    def records(self, *arguments):
        output = self.run(["--with-colons", "--fixed-list-mode"] + list(arguments)).decode()
        return [line.split(":") for line in output.splitlines()]

    def primaries(self):
        """The fingerprints of the primary keys in the home."""
        found = []
        previous = None
        for record in self.records("--list-keys"):
            if record[0] == "fpr" and previous == "pub":
                found.append(record[9])
            previous = record[0]
        return found

    def subkeys(self, primary):
        """The signing subkeys of the primary key, oldest first: fingerprint, created, expires,
        revoked."""
        found = []
        current = None
        for record in self.records("--list-keys", primary):
            if record[0] == "sub":
                current = {"created": int(record[5]), "expires": int(record[6]) if record[6] else None,
                           "revoked": record[1] == "r", "signs": "s" in record[11]}
            elif record[0] == "fpr" and current is not None:
                current["fingerprint"] = record[9]
                if current.pop("signs"):
                    found.append(current)
                current = None
        found.sort(key=lambda subkey: subkey["created"])
        return found

    def add_subkey(self, primary, now):
        """Adds an Ed25519 signing subkey of SUBKEY_LIFETIME. Returns it."""
        before = {subkey["fingerprint"] for subkey in self.subkeys(primary)}
        self.run(["--quick-add-key", primary, "ed25519", "sign", f"seconds={SUBKEY_LIFETIME}"])
        new = [subkey for subkey in self.subkeys(primary) if subkey["fingerprint"] not in before]
        if len(new) != 1:
            raise VaultError("gpg made no new subkey")
        return new[0]

    def revoke_subkey(self, primary, fingerprint):
        """Revokes the subkey with the reason that it is compromised, the hard revocation that also
        voids its older signatures."""
        commands = f"key {fingerprint}\nrevkey\ny\n1\nstolen or lost\n\ny\nsave\n"
        self.run(["--command-fd", "0", "--edit-key", primary], input=commands.encode())
        if not [subkey for subkey in self.subkeys(primary) if subkey["fingerprint"] == fingerprint
                and subkey["revoked"]]:
            raise VaultError(f"gpg did not revoke {fingerprint}")


class RepositoryHome:
    """A GpgHome with the keys of a repository imported, as a context of (GpgHome, primary
    fingerprint). The public keyring must be of the same primary key as primary.pgp."""

    def __init__(self, parent, now, keyring, files):
        self.home = GpgHome(parent, now)
        self.keyring = keyring
        self.files = files

    def __enter__(self):
        gpg = self.home.__enter__()
        try:
            keyring_primaries = None
            if self.keyring is not None:
                gpg.run(["--import", self.keyring])
                keyring_primaries = gpg.primaries()
            gpg.run(["--import"] + self.files)
            primaries = gpg.primaries()
            if len(primaries) != 1 or keyring_primaries not in (None, primaries):
                raise VaultError(f"{self.keyring} is not the keyring of the primary key {primaries[-1]}")
        except BaseException:
            self.home.__exit__(None, None, None)
            raise
        return gpg, primaries[0]

    def __exit__(self, *exception):
        self.home.__exit__(*exception)


def subkey_valid(subkey, now):
    return not subkey["revoked"] and (subkey["expires"] is None or subkey["expires"] > now)


def subkey_text(subkey, now):
    state = ", revoked" if subkey["revoked"] else ", expired" if not subkey_valid(subkey, now) else ""
    secret = "" if subkey.get("secret", True) or state else ", no secret in the vault"
    return (f"{subkey['fingerprint']} {date(subkey['created'])[:10]} to "
            f"{date(subkey['expires'])[:10] if subkey['expires'] else 'never'}{state}{secret}")


def check_keyring_tools(data=None):
    """Refuses a step that would change a keyring before it changes anything, when the package of
    the keyrings cannot be built."""
    data = data or KEYRING_DATA
    if not os.path.exists(DPKG_DEB):
        raise VaultError(f"{DPKG_DEB} is not installed")
    for name in ("control", KEYRING_MANPAGE):
        if not os.path.isfile(os.path.join(data, name)):
            raise VaultError(f"hd-ca has no {os.path.join(data, name)}, from which it builds {KEYRING_PACKAGE}")


def build_keyring_package(version, keyrings, now, data=None):
    """The bytes of the package hd-archive-keyring of version, built with dpkg-deb: the keyrings,
    {file name: bytes}, in /usr/share/keyrings, and its man page, with the control file of data,
    KEYRING_DATA by default, and no maintainer script. Every file has the time now."""
    data = data or KEYRING_DATA
    check_keyring_tools(data)
    with open(os.path.join(data, "control")) as f:
        control = f.read()
    with open(os.path.join(data, KEYRING_MANPAGE), "rb") as f:
        manpage = f.read()
    with tempfile.TemporaryDirectory(prefix="hd-archive-keyring-") as directory:
        stage = os.path.join(directory, "stage")
        files = {os.path.join(KEYRING_DIR, name): content for name, content in sorted(keyrings.items())}
        files["/usr/share/man/man7/" + KEYRING_MANPAGE + ".gz"] = gzip.compress(manpage, 9, mtime=0)
        size = 0
        for target, content in files.items():
            path = stage + target
            os.makedirs(os.path.dirname(path), mode=0o755, exist_ok=True)
            with open(path, "wb") as f:
                f.write(content)
            os.chmod(path, 0o644)
            size += (len(content) + 1023) // 1024
        os.makedirs(os.path.join(stage, "DEBIAN"))
        with open(os.path.join(stage, "DEBIAN", "control"), "w") as f:
            f.write(control.replace("@VERSION@", str(version)).replace("@INSTALLED_SIZE@", str(size)))
        os.chmod(os.path.join(stage, "DEBIAN", "control"), 0o644)
        # The umask of hd-ca makes folders 0700: every folder of the package is 0755.
        for folder, _, names in os.walk(stage):
            os.chmod(folder, 0o755)
            for name in names:
                os.utime(os.path.join(folder, name), (now, now))
        for folder, _, _ in os.walk(stage, topdown=False):
            os.utime(folder, (now, now))
        output = os.path.join(directory, keyring_deb_name(version))
        result = subprocess.run([DPKG_DEB, "--root-owner-group", "--build", stage, output], capture_output=True,
                                text=True, env=dict(os.environ, SOURCE_DATE_EPOCH=str(int(now))))
        if result.returncode != 0:
            raise VaultError(f"dpkg-deb could not build {KEYRING_PACKAGE}: {result.stderr.strip()}")
        with open(output, "rb") as f:
            return f.read()


def make_x509_key():
    return hd_ca.openssl(["genpkey", "-algorithm", "EC", "-pkeyopt", f"ec_paramgen_curve:{X509_CURVE}"])


def date(timestamp):
    return datetime.datetime.fromtimestamp(timestamp, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def compare(path, other, same):
    """Checks the folders path and other against their manifests, then that every file of path is
    in other with the same SHA-256, and with same, that other has no other file. Returns the
    files of other that path does not have. The version of hd-archive-keyring that a restore from
    paper writes is not a key, and is left out of path."""
    mine = check_folder(path)
    mine.pop(f"{REPOSITORY_DIR}/{KEYRING_VERSION}", None)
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


def write_signing_export(output, name, armour):
    """Writes the encrypted signing subkeys of a repository into the folder output as
    <name>-signing.age, 0600. Returns its path."""
    os.makedirs(output, exist_ok=True)
    path = os.path.join(output, SIGNING_EXPORT.format(name=name))
    if os.path.lexists(path):
        raise VaultError(f"{path} exists already")
    hd_ca.write_file(path, armour, 0o600)
    return path


def write_keyring_package(output, package):
    """Copies the stored package hd-archive-keyring into the folder output, 0644: it holds only
    public keys. The same file there already is kept, as repo and repo-dev of one session export
    the same package; another file of that name is refused. Returns its path."""
    with open(package, "rb") as f:
        data = f.read()
    os.makedirs(output, exist_ok=True)
    path = os.path.join(output, os.path.basename(package))
    if os.path.lexists(path):
        with open(path, "rb") as f:
            if os.path.islink(path) or f.read() != data:
                raise VaultError(f"{path} exists already, and is not the package of the vault")
        return path
    hd_ca.write_file(path, data, 0o644)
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
             f"Encrypted with age -p under the vault passphrase. Files: {' '.join(vault.paper_files())}\n"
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


def paper_repositories(archive):
    """The repositories whose primary key a decrypted paper copy holds."""
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        names = tar.getnames()
    return [name for name in REPOSITORIES if repository_paper_files([name])[0] in names]


def restore(output, archive, keyring_version=None):
    """Unpacks the files of a decrypted paper copy into the empty folder output and writes its
    manifest. A paper copy with the keys of the repositories needs keyring_version, the version
    of hd-archive-keyring on the systems, which the vault keeps until its next package, one
    higher. Returns the names of the files."""
    if paper_repositories(archive):
        if keyring_version is None:
            raise VaultError(f"the paper copy holds the keys of the repositories: give the version of "
                             f"{KEYRING_PACKAGE} on the systems")
        keyring_version = check_keyring_version(keyring_version)
    elif keyring_version is not None:
        raise VaultError(f"the paper copy holds no keys of a repository, so no version of {KEYRING_PACKAGE}")
    os.makedirs(output, exist_ok=True)
    if [name for name in os.listdir(output) if name not in IGNORED]:
        raise VaultError(f"{output} is not empty")
    os.chmod(output, 0o700)
    names = []
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile() or not is_paper_file(member.name):
                raise VaultError(f"the paper copy holds {member.name}, which is not a file of the paper copy")
            content = tar.extractfile(member).read()
            path = os.path.join(output, member.name)
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            hd_ca.write_file(path, content, member.mode & 0o644)
            names.append(member.name)
    if keyring_version is not None:
        hd_ca.write_file(os.path.join(output, REPOSITORY_DIR, KEYRING_VERSION), f"{keyring_version}\n", 0o644)
    write_manifest(output)
    return names

