Makes a system the repository host `repo` or `repo-dev` with `hd-repo`, and imports the signing subkeys of the repository from the export of the offline vault. The import adds the keyring package `hd-archive-keyring` to both suites of the repository.

## Needs
- The system [installed](Install%20a%20system%20from%20the%20live%20ISO.md), not yet enrolled: the enrolment ends with `apt-get update` against the repository, which needs the subkey.
- `hd-repo` from the repository of the estate or, for the first `repo` of a new estate, the [plain stick](Prepare%20a%20plain%20stick.md) with it, from [Copy the build to the plain stick](Copy%20the%20build%20to%20the%20plain%20stick.md). On a VM, pass the stick through first, see [The plain stick in a VM](Provision%20a%20VM.md#the-plain-stick-in-a-vm).
- On the plain stick: `repo-signing.age` (`repo-dev-signing.age` for `repo-dev`), from [Write the export for a repository](Write%20the%20export%20for%20a%20repository.md), and the slip marked with the name of the repository.
- The fingerprint sheet of [Make the repository keys](Make%20the%20repository%20keys.md).

## Steps
1. Mount the plain stick at `/mnt/transfer`, as in [Using it](Prepare%20a%20plain%20stick.md#using-it), and install `hd-repo`, from the stick:
   ```
   sudo apt-get install /mnt/transfer/hd-repo_<version>_all.deb
   ```
   or from the repository of the estate, for `repo-dev`, with `sudo apt install hd-repo`.
2. On the console of the host, import the export:
   ```
   sudo hd-repo-key import /mnt/transfer/repo-signing.age
   ```
   `age` asks for the passphrase of the slip. It prints the fingerprint of the primary key of the package in the export: compare it with the one of the repository on the sheet, and type `yes`.
3. Delete the export from the stick, and throw the slip away:
   ```
   sudo rm /mnt/transfer/repo-signing.age
   ```

## Done when
`hd-repo-key import` ended without an error. An upload never brings `hd-archive-keyring`: only the import adds it.

See [Setting up](../../packages/hd-repo.md#setting-up), [The signing subkeys](../../packages/hd-repo.md#the-signing-subkeys) and `man 8 hd-repo-key`.
