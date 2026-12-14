## Introduction
The package `hd-agent` sends the state of a hyprdebian system to the hyprdebian dashboard every 15 minutes, see [hd-dashboard](hd-dashboard.md). The system only makes outgoing connections, so it needs no open port for it. The reply of the dashboard has the jobs for the system, made by [hd-manager](hd-manager.md), which `hd-agent` accepts and runs at their time, see [Jobs](#jobs).

Installing the package sets everything up:
- the default settings, in the key `hd-agent` of `/etc/hyprdebian/config.json`, when there are none yet: the URL of the dashboard, `http://dash.rsq-online.ddns.net/`, and no `manager_keys`, so no job runs;
- the token of the system in `/etc/hyprdebian/hd-agent/token`, when there is none yet;
- `hd-agent.timer`, which is enabled and started.

The timer starts right away, and as the system has been up for more than 2 minutes, the first report goes out within a minute of the installation. Installed by the installer, without a running systemd, the first report goes out 2 minutes after the first boot.

It replaces `hd-report`, see [Switching from hd-report](#switching-from-hd-report).

The package comes with the man page `man hd-agent`.

## Building the package
The package is built from `packages/hd-agent` in this repository:
```
cd packages/hd-agent
make deb
```

This builds `build/hd-agent_<version>_all.deb`, with the version from `version.json`. Raise the version there for every package that is handed out. It depends on `python3`, `systemd`, `systemd-timesyncd` or another `time-daemon`, as the sequence numbers of the jobs are times, and `hd-base` 1.139 or later, whose module `hyprdebian.work` has the work lock and whose module `hyprdebian.job` checks the signatures of the jobs, see [hd-base](hd-base.md#jobs), and suggests `hd-dashboard`. On a system with `hd-base` before 1.1, which kept services from being enabled on their installation, enable `hd-agent.timer` by hand after installing it: `sudo systemctl enable --now hd-agent.timer`. Install it with:
```
sudo apt install ./build/hd-agent_<version>_all.deb
```

Run from this repository, `hd-agent` takes the modules `hyprdebian.job` and `hyprdebian.work` from `packages/hd-base/lib`.

The files involved are:
```
packages/hd-agent/Makefile
packages/hd-agent/version.json
packages/hd-agent/hd-agent
packages/hd-agent/defaults.json
packages/hd-agent/hd-agent.service
packages/hd-agent/hd-agent.timer
packages/hd-agent/deb/control
packages/hd-agent/deb/postinst
packages/hd-agent/deb/prerm
packages/hd-agent/deb/postrm
packages/hd-agent/man/hd-agent.8
packages/hd-agent/tests/test_agent.py
```

## Switching from hd-report
`hd-agent` replaces `hd-report`; the systems are switched by hand, one by one. The package conflicts with `hd-report`, replaces it and provides it, so installing it removes `hd-report`:
```
sudo apt install hd-agent
```

On its first installation, it takes over what `hd-report` leaves behind:
- the token in `/etc/hyprdebian/hd-report/token`, which moves to `/etc/hyprdebian/hd-agent/token`, so the dashboard keeps accepting the reports of the system;
- the key `hd-report` of `/etc/hyprdebian/config.json`, which becomes the key `hd-agent`, unless that one is there already;
- the enabled state of `hd-report.timer`: `hd-agent.timer` is only enabled when `hd-report.timer` was.

The report stays the same, so the dashboard shows the system as before. It also accepts the reports of the systems that still run `hd-report`.

## The timer
`hd-agent.timer` runs `hd-agent.service` 2 minutes after the boot and then every 15 minutes, with up to a minute of random delay. The service runs `hd-agent` as root, in a sandbox of systemd: `ProtectSystem=full`, `PrivateTmp=yes`, `NoNewPrivileges=yes` and `ProtectHome=read-only`, which keeps it from writing below `/home` but lets `hd-harden --json` see the `~/.ssh` of the users there for the state of ssh, see [hd-harden](hd-base.md#hd-harden). The jobs do not run in the service, but in transient units of their own, see [Jobs](#jobs), so stopping the timer leaves a running job alone. The timer is enabled on the first installation, as Debian enables services, by its preset, see [hd-base](hd-base.md#services); after that, it stays as the admin left it, also over upgrades. To stop sending reports:
```
sudo systemctl disable --now hd-agent.timer
```

When the dashboard cannot be reached or refuses the report, `hd-agent.service` fails, and the error is in the journal:
```
journalctl -u hd-agent.service
```

## Settings
The settings are the key `hd-agent` of `/etc/hyprdebian/config.json`. The installation stores the defaults there, from `/usr/share/hd-agent/defaults.json`, when the key is missing; a setting that is missing from the key has its default value. The next report uses a change.

| Key | Default | |
| --- | --- | --- |
| `url` | `"http://dash.rsq-online.ddns.net/"` | The URL of the dashboard, `http://` or `https://`. The report goes to `<url>/report`. |
| `manager_keys` | `[]` | The public keys of the managers, as `hd-manager key` prints them: Ed25519 keys, one per string. A job must be signed by one of them. Without keys the agent sends its reports, but accepts no jobs. |
| `read_seconds` | `30` | Every read and write of the exchange with the dashboard times out after this many seconds. `0` disables it. |
| `connection_seconds` | `60` | The exchange with the dashboard, from the connect to the last byte of the reply, lasts at most this many seconds; then the agent closes the socket and stops with an error, whatever it is doing. `0` disables it. |

```
sudo hd-config-update hd-agent '{"url": "http://dash.example/", "manager_keys": ["ssh-ed25519 AAAA... hd-manager@beast"]}'
sudo hd-config-update hd-agent '{"read_seconds": 30, "connection_seconds": 60}'
```

`read_seconds` and `connection_seconds` are whole numbers from 0 up, and when both are above 0, `connection_seconds` is not below `read_seconds`. A wrong `url` or a wrong value of either stops `hd-agent` with an error that names the setting, exit status 1, before the report is sent; the stored jobs are brought up to date before that, so they still run.

`hd-agent run` reads `manager_keys` again when the turn of the job has come, so a job whose key is taken off the list no longer runs.

## The token
The token of the system is in `/etc/hyprdebian/hd-agent/token`, 64 hexadecimal digits, readable by root only. It is not in `config.json`, which every user can read. The installation generates it when there is none, and never replaces it: the dashboard accepts the first token it sees for a host name, and only that token afterwards. A purge keeps it too, so a new installation takes it over.

When the token is lost, as on a reinstalled system, the dashboard refuses the reports with 403. Forget the host on the dashboard, and the next report registers the new token:
```
sudo hd-dashboard forget <host>
```

## hd-agent
```
hd-agent [--print]
hd-agent run <sequence>
```

`hd-agent` brings the stored jobs up to date, collects the report and POSTs it as JSON to `<url>/report`, with the header `Authorization: Bearer <token>`, and accepts the jobs in the reply, see [Jobs](#jobs). Run it as root. With `--print`, it only prints the report, without sending it; that also works as a normal user, with some parts missing, the jobs among them:
```
sudo hd-agent --print
```

It reads at most 256 KiB of the reply. A larger reply is an error, and no job of it is taken; when its `Content-Length` says so, before any of it is read. Every read and write times out after `read_seconds`, and the whole exchange lasts at most `connection_seconds`, see [Settings](#settings), so a dashboard that sends nothing, or one byte at a time, cannot keep the agent, and the lock of its jobs, waiting without end.

It exits with 0 when the report was sent or printed, 1 on an error and 2 on wrong arguments. A job that is ignored is no error.

`hd-agent run <sequence>` runs a stored job; its timer does that, see [Jobs](#jobs). It exits with 0 when the job ended ok, and 1 when it did not run or did not end ok.

### What a report holds
The layout is described in [hd-dashboard](hd-dashboard.md#reports); `hd-agent` fills it in like this:

| Part | Source |
| --- | --- |
| Host name, FQDN | The host name, by which the dashboard knows the system, and the FQDN from the name resolution, empty when the system has none. |
| HyprDebian version, suite | `/etc/hyprdebian/version.json` of `hd-base`, and the suite in `/etc/apt/sources.list.d/hyprdebian.sources`. |
| Debian version, kernel | `/etc/debian_version`, the running kernel, and the newest kernel in `/boot`, the one installed last, whose `vmlinuz` has the latest change time, as `hd-reboot-check` picks it. |
| Secure Boot | The EFI variables `SecureBoot` and `SetupMode` in `/sys/firmware/efi/efivars`, read as `hd-secboot --status` reads them, see [hd-secboot](hd-secboot.md#--status). |
| Boot time, load, CPUs, memory | `/proc`. |
| Pools | `zpool list`, and the last completed scrub from the scan line of `zpool status`: the bytes it repaired, the errors it found and when it ended. A scrub that is running, paused or was canceled, and a resilver, leave it out. |
| Arrays | The mdadm arrays in `/sys/block`, named as in `/dev/md`. |
| Units | `systemctl is-system-running` and the failed units. |
| Updates | The packages `apt full-upgrade` would upgrade, from the package lists apt has now (`hd-agent` does not run `apt update`), when the lists were updated, the last upgrade in the apt history, and whether a reboot is pending, as `hd-reboot-check` of hd-base finds it: a newer kernel, a new ZFS module, or `/run/reboot-required`. |
| Snapshot | The newest `hd-up-` snapshot of `rpool/hyprdebian`, see `hd-up` in [hd-base](hd-base.md). |
| Timers | The enabled timers in `/etc/systemd/system`, those of the admin, and the `hd-*` timers of the packages in `/usr/lib/systemd/system`, with the last and next run, from `systemctl list-timers -o json`, which gives them on systemd 257 of trixie as well, the next run of a monotonic timer too, and the result of their service. `hd-agent.timer` itself is left out. |
| Hardening | The state of each part that `hd-harden` hardens, as `hd-harden --json` prints it, see [hd-harden](hd-base.md#hd-harden). |
| Jobs | The stored jobs, see [Jobs](#jobs): those that have not ended as `scheduled`, also a running one, and the ended ones with their result, start and end time. |

The report is of `FORMAT` 2, which `hd-dashboard` knows from version 0.11 on; update the dashboard before the systems.

## Jobs
A job is one command for one system, to run once, not before `not_before` and not after `expires`, signed by a manager with [hd-manager](hd-manager.md); its format is in [hd-base](hd-base.md#jobs). The dashboard hands out the jobs of the system in the reply to its report, and `hd-agent` accepts a job when:
- its signature verifies against one of `manager_keys`;
- its host is the host name of this system;
- its sequence number is higher than that of the last job it accepted. That is checked on the acceptance, not on the run, as the jobs may run in another order;
- its sequence number, the time the manager signed it in microseconds, is not more than 5 minutes ahead of the clock of the system, so no job can push the sequence beyond the near future.

It ignores any other job; a job it accepted before silently, the others with a line in the journal. Without `manager_keys` it accepts no jobs. The signature is checked last, as it runs `ssh-keygen`: a job that is stored already, is for another host or has a sequence number that is too low or too far ahead is ignored on its fields alone, which only ever refuses a job.

It looks at no more than the first 16 jobs of a reply, and ignores the rest with a line in the journal, such as `Ignoring 3 more jobs of the dashboard until the next run.` The dashboard sends the waiting jobs in the order of their sequence numbers, and a job no longer waits once the agent reports it, so the rest come with the next runs. A reply whose `open` has an entry that is not an integer is an error.

An accepted job is stored, signature included, in `/var/lib/hd-agent/jobs/<sequence>.json`, as `scheduled`, and the highest sequence number accepted in `/var/lib/hd-agent/sequence`. When that file is missing, on a first installation or after a purge, the agent takes the current time as the highest number before it accepts any job, so it never accepts a job signed before it was installed, which the dashboard still hands out to whoever asks. It does that only once the system clock is synchronised, as `timedatectl show -p NTPSynchronized` tells; until then it accepts no job and says so in the journal, but still reports. An existing file stays as it is. A newer job with the same command cancels a job that is still scheduled; a running job is never cancelled.

The jobs run in transient units of `systemd-run`: the timer `hd-agent-job-<sequence>.timer` starts the service `hd-agent-job-<sequence>.service` at `not_before`, which runs `hd-agent run <sequence>`. A reboot loses the transient timers, so every run of `hd-agent`, also the first one 2 minutes after the boot, makes them again for the stored jobs that are scheduled, before it sends the report; also when the dashboard cannot be reached. A job whose `not_before` passed, as while the system was off, runs as soon as it is its turn, and one whose expiry passed is `expired`. A job that was running when the system went down, as by a power cut, `failed`, except a [reboot](#reboot).

The jobs of a system run one at a time, those that are due in the order of their sequence numbers:
- `hd-agent run` waits while another job runs, or while a job with a lower sequence number is due. It looks every 2 seconds whether its turn has come, so a job starts when the one before it ends, whatever its result.
- A job that is not due yet holds up none.
- A job that waits for its turn is still `scheduled`, so a newer job with the same command cancels it. It is `expired` when its expiry passes while it waits.
- A run that was broken off, also while it waited, does not block the next job.

When its turn has come, `hd-agent run` checks the signature again, runs the command, and stores the state, the start and the end time:

| Command | Runs |
| --- | --- |
| `upgrade` | `hd-up --unattended`, see [hd-base](hd-base.md). It never reboots. |
| `reboot` | `systemctl start reboot.target`, once no upgrade, backup or restore runs, see [Reboot](#reboot). |

| State | |
| --- | --- |
| `scheduled` | Accepted, not ended: its timer is set, or it waits for its turn. A job that runs is reported as scheduled too. |
| `ok` | Ran and ended with 0; for a reboot, the system has restarted. |
| `failed` | Ran and did not end with 0, its run was broken off, or its signature no longer verifies on the run; for a reboot, the system did not restart. |
| `expired` | Its expiry passed before it could run. |
| `cancelled` | Dropped while scheduled, for a newer job with the same command. |

### Reboot
A `reboot` job restarts the system, whether or not it needs it. Logged-in users do not stop it, and neither do the inhibitor locks of other programs: it starts `reboot.target` without asking systemd-logind, which refuses `systemctl reboot -i` of root while a program holds a lock of the mode `block`. The services are stopped as on any reboot. An encrypted system waits for its passphrase after it.

- When its turn has come, the job takes the [work lock](hd-base.md#work-lock) of hd-base, and looks every 2 seconds whether it is free while `hd-up`, a backup or a restore holds it. It is `scheduled` while it waits: a job with a higher sequence number stays behind it, a newer reboot job cancels it, and it is `expired` when its expiry passes.
- It keeps the work lock until the system goes down, so no such work starts.
- Before it starts `reboot.target`, it stores that it started the reboot, with the ID of the running boot. Until the system has restarted, it is reported as `scheduled`, and no other job runs.

| What happens | State |
| --- | --- |
| The job started the reboot, and the system has restarted, also after the expiry. The first report after the boot has it. | `ok` |
| The job did not start a reboot, but the system booted after `not_before`, for any reason, and the job has not expired. It does not reboot again. | `ok` |
| The job did not start a reboot before its expiry, also when the system was off all that time. | `expired` |
| `systemctl` gives an error, or the work lock cannot be opened. | `failed` |
| The system has not restarted 15 minutes after the job started the reboot. It is not tried again, and the next job may run. | `failed` |

The output of a job is in the journal, on the host:
```
journalctl -u hd-agent-job-<sequence>.service
```

The report has every stored job, see [What a report holds](#what-a-report-holds). The reply has in `open` the jobs the dashboard has no end for; an ended job is removed from the store once it is no longer in `open`, so the dashboard learns every end, also of a job that is accepted and ends between two reports.

## Removing the package
Removing the package stops the timer and the timers of the jobs, and keeps the settings, the token and the stored jobs; a job that is running is left alone, and one that waits for its turn does not run. Purging it also removes the key `hd-agent` of `/etc/hyprdebian/config.json` and the stored jobs in `/var/lib/hd-agent`; the token stays.

## Tests
The tests are in `packages/hd-agent/tests`: parsing what the system tools print, the version and suite, the scrubs of the pools, the state of Secure Boot, the apt history with rotated logs, the settings, a report of the system the tests run on, which `hd-dashboard` must accept, and sending a report to a local test server, and the limits of the exchange against a local test server with small limits: a reply above the size limit, with and without `Content-Length`, a dashboard that sends nothing, a reply sent one byte at a time, `0` for each of the two times, and wrong times. For the jobs: accepting them and each refusal, the signature checked last, the cap on the jobs of a reply, also of a job more than 5 minutes ahead of the clock, the start of the sequence at the current time without a sequence file and only with a synchronised clock, cancelling, expiry, a job whose time passed, the timers made again after a reboot, a run that was broken off, running a job and checking it again, the jobs running one at a time in their order, the reboot job with each of its results, without rebooting anything, the jobs in the report and their removal, and the states the dashboard learns from the reports. They sign the jobs with test keys that they make in a temporary directory, keep the store in one too and fake the transient units, so they need nothing beyond Python and `ssh-keygen`, and run as a normal user:
```
cd packages/hd-agent
make test
```

`make test` in the root of this repository runs them with the tests of the other packages.

## Files
| Path | Purpose |
| --- | --- |
| `/usr/sbin/hd-agent` | Collects and sends the report. |
| `/usr/lib/systemd/system/hd-agent.service` | Runs `hd-agent` as root. |
| `/usr/lib/systemd/system/hd-agent.timer` | Runs the service every 15 minutes. |
| `/usr/share/hd-agent/defaults.json` | The default settings. |
| `/etc/hyprdebian/config.json` | The settings, in the key `hd-agent`. |
| `/etc/hyprdebian/hd-agent/token` | The token of the system, mode 0600. |
| `/var/lib/hd-agent/jobs/<sequence>.json` | A stored job, with its state; for a reboot that was started, also the ID of the boot. |
| `/var/lib/hd-agent/jobs/<sequence>.lock` | Locked while the job runs or waits for its turn. |
| `/var/lib/hd-agent/sequence` | The highest sequence number accepted. |
