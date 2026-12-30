"""The session requests to the issuer of the Estate CA: their format, and the check of their
signature by a FIDO2 key of the owner.

The package hd-base installs this as /usr/lib/python3/dist-packages/hyprdebian/session_request.py,
since 2.43. A session request asks the issuer for a session certificate, a login certificate of 2
minutes for a key the desktop made in memory (ADR 0016). The desktop sends it through
hd-ssh-renew, over mTLS with its machine certificate; the issuer of hd-ca checks it:

    import sys
    sys.dont_write_bytecode = True
    from hyprdebian import session_request

A request carries the Key ID of the FIDO2 key that signed it, <user>@<key name> as in its login
certificate, the session public key, an ssh-ed25519 key as one line of a .pub file, and the time
it was signed, a Unix timestamp:

    {
        "request": {"key_id": "rsq@fido-a", "public_key": "ssh-ed25519 AAAA...",
                    "time": 1795000000},
        "signature": "-----BEGIN SSH SIGNATURE-----\\n...\\n-----END SSH SIGNATURE-----\\n"
    }

The signature is made by ssh-keygen -Y sign with the FIDO2 key, one touch, in the namespace
hd-session@<domain>, over the canonical JSON of the request: no other namespace of the estate,
hd-ca, hd-job, nor that of another estate, makes a signature that is taken here. A signature of
a FIDO2 key holds, besides the signature itself, the flags of the authenticator, of which
FLAG_USER_PRESENCE says the key was touched, and its signature counter. ssh-keygen -Y verify
checks the signature, flags and counter included, but neither says them nor refuses a signature
without the flag: parse_signature reads them from the signature.
"""

import base64
import collections
import json
import os
import re
import subprocess
import tempfile
import time

from hyprdebian import job

SSH_KEYGEN = job.SSH_KEYGEN
# The namespace of the signatures is NAMESPACE and the estate domain.
NAMESPACE = "hd-session"
# The principal of the FIDO2 key in the allowed-signers file of the check.
PRINCIPAL = "hd-session"
# How far, in seconds, the time of a request may be off the clock of the issuer.
CLOCK_LIMIT = 60
# The fields of a request, with their types.
FIELDS = {"key_id": str, "public_key": str, "time": int}
# The type of the session key, and that of the FIDO2 key that signs.
SESSION_KEY_TYPE = "ssh-ed25519"
FIDO_KEY_TYPE = "sk-ssh-ed25519@openssh.com"
# The longest value of a field, in characters.
MAX_FIELD = 1024
# The flags of a signature of a FIDO2 key: the key was touched, and the user was verified.
FLAG_USER_PRESENCE = 0x01
FLAG_USER_VERIFIED = 0x04
# The hash algorithms of an SSHSIG signature.
HASH_ALGORITHMS = ["sha256", "sha512"]
# What ssh-keygen -Y verify prints for a good signature: the fingerprint of the key that made it.
GOOD_SIGNATURE = re.compile(r"^Good \"[^\"]*\" signature for .* key (SHA256:[A-Za-z0-9+/]{43})$",
                            re.M)

# What parse_signature reads from a signature: the public key that made it, one line of a .pub
# file, its type, the namespace, the hash algorithm, and for a FIDO2 key the flags and the
# counter, None for another key.
Signature = collections.namedtuple("Signature", "public_key key_type namespace hash_algorithm flags counter")


class RequestError(Exception):
    """A request or a signed request that is malformed, or a signature that cannot be read."""


class SignatureError(RequestError):
    """A signature that does not verify over the request with the key, in the namespace."""


def namespace(domain):
    """The namespace of the signatures of the estate with the domain: hd-session@<domain>."""
    return f"{NAMESPACE}@{domain}"


def check(request):
    """Checks the fields of a request. Raises RequestError when one is missing, unknown or
    wrong; the Key ID and the keys are the issuer's to check."""
    if not isinstance(request, dict):
        raise RequestError("the request is not a JSON object")
    missing = [field for field in FIELDS if field not in request]
    if missing:
        raise RequestError(f"the request has no {', '.join(missing)}")
    unknown = sorted(field for field in request if field not in FIELDS)
    if unknown:
        raise RequestError(f"the request has the unknown fields {', '.join(unknown)}")
    if not job.is_integer(request["time"]) or request["time"] < 1:
        raise RequestError("the time is not a positive integer")
    for field in ("key_id", "public_key"):
        value = request[field]
        if not isinstance(value, str) or not value or len(value) > MAX_FIELD:
            raise RequestError(f"{field} is not text of 1 to {MAX_FIELD} characters")
    if request["public_key"].split(" ", 1)[0] != SESSION_KEY_TYPE:
        raise RequestError(f"the session public key is not an {SESSION_KEY_TYPE} key")


def new(key_id, public_key, now=None):
    """A new request for the Key ID of the FIDO2 key and the session public key, one line of a
    .pub file whose comment is dropped, at the time now (the clock by default). Raises
    RequestError when it is malformed."""
    if not isinstance(public_key, str):
        raise RequestError("the session public key is not text")
    request = {"key_id": key_id, "public_key": " ".join(public_key.split()[:2]),
               "time": int(time.time() if now is None else now)}
    check(request)
    return request


def canonical(request):
    """The canonical JSON of a request, which is signed: sorted keys, no spaces, ASCII only."""
    return json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def split_signed(signed):
    """The request and the signature of a signed request, {"request": ..., "signature": ...}.
    Raises RequestError when it is malformed."""
    if not isinstance(signed, dict) or sorted(signed) != ["request", "signature"]:
        raise RequestError("the signed request is not a JSON object with request and signature")
    check(signed["request"])
    signature = signed["signature"]
    if not isinstance(signature, str) or not job.SIGNATURE.match(signature):
        raise RequestError("the signature is not an SSH SIGNATURE in PEM")
    return signed["request"], signature


class Reader:
    """Reads the SSH wire format of a blob: strings, 32-bit numbers and bytes."""

    def __init__(self, blob):
        self.blob = blob
        self.offset = 0

    def take(self, count):
        if self.offset + count > len(self.blob):
            raise RequestError("the signature is cut off")
        data = self.blob[self.offset:self.offset + count]
        self.offset += count
        return data

    def uint32(self):
        return int.from_bytes(self.take(4), "big")

    def string(self):
        return self.take(self.uint32())

    def text(self):
        """A name: printable ASCII only, as it may go into an error and the journal."""
        data = self.string()
        if not data or not all(0x20 < byte < 0x7f for byte in data):
            raise RequestError("the signature has a name that is empty or not printable ASCII")
        return data.decode("ascii")

    def end(self):
        if self.offset != len(self.blob):
            raise RequestError("the signature has data after its end")


def parse_signature(armored):
    """Reads an SSHSIG signature in PEM, as ssh-keygen -Y sign writes it, without checking it.
    Returns a Signature. Raises RequestError when it is malformed."""
    if not isinstance(armored, str) or not job.SIGNATURE.match(armored):
        raise RequestError("the signature is not an SSH SIGNATURE in PEM")
    try:
        blob = base64.b64decode("".join(armored.strip().splitlines()[1:-1]), validate=True)
    except ValueError:
        raise RequestError("the signature is not valid base64") from None
    reader = Reader(blob)
    if reader.take(6) != b"SSHSIG" or reader.uint32() != 1:
        raise RequestError("the signature is not an SSHSIG signature of version 1")
    key_blob = reader.string()
    signed_namespace = reader.text()
    reader.string()
    hash_algorithm = reader.text()
    signature = Reader(reader.string())
    reader.end()
    key_type = Reader(key_blob).text()
    if signature.text() != key_type:
        raise RequestError("the signature is of another type than its key")
    signature.string()
    flags = counter = None
    if key_type == FIDO_KEY_TYPE:
        flags = signature.take(1)[0]
        counter = signature.uint32()
    signature.end()
    public_key = f"{key_type} {base64.b64encode(key_blob).decode()}"
    return Signature(public_key, key_type, signed_namespace, hash_algorithm, flags, counter)


def verify(request, signature, public_key, domain):
    """Checks that the signature, in PEM, was made with the key public_key, one line of a .pub
    file, in the namespace of the domain, over the canonical JSON of the request. Returns the
    fingerprint of the key. Raises SignatureError when it does not verify."""
    signers = f'{PRINCIPAL} namespaces="{namespace(domain)}" {" ".join(public_key.split()[:2])}\n'
    with tempfile.TemporaryDirectory(prefix="hd-session-request-") as directory:
        signers_file = os.path.join(directory, "allowed_signers")
        with open(signers_file, "w") as f:
            f.write(signers)
        signature_file = os.path.join(directory, "request.json.sig")
        with open(signature_file, "w") as f:
            f.write(signature)
        result = subprocess.run([SSH_KEYGEN, "-Y", "verify", "-f", signers_file, "-I", PRINCIPAL,
                                 "-n", namespace(domain), "-s", signature_file],
                                input=canonical(request), capture_output=True)
    good = GOOD_SIGNATURE.search(result.stdout.decode(errors="replace"))
    if result.returncode != 0 or not good:
        raise SignatureError("the signature does not verify over the request")
    return good.group(1)


def off_the_clock(request, now):
    """True when the time of a request is more than CLOCK_LIMIT seconds off now, a Unix
    timestamp of the clock that checks it."""
    return abs(request["time"] - now) > CLOCK_LIMIT
