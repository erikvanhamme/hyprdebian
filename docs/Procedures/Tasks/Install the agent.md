Installs `hd-agent` on an enrolled system, which reports to the dashboard and runs the jobs of the managers, and has the manager write `manager_keys` into its settings: the enrolment wrote them only into the packages that were installed then.

## Needs
- The system [enrolled](Enrol%20a%20system.md), and `dash` up.
- Secure Boot [on](Turn%20Secure%20Boot%20on.md) where the system boots with UEFI: the first report pins the firmware keys, see [Firmware key pin](../../packages/hd-dashboard.md#firmware-key-pin).

## Steps
1. On the system, on its console or with `ssh -t <host>` from the manager, install it:
   ```
   sudo apt install hd-agent
   ```
2. On the manager, write `manager_keys` into its settings:
   ```
   hd-manager push-keys <host>
   ```
3. The first report goes out within 15 minutes. To send it now, on the system:
   ```
   sudo systemctl start hd-agent.service
   ```

Install it on the day of the enrolment: the dashboard shows a certificate red when no system reports it a day after its issue.

## Done when
The system shows on `https://dash.<domain>/`, without anything to register there, and `hd-manager push-keys` gave no warning of a difference between the issuance log and the dashboard.

See [hd-agent](../../packages/hd-agent.md) and `man 8 hd-agent`.
