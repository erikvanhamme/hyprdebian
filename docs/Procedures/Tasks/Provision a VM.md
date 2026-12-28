Makes the zvol of a VM of the estate on a VM host, defines the VM and starts it from the live ISO, ready for [Install a system from the live ISO](Install%20a%20system%20from%20the%20live%20ISO.md).

## Needs
- A VM host [set up](Set%20up%20a%20VM%20host.md) with `hd-qemu-kvm`, with the VM tool and the ISO on it, see [The VM tool on the VM host](#the-vm-tool-on-the-vm-host).
- The size of the zvol of the VM.
- Another computer with `virt-manager` for the console of the VM, such as the build computer, that reaches the VM host over ssh.

## Steps
1. On the VM host, make the zvol of the VM, on the pool you pick, here the rpool:
   ```
   sudo zfs create -p -V <size> rpool/vmdk/<name>
   ```
   **Warning:** put it on an encrypted pool, the rpool or a data pool ([Pool keys](../../packages/hd-base.md#pool-keys)). On a pool that is not encrypted, the disk of the VM, with every key in it, is plaintext on the drives of that pool. `zfs get -H -o value encryption <pool>` gives `aes-256-gcm` for an encrypted pool and `off` for one that is not.
2. Run the provisioning tool:
   ```
   python3 /var/lib/libvirt/images/hyprdebian/vm/provision-vm.py
   ```
   Give the name of the VM, such as `ca`, and pick its zvol, 2 cpus, 4 GiB, the bridge `br0` and the graphics without a GPU. Type `y` to define and start it. It boots the ISO. See [VM provisioning](../../VM/Provisioning.md) for the questions.
3. Make the VM start with the VM host:
   ```
   virsh autostart <name>
   ```
4. On the other computer, open its console:
   ```
   virt-manager --connect qemu+ssh://<user>@<vm host>.<domain>/system --show-domain-console <name>
   ```

## Done when
The console of the VM shows the live system, logged in as `user`.

## The VM tool on the VM host
The VM tool and the ISO are not in a package. Put them where qemu, which runs as `libvirt-qemu`, can read them, from the plain stick of [Copy the build to the plain stick](Copy%20the%20build%20to%20the%20plain%20stick.md), mounted at `/mnt/transfer` as in [Using it](Prepare%20a%20plain%20stick.md#using-it):
```
sudo install -d /var/lib/libvirt/images/hyprdebian/livecd/out
sudo cp -r /mnt/transfer/vm /var/lib/libvirt/images/hyprdebian/
sudo cp /mnt/transfer/livecd/out/hyprdebian-live-amd64.iso /var/lib/libvirt/images/hyprdebian/livecd/out/
sudo umount /mnt/transfer
```

## The plain stick in a VM
The plain stick goes into a VM in `virt-manager` with *Add Hardware*, *USB Host Device*, while it is not mounted on the VM host. Remove it there again when the task that needs it is done.

## Removing the tools
When no more VMs are to be made, remove the VM tool and the ISO from the VM host:
```
sudo rm -r /var/lib/libvirt/images/hyprdebian
```
