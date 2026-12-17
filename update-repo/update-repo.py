#!/usr/bin/python3
"""Uploads the HyprDebian packages to a HyprDebian package repository, each for its suites.

Each argument is a package with the suites it goes to, as <suites>:<path>, the suites separated by
commas, such as trixie,unstable:build/both/hd-installer_1.8_all.deb. It asks for the host name of the
repository, sends the packages to the inboxes of their suites of the user repo there,
inbox/trixie and inbox/unstable, then asks for an update of the suites that got packages, which
has the signing user of the repository move them into the pools and sign the indices, see
hd-repo(7). It logs in as repo with ssh, once, and runs every step over that one connection, so a
FIDO2 key is touched once per upload.

Every step is a command of hd-repo-upload, the forced command of repo once the repository is
enrolled (BLD-5), which allows these steps alone; a file goes over stdin:

    hd-repo-upload list SUITE               the packages in the pool of a suite, for --only-new
    hd-repo-upload put SUITE NAME           a package into the inbox of a suite
    hd-repo-upload put-iso NAME SHA256      the live ISO, checked against its sha256
    hd-repo-upload update SUITE...          the update, or with --sign-only or --clean
    hd-repo-upload clean                    the packages of the inboxes and the ISO removed

repo of an enrolled repository takes only an upload certificate, with the principal
hd-repo-upload (BLD-7): every ~/.ssh/<key>-upload-cert.pub, or the ones of --certificate, goes to
ssh with -o CertificateFile=..., with -i <key> when the private key is there. A login certificate,
<key>-cert.pub, cannot upload. The build server needs none of them: its upload key is its
id_ed25519, whose certificate id_ed25519-cert.pub ssh takes by itself. On a repository that is
not enrolled, repo takes the keys of its authorized_keys and runs the same commands of
hd-repo-upload. A repository of 1.x has no hd-repo-upload at all: the first step, a list, gets
127 from its shell, and every step then runs as the shell command of 1.x that does the same, an
upload to the inbox with cat and hd-repo-update of 1.x. That is for the first upload of 2.0, to the
repository of 1.x from which it and the first manager upgrade over the last HTTP (ENR-3).

    update-repo.py PACKAGE...             ask the host name, then upload and update
    update-repo.py --dry-run PACKAGE...   ask the host name, then only print the commands
    update-repo.py --host HOST PACKAGE... upload to HOST, without asking for the host name
    update-repo.py --yes PACKAGE...       upload without asking for a go-ahead
    update-repo.py --only-new PACKAGE...  leave out the packages that are already in the pool
                                          of their suite, by file name
    update-repo.py --iso ISO PACKAGE...   also upload the live ISO to the folder iso of the
                                          repository, with its SHA256SUMS
    update-repo.py --certificate CERT ... upload with this certificate instead of the upload
                                          certificates in ~/.ssh; may be given more than once

    update-repo.py --clean                remove every package of every suite, the packages in
                                          the inboxes and the ISO, then sign the empty indices

With --host and --yes it asks nothing, so it can run unattended, as on a build server. --clean
takes no packages; it asks to type the host name to go ahead, also with --yes, and keeps the
signing subkey, so the clients stay linked to the empty repository.

The ISO goes under a temporary name, is checked against its sha256 on the repository and only
then renamed into place, so downloads never get a half uploaded ISO. SHA256SUMS is written next
to it, and the update, which runs after it, signs it into SHA256SUMS.gpg (TLS-8).

Run it with make update-repo in the root of the repository, which builds the packages first and
takes the suites of each package from its folder in build/: both, trixie or unstable.
"""

import argparse
import collections
import glob
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

REPO_USER = "repo"
SUITES = ["trixie", "unstable"]
# The host name that update-repo.py offers when it asks for the repository.
DEFAULT_HOST = "repo"
# A host name, a fully qualified domain name or an IPv4 address.
HOST_PATTERN = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)*$")
# The repository on the host, which nginx serves, see hd-repo(7).
REPO_DIR = "/srv/hd-repo"
# The folder of the live ISO in the repository.
ISO_DIR = f"{REPO_DIR}/iso"
# The forced command of repo, which runs every step (BLD-5).
UPLOAD = "hd-repo-upload"
# The upload certificates of the owner's keys, next to the key: <key>-upload-cert.pub.
UPLOAD_CERTIFICATE_SUFFIX = "-upload-cert.pub"
# The exit status of a shell for a command that is not there: a repository without hd-repo-upload.
NOT_FOUND = 127

# A command of the upload, with the file that goes to its stdin, or None, and the words of
# hd-repo-upload it does, which run_steps shows.
Step = collections.namedtuple("Step", "command input words")


class UpdateError(Exception):
    """A problem that stops the update, with the message for the user."""


def ask(prompt, default=None):
    """Asks for a line of text; an empty answer gives the default."""
    suffix = f" [{default}]" if default is not None else ""
    answer = input(f"{prompt}{suffix}: ").strip()
    if not answer and default is not None:
        return str(default)
    return answer


def ask_host():
    """Asks for the host name of the repository."""
    while True:
        host = ask("Host name of the repository", DEFAULT_HOST)
        if HOST_PATTERN.match(host):
            return host
        print("Give a host name, such as repo or repo.example.com, or an IP address.")


def parse_upload(arg):
    """Splits an argument <suites>:<path> into the list of suites and the path of the package."""
    suites, sep, deb = arg.partition(":")
    suites = [suite for suite in suites.split(",") if suite]
    if not sep or not deb:
        raise UpdateError(f"{arg}: give a package as <suites>:<path>")
    if not suites:
        raise UpdateError(f"{deb}: no suites for this package")
    for suite in suites:
        if suite not in SUITES:
            raise UpdateError(f"{deb}: unknown suite {suite}, give {' or '.join(SUITES)}")
    if not os.path.isfile(deb):
        raise UpdateError(f"{deb}: there is no such package; build it with make all")
    return suites, deb


def packages_per_suite(args):
    """The packages to upload for each suite, from the arguments, leaving out suites without any."""
    per_suite = {suite: [] for suite in SUITES}
    for arg in args:
        suites, deb = parse_upload(arg)
        for suite in suites:
            per_suite[suite].append(deb)
    return {suite: debs for suite, debs in per_suite.items() if debs}


def upload_certificates(home=None):
    """The upload certificates of the keys in ~/.ssh, <key>-upload-cert.pub."""
    home = os.path.expanduser("~") if home is None else home
    return sorted(glob.glob(os.path.join(glob.escape(home), ".ssh", f"*{UPLOAD_CERTIFICATE_SUFFIX}")))


def certificate_options(certificates):
    """The options of ssh for the upload certificates: -o CertificateFile=... for each, and -i with
    its key when the private key lies next to it, as <key> of <key>-upload-cert.pub."""
    options = []
    for certificate in certificates:
        if not os.path.isfile(certificate):
            raise UpdateError(f"{certificate}: there is no such certificate")
        options += ["-o", f"CertificateFile={certificate}"]
        if certificate.endswith(UPLOAD_CERTIFICATE_SUFFIX):
            key = certificate[:-len(UPLOAD_CERTIFICATE_SUFFIX)]
            if os.path.isfile(key):
                options += ["-i", key]
    return options


class Connection:
    """The one ssh connection to repo of a run: a master that each step goes over, so a FIDO2 key
    is touched once. Without open, as for --dry-run, the steps carry only the options."""

    def __init__(self, host, options=()):
        self.host = host
        self.target = f"{REPO_USER}@{host}"
        self.options = list(options)
        self.folder = None
        # A repository of 1.x, without hd-repo-upload: the steps run as commands of its shell.
        self.legacy = False

    def command(self, *words):
        """The ssh command of a step: hd-repo-upload with its words, over the master once open; on a
        repository of 1.x the same step as a command of the shell of repo."""
        if self.legacy:
            return ["ssh", *self.options, self.target, legacy_command(words)]
        return ["ssh", *self.options, self.target, shlex.join([UPLOAD, *words])]

    def step(self, words, input=None):
        return Step(self.command(*words), input, list(words))

    def open(self):
        """Logs in once, as a master in the background that the steps share; it ends with close, or
        2 minutes after the last step when the run stops on the way."""
        self.folder = tempfile.mkdtemp(prefix="update-repo-")
        control = os.path.join(self.folder, "master")
        master = ["ssh", *self.options, "-o", "ControlMaster=yes", "-o", f"ControlPath={control}",
                  "-o", "ControlPersist=120", "-f", "-N", self.target]
        if subprocess.run(master).returncode != 0:
            shutil.rmtree(self.folder, ignore_errors=True)
            self.folder = None
            raise UpdateError(f"could not log in as {self.target}")
        self.options += ["-o", "ControlMaster=no", "-o", f"ControlPath={control}"]
        probe = subprocess.run(self.command("list", SUITES[0]), stdin=subprocess.DEVNULL,
                               capture_output=True)
        if probe.returncode == NOT_FOUND:
            self.legacy = True
            print(f"The repository on {self.host} has no {UPLOAD}: it runs hd-repo of 1.x, and "
                  "the upload goes the way of 1.x, as commands of the shell of repo.")

    def close(self):
        if self.folder is None:
            return
        subprocess.run(["ssh", *self.options, "-O", "exit", self.target], capture_output=True)
        shutil.rmtree(self.folder, ignore_errors=True)
        self.folder = None


def legacy_command(words):
    """A step of hd-repo-upload as a command of the shell of repo on a repository of 1.x, which has
    no hd-repo-upload. Only the one upload of the move to 2.0 needs it (ENR-3): the 2.0 packages
    go to the repository of 1.x, from which it and the first manager upgrade. 1.x signs no
    SHA256SUMS of the ISO, so update --sign-only does nothing there."""
    action, args = words[0], list(words[1:])
    q = shlex.quote
    if action == "list":
        return f"ls -1 -- {q(f'{REPO_DIR}/pool/{args[0]}/main')} 2>/dev/null || true"
    if action == "put":
        suite, name = args
        upload = f"inbox/{suite}/.{name}.upload"
        return f"cat > {q(upload)} && mv -f -- {q(upload)} {q(f'inbox/{suite}/{name}')}"
    if action == "put-iso":
        name, digest = args
        upload = f".{name}.upload"
        return (f"mkdir -p -- {q(ISO_DIR)} && cat > {q(f'{ISO_DIR}/{upload}')}"
                f" && cd {q(ISO_DIR)}"
                f" && echo {q(f'{digest}  {upload}')} | sha256sum -c --quiet"
                f" && mv -f -- {q(upload)} {q(name)}"
                f" && echo {q(f'{digest}  {name}')} > .SHA256SUMS.upload"
                f" && mv -f .SHA256SUMS.upload SHA256SUMS")
    if action == "update":
        if args == ["--sign-only"]:
            return "true"
        if args == ["--clean"]:
            return "hd-repo-update"
        return shlex.join(["hd-repo-update", *args])
    if action == "clean":
        debs = " ".join(f"inbox/{suite}/*.deb" for suite in SUITES)
        return (f"rm -f -- {debs} {' '.join(f'{REPO_DIR}/pool/{suite}/main/*.deb' for suite in SUITES)}"
                f" && if [ -d {q(ISO_DIR)} ]; then find {q(ISO_DIR)} -mindepth 1 -delete; fi")
    raise UpdateError(f"{action}: no such step")


def published(connection, suite):
    """The file names of the packages in the pool of a suite on the repository."""
    result = subprocess.run(connection.command("list", suite), capture_output=True, text=True)
    if result.returncode != 0:
        raise UpdateError(f"could not list the pool of {suite} on {connection.host}: "
                          f"{result.stderr.strip()}{missing_upload(result.returncode)}")
    return set(result.stdout.split())


def missing_upload(status):
    """The hint for a repository without hd-repo-upload."""
    if status == NOT_FOUND:
        return f" (the repository needs hd-repo 0.9 or later, with {UPLOAD})"
    return ""


def only_new(connection, per_suite):
    """The packages of each suite that are not in its pool yet, leaving out suites without any."""
    new = {}
    for suite, debs in per_suite.items():
        names = published(connection, suite)
        debs = [deb for deb in debs if os.path.basename(deb) not in names]
        if debs:
            new[suite] = debs
    return new


def sha256(path):
    """The sha256 of a file, in hexadecimal."""
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def clean_commands(connection):
    """The commands that empty the repository: remove the packages of the inboxes and the files in
    the folder of the ISO, which belong to repo, then the update with --clean, which removes the
    packages of the pools as the signing user and signs the empty indices."""
    return [
        connection.step(["clean"]),
        connection.step(["update", "--clean"]),
    ]


def commands(connection, per_suite, iso=None, digest=None):
    """The commands of the update: a put of each package into the inbox of each of its suites, the
    upload of the ISO, when there is one, then the update, which adds the packages and signs the
    indices and the SHA256SUMS of the ISO; with an ISO alone it only signs."""
    steps = [connection.step(["put", suite, os.path.basename(deb)], deb)
             for suite, debs in per_suite.items() for deb in debs]
    if iso is not None:
        steps.append(connection.step(["put-iso", os.path.basename(iso), digest], iso))
    if per_suite:
        steps.append(connection.step(["update", *per_suite]))
    elif iso is not None:
        steps.append(connection.step(["update", "--sign-only"]))
    return steps


def show(step):
    """A step as a line of shell, with the file that goes to its stdin."""
    line = shlex.join(step.command)
    if step.input is not None:
        line += f" < {shlex.quote(step.input)}"
    return line


def get_host(args):
    """The host name of the repository: the one of --host, or asked for."""
    if args.host is None:
        return ask_host()
    if not HOST_PATTERN.match(args.host):
        raise UpdateError(f"{args.host}: give a host name, such as repo or repo.example.com, "
                          "or an IP address")
    return args.host


def run_steps(steps):
    """Runs the commands one by one, and stops at the first that fails."""
    for step in steps:
        words = step.words
        print(f"\n{shlex.join(words)}")
        if step.input is None:
            status = subprocess.run(step.command, stdin=subprocess.DEVNULL).returncode
        else:
            with open(step.input, "rb") as f:
                status = subprocess.run(step.command, stdin=f).returncode
        if status != 0:
            raise UpdateError(f"{shlex.join(words[:2])} failed{missing_upload(status)}")


def clean(args, options):
    """Removes every package and the ISO from the repository, after the host name is typed."""
    host = get_host(args)
    connection = Connection(host, options)

    if args.dry_run:
        for step in clean_commands(connection):
            print(show(step))
        return 0

    connection.open()
    try:
        return clean_over(connection)
    finally:
        connection.close()


def clean_over(connection):
    """Shows the packages of each suite, and empties the repository once its name is typed."""
    host = connection.host
    counts = {suite: len(published(connection, suite)) for suite in SUITES}
    print(f"\nThis removes every package and the ISO from the repository on {REPO_USER}@{host}:")
    for suite, count in counts.items():
        print(f"  {suite}: {count} packages")
    # Removing everything is not undone by a new upload, so it always asks, also with --yes.
    if ask(f"\nType {host} to empty the repository").strip() != host:
        print("Nothing was changed.")
        return 1

    run_steps(clean_commands(connection))
    print(f"\nThe repository on {host} is empty.")
    return 0


def main():
    # The lines of the steps come in order with what ssh prints, also into a pipe.
    sys.stdout.reconfigure(line_buffering=True)
    parser = argparse.ArgumentParser(
        description="Uploads the HyprDebian packages to a repository, each for its suites.")
    parser.add_argument("--dry-run", action="store_true",
                        help="only print the commands, without uploading")
    parser.add_argument("--host",
                        help="the host name of the repository, instead of asking for it")
    parser.add_argument("--yes", action="store_true",
                        help="upload without asking for a go-ahead")
    parser.add_argument("--only-new", action="store_true",
                        help="leave out the packages that are already in the pool of their suite")
    parser.add_argument("--iso",
                        help="the live ISO, to upload to the folder iso of the repository")
    parser.add_argument("--certificate", action="append", metavar="CERT",
                        help="an upload certificate to log in with, instead of those in ~/.ssh; "
                             "may be given more than once")
    parser.add_argument("--clean", action="store_true",
                        help="remove every package and the ISO from the repository")
    parser.add_argument("packages", nargs="*", metavar="PACKAGE",
                        help="a package with its suites, as <suites>:<path>, "
                             "such as trixie,unstable:build/both/hd-installer_1.8_all.deb")
    args = parser.parse_args()
    if args.clean:
        if args.packages or args.iso is not None or args.only_new:
            parser.error("--clean takes no packages, --iso or --only-new")
    elif not args.packages:
        parser.error("give the packages to upload, or --clean")

    connection = None
    try:
        certificates = args.certificate if args.certificate else upload_certificates()
        options = certificate_options(certificates)
        for certificate in certificates:
            print(f"Uploading with the certificate {certificate}.")
        if args.clean:
            return clean(args, options)
        per_suite = packages_per_suite(args.packages)
        if args.iso is not None and not os.path.isfile(args.iso):
            raise UpdateError(f"{args.iso}: there is no such ISO; build it with make iso")
        host = get_host(args)
        connection = Connection(host, options)

        if args.only_new:
            connection.open()
            per_suite = only_new(connection, per_suite)
        if not per_suite and args.iso is None:
            print(f"All packages are already in the repository on {host}, nothing to upload.")
            return 0

        digest = sha256(args.iso) if args.iso is not None else None

        if args.dry_run:
            for step in commands(connection, per_suite, args.iso, digest):
                print(show(step))
            return 0

        for suite, debs in per_suite.items():
            print(f"\nThe packages for {suite} on {REPO_USER}@{host}:")
            for deb in debs:
                print(f"  {os.path.basename(deb)}")
        if args.iso is not None:
            print(f"\nThe ISO for {ISO_DIR} on {REPO_USER}@{host}:")
            print(f"  {os.path.basename(args.iso)}")
        if not args.yes:
            if ask("\nUpload them and update the repository? (y/N)").lower() not in ("y", "yes"):
                print("Nothing was changed.")
                return 1

        if connection.folder is None:
            connection.open()
        run_steps(commands(connection, per_suite, args.iso, digest))
    except UpdateError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
        return 1
    finally:
        if connection is not None:
            connection.close()

    print(f"\nThe repository on {host} is updated.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
