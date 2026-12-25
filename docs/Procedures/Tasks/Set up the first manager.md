Sets up the first manager of a new estate with `hd-manager`, before `ca` exists: installs it from the plain stick, makes the manager key, puts its public key on the plain stick for `hd-ca init`, and takes the anchors from the stick, checked against the fingerprint sheet.

## Needs
- The owner's desktop [installed](Install%20a%20system%20from%20the%20live%20ISO.md).
- The [plain stick](Prepare%20a%20plain%20stick.md) with `hd-manager`, from [Copy the build to the plain stick](Copy%20the%20build%20to%20the%20plain%20stick.md), and the folder `anchors`, from [Write the anchors](Write%20the%20anchors.md).
- The fingerprint sheet of [Make the root and ssh CA keys](Make%20the%20root%20and%20ssh%20CA%20keys.md#the-fingerprint-sheet).

## Steps
1. Mount the plain stick at `/mnt/transfer`, as in [Using it](Prepare%20a%20plain%20stick.md#using-it), and install `hd-manager` from it:
   ```
   sudo apt-get install /mnt/transfer/hd-manager_<version>_all.deb
   ```
2. Make the manager key, which asks for its passphrase, and put its public key on the stick for `ca`:
   ```
   hd-manager key
   sudo cp ~/.ssh/hd-manager.pub /mnt/transfer/manager_keys
   ```
3. Copy the anchors into the home, and compare their fingerprints with the sheet:
   ```
   cp -r /mnt/transfer/anchors ~/anchors
   openssl x509 -noout -fingerprint -sha256 -in ~/anchors/estate-root.pem
   ssh-keygen -l -f ~/anchors/host-ca.pub
   ssh-keygen -l -f ~/anchors/user-ca.pub
   ```
   Stop when one differs: the stick is not what the vault session wrote.
4. Set `manager_keys`, and point `anchors` at that folder until the manager has enrolled itself:
   ```
   hd-config-update hd-manager '{"manager_keys": ["<the line of ~/.ssh/hd-manager.pub>"], "anchors": "/home/<user>/anchors"}'
   ```
5. Unmount the stick:
   ```
   sudo umount /mnt/transfer
   ```

## Done when
The fingerprints match the sheet, the stick holds `manager_keys`, and the settings of `hd-manager` hold the key and the folder. [Enrol the first manager](Enrol%20the%20first%20manager.md) points `anchors` back at `/etc/hyprdebian/ca`.

See [Setting up a manager](../../packages/hd-manager.md#setting-up-a-manager).
