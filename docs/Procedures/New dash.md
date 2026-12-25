Makes the VM `dash` of a new estate: the dashboard, enrolled with its server certificate, so the cross-check of the issuance log runs from then on.

Have at hand: `vmhost` of [New VM host](New%20VM%20host.md); `ca` of [New ca](New%20ca.md), `repo` of [New repo](New%20repo.md) and the manager of [New first manager](New%20first%20manager.md); the plain stick of [Build for a new estate](Build%20for%20a%20new%20estate.md).

1. Make the zvol of `dash`, 20G, and provision the VM on `vmhost`: [Provision a VM](Tasks/Provision%20a%20VM.md).
2. Install it with `hd-installer`: kernel `vm` (`hd-kernel-vm`), host name `dash`: [Install a system from the live ISO](Tasks/Install%20a%20system%20from%20the%20live%20ISO.md).
3. Note its host key: [Note the host key](Tasks/Note%20the%20host%20key.md).
4. Turn Secure Boot on with `hd-secboot`: [Turn Secure Boot on](Tasks/Turn%20Secure%20Boot%20on.md).
5. Install `hd-dashboard` from the plain stick, so the enrolment issues the server certificate of the role at once: [Install the dashboard](Tasks/Install%20the%20dashboard.md).
6. Enrol `dash` from the manager with `hd-manager`: [Enrol a system](Tasks/Enrol%20a%20system.md).
7. Open the dashboard to the local networks at once with `hd-harden --ufw`, as from now on every command of `hd-manager` but `key` and `jobs` checks the issuance log against it first: [Turn the firewall on](Tasks/Turn%20the%20firewall%20on.md).
