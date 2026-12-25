Installs `vmhost`, the VM host of a new estate, and sets it up for the VMs `ca`, `repo` and `dash`, without the estate. It is enrolled last, once they run on it.

Have at hand: the server, with its disks empty, its firmware set to UEFI, and a monitor and keyboard; the live ISO stick and the plain stick of [Build for a new estate](Build%20for%20a%20new%20estate.md); the estate domain and the owner's login name.

1. Install `vmhost` with `hd-installer`: kernel `server` (`hd-kernel-server`), suite `trixie` or `unstable`, host name `vmhost`, mirrored on two disks when it has them: [Install a system from the live ISO](Tasks/Install%20a%20system%20from%20the%20live%20ISO.md).
2. Note its host key, for its enrolment: [Note the host key](Tasks/Note%20the%20host%20key.md).
3. Turn Secure Boot on with `hd-secboot`: [Turn Secure Boot on](Tasks/Turn%20Secure%20Boot%20on.md).
4. Install `hd-qemu-kvm` from the plain stick, which makes the bridge `br0`: [Set up a VM host](Tasks/Set%20up%20a%20VM%20host.md).
5. Put the VM tool and the ISO on `vmhost`: [The VM tool on the VM host](Tasks/Provision%20a%20VM.md#the-vm-tool-on-the-vm-host).
