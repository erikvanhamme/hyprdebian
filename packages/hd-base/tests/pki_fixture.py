# A small X.509 estate for the tests of hd-agent, hd-dashboard and hd-manager: a root with the
# extensions of the vault, name constraint and all, an intermediate below it, the combined CRL
# file of both, and certificates of the intermediate as the issuer makes them, for a full name,
# with clientAuth for a machine certificate and serverAuth for a server certificate. A test can
# also make what the issuer never makes: a certificate that expired, one for a name outside the
# domain, one with another usage, or one of a root of its own.
#
# The certificates are signed with the helpers of packages/hd-ca/lib in this repository, so they
# have the form of the real ones; the files are written into a folder of the test.

import os
import secrets
import sys
import time

PACKAGES_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.join(PACKAGES_DIR, 'hd-ca', 'lib'))
import hd_ca  # noqa: E402
import hd_ca_vault  # noqa: E402

DOMAIN = "hdtest.internal"
# The extended key usage of each type of certificate, as the issuer sets it.
USAGES = {"machine": "clientAuth", "server": "serverAuth"}
YEAR = 365 * 24 * 3600


def new_key():
    """An EC P-256 key in PEM, as hd-cert-renew makes them."""
    return hd_ca.openssl(["genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"])


def public_key(key):
    return hd_ca.openssl(["pkey", "-pubout"], input=key.encode())


def new_serial():
    return hd_ca.serial_hex(secrets.randbits(120) | 1)


class Issued:
    """A key and its certificate, followed by the intermediate, and the serial of the
    certificate in the form of the issuance log."""

    def __init__(self, key, chain, serial):
        self.key = key
        self.chain = chain
        self.serial = serial

    def write(self, folder):
        """Writes key.pem and certificate.pem into the folder, as enrolment does. Returns their
        paths."""
        os.makedirs(folder, mode=0o700, exist_ok=True)
        paths = []
        for name, data in (("key.pem", self.key), ("certificate.pem", self.chain)):
            path = os.path.join(folder, name)
            with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
                f.write(data)
            paths.append(path)
        return paths


class Pki:
    """The root, the intermediate and the CRL file of a test estate, written into directory as
    estate-root.pem and crl.pem, the names of /etc/hyprdebian/ca."""

    def __init__(self, directory, domain=DOMAIN):
        self.directory = directory
        self.domain = domain
        os.makedirs(directory, exist_ok=True)
        now = int(time.time())
        self.root_key = new_key()
        extensions = [line.format(domain=domain) for line in hd_ca_vault.ROOT_EXTENSIONS]
        self.root = hd_ca.openssl(
            ["x509", "-new", "-subj", f"/CN=Test root {domain}", "-key", "{root.key}",
             "-set_serial", "0x" + new_serial(), "-not_before", hd_ca.generalized_time(now - 3600),
             "-not_after", hd_ca.generalized_time(now + 20 * YEAR), "-extfile", "{ext.cnf}",
             "-extensions", "ext"],
            files={"root.key": self.root_key, "ext.cnf": "[ext]\n" + "\n".join(extensions) + "\n"})
        self.intermediate_key = new_key()
        self.intermediate = hd_ca.sign_certificate(
            self.root, self.root_key, f"Test intermediate {domain}", public_key(self.intermediate_key),
            new_serial(), now - 3600, now + 2 * YEAR, hd_ca_vault.INTERMEDIATE_EXTENSIONS)
        self.revoked = []
        self.crl_number = 0
        with open(self.root_file(), "w") as f:
            f.write(self.root)
        self.publish()

    def root_file(self):
        return os.path.join(self.directory, "estate-root.pem")

    def crl_file(self):
        return os.path.join(self.directory, "crl.pem")

    def issue(self, name, type_="machine", usage=None, not_before=None, not_after=None):
        """A certificate of the intermediate for the full name, of the type machine or server,
        valid for 12 weeks from an hour ago unless not_before and not_after say otherwise."""
        now = int(time.time())
        not_before = now - 3600 if not_before is None else not_before
        not_after = now + 12 * 7 * 24 * 3600 if not_after is None else not_after
        key = new_key()
        serial = new_serial()
        pem = hd_ca.sign_certificate(self.intermediate, self.intermediate_key, name, public_key(key),
                                     serial, not_before, not_after, [
                                         "basicConstraints = critical,CA:FALSE",
                                         "keyUsage = critical,digitalSignature",
                                         f"extendedKeyUsage = {usage or USAGES[type_]}",
                                         f"subjectAltName = DNS:{name}",
                                         "subjectKeyIdentifier = hash",
                                         "authorityKeyIdentifier = keyid:always"])
        return Issued(key, pem + self.intermediate, serial)

    def revoke(self, serial):
        """Revokes a certificate of the intermediate by its serial, in a new CRL file."""
        self.revoked.append((serial, int(time.time())))
        self.publish()

    def publish(self):
        """Writes the CRL file: the CRL of the root and that of the intermediate, with a new CRL
        Number."""
        self.crl_number += 1
        now = int(time.time())
        crl = (hd_ca.sign_crl(self.root, self.root_key, self.crl_number, [], now - 60)
               + hd_ca.sign_crl(self.intermediate, self.intermediate_key, self.crl_number, self.revoked,
                                now - 60))
        with open(self.crl_file(), "w") as f:
            f.write(crl)

    def anchors(self, folder, machine=None):
        """A folder of anchors as enrolment installs it: the estate root, the CRL file, and the
        machine key and certificate when machine, an Issued, is given."""
        os.makedirs(folder, exist_ok=True)
        for source in (self.root_file(), self.crl_file()):
            with open(source) as f, open(os.path.join(folder, os.path.basename(source)), "w") as out:
                out.write(f.read())
        if machine is not None:
            machine.write(os.path.join(folder, "machine"))
        return folder


def self_signed(name, directory):
    """A key and a self-signed certificate for the full name, of no estate. Returns the paths of
    the key and the certificate."""
    key = new_key()
    now = int(time.time())
    pem = hd_ca.openssl(
        ["x509", "-new", "-subj", f"/CN={name}", "-key", "{key.pem}", "-set_serial", "0x" + new_serial(),
         "-not_before", hd_ca.generalized_time(now - 3600), "-not_after", hd_ca.generalized_time(now + YEAR),
         "-extfile", "{ext.cnf}", "-extensions", "ext"],
        files={"key.pem": key, "ext.cnf": f"[ext]\nsubjectAltName = DNS:{name}\n"
                                          "extendedKeyUsage = serverAuth,clientAuth\n"})
    return Issued(key, pem, None).write(directory)
