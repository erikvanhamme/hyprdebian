Empties a data pool that is not encrypted, creates it again encrypted at its root with [Create a data pool](Create%20a%20data%20pool.md), and fills it again from a copy, with every dataset, its snapshots, such as the `backup-*` chains of `hd-backup-vm`, and its local properties. A pool is not encrypted dataset by dataset ([ADR 0015](../../adr/0015-data-pools-encrypted-at-the-root.md)).

The copy is a stream file per top-level dataset, not a received copy: a copy received on an encrypted pool cannot be sent back with its properties unless it is sent raw, and a raw stream keeps the encryption of the copy.

## Needs
- Full backups of what is on the pool, see [Encrypt a data pool](../Encrypt%20a%20data%20pool.md).
- The pool key `/etc/hyprdebian/hd-base/pool-keys/<pool>.key`, from [Make a pool key](Make%20a%20pool%20key.md), printed and backed up.
- A folder `<temp>` on another encrypted pool, the rpool or a data pool, with more room free than the `logicalused` of the pool: `zfs list -o name,logicalused,avail` shows both.
- A time when everything that uses the pool may stop, and the system may reboot.

## Steps
1. Write down the top-level datasets, what uses the pool, its disks and its layout. The root dataset holds no files of its own: its `usedbydataset` is a few hundred KiB at most, as the data is in the datasets below it.
   ```
   zfs list -d 1 -o name,used,usedbydataset,mountpoint,sharenfs <pool>
   zfs list -H -r -t all -o name <pool> | wc -l
   zfs list -H -r -o name <pool> | wc -l
   zpool status <pool>
   virsh list --all
   systemctl list-timers
   ```
   For each VM, `virsh domblklist <vm>` shows whether a disk of it is in `/dev/zvol/<pool>`.
2. Stop what uses the pool: shut down each VM with a disk on it, stop the timers that use it, and stop the NFS shares of the datasets with a `sharenfs`:
   ```
   virsh shutdown <vm>
   sudo systemctl stop hd-backup-vms.timer
   sudo zfs unshare <pool>/<dataset>
   ```
   `virsh list --all` shows the VMs `shut off`.
3. Snapshot the pool, and write a stream of each top-level dataset of step 1, with its snapshots and properties, to a file in `<temp>` that only root can read:
   ```
   sudo zfs snapshot -r <pool>@recreate
   sudo sh -c 'umask 0077; zfs send -R <pool>/<dataset>@recreate > <temp>/<dataset>.zfs'
   ```
4. Check each file: `zstream dump` reads it to the end and checks its checksums, and ends with the total stream length without an error:
   ```
   sudo sh -c 'zstream dump <temp>/<dataset>.zfs | tail -3'
   ```
5. Destroy the pool:
   ```
   sudo zpool destroy <pool>
   ```
6. Create the pool again, with the same name, disks and layout: steps 1 to 3 of [Create a data pool](Create%20a%20data%20pool.md). Its reboot comes in step 10.
7. Receive each top-level dataset back from its file. `-x encryption` lets it inherit the encryption of the pool; the snapshots keep their GUIDs, so the backup chains go on:
   ```
   sudo sh -c 'zfs recv -u -x encryption <pool>/<dataset> < <temp>/<dataset>.zfs'
   ```
8. Check that every dataset has the pool as its encryption root, that the count is that of the first `wc -l` of step 1 plus the second one less one, for the `@recreate` of every dataset below the root, and that the properties came back:
   ```
   zfs list -H -r -o encryptionroot <pool> | sort | uniq -c
   zfs list -H -r -t all -o name <pool> | wc -l
   zfs get -r -s local,received mountpoint,sharenfs <pool>
   ```
9. Mount and share the datasets, and start what was stopped:
   ```
   sudo zfs mount -a
   sudo zfs share -a
   virsh start <vm>
   sudo systemctl start hd-backup-vms.timer
   ```
10. Reboot and check, as in steps 4 and 5 of [Create a data pool](Create%20a%20data%20pool.md); the VMs with autostart start again.
11. Trim the SSDs of the pool. Creating the pool again does not erase the plaintext blocks of the old one; the received data overwrites some of them, and the trim discards every block the new pool does not use, the rest of them. It runs in the background while the pool is in use, `zpool status -t` shows how far it is, and it can be stopped at any moment: `sudo zpool trim -s <pool>` suspends it, and `sudo zpool trim <pool>` again goes on where it stopped. A pool of hard disks has no trim; such a disk is wiped before it leaves the house instead.
    ```
    sudo zpool trim <pool>
    zpool status -t <pool>
    ```
12. Once a backup of each kind ran on the new pool, such as the next nightly `hd-backup-vms`, which continues the chains from their last snapshots, remove the snapshots `@recreate` and the stream files:
    ```
    sudo zfs destroy -r <pool>@recreate
    sudo rm <temp>/<dataset>.zfs
    ```

## Done when
`uniq -c` names only `<pool>`, the count matches, the VMs and services run after the reboot, `zpool status -t` shows each SSD of the pool `100% trimmed`, a backup continued its chain, and the stream files in `<temp>` are gone.

See [Pool keys](../../packages/hd-base.md#pool-keys), [Backing up VMs](../../packages/hd-backup.md#backing-up-vms), `man zfs-recv` and `man zpool-trim`.
