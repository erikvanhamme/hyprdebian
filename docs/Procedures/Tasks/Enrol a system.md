Enrols a system in the estate from a manager, with `hd-manager enrol`, which copies `hd-enrol-system` of `hd-base` to the system and runs it there: the system gets its machine and host certificates, the anchors, the ssh config of the estate, its apt source on `https://repo.<domain>/` with `hd-archive-keyring`, and hardened ssh once a login with the owner's certificate works.

## Needs
- A manager that works: `hd-manager` with its manager key and `manager_keys`, see [Setting up a manager](../../packages/hd-manager.md#setting-up-a-manager).
- `ca` up. Once `dash` holds its server certificate, `dash` up too: `enrol` checks the issuance log against it first, and stops before it signs anything when it cannot, see [The cross-check of the issuance log](../../packages/hd-manager.md#the-cross-check-of-the-issuance-log).
- `repo` reachable on 443 from the system, for the `apt-get update` at the end, and the system reachable over ssh from the manager. The installer allowed ssh in the firewall.
- A host name that is new in the estate. A name that still holds valid certificates is refused, unless `--replace`.
- DNS that resolves `<host>.<domain>` to the system, or its address at hand for `--address`.
- The host key, [noted](Note%20the%20host%20key.md) from the console.
- The password of the owner's user on the system.
- For the hardening: a FIDO2 key of the owner in `key_handles`, enrolled with a login certificate on the manager (`hd-ssh-cert status`). Without one, the system is enrolled but not hardened, see [Enrolling again](#enrolling-again).

## Steps
1. On the manager, as the owner, not as root:
   ```
   hd-manager enrol <host>
   ```
   With `--address <address>` when DNS does not know the system yet, `--dev` to link it to `https://repo-dev.<domain>/` instead of `repo`, and `--replace` for a system that was installed again.
2. **The host key.** It shows the fingerprint that `ssh-keyscan` found. Compare the whole string with the one noted and type `yes`. Anything else stops it with nothing changed.
3. **The password** of the user on the system, once, for the ssh login; and the password for sudo when sudo asks.
4. **The summary**: the full name, the roles found from the installed packages, the version of HyprDebian, the fingerprint of each new key, made on the system itself, and what the issuer already holds for the name. Type `yes` to sign the request with the manager key, which asks for its passphrase, and send it to the issuer.
5. **A touch of the FIDO2 key**, for the login with the owner's certificate. Only when that login works does `enrol` run `hd-harden --ssh` on the system, after which it takes certificates of the user CA alone: no password and no `authorized_keys`.
6. Check it from the manager. The first ssh to the host costs a touch of the FIDO2 key; no `known_hosts` entry is asked for, as the host certificate proves the host.
   ```
   ssh <host> hd-cert-renew --status
   ssh <host> hd-revocation-fetch --status
   ssh <host> hd-link-repo
   ssh <host> hd-harden
   ```

## Done when
It ends with `Enrolled <host>.<domain>.`, and the checks show the certificates, the lists, the source on `repo` and ssh `on`.

## Enrolling again
`enrol` on an enrolled system asks only for the identities of a role added later. When the system holds every certificate of its roles already, it makes no keys and sends nothing to the issuer: after the host key and the summary it goes on with the rest of the enrolment, and runs `hd-harden --ssh` once a login with the certificate works. That costs two touches of the FIDO2 key, one for the connection of `enrol` and one for that login. So it:
- hardens a system that was enrolled without a login certificate on the manager: get one with `hd-ssh-cert renew <key>` first;
- links `ca`, which holds its certificates from `hd-ca init`, to the repository with its keyring, and hardens its ssh.

## When enrol stops
- **Before the summary was signed**, as with a refused host key, a failed login, a wrong host name or estate domain on the system, or a failed cross-check of the issuance log: nothing was sent to the issuer and the system is as it was. Fix the cause and run `hd-manager enrol <host>` again.
- **After the issuer issued the certificates**, when the system could not install them: run `hd-manager enrol <host> --replace`, which makes every key new and cuts off the ones just issued.
- **After the installation**, at `apt-get update`, the keyring package, `hd-ssh-cert` or the login with the certificate: the system is enrolled. Fix the cause, which `enrol` names, and enrol it again.
- **The host key is in the host KRL**: the name was cut off before, and the old host key counts as compromised. Install the system again, or make a new host key on its console as `enrol` shows, and enrol it with `--replace`. See [cut-off](../../packages/hd-manager.md#cut-off).
- **`ca` or `dash` is down**: see [When ca is down](../../HyprDebian/Estate%20security.md#when-ca-is-down).

See [Enrolment](../../packages/hd-manager.md#enrolment) and `man 1 hd-manager`.
