With `hd-harden --ufw` of `hd-base`, lets ssh in from the local IPv4 networks alone, and opens port 443 to them on a system that serves the estate: the issuer on `ca`, the repository on `repo` and `repo-dev`, the dashboard on `dash`. `ca`, `repo` and `dash` need it at once, as every enrolment reaches them on 443.

## Needs
- The system installed, with the package of its role: `hd-ca`, `hd-repo` or `hd-dashboard`, which `hd-harden` knows the port of.

## Steps
1. On the system, on its console or over ssh:
   ```
   sudo hd-harden --ufw
   ```
2. Check it:
   ```
   sudo hd-harden
   ```

## Done when
The row `ufw` is `on`, and names ssh and the service of the role.

See [hd-harden](../../packages/hd-base.md#hd-harden) and `man 8 hd-harden`.
