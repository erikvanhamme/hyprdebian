Uploads every package of the build to a new `repo`, before its enrolment, when it has no upload certificate to check yet: it takes the plain ssh key of the build computer in its `authorized_keys` until then.

## Needs
- `repo` [set up](Set%20up%20a%20repository.md) with `hd-repo` and its signing subkey, and the plain stick still mounted at `/mnt/transfer`, with `upload_key.pub` from [Copy the build to the plain stick](Copy%20the%20build%20to%20the%20plain%20stick.md).
- The build computer with the build, and the host key of `repo` [noted](Note%20the%20host%20key.md).

## Steps
1. On the console of `repo`, let the key of the build computer upload, and unmount the stick:
   ```
   sudo install -o repo -g repo -m 0600 /mnt/transfer/upload_key.pub /var/lib/hd-repo/.ssh/authorized_keys
   sudo umount /mnt/transfer
   ```
   Remove the stick from the VM.
2. On the build computer, in the root of the repository, upload every package of the build:
   ```
   make update-repo
   ```
   It asks for the host name: `repo.<domain>`. The first ssh to `repo` asks for its host key: compare it with the one noted from the banner. Every login runs `hd-repo-upload` as the command, see [Uploads](../../packages/hd-repo.md#uploads).

## Done when
`make update-repo` ended without an error. From the enrolment of `repo` on, it takes uploads with an upload certificate alone; its `authorized_keys` is unused.

See [Setting up](../../packages/hd-repo.md#setting-up).
