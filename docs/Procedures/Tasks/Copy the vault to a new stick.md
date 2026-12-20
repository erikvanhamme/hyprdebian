Copies stick 1 to another vault stick and checks the copy, whenever stick 1 changed (VLT-4). The copy is the stick that goes to work.

## Needs
- A running [vault session](Start%20a%20vault%20session.md).
- Stick 1 open at `/mnt/vault`.
- A second stick, [set up](Set%20up%20a%20vault%20stick.md) as `vault2` and mounted at `/mnt/vault2`: a new one, or the third stick, wiped.

## Steps
1. Check stick 1 against its manifest:
   ```
   sudo hd-ca vault check /mnt/vault
   ```
2. Copy it:
   ```
   sudo cp -a /mnt/vault/. /mnt/vault2/
   ```
3. Check that both match their manifests and hold the same files:
   ```
   sudo hd-ca vault check /mnt/vault2 --same /mnt/vault
   ```
4. Close the copy and pull it out:
   ```
   sudo umount /mnt/vault2
   sudo cryptsetup close vault2
   ```
5. Mark it *stick 2* and the date.

## Done when
`check --same` reported no difference, and the copy is closed. It goes to work on the next working day, see [Store the vault copies](Store%20the%20vault%20copies.md).

See [Copying stick 1](../../HyprDebian/Offline%20vault.md#copying-stick-1-to-a-new-stick).
