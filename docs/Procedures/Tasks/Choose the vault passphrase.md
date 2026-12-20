The vault passphrase opens the LUKS2 sticks of the offline vault and the paper copy. It lives in the owner's head and in one sealed written copy in a third place, neither at home nor at work (VLT-6, [ADR 0012](../../adr/0012-copies-of-the-offline-vault.md)).

## Needs
- Five dice, or one die thrown five times per word, and a printed word list for dice, such as the EFF long word list.
- Paper, a pen, and an envelope.

## Steps
1. Choose a long passphrase (VLT-3): at least 6 words, each the word of a throw of the five dice in the list. Never one that is used anywhere else, and never one made up.
2. Learn it by heart. It is typed at every vault session, about once a year, so practise it now and again.
3. Write it on a sheet of paper, with the date and *vault passphrase of the estate `<domain>`*. Put it in the envelope, seal it, and sign across the flap, so an opened envelope shows.
4. Keep the envelope with you until [Store the vault copies](Store%20the%20vault%20copies.md) takes it to its place.

## Rules
- It is typed only on a live system of a vault session: never on `ca`, never on a system of the estate, never into a file or a password manager.
- The exports of a session get passphrases of their own, which `age` makes; the vault passphrase is never used for them.
- A new passphrase means new LUKS2 key slots on both sticks and a new paper copy: it is not changed lightly.

## Done when
You can type the passphrase from memory, and the sealed envelope is ready.
