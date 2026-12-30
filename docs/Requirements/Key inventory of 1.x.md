# Key inventory of 1.x (2026-12-12)

The keys, secrets, trust anchors and plain HTTP channels of HyprDebian 1.x, as the `dev` branch had them on 2026-12-12 (head `3806270`), taken from the code, not only the docs. It is the starting point of the security work of 2.0: the requirements in [Security](Security.md) answer what it found, and [§17](Security.md#17-what-happens-to-each-key-and-channel) there says what became of each item. This page is a record of 1.x and is not updated; it does not describe a system of 2.0. The one exception came with [ADR 0015](../adr/0015-data-pools-encrypted-at-the-root.md) on 2026-12-26: K27 and K28 say where they are protected since, and K32, the pool keys, is new; each such note is marked *since 2.36*.

Every item has an id (`K..`, `H..`), which [Security](Security.md) and some package pages refer to. A "ticket NN" names a ticket of the security effort of 2.0; the tickets themselves are not kept. "Root" means root on the system that holds the item; "the estate" means every system of it.

Where the code leaves something to the owner (a passphrase that may be empty, a key the owner copies by hand), the entry says so. Facts the owner gave on 2026-12-12 and a check of the live ISO of 2026-12-04 are worked in.

## Summary

| Id | Item | Type | Private part lives | Protection | Trusted by | Rotation | A thief can |
| --- | --- | --- | --- | --- | --- | --- | --- |
| K01 | Secure Boot PK | X.509 RSA 2048 | each physical system, `/etc/hyprdebian/secboot/PK.key` | root 0600, rpool encryption, no passphrase | the firmware of that system | none; cert valid 10 years | turn Secure Boot off, replace KEK |
| K02 | Secure Boot KEK | X.509 RSA 2048 | same, `KEK.key` | same | the firmware of that system | none | change db |
| K03 | Secure Boot db | X.509 RSA 2048 | same, `db.key` | same | the firmware of that system | none | sign a bootloader or UKI that system boots |
| K04 | Option ROM hashes in db | SHA-256 in db | (public) | db update signed by KEK | the firmware of that system | new hash after a firmware update of the device | (nothing; integrity item) |
| K05 | Kernel module signing key | X.509, per build | build container, removed after signing | ephemeral | the kernel of that build | every build | (gone after the build) |
| K06 | DKMS MOK | X.509 | `/var/lib/dkms/mok.key` in the live ISO (confirmed) and on systems with zfs-dkms | none in the ISO | nothing (no shim, no MOK list) | none | nothing today |
| K07 | Recovery password hash | yescrypt | `/etc/hyprdebian/hd-base/recovery-password`, and in every initrd/UKI on the ESP | yescrypt; ESP unencrypted | the recovery rows of the boot menu | `hd-harden --recpwd` | crack it offline from the ESP, then open the BusyBox shell |
| K08 | BIOS passwords | password | owner's head | none in the estate | the firmware | by hand | change firmware settings, Secure Boot included |
| K09 | rpool passphrase | ZFS passphrase | owner's head | typed at the console | the pool | `hd-zfs-passphrase` | read the disk of a stolen system |
| K10 | Swap key | dm-crypt random key | RAM | new every boot | swap | every boot | nothing |
| K11 | Backup pool passphrases | ZFS passphrase | owner's head | typed at `hd-backup-load` | each backup drive | none in code | read the backups on that drive |
| K12 | User password | yescrypt in `/etc/shadow` | owner's head | 8 characters minimum | login, sudo, hyprlock; and the rpool passphrase at install | `passwd` (rpool passphrase does not follow) | root on that system; on a stolen disk also K09 |
| K13 | Live ISO password | plain, `live` | public | none | ssh into the live system | none | log in to a running live ISO on the LAN |
| K13a | Live ISO ssh host keys | ssh | RAM of a running live system | made at each boot | nobody can check them | every boot | (nothing to steal; nothing to verify either) |
| K14 | ssh host keys | ssh Ed25519/ECDSA/RSA | each system, `/etc/ssh/ssh_host_*_key` | root 0600, rpool encryption | `known_hosts` of each user, trust on first use; `accept-new` on the build server | none | pose as that system to every ssh client |
| K15 | Owner ssh user key | ssh | the owner's desktops, `~/.ssh` | **no passphrase** | `authorized_keys` on every system, copied by hand; also of `repo`; `allowed_signers` (it is K21) | by hand | log in everywhere; a shell as `repo` and so K18; signed commits the build server builds |
| K16 | `authorized_keys` files | list of ssh public keys | each system, `~/.ssh` of each admin | owned by the user | sshd | by hand | (integrity item: whoever writes it gets in) |
| K17 | Build server ssh key | ssh Ed25519 | build server, `/var/lib/hd-buildserver/.ssh/id_ed25519` | no passphrase, user `hd-buildserver` | `authorized_keys` of `repo` on the repository host, no restrictions | none | a shell as `repo`, and so K18 |
| K18 | Repository key | OpenPGP Ed25519 | repository host, `/etc/hyprdebian/hd-repo/gnupg` | no passphrase, user `repo` | `Signed-By` keyring of every linked system, on every system today fetched over HTTP | none; never expires; a new key means a new repository | sign packages that every linked system installs as root |
| K19 | Dev repository key | OpenPGP Ed25519 | dev repository host, same path | same as K18 | systems linked to the dev repository | same | same, for those systems |
| K20 | Debian archive keys | OpenPGP | Debian | Debian | `debian-archive-keyring` on every system and build image | by Debian | (outside the estate) |
| K21 | Commit signing key | ssh, the same key as K15 | the owner's desktops | no passphrase | `allowed_signers` of the build server | by hand | have the build server build and publish any commit |
| K22 | `allowed_signers` | list of ssh public keys | build server, `/etc/hyprdebian/hd-buildserver/allowed_signers` | root, writable by root alone (checked) | `hd-buildserver` | by hand | (integrity item) |
| K23 | Manager keys | ssh Ed25519 (or `sk-` on a token) | each manager, `~/.ssh/hd-manager` of the owner | passphrase (owner: all have one; the code does not enforce it) | `manager_keys` of every agent and of the dashboard | by hand; removing a key stops its jobs | schedule `upgrade` and `reboot` on any system |
| K24 | `manager_keys` lists | list of ssh public keys | `/etc/hyprdebian/config.json` of every agent and the dashboard | root | `hd-agent`, `hd-dashboard` | by hand, per system | (integrity item) |
| K25 | Agent tokens | bearer token, 256 bits | each managed system, `/etc/hyprdebian/hd-agent/token` | root 0600; sent over plain HTTP | the dashboard, as SHA-256, first report of a host name wins | never; survives a purge | send reports as that system |
| K26 | libvirt secrets | libvirt secret | VM hosts, `/etc/libvirt/secrets` (empty on the owner's desktop) | `encrypt_data = 0`, root, rpool encryption | the VMs that use them | by hand | what the secret unlocks |
| K27 | VM NVRAM and disks | Secure Boot variables, whole disks | VM hosts, zvols and `/var/lib/libvirt/qemu/nvram` | rpool encryption; *since 2.36* that of the rpool or of an encrypted data pool (STOR-1) | the VMs | — | every key that the VM holds |
| K28 | VM backup streams | plaintext ZFS streams | backup folders, owned by the backup user | none of their own; *since 2.36* the encryption of the data pool of the folder, which is not shared (BAK-2) | `hd-restore-vm` (trusts nothing in them) | each backup | every key that the VM holds |
| K29 | Tape backups | plaintext tar | LTO tapes | none; the tape drive has no hardware encryption | — | — | the backed-up files |
| K30 | Wi-Fi PSKs | passphrase | systems with wifi, iwd in `/var/lib/iwd` | root, rpool encryption | the access point | by hand | join the wifi |
| K31 | Test vm password | password | `local-testvm/test.json`, not in git | none | the test vm | by hand | the test vm (dev only) |
| K32 | Pool keys, *since 2.36* | 64 hex characters, ZFS `keyformat=hex` | each system with a data pool, `/etc/hyprdebian/hd-base/pool-keys/<pool>.key` (`/etc/zfs/keys` from 2.36 to 2.39), never in an initrd or on an ESP (STOR-6); the owner's `hd-backup`; on paper next to the paper copy of the vault | `0440 root:sudo`, rpool encryption | the data pool | none | read a drive of that pool |

## Boot and firmware

### K01–K03: Secure Boot keys of each physical system

- **What:** three RSA 2048 keys with self-signed certificates, CN `HyprDebian <hostname> Secure Boot PK|KEK|db`, valid 10 years, one owner GUID in `GUID.txt`. Files: `.key`, `.crt`, `.cer`, `.esl`, `.auth` (`docs/packages/hd-secboot.md`).
- **Made by:** `hd-secboot --generate`, run by the postinst of `hd-base` on its first installation, on the system itself (`packages/hd-base/hd-secboot:282`, `openssl req ... -nodes`). Every system has its own set.
- **Private part:** `/etc/hyprdebian/secboot`, directory 0700, files 0600, root. No passphrase (`-nodes`). Protected at rest by the encryption of rpool only.
- **Trusted by:** the firmware of that system, after `hd-secboot --store` and `--enable` in setup mode. db holds no Microsoft certificate (owner's choice); option ROMs go in by hash (K04).
- **Used by:** `hd-bootloader-update` (`packages/hd-bootloader/update-bootloader.py:593`) signs `BOOTX64.EFI`, `assets.efi` and every UKI with `db.key` on every kernel or bootloader change; `hd-secboot --disable`, `--clear` and `--append-rom-hash` use PK and KEK.
- **Rotation:** none. `--generate` never replaces existing keys; the certificates expire after 10 years, which most firmware ignores.
- **Thief:** with db, a boot image that system accepts; with PK, Secure Boot off without the BIOS password. Whoever is root on the running system has all three, so Secure Boot only protects against offline tampering, not against a compromised running system. Accepted for now (owner, 2026-11-11), "until there is centralised key management".

### K04: option ROM hashes

SHA-256 hashes of option ROM drivers (desk: the GOP of the RX 9070), read from the TPM event log and added to db with `hd-secboot --append-rom-hash`, in an update signed by KEK. Not secret; listed because it is part of what the firmware trusts.

### K05: kernel module signing key

`packages/hd-kernel/build-kernel.sh:666–691,814–824`: every kernel build makes `certs/signing_key.pem`, signs every module and `zfs.ko` with it, and removes it. The kernel trusts no Debian keys. A key that exists only during one build in one container; nothing to steal afterwards, unless the build container or the build server is compromised during the build (then see K17/K18 anyway).

### K06: DKMS MOK

The live ISO builds `zfs-dkms` in its chroot (`livecd/config/hooks/live/0100-zfs-dkms.hook.chroot`); the dkms of Debian makes `/var/lib/dkms/mok.key` for that and signs the module with it, so the private key ships in every ISO. Confirmed in `livecd/out/hyprdebian-live-amd64.iso` of 2026-12-04: `var/lib/dkms/mok.key` and `mok.pub` are in `filesystem.squashfs`. Systems with a Debian kernel and zfs-dkms have one of their own (`update-bootloader.py:81` refers to it). Nothing trusts these keys: there is no shim and no MOK list. Inert today; it becomes a problem only if shim or a MOK enrolment is ever added.

### K07: recovery password hash

- **Made by:** `hd-harden --recpwd` (`packages/hd-base/hd-harden:424`), yescrypt via libxcrypt with the default cost, written to `/etc/hyprdebian/hd-base/recovery-password`.
- **Where:** that file (root), and copied by the initramfs hook `packages/hd-base/initramfs/hd-base` into every initrd. Initrds are 0600 in `/boot` (`initramfs/hd-base-umask`), but `mkuki.py` puts each initrd in a UKI on the ESP, which is **not encrypted** and readable by anyone with the disk.
- **Trusted by:** the recovery rows of the boot menu, before the BusyBox shell (3 tries, then reboot).
- **Rotation:** run `--recpwd` again; old UKIs on the ESP keep the old hash until they are rebuilt.
- **Thief:** of the disk: an offline attack on the hash, then the recovery shell. The shell still needs the rpool passphrase to see the data, but it runs before Secure Boot can say anything more about what happens next.

### K08: BIOS passwords

Set by hand, kept in the owner's head; out of scope for central storage (map). Listed because PK alone does not need them: with root and PK, `hd-secboot --disable` turns Secure Boot off without the BIOS password.

## Disks

### K09: rpool passphrase

`packages/hd-installer/scripts/filesystem.sh:109`: `keyformat=passphrase`, `keylocation=prompt`, typed at the console on every boot. The installer sets it to **the password of the user** (K12), minimum 8 characters (`helpers.sh:169`). Changed later with `hd-zfs-passphrase`; a change of the user password does not change it. No copy anywhere, no network unlock (out of scope). Kept as it is by decision of the owner (2026-12-13, ticket 12 of the earlier security effort, wontfix).

### K10: swap key

Random key per boot in `/etc/crypttab` (`filesystem.sh:55`). Nothing to inventory beyond its existence.

### K11: backup pool passphrases

`hd-backup-prep` makes each backup drive an encrypted ZFS pool (`aes-256-gcm`, `keyformat=passphrase`), unlocked by `hd-backup-load`. The passphrase is typed; nothing in the code stores it.

## Accounts and passwords

### K12: user password

Set by the installer with `chpasswd` (`packages/hd-installer/scripts/user.sh:37`); the user is in the sudo group, so the same password gives root. It is typed at sudo, at the hyprlock lock screen, at the console, and (at install) becomes K09. One password therefore opens login, root and the disk, until the owner changes one of them. The installer sets no root password; root stays locked as debootstrap leaves it.

### K13: live ISO password

`livecd/config/includes.chroot/etc/ssh/sshd_config.d/hyprdebian-live.conf`: user `user`, password `live`, `PasswordAuthentication yes`, ssh enabled at boot. Public by design so an install can run over ssh. Anyone on the LAN can log in to a running live system and so watch or alter an installation in progress, including the password typed for K12/K09.

### K13a: live ISO ssh host keys

The squashfs of the ISO of 2026-12-04 has no `/etc/ssh/ssh_host_*` files. live-config's component `/usr/lib/live/config/1160-openssh-server` makes them with `ssh-keygen` at each boot, so two boots of one ISO, and two ISOs, never share host keys. The other side of it: a client cannot know the key of a live system in advance, so an ssh login to it is trust on first use every time, and the password `live` crosses to whoever answers that address.

## ssh

### K14: ssh host keys

Made by the postinst of `openssh-server` in the target during installation, so every installed system has its own. Clients trust them on first use: `known_hosts` of each user; the build server has `StrictHostKeyChecking accept-new` (`packages/hd-buildserver/deb/postinst`). ADR 0005 rests the trust in the repository key (K18) on this: `hd-link-repo` copies the key with scp as `SUDO_USER`, so a host key accepted wrongly on first contact gives a system a repository key of the attacker. No rotation. A thief can pose as that host to any client that knows its key.

### K15: owner ssh user key

Not made by any HyprDebian code: the owner's own key on the desktops. They are the key to:
- every system, through `authorized_keys` (K16): `hd-harden --ssh` turns off password and root logins (`templates/hd-harden-sshd.conf.j2`) and refuses unless an admin has an `authorized_keys`;
- the `repo` user of the repository and dev repository hosts, for `make update-repo` (`update-repo/update-repo.py`), so the owner can upload packages that every system installs;
- the repository host, as the `SUDO_USER` of `hd-link-repo`, for the public repository key;
- the build server, as the key in `allowed_signers` that signs commits (K21 is this key).

The owner's key has **no passphrase** (owner, 2026-12-12). Anyone who can read `~/.ssh` of the owner on a desktop, from a stolen unlocked or running laptop, a backup or tape that holds the home directory (K29), or malware running as the owner, has every one of those powers at once. The manager keys (K23) are separate and do have passphrases.

### K16: `authorized_keys`

Copied by hand to `~/.ssh/authorized_keys` of each admin on each system, and of `repo` on the repository host (`docs/packages/hd-repo.md:45`). The `repo` user owns its own `~/.ssh`, so anyone with a shell as `repo` (K17) can add keys there.

### K17: build server ssh key

- **Made by:** the postinst of `hd-buildserver`, `ssh-keygen -t ed25519 -N ''` as user `hd-buildserver` (`packages/hd-buildserver/deb/postinst:54–61`).
- **Private part:** `/var/lib/hd-buildserver/.ssh/id_ed25519`, 0700 directory, **no passphrase**, so the nightly run needs no one. The user `hd-buildserver` is in the group `docker`, which is root on the build server.
- **Trusted by:** `authorized_keys` of `repo` on the repository host, copied by hand from the postinst output, with no `command=` or other restriction. `repo` has `/bin/bash`.
- **Rotation:** none.
- **Thief:** a shell as `repo`: the repository key (K18) is in `/etc/hyprdebian/hd-repo/gnupg`, owned by `repo`, so the thief can sign anything, and add their own ssh key to `repo`. This makes the build server key as strong as the repository key.

## Packages and the build chain

### K18: repository key

- **What:** OpenPGP Ed25519, signing only, **expiry never** (`packages/hd-repo/deb/postinst:56–59`, `--quick-gen-key ... ed25519 sign never`).
- **Made by:** the postinst of `hd-repo` on the repository host, once; an existing key is kept over upgrades and a purge.
- **Private part:** `GNUPGHOME=/etc/hyprdebian/hd-repo/gnupg`, 0700, user `repo`, **no passphrase**. `hd-repo-update` signs `InRelease` and `Release.gpg` with it, run by `hd-repo-update.timer` every day at 23:00 and by every upload, with `Valid-Until` 7 days ahead.
- **Public part:** exported to `/var/lib/hd-repo/hyprdebian-archive-keyring.pgp` (0644, not served by nginx). `hd-link-repo` copies it with scp to `/usr/share/keyrings/hyprdebian-archive-keyring.pgp`, named in `Signed-By` of `/etc/apt/sources.list.d/hyprdebian.sources` (ADR 0005). The new `hd-link-repo` is on `dev`, not on `main`, and no system has run it yet (owner, 2026-12-12): **every system has a key it downloaded over HTTP** (H9), and keeps it until `hd-link-repo <url>` of 2.0 runs on it.
- **Rotation:** none. A new key means a new repository, and every system linked again by hand (ADR 0005, Consequences). There is no rollover with two keys.
- **Thief:** packages that every linked system installs as root at its next upgrade, also under names of Debian packages (the key signs a whole suite, not only `hd-*`). Delivery needs the HTTP channel to the repository (H4) or control of the repository host. This is the most powerful key in the estate. Reached by: root or `repo` on the repository host, K17, or K15 (the owner's key in `repo`'s `authorized_keys`).

### K19: dev repository key

The same as K18, made by the `hd-repo` on the dev repository host (GLOSSARY, uncommitted). Systems linked to the dev repository trust it alone for HyprDebian packages; it signs whatever the owner uploads by hand from a development machine, with no commit signature check.

### K20: Debian archive keys

`debian-archive-keyring`, on every system and in the build images; also `Signed-By` of the snapshot archive in kernel builds (`build-kernel.sh:452`). Outside the estate; listed as a trust anchor. The base images `debian:<suite>` come from Docker Hub over HTTPS and `rustup` from `sh.rustup.rs` over HTTPS (`buildenv/Dockerfile:73`); both trust the TLS PKI of the internet, not an estate anchor.

### K21–K22: commit signing keys and `allowed_signers`

- **Private part:** the owner's own ssh key, K15, without a passphrase (owner, 2026-12-12); not made by HyprDebian code.
- **Trusted by:** `/etc/hyprdebian/hd-buildserver/allowed_signers` on the build server, written by the owner, which must be a regular file of root writable by root alone (`hd-buildserver:148–175`). `hd-buildserver` builds only a head signed by one of those keys and descending from the last build, verified with `gpg.format=ssh` before checkout.
- **Transport:** the build server clones `https://github.com/erikvanhamme/hyprdebian.git` (`defaults.json`). GitHub is outside the estate; only the signature check stands between it and the build.
- **Rotation:** by hand in the file.
- **Thief:** a signed commit on `main` that the build server builds, signs with K18 via K17, and publishes to the estate.

## Estate management

### K23: manager keys

- **Made by:** `hd-manager key`, `ssh-keygen -t ed25519 -C hd-manager@<host>` at `~/.ssh/hd-manager` by default (`packages/hd-manager/hd-manager:278–300`). `ssh-keygen` asks for a passphrase; an empty one is accepted (the code does not check). The owner's manager keys all have one (owner, 2026-12-12). Security keys (`sk-ssh-ed25519`) are accepted as public keys (`lib/hyprdebian/job.py:43`).
- **Trusted by:** `manager_keys` (K24); signatures in namespace `hd-job`, principal `hd-manager` (ADR 0001).
- **Rotation:** by hand: add the new public key to every `manager_keys`, remove the old one. Removal stops its accepted jobs too (SEC-8 of [Estate management](Estate%20management.md)).
- **Thief:** `upgrade` and `reboot` on any managed system, with a sequence number from their clock; nothing else, as the command set is closed. Needs a way to the dashboard (H2).

### K24: `manager_keys` lists

In `/etc/hyprdebian/config.json` under `hd-agent` and `hd-dashboard`, copied by hand on each system; never learned from the dashboard. Defaults are empty, so a new agent accepts no job until the owner adds the keys.

### K25: agent tokens

- **Made by:** the postinst of `hd-agent`, `secrets.token_hex(32)` (`packages/hd-agent/deb/postinst:68`), when there is none; taken over from hd-report.
- **Where:** `/etc/hyprdebian/hd-agent/token`, 0600 in 0700, root. Kept on a purge (`deb/postrm:4`).
- **Trusted by:** the dashboard, which stores its SHA-256 (`hd-dashboard:226`). The first report of a host name registers its token: trust on first use by host name. An earlier ticket specified `hd-dashboard allow`; ticket 11 superseded it.
- **Sent:** as `Authorization: Bearer` in every report, every 15 minutes, over plain HTTP (H1), also from laptops away from home (absorbed by ticket 11).
- **Rotation:** never; `hd-dashboard forget <host>` lets a new token register.
- **Thief:** reports as that system (hide its state, fake a healthy one) and the jobs of that system in the replies. A new host name can register with any token on first contact. No command can be run with a token.

## VMs and backups

### K26: libvirt secrets

`packages/hd-qemu-kvm/libvirt/secret.conf`: `encrypt_data = 0`, and the drop-in that hands libvirtd an encryption key is masked, so secrets in `/etc/libvirt/secrets` are stored in the clear (root, rpool encryption). No HyprDebian code defines a secret; what is in there depends on the VMs (vTPM state, disk passphrases of guests). On the owner's desktop, the VM host of the test vm, `/etc/libvirt/secrets/` is empty (owner, 2026-12-12). Listed as a place secrets would end up.

### K27–K28: VM disks, NVRAM and backup streams

A VM is a full system with its own K01–K03 (in its NVRAM and zvol), K12, K14, K25 and so on. `hd-backup-vm` writes plain (`zfs send`, not `-w`) zstd streams and the NVRAM to `<dir>/<vm>`, owned by the backup user (`packages/hd-backup/hd-backup-vm:474,489`). The stream is decrypted: whoever reads the backup folder, also over NFS, has every secret of the VM. The backup folder is encrypted only if it lies on an encrypted dataset or backup drive (K11).

*Since 2.36:* the zvols are on the encrypted rpool or on an encrypted data pool, and the backup folder is on an encrypted data pool and not shared ([§21 of Security](Security.md#21-data-pools)).

### K29: tape backups

`hd-backup` writes a tar file of the files of a fileset to LTO tape, with no encryption in software, and the owner's tape drive has no hardware encryption (owner, 2026-12-12). No tape holds backups yet; the plan is to put the VM backups of `hd-backup-vm` (K28) on tape, so a tape will hold whole VMs, `repo` with K18 among them. Whatever goes to tape is readable by whoever holds it; a home directory there carries the owner's K15 (= K21) without a passphrase, and K23 under its passphrase.

## Other

### K30: Wi-Fi PSKs

Wifi uses iwd (`hd-installer/scripts/base.sh:365`); the owner joins networks with iwctl, and iwd keeps the PSKs in `/var/lib/iwd/*.psk`, root. Not managed by HyprDebian code.

### K31: test vm password

`local-testvm/test.json` (ignored by git) holds the password of the test user, `thetestvm`, for the tools of `local-testvm/`. Development only.

### K32: pool keys (since 2.36)

Not in 1.x. Every data pool is encrypted at its root with `keyformat=hex` and `keylocation=file:///etc/hyprdebian/hd-base/pool-keys/<pool>.key`: the key is 64 hex characters on the encrypted rpool, `0440 root:sudo`, which `hd-zfs-load-keys.service` of hd-base loads at boot. The owner's `hd-backup` backs `/etc/hyprdebian/hd-base/pool-keys` up without `sudo`, and each key is printed on a sheet kept next to the paper copy of the vault. A member of the group `sudo` reads them without a password (ACC-10). Whoever can read the rpool can read every data pool of the system; losing the rpool without the backup or the sheet loses the pool. See [§21 of Security](Security.md#21-data-pools).

## Plain HTTP and other unauthenticated channels

| Id | Channel | Where in the code | What crosses it | Protection today |
| --- | --- | --- | --- | --- |
| H1 | agent → dashboard reports and replies | `hd-agent/defaults.json` (`http://dash.example.net/`), `hd-dashboard` listens on `0.0.0.0:80` | K25 tokens, full reports, signed jobs | jobs are signed; tokens and reports are not protected. Laptops send it on any network (ticket 09) |
| H2 | manager → dashboard `POST /jobs` | `hd-manager/defaults.json` | signed jobs | signature |
| H3 | dashboard pages and API | `hd-dashboard` | every report, source addresses | none; unauthenticated, read-only |
| H4 | apt → HyprDebian repository | `hd-repo` nginx `listen 80`; `hd-link-repo` takes `http://repo/` | packages, indices | K18 signature, `Valid-Until` 7 days |
| H5 | apt → Debian mirrors | `hd-installer/templates/etc/apt/sources.list.d/debian.sources.j2` (`http://deb.debian.org`, `http://security.debian.org`) | packages, indices | K20 signatures |
| H6 | installer: debootstrap and the mirror check | `hd-installer/scripts/base.sh:29,56` | the base system | K20 signatures |
| H7 | live ISO download | `docs/Livecd/Overview.md:34` (`wget http://repo/iso/...`) | the ISO and `SHA256SUMS` | **none**; ticket 14 |
| H8 | build images and live-build | `buildenv/Dockerfile` (`debian:<suite>` keeps its `http://deb.debian.org` sources), `livecd/build.sh` (`lb config` without `--mirror-*`, default HTTP) | build dependencies, the packages in the ISO | K20 signatures |
| H9 | repository key download before ADR 0005 | **every system today**: the scp version of `hd-link-repo` is only on `dev` | K18 public | none, until `hd-link-repo <url>` of 2.0 runs once |

Loopback only, allowed: CUPS on `http://localhost:631` (`hd-cups`).

Not HTTP, but also unauthenticated, and relevant to the CA work:
- **NTP:** `systemd-timesyncd` (`base.sh:343`). Job windows (`not_before`, `expires`), `Valid-Until` and any certificate lifetime depend on the clock.
- **DNS:** `systemd-resolved` without DNSSEC settings in the code. The agent and manager reach the dashboard by a public dynamic DNS name, `dash.example.net`; the repository by `repo`.
- **NFS:** `hd-restore-vm` reads backup folders over NFS (`docs/packages/hd-backup.md:165`), with whatever security the export has; no Kerberos in the code.
- **ssh first contact:** K14 trust on first use; `accept-new` on the build server.

## Couplings

Facts from the inventory, not proposals:

1. **K17 → K18 → root on every system.** The build server's key without a passphrase gives an unrestricted shell as `repo`, which owns the repository key without a passphrase. K18 never expires and has no rollover.
2. **K15 is the widest key: no passphrase, and four roles.** Login to every system, a shell as `repo` (so K18), the commit signature the build server trusts (K21), and the scp login that ADR 0005 rests the repository key on. A copy of the owner's `~/.ssh` is the estate.
3. **K12 = K09 = sudo.** The installer makes one password the login, root and disk password.
4. **K07 sits unencrypted on the ESP** inside every UKI; only yescrypt protects it.
5. **K01–K03 on each machine:** root on a system holds its PK, so Secure Boot protects only against offline tampering (accepted until central key management).
6. **Trust on first use in four places:** ssh host keys (K14, and ADR 0005 rests on them), dashboard tokens by host name (K25), `accept-new` on the build server, and every login to a live ISO (K13a).
7. **Hand-copied trust lists:** `authorized_keys` (K16), `manager_keys` (K24), `allowed_signers` (K22), each per system, each with its own rotation by hand.
8. **Backups hold everything in plaintext:** VM streams (K28) and tapes (K29) contain the keys of whole systems.
9. **The ISO ships a private key** (K06), inert today.
10. **The repository key on every system came over HTTP** (H9), as no system runs the scp version of `hd-link-repo` yet.
11. **K23 may have an empty passphrase**; the code does not check. The owner's have one.

## Where the roles run

From the owner, 2026-12-12. The owner spreads the roles over VMs, one role per VM.

| Host | Kind | Role | Keys on it, besides its own K01–K03 (physical only), K12, K14, K25 |
| --- | --- | --- | --- |
| `repo` | VM | `hd-repo`, the repository | K18 |
| `repo-dev` | VM | `hd-repo`, the dev repository | K19 |
| `build` | VM | `hd-buildserver` | K17, K22; root through the group `docker` |
| `dash` | VM | `hd-dashboard` | token hashes of K25, a copy of K24 |
| `desk` | desktop | `hd-manager` (the only manager) | K15 = K21, K23, K24 |
| `desk2`, `laptop` | desktop, laptop | — | K15 = K21 (where the owner has it) |
| `server1`, `server2`, `vmhost` | physical servers | VM hosts; every VM moves to `vmhost`, `server1` and `server2` are to be decommissioned | K26, K27 of their VMs |

Every physical machine has an encrypted rpool (K09); **no VM has one**: a VM disk is a zvol in the rpool of its VM host and is encrypted only by that.

So no machine holds two of the role keys K17, K18 and K23 directly, but two things undo part of that spread:
- **A VM host holds its VMs.** Root on the physical server that runs `repo` has the zvol and so K18, without touching `repo` itself; the same for `build` and K17, and `dash`. A VM host is as strong as the strongest VM on it. Once every VM is on `vmhost`, root on `vmhost` holds K17, K18, K19 and the dashboard, and its rpool passphrase is all that protects them on a stolen disk.
- **The backups of the VMs hold them too.** `hd-backup-vm` writes the VMs as plaintext streams (K28), and those are planned to go to tape (K29). A backup folder or a tape with `repo` on it holds K18. A plain `zfs send` of a zvol is decrypted, so the host's encryption does not follow the VM into its backup. Ticket 16 settled it: tapes are encrypted and the VM streams stay as they are (BAK-1, BAK-2 of [Security](Security.md#16-backups-homes-and-the-dashboard-done-in-1x)).
