Builds the packages and the live ISO of a new estate, and puts on two sticks what the first systems take from the build before `repo` runs: the ISO on the live ISO stick, and on the plain stick the packages of the first roles, the VM tool, the ISO and the upload key. See [Live cd](../Livecd/Overview.md).

Have at hand: a build computer, Debian trixie or unstable with what [Build requirements](../HyprDebian/Build%20requirements.md) lists and this repository, with an Ed25519 ssh key for the first upload to `repo`; and two USB sticks (live ISO, plain).

1. Build the packages and the live ISO, and write it to a stick: [Make a live ISO stick](Tasks/Make%20a%20live%20ISO%20stick.md).
2. Format the stick for public and encrypted files: [Prepare a plain stick](Tasks/Prepare%20a%20plain%20stick.md).
3. Put the packages of the first roles, `hd-qemu-kvm`, `hd-manager`, `hd-ca`, `hd-repo` and `hd-dashboard`, the VM tool, the ISO and the upload key on the plain stick: [Copy the build to the plain stick](Tasks/Copy%20the%20build%20to%20the%20plain%20stick.md).

Keep the build: the packages uploaded to `repo` later must be the ones on the ISO and the plain stick.
