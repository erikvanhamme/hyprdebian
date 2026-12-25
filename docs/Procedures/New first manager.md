Installs the first manager of a new estate on the owner's desktop and sets it up before `ca` exists, as `hd-ca init` takes the public keys of the managers. It joins the estate later, with [First manager joins the estate](First%20manager%20joins%20the%20estate.md).

Have at hand: the owner's desktop, which may be the build computer; the live ISO stick and the plain stick of [Build for a new estate](Build%20for%20a%20new%20estate.md), with the anchors of [New offline vault](New%20offline%20vault.md) on it; the fingerprint sheet; the estate domain and the owner's login name.

1. Install the owner's desktop with `hd-installer`: suite `unstable`, kernel `desktop` (`hd-kernel-desktop`): [Install a system from the live ISO](Tasks/Install%20a%20system%20from%20the%20live%20ISO.md).
2. Note its host key: [Note the host key](Tasks/Note%20the%20host%20key.md).
3. Turn Secure Boot on with `hd-secboot`: [Turn Secure Boot on](Tasks/Turn%20Secure%20Boot%20on.md).
4. Install `hd-manager` from the plain stick, make the manager key and take the anchors: [Set up the first manager](Tasks/Set%20up%20the%20first%20manager.md).
