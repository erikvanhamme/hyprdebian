Makes the offline vault of a new estate: stick 1 with the root, the ssh CA keys and the repository keys, a checked copy on stick 2, a checked paper copy, and the sealed vault passphrase, each in its place. See [Offline vault](../HyprDebian/Offline%20vault.md) for what the vault is.

Have at hand: the estate domain, four USB sticks (live ISO, plain, stick 1, stick 2), a third vault stick for later, a computer to boot the live ISO on, and a printer.

1. Build the live ISO and write it to a stick: [Make a live ISO stick](Tasks/Make%20a%20live%20ISO%20stick.md).
2. Format the stick for public and encrypted files: [Prepare a plain stick](Tasks/Prepare%20a%20plain%20stick.md).
3. Choose the vault passphrase and seal a written copy: [Choose the vault passphrase](Tasks/Choose%20the%20vault%20passphrase.md).
4. Boot the live ISO offline, the first session: [Start a vault session](Tasks/Start%20a%20vault%20session.md).
5. Format stick 1 as `vault` at `/mnt/vault`: [Set up a vault stick](Tasks/Set%20up%20a%20vault%20stick.md).
6. Make the root and the ssh CA keys, and write down their fingerprints: [Make the root and ssh CA keys](Tasks/Make%20the%20root%20and%20ssh%20CA%20keys.md).
7. Make the keys of `repo` and `repo-dev`, and write down their fingerprints: [Make the repository keys](Tasks/Make%20the%20repository%20keys.md).
8. Put the anchors for the first manager on the plain stick: [Write the anchors](Tasks/Write%20the%20anchors.md).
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
