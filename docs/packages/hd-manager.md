## Introduction
The package `hd-manager` makes a system a manager of the estate: it makes the jobs, signs them with the manager key and sends them to the dashboard, see [hd-dashboard](hd-dashboard.md#jobs), which hands them out to the agents of [hd-agent](hd-agent.md). An agent only runs a job that is signed by one of its `manager_keys`, see [ADR 0001](../adr/0001-jobs-signed-by-manager.md). The dashboard is `https://dash.<domain>/` of the estate domain of this system; `hd-manager` reaches it over TLS 1.3 and takes it only when its certificate chains to the estate root in `anchors`, for that name. It sends no client certificate: the jobs prove themselves by their signatures. The estate can have several managers; they share one sequence of job numbers.

A manager also enrols the systems in the estate, see [Enrolment](#enrolment): it checks their host key against the console, pushes the anchors and `manager_keys`, and sends the requests of their certificates, signed with the manager key, to the issuer of [hd-ca](hd-ca.md). The issuer makes a certificate for a new identity only on such a request (CA-9). `enrol-key` enrols a FIDO2 key of the owner, `push-keys` writes a changed `manager_keys` into the systems, and `push-keyring` installs the package `hd-archive-keyring` on them, see [The keyring package](#the-keyring-package). `cut-off` revokes every certificate of a system and `revoke-key` one FIDO2 key of the owner, both without undo, see [Cut-offs and revocations](#cut-offs-and-revocations). Before any of them signs, it compares the issuance log of the issuer with what the dashboard saw of it, see [The cross-check of the issuance log](#the-cross-check-of-the-issuance-log).

`hd-manager` runs as the user, never as root. The manager key is a passphrase-protected Ed25519 key in `~/.ssh`, and the settings are those of the user, in `~/.config/hyprdebian/config.json`. Installing the package sets nothing up.

The package comes with the man page `man hd-manager`.

## Building the package
The package is built from `packages/hd-manager` in this repository:
```
cd packages/hd-manager
make deb
```

This builds `build/hd-manager_<version>_all.deb`, with the version from `version.json`. Raise the version there for every package that is handed out. It depends on `python3`, `openssh-client` and `hd-base` 2.19 or later, whose module `hyprdebian.job` signs the jobs, see [hd-base](hd-base.md#jobs), `hyprdebian.ca_request` the requests to the issuer, `hyprdebian.estate` and `hyprdebian.issuance` reach the issuer and the dashboard and check the log of the issuer, and whose `/usr/lib/hd-base/hd-enrol-system` enrol pushes (2.19 and later install the rest of an enrolment without new keys), see [hd-base](hd-base.md#enrolment); it suggests `hd-dashboard`. Run from this repository, it takes those from `packages/hd-base`. Install it with:
```
sudo apt install ./build/hd-manager_<version>_all.deb
```

The files involved are:
```
packages/hd-manager/Makefile
packages/hd-manager/version.json
packages/hd-manager/hd-manager
packages/hd-manager/defaults.json
packages/hd-manager/deb/control
packages/hd-manager/man/hd-manager.1
packages/hd-manager/tests/test_manager.py
packages/hd-manager/tests/test_enrol.py
packages/hd-manager/tests/test_revoke.py
```

## Setting up a manager
Make the manager key, which asks for its passphrase, and print its public key:
```
hd-manager key
```

Put the public keys of all managers in the setting `manager_keys` of each manager, the one list kept by hand (EST-14, RULE-8), and give the issuer the list at `hd-ca init`, see [hd-ca](hd-ca.md). Enrolment writes it into the agent of every system and the dashboard, and `hd-manager push-keys` writes it again after a change; a job or request signed by any key on the list is valid.

The first manager gets the public anchors of the estate by hand, from the vault session that made them (`hd-ca vault anchors`, see [Offline vault](../HyprDebian/Offline%20vault.md)); point the setting `anchors` at that folder until the manager has enrolled itself, over ssh to its own name, which installs them in `/etc/hyprdebian/ca`, the default.

Without the anchors, on a system of 1.x, `manager_keys` is set by hand. On each managed system and on the dashboard, with all the keys of the managers:
```
sudo hd-config-update hd-agent '{"manager_keys": ["ssh-ed25519 AAAA... hd-manager@desk"]}'
sudo hd-config-update hd-dashboard '{..., "manager_keys": ["ssh-ed25519 AAAA... hd-manager@desk"]}'
```

`hd-config-update` replaces the whole key, so give the other settings of it too.

## Settings
The settings are the key `hd-manager` of `~/.config/hyprdebian/config.json`; a setting that is missing has its default value, from `/usr/share/hd-manager/defaults.json`.

| Key | Default | |
| --- | --- | --- |
| `key` | `"~/.ssh/hd-manager"` | The private manager key; its public key is next to it, with `.pub`. |
| `manager_keys` | `[]` | The public keys of all managers, one ssh public key each; `enrol` and `push-keys` write them into the systems. |
| `anchors` | `"/etc/hyprdebian/ca"` | The folder with the anchors `enrol` pushes, `estate-root.pem`, `host-ca.pub` and `user-ca.pub`; the estate root also checks the issuer and the dashboard. It may hold the package `hd-archive-keyring_<version>_all.deb`, which `hd-ca vault anchors` writes: `enrol` and `push-keyring` push the newest one there as long as this system has no `hd-archive-keyring`, and never once it has, see [The keyring package](#the-keyring-package). |
| `key_handles` | `[]` | The paths of the owner's FIDO2 key handles in `~/.ssh`, each with its `.pub`, which `enrol` copies to the systems with hd-desktop, and with which, and their certificates `<key>-cert.pub`, it logs in before `hd-harden --ssh`. |

They are set without sudo:
```
hd-config-update hd-manager '{"key": "~/.ssh/hd-manager", "anchors": "/etc/hyprdebian/ca"}'
```

## hd-manager
```
hd-manager key
hd-manager schedule upgrade | reboot <host>... | all [--at <time>] [--expires <time>]
hd-manager jobs [<host>]
hd-manager enrol <host> [--address <address>] [--dev] [--replace]
hd-manager enrol-key <pubkey-file> <key ID>
hd-manager push-keys <host>... | all
hd-manager cut-off <host>
hd-manager revoke-key <key ID>
```

It exits with 0 on success, 1 on an error and 2 on wrong arguments. It refuses to run as root.

### key
`key` makes the manager key with `ssh-keygen -t ed25519` when there is none, which asks for its passphrase, and prints the public key. The passphrase cannot be empty: a new key that opens without one is removed again, and `key` fails. An existing key that opens without a passphrase gives a warning, `Warning: the manager key <path> opens without a passphrase.`, but for a key on a security key, of type `sk-ssh-ed25519@openssh.com`, which needs a touch and no passphrase. `hd-manager` reads that from the header of the private key file, in the format of OpenSSH, without opening the key. When only the private key is there, `ssh-keygen -y` reads the public key from it, which asks for the passphrase too.

### schedule
`schedule` makes a job for each host, with the command `upgrade`, which runs `hd-up --unattended` on the system and never reboots, or `reboot`, which restarts the system once no upgrade, backup or restore runs on it, see [hd-agent](hd-agent.md#reboot). It signs them all and sends them to the dashboard with `POST /jobs`. The dashboard stores them all or none.

- The hosts are those of `GET /api/hosts` of the dashboard. A host the dashboard does not know is refused, and so is a host whose last report is from `hd-report`, of format 1, which runs no jobs. `all` makes a job for every host whose last report is from `hd-agent`, of format 2 or later, and leaves out the systems that still run `hd-report`. An agent older than hd-agent 0.16 ignores a `reboot` job, which then expires.
- `--at` is when the job may run, its `not_before`; the default is now. `--expires` is when it expires if it has not run; the default is 24 hours after `--at`. A time is `HH:MM`, the next time the clock shows it, or a date with an optional time, such as `2026-11-19 03:00` or `2026-11-19`, in local time unless it has a time zone. A time in the past is refused.
- The jobs are signed in one run of `ssh-keygen -Y sign`, so the passphrase is asked for once for all of them; with the key in `ssh-agent`, not at all. When the key opens without a passphrase, `schedule` gives the warning of [key](#key) before it signs.

```
hd-manager schedule upgrade desk box --at 03:00
hd-manager schedule reboot desk box --at 04:00
hd-manager schedule upgrade all --at "2026-11-21 02:00" --expires "2026-11-21 06:00"
```

#### Sequence numbers
Every job has a sequence number, one sequence for the estate, which only goes up: an agent never accepts a job whose number is not above that of the last one it accepted. A sequence number is the time the job is signed, in microseconds since the Unix epoch, from the clock of the manager; the jobs of one run of `schedule` take consecutive numbers from that time. The agents and the dashboard refuse a job more than 5 minutes ahead of their clock, so the clock of the manager must be synchronised. `schedule` asks the dashboard for no number and keeps no counter; a file `~/.local/state/hd-manager/sequence` of an older version is no longer read and is left where it is.

When another manager took the numbers in the meantime, the dashboard refuses the jobs with 409; `schedule` then takes new numbers from its clock and signs again, which asks for the passphrase again, up to 3 times. When the highest number the dashboard has seen, which the 409 names, is ahead of the clock of the manager, `schedule` stops with a message that its clock is behind.

### jobs
`jobs` lists the jobs of `GET /api/jobs` of the dashboard, of all hosts or of one: their sequence number, host, command and state, `waiting`, `scheduled`, `ok`, `failed`, `expired` or `cancelled`, see [hd-dashboard](hd-dashboard.md#jobs), when they may run and expire, and when they started and ended.

## The cross-check of the issuance log
Every command but `key` and `jobs` starts with the cross-check of AUD-3, the one check of the dashboard outside its own reach (AUD-7): it asks the dashboard for the number and hash of the last entry of the issuance log it checked, `GET /api/log`, see [hd-dashboard](hd-dashboard.md#the-estate), then fetches the log from `https://ca.<domain>/log` itself, checks its chain with `hyprdebian.issuance` of hd-base, and compares the two. The dashboard is asked first, so the log of `ca` is never older than what it saw. They agree when the dashboard has the same entry at its number and is not behind, or is behind only by entries written since its last check, which is less than an hour ago: it fetches the log every 15 minutes. The check fails, and names the difference, when:

- the log of `ca` is broken: an entry that does not hold the hash of the one before, a number out of place, a line that is not canonical JSON;
- the dashboard cannot be reached, has not checked the log yet, or holds it as broken, until `hd-dashboard reset-log`;
- the dashboard has seen more entries than `ca` serves: entries at the end were removed from the log of `ca`, or the dashboard was given another log;
- an entry has another hash at the dashboard than at `ca`: one of them was given another history;
- the dashboard is behind by an entry that was written more than a minute before its last check, so it was in the log the dashboard checked;
- the dashboard is behind, and its last check is more than an hour ago.

A failed check stops the command before it signs anything, with `Error: The cross-check of the issuance log failed. <difference> Nothing was signed.` For `cut-off` and `revoke-key`, which only take trust away and may be what a failed check calls for, a difference with the dashboard is a warning and the command goes on; a broken log of `ca` stops them too, and with `ca` unreachable they say that `ca` is restored first.

With `all`, of `schedule` and of `push-keys`, it also compares the hosts of `GET /api/hosts` with the systems that have a valid machine certificate in the log that is not cut off, and warns of each difference, without stopping: `Warning: The issuance log has a valid machine certificate of <hosts>, which the dashboard leaves out of its hosts.`, and `Warning: The dashboard shows <hosts>, without a valid machine certificate in the issuance log.`, such as a system of 1.x not enrolled yet or a cut-off system whose card stays until `hd-dashboard forget`.

There is nothing to compare with as long as the log holds no valid server certificate of `dash.<domain>`, before `dash` is enrolled or after it was cut off: then the command says so in a note and goes on. `enrol dash` does not ask the dashboard either, as the system it enrols is the dashboard.

## Enrolment
`enrol <host>` enrols one system, a new install or one of 1.x, with the steps of ENR-6. The issuer is `https://ca.<domain>/`, the domain that of the key `hd-network` of this system, checked against the estate root of `anchors`; the system is reached at `<host>.<domain>`, or at `--address` when DNS does not know it yet.

1. It fetches the issuance log of the issuer and checks its chain. `ssh-keyscan` gives the Ed25519 host key of the system; a key in the host KRL of the issuer, that of a system that was cut off, is refused with the steps of [cut-off](#cut-off). `enrol` shows its fingerprint in the form of the banner of `hd-issue`, `SHA256:` and 43 characters. The owner compares the whole string with the console of the system and types `yes`; anything else stops it, and nothing has changed.
2. All further connections use only that key, from a `known_hosts` file of their own with `StrictHostKeyChecking yes`, over one `ControlMaster`, so the login, with the password of the user on a new install or the owner's old key on 1.x, happens once.
3. It copies with `scp`, into a temporary folder in the home of the user: the anchors, the current CRL file and KRLs fetched from `ca`, `manager_keys`, the package `hd-archive-keyring`, as [The keyring package](#the-keyring-package) gets it, the templates of the apt source and of the apt settings of the estate, and `hd-enrol-system` of its own hd-base.
4. It runs `sudo python3 <folder>/hd-enrol-system prepare`, which refuses another host name or domain, and a package `hd-archive-keyring` that does not pass its checks, before anything reaches the issuer, and makes the new keys on the system, see [hd-base](hd-base.md#enrolment).
5. It fetches the request and shows one summary: the full name, the roles, the version of HyprDebian, the fingerprint of each new key, computed here from the request, and what the issuer already holds for the name. A name that holds valid certificates is refused, unless `--replace`, which cuts them off in the same request; when every one is expired or revoked the enrolment goes ahead and the summary says so (ENR-9). One `yes` signs the request with the manager key and sends it to the issuer; the system never talks to the issuer during its enrolment.
6. It copies the certificates back, with the new lists after `--replace`, and on a system with hd-desktop the key handles of `key_handles`; `hd-enrol-system install` checks and installs them with everything else, `hd-archive-keyring` with `dpkg -i` before the apt source, and enables the timers of hd-base.
7. `sudo apt-get update --error-on=any` shows that the https source works, with the keyrings of the package: a source it cannot reach stops the enrolment there. On a system of 1.x `sudo hd-up` follows, the upgrade to 2.x with its snapshot; the reboot is left to the owner.
8. On a system with hd-desktop and with `key_handles`, `hd-ssh-cert renew <key>...` runs as the user it logs in as, for the key handles it copied: it gets their login and upload certificates from the issuer through the machine certificate of the system and writes them next to them in `~/.ssh`, see [hd-desktop](hd-desktop.md#the-owners-ssh-certificates). When it fails, the system is enrolled, and the user timer of `hd-ssh-cert` tries again at the next login.
9. A new login the 2.0 way, apart from the `ControlMaster`, which runs `true`: the host only through `@cert-authority` with the host CA keys of `anchors` for its full name, checked against the host KRL of the issuer, without any `known_hosts` of the user or the system; the login only with a key handle of `key_handles` and its certificate `<key>-cert.pub` in this `~/.ssh`, as `hd-ssh-cert` of this system writes it, with only the certificate types in `PubkeyAcceptedAlgorithms`, so neither a password nor a key alone in an `authorized_keys` gets in. One touch of the FIDO2 key. Only when that login works does `sudo hd-harden --ssh` run, which turns password logins and the `authorized_keys` off, so the system takes certificates of the user CA alone, see [hd-base](hd-base.md#hd-harden); sshd takes them from step 6 on, by the drop-in of `hd-estate-ssh`. When the login fails, or no key handle has a certificate here, nothing is hardened, the old login stays and `enrol` says so and ends with an error; the system is enrolled. With an empty `key_handles`, as on the first manager before `enrol-key`, it says that the system is not hardened, and ends without one. When `hd-harden --json` on the system shows ssh `on` already, this step is left out. The `authorized_keys` files stay on disk, unused.

Run again on an enrolled system, `enrol` asks only for the identities of a role added later, without new machine or host keys (ENR-8). When the system holds every certificate of its roles already, `enrol` makes no keys and sends nothing to the issuer: the summary says so, and a `yes` goes on with steps 6 to 9, the anchors, the lists, `manager_keys`, the keyring package (the same version is left as it is), the apt source, `apt-get update` (and `hd-up` on 1.x), `hd-ssh-cert renew` on a desktop and the hardening after a login with a certificate. That is how `ca`, which holds its certificates from `hd-ca init`, joins the estate, and how `repo`, `dash` and the first manager, enrolled before `key_handles` was set, are hardened, see [New Estate](../Procedures/New%20Estate.md#9-harden-and-add-the-agents). That costs two touches of the FIDO2 key: the connection of step 2 logs in with it too, once the manager has its certificates, and step 9 makes a login of its own. `--replace` makes every key new. `--dev` links the system to `https://repo-dev.<domain>/`.

```
hd-manager enrol client
hd-manager enrol new-box --address 192.168.1.57
```

### enrol-key
`enrol-key <pubkey-file> <key ID>` enrols a FIDO2 key of the owner: it shows the Key ID and the fingerprint of the public key, and on a `yes` sends a request signed with the manager key, which has the issuer certify the key for logins and uploads. The Key ID is `<user>@<key name>` and is used once: a replacement key gets a new one. The desktops get the certificates themselves with `hd-ssh-cert renew`, from then on: `enrol` of a desktop runs it for the key handles of `key_handles`; for a key enrolled later, copy its key handle and `.pub` to `~/.ssh` of each desktop and run `hd-ssh-cert renew <key>` there.

### push-keys
`push-keys <host>... | all` writes `manager_keys` of the settings into the settings of hd-agent, hd-dashboard and hd-ca on each system, those that are installed, over ssh as usual, one connection per host, with `hd-enrol-system push-keys`; it restarts hd-dashboard and hd-ca. `all` is every system with a valid machine certificate in the issuance log of the issuer (AUD-4). A host that fails is named at the end, and the command exits with 1.

### push-keyring
`push-keyring [<deb>] <host>... | all` installs the package `hd-archive-keyring` on each system, over ssh as usual, one connection per host, with `hd-enrol-system install-keyring`, which checks it as enrolment does and leaves the version installed already as it is. `all` is every system with a valid machine certificate in the issuance log of the issuer. Without `<deb>` the package is the one enrol pushes, see [The keyring package](#the-keyring-package). With `<deb>`, `hd-archive-keyring_<version>_all.deb`, it installs that package on this system first, with `sudo` and `install-keyring`, and leaves this system out of the hosts; when that fails nothing is pushed. A host that fails is named at the end, and the command exits with 1.

```
hd-manager push-keyring /media/plain/hd-archive-keyring_4_all.deb all
hd-manager push-keyring client
```

### The keyring package
The keyrings of the repositories reach a system only in the package `hd-archive-keyring`, by a push of a manager, at enrolment and with `push-keyring` (BLD-2). The system checks a pushed package before it installs it, see [hd-archive-keyring](hd-archive-keyring.md#enrolment), so a push brings only new subkeys and revocations of the keys it trusts already. Where the manager gets the package:

- On a manager that has `hd-archive-keyring` installed: `apt-get download hd-archive-keyring` from the repository, right before the push, after an `apt-get update` of `/etc/apt/sources.list.d/hyprdebian.sources` alone into lists and a cache of its own in a temporary folder, without root, so old lists of this system never give an old package, checked with `hd-enrol-system check-keyring` against its own. A failure is an error.
- On a manager without it, the first of an estate before its own enrolment: the newest `hd-archive-keyring_<version>_all.deb` in the folder of the setting `anchors`, which `hd-ca vault anchors` wrote, checked the same way. Once the manager has the package, the folder of the anchors is never used for it, so an old copy there is never pushed.
- After a revocation of a subkey, when the manager's own apt fails as well: the package on the plain stick of the vault session, with `push-keyring <deb> all`, before `hd-repo-key import` on the repository host, see [hd-archive-keyring](hd-archive-keyring.md#revocation).

A system that was off during a push fails its next upgrade, which the dashboard shows; `push-keyring <host>` fixes it.

## Cut-offs and revocations
A cut-off and the revocation of a key are permanent: nothing is ever taken off the lists of the issuer, see [ADR 0010](../adr/0010-cut-offs-are-permanent.md). Each command fetches the issuance log of the issuer and checks its chain, shows what it revokes, says that there is no undo, and on a `yes` sends a request signed with the manager key; anything else sends nothing. It prints the new CRL Number and `krl_version` of the issuer. Every system takes the new lists at its next revocation fetch, within about 15 minutes, see [hd-base](hd-base.md); `sudo systemctl start hd-revocation-fetch.service` on a system takes them at once.

Both need the issuer (REV-14). With `ca` unreachable the command fails, names the error, and says that `ca` is restored first, from its backup on another VM host (CA-13); then run it again. A second run does no harm: a cut-off that went through finds nothing left to revoke.

### cut-off
`cut-off <host>` cuts a system off (REV-8): the issuer revokes every certificate of `<host>.<domain>` that has not expired, the machine and server certificates by serial in the CRL, the keys of its host certificate and of the upload certificate of a build server in the host and user KRL, writes the new lists at once and takes a new TLS context, so the system renews nothing from that moment. The summary lists each of them, the X.509 certificates by serial, the ssh keys by fingerprint, each key once with the end of its last certificate. The owner's FIDO2 keys are not touched, also not when they were used on that system. A name the issuer never certified, or whose certificates are all expired or revoked already, is refused before the question.

Within one revocation fetch, `ssh <host>` from any system of the estate is refused, as the host KRL holds its host key, and the upload certificate of a build server no longer gets into `repo`. Connections from a manager to the system that are open, a session or a `ControlMaster`, are left alone (ACC-9): without agent forwarding the system gains nothing from them. ssh to the other systems works as before.

`cut-off ca` is refused: a compromised issuer, `ca` or the VM host it runs on, follows the procedure of CA-12 from the offline vault, see [Offline vault](../HyprDebian/Offline%20vault.md#issuer-compromise).

There is no way back for the old keys (REV-13): a system that was cut off comes back only by `hd-manager enrol <host> --replace`, which makes every key new and is approved again on a manager; its old keys count as compromised. Its host key is in the host KRL, so `enrol` refuses it before the question and names the steps below: install the system again, or make a new host key on its console, which the banner then shows:
```
sudo rm -f /etc/ssh/ssh_host_ed25519_key /etc/ssh/ssh_host_ed25519_key.pub /etc/ssh/ssh_host_ed25519_key-cert.pub
sudo ssh-keygen -q -t ed25519 -N '' -f /etc/ssh/ssh_host_ed25519_key
sudo systemctl restart ssh
sudo hd-issue
```

Then `hd-manager enrol <host> --replace`. A system that was hardened takes the owner's certificates for the login of the enrolment, as those were not cut off. Retiring a machine is a cut-off too, followed by `hd-dashboard forget` if wanted.

```
hd-manager cut-off client
```

### revoke-key
`revoke-key <key ID>` revokes a FIDO2 key of the owner (REV-11), one that `enrol-key` enrolled under that Key ID: the issuer puts its public key into the user KRL, so its login and upload certificates fail everywhere, from both the online and the standby user CA, and refuses every renewal for it. The systems are not touched. The summary shows the type and fingerprint of the key. A Key ID the issuer never certified for the owner, such as that of the upload key of a build server, which goes with a cut-off of the build server, and a key that is revoked already, are refused before the question. When the key is one of `key_handles`, the command says so: take it out there.

A replacement key is enrolled with `enrol-key` under a new Key ID.

```
hd-manager revoke-key rsq@key-a
```

## Tests
The tests are in `packages/hd-manager/tests`: the settings, the times of `--at` and `--expires`, picking the hosts, the dashboard of the estate domain, and scheduling against a local test dashboard, `hd-dashboard` of this repository over TLS with a test estate on a free local port: a dashboard of another root and one that cannot be reached, for hosts and for `all`, an upgrade and a reboot, a host with `hd-report`, sequence numbers from the clock, consecutive within a run, a sequence number that another manager takes in the meantime, a dashboard that has seen a number ahead of the clock, a counter of an older version that is neither read nor written, listing the jobs, the cross-check before `schedule`, and the passphrase of the manager key: a new key without one that `key` removes, a new key with one, the warning for an existing key without one and before signing, and the header of a key with and without a passphrase, of another type, on a security key and of a file that is no key. They sign the jobs with test keys that they make in a temporary directory, with a temporary `HOME`. The tests of `enrol`, `enrol-key`, `push-keys` and `push-keyring` in `test_enrol.py` run the issuer of `packages/hd-ca/lib` on a free port of localhost, as those of hd-base do, and stand in for ssh with a fake that runs the copy of `hd-enrol-system` that `enrol` pushed on a fake root: a 1.x and a 2.x system, a host key that is not confirmed or changed, another host name, a summary that is not confirmed, a name with valid certificates without and with `--replace`, one whose certificates are revoked, a re-run with a role added later, a re-run with every certificate held that sends nothing to the issuer and does the rest, or nothing when not confirmed, a system enrolled before `key_handles` that a re-run hardens, and one whose ssh is `on` already, which it leaves alone, a system with `hd-ca` that a re-run links to the repository, the key handles and `hd-ssh-cert renew` on a desktop, the login with a certificate before `hd-harden --ssh` and a failed login, key handles without certificates, no key handles and a failed hardening, which harden nothing, `enrol-key` and its Key ID used once, `push-keys` to hosts and to `all`; the package `hd-archive-keyring`, built with `dpkg-deb` from made-up keyrings: the download with a fake `apt-get`, an update and a download with lists of their own and the apt source of the estate alone, a failed update that downloads nothing, a failed download and a missing apt source; the one of the anchors on a manager without it, the newest there, the downloaded one on a manager with it and never the anchors then, a downloaded one of another key refused here, and one older than that of the system, which `prepare` refuses before the issuer is asked; and `push-keyring` with a package installed here first and this system left out of `all`, a package refused here that goes nowhere, without a package, and a host with a newer package that is named at the end. `test_revoke.py` runs `cut-off` and `revoke-key` against the same issuer: a cut-off of a build server, with its summary, a host key with two certificates named once, the question, the counters it prints, its machine and host certificates revoked, its host key in the host KRL and its upload key in the user KRL as `ssh-keygen -Q` checks them, a renewal refused, the owner's key left alone and a second cut-off that finds nothing; the revocation of one of two keys, the other one still renewed and the hint for `key_handles`; a yes that is not given, the refusals of `ca`, a wrong name, an unknown host and an unknown Key ID or one of a system, and an issuer that cannot be reached, before the question and between the question and the request; and a system that was cut off, whose old host key `enrol --replace` refuses with the steps for a new one, and which is enrolled again once it has one. `test_log_check.py` runs the cross-check of the issuance log against the same issuer, with `dash` and `web` enrolled there, and the real `hd-dashboard` with the server certificate of `dash`, whose database took the log of the issuer, or another one: a matching log, a broken chain at `ca`, also for a cut-off, a dashboard that holds the log as broken, has not checked it, is ahead of the log, has another hash at an entry, is behind by new entries, by an entry it should have seen or after a check more than an hour ago, and one that cannot be reached; the warnings of `all` for a host missing from `/api/hosts` and one shown without a certificate, and a cut-off host no longer expected; no dashboard to compare with before `dash` is enrolled and after its cut-off, and `enrol dash`; and the commands: `schedule` and `enrol-key` stop before they sign, `schedule all` warns and schedules, and `cut-off` warns and goes on, or says that `ca` is restored first. The ssh command of that login runs with the real ssh against an `sshd` of the user on a free port that takes the same key in an `authorized_keys`: it logs in with the certificate, not with the key alone nor with a certificate of another CA for a key in the `authorized_keys`, and not to a host whose certificate is of another CA, for another name, or whose key is in the host KRL; it is skipped without `/usr/sbin/sshd`. They need Python, `ssh-keygen` and `openssl`:
```
cd packages/hd-manager
make test
```

`make test` in the root of this repository runs them with the tests of the other packages.

## Files
| Path | Purpose |
| --- | --- |
| `/usr/bin/hd-manager` | Makes the key, schedules and lists the jobs, and enrols the systems and the owner's keys. |
| `/usr/share/hd-manager/defaults.json` | The default settings. |
| `~/.config/hyprdebian/config.json` | The settings, in the key `hd-manager`. |
| `~/.ssh/hd-manager`, `~/.ssh/hd-manager.pub` | The manager key. |
