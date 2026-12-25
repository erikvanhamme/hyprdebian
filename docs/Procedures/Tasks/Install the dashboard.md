Makes a system the dashboard host `dash` with `hd-dashboard`, before its enrolment, so the enrolment issues the server certificate of the role at once.

## Needs
- The system [installed](Install%20a%20system%20from%20the%20live%20ISO.md), not yet enrolled. On a system that is enrolled, see [Add a role](Add%20a%20role.md).
- `hd-dashboard` from the repository of the estate or, on a new estate, the [plain stick](Prepare%20a%20plain%20stick.md) with it, from [Copy the build to the plain stick](Copy%20the%20build%20to%20the%20plain%20stick.md). On a VM, pass the stick through first, see [The plain stick in a VM](Provision%20a%20VM.md#the-plain-stick-in-a-vm).

## Steps
1. Install `hd-dashboard`, from the repository:
   ```
   sudo apt install hd-dashboard
   ```
   or from the plain stick, mounted at `/mnt/transfer` as in [Using it](Prepare%20a%20plain%20stick.md#using-it):
   ```
   sudo apt-get install /mnt/transfer/hd-dashboard_<version>_all.deb
   sudo umount /mnt/transfer
   ```

## Done when
`dpkg -s hd-dashboard` shows `Status: install ok installed`. The dashboard serves on 443 once [enrolled](Enrol%20a%20system.md), with its server certificate.

See [hd-dashboard](../../packages/hd-dashboard.md).
