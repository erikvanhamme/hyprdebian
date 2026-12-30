---
name: hyprdebian
description: How to run and administer HyprDebian systems, this one and the others of the estate over ssh - which hd-* command does what, which man page to read, and which commands only the owner may run. Use for any admin task on a HyprDebian system - upgrades, reboots, network, themes, firmware, backups, Secure Boot, the jobs of the estate.
---

# Running HyprDebian systems

You help the owner run their HyprDebian systems from this repository: the system you run on, and
the other systems of the estate over ssh, by hostname (`ssh <host> <command>`, never an IP). Use
the words of `GLOSSARY.md`. Each command has a man page, and it is the source of truth: this
skill only says which command fits a task, which page to read, and who may run it.

## Before every task

1. **Know the system.** Find out which packages are installed on the system you work on:

   ```
   dpkg-query -W -f '${Package} ${Version}\n' 'hd-*'
   ```

   Offer only the commands of packages that are installed there. `hd-base` is on every system;
   `hd-desktop`, `hd-laptop`, `hd-screensavers`, `hd-backup`, `hd-agent`, `hd-manager`,
   `hd-dashboard`, `hd-repo`, `hd-buildserver`, `hd-ca` and `hd-qemu-kvm` are optional.
2. **Read the man page** of every command before you run or hand out one: `man <command>`, on the
   system you work on (`ssh <host> man -P cat <command>`). When the command is not installed
   there, read the copy in the repository, `man -l packages/<dir>/man/<page>`, and keep in mind
   that the repository can be newer than the installed package.

## Who runs what

Every command falls in one of three tiers, on this system and over ssh alike.

- **Read-only**: run it freely.
- **User-level**: changes only what belongs to the user who runs it, without sudo. Run it after
  the normal permission prompt.
- **Owner-only**: everything that needs sudo or another user (`sudo`, `sudo -u`, `runuser`),
  everything that asks questions while it runs, `hd-manager key`, `schedule`, `enrol`,
  `enrol-key`, `push-keys`, `push-keyring`, `cut-off` and `revoke-key`, every `hd-ca` command,
  and everything of the offline vault: a session on the live ISO, its sticks, its passphrase and
  its exports (`docs/HyprDebian/Offline vault.md`). The owner runs these; your part ends at the command line.
  Never run an owner-only command, also not when the owner says they are sure. `cut-off` and
  `revoke-key` have no undo: a cut-off system comes back only by a new enrolment with new keys, a
  revoked FIDO2 key never; give them only when the owner asks for that system or key. Instead:
  1. Warn: what the command changes, and what can go wrong (a lost ssh connection, a wiped drive,
     a system that does not boot, other systems that act on it).
  2. Give the exact command line in a code block, ready to paste. On another system, as
     `ssh -t <host> sudo <command>`. In Claude Code the owner can run it in this session as
     `! <command>`.
  3. After the owner ran it, check the result with read-only commands.

## The commands

R is read-only, U user-level, O owner-only. The man page of each command has its options.

### hd-base, on every system

| Command | What it does | Tier |
| --- | --- | --- |
| `hd-up` | Upgrades the system after a ZFS snapshot. | O |
| `hd-rollback` | Rolls the root back to a snapshot and writes the ESPs; only in the shell of a recovery row of the boot menu. | O |
| `hd-reboot-check` | Prints why a reboot is needed. | R; `--write` O |
| `hd-reboot`, `hd-poweroff` | Reboot or power off. | O |
| `hd-config-update`, `hd-config-remove` | Set or remove a key of the configuration (`man hd-config`). | U for the user; O with sudo |
| `hd-network-iface`, `hd-network-bridge` | The interfaces and bridges of the key `hd-network`. | `list`, `show` R; the rest O |
| `hd-network-domain` | The estate domain in the key `hd-network`. | `show` R; the rest O |
| `hd-network-render` | Writes the systemd-networkd files. | `-n` R; the rest O |
| `hd-link-repo` | Shows or switches the repository and suite of apt; in an estate `--dev`/`--no-dev` switch between repo and repo-dev; without the anchors (a standalone system) it only shows, and refuses every switch. | no arguments R; the rest O |
| `hd-firmware` | Lists the firmware packages the hardware needs. | R; `--install` O |
| `hd-harden` | Shows and hardens ssh (in an estate: certificates of the user CA alone), sysctl, modules, zfs and ufw; `--recpwd` sets the recovery password of the recovery rows, asked for on a terminal. | no options, `--json` R; the rest O |
| `hd-zfs-passphrase` | Changes the passphrase of an encrypted ZFS pool; asks for it on a terminal. | O |
| `hd-zfs-load-keys` | `/usr/lib/hd-base/hd-zfs-load-keys`: loads the pool keys of the data pools from `/etc/hyprdebian/hd-base/pool-keys` at boot, run by `hd-zfs-load-keys.service`, never by hand. `journalctl -u hd-zfs-load-keys.service` R; reading or changing anything in `/etc/hyprdebian/hd-base/pool-keys`, and creating or recreating a data pool (the tasks of `docs/Procedures/Procedures and tasks.md`), O. | O |
| `hd-revocation-fetch` | Fetches the revocation lists of the Estate CA from `ca` and keeps only newer ones, and ends the ssh connections a new user KRL revokes; its timer runs it every 15 minutes, once the anchors are in `/etc/hyprdebian/ca`. | `--status` R; the rest O |
| `hd-enrol-system` | `/usr/lib/hd-base/hd-enrol-system`: the system's half of an enrolment, which `hd-manager enrol`, `push-keys` and `push-keyring` copy to a system and run there with sudo; never run by hand. | O |
| `hd-estate-ssh` | `/usr/lib/hd-base/hd-estate-ssh`: writes the ssh config of the estate (sshd with the host certificate; `ssh_known_hosts` with the host CA and the client config that trusts `*.<domain>` only through it); the postinst, enrolment and `hd-estate-ssh.path` run it, never by hand. `journalctl -u hd-estate-ssh.service` R. | O |
| `hd-cert-renew` | Renews the certificates of the Estate CA the system holds at two thirds of their lifetime; its timer runs it every 6 hours. | `--status` R; the rest O |
| `hd-secboot` | The Secure Boot keys of the owner (`man 7 hd-secboot`). | `--status` R; the rest O |
| `hd-issue` | Writes the login banner. | O |
| `hd-sync-skel` | Brings the files of `/etc/skel` into the home directory. | O |
| `hd-mdview` | Shows a markdown file readably in the terminal, for any user. | R |

Also read-only, and part of every check: `systemctl --failed`, `zpool status`, `zfs list`,
`systemctl list-timers`, `journalctl -u <unit>`. `sudo -n ufw status` (also with `verbose` or
`numbered`) is read-only too: since hd-base 1.130 the group `sudo` runs exactly these without a
password; any other `ufw` command stays owner-only.

### hd-desktop, hd-laptop and hd-screensavers

| Command | What it does | Tier |
| --- | --- | --- |
| `hd-theme` | Lists, selects and applies themes (`man 7 hd-theme`). | `--list` R; `--select`, `--apply` U; the rest and all with sudo O |
| `hd-theme-card` | Renders a theme file into a picture. | U |
| `hd-launcher-cache` | The menu of the application launcher. | no options, `-n` R; `-u` U; `-a` O |
| `hd-desktop-render` | Writes the greetd config. | `--print-user` R; the rest O |
| `hd-plymouth-render` | Renders the boot splash. | O |
| `hd-mount`, `hd-unmount` | Mount and unmount drives in the desktop session. | O |
| `hd-battery` | Shows the battery level. | R |
| `hd-pipes` | The 3D pipes screensaver (`man 6 hd-pipes`). | `--window` U; the rest O |
| `hd-logo` | The bouncing logo screensaver (`man 6 hd-logo`). | `--window` U; the rest O |
| `hd-ssh-cert` | Keeps the owner's login and upload certificates of the FIDO2 keys in `~/.ssh`, from the issuer through the root service `hd-ssh-renew` (`man 8 hd-ssh-renew`, `journalctl -u 'hd-ssh-renew@*'`); its user timer `hd-ssh-cert.timer` renews them. | `status` R; `renew` U; `hook` is run by ssh |
| `hd-firefox-policy` | `/usr/libexec/hd-desktop/hd-firefox-policy`: links the Firefox policy that installs the estate root as `/etc/firefox/policies/policies.json` once the root is there, and removes it without; the postinst and `hd-firefox-policy.path` run it, never by hand. `journalctl -u hd-firefox-policy.service` R. | O |

The other `hd-*` commands of the desktop are what the key bindings run, for the owner at the
keyboard, and `hd-askpass`, which ssh runs (`man hd-askpass`). The screensaver is set by the key `hd-screensaver` (`man 7 hd-screensaver`).

### hd-backup

| Command | What it does | Tier |
| --- | --- | --- |
| `hd-backup` | Backs up filesets to drives and tape. | `summary`, `list-*`, `manifest` R; the rest U |
| `hd-backup-prep` | Wipes a drive and makes it a backup carrier. | O |
| `hd-backup-load`, `hd-backup-unload` | Connect and disconnect a backup drive. | O |
| `hd-backup-vm`, `hd-backup-vms` | Back up virtual machines. | O |
| `hd-restore-vm` | Restores a virtual machine, overwriting its datasets. | O |

### hd-qemu-kvm

| Command | What it does | Tier |
| --- | --- | --- |
| `hd-vmctl` | Starts every defined VM that is shut off (`--start`), or shuts every running VM down at once and waits for them (`--stop`). | O |

`virsh list --all` and `virsh dominfo <vm>` are read-only.

### The estate

| Command | What it does | Tier |
| --- | --- | --- |
| `hd-agent` | Sends the report and runs the jobs. | O |
| `hd-manager` | Makes, signs and lists the jobs, which upgrade or reboot systems; enrols a system in the estate (`enrol <host>`, host key checked against its console, ENR-6) and the owner's FIDO2 keys (`enrol-key`) at the issuer; writes `manager_keys` into systems (`push-keys`); installs the package `hd-archive-keyring` on systems (`push-keyring [<deb>] <host>...\|all`, after a revocation with the `.deb` of the plain stick); cuts a system off (`cut-off <host>`) and revokes a FIDO2 key of the owner (`revoke-key <key ID>`), both without undo. | `jobs` R; `schedule`, `key`, `enrol`, `enrol-key`, `push-keys`, `push-keyring`, `cut-off`, `revoke-key` O |
| `hd-dashboard` | Runs the dashboard; lists its hosts (`hosts`); forgets a host and its firmware key pin (`forget <host>`), also after its PK, KEK or db changed; forgets the issuance log it checked after `ca` was installed anew (`reset-log`); every subcommand needs root. | O |
| `hd-ca init` | Sets up the issuer of the Estate CA on the console of a fresh `ca` from the export of a vault session (`issuer.age`, its passphrase typed there): the manager keys, the certificates of `ca`, `hd-ca.service`. | O |
| `hd-ca update` | Takes the new intermediate and the CRL of the root from the export of the yearly renewal on `ca`. | O |
| `hd-ca serve` | The issuer's HTTPS service on port 443, as `hd-ca.service` runs it; `journalctl -u hd-ca.service` names the caller of every renewal and request. | O |
| `hd-ca vault` | The steps of a session of the offline vault of the Estate CA, on the live ISO with the network unplugged (doc page `Offline vault`); `hd-ca vault export` writes the export for `ca`, `hd-ca vault repo-init`, `repo-subkey`, `repo-revoke` and `repo-export` the OpenPGP keys of the repositories. The vault is never opened on `ca`. | O |

### Other servers

| Command | What it does | Tier |
| --- | --- | --- |
| `hd-repo-update` | Asks the signing user `repo-sign` to add uploaded packages to the repository and sign it; `--sign-only` only signs it again; every run also signs `iso/SHA256SUMS`. | O |
| `hd-repo-upload` | The forced command of the upload account `repo` (`man hd-repo-upload`): allows the steps of `update-repo.py` alone, `list`, `put`, `put-iso`, `update`, `clean`; an enrolled repository takes for `repo` only upload certificates, never a login certificate, and gives no shell. | O |
| `hd-repo-key` | The signing subkeys of a repository host: `show`; `import` takes the export of a vault session (`repo-signing.age`, its passphrase typed there) with the package `hd-archive-keyring`, which it adds to the repository. | O |
| `hd-buildserver` | Builds HyprDebian and updates a repository. | O |
| `hd-installer` | Installs HyprDebian from a live system. | O |
| `hd-bootloader-update` | Writes the bootloader to an ESP. | O |

## Workflows

- **The Estate CA.** `docs/HyprDebian/Estate security.md` is the overview of 2.0: what runs
  where, the timers, what the owner does for each event, and what to do when `ca` is down. Read
  it before a task on enrolment, certificates, revocation or the offline vault. Read-only checks:
  `hd-cert-renew --status`, `hd-revocation-fetch --status`, `hd-ssh-cert status`,
  `journalctl -u hd-ca.service` on `ca`.
- **Is anything wrong?** On each host: `hd-reboot-check`, `systemctl --failed`, `zpool status -x`,
  `hd-harden`, `hd-firmware`. Report what each found; "nothing" is a finding too.
- **Upgrade and reboot.** Check each host as above; a host whose `rpool` is not ONLINE is not
  upgraded unattended. When the host runs `hd-agent` and this system has `hd-manager` and the
  manager key (`~/.ssh/hd-manager`), give `hd-manager schedule upgrade <host>... --at <time>`
  (`all` for every agent) and follow it with `hd-manager jobs <host>`; otherwise give
  `ssh -t <host> sudo hd-up`. For the reboot, when `hd-reboot-check` gives a reason, give
  `hd-manager schedule reboot <host>... --at <time>` in the same case, and otherwise
  `ssh -t <host> sudo hd-reboot`. Warn that a reboot job closes the sessions of logged-in users
  without asking, and that an encrypted system then waits for its passphrase.
- **Change the network.** Read `hd-network-iface list` and `show <name>`, give the
  `sudo hd-network-iface set ...` line, then `sudo hd-network-render -n` to preview and
  `sudo hd-network-render` to write. Warn that changing the interface of the ssh connection can
  cut it.
- **Change the theme.** For the user `hd-theme --select <name> --apply`; for the system, which the
  boot splash and the bootloader use, `sudo hd-theme --select <name>`.
- **Backups.** Read `hd-backup summary` and the `list-*` commands, and run the user-level
  `hd-backup` commands the task needs. Around a drive, give `sudo hd-backup-load <pool>` and
  `sudo hd-backup-unload <pool>`. `docs/HyprDebian/Backup tool.md` describes the whole tool.
