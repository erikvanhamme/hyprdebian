## Introduction
This procedure takes a computer, or a vm, from an empty disk to a HyprDebian 2.x system that is a full member of the estate: it has its machine and host certificates, takes updates from `https://repo.<domain>/`, reports to the dashboard and lets the owner in with a FIDO2 key alone.

It has four parts:
1. [Install](#1-install) the base system from the live ISO.
2. [Prepare](#2-prepare-the-new-system) the new system on its console.
3. [Enrol](#3-enrol) it from a manager.
4. [Finish](#4-finish) it: upgrade it, add the agent, the desktop or a role, and harden the rest.

The same steps enrol a system that was installed again: use `hd-manager enrol <host> --replace` in part 3. A system of 1.x is enrolled the same way, from part 2 on; `enrol` upgrades it to 2.x with `hd-up`, and the reboot is left to the owner.

Setting up a new estate, with `ca`, `repo`, `dash` and the first manager, is another procedure: see [New Estate](New%20Estate.md).

The details of each command are in its man page and in the pages linked below.

## Before you start
- **A manager** that works: `hd-manager` set up with its manager key, `manager_keys` and `key_handles`, see [Setting up a manager](../packages/hd-manager.md#setting-up-a-manager). Its own enrolment is done, so its anchors are in `/etc/hyprdebian/ca`.
- **`ca` and `dash` are up.** Every enrolment asks the issuer on `ca`, and checks its issuance log against the dashboard first; with either one down, `enrol` stops before it signs anything, see [The cross-check of the issuance log](../packages/hd-manager.md#the-cross-check-of-the-issuance-log).
- **A FIDO2 key of the owner** that is enrolled with `hd-manager enrol-key` and has a login certificate on the manager (`hd-ssh-cert status`). Without one, the new system is enrolled but not hardened, see [Not hardened](#not-hardened).
- **A host name** that is new in the estate. A name that still holds valid certificates is refused, unless `--replace`.
- **DNS** that resolves `<host>.<domain>` to the new system, or its address at hand for `--address`. ssh to the system by name, after the enrolment, needs the DNS entry.
- **The live ISO**, built with `make iso` from the current packages, on a USB stick, see [Live cd](../Livecd/Overview.md). For a vm, see [VM provisioning](../VM/Provisioning.md), which boots it from the ISO.

## 1. Install
1. Boot the computer from the stick. The live system boots to a text console, logged in as `user`, password `live`. To install over ssh instead, find its address with `ip -br addr` and log in with `ssh user@<address>`.
2. Run the installer:
   ```
   sudo hd-installer
   ```
   It asks all its questions first and changes nothing on the disks before the last one, see [Questions](../packages/hd-installer.md#questions). The answers that matter for the estate:

   | Question | Answer |
   | --- | --- |
   | Suite | `unstable` for a desktop or a laptop, which `hd-desktop` needs; `unstable` or `trixie` for a server. |
   | Kernel | `desktop`, `server` or `vm`, the kind of system; `complete` when unsure. |
   | User name | **The owner's login name**, the same as on the manager. The login certificate of the owner's FIDO2 key has the login name as its only principal, and `enrol` logs in under the name of the user who runs it. |
   | Password | The password of the user, and with encryption the passphrase of the pool. `enrol` logs in with it once. |
   | Host name | The name of the system in the estate, as in `hd-manager enrol <host>`. |
   | FQDN | `<host>.<domain>`, with **the estate domain**. The domain becomes the estate domain of the system, and enrolment refuses a system with another one. |

   For a vm, an [answers file](../packages/hd-installer.md#answers-file) answers them without questions: `sudo hd-installer --answers <host>.json`.
3. When it fails, fix the cause and run `sudo hd-installer` again: it goes on where it stopped, see [When the installer fails](../../Readme.md#when-the-installer-fails).
4. When it is done, take the stick out and reboot. With encryption, the boot asks for the passphrase of the pool.

The new system has the Debian repositories alone, no HyprDebian repository, and nothing of the estate: the installer gives it no key and no anchor.

## 2. Prepare the new system
On the console of the new system:

1. **Note the host key.** The banner above the login prompt shows it:
   ```
   HyprDebian <version> · <suite> · tty1
   Host key SHA256:<43 characters> (ED25519)
   ```
   `enrol` asks to compare it with what it finds over the network. Read it on the console itself, never over ssh: that is the one check that the system `enrol` talks to is this one.
2. **Secure Boot**, on a computer that boots with UEFI. Do this before the agent is installed in part 4: the dashboard pins the firmware keys of the first report with Secure Boot on, and any change after that is red until `hd-dashboard forget <host>`. The keys were generated at the installation; put the firmware in setup mode, then:
   ```
   sudo hd-secboot --store
   sudo hd-secboot --enable
   ```
   Reboot and check with `hd-secboot --status`. A graphics card or another device whose option ROM must load needs its hash in db, see [Option ROMs](../packages/hd-secboot.md#option-roms). See [Enrolling the keys](../packages/hd-secboot.md#enrolling-the-keys).
3. **Check the network**: the system must reach the manager over ssh, and `ca` and `repo` over HTTPS. The installer allowed ssh in the firewall.

## 3. Enrol
On the manager, as the owner, not as root:
```
hd-manager enrol <host>
```

With `--address <address>` when DNS does not know the system yet, and with `--dev` to link it to `https://repo-dev.<domain>/` instead of `repo`. See [Enrolment](../packages/hd-manager.md#enrolment) for every step.

It asks, in this order:
1. **The host key.** It shows the fingerprint that `ssh-keyscan` found. Compare the whole string with the banner of part 2 and type `yes`. Anything else stops it with nothing changed.
2. **The password** of the user on the new system, once, for the ssh login; and the password for sudo when sudo asks.
3. **The summary**: the full name, the roles found from the installed packages, the version of HyprDebian and the fingerprint of each new key, made on the system itself, and what the issuer already holds for the name. Type `yes` to sign the request with the manager key, which asks for its passphrase, and send it to the issuer.
4. **A touch of the FIDO2 key**, for the login with the owner's certificate. Only when that login works does `enrol` run `hd-harden --ssh` on the system, after which it takes certificates of the user CA alone: no password and no `authorized_keys`.

It ends with `Enrolled <host>.<domain>.` The system now has the anchors in `/etc/hyprdebian/ca`, its machine certificate and host certificate, the ssh config of the estate, the timers that renew its certificates and fetch the revocation lists, and its apt source on `https://repo.<domain>/` with `hyprdebian-archive-keyring` installed.

Check it from the manager:
```
ssh <host> hd-cert-renew --status
ssh <host> hd-revocation-fetch --status
ssh <host> hd-link-repo
ssh <host> hd-harden
```

The first ssh to the host costs a touch of the FIDO2 key; no `known_hosts` entry is asked for, as the host certificate proves the host.

## 4. Finish
### Upgrade
The packages of the live ISO may be older than those of the repository. Bring the system up to date, and reboot when it says so:
```
ssh -t <host> sudo hd-up
ssh <host> hd-reboot-check
```

### The agent
Every system that is managed gets `hd-agent`, which reports to the dashboard and runs the jobs of the managers, see [hd-agent](../packages/hd-agent.md). Install it, then have the manager write `manager_keys` into its settings, as the enrolment wrote them only into the packages that were installed then:
```
ssh -t <host> sudo apt install hd-agent
hd-manager push-keys <host>
```

The first report goes out within 15 minutes; to send it now:
```
ssh -t <host> sudo systemctl start hd-agent.service
```

The system then shows on `https://dash.<domain>/`, without anything to register there. With Secure Boot on, that first report pins its firmware keys.

### A desktop or a laptop
Install the desktop, and `hd-laptop` on a laptop, then reboot:
```
ssh -t <host> sudo apt install hd-desktop
ssh -t <host> sudo hd-reboot
```

`enrol` copies the owner's FIDO2 key handles only to a system that has `hd-desktop` at its enrolment, which a new install cannot have yet. Copy each key handle of `key_handles` from the manager, and have the new desktop get their login and upload certificates:
```
ssh <host> install -d -m 0700 .ssh
scp ~/.ssh/<key> ~/.ssh/<key>.pub <host>:.ssh/
ssh <host> hd-ssh-cert renew <key>
ssh <host> hd-ssh-cert status
```

From then on the user timer of `hd-ssh-cert` renews them, see [The owner's ssh certificates](../packages/hd-desktop.md#the-owners-ssh-certificates). Firefox trusts the estate root by itself, see [The estate root in Firefox](../packages/hd-desktop.md#the-estate-root-in-firefox).

### A role
A system that serves the estate as `repo`, `repo-dev`, `dash` or the build server gets the certificates of its role when the package of the role is installed at its enrolment. Install the package, set it up as its page says, and enrol the system again: `enrol` then asks only for the identities of the new role, without new machine or host keys.
```
ssh -t <host> sudo apt install <hd-repo | hd-dashboard | hd-buildserver>
hd-manager enrol <host>
```

See [hd-repo](../packages/hd-repo.md), [hd-dashboard](../packages/hd-dashboard.md) and [hd-buildserver](../packages/hd-buildserver.md). A manager is set up as in [Setting up a manager](../packages/hd-manager.md#setting-up-a-manager); its public key goes into `manager_keys` of every manager, followed by `hd-manager push-keys all`. `ca` gets its certificates from `hd-ca init`, not from `enrol`; `hd-manager enrol ca` afterwards only does the rest of the enrolment, see [New Estate](New%20Estate.md#9-harden-and-add-the-agents).

### Hardening
`enrol` hardened ssh. Harden the rest, and check the state of each part:
```
ssh -t <host> sudo hd-harden --sysctl --modules --zfs --ufw
ssh -t <host> sudo hd-harden
```

`--ufw` lets ssh in from the local IPv4 networks alone. A recovery password for the recovery rows of the boot menu is optional, and asked for on the terminal:
```
ssh -t <host> sudo hd-harden --recpwd
```

See [hd-harden](../packages/hd-base.md#hd-harden).

## When something goes wrong
### enrol stopped
- **Before the summary was signed**, as with a refused host key, a failed login, a wrong host name or estate domain on the system, or a failed cross-check of the issuance log: nothing was sent to the issuer and the system is as it was. Fix the cause and run `hd-manager enrol <host>` again.
- **After the issuer issued the certificates**, when the system could not install them: run `hd-manager enrol <host> --replace`, which makes every key new and cuts off the ones just issued.
- **After the installation**, at `apt-get update`, the keyring package, `hd-ssh-cert` or the login with the certificate: the system is enrolled. Fix the cause, which `enrol` names, and run `hd-manager enrol <host>` again: it holds every certificate, so `enrol` sends nothing to the issuer and does the rest again.

### Not hardened
`enrol` hardens ssh only after a login with the owner's certificate worked. With an empty `key_handles`, or without a certificate `<key>-cert.pub` of a key handle on the manager, it says the system is not hardened and the password login stays. Get the certificate on the manager with `hd-ssh-cert renew <key>`, and run `enrol` again:
```
hd-manager enrol <host>
```

The system holds every certificate already, so `enrol` makes no keys and sends nothing to the issuer; it goes on with the rest of the enrolment, and runs `hd-harden --ssh` once the login with the certificate works.

### The host key is in the host KRL
The name was cut off before, and the old host key counts as compromised. Install the system again, or make a new host key on its console as `enrol` shows, and enrol it with `--replace`. See [cut-off](../packages/hd-manager.md#cut-off).

### ca or dash is down
Nothing can be enrolled while `ca` is down; while `dash` is down, or its check of the issuance log disagrees with `ca`, `enrol` stops before it signs. See [When ca is down](../HyprDebian/Estate%20security.md#when-ca-is-down).
