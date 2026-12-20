## Introduction
The package `hd-archive-keyring` holds the public OpenPGP keys with which apt checks the HyprDebian repositories of the estate (BLD-2, BLD-3):

| File | Keyring of |
| --- | --- |
| `/usr/share/keyrings/hd-archive-keyring.pgp` | the repository `repo`, which `Signed-By` of `/etc/apt/sources.list.d/hyprdebian.sources` names |
| `/usr/share/keyrings/hd-dev-archive-keyring.pgp` | the dev repository `repo-dev`, named instead after `hd-link-repo --dev` |

Each holds the primary key of its repository, with its signing subkeys and their revocations. The primary key lives only in the offline vault and only certifies the subkeys, see [Offline vault](../HyprDebian/Offline%20vault.md#the-keys-of-the-repositories) and [ADR 0007](../adr/0007-repository-key-in-the-vault-with-subkeys.md). A signing subkey is valid for 1 year and lives on the repository host, held by the signing user `repo-sign` of [hd-repo](hd-repo.md#the-signing-subkeys). The two repositories have primary keys of their own, so a subkey of the dev repository never signs for `repo`.

The package comes with the man page `man 7 hd-archive-keyring`.

## Rollover
At least 2 months before a subkey expires, a new one is made in a session of the offline vault, with a new version of this package. The export of the session for the repository host carries the package, and `hd-repo-key import` on the repository host adds it to the repository with the new subkey, see [hd-repo](hd-repo.md#the-signing-subkeys). The repository still signs with the old subkey, so the systems take the new version with a normal upgrade, as `hd-up` does every week; the repository signs with the new subkey by itself from 30 days before the old one expires. Nothing changes by hand on the systems.

## Revocation
A stolen or lost subkey is revoked in the offline vault and the revocation comes with a new version of this package. A revoked subkey makes every signature it made invalid, whatever time the signature gives. After `hd-repo-key import` the repository host signs with the new subkey at once, which the systems do not know yet, so apt could not fetch the package that teaches them. So a manager pushes the package first, from the plain stick of the session, where `hd-ca vault repo-export` writes it unencrypted (BLD-2):
```
hd-manager push-keyring hd-archive-keyring_<version>_all.deb all
```

It installs the package on the manager first, then on every enrolled system, see [hd-manager](hd-manager.md#the-keyring-package); then `hd-repo-key import` runs on the repository host. A system that was off during the push fails its next upgrade, which the dashboard shows; `hd-manager push-keyring <host>` fixes it.

## Enrolment
The package reaches a system only from a manager, see [hd-manager](hd-manager.md#enrolment): the manager pushes it with the anchors of the estate, and `hd-enrol-system` installs it with `dpkg -i` before it writes the apt source, see [hd-base](hd-base.md#enrolment). A manager that has the package pushes the one of the repository, downloaded right before the push; a manager without it, before its own enrolment, the one the vault session wrote with the anchors. Before `dpkg -i` the system refuses a package that:

- is not the package `hd-archive-keyring`;
- has a version that is not a whole number from 1 up;
- holds anything but the two keyrings and the man page, or has a maintainer script;
- has a keyring with other than one primary key of version 4, or a secret key;
- has a primary key other than that of the same keyring of the installed package, on a system that has it;
- is older than the installed version.

The same version is left as it is and is no error, as an enrolment run again pushes the version the system has. So a push brings only new subkeys and revocations of the keys the system trusts already, and every enrolment tries the path that a revocation needs. The enrolment and `push-keyring` also remove the keyrings of 1.x, `/usr/share/keyrings/hyprdebian-archive-keyring.pgp` and `hyprdebian-dev-archive-keyring.pgp`, which `hd-link-repo` of 1.x wrote, when no package owns them. The live ISO and the installer hold no key of an estate (ADR 0009), so the package is not on the ISO, and `hd-base` does not depend on it.

## Making the package
Only a session of the offline vault makes the package, never the build of HyprDebian: it is not in `packages/`, and neither the root `Makefile` nor the build server builds it. `hd-ca vault repo-init`, `repo-subkey` and `repo-revoke` build it with `dpkg-deb` on the live ISO, from the public keyrings of both repositories in the vault, see [Offline vault](../HyprDebian/Offline%20vault.md#the-keyring-package):

- The versions are whole numbers: the first is `1`, and every step that changes a keyring makes the next one. A session with two such steps makes two versions; the gap does no harm. After a restore of the vault from paper, the next version is one higher than the version on the systems, which `hd-ca vault restore` asks for.
- The vault keeps the latest package, `repository/hd-archive-keyring_<version>_all.deb`; its file name is the record of the version. `hd-ca vault anchors` and `repo-export` write that file byte for byte, and nothing builds it again: a build of the same version gives other bytes, and both repositories must serve the same file.
- The package holds the two keyrings and the man page `man 7 hd-archive-keyring`, owned by root, with the time of the step, and no maintainer script.

Its control file and man page are data of [hd-ca](hd-ca.md), installed as `/usr/share/hd-ca/keyring/control` and `/usr/share/hd-ca/keyring/hd-archive-keyring.7`, not as a man page of hd-ca: `ca` installs this package too, and the two would own the same file. The files involved are:
```
packages/hd-ca/keyring/control
packages/hd-ca/keyring/hd-archive-keyring.7
packages/hd-ca/lib/hd_ca_vault.py
```

Show what a package holds with:
```
dpkg-deb -f hd-archive-keyring_<version>_all.deb
dpkg-deb -c hd-archive-keyring_<version>_all.deb
```

## Checking a keyring
```
gpg --show-keys /usr/share/keyrings/hd-archive-keyring.pgp
```

shows the primary key, `[C]`, and its subkeys, `[S]`, with their expiry dates and revocations. `sqv`, with which apt checks a repository, checks a signature against it:
```
sqv --keyring /usr/share/keyrings/hd-archive-keyring.pgp --signature-file Release.gpg Release
```

It prints the fingerprint of the primary key when a valid subkey made the signature.
