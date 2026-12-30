Prints the pool key of a data pool on a sheet of its own, which is kept next to the paper copy of the offline vault. Without the rpool of its system, the sheet or the [backup](Back%20up%20the%20pool%20keys.md) is the only way into the pool. The key passes through the computer with the printer; it is of use only together with a drive of its pool.

## Needs
- The pool key, from [Make a pool key](Make%20a%20pool%20key.md).
- A Linux computer with a printer, such as the owner's desktop, that reaches the system over ssh as the owner, who is in the group `sudo` there.
- The envelope of the paper copy of the offline vault, or one next to it.

## Steps
1. On the computer with the printer, print the key in four lines of four groups, with the name of the pool, the system and the date:
   ```
   { printf 'Pool key of <pool> on <host>, %s\n\n' "$(date +%F)"; ssh <host> cat /etc/hyprdebian/hd-base/pool-keys/<pool>.key | fold -w 16 | sed 's/..../& /g'; } | lp
   ```
2. Check the print against the screen, character by character:
   ```
   ssh <host> cat /etc/hyprdebian/hd-base/pool-keys/<pool>.key | fold -w 16 | sed 's/..../& /g'
   ```
   Every character is readable and the same as on the screen. Print again when one is not.
3. Remove a file of the print queue as well, if the printer left one.
4. Put the sheet next to the paper copy of the offline vault, see [Store the vault copies](Store%20the%20vault%20copies.md); the procedures of the vault do not change.

## Done when
The sheet is checked and kept with the paper copy of the vault.

## Using the sheet
To put a lost key back on the rebuilt rpool, type it without the spaces, then Enter and Ctrl-D:
```
sudo sh -c 'set -C; umask 0377; cat > /etc/hyprdebian/hd-base/pool-keys/<pool>.key'
sudo chown root:sudo /etc/hyprdebian/hd-base/pool-keys/<pool>.key
sudo chmod 0440 /etc/hyprdebian/hd-base/pool-keys/<pool>.key
grep -Ecx '[0-9a-f]{64}' /etc/hyprdebian/hd-base/pool-keys/<pool>.key
```
`grep` prints `1`. Then `sudo zfs load-key <pool>` and `sudo zfs mount -a` unlock the pool.

See [Pool keys](../../packages/hd-base.md#pool-keys).
