A new vault stick, or one that comes back to be used again: a LUKS2 header with argon2id under the vault passphrase, and an ext4 file system, opened and mounted. The whole stick is the LUKS2 device, without a partition table.

## Needs
- A running [vault session](Start%20a%20vault%20session.md).
- The [vault passphrase](Choose%20the%20vault%20passphrase.md).
- A USB stick. Everything on it is lost.

## Which names
| The stick is | Device | Name | Mount point |
| --- | --- | --- | --- |
| stick 1 of a new vault | `/dev/sdX` | `vault` | `/mnt/vault` |
| a copy of stick 1 | `/dev/sdY` | `vault2` | `/mnt/vault2` |

The steps below are for a copy; for stick 1 use the names of the first row.

## Steps
1. Plug in the stick and find its device by its size, model and serial:
   ```
   lsblk -o NAME,SIZE,TRAN,MODEL,SERIAL,LABEL
   ```
   Check it twice: the next commands overwrite it.
2. Format it:
   ```
   sudo wipefs -a /dev/sdY
   sudo cryptsetup luksFormat --type luks2 --pbkdf argon2id --label hd-vault /dev/sdY
   ```
   `luksFormat` asks to type `YES`, then the vault passphrase twice.
3. Open it, make the file system and mount it:
   ```
   sudo cryptsetup open /dev/sdY vault2
   sudo mkfs.ext4 -L vault /dev/mapper/vault2
   sudo mkdir -p /mnt/vault2
   sudo mount /dev/mapper/vault2 /mnt/vault2
   ```
   `cryptsetup open` asks for the vault passphrase again, which checks it was typed as meant.

## Done when
The stick is mounted, empty but for `lost+found`. It stays open for the next task of the session.
