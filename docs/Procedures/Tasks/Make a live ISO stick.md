A USB stick with the HyprDebian live ISO, to boot a vault session or an installation from.

## Needs
- A build computer: Debian trixie or unstable, with what [Build requirements](../../HyprDebian/Build%20requirements.md) lists, and this repository.
- A USB stick of at least 4 GB. Everything on it is lost.

## Steps
1. In the root of the repository, build the packages and the ISO:
   ```
   make iso
   ```
   The ISO is `livecd/out/hyprdebian-live-amd64.iso`, see [Live cd](../../Livecd/Overview.md). It holds no key.
2. Plug in the stick and find its device by its size, model and serial:
   ```
   lsblk -o NAME,SIZE,TRAN,MODEL,SERIAL,LABEL
   ```
   Below it is `/dev/sdX`. Check it twice: the next command overwrites it.
3. Write the ISO to it:
   ```
   sudo dd if=livecd/out/hyprdebian-live-amd64.iso of=/dev/sdX bs=4M status=progress oflag=sync
   ```
4. Mark the stick *live ISO*.

## Done when
`dd` ended without an error. Keep the build when the packages of `build/` go to systems later: they must be the ones on the ISO.
