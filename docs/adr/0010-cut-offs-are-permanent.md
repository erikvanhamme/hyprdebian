# Revocation lists never expire, and a cut-off is permanent

From HyprDebian 2.0 on, a cut-off revokes every certificate of one system at the issuer, X.509 certificates by serial in the CRL and ssh keys by the public key itself in the host and user KRLs, so that a certificate from the standby CA for the same key fails too. Every system fetches the lists every 15 minutes over TLS, keeps only a higher CRL Number or `krl_version`, and replaces them atomically. The CRLs carry `nextUpdate` 9999-12-31, so a stale or missing list never rejects a valid certificate while the issuer is down: OpenSSL, which apt, curl, nginx and Python all use, rejects every certificate when a CRL has expired, and offers no option to skip only that date. Nothing is ever taken off a list: a cut-off system comes back only by enrolling again with new keys, and its old keys count as compromised.

## Considered Options

- **CRLs with a short `nextUpdate`**, re-signed regularly. Rejected: with the issuer down for a few days every https connection in the estate would fail.
- **OCSP.** Rejected: it needs the issuer online, apt and Python have no OCSP, and curl fails closed without a response.
- **Short certificate lifetimes alone.** Rejected: to survive 4 weeks without the issuer a certificate needs about 12 weeks, far beyond the hour a cut-off must take.
- **Revoke ssh certificates by serial or key ID.** Rejected: a certificate for the same key from the standby CA would still pass.
- **An undo that takes an entry off a list.** Rejected: whoever compromised the machine may still hold its keys.

## Consequences

- A cut-off takes effect within about 15 minutes plus a reload of nginx, the dashboard and the issuer, wherever the issuer is reachable.
- The freshness of a list is judged by the fetcher, not the verifier; the dashboard shows a system whose lists lag by more than an hour.
- `RevokedKeys` and `RevokedHostKeys` must always point at an installed file, as a missing one refuses every key or every host.
- The owner's FIDO2 keys are revoked on their own with `hd-manager revoke-key`, never by a cut-off of the machine they were used on.
