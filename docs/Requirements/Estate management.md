# Estate management: requirements

The requirements of the estate management of HyprDebian, derived from the implementation of `hd-agent`, `hd-dashboard` and `hd-manager` (with the module `hyprdebian.job` of `hd-base` they share), from ADR 0001 and the glossary, and from the security tickets 20, 21, 22 and 23 of the security effort of 2.0 (03 and 04 of the earlier security effort), whose decisions are in [Security](Security.md).

Each requirement is marked **[current]**: what the code does today. The tickets named here have all been implemented, so every requirement is current.

Ticket 03, now implemented and marked [current], made a sequence number the time its job was signed, bounded by the clocks of the estate, instead of a counter the dashboard hands out. Ticket 04, now implemented and marked [current], made the pages of the dashboard survive any report. Ticket 22, implemented and marked [current], gave each connection of the dashboard a read timeout and a deadline, and capped the connections served at the same time. Ticket 23, implemented and marked [current], limited the size of the reply the agent reads, the jobs of one reply it looks at, and the time of its exchange with the dashboard.

Ticket 42 of the security effort of 2.0, implemented and marked [current], replaced the token by the machine certificate and plain HTTP by TLS 1.3 with mutual authentication for the reports (EST-1 to EST-11 of [Security](Security.md)): the dashboard takes the host from the client certificate of the report, and registers a host by its first valid report.

Ticket 43, implemented and marked [current], raised the report format once to 3 (EST-4, under COMP-1) and gave the dashboard the states of the estate: the firmware key pin (BOOT-4 to BOOT-7), cut-off systems and lists that lag (REV-12), certificates that fail to renew or end (CRT-7), and the checks of the issuance log (AUD-2). Ticket 44 added the cross-check of the issuance log to `hd-manager` (AUD-3).

## HyprDebian 2.0

From 2.0 on, §11 of [Security](Security.md#11-estate-management) holds the requirements that replaced those of 1.x on the token and on plain HTTP, and this page follows it:

| 1.x | 2.0 | Replaced by |
| --- | --- | --- |
| ARCH-6: transport is plain HTTP on the local network | TLS 1.3 alone on 443, nothing on port 80 | TLS-1, TLS-2, EST-5 |
| SEC-10: the token is readable by root only and stored on the dashboard as a hash | a report is accepted with a machine certificate of the estate that is not revoked, for the host it names | EST-1, EST-5, EST-6, EST-10 |
| REC-4: a reinstalled system gets a new token and needs `hd-dashboard forget <host>` first | a reinstalled system is enrolled again with `hd-manager enrol --replace` | ENR-9, EST-6 |
| The accepted risk that tokens and reports can be read on the LAN, over plain HTTP | gone: every exchange is over TLS 1.3; the pages and the API stay open to read on the LAN | EST-7, ACC-5 |

The requirements of the token (its file, its registration by the first report, its column in the database) are gone; the agent deletes the file of an older version (AG-7). The managers' commands of 2.0, `enrol`, `enrol-key`, `push-keys`, `cut-off` and `revoke-key`, are requirements of [Security](Security.md) (EST-12 to EST-14, ENR-6 to ENR-12, REV-8 to REV-14, AUD-3); [hd-manager](../packages/hd-manager.md) describes them, and [Estate security](../HyprDebian/Estate%20security.md) gives the overview of 2.0.

The terms are those of the [Glossary](../HyprDebian/Glossary.md): estate, managed system, dashboard, manager, manager key, agent, machine certificate, report, command, job, sequence number, scheduled, cancelled, result.

## 1. Purpose and scope

The estate is every HyprDebian system of the owner on the local network. Estate management has to:

1. Show the state of every managed system on one page, with a short history, and judge whether each one is healthy.
2. Let the owner schedule a small, fixed set of commands (upgrade, reboot) on one, some or all managed systems, at a chosen time, without logging in to each one.
3. Do this without letting the dashboard, the LAN or anyone who can reach the dashboard make a managed system run anything.

## 2. Roles and architecture

| Role | Package | Runs as | Count |
| --- | --- | --- | --- |
| Agent | `hd-agent` | root, from `hd-agent.timer` every 15 min | one per managed system |
| Dashboard | `hd-dashboard` | a dynamic user of `hd-dashboard.service` | exactly one per estate |
| Manager | `hd-manager` | the owner's own user, never root | one or more |

- **ARCH-1** [current] An estate has exactly one dashboard, `https://dash.<domain>/` of the estate domain: every agent and manager reaches it there, with no setting for its URL.
- **ARCH-2** [current] An estate may have several managers. A job signed by any key on the list of manager keys is valid.
- **ARCH-3** [current] Managed systems only connect out, to the dashboard. No managed system listens on a port for estate management.
- **ARCH-4** [current] Agents get their jobs in the reply to their own report (pull, not push).
- **ARCH-5** [current] The dashboard only stores and relays jobs. It cannot make or change a job: it holds no signing key.
- **ARCH-6** [current] Transport is HTTPS, TLS 1.3 alone, on port 443 with the server certificate of the dashboard from the Estate CA. Agents and managers trust only the estate root for it, never the system store. Plain HTTP is not served.
- **ARCH-7** [current] All settings live in `/etc/hyprdebian/config.json` (agent, dashboard) or `~/.config/hyprdebian/config.json` (manager), under the key of the package, over the defaults in `/usr/share/<package>/defaults.json`.
- **ARCH-8** [current] The clocks of the agents, the dashboard and the managers are synchronised. `not_before`, `expires`, the offline levels and the sequence numbers depend on it. `hd-agent` and `hd-dashboard` depend on a time daemon (`systemd-timesyncd | time-daemon`).

## 3. Jobs (shared format, `hyprdebian.job`)

- **JOB-1** [current] A job is one command for one host, to run once, not before `not_before` and not after `expires` (Unix timestamps), with a sequence number:
  `{"sequence", "host", "command", "not_before", "expires"}`, exactly these fields, no others.
- **JOB-2** [current] `sequence` is a positive integer; `host` is a host name (`^[A-Za-z0-9][A-Za-z0-9-]{0,62}$`); `command` is one of the closed set `upgrade`, `reboot`; `expires` is after `not_before`.
- **JOB-3** [current] A signed job is `{"job": ..., "signature": ...}`. The signature is an SSH signature (`ssh-keygen -Y sign`) in the namespace `hd-job` over the canonical JSON of the job (sorted keys, no spaces).
- **JOB-4** [current] Verification uses `ssh-keygen -Y verify` against an allowed-signers file built from `manager_keys`, all with the principal `hd-manager`, restricted to the namespace `hd-job`. A signature made for another purpose is not a job.
- **JOB-5** [current] A manager key is an Ed25519 public key (`ssh-ed25519` or `sk-ssh-ed25519@openssh.com`) on one line, so it cannot inject options or lines into the allowed-signers file. A malformed key is an error.
- **JOB-6** [current] An empty list of manager keys verifies nothing.
- **JOB-7** [current] Several jobs can be signed in one run of `ssh-keygen`, so the passphrase is asked for once.

### Sequence numbers

- **SEQ-1** [current] There is one sequence for the whole estate, shared by all managers; it only goes up. A sequence per manager key was rejected (ADR 0001).
- **SEQ-2** [current] An agent accepts a job only when its sequence number is above that of the last job it accepted, so a signed job cannot be replayed. The check is on acceptance, not on running, as jobs are scheduled ahead and may run out of order.
- **SEQ-3** [current] The dashboard refuses a job whose number is not above the highest it has seen (409); the manager then takes new numbers and signs again.
- **SEQ-5** [current] A sequence number is the time the manager signs the job, in microseconds since the Unix epoch; the jobs of one run of the manager take consecutive numbers from that time. The one order of all jobs across the estate (SEQ-1) is the order in which they were signed. Only a signed job carries a number: nothing learns a sequence number from a report, a reply of the dashboard or a counter.
- **SEQ-6** [current] An agent and the dashboard refuse a job whose sequence number is more than 5 minutes ahead of their own clock. So no job, not even one signed by a manager whose clock runs ahead, can push the sequence beyond the near future, block scheduling or leave an agent near the top of the range.

## 4. Agent (`hd-agent`)

### Reporting

- **AG-1** [current] Every 15 minutes (2 min after boot, up to 1 min random delay) the agent POSTs a JSON report to `https://dash.<domain>/report`, with the machine certificate of the system as client certificate.
- **AG-2** [current] The report has format 3 and holds: host name and FQDN; HyprDebian version and suite; Debian version, running and newest kernel, boot time, Secure Boot state (`on`, `off`, `setup`, `unsupported`, `legacy`); load and CPU count; memory; ZFS pools with health, size, capacity and last completed scrub; mdadm arrays; systemd state and failed units; upgradable packages, package list time, last upgrade, reboot required; newest `hd-up-` snapshot; enabled admin and `hd-*` timers with last/next run and result (not `hd-agent.timer` itself); `hd-harden --json` state; the job states; and, since format 3, the firmware key pin hash (AG-28), the versions of the lists the system holds (CRL Number of the issuer and of the root, `krl_version` of the host and user KRL), the certificates of the Estate CA the system holds, as in the state file of `hd-cert-renew` and read from their files, with type, serial, fingerprint, end and the result of the last renewal, and the fingerprints (SHA-256 of the blob) of the ssh certificates in `~/.ssh` of the homes below `/home`, at most 64.
- **AG-28** [current] The firmware key pin hash is one SHA-256 over the contents of the firmware variables `PK`, `KEK` and `db`, in that order, without their attributes; `dbx` is left out. It is null when one of them is missing, as without UEFI or in setup mode. `hd-secboot` sends no report; `sudo hd-agent` sends one at once.
- **AG-3** [current] Collection never fails the report: a source that cannot be read gives an empty or null value. The agent does not run `apt update`.
- **AG-4** [current] `hd-agent --print` prints the report without sending it, also as a normal user (without the jobs).
- **AG-5** [current] When the dashboard cannot be reached, refuses the TLS connection or refuses the report, the service fails and the journal says why.
- **AG-24** [current] Without the estate root or the machine certificate, with a machine certificate that expired or is not valid yet, or with a dashboard whose certificate does not chain to the estate root for `dash.<domain>`, the agent sends nothing, says why in the journal and ends with 0, so the unit does not fail. The timers of its stored jobs are made before that, so they keep running.
- **AG-6** [current] The job states in the report are not used to learn sequence numbers, and it carries no proof of one.

### Identity

- **AG-7** [current] The agent has no token: the installation deletes `/etc/hyprdebian/hd-agent/token` of an older agent, and the `url` of its settings.
- **AG-8** [current] Installing over `hd-report` takes over its settings and the enabled state of its timer.

### Accepting jobs

- **AG-9** [current] The reply is `{"jobs": [signed jobs], "open": [sequence numbers]}`; a reply without both lists, or with an entry of `open` that is not an integer, is an error.
- **AG-10** [current] A job is accepted only when (a) its signature verifies against the agent's own `manager_keys`, (b) its host is this host name, and (c) its sequence number is above the highest accepted, and (d) its sequence number is not more than 5 minutes ahead of the agent's clock (SEQ-6). Any other job is ignored with a line in the journal; a job accepted before is ignored silently. Without `manager_keys`, no job is accepted but reports are still sent. The signature, which runs `ssh-keygen`, is checked last: a job that is stored already, or fails (b), (c) or (d) on its unverified fields, is ignored without it.
- **AG-11** [current] Manager keys come only from the agent's configuration, never learned from the dashboard (no trust on first use).

### Limits of the exchange

- **AG-24** [current] The agent reads at most 256 KiB (`MAX_REPLY_SIZE`, the same as the limit of a report) of the reply; a larger one is an error, exit status 1, and no job of it is taken. A `Content-Length` above the limit is refused before any of the body is read.
- **AG-25** [current] The agent looks at no more than the first 16 jobs (`MAX_REPLY_JOBS`) of a reply, in its order, and ignores the rest with one line in the journal; they come with the next runs.
- **AG-26** [current] Every read and write of the exchange times out after `read_seconds` (30); the exchange, from the connect to the last byte of the reply, lasts at most `connection_seconds` (60), after which the agent closes the socket and stops with an error.
- **AG-27** [current] `read_seconds` and `connection_seconds` are settings of hd-agent, whole numbers from 0 up, where 0 disables one; when both are above 0, `connection_seconds` is not below `read_seconds`. A wrong value stops the agent with an error before the report is sent, after the stored jobs are brought up to date.
- **AG-12** [current] An accepted job is stored, signature included, in `/var/lib/hd-agent/jobs/<sequence>.json` as `scheduled`; the highest accepted number in `/var/lib/hd-agent/sequence`. The state directory is mode 0700.
- **AG-13** [current] A newer accepted job cancels a still-scheduled job with the same command. A running job is never cancelled.
- **AG-14** [current] An ended job stays stored and reported until it no longer appears in `open` of a reply, so the dashboard learns every end.
- **AG-15** [current] An agent without a highest accepted number (a first installation, or one after a purge) takes the current time as its highest accepted number before it accepts any job, so it never accepts a job signed before it was installed. It does so only once the system clock is synchronised; until then it accepts no job and says so in the journal. An existing `/var/lib/hd-agent/sequence` stays as it is.

### Running jobs

- **AG-16** [current] Jobs run in transient units of `systemd-run` (`hd-agent-job-<sequence>.timer/.service`), outside `hd-agent.service`, so stopping the timer leaves a running job alone. Nice 10, after `network-online.target`.
- **AG-17** [current] Every run of the agent first brings the stored jobs up to date, before anything can fail (so jobs run without the dashboard too): recreates timers lost by a reboot, expires jobs whose expiry passed, starts at once a job whose `not_before` passed, fails a job whose run was broken off.
- **AG-18** [current] Jobs of a system run one at a time; due jobs in the order of their sequence numbers. A job that is not due holds up none; a broken-off run blocks nothing. A waiting job stays `scheduled` (and can be cancelled or expire).
- **AG-19** [current] Right before running, the signature is checked again against the `manager_keys` read at that moment: removing a key from the list stops its jobs from running (`failed`).
- **AG-20** [current] Commands map to fixed programs: `upgrade` runs `hd-up --unattended` (never reboots); `reboot` starts `reboot.target` with `--job-mode=replace-irreversibly`, bypassing logind inhibitors and logged-in users.
- **AG-21** [current] Results: `ok` (exit 0), `failed` (non-zero, broken off, signature no longer valid, reboot not done), `expired` (expiry passed before it could run), `cancelled` (replaced while scheduled). A running job is reported as `scheduled`.
- **AG-22** [current] A reboot job waits for the work lock of `hd-base` (no upgrade, backup or restore running), keeps it until the system goes down, and records the boot ID before rebooting. It is `ok` when a later boot is seen, `failed` if the system has not restarted within 15 minutes. A reboot job is also `ok` without rebooting when the system already booted after its `not_before`.
- **AG-23** [current] A job does not run after the agent package is removed; removal stops the job timers and leaves a running job alone. Purge removes the settings and the stored jobs.

## 5. Dashboard (`hd-dashboard`)

### Service

- **DB-1** [current] Runs as a systemd dynamic user with only `CAP_NET_BIND_SERVICE`, gets the server key and certificate of `/etc/hyprdebian/ca/server` as credentials (`LoadCredential=`) and starts only once those and the estate root are there, `ProtectSystem=strict`, `ProtectHome`, `PrivateTmp`, `PrivateDevices`, `NoNewPrivileges`; writes only `/var/lib/hd-dashboard` (SQLite).
- **DB-2** [current] Listens on `0.0.0.0:443` by default; an upgrade moves a dashboard on 80 to 443. The firewall is left to the admin. `hd-harden --ufw` lets the port in from the local IPv4 networks only, never opens 80, and on a dashboard host deletes every rule that lets 80 in, from anywhere or from a network.
- **DB-3** [current] The service does not start when a setting has the wrong type; the journal says which. Settings: `listen`, `port`, `stale_minutes` (45), `offline_days` (14), `history_days` (30), `read_seconds` (10), `connection_seconds` (30), `max_connections` (64), `hardening_exceptions`, `manager_keys`.
- **DB-4** [current] The journal only gets refusals, stored jobs, connections that time out and errors, not every report.

### Connections

- **DB-30** [current] Every read and write on a connection times out after `read_seconds`; a connection that sends nothing is closed after that time.
- **DB-31** [current] A connection lives at most `connection_seconds` from its accept to the last byte of the reply; then the dashboard shuts the socket down, whether it is reading the request line, the headers or the body, or writing the reply. A request cut off this way is not processed.
- **DB-32** [current] At most `max_connections` connections are served at the same time, each in a thread; one beyond that is closed at once without a reply and without a thread.
- **DB-34** [current] The TLS handshake happens in the thread of the connection, within `read_seconds` and `connection_seconds`, never in the accept loop.
- **DB-33** [current] `0` disables `read_seconds` or `connection_seconds`; when both are above 0, `connection_seconds` is not below `read_seconds`; `max_connections` is at least 1. A connection that times out or passes its deadline gives at most one line in the journal, without a traceback; one beyond the cap gives none.

### Receiving reports

- **DB-5** [current] `POST /report`: body at most 256 KiB, JSON object, valid host name, integer `format` not newer than the dashboard knows (400 otherwise). Formats 1 (`hd-report`), 2 and 3 (`hd-agent`) are accepted; the states of the estate (DB-35 to DB-40) other than the pin and the cut-off are judged only for format 3.
- **DB-6** [current] TLS asks every client for a certificate but lets one without through (`CERT_OPTIONAL`). A certificate gets through the handshake only when it chains to the estate root, is for `clientAuth`, has its name below the estate domain (name constraints of the root), and its serial is not in the CRL. `POST /report` without a certificate is refused with 403.
- **DB-7** [current] The host of a report is the one full name of the certificate minus the estate domain; a certificate with no or several names, or one outside the domain, is refused with 403, and so is a report whose `host` is another system. A host the dashboard does not know is registered by its first valid report; no key is pinned. The serial of the certificate is stored with the host and behind each report in the history.
- **DB-8** [current] `hd-dashboard forget <host>` removes a host, its history, its jobs and its firmware key pin (not the highest sequence number, nor the certificates it reported); its next report registers it again and pins anew.
- **DB-27** [current] `systemctl reload hd-dashboard.service`, which `hd-revocation-fetch` runs after a new CRL, builds a new TLS context with that CRL for the next connections; when that fails, the old context stays and the journal says so. `hd-cert-renew` restarts the service after a new server certificate.
- **DB-9** [current] Each report updates the host's last report, last seen time and source address, and appends load per CPU, memory % and fullest pool % to the history. History older than `history_days` is removed.
- **DB-10** [current] Job states in a report (format ≥ 2) must be well formed (400 otherwise). A report only changes jobs of its own host, and never a job that ended `ok`, `failed` or `cancelled`. An ended state without `ended` ends at the time of the report.
- **DB-11** [current] The reply carries the waiting jobs of the host as they were signed, in order of sequence, until a report shows them scheduled or ended; and `open`, every job of the host that has not ended.
- **DB-12** [current] The job states of a report only change the states of the jobs the dashboard stored; their sequence numbers do not count as seen.

### Receiving jobs

- **DB-15** [current] `POST /jobs` takes a non-empty JSON array of signed jobs and stores all of them as `waiting`, or none. Refusals: 400 malformed or a number too large for SQLite; 403 signature does not verify (also with no keys); 422 a host the dashboard does not know; 409 a sequence number not above the highest seen.
- **DB-13** [current] `POST /jobs` also refuses with 400 a job whose sequence number is more than 5 minutes ahead of the dashboard's clock (SEQ-6), and the message says so.
- **DB-14** [current] The highest sequence number the dashboard has seen is the highest of the jobs it stored. It stays when those jobs are removed, and `forget` leaves it in place.
- **DB-16** [current] Jobs are stored exactly as signed, with state, start and end time and when they were stored.
- **DB-17** [current] The dashboard marks a waiting job whose expiry passed as `expired` itself (end time = expiry), and removes ended jobs `history_days` after their end. An `expired` job can still be updated by a later report.

### Pages and API

- **DB-18** [current] Read-only, unauthenticated pages: `GET /` (overview, a card per host, worst first, refresh every minute), `GET /host/<name>` (charts, jobs, last report), `GET /api/hosts`, `GET /api/jobs`, `GET /api/log` (the number and hash of the last entry of the issuance log it checked, for AUD-3). Jobs cannot be scheduled from the pages.
- **DB-19** [current] `GET /api/hosts` gives the `format` of each host's last report, so a manager can leave out systems that cannot run jobs.
- **DB-21** [current] There is no `GET /sequence`: no one asks the dashboard for a sequence number.
- **DB-22** [current] `hd-dashboard hosts` lists the hosts with level, version, address and last seen; it and `forget` only open an existing database.

### Judging hosts

- **DB-23** [current] Each host gets issues from its last report, at one of the levels error, warning, note; its card has the colour of the worst non-note issue:
  - error: no report for `offline_days`; failed units; a pool not `ONLINE` or ≥ 90 % full; scrub errors; a degraded array; a failed timer service; Secure Boot not on or not reported; a failed job until a newer job with the same command ends ok or the report shows the system did the same after it (an upgrade that worked, or up to date with newer lists; a restart); firmware keys that differ from the pin or are not reported once pinned; cut off; a certificate that ends within a day or has ended.
  - warning: a pool ≥ 80 % full; a scrub that repaired bytes; systemd starting/stopping; a hardening part off or changed, or no hardening reported (unless in `hardening_exceptions`); a pending reboot; no upgrade for 14 days or never; an expired job until a newer job with the same command ends ok or the report shows the system did the same after it (an upgrade that worked, or up to date with newer lists; a restart); a HyprDebian version older than the dashboard's own; lists more than an hour behind; a failed last renewal of a certificate, or one that cannot be read.
  - note: no report for `stale_minutes` (offline); a hardening part unknown; upgradable packages.
- **DB-24** [current] The dashboard's own version is read on every page, so an upgrade of its system shows without a restart.

### Watching the estate

- **DB-35** [current] The first firmware key pin hash a report of a host with Secure Boot `on` brings is pinned with its time and never changed; another hash, or none once one is pinned (also from an older format), is an error. Secure Boot off, setup or legacy pins nothing. A change of PK, KEK or db, option ROM hashes included, means `hd-dashboard forget <host>`; a cut-off leaves the pin. The doc page states the limits of the pin (BOOT-7).
- **DB-36** [current] A host whose machine certificate behind its last report is in the dashboard's own CRL file is an error, "cut off", and `cut_off` in `GET /api/hosts`; its card stays until `forget`. The serials are read at the start and with every reload.
- **DB-37** [current] The dashboard keeps the newest version of each list a report brought and when it came; a host whose list is older or missing an hour after that is a warning.
- **DB-38** [current] A failed last renewal of a certificate is a warning; a certificate that ends within a day, or has ended, is an error.
- **DB-39** [current] The dashboard fetches `https://ca.<domain>/log` at its start and every 15 minutes, with the estate root as the only anchor, checks it with `hyprdebian.issuance` of hd-base and keeps the last log that checked, with the number and hash of its last entry. A log whose chain breaks, or that is shorter than or differs at that entry, is not kept and is an error until `hd-dashboard reset-log`. A log not fetched for an hour is a warning.
- **DB-40** [current] A certificate of the log that no report has named (in `certificates`, `ssh_certificates`, or as the machine certificate behind it) a day after its issue, while it is valid, is an error. Not judged: those issued before the first fetch of the log, and those of a host that reported an older format from before its first report of format 3; those of a known host that still reports an older format are one note. Every enrolment and cut-off of the last `history_days` is a note.

### Robustness of the pages

- **DB-25** [current] The pages and `/api/hosts` keep working whatever a report holds: a field that does not have the type the dashboard reads is stored, but the pages and the issues treat it as not reported. One bad host never breaks the page or `/api/hosts` for the others.
- **DB-26** [current] Out-of-range times (such as `boot_time: 1e20`) show as `?`. A report with NaN, Infinity or a number too large for a float, or nested more than 16 levels deep, is refused with 400, so every report stored is valid JSON; one stored before is read with null for such numbers.

## 6. Manager (`hd-manager`)

- **MG-1** [current] Runs as the owner's user and refuses to run as root.
- **MG-2** [current] `hd-manager key` makes the manager key with `ssh-keygen -t ed25519` (`~/.ssh/hd-manager` by default) when there is none, and prints its public key, to be put in the setting `manager_keys` of every manager. It refuses a key without a passphrase; `hd-manager` warns when it signs with an existing key that opens without one, but for a key on a security key (EST-12).
- **MG-3** [current] Settings: `key` (path of the private key), `manager_keys`, `anchors`, whose estate root checks the dashboard at `https://dash.<domain>/` and the issuer at `https://ca.<domain>/`, and `key_handles`. The manager sends no client certificate to the dashboard; the jobs prove themselves by their signatures.
- **MG-4** [current] `hd-manager schedule upgrade|reboot <host>...|all [--at <time>] [--expires <time>]` makes one job per host, signs them all with one passphrase prompt (none with `ssh-agent`) and POSTs them to `/jobs`.
- **MG-5** [current] Hosts come from `GET /api/hosts`. An unknown host, or a host whose last report is not from `hd-agent`, is refused; `all` takes every host that reports from `hd-agent` and cannot be combined with names.
- **MG-6** [current] `--at` (default now) and `--expires` (default 24 h after `--at`) take `HH:MM` (next occurrence) or an ISO date with optional time, local unless a zone is given. A time in the past, or an expiry not after the start, is refused.
- **MG-10** [current] `hd-manager jobs [<host>]` lists the jobs of `GET /api/jobs` with sequence, host, command, state and times.
- **MG-11** [current] The manager takes its sequence numbers from its own clock (SEQ-5). It keeps no counter and does not ask the dashboard for a number.
- **MG-12** [current] On 409 the manager takes new numbers from its clock and signs again, up to 3 times. When the highest number the dashboard has seen is ahead of the manager's clock, it stops and says that its clock is behind. Any other refusal stops it with the dashboard's message.
- **MG-13** [current] `manager_keys` is one list kept by hand in the settings of each manager (EST-14). `hd-manager enrol` writes it into hd-agent, hd-dashboard and hd-ca of a system at its enrolment, and `hd-manager push-keys <host>... | all` after a change (ENR-12); the issuer gets it at `hd-ca init`. It is never signed by the Estate CA (RULE-8).
- **MG-14** [current] Every command but `key` and `jobs` first checks the issuance log of the issuer against what the dashboard saw of it, and stops before it signs when they differ (AUD-3).

## 7. Security requirements

What the design must guarantee, and the threat each one answers.

| ID | Requirement | Threat | Status |
| --- | --- | --- | --- |
| SEC-1 | A managed system runs only jobs signed by a key in its own `manager_keys`. | Compromised dashboard, forged reply on the LAN. | current |
| SEC-2 | An agent can only run commands from a closed set it knows by name; a job cannot carry a program or arguments. | Arbitrary command execution through a job. | current |
| SEC-3 | A signed job cannot be replayed: sequence numbers only go up per agent. | Replay of an old upgrade or reboot. | current |
| SEC-4 | A job for one host cannot run on another. | Reusing a job across hosts. | current |
| SEC-5 | Signatures are bound to the `hd-job` namespace. | A signature made with the same key for another purpose. | current |
| SEC-6 | The manager key is passphrase-protected, or on a security key, and stays on the manager in the owner's `~/.ssh`; the dashboard never holds a signing key. | Theft of the key from the dashboard. | current |
| SEC-7 | Manager keys are configured, never learned on first contact. | A spoofed dashboard planting its own key. | current |
| SEC-8 | Removing a key from `manager_keys` stops its already accepted jobs from running. | A lost or retired manager key. | current |
| SEC-9 | No managed system listens on a port for estate management. | Network attack surface on every system. | current |
| SEC-10 | A report is accepted only with a machine certificate of the estate that is not revoked, for the system it names; the machine key is readable by root only. | A forged report, or one of a system that was cut off. | current |
| SEC-11 | The dashboard runs unprivileged, sandboxed by systemd, reachable only from the local IPv4 networks. | Escalation from a dashboard compromise. | current |
| SEC-12 | Reports are at most 256 KiB, and numbers are bounded to what SQLite stores. | Oversized or overflowing input. | current |
| SEC-13 | Only a signed job carries a sequence number, and no one accepts a job more than 5 minutes ahead of their own clock. One report, a hacked dashboard or a forged reply cannot push the sequence to 2^63−1 and block all scheduling, or poison agents near the top. | Denial of service of all scheduling. | current |
| SEC-14 | An agent never accepts a job signed before it was installed, also after a purge. | Replay of a signed job, which `/api/jobs` publishes, to an agent that lost its state. | current |
| SEC-15 | No report content can break the pages or `/api/hosts`. | Denial of service of the dashboard and of `hd-manager`. | current |
| SEC-17 | A connection to the dashboard holds a thread at most `connection_seconds`, and at most `max_connections` are served at the same time. | Slow or idle clients, or a flood of connections, tying up the threads of the dashboard. | current |
| SEC-18 | An agent reads at most 256 KiB of a reply, looks at no more than 16 jobs of it, checks a signature only for a job that passes the other checks, and ends its exchange with the dashboard after `connection_seconds`. | A spoofed or compromised dashboard filling the memory of the agent, which runs as root, starting thousands of `ssh-keygen`, or keeping the agent and the lock of its jobs waiting without end. | current |

Accepted risks, as the code stands: the pages and the API are served over TLS 1.3 but unauthenticated, and show every report (including source addresses) to anyone on the local networks who can reach the port (EST-7); a compromised dashboard can blind the owner, hold back jobs and reports and read every report, which only the cross-check of `hd-manager` sees (ACC-5, AUD-7); the dashboard is a single point of failure for reporting, but not for running jobs already accepted.

## 8. Recovery

- **REC-2** [current] There is no sequence to recover: a lost manager or dashboard database loses nothing the numbers depend on, as they come from the clock.
- **REC-3** [current] Repairing a dashboard, manager or agent that is already poisoned is done by hand and is out of scope.
- **REC-4** [current] A reinstalled system is enrolled again with `hd-manager enrol --replace`; its new machine certificate reports under the same host without anything done on the dashboard. When its firmware keys changed too, `hd-dashboard forget <host>` clears the pin (DB-35).

## 9. Compatibility

- **COMP-1** [current] Raise the report format in both `hd-agent` and `hd-dashboard` when the layout changes in a way the dashboard must know, and upgrade the dashboard before the systems: it refuses newer formats.
- **COMP-2** [current] Systems that still run `hd-report` (format 1) are shown, but are never sent jobs; `hd-manager` refuses them, and takes every format from 2 on as `hd-agent`. Their waiting jobs expire on the dashboard.
- **COMP-3** [current] A second manager stays possible: one more key in `manager_keys` of the managers, written into the systems with `hd-manager push-keys all`.
- **COMP-4** [current] The counters used before are far below the time in microseconds, so the first job signed with a time is accepted by every agent and the dashboard; nothing has to be reset.
