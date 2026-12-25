Writes the export for `ca` to the plain stick: what the issuer takes from the offline vault, encrypted under a passphrase for this one transfer. `hd-ca init` on a new `ca`, or `hd-ca update` after a session that changed the issuer, takes it.

## Needs
- A running [vault session](Start%20a%20vault%20session.md), with the plain stick at `/mnt/transfer`.
- The vault open at `/mnt/vault`, with [the root and ssh CA keys](Make%20the%20root%20and%20ssh%20CA%20keys.md) in it.
- A slip of paper.

## Steps
1. Check that no old export is on the stick: `export` never overwrites one.
   ```
   ls -l /mnt/transfer/issuer.age
   ```
   Remove an old one with `sudo rm /mnt/transfer/issuer.age`.
2. Write it:
   ```
   sudo hd-ca vault export /mnt/vault /mnt/transfer
   ```
   `age` asks for a passphrase. Leave it empty: `age` makes one of 10 words and prints it. Never type the vault passphrase here: this one is typed on `ca`, which is on the network.
3. Write the passphrase it printed on the slip, and mark the slip `ca`.

## Done when
`/mnt/transfer/issuer.age` exists and the slip holds its passphrase. It holds the root certificate and CRL, every intermediate with its key and the online ssh CA keys, never `root.key` or a standby private key. Once `ca` took it, delete it from the stick and throw the slip away, see [Set up ca](Set%20up%20ca.md).

See [The export for ca](../../HyprDebian/Offline%20vault.md#the-export-for-ca) and `man 8 hd-ca`.
