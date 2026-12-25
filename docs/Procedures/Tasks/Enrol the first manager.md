Enrols the first manager of a new estate from itself, with `hd-manager enrol`, over ssh to its own name, and points its setting `anchors` back at `/etc/hyprdebian/ca`, which the enrolment fills.

## Needs
- The manager [set up](Set%20up%20the%20first%20manager.md), with its anchors in `~/anchors`.
- `ca`, `repo` and `dash` enrolled and reachable on 443.
- Its own host key, [noted](Note%20the%20host%20key.md) from its console.

## Steps
1. On the manager, enrol it as in [Enrol a system](Enrol%20a%20system.md):
   ```
   hd-manager enrol <manager>
   ```
   Compare the host key with its own banner. The enrolment installs `hd-archive-keyring` on the manager too, so from now on it pushes the package of the repository, never the one of the anchors. It ends not hardened while `key_handles` is empty.
2. Point `anchors` back at the default, by giving `manager_keys` alone:
   ```
   hd-config-update hd-manager '{"manager_keys": ["<the line of ~/.ssh/hd-manager.pub>"]}'
   ```

## Done when
`/etc/hyprdebian/ca` holds the anchors, and the settings of `hd-manager` have no `anchors`.
