"""hd-ca init: the issuer of a fresh system ca, from the export of the offline vault (CA-15); and
hd-ca update, which takes the new intermediate of the yearly renewal from a new export.

The package hd-ca installs this as /usr/lib/hd-ca/hd_ca_init.py. The vault itself is never opened
on ca, which is on the network (VLT-2): hd-ca vault export, in the session on the live ISO, writes
what the issuer takes to the plain stick as issuer.age, encrypted with age -p under a passphrase
of this one transfer. On the console of ca, installed fresh from a 2.0 ISO, hd-ca init decrypts
it in memory, with the passphrase typed there, and takes the X.509 root and its CRL, the
intermediates and the online ssh CA keys into the state folder of the issuer, and stores the
issuer's manager_keys. Then it issues the certificates of ca itself, locally: the owner at the
console is the approval, and ca is the one system that certifies itself. It installs the anchors
that a manager pushes to every other system at enrolment, and starts hd-ca.service.

hd-ca update takes the intermediates the issuer does not hold yet and the CRL of the root from the
export of the session of the yearly renewal of the intermediate (CA-3), and reloads hd-ca.service.
"""

import fcntl
import json
import os
import socket
import subprocess

import hd_ca
import hd_ca_service
import hd_ca_vault

# The host name of the system of the issuer (CA-6).
HOST = "ca"
# The anchors and the lists, and the machine key and certificate, as hd-base keeps them on every
# system of the estate.
ANCHORS_DIR = "/etc/hyprdebian/ca"
MACHINE_DIR = "machine"
KEY = "key.pem"
CERTIFICATE = "certificate.pem"
LISTS = [hd_ca.CRL, hd_ca.KRL["host"], hd_ca.KRL["user"]]
HOST_KEY = "/etc/ssh/ssh_host_ed25519_key"
CONFIG_FILE = hd_ca_service.CONFIG_FILE
NETWORK_KEY = "hd-network"
UNIT = "hd-ca.service"
SYSTEMCTL = "/usr/bin/systemctl"


class InitError(Exception):
    pass


def read_manager_keys(path):
    """The manager keys in a file, one public key per line as in a .pub file; empty lines and
    lines that start with # are left out. Raises InitError when there are none or one is not a
    key."""
    ca_request = hd_ca.ca_request_module()
    with open(path) as f:
        keys = [line.strip() for line in f if line.strip() and not line.lstrip().startswith("#")]
    if not keys:
        raise InitError(f"{path} holds no manager key")
    try:
        ca_request.allowed_signers(keys)
    except ca_request.RequestError as error:
        raise InitError(f"{path}: {error}") from None
    return keys


def load_config(path):
    try:
        with open(path, encoding="utf-8") as f:
            config = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        raise InitError(f"cannot read {path}: {error}") from None
    if not isinstance(config, dict):
        raise InitError(f"{path} does not hold a JSON object")
    return config


def store_manager_keys(path, keys):
    """Sets manager_keys of the key hd-ca in the configuration, as hd-config-update does: under a
    lock of its folder, written whole through a rename."""
    directory = os.path.dirname(path)
    os.makedirs(directory, mode=0o755, exist_ok=True)
    lock = os.open(directory, os.O_RDONLY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        config = load_config(path)
        settings = config.get(hd_ca_service.CONFIG_KEY)
        if not isinstance(settings, dict):
            settings = {}
        settings["manager_keys"] = keys
        config[hd_ca_service.CONFIG_KEY] = settings
        hd_ca.write_file(path, json.dumps(config, indent=4, ensure_ascii=False) + "\n", 0o644)
    finally:
        os.close(lock)


def new_key(path):
    """Makes a new EC P-256 key, root 0600, in a folder that only root can read. Returns a
    certificate signing request for it."""
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    os.chmod(os.path.dirname(path), 0o700)
    key = hd_ca.openssl(["genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"])
    hd_ca.write_file(path, key, 0o600)
    return hd_ca.openssl(["req", "-new", "-key", "{key.pem}", "-subj", "/CN=hd-ca init"],
                         files={"key.pem": key})


def systemctl(*arguments):
    result = subprocess.run([SYSTEMCTL] + list(arguments), capture_output=True, text=True)
    if result.returncode != 0:
        raise InitError(f"systemctl {' '.join(arguments)} failed: {result.stderr.strip()}")


def open_export(export):
    """The Export itself, or the one in the file export, which age decrypts with the passphrase
    typed on the terminal."""
    if isinstance(export, hd_ca_vault.Export):
        return export
    if not os.path.isfile(export):
        raise InitError(f"there is no export {export}")
    return hd_ca_vault.read_export(export)


def update(export, issuer=None, reload=True):
    """Takes the CRL of the root and the intermediates the issuer does not hold yet from an
    export of the vault of the same root, and reloads hd-ca.service. Returns the lines of what it
    did."""
    issuer = issuer or hd_ca.Issuer()
    if not os.path.exists(issuer.path(hd_ca.ROOT)):
        raise InitError(f"the issuer in {issuer.state_dir} has no root; set it up with hd-ca init")
    exported = open_export(export)
    if exported.root().pem != issuer.root().pem:
        raise InitError("the export is of another root than the issuer")
    held = {certificate.serial for certificate, _ in issuer.intermediates()}
    issuer.set_root_crl(exported.read(hd_ca_vault.ROOT_CRL))
    number, revoked = issuer.root_crl()
    done = [f"Took the CRL {number} of the root" + (f", which revokes {', '.join(sorted(revoked))}."
                                                    if revoked else ".")]
    for certificate, file_name in exported.intermediates():
        if certificate.serial not in held:
            issuer.add_intermediate(exported.read(file_name + ".pem"), exported.read(file_name + ".key"))
            done.append(f"Took the intermediate {certificate.serial}, valid until "
                        f"{hd_ca_vault.date(certificate.not_after)}.")
    if len(done) == 1:
        done.append("The issuer holds every intermediate of the export already.")
    if reload:
        systemctl("try-reload-or-restart", UNIT)
        done.append(f"Reloaded {UNIT}.")
    return done


class Init:
    """hd-ca init, with the paths it works on, which the tests change."""

    def __init__(self, issuer=None, anchors_dir=ANCHORS_DIR, server_dir=hd_ca_service.SERVER_DIR,
                 host_key=HOST_KEY, config_file=CONFIG_FILE, hostname=None, start=True):
        self.issuer = issuer or hd_ca.Issuer()
        self.anchors_dir = anchors_dir
        self.server_dir = server_dir
        self.host_key = host_key
        self.config_file = config_file
        self.hostname = hostname if hostname is not None else socket.gethostname()
        self.start = start

    def run(self, export, manager_keys_file):
        """Does every step, from the export: a path, decrypted with the passphrase typed on the
        terminal, or an Export. Returns the lines of what it did."""
        # Everything is checked before anything changes, and what needs no passphrase before
        # the export is decrypted.
        if self.hostname.split(".")[0] != HOST:
            raise InitError(f"hd-ca init runs on the system {HOST}, not on {self.hostname}")
        network = load_config(self.config_file).get(NETWORK_KEY)
        configured = network.get("domain") if isinstance(network, dict) else None
        keys = read_manager_keys(manager_keys_file)
        try:
            with open(self.host_key + ".pub") as f:
                host_key = f.read().strip()
        except FileNotFoundError:
            raise InitError(f"there is no host key {self.host_key}.pub") from None
        hd_ca.ssh_public_key(host_key, hd_ca.HOST_KEY_TYPES)
        if os.path.exists(self.issuer.path(hd_ca.LOG)) and len(self.issuer.chain()):
            raise InitError(f"the issuer in {self.issuer.state_dir} has issued certificates "
                            "already; hd-ca init runs once, on a fresh ca")
        exported = open_export(export)
        domain = exported.domain()
        if configured != domain:
            raise InitError(f"the estate domain of this system is {configured or 'not set'}, the "
                            f"root of the export is for {domain}; set it with hd-network-domain")
        name = f"{HOST}.{domain}"

        # The issuer takes the files of the export under the same names: an export never holds
        # root.key or a standby private key.
        self.issuer.setup(exported.read(hd_ca_vault.ROOT), exported.read(hd_ca_vault.ROOT_CRL))
        intermediates = exported.intermediates()
        for _, file_name in intermediates:
            self.issuer.add_intermediate(exported.read(file_name + ".pem"), exported.read(file_name + ".key"))
        for kind in ("host", "user"):
            self.issuer.set_ssh_ca(kind, exported.files[hd_ca_vault.ONLINE_CA[kind]])
        store_manager_keys(self.config_file, keys)
        done = [f"The issuer of {domain} took the root, its CRL, {len(intermediates)} "
                f"intermediates and the online ssh CA keys from the export.",
                f"Stored {len(keys)} manager keys in the key {hd_ca_service.CONFIG_KEY} of "
                f"{self.config_file}."]

        # The certificates of ca, from the console.
        # The folder of the anchors is readable by everyone, as on every other system, whatever
        # the umask of hd-ca (077); only its machine folder is root's alone.
        os.makedirs(self.anchors_dir, exist_ok=True)
        os.chmod(self.anchors_dir, 0o755)
        machine_dir = os.path.join(self.anchors_dir, MACHINE_DIR)
        for label, directory, type_ in (("machine", machine_dir, "machine"),
                                        ("server", self.server_dir, "server")):
            csr = new_key(os.path.join(directory, KEY))
            issued = self.issuer.issue_x509(type_, name, csr, "console", name)
            hd_ca.write_file(os.path.join(directory, CERTIFICATE), issued.certificate, 0o600)
            done.append(f"Issued the {label} certificate {issued.entry['serial']} of {name} to "
                        f"{os.path.join(directory, CERTIFICATE)}.")
        issued = self.issuer.issue_host(name, host_key, "console", name)
        hd_ca.write_file(self.host_key + "-cert.pub", issued.certificate, 0o644)
        done.append(f"Issued the host certificate {issued.entry['serial']} of {name} to "
                    f"{self.host_key}-cert.pub.")

        # The anchors and the lists, as enrolment installs them on every other system.
        written = []
        for anchor, text in exported.anchors().items():
            written.append(os.path.join(self.anchors_dir, anchor))
            hd_ca.write_file(written[-1], text, 0o644)
        for list_name in LISTS:
            with open(self.issuer.path(list_name), "rb") as f:
                path = os.path.join(self.anchors_dir, list_name)
                hd_ca.write_file(path, f.read(), 0o644)
                written.append(path)
        done.append(f"Installed {', '.join(os.path.basename(path) for path in written)} in "
                    f"{self.anchors_dir}.")

        if self.start:
            systemctl("enable", "--quiet", UNIT)
            systemctl("restart", UNIT)
            done.append(f"Started {UNIT}: https://{name}/")
        return done
