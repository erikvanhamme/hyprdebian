---
name: hyprdebian-test-vm
description: How to test HyprDebian changes on the test vm and on the test estate of six VMs (ca, repo, dash, build, mgr, client) - start from a clean install in seconds, install from scratch with hd-installer, deploy packages, save and roll back states, run commands and take screenshots in the Hyprland session, measure package sizes. Use when a change to a package, the installer or the desktop has to be tried on a real system, or a change of 2.0 on an estate.
---

# Testing on the HyprDebian test vm

The test vm installs HyprDebian on a disk of its own from an installer system on its other disk, so
a test needs no live ISO. The test disk is a zvol on the host, and a snapshot of it brings back a
whole system, clean install or later state, in about 20 seconds. The tools are in `local-testvm/`;
run them from the root of the repository. Each tool prints only a short result, and the end of the
output when a step fails; the full output of a step is in `local-testvm/log/`. `--help` shows the
options. Only start a test when the owner asks, and test a set of changes once at the end, not every
step.

## The setup

- libvirt domain `debian13` on `qemu:///system`, with two zvols of the host:
  - `rpool/vmdk/installer` (vda): plain Debian trixie on ext4, host `test-installer`. ssh as the
    user with passwordless sudo. It has what the live cd has for `hd-installer` and the local
    repository `/srv/hyprdebian/repo`.
  - `rpool/vmdk/test` (vdb): HyprDebian, host `test`, the answers of `local-testvm/test.json`
    (in `.gitignore`; `test.json.example` shows it without the password). The user has sudo with
    a password.
- Firmware without Secure Boot, no serial port (with a serial console plymouth falls back to text),
  3D acceleration on the GPU of the host (virgl).
- Reach both by host name, never by IP. The owner allows shutting down and redefining the vm.

## The tools

| Tool | What it does |
| --- | --- |
| `zvol-snapshot.py save\|rollback\|destroy\|list <name> [--boot-test] [--wait session]` | Snapshots of the whole test disk on the host; shuts the vm down first. |
| `install-test.py [--no-update] [--no-desktop]` | Installs from scratch and saves the snapshots `clean` and, with hd-desktop, `clean-desktop`. |
| `deploy-test.py <package dir\|.deb>... [--no-build]` | `make <package>`, copies the packages and those of `build/` they depend on to `test`, installs them; prints the versions. |
| `ssh-test [--sudo] [--session] [--hx] '<command>'` | ssh to `test`, with the key or the password; see below. |
| `shot-test [--scale 0.5] <file.png>` | Screenshot of the Hyprland session with grim; turns a screen that is off on first. |
| `boot-vm.py installer\|test [--wait ssh\|session\|none]` | Boots the vm from that disk and waits for ssh. |
| `wait-test.py installer\|test\|session` | Waits until the system answers ssh, or the session hyprctl. |
| `update-installer-vm.py` | `make all`, the local repository on the installer system, and `hd-installer` from it. |
| `test-snapshot.py save\|rollback\|list <name>` | Snapshots of the pool inside the test system, from the installer system; slower than `zvol-snapshot.py`. |
| `type-test-password.py` | Types the password and Enter on the console, as for hyprlock. |
| `usb-test.py attach vfat\|exfat\|ext4`, `detach`, `status` | Attaches a 64 MiB image with one partition labelled `HDTEST` to the running vm as a USB stick (`/dev/sdX`, `TRAN=usb`; QEMU never gives `HOTPLUG=1`); `detach` pulls it, as without an unmount. ext4 has `/suid-id`, a setuid-root copy of `id`, to show that a mount ignores setuid. |
| `dep-weights.py`, `missing-recommends.py` | On `test`: what each dependency costs; the recommends that are not installed. |

`ssh-test` options, before the command:
- `--sudo`: the command gets a function `sudo` that gives sudo the password:
  `ssh-test --sudo 'sudo systemctl restart x && sudo journalctl -u x -n 20'`. It is a function of
  the shell that runs the command, so put `sh -c '...'` after `sudo`, not around it. stdin still
  reaches the command, but not a program run with `sudo`.
- `--session`: `XDG_RUNTIME_DIR`, `DBUS_SESSION_BUS_ADDRESS`, `WAYLAND_DISPLAY` and
  `HYPRLAND_INSTANCE_SIGNATURE` of the Hyprland session are set: `hyprctl clients -j`,
  `systemctl --user --failed`, `journalctl --user`.
- `--hx`: starts the command as a program in the session: `ssh-test --hx 'uwsm app -- kitty'`.

## A test run

1. Start clean: `python3 local-testvm/zvol-snapshot.py rollback clean-desktop --boot-test --wait session`
   (`clean` is the system as `hd-installer` leaves it, without hd-desktop). When the change is in
   `hd-installer` or in what it installs, install from scratch instead:
   `python3 local-testvm/install-test.py` (about 10 minutes; run it in the background). It saves
   new snapshots `clean` and `clean-desktop`.
2. Put the change on it: `python3 local-testvm/deploy-test.py hd-desktop hd-base`.
3. Check it with `ssh-test` and `shot-test`.
4. Before a step that is hard to undo, `zvol-snapshot.py save <name>`; roll back to it instead of
   starting again.

Snapshots of the zvol go back in a line: a rollback to a snapshot with newer ones refuses unless
`--destroy-newer`, which destroys them, so a rollback to `clean` loses `clean-desktop`.
Destroying a snapshot, rolling back past newer ones and replacing `clean` need the zfs permissions
destroy and mount on `rpool/vmdk/test`; the owner gives them, see the head of `zvol-snapshot.py`.

## Running a test in a subagent

A run with long output or long waits, such as an installation, a deploy with many checks, or a
size measurement, goes to the agent `hyprdebian-test-runner` on a cheaper model. A run the owner
asked for may go there without asking again; a check of two or three commands is quicker inline.
The brief gives:

- the start state: the snapshot to roll back to, or an installation from scratch;
- each step as the exact command, with the quoting of `ssh-test` worked out, and what it should
  give;
- what to collect: the output, lines or values, and the screenshots to take, with file names;
- the steps that destroy snapshots that it may run, when there are any.

It reports each step, the first failure and the data word for word. Read the screenshots it names
yourself, and decide yourself what the results mean and what comes next.

## The test estate

Six VMs on `qemu:///system` for the tickets of the Estate CA (2.0), apart from the live estate and
from `debian13`, which stays as it is. `ca`, `repo`, `dash`, `build`, `mgr` (with hd-desktop) and
`client`, each a libvirt domain `v2dot0-test-<name>` on a sparse zvol
`rpool/vmdk/v2dot0-test-<name>`, host name `<name>.hdtest.internal`. 2 vCPUs, 20 GB, 4 GB RAM;
`repo` 40 GB; `build` 14 vCPUs pinned to host cores 1–7 as 7 cores × 2 threads, 512 GB, 32 GB
RAM. Every VM and its qemu threads stay off core 0 (host CPUs 0 and 8). The constants are in
`local-testvm/testestate.py`.

- **Network** `v2dot0-test-net`, NAT, `10.29.0.0/24`; its dnsmasq gives each VM a fixed address
  and its name, answers the domain of the live estate with NXDOMAIN, forwards no plain names and
  ignores the `/etc/hosts` of the host. The nwfilter `v2dot0-test-no-lan` drops what the VMs send to
  the LAN of the host: they reach the internet, not the live `repo` or `dash`.
- **The host does not resolve `hdtest.internal`.** The tools reach the VMs through
  `local-testvm/estate/ssh_config`, which they write: `ssh -F local-testvm/estate/ssh_config repo`
  works too. A page of a VM is reached from a VM, such as `curl` on `dash`, not from the host.
- **Answers** in `local-testvm/estate.json` (in `.gitignore`; `estate.json.example` shows it):
  `answers` for all VMs, and per VM in `vms` what differs. The user has sudo with the password.
- **Installation:** each VM boots a clone of the installer disk of debian13, the snapshot
  `rpool/vmdk/installer@v2dot0-test`, as its second disk, which gets the packages of
  `local-testvm/estate/v1-debs` and installs with hd-installer; the clone is destroyed afterwards.
  The five VMs install at the same time.
- **The 1.x baseline**, snapshot `v1` of every VM but `ca`: the packages of `estate/v1-debs`, the
  1.x packages that `estate.py freeze-v1` copied from `build/` (1.148, before any 2.0 build).
  `repo` runs hd-repo with its own 1.x repository key and every VM is linked to it with
  `hd-link-repo` (the user of each VM has a key of its own that `repo` takes); `dash` runs
  hd-dashboard, every VM runs hd-agent reporting to it; `mgr` has hd-desktop and hd-manager
  (`url` set, no manager key yet); `build` has hd-buildserver, its key in the `authorized_keys` of
  `repo@repo`, its timer as installed. Every system shows `bad` on the dashboard: the VMs have no
  Secure Boot. `clean` is the snapshot right after hd-installer.
- **`ca`** has no system: the snapshot `empty` of its blank disk, and an empty CD drive (`sda`) that
  boots after the disk, for the 2.0 ISO.
- **The 2.0 estate**, snapshot `enrolled` of all six, from the rehearsal of the move from 1.x: every VM at 2.25,
  enrolled and hardened, with `hd-archive-keyring` 1 of the test vault, `mgr` with the manager key
  (its passphrase, and those of the exports, in `estate/run47-b/passphrases.txt`) and in
  `key_handles` the handles of the owner's two real FIDO2 keys, `id_ed25519_sk` and
  `id_ed25519_sk_b`: a login from `mgr` needs the owner's touch, one from the host the certificate
  below. Start a test of 2.x from there instead of enrolling again. Snapshot `b-steps1-5`: `ca`
  set up, `repo` and `mgr` at 2.25, nothing imported or enrolled yet, the rest at 1.x.
- **Test vault:** `local-testvm/vault/` (in `.gitignore`) stands in for the LUKS sticks. Never the
  real vault or a real stick.
- **Logins after `hd-harden --ssh`:** a hardened VM takes certificates alone, so `estate.py ssh`
  and `estate.py start`, which waits for ssh with the key of the tools, no longer get in (`start`
  waits forever). Sign a login certificate for a key of the host with the user CA of the test vault,
  `ssh-keygen -s local-testvm/vault/user-ca -I rsq@host-tool -n rsq -V -5m:+30d key.pub`, and
  use `ssh -F local-testvm/estate/ssh_config -o CertificateFile=key-cert.pub -i key <vm>`; boot
  with `virsh -c qemu:///system start v2dot0-test-<vm>` and wait for that ssh. ufw `limit` on
  22 resets quick reconnects ("kex_exchange_identification: Connection reset"): wait and retry.
- **Moving clocks:** after a test with the clocks moved forward, the apt lists of each VM hold an
  `InRelease` with a later `Date`, and apt keeps it and ignores the newer one: remove
  `/var/lib/apt/lists/repo.hdtest.internal_*` and run `apt-get update` again; `repo` signs again
  with `hd-repo-update --sign-only`.
- **Uploads after the enrolment of `repo`:** `repo` takes only upload certificates and runs only
  `hd-repo-upload`, so `estate.py ssh --user repo` no longer works. For a test, sign one for a key
  of the host with the user CA of the test vault, as the issuer does:
  `ssh-keygen -s local-testvm/vault/user-ca -I rsq@test -n hd-repo-upload -V -5m:+1h -O clear key.pub`,
  then `ssh -F local-testvm/estate/ssh_config -o CertificateFile=key-cert.pub -i key repo@repo
  hd-repo-upload list unstable`. A key with `-n <login>` makes a login certificate, which `repo`
  refuses.
- **Repository keys:** `hd-ca vault repo-init local-testvm/vault` gives the test vault the keys of
  `repo` and `repo-dev` and `hd-archive-keyring` 1; `vault anchors` writes the `.deb` of the
  keyring package, `vault repo-export` the export for `repo` with the package inside and next to
  it, which `repo` takes with `sudo hd-repo-key import` before its enrolment; the import adds the
  package to both suites. The keyring package is the `.deb` of the vault, never built anew: each `repo-subkey` or `repo-revoke` on the test vault makes the next version. A
  test vault whose repository keys were made before hd-ca 0.5 has no package: make it again; an
  export of before hd-ca 0.6 has no package, which `hd-repo-key import` refuses.
  Before a client is enrolled, `repo` needs 2.x, an enrolment and `sudo hd-harden --ufw`: the ufw
  of 1.x lets only 22 and 80 in, so apt of the client cannot reach 443.
- **Permissions:** the owner gives them once; `estate.py` prints the commands when one is missing:
  `zfs allow -u $USER create,clone,mount,volsize rpool/vmdk`, create-time
  `zfs allow -c destroy,snapshot,rollback,mount rpool/vmdk` (so the tools destroy only what they
  made), once the zvols exist `zfs allow -d -u $USER destroy,mount rpool/vmdk/v2dot0-test-<vm>` for
  each VM (the create-time permissions do not cover the snapshots, which `reset --destroy-newer`
  destroys), and the snapshot `rpool/vmdk/installer@v2dot0-test` with debian13 shut off.

| `local-testvm/estate.py ...` | What it does |
| --- | --- |
| `install` | From scratch: network, zvols, domains, the five installs, `clean`, the baseline with its checks (`ssh` and `apt-get update` from `mgr` to `repo`, the systems on the dashboard), `v1`. About 9 minutes (5 the installs, 4 the baseline); run it in the background. Destroys the old snapshots of the VMs. |
| `install client [--no-baseline]` | Only those VMs, and `clean`. |
| `reset [--no-boot] [--destroy-newer]` | Every VM back to `v1`, `ca` to `empty`, and boots all but `ca`: about 20 seconds until ssh answers. |
| `save\|rollback\|destroy <snapshot> [vm...]` | Snapshots of one VM or all, shut down first; `rollback` takes `--destroy-newer` and `--boot`. |
| `list [vm...]`, `status` | The snapshots; the state, address and snapshots of each VM. |
| `start\|stop [vm...]` | Boots and waits for ssh (without names, all but `ca`), or shuts down. |
| `deploy <vm> <package dir\|.deb>... [--no-build] [--no-deps] [--update]` | As `deploy-test.py`, to a VM. |
| `ssh [--sudo] [--user <user>] <vm> ['<command>']` | As `ssh-test`; `--user repo` for uploads to a `repo` that is not enrolled. |
| `setup`, `freeze-v1` | The network, zvols and domains alone; copying the 1.x packages again. |

The ISO goes into `ca` with `virsh -c qemu:///system change-media v2dot0-test-ca sda <iso>
--insert --config`; qemu runs as `libvirt-qemu` and must be able to read the file.

## Check a desktop

- Keys: `virsh -c qemu:///system send-key debian13 KEY_ESC`; the lock screen with
  `type-test-password.py`.
- `virsh screenshot` does not work while the vm renders on the GPU, but it does for the boot and
  the console when the vm runs without one.
- Look at screenshots at `--scale 0.5` unless a detail needs the full size.

## Measure size

On `test`: `dpkg-query -W -f '${Installed-Size}\n' | awk '{s+=$1} END {print s/1024 " MiB in " NR " packages"}'`,
`sudo zfs list rpool/hyprdebian` for the disk, `dep-weights.py` and `missing-recommends.py` for the
why. Compare with and without recommends with `apt-get -s install [-o APT::Install-Recommends=true]`.

## Pitfalls

- `virsh reset` right after a change to the ESP, such as a new UKI, can lose it: the ESP is vfat
  and not written back yet. Run `sudo sync` on `test` first.
- To reach a recovery row: `virsh reset`, then `KEY_DOWN` every 0.25 s for 10 s, which stops the
  timeout of the boot menu on the recovery row, then `KEY_ENTER`. The console of the initrd can only
  be screenshotted with the vm defined without 3D acceleration (`virtio-vga`, no `egl-headless`);
  keep its XML and define it again afterwards.

- Measure with `apt-get -s`: `apt-get install --assume-no` does not ask, and so installs, when a
  package needs nothing else.
- `pkill -f '<pattern>'` over ssh also matches the shell that runs it; use `pkill -x <name>`, a
  PID, or a pattern like `'titl[e] x'` that does not match itself.
- `test-snapshot.py` keeps the ESP of a state as a tar on the installer disk, which a zvol rollback
  of the test disk does not bring back; its states can only be trusted until the next zvol rollback.
  A new installation makes the pool again, and its snapshots are gone.
- Mounting the test pool under `/mnt` on the installer system: timesyncd, udevd and logind keep a
  copy of the mounts and the export fails; make `/mnt` private first, or restart them.
- plymouthd started by hand keeps the ssh session open; run it detached, and stop it with
  `plymouth quit`.
- Only `hd-installer` goes on the installer system; every other package goes on `test`.
