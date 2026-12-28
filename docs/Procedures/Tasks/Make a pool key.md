Makes the pool key of a new data pool: 64 hex characters from the random source of the kernel, in `/etc/zfs/keys/<pool>.key` on the encrypted rpool, which only root and the group `sudo` can read. `hd-zfs-load-keys` of hd-base loads it at every boot, so the pool needs no passphrase.

## Needs
- The system, with hd-base 2.36 or later, which makes the folder `/etc/zfs/keys`, `0750 root:sudo`.
- The name of the pool, `<pool>`, which no pool of the system has yet.

## Steps
1. On the system, make the key. `set -C` refuses to write over a key that is there, which would lock its pool for good:
   ```
   sudo sh -c 'set -C; umask 0377; printf "%s\n" "$(od -An -vtx1 -N32 /dev/urandom | tr -d " \n")" > /etc/zfs/keys/<pool>.key'
   ```
   When it says `cannot create`, the pool has a key already: pick another name, or leave it.
2. Give it to the group `sudo`, read-only:
   ```
   sudo chown root:sudo /etc/zfs/keys/<pool>.key
   sudo chmod 0440 /etc/zfs/keys/<pool>.key
   ```
3. Check it, as the owner, without sudo:
   ```
   ls -l /etc/zfs/keys/<pool>.key
   grep -Ecx '[0-9a-f]{64}' /etc/zfs/keys/<pool>.key
   ```

## Done when
`ls` shows `-r--r----- 1 root sudo 65`, and `grep` prints `1`. Then [print it](Print%20the%20pool%20key.md) and [back it up](Back%20up%20the%20pool%20keys.md) before the pool holds data.

See [Pool keys](../../packages/hd-base.md#pool-keys) and `man 8 hd-zfs-load-keys`.
