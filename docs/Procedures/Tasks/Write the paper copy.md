Writes the paper copy of the long-lived keys to the plain stick, ready to print (VLT-5): the root with its key and CRL, the standby ssh CA keys, and the OpenPGP primary keys of the repositories. It is encrypted under the vault passphrase. It does not hold the intermediates, the online ssh CA keys or the signing subkeys: those are made again from the root and the primary keys.

A paper copy is made once, and again only when one of its keys changes: after an issuer compromise, or after the repository keys were made.

## Needs
- A running [vault session](Start%20a%20vault%20session.md), with the plain stick at `/mnt/transfer`.
- The vault open at `/mnt/vault`, with every key it is to hold.
- The [vault passphrase](Choose%20the%20vault%20passphrase.md).

## Steps
1. Write it:
   ```
   sudo hd-ca vault paper /mnt/vault /mnt/transfer/paper
   ```
   `age` asks for a passphrase twice: type the vault passphrase, never another.
2. Check the folder:
   ```
   ls -l /mnt/transfer/paper
   ```

   | File | |
   | --- | --- |
   | `paper.age` | The tar.gz of the keys, encrypted with `age -p`, as base64 text. |
   | `paper.txt` | Its lines, numbered, each with the first 4 hex digits of its SHA-256. |
   | `paper-<n>.png` | The QR codes, 10 lines each. |
   | `paper.html` | The text and the QR codes on pages to print. |

## Done when
The folder holds the four kinds of file. Nothing in it can be read without the vault passphrase, so the plain stick takes it to a printer: [Print the paper copy](Print%20the%20paper%20copy.md).

See [The paper copy](../../HyprDebian/Offline%20vault.md#the-paper-copy) and `man 8 hd-ca`.
