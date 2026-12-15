"""The requests of the managers to the issuer of the Estate CA: their format, and their signatures
by the manager keys.

The package hd-base installs this as /usr/lib/python3/dist-packages/hyprdebian/ca_request.py,
since 2.2. hd-manager signs the requests, the issuer of hd-ca checks them:

    import sys
    sys.dont_write_bytecode = True
    from hyprdebian import ca_request

A request asks the issuer for something only a manager may ask (CA-9): an enrolment, a FIDO2 key,
a cut-off or the revocation of a key. It carries its kind, the time it was signed (a Unix
timestamp), a random nonce of 32 hex digits, and the fields of its kind:

    {
        "request": {"kind": "cut-off", "time": 1795000000,
                    "nonce": "5f0c6a2e9b7d41c3a8e2f6b0d4c19a77", "name": "client.example.net"},
        "signature": "-----BEGIN SSH SIGNATURE-----\\n...\\n-----END SSH SIGNATURE-----\\n"
    }

The signature is made by ssh-keygen -Y sign in the namespace hd-ca over the canonical JSON of the
request, and checked by ssh-keygen -Y verify against the manager_keys of the issuer. The namespace
is not that of the jobs, hd-job, so a signed job is never a request and a request never a job. The
issuer refuses a request more than CLOCK_LIMIT seconds off its clock, or whose nonce it has seen.

The kinds and their fields:

    enrol       name      the full name of the system
                roles     its roles, from ROLES
                replace   true to cut off the certificates the name holds first (ENR-9)
                machine   a certificate signing request in PEM for its machine key, or null
                server    one for its server key, or null; only with a role of SERVER_ROLES
                host      its Ed25519 ssh host key, one line of a .pub file, or null
                upload    the upload key of hd-buildserver, or null; only with the role
                          buildserver
    enrol-key   key_id    the Key ID of a FIDO2 key of the owner, <user>@<key name>
                public_key  its public key, one line of a .pub file
    cut-off     name      the full name of the system
    revoke-key  key_id    the Key ID of a FIDO2 key of the owner
"""

import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import tempfile
import time

from hyprdebian import job

SSH_KEYGEN = job.SSH_KEYGEN
# The namespace of the signatures, so a signature made for something else is no request.
NAMESPACE = "hd-ca"
# The principal every manager key gets in the allowed-signers file.
PRINCIPAL = "hd-manager"
# How far, in seconds, the time of a request may be off the clock of the issuer.
CLOCK_LIMIT = 300
# The roles of a system, and those that serve HTTPS with a server certificate of their own.
ROLES = ["ca", "dash", "repo", "repo-dev", "buildserver"]
SERVER_ROLES = ["ca", "dash", "repo", "repo-dev"]
# The fields of each kind, with the types of their values; None stands for null.
KINDS = {
    "enrol": {"name": (str,), "roles": (list,), "replace": (bool,), "machine": (str, None),
              "server": (str, None), "host": (str, None), "upload": (str, None)},
    "enrol-key": {"key_id": (str,), "public_key": (str,)},
    "cut-off": {"name": (str,)},
    "revoke-key": {"key_id": (str,)},
}
COMMON = ["kind", "time", "nonce"]
NONCE = re.compile(r"^[0-9a-f]{32}$")
# The longest value of a field, in characters: a certificate signing request in PEM is about 600.
MAX_FIELD = 8192
# What ssh-keygen -Y verify prints for a good signature: the fingerprint of the key that made it.
GOOD_SIGNATURE = re.compile(r"^Good \"[^\"]*\" signature for .* key (SHA256:[A-Za-z0-9+/]{43})$",
                            re.M)


class RequestError(Exception):
    """A request, a signed request or a manager key that is malformed, or a signing that
    failed."""


class SignatureError(RequestError):
    """A signed request whose signature does not verify against any of the manager keys."""


def check(request):
    """Checks the fields of a request. Raises RequestError when one is missing, unknown or
    wrong."""
    if not isinstance(request, dict):
        raise RequestError("the request is not a JSON object")
    kind = request.get("kind")
    if kind not in KINDS:
        raise RequestError(f"the kind is not one of {', '.join(KINDS)}")
    fields = KINDS[kind]
    missing = [field for field in COMMON + list(fields) if field not in request]
    if missing:
        raise RequestError(f"the request has no {', '.join(missing)}")
    unknown = sorted(field for field in request if field not in COMMON and field not in fields)
    if unknown:
        raise RequestError(f"the request has the unknown fields {', '.join(unknown)}")
    if not job.is_integer(request["time"]) or request["time"] < 1:
        raise RequestError("the time is not a positive integer")
    if not isinstance(request["nonce"], str) or not NONCE.match(request["nonce"]):
        raise RequestError("the nonce is not 32 lower-case hex digits")
    for field, types in fields.items():
        value = request[field]
        if value is None:
            if None not in types:
                raise RequestError(f"{field} is null")
        elif not isinstance(value, tuple(t for t in types if t is not None)):
            raise RequestError(f"{field} is not a {types[0].__name__}")
        elif isinstance(value, str) and (not value or len(value) > MAX_FIELD):
            raise RequestError(f"{field} is empty or longer than {MAX_FIELD} characters")
    if kind == "enrol":
        roles = request["roles"]
        if not all(isinstance(role, str) and role in ROLES for role in roles) \
                or len(set(roles)) != len(roles):
            raise RequestError(f"the roles are not a list of {', '.join(ROLES)}, each once")
        if request["server"] is not None and not set(roles) & set(SERVER_ROLES):
            raise RequestError(f"a server key needs one of the roles {', '.join(SERVER_ROLES)}")
        if request["upload"] is not None and "buildserver" not in roles:
            raise RequestError("an upload key needs the role buildserver")
        if all(request[field] is None for field in ("machine", "server", "host", "upload")):
            raise RequestError("the enrolment has no key")


def new(kind, fields, now=None):
    """A new request of a kind with its fields, the time now (the clock by default) and a new
    random nonce. Raises RequestError when it is malformed."""
    request = dict(fields)
    request.update({"kind": kind, "time": int(time.time() if now is None else now),
                    "nonce": secrets.token_hex(16)})
    check(request)
    return request


def canonical(request):
    """The canonical JSON of a request, which is signed: sorted keys, no spaces, ASCII only."""
    return json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def sign(request, key):
    """Signs a request with the private key in the file key, which asks for its passphrase or a
    touch on the terminal. Returns the signed request. Raises RequestError when the request is
    malformed or the signing fails."""
    check(request)
    with tempfile.TemporaryDirectory(prefix="hd-ca-request-") as directory:
        # A file to sign, not stdin, so the passphrase is still read from the terminal.
        data = os.path.join(directory, "request.json")
        with open(data, "wb") as f:
            f.write(canonical(request))
        result = subprocess.run([SSH_KEYGEN, "-Y", "sign", "-n", NAMESPACE, "-f", key, data],
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if result.returncode != 0:
            raise RequestError(f"signing with {key} failed: {result.stderr.strip()}")
        with open(data + ".sig") as f:
            return {"request": request, "signature": f.read()}


def key_fingerprint(public_key):
    """The fingerprint of an ssh public key, one line of a .pub file, as ssh-keygen -l prints it:
    SHA256: and the base64 of the SHA-256 of its blob, without padding."""
    try:
        blob = base64.b64decode(public_key.split()[1], validate=True)
    except (IndexError, ValueError):
        raise RequestError("the public key has no valid base64") from None
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")


def allowed_signers(manager_keys):
    """The allowed-signers file of ssh-keygen for the manager keys: each with the principal
    PRINCIPAL, for the namespace NAMESPACE only. Raises RequestError when a key is malformed."""
    if not isinstance(manager_keys, list):
        raise RequestError("manager_keys is not a list")
    lines = []
    for key in manager_keys:
        if not isinstance(key, str) or not job.PUBLIC_KEY.match(key):
            raise RequestError(f"manager_keys has {json.dumps(key)}, which is not a public key")
        key_fingerprint(key)
        lines.append(f'{PRINCIPAL} namespaces="{NAMESPACE}" {key}\n')
    return "".join(lines)


def verify(signed, manager_keys):
    """Checks a signed request, {"request": ..., "signature": ...}, against the list of public
    keys manager_keys. Returns the request and the fingerprint of the manager key that signed
    it. Raises SignatureError when its signature does not verify against any of the keys, also
    one made in another namespace, and RequestError when the signed request or a key is
    malformed. The time and the nonce are the issuer's to check."""
    if not isinstance(signed, dict) or sorted(signed) != ["request", "signature"]:
        raise RequestError("the signed request is not a JSON object with request and signature")
    request = signed["request"]
    check(request)
    signature = signed["signature"]
    if not isinstance(signature, str) or not job.SIGNATURE.match(signature):
        raise SignatureError("the signature is malformed")
    signers = allowed_signers(manager_keys)
    if not manager_keys:
        raise SignatureError("there are no manager keys")
    fingerprints = {key_fingerprint(key) for key in manager_keys}
    with tempfile.TemporaryDirectory(prefix="hd-ca-request-") as directory:
        signers_file = os.path.join(directory, "allowed_signers")
        with open(signers_file, "w") as f:
            f.write(signers)
        signature_file = os.path.join(directory, "request.json.sig")
        with open(signature_file, "w") as f:
            f.write(signature)
        result = subprocess.run([SSH_KEYGEN, "-Y", "verify", "-f", signers_file, "-I", PRINCIPAL,
                                 "-n", NAMESPACE, "-s", signature_file],
                                input=canonical(request), capture_output=True)
    good = GOOD_SIGNATURE.search(result.stdout.decode(errors="replace"))
    if result.returncode != 0 or not good or good.group(1) not in fingerprints:
        raise SignatureError("the signature does not verify against any of the manager keys")
    return request, good.group(1)


def off_the_clock(request, now):
    """True when the time of a request is more than CLOCK_LIMIT seconds off now, a Unix
    timestamp of the clock that checks it."""
    return abs(request["time"] - now) > CLOCK_LIMIT
