## Introduction
The offline vault holds the private keys of the Estate CA that no running system may hold: the X.509 root, the standby ssh host CA and user CA keys, and a copy of the X.509 intermediates and the online ssh CA keys for the issuer on `ca`, which [the export](#the-export-for-ca) takes there, see [ADR 0008](../adr/0008-always-on-issuer-with-offline-root.md) and [ADR 0012](../adr/0012-copies-of-the-offline-vault.md). It also holds the OpenPGP primary keys of the package repository and the dev repository, which make the signing subkeys the repositories sign with, see [The keys of the repositories](#the-keys-of-the-repositories) and [ADR 0007](../adr/0007-repository-key-in-the-vault-with-subkeys.md). Nothing else: no Secure Boot keys, no backup keys.

It is two LUKS2 USB sticks with the same files: stick 1 at home in the drawer, stick 2 at the owner's work. A third stick is the one in transit, or waiting to be wiped. A paper copy of the long-lived keys, encrypted under the vault passphrase, lives off-site apart from stick 2. The passphrase lives in the owner's head and in a sealed written copy in a third place.

The offline vault is opened only on a machine booted from the HyprDebian live ISO, with the network unplugged, about once a year (VLT-2); never on `ca` or another system of the estate, and the vault passphrase is never typed on one. Every step of a session is a command of this page, typed on the console of the live system; `hd-ca vault` does the steps on the keys, see `man 8 hd-ca` and [hd-ca](../packages/hd-ca.md). The live ISO has everything these commands need, see [Live cd](../Livecd/Overview.md): `cryptsetup`, `mkfs.ext4`, `openssl`, `ssh-keygen`, `age`, `qrencode`, `zbarimg` and `hd-ca`.

The procedure [New offline vault](../Procedures/New%20offline%20vault.md) makes the offline vault of a new estate from the tasks in `docs/Procedures/Tasks`, which can be printed for the session.

| Session | When | Steps |
| --- | --- | --- |
| Init | Once, at the bootstrap of an estate | [Setting up a stick](#setting-up-a-stick), [Init](#init), [The export for ca](#the-export-for-ca), [The paper copy](#the-paper-copy), [Copying stick 1](#copying-stick-1-to-a-new-stick) |
| Repository keys | Once, at the bootstrap of an estate, or the first session after the upgrade from 1.x | [The primary keys](#the-primary-keys), [The export for a repository host](#the-export-for-a-repository-host), [The paper copy](#the-paper-copy), [Copying stick 1](#copying-stick-1-to-a-new-stick) |
| Intermediate renewal | Every year | [Intermediate renewal](#intermediate-renewal), [A new signing subkey](#a-new-signing-subkey), [The export for ca](#the-export-for-ca), [The export for a repository host](#the-export-for-a-repository-host), [Copying stick 1](#copying-stick-1-to-a-new-stick) |
| Break-glass | When a login certificate ran out while the issuer is down | [Break-glass certificate](#break-glass-certificate) |
| Issuer compromised | `ca` or `vmhost` is compromised | [Issuer compromise](#issuer-compromise), [The export for ca](#the-export-for-ca), [The paper copy](#the-paper-copy), [Copying stick 1](#copying-stick-1-to-a-new-stick) |
| Stolen subkey | A signing subkey or a repository host is stolen | [A stolen signing subkey](#a-stolen-signing-subkey), [The export for a repository host](#the-export-for-a-repository-host), [Copying stick 1](#copying-stick-1-to-a-new-stick) |
| Paper check | Once, after the first paper copy | [Checking the paper copy](#checking-the-paper-copy) |

## Starting a session
Boot the live ISO with the network cable unplugged, and no wifi set up. On the console, as the live user `user`, turn the network and the ssh server off, so nothing can reach the system even when a cable goes in by mistake:
```
sudo nmcli networking off
sudo systemctl stop ssh
```

Then plug in the stick and find its device by its size, model and serial:
```
lsblk -o NAME,SIZE,TRAN,MODEL,SERIAL,LABEL
```

Below, `/dev/sdX` is stick 1, `/dev/sdY` a second stick and `/dev/sdZ` a plain stick that carries public files, the encrypted export for `ca` and the encrypted paper copy to and from the session. Check the device twice before a command that writes to it.

## Opening and closing the offline vault
```
sudo cryptsetup open /dev/sdX vault
sudo mkdir -p /mnt/vault
sudo mount /dev/mapper/vault /mnt/vault
sudo hd-ca vault show /mnt/vault
```

`cryptsetup open` asks for the vault passphrase. `hd-ca vault show` checks every file against the manifest `SHA256SUMS` and prints what the offline vault holds; every other step of `hd-ca vault` checks the manifest first too and refuses an offline vault that does not match it.

Close it at the end of every session:
```
sudo hd-ca vault check /mnt/vault
sudo umount /mnt/vault
sudo cryptsetup close vault
```

Then shut the live system down: everything it held is in memory and gone.

The plain stick is mounted the same way, without `cryptsetup`:
```
sudo mkdir -p /mnt/transfer
sudo mount /dev/sdZ1 /mnt/transfer
```

### Setting up a stick
A new stick, or one that comes back to be used again, gets a LUKS2 header with argon2id, the same vault passphrase as the others, and an ext4 file system:
```
sudo wipefs -a /dev/sdY
sudo cryptsetup luksFormat --type luks2 --pbkdf argon2id --label hd-vault /dev/sdY
sudo cryptsetup open /dev/sdY vault2
sudo mkfs.ext4 -L vault /dev/mapper/vault2
sudo mkdir -p /mnt/vault2
sudo mount /dev/mapper/vault2 /mnt/vault2
```

`luksFormat` asks to type `YES` and the passphrase twice. The whole stick is the LUKS2 device, without a partition table. For the first stick of an estate, use `vault` and `/mnt/vault` in place of `vault2` and `/mnt/vault2`.

## Init
Once, at the bootstrap of an estate (ENR-1), on a new stick 1 opened at `/mnt/vault`, for the estate domain, the key `domain` of `hd-network`:
```
sudo hd-ca vault init /mnt/vault --domain <domain>
```

This makes:
- the X.509 root: P-384, 20 years, for the estate domain only by a name constraint, and no IP addresses (CA-2), with its first CRL, which revokes nothing;
- the first X.509 intermediate: P-384, 2 years, `pathLenConstraint` 0 (CA-3);
- the online ssh host CA and user CA keys, which the export takes to the issuer (CA-4), and the standby ssh host CA and user CA keys, which never leave the offline vault (CA-5). All four are Ed25519 keys of their own: no key signs for more than one of these (CA-1).

It prints the SHA-256 fingerprint of the root and the fingerprints of the four ssh CA keys. Write them down: the first manager checks the anchors against them.

Then the public anchors for the first manager go to the plain stick:
```
sudo hd-ca vault anchors /mnt/vault /mnt/transfer/anchors
```

`estate-root.pem` is the root; `host-ca.pub` and `user-ca.pub` each hold the online key on the first line and the standby key on the second. They are public. The first manager gets them by hand from this stick, and checks their fingerprints against the ones written down:
```
openssl x509 -noout -fingerprint -sha256 -in estate-root.pem
ssh-keygen -l -f host-ca.pub
ssh-keygen -l -f user-ca.pub
```

In the same session, write [the export for ca](#the-export-for-ca), make the [paper copy](#the-paper-copy), and [copy stick 1](#copying-stick-1-to-a-new-stick) to stick 2. `ca` is then installed fresh from a 2.0 ISO, and on its console `hd-ca init` takes the intermediate and the online ssh CA keys from the export on the plain stick (CA-15), with the public keys of the managers from the same stick, see [hd-ca](../packages/hd-ca.md#setting-up-ca-hd-ca-init):
```
sudo hd-ca init /mnt/transfer/issuer.age --manager-keys /mnt/transfer/manager_keys
```

`age` asks for the passphrase of the export there.

## Intermediate renewal
Every year (CA-3), in the same session as [a new signing subkey](#a-new-signing-subkey). An intermediate lasts 2 years, so the one of last year and the new one overlap:
```
sudo hd-ca vault renew /mnt/vault
```

It signs a new intermediate with the root, and removes the intermediates that have expired, with their keys. The new one is `intermediates/<serial>.pem` with its key `intermediates/<serial>.key`. Write [the export for ca](#the-export-for-ca) in the same session. The issuer on `ca` takes the new intermediate from it, on its console with the plain stick at `/mnt/transfer` and the passphrase of the export, and signs with the newest valid intermediate from then on:
```
sudo hd-ca update /mnt/transfer/issuer.age
```

Stick 1 changed, so [copy it](#copying-stick-1-to-a-new-stick) to the stick that goes to work.

## Break-glass certificate
When the owner's login certificates ran out during a long outage of the issuer, a login certificate of 1 week from the standby user CA key gets the owner back in, enough to restore `ca` (SSH-15). Every system trusts the standby user CA next to the online one.

Copy the public key of the owner's FIDO2 key, such as `~/.ssh/id_ed25519_sk.pub`, from a desktop to the plain stick. In the session:
```
sudo hd-ca vault break-glass /mnt/vault --user <login name> --key-name fido-a /mnt/transfer/id_ed25519_sk.pub
```

It writes `/mnt/transfer/id_ed25519_sk-cert.pub`: the login name as the only principal, Key ID `<login name>@fido-a/break-glass`, the permits of a login certificate of the issuer (no agent forwarding), valid for 1 week. Copy it next to the key on the desktop, as `~/.ssh/id_ed25519_sk-cert.pub`; ssh offers it with the key. It never overwrites a file that exists, so move an old certificate away first.

The certificate is not in the issuance log, as the issuer did not sign it; the `history` of the offline vault records its serial and key. sshd logs its Key ID at every login. It is revoked with the key, by `hd-manager revoke-key`, like any login certificate.

## Issuer compromise
When `ca` or `vmhost` is compromised (CA-12). The standby ssh CA keys take over: sign [break-glass certificates](#break-glass-certificate) first when logins are needed while `ca` is rebuilt. Then:
```
sudo hd-ca vault compromise /mnt/vault
```

It asks for the estate domain to be typed, then:
- signs a new CRL of the root, with a CRL Number one higher, that revokes every intermediate the offline vault holds, so every certificate the compromised issuer signed fails the chain; the revocations of earlier CRLs stay in it;
- removes those intermediates and their keys, and signs a new intermediate;
- makes new online and standby ssh host CA and user CA keys, which replace the old ones. The old ones are gone from the offline vault; the command prints their fingerprints.

Then, in the same session:
1. The new public anchors to the plain stick: `sudo hd-ca vault anchors /mnt/vault /mnt/transfer/anchors`, and the new fingerprints written down. Every system gets the new anchors from a manager, as at enrolment.
2. [The export for ca](#the-export-for-ca), with the new intermediate, the new online ssh CA keys and the new CRL of the root.
3. A new [paper copy](#the-paper-copy): the standby keys and the CRL of the root changed.
4. [Copy stick 1](#copying-stick-1-to-a-new-stick) to the stick that goes to work.

`ca` is installed fresh from a 2.0 ISO, and `hd-ca init` takes the new intermediate, the new online ssh CA keys and the new CRL of the root from the export. There is no separate offline cut-off.

## The keys of the repositories
The package repository `repo` and the dev repository `repo-dev` each have an OpenPGP primary key in the offline vault (BLD-1, BLD-3). A primary key only certifies: it makes signing subkeys of 1 year, which the repository host signs with, and revokes them. The systems trust the primary key, through `Signed-By` and the keyrings of the package [hd-archive-keyring](../packages/hd-archive-keyring.md), so a new subkey needs no change on them by hand. The keyrings of the two repositories are apart: a system linked to `repo` does not trust what `repo-dev` signs.

### The primary keys
Once, in the session of [Init](#init) or in the first session after the upgrade of an estate from 1.x:
```
sudo hd-ca vault repo-init /mnt/vault
```

It makes the Ed25519 primary key of each repository, `HyprDebian Repository` and `HyprDebian Dev Repository`, without an expiry date, and a first signing subkey of 1 year for each, and prints their fingerprints, and it builds the first [keyring package](#the-keyring-package), version 1. Write the fingerprints of the primary keys down: `hd-repo-key import` on a repository host before its enrolment asks to compare them. Then, in the same session:
1. The anchors to the plain stick, `sudo hd-ca vault anchors /mnt/vault /mnt/transfer/anchors`, which now also hold the package `hd-archive-keyring_1_all.deb`. The first manager takes it with the other anchors and pushes it at every enrolment until it has the package itself, from the repository, see [hd-manager](../packages/hd-manager.md#the-keyring-package).
2. [The export for a repository host](#the-export-for-a-repository-host), of each repository, with the package.
3. A new [paper copy](#the-paper-copy): it holds the primary keys.
4. [Copy stick 1](#copying-stick-1-to-a-new-stick) to the stick that goes to work.

On each repository host, before its enrolment, whose last step runs `apt-get update` against the repository, the subkey is imported with `sudo hd-repo-key import`, which also adds the package to the repository, see [hd-repo](../packages/hd-repo.md#the-signing-subkeys). The repository of 1.x had a key of its own; the systems of 1.x stop trusting it at their enrolment.

### A new signing subkey
Every year, at least 2 months before the subkey that signs expires, in the session of the [intermediate renewal](#intermediate-renewal) (BLD-2):
```
sudo hd-ca vault repo-subkey /mnt/vault repo
sudo hd-ca vault repo-subkey /mnt/vault repo-dev
```

`repo-subkey` makes a new signing subkey of 1 year, signed by the primary key, removes the secret of the subkeys that have expired or are revoked from the vault, and builds the next version of the [keyring package](#the-keyring-package). The vault keeps the public keyring of each repository, the primary key with every subkey and revocation, which goes into the package. After a restore from paper the vault has the primary keys but not the keyrings, see [Restoring from paper](#restoring-from-paper).

Then [the export for a repository host](#the-export-for-a-repository-host) of each repository, imported there with `sudo hd-repo-key import`, which adds the new version of hd-archive-keyring to both suites. The repository still signs with the old subkey, which the systems trust, and they install the package with their weekly `hd-up`. The repository host keeps signing with the old subkey until 30 days before it expires, then with the new one by itself; by then the new keyring has reached every system. The anchors of the first manager need no new copy: once enrolled, it takes the package from the repository.

### A stolen signing subkey
When a signing subkey, or the repository host with it, is stolen or lost:
```
sudo hd-ca vault repo-revoke /mnt/vault repo <fingerprint of the subkey>
sudo hd-ca vault repo-subkey /mnt/vault repo
sudo hd-ca vault repo-export /mnt/vault repo /mnt/transfer
```

`repo-revoke` asks to type the name of the repository, then revokes the subkey as compromised, removes its secret from the vault and builds the next version of the [keyring package](#the-keyring-package); `repo-subkey` builds another. A system that has the keyring with the revocation refuses everything the subkey signed, also what it signed before. `repo-export` writes [the export for a repository host](#the-export-for-a-repository-host), with the new subkey alone, and the new version of hd-archive-keyring unencrypted next to it, `/mnt/transfer/hd-archive-keyring_<version>_all.deb`. A stolen subkey may sign a fake package, so the new keyring never comes through the repository. Then:
1. On the manager, with the plain stick: `hd-manager push-keyring /mnt/transfer/hd-archive-keyring_<version>_all.deb all`, which installs it on the manager first and then on every enrolled system, each of which checks it against the package it has, see [hd-manager](../packages/hd-manager.md#push-keyring). A system that was off fails its next upgrade, which the dashboard shows; `push-keyring <host>` fixes it.
2. On the repository host, or on the new one: `sudo hd-repo-key import` of the export, which adds the package to both suites and signs with the new subkey at once.

The primary key is never revoked here: a stolen offline vault is a new estate.

### The keyring package
The package [hd-archive-keyring](../packages/hd-archive-keyring.md) holds the public keyrings of both repositories. Only a session of the vault makes it, never the build of HyprDebian: `repo-init`, `repo-subkey` and `repo-revoke` build it with `dpkg-deb` on the live ISO, from the keyrings of the vault, with the next version, a whole number one higher than the last. The vault keeps the latest one, `repository/hd-archive-keyring_<version>_all.deb`, in place of the one before, and its name is the record of the version. `anchors` and the exports copy that file and never build it again: a build of the same version gives other bytes, which `hd-repo-key import` refuses, and both repositories must serve the same file. A session with two such steps makes two versions; the gap does no harm. `hd-ca vault show` prints the file name.

### The export for a repository host
The repository host takes the signing subkeys of its repository from the vault, written to the plain stick:
```
sudo hd-ca vault repo-export /mnt/vault repo /mnt/transfer
```

`age` asks for a passphrase for this one transfer, as for [the export for ca](#the-export-for-ca): leave it empty and write the one it makes on a slip. It writes `/mnt/transfer/repo-signing.age` (`repo-dev-signing.age` for `repo-dev`): a tar.gz of `keys.pgp`, the public keyring of the repository and the secret subkeys that are valid, never the primary key, and the [keyring package](#the-keyring-package), encrypted with `age -p`. It never overwrites an export that exists. The package also goes next to it, unencrypted, as it holds only public keys, for a push after a revocation; the export of the other repository finds the same file there. On the console of the repository host:
```
sudo hd-repo-key import /mnt/transfer/repo-signing.age
```

asks for the passphrase from the slip, checks the package against the one installed on the host and the subkeys against the keyring of the repository in the package, imports the subkeys for the signing user and adds the package to the repository. Then delete the export from the plain stick and throw the slip away.

## The export for ca
The vault is never opened on `ca`. What the issuer takes from it goes there as the export, written to the plain stick in the session:
```
sudo hd-ca vault export /mnt/vault /mnt/transfer
```

`age` asks for a passphrase for this one transfer. Leave it empty: `age` makes one of 10 words and prints it, such as `during-rebel-crouch-almost-blouse-round-swarm-off-heart-icon`. Write it on a slip of paper. Never use the vault passphrase here: it is typed on `ca`, which is on the network, and with stick 1 it would open everything.

It writes `/mnt/transfer/issuer.age`: `root.pem`, `root-crl.pem`, every intermediate with its key, the online ssh CA keys `host-ca` and `user-ca` with their `.pub` files, and the `.pub` files of the standby keys for the anchors on `ca`, as a tar.gz encrypted with `age -p`. Never `root.key` or a standby private key: these stay on the sticks and the paper. It never overwrites an `issuer.age` that exists, so remove an old one first.

On the console of `ca`, `hd-ca init` or `hd-ca update` asks for the passphrase from the slip and decrypts the export in memory. Then delete `issuer.age` from the plain stick and throw the slip away: the passphrase guards nothing else, and the keys in the export are those `ca` holds anyway (CA-7). It only keeps them from being read off the plain stick, also from what a flash stick keeps of a deleted file. Every export gets a passphrase of its own.

## Copying stick 1 to a new stick
Whenever stick 1 changes (VLT-4): set up the third stick as `vault2` at `/mnt/vault2` as in [Setting up a stick](#setting-up-a-stick), with stick 1 open at `/mnt/vault`, then copy and check:
```
sudo cp -a /mnt/vault/. /mnt/vault2/
sudo hd-ca vault check /mnt/vault2 --same /mnt/vault
sudo umount /mnt/vault2
sudo cryptsetup close vault2
```

`check --same` checks both against their manifests, and that they hold the same files. The new stick goes to work on the next working day; the one it replaces comes home and is wiped. Its LUKS2 key slots are destroyed first, as an overwrite of flash is not reliable, then it is overwritten:
```
sudo cryptsetup luksErase /dev/sdY
sudo dd if=/dev/zero of=/dev/sdY bs=4M oflag=direct status=progress
```

`luksErase` asks to type `YES`. The wiped stick is the next third stick.

**After a lost or burnt stick 1** (VLT-7): fetch stick 2 from work, open it as `/mnt/vault`, and copy it to a new stick 1 the same way.

## The paper copy
A paper copy of the long-lived keys (VLT-5): the root with its key and CRL, the standby ssh CA keys, and the OpenPGP primary keys of the repositories, `repository/<name>/primary.pgp`. It is made once, and printed again only when one of them changes, after an [issuer compromise](#issuer-compromise) or [the primary keys](#the-primary-keys) of the repositories. It does not hold the intermediates, the online ssh CA keys or the signing subkeys: they live on `ca` and the repository hosts and are replaced from the root and the primary keys. The primary keys are in it whole, not as the output of paperkey: they are small, and so restore without the public key.
```
sudo hd-ca vault paper /mnt/vault /mnt/transfer/paper
```

age asks for a passphrase twice: type the vault passphrase. The folder gets:

| File | |
| --- | --- |
| `paper.age` | The tar.gz of the keys, encrypted with `age -p` and armoured as base64 text. |
| `paper.txt` | Its lines, numbered, each followed by the first 4 hex digits of its SHA-256, which finds a line typed wrong. |
| `paper-<n>.png` | The QR codes, 10 lines each. |
| `paper.html` | The text and the QR codes on pages to print. |

Nothing in it can be read without the vault passphrase, so the plain stick takes it to a computer with a printer. Print `paper.html`, then delete the folder from the plain stick. The paper goes off-site, apart from stick 2.

### Checking the paper copy
Once, after the first paper copy: restore a scratch vault from the paper alone, and compare it with stick 1. Either type `paper.txt` from the paper into a file of the live system, or take photos of the QR codes and bring them on the plain stick:
```
nano /tmp/paper.txt
sudo hd-ca vault restore /tmp/scratch /tmp/paper.txt
```
or:
```
sudo hd-ca vault restore /tmp/scratch /mnt/transfer/photos/*.jpg
```

age asks for the vault passphrase. A line typed wrong is named by its number before age runs. A paper copy with the keys of the repositories then asks for the version of hd-archive-keyring on the systems; for the scratch vault any number does. Then:
```
sudo hd-ca vault check /tmp/scratch --part-of /mnt/vault
```

checks that every key of the scratch vault is on stick 1, the same; the version of hd-archive-keyring the restore wrote, `repository/keyring-version`, is no key and is left out. `/tmp` of the live system is in memory, so the scratch vault is gone when it shuts down.

Without `hd-ca`, on any computer with age and tar, `paper.age` or the armour typed back gives the files with:
```
age -d paper.age | tar -xz
```

### Restoring from paper
A vault restored from paper is a working offline vault: it signs a new intermediate with `hd-ca vault renew`, and new online ssh CA keys come with `hd-ca vault compromise`. The estate is not used to rebuild it.

The paper holds the primary keys of the repositories, not their keyrings, which change every year, nor the signing subkeys or the keyring package. So `hd-ca vault restore` asks for the version of hd-archive-keyring on the systems, or takes it with `--keyring-version <n>`: `dpkg-query -W hd-archive-keyring` on any of them shows it, and when in doubt a higher number is safe. The vault keeps it in `repository/keyring-version` until its next package, version `<n>+1`.

Then a new signing subkey of each repository, see [A new signing subkey](#a-new-signing-subkey):
```
sudo hd-ca vault repo-subkey /mnt/vault repo
sudo hd-ca vault repo-subkey /mnt/vault repo-dev
```

Without a keyring, `repo-subkey` makes it from the primary key, with the new subkey alone; the keyring package comes with the second of them, once both repositories have a keyring. The systems lose the subkey the repository signs with now, and a revocation of before the restore is lost until that subkey expires, so the steps after it are those of [a stolen signing subkey](#a-stolen-signing-subkey): `repo-export` of each repository, `hd-manager push-keyring <deb> all`, then the imports.

## The files of the offline vault
| File | |
| --- | --- |
| `root.key`, `root.pem`, `root-crl.pem` | The X.509 root, its private key (0600) and its CRL. |
| `intermediates/<serial>.pem`, `intermediates/<serial>.key` | The intermediates that have not expired, and their keys (0600). |
| `host-ca`, `user-ca` and their `.pub` | The online ssh CA keys (0600), the copy for the issuer, which the export takes to `ca`. |
| `standby-host-ca`, `standby-user-ca` and their `.pub` | The standby ssh CA keys (0600). |
| `repository/<name>/primary.pgp` | The secret OpenPGP primary key of `repo` or `repo-dev` alone (0600). |
| `repository/<name>/keyring.pgp` | Its public keyring: the primary key with every subkey and revocation, what hd-archive-keyring ships. |
| `repository/<name>/subkeys/<fingerprint>.pgp` | The secret signing subkeys that have not expired and are not revoked (0600). |
| `repository/hd-archive-keyring_<version>_all.deb` | The latest [keyring package](#the-keyring-package); its name is the record of the version. |
| `repository/keyring-version` | After a restore from paper, until the next package: the version of hd-archive-keyring on the systems. |
| `history` | One line per step that changed the offline vault, with the time, the serials and the fingerprints. |
| `SHA256SUMS` | The manifest of every other file, as `sha256sum` writes it; `sha256sum -c SHA256SUMS` checks it too. |

The files the issuer takes have the names of its state folder: `root.pem`, `root-crl.pem`, `intermediates/`, `host-ca`, `user-ca`; the export holds them under the same names.

## The test vault
The test estate has a test vault in `local-testvm/vault/` of the repository, a plain folder that stands in for the LUKS2 sticks, see the skill `hyprdebian-test-vm`. The same commands fill it from the repository, without the live ISO:
```
python3 packages/hd-ca/hd-ca vault init local-testvm/vault --domain hdtest.internal
python3 packages/hd-ca/hd-ca vault renew local-testvm/vault
python3 packages/hd-ca/hd-ca vault export local-testvm/vault local-testvm/transfer
python3 packages/hd-ca/hd-ca vault repo-init local-testvm/vault
python3 packages/hd-ca/hd-ca vault repo-export local-testvm/vault repo local-testvm/transfer
```

The export goes to the test VM `ca`, which runs `hd-ca init` on it; `repo-signing.age` goes to the test VM `repo`, which runs `hd-repo-key import` on it. The keyring package of the test estate is the one of the test vault, which `anchors` writes for the first manager and the export carries to `repo`.

It holds test keys only. Never the real offline vault, never a real stick.
