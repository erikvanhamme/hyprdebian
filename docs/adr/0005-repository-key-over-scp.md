# The repository key reaches systems over scp

Superseded in full from HyprDebian 2.0 on by [ADR 0009](0009-no-http-and-anchors-pushed-from-a-manager.md): in an estate a manager pushes the keyring of the repositories at enrolment, and `hd-link-repo` copies nothing. Without the anchors of an estate, `hd-link-repo` of 2.x shows the source and switches nothing (ENR-11). This decision describes only a system of 1.x.

The repository of an estate makes its repository key and keeps it for its whole life. A system gets the public key with `hd-link-repo <url>`, which copies it with scp from the host of the repository URL, as the user who ran sudo, so the trust rests on that user's ssh login to the repository and on the host key in their `known_hosts`. The local network is not fully trusted, but the protection stops at its transport: `hd-harden --ufw` lets ssh into the repository host only from the local network, and a repository compromised to the point where its files can be replaced is lost anyway. The key is no longer served over HTTP, where anyone who can change the traffic could hand a system a key of their own.

## Considered Options

- **Download the key over HTTP, as before.** Rejected: whoever can intercept the traffic on the LAN at that moment gives the system a key of their own and then root through any package.
- **Ship the public key in `hd-base`, committed to git.** Rejected: the repository makes the key and owns it; a new estate starts with a new repository and a new key, without a change to the sources.
- **Check a downloaded key against a fingerprint given with `--fingerprint`.** Rejected: a step the owner has to look up and type for every system, against a threat that scp already covers on a network that is only partly untrusted.
- **Carry the key on the live ISO.** Rejected: the ISO would have to fetch it from the repository at build time, and the systems already installed would still need another way.

## Consequences

- A new key means a new repository: a system is linked to it with `hd-link-repo <url>` again, which copies the new key. There is no rollover with two keys.
- Systems linked before this change keep the key they downloaded over HTTP until `hd-link-repo <url>` is run on them once.
