Makes a physical machine a VM host with `hd-qemu-kvm`: Qemu with KVM, libvirt and the UEFI firmware OVMF, with the wired network as the bridge `br0` that the VMs share.

## Needs
- The machine [installed](Install%20a%20system%20from%20the%20live%20ISO.md), with the kernel `server`, and a wired network.
- `hd-qemu-kvm` from the repository of the estate or, on a new estate before `repo` runs, the [plain stick](Prepare%20a%20plain%20stick.md) with it, from [Copy the build to the plain stick](Copy%20the%20build%20to%20the%20plain%20stick.md).

## Steps
1. Install `hd-qemu-kvm`, from the repository:
   ```
   sudo apt install hd-qemu-kvm
   ```
   or from the plain stick, mounted at `/mnt/transfer` as in [Using it](Prepare%20a%20plain%20stick.md#using-it):
   ```
   sudo apt-get install /mnt/transfer/hd-qemu-kvm_<version>_all.deb
   ```
   The wired interface becomes the port of `br0`; with more than one, it asks which. `br0` may get another address from DHCP, see [The bridge](../../packages/hd-qemu-kvm.md#the-bridge).
2. Let the owner manage the VMs of `qemu:///system` without sudo. `hd-qemu-kvm` adds nobody to the groups `libvirt` and `kvm`, and its `libvirt.conf` reaches only new homes:
   ```
   sudo usermod -a -G libvirt,kvm <user>
   install -D -m 0644 /etc/skel/.config/libvirt/libvirt.conf ~/.config/libvirt/libvirt.conf
   ```
   Log out and in again for the groups.

## Done when
`ip -br addr show br0` shows the address of the host, and `virsh list --all` runs without sudo.

See [hd-qemu-kvm](../../packages/hd-qemu-kvm.md) and `man hd-qemu-kvm`.
