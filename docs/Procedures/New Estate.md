Starts a new estate on a new server: from empty disks to a VM host, `vmhost`, with the VMs `ca`, `repo` and `dash` on it, and a first manager, each enrolled and hardened, with the offline vault of the estate made and stored. Every other system joins afterwards with [Installing and enrolling a new system](Installing%20and%20enrolling%20a%20new%20system.md). See [Starting an estate](../HyprDebian/Estate%20security.md#starting-an-estate) for why the steps go in this order.

Have at hand: the estate domain, such as `example.net`, which cannot change; DNS that resolves `vmhost`, `ca`, `repo`, `dash` and the manager under the estate domain to fixed addresses, which must not run on `vmhost` or depend on the estate; and what each procedure below asks for.

1. Build the packages and the live ISO, and put them on the sticks: [Build for a new estate](Build%20for%20a%20new%20estate.md).
2. Make the offline vault, with the anchors and the exports for `ca` and `repo`: [New offline vault](New%20offline%20vault.md).
3. Install the VM host: [New VM host](New%20VM%20host.md).
4. Install and set up the first manager: [New first manager](New%20first%20manager.md).
5. Make `ca`: [New ca](New%20ca.md).
6. Make `repo`: [New repo](New%20repo.md).
7. Make `dash`: [New dash](New%20dash.md).
8. Enrol the first manager and give it the owner's FIDO2 keys: [First manager joins the estate](First%20manager%20joins%20the%20estate.md).
9. Enrol `repo`, `dash`, the manager and `ca` again with `hd-manager`, which hardens their ssh and links `ca` to the repository: [Enrol a system](Tasks/Enrol%20a%20system.md#enrolling-again).
10. Install `hd-agent` on all four, on the same day: [Install the agent](Tasks/Install%20the%20agent.md).
11. Harden the rest of all four with `hd-harden`: [Harden a system](Tasks/Harden%20a%20system.md).
12. Enrol `vmhost` and finish it, from step 4 on, with the host key noted in [New VM host](New%20VM%20host.md): [Installing and enrolling a new system](Installing%20and%20enrolling%20a%20new%20system.md).
13. Back up `ca` off `vmhost` with `hd-backup-vm` of `hd-backup`, so it can be restored on another VM host when `vmhost` fails: [Backing up VMs](../packages/hd-backup.md#backing-up-vms).
14. Remove the VM tool and the ISO from `vmhost` when no more VMs are to be made: [Provision a VM](Tasks/Provision%20a%20VM.md#removing-the-tools).
15. Remove the build from the plain stick: [Copy the build to the plain stick](Tasks/Copy%20the%20build%20to%20the%20plain%20stick.md#removing-it).

Every other system joins with [Installing and enrolling a new system](Installing%20and%20enrolling%20a%20new%20system.md). The roles that are left:
- **The build server**: a VM `build` with [hd-buildserver](../packages/hd-buildserver.md), enrolled with the package installed, so it gets its upload certificate.
- **`repo-dev`**: as in [New repo](New%20repo.md), with `--dev` for the systems that use it.
- **More managers**: [Setting up a manager](../packages/hd-manager.md#setting-up-a-manager); their public keys go into `manager_keys` of every manager and the issuer, followed by `hd-manager push-keys all`.
