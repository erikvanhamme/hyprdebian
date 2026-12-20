Writes the public anchors of the estate to the plain stick, for the first manager: the X.509 root, the ssh host CA and user CA public keys, and the keyring package. All of it is public.

## Needs
- A running [vault session](Start%20a%20vault%20session.md), with the plain stick at `/mnt/transfer`.
- The vault open at `/mnt/vault`.

## Steps
1. Write them:
   ```
   sudo hd-ca vault anchors /mnt/vault /mnt/transfer/anchors
   ```
2. Check that the folder holds what the manager needs:
   ```
   ls -l /mnt/transfer/anchors
   ```
   - `estate-root.pem`: the root;
   - `host-ca.pub` and `user-ca.pub`: each the online key on the first line, the standby key on the second;
   - `hd-archive-keyring_<version>_all.deb`: the keyring package, once [the repository keys](Make%20the%20repository%20keys.md) are made.
3. Compare the fingerprints with the fingerprint sheet:
   ```
   openssl x509 -noout -fingerprint -sha256 -in /mnt/transfer/anchors/estate-root.pem
   ssh-keygen -l -f /mnt/transfer/anchors/host-ca.pub
   ssh-keygen -l -f /mnt/transfer/anchors/user-ca.pub
   ```

## Done when
The fingerprints match the sheet. The first manager takes the folder from the stick and checks them again, see [hd-manager](../../packages/hd-manager.md#setting-up-a-manager).
