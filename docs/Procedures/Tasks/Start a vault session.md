Boots a computer into a vault session: the live ISO, with no network, the clock checked and the plain stick mounted. Every other task of a session is typed on its console.

## Needs
- The [live ISO stick](Make%20a%20live%20ISO%20stick.md).
- The [plain stick](Prepare%20a%20plain%20stick.md).
- A computer that boots from USB, with its network cable unplugged and no wifi set up. Never `ca` or a running system of the estate: boot it from the stick, its own disks stay untouched.
- The current time in UTC, from a phone or a clock.

## Steps
1. Unplug the network cable, boot the computer from the live ISO stick. The live user `user` is logged in on the console.
2. Turn the network and the ssh server off, so nothing can reach the system even when a cable goes in by mistake:
   ```
   sudo nmcli networking off
   sudo systemctl stop ssh
   ```
3. Check the clock. The keys made in the session start their validity at this time, and the live system cannot fetch it:
   ```
   date -u
   ```
   When it is off by more than a few minutes, set it:
   ```
   sudo date -u -s 'YYYY-MM-DD HH:MM'
   ```
4. Plug in the plain stick and find its device by its size, model and serial:
   ```
   lsblk -o NAME,SIZE,TRAN,MODEL,SERIAL,LABEL
   ```
   It shows the label `transfer` on its partition. Mount it:
   ```
   sudo mkdir -p /mnt/transfer
   sudo mount /dev/sdZ1 /mnt/transfer
   ```

## Device names
The tasks of a session name the devices so:

| Device | Stick | Opened as |
| --- | --- | --- |
| `/dev/sdX` | stick 1, the one at home | `vault` at `/mnt/vault` |
| `/dev/sdY` | a second vault stick: the copy | `vault2` at `/mnt/vault2` |
| `/dev/sdZ1` | the plain stick | `/mnt/transfer` |

Find each with `lsblk` when it is plugged in, and use the real name in its place. Check the device twice before a command that writes to it.

## Done when
`nmcli networking` prints `disabled`, `date -u` is right, and `/mnt/transfer` is mounted.
