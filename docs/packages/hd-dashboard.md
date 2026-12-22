## Introduction
The package `hd-dashboard` turns a hyprdebian system into the hyprdebian dashboard, which shows the state of every hyprdebian system on one page. Each system with the package `hd-agent` sends a status report to the dashboard every 15 minutes, see [hd-agent](hd-agent.md), over HTTPS with its machine certificate, which tells the dashboard which system it is, see [TLS](#tls). The systems only make outgoing connections, so no system but the dashboard needs an open port for it.

The dashboard keeps the latest report of every system, and a history of the load, the memory and the fullest pool, 30 days by default. It judges each system on its last report and colors its card by its worst issue.

It also watches the estate, see [The estate](#the-estate): it pins the firmware keys of each system, shows a system that is cut off, whose revocation lists lag or whose certificates fail to renew, and fetches the issuance log of the Estate CA every 15 minutes to check its chain and find certificates that no system uses.

It also relays the jobs of the estate, see [Jobs](#jobs): a manager sends the jobs it signed with [hd-manager](hd-manager.md), and the dashboard hands them out to the agents in the replies to their reports. It cannot make or change a job, and refuses every job whose signature does not verify against its `manager_keys`, see [ADR 0001](../adr/0001-jobs-signed-by-manager.md). Its pages show the jobs read-only; nothing is scheduled from them.

Installing the package sets everything up:
- the default settings, in the key `hd-dashboard` of `/etc/hyprdebian/config.json`, when there are none yet;
- `hd-dashboard.service`, which is enabled, starts once the system is enrolled with its server certificate, and makes the database `/var/lib/hd-dashboard/dashboard.db` on its first start.

The dashboard serves on `https://dash.<domain>/`, port 443, with the server certificate the enrolment gives the system of the role `dash`, see [hd-manager](hd-manager.md). The installation does not open the port in the firewall; that is up to the admin, see [Firewall](#firewall).

The package comes with two man pages: `man 7 hd-dashboard` describes the dashboard, its settings and the reports, `man 8 hd-dashboard` the command.

## Building the package
The package is built from `packages/hd-dashboard` in this repository:
```
cd packages/hd-dashboard
make deb
```

This builds `build/hd-dashboard_<version>_all.deb`, with the version from `version.json`. Raise the version there for every package that is handed out. It depends on `python3`, `systemd`, `systemd-timesyncd` or another `time-daemon`, as the sequence numbers of the jobs are times, and `hd-base` 2.13 or later, whose module `hyprdebian.job` checks the signatures of the jobs, see [hd-base](hd-base.md#jobs), whose module `hyprdebian.estate` has the anchors and the estate domain, and which installs and renews the server certificate; the dashboard needs nothing beyond Python itself. Run from this repository, it takes those modules from `packages/hd-base/lib`. On a system with `hd-base` before 1.1, which kept services from being enabled on their installation, enable `hd-dashboard.service` by hand after installing it: `sudo systemctl enable --now hd-dashboard.service`. Install it with:
```
sudo apt install ./build/hd-dashboard_<version>_all.deb
```

The files involved are:
```
packages/hd-dashboard/Makefile
packages/hd-dashboard/version.json
packages/hd-dashboard/hd-dashboard
packages/hd-dashboard/defaults.json
packages/hd-dashboard/hd-dashboard.service
packages/hd-dashboard/deb/control
packages/hd-dashboard/deb/postinst
packages/hd-dashboard/deb/prerm
packages/hd-dashboard/deb/postrm
packages/hd-dashboard/man/hd-dashboard.7
packages/hd-dashboard/man/hd-dashboard.8
packages/hd-dashboard/tests/test_dashboard.py
```

## The service
`hd-dashboard.service` runs `hd-dashboard serve`. It runs as a user that systemd makes up (`DynamicUser`), which may bind to port 443 without being root, and may only write its state directory, `/var/lib/hd-dashboard`. systemd keeps that directory in `/var/lib/private/hd-dashboard`, which only root can open. The server key and certificate in `/etc/hyprdebian/ca/server`, which only root can read, reach it as credentials of systemd (`LoadCredential=`), which systemd hands over at the start of the service alone.

The service starts only once `/etc/hyprdebian/ca/estate-root.pem` and the server certificate are there: the enrolment of the system restarts it after it installed them, and `hd-cert-renew` of hd-base restarts it after it renewed the server certificate. `hd-revocation-fetch` reloads it after a new CRL, see [TLS](#tls).

The service is enabled on the first installation, as Debian enables services, by its preset, see [hd-base](hd-base.md#services); after that, it stays as the admin left it, also over upgrades. An upgrade restarts it when it is enabled. Its log is in the journal; only refused reports and jobs, the jobs it stores, connections that time out and errors get a line there:
```
journalctl -u hd-dashboard.service
```

`hd-dashboard` listens on port 443 by default, the same port as the repository of `hd-repo` and the issuer of `hd-ca`; each role has a system of its own.

## Settings
The settings are the key `hd-dashboard` of `/etc/hyprdebian/config.json`. The installation stores the defaults there, from `/usr/share/hd-dashboard/defaults.json`, when the key is missing; a setting that is missing from the key has its default value. Change them with `hd-config-update`, which replaces the key as a whole, and restart the service:
```
sudo hd-config-update hd-dashboard '{"listen": "0.0.0.0", "port": 443, "stale_minutes": 45, "offline_days": 14, "history_days": 30, "read_seconds": 10, "connection_seconds": 30, "max_connections": 64, "hardening_exceptions": {"desk": ["sysctl"]}, "manager_keys": ["ssh-ed25519 AAAA..."]}'
sudo systemctl restart hd-dashboard.service
```

| Key | Default | |
| --- | --- | --- |
| `listen` | `"0.0.0.0"` | The address to listen on. |
| `port` | `443` | The port to listen on. An upgrade from a dashboard on 80 moves it to 443. |
| `stale_minutes` | `45` | A system that did not report for this long is offline, which is a note. Systems report every 15 minutes. |
| `offline_days` | `14` | A system that did not report for this many days is an error, so a laptop that is off for a while does not turn red. |
| `history_days` | `30` | How long the history and the ended jobs are kept. |
| `read_seconds` | `10` | Every read and write on a connection times out after this many seconds: a connection that sends nothing for this long is closed. `0` disables it. |
| `connection_seconds` | `30` | A connection lives at most this many seconds, from its accept to the last byte of the reply, so a client that sends a byte every few seconds cannot hold it. `0` disables it. When both are above 0, it is not below `read_seconds`. |
| `max_connections` | `64` | The most connections served at the same time, each in a thread of its own. A connection beyond that is closed at once, without a reply. At least 1. |
| `hardening_exceptions` | `{}` | The parts of `hd-harden` that are not judged, per host name, from `ssh`, `sysctl`, `modules`, `zfs`, `ufw` and `recpwd`. `{"desk": ["sysctl"]}` gives no warning when the sysctls of desk, such as `ptrace_scope`, are not hardened. |
| `manager_keys` | `[]` | The public keys of the managers, as `hd-manager key` prints them: Ed25519 keys, one per string. A job must be signed by one of them. Without keys every job is refused. |

The service does not start when a setting has the wrong type; the journal says which one.

`hd-agent` and `hd-manager` give up after 30 s and send at most 256 KiB, so on the LAN the defaults of these three settings leave their reports and jobs untouched. A connection that times out or passes its deadline gets one line in the journal, a connection beyond `max_connections` none, so a flood of connections does not flood the journal.

## Firewall
The package leaves the firewall alone: the systems can only reach the dashboard once the admin allows its port. `hd-harden --ufw` of hd-base lets the port of the settings, 443, in from the local IPv4 networks, as it does for ssh, and deletes the rules that let it in from anywhere and every rule for port 80, also one from a network that `--ufw` of 1.x added for a dashboard on 80; it never opens 80, see [hd-harden](hd-base.md#hd-harden):
```
sudo hd-harden --ufw
```

Its state of `ufw` is `off`, a warning on the dashboard, as long as a rule such as `ufw allow 443/tcp` lets the dashboard in from anywhere, or any rule lets port 80 in. After changing the port in the settings, run it again; the rules of the old port stay until the admin deletes them.

## The pages
| Path | |
| --- | --- |
| `POST /report` | Stores a report, sent with a machine certificate, see [TLS](#tls). The reply has the jobs of the system, see [Jobs](#jobs). |
| `POST /jobs` | Stores signed jobs from a manager, see [Jobs](#jobs). |
| `GET /` | The overview: the card of the issuance log, then a card per system, the worst first. Refreshes every minute. |
| `GET /host/<name>` | One system, with the charts of its history, its jobs and its last report. |
| `GET /api/hosts` | The systems, their reports, the `format` of their last report, their jobs and issues as JSON. |
| `GET /api/jobs` | All jobs and their states as JSON, for `hd-manager jobs`. |
| `GET /api/log` | The state of the issuance log as JSON: `number` and `hash`, of the last entry the dashboard checked, `since`, `checked`, `failure` and `failed`, `broken` and `broke`, and `level` and `issues`, see [Issuance log](#issuance-log). `hd-manager` compares `number` and `hash` with the log of `ca` before it signs, see [hd-manager](hd-manager.md#the-cross-check-of-the-issuance-log). |

Every path is served over HTTPS alone. Only `POST /report` needs a client certificate; the jobs prove themselves by their signatures, and the pages and `/api` are open to the local network, as `hd-manager` reads them.

## TLS
The dashboard serves TLS 1.3 alone, on port 443, with its server certificate for `dash.<domain>`. It asks every client for a certificate, but lets a connection without one through; one that sends a certificate gets through the handshake only when the certificate:
- chains through the intermediate to the estate root, `/etc/hyprdebian/ca/estate-root.pem`;
- is for client authentication (`clientAuth`), as a machine certificate is;
- has a name below the estate domain, as the name constraints of the root allow;
- has a serial that is not in the CRL, `/etc/hyprdebian/ca/crl.pem`, of the root and the intermediate.

A refused handshake gets a line in the journal, such as `TLS handshake failed: ... certificate revoked`. The handshake happens in the thread of the connection, within `read_seconds` and `connection_seconds`, so a client that never finishes it holds no other connection up.

A report is accepted only with a certificate. The host of the report is the full name of the certificate, from its `subjectAltName` and `commonName`, without the estate domain: `desk.example.net` reports as `desk`. A certificate with more than one name, or with one outside the estate domain, is refused with 403, and so is a report whose `host` is another system than that of the certificate. A host the dashboard does not know is registered by its first report; there is nothing to register beforehand, and nothing pins a key: a system that is enrolled again with a new machine certificate keeps its place. The dashboard stores the serial of the certificate behind each report, in the host and in its history.

`hd-revocation-fetch` of hd-base reloads the service after it fetched a new CRL: the dashboard reads the CRL anew and builds a new TLS context, which the next connections get, so a system cut off with `hd-manager cut-off` sends no report after the next fetch. When the new context cannot be built, the dashboard keeps the old one and says so in the journal. Without a CRL file, as before the first fetch, it checks no revocations.

## Reports
`hd-agent` POSTs the report of a system to `https://dash.<domain>/report` as a JSON object, with its machine certificate, see [TLS](#tls). A report is at most 256 KiB.

| Part | Content |
| --- | --- |
| `format` | The layout of the report: 1 from `hd-report`, 2 from `hd-agent`, which adds `jobs`, 3 from `hd-agent` 0.22, which adds the parts of the estate below. Reports with a newer format than the dashboard knows, now 3, are refused with 400. The older formats are still taken, until the agents are upgraded; the parts of format 3 are only judged in a report of format 3. |
| `host`, `fqdn` | The host name, by which the dashboard knows the system, and its FQDN. |
| `hyprdebian` | `version` and `suite` of the HyprDebian installation. |
| `os` | `debian`, the Debian version, `kernel`, the running kernel, `kernel_newest`, the newest installed kernel, `boot_time`, and `secure_boot`, the state of Secure Boot as `hd-secboot --status` finds it: `on`, `off`, `setup`, `unsupported` or `legacy`, see [hd-secboot](hd-secboot.md#--status). |
| `load`, `cpus` | The load averages and the number of CPUs. |
| `memory` | `total` and `used`, in bytes. |
| `pools` | Per ZFS pool: `name`, `health`, `size`, `capacity` in percent, and `scrub`, the last completed scrub, with `repaired`, the bytes it repaired, `errors` and `time`, when it ended; `null` when the pool has none. |
| `arrays` | Per mdadm array: `name`, `state` and `degraded`. |
| `units` | `state`, the state of systemd, and `failed`, the failed units. |
| `updates` | `upgradable`, the number of packages that can be upgraded, `lists_time`, `last_upgrade`, the end of the last upgrade that worked, and `reboot_required`. |
| `snapshot` | `name` and `time` of the newest snapshot of the system. |
| `timers` | Per timer: `unit`, `service`, `last`, `next` and `result`. |
| `hardening` | The state of each part that `hd-harden` of hd-base hardens, as `hd-harden --json` prints it: `ssh`, `sysctl`, `modules`, `zfs`, `ufw` and `recpwd`, each `on`, `off`, `changed` or, for `ufw` without root, `unknown`, see [hd-harden](hd-base.md#hd-harden); `null` when it cannot be read. The card shows each part by its name: green when it is on, orange when it is off or changed, grey when it is unknown. A part that is changed or unknown has its state in brackets after its name, such as `sysctl(changed)`. A part in `hardening_exceptions` is grey unless it is on, so a name alone in grey is an exception that is off. |
| `jobs` | Format 2 only, and there always a list: the state of every job the agent has scheduled, and the end of every job in `open` of the last reply that has ended, each with `sequence` and `state`, `scheduled`, `ok`, `failed`, `expired` or `cancelled`, and for an ended job `started` and `ended`, see [Jobs](#jobs). A report whose `jobs` is malformed is refused with 400. |
| `firmware_keys` | Format 3: the firmware key pin hash, one SHA-256 in hex over `PK`, `KEK` and `db`, or `null`, see [Firmware key pin](#firmware-key-pin). |
| `lists` | Format 3: the versions of the revocation lists the system holds, `crl`, the CRL Number of the issuer, `crl_root`, that of the root, `host_krl` and `user_krl`, the `krl_version` of the KRLs; `null` for a list it does not have. |
| `certificates` | Format 3: per certificate of the Estate CA the system holds: `type` (`machine`, `server`, `host` or `upload`), `path`, `serial`, `fingerprint`, by which the issuance log names it, `not_after`, and `renewal`, the last renewal with `time`, `result` (`renewed` or `failed`) and `error`, or `null`; or `error` for one that cannot be read. The card shows each certificate with its serial. A serial, or another run of hex digits in an issue, of more than 20 digits may break into equal pieces of at most 20 digits, a serial of 40 digits in half, so it fits on the card. |
| `ssh_certificates` | Format 3: per ssh certificate in `~/.ssh` of the homes of the system: `path` and `fingerprint`, the SHA-256 of its blob. |

Times are Unix timestamps. Parts that are missing are left out of the pages. A report that is not valid JSON, has `NaN`, `Infinity` or a number too large for a float, or is nested more than 16 levels deep, is refused with 400. A part of another type than in this table, such as a pool that is not an object or a number above 2^63 − 1, is stored, but the pages and the issues treat it as not reported, so one malformed report never breaks the pages or `GET /api/hosts` of the other systems; the page of the system shows the report as it came in. A time out of the range of a date shows as `?`. Raise `FORMAT` in both `hd-dashboard` and `hd-agent` when the layout changes in a way the dashboard must know about, and update the dashboard before the systems.

### Hosts
`sudo hd-dashboard hosts` lists the systems and when they last reported. A system that is gone for good is removed with `sudo hd-dashboard forget <host>`; when it reports again, its next report registers it again. `forget` is also how the firmware key pin of a system is cleared after its keys were changed, see [Firmware key pin](#firmware-key-pin).

### Issues
Each system is judged on its last report. The card gets the color of its worst issue.

| Level | Issue |
| --- | --- |
| Error | No report for longer than `offline_days`. |
| Error | Failed units. |
| Error | A pool that is not `ONLINE`, or 90% full or more. |
| Error | The last completed scrub of a pool found errors it could not repair. |
| Error | A degraded mdadm array. |
| Error | The last run of the service of a timer failed. |
| Error | Secure Boot is not on, or the report does not say, as from an `hd-report` before 0.5. |
| Error | A failed job, until a newer job with the same command for that system ends ok, or the system did the same after the job, see below. |
| Error | Firmware keys that differ from the pin, or none reported once a pin is there, see [Firmware key pin](#firmware-key-pin). |
| Error | Cut off: the serial of the machine certificate behind the last report is in the CRL file of the dashboard. |
| Error | A certificate of the system that ends within a day, or has ended. |
| Warning | A pool that is 80% full or more. |
| Warning | The last completed scrub of a pool repaired bytes: the pool healed itself, but a drive may be failing. The warning stays until a scrub repairs nothing. |
| Warning | The system is starting or stopping. |
| Warning | A part of `hd-harden` that is off or changed, or no `hardening` in the report, as from an `hd-report` before it had it. The parts in `hardening_exceptions` of the system are not judged. |
| Warning | A reboot is pending: `reboot_required`, or a newer kernel than the running one. |
| Warning | No upgrade for 14 days, or never. |
| Warning | An expired job, until a newer job with the same command for that system ends ok, or the system did the same after the job, see below. |
| Warning | Revocation lists more than an hour behind: a list older than the newest the dashboard has seen in a report, or missing, an hour after that newest came. |
| Warning | The last renewal of a certificate of the system failed, or a certificate cannot be read. |
| Warning | A HyprDebian version older than the version on the system of the dashboard, from `/etc/hyprdebian/version.json`. A system with a newer version, like a test machine, gets no warning; without that file no versions are judged. |
| Note | No report for longer than `stale_minutes`: the system is offline. |
| Note | A part of `hd-harden` whose state is unknown. |
| Note | Upgradable packages. Notes do not change the color of the card: on unstable there almost always are some. |

A failed or expired job is also no issue anymore when the last report shows that the system did the same after the end of the job, whoever asked for it, such as `hd-up` run by hand:

- **`upgrade`:** `last_upgrade` is later than the end of the job, or the system is up to date: `lists_time` is later than the end of the job and `upgradable` is `0`. `lists_time` is when the archive published the newest list, not when apt fetched it, so after an `hd-up` that finds nothing to upgrade the job stays an issue until apt has fetched a list published after the job.
- **`reboot`:** `boot_time` is later than the end of the job.

The end of an expired job is its expiry when the dashboard marked it. Without those parts in the report the job stays an issue. The jobs on the page of the system keep their state.

## The estate
The reports of format 3 carry what the dashboard watches the estate with (EST-4). The requirement IDs below are those of [Security](../Requirements/Security.md).

### Firmware key pin
The first `firmware_keys` that a report of a system with Secure Boot `on` brings is pinned: the dashboard keeps it with the system, with the time, and never changes it (BOOT-5). From then on, a report with another hash, or with none, as from an agent that is older again, makes the system red: "Firmware keys changed" or "Firmware keys not reported". A system with Secure Boot off, in setup mode or without UEFI pins nothing and shows "Secure Boot is off" as before; the first report with Secure Boot on pins. VMs are pinned the same way. The card shows when the keys were pinned.

Any change of `PK`, `KEK` or `db` changes the hash, the hashes of option ROMs that `hd-secboot --append-rom-hash` adds included. After such a change, by the owner, run
```
sudo hd-dashboard forget <host>
```
so its next report pins the new hash (BOOT-6). There are no exceptions; a cut-off does not touch the pin.

**Limits (BOOT-7).** The pin finds keys that changed behind the owner's back, as after a reset of the CMOS, factory keys, or keys written while the system was off, but only once the real system reports again. It cannot see a compromised running system: root can report the pinned hash whatever the firmware holds. And it cannot warn before the passphrase of the rpool is typed into a boot chain that only looks like the real one: the dashboard learns of the keys after the system booted. A change of the keys shows within 15 minutes, with the next run of `hd-agent`; `hd-secboot` sends no report of its own, and `sudo hd-agent` sends one at once.

### Cut off and lists
A system whose machine certificate is cut off with `hd-manager cut-off` sends no report from the next fetch of the CRL on, see [TLS](#tls). As soon as the CRL file of the dashboard lists the serial of the machine certificate behind the last report of a system, its card is red, "Cut off", and `GET /api/hosts` has `cut_off` true (REV-12). The card stays until `hd-dashboard forget <host>`; the pin stays too. The dashboard reads the serials of the CRL file at its start and with every reload.

The dashboard keeps the newest version of each list that a report brought, and when it came. A system whose list is older, or that has none, an hour after the newest came, is yellow: "Lists behind", with the versions. `hd-revocation-fetch` fetches every 15 minutes, so an hour is four fetches.

### Certificates
Per certificate of the Estate CA in the report: a system whose last renewal of a certificate failed is yellow, with the error, until a renewal succeeds; one with a certificate that ends within a day, or has ended, is red (CRT-7). `hd-cert-renew` renews at two thirds of the lifetime, so a certificate is only that close to its end after weeks of failed renewals.

### Issuance log
The dashboard fetches the issuance log, `https://ca.<domain>/log`, at its start and every 15 minutes after, over TLS 1.3 with the server of `ca` checked against the estate root alone, and checks its chain with the module `hyprdebian.issuance` of [hd-base](hd-base.md#issuance-log) (AUD-2). hd-dashboard depends on hd-base, which every system has, and carries no copy: the issuer writes the log with that module, and the dashboard and `hd-manager` check it with the same code, so a fix of the format reaches all three at once, and `dash` needs no `hd-ca`.

It keeps the last log that checked, with the number and hash of its last entry. The next log must hold that entry with that hash. A log that does not check is not kept, and the card of the issuance log is red until `sudo hd-dashboard reset-log`:
- the chain breaks: an entry is edited, removed or not canonical JSON;
- the log goes back: it is shorter than the entry seen, or has another hash there, so history was rewritten.

After `ca` was installed anew from the vault, with a new log, `reset-log` makes the next fetch take the new log as it is; it also forgets the newest versions of the lists, which the next reports bring again. A log that cannot be fetched, as with `ca` down, is a warning once the last good fetch is more than an hour old.

A certificate in the log that no report names a day after it was issued, while it is valid, not expired and not revoked, is red: "used by no system". The log names an X.509 certificate by its serial and an ssh certificate by the SHA-256 of its blob (§18.6); the dashboard records every fingerprint a report names, in `certificates` and `ssh_certificates`, and the serial of the machine certificate behind it, so a certificate that was used once counts as used. Not judged are:
- certificates issued before the dashboard first fetched the log, as after an upgrade or `reset-log`;
- certificates of a system that reported an older format, issued before its first report of format 3, as its agent was upgraded after the dashboard; those of a system that still reports an older format are named in one note until it reports them. A system whose first report has format 3, as after its enrolment, has all its certificates judged. A certificate belongs to the system of its `system`, or of its name for a machine, server or host certificate, or to the system whose machine certificate asked for it, such as a login certificate that `hd-ssh-renew` renewed. A certificate of a system the dashboard has never seen is judged.
- a certificate that a later one of the same type and key replaced, once a report names the later one: the login and upload certificates that `hd-manager enrol-key` issues, which `hd-ssh-cert renew` replaces on the desktop before any report names them, or the upload certificate of `build` that a renewal replaced. Only the holder of the key can use such a certificate, and that key is in use. An X.509 certificate gets a new key with every renewal, so this never excuses one.

Every enrolment and cut-off of the last `history_days` is a note on the card, the newest first, with the manager key that asked for it. The owner reads the log on the dashboard; nothing else alerts. `hd-manager` checks the log against the dashboard on its own, see [hd-manager](hd-manager.md).

## Jobs
A job is one command, `upgrade` or `reboot`, for one system, to run once, not before `not_before` and not after `expires`, signed by a manager; its format is in [hd-base](hd-base.md#jobs). The dashboard stores the job as it was sent, signature included, with its state, its start and end time and when it was stored.

A manager POSTs a JSON array of one or more signed jobs to `/jobs`. The dashboard stores them all, as `waiting`, or none, and answers 200, or refuses them with:

| Status | When |
| --- | --- |
| 400 | The body is not a JSON array of signed jobs, a job is malformed, or the sequence number of a job is more than 5 minutes ahead of the clock of the dashboard. |
| 403 | The signature of a job does not verify against any of `manager_keys`, also when there are none. |
| 422 | A job is for a host the dashboard does not know, as it has not reported yet. |
| 409 | The sequence number of a job is taken: not above the highest the dashboard has seen, which the reply names. The manager takes new numbers from its clock and signs again. |

The sequence is one for the estate, shared by all managers: a sequence number is the time the manager signed the job, in microseconds since the Unix epoch. The dashboard counts as seen only the sequence numbers of the jobs it stores, and remembers the highest even when the jobs are removed. The sequence numbers in the reports change only the states of the jobs it stored, so no report can raise the sequence. As no job more than 5 minutes ahead of the clock is stored, the highest seen stays near the present.

The reply to a report is JSON:
```json
{"jobs": [{"job": {"sequence": 1795000000000000, "host": "desk", ...}, "signature": "..."}], "open": [1795000000000000]}
```

`jobs` has the waiting jobs of the system, in order of sequence, as they were signed; the dashboard hands a job out with every reply until a report shows it as scheduled or ended. `open` has the sequence numbers of the jobs of the system that have not ended, those waiting and those scheduled; the agent reports the end of each of them, so no end is lost.

| State | Set by | |
| --- | --- | --- |
| `waiting` | dashboard | Stored, not yet reported as scheduled by the agent. |
| `scheduled` | agent | Accepted, its timer set, not ended. |
| `ok` | agent | Ran and ended with 0; for a reboot, the system has restarted, see [hd-agent](hd-agent.md#reboot). |
| `failed` | agent | Ran and did not end with 0, see [hd-agent](hd-agent.md#jobs). |
| `expired` | agent or dashboard | Its expiry passed before it could run. The dashboard marks a waiting job expired itself, as no agent will report it, for instance when the system still runs `hd-report`; its end time is then its expiry. |
| `cancelled` | agent | Dropped while scheduled, for a newer job with the same command. |

A report only changes the jobs of its own system, and not a job that has ended `ok`, `failed` or `cancelled`. An ended job without `ended` in the report ends at the time of the report. Ended jobs are removed `history_days` after their end. The page of a system shows its jobs, the newest first; `GET /api/jobs` has all of them.

## hd-dashboard
```
hd-dashboard [--config <file>] [--database <file>] serve
hd-dashboard [--config <file>] [--database <file>] hosts
hd-dashboard [--config <file>] [--database <file>] forget <host>
hd-dashboard [--config <file>] [--database <file>] reset-log
```

`serve` runs the dashboard, as the service does, and fetches the issuance log in a thread of its own. `hosts` lists the systems with their level, version and address, and when they last reported. `forget` removes a system, its history, its jobs and its firmware key pin; the highest sequence number seen stays, and so do the certificates it reported and when it first reported them. `reset-log` forgets the issuance log the dashboard checked, see [Issuance log](#issuance-log). Run `hosts`, `forget` and `reset-log` as root: the database is in `/var/lib/private`. They do not make the database; the service makes it on its first start.

`--config` reads the settings from another file than `/etc/hyprdebian/config.json`, and `--database` uses another database than `/var/lib/hd-dashboard/dashboard.db`. With both, the dashboard can be tried from this repository, without installing it:
```
echo '{"hd-network": {"domain": "example.net"}, "hd-dashboard": {"listen": "127.0.0.1", "port": 18443}}' > /tmp/dashboard.json
CREDENTIALS_DIRECTORY=/tmp/dash-server packages/hd-dashboard/hd-dashboard --config /tmp/dashboard.json --database /tmp/dashboard.db serve
```

`serve` reads the server key and certificate, `key.pem` and `certificate.pem`, from `$CREDENTIALS_DIRECTORY`, which systemd sets, or else from `/etc/hyprdebian/ca/server`, and the estate root and the CRL from `/etc/hyprdebian/ca`. It ends with an error when the estate domain is not set or the server key or certificate cannot be read. On `SIGHUP`, which `systemctl reload` sends, it builds a new TLS context with the CRL file as it is then, see [TLS](#tls).

It exits with 0 on success, 1 on an error and 2 on wrong arguments.

## Removing the package
Removing the package stops the service and keeps the settings and the database, so a new installation takes them over. Purging it also removes the key `hd-dashboard` of `/etc/hyprdebian/config.json` and the database. Firewall rules for the dashboard stay; remove them by hand.

## Tests
The tests are in `packages/hd-dashboard/tests`: accepting and refusing reports by the name of the client certificate, registration by the first report, the serial behind each report, a report for another host, a name outside the estate domain, the migration of a database with tokens, the pages and `GET /api/hosts` with every part of a report of a wrong type, with times out of range and with a stored report with `NaN`, the history, judging the systems, accepting and refusing jobs, also those more than 5 minutes ahead of the clock, a highest sequence number that no report raises, handing them out until they are scheduled, their expiry, judging and removal, a failed or expired job cleared by a later upgrade, a system up to date or a later restart in the report, and not by earlier times, upgradable packages or missing parts, escaping report values in the pages, the settings, the firmware key pin, pinned once, another hash, none, Secure Boot off, a malformed hash, a cut-off that leaves it and `forget` that clears it; the lists behind for more than an hour, also a list missing; a failed renewal and a certificate due within a day or ended; a report of format 1 and 2 still accepted and not judged for the estate; the fingerprints recorded as used; the issuance log: a good log with its last hash, a broken chain until `reset-log`, a log that goes back, shorter or rewritten, a certificate nobody reports after a day, one replaced by a reported certificate of the same type and key, revoked, expired and earlier certificates, the certificates of a system from its first report of format 3, one for a system never seen, the notes, a log that cannot be fetched, and one fetched from a local `ca` over TLS into `GET /api/log`; the server over TLS on a free local port with a test estate: a system cut off once the CRL lists it, a report without a certificate, with one of another root, outside the domain, for servers alone, expired, or revoked after a reload, a reload that fails and keeps the context, the jobs from a manager to an agent, plain HTTP, and the handshake and the reads within the read timeout and the deadline, also a handshake that never comes or comes one byte at a time; and `hd-dashboard forget`. They make the test estate with `openssl`, as `pki_fixture.py` of hd-base does, sign the jobs with test keys that they make in a temporary directory, and need nothing beyond Python, `openssl` and `ssh-keygen`:
```
cd packages/hd-dashboard
make test
```

`make test` in the root of this repository runs them with the tests of the other packages.

## Files
| Path | Purpose |
| --- | --- |
| `/usr/sbin/hd-dashboard` | The dashboard. |
| `/usr/lib/systemd/system/hd-dashboard.service` | Runs the dashboard. |
| `/usr/share/hd-dashboard/defaults.json` | The default settings. |
| `/etc/hyprdebian/config.json` | The settings, in the key `hd-dashboard`. |
| `/var/lib/hd-dashboard/dashboard.db` | The SQLite database, in `/var/lib/private/hd-dashboard`. |
| `/etc/hyprdebian/ca/server/` | The server key and certificate, root only; the service gets them as credentials. |
| `/etc/hyprdebian/ca/estate-root.pem`, `/etc/hyprdebian/ca/crl.pem` | The estate root and the CRL that the client certificates are checked against; the estate root is also the anchor for `ca`, and the serials of the CRL show the systems that are cut off. |
