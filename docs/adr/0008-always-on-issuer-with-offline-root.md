# One Estate CA with an always-on issuer and an offline root

From HyprDebian 2.0 on, the estate has one Estate CA with three keys: the X.509 root, the ssh host CA and the ssh user CA, so that no key signs for more than one of these. The root lives only in the offline vault, lasts 20 years and permits only the estate domain. An always-on issuer runs in a dedicated VM `ca` on `metabunker`, with nothing else on it: it holds an X.509 intermediate of 2 years, replaced every year, and the online ssh host and user CA keys. It renews the certificates of identities that already exist without anyone present, for a system that proves itself with its current machine certificate over mTLS, and makes a certificate for a new identity, or cuts one off, only on a request signed with a manager key. A standby ssh host CA key and user CA key live in the vault and are trusted by every system next to the online ones, so a compromised issuer is replaced without visiting every system.

## Considered Options

- **No issuer; every certificate signed from the vault.** Rejected: certificates of 12 weeks for every system would mean opening the vault every few weeks.
- **The issuer on the dashboard or on a manager.** Rejected: the dashboard listens to the whole estate and must never be able to make an identity; a manager is a desktop the owner works on.
- **Separate CAs for X.509 and ssh.** Rejected in favour of one CA under one policy with separate keys, which gives the same separation with one set of procedures.
- **The issuer makes new identities without a manager's signature.** Rejected: an enrolment is the owner's approval, and the issuer can never make a manager.
- **Copies of the online ssh CA keys in the vault as the fallback.** Rejected in favour of independent standby keys: a copy of a compromised key is compromised too.

## Consequences

- An outage of `metabunker` of up to 4 weeks breaks nothing on the desktops and laptops. `ca` is restored on another VM host from a backup kept off `metabunker`; signing by hand from the vault with the standby keys is the fallback.
- Root on `metabunker` holds the issuer's keys. Its compromise is the issuer-compromise path: the root revokes the intermediate, the standby ssh CA keys take over, and new online and standby ssh CA keys are made.
- `ca` is the only system that certifies itself, by `hd-ca init` on its console.
