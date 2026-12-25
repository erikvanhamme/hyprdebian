Puts on the plain stick what the first systems of a new estate take from the build before `repo` runs: the packages of the first roles, the VM tool, the live ISO and the public ssh key for the first upload to `repo`. All of it is public.

## Needs
- The build computer with the build of [Make a live ISO stick](Make%20a%20live%20ISO%20stick.md), in the root of the repository.
- An Ed25519 ssh key of the build computer, `~/.ssh/id_ed25519`. Make it with `ssh-keygen -t ed25519` when there is none.
- The [plain stick](Prepare%20a%20plain%20stick.md), mounted at `/mnt/transfer` as in [Using it](Prepare%20a%20plain%20stick.md#using-it).

## Steps
1. Copy the packages of the first roles from `build/both/` into the root of the stick:
   ```
   sudo cp build/both/hd-qemu-kvm_*_all.deb build/both/hd-ca_*_all.deb build/both/hd-repo_*_all.deb build/both/hd-dashboard_*_all.deb build/both/hd-manager_*_all.deb /mnt/transfer/
   ```
   The build makes no `hd-archive-keyring`: only the vault session makes it, see [hd-archive-keyring](../../packages/hd-archive-keyring.md#making-the-package).
2. Copy the VM tool and the ISO, so the VMs can be provisioned on `vmhost`:
   ```
   sudo mkdir -p /mnt/transfer/vm /mnt/transfer/livecd/out
   sudo cp vm/provision-vm.py vm/vmcommon.py vm/domain.xml.j2 /mnt/transfer/vm/
   sudo cp livecd/out/hyprdebian-live-amd64.iso /mnt/transfer/livecd/out/
   ```
3. Copy the public key for the first upload to `repo`:
   ```
   sudo cp ~/.ssh/id_ed25519.pub /mnt/transfer/upload_key.pub
   ```
4. Check what the stick holds, and unmount it:
   ```
   ls -lR /mnt/transfer
   sudo umount /mnt/transfer
   ```

## Done when
The stick holds the five packages, `vm` with three files, `livecd/out/hyprdebian-live-amd64.iso` and `upload_key.pub`. Keep the build: the packages uploaded to `repo` later must be the ones on the ISO and the stick.

## Removing it
Once `ca`, `repo` and `dash` run, mount the stick and remove the build from it:
```
cd /mnt/transfer
sudo rm hd-qemu-kvm_*_all.deb hd-ca_*_all.deb hd-repo_*_all.deb hd-dashboard_*_all.deb hd-manager_*_all.deb upload_key.pub
sudo rm -r vm livecd
cd
sudo umount /mnt/transfer
```

Leave `hd-archive-keyring_<version>_all.deb`, which the vault session wrote, and the anchors.
