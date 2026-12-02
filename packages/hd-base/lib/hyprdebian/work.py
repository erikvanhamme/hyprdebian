"""The work lock, which a reboot job waits for.

The package hd-base installs this as /usr/lib/python3/dist-packages/hyprdebian/work.py, since
1.122. hd-up, hd-backup, hd-backup-vm, hd-backup-vms and hd-restore-vm import it, and
hd-agent for take():

    import sys
    sys.dont_write_bytecode = True
    from hyprdebian import work

    with work.hold():
        ...

Work holds the lock shared, so any number of them can run at the same time. A reboot job takes it
exclusively with take(), which fails while there is work, and keeps it until the system goes down;
work that starts after that is refused.

The lock is an open file description lock on LOCK_FILE, which belongs to the open file: the kernel
frees it when the process ends, however it ends. Commands that the process runs do not inherit the
file. Unlike with flock, only a process that can write the file can take the lock exclusively, so
other users than root can hold it shared, as hd-backup does, but cannot keep work from starting.
systemd-tmpfiles makes the file at boot, and the postinst of hd-base on its installation.
"""

import fcntl
import os
import struct

LOCK_FILE = "/run/hd-work.lock"


class WorkLockError(Exception):
    """The work lock cannot be held, so the work must not start."""


def set_lock(f, kind):
    """Sets an open file description lock of this kind on the whole file, without waiting."""
    # struct flock: l_type, l_whence, l_start, l_len and l_pid, which must be 0.
    fcntl.fcntl(f, fcntl.F_OFD_SETLK, struct.pack("hhqqi0q", kind, os.SEEK_SET, 0, 0, 0))


def hold():
    """Holds the work lock shared. Returns the open lock file, which holds it until it is closed;
    raises WorkLockError when a reboot job has the lock or the lock file cannot be opened."""
    try:
        f = open(LOCK_FILE, "rb")
    except OSError as e:
        raise WorkLockError(f"cannot open the work lock: {e}")

    try:
        set_lock(f, fcntl.F_RDLCK)
    except BlockingIOError:
        f.close()
        raise WorkLockError("the system is about to reboot.")
    except OSError as e:
        f.close()
        raise WorkLockError(f"cannot hold the work lock: {e}")

    return f


def take():
    """Takes the work lock exclusively, for a reboot job, without waiting. Returns the open lock
    file, which holds it until it is closed, or None while work holds the lock."""
    f = open(LOCK_FILE, "r+b")
    try:
        set_lock(f, fcntl.F_WRLCK)
    except BlockingIOError:
        f.close()
        return None
    except OSError:
        f.close()
        raise

    return f
