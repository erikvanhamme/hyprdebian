Restores a scratch vault from the printed paper alone and compares it with stick 1 (VLT-5). Once, after the first paper copy; it shows that the paper and the vault passphrase restore the long-lived keys.

## Needs
- The printed [paper copy](Print%20the%20paper%20copy.md).
- One of:
  - photos of every QR code, as JPEG or PNG, one or more codes per photo, in a folder `photos` on the plain stick. Take them with a camera, or with a phone that uploads nothing to a cloud, and remove them from the camera, the phone and any computer they passed when this task is done;
  - or time to type `paper.txt` from the paper.
- A running [vault session](Start%20a%20vault%20session.md), with the plain stick at `/mnt/transfer`, and stick 1 [open](Open%20the%20vault.md) at `/mnt/vault`.

## Steps
1. Restore a scratch vault in `/tmp`, which on the live system is in memory, from the photos:
   ```
   sudo hd-ca vault restore /tmp/scratch /mnt/transfer/photos/*
   ```
   or from the typed text:
   ```
   nano /tmp/paper.txt
   sudo hd-ca vault restore /tmp/scratch /tmp/paper.txt
   ```
   Type each line with its number and its 4 check digits: a line typed wrong is named by its number before `age` runs. Correct it and run `restore` again.
2. `age` asks for the vault passphrase. `restore` then asks for the version of hd-archive-keyring on the systems: for a scratch vault any number does, such as `1`.
3. Compare the scratch vault with stick 1:
   ```
   sudo hd-ca vault check /tmp/scratch --part-of /mnt/vault
   ```
   It checks that every key of the scratch vault is on stick 1, the same.
4. Remove the photos from the plain stick:
   ```
   sudo rm -r /mnt/transfer/photos
   ```
5. Write on the first page of the paper *checked* and the date.

## Done when
`check --part-of` reported no difference. The scratch vault is gone when the live system shuts down.

When it fails, the paper is not a copy of the vault: print it again from a new [paper copy](Write%20the%20paper%20copy.md) and check that one.

See [Checking the paper copy](../../HyprDebian/Offline%20vault.md#checking-the-paper-copy).
