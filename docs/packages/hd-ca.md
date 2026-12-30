## Introduction
The package `hd-ca` is the issuer of the Estate CA, see [ADR 0008](../adr/0008-always-on-issuer-with-offline-root.md). It runs on the system `ca` of the estate and nowhere else. It issues the certificates of the estate from the X.509 intermediate and the online ssh CA keys, revokes them, writes the combined CRL file and the two KRLs that every system fetches, and keeps the issuance log, see [ADR 0011](../adr/0011-issuance-log-is-the-source-of-truth.md).

`hd-ca.service` serves it over HTTPS on port 443 (TLS-2): the lists and the log to anyone (CA-11), renewals and session certificates to every system proven by its current machine certificate (CA-8, [ADR 0016](../adr/0016-one-touch-opens-the-estate-for-2-minutes.md)), and enrolments, cut-offs and revocations on requests signed by a manager key (CA-9). `hd-ca init` sets it up on the console of a fresh `ca` from the export of a session of the offline vault (CA-15), `hd-ca update` takes the new intermediate of the yearly renewal from the export of that session, and `hd-ca vault` does the steps of a session of the offline vault, see [Offline vault](../HyprDebian/Offline%20vault.md) for the procedures.

The package comes with the man pages `man 7 hd-ca`, its files and formats, and `man 8 hd-ca`, the command.

## Building the package
The package is built from `packages/hd-ca` in this repository:
```
cd packages/hd-ca
make deb
```

This builds `build/hd-ca_<version>_all.deb`, with the version from `version.json`. Raise the version there for every package that is handed out. It depends on `python3`, `openssl` 3.4 or later, `openssh-client` for `ssh-keygen`, `age`, to decrypt the export of the offline vault for `hd-ca init` and `hd-ca update`, `systemd`, and `hd-base` 2.43 or later, which depends on `openssl` and `openssh-client` itself, so hd-ca brings only `age` of its own. The offline vault is never opened on `ca`. hd-base has the modules `hyprdebian.issuance`, the format of the issuance log, `hyprdebian.ca_request`, the format of the manager requests, and `hyprdebian.session_request`, the format of the session requests, see [hd-base](hd-base.md#issuance-log). The postinst enables `hd-ca.service` and (re)starts it, which does nothing until `hd-ca init` has made the server certificate; the prerm stops it on a removal; the postrm masks it on a removal, and on a purge removes the settings, the key `hd-ca` of `/etc/hyprdebian/config.json`. Nothing of the state folder is ever removed, not even on a purge. Install it with:
```
sudo apt install ./build/hd-ca_<version>_all.deb
```

The files involved are:
```
packages/hd-ca/Makefile
packages/hd-ca/version.json
packages/hd-ca/hd-ca
packages/hd-ca/lib/hd_ca.py
packages/hd-ca/lib/hd_ca_init.py
packages/hd-ca/lib/hd_ca_service.py
packages/hd-ca/lib/hd_ca_vault.py
packages/hd-ca/defaults.json
packages/hd-ca/keyring/control
packages/hd-ca/keyring/hd-archive-keyring.7
packages/hd-ca/hd-ca.service
packages/hd-ca/deb/control
packages/hd-ca/deb/postinst
packages/hd-ca/deb/prerm
packages/hd-ca/deb/postrm
packages/hd-ca/man/hd-ca.7
packages/hd-ca/man/hd-ca.8
packages/hd-ca/tests/test_ca.py
packages/hd-ca/tests/test_service.py
packages/hd-ca/tests/test_vault.py
```

| File | Installed as | |
| --- | --- | --- |
| `hd-ca` | `/usr/sbin/hd-ca` | The command. Run from the repository, it takes the library from `lib/` and the `hyprdebian` modules from `../hd-base/lib`. |
| `lib/hd_ca.py` | `/usr/lib/hd-ca/hd_ca.py` | The library of the issuer. It imports `hyprdebian.issuance`, `hyprdebian.ca_request` and `hyprdebian.session_request` of hd-base only when it reads or writes the issuance log or carries out a request. |
| `lib/hd_ca_service.py` | `/usr/lib/hd-ca/hd_ca_service.py` | The HTTPS service of `hd-ca serve`. |
| `lib/hd_ca_init.py` | `/usr/lib/hd-ca/hd_ca_init.py` | What `hd-ca init` and `hd-ca update` do. |
| `lib/hd_ca_vault.py` | `/usr/lib/hd-ca/hd_ca_vault.py` | What the steps of `hd-ca vault` do, on the folder of the offline vault. |
| `defaults.json` | `/usr/share/hd-ca/defaults.json` | The default settings of the service. |
| `keyring/control`, `keyring/hd-archive-keyring.7` | `/usr/share/hd-ca/keyring/` | The control file and the man page of [hd-archive-keyring](hd-archive-keyring.md), which `hd-ca vault` builds; data, not a man page of hd-ca, as `ca` installs that package too. |
| `hd-ca.service` | `/usr/lib/systemd/system/hd-ca.service` | Runs `hd-ca serve`, once `hd-ca init` made the server certificate. |

The live ISO has the files of hd-ca too, unpacked by `livecd/build.sh` without its dependencies, for the sessions of the offline vault: it has no hd-base, and `hd-ca vault` needs nothing of it, see [Live cd](../Livecd/Overview.md).

## Tools
X.509 is done with the `openssl` command, the ssh certificates and the KRLs with `ssh-keygen`. `ssh-keygen` alone cannot do it: it knows no X.509.

- **X.509 with the openssl command**, not `python3-cryptography`: both tools are in the `Depends` of hd-base already, so `ca` runs nothing more than every system has. A session of the offline vault works on the live ISO with the same `openssl` commands, and the enrolment script makes the keys and requests with them, so one tool makes every certificate of the estate. The functions `sign_certificate` and `sign_crl` of the library are those commands, for the vault tools to share.
- **How:** a certificate is signed with `openssl x509 -new -force_pubkey`, with the subject, the serial, the exact validity (`-not_before`, `-not_after`, which need OpenSSL 3.4) and the extensions from a small config file written per request; only the public key of the request counts, after `openssl req -verify`. A CRL is signed with `openssl ca -gencrl -crl_nextupdate 99991231235959Z`, from an `index.txt` and a `crlnumber` file that are made from the log in a temporary folder each time, so the issuer keeps no database of `openssl ca`. Certificates and CRLs are read back with `openssl x509` and `openssl crl` and checked with `openssl verify`. A certificate read back is kept as a plain `openssl x509` prints it, the certificate as it was signed in the PEM form of openssl, and its fields are read with a second call with `-noout`: OpenSSL 4.0 prints a certificate read with `-ext` with only the extensions it names, and its signature no longer verifies. Every file openssl needs, a CA key included, is written 0600 into a temporary folder and gone when the command ends.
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
| `server/key.pem`, `server/certificate.pem` | The server key of `ca` (0600) and its server certificate followed by its intermediate, which the service presents (TLS-3). `hd-ca init` makes them. |

Every file is written whole or not at all, through a temporary file and a rename; the log only by appending a line. The issuer keeps no other record: what it issued and revoked is read from the log, after its chain is checked, so a broken log stops it.

## Certificates
Every certificate but a session certificate lasts 12 weeks from the time it is signed, and starts 5 minutes before it, for clocks that are a little behind; an X.509 certificate ends no later than its intermediate. Every request names what authorises it, which goes into the log: `console`, the owner at the console of `ca`; `machine:<serial>`, the current machine certificate of a system, which must be one the issuer issued, unexpired and not revoked; or `manager:<fingerprint>`, a manager key by its `SHA256:` fingerprint.

A certificate also records the system it belongs to, by its full name, when it has one: the machine, server and host certificates of a system, and the upload certificate of a build server, Key ID `hd-buildserver@<host>`. The certificates of the owner's FIDO2 keys belong to no system. A renewal is for the identities of its own system, and a cut-off takes every certificate of the system.

| Type | Signed by | Key | Name | Contents |
| --- | --- | --- | --- | --- |
| `machine` | the newest valid intermediate the root has not revoked | EC P-256 or P-384, or Ed25519, from a certificate signing request whose signature checks | the full host name, one label and the domain | subject `CN=<name>`, SAN `DNS:<name>`, `clientAuth`, key usage `digitalSignature`, not a CA |
| `server` | the same | the same | the full name of the service | the same, with `serverAuth` |
| `host` | the online host CA | Ed25519 | the full host name | a host certificate; principals the short and the full name; Key ID the full name |
| `login` | the online user CA | Ed25519, or Ed25519 on a security key | Key ID `<user>@<key name>` | a user certificate; the login name as only principal, never `root` or `repo`; the permits `permit-X11-forwarding`, `permit-port-forwarding`, `permit-pty` and `permit-user-rc`: the standard ones without `permit-agent-forwarding`, and never `no-touch-required` |
| `upload` | the online user CA | the same | the Key ID of the key | a user certificate; `hd-repo-upload` as only principal, no permits |
| `session` | the online user CA | Ed25519, a new key | Key ID `session:<user>@<key name>`, after the FIDO2 key that signed the request | a login certificate of 2 minutes, see [Session certificates](#session-certificates): the principal and the permits of a `login` certificate |

Of a certificate signing request only the public key and its signature count: the issuer sets the name and everything else. A server presents the certificate followed by its intermediate, which is what the library returns for X.509. An X.509 serial is a random 159-bit number, unique in the log; an ssh serial a random 63-bit number, unique among the ssh certificates. A new X.509 key at every renewal (CRT-3) is up to the caller.

## Rules
The issuer refuses (CA-10):
- A public key it certified before for another identity. The identity of a certificate is its type and name, but the login and the upload certificate of one user key are one identity, by its Key ID. So a host key cannot become the key of another host or a user key, and a machine key cannot become a server key.
- An ssh key in a KRL, and the key of a revoked X.509 certificate.
- A request authorised by a machine certificate whose serial is in a CRL, that has expired, or that it never issued.
- A renewal of an X.509 certificate for a key it certified before (CRT-3), and a renewal of an identity the system does not hold: see [Renewals](#renewals).
- A manager request more than 5 minutes off its clock, or whose nonce it has seen: see [Manager requests](#manager-requests).
- A session request that fails one of its checks, and a renewal or a revocation of the key of a session certificate: see [Session certificates](#session-certificates).

A revocation is authorised by `console` or a manager key, never by a machine certificate.

## Revocation lists
Lists never expire, and nothing is ever taken off them (REV-1). Every revocation writes them all again, each through a rename, with the CRL Number and the `krl_version` one higher than the last.

- **`crl.pem`**: the CRL of the root, as it came from the vault, followed by one CRL per intermediate, signed by it, with the serials it issued that are revoked, `nextUpdate` 9999-12-31 23:59:59 and the CRL Number of the issuer, the same for all of them. apt, curl and nginx check the whole chain, so they need all of them.
- **`host.krl`** and **`user.krl`**: written by `ssh-keygen -k`, each with the revoked public keys of its kind and the `krl_version`. A key is revoked by its public key (REV-3), so every certificate for it is revoked, one of the standby CA too. A host key goes into the host KRL, a login or upload key into the user KRL; the key of a session certificate never goes into a KRL. With nothing revoked a KRL is empty, but always there.

Check them with:
```
openssl crl -noout -text -in crl.pem
ssh-keygen -Q -l -f host.krl
ssh-keygen -Q -f user.krl ~/.ssh/id_ed25519_sk-cert.pub
```

`openssl crl` shows the first CRL of the file only, that of the root.

## Issuance log
The issuance log, `log`, has one entry per issue and per revocation (AUD-1), and one per manager request the issuer carried out, one line each, in the format of [hd-base](hd-base.md#issuance-log): the canonical JSON of the entry, with `number`, `time`, `event` and `prev`, the hash of the entry before. The issuer adds:

| Field | `issue` | `revoke` of an X.509 certificate | `revoke` of an ssh key |
| --- | --- | --- | --- |
| `type` | `machine`, `server`, `host`, `login`, `upload` or `session` | the type of the certificate | `host-key` or `user-key` |
| `name` | the full name, or for `login`, `upload` and `session` the Key ID | the name of the certificate | the name of the first certificate of the key |
| `principals` | ssh only: the principals | | |
| `serial` | X.509: in lower-case hex; ssh: in decimal, as `ssh-keygen -L` and sshd print it | the serial | |
| `fingerprint` | what a report names the certificate by: X.509 its serial; ssh the SHA-256 of the certificate blob in lower-case hex, the base64 of the `-cert.pub` file decoded | the same | |
| `key` | the fingerprint of the public key, `SHA256:` and base64 as `ssh-keygen -l` prints it; for X.509 that of its DER SubjectPublicKeyInfo | the same | the same |
| `public_key` | ssh only: the public key | | the public key |
| `krl` | | | `host` or `user` |
| `issuer` | X.509: the serial of the intermediate; ssh: the fingerprint of the CA key | X.509: the intermediate | |
| `not_before`, `not_after` | the validity, Unix timestamps | | |
| `authorised_by` | `console`, `machine:<serial>` or `manager:<fingerprint>` | `console` or `manager:<fingerprint>` | the same |
| `system` | the full name of the system the certificate belongs to; left out for the keys of the owner and the session keys | | |
| `signed_by` | `session` only: the fingerprint of the FIDO2 key that signed the session request | | |
| `counter` | `session` only: the FIDO signature counter of that signature | | |

A manager request the issuer carried out is an entry with `event` `request`, written before the issues and revocations it led to, which name the same manager key:

| Field | |
| --- | --- |
| `kind` | `enrol`, `enrol-key`, `cut-off` or `revoke-key` |
| `name` | `enrol` and `cut-off`: the full name of the system |
| `key_id` | `enrol-key` and `revoke-key`: the Key ID of the FIDO2 key |
| `roles`, `replace` | `enrol`: the roles of the system and whether it cut off its certificates first |
| `nonce` | the nonce of the request; the issuer refuses a request whose nonce is in the log |
| `signed` | the time of the request, when the manager signed it |
| `authorised_by` | `manager:<fingerprint>`, the key that signed it |

The library also gives every certificate of a name with its state, `valid`, `expired` or `revoked`.

### The list of hosts
`GET /hosts` answers the short names of the hosts of the estate, as `text/plain; charset=utf-8`, one per line, sorted, each once (CA-16): the short principal of every `host` certificate in the log that is valid now, neither expired nor revoked, its key not in the host KRL. A host certificate has the full and the short name as principals; the list takes the one that is a host name of one label, `[a-z0-9]([a-z0-9-]*[a-z0-9])?`, and leaves out a principal that is not, so the list never carries anything else into an ssh config. The keys of the owner, the upload certificates and the session certificates are not hosts. `ca` is in it, with the host certificate of `hd-ca init`, and so is `repo-dev`, which has a host certificate of its own.

A host certificate expires without a log entry, so the list is made from the log at each request, with the lock of the state folder held so the last entry is never read in part; every system asks for it once every 15 minutes, with the revocation fetch of hd-base, which writes it to `/etc/hyprdebian/ca/hosts` for the tab completion of bash (SSH-19). A log that cannot be read answers 500 and a line in the journal.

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
issued = issuer.issue_x509("machine", "desk.example.net", csr_pem, "console")
issued = issuer.issue_host("desk.example.net", public_key, "machine:" + serial)
issued = issuer.issue_login("erik", "fido-a", public_key, "manager:SHA256:...")
issued = issuer.issue_upload("erik@fido-a", public_key, "manager:SHA256:...")
issuer.revoke_certificate(serial, "manager:SHA256:...")
issuer.revoke_key(public_key, "manager:SHA256:...")
issuer.certificates("desk.example.net")
issued = issuer.renew(machine_serial, "machine", csr_pem)   # a renewal, see Renewals
issued = issuer.session(machine_serial, signed)            # a session certificate
answer = issuer.request(request, "SHA256:...")             # a verified manager request
```

An issue returns `Issued`: `certificate`, the PEM of the certificate and its intermediate, or the line of the ssh certificate, and `entry`, its entry in the log. A revocation returns its entry, or `None` when it was revoked already. The library raises `RefusedError` for a refusal of the rules, `IssuerError` for anything else it cannot do, and `hyprdebian.issuance.LogError` when the chain of the log is broken.

## Setting up ca: hd-ca init
The offline vault is opened only on the live ISO with the network unplugged (VLT-2), never on `ca`. What the issuer takes from it leaves the session as the export, `issuer.age` on the plain stick, which `hd-ca vault export` writes, see [Offline vault](../HyprDebian/Offline%20vault.md#init): a tar.gz of `root.pem`, `root-crl.pem`, every intermediate with its key, the online ssh CA keys `host-ca` and `user-ca` with their `.pub` files, and the `.pub` files of the standby keys for the anchors. Never `root.key` or a standby private key. `age -p` encrypts it under a passphrase of this one transfer: left empty, `age` makes one of 10 words and prints it, and the owner writes it down, takes it to the console of `ca`, and throws it away after `hd-ca init`. The vault passphrase is never typed on `ca`. The passphrase guards the private keys while they are on the plain stick, also in what a flash stick keeps of a deleted file; they are on `ca` anyway (CA-7).

`ca` is installed fresh from a 2.0 ISO, with the host name `ca` and the estate domain of the vault as `domain` of `hd-network`. The fresh system has no source of the HyprDebian repository, and the repository of the estate serves nothing before its own enrolment, which needs `ca`, so the package comes from the plain stick too. Then, on its console, with the plain stick at `/mnt/transfer` holding the export, `hd-ca_<version>_all.deb` of the build and the public keys of the managers in a file, one per line:
```
sudo apt-get install /mnt/transfer/hd-ca_<version>_all.deb
sudo hd-ca init /mnt/transfer/issuer.age --manager-keys /mnt/transfer/manager_keys
sudo hd-harden --ufw
```

It checks the host name, the domain of the system, the manager keys, the Ed25519 host key, and that the issuer has issued nothing yet, so it runs once; then `age -d` asks for the passphrase of the export, decrypts it in memory, never on a disk, and it checks that the root of the export is for the domain of the system and that the export holds nothing but the files above. Then (CA-15):
1. The issuer takes `root.pem`, `root-crl.pem`, every intermediate and the online ssh CA keys `host-ca` and `user-ca` into its state folder.
2. The manager keys go into `manager_keys` of the key `hd-ca` of `/etc/hyprdebian/config.json` (ENR-12).
3. The certificates of `ca` itself, authorised by `console`: a new machine key and certificate in `/etc/hyprdebian/ca/machine/` (`key.pem`, `certificate.pem`, root 0600), a new server key and certificate in `/var/lib/hd-ca/server/`, and a host certificate for `/etc/ssh/ssh_host_ed25519_key` in `/etc/ssh/ssh_host_ed25519_key-cert.pub`. The owner at the console is the approval: `ca` is the only system that certifies itself.
4. The anchors in `/etc/hyprdebian/ca/`, as enrolment installs them on every other system: `estate-root.pem`, `host-ca.pub` and `user-ca.pub` (the online and the standby key), and the lists `crl.pem`, `host.krl` and `user.krl`.
5. It enables and starts `hd-ca.service`, and prints `https://ca.<domain>/`.

That leaves `ca` without a source of the repository, an agent or hardened ssh. Once `repo`, `dash` and the first manager are enrolled, `hd-manager enrol ca` on the manager does the rest of an enrolment: `ca` holds every certificate of its roles, so `enrol` makes no keys and sends nothing to the issuer, and links it to the repository with its keyring and hardens ssh after a login with a certificate (ENR-8), see [hd-manager](hd-manager.md#enrolment) and [New Estate](../Procedures/New%20Estate.md).

After the yearly renewal of the intermediate, `hd-ca update` takes the new intermediate and the CRL of the root from the export of that session, under a new passphrase, and reloads the service:
```
sudo hd-ca update /mnt/transfer/issuer.age
```

It refuses an export of another root, and a CRL of the root older than the one the issuer has. After an issuer compromise `ca` is installed fresh instead, and `hd-ca init` runs again.

## The service
`hd-ca.service` runs `hd-ca serve` on port 443, with Python's `ssl` and no proxy in front (TLS-2): TLS 1.3 only, with the server certificate of `ca` in `/var/lib/hd-ca/server/`. It asks every client for a certificate without requiring one, one port for everything, and checks one that is given against the X.509 root and every CRL of the combined CRL file: a revoked, expired or foreign certificate, or one without `clientAuth`, fails the handshake. The intermediates are not trusted on their own: a client sends its own with its certificate.

| Request | | |
| --- | --- | --- |
| `GET /crl.pem`, `/host.krl`, `/user.krl`, `/log` | anyone, no client certificate | The combined CRL file, the KRLs and the issuance log, as in the state folder (CA-11). |
| `GET /hosts` | anyone, no client certificate | The short names of the hosts of the estate, see [The list of hosts](#the-list-of-hosts) (CA-16). |
| `POST /renew` | a machine certificate | A renewal, see [Renewals](#renewals). |
| `POST /session` | a machine certificate, and a signature of a FIDO2 key of the owner | A session certificate, see [Session certificates](#session-certificates). |
| `POST /request` | a manager key | A manager request, see [Manager requests](#manager-requests). |

Everything else is 404. A POST answers JSON: the answer with 200, or `{"error": "<reason>"}` with 400 for a malformed body or something the issuer cannot do, 403 for a refusal, 411, 413 for a body over 64 KiB, or 500 when the issuer fails. Every renewal, session request and request writes one line in the journal with the address of the caller, the machine certificate or manager key behind it, and what the issuer issued, revoked or refused, with the check that refused it (AUD-5):
```
journalctl -u hd-ca.service
```

Each connection is served in a thread of its own, at most `max_connections` at the same time; one more is closed at once, without a thread or a line in the journal. The TLS handshake runs in the thread of the connection, never in the accept loop: every read and write, of the handshake too, times out after `read_seconds`, and the connection is shut down `connection_seconds` after it was accepted, whatever it is doing (EST-8), as hd-dashboard does. A failed handshake, a timeout or the deadline give one line in the journal, no traceback.

The service takes a new TLS context, with the CRL file and the server certificate as they are, on `systemctl reload hd-ca.service`, which the revocation fetch and the renewal of hd-base send, and at once after every manager request that changed the lists: a cut-off system cannot renew anything from that moment (REV-8). When the new context cannot be made, the old one stays and the journal says why.

The unit runs as root, the owner of the state folder and the CA keys in it, with no capability but binding to port 443 (`CapabilityBoundingSet=CAP_NET_BIND_SERVICE`), so it reads and writes only files of root. `ProtectSystem=strict` leaves `/var/lib/hd-ca` the one folder it may write; it has its own `/tmp`, no home folders, no devices, the system calls of `@system-service` and the address families of IPv4, IPv6 and Unix sockets. `ConditionPathExists` keeps it from starting before `hd-ca init`. `hd-harden --ufw` lets port 443 in from the local networks alone; nothing listens on port 80 (TLS-1).

### Settings
The settings are the key `hd-ca` of `/etc/hyprdebian/config.json`; a setting that is not there has its value from `/usr/share/hd-ca/defaults.json`.

| Setting | Default | |
| --- | --- | --- |
| `listen` | `0.0.0.0` | The address to listen on. |
| `port` | `443` | The port. |
| `read_seconds` | `10` | The timeout of every read and write, 0 for none. |
| `connection_seconds` | `30` | The deadline of a connection, handshake included, 0 for none; not below `read_seconds`. |
| `max_connections` | `64` | The most connections served at the same time. |
| `manager_keys` | `[]` | The public keys of the managers, each as one line of a `.pub` file, that may sign requests. `hd-ca init` sets them. They are never signed by the CA (RULE-8). |

Change them with `hd-config-update`, which replaces the key as a whole, so the manager keys go with it, and restart the service:
```
sudo hd-config-update hd-ca '{"max_connections": 32, "manager_keys": ["ssh-ed25519 AAAA... mgr"]}'
sudo systemctl restart hd-ca.service
```

## Renewals
`POST /renew` renews a certificate without anyone present, for a system proven by its current, unrevoked machine certificate as client certificate, and only for an identity the system already holds (CA-8, CRT-3). The system is the one the issuance log names for the serial of that certificate. The body names the type and the key:
```
{"type": "machine", "csr": "-----BEGIN CERTIFICATE REQUEST-----\n..."}
{"type": "host", "public_key": "ssh-ed25519 AAAA..."}
```

| Type | Body | Issued when |
| --- | --- | --- |
| `machine` | `csr` | always, for a key the issuer never certified: a new key at every renewal |
| `server` | `csr` | the system holds a server certificate that is not revoked; also a new key |
| `host` | `public_key` | the key is that of a host certificate of the system that is not revoked: the same key |
| `upload` | `public_key` | the key is that of an upload certificate of the system, or of a FIDO2 key of the owner that is not revoked |
| `login` | `public_key` | the key is a FIDO2 key of the owner that a manager enrolled and nobody revoked |

The answer is `{"type": ..., "certificate": ..., "serial": ..., "not_after": ...}`: the PEM of the certificate followed by its intermediate, or the line of the ssh certificate. The login and upload certificates of the owner are what `hd-ssh-renew` asks for on a system with hd-desktop; every system with a valid machine certificate may ask for them, as they are worth nothing without the FIDO2 key. A system whose machine certificate expired or was revoked renews nothing: the handshake refuses it, and so does the issuer (CRT-6).

## Session certificates
`POST /session` gives a session certificate, see [ADR 0016](../adr/0016-one-touch-opens-the-estate-for-2-minutes.md): a login certificate of 2 minutes for an Ed25519 key that the desktop made in memory, on one touch of a FIDO2 key of the owner. It comes from a system proven by its current, unrevoked machine certificate, as a renewal does, through `hd-ssh-renew` of hd-desktop. That proves the machine, not the owner: the signature of the FIDO2 key, with the flag of its touch, is what the issuer takes as the owner's consent. The body is a session request in the format of [hd-base](hd-base.md#session-requests):
```
{"request": {"key_id": "rsq@fido-a", "public_key": "ssh-ed25519 AAAA...", "time": 1795000000},
 "signature": "-----BEGIN SSH SIGNATURE-----\n..."}
```

`key_id` is the Key ID of the FIDO2 key, `public_key` the session public key and `time` when it was signed; the signature is made with `ssh-keygen -Y sign -n hd-session@<domain>` and the FIDO2 key over the canonical JSON of the request. The issuer signs the session certificate only when, in this order:

1. the signing key, read from the signature, is an `sk-ssh-ed25519@openssh.com` key;
2. it is the key of a login certificate of that Key ID, of the owner and not of a system, by the issuance log;
3. that key is not revoked;
4. the signature is made in the namespace `hd-session@<domain>`;
5. the user-presence flag of the signature is set: the key was touched;
6. `time` is at most 60 seconds off the issuer's clock;
7. the FIDO signature counter is above the last one logged for that FIDO2 key, if one is;
8. the signature verifies with `ssh-keygen -Y verify`, with that key, in that namespace, over exactly that request;
9. the session key is new: the issuer never certified it, for a session or anything else.

`ssh-keygen -Y verify` checks the signature with its flags and counter, but neither prints them nor refuses a signature without the flag of a touch: the issuer reads the flags and the counter from the signature. The counter of every session certificate is in the issuance log, and the last one per FIDO2 key is read from there, so a restart of the issuer forgets nothing; a refused request logs nothing. A refusal is 403, with the check that failed in the error and in the line of the journal; a malformed request is 400.

The session certificate has Key ID `session:<user>@<key name>`, which no login certificate can have, as a Key ID of a key of the owner has no `:`. Its only principal is the login name of the Key ID, its permits those of a login certificate (SSH-5), so no `permit-agent-forwarding`, and it is valid from 1 minute before it was signed, as far as the time of a request may be off, until 2 minutes after. The answer is `{"type": "session", "certificate": ..., "serial": ..., "not_after": ...}`. Its key is never renewed: `/renew` refuses it for every type. It is never put in a KRL: a revocation of it is refused, and neither a cut-off nor `revoke-key` of the FIDO2 key takes it, as it ends within 2 minutes; revoking the FIDO2 key stops any new one.

## Manager requests
`POST /request` carries out what only a manager may ask (CA-9): a request in the format of [hd-base](hd-base.md#ca-requests), signed with `ssh-keygen -Y sign` in the namespace `hd-ca` by a key of `manager_keys`. A signature in another namespace, such as that of a job, `hd-job`, is refused, and so is the reverse. The issuer refuses a request whose time is more than 5 minutes off its clock, or whose nonce it has seen: in its log, or in memory for one it refused. It writes every request it carries out into the log, then does it, all under the lock of the state folder.

| Kind | Fields | What the issuer does | Answer |
| --- | --- | --- | --- |
| `enrol` | `name`, `roles`, `replace`, `machine`, `server`, `host`, `upload` | Issues the certificates of a system for new keys: `machine` and `server` certificate signing requests, `host` and `upload` public keys, each or `null`. With a machine key it is a whole enrolment, which needs a host key too and is refused while the name holds any valid certificate, unless `replace`, which cuts them off first (ENR-9). Without one it adds the identities of a role added later to a system with a valid machine certificate, each refused when the system holds a valid one (ENR-8). Every key must be new to the system. | the certificates by type, `null` for those not asked, and with `replace` what the cut-off revoked |
| `enrol-key` | `key_id`, `public_key` | Issues the login and the upload certificate of a FIDO2 key of the owner, Key ID `<user>@<key name>`. A Key ID is used once: a replacement key gets a new one (REV-11). | `login`, `upload` |
| `cut-off` | `name` | Revokes every certificate of the system that has not expired: the machine and server certificates by serial, the keys of its host and upload certificates in the KRLs; the keys of the owner are not touched. Writes the lists at once and takes a new TLS context (REV-8). | `revoked`, `crl_number`, `krl_version` |
| `revoke-key` | `key_id` | Revokes the key of the owner with the Key ID in the user KRL (REV-11). | `revoked`, `crl_number`, `krl_version` |

## The steps of a vault session
`hd-ca vault` does the steps of a session of the offline vault on its folder, the mounted LUKS2 stick on the live ISO, see `man 8 hd-ca` and [Offline vault](../HyprDebian/Offline%20vault.md) for the procedures around them. It uses the same functions of the library for X.509, `sign_certificate` and `sign_crl`, so the root signs an intermediate as an intermediate signs a certificate.

| Step | What it does |
| --- | --- |
| `init <vault> --domain <domain>` | A new offline vault: the root (P-384, 20 years, `pathlen` 1, the name constraint `permitted;DNS:<domain>` and `excluded;IP:0.0.0.0/0.0.0.0` and `IP:::/::`), its first CRL, the first intermediate (P-384, 2 years, `pathlen` 0), and the online and standby ssh host CA and user CA keys (Ed25519, no passphrase). |
| `show <vault>` | The domain, the root with its SHA-256 fingerprint, the CRL of the root, the intermediates, the fingerprints of the ssh CA keys, and the keys of the repositories with the file of the package of the keyrings. |
| `renew <vault>` | A new intermediate; those that have expired are removed. |
| `break-glass <vault> --user <user> --key-name <name> <key.pub>` | A login certificate of 1 week from the standby user CA key, Key ID `<user>@<name>/break-glass`, the permits of a login certificate of the issuer. |
| `compromise <vault>` | A new CRL of the root that revokes every intermediate of the offline vault, a new intermediate, and new online and standby ssh CA keys. |
| `anchors <vault> <folder>` | `estate-root.pem`, `host-ca.pub` and `user-ca.pub`, each `.pub` with the online and then the standby key, for the first manager, and when the vault has the keys of the repositories, the stored package `hd-archive-keyring_<version>_all.deb`, byte for byte, which the manager pushes until it has the package itself. Refused when the vault has the keys of the repositories but no package, as after a restore from paper until both have a new subkey. |
| `check <vault> [--same <other> \| --part-of <other>]` | The manifest, and the comparison with a copy or a vault restored from paper; `--part-of` leaves out `repository/keyring-version` of the vault, which is no key. |
| `export <vault> <folder>` | The export for the issuer on `ca`, `issuer.age` (0600): a tar.gz of `root.pem`, `root-crl.pem`, the intermediates with their keys, the online ssh CA keys and the `.pub` files of the standby keys, encrypted with `age -p -a` under a passphrase of this one transfer, which `age` makes when it is left empty. Never `root.key` or a standby private key; an existing file is never overwritten. |
| `paper <vault> <folder>` | The paper copy: a tar.gz of `root.key`, `root.pem`, `root-crl.pem`, the standby ssh CA keys and the OpenPGP primary keys of the repositories, `repository/<name>/primary.pgp`, encrypted with `age -p -a`, as `paper.age`, `paper.txt` (numbered lines with a check of 4 hex digits each), QR codes of 10 lines (`paper-<n>.png`) and `paper.html`. |
| `repo-init <vault>` | The OpenPGP primary keys of `repo` and `repo-dev` (Ed25519, certify only, no expiry date), each with a first signing subkey of 1 year (Ed25519, sign only), in `repository/<name>/`: `primary.pgp`, the secret primary alone, `keyring.pgp`, the public keyring, and `subkeys/<fingerprint>.pgp`, and the first package of the keyrings, `repository/hd-archive-keyring_1_all.deb`. Refused when the vault has them. |
| `repo-subkey <vault> <repo\|repo-dev>` | A new signing subkey of 1 year and the next package of the keyrings; the secrets of subkeys that have expired or are revoked are removed. After a restore from paper the vault has no keyring: it is made from the primary key, with the new subkey alone, and the package waits until both repositories have one. |
| `repo-revoke <vault> <repo\|repo-dev> <fingerprint> [--yes]` | Revokes a signing subkey as compromised, removes its secret and builds the next package of the keyrings; asks for the name of the repository to be typed. |
| `repo-export <vault> <repo\|repo-dev> <folder>` | The export for the repository host, `<name>-signing.age` (0600): a tar.gz of `keys.pgp`, the public keyring and the valid secret subkeys, never the primary key, and the stored package `hd-archive-keyring_<version>_all.deb`, byte for byte, encrypted with `age -p -a` under a passphrase of this one transfer; `hd-repo-key import` of [hd-repo](hd-repo.md#the-signing-subkeys) takes it. The same package goes unencrypted next to it (0644), as it holds only public keys, for `hd-manager push-keyring` after a revocation; the export of the other repository in the same session finds the same file there, and another file of that name is refused. |
| `restore <folder> <file>... [--keyring-version <n>]` | A vault of the keys of a paper copy, from the typed text, `paper.age` or photos of the QR codes (`zbarimg`), with its manifest. A paper copy with the keys of the repositories needs the version of hd-archive-keyring on the systems, which it asks for unless `--keyring-version` gives it, and keeps in `repository/keyring-version` until the next package, one higher. |

The steps that change a keyring build the package [hd-archive-keyring](hd-archive-keyring.md) with `dpkg-deb`: the two keyrings in `/usr/share/keyrings` and its man page, with the control file and the man page of `/usr/share/hd-ca/keyring/` (`keyring/` of the package folder when `hd-ca` runs from the repository), the version one higher than the last, the time of the step on every file, and no maintainer script. The offline vault keeps the latest in `repository/`, and nothing builds the same version again. Before a step changes anything it checks that `dpkg-deb` and that data are there.

Every step checks the manifest `SHA256SUMS` of the offline vault first and refuses one that does not match: a file changed, missing, or not in it, a symlink, anything but plain files and folders; `lost+found` of the file system is left out. A step that changes the offline vault appends a line to `history` and writes the manifest again. The private keys are 0600, the folder 0700; temporary files of openssl are in a temporary folder, in memory on the live ISO, and gone when the command ends.

The files of the offline vault that the issuer takes have the names of its state folder: `root.pem`, `root-crl.pem`, `intermediates/<serial>.pem` and `.key`, `host-ca`, `user-ca`, so the export holds them under the same names and `hd-ca init` gives them to `setup`, `add_intermediate` and `set_ssh_ca` as they are. `hd_ca_vault.Export` reads an export into memory and refuses any other file in it, `root.key` and the standby private keys first. The steps of the repositories run `gpg` in a gpg home in a temporary folder of the vault, with `--faked-system-time` at the clock of the step, and remove it when they end; the vault holds the keys as exported files. The export, the paper copy and `restore` need `age`, the paper copy and `restore` also `qrencode` and `zbarimg`, the steps of the repositories `gpg`, `gpg-agent` and `dpkg-deb`, which the live ISO has; hd-ca depends on `age` alone, as `ca` never makes a paper copy.

## Tests
```
cd packages/hd-ca
make test
```

The tests need `ssh-keygen`, `openssl` and `curl`, and take the `hyprdebian` modules from `../hd-base/lib`. They make a test vault in a temporary directory with `openssl` and `ssh-keygen`, a root for `hdtest.internal` with its CRL, intermediates and ssh CA keys, check that a certificate read back keeps every extension, its DER and its signature, and check each certificate type with `openssl verify` against the test root and with `ssh-keygen -L`; the combined CRL with `openssl crl`, `openssl verify -crl_check_all` and `curl --crlfile` against a local TLS server, which it refuses once its certificate is revoked; the KRLs with `ssh-keygen -Q`, also for a certificate of a standby CA; the refusals of the rules; the session certificates, on signatures of the fake FIDO2 key of `packages/hd-base/tests/sk_fixture.py`, with `ssh-keygen -L` and the log entry, and each check of a session request: a key that is no FIDO2 key, one not enrolled with the Key ID or only with an upload certificate, a revoked login certificate, another namespace, another request or a forged signature, the flags without the touch, a time 62 seconds off and 60 seconds off, a counter not above the last one, also on a new issuer on the same state, a session key certified before, a revoked or unknown machine certificate, malformed requests, a renewal and a revocation of the session key, and that it is never in the KRL; and that an edited or removed entry of the log is found.

`tests/test_vault.py` makes an offline vault with `hd-ca vault init` in a temporary directory and checks the root, the intermediates and the root CRL with `openssl`, the name constraint with a certificate outside the domain, that the issuer of the library takes over the files of the offline vault and signs with the newest intermediate, the renewal and the removal of expired intermediates, the manifest and the comparison of copies, the break-glass certificate with `ssh-keygen -L` and a login to an `sshd` of the user on a free port that trusts only the standby user CA, the compromise with `openssl verify -crl_check`, the export (what it holds and never holds, the anchors from it, the refusal of an archive with `root.key`, a standby private key or another file, and an export made with `age -p` in a pseudo terminal under the passphrase `age` makes, decrypted with it and refused with another), the keys of the repositories (the primary only certifies and the subkey only signs, a rollover, a revocation, the export with what it holds and never holds, the export archive with `keys.pgp` and the stored package byte for byte for both repositories, the package next to it and another file there refused, the package of the keyrings with `dpkg-deb -f` and `-c` (the two keyrings and the man page, nothing secret, no maintainer script, a new version at each step, only the latest kept, two refused, nothing changed without `dpkg-deb`), the package of the anchors byte for byte, without loose keyrings, the summary, the primary keys on paper, a restore with the version of the package, given or asked, and the keyring made from the primary key after it, and the commands), and the paper copy: the archive, the checks of typed lines and the QR codes, and a paper copy made with `age -p` in a pseudo terminal and restored from the text and from the QR codes. The login test is skipped without `/usr/sbin/sshd`, the export with `age` without `age`, and the paper copy test without `age`, `qrencode` or `zbarimg`.

`tests/test_service.py` makes an offline vault with `hd_ca_vault` and runs `hd-ca init` on its export, not encrypted, with the anchors, the server certificate, the host key and the configuration in the temporary directory, then runs the service on a free port of localhost in a thread. It checks the files and modes of `init`, that the key of the root never reaches the issuer, the certificates of `ca` with `openssl verify` and `ssh-keygen -L`, and its refusals: another host name, another domain, bad manager keys, a missing export and a file that is not one, a second run; `hd-ca update` with a new intermediate, an export of another root, and before `init`; the open reads with Python's `ssl` and `curl --cacert`, a client limited to TLS 1.2 refused; the list of hosts: its content type, `ca` and the hosts enrolled, a renewed host once, a host cut off, a host key in the host KRL, the keys of the owner and the upload certificates left out, a host certificate expired on an issuer whose clock is 13 weeks ahead, principals in the log that are no host label left out, and a log cut off that answers 500; each type of renewal and its refusals (the same X.509 key, a server or host certificate the system does not hold, the upload key of another system, a key nobody enrolled, no client certificate, the server certificate of `ca`, a certificate of another root, a revoked and an expired machine certificate); a session request over mTLS with its answer, log entry and line of the journal, refusals that name their check in the error and the journal, a counter refused after a restart of the service, no client certificate, malformed requests and a Key ID that never reaches the journal, `/renew` of the session key, and a cut-off and `revoke-key` that leave the session key out of the KRL; each kind of request with its log entries and lines of the journal, the refusals of `enrol` with and without `replace`, `enrol-key`, `revoke-key` and `cut-off`; a request 301 seconds off the clock, a nonce seen before (also after a restart, from the log), a signature in the namespace `hd-job` and a key that is not a manager key; the deadline of a connection that never starts its handshake, the read timeout in the handshake, the cap on connections, a reload with a new server certificate and one that keeps the old context; and the settings.
