Takes a computer, or a VM, from an empty disk to a HyprDebian 2.x system that is a full member of the estate: it has its machine and host certificates, takes updates from `https://repo.<domain>/`, reports to the dashboard and lets the owner in with a FIDO2 key alone. Setting up a new estate, with `ca`, `repo`, `dash` and the first manager, is another procedure: [New Estate](New%20Estate.md).

The same steps enrol a system that was installed again, with `hd-manager enrol <host> --replace` in step 4. A system of 1.x is enrolled the same way, from step 2 on; `enrol` upgrades it to 2.x with `hd-up`, and the reboot is left to the owner.

Have at hand: a manager that works, enrolled itself, with `ca` and `dash` up; a FIDO2 key of the owner with a login certificate on the manager; a host name that is new in the estate; DNS that resolves `<host>.<domain>`, or the address of the system; and a [live ISO stick](Tasks/Make%20a%20live%20ISO%20stick.md) of the current packages, or for a VM a [provisioned VM](Tasks/Provision%20a%20VM.md). [Enrol a system](Tasks/Enrol%20a%20system.md#needs) lists what each is for.

1. Install the base system from the live ISO with `hd-installer`, which installs `hd-base` and the kernel package of the kind of system: [Install a system from the live ISO](Tasks/Install%20a%20system%20from%20the%20live%20ISO.md).
2. Note the host key on its console: [Note the host key](Tasks/Note%20the%20host%20key.md).
3. On a computer that boots with UEFI, turn Secure Boot on with `hd-secboot`, before the agent: [Turn Secure Boot on](Tasks/Turn%20Secure%20Boot%20on.md).
4. Enrol it from the manager with `hd-manager`: [Enrol a system](Tasks/Enrol%20a%20system.md).
5. Bring it up to date from the repository with `hd-up`: [Upgrade a system](Tasks/Upgrade%20a%20system.md).
6. Install `hd-agent`, which reports to the dashboard: [Install the agent](Tasks/Install%20the%20agent.md).
7. On a desktop or a laptop, install `hd-desktop`, and `hd-laptop` on a laptop, and give it the owner's FIDO2 keys: [Install the desktop](Tasks/Install%20the%20desktop.md).
8. On a system that serves the estate, add the package of its role, `hd-repo`, `hd-dashboard` or `hd-buildserver`: [Add a role](Tasks/Add%20a%20role.md).
9. Harden the rest with `hd-harden`: [Harden a system](Tasks/Harden%20a%20system.md).
