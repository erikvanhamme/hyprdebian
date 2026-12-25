Writes the export for a repository host to the plain stick: the signing subkeys of `repo` or `repo-dev` and the keyring package, encrypted under a passphrase for this one transfer. `hd-repo-key import` on the repository host takes it.

## Needs
- A running [vault session](Start%20a%20vault%20session.md), with the plain stick at `/mnt/transfer`.
- The vault open at `/mnt/vault`, with [the repository keys](Make%20the%20repository%20keys.md) in it.
- A slip of paper.

## Steps
1. Write it, for `repo`:
   ```
   sudo hd-ca vault repo-export /mnt/vault repo /mnt/transfer
   ```
   For `repo-dev`, give `repo-dev` in place of `repo`. It never overwrites an export that exists: remove an old one first. `age` asks for a passphrase. Leave it empty: `age` makes one of 10 words and prints it. Never type the vault passphrase here.
2. Write the passphrase it printed on the slip, and mark the slip with the name of the repository.
3. Check the stick:
   ```
   ls -l /mnt/transfer
   ```

## Done when
`/mnt/transfer/repo-signing.age` (`repo-dev-signing.age` for `repo-dev`) and `hd-archive-keyring_<version>_all.deb` next to it exist, and the slip holds the passphrase. The export holds the valid secret subkeys, never the primary key. Once the repository host took it, delete it from the stick and throw the slip away, see [Set up a repository](Set%20up%20a%20repository.md).

See [The export for a repository host](../../HyprDebian/Offline%20vault.md#the-export-for-a-repository-host) and `man 8 hd-ca`.
