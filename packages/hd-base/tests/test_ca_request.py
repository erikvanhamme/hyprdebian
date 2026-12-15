# Tests for hyprdebian.ca_request: the fields of each kind of request to the issuer, its canonical
# JSON, and the signatures made with test keys in a temporary directory, which verify only against a
# list with the key that made them, for the request as it was signed, in the namespace hd-ca; a
# signed job, in the namespace hd-job, is no request.

import copy
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lib'))
from hyprdebian import ca_request, job  # noqa: E402

NOW = 1795000000
NONCE = "5f0c6a2e9b7d41c3a8e2f6b0d4c19a77"
ENROL = {"kind": "enrol", "time": NOW, "nonce": NONCE, "name": "client.hdtest.internal",
         "roles": [], "replace": False, "machine": "-----BEGIN CERTIFICATE REQUEST-----\n...",
         "server": None, "host": "ssh-ed25519 AAAA", "upload": None}
REQUESTS = [
    ENROL,
    {"kind": "enrol-key", "time": NOW, "nonce": NONCE, "key_id": "rsq@fido-a",
     "public_key": "sk-ssh-ed25519@openssh.com AAAA"},
    {"kind": "cut-off", "time": NOW, "nonce": NONCE, "name": "client.hdtest.internal"},
    {"kind": "revoke-key", "time": NOW, "nonce": NONCE, "key_id": "rsq@fido-a"},
]
CUT_OFF = REQUESTS[2]


def make_key(directory, name):
    """Makes an Ed25519 key without a passphrase. Returns the path of the private key and the
    public key."""
    path = os.path.join(directory, name)
    subprocess.run([ca_request.SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", path],
                   check=True)
    with open(path + ".pub") as f:
        return path, f.read().strip()


class TestCheck(unittest.TestCase):

    def changed(self, request=ENROL, **fields):
        changed = dict(request)
        changed.update(fields)
        return changed

    def test_valid(self):
        for request in REQUESTS:
            with self.subTest(kind=request["kind"]):
                ca_request.check(request)

    def test_missing_field(self):
        for request in REQUESTS:
            for field in request:
                incomplete = dict(request)
                del incomplete[field]
                with self.subTest(kind=request["kind"], field=field), \
                        self.assertRaises(ca_request.RequestError):
                    ca_request.check(incomplete)

    def test_unknown_field(self):
        for request in REQUESTS:
            with self.subTest(kind=request["kind"]), self.assertRaises(ca_request.RequestError):
                ca_request.check(self.changed(request, comment="x"))
        # A field of another kind is unknown too.
        with self.assertRaises(ca_request.RequestError):
            ca_request.check(self.changed(CUT_OFF, key_id="rsq@fido-a"))

    def test_kind(self):
        for kind in ["upgrade", "enrol-host", "", None]:
            with self.subTest(kind=kind), self.assertRaises(ca_request.RequestError):
                ca_request.check(self.changed(CUT_OFF, kind=kind))

    def test_not_an_object(self):
        with self.assertRaises(ca_request.RequestError):
            ca_request.check([CUT_OFF])

    def test_time(self):
        for value in [0, -1, "1795000000", 1795000000.5, True, None]:
            with self.subTest(time=value), self.assertRaises(ca_request.RequestError):
                ca_request.check(self.changed(CUT_OFF, time=value))

    def test_nonce(self):
        for nonce in ["", NONCE[:-1], NONCE + "0", NONCE.upper(), "g" * 32, 7, None]:
            with self.subTest(nonce=nonce), self.assertRaises(ca_request.RequestError):
                ca_request.check(self.changed(CUT_OFF, nonce=nonce))

    def test_types_of_fields(self):
        for fields in [{"name": None}, {"name": ""}, {"name": 7}, {"roles": "repo"},
                       {"replace": 1}, {"replace": None}, {"host": 7}, {"machine": "x" * 8193}]:
            with self.subTest(fields=fields), self.assertRaises(ca_request.RequestError):
                ca_request.check(self.changed(**fields))

    def test_roles(self):
        for roles in [["web"], ["repo", "repo"], [None], ["Repo"]]:
            with self.subTest(roles=roles), self.assertRaises(ca_request.RequestError):
                ca_request.check(self.changed(roles=roles))
        ca_request.check(self.changed(roles=list(ca_request.ROLES)))

    def test_server_needs_a_server_role(self):
        with self.assertRaises(ca_request.RequestError):
            ca_request.check(self.changed(server="csr", roles=["buildserver"]))
        for role in ca_request.SERVER_ROLES:
            with self.subTest(role=role):
                ca_request.check(self.changed(server="csr", roles=[role]))

    def test_upload_needs_the_role_buildserver(self):
        with self.assertRaises(ca_request.RequestError):
            ca_request.check(self.changed(upload="ssh-ed25519 AAAA", roles=["repo"]))
        ca_request.check(self.changed(upload="ssh-ed25519 AAAA", roles=["buildserver"]))

    def test_enrolment_without_keys(self):
        with self.assertRaises(ca_request.RequestError):
            ca_request.check(self.changed(machine=None, host=None))
        # An enrolment of a role added later has only the key of that role.
        ca_request.check(self.changed(machine=None, host=None, server="csr", roles=["dash"]))

    def test_new(self):
        request = ca_request.new("cut-off", {"name": "client.hdtest.internal"}, now=NOW)
        self.assertEqual(request["time"], NOW)
        self.assertRegex(request["nonce"], r"^[0-9a-f]{32}$")
        self.assertNotEqual(ca_request.new("cut-off", {"name": "x"})["nonce"],
                            ca_request.new("cut-off", {"name": "x"})["nonce"])
        with self.assertRaises(ca_request.RequestError):
            ca_request.new("cut-off", {}, now=NOW)

    def test_off_the_clock(self):
        self.assertFalse(ca_request.off_the_clock(CUT_OFF, NOW + 300))
        self.assertFalse(ca_request.off_the_clock(CUT_OFF, NOW - 300))
        self.assertTrue(ca_request.off_the_clock(CUT_OFF, NOW + 301))
        self.assertTrue(ca_request.off_the_clock(CUT_OFF, NOW - 301))


class TestCanonical(unittest.TestCase):

    def test_sorted_without_spaces(self):
        self.assertEqual(ca_request.canonical(CUT_OFF),
                         b'{"kind":"cut-off","name":"client.hdtest.internal",'
                         b'"nonce":"5f0c6a2e9b7d41c3a8e2f6b0d4c19a77","time":1795000000}')

    def test_ascii_only(self):
        self.assertEqual(ca_request.canonical({"name": "é"}), b'{"name":"\\u00e9"}')


class TestSignatures(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.key, cls.public_key = make_key(cls.directory.name, "manager")
        cls.other_key, cls.other_public_key = make_key(cls.directory.name, "other")
        cls.fingerprint = ca_request.key_fingerprint(cls.public_key)
        cls.signed = ca_request.sign(dict(CUT_OFF), cls.key)

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def test_fingerprint_as_ssh_keygen_prints_it(self):
        result = subprocess.run([ca_request.SSH_KEYGEN, "-l", "-f", self.key + ".pub"],
                                capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.split()[1], self.fingerprint)

    def test_verifies_with_its_key(self):
        self.assertEqual(ca_request.verify(self.signed, [self.public_key]),
                         (CUT_OFF, self.fingerprint))

    def test_names_the_key_among_others(self):
        self.assertEqual(ca_request.verify(self.signed, [self.other_public_key, self.public_key]),
                         (CUT_OFF, self.fingerprint))
        signed = ca_request.sign(dict(CUT_OFF), self.other_key)
        self.assertEqual(ca_request.verify(signed, [self.other_public_key, self.public_key])[1],
                         ca_request.key_fingerprint(self.other_public_key))

    def test_refused_without_its_key(self):
        with self.assertRaises(ca_request.SignatureError):
            ca_request.verify(self.signed, [self.other_public_key])

    def test_refused_without_keys(self):
        with self.assertRaises(ca_request.SignatureError):
            ca_request.verify(self.signed, [])

    def test_refused_with_changed_field(self):
        for field, value in [("time", NOW + 1), ("nonce", "0" * 32), ("name", "beast.hdtest.internal")]:
            changed = copy.deepcopy(self.signed)
            changed["request"][field] = value
            with self.subTest(field=field), self.assertRaises(ca_request.SignatureError):
                ca_request.verify(changed, [self.public_key])

    def test_signed_job_is_no_request(self):
        # The same bytes, signed in the namespace of the jobs.
        data = os.path.join(self.directory.name, "job-namespace.json")
        with open(data, "wb") as f:
            f.write(ca_request.canonical(CUT_OFF))
        subprocess.run([ca_request.SSH_KEYGEN, "-q", "-Y", "sign", "-n", job.NAMESPACE, "-f", self.key,
                        data], check=True, stderr=subprocess.DEVNULL)
        with open(data + ".sig") as f:
            signed = {"request": dict(CUT_OFF), "signature": f.read()}
        with self.assertRaises(ca_request.SignatureError):
            ca_request.verify(signed, [self.public_key])

    def test_request_is_no_job(self):
        signed_job = job.sign({"sequence": 412, "host": "beast", "command": "upgrade",
                               "not_before": NOW, "expires": NOW + 3600}, self.key)
        as_job = {"job": signed_job["job"], "signature": self.signed["signature"]}
        with self.assertRaises(job.SignatureError):
            job.verify(as_job, [self.public_key])

    def test_malformed_signed_request(self):
        for signed in [None, {"request": CUT_OFF}, {"signature": self.signed["signature"]},
                       dict(self.signed, comment=""), {"job": CUT_OFF, "signature": self.signed["signature"]}]:
            with self.subTest(signed=signed), self.assertRaises(ca_request.RequestError):
                ca_request.verify(signed, [self.public_key])

    def test_malformed_signature(self):
        for signature in ["", "not a signature", None,
                          self.signed["signature"].replace("SSH SIGNATURE", "PGP SIGNATURE")]:
            with self.subTest(signature=signature), self.assertRaises(ca_request.SignatureError):
                ca_request.verify({"request": dict(CUT_OFF), "signature": signature}, [self.public_key])

    def test_malformed_manager_keys(self):
        for keys in [self.public_key, ['cert-authority ' + self.public_key], [""], [None],
                     ["ssh-ed25519 !!!!"]]:
            with self.subTest(keys=keys), self.assertRaises(ca_request.RequestError):
                ca_request.verify(self.signed, keys)

    def test_sign_refuses_malformed_request(self):
        with self.assertRaises(ca_request.RequestError):
            ca_request.sign(dict(CUT_OFF, kind="upgrade"), self.key)


if __name__ == '__main__':
    unittest.main()
