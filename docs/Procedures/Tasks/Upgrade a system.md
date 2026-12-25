Brings a system up to date from the repository of the estate with `hd-up` of `hd-base`, after a ZFS snapshot, and reboots it when it needs it. The packages of the live ISO may be older than those of the repository.

## Needs
- The system [enrolled](Enrol%20a%20system.md), with its source on `https://repo.<domain>/`.

## Steps
1. On the system, on its console or with `ssh -t <host>` from the manager, upgrade it:
   ```
   sudo hd-up
   ```
2. Check whether it needs a reboot, as after a new kernel:
   ```
   hd-reboot-check
   ```
3. When it says so, reboot:
   ```
   sudo hd-reboot
   ```

## Done when
`hd-up` ended without an error, and `hd-reboot-check` says no reboot is needed.

See [hd-up](../../packages/hd-base.md#hd-up) and `man 1 hd-up`.
