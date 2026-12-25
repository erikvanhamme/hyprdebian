Installs `hd-desktop`, the Hyprland desktop, on an enrolled desktop or laptop, and `hd-laptop` on a laptop, and gives it the owner's FIDO2 key handles with their login and upload certificates.

## Needs
- The system [enrolled](Enrol%20a%20system.md), installed with the suite `unstable`, which `hd-desktop` needs.
- On the manager, the key handles of `key_handles`, see [Enrol the FIDO2 keys of the owner](Enrol%20the%20FIDO2%20keys%20of%20the%20owner.md).

## Steps
1. On the system, on its console or with `ssh -t <host>` from the manager, install the desktop, and `hd-laptop` too on a laptop, then reboot:
   ```
   sudo apt install hd-desktop
   sudo hd-reboot
   ```
2. On the manager, copy each key handle of `key_handles` to the system. `enrol` copies them only to a system that has `hd-desktop` at its enrolment, which a new install cannot have yet:
   ```
   ssh <host> install -d -m 0700 .ssh
   scp ~/.ssh/<key> ~/.ssh/<key>.pub <host>:.ssh/
   ```
3. Have the system get their login and upload certificates, for each key:
   ```
   ssh <host> hd-ssh-cert renew <key>
   ssh <host> hd-ssh-cert status
   ```

On the first manager, whose keys have no handles yet, leave out steps 2 and 3: [Enrol the FIDO2 keys of the owner](Enrol%20the%20FIDO2%20keys%20of%20the%20owner.md) makes them there.

## Done when
The system boots into Hyprland, and `hd-ssh-cert status` shows a valid login and upload certificate for each key. From then on the user timer of `hd-ssh-cert` renews them, see [The owner's ssh certificates](../../packages/hd-desktop.md#the-owners-ssh-certificates). Firefox trusts the estate root by itself, see [The estate root in Firefox](../../packages/hd-desktop.md#the-estate-root-in-firefox).

See `man 1 hd-ssh-cert`.
