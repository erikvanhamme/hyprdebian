# Every build of a kernel has a kernel release of its own

The kernel release of a HyprDebian kernel is `<x.y.z>+debNN-<TAG>-<id6>-<key4>-amd64`. `<id6>` is six hex digits of the sha256 of everything the packages are made of, as before. `<key4>` is the first four hex digits of the key identifier of the build's own module signing key, as `modinfo` shows it in `sig_key`. Every build makes a new key and throws it away, so two builds of the same sources get two kernel releases, and they install side by side like any new kernel. The meta package (`hd-kernel` and its variants) has the UTC time of the build at the end of its version, so apt picks the newest build.

Until this change the release held only the input hash, so two builds of one commit had the same release and the same version strings but signed with different keys. apt could install the kernel of one build with the ZFS module of the other. Under Secure Boot the kernel then refused `zfs.ko`, and the next boot stopped in the initrd. This happened on `ca` on 2026-12-22, with a live cd's local build and the build server's build of the same release. The dev repository, which is filled with builds made by hand, makes such pairs a normal event, not a rare one.

## Considered Options

- **A build id in the package versions, with the same release.** Rejected: apt then replaces the packages of a release in place. When that release is the running kernel's, `/lib/modules/<release>` holds modules signed with a key the running kernel does not trust, and every module that is not loaded yet fails to load until the next reboot.
- **A release of its own for local builds (another TAG).** Rejected: it separates local builds from the build server's, but not two local builds, such as after `make clean-kernel`, and not two server builds after the kernel cache is lost.
- **One hash of the inputs and the key together.** Rejected: the release would no longer show which builds were made of the same sources.

## Consequences

- The release can no longer be computed from the inputs alone. The check that skips a release that is already built, and the kernel cache (`HD_KERNEL_CACHE`), find earlier builds by the input id, kept next to their packages, not by the release.
- The build makes its signing key itself, before it sets `CONFIG_LOCALVERSION`, as the release needs the key's identifier.
- A system installed from a live cd with a local build moves to the build server's build once that build is newer, as a new kernel next to the old one.
- `hd-bootloader-update` refused to write a UKI whose `spl.ko` or `zfs.ko` was signed with a key other than the kernel's own, in case a mixed pair arrived some other way. That guard went when the ZFS module moved into the kernel package, `linux-image-<release>`: the kernel and its ZFS module are one package of one build, so a mixed pair can no longer be installed.
