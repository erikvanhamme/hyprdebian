## Introduction
The package `hd-qemu-kvm` installs Qemu with KVM, from `qemu-system-x86`, with its modules for spice and OpenGL, `qemu-system-modules-spice` and `qemu-system-modules-opengl`, the graphics of virtual machines, the UEFI firmware OVMF and libvirt, from `libvirt-daemon-system`, and sets them up to run virtual machines on the network through the bridge `br0`. It conflicts with `qemu-system-gui`, which `qemu-system-x86` recommends: virtual machines are shown with `virt-manager` or another spice client. `virt-manager` is not installed with the package; install it on a desktop with `sudo apt install virt-manager`.

The package also installs netcat, from `netcat-openbsd`. `virt-manager` on another system, connected over `qemu+ssh://`, shows the console of a virtual machine by running `nc` on the host, as the spice graphics of the virtual machines only listen on `127.0.0.1` of the host. Without it, `virt-manager` lists and controls the virtual machines, but their consoles stay empty.

Installing the package:
- makes the chosen wired interfaces ports of the bridge `br0` on the first installation, with the commands of [hd-network](hd-network.md); see below;
- installs `/etc/skel/.config/libvirt/libvirt.conf`, so `virsh` and `virt-manager` of new users connect to `qemu:///system`;
- diverts `/etc/libvirt/libvirtd.conf`, `/etc/libvirt/secret.conf` and `/etc/default/libvirt-guests` of libvirt and writes its own in their place: libvirtd does not listen on TCP or TLS, secrets are stored without encryption, and a reboot of the host shuts the running guests down, after which libvirtd starts the ones with autostart again, so it reboots them too;
- masks `libvirtd-tcp.socket`, `libvirtd-tls.socket` and the drop-in `libvirtd.service.d/10-secret.conf` of libvirt, which hands libvirtd an encryption key for the secrets;
- loads `br_netfilter` and keeps the traffic over bridges out of iptables, so ufw does not filter the traffic of the virtual machines;
- starts `libvirtd` and `libvirt-guests` once the zvols are there, those of the encrypted data pools too; see [Zvols at boot](#zvols-at-boot);
- shuts the guests down before the NFS server of the host stops; see [NFS shares at shutdown](#nfs-shares-at-shutdown);
- installs `hd-vmctl`, which starts or shuts down every virtual machine of the host; see [Starting and stopping all virtual machines](#starting-and-stopping-all-virtual-machines).

It does not add anyone to the groups `libvirt` and `kvm`. To manage the virtual machines of `qemu:///system` without sudo, add your user to them and log in again, and copy `libvirt.conf` of `/etc/skel` to an existing home directory:
```
sudo usermod -a -G libvirt,kvm <user>
install -D -m 0644 /etc/skel/.config/libvirt/libvirt.conf ~/.config/libvirt/libvirt.conf
```

Members of the group `libvirt` control the virtual machines, and so the whole system.

The package comes with a man page: `man hd-qemu-kvm`.

## Building the package
The package is built from `packages/hd-qemu-kvm` in this repository:
```
cd packages/hd-qemu-kvm
make deb
```

This builds `build/hd-qemu-kvm_<version>_all.deb`, with the version from `version.json`. Raise the version there for every package that is handed out. It depends on `python3`, `python3-debconf`, `debconf`, `hd-base` 2.36 or later, which loads the pool keys at boot, `qemu-system-x86`, `qemu-system-modules-spice`, `qemu-system-modules-opengl`, `qemu-utils`, `ovmf`, `libvirt-daemon-system`, `libvirt-clients`, `bridge-utils` and `netcat-openbsd`. Install it with:
```
sudo apt install ./build/hd-qemu-kvm_<version>_all.deb
```

The files involved are:
```
packages/hd-qemu-kvm/Makefile
packages/hd-qemu-kvm/version.json
packages/hd-qemu-kvm/hd-vmctl
packages/hd-qemu-kvm/br_netfilter.conf
packages/hd-qemu-kvm/50-bridge-netfilter.conf
packages/hd-qemu-kvm/systemd/hd-qemu-kvm-zvols.conf
packages/hd-qemu-kvm/systemd/hd-qemu-kvm-nfs.conf
packages/hd-qemu-kvm/libvirt/libvirtd.conf
packages/hd-qemu-kvm/libvirt/secret.conf
packages/hd-qemu-kvm/libvirt/libvirt-guests
packages/hd-qemu-kvm/deb/control
packages/hd-qemu-kvm/deb/templates
packages/hd-qemu-kvm/deb/postinst
packages/hd-qemu-kvm/deb/postrm
packages/hd-qemu-kvm/deb/etc/skel/.config/libvirt/libvirt.conf
packages/hd-qemu-kvm/man/hd-qemu-kvm.7
packages/hd-qemu-kvm/man/hd-vmctl.8
packages/hd-qemu-kvm/tests/test_vmctl.py
packages/hd-qemu-kvm/tests/fake-virsh
```

`make test` runs the tests of `hd-vmctl`, with a fake `virsh`.

## The bridge
The first installation sets up `br0` on a booted system, when the network settings of `hd-network` have no `br0` yet. The wired interfaces are those with a device that are not wifi and not a port of another bridge:
- With one, it becomes the port of `br0`.
- With more, the debconf question `hd-qemu-kvm/bridge-ports` asks which ones, and offers the ones that the network settings configure. More than one port is a valid choice: it joins those networks in one. Choosing none sets up no bridge.
- With none, there is no bridge.

`br0` takes over the address settings of the first chosen interface, such as DHCP or static addresses, and the ports lose theirs. The postinst runs:
```
hd-network-bridge set br0 [the address settings of the first interface]
hd-network-iface set <interface> --bridge br0      (for every chosen interface)
hd-network-render
```

The bridge has a MAC address of its own, so DHCP may give it another address than the interface had, and a connection over SSH may drop. This is done last, after everything else of the postinst.

In a chroot, where the interfaces are those of another system, no bridge is set up. The network stays as it is when the package is removed. To set up the bridge by hand, with `enp3s0` as its port:
```
sudo hd-network-bridge set br0
sudo hd-network-iface set enp3s0 --bridge br0
sudo hd-network-render
```

## The configs of libvirt
libvirt ships `/etc/libvirt/libvirtd.conf`, `/etc/libvirt/secret.conf` and `/etc/default/libvirt-guests` as conffiles. `hd-qemu-kvm` diverts them to `<name>.libvirt`, where dpkg keeps the ones of libvirt, and writes its own from `/usr/share/hd-qemu-kvm` in their place when it makes the diversion, after which libvirtd is restarted for its configs; libvirt-guests reads its config each time it runs. A config that had been changed moves to `<name>.libvirt` with the diversion, which the installation says; copy the changes back when they are still needed. Later installations leave them alone, so changes made to them stay, except a config that is still one that an earlier version of `hd-qemu-kvm` wrote, which is replaced. Removing the package removes them and puts the ones of libvirt back.

`/etc/default/libvirt-guests` has `libvirt-guests.service` shut the running guests down when the host shuts down or reboots, one after the other, waiting up to 300 seconds for each (`ON_SHUTDOWN=shutdown`, `SHUTDOWN_TIMEOUT=300`), and start none at the next boot (`ON_BOOT=ignore`). libvirtd starts the guests that have autostart (`virsh autostart <name>`), also after a power loss, so a reboot of the host also reboots them, into a new kernel after an upgrade with `hd-up`. Guests without autostart stay off. libvirt-guests does not start them as well, as it would only tell on the console that each of them is already active.

## Zvols at boot
The disks of the virtual machines are zvols, on the rpool or on a data pool. Every data pool is encrypted, with its pool key on the rpool, and `hd-zfs-load-keys.service` of hd-base loads the keys at boot, see [Pool keys](hd-base.md#pool-keys); the zvols of a data pool only appear in `/dev/zvol` once its key is loaded. The drop-in `hd-qemu-kvm-zvols.conf` of `libvirtd.service` and `libvirt-guests.service` starts them after `hd-zfs-load-keys.service` and after `zfs-volumes.target`, which it pulls in, and which is reached once `zvol_wait` of zfsutils-linux has seen the links of every zvol whose key is loaded. So libvirtd starts the virtual machines with autostart when their disks are there. When a key cannot be loaded, libvirtd starts all the same, and a virtual machine on that pool does not start, as its disk is missing.

Put the zvol of a virtual machine on an encrypted pool, the rpool or a data pool, see [Provision a VM](../Procedures/Tasks/Provision%20a%20VM.md).

## NFS shares at shutdown
A host can share datasets over NFS, with the property `sharenfs`, to its own virtual machines among others. The drop-in `hd-qemu-kvm-nfs.conf` of `libvirt-guests.service` orders it after `nfs-server.service`, so at shutdown systemd stops `libvirt-guests` first: the guests shut down while the shares are still served, and a guest unmounts them at once. Without it, both stop at the same time, the NFS server is gone within a second, and a guest with a share mounted waits for the stop timeout of its mount, 90 seconds by default, before it powers off. The ordering does not pull `nfs-server.service` in, so on a host that serves nothing over NFS it does nothing.

## Starting and stopping all virtual machines
`hd-vmctl --start` starts every defined virtual machine that is shut off, and `hd-vmctl --stop` shuts every running one down with `virsh shutdown`, all at once, and waits until none runs, 300 seconds by default or `--timeout <seconds>`. It works on `qemu:///system`, as root or as a member of the group `libvirt`. A virtual machine that does not start, refuses the shutdown or still runs at the timeout is reported and does not stop the others; the command then fails. `man hd-vmctl` describes it.

## Files
| Path | Purpose |
| --- | --- |
| `/etc/libvirt/libvirtd.conf` | The config of libvirtd that `hd-qemu-kvm` wrote: no TCP or TLS. |
| `/etc/libvirt/secret.conf` | The config of the secrets driver that `hd-qemu-kvm` wrote: no encryption. |
| `/etc/default/libvirt-guests` | The config of libvirt-guests that `hd-qemu-kvm` wrote: shut the guests down with the host, and start none at the boot. |
| `/etc/libvirt/*.conf.libvirt`, `/etc/default/libvirt-guests.libvirt` | The configs of libvirt. |
| `/etc/skel/.config/libvirt/libvirt.conf` | Connects `virsh` and `virt-manager` to `qemu:///system`, a conffile. |
| `/etc/systemd/system/libvirtd-tcp.socket`, `libvirtd-tls.socket` | Links to `/dev/null`, which mask the sockets. |
| `/etc/systemd/system/libvirtd.service.d/10-secret.conf` | A link to `/dev/null`, which masks the drop-in of libvirt. |
| `/usr/lib/systemd/system/libvirtd.service.d/hd-qemu-kvm-zvols.conf`, `/usr/lib/systemd/system/libvirt-guests.service.d/hd-qemu-kvm-zvols.conf` | Start libvirtd and libvirt-guests once the pool keys are loaded and the zvols are there. |
| `/usr/lib/systemd/system/libvirt-guests.service.d/hd-qemu-kvm-nfs.conf` | Shuts the guests down before the NFS server stops. |
| `/usr/bin/hd-vmctl` | Starts or shuts down every virtual machine. |
| `/usr/lib/modules-load.d/br_netfilter.conf` | Loads `br_netfilter` at the boot. |
| `/usr/lib/sysctl.d/50-bridge-netfilter.conf` | Keeps the traffic over bridges out of the firewall. |
| `/usr/share/hd-qemu-kvm/` | The configs that are written to `/etc/libvirt` and `/etc/default`. |
