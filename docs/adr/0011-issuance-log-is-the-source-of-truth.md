# The issuance log, not the dashboard, says which systems are in the estate

From HyprDebian 2.0 on, the issuer keeps an append-only log of every certificate it issues and every revocation, each entry with what authorised it and the hash of the entry before, published read-only on `https://ca.<domain>/log`. The dashboard fetches it, shows red when the chain breaks or goes back and when a certificate appears that no system reports using within a day, and notes every enrolment and cut-off. `hd-manager` fetches the log from the issuer itself on every run, checks the chain against the last hash the dashboard says it has, and for `all` warns when the hosts of the dashboard differ from the machine certificates in the log that are still valid. The estate is the set of systems with a valid machine certificate in the log; the dashboard's host list is only what the dashboard has seen.

## Considered Options

- **The dashboard's host list as the estate**, as in 1.x. Rejected: a compromised dashboard can leave a host out, show everything green and hide its own alarms.
- **Alerts by mail or chat.** Rejected: nothing in the estate talks to services outside it; the owner reads the dashboard.
- **A log without a hash chain.** Rejected: a compromised issuer could rewrite its history unseen.

## Consequences

- Reports carry the serials of the system's certificates and the fingerprints of the ssh certificate files in the homes, so a certificate that is issued but never used shows; this raises the report format.
- A compromised dashboard can still blind the owner, which is accepted; the check in `hd-manager` is the one outside its reach.
