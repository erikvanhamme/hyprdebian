Creates a data pool: a ZFS pool besides the rpool and the bpool that stays attached, encrypted at its root with its pool key, mounted at `/<pool>` and imported at every boot from `zpool.cache`, where `hd-zfs-load-keys` loads its key before the mounts. Its other settings are those of the rpool.

## Needs
- The pool key `/etc/hyprdebian/hd-base/pool-keys/<pool>.key`, from [Make a pool key](Make%20a%20pool%20key.md), printed and backed up.
- The disks of the pool, empty, by their names in `/dev/disk/by-id`, and its layout, such as `mirror` for two disks. An SSD that held data before is trimmed once the pool is created and filled, with `zpool trim <pool>`, see step 11 of [Recreate a pool encrypted](Recreate%20a%20pool%20encrypted.md).
- A moment when the system may reboot, for the check at the end.

## Steps
1. Find the disks:
   ```
   ls -l /dev/disk/by-id/ | grep -v -- -part
   ```
2. Create the pool, here as a mirror of two disks:
   ```
   sudo zpool create \
       -o ashift=12 -o autotrim=on -o cachefile=/etc/zfs/zpool.cache \
       -O encryption=aes-256-gcm -O keyformat=hex \
       -O keylocation=file:///etc/hyprdebian/hd-base/pool-keys/<pool>.key \
       -O acltype=posixacl -O xattr=sa -O dnodesize=auto -O compression=lz4 \
       -O normalization=formD -O relatime=on -O atime=off \
       <pool> mirror /dev/disk/by-id/<disk 1> /dev/disk/by-id/<disk 2>
   ```
3. Check that the pool is its own encryption root, with its key loaded:
   ```
   zfs get -H -o property,value encryptionroot,keylocation,keystatus,mounted <pool>
   zpool get -H -o value cachefile <pool>
   ```
   They give `<pool>`, `file:///etc/hyprdebian/hd-base/pool-keys/<pool>.key`, `available` and `yes`, and `-` for the cache file, which is the default one, `/etc/zfs/zpool.cache`.
4. Reboot the system, and type the passphrase of the rpool at the console:
   ```
   hd-reboot
   ```
5. After the boot, check that the key was loaded before the mounts:
   ```
   systemctl status hd-zfs-load-keys.service
   zfs get -H -o property,value keystatus,mounted <pool>
   systemctl --failed
   ```

## Done when
After the reboot `hd-zfs-load-keys.service` is `active (exited)` and its log has `Loaded the key of <pool>`, the pool is `available` and `yes`, and no unit has failed. Every dataset made in the pool from now on is encrypted with it.

See [Pool keys](../../packages/hd-base.md#pool-keys) and `man 8 hd-zfs-load-keys`.
