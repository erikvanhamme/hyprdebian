# Tests for hyprdebian.session_request: the fields of a session request, its canonical JSON, the
# flags and the counter read from a signature of a FIDO2 key, and the check of the signature with
# ssh-keygen -Y verify, for the request as it was signed, with the key that signed it, in the
# namespace of the domain. The FIDO2 key is the fake of sk_fixture.py, as no test has hardware.

import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lib'))
sys.path.insert(0, os.path.dirname(__file__))
from hyprdebian import session_request  # noqa: E402
from sk_fixture import FakeSecurityKey  # noqa: E402

NOW = 1795000000
DOMAIN = "hdtest.internal"
SESSION_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIEt3rAm7oMEZxH1aWl4k7o8i7G3nAmM2eJ7bE1oJNZ0h"
REQUEST = {"key_id": "rsq@fido-a", "public_key": SESSION_KEY, "time": NOW}


class TestCheck(unittest.TestCase):

    def changed(self, **fields):
        changed = dict(REQUEST)
        changed.update(fields)
        return changed

    def test_valid(self):
        session_request.check(REQUEST)

    def test_missing_field(self):
        for field in REQUEST:
            incomplete = dict(REQUEST)
            del incomplete[field]
            with self.subTest(field=field), self.assertRaises(session_request.RequestError):
                session_request.check(incomplete)

    def test_unknown_field(self):
        with self.assertRaises(session_request.RequestError):
            session_request.check(self.changed(nonce="x"))

    def test_not_an_object(self):
        with self.assertRaises(session_request.RequestError):
            session_request.check([REQUEST])

    def test_time(self):
        for value in [0, -1, str(NOW), NOW + 0.5, True, None]:
            with self.subTest(time=value), self.assertRaises(session_request.RequestError):
                session_request.check(self.changed(time=value))

    def test_text_fields(self):
        for fields in [{"key_id": ""}, {"key_id": 7}, {"key_id": "x" * 1025}, {"public_key": None}]:
            with self.subTest(fields=fields), self.assertRaises(session_request.RequestError):
                session_request.check(self.changed(**fields))

    def test_session_key_is_ed25519(self):
        for key in ["sk-ssh-ed25519@openssh.com AAAA", "ecdsa-sha2-nistp256 AAAA", "AAAA"]:
            with self.subTest(key=key), self.assertRaises(session_request.RequestError):
                session_request.check(self.changed(public_key=key))

    def test_new(self):
        request = session_request.new("rsq@fido-a", SESSION_KEY + " a comment", now=NOW)
        self.assertEqual(request, REQUEST)
        with self.assertRaises(session_request.RequestError):
            session_request.new("rsq@fido-a", None, now=NOW)

    def test_off_the_clock(self):
        self.assertFalse(session_request.off_the_clock(REQUEST, NOW + 60))
        self.assertFalse(session_request.off_the_clock(REQUEST, NOW - 60))
        self.assertTrue(session_request.off_the_clock(REQUEST, NOW + 61))
        self.assertTrue(session_request.off_the_clock(REQUEST, NOW - 61))

    def test_canonical(self):
        self.assertEqual(session_request.canonical(REQUEST),
                         b'{"key_id":"rsq@fido-a","public_key":"' + SESSION_KEY.encode()
                         + b'","time":1795000000}')

    def test_namespace(self):
        self.assertEqual(session_request.namespace(DOMAIN), "hd-session@hdtest.internal")

    def test_split_signed(self):
        signed = {"request": REQUEST, "signature": "-----BEGIN SSH SIGNATURE-----\nAAAA\n"
                                                   "-----END SSH SIGNATURE-----\n"}
        self.assertEqual(session_request.split_signed(signed), (REQUEST, signed["signature"]))
        for wrong in [None, {"request": REQUEST}, dict(signed, extra=1), dict(signed, signature="x")]:
            with self.subTest(signed=wrong), self.assertRaises(session_request.RequestError):
                session_request.split_signed(wrong)


class TestSignature(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.key = FakeSecurityKey()
        cls.message = session_request.canonical(REQUEST)
        cls.namespace = session_request.namespace(DOMAIN)

    def test_flags_and_counter(self):
        for flags, counter in [(0x01, 7), (0x00, 8), (0x05, 4294967295)]:
            with self.subTest(flags=flags, counter=counter):
                parsed = session_request.parse_signature(
                    self.key.sign(self.message, self.namespace, flags=flags, counter=counter))
                self.assertEqual(parsed.flags, flags)
                self.assertEqual(parsed.counter, counter)
                self.assertEqual(parsed.key_type, session_request.FIDO_KEY_TYPE)
                self.assertEqual(parsed.public_key, " ".join(self.key.public_key.split()[:2]))
                self.assertEqual(parsed.namespace, self.namespace)
                self.assertEqual(parsed.hash_algorithm, "sha512")

    def test_signature_of_another_key_type(self):
        # A signature of a key that is no FIDO2 key has neither flags nor a counter.
        with tempfile.TemporaryDirectory() as directory:
            key = os.path.join(directory, "key")
            subprocess.run([session_request.SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-f", key],
                           check=True)
            data = os.path.join(directory, "data")
            with open(data, "wb") as f:
                f.write(self.message)
            subprocess.run([session_request.SSH_KEYGEN, "-q", "-Y", "sign", "-n", self.namespace,
                            "-f", key, data], check=True, capture_output=True)
            with open(data + ".sig") as f:
                parsed = session_request.parse_signature(f.read())
        self.assertEqual(parsed.key_type, "ssh-ed25519")
        self.assertIsNone(parsed.flags)
        self.assertIsNone(parsed.counter)

    def test_malformed(self):
        good = self.key.sign(self.message, self.namespace)
        lines = good.splitlines()
        for armored in [None, "", "x", lines[0] + "\n" + lines[1] + "\n" + lines[-1] + "\n",
                        "-----BEGIN SSH SIGNATURE-----\nU1NIU0lHAAAAAg==\n-----END SSH SIGNATURE-----\n"]:
            with self.subTest(armored=armored), self.assertRaises(session_request.RequestError):
                session_request.parse_signature(armored)
        # A namespace that is not printable ASCII, which would go into the journal.
        for namespace in ("hd-session@x\nforged line", "hd session", ""):
            with self.subTest(namespace=namespace), self.assertRaises(session_request.RequestError):
                session_request.parse_signature(self.key.sign(self.message, namespace))

    def test_verify(self):
        signature = self.key.sign(self.message, self.namespace)
        fingerprint = session_request.verify(REQUEST, signature, self.key.public_key, DOMAIN)
        self.assertTrue(fingerprint.startswith("SHA256:"))

    def test_verify_refuses(self):
        other = FakeSecurityKey()
        cases = {
            "another request": (dict(REQUEST, time=NOW + 1), self.key.sign(self.message, self.namespace),
                                self.key.public_key, DOMAIN),
            "another namespace": (REQUEST, self.key.sign(self.message, "hd-ca"), self.key.public_key, DOMAIN),
            "another domain": (REQUEST, self.key.sign(self.message, self.namespace), self.key.public_key,
                               "other.internal"),
            "another key": (REQUEST, other.sign(self.message, self.namespace), self.key.public_key, DOMAIN),
        }
        for name, arguments in cases.items():
            with self.subTest(case=name), self.assertRaises(session_request.SignatureError):
                session_request.verify(*arguments)


if __name__ == "__main__":
    unittest.main()
