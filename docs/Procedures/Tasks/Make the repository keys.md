Makes the OpenPGP primary keys of the package repository `repo` and the dev repository `repo-dev`, a first signing subkey of 1 year for each, and the first keyring package `hd-archive-keyring`, version 1 (BLD-1, BLD-3). Once per estate.

## Needs
- A running [vault session](Start%20a%20vault%20session.md).
- The vault open at `/mnt/vault`, with [the root and ssh CA keys](Make%20the%20root%20and%20ssh%20CA%20keys.md) in it.
- The fingerprint sheet of that task.

## Steps
1. Make the keys:
   ```
   sudo hd-ca vault repo-init /mnt/vault
   ```
   It makes the Ed25519 primary keys `HyprDebian Repository` and `HyprDebian Dev Repository`, without an expiry date, and their first signing subkeys, and builds `repository/hd-archive-keyring_1_all.deb` in the vault.
2. Copy onto the fingerprint sheet the fingerprints of the two primary keys that it prints, each with the name of its repository. Read them back once. `hd-repo-key import` on a repository host asks to compare them.
3. Check what the vault holds:
   ```
   sudo hd-ca vault show /mnt/vault
   ```

## Done when
`hd-ca vault show` lists both repositories with a primary key and one subkey each, and the file `hd-archive-keyring_1_all.deb`, and the sheet holds the two fingerprints.

The paper copy holds the primary keys: a vault that got them after its paper copy needs [a new one](Write%20the%20paper%20copy.md).

See [The keys of the repositories](../../HyprDebian/Offline%20vault.md#the-keys-of-the-repositories) and `man 8 hd-ca`.
