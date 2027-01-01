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
The OpenPGP primary key of a repository, one for the repository and one for the dev repository. It lives only in the offline vault and only certifies; systems trust it through `Signed-By`, with the keyring of hd-archive-keyring, for the packages of that repository.
_Avoid_: Archive key, repo key

**Signing subkey**:
A subkey of 1 year of a repository key, made in the offline vault and kept on the repository host by the signing user `repo-sign`, which signs the indices with it. A new one is made at least 2 months before the old one expires and reaches the systems in a new version of hd-archive-keyring.
_Avoid_: Signing key

**Keyring package**:
The package `hd-archive-keyring`: the public keyrings of the repository and the dev repository, each a repository key with its signing subkeys and revocations. Only a session of the offline vault makes it, with a new version for every new keyring; it reaches a system only by a push from a manager, or by an upgrade from the repository.
_Avoid_: Key package, archive key

**Build image**:
The image of one suite that every package of that suite is built in.
_Avoid_: Buildenv, build environment

**Kernel release**:
The name a HyprDebian kernel and its modules are installed under, unique to one build of it: two builds of the same sources have different kernel releases and install side by side.
_Avoid_: Kernel version, uname

**Kernel package**:
The package of one kernel release, `linux-image-<release>`: the kernel and all its modules, the ZFS module among them.
_Avoid_: Image package, kernel image

**Kernel meta package**:
`hd-kernel`, `hd-kernel-vm`, `hd-kernel-server` or `hd-kernel-desktop`: it holds no kernel, and pulls in the kernel package of the newest build of its kind.
_Avoid_: Kernel package, meta package (alone)

**Part**:
A named piece of a package with a page of its own, once a package of its own and now provided by it, such as `hd-network` of `hd-base` or `hd-theme` of `hd-desktop`.
_Avoid_: Component, subpackage, module

### Recovery

**Recovery row**:
A row of the boot menu that opens a root shell in the initrd, before the root is mounted, to undo an upgrade. Each kernel in the menu has one.
_Avoid_: Rescue mode, recovery mode, single-user mode

**Recovery password**:
The password that a recovery row asks for before it opens its shell. It is a password of its own, not the passphrase of a pool or the password of a user, and it is optional: without one, the shell opens without a question.
_Avoid_: Root password, rescue password, boot password

### The desktop

**Screensaver**:
A saving mode for the screen: after a time without input, a moving image covers every monitor so that no pixel stays lit the same way long enough to burn in, until any input ends it. Every desktop has the text screensaver of `hd-desktop`; the optional package `hd-screensavers` adds others, such as `hd-pipes` and `hd-logo`, that can take its place.
_Avoid_: Screen saver, idle screen, lock screen (hyprlock locks; a screensaver does not)

### The estate

**Estate**:
All HyprDebian systems of the owner on the local network.
_Avoid_: Fleet, network, park

**Estate domain**:
The DNS domain under which every system of the estate has its full name, set once per estate. The Estate CA signs only names in it, and the systems of the estate trust only the Estate CA for names in it.
_Avoid_: Domain (alone), FQDN (that is one system's full name)

**Estate CA**:
The one certificate authority of an estate, limited to the domain of the estate: a set of keys under one policy, with a key of its own for the HTTPS certificates of its servers, for the ssh certificates of its systems and for the ssh certificates of its users, so that no key signs for more than one of these. Every system of the estate trusts it.
_Avoid_: Root CA, self-signed certificate

**Issuer**:
The always-on part of the Estate CA, inside the estate, that renews the certificates of identities that already exist without anyone present, and makes a certificate for a new identity only on a request signed with a manager key.
_Avoid_: Online CA, signing server, ACME server

**Machine certificate**:
The one certificate that proves a system of the estate is that system, by its full name, to the issuer and the dashboard. It exists only after the owner approved the system's enrolment.
_Avoid_: Client certificate, host certificate (that is the ssh one), agent token

**Enrolment**:
The one-time step, approved by the owner on a manager after comparing the system's host key with its console, by which a newly installed system, or one coming from 1.x, gets the trust anchors of the estate and new keys with their first certificates. A system enrolled again gets new keys only for the identities it lacks, or for all of them with `--replace`.
_Avoid_: Registration, onboarding, provisioning, linking

**Role**:
A task of the estate that a system takes on, such as serving the repository, the dashboard or the issuer, or uploading as the build server, which needs a key and certificate of its own besides the machine certificate, given at enrolment.
_Avoid_: Service (for the certificate), function, profile

**Cut-off**:
The one action, approved by the owner on a manager, that revokes every certificate of one system of the estate, after which within an hour no other system trusts it. It is undone only by enrolling the system again.
_Avoid_: Revoke (that is one certificate), ban, block, decommission

**Offline vault**:
The encrypted store, kept off every network in a drawer, that holds the few private keys of an estate that are used rarely or need a second copy. No running system holds it, and no service hands its keys out.
_Avoid_: Vault (alone), key server, secret store

**Break-glass certificate**:
A login certificate of one week, signed by hand in a session of the offline vault with the standby user CA key, for when the issuer cannot renew the owner's certificates. It is not in the issuance log; the history of the offline vault records it.
_Avoid_: Emergency key, backup login, authorized_keys

**Session certificate**:
A login certificate of 2 minutes for a key that lives only in memory on the desktop, issued after one touch of the owner's FIDO2 key, that opens new connections to every host of the estate until it ends; it is never extended without a new touch.
_Avoid_: Touch window, short-lived key, temporary certificate

**Session agent**:
The `ssh-agent` of its own on the desktop that holds the session certificate and its key until the certificate ends, and nothing else; ssh asks it, not the owner's own agent, for the hosts of the estate.
_Avoid_: ssh-agent (alone), owner's agent

**Managed system**:
A system of the estate whose agent reports to the dashboard with the system's machine certificate.
_Avoid_: Host, machine, node, client

**Standalone system**:
A HyprDebian system that is not part of an estate and never will be; it gets its hd-\* packages from a live ISO, not from a repository.
_Avoid_: Unmanaged system, offline system, unenrolled system (that one may still be enrolled)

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
The number of a job: the time the manager signed it, in microseconds since the Unix epoch, which only goes up across the estate. An agent never accepts a job whose sequence number is not higher than that of the last job it accepted, and an agent and the dashboard refuse one more than 5 minutes ahead of their clock. An agent without a last one starts at the time it was installed.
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
The command that upgrades a managed system as `hd-up --unattended` does: a snapshot, then a full upgrade without removals, never a reboot. An upgrade of the system that ends after the job, whoever ran it, counts as that upgrade.
_Avoid_: Update (which in apt only refreshes the package lists)

**Reboot**:
The command that restarts a managed system, whether or not it needs it, once no upgrade, backup or restore runs on it. A restart of the system after the time of the job, whoever asked for it, counts as that reboot.
_Avoid_: Restart (for the command)

### Storage

**Data pool**:
A ZFS pool of a physical system, besides its rpool and bpool, that stays attached and holds data of the system, such as the disks of its VMs or its backups of VMs. Every data pool is encrypted, and is unlocked at boot by its pool key, without a question. A backup drive is not a data pool.
_Avoid_: Extra pool, additional pool, storage pool

**Pool key**:
The key of a data pool: 64 hex characters, kept on the encrypted rpool of its system, so it can be printed and backed up, and never in what the system boots from. Whoever can read the rpool can read the data pool.
_Avoid_: Key file (for the key itself), passphrase (of a data pool)

### Backups

**Backup folder**:
The folder `<dir>/<vm>` that holds the backup of one VM, which `hd-restore-vm` reads from wherever it is, also from another system over NFS. Its content is never trusted: anyone who can write it may have changed it.
_Avoid_: Backup dir, backup directory

**Backup user**:
The user who gets the files of a VM backup, named by the key `owner` of its entry in `hd-backup`; not the owner of the systems.
_Avoid_: Owner (for this user), backup owner
