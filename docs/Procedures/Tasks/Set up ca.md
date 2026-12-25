Makes a new system the issuer `ca` with `hd-ca`, from the export of the offline vault: `hd-ca init` takes the keys, issues the certificates of `ca` itself on its own console, and starts the issuer on port 443.

## Needs
- The VM `ca` [installed](Install%20a%20system%20from%20the%20live%20ISO.md).
- The [plain stick](Prepare%20a%20plain%20stick.md) with `hd-ca`, from [Copy the build to the plain stick](Copy%20the%20build%20to%20the%20plain%20stick.md). On a VM, pass the stick through first, see [The plain stick in a VM](Provision%20a%20VM.md#the-plain-stick-in-a-vm).
- On the stick: `issuer.age`, from [Write the export for ca](Write%20the%20export%20for%20ca.md), and `manager_keys`, from [Set up the first manager](Set%20up%20the%20first%20manager.md).
- The slip marked `ca`.

## Steps
1. On the console of `ca`, mount the plain stick at `/mnt/transfer`, as in [Using it](Prepare%20a%20plain%20stick.md#using-it), and install `hd-ca` from it:
   ```
   sudo apt-get install /mnt/transfer/hd-ca_<version>_all.deb
   ```
2. Set up the issuer:
   ```
   sudo hd-ca init /mnt/transfer/issuer.age --manager-keys /mnt/transfer/manager_keys
   ```
   `age` asks for the passphrase of the slip `ca`. It prints `https://ca.<domain>/`.
3. Delete the export from the stick, unmount it, and throw the slip away:
   ```
   sudo rm /mnt/transfer/issuer.age
   sudo umount /mnt/transfer
   ```
   Remove the stick from the VM.

## Done when
After [Turn the firewall on](Turn%20the%20firewall%20on.md) on `ca`, the issuer answers on the manager with the root alone:
```
curl --tlsv1.3 --cacert ~/anchors/estate-root.pem --fail -o /dev/null https://ca.<domain>/crl.pem
```

`ca` has no source of the repository, no agent and no hardened ssh yet: a later enrolment from the manager does the rest, see [Enrolling again](Enrol%20a%20system.md#enrolling-again).

See [Setting up ca](../../packages/hd-ca.md#setting-up-ca-hd-ca-init) and `man 8 hd-ca`.
