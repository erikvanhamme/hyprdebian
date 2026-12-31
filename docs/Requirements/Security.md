# Security: requirements

The security requirements of HyprDebian from 2.0 on: the threat model, the rules that follow from it, and the design per area. The owner accepted them on 2026-12-14, with the decisions of [§18](#18-decisions-made-with-the-spec). The requirement IDs (CA-12, EST-4, …) are the ones the code, the tests, the man pages and the other docs refer to; [Estate management](Estate%20management.md) holds the requirements of the agents, the dashboard and the managers that this page does not change, and [Estate security](../HyprDebian/Estate%20security.md) is the overview for the owner.

The spec was written in the security effort of 2.0, whose tickets made the decisions; a "ticket NN" in the text names the ticket a decision came from. The tickets themselves are not kept.

The terms are those of the [Glossary](../HyprDebian/Glossary.md): estate, estate domain, Estate CA, issuer, machine certificate, enrolment, role, cut-off, offline vault, firmware key pin, managed system, dashboard, manager, manager key, agent, report, job. The keys K01–K31 and the HTTP channels H1–H9 are those of the [Key inventory of 1.x](Key%20inventory%20of%201.x.md) the effort started from; [§17](#17-what-happens-to-each-key-and-channel) says what became of each of them. K32, the pool keys, was added there with [§21](#21-data-pools).

Each requirement has an ID and is marked:

- **[2.0]**: to build for 2.0.
- **[done]**: built in 1.x already, by the ticket named; it stays valid in 2.0.
- **[2.36]**: added after 2.0 with [ADR 0015](../adr/0015-data-pools-encrypted-at-the-root.md), and built in 2.36.
- **[2.43]**, **[2.44]**: added after 2.0 with [ADR 0016](../adr/0016-one-touch-opens-the-estate-for-2-minutes.md), and built in 2.43 (the issuer, hd-ca 0.8) and 2.44 (the desktop). A requirement of 2.0 that ADR 0016 changed carries both markers, as **[2.0, 2.44]**.

## Contents

1. [Scope](#1-scope)
2. [Threat model](#2-threat-model)
3. [Rules](#3-rules)
4. [The estate domain and names](#4-the-estate-domain-and-names)
5. [The Estate CA and the issuer](#5-the-estate-ca-and-the-issuer)
6. [The offline vault](#6-the-offline-vault)
7. [Certificates, lifetimes and rotation](#7-certificates-lifetimes-and-rotation)
8. [HTTPS everywhere](#8-https-everywhere)
9. [ssh](#9-ssh)
10. [The build chain](#10-the-build-chain)
11. [Estate management](#11-estate-management)
12. [Revocation and the cut-off](#12-revocation-and-the-cut-off)
13. [Enrolment, bootstrap and the upgrade from 1.x](#13-enrolment-bootstrap-and-the-upgrade-from-1x)
14. [Audit and the dashboard as a target](#14-audit-and-the-dashboard-as-a-target)
15. [Boot and firmware](#15-boot-and-firmware)
16. [Backups, homes and the dashboard: done in 1.x](#16-backups-homes-and-the-dashboard-done-in-1x)
17. [What happens to each key and channel](#17-what-happens-to-each-key-and-channel)
18. [Decisions made with the spec](#18-decisions-made-with-the-spec)
19. [Packages touched](#19-packages-touched)
20. [ADRs](#20-adrs)
21. [Data pools](#21-data-pools)

## 1. Scope

HyprDebian 2.0 is the current dev branch plus this security work. It replaces trust on first use, hand-copied key lists, bearer tokens and plain HTTP in the estate with one Estate CA, certificates for every system and service, and revocation that reaches the whole estate within an hour.

- **SCOPE-1** [2.0] Every 1.x machine moves to 2.0 in place, without a reinstall. A one-time enrolment per machine, approved by the owner on a manager, is acceptable.
- **SCOPE-2** [2.0] No password is typed per ssh connection. The owner's FIDO2 key costs a touch instead (SSH-6).
- **SCOPE-3** [2.0] Nothing outside the estate: no cloud KMS, no internet CA, no online vault. The Debian mirrors are the one outside source, checked against the public CAs of `ca-certificates` and Debian's own keys.

Out of scope, from the map:

- Unattended unlock of encrypted pools (TPM2, network unlock): the passphrase of the rpool stays typed at the console. The data pools unlock with their pool keys from the rpool once it is open (STOR-3).
- Remote unlock over IPMI or a BMC; the BMC NIC stays off.
- An anti-evil-maid check with the TPM (for example a TOTP sealed to PCR 7).
- Central storage of passwords: ZFS passphrases, BIOS passwords and recovery passwords are never collected in one place. The sealed copy of the vault passphrase (VLT-6) is the one deliberate exception. The printed pool keys next to the paper copy of the vault (STOR-4) are keys, not passwords, and each is of use only with a drive of its pool.
- Online or cloud services for keys or certificates.
- A restricted diagnostic role for helpers (ticket 09, wontfix): a helper runs as the owner.

## 2. Threat model

### Assets

The private keys that let their holder run code as root on other systems: the repository keys (K18, K19), the build server's upload key (K17), the commit signing keys (K21), the manager keys (K23), the owner's ssh login (K15 today), the Estate CA's keys (new); and the data of the systems themselves, on disk, in backups and on tape.

### Threats in scope

| | Threat | What protects against it in 2.0 | What is left |
| --- | --- | --- | --- |
| a | A compromised device on the LAN | TLS 1.3 with the Estate CA on every estate service, nothing on port 80 (§8); ssh host certificates instead of trust on first use (§9); signed jobs (ADR 0001) and signed repository indices | The live ISO's ssh login (`user`/`live`) during an install (ENR-13); the dashboard pages and API stay readable by anyone on the LAN (EST-7) |
| b | A stolen or lost laptop | Encrypted rpool, as now; a cut-off (§12) ends its certificates within an hour; its FIDO2 key handles are useless without the token, and a lost token is one `revoke-key` | Whatever the laptop held in plaintext while unlocked |
| c | One compromised estate machine, whose damage must not spread | Keys made on their machine and never shared (ADR 0006); no estate-wide Secure Boot keys (§15); the upload key reaches only a forced command, out of reach of the signing user (§10); a cut-off removes the machine from every other system's trust | A VM host holds its VMs: root on `vmhost` holds `ca`, `repo`, `repo-dev`, `build` and `dash` (accepted, see ACC-3) |
| d | A helper (an AI agent running as the owner) that is wrong or misled | One touch of the owner's FIDO2 key per window of 2 minutes for new ssh connections (SSH-6); the owner-only tier of the skill; the prompts of Claude Code | A reflex touch; for 2 minutes after a touch, new connections to every host (SSH-5, ADR 0016); and per host, the window of the SSH-11 masters |
| e | Physical tampering with a host, or a drive taken out of it or leaving the house | BIOS passwords, Secure Boot with per-machine keys, encrypted rpools (as now) and data pools, with their pool keys on the rpool (§21); the firmware key pin on the dashboard (§15) | The pin sees tampering only after the fact, and cannot warn before the rpool passphrase is typed (BOOT-7); a drive that held plaintext before its pool was encrypted, until it is wiped (STOR-5) |

State-level attackers are out of scope.

### Accepted risks

- **ACC-1** Root on a running machine can sign boot images with its db key, for good (ticket 03). Secure Boot guards against offline tampering only.
- **ACC-2** The live ISO keeps its ssh login `user`/`live` and host keys made at each boot (ticket 13).
- **ACC-3** A VM host is the trust boundary of its VMs. Once every VM runs on `vmhost`, root on `vmhost` holds the issuer, the repository keys' subkeys, the upload key and the dashboard. Compromise of `vmhost` follows the issuer-compromise path (CA-12).
- **ACC-4** The issuer's online keys have no passphrase; they are protected at rest only by the encryption of the VM host: its rpool, or the data pool that holds the disk of `ca` (ticket 05, STOR-1).
- **ACC-5** A compromised dashboard can blind the owner, hold back jobs and reports, and read every report (ticket 24, AUD-7).
- **ACC-6** Firefox would accept a public certificate for an estate name; the dashboard pages only read (ticket 10).
- **ACC-7** Packages can be downloaded by any machine on the LAN, a cut-off one included: the repository has no client certificates (REV-9).
- **ACC-8** A loss of both vault places, home and work, at once (ticket 24).
- **ACC-9** Running sessions and `ControlMaster`s of a revoked ssh *client* to a cut-off host are not ended (REV-8).
- **ACC-10** A process of a member of the group `sudo` reads the pool keys in `/etc/hyprdebian/hd-base/pool-keys/` without a password, as group permissions need no `sudo`, so the owner's `hd-backup` backs them up (STOR-2, STOR-4). A pool key is of use only together with a drive of its pool.

## 3. Rules

These hold across every area; the ADRs of §20 record the ones that need a reason.

- **RULE-1** [2.0] A key is made on the machine that uses it, never leaves it, and is certified centrally with a limited lifetime (ADR 0006). The exceptions are keys whose loss is very costly; their private parts live only in the offline vault.
- **RULE-2** [2.0] No online service holds private keys of other machines.
- **RULE-3** [2.0] No plain HTTP anywhere in the estate, the Debian mirrors included. Loopback is the only exception (CUPS on `localhost:631`) (ADR 0009).
- **RULE-4** [2.0] Every enrolment, of a new machine or of a 1.x machine upgrading, is approved by the owner on a manager. Without that approval a machine gets no certificate.
- **RULE-5** [2.0] Cutting a machine off is one action at the centre and takes effect across the estate within an hour (ADR 0010).
- **RULE-6** [2.0] A missing or stale revocation list never rejects a valid certificate; with the issuer down a system keeps its last lists.
- **RULE-7** [2.0] Neither the live ISO nor the installer holds or installs any key or trust anchor; trust anchors reach a machine only by a push from a manager after a fingerprint check on the console.
- **RULE-8** [2.0] The trust lists that stay by hand stay outside the CA: `manager_keys` (K24) and `allowed_signers` (K22). The issuer can never make a manager or a commit signer.

## 4. The estate domain and names

- **DOM-1** [2.0] The estate domain is the key `domain` of `hd-network` in `/etc/hyprdebian/config.json`, next to `interfaces` and `bridges`, never in package files. `hd_network.py` checks it (a valid domain name, lower case) and keeps it when it rewrites the key.
- **DOM-2** [2.0] The installer sets it through the hd-network tools; its default answer stays the one in `scripts/defaults.sh`. On upgrade the postinst of hd-base fills it once from `hostname -d` when it is missing; after that the config is the source.
- **DOM-3** [2.0] The anchors switch on estate mode, not the domain: until enrolment has installed `/etc/hyprdebian/ca/estate-root.pem`, no estate ssh config, apt `CAInfo`/`CRLFile`, https `hyprdebian.sources` or estate URL is written, and the system behaves as a system outside an estate, even with a domain (ticket 15). Accepted: once a manager is enrolled, a plain ssh from it to a host not yet enrolled is refused; `enrol` still reaches it with its temporary `known_hosts`.
- **DOM-4** [2.0] Every estate HTTPS service is reached only by the full name of its machine: `https://repo.<domain>/` (with the ISO under `/iso/`), `https://repo-dev.<domain>/`, `https://dash.<domain>/`, `https://ca.<domain>/`. No aliases, no short names, no IP addresses.
- **DOM-5** [2.0] `hd-agent` and `hd-manager` build their default URL from the domain; the domain leaves their `defaults.json`.
- **DOM-6** [2.0] ssh certificates carry the short and the full host name as principals; X.509 certificates carry only the full name.

## 5. The Estate CA and the issuer

### Keys

- **CA-1** [2.0] One Estate CA with three keys under one policy: the **X.509 root**, the **ssh host CA** and the **ssh user CA**. No key signs for more than one of these (ADR 0008).
- **CA-2** [2.0] The X.509 root lives only in the offline vault, lasts 20 years and permits only the estate domain by a name constraint, with no IP addresses.
- **CA-3** [2.0] An **X.509 intermediate** signed by the root, `pathLenConstraint` 0, lasts 2 years and is replaced every year in a vault session, so two overlap.
- **CA-4** [2.0] The **online ssh host CA and user CA keys** live on the issuer. They do not expire and are replaced only after a compromise.
- **CA-5** [2.0] A **standby ssh host CA key and user CA key** live in the offline vault. Every system trusts them next to the online ones (`@cert-authority` and `TrustedUserCAKeys`). After a compromise of the issuer they sign until a new online key and a new standby key are made.

### The issuer

- **CA-6** [2.0] The issuer runs always on, in a dedicated VM `ca` on `vmhost`: nothing else runs there, one HTTPS port (443), ssh only for the owner with a user CA certificate. `ca` is a managed system like the others.
- **CA-7** [2.0] It holds the intermediate and the online ssh CA keys without passphrase, as root 0600 files.
- **CA-8** [2.0] Without anyone present it renews certificates of identities that already exist (same name, same role, same ssh key), for a system proven over mTLS by its current, unrevoked machine certificate.
- **CA-9** [2.0] It makes a certificate for a new identity (enrolment, a new role, a new FIDO2 key) only on a request signed with a key in its own `manager_keys`, as jobs are (ADR 0001). It performs a cut-off and a `revoke-key` on the same kind of request.
- **CA-10** [2.0] It never certifies a public key it has certified before for another identity, and never renews a key that a KRL revokes or a certificate whose serial a CRL holds.
- **CA-11** [2.0] It serves to anyone, over TLS without a client certificate: the combined CRL file, the host KRL, the user KRL and the issuance log (AUD-1).
- **CA-12** [2.0] **Issuer compromised** (`ca` or `vmhost`): the root revokes the intermediate from the vault and signs a new one; the standby ssh CA keys take over; new online and standby ssh CA keys are made. There is no separate offline cut-off.
- **CA-13** [2.0] **`vmhost` down**: an outage of up to 4 weeks breaks nothing on the desktops and laptops (lifetimes in §7). The planned path is restoring `ca` from its backup on another VM host with `hd-restore-vm`, keeping its name and keys; the fallback is signing the needed certificates by hand from the vault with the standby keys.
- **CA-14** [2.0] The backup of `ca` is kept off `vmhost`, on an encrypted backup drive or an encrypted tape (§16). The restore of `ca` on another VM host is tested once during the implementation.
- **CA-16** [2.46] It serves to anyone, over TLS without a client certificate, as the lists of CA-11, the list of hosts at `GET /hosts`: one short host name per line, sorted, each once, of every host certificate in the issuance log that is valid now, neither expired nor revoked. It is made from the log at each request, as a certificate expires without a log entry. A principal that is no host name of one label is left out, so the list can carry nothing else into an ssh config. Hosts only: the keys of the owner, upload and session certificates are not in it, nor systems outside the estate. It names no more than the log of CA-11 already does.

### `hd-ca init`

- **CA-15** [2.0] `ca` is installed fresh from a 2.0 ISO. `hd-ca init` on its console imports the intermediate and the online ssh CA keys from the export of a vault session (VLT-9), never from the vault stick itself, and the issuer's `manager_keys`; it then issues the certificates of `ca` itself locally (machine, host, server). The owner at the console is the approval; `ca` is the only system that certifies itself.

## 6. The offline vault

- **VLT-1** [2.0] The offline vault holds: the X.509 root, the standby ssh host CA and user CA keys, the OpenPGP primary keys of the repository and the dev repository, and a copy of the intermediate and the online ssh CA keys for the issuer, which reach `ca` by the export (VLT-9). Nothing else; no Secure Boot keys, no backup key.
- **VLT-2** [2.0] It is opened only on a machine booted from the live ISO with the network unplugged, about once a year: to replace the intermediate and, in the same session, the repository signing subkeys (BLD-2).
- **VLT-3** [2.0] It is two LUKS2 USB sticks (argon2id, a long passphrase), no hardware token (ticket 04). Stick 1 lives at home in the drawer, stick 2 at the owner's work.
- **VLT-4** [2.0] Inside the vault a `SHA256SUMS` manifest covers every file. Whenever stick 1 changes, a new copy is made, checked against the manifest and taken to work on the next working day; the stick it replaces comes home and is wiped with `cryptsetup luksErase`, then overwritten. This takes three sticks: home, work, and one in transit or waiting to be wiped.
- **VLT-5** [2.0] A paper copy of all long-lived vault keys (the X.509 root, the standby ssh CA keys, the primary keys of the repository and the dev repository), encrypted with `age -p` under the vault passphrase as base64 or QR codes, lives off-site apart from stick 2. It is made once, checked once by restoring a scratch vault from paper alone, and printed again only when a long-lived key changes.
- **VLT-6** [2.0] The vault passphrase lives in the owner's head and in a sealed written copy in a third place, neither at home nor at work (ADR 0012).
- **VLT-7** [2.0] Recovery after a lost or burnt home stick: fetch the work stick and make a new home copy from it.
- **VLT-8** [2.0] The procedures of a vault session (init, intermediate renewal, subkey renewal, break-glass certificate, issuer compromise) are documented as commands to type on the live ISO; the tools they need are on the ISO.
- **VLT-9** [2.0] The vault is never opened on `ca`, and the vault passphrase is never typed there. What the issuer takes (the root and its CRL, the intermediates with their keys, the online ssh CA keys, the public standby keys) leaves the session as an export on the plain stick, `hd-ca vault export`, encrypted with `age -p` under a passphrase of that one transfer that `age` makes; `hd-ca init` and `hd-ca update` decrypt it in memory on the console of `ca`. It never holds the key of the root or a standby private key.

## 7. Certificates, lifetimes and rotation

| Certificate or key | Signed by | Subject | Lifetime | Renewed | Key at renewal | Revoked by |
| --- | --- | --- | --- | --- | --- | --- |
| X.509 root | itself, in the vault | the estate, name constraint = domain | 20 years | — | — | (a new estate) |
| X.509 intermediate | root, in the vault | `pathLenConstraint` 0 | 2 years | every year | new | root CRL |
| Machine certificate | intermediate | full host name, `clientAuth` | 12 weeks | at 8 weeks | new | CRL by serial |
| Server certificate of `repo`, `repo-dev`, `dash`, `ca` | intermediate | full name of the service, `serverAuth` | 12 weeks | at 8 weeks | new | CRL by serial |
| ssh host certificate | online host CA | Ed25519 host key; short and full name | 12 weeks | at 8 weeks | same | host KRL by public key |
| Owner login certificate | online user CA | one per FIDO2 key; principal = login name | 12 weeks | at 8 weeks | same | user KRL by public key |
| Owner session certificate | online user CA | an Ed25519 key made in memory on the desktop; principal and permits of the login certificate (SSH-5) | 2 minutes | never | — | none: it ends; revoking the FIDO2 key stops new ones |
| Owner upload certificate | online user CA | one per FIDO2 key; principal `hd-repo-upload` | 12 weeks | at 8 weeks | same | user KRL by public key |
| Build server upload certificate | online user CA | the upload key of `hd-buildserver`; principal `hd-repo-upload` | 12 weeks | at 8 weeks | same | user KRL by public key |
| ssh host CA, user CA (online and standby) | — | — | no expiry | — | after a compromise | removed from every system |
| Repository primary keys | — (OpenPGP, in the vault) | — | — | — | — | — |
| Repository signing subkeys | primary key, in the vault | — | 1 year | at least 2 months before expiry | new | keyring package |

- **CRT-1** [2.0] Every certificate the issuer renews is renewed at two thirds of its lifetime by a timer of hd-base on the system that holds it, with retries and a random delay. No type the issuer renews lasts less than 1 day.
- **CRT-2** [2.0] 12 weeks with renewal at 8 survives an issuer outage of 4 weeks without any fallback (CA-13).
- **CRT-3** [2.0] X.509 keys are made new at every renewal; the request for the new key is proven by the current machine certificate over mTLS. ssh host keys, the build server's upload key and the FIDO2 keys keep their key and renew only the certificate; they change at a new enrolment, after a compromise or with the hardware.
- **CRT-4** [2.0] Manager keys (K23) and commit signing keys (K21) are not certified and change only after a compromise or with their machine.
- **CRT-5** [2.0] After a renewal the renewal unit reloads the service that uses the certificate (nginx, `hd-dashboard`, the issuer, sshd for its host certificate).
- **CRT-6** [2.0] A system whose machine certificate expired cannot renew anything and is enrolled again (ENR-9).
- **CRT-7** [2.0] Each report says, per certificate the system holds, its serial, its end and the result of its last renewal (EST-4). The dashboard shows a system yellow after a failed renewal and red when a certificate is due within a day.

## 8. HTTPS everywhere

- **TLS-1** [2.0] Nothing in the estate listens on port 80, and `hd-harden --ufw` never opens it. HTTP is refused, not redirected, and goes off at once, without a transition setting.
- **TLS-2** [2.0] nginx serves the repositories and the ISO on 443. `hd-dashboard` and the issuer serve TLS themselves with Python's `ssl` on 443, without a proxy in front. Estate servers accept TLS 1.3 only.
- **TLS-3** [2.0] Each service has a server certificate of its own, separate from the machine certificate. Its key is made on the server and readable only by the service (nginx, the dashboard's user, the issuer), so a compromised service does not hold the machine identity. A role's first certificate needs a manager-signed request (CA-9).
- **TLS-4** [2.0] The X.509 root is installed as `/etc/hyprdebian/ca/estate-root.pem`. The tools of HyprDebian trust only that root for estate names: `hd-agent`, `hd-manager`, `hd-ssh-renew`, the revocation fetcher, and apt through `Acquire::https::<host>::CAInfo` and `CRLFile` per estate repository host, rendered from the domain. A public certificate for an estate name is worthless to them.
- **TLS-5** [2.0] The root is also added to the system store (`update-ca-certificates`), and hd-desktop ships a Firefox policy (`Certificates.Install`) that installs it. The name constraint keeps this harmless for other names.
- **TLS-6** [2.0] Debian is fetched from `https://deb.debian.org/debian` and `https://security.debian.org/debian-security`, checked against the public CAs: in the installer's `debian.sources` template, debootstrap and the mirror check, live-build (`--mirror-*` set explicitly) and the build images (`buildenv/Dockerfile` rewrites the sources of `debian:<suite>`). The postinst of hd-base rewrites the Debian URIs of `debian.sources` once on upgrade.
- **TLS-7** [2.0] The installer's clock step `b_clock` takes the `Date` header over HTTPS from `deb.debian.org` with `openssl s_client -no_check_time`: chain and name are checked, the validity dates are not. `openssl` goes into the ISO's package list if nothing pulls it in.
- **TLS-8** [2.0] The ISO is downloaded from `https://repo.<domain>/iso/`. `hd-repo-update` also signs `SHA256SUMS` with the repository key (`SHA256SUMS.gpg`), and `docs/Livecd/Overview.md` checks it with `sqv`, which apt uses and every system has, against the keyring (ticket 39). Neither the upload account nor the `repo` user can forge it, as they cannot reach the signing user.
- **TLS-9** [2.0] In Firefox, typing `dash` completes to the full name by autofill after the first visit; no managed bookmark.

## 9. ssh

### Host certificates

- **SSH-1** [2.0] sshd offers only its Ed25519 host key, with a host certificate from the host CA; the ECDSA and RSA host keys are removed. The certificate's principals are the short and the full name; 12 weeks, renewed at 8 by the renewal timer of hd-base; revoked by `RevokedHostKeys`.
- **SSH-2** [2.0] hd-base renders on every system with a domain:
  - `/etc/ssh/ssh_config.d/`: `CanonicalizeHostname yes` with `CanonicalDomains <domain>`; `RevokedHostKeys` pointing at the host KRL; for `*.<domain>`, `StrictHostKeyChecking yes` and `UserKnownHostsFile none`, so a personal `known_hosts` entry no longer counts for an estate host and a host without a valid certificate is refused;
  - `/etc/ssh/ssh_known_hosts`: `@cert-authority *.<domain>` for the online and the standby host CA.
- **SSH-3** [2.0] Hosts outside the domain (a live ISO, GitHub) keep trust on first use. The build server's `StrictHostKeyChecking accept-new` goes for estate hosts.

### The owner's logins

- **SSH-4** [2.0] The owner logs in with two FIDO2 keys, both enrolled (an `sk` key cannot be backed up). They are non-resident `ed25519-sk` keys: the key handle sits in `~/.ssh` of each desktop and laptop, protected by the encrypted rpool. No PIN (`verify-required` off). The FIDO2 login key is never also a vault token.
- **SSH-5** [2.0, 2.44] One login certificate per FIDO2 key, 12 weeks, renewed at 8. Key ID names the owner and the key (`<user>@fido-a`); the only principal is the owner's login name (not `root`, not `repo`); no source-address limit; the standard permits except `permit-agent-forwarding`; no `no-touch-required`. Besides it, the session certificate (ADR 0016): a login certificate for an Ed25519 key that the desktop makes in memory, issued on one touch of a FIDO2 key (SSH-17), with the principal and the permits of the login certificate of that key and the Key ID `session:<Key ID>`, which no login identity can have. It is valid from 1 minute before it is signed until 2 minutes after; it is never renewed and never put in a KRL, as it ends within 2 minutes, and revoking the FIDO2 key (REV-11) stops any new one.
- **SSH-6** [2.0, 2.44] One touch per window of 2 minutes for new connections to every host of the estate: the touch gets a session certificate (SSH-5), and no other is asked for while the session agent holds one, so the window is fixed and never extended without a new touch. Per new connection when the issuer is down, or when no touch comes within 30 seconds (SSH-10): ssh then logs in with the FIDO2 key, as every new connection did up to 2.43. A password is never typed for an ssh connection.
- **SSH-7** [2.0, 2.44] `ProxyJump` replaces agent forwarding. The certificates of the FIDO2 keys stay files next to the key handle (`<key>-cert.pub`), not in an agent. The session certificate and its key are in the session agent only: an `ssh-agent` of its own, `hd-session-agent.service` of hd-desktop, that holds nothing else, and that the ssh config of the estate gives to ssh with `IdentityAgent` for `*.<domain>` only. The session key is never in a file or in another agent, and the session agent drops it when its certificate ends.

### Renewal of user certificates

- **SSH-8** [2.0, 2.44] hd-desktop ships a socket-activated root service: `hd-ssh-renew.socket` on `/run/hd-ssh-renew.sock` (`Accept=yes`, `SocketGroup=sudo`, `SocketMode=0660`); each connection starts a hardened `hd-ssh-renew@.service` that reads one ssh public key (size limit, short timeout), logs the caller's uid (`SO_PEERCRED`), asks the issuer over mTLS with the machine certificate, and returns the certificate or an error code. Since 2.44 it also takes a check that the issuer answers, and a session request, which it passes to the issuer (SSH-17). It never touches a home directory. The machine certificate stays root 0600.
- **SSH-9** [2.0] The user-side client `hd-ssh-cert renew` checks the answer with `ssh-keygen -L` (its key, a trusted user CA, valid now) and writes `<key>-cert.pub` itself, through a temporary file and a rename. It renews the login and the upload certificate of each key. It runs from a user timer at two thirds, at login, and from a `Match exec` hook in `ssh_config` that renews a certificate ending within a day right before ssh reads it. `renew` also lists every key with a login certificate, and the keys with a default name, in `~/.ssh/hd-estate.conf`, which the ssh config of the estate includes for `*.<domain>`: ssh by itself offers only the default names, and so not the second FIDO2 key of SSH-4.
- **SSH-10** [2.0, 2.44] With the issuer down the old certificate stays, and the hook gives up within about 3 seconds. Before it asks for a touch for a session certificate, the hook asks the issuer, within what is left of those 3 seconds and without a touch, whether it answers, so no touch is wasted on an issuer that is down; then it waits up to 30 seconds for the touch. The hook never matches, so it never changes the configuration of a connection.

### Connections in a series

- **SSH-11** [2.0, 2.44] hd-desktop ships for `*.<domain>`: `ControlMaster auto`, `ControlPath $XDG_RUNTIME_DIR/ssh-%C`, `ControlPersist 2m`. The touch-free window of a master is 2 minutes after the last *new* connection to its host: the `Match exec` hook restarts a 2-minute user timer per `%C` (`systemd-run --user --on-active=2m`, one unit name per `%C`) at every new connection; when it fires it runs `ssh -O stop` on that socket, so the master takes no new connections while open sessions (a libvirt connection, consoles) go on. This keeps virt-manager over `qemu+ssh://` to the VM hosts at one touch per series. The masters stay with the session certificate (SSH-6), and a master opened with one may outlive it: for that one host, new connections go on without a touch while they come within 2 minutes of each other.
- **SSH-12** [2.0] hd-desktop sets `SSH_ASKPASS` to `hd-askpass`, which handles only notices (`SSH_ASKPASS_PROMPT=none`, "Confirm user presence") with a mako notification through `notify-send`, closed when ssh ends it. No input prompts; passphrases are typed in a terminal.

### sshd

- **SSH-13** [2.0] With a user CA installed, `hd-harden --ssh` writes `TrustedUserCAKeys` (online and standby user CA), `RevokedKeys` and `AuthorizedKeysFile none`, with password logins off; its check requires the CA file instead of an `authorized_keys`. Without a CA (1.x, the test vm) it behaves as now. The `local-testvm/` tools stay on a plain key.
- **SSH-14** [2.0] `RevokedKeys` and `RevokedHostKeys` always point at an installed file, an empty KRL at least, replaced only by an atomic rename: a missing file refuses every key or every host.
- **SSH-15** [2.0] There is no `authorized_keys` anywhere in 2.0, not even for the second FIDO2 key. Break-glass, when a certificate ran out during a long outage: a console login on the host plus a certificate signed by hand from the vault with the standby user CA key, enough to restore `ca`.
- **SSH-16** [done, ticket 19] `hd-harden --ssh` sets `~/.ssh` of the homes under `/home` to 0700 through an fd, without following symlinks; its state is `off` for any bad `~/.ssh`.

### Session certificates

- **SSH-17** [2.43] The issuer signs a session certificate (SSH-5) for a system proven over mTLS by its current, unrevoked machine certificate, as a renewal (CA-8), on a session request: the Key ID of a FIDO2 key, the session public key and the time, signed by that FIDO2 key with `ssh-keygen -Y sign` in the namespace `hd-session@<domain>`. The machine certificate proves the machine, not the owner; the signature is the owner's consent. The issuer signs only when the signing key is an `sk-ssh-ed25519` key of a login certificate of that Key ID, of the owner and not revoked; the namespace is `hd-session@<domain>`; the user-presence flag of the signature is set; the time is within 60 seconds of its clock; the FIDO signature counter is above the last one logged for that key; the signature verifies over exactly the request; and the session key was never certified before. `ssh-keygen -Y verify` takes a signature without the user-presence flag, so the issuer reads the flags and the counter from the signature itself. Every session certificate is in the issuance log (AUD-1) with the FIDO2 key that signed and its counter, and the last counter per key is read from there, so a restart of the issuer forgets nothing. A refusal names the check that failed, in the answer and in the journal (AUD-5).
- **SSH-18** [2.44] Connections that start together cost one touch. The hook takes a lock before it asks the issuer; the connections that wait on it, for up to 40 seconds, as long as the first one may take (3 for the issuer, 30 for the touch, 5 for the certificate), use the session certificate it got. When the first one got none, it marks that, and the connections that waited fall back to the FIDO2 key one at a time: each keeps the lock until its login is done or its ssh is gone, 30 seconds at most, so they never ask the key for a signature all at once.

### Tab completion

- **SSH-19** [2.46] The short names of the hosts of the estate complete in bash, for `ssh`, `scp`, `ping` and the other commands of bash-completion that take a host, without changing any option of a connection. The revocation fetch of hd-base (REV-4) also fetches the list of hosts of CA-16, with the same TLS checks, and keeps it in `/etc/hyprdebian/ca/hosts`, 0644, by an atomic rename when it changed; an answer with a line that is no host label is refused whole, and the list held stays, as it does when `ca` cannot be reached or does not serve the list. `hd-estate-ssh` points bash-completion at it with `GlobalKnownHostsFile /etc/hyprdebian/ca/hosts` in a block `Host !*` of `/etc/ssh/ssh_config.d/21-hd-estate-hosts.conf`, which never matches, so ssh never reads the file. Debian hashes `known_hosts` and the estate trusts its hosts by certificate with `UserKnownHostsFile none`, so without the list no source of bash-completion holds their names. Hosts outside the estate stay out; the owner adds them to `~/.ssh/config` by hand.

## 10. The build chain

### Repository keys

- **BLD-1** [2.0] The repository key (K18) becomes an OpenPGP primary key made offline, kept only in the vault, trusted through `Signed-By`. A signing subkey with a 1-year lifetime lives on `repo`, held by a signing user that the upload account cannot reach, and signs every night (ADR 0007).
- **BLD-2** [2.0] A new subkey is made in the vault at least 2 months before the old one expires and shipped in a keyring package, `hd-archive-keyring`, signed by the old key. A stolen subkey is revoked the same way. Only a session of the vault makes the package, a new version at every step that changes a keyring; the build of HyprDebian never does. The export of the vault for a repository host carries the package, and `hd-repo-key import` adds it to the repository, where an upload never can. A rollover needs nothing else: the systems take the package with their upgrade. After a revocation the indices are signed with a subkey the systems do not know yet, so the manager first pushes the package of the plain stick to every system with `hd-manager push-keyring <deb> all`, and only then does `hd-repo-key import` let `repo` sign with the new subkey. A push of the package is checked on the system (`hd-enrol-system check-keyring`): only the package `hd-archive-keyring`, a whole-number version not older than the installed one, the two keyrings and the man page, no maintainer script, one v4 primary key per keyring and no secret key, and on a system that has the package, the same primary keys. So a push brings only new subkeys and revocations of the keys a system trusts already.
- **BLD-3** [2.0] The dev repository (K19) follows the same scheme with its own primary key and its own keyring. The package pushed at enrolment holds the keyrings of both, as `/usr/share/keyrings/hd-archive-keyring.pgp` and `/usr/share/keyrings/hd-dev-archive-keyring.pgp`.
- **BLD-4** [2.0] `hd-link-repo` copies nothing and takes no URL in 2.0: it switches locally between `repo` and `repo-dev` of the estate domain, and the suite. The keyring comes from the push at enrolment (ADR 0009 supersedes ADR 0005).

### Uploads

- **BLD-5** [2.0] On `repo` and `repo-dev` the user `repo` accepts only certificates with the principal `hd-repo-upload` (`AuthorizedPrincipalsFile`, root-owned), under the forced command `hd-repo-upload`, a wrapper that allows only the steps of `update-repo.py`. No key has a shell as `repo`.
- **BLD-6** [2.0] The build server gets a new upload key at enrolment (role `buildserver`) with a user certificate whose only principal is `hd-repo-upload`, 12 weeks, renewed by the hd-base timer over mTLS, revoked by a cut-off of the build server. When it has expired the upload fails and is retried the next night. The old `authorized_keys` entry of `repo` goes when `repo` is hardened.
- **BLD-7** [2.0] The owner uploads with the second certificate of a FIDO2 key (principal `hd-repo-upload`); `make update-repo` picks it with `-o CertificateFile=…`. One touch per upload. A login certificate cannot upload.

### Commits

- **BLD-8** [2.0] One Ed25519 commit signing key per machine the owner commits from, made there, with a passphrase, unlocked once per session in `ssh-agent`; one line each in `allowed_signers` of the build server, kept by hand, with no CA trust in it. A lost or stolen machine means removing its line; `hd-buildserver` checks only the head, so removing a key invalidates nothing built.
- **BLD-9** [2.0] The owner's ssh key K15 no longer signs commits, logs in or uploads: its roles go to the FIDO2 keys (login, upload) and the per-machine commit signing keys.

## 11. Estate management

The requirements of [Estate management](Estate%20management.md) stay, except where this section changes them.

### Agents

- **EST-1** [2.0] The agent (root) proves itself to `https://dash.<domain>/` with the system's machine certificate (mTLS) and trusts only the Estate root for the server. There is no token: the postinst of the 2.0 hd-agent deletes `/etc/hyprdebian/hd-agent/token`. Replaces SEC-10 and REC-4 of [Estate management](Estate%20management.md).
- **EST-2** [2.0] With its machine certificate missing or expired, or `dash` presenting a certificate that does not chain to the Estate root, the agent sends nothing, says why in the journal, ends without failing the unit and keeps running the jobs it has. An agent away from home sends nothing to whoever answers.
- **EST-3** [2.0] `manager_keys` of the agent (and of the dashboard on `dash`) is written at enrolment and changed later with `hd-manager push-keys` (ENR-12).
- **EST-4** [2.0] The report format is raised once (COMP-1 of [Estate management](Estate%20management.md); the dashboard is upgraded first). A report adds:
  - the firmware key pin hash: one SHA-256 over the raw firmware variables PK, KEK and db (BOOT-4);
  - the CRL Number and the `krl_version` of the host and user KRL the system holds;
  - per certificate the system holds: its type, serial, end and the result of its last renewal;
  - the fingerprints of the ssh certificate files in `~/.ssh` of the homes under `/home` (readable under `ProtectHome=read-only`, ticket 19).

### The dashboard

- **EST-5** [2.0] The dashboard serves TLS 1.3 on 443 with its own server certificate. It asks for a client certificate without requiring one (`ssl.CERT_OPTIONAL`, one port) and requires a valid one only on `POST /report`: chaining to the Estate root, `clientAuth`, a full name in the estate domain, its serial not in the CRL.
- **EST-6** [2.0] The host is the certificate's full name minus the estate domain; the short name stays the key of the database and the `host` of jobs. A report whose `host` differs is refused with 403. An unknown host is registered by its first report with a valid certificate. No key pin per host: the Estate CA is the only authority. The token column goes.
- **EST-7** [2.0] `POST /jobs` and every read (`/`, `/host/<name>`, `/api/*`) stay open over TLS; managers prove themselves by their signed jobs alone, and manager keys never become TLS identities.
- **EST-8** [2.0] The TLS handshake runs inside the connection's deadline of `connection_seconds` (ticket 22), in the connection's own thread, never in the accept loop.
- **EST-9** [2.0] After a new CRL the dashboard builds a new `SSLContext` (reloaded by the fetch unit, REV-6).
- **EST-10** [2.0] The dashboard records the serial of the machine certificate behind each report.
- **EST-11** [2.0] `hd-dashboard forget <host>` stays, to clear a host's data and its firmware key pin; it revokes nothing.

### Managers

- **EST-12** [2.0] `hd-manager key` refuses an empty passphrase (`sk-` keys allowed); `hd-manager` warns when it signs with a key that opens without one.
- **EST-13** [2.0] New manager commands, each a request signed with the manager key to `https://ca.<domain>/`: `enrol <host>`, `enrol-key <pubkey-file> <key ID>`, `cut-off <host>`, `revoke-key <key ID>`; and `push-keys <host>... | all` over ssh.
- **EST-14** [2.0] `manager_keys` is one list kept by hand in the manager's settings (key `manager_keys` of hd-manager), the source of every push.

## 12. Revocation and the cut-off

### Lists

- **REV-1** [2.0] The issuer publishes one combined CRL file (the root's and the intermediates' CRLs, as apt, curl and nginx check the whole chain) with `nextUpdate` 9999-12-31, and a host KRL and a user KRL. Lists never expire; nothing is ever taken off them.
- **REV-2** [2.0] Only the verifiers need the lists, but every system is one: sshd everywhere, the ssh clients, apt, the repository's nginx, the dashboard, the issuer.
- **REV-3** [2.0] X.509 certificates are revoked by serial. ssh keys are revoked by the **public key itself** in the KRLs, so a certificate from the standby CA for the same key fails too.

### Distribution

- **REV-4** [2.0] A timer of hd-base on every system fetches every 15 minutes, with a random delay, the CRL file and the two KRLs from `https://ca.<domain>/`, checking the server against the estate root, without a client certificate (a system whose machine certificate expired still gets them). The CRL carries the CA's signature; the KRLs, which cannot be signed, are authenticated by the TLS server check.
- **REV-5** [2.0] It keeps a list only when its CRL Number or `krl_version` is higher than the one it has (no replay), and replaces each file by atomic rename.
- **REV-6** [2.0] From the same unit it rebuilds the TLS context of the dashboard and the issuer, where they run. Worst case about 15 minutes plus a reload. The repository's nginx asks for no client certificate (REV-9), so it reads no CRL file and is not reloaded; apt reads the CRL file at every fetch (ticket 39).
- **REV-7** [2.0] With `ca` unreachable it keeps the lists it has and says so in the journal (RULE-6).

### The cut-off

- **REV-8** [2.0] `hd-manager cut-off <host>` sends a request signed with a manager key to the issuer, which checks it against its `manager_keys`, revokes every certificate of the host name that has not expired (a system can hold two valid ones of each type), writes the new CRL and KRLs at once, rebuilds its own TLS context so the host can renew nothing from that moment, and returns the new CRL Number and `krl_version`, which the command prints. That covers the machine certificate, the ssh host certificate, the server certificates of the host's roles and the ssh user certificates of keys that live only on that system (the build server's upload key). The owner's FIDO2 keys are not touched.
- **REV-9** [2.0] The repository has no client certificates: the installer and the ISO download work before enrolment, and packages hold no secrets. A cut-off machine can still download packages; it can no longer upload.
- **REV-10** [2.0] After a new user KRL the fetch unit ends the sshd sessions whose certificate is now revoked (key ID and serial from sshd's log or `ExposeAuthInfo`). Client connections *to* a cut-off host are left alone (ACC-9): without agent forwarding the host gains nothing from them.
- **REV-11** [2.0] `hd-manager revoke-key <key ID>` revokes one FIDO2 key: a manager-signed request, the issuer puts the public key in the user KRL and refuses to renew it; spread, enforced and permanent like a cut-off. A replacement key is enrolled as a new identity.
- **REV-12** [2.0] The dashboard shows a system yellow when its lists are more than an hour behind the newest it has seen, and a cut-off host red, "cut off", as soon as its own CRL lists the serial of the host's machine certificate; the card stays until `hd-dashboard forget`. The firmware key pin is not touched.
- **REV-13** [2.0] No undo (ADR 0010): a cut-off system comes back only by enrolling again with new keys, approved by the owner on a manager; its old keys count as compromised. Retiring a machine is the same action, followed by `hd-dashboard forget` if wanted.
- **REV-14** [2.0] A cut-off needs the issuer. With `ca` down it is restored first (CA-13); cutting off `ca` or `vmhost` is the issuer-compromise path (CA-12).

## 13. Enrolment, bootstrap and the upgrade from 1.x

### Bootstrap of an estate, in this order

- **ENR-1** [2.0] Vault session: the root, the intermediate, the online and standby ssh host CA and user CA keys, the repository keys. The first manager gets the public anchors by hand from that session.
- **ENR-2** [2.0] `ca`: a fresh install from a 2.0 ISO (the installer installs from the ISO's own repository and needs no repository of the estate), then `hd-ca init` (CA-15).
- **ENR-3** [2.0] `repo` and the first manager, the two bootstrap exceptions: they upgrade to 2.0 over the last HTTP, from `repo`, in one window with the build server's timer stopped, on a day without the weekly `hd-up` (ticket 15). The 2.0 ISO for `ca` is built with `make iso` on the manager. The 2.0 hd-repo serves nothing without a certificate, until it is enrolled and serves on 443; the manager's agent sends nothing until the manager enrols itself (ENR-4).
- **ENR-4** [2.0] `dash`, then the first manager (which enrols itself with the same command, over ssh to its own name), then every other system, all the normal way. `hd-manager enrol-key` enrols the owner's two FIDO2 keys on the first manager.
- **ENR-5** [2.0] From the moment `repo` and `dash` run 2.0, a 1.x system can fetch nothing from the repository and its dashboard card goes stale, until it is enrolled.

### `hd-manager enrol <host>`

One command for a new install and a 1.x machine alike; `--address` when DNS does not know the machine yet, `--dev` to link it to the dev repository.

- **ENR-6** [2.0] The steps:
  1. The owner reads the Ed25519 host key fingerprint on the console: the `hd-issue` banner always shows it (`SHA256:` and 43 characters, one line, no randomart). The installer's closing note says to enrol from a manager instead of running `hd-link-repo`.
  2. The command shows the fingerprint from `ssh-keyscan` in the same form and waits for the owner to confirm (the whole string is compared). All further connections use only that key (a temporary `known_hosts`, `StrictHostKeyChecking yes`), over one `ControlMaster`, logged in with the user's password (a new install, before `hd-harden --ssh`) or the owner's old key (1.x).
  3. It pushes with scp, to a temporary folder in the user's home: the anchors (X.509 root, online and standby ssh host and user CA keys), the package `hd-archive-keyring` with the keyrings of both repositories (BLD-2, BLD-3), the current CRL file and KRLs fetched from `ca`, the `manager_keys` list, and the install script of its own hd-base. On a manager that has `hd-archive-keyring` the package is the one of the repository, downloaded right before the push with lists fetched at that moment, never the old lists of the manager, and checked against its own; on a manager without it, before its own enrolment, the newest one the vault session wrote into the folder of its anchors. The owner's FIDO2 key handles (only to systems with hd-desktop) follow at step 6, with the certificates, once step 4 has said which packages the system has (ticket 34).
  4. It runs the script with sudo. The script uses only what 1.x has (`python3`, `openssl`, `ssh-keygen`, `dpkg`), so 1.x and 2.x run the same script. It refuses when `hostname` differs from `<host>`, and when the pushed package does not pass the checks of BLD-2, so a refusal comes before the issuer is asked. What follows is done in two halves (ticket 34): `prepare`, at this step, finds the roles and makes the new keys, which wait in `/etc/hyprdebian/ca/pending` until step 6, and writes the requests, changing nothing else, so a stop before step 6 leaves the system as it was; `install`, at step 6, checks the certificates and then installs the anchors, CRL and KRLs root-owned; writes `manager_keys` into hd-agent (and hd-dashboard on `dash`); renders the estate ssh config, apt's `CAInfo` and `CRLFile`, and `hyprdebian.sources` (`https://repo.<domain>/`, or `repo-dev` with `--dev`); finds the roles from the installed packages (`hd-repo` → `repo` or `repo-dev`, `hd-dashboard` → `dash`, the issuer package → `ca`, `hd-buildserver` → `buildserver`); makes the new keys (the machine key, a new Ed25519 host key with the old ECDSA, RSA and Ed25519 host keys deleted, a server key per role, and for `buildserver` a new upload key of the `hd-buildserver` user); and writes the requests.
  5. The command fetches the requests and shows one summary: full name, roles, the fingerprints of the new keys, and what the issuer already holds for the name. One final yes signs the request with the manager key and sends it to the issuer. The machine never talks to the issuer during enrolment.
  6. It pushes the certificates back; the script installs them, installs `hd-archive-keyring` with `dpkg -i` before it writes the apt source (the same version as the installed one is left as it is), removes the unowned keyrings of 1.x, and enables the renewal timer and the revocation fetch timer of hd-base. The keyrings are only ever files of the package.
  7. `apt-get update` shows that the https source works. On a 1.x machine `sudo hd-up` follows in the same session (snapshot, full upgrade, no reboot; `hd-rollback` stays possible). The reboot is left to the owner.
  8. On a system with hd-desktop, `hd-ssh-cert renew` fetches the owner's user certificates.
  9. A new connection the 2.0 way (the host only through `@cert-authority`, the login only with a FIDO2 key and its certificate, one touch). Only when it works, `sudo hd-harden --ssh` runs. When it fails nothing is hardened and the old login stays. `authorized_keys` files stay on disk, unused.
- **ENR-7** [2.0] The owner checks two things and confirms twice: the host key fingerprint against the console, and the summary.
- **ENR-8** [2.0] Run again on an enrolled system, `enrol` asks only for the missing identities (a role added later), without new machine or host keys. When the system holds every certificate of its roles, as `ca` after `hd-ca init` or a system enrolled before `key_handles` was set, it makes no keys and sends nothing to the issuer, and after the summary goes on with steps 6–9 of ENR-6: the anchors, the lists, `manager_keys`, the source and keyring of the repository, `apt-get update` (and `hd-up` on 1.x), `hd-ssh-cert renew` on a system with hd-desktop, and the certificate login followed by `hd-harden --ssh`. Step 9 is left out when `hd-harden --json` shows ssh `on` already.
- **ENR-9** [2.0] A name that already has certificates at the issuer: all revoked or expired → the enrolment goes ahead and the summary says so; any still valid → refused unless `--replace`, which cuts off the old ones in the same request. Every enrolment uses new keys (CA-10). A system off or away longer than 12 weeks is enrolled again without `--replace`. The firmware key pin stays a separate `hd-dashboard forget`.

### What carries over from 1.x

- **ENR-10** [2.0] Only the Secure Boot keys, untouched on their machine; the dashboard pins them from the first 2.0 report. The host keys are replaced; the old repository key is replaced by the pushed keyring; the token is deleted by the 2.0 postinst of hd-agent; `known_hosts` entries are ignored for estate hosts and not cleaned up.
- **ENR-11** [2.0] Without the anchors, `hd-link-repo` of 2.x shows the source and switches nothing; the 1.x baseline of `local-testvm/` runs the packages of 1.x (DOM-3).

### Lists by hand

- **ENR-12** [2.0] `manager_keys` reaches a system at enrolment; later changes go out with `hd-manager push-keys <host>... | all` over ssh (a touch per window of 2 minutes, SSH-6). The issuer gets its list at `hd-ca init`. It is never signed by the CA.

### The live ISO

- **ENR-13** [2.0] The live ISO keeps user `user`, password `live`, ssh at boot and host keys made at each boot (ACC-2). It holds no estate keys.

## 14. Audit and the dashboard as a target

- **AUD-1** [2.0] The issuer keeps an append-only issuance log of every certificate it issues and every revocation: serial, type, name or principal, key fingerprint, and what authorised it (the serial of a machine certificate, or a manager key). Every entry carries the hash of the one before. It is published read-only at `https://ca.<domain>/log`.
- **AUD-2** [2.0] The dashboard fetches the log every 15 minutes, keeps the last hash and shows: red when the chain breaks or goes back (history rewritten); red when a certificate appears that no system reports using within a day (EST-4); a note for every enrolment and cut-off. The owner reads it on the dashboard; nothing else alerts.
- **AUD-3** [2.0] On every run `hd-manager` fetches the log from `ca` itself, verifies the chain and compares the last hash with the one the dashboard says it has. For `all` it warns when the hosts of the dashboard differ from the machine certificates in the log that are still valid and not cut off.
- **AUD-4** [2.0] The issuance log, not the dashboard's host list, says which systems are in the estate (ADR 0011).
- **AUD-5** [2.0] sshd logs the key ID and serial of every certificate login (as OpenSSH does by default); the issuer logs the caller of every renewal and request; `hd-ssh-renew` logs the uid of each caller.
- **AUD-6** [2.0] A compromised `dash` still cannot make a system run anything, replay a job, push sequence numbers up, get certificates for others or pose as another server.
- **AUD-7** Accepted (ACC-5): a compromised `dash` can blind the owner (all green, the alarms of AUD-2 hidden), hold back jobs or reports, leave a host out of `/api/hosts`, and read every report. AUD-3 is the one cross-check outside its reach.

## 15. Boot and firmware

- **BOOT-1** [2.0] Secure Boot keys stay per physical machine, all three on the machine: PK, KEK and db are made by `hd-secboot --generate` and kept in `/etc/hyprdebian/secboot` (root 0600, rpool encryption), as now. No estate-wide keys, no central signing, none in the vault.
- **BOOT-2** [2.0] `hd-bootloader-update` signs `BOOTX64.EFI`, `assets.efi` and every UKI on the machine itself, unattended, as now. No rotation; a compromised physical machine is reinstalled, which makes new keys, and forgotten on the dashboard.
- **BOOT-3** [2.0] VMs keep their own PK, KEK and db in their NVRAM; the VM host is their trust boundary.
- **BOOT-4** [2.0] **Firmware key pin:** `hd-agent` reports in every regular report one SHA-256 over the raw contents of the firmware variables PK, KEK and db, in that order (no dbx, which firmware updates change). `hd-secboot` triggers no report; the window of up to 15 minutes before the first report is accepted, and `sudo hd-agent` closes it by hand.
- **BOOT-5** [2.0] The dashboard pins the first hash a report brings and never changes it. A report with another hash, or with none once one is pinned, marks the host red. A host with Secure Boot off pins nothing and shows "Secure Boot is off", as now. VMs are pinned the same way.
- **BOOT-6** [2.0] Any change of PK, KEK or db, ROM hashes from `--append-rom-hash` included, means `hd-dashboard forget <host>` so a new hash is pinned. No exceptions.
- **BOOT-7** [2.0] **Limits**, stated in the docs: the pin finds a CMOS reset, factory keys or keys written while the system was off, once the real system reports again. It cannot see a compromised running system (root can report the pinned hash), and it cannot warn before the rpool passphrase is typed into a phishing boot chain.
- **BOOT-8** [2.0] `hd-harden --recpwd` refuses a recovery password of fewer than 16 characters and hashes it with a higher yescrypt cost than the default of libxcrypt (K07 sits on the unencrypted ESP).
- **BOOT-9** [2.0] The live ISO hook removes `/var/lib/dkms/mok.key` after building `zfs-dkms`; installed systems keep their inert MOK.

## 16. Backups, homes and the dashboard: done in 1.x

Built in 1.x from the decisions of the security effort; listed here as they belong to the same requirements.

- **BAK-1** [done, ticket 18] `hd-backup write-tape` always encrypts: `tar | age -p | mbuffer | blockwrite` (`age-encryption.org/v1`, scrypt passphrase); nothing about the passphrase is stored; the database marks encrypted tarballs.
- **BAK-2** [2.36] The VM backup streams of `hd-backup-vm` are plain streams in a folder on a data pool, which is encrypted (STOR-1), and the folder is never shared over the network; on tape, BAK-1 encrypts them. The VMs get no encryption of their own, and `hd-restore-vm` stays as it is. ADR 0004 stands (ticket 16).
- **HOME-1** [done, ticket 19] The installer makes new homes 0700; running homes are left to the owner and never reported. `hd-agent.service` has `ProtectHome=read-only`.
- **DASH-1** [done, tickets 20–23] Sequence numbers from the clock and no `/sequence` (20); a malformed report cannot break the pages (21); request timeouts, a connection deadline and a cap (22); the agent reads a reply of limited size (23). Ticket 11 still lists `/sequence` among the open reads: it is gone. Ticket 22's deadline must cover the TLS handshake (EST-8).

## 17. What happens to each key and channel

| Item | 2.0 |
| --- | --- |
| K01–K03 Secure Boot PK, KEK, db | stay per machine (BOOT-1); pinned on the dashboard (BOOT-4) |
| K04 option ROM hashes | as now; a change means forgetting the host (BOOT-6) |
| K05 kernel module signing key | as now |
| K06 DKMS MOK | removed from the ISO (BOOT-9) |
| K07 recovery password hash | at least 16 characters, higher yescrypt cost (BOOT-8) |
| K08 BIOS passwords, K09 rpool passphrase, K11 backup pool passphrases, K12 user password | out of scope: no central storage of passwords |
| K10 swap key | as now |
| K13, K13a live ISO password and host keys | as now (ENR-13) |
| K14 ssh host keys | new Ed25519 key at enrolment with a host certificate; ECDSA and RSA removed (SSH-1) |
| K15 owner ssh key | retired: login and upload by FIDO2 keys with certificates (SSH-4, BLD-7), commits by per-machine keys (BLD-8) |
| K16 `authorized_keys` | gone: `AuthorizedKeysFile none` (SSH-13) |
| K17 build server key | new upload key with a certificate for `hd-repo-upload` only, under a forced command (BLD-5, BLD-6) |
| K18, K19 repository keys | primary in the vault, 1-year subkeys on the repository host in a keyring package (BLD-1–BLD-3) |
| K20 Debian archive keys | as now; mirrors over https (TLS-6) |
| K21 commit signing key | one per machine, with a passphrase (BLD-8) |
| K22 `allowed_signers` | stays a hand list (RULE-8) |
| K23 manager keys | passphrase enforced (EST-12); outside the CA |
| K24 `manager_keys` | hand list, pushed at enrolment and by `push-keys` (ENR-12) |
| K25 agent tokens | gone: the machine certificate (EST-1) |
| K26 libvirt secrets, K30 Wi-Fi PSKs, K31 test vm password | as now |
| K27 VM disks and NVRAM | on the encrypted rpool or an encrypted data pool of the VM host (STOR-1, ACC-4) |
| K28 VM backup streams | plain streams in a folder on an encrypted data pool, not shared (BAK-2) |
| K29 tape backups | encrypted (BAK-1, done) |
| New: X.509 root, intermediate, ssh CA keys | §5, §6 |
| New: K32 pool keys | on the rpool, `0440 root:sudo`, backed up and printed (STOR-2, STOR-4) |
| New: machine, server, host and user certificates | §7 |
| H1 agent → dashboard | TLS 1.3, mTLS for reports (EST-1, EST-5) |
| H2 manager → dashboard | TLS 1.3 (EST-7) |
| H3 dashboard pages and API | TLS 1.3, still open to read (EST-7) |
| H4 apt → repository | https, `CAInfo` and `CRLFile` (TLS-4) |
| H5, H6, H8 Debian mirrors, debootstrap, build images and live-build | https (TLS-6) |
| H7 ISO download | https and `SHA256SUMS.gpg` (TLS-8) |
| H9 repository key over HTTP | gone: the keyring is pushed at enrolment (BLD-4) |

## 18. Decisions made with the spec

The tickets left these details open. The spec proposed an answer for each, and the owner accepted them all (2026-12-14).

1. **Name of the issuer package and its command.** Ticket 13 names the command `hd-ca init` and "the issuer package". A new package `hd-ca`, with a `version.json`, a doc page and a man page, in `PACKAGES` of the root `Makefile`.
2. **Format and replay protection of manager-signed requests to the issuer.** The same form as a job (ADR 0001): canonical JSON signed with `ssh-keygen -Y sign` in a namespace of its own, `hd-ca`, so a job signature is never a request and the reverse (as SEC-5 of [Estate management](Estate%20management.md)); each request carries the time it was signed and a random nonce; the issuer refuses one more than 5 minutes off its clock or whose nonce it has seen, and writes every accepted request into the issuance log.
3. **Names of the hd-base units.** `hd-cert-renew.timer` (renewal at two thirds, CRT-1) and `hd-revocation-fetch.timer` (every 15 minutes, REV-4), each with its service; and the files under `/etc/hyprdebian/ca/` (`estate-root.pem`, `crl.pem`, `host.krl`, `user.krl`, `host-ca.pub`, `user-ca.pub`) with the machine key and certificate under `/etc/hyprdebian/ca/machine/` (root 0600).
4. **Lifetime of a break-glass certificate** signed from the vault (SSH-15): 1 week, enough to restore `ca`.
5. **`hd-migrate-vm`.** Ticket 02 chose it so that moving a VM would not need the vault, when ticket 16 might encrypt backups to a key pair. Ticket 16 chose no key pair, so a move by backup and restore needs no vault. `hd-migrate-vm` is dropped from 2.0; it can come back as a convenience on its own if wanted.
6. **The issuance log on the dashboard.** The dashboard needs the hash of each certificate's use to tie "issued" to "reported": the X.509 serial for X.509 certificates and the SHA-256 fingerprint of the certificate blob for ssh certificates, the same values the report carries (EST-4).
7. **ufw.** `hd-harden --ufw` opens 443 from the local networks on a system with a role (`repo`, `repo-dev`, `dash`, `ca`), and never 80.
8. **Contradictions with existing ADRs and docs**, to settle when 2.0 lands:
   - ADR 0005 (the repository key over scp) is superseded by ADR 0009 from 2.0 on; it still describes 1.x and is left unchanged until then.
   - ADR 0001 describes the dashboard as plain HTTP with unauthenticated pages; its decision stands, its context changes to TLS (EST-5, EST-7).
   - [Estate management](Estate%20management.md): ARCH-6 (plain HTTP), SEC-10 (token), REC-4 (new token after a reinstall) and the accepted risk on plain HTTP change; the token requirements go.
   - `GLOSSARY.md`: **Token** goes in 2.0, and **Repository key** becomes the primary key with its signing subkeys.

## 19. Packages touched

For ticket 15. Every change bumps the package's `version.json` and the root `version.json` (AGENTS.md).

| Package or part | Changes |
| --- | --- |
| new `hd-ca` | the issuer: renew over mTLS, manager-signed requests, CRL and KRLs, issuance log, `hd-ca init` (§5, §12, §14); session certificates on a signature of a FIDO2 key, `POST /session` (SSH-5, SSH-17, 2.43); the list of hosts, `GET /hosts` (CA-16, 2.46) |
| new `hd-archive-keyring`, made by the vault session | the primary keys of the repository and the dev repository with their current subkeys (BLD-2) |
| `hd-base` | `hd-network.domain` (DOM-1, DOM-2); the anchors under `/etc/hyprdebian/ca/`; the estate ssh config and `ssh_known_hosts` (SSH-2); apt `CAInfo`/`CRLFile`; the renewal and revocation fetch timers (CRT-1, REV-4–REV-7, REV-10); the enrolment script (ENR-6); `hd-harden --ssh` with a CA (SSH-13, SSH-14), `--recpwd` (BOOT-8), `--ufw`; `hd-link-repo` as a local switch (BLD-4); `hd-issue` shows the Ed25519 fingerprint; the postinst rewrites `debian.sources` (TLS-6); Debian `Depends` for any new tool; the format of the session request, `hyprdebian.session_request` (SSH-17, 2.43); the list of hosts and the tab completion of the hosts (SSH-19, 2.46) |
| `hd-desktop` | `hd-ssh-renew` socket and service, `hd-ssh-cert`, the user timer, the `Match exec` hook, `ControlMaster` and the 2-minute stop, `hd-askpass` (SSH-8–SSH-12); the Firefox policy (TLS-5); the session agent `hd-session-agent.service`, the session request and the check of the issuer through `hd-ssh-renew`, and the lock of the hook (SSH-5–SSH-8, SSH-10, SSH-18, 2.44) |
| `hd-agent` | mTLS with the machine certificate, no token (EST-1, EST-2); report format raised (EST-4); URL from the domain (DOM-5) |
| `hd-dashboard` | TLS on 443, `CERT_OPTIONAL`, the host from the certificate, no token (EST-5–EST-10); the firmware key pin (BOOT-5); list lag and cut-off states (REV-12); renewal states (CRT-7); the issuance log checks (AUD-2) |
| `hd-manager` | `enrol`, `enrol-key`, `cut-off`, `revoke-key`, `push-keys` (EST-13, ENR-6); passphrase checks (EST-12); `manager_keys` setting (EST-14); the log cross-check (AUD-3) |
| `hd-repo` | nginx on 443 only, TLS 1.3, server certificate (TLS-2); the signing user and the subkey (BLD-1); `hd-repo-upload` forced command and `AuthorizedPrincipalsFile` (BLD-5); `SHA256SUMS.gpg` (TLS-8) |
| `hd-buildserver` | the upload key with a certificate (BLD-6); no `accept-new` for estate hosts (SSH-3) |
| `hd-installer` | https Debian sources and debootstrap (TLS-6); the clock over https (TLS-7); the domain (DOM-2); the closing note (ENR-6) |
| `livecd` | `--mirror-*` over https (TLS-6); `openssl` in the package list (TLS-7); `mok.key` removed (BOOT-9); the tools of a vault session (VLT-8) |
| `buildenv/Dockerfile` | https Debian sources (TLS-6) |
| docs | `docs/Livecd/Overview.md` (TLS-8); the vault procedures (VLT-8); the limits of the pin (BOOT-7); [Estate management](Estate%20management.md) (§18, point 8) |

## 20. ADRs

Written in `docs/adr/` with this spec and accepted by the owner:

- [0006](../adr/0006-keys-made-on-their-machine.md): keys are made on their machine and certified centrally; the offline vault is the only central store of private keys (ticket 02).
- [0007](../adr/0007-repository-key-in-the-vault-with-subkeys.md): the repository primary key lives in the offline vault, with yearly signing subkeys shipped in a keyring package (ticket 02).
- [0008](../adr/0008-always-on-issuer-with-offline-root.md): one Estate CA, an always-on issuer in its own VM, an offline root and standby ssh CA keys in the vault, new identities only on a manager-signed request (ticket 05).
- [0009](../adr/0009-no-http-and-anchors-pushed-from-a-manager.md): no plain HTTP in the estate, only full names under the name constraint, trust anchors pushed from a manager after a fingerprint check on the console; supersedes ADR 0005 from 2.0 on (ticket 10).
- [0010](../adr/0010-cut-offs-are-permanent.md): revocation lists that never expire, ssh keys revoked by public key, and cut-offs undone only by enrolling again with new keys (tickets 06, 12).
- [0011](../adr/0011-issuance-log-is-the-source-of-truth.md): the issuance log on `ca`, not the dashboard, says which systems are in the estate (ticket 24).
- [0012](../adr/0012-copies-of-the-offline-vault.md): the copies of the offline vault, and the sealed passphrase as the one exception to no central storage of passwords (ticket 24).

Written after 2.0:

- [0015](../adr/0015-data-pools-encrypted-at-the-root.md): every data pool is encrypted at the pool root, with a pool key of 64 hex characters on the rpool that hd-base loads at boot; a plaintext pool is emptied and created again (§21).
- [0016](../adr/0016-one-touch-opens-the-estate-for-2-minutes.md): one touch of the owner's FIDO2 key gets a session certificate of 2 minutes, held by an agent of its own on the desktop, which opens new connections to every host of the estate; the window is fixed (SSH-5–SSH-8, SSH-10, SSH-11, SSH-17, SSH-18, threat d).

## 21. Data pools

Added on 2026-12-26 with [ADR 0015](../adr/0015-data-pools-encrypted-at-the-root.md): §2 took the disks of the VMs and their backups to be on the encrypted rpool, while a VM host may keep them on other pools. A data pool is a ZFS pool of a physical system besides its rpool and bpool that stays attached, such as one with the disks of the VMs or their backups; a backup drive of `hd-backup-prep` is not one (K11). The tasks are in [Procedures and tasks](../Procedures/Procedures%20and%20tasks.md#data-pools).

- **STOR-1** [2.36] Every data pool is encrypted, with the pool as its encryption root: `encryption=aes-256-gcm`, `keyformat=hex`, `keylocation=file:///etc/hyprdebian/hd-base/pool-keys/<pool>.key` (`/etc/zfs/keys/<pool>.key` from 2.36 to 2.39), inherited by every dataset in it. A pool that is not encrypted is emptied, created again encrypted and filled again; it is not encrypted dataset by dataset.
- **STOR-2** [2.36] The pool key is 64 hex characters from the random source of the kernel, in `/etc/hyprdebian/hd-base/pool-keys/<pool>.key` on the encrypted rpool, `0440 root:sudo`; the folder is `0750 root:sudo`, made by hd-base (ACC-10). It was `/etc/zfs/keys` from 2.36 to 2.39.
- **STOR-3** [2.36] The pool keys load at boot without a question, after the pools are imported and before their datasets are mounted and libvirt starts: `hd-zfs-load-keys.service` of hd-base, before `zfs-mount.service` and `zfs-volume-wait.service`, and the drop-in of hd-qemu-kvm, which starts libvirtd after it and after `zfs-volumes.target`. A key that cannot be loaded fails the unit, naming its pool, so the host is red; the other keys load and the boot goes on.
- **STOR-4** [2.36] Each pool key is in the owner's `hd-backup`, the folder `/etc/hyprdebian/hd-base/pool-keys` in a fileset backed up without `sudo` to a carrier, and printed on paper, on a sheet of its own kept next to the paper copy of the offline vault. The procedures of the vault do not change.
- **STOR-5** [2.36] A disk that once held plaintext data is wiped before it leaves the house. Creating a pool again encrypted does not erase the old blocks, so once it is filled again its SSDs are trimmed with `zpool trim`, which discards every block the new pool does not use; the data received overwrites the others. The trim runs while the pool is in use and can be suspended at any moment, unlike a discard of the whole disk before the pool is created, which cannot be stopped once it runs and keeps everything on the pool down until it ends.
- **STOR-6** [2.40] No pool key is ever in an initrd, a UKI or on an ESP: the pool keys live in `/etc/hyprdebian/hd-base/pool-keys/`, which no initramfs hook copies, and `hd-bootloader-update` refuses an initrd that holds a file named by the keylocation of an encryption root, and writes no UKI from it. The zdev hook of Debian's `zfs-initramfs` copies all of `/etc/zfs` into every initrd, and the ESPs are not encrypted, so a pool key in `/etc/zfs` would open its pool to whoever has a drive with an ESP (threat e).

