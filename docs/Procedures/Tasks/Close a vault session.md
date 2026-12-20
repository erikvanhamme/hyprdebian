Ends a vault session: the vault checked and closed, the plain stick unmounted, the live system shut down. Everything the live system held is in memory and gone.

## Needs
- A running [vault session](Start%20a%20vault%20session.md), with every other task of the session done.

## Steps
1. Check stick 1 against its manifest and close it:
   ```
   sudo hd-ca vault check /mnt/vault
   sudo umount /mnt/vault
   sudo cryptsetup close vault
   ```
2. Check that no other vault stick is still open:
   ```
   ls /dev/mapper
   ```
   Only `control` is left. Close any other with `sudo umount` and `sudo cryptsetup close`.
3. Unmount the plain stick:
   ```
   sudo umount /mnt/transfer
   ```
4. Shut down:
   ```
   sudo poweroff
   ```
5. Pull out every stick. Stick 1 goes back into the drawer.

## Done when
The computer is off and every stick is out.
