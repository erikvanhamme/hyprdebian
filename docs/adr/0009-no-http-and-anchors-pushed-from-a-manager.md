# No plain HTTP in the estate, and the trust anchors come from a manager

From HyprDebian 2.0 on, nothing in the estate listens on port 80; HTTP is refused, not redirected, with loopback as the only exception (CUPS on `localhost:631`). Every estate service is reached by the full name of its machine under the estate domain, with a server certificate of the Estate CA and TLS 1.3 only, and the Debian mirrors are fetched over https too. The tools of HyprDebian trust only the Estate root for estate names. Neither the live ISO nor the installer holds or installs any key: a manager pushes the public trust anchors (the X.509 root, the online and standby ssh CA keys, the keyring of the repositories) with scp, after the owner compared the machine's Ed25519 host key fingerprint on the manager with the one on its console, and runs the script of its own hd-base to install them. A newly installed machine and a 1.x machine that upgrades are enrolled the same way. This supersedes ADR 0005 from 2.0 on: `hd-link-repo` copies nothing and only switches between the repository and the dev repository.

## Considered Options

- **Redirect HTTP to HTTPS.** Rejected: the first request still goes out in plain text, and a redirect is something an attacker on the LAN can answer instead.
- **A transition setting that keeps HTTP for 1.x systems.** Rejected: the 1.x systems are enrolled anyway, `repo` and `dash` first.
- **Short names and aliases** (`dash`, `repo`). Rejected: the name constraint of the root permits only names in the estate domain, and a certificate for a short name would be valid for any domain.
- **The anchors on the live ISO or in the installer.** Rejected: the ISO would have to be built per estate and would hand its anchors to whoever has it, and installed systems would still need another way.
- **A pull from the new machine, as `hd-link-repo` does in ADR 0005.** Rejected: a new 2.0 machine holds no credentials to log in anywhere.

## Consequences

- From the moment `repo` and `dash` run 2.0, a 1.x system fetches nothing from the repository and its card on the dashboard goes stale until it is enrolled. `repo` upgrades itself over the last HTTP.
- The first manager of an estate gets the anchors by hand from the vault session.
- The installer's clock is taken over https with `openssl s_client -no_check_time`, and the ISO is checked with `SHA256SUMS.gpg`.
- Firefox gets the root through a policy; it would still accept a public certificate for an estate name, which is accepted as the dashboard pages only read.
