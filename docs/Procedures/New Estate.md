## Introduction
This procedure starts a new estate on a new server: from empty disks to a VM host, `metabunker`, with the VMs `ca`, `repo` and `dash` on it, and a first manager, each enrolled and hardened. Every other system joins afterwards with [Installing and enrolling a new system](Installing%20and%20enrolling%20a%20new%20system.md).

It looks like a chicken and egg problem: the VM host runs `ca`, and every system of the estate needs `ca`. There is no loop, because nothing needs `ca` to be installed, only to be enrolled:

- **The installation needs nothing of the estate.** `hd-installer` takes the hd-* packages and the kernel from the local repository of the live ISO and Debian from the Debian mirrors, and gives the new system no key and no anchor of the estate (RULE-7), see [hd-installer](../packages/hd-installer.md). `metabunker`, `ca` and the others install from the ISO and run without the estate.
- **Enrolment comes later, and is a step of its own.** A system that is not enrolled works: it has the Debian repositories, a password login and ufw. `metabunker` is enrolled last, like any other system, once `ca`, `repo` and `dash` run on it.
- **`ca` certifies itself.** `hd-ca init` takes the export of the offline vault and issues the certificates of `ca` on its own console; it is the one system that is never enrolled by a manager, see [hd-ca](../packages/hd-ca.md#setting-up-ca-hd-ca-init).
- **Before `repo` is enrolled, no system has a HyprDebian source.** The packages the first systems need, `hd-qemu-kvm`, `hd-ca`, `hd-repo`, `hd-dashboard` and `hd-manager`, come as debs from the build on the plain stick, and the first upload to `repo` uses a plain ssh key in its `authorized_keys`, which it takes until its enrolment.

The real order is:
1. [Build](#1-build) the packages and the live ISO.
2. [A vault session](#2-the-vault-session): the root, the ssh CA keys and the repository keys, the exports and the anchors.
3. [The VM host](#3-the-vm-host): `metabunker` installed, with `hd-qemu-kvm`, not enrolled.
4. [The first manager](#4-the-first-manager) installed, with the manager key.
5. [`ca`](#5-ca): a VM, `hd-ca init`.
6. [`repo`](#6-repo): a VM, the signing subkey, the first upload, then its enrolment.
7. [`dash`](#7-dash): a VM, enrolled.
8. [The manager enrols itself](#8-the-manager-enrols-itself), gets the desktop and the owner's FIDO2 keys.
9. [Harden and add the agents](#9-harden-and-add-the-agents) on `repo`, `dash`, `ca` and the manager.
10. [`metabunker` and the rest](#10-metabunker-and-the-rest) enrolled.

`repo` comes before `dash`: the last step of every enrolment is `apt-get update` against `https://repo.<domain>/`, and `hd-manager` checks the issuance log against the dashboard only once `dash` holds its server certificate. `dash` comes before the manager's own enrolment and before any other system, so the cross-check of the issuance log runs from then on.

The commands of each step are in the pages linked, and the options in the man pages. The order was rehearsed on the test estate in the move from 1.x (ticket 47); a start from nothing differs in the first upload to `repo` and in the debs from the plain stick.

## Before you start
- **The estate domain**, such as `example.net`. It goes into the root of the vault as a name constraint and cannot change: another domain is a new estate.
- **DNS** that resolves `metabunker`, `ca`, `repo`, `dash` and the manager under the estate domain, with fixed addresses, such as fixed leases of the DHCP server. It must not run on `metabunker` or depend on the estate. The names `ca`, `repo` and `dash` are fixed: the issuer and the roles go by them.
- **A build computer**: Debian trixie or unstable, with what [Build requirements](../HyprDebian/Build%20requirements.md) lists, and this repository. It need not be in the estate. It has an Ed25519 ssh key, `~/.ssh/id_ed25519`, for the first upload to `repo`.
- **A computer for the first manager**: the owner's desktop, with the owner's FIDO2 keys. It gets `hd-desktop`, as the owner's login certificates are written by `hd-ssh-cert` of hd-desktop. It may be the build computer, when that is a HyprDebian desktop of the estate domain.
- **Two FIDO2 keys** of the owner.
- **Sticks**: one for the live ISO; three for the offline vault (stick 1, stick 2 and the third one); a plain stick, partitioned and formatted, for public files and the encrypted exports. See [Offline vault](../HyprDebian/Offline%20vault.md).
- **The server**, with its disks empty, its firmware set to UEFI, and a monitor and keyboard for its console.

## 1. Build
On the build computer, in the root of this repository:
```
make iso
```

This builds every package into `build/` and the live ISO into `livecd/out/hyprdebian-live-amd64.iso`, see [Live cd](../Livecd/Overview.md). `hyprdebian-archive-keyring` is not built yet: its keyrings come from the vault session. Write the ISO to its stick:
```
sudo dd if=livecd/out/hyprdebian-live-amd64.iso of=/dev/sdX bs=4M status=progress oflag=sync
```

Copy onto the plain stick, in its root, from `build/both/`:
- `hd-qemu-kvm_<version>_all.deb`
- `hd-ca_<version>_all.deb`
- `hd-repo_<version>_all.deb`
- `hd-dashboard_<version>_all.deb`
- `hd-manager_<version>_all.deb`

and further:
- `vm/provision-vm.py`, `vm/vmcommon.py` and `vm/domain.xml.j2`, in a folder `vm`, and the ISO in `livecd/out/`, so the VMs can be provisioned on `metabunker`;
- `~/.ssh/id_ed25519.pub` of the build computer, as `upload_key.pub`.

Keep the build: the packages uploaded to `repo` in step 6 must be the ones on the ISO and the stick.

## 2. The vault session
On any computer booted from the ISO stick, with the network unplugged, such as the server before its installation. Follow [Offline vault](../HyprDebian/Offline%20vault.md), the sessions *Init* and *Repository keys* in one go:

1. [Start a session](../HyprDebian/Offline%20vault.md#starting-a-session) and [set up stick 1](../HyprDebian/Offline%20vault.md#setting-up-a-stick).
2. [Init](../HyprDebian/Offline%20vault.md#init) for the estate domain. Write down the fingerprint of the root and of the four ssh CA keys.
3. [The primary keys](../HyprDebian/Offline%20vault.md#the-primary-keys) of `repo` and `repo-dev`, with `hd-ca vault repo-init`.
4. With the plain stick at `/mnt/transfer`:
   ```
   sudo hd-ca vault anchors /mnt/vault /mnt/transfer/anchors
   sudo hd-ca vault export /mnt/vault /mnt/transfer
   sudo hd-ca vault repo-export /mnt/vault repo /mnt/transfer
   ```
   The anchors with both keyrings, `issuer.age` for `ca` and `repo-signing.age` for `repo`. Write each passphrase that `age` makes on a slip of its own, marked `ca` or `repo`. Add `repo-dev` the same way when the estate gets one.
5. [The paper copy](../HyprDebian/Offline%20vault.md#the-paper-copy), and [copy stick 1](../HyprDebian/Offline%20vault.md#copying-stick-1-to-a-new-stick) to stick 2.
6. [Close the offline vault](../HyprDebian/Offline%20vault.md#opening-and-closing-the-offline-vault) and shut the live system down.

Back on the build computer, build the keyring package from the anchors, see [hyprdebian-archive-keyring](../packages/hyprdebian-archive-keyring.md#building-the-package):
```
cp /media/<stick>/anchors/hyprdebian-archive-keyring.pgp /media/<stick>/anchors/hyprdebian-dev-archive-keyring.pgp packages/hyprdebian-archive-keyring/keys/
make -C packages/hyprdebian-archive-keyring deb
```

The keyrings are public. Commit them, so a later build, such as that of the build server, makes the same package.

## 3. The VM host
`metabunker` is installed and set up for VMs, without the estate.

1. Install it from the ISO stick with [part 1 of Installing and enrolling a new system](Installing%20and%20enrolling%20a%20new%20system.md#1-install): kernel `server`, `trixie` or `unstable`, the owner's login name, host name `metabunker`, FQDN `metabunker.<domain>`. Mirror the system on two disks when it has them.
2. Turn [Secure Boot](Installing%20and%20enrolling%20a%20new%20system.md#2-prepare-the-new-system) on, and note the host key of the banner for its enrolment in step 10.
3. Install `hd-qemu-kvm` from the plain stick: the new system has no HyprDebian source. Then let the owner manage the VMs:
   ```
   sudo mkdir -p /mnt/transfer
   sudo mount /dev/sdZ1 /mnt/transfer
   sudo apt-get install /mnt/transfer/hd-qemu-kvm_<version>_all.deb
   sudo usermod -a -G libvirt,kvm <user>
   install -D -m 0644 /etc/skel/.config/libvirt/libvirt.conf ~/.config/libvirt/libvirt.conf
   ```
   The wired interface becomes the port of `br0`, which may get another address from DHCP; see [hd-qemu-kvm](../packages/hd-qemu-kvm.md#the-bridge). Log in again for the groups.
4. Put the provisioning tool and the ISO where qemu, which runs as `libvirt-qemu`, can read them, and unmount the stick:
   ```
   sudo install -d /var/lib/libvirt/images/hyprdebian/livecd/out
   sudo cp -r /mnt/transfer/vm /var/lib/libvirt/images/hyprdebian/
   sudo cp /mnt/transfer/livecd/out/hyprdebian-live-amd64.iso /var/lib/libvirt/images/hyprdebian/livecd/out/
   sudo umount /mnt/transfer
   ```
5. Make the zvols of the VMs; the sizes are those of the test estate:
   ```
   sudo zfs create -p -V 20G rpool/vmdk/ca
   sudo zfs create -V 40G rpool/vmdk/repo
   sudo zfs create -V 20G rpool/vmdk/dash
   ```

A VM is provisioned with the tool of [VM provisioning](../VM/Provisioning.md), on `metabunker` itself:
```
python3 /var/lib/libvirt/images/hyprdebian/vm/provision-vm.py
```

Pick its zvol, 2 cpus, 4 GiB, the bridge `br0` and the graphics without a GPU. It boots the ISO. Its console is shown by `virt-manager` on another computer, such as the build computer:
```
virt-manager --connect qemu+ssh://<user>@metabunker.<domain>/system --show-domain-console <name>
```

The plain stick goes into a VM with *Add Hardware*, *USB Host Device* in `virt-manager`, while it is not mounted on `metabunker`; remove it there again when the step is done. Make the VMs start with `metabunker`:
```
virsh autostart <name>
```

## 4. The first manager
The manager has to exist before `ca`: `hd-ca init` takes the public keys of the managers.

1. Install the desktop of the owner from the ISO stick with [part 1 of Installing and enrolling a new system](Installing%20and%20enrolling%20a%20new%20system.md#1-install): suite `unstable`, which `hd-desktop` needs, kernel `desktop`, the owner's login name, FQDN `<host>.<domain>`. Turn [Secure Boot](Installing%20and%20enrolling%20a%20new%20system.md#2-prepare-the-new-system) on, and note the host key of the banner.
2. With the plain stick at `/mnt/transfer`, install `hd-manager` from it and make the manager key, see [Setting up a manager](../packages/hd-manager.md#setting-up-a-manager):
   ```
   sudo apt-get install /mnt/transfer/hd-manager_<version>_all.deb
   hd-manager key
   sudo cp ~/.ssh/hd-manager.pub /mnt/transfer/manager_keys
   ```
3. Copy the anchors into the home, and check their fingerprints against the ones written down in the vault session:
   ```
   cp -r /mnt/transfer/anchors ~/anchors
   openssl x509 -noout -fingerprint -sha256 -in ~/anchors/estate-root.pem
   ssh-keygen -l -f ~/anchors/host-ca.pub
   ssh-keygen -l -f ~/anchors/user-ca.pub
   ```
4. Set `manager_keys` and point `anchors` at that folder until the manager has enrolled itself:
   ```
   hd-config-update hd-manager '{"manager_keys": ["<the line of ~/.ssh/hd-manager.pub>"], "anchors": "/home/<user>/anchors"}'
   ```

## 5. ca
1. Provision the VM `ca` on `metabunker`, and install it from the ISO: kernel `vm`, the owner's login name, host name `ca`, FQDN `ca.<domain>`. Turn Secure Boot on.
2. On its console, with the plain stick passed through and mounted at `/mnt/transfer`, as in [Setting up ca](../packages/hd-ca.md#setting-up-ca-hd-ca-init):
   ```
   sudo apt-get install /mnt/transfer/hd-ca_<version>_all.deb
   sudo hd-ca init /mnt/transfer/issuer.age --manager-keys /mnt/transfer/manager_keys
   sudo hd-harden --ufw
   ```
   `age` asks for the passphrase of the slip `ca`. It prints `https://ca.<domain>/`.
3. Delete `issuer.age` from the plain stick, throw the slip away, and unmount the stick.

From the manager, check that the issuer answers, with the root alone:
```
curl --tlsv1.3 --cacert ~/anchors/estate-root.pem --fail -o /dev/null https://ca.<domain>/crl.pem
```

## 6. repo
1. Provision the VM `repo` and install it from the ISO: kernel `vm`, host name `repo`, FQDN `repo.<domain>`. Turn Secure Boot on, and note the host key of the banner.
2. On its console, with the plain stick at `/mnt/transfer`: install `hd-repo`, take the signing subkey, and let the build computer upload with its plain key until the enrolment, see [Setting up](../packages/hd-repo.md#setting-up) and [The signing subkeys](../packages/hd-repo.md#the-signing-subkeys):
   ```
   sudo apt-get install /mnt/transfer/hd-repo_<version>_all.deb
   sudo hd-repo-key import /mnt/transfer/repo-signing.age
   sudo install -o repo -g repo -m 0600 /mnt/transfer/upload_key.pub /var/lib/hd-repo/.ssh/authorized_keys
   ```
   `hd-repo-key import` asks for the passphrase of the slip `repo`, prints the fingerprint of the primary key and asks to type `yes` after comparing it with the one of the vault session. Delete `repo-signing.age` from the plain stick and throw the slip away.
3. On the build computer, upload every package of the build, the keyring package with them:
   ```
   make update-repo
   ```
   It asks for the host name: `repo.<domain>`. The first ssh to `repo` asks for its host key: compare it with the banner. Before its enrolment `repo` takes the plain key and runs `hd-repo-upload` as the command, see [Uploads](../packages/hd-repo.md#uploads). The repository now holds `hyprdebian-archive-keyring`, which the enrolment of every system installs.
4. On the manager, enrol `repo`, as in [part 3 of Installing and enrolling a new system](Installing%20and%20enrolling%20a%20new%20system.md#3-enrol):
   ```
   hd-manager enrol repo
   ```
   There is no dashboard yet, so the cross-check of the issuance log only says so. It ends with `repo` not hardened, as `key_handles` is empty: that is step 9.
5. On `repo`, open port 443, which every other enrolment needs for its `apt-get update`:
   ```
   sudo hd-harden --ufw
   ```

From then on `repo` takes uploads with an upload certificate alone; its `authorized_keys` is unused.

## 7. dash
1. Provision the VM `dash` and install it from the ISO: kernel `vm`, host name `dash`, FQDN `dash.<domain>`. Turn Secure Boot on, and note the host key of the banner.
2. Install `hd-dashboard` from the plain stick, so the enrolment issues the server certificate of the role at once:
   ```
   sudo apt-get install /mnt/transfer/hd-dashboard_<version>_all.deb
   ```
3. On the manager:
   ```
   hd-manager enrol dash
   ```
4. On `dash`, open port 443 at once: from now on every command of `hd-manager` but `key` and `jobs` checks the issuance log against the dashboard first, and stops when it cannot reach it.
   ```
   sudo hd-harden --ufw
   ```

`https://dash.<domain>/` shows the card of the issuance log; there are no systems on it yet.

## 8. The manager enrols itself
1. On the manager, over ssh to its own name:
   ```
   hd-manager enrol <manager>
   ```
   Compare the host key with its own banner. Then point `anchors` back at the default, `/etc/hyprdebian/ca`, which the enrolment filled:
   ```
   hd-config-update hd-manager '{"manager_keys": ["<the line of ~/.ssh/hd-manager.pub>"]}'
   ```
2. Upgrade it and install the desktop, from `repo` now, then reboot:
   ```
   sudo hd-up
   sudo apt install hd-desktop
   sudo hd-reboot
   ```
3. Make a key handle for each FIDO2 key, such as with `ssh-keygen -t ed25519-sk -f ~/.ssh/<key>`, and enrol both, see [enrol-key](../packages/hd-manager.md#enrol-key):
   ```
   hd-manager enrol-key ~/.ssh/<key>.pub <user>@<key name>
   hd-ssh-cert renew <key>
   hd-ssh-cert status
   ```
4. Put both key handles in `key_handles`:
   ```
   hd-config-update hd-manager '{"manager_keys": ["<the line of ~/.ssh/hd-manager.pub>"], "key_handles": ["~/.ssh/<key a>", "~/.ssh/<key b>"]}'
   ```

## 9. Harden and add the agents
`repo`, `dash` and the manager were enrolled before `key_handles`, and `ca` was never enrolled by a manager, so none of them is hardened, and running `enrol` again says there is nothing to enrol. Until tickets 49 and 50 are done, finish them by hand. Each `hd-harden --ssh` comes only after a login with the owner's certificate worked, as `enrol` would check:
```
ssh repo true
ssh -t repo sudo hd-harden --ssh
ssh dash true
ssh -t dash sudo hd-harden --ssh
sudo hd-harden --ssh
```

`ca` has no HyprDebian source and no keyring package. Copy the keyrings from the manager, link it to `repo` and install the keyring package and the agent, with the suite it was installed with:
```
scp /usr/share/keyrings/hyprdebian-archive-keyring.pgp /usr/share/keyrings/hyprdebian-dev-archive-keyring.pgp ca:
ssh -t ca sudo install -m 0644 hyprdebian-archive-keyring.pgp hyprdebian-dev-archive-keyring.pgp /usr/share/keyrings/
ssh -t ca sudo hd-link-repo --no-dev --suite <suite>
ssh -t ca sudo apt-get install hyprdebian-archive-keyring hd-agent
ssh ca true
ssh -t ca sudo hd-harden --ssh
```

Install the agent on `repo`, `dash` and the manager, and write `manager_keys` into every agent:
```
ssh -t repo sudo apt install hd-agent
ssh -t dash sudo apt install hd-agent
sudo apt install hd-agent
hd-manager push-keys all
```

Do this on the same day: the dashboard shows a certificate red when no system reports it a day after its issue. Secure Boot is on before the agent, as its first report pins the firmware keys, see [Firmware key pin](../packages/hd-dashboard.md#firmware-key-pin).

Harden the rest of `ca`, `repo`, `dash` and the manager, as in [Hardening](Installing%20and%20enrolling%20a%20new%20system.md#hardening):
```
ssh -t <host> sudo hd-harden --sysctl --modules --zfs --ufw
```

`ca`, `repo`, `dash` and the manager show on `https://dash.<domain>/`, and `hd-manager push-keys all` gives no warning of a difference between the issuance log and the dashboard.

## 10. metabunker and the rest
`metabunker` is now enrolled like any other system, from [part 3 of Installing and enrolling a new system](Installing%20and%20enrolling%20a%20new%20system.md#3-enrol) on, with the host key noted in step 3: `hd-manager enrol metabunker`, then the agent and the hardening. It is the trust boundary of the VMs on it: root there holds `ca`, `repo` and `dash`, see [Estate security](../HyprDebian/Estate%20security.md#what-runs-where).

Every other system follows [Installing and enrolling a new system](Installing%20and%20enrolling%20a%20new%20system.md). The roles that are left:
- **The build server**: a VM `build` with [hd-buildserver](../packages/hd-buildserver.md), enrolled with the package installed, so it gets its upload certificate.
- **`repo-dev`**: as `repo` in step 6, with `repo-dev-signing.age` from a vault session and `--dev` for the systems that use it. Its first packages come from the build server or `make update-repo` with an upload certificate.
- **More managers**: [Setting up a manager](../packages/hd-manager.md#setting-up-a-manager); their public keys go into `manager_keys` of every manager and the issuer, followed by `hd-manager push-keys all`.

## Afterwards
- Stick 2 goes to work on the next working day; the paper copy and the sealed vault passphrase to their places.
- Check the paper copy once, see [Checking the paper copy](../HyprDebian/Offline%20vault.md#checking-the-paper-copy).
- Back up `ca` off `metabunker` with `hd-backup-vm` of [hd-backup](../packages/hd-backup.md#backing-up-vms), so `ca` can be restored on another VM host when `metabunker` fails, see [When ca is down](../HyprDebian/Estate%20security.md#when-ca-is-down).
- Remove the VM tool and the ISO from `/var/lib/libvirt/images/hyprdebian` on `metabunker` when no more VMs are to be made, and the files of the build from the plain stick.
