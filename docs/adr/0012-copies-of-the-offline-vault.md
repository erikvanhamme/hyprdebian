# The offline vault has copies in three places, and its passphrase a sealed copy

The offline vault of HyprDebian 2.0 is a LUKS2 stick at home, a copy on a second stick at the owner's work, and a paper copy of every long-lived key (the X.509 root, the standby ssh CA keys, the primary keys of the repositories), encrypted with `age -p` under the vault passphrase, off-site apart from the work stick. When the home stick changes a new copy is taken to work and the stick it replaces is wiped with `cryptsetup luksErase`, so three sticks are used. The passphrase lives in the owner's head and in a sealed written copy in a third place, neither at home nor at work. That sealed copy is the one deliberate exception to the rule that passwords are never stored in one place: without it, losing the passphrase loses the root and with it every system's trust.

## Considered Options

- **One stick only.** Rejected: a fire or a broken stick ends the estate's root.
- **A hardware token with a wrapped backup.** Rejected: it costs €109–787 for a root opened about once a year, and the token's backup has the same problem of where it lives.
- **The passphrase only in the head.** Rejected: one lapse of memory loses the vault for good.
- **Overwriting a stick that comes back.** Rejected as the only step: wear levelling makes an overwrite of flash unreliable, so `luksErase` destroys the key slots first.

## Consequences

- A loss of both the home and the work place at once is accepted.
- The paper copy is checked once by restoring a scratch vault from paper alone, and printed again only when a long-lived key changes.
- Recovery after a lost home stick is fetching the work stick and making a new home copy from it.
