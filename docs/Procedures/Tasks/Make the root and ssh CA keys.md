Makes the keys of a new offline vault (ENR-1): the X.509 root, the first intermediate, and the online and standby ssh host CA and user CA keys. Once per estate.

## Needs
- A running [vault session](Start%20a%20vault%20session.md).
- Stick 1, new, [set up](Set%20up%20a%20vault%20stick.md) and mounted at `/mnt/vault`.
- The estate domain, such as `example.net`: the key `domain` of `hd-network`. It goes into the root as a name constraint and cannot change: another domain is a new estate.
- A sheet of paper for the fingerprints, headed *Fingerprints of the estate `<domain>`* and the date.

## Steps
1. Make the keys:
   ```
   sudo hd-ca vault init /mnt/vault --domain <domain>
   ```
   It refuses a stick that is not empty. It makes:
   - the X.509 root: P-384, 20 years, for the estate domain only, with its first CRL (CA-2);
   - the first X.509 intermediate: P-384, 2 years (CA-3);
   - the online ssh host CA and user CA keys, which the export takes to `ca` (CA-4);
   - the standby ssh host CA and user CA keys, which never leave the offline vault (CA-5).
2. Copy onto the sheet the SHA-256 fingerprint of the root and the fingerprints of the four ssh CA keys that it prints, each with its name. Read them back once.
3. Check what the vault holds:
   ```
   sudo hd-ca vault show /mnt/vault
   ```

## The fingerprint sheet
The fingerprints are public: the sheet is no secret. The first manager checks the anchors against it, and a repository host the primary keys. Keep it with the owner's papers, not with the sticks.

## Done when
`hd-ca vault show` lists the root, one intermediate and the four ssh CA keys, and the sheet holds five fingerprints.

See [Init](../../HyprDebian/Offline%20vault.md#init) and `man 8 hd-ca`.
