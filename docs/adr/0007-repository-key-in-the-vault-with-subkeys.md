# The repository key is a primary key in the vault with yearly signing subkeys

From HyprDebian 2.0 on, the repository key is an OpenPGP primary key made offline and kept only in the offline vault; systems trust it through `Signed-By`. A signing subkey with a lifetime of 1 year lives on the repository host, held by a signing user that the upload account cannot reach, and signs the indices every night. At least 2 months before a subkey expires a new one is made in the vault and shipped in the keyring package `hyprdebian-archive-keyring`, signed with the old one, so systems take it with a normal upgrade. A stolen subkey is revoked the same way. The dev repository has its own primary key and keyring under the same scheme. So a stolen repository host, or a stolen backup of it, gives away at most a key that expires within a year and can be replaced without touching any system by hand.

## Considered Options

- **Keep one key without expiry on the repository host**, as in 1.x. Rejected: it has no rollover, a theft is for good, and every system would have to be given a new key by hand.
- **Sign the indices in the vault.** Rejected: the repository is signed every night, the vault is opened about once a year.
- **The issuer signs the indices.** Rejected: the issuer would then hold a key that gives root on every system, outside the role it has.

## Consequences

- The vault is opened about once a year, together with the replacement of the X.509 intermediate.
- The upload account (`hd-repo-upload`) cannot sign; an attacker who has it can upload packages but not publish them as signed.
- The keyring reaches a new system with the push of its enrolment, see ADR 0009.
