Backs up `/etc/hyprdebian/hd-base/pool-keys`, the pool keys of the data pools of a system, with the owner's `hd-backup`, without sudo, to a carrier: a backup drive or a tape. The owner is in the group `sudo`, which reads the keys. Run it again after every new pool key.

## Needs
- The pool keys, from [Make a pool key](Make%20a%20pool%20key.md).
- `hd-backup` on the system, and a carrier: a backup drive made with `hd-backup-prep`, named `<label>` like its pool, or a tape in the drive `/dev/nst0`. See [hd-backup](../../packages/hd-backup.md#hd-backup).

## Steps
1. The first time only, as the owner on the system, add the fileset, the backup and the carrier:
   ```
   hd-backup add-fileset pool-keys /etc/hyprdebian/hd-base/pool-keys
   hd-backup add-backup pool-keys pool-keys
   hd-backup add-carrier pool-keys <label>
   ```
   A fileset `pool-keys` added before 2.40 names `/etc/zfs/keys`, where the keys were then; add the folder of now to it:
   ```
   hd-backup add-paths pool-keys /etc/hyprdebian/hd-base/pool-keys
   ```
2. Scan the keys:
   ```
   hd-backup update-filesets pool-keys
   ```
3. Write them, to a backup drive:
   ```
   sudo hd-backup-load <label>
   hd-backup write pool-keys /mnt/<label>
   sudo hd-backup-unload <label>
   ```
   or to a tape, which asks for the passphrase of the tape twice:
   ```
   hd-backup write-tape pool-keys /dev/nst0
   ```
4. Check what is on the carrier:
   ```
   hd-backup manifest <label>
   ```

## Done when
The manifest lists `/etc/hyprdebian/hd-base/pool-keys/<pool>.key` of every data pool of the system, and the carrier is back in its place.

See [Pool keys](../../packages/hd-base.md#pool-keys) and `man hd-backup`.
