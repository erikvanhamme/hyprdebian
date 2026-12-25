Installs the base system of HyprDebian on a computer or a VM, from the live ISO, with `hd-installer`: `hd-base`, the bootloader `hd-bootloader-txt` and the HyprDebian kernel of the kind it is asked for, `hd-kernel-desktop`, `hd-kernel-server`, `hd-kernel-vm` or `hd-kernel`. The new system has the Debian repositories alone, no HyprDebian repository, and nothing of the estate: the installer gives it no key and no anchor.

## Needs
- The [live ISO stick](Make%20a%20live%20ISO%20stick.md), built from the current packages. A VM boots the ISO by itself, see [Provision a VM](Provision%20a%20VM.md).
- The estate domain, the owner's login name, and the host name of the system, new in the estate.
- For a computer: its disks empty, or with nothing to keep, and its firmware set to UEFI.

## Steps
1. Boot the computer from the stick. The live system boots to a text console, logged in as `user`, password `live`. To install over ssh instead, find its address with `ip -br addr` and log in with `ssh user@<address>`.
2. Run the installer:
   ```
   sudo hd-installer
   ```
   It asks all its questions first and changes nothing on the disks before the last one, see [Questions](../../packages/hd-installer.md#questions). The answers that matter for the estate:

   | Question | Answer |
   | --- | --- |
   | Suite | `unstable` for a desktop or a laptop, which `hd-desktop` needs; `unstable` or `trixie` for a server. |
   | Kernel | `desktop`, `server` or `vm`, the kind of system; `complete` when unsure. |
   | User name | **The owner's login name**, the same as on the manager. The login certificate of the owner's FIDO2 key has the login name as its only principal, and `enrol` logs in under the name of the user who runs it. |
   | Password | The password of the user, and with encryption the passphrase of the pool. `enrol` logs in with it once. |
   | Host name | The name of the system in the estate, as in `hd-manager enrol <host>`. |
   | FQDN | `<host>.<domain>`, with **the estate domain**. The domain becomes the estate domain of the system, and enrolment refuses a system with another one. |

   For a VM, an [answers file](../../packages/hd-installer.md#answers-file) answers them without questions: `sudo hd-installer --answers <host>.json`.
3. When it fails, fix the cause and run `sudo hd-installer` again: it goes on where it stopped, see [When the installer fails](../../../Readme.md#when-the-installer-fails).
4. When it is done, take the stick out and reboot. With encryption, the boot asks for the passphrase of the pool.

## Done when
The system boots to the login prompt, with the banner of HyprDebian above it, and the owner logs in with the password.

See [hd-installer](../../packages/hd-installer.md) and `man 8 hd-installer`.
