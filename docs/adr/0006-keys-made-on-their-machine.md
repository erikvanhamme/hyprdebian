# Keys are made on their machine and certified centrally

From HyprDebian 2.0 on, a key is made on the machine that uses it, never leaves it, and is certified by the Estate CA with a limited lifetime: ssh host keys, the machine key, the key of each server certificate, the build server's upload key. Revoking one means not renewing it, plus an entry in a revocation list. The only exceptions are keys whose loss is very costly, the X.509 root, the standby ssh CA keys and the primary keys of the repositories; their private parts live only in the offline vault, two LUKS2 sticks opened on a machine booted from the live ISO with the network unplugged. No online service holds private keys of other machines, so stealing one system, or the issuer, never gives away the keys of the others.

## Considered Options

- **An online vault** that holds the keys of every system and hands them out. Rejected: one compromise gives away every key of the estate, and the vault would have to be reachable by every system.
- **Keys made centrally and copied to their machine.** Rejected: a key then exists in two places, and the central copy is worth more than any single machine.
- **Leave the keys as they are in 1.x**, trusted on first use and copied by hand. Rejected: trust on first use, hand-copied `authorized_keys` and keys without expiry cannot be revoked across the estate.
- **A hardware token for the offline root.** Rejected for now: it adds little for a root that is only opened offline, and a non-exportable key cannot be backed up.

## Consequences

- Every system needs the issuer to renew its certificates; certificates last 12 weeks and renew at 8, so the issuer may be down for 4 weeks.
- A machine that comes back after a compromise or a cut-off gets new keys at a new enrolment, never its old ones.
- The Secure Boot keys stay on their machine without a certificate of the Estate CA; the firmware is their only verifier.
- `manager_keys` and `allowed_signers` stay lists by hand, outside the CA.
