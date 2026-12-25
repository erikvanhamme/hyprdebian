Makes the VM `repo` of a new estate: the repository with its signing subkey, every package of the build uploaded, and enrolled, so every other enrolment can end with `apt-get update` against it.

Have at hand: `vmhost` of [New VM host](New%20VM%20host.md); `ca` of [New ca](New%20ca.md) and the manager of [New first manager](New%20first%20manager.md); the plain stick with `repo-signing.age` of [New offline vault](New%20offline%20vault.md); the slip `repo` and the fingerprint sheet; the build computer with the build.

1. Make the zvol of `repo`, 40G, and provision the VM on `vmhost`: [Provision a VM](Tasks/Provision%20a%20VM.md).
2. Install it with `hd-installer`: kernel `vm` (`hd-kernel-vm`), host name `repo`: [Install a system from the live ISO](Tasks/Install%20a%20system%20from%20the%20live%20ISO.md).
3. Note its host key: [Note the host key](Tasks/Note%20the%20host%20key.md).
4. Turn Secure Boot on with `hd-secboot`: [Turn Secure Boot on](Tasks/Turn%20Secure%20Boot%20on.md).
5. Install `hd-repo` from the plain stick and import the signing subkey from the export with `hd-repo-key`: [Set up a repository](Tasks/Set%20up%20a%20repository.md).
6. Upload every package of the build from the build computer: [Upload the first packages to repo](Tasks/Upload%20the%20first%20packages%20to%20repo.md).
7. Enrol `repo` from the manager with `hd-manager`. It pushes `hd-archive-keyring` of the anchors, says there is no dashboard yet, and ends not hardened, as `key_handles` is empty: [Enrol a system](Tasks/Enrol%20a%20system.md).
8. Open the repository to the local networks with `hd-harden --ufw`, which every other enrolment needs: [Turn the firewall on](Tasks/Turn%20the%20firewall%20on.md).

`repo-dev` is made the same way, with the export of `repo-dev` from a vault session, after `dash`; its first packages come from the build server or `make update-repo` with an upload certificate.
