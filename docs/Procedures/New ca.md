Makes the VM `ca` of a new estate and sets up the issuer on it from the export of the offline vault. `ca` certifies itself; a later enrolment from the manager does the rest.

Have at hand: `vmhost` of [New VM host](New%20VM%20host.md); the plain stick with `issuer.age` of [New offline vault](New%20offline%20vault.md) and `manager_keys` of [New first manager](New%20first%20manager.md); the slip `ca`.

1. Make the zvol of `ca`, 20G, and provision the VM on `vmhost`: [Provision a VM](Tasks/Provision%20a%20VM.md).
2. Install it with `hd-installer`: kernel `vm` (`hd-kernel-vm`), host name `ca`: [Install a system from the live ISO](Tasks/Install%20a%20system%20from%20the%20live%20ISO.md).
3. Note its host key: [Note the host key](Tasks/Note%20the%20host%20key.md).
4. Turn Secure Boot on with `hd-secboot`: [Turn Secure Boot on](Tasks/Turn%20Secure%20Boot%20on.md).
5. Install `hd-ca` from the plain stick and set up the issuer from the export with `hd-ca init`: [Set up ca](Tasks/Set%20up%20ca.md).
6. Open the issuer to the local networks with `hd-harden --ufw`: [Turn the firewall on](Tasks/Turn%20the%20firewall%20on.md).
