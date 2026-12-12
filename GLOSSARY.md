# HyprDebian

HyprDebian is a Debian-based distribution built from `hd-*` packages, for the systems of one owner on one local network.

## Language

### Packages

**Package**:
A Debian package that HyprDebian builds: an `hd-*` package of its own, or a program Debian lacks, named after it, such as `yazi`.
_Avoid_: Deb, module

**Package directory**:
The source of one or more packages in the repository, usually named after its one package; `hd-bootloader` builds `hd-bootloader-gfx` and `hd-bootloader-txt`.
_Avoid_: Package (for the source), project

**Suite**:
A Debian release that HyprDebian builds packages for, trixie or unstable, each with a repo of its own.
_Avoid_: Sid, distribution, release

**Repository**:
The package repository of an estate, defined when the estate is started, which the systems of the estate get their packages from. It holds every suite and the packages of the main branch as the build server built them.
_Avoid_: Repo server, mirror, archive

**Dev repository**:
A second repository of the same estate, filled with packages built by hand on a development machine rather than by the build server. A system is linked to either the repository or the dev repository, never both.
_Avoid_: Test repository, staging repository

**Repository key**:
The key the repository signs its indices with. The repository makes it and keeps it for its whole life; systems trust only that key for the packages of the repository.
_Avoid_: Archive key, signing key, repo key

**Build image**:
The image of one suite that every package of that suite is built in.
_Avoid_: Buildenv, build environment

**Part**:
A named piece of a package with a page of its own, once a package of its own and now provided by it, such as `hd-network` of `hd-base` or `hd-theme` of `hd-desktop`.
_Avoid_: Component, subpackage, module

### The desktop

**Screensaver**:
A saving mode for the screen: after a time without input, a moving image covers every monitor so that no pixel stays lit the same way long enough to burn in, until any input ends it. Every desktop has the text screensaver of `hd-desktop`; the optional package `hd-screensavers` adds others, such as `hd-pipes` and `hd-logo`, that can take its place.
_Avoid_: Screen saver, idle screen, lock screen (hyprlock locks; a screensaver does not)

### The estate

**Estate**:
All HyprDebian systems of the owner on the local network.
_Avoid_: Fleet, network, park

**Estate CA**:
The one certificate authority of an estate, limited to the domain of the estate, which signs the certificates its servers use for HTTPS and the ssh certificates of its systems and users. Every system of the estate trusts it.
_Avoid_: Root CA, self-signed certificate

**Offline vault**:
The encrypted store, kept off every network in a drawer, that holds the few private keys of an estate that are used rarely or need a second copy. No running system holds it, and no service hands its keys out.
_Avoid_: Vault (alone), key server, secret store

**Managed system**:
A system of the estate whose agent has a token the dashboard knows.
_Avoid_: Host, machine, node, client

**Firmware key pin**:
The hash of the Secure Boot keys in the firmware of a managed system, which the dashboard keeps from the first report that brings one and never changes; a report with another hash marks the system bad. Forgetting the system is the only way to pin a new one.
_Avoid_: Secure Boot hash, key fingerprint

**Dashboard**:
The central server of the estate: it keeps the reports of the managed systems and hands their jobs out to them, without being able to make or change a job. An estate has exactly one.
_Avoid_: Controller, server, master

**Manager**:
A system of the estate that makes and signs jobs with a manager key. An estate may have several.
_Avoid_: Job producer, controller, signer, admin station

**Manager key**:
The key a manager signs jobs with. Agents and the dashboard trust a list of them, and a job signed by any key on that list is valid.
_Avoid_: Signing key, master key

**Agent**:
The part of a managed system that sends its reports to the dashboard and fetches and runs its jobs. It only ever connects out to the dashboard.
_Avoid_: Client, daemon, reporter

**Token**:
The secret that identifies one managed system to the dashboard, registered by its first report.
_Avoid_: Key, password, credential

**Report**:
The state of one managed system at one moment, sent by its agent to the dashboard.
_Avoid_: Status, heartbeat

### Jobs

**Command**:
One of the fixed set of actions an agent knows by name and can run; nothing outside that set can be run.
_Avoid_: Script, task, action

**Job**:
One command for one managed system, signed by the manager, to run once, not before a given time and not after it expires.
_Avoid_: Task, schedule, run

**Sequence number**:
The number of a job, given by the manager, which only goes up across the estate: an agent never accepts a job whose sequence number is not higher than that of the last job it accepted.
_Avoid_: Job id, serial

**Scheduled**:
The state of a job that the agent has accepted and set to run at its time, but that has not ended yet.
_Avoid_: Pending, queued, waiting

**Cancelled**:
The end of a scheduled job that the agent dropped because it accepted a newer job with the same command.
_Avoid_: Superseded, replaced

**Result**:
How a job ended on its managed system: ok, failed, expired or cancelled.
_Avoid_: Status, outcome, not ok

**Upgrade**:
The command that upgrades a managed system as `hd-up --unattended` does: a snapshot, then a full upgrade without removals, never a reboot.
_Avoid_: Update (which in apt only refreshes the package lists)

**Reboot**:
The command that restarts a managed system, whether or not it needs it, once no upgrade, backup or restore runs on it. A restart of the system after the time of the job, whoever asked for it, counts as that reboot.
_Avoid_: Restart (for the command)

### Backups

**Backup folder**:
The folder `<dir>/<vm>` that holds the backup of one VM, which `hd-restore-vm` reads from wherever it is, also from another system over NFS. Its content is never trusted: anyone who can write it may have changed it.
_Avoid_: Backup dir, backup directory

**Backup user**:
The user who gets the files of a VM backup, named by the key `owner` of its entry in `hd-backup`; not the owner of the systems.
_Avoid_: Owner (for this user), backup owner
