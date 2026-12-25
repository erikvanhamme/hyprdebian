Makes the offline vault of a new estate: stick 1 with the root, the ssh CA keys and the repository keys, a checked copy on stick 2, a checked paper copy, and the sealed vault passphrase, each in its place, with the anchors for the first manager and the exports for `ca` and `repo` on the plain stick. See [Offline vault](../HyprDebian/Offline%20vault.md) for what the vault is.

Have at hand: the estate domain; the live ISO stick and the plain stick of [Build for a new estate](Build%20for%20a%20new%20estate.md); three USB sticks for the vault (stick 1, stick 2, and a third one for later); a computer to boot the live ISO on, such as the server before its installation; and a printer.

1. Choose the vault passphrase and seal a written copy: [Choose the vault passphrase](Tasks/Choose%20the%20vault%20passphrase.md).
2. Boot the live ISO offline, the first session: [Start a vault session](Tasks/Start%20a%20vault%20session.md).
3. Format stick 1 as `vault` at `/mnt/vault`: [Set up a vault stick](Tasks/Set%20up%20a%20vault%20stick.md).
4. Make the root and the ssh CA keys, and write down their fingerprints: [Make the root and ssh CA keys](Tasks/Make%20the%20root%20and%20ssh%20CA%20keys.md).
5. Make the keys of `repo` and `repo-dev`, and write down their fingerprints: [Make the repository keys](Tasks/Make%20the%20repository%20keys.md).
6. Put the anchors for the first manager on the plain stick: [Write the anchors](Tasks/Write%20the%20anchors.md).
7. Put the export for `ca` on the plain stick, with its passphrase on the slip `ca`: [Write the export for ca](Tasks/Write%20the%20export%20for%20ca.md).
8. Put the export for `repo` on the plain stick, with its passphrase on the slip `repo`: [Write the export for a repository](Tasks/Write%20the%20export%20for%20a%20repository.md).
9. Put the paper copy on the plain stick: [Write the paper copy](Tasks/Write%20the%20paper%20copy.md).
10. Format stick 2 as `vault2` at `/mnt/vault2`: [Set up a vault stick](Tasks/Set%20up%20a%20vault%20stick.md).
11. Copy stick 1 to stick 2 and check it: [Copy the vault to a new stick](Tasks/Copy%20the%20vault%20to%20a%20new%20stick.md).
12. Close the vault and shut down: [Close a vault session](Tasks/Close%20a%20vault%20session.md).
13. Print the paper copy and remove it from the plain stick: [Print the paper copy](Tasks/Print%20the%20paper%20copy.md).
14. Boot the live ISO offline, the second session: [Start a vault session](Tasks/Start%20a%20vault%20session.md).
15. Open stick 1: [Open the vault](Tasks/Open%20the%20vault.md).
16. Restore a scratch vault from the paper and compare it with stick 1: [Check the paper copy](Tasks/Check%20the%20paper%20copy.md).
17. Close the vault and shut down: [Close a vault session](Tasks/Close%20a%20vault%20session.md).
18. Take each copy to its place: [Store the vault copies](Tasks/Store%20the%20vault%20copies.md).
