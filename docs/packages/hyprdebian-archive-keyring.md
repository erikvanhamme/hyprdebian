## Introduction
The package `hyprdebian-archive-keyring` holds the public OpenPGP keys with which apt checks the HyprDebian repositories of the estate (BLD-2, BLD-3):

| File | Keyring of |
| --- | --- |
| `/usr/share/keyrings/hyprdebian-archive-keyring.pgp` | the repository `repo`, which `Signed-By` of `/etc/apt/sources.list.d/hyprdebian.sources` names |
| `/usr/share/keyrings/hyprdebian-dev-archive-keyring.pgp` | the dev repository `repo-dev`, named instead after `hd-link-repo --dev` |

Each holds the primary key of its repository, with its signing subkeys and their revocations. The primary key lives only in the offline vault and only certifies the subkeys, see [Offline vault](../HyprDebian/Offline%20vault.md#the-keys-of-the-repositories) and [ADR 0007](../adr/0007-repository-key-in-the-vault-with-subkeys.md). A signing subkey is valid for 1 year and lives on the repository host, held by the signing user `repo-sign` of [hd-repo](hd-repo.md#the-signing-subkeys). The two repositories have primary keys of their own, so a subkey of the dev repository never signs for `repo`.

The package comes with the man page `man hyprdebian-archive-keyring`.

## Rollover
At least 2 months before a subkey expires, a new one is made in a session of the offline vault, and a new version of this package ships the keyrings with it. The repository still signs with the old subkey, so the systems take the new version with a normal upgrade, as `hd-up` does every week. The repository host takes the new subkey with `hd-repo-key import`, and signs with it by itself from 30 days before the old one expires. Nothing changes by hand on the systems.

A stolen or lost subkey is revoked in the offline vault and the revocation ships the same way. The repository host takes the new subkey only once the new version of this package has reached the systems, as from then on it signs with the new subkey alone. A revoked subkey makes every signature it made invalid, whatever time the signature gives.

## Enrolment
A system gets the keyrings with its enrolment from a manager, see [hd-manager](hd-manager.md#enrolment): the manager pushes them with the anchors of the estate, `hd-enrol-system` installs them, and after `apt-get update` the manager installs this package. From then on the package keeps them up to date, and a later enrolment leaves them alone. The live ISO and the installer hold no key of an estate (ADR 0009), so the package is not on the ISO, and `hd-base` does not depend on it.

## Building the package
The keyrings of an estate come from its own offline vault: `hd-ca vault anchors` writes them to the plain stick. Copy both into `packages/hyprdebian-archive-keyring/keys/` of this repository, raise the version in `version.json`, and build:
```
cd packages/hyprdebian-archive-keyring
make deb
```

This builds `build/hyprdebian-archive-keyring_<version>_all.deb`. Each keyring must hold one public primary key and no secret key; the build checks that with gpg and prints the fingerprint of each primary key. Without both keyrings in `keys/`, `make deb` builds nothing and says so, and `make deb-path` prints nothing, so `make all` goes on. Upload it as any package, to both suites; `make update-repo` does that with the rest.

The test estate builds it from the keyrings of its test vault into a folder of its own, so test keys never land in `keys/` or `build/`:
```
make deb KEYS=<folder of the keyrings> BUILD=<folder of the package> DEB_VERSION=<version>
```

The files involved are:
```
packages/hyprdebian-archive-keyring/Makefile
packages/hyprdebian-archive-keyring/version.json
packages/hyprdebian-archive-keyring/deploy.json
packages/hyprdebian-archive-keyring/deb/control
packages/hyprdebian-archive-keyring/keys/
packages/hyprdebian-archive-keyring/man/hyprdebian-archive-keyring.7
```

## Checking a keyring
```
gpg --show-keys /usr/share/keyrings/hyprdebian-archive-keyring.pgp
```

shows the primary key, `[C]`, and its subkeys, `[S]`, with their expiry dates and revocations. `sqv`, with which apt checks a repository, checks a signature against it:
```
sqv --keyring /usr/share/keyrings/hyprdebian-archive-keyring.pgp --signature-file Release.gpg Release
```

It prints the fingerprint of the primary key when a valid subkey made the signature.
