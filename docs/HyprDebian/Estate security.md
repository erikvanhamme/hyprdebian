## Introduction
From HyprDebian 2.0 on, the estate rests on one Estate CA instead of trust on first use, hand-copied keys, tokens and plain HTTP. Every system, service and FIDO2 key of the owner has a certificate of limited lifetime, renewed without anyone present; a new identity needs the approval of the owner on a manager; and revoking one reaches every system within about 15 minutes. This page is the overview for the owner: what runs where, what runs when, what to do when `ca` is down, and when the offline vault is opened. The package pages and the man pages have the details.

The decisions behind it are in the ADRs: keys are made on their machine and certified centrally ([0006](../adr/0006-keys-made-on-their-machine.md)), the repository key lives in the vault with yearly subkeys ([0007](../adr/0007-repository-key-in-the-vault-with-subkeys.md)), an always-on issuer with an offline root ([0008](../adr/0008-always-on-issuer-with-offline-root.md)), no plain HTTP and anchors pushed from a manager ([0009](../adr/0009-no-http-and-anchors-pushed-from-a-manager.md)), permanent cut-offs ([0010](../adr/0010-cut-offs-are-permanent.md)), the issuance log as the source of truth ([0011](../adr/0011-issuance-log-is-the-source-of-truth.md)) and the copies of the offline vault ([0012](../adr/0012-copies-of-the-offline-vault.md)). Jobs stay signed by a manager, as before ([0001](../adr/0001-jobs-signed-by-manager.md)). The requirements, with the IDs the package pages refer to, are in [Security](../Requirements/Security.md). The words are those of the [Glossary](Glossary.md).

## What runs where
| Where | What | Page |
| --- | --- | --- |
| Every system | The anchors in `/etc/hyprdebian/ca` (the estate root, the ssh CA keys, the CRL file and the KRLs) and the machine certificate, installed by enrolment; the revocation fetch and the renewal of certificates; the ssh config of the estate, with the host certificate, `@cert-authority` for the hosts and the user CA in sshd; apt to `https://repo.<domain>/` with the estate root alone. | [hd-base](../packages/hd-base.md#estate-anchors-and-timers) |
| Every managed system | `hd-agent`, which reports to `https://dash.<domain>/` with the machine certificate, and runs only jobs signed by a key of its `manager_keys`. | [hd-agent](../packages/hd-agent.md) |
| Desktops and laptops | The owner's FIDO2 key handles in `~/.ssh` with their login and upload certificates, renewed by `hd-ssh-cert` through the root service `hd-ssh-renew`; the session certificate of 2 minutes in the session agent, which one touch gets for new connections to every host; the ControlMaster of 2 minutes per host; `hd-askpass` for the touch; the estate root in Firefox. | [hd-desktop](../packages/hd-desktop.md#the-owners-ssh-certificates) |
| A manager | `hd-manager` with the manager key, the setting `manager_keys`: enrolment, the owner's FIDO2 keys, cut-offs, revocations and jobs, each signed with the manager key, and the cross-check of the issuance log. | [hd-manager](../packages/hd-manager.md) |
| `ca` | The issuer, `hd-ca.service` on port 443: renewals, requests of the managers, the CRL file, the KRLs and the issuance log. Nothing else runs there. | [hd-ca](../packages/hd-ca.md) |
| `repo`, `repo-dev` | nginx on port 443 with the server certificate of the role; the signing subkey of the repository, held by the user `repo-sign`; uploads by certificate alone, under the forced command `hd-repo-upload`. | [hd-repo](../packages/hd-repo.md) |
| `dash` | The dashboard on port 443 with the server certificate of the role: the reports, the jobs, the firmware key pins, and the checks of the issuance log. | [hd-dashboard](../packages/hd-dashboard.md) |
| The build server | The upload key of `hd-buildserver` with its upload certificate. | [hd-buildserver](../packages/hd-buildserver.md) |
| `vmhost` | The VM host of `ca`, `repo`, `repo-dev`, `build` and `dash`, and so their trust boundary: root there holds all of them. | |
| The offline vault | Two LUKS2 sticks, home and work, and a paper copy: the X.509 root, the standby ssh CA keys and the primary keys of the repositories. Opened only on the live ISO with the network unplugged. | [Offline vault](Offline%20vault.md) |

The lifetimes, renewed at two thirds:

| Certificate or key | Lifetime | Renewed |
| --- | --- | --- |
| Machine, server, ssh host, login and upload certificates | 12 weeks | at 8 weeks, by a timer, without anyone present |
| X.509 intermediate | 2 years | every year, in a session of the offline vault |
| Signing subkey of a repository | 1 year | every year, at least 2 months before it expires, in the same session |
| X.509 root | 20 years | never: a new root is a new estate |
| Online and standby ssh CA keys, primary keys of the repositories | no end | only after a compromise |

## The timers
| Timer | Where | When | What |
| --- | --- | --- | --- |
| `hd-revocation-fetch.timer` | every system | every 15 minutes, up to 5 minutes later at random | Fetches the CRL file and the KRLs from `ca`, keeps only newer ones, reloads the dashboard and the issuer after a new CRL, and ends the ssh logins a new user KRL revokes. |
| `hd-cert-renew.timer` | every system | every 6 hours, up to an hour later at random | Renews the machine, server, host and upload certificates of the system at 8 weeks. |
| `hd-ssh-cert.timer` (user) | desktops and laptops | a minute after the login, then every 6 hours | Renews the owner's login and upload certificates at 8 weeks. The ssh hook also renews one that ends within a day before a connection. |
| `hd-agent.timer` | every managed system | every 15 minutes | Sends the report, with the firmware key pin, the lists and the certificates of the system. |
| the log fetch of `hd-dashboard.service` | `dash` | at its start and every 15 minutes | Fetches the issuance log from `ca` and checks it. |
| `hd-repo-update.timer` | `repo`, `repo-dev` | every day at 23:00 | Signs the repository again with the signing subkey; a `Release` file is valid for 7 days. |

The revocation fetch, the renewals and `hd-ssh-cert` do nothing on a system without the anchors, and keep what the system has when `ca` cannot be reached.

## What the owner does
The owner runs each of these; none is for a helper to run. The man pages have the options.

| When | Do |
| --- | --- |
| A new system, or one of 1.x | On a manager, `hd-manager enrol <host>`, and compare the fingerprint with the banner on its console. |
| A role added to a system later | `hd-manager enrol <host>` again: it asks only for what is missing. |
| A new FIDO2 key | `hd-manager enrol-key <pubkey-file> <user>@<key name>`, then the key handle to `~/.ssh` of each desktop and `hd-ssh-cert renew <key>` there. |
| A FIDO2 key lost | `hd-manager revoke-key <key ID>`; take it out of `key_handles`. |
| A system lost, stolen, compromised or retired | `hd-manager cut-off <host>`; then `hd-dashboard forget <host>` on `dash` if wanted. It comes back only with `hd-manager enrol <host> --replace` and new keys. |
| A system reinstalled | `hd-manager enrol <host> --replace`. |
| A manager key added or removed | Change `manager_keys` in the settings of each manager, then `hd-manager push-keys all`. |
| The PK, KEK or db of a system changed, ROM hashes included | `hd-dashboard forget <host>` on `dash`, so the next report pins the new hash. |

What the dashboard shows red or yellow about the estate, and what each means, is in [hd-dashboard](../packages/hd-dashboard.md#the-estate): another firmware key pin, a cut-off system, lists more than an hour behind, a failed renewal, a certificate due within a day, a broken issuance log, and a certificate that no system reports a day after its issue. The dashboard can be blinded by whoever holds `dash`; the cross-check that `hd-manager` runs before it signs anything is the one check outside its reach.

## Starting an estate
A new estate looks like a chicken and egg problem: the VM host runs `ca`, and every system of the estate needs `ca`. There is no loop, because nothing needs `ca` to be installed, only to be enrolled:

- **The installation needs nothing of the estate.** `hd-installer` takes the hd-* packages and the kernel from the local repository of the live ISO and Debian from the Debian mirrors, and gives the new system no key and no anchor of the estate (RULE-7), see [hd-installer](../packages/hd-installer.md). `vmhost`, `ca` and the others install from the ISO and run without the estate.
- **Enrolment comes later, and is a step of its own.** A system that is not enrolled works: it has the Debian repositories, a password login and ufw. `vmhost` is enrolled last, like any other system, once `ca`, `repo` and `dash` run on it.
- **`ca` certifies itself.** `hd-ca init` takes the export of the offline vault and issues the certificates of `ca` on its own console; it is the one system whose certificates do not come from a manager, which later only does the rest of its enrolment, see [hd-ca](../packages/hd-ca.md#setting-up-ca-hd-ca-init).
- **Before `repo` is enrolled, no system has a HyprDebian source.** The packages the first systems need, `hd-qemu-kvm`, `hd-ca`, `hd-repo`, `hd-dashboard` and `hd-manager`, come as debs from the build on the plain stick, and the first upload to `repo` uses a plain ssh key in its `authorized_keys`, which it takes until its enrolment.

The first manager comes before `ca`, as `hd-ca init` takes the public keys of the managers. `repo` comes before `dash`: the last step of every enrolment is `apt-get update` against `https://repo.<domain>/`, and `hd-manager` checks the issuance log against the dashboard only once `dash` holds its server certificate. `dash` comes before the manager's own enrolment and before any other system, so the cross-check of the issuance log runs from then on.

The procedure is [New Estate](../Procedures/New%20Estate.md). Its order was rehearsed on the test estate, in a rehearsal of the move of the live estate from 1.x; a start from nothing differs in the first upload to `repo` and in the debs from the plain stick.

## When ca is down
A system keeps its last lists and every certificate it holds, so nothing fails at once. While `ca` is down:

- nothing is renewed, and nothing new is issued: no enrolment, no `enrol-key`;
- no cut-off and no `revoke-key`: a compromised system cannot be cut off until `ca` is back;
- `hd-manager` stops before it signs anything, also a job, as it cannot check the issuance log; jobs the agents accepted before still run;
- the dashboard warns once it has not fetched the issuance log for an hour;
- the ssh hook of `hd-ssh-cert` gives up after 3 seconds, and ssh goes on with the certificate it has.

Certificates are renewed at 8 weeks of 12, so an outage of up to 4 weeks breaks nothing. After that, the certificates of the systems end one by one: the owner's logins, the server certificates of `repo` and `dash`, and the machine certificates, after which a system can renew nothing and is enrolled again.

1. **Restore `ca`** from its backup, kept off `vmhost`, on another VM host with `sudo hd-restore-vm <backup folder>`, see [hd-backup](../packages/hd-backup.md). It keeps its name and its keys, so the systems trust it as before.
2. **When the owner's login certificates ran out** first, a [break-glass certificate](Offline%20vault.md#break-glass-certificate) of 1 week from the standby user CA key gets the owner in, enough to restore `ca`: a session of the offline vault. Every system trusts the standby user CA next to the online one.
3. **When `ca` is compromised**, or `vmhost`, a restore is not enough: follow [Issuer compromise](Offline%20vault.md#issuer-compromise), which revokes every intermediate from the vault, makes new ssh CA keys, and installs `ca` fresh. `hd-manager cut-off ca` is refused.

A restore brings back the issuer as it was at its backup, and what it did after that is lost:

- Its issuance log is shorter than what the dashboard checked, so the dashboard shows it red and `hd-manager` stops, until `sudo hd-dashboard reset-log` on `dash`.
- A certificate it issued after the backup is not in its log. A system whose machine certificate was renewed since then can no longer renew with it; enrol it again with `hd-manager enrol <host> --replace` before that certificate ends. The dashboard shows its failed renewal.
- A cut-off or `revoke-key` done after the backup is gone from its lists: do it again.
- Its CRL Number and `krl_version` are those of the backup too, and a system keeps only lists with higher numbers than the ones it holds. Lists that the restored issuer writes reach the systems only once its numbers pass those, one higher for every list it writes.

## The offline vault through the year
The offline vault is opened about once a year, see [Offline vault](Offline%20vault.md) for every command. A session is on the live ISO with the network unplugged, never on `ca`, and the vault passphrase is never typed on a system of the estate. Whenever stick 1 changes, it is copied to the third stick, which goes to work on the next working day; the stick that comes back is wiped.

| Session | How often | In the session | After it |
| --- | --- | --- | --- |
| Yearly renewal | once a year, at least 2 months before the signing subkeys expire | A new intermediate; a new signing subkey of `repo` and of `repo-dev`; the export for `ca` and for each repository host, with the new version of hd-archive-keyring; stick 1 copied. | `sudo hd-ca update` on the console of `ca`; `sudo hd-repo-key import` on `repo` and `repo-dev`, which adds the package to the repository; the systems take it with their weekly `hd-up`. |
| Init | once per estate | The root, the first intermediate, the ssh CA keys, the primary keys of the repositories, the anchors for the first manager, the paper copy. | `hd-ca init` on a fresh `ca`, then the enrolment of `repo`, `dash`, the first manager and every other system. |
| Paper check | once, after the first paper copy | A scratch vault restored from paper alone. | |
| Break-glass | only when a login certificate ran out with `ca` down | A login certificate of 1 week. | Restore `ca`. |
| Stolen subkey | only when a signing subkey or a repository host is stolen | The subkey revoked and a new one made; the export with the new keyring package. | `hd-manager push-keyring <deb> all` at once, then the import. |
| Issuer compromise | only when `ca` or `vmhost` is compromised | Every intermediate revoked, a new one, new ssh CA keys, a new paper copy. | `ca` installed fresh; the new anchors pushed to every system. |

A plain stick carries the exports between the session and the console of `ca` or a repository host, each encrypted under a passphrase of that one transfer, which `age` makes and which is thrown away after the import.
