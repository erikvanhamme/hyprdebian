Makes a key handle for each FIDO2 key of the owner on the manager, enrols each key with `hd-manager enrol-key`, gets its login and upload certificates with `hd-ssh-cert` of `hd-desktop`, and puts the handles in `key_handles`, so `enrol` hardens ssh and copies them to new desktops.

## Needs
- The manager [enrolled](Enrol%20the%20first%20manager.md), with `hd-desktop` [installed](Install%20the%20desktop.md).
- The owner's FIDO2 keys, two of them on a new estate.

## Steps
1. For each key, plug it in and make its key handle, with a name of its own for `<key>`:
   ```
   ssh-keygen -t ed25519-sk -f ~/.ssh/<key>
   ```
2. For each key, enrol it and get its certificates:
   ```
   hd-manager enrol-key ~/.ssh/<key>.pub <user>@<key name>
   hd-ssh-cert renew <key>
   hd-ssh-cert status
   ```
3. Put every key handle in `key_handles`, giving `manager_keys` too, as `hd-config-update` replaces the whole key:
   ```
   hd-config-update hd-manager '{"manager_keys": ["<the line of ~/.ssh/hd-manager.pub>"], "key_handles": ["~/.ssh/<key a>", "~/.ssh/<key b>"]}'
   ```

## Done when
`hd-ssh-cert status` shows a valid login and upload certificate for each key, and `key_handles` names them all.

See [enrol-key](../../packages/hd-manager.md#enrol-key), `man 1 hd-manager` and `man 1 hd-ssh-cert`.
