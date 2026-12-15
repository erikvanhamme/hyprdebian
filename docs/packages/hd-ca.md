## Introduction
The package `hd-ca` is the issuer of the Estate CA, see [ADR 0008](../adr/0008-always-on-issuer-with-offline-root.md). It runs on the system `ca` of the estate and nowhere else. It issues the certificates of the estate from the X.509 intermediate and the online ssh CA keys, revokes them, writes the combined CRL file and the two KRLs that every system fetches, and keeps the issuance log, see [ADR 0011](../adr/0011-issuance-log-is-the-source-of-truth.md).

This version holds the library of the issuer, `/usr/lib/hd-ca/hd_ca.py`, and the command `hd-ca` with the steps of a session of the offline vault, `hd-ca vault`, see [Offline vault](../HyprDebian/Offline%20vault.md) for the procedures. It has no network service yet. The service on port 443 and `hd-ca init`, which fills the state folder from the offline vault, follow.

The package comes with the man pages `man 7 hd-ca`, its files and formats, and `man 8 hd-ca`, the command.

## Building the package
The package is built from `packages/hd-ca` in this repository:
```
cd packages/hd-ca
make deb
```

This builds `build/hd-ca_<version>_all.deb`, with the version from `version.json`. Raise the version there for every package that is handed out. It depends on `python3`, `openssl` 3.4 or later, `openssh-client` for `ssh-keygen`, and `hd-base` 2.1 or later, which depends on `openssl` and `openssh-client` itself, so hd-ca brings no package of its own, whose module `hyprdebian.issuance` holds the format of the issuance log, see [hd-base](hd-base.md#issuance-log). It has no maintainer scripts: an installation sets nothing up, and nothing of the state folder is ever removed, not even on a purge. Install it with:
```
sudo apt install ./build/hd-ca_<version>_all.deb
```

The files involved are:
```
packages/hd-ca/Makefile
packages/hd-ca/version.json
packages/hd-ca/hd-ca
packages/hd-ca/lib/hd_ca.py
packages/hd-ca/lib/hd_ca_vault.py
packages/hd-ca/deb/control
packages/hd-ca/man/hd-ca.7
packages/hd-ca/man/hd-ca.8
packages/hd-ca/tests/test_ca.py
packages/hd-ca/tests/test_vault.py
```

| File | Installed as | |
| --- | --- | --- |
| `hd-ca` | `/usr/sbin/hd-ca` | The command. Run from the repository, it takes the library from `lib/` and `hyprdebian.issuance` from `../hd-base/lib`. |
| `lib/hd_ca.py` | `/usr/lib/hd-ca/hd_ca.py` | The library of the issuer. It imports `hyprdebian.issuance` of hd-base only when it reads or writes the issuance log. |
| `lib/hd_ca_vault.py` | `/usr/lib/hd-ca/hd_ca_vault.py` | What the steps of `hd-ca vault` do, on the folder of the offline vault. |

The live ISO has the files of hd-ca too, unpacked by `livecd/build.sh` without its dependencies, for the sessions of the offline vault: it has no hd-base, and `hd-ca vault` needs nothing of it, see [Live cd](../Livecd/Overview.md).

## Tools
X.509 is done with the `openssl` command, the ssh certificates and the KRLs with `ssh-keygen`. `ssh-keygen` alone cannot do it: it knows no X.509.

- **X.509 with the openssl command**, not `python3-cryptography`: both tools are in the `Depends` of hd-base already, so `ca` runs nothing more than every system has. A session of the offline vault works on the live ISO with the same `openssl` commands, and the enrolment script makes the keys and requests with them, so one tool makes every certificate of the estate. The functions `sign_certificate` and `sign_crl` of the library are those commands, for the vault tools to share.
- **How:** a certificate is signed with `openssl x509 -new -force_pubkey`, with the subject, the serial, the exact validity (`-not_before`, `-not_after`, which need OpenSSL 3.4) and the extensions from a small config file written per request; only the public key of the request counts, after `openssl req -verify`. A CRL is signed with `openssl ca -gencrl -crl_nextupdate 99991231235959Z`, from an `index.txt` and a `crlnumber` file that are made from the log in a temporary folder each time, so the issuer keeps no database of `openssl ca`. Certificates and CRLs are read back with `openssl x509` and `openssl crl` and checked with `openssl verify`. Every file openssl needs, a CA key included, is written 0600 into a temporary folder and gone when the command ends.
- **ssh with ssh-keygen**: `ssh-keygen -s` signs the certificates and `ssh-keygen -k` writes the KRLs, the same tool the vault session uses with the standby keys, so both give the same certificates.

## The state folder
Everything of the issuer is in `/var/lib/hd-ca`, which only root can read (0700). The CA keys are root 0600 files without a passphrase (CA-7).

| File | |
| --- | --- |
| `root.pem` | The X.509 root of the estate, from the vault. It never changes: a new root is a new estate. The estate domain is the one DNS name its name constraint permits. |
| `root-crl.pem` | The CRL of the root, signed in the vault. A new one is taken only when its CRL Number is not lower. |
| `intermediates/<serial>.pem`, `intermediates/<serial>.key` | Each intermediate the issuer holds and its private key, 0600, by its serial in lower-case hex. Two overlap: a new one is signed every year and lasts 2 years (CA-3). |
| `host-ca`, `host-ca.pub` | The online ssh host CA key, 0600, and its public key. |
| `user-ca`, `user-ca.pub` | The online ssh user CA key, 0600, and its public key. No key may be both. |
| `log` | The issuance log. |
| `crl.pem` | The combined CRL file, published. |
| `host.krl`, `user.krl` | The host KRL and the user KRL, published. |
| `counters` | The CRL Number and the `krl_version` of the lists last written, two numbers on one line. |
| `lock` | The lock that every change holds, so one is made at a time. |

Every file is written whole or not at all, through a temporary file and a rename; the log only by appending a line. The issuer keeps no other record: what it issued and revoked is read from the log, after its chain is checked, so a broken log stops it.

## Certificates
Every certificate lasts 12 weeks from the time it is signed, and starts 5 minutes before it, for clocks that are a little behind; an X.509 certificate ends no later than its intermediate. Every request names what authorises it, which goes into the log: `console`, the owner at the console of `ca`; `machine:<serial>`, the current machine certificate of a system, which must be one the issuer issued, unexpired and not revoked; or `manager:<fingerprint>`, a manager key by its `SHA256:` fingerprint.

| Type | Signed by | Key | Name | Contents |
| --- | --- | --- | --- | --- |
| `machine` | the newest valid intermediate the root has not revoked | EC P-256 or P-384, or Ed25519, from a certificate signing request whose signature checks | the full host name, one label and the domain | subject `CN=<name>`, SAN `DNS:<name>`, `clientAuth`, key usage `digitalSignature`, not a CA |
| `server` | the same | the same | the full name of the service | the same, with `serverAuth` |
| `host` | the online host CA | Ed25519 | the full host name | a host certificate; principals the short and the full name; Key ID the full name |
| `login` | the online user CA | Ed25519, or Ed25519 on a security key | Key ID `<user>@<key name>` | a user certificate; the login name as only principal, never `root` or `repo`; the permits `permit-X11-forwarding`, `permit-port-forwarding`, `permit-pty` and `permit-user-rc`: the standard ones without `permit-agent-forwarding`, and never `no-touch-required` |
| `upload` | the online user CA | the same | the Key ID of the key | a user certificate; `hd-repo-upload` as only principal, no permits |

Of a certificate signing request only the public key and its signature count: the issuer sets the name and everything else. A server presents the certificate followed by its intermediate, which is what the library returns for X.509. An X.509 serial is a random 159-bit number, unique in the log; an ssh serial a random 63-bit number, unique among the ssh certificates. A new X.509 key at every renewal (CRT-3) is up to the caller.

## Rules
The issuer refuses (CA-10):
- A public key it certified before for another identity. The identity of a certificate is its type and name, but the login and the upload certificate of one user key are one identity, by its Key ID. So a host key cannot become the key of another host or a user key, and a machine key cannot become a server key.
- An ssh key in a KRL, and the key of a revoked X.509 certificate.
- A request authorised by a machine certificate whose serial is in a CRL, that has expired, or that it never issued.

A revocation is authorised by `console` or a manager key, never by a machine certificate.

## Revocation lists
Lists never expire, and nothing is ever taken off them (REV-1). Every revocation writes them all again, each through a rename, with the CRL Number and the `krl_version` one higher than the last.

- **`crl.pem`**: the CRL of the root, as it came from the vault, followed by one CRL per intermediate, signed by it, with the serials it issued that are revoked, `nextUpdate` 9999-12-31 23:59:59 and the CRL Number of the issuer, the same for all of them. apt, curl and nginx check the whole chain, so they need all of them.
- **`host.krl`** and **`user.krl`**: written by `ssh-keygen -k`, each with the revoked public keys of its kind and the `krl_version`. A key is revoked by its public key (REV-3), so every certificate for it is revoked, one of the standby CA too. A host key goes into the host KRL, a login or upload key into the user KRL. With nothing revoked a KRL is empty, but always there.

Check them with:
```
openssl crl -noout -text -in crl.pem
ssh-keygen -Q -l -f host.krl
ssh-keygen -Q -f user.krl ~/.ssh/id_ed25519_sk-cert.pub
```

`openssl crl` shows the first CRL of the file only, that of the root.

## Issuance log
The issuance log, `log`, has one entry per issue and per revocation (AUD-1), one line each, in the format of [hd-base](hd-base.md#issuance-log): the canonical JSON of the entry, with `number`, `time`, `event` and `prev`, the hash of the entry before. The issuer adds:

| Field | `issue` | `revoke` of an X.509 certificate | `revoke` of an ssh key |
| --- | --- | --- | --- |
| `type` | `machine`, `server`, `host`, `login` or `upload` | the type of the certificate | `host-key` or `user-key` |
| `name` | the full name, or for `login` and `upload` the Key ID | the name of the certificate | the name of the first certificate of the key |
| `principals` | ssh only: the principals | | |
| `serial` | X.509: in lower-case hex; ssh: in decimal, as `ssh-keygen -L` and sshd print it | the serial | |
| `fingerprint` | what a report names the certificate by: X.509 its serial; ssh the SHA-256 of the certificate blob in lower-case hex, the base64 of the `-cert.pub` file decoded | the same | |
| `key` | the fingerprint of the public key, `SHA256:` and base64 as `ssh-keygen -l` prints it; for X.509 that of its DER SubjectPublicKeyInfo | the same | the same |
| `public_key` | ssh only: the public key | | the public key |
| `krl` | | | `host` or `user` |
| `issuer` | X.509: the serial of the intermediate; ssh: the fingerprint of the CA key | X.509: the intermediate | |
| `not_before`, `not_after` | the validity, Unix timestamps | | |
| `authorised_by` | `console`, `machine:<serial>` or `manager:<fingerprint>` | `console` or `manager:<fingerprint>` | the same |

The library also gives every certificate of a name with its state, `valid`, `expired` or `revoked`, for the cut-off.

## The library
```python
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, "/usr/lib/hd-ca")
import hd_ca

issuer = hd_ca.Issuer()                       # on /var/lib/hd-ca
issuer.setup(root_pem, root_crl_pem)          # makes the state folder
issuer.add_intermediate(certificate_pem, key_pem)
issuer.set_ssh_ca("host", private_key)        # and "user"
issued = issuer.issue_x509("machine", "beast.example.net", csr_pem, "console")
issued = issuer.issue_host("beast.example.net", public_key, "machine:" + serial)
issued = issuer.issue_login("erik", "fido-a", public_key, "manager:SHA256:...")
issued = issuer.issue_upload("erik@fido-a", public_key, "manager:SHA256:...")
issuer.revoke_certificate(serial, "manager:SHA256:...")
issuer.revoke_key(public_key, "manager:SHA256:...")
issuer.certificates("beast.example.net")
```

An issue returns `Issued`: `certificate`, the PEM of the certificate and its intermediate, or the line of the ssh certificate, and `entry`, its entry in the log. A revocation returns its entry, or `None` when it was revoked already. The library raises `RefusedError` for a refusal of the rules, `IssuerError` for anything else it cannot do, and `hyprdebian.issuance.LogError` when the chain of the log is broken.

## The steps of a vault session
`hd-ca vault` does the steps of a session of the offline vault on its folder, the mounted LUKS2 stick on the live ISO, see `man 8 hd-ca` and [Offline vault](../HyprDebian/Offline%20vault.md) for the procedures around them. It uses the same functions of the library for X.509, `sign_certificate` and `sign_crl`, so the root signs an intermediate as an intermediate signs a certificate.

| Step | What it does |
| --- | --- |
| `init <vault> --domain <domain>` | A new offline vault: the root (P-384, 20 years, `pathlen` 1, the name constraint `permitted;DNS:<domain>` and `excluded;IP:0.0.0.0/0.0.0.0` and `IP:::/::`), its first CRL, the first intermediate (P-384, 2 years, `pathlen` 0), and the online and standby ssh host CA and user CA keys (Ed25519, no passphrase). |
| `show <vault>` | The domain, the root with its SHA-256 fingerprint, the CRL of the root, the intermediates and the fingerprints of the ssh CA keys. |
| `renew <vault>` | A new intermediate; those that have expired are removed. |
| `break-glass <vault> --user <user> --key-name <name> <key.pub>` | A login certificate of 1 week from the standby user CA key, Key ID `<user>@<name>/break-glass`, the permits of a login certificate of the issuer. |
| `compromise <vault>` | A new CRL of the root that revokes every intermediate of the offline vault, a new intermediate, and new online and standby ssh CA keys. |
| `anchors <vault> <folder>` | `estate-root.pem`, `host-ca.pub` and `user-ca.pub`, each `.pub` with the online and then the standby key, for the first manager. |
| `check <vault> [--same <other> \| --part-of <other>]` | The manifest, and the comparison with a copy or a vault restored from paper. |
| `paper <vault> <folder>` | The paper copy: a tar.gz of `root.key`, `root.pem`, `root-crl.pem` and the standby ssh CA keys, encrypted with `age -p -a`, as `paper.age`, `paper.txt` (numbered lines with a check of 4 hex digits each), QR codes of 10 lines (`paper-<n>.png`) and `paper.html`. |
| `restore <folder> <file>...` | A vault of the keys of a paper copy, from the typed text, `paper.age` or photos of the QR codes (`zbarimg`), with its manifest. |

Every step checks the manifest `SHA256SUMS` of the offline vault first and refuses one that does not match: a file changed, missing, or not in it, a symlink, anything but plain files and folders; `lost+found` of the file system is left out. A step that changes the offline vault appends a line to `history` and writes the manifest again. The private keys are 0600, the folder 0700; temporary files of openssl are in a temporary folder, in memory on the live ISO, and gone when the command ends.

The files of the offline vault that the issuer takes have the names of its state folder: `root.pem`, `root-crl.pem`, `intermediates/<serial>.pem` and `.key`, `host-ca`, `user-ca`, so `hd-ca init` gives them to `setup`, `add_intermediate` and `set_ssh_ca` as they are. The paper copy and `restore` need `age`, `qrencode` and `zbarimg`, which the live ISO has; hd-ca does not depend on them, as `ca` never makes a paper copy.

## Tests
```
cd packages/hd-ca
make test
```

The tests need `ssh-keygen`, `openssl` and `curl`. They make a test vault in a temporary directory with `openssl` and `ssh-keygen`, a root for `hdtest.internal` with its CRL, intermediates and ssh CA keys, and check each certificate type with `openssl verify` against the test root and with `ssh-keygen -L`; the combined CRL with `openssl crl`, `openssl verify -crl_check_all` and `curl --crlfile` against a local TLS server, which it refuses once its certificate is revoked; the KRLs with `ssh-keygen -Q`, also for a certificate of a standby CA; the refusals of the rules; and that an edited or removed entry of the log is found.

`tests/test_vault.py` makes an offline vault with `hd-ca vault init` in a temporary directory and checks the root, the intermediates and the root CRL with `openssl`, the name constraint with a certificate outside the domain, that the issuer of the library takes over the files of the offline vault and signs with the newest intermediate, the renewal and the removal of expired intermediates, the manifest and the comparison of copies, the break-glass certificate with `ssh-keygen -L` and a login to an `sshd` of the user on a free port that trusts only the standby user CA, the compromise with `openssl verify -crl_check`, and the paper copy: the archive, the checks of typed lines and the QR codes, and a paper copy made with `age -p` in a pseudo terminal and restored from the text and from the QR codes. The login test is skipped without `/usr/sbin/sshd`, and the paper copy test without `age`, `qrencode` or `zbarimg`.
