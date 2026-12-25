Enrols the Secure Boot keys of a new system in its firmware and turns Secure Boot on. `hd-secboot` of `hd-base` generated the keys at the installation. Do this before the agent is installed: the dashboard pins the firmware keys of the first report with Secure Boot on, and any change after that is red until `hd-dashboard forget <host>`.

## Needs
- The system [installed](Install%20a%20system%20from%20the%20live%20ISO.md), on a computer or VM that boots with UEFI.
- The firmware in setup mode. On a computer, set it in the firmware setup, as its manual says. A VM of [Provision a VM](Provision%20a%20VM.md) starts in setup mode.

## Steps
1. On the system, store the keys in the firmware and turn Secure Boot on:
   ```
   sudo hd-secboot --store
   sudo hd-secboot --enable
   ```
2. Reboot, and check:
   ```
   hd-secboot --status
   ```

A graphics card or another device whose option ROM must load needs its hash in db, see [Option ROMs](../../packages/hd-secboot.md#option-roms).

## Done when
`hd-secboot --status` shows Secure Boot on, with the keys of the system.

See [Enrolling the keys](../../packages/hd-secboot.md#enrolling-the-keys) and `man 8 hd-secboot`.
