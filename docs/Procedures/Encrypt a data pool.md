Encrypts a data pool that is not encrypted, such as the pool with the disks of the VMs of a VM host, at its root, with a pool key on the rpool ([ADR 0015](../adr/0015-data-pools-encrypted-at-the-root.md)). The pool is emptied, created again encrypted and filled again; for a new pool, see [Data pools](Procedures%20and%20tasks.md#data-pools).

Have at hand: a carrier with room for a full backup of the pool, a carrier for the pool keys, a printer, and a folder on another encrypted pool with room for a copy of the pool.

1. Back up every VM with a disk on the pool with `hd-backup-vm`, to a folder on another pool or drive, so a finished backup restores each: [Backing up VMs](../packages/hd-backup.md#backing-up-vms).
2. Back up the files on the pool in a full backup of `hd-backup`, on carriers of their own: [hd-backup](../packages/hd-backup.md#hd-backup).
3. Make the pool key: [Make a pool key](Tasks/Make%20a%20pool%20key.md).
4. Print it: [Print the pool key](Tasks/Print%20the%20pool%20key.md).
5. Back it up: [Back up the pool keys](Tasks/Back%20up%20the%20pool%20keys.md).
6. Empty the pool, create it again encrypted and fill it again: [Recreate a pool encrypted](Tasks/Recreate%20a%20pool%20encrypted.md).
