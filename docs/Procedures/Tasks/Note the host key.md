Notes the ssh host key of a new system from its console, for its enrolment, from the login banner that `hd-issue` of `hd-base` writes. `hd-manager enrol` asks to compare it with what it finds over the network: that is the one check that the system `enrol` talks to is this one.

## Needs
- The system [installed](Install%20a%20system%20from%20the%20live%20ISO.md), at its login prompt, on its own console: a monitor and keyboard, or the console of the VM in `virt-manager`.
- Paper and a pen.

## Steps
1. Read the banner above the login prompt:
   ```
   HyprDebian <version> · <suite> · tty1
   Host key SHA256:<43 characters> (ED25519)
   ```
2. Write down the whole fingerprint after `SHA256:`, with the host name. Read it back once.

Read it on the console itself, never over ssh.

## Done when
The paper holds the fingerprint of the system. Keep it until the system is enrolled; a system that is enrolled again asks to compare it again.
