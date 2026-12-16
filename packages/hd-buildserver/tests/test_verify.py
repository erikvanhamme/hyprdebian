# Tests for the checks of hd-buildserver before it builds a commit: the head must be signed with an
# ssh key of the allowed signers file, and descend from the commit of the last build. The git
# repositories and the ssh keys are made in a temporary directory, and git reads no configuration
# of the user or the system. main runs against a local repository with build and upload replaced,
# to show that --force and a night on which only the kernel sources moved skip no check. The ssh
# config written before a run is checked with ssh -G: a host of the estate domain is never taken
# on first use (SSH-3).

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pwd
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

HD_BUILDSERVER = os.path.join(os.path.dirname(__file__), '..', 'hd-buildserver')


def load(name, path):
    # The program has no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


bs = load('hd_buildserver', HD_BUILDSERVER)

TMP = tempfile.TemporaryDirectory()
# git reads neither the configuration of the user nor that of the system, so a commit.gpgsign of
# the computer the tests run on does not sign the commits that must be unsigned.
os.environ.update({
    "HOME": TMP.name,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.org",
    "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org",
})
for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS"):
    os.environ.pop(name, None)


def make_key(name):
    """Makes an Ed25519 key without a passphrase. Returns the path of the private key and the
    public key."""
    path = os.path.join(TMP.name, name)
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", path], check=True)
    with open(path + ".pub") as f:
        return path, f.read().strip()


OWNER, OWNER_KEY = make_key("owner")
STRANGER, STRANGER_KEY = make_key("stranger")
UID = os.getuid()


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], check=True, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.strip()


def commit(repo, message, key=None):
    """Commits a change to a file, signed with key when given. Returns the commit."""
    with open(os.path.join(repo, "file"), "a") as f:
        f.write(message + "\n")
    git(repo, "add", "file")
    if key:
        git(repo, "-c", "gpg.format=ssh", "-c", "gpg.ssh.program=ssh-keygen",
            "-c", f"user.signingkey={key}", "commit", "-q", "-S", "-m", message)
    else:
        git(repo, "-c", "commit.gpgsign=false", "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def write(path, text, mode=0o644):
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=TMP.name)
        self.repo = os.path.join(self.dir, "repo")
        os.mkdir(self.repo)
        git(self.repo, "init", "-q", "-b", "main")
        self.signers = os.path.join(self.dir, "allowed_signers")
        write(self.signers, f"test@example.org {OWNER_KEY}\n")

    def check(self, head, last=None, signers=None):
        bs.check_commit(self.repo, head, signers or self.signers, last, owner=UID)

    def refused(self, head, last=None, signers=None):
        with self.assertRaises(bs.BuildError) as raised:
            self.check(head, last, signers)
        return str(raised.exception)


class TestSignature(Case):
    def test_signed_head_passes(self):
        self.check(commit(self.repo, "one", OWNER))

    def test_unsigned_head_fails(self):
        commit(self.repo, "one", OWNER)
        self.assertIn("not signed", self.refused(commit(self.repo, "two")))

    def test_head_signed_by_another_key_fails(self):
        self.assertIn("not signed", self.refused(commit(self.repo, "one", STRANGER)))

    def test_only_the_head_counts(self):
        # The head signs the unsigned commits before it.
        commit(self.repo, "one")
        self.check(commit(self.repo, "two", OWNER))

    def test_missing_file_fails(self):
        head = commit(self.repo, "one", OWNER)
        self.assertIn("no allowed signers file",
                      self.refused(head, signers=os.path.join(self.dir, "missing")))

    def test_empty_file_fails(self):
        head = commit(self.repo, "one", OWNER)
        write(self.signers, "")
        self.assertIn("has no signers", self.refused(head))
        write(self.signers, "# a comment\n\n")
        self.assertIn("has no signers", self.refused(head))

    def test_file_writable_by_others_fails(self):
        head = commit(self.repo, "one", OWNER)
        os.chmod(self.signers, 0o664)
        self.assertIn("writable by nobody else", self.refused(head))

    def test_file_of_another_owner_fails(self):
        head = commit(self.repo, "one", OWNER)
        with self.assertRaises(bs.BuildError):
            bs.check_commit(self.repo, head, self.signers, None, owner=UID + 1 if UID else 1)

    def test_directory_fails(self):
        head = commit(self.repo, "one", OWNER)
        self.assertIn("not a regular file", self.refused(head, signers=self.dir))

    def test_checkout_config_is_ignored(self):
        # A .git/config that names a program that accepts everything, or an allowed signers file
        # with the key of the stranger, changes nothing. The program answers as ssh-keygen does for
        # a good signature.
        head = commit(self.repo, "one", STRANGER)
        program = os.path.join(self.dir, "accept")
        write(program, "#!/bin/sh\n"
                       "case \"$*\" in\n"
                       "*find-principals*) echo test@example.org ;;\n"
                       "*) cat > /dev/null\n"
                       "   echo 'Good \"git\" signature for test@example.org with ED25519 key "
                       "SHA256:AAAA' ;;\n"
                       "esac\n", 0o755)
        stranger_signers = os.path.join(self.dir, "stranger_signers")
        write(stranger_signers, f"test@example.org {STRANGER_KEY}\n")
        git(self.repo, "config", "gpg.format", "openpgp")
        git(self.repo, "config", "gpg.ssh.program", program)
        git(self.repo, "config", "gpg.ssh.allowedSignersFile", stranger_signers)
        git(self.repo, "config", "gpg.minTrustLevel", "undefined")
        self.assertIn("not signed", self.refused(head))

        # And a head that is signed right still passes with that .git/config.
        self.check(commit(self.repo, "two", OWNER))


class TestDescent(Case):
    def test_first_build_takes_any_signed_head(self):
        self.check(commit(self.repo, "one", OWNER), last=None)

    def test_same_commit_passes(self):
        head = commit(self.repo, "one", OWNER)
        self.check(head, last=head)

    def test_descendant_passes(self):
        last = commit(self.repo, "one", OWNER)
        commit(self.repo, "two")
        self.check(commit(self.repo, "three", OWNER), last=last)

    def test_older_signed_commit_fails(self):
        old = commit(self.repo, "one", OWNER)
        last = commit(self.repo, "two", OWNER)
        self.assertIn("does not descend", self.refused(old, last=last))

    def test_other_branch_fails(self):
        base = commit(self.repo, "one", OWNER)
        last = commit(self.repo, "two", OWNER)
        git(self.repo, "checkout", "-q", "-b", "other", base)
        head = commit(self.repo, "three", OWNER)
        self.assertIn("does not descend", self.refused(head, last=last))

    def test_unknown_last_commit_fails(self):
        head = commit(self.repo, "one", OWNER)
        self.assertIn("could not check", self.refused(head, last="0" * 40))

    def test_invalid_last_commit_fails(self):
        head = commit(self.repo, "one", OWNER)
        self.assertIn("not valid", self.refused(head, last="--all"))
        self.assertIn("not valid", self.refused(head, last=""))


class TestSshConfig(unittest.TestCase):
    """The ssh config of hd-buildserver, as ssh reads it after it, with the system config of
    hd-base for the estate (SSH-2)."""

    SYSTEM = "Host *.hdtest.internal\n    StrictHostKeyChecking yes\n    UserKnownHostsFile none\n"

    def effective(self, config, host):
        path = os.path.join(TMP.name, "ssh_config")
        write(path, config + self.SYSTEM)
        result = subprocess.run(["ssh", "-G", "-F", path, host], capture_output=True, text=True,
                                stdin=subprocess.DEVNULL)
        self.assertEqual(result.returncode, 0, result.stderr)
        return dict(line.split(" ", 1) for line in result.stdout.splitlines() if " " in line)

    def test_estate_hosts_only_through_the_host_ca(self):
        config = bs.ssh_config("hdtest.internal")
        estate = self.effective(config, "repo.hdtest.internal")
        self.assertEqual((estate["stricthostkeychecking"], estate["batchmode"]), ("true", "yes"))
        for host in ("github.com", "repo.example.org"):
            other = self.effective(config, host)
            self.assertEqual((other["stricthostkeychecking"], other["batchmode"]), ("accept-new", "yes"), host)

    def test_without_a_domain_as_in_1x(self):
        config = bs.ssh_config(None)
        self.assertEqual(self.effective(config, "repo")["stricthostkeychecking"], "accept-new")

    def test_domain_from_the_configuration(self):
        path = os.path.join(TMP.name, "config.json")
        with unittest.mock.patch.object(bs, "CONFIG_FILE", path):
            write(path, json.dumps({"hd-network": {"domain": "hdtest.internal"}}))
            self.assertEqual(bs.estate_domain(), "hdtest.internal")
            write(path, json.dumps({"hd-network": {}}))
            self.assertIsNone(bs.estate_domain())
            for bad in ("Upper.example", "nodots", "a.b\nHost *", 5):
                write(path, json.dumps({"hd-network": {"domain": bad}}))
                with self.assertRaises(bs.BuildError):
                    bs.estate_domain()


class TestMain(Case):
    """main against a local repository as the git setting, with build and upload replaced."""

    def setUp(self):
        super().setUp()
        self.state = os.path.join(self.dir, "state")
        os.mkdir(self.state)
        config = os.path.join(self.dir, "config.json")
        write(config, json.dumps({"hd-buildserver": {
            "git": self.repo, "branch": "main", "repo": "repo", "allowed_signers": self.signers},
            "hd-network": {"domain": "hdtest.internal"}}))
        self.ssh_config = os.path.join(self.state, ".ssh", "config")
        self.last_built = os.path.join(self.state, "last-built")
        self.built = []
        for name, value in {
            "USER": pwd.getpwuid(UID).pw_name,
            "ALLOWED_SIGNERS_OWNER": UID,
            "CONFIG_FILE": config,
            "DEFAULTS_FILE": os.path.join(self.dir, "missing.json"),
            "CHECKOUT": os.path.join(self.state, "checkout"),
            "LAST_BUILT": self.last_built,
            "LOCK_FILE": os.path.join(self.state, "build.lock"),
            "SSH_CONFIG": self.ssh_config,
            "build": lambda: self.built.append("build"),
            "upload": lambda repo: self.built.append("upload"),
            "kernel_sources": lambda: self.sources,
        }.items():
            patcher = unittest.mock.patch.object(bs, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.sources = ["trixie linux 1 zfs-linux 1"]

    def main(self, *args):
        output = io.StringIO()
        with unittest.mock.patch.object(sys, "argv", ["hd-buildserver", *args]), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = bs.main()
        return code, output.getvalue()

    def stored(self):
        with open(self.last_built) as f:
            return json.load(f)

    def test_signed_head_builds(self):
        head = commit(self.repo, "one", OWNER)
        self.assertEqual(self.main()[0], 0)
        self.assertEqual(self.built, ["build", "upload"])
        with open(self.ssh_config) as f:
            self.assertEqual(f.read(), bs.ssh_config("hdtest.internal"))
        self.assertEqual(os.stat(self.ssh_config).st_mode & 0o777, 0o600)
        self.assertEqual(self.stored()["commit"], head)
        self.assertEqual(git(bs.CHECKOUT, "rev-parse", "HEAD"), head)

    def test_unsigned_head_with_force_fails(self):
        last = commit(self.repo, "one", OWNER)
        self.assertEqual(self.main()[0], 0)
        self.built.clear()
        commit(self.repo, "two")
        code, output = self.main("--force")
        self.assertEqual(code, 1)
        self.assertIn("not signed", output)
        self.assertEqual(self.built, [])
        self.assertEqual(self.stored()["commit"], last)
        # Nothing of the unsigned commit was checked out.
        self.assertEqual(git(bs.CHECKOUT, "rev-parse", "HEAD"), last)

    def test_only_kernel_sources_moved_still_checks(self):
        # The head of the last build no longer verifies, for example because its key was taken
        # out of the file: a night with new kernel sources does not build it.
        commit(self.repo, "one", OWNER)
        self.assertEqual(self.main()[0], 0)
        self.built.clear()
        write(self.signers, f"test@example.org {STRANGER_KEY}\n")
        self.sources = ["trixie linux 2 zfs-linux 1"]
        code, output = self.main()
        self.assertEqual(code, 1)
        self.assertIn("not signed", output)
        self.assertEqual(self.built, [])

    def test_force_push_of_older_commit_fails(self):
        old = commit(self.repo, "one", OWNER)
        last = commit(self.repo, "two", OWNER)
        self.assertEqual(self.main()[0], 0)
        self.built.clear()
        git(self.repo, "reset", "-q", "--hard", old)
        code, output = self.main("--force")
        self.assertEqual(code, 1)
        self.assertIn("does not descend", output)
        self.assertEqual(self.built, [])
        self.assertEqual(self.stored()["commit"], last)

    def test_missing_file_fails(self):
        commit(self.repo, "one", OWNER)
        os.remove(self.signers)
        code, output = self.main()
        self.assertEqual(code, 1)
        self.assertIn("no allowed signers file", output)
        self.assertEqual(self.built, [])
        self.assertFalse(os.path.exists(self.last_built))


if __name__ == "__main__":
    unittest.main()
