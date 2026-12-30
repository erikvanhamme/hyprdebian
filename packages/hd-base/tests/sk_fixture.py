# A FIDO2 key for the tests, without hardware: an sk-ssh-ed25519@openssh.com key whose Ed25519 key
# is made with openssl, and SSHSIG signatures made with it as ssh-keygen -Y sign makes them with a
# FIDO2 key, with the flags and the counter the test chooses. ssh-keygen -Y verify takes them as
# it takes those of a real key. A test can also sign what ssh-keygen never signs: in another
# namespace, without the flag of a touch, or with a counter that went back.

import base64
import hashlib
import os
import struct
import subprocess
import tempfile

KEY_TYPE = b"sk-ssh-ed25519@openssh.com"
APPLICATION = b"ssh:"
FLAG_USER_PRESENCE = 0x01


def ssh_string(data):
    return struct.pack(">I", len(data)) + data


def openssl(arguments, input=None):
    return subprocess.run(["openssl"] + arguments, input=input, capture_output=True,
                          check=True).stdout


class FakeSecurityKey:
    """A FIDO2 key: public_key, one line of a .pub file, and sign, which makes a signature with
    the counter that goes up by one for each, as on a real key."""

    def __init__(self, comment="fake-fido"):
        self.private = openssl(["genpkey", "-algorithm", "ED25519"])
        der = openssl(["pkey", "-pubout", "-outform", "DER"], input=self.private)
        self.blob = ssh_string(KEY_TYPE) + ssh_string(der[-32:]) + ssh_string(APPLICATION)
        self.public_key = f"{KEY_TYPE.decode()} {base64.b64encode(self.blob).decode()} {comment}"
        self.counter = 0

    def sign(self, message, namespace, flags=FLAG_USER_PRESENCE, counter=None,
             hash_algorithm="sha512"):
        """An SSHSIG signature in PEM of the message, bytes, in the namespace. counter is the
        next of the key when None."""
        if counter is None:
            self.counter += 1
            counter = self.counter
        digest = hashlib.new(hash_algorithm, message).digest()
        signed = (b"SSHSIG" + ssh_string(namespace.encode()) + ssh_string(b"")
                  + ssh_string(hash_algorithm.encode()) + ssh_string(digest))
        data = (hashlib.sha256(APPLICATION).digest() + bytes([flags]) + struct.pack(">I", counter)
                + hashlib.sha256(signed).digest())
        with tempfile.TemporaryDirectory(prefix="sk-fixture-") as directory:
            key_file = os.path.join(directory, "key.pem")
            with open(os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                f.write(self.private)
            data_file = os.path.join(directory, "data")
            with open(data_file, "wb") as f:
                f.write(data)
            signature = openssl(["pkeyutl", "-sign", "-inkey", key_file, "-rawin", "-in", data_file])
        signature_blob = (ssh_string(KEY_TYPE) + ssh_string(signature) + bytes([flags])
                          + struct.pack(">I", counter))
        blob = (b"SSHSIG" + struct.pack(">I", 1) + ssh_string(self.blob) + ssh_string(namespace.encode())
                + ssh_string(b"") + ssh_string(hash_algorithm.encode()) + ssh_string(signature_blob))
        text = base64.b64encode(blob).decode()
        lines = [text[i:i + 70] for i in range(0, len(text), 70)]
        return "-----BEGIN SSH SIGNATURE-----\n" + "\n".join(lines) + "\n-----END SSH SIGNATURE-----\n"
