# Data pools are encrypted at the pool root, with a key on the rpool

Every data pool of a physical system, a ZFS pool besides its rpool and bpool that stays attached, is encrypted, and its root dataset is the encryption root: the pool is created with `encryption=aes-256-gcm`, `keyformat=hex` and `keylocation=file:///etc/hyprdebian/hd-base/pool-keys/<pool>.key`, and every dataset in it inherits that. The pool key is 64 hex characters in a file on the encrypted rpool, `0440 root:sudo`. A unit of hd-base loads the pool keys at boot, after the pools are imported and before they are mounted, so only the rpool passphrase is typed. The key is printed on paper and is in the owner's `hd-backup`. An existing pool that is not encrypted is not encrypted dataset by dataset: it is emptied, created again encrypted, and filled again.

On 2026-12-26 the VM disks on `metabunker`, the issuer's keys among them, and the VM backup streams turned out to be on the plaintext pools `fpool` and `dpool`, while the requirements took them to be on the encrypted rpool (ticket 16 of post-2.0-fixes). A drive of those pools that is taken out, or fails and leaves the house, holds them in plaintext.

## Considered Options

- **An encrypted dataset per top-level dataset of an existing plaintext pool.** Rejected: it migrates one dataset at a time without moving the whole pool, but the pool root stays plaintext, a new dataset made outside the encrypted ones is plaintext without a warning, and the rule becomes "every dataset with data" instead of "every data pool". The owner accepts the cost of offloading and creating the pools again.
- **A passphrase per data pool, typed at boot.** Rejected: the VM host and its VMs must start without anyone at the console.
- **The rpool passphrase, reused for the data pools by a script.** Rejected: ZFS has no way to share one prompt, and the passphrase of the rpool can be changed with `hd-zfs-passphrase` without the data pools.
- **Encryption inside the VMs.** Rejected: every VM would wait for a passphrase at each boot.
- **A raw key.** Rejected: 32 bytes cannot be printed or typed; 64 hex characters can.
- **Keys readable by root only.** Rejected: the owner's `hd-backup` must back them up without `sudo`.

## Consequences

- Whoever can read the rpool can read every data pool of the system. The rpool of `metabunker` is a mirror.
- A process of a member of the group `sudo` reads the pool keys without a password, as group permissions need no `sudo`. A pool key is useful only together with a drive of its pool; this is an accepted risk.
- Losing the rpool without the backup or the paper copy of a pool key loses that pool.
- Debian masks `zfs-load-key.service` and `zfs-mount.service` mounts without loading keys, so hd-base carries the unit that loads them; libvirt waits for it, as the zvols of the VMs only appear once the key is loaded.
- Creating a pool again does not erase the plaintext blocks of the old one: once the pool is filled again, `zpool trim` discards every block of its SSDs that it does not use, and a disk that once held plaintext is wiped before it leaves the house. Until 2026-12-31 the SSDs were discarded with `blkdiscard` before the pool was created again; on `metabunker` that took about 40 minutes per SSD of 3.84 TB while the VMs were down, and could not be stopped: a signal waits until the discard of the whole disk ends. The trim runs with the VMs up and can be suspended at any moment (STOR-5).
- From 2.36 to 2.39 the pool keys were in `/etc/zfs/keys`. They left `/etc/zfs` in 2.40 (ticket 23 of post-2.0-fixes, commit [be198e7](https://github.com/erikvanhamme/hyprdebian/commit/be198e731d76bbcf70ff278cc390aa6383f029ba)), as the `zdev` hook of Debian's `zfs-initramfs` copies all of `/etc/zfs` into every initrd, which goes into the UKIs on the ESPs, which are not encrypted. `hd-bootloader-update` refuses an initrd that holds a file named by the keylocation of an encryption root, and writes no UKI from it (STOR-6). No host of the estate had a pool key then, so none was exposed.
