Opens stick 1 in a vault session and checks it, for a session that works on an offline vault that exists.

## Needs
- A running [vault session](Start%20a%20vault%20session.md).
- Stick 1, and the [vault passphrase](Choose%20the%20vault%20passphrase.md).

## Steps
1. Plug in stick 1 and find its device by its size, model and serial:
   ```
   lsblk -o NAME,SIZE,TRAN,MODEL,SERIAL,LABEL
   ```
   It shows the label `hd-vault`.
2. Open and mount it:
   ```
   sudo cryptsetup open /dev/sdX vault
   sudo mkdir -p /mnt/vault
   sudo mount /dev/mapper/vault /mnt/vault
   ```
   `cryptsetup open` asks for the vault passphrase.
3. Check it and see what it holds:
   ```
   sudo hd-ca vault show /mnt/vault
   ```
   It checks every file against the manifest `SHA256SUMS` first. Every other step of `hd-ca vault` does so too, and refuses a vault that does not match.

## Done when
`hd-ca vault show` printed what the vault holds, without an error. Close it with [Close a vault session](Close%20a%20vault%20session.md).
