Hardens the rest of an enrolled system with `hd-harden` of `hd-base`: `enrol` hardened ssh; this hardens the kernel, the modules, the home datasets and the firewall, and shows the state of each part.

## Needs
- The system [enrolled](Enrol%20a%20system.md), with the package of its role installed.

## Steps
1. On the system, on its console or with `ssh -t <host>` from the manager, harden it:
   ```
   sudo hd-harden --sysctl --modules --zfs --ufw
   ```
   `--ufw` lets ssh in from the local IPv4 networks alone, and port 443 for the role of the system.
2. Check the state of each part:
   ```
   sudo hd-harden
   ```
3. A recovery password for the recovery rows of the boot menu is optional. It asks for it on the terminal:
   ```
   sudo hd-harden --recpwd
   ```

## Done when
`hd-harden` shows `on` for ssh, sysctl, modules, zfs and ufw.

See [hd-harden](../../packages/hd-base.md#hd-harden) and `man 8 hd-harden`.
