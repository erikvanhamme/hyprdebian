A USB stick without encryption, with one ext4 partition, that carries public files, the encrypted exports and the encrypted paper copy to and from a vault session. Nothing on it is secret unencrypted.

## Needs
- A Linux computer, such as the build computer.
- A USB stick. Everything on it is lost.

## Steps
1. Plug in the stick and find its device by its size, model and serial:
   ```
   lsblk -o NAME,SIZE,TRAN,MODEL,SERIAL,LABEL
   ```
   Below it is `/dev/sdZ`. Check it twice: the next commands overwrite it.
2. Give it a GPT with one partition, and an ext4 file system labelled `transfer`:
   ```
   sudo wipefs -a /dev/sdZ
   echo 'type=linux' | sudo sfdisk --label gpt /dev/sdZ
   sudo mkfs.ext4 -L transfer /dev/sdZ1
   ```
   ext4, not FAT: `hd-ca` sets the mode of each file it writes, which FAT refuses.
3. Mark the stick *plain*.

## Using it
On any computer, mount it at `/mnt/transfer`:
```
sudo mkdir -p /mnt/transfer
sudo mount /dev/sdZ1 /mnt/transfer
```

and unmount it before it is pulled out:
```
sudo umount /mnt/transfer
```

The files a vault session writes belong to root, and some are 0600: read them with `sudo` on another computer.

## Done when
The stick mounts at `/mnt/transfer`, empty but for `lost+found`.
