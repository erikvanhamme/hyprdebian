Makes an enrolled system serve the estate as `repo` or `repo-dev` with `hd-repo`, `dash` with `hd-dashboard`, or the build server with `hd-buildserver`. It gets the certificates of its role when the package of the role is installed at its enrolment, so the package goes in first and the system is enrolled again.

## Needs
- The system [enrolled](Enrol%20a%20system.md).

## Steps
1. On the system, on its console or with `ssh -t <host>` from the manager, install the package of the role:
   ```
   sudo apt install <hd-repo | hd-dashboard | hd-buildserver>
   ```
2. Set it up as its page says: [hd-repo](../../packages/hd-repo.md), [hd-dashboard](../../packages/hd-dashboard.md) or [hd-buildserver](../../packages/hd-buildserver.md).
3. On the manager, enrol it again. `enrol` asks only for the identities of the new role, without new machine or host keys:
   ```
   hd-manager enrol <host>
   ```

## Done when
`enrol` ended with `Enrolled <host>.<domain>.`, with the role in its summary.

A manager is set up as in [Setting up a manager](../../packages/hd-manager.md#setting-up-a-manager); its public key goes into `manager_keys` of every manager, followed by `hd-manager push-keys all`. `ca` gets its certificates from `hd-ca init`, not from `enrol`, see [New Estate](../New%20Estate.md).
