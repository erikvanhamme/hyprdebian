Enrols the first manager of a new estate from itself, once `ca`, `repo` and `dash` run, and gives it the desktop and the owner's FIDO2 keys, so every later enrolment hardens ssh.

Have at hand: the manager of [New first manager](New%20first%20manager.md), with its host key noted; `ca`, `repo` and `dash` of [New ca](New%20ca.md), [New repo](New%20repo.md) and [New dash](New%20dash.md); two FIDO2 keys of the owner.

1. Enrol the manager from itself with `hd-manager`, and point it at its own anchors: [Enrol the first manager](Tasks/Enrol%20the%20first%20manager.md).
2. Bring it up to date from `repo` with `hd-up`: [Upgrade a system](Tasks/Upgrade%20a%20system.md).
3. Install `hd-desktop`: [Install the desktop](Tasks/Install%20the%20desktop.md).
4. Enrol both FIDO2 keys with `hd-manager enrol-key`, get their certificates with `hd-ssh-cert` and put them in `key_handles`: [Enrol the FIDO2 keys of the owner](Tasks/Enrol%20the%20FIDO2%20keys%20of%20the%20owner.md).
