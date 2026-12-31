## Introduction
The package `hd-backup` holds the backup tools of HyprDebian:

| Command | What it does |
| --- | --- |
| `hd-backup` | Writes backups of filesets as tarballs to hard drives or LTO tape, and keeps track of what is on which carrier in a SQLite database per user. |
| `blockwrite` | Writes the tape stream of `hd-backup` in fixed blocks of 4 MiB. |
| `hd-backup-prep` | Turns a whole drive into an encrypted ZFS pool, a carrier for `hd-backup`. |
| `hd-backup-load` | Imports, unlocks and mounts such a drive. |
| `hd-backup-unload` | Exports it, so it can be disconnected. |
| `hd-backup-vm` | Backs up a virtual machine of libvirt whose disks are ZFS volumes. |
| `hd-backup-vms` | Backs up every VM in the key `hd-backup` of `/etc/hyprdebian/config.json`. |
| `hd-restore-vm` | Restores a VM from a backup of `hd-backup-vm`. |

Installing the package stores an empty list of VMs in the key `hd-backup` of `/etc/hyprdebian/config.json`, when the key is missing, and installs `hd-backup-vms.timer`, which runs `hd-backup-vms` every night at 3:30. The timer is not enabled: add the VMs first, then enable it:
```
sudo systemctl enable --now hd-backup-vms.timer
```

Each command has a man page: `man hd-backup`, `man blockwrite`, `man hd-backup-prep`, `man hd-backup-load` (also `man hd-backup-unload`), `man hd-backup-vm`, `man hd-backup-vms` and `man hd-restore-vm`.

## Building the package
The package is built from `packages/hd-backup` in this repository:
```
cd packages/hd-backup
make deb
```

This builds `build/hd-backup_<version>_amd64.deb`, with the version from `version.json`. Raise the version there for every package that is handed out. The package is for amd64, as it holds `blockwrite`, compiled from `blockwrite.c` with `gcc` and the hardening flags of `dpkg-buildflags` in a container of `hd-build:trixie`, the build image of trixie from `buildenv/Dockerfile`, which `make deb` builds first; building it needs `docker` and a user that may run it. It is compiled on trixie as the package goes to trixie and unstable, and a binary compiled on unstable can need a newer glibc than trixie has. It depends on the `libc6` that `dpkg-shlibdeps` finds for `blockwrite` in the container, `python3`, `python3-colorama`, `python3-tabulate`, `systemd`, `hd-base`, `zfsutils-linux`, `zstd`, `libvirt-clients` and `udev`, and recommends `age`, `mbuffer` and `mt-st`, which `hd-backup` needs for tape; `write-tape` fails before it moves the tape when one of them is missing. Install it with:
```
sudo apt install ./build/hd-backup_<version>_amd64.deb
```

The files involved are:
```
packages/hd-backup/Makefile
packages/hd-backup/version.json
packages/hd-backup/hd-backup
packages/hd-backup/blockwrite.c
packages/hd-backup/hd-backup-prep
packages/hd-backup/hd-backup-load
packages/hd-backup/hd-backup-unload
packages/hd-backup/hd-backup-vm
packages/hd-backup/hd-backup-vms
packages/hd-backup/hd-restore-vm
packages/hd-backup/hd-backup-vms.service
packages/hd-backup/hd-backup-vms.timer
packages/hd-backup/deb/control
packages/hd-backup/deb/postinst
packages/hd-backup/deb/prerm
packages/hd-backup/deb/postrm
packages/hd-backup/man/hd-backup.1
packages/hd-backup/man/blockwrite.1
packages/hd-backup/man/hd-backup-prep.8
packages/hd-backup/man/hd-backup-load.8
packages/hd-backup/man/hd-backup-unload.8
packages/hd-backup/man/hd-backup-vm.8
packages/hd-backup/man/hd-backup-vms.8
packages/hd-backup/man/hd-restore-vm.8
packages/hd-backup/tests/helpers.py
packages/hd-backup/tests/test_units.py
packages/hd-backup/tests/test_scan.py
packages/hd-backup/tests/test_write.py
packages/hd-backup/tests/test_write_tar.py
packages/hd-backup/tests/test_accounting.py
packages/hd-backup/tests/test_commands.py
packages/hd-backup/tests/test_backup_restore.py
packages/hd-backup/tests/test_vm.py
packages/hd-backup/tests/test_blockwrite.py
packages/hd-backup/tests/test_drive.py
packages/hd-backup/tests/test_work_lock.py
packages/hd-backup/tests/fake-command
packages/hd-backup/tests/fake-age
packages/hd-backup/tests/run-tool
```

## hd-backup
```
hd-backup command <args...>
```

`hd-backup` backs up filesets, named sets of paths with exclusions, to carriers: mounted hard drives (`write`) or tapes (`write-tape`). The first write of a backup is a full backup, every following write only holds what is not on the backup yet. Its database is `~/.local/share/hyprdebian/hd-backup.db`, one per user; with `sudo`, it is the one of root. The commands are in `man hd-backup`.

Every size is shown in bytes, from 1024 bytes on followed by the size in the largest binary unit it reaches, from KiB to EiB, rounded up, so a carrier it seems to fit on has room for it: `432237691780 bytes (403 GiB)` in a sentence, `432237691780 (403 GiB)` in the columns of `list-tarballs`, and `1023 bytes` below 1024 bytes. Rounding up to 1024 of a unit gives 1 of the next one: 1048575 bytes is `1 MiB`.

The database has version 9, which records whether a tarball is encrypted. A database of version 8 is migrated the first time this `hd-backup` opens it; its tarballs are marked as not encrypted.

### Encryption on tape
`write-tape` always encrypts the tarball with a passphrase; there is no option to write a plain one. `write` to a hard drive does not, as the drive is an encrypted ZFS pool of `hd-backup-prep`. The pipeline is:
```
tar | age -p | mbuffer | blockwrite
```

The format is that of `age` with a passphrase, [age-encryption.org/v1](https://age-encryption.org/v1): the file key is wrapped with a key that scrypt makes from the passphrase, and the tarball is encrypted with ChaCha20-Poly1305 in chunks of 64 KiB, each with a tag of 16 bytes. A tape that was damaged or changed gives an error, not wrong data. `age` asks the passphrase on the terminal, twice, at every `write-tape`, also when a backup continues on the next tape; an empty passphrase makes `age` make one up and show it. `hd-backup` stores nothing about the passphrase: without it, the tape cannot be read. The database records which tarballs are encrypted, and `manifest`, `list-tarballs` and `summary` show it.

`blockwrite` fills up the last block with zeros, and `age -d` refuses data after the end of the stream; when the last chunk is short, it even loses that chunk. So `hd-backup` sits between `tar` and `age`, and between `age` and `mbuffer`: it reads the size of the header from the stream, and after the end of the tarball it adds the zeros that make the stream end exactly at the end of a block of 4 MiB. `tar` ignores zeros after the end of the archive. A stream that does not end at the end of a block fails the write.

When a tape runs full, `blockwrite` reports the bytes of the stream that are on it. Of those, `age -d` gives back only the chunks that are complete, so only the files and symlinks that end within them count as written; the rest goes on the next tape. `age`, and through it `tar`, are stopped, so the write does not read the rest of the fileset.

### Restoring from tape
Tarball `N` of a tape, as `manifest` numbers them from 0, is file `N` on the tape. Read it in blocks of 4 MiB, decrypt it with the passphrase, which `age` asks on the terminal, and unpack it:
```
mt-st -f /dev/nst0 rewind
mt-st -f /dev/nst0 setblk 4194304
mt-st -f /dev/nst0 fsf <N>
dd if=/dev/nst0 bs=4M | age -d | tar -xf - -C <dir>
```

The paths in the tarball are relative to `/`. Unpack the tarballs of a backup in the order they were written, then run the delete list of the last one, a Python script in `<dir>/tmp/`.

The last tarball of a tape that ran full was cut off: `age -d` gives back every chunk that is complete, then fails with `failed to decrypt and authenticate payload chunk`, and `tar` reports an unexpected end of file. Every file and symlink the database records on that tape is in what came before.

### blockwrite
```
blockwrite <device>
```

`hd-backup write-tape` writes its tarballs through `age`, `mbuffer` and `blockwrite`. `blockwrite` reads a stream from its standard input and writes it to the device in blocks of exactly 4 MiB, one `write` per block, so every block is one record on the tape. The last block is filled up with zeros. A short write is an error and is never continued. At the end, also on an error, it prints `Total bytes written: <N>` on standard error, the bytes written in full blocks, from which `hd-backup` knows how much of a tarball is on a tape that ran full.

## Work lock
`hd-backup write`, `hd-backup write-tape`, `hd-backup-vm`, `hd-backup-vms` and `hd-restore-vm` hold the [work lock](hd-base.md#work-lock) of `hd-base` while they run, so a reboot job waits for them. When a reboot job has the lock, they stop with the error that the system is about to reboot, and change nothing. The other commands of `hd-backup`, also those that scan a fileset, do not hold it.

## Backup drives
A hard drive for `hd-backup` is a ZFS pool of its own, made with `hd-backup-prep`, which wipes the whole drive:
```
sudo hd-backup-prep /dev/disk/by-id/<drive> <pool>
```

It shows the drive, its size and the pool, and asks before it changes anything. The sizes are in bytes, followed by the size in the largest binary unit they reach, rounded up:
```
Size:        4000787030016 bytes (4 TiB)
Reservation: 400078703001 bytes (373 GiB), 10% of the drive
```
 It removes the ZFS labels, the signatures and the partition table, zeroes the first 100 MiB, and creates the pool with native encryption (`aes-256-gcm`, with a passphrase that `zpool` asks for), `zstd` compression and a record size of 4 MiB, mounted at `/mnt/<pool>`, and with `cachefile=none`, so it is not in `/etc/zfs/zpool.cache`. The dataset `<pool>/reserved` reserves a tenth of the drive, to keep part of it free. The mountpoint is given to the user who ran `sudo`, or to `--owner <user>`, so that user can write the backups. Use the name of the pool as the label of the carrier.

After that, the drive is connected and disconnected with:
```
sudo hd-backup-load <pool>
sudo hd-backup-unload <pool>
```

`hd-backup-load` imports the pool with `-f`, so a drive that was pulled without unloading it can be loaded again, asks the passphrase and mounts it. It runs only the steps that are still needed, and prints `Nothing to do.` when none is; a wrong passphrase stops it before the mount. `hd-backup-unload` exports the pool, which unmounts it and forgets its key.

Backup drives are not imported at boot: their passphrase has to be given anyway. `hd-backup-load` imports with `cachefile=none`, and sets it on a pool that is already imported, so a pool still in `zpool.cache` leaves it at its next load. A drive that was left connected over a reboot stays unimported until `hd-backup-load`.

## Backing up VMs
```
sudo hd-backup-vm <vm> <dir> <owner>
```

`hd-backup-vm` backs up the VM `<vm>` to `<dir>/<vm>`. All disks of the VM must be ZFS volumes (`/dev/zvol/...`); a VM with other disks is refused. CD-ROM and floppy drives are left out. A run:
1. Dumps the XML of the VM, and copies its NVRAM when it boots with UEFI.
2. Freezes the filesystems of a running guest with the QEMU guest agent. Without the agent, it warns and takes a crash-consistent snapshot. A VM that is shut off is not frozen: its disks are consistent as they are. A VM in another state, like paused, is not frozen either; it warns and takes a crash-consistent snapshot.
3. Takes the snapshot `backup-<YYYYMMDD_HHMMSS>` of every disk, atomically per pool, and thaws a frozen guest right away.
4. Writes a ZFS stream of every disk through `zstd`: a full stream for a disk without earlier streams, like the first run or a disk added to the VM, otherwise an incremental one from the snapshot of the last backup.
5. Puts the streams, the XML and the NVRAM in place, records the next sequence number and the new snapshot in `<vm>.sequence`, and destroys the older `backup-` snapshots of the disks.

The streams and the sequence file are on disk before the old snapshots are destroyed. When a run does not finish, also on a signal, the guest is thawed and the snapshots and files of the run are removed again, so the next run continues from the last backup that did finish. Only one backup of a VM runs at a time, with the lock `/run/hd-backup-vm/<vm>.lock` in a folder only root can write; a second one is refused. When the snapshot of the last backup is gone, the backup cannot be continued: move the folder away, and the next run starts with full streams again.

`<dir>` must exist, so a backup never lands on the root filesystem when the pool of the backups is not mounted; only `<vm>` in it is created, with mode 0755. Neither `<dir>`, nor a folder on the way to it, nor `<dir>/<vm>` may be a symlink: configure the real path. `<owner>` is the backup user, who gets the files of the backup. An existing `<dir>/<vm>` must belong to the backup user or to root; a folder of another user is refused.

The streams hold the disks of the VM, keys among them, so `<dir>` must be on a ZFS dataset that is encrypted and not shared over the network (BAK-2 of [Security](../Requirements/Security.md)). Before it dumps the XML or takes a snapshot, `hd-backup-vm` reads `encryption`, `sharenfs` and `sharesmb` of the dataset that holds `<dir>`, through the open folder, and refuses with a message that names the dataset when its `encryption` is `off`, or its `sharenfs` or `sharesmb` is not `off`, set or inherited. A `<dir>` that is not on ZFS is refused too. When `<dir>/<vm>` is a dataset of its own, it is checked the same way. `hd-backup-vms` then fails, and so does its service.

The backup user can change everything in `<dir>/<vm>`, also while a run works there, and `hd-backup-vm` runs as root, so it opens the folder once and does everything in it through that open folder, never following a symlink:
- Every file of the run, the streams, the XML, the NVRAM and the sequence file, is written to a new temporary file, given to the backup user with mode 0644 through the file it was written with, and renamed into place at the end, the sequence file last. A symlink at one of those names fails the backup; a regular file there, like a stream of a run that was killed, is replaced.
- The folder and the files of the run are given to the backup user; nothing else is changed. When the `owner` of a VM changes, the files of earlier runs keep their owner.
- A run that does not finish removes only the names it created.
- A sequence file that cannot be read, or whose snapshot is not a `backup-YYYYMMDD_HHMMSS`, fails the backup with a message.

The backup folder holds:

| File | |
| --- | --- |
| `<vm>.xml` | The XML of the VM at the last finished backup. |
| `<vm>_VARS.fd` | Its NVRAM, for a VM that boots with UEFI. |
| `<dataset>.<NNNN>.zst` | The streams of a disk, with the slashes of the dataset replaced by underscores, numbered from `0000`. |
| `<vm>.sequence` | The next sequence number and the snapshot of the last backup. |

### Every night
`hd-backup-vms` runs `hd-backup-vm` for every VM in the key `hd-backup` of `/etc/hyprdebian/config.json`, a JSON array with an object per VM:

| Key | |
| --- | --- |
| `vm` | The name of the VM in libvirt. |
| `dir` | The folder that holds the backup folder of the VM; the backup goes to `<dir>/<vm>`. |
| `owner` | The backup user, who gets the files of the backup. |

```
sudo hd-config-update hd-backup '[{"vm": "git", "dir": "/dpool/backups/vm", "owner": "erik"}]'
```

A VM whose backup fails does not stop the backups of the others. `hd-backup-vms` fails at the end when a backup failed or an entry is invalid, so `hd-backup-vms.service` shows up as failed, for example on the dashboard of `hd-dashboard`. The output is in the journal:
```
journalctl -u hd-backup-vms.service
```

`hd-backup-vms.timer` runs the service every night at 3:30; a run that was missed while the system was off runs at the next boot. The package never enables the timer itself; once the admin enables it, it keeps that state over upgrades.

## Restoring a VM
```
sudo hd-restore-vm <backup_dir> [<new_name>]
```

`hd-restore-vm` restores the VM from its backup folder `<dir>/<vm>`; the name of the folder is the name of the VM in the backup. The backup user, or malware that runs as that user, can change everything in the folder, and it may come from another system, for example over NFS to migrate a VM. So `hd-restore-vm`, which runs as root, trusts nothing in it and never looks at who owns it; it checks the content instead ([ADR 0004](../adr/0004-restore-trusts-no-backup-content.md)). Everything below is checked before anything is changed; a check that fails stops the restore with a message that names what failed, and leaves the system as it was:
- **The folder.** As with `hd-backup-vm`, neither the folder nor one on the way to it may be a symlink, and the XML, the NVRAM, the sequence file and the streams are opened through the open folder; a symlink at their names is an error.
- **The streams.** `<vm>.sequence` must exist and be valid. Only the streams below its number, those of backups that finished, are received; other stream files are skipped with a message, as are the streams of disks that are not in the XML. The streams of each disk must have no gap, up to the one of the last backup.
- **The name.** The `<name>` of the XML must be the name of the folder.
- **The XML allowlist.** The XML is refused, naming the element, unless the root is `<domain type="kvm">` without namespaces outside `<metadata>` (no `qemu:commandline`); `<os>` has no `<kernel>`, `<initrd>`, `<dtb>`, `<acpi>` or `<shim>`, and its loader and NVRAM template are in `/usr/share/OVMF/`; `<emulator>` is absent or `/usr/bin/qemu-system-x86_64`; the disks are ZFS volumes (`type="block"`, `/dev/zvol/...`) and CD-ROM and floppy drives, whose media is ejected with a message; interfaces are `network` or `bridge`, without `<script>`; serial, parallel, console and channel devices are `pty`, `unix` without a path, `spicevmc` or `qemu-vdagent`; graphics are `vnc` or `spice`, input a mouse, tablet or keyboard, audio `none` or `spice`, the random number generator `/dev/random`, `/dev/urandom` or `builtin`, and a TPM is emulated; the other devices are controllers, video, sound, watchdog, memory balloon, hubs, panic, IOMMU, vsock and USB redirection filters, so no `<filesystem>`, `<smartcard>` or `<shmem>`; and there is no `<seclabel>` and no other path in an attribute or text. The other elements of `<domain>`, like the CPU, memory, features, clock and `<metadata>`, stay. `man hd-restore-vm` has the full list. There is no option to define the XML as it is.
- **Passthrough devices.** `<hostdev>` and `<redirdev>` are removed with a message, as a passthrough device of another system means nothing after a migration; add it again with `virsh edit`.
- **Nothing is overwritten.** It asks, for each disk, the ZFS dataset to restore into; the default is the dataset of the original VM. No such dataset may exist, no VM of the target name, or with the UUID of the backup, may be defined, and its NVRAM file may not exist. To restore in place, remove the VM first with `virsh undefine --nvram <vm>` and `zfs destroy -r <dataset>`.

It also asks whether the network interfaces get new MAC addresses, so a copy does not clash with the original on the network; the default keeps them.

The first stream of each disk is received with `zfs receive -u`, without `-F`, the others with `zfs receive -u -F`. After the first stream of a disk, the dataset must be a volume; anything else, like a filesystem with a `mountpoint`, is destroyed again without ever being mounted, and the restore stops before the next disk.

The NVRAM goes to `/var/lib/libvirt/qemu/nvram/<name>_VARS.fd`, with the name of the restored VM, whatever path the XML of the backup holds, as a new file with mode 0600. The VM is then defined in libvirt with the checked XML, with the disks pointing at the datasets they were restored into. With `<new_name>`, the VM gets that name and a new UUID. The VM is not started.

## Removing the package
Removing the package stops the timer and keeps the list of VMs and the backups. Purging it also removes the key `hd-backup` of `/etc/hyprdebian/config.json`. The backups and the snapshot of the last backup of each disk stay.

## Tests
The tests are in `packages/hd-backup/tests`. The tests of `hd-backup` cover how a size is shown, the scan, the write, the estimate of the tarball sizes when a carrier runs full, the sizes of the age stream on tape and every command, on a database in memory or a temporary one, and write and restore backups end to end with `tar`, with stubs in place of the tape drive. `age` is replaced by `tests/fake-age`, which writes the layout of an age stream without encryption, and fails with `-d` where `age` does: on a chunk that was cut off and on data after the stream. One test writes and restores a tape with the real `age`, in a pseudo terminal that types the passphrase; it is skipped when `age` is not installed. In the tests of the drive tools, the commands they run are replaced by mocks; in the tests of the VM tools, `virsh`, `zfs` and `zstd` are replaced by `tests/fake-command`, which logs its calls and keeps the snapshots, the datasets, the mounted datasets with their properties and the defined VMs in a temporary folder, so they run as a normal user, without libvirt or ZFS. The tests of `blockwrite` build it first, in the container of `make deb`, and run it on this computer, writing to a temporary file and to `/dev/null`, a character device like the device of a tape drive:
```
cd packages/hd-backup
make test
```

`make test` in the root of this repository runs them with the tests of the other packages.

## Files
| Path | Purpose |
| --- | --- |
| `/usr/bin/hd-backup` | Backs up filesets to hard drives and tape. |
| `/usr/bin/blockwrite` | Writes the tape stream in blocks of 4 MiB. |
| `/usr/sbin/hd-backup-prep` | Turns a drive into a backup carrier. |
| `/usr/sbin/hd-backup-load`, `/usr/sbin/hd-backup-unload` | Connect and disconnect a backup drive. |
| `/usr/sbin/hd-backup-vm` | Backs up a VM. |
| `/usr/sbin/hd-backup-vms` | Backs up the VMs in the configuration. |
| `/usr/sbin/hd-restore-vm` | Restores a VM. |
| `/usr/lib/hd-backup/hd_backup_size.py` | How `hd-backup`, `hd-backup-prep` and `hd-restore-vm` show a size. |
| `/usr/lib/systemd/system/hd-backup-vms.service` | Runs `hd-backup-vms` as root. |
| `/usr/lib/systemd/system/hd-backup-vms.timer` | Runs the service every night at 3:30; not enabled by the package. |
| `/etc/hyprdebian/config.json` | The VMs to back up, in the key `hd-backup`. |
| `~/.local/share/hyprdebian/hd-backup.db` | The database of `hd-backup`, one per user. |
| `/run/lock/hd-backup-vm-<vm>.lock` | The lock of a running backup of a VM. |
| `/run/hd-work.lock` | The [work lock](hd-base.md#work-lock). |
