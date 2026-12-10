# A restore checks the content of the backup folder, not who owns it

`hd-restore-vm` runs as root on a backup folder that the backup user, or malware that runs as that user, can change, and that may come from another system: a VM is migrated by restoring it from a backup folder on an NFS mount. So the restore trusts nothing in the folder and does not look at who owns it; it checks the content instead, before anything is changed. Only the streams of finished backups, below the number in `<vm>.sequence`, are received, and only volumes; the NVRAM goes to the folder of libvirt under the target name, whatever the XML says; the XML must name the VM of the folder and pass an allowlist that keeps out everything that runs a program or touches a host file or device; and the restore never overwrites a dataset, a VM or an NVRAM file that exists. Whatever a restore leaves out, like a passthrough device, the admin adds again with `virsh edit`, a deliberate act.

## Considered Options

- **Refuse a backup folder or files that do not belong to root.** Rejected: on an NFS export with `root_squash`, the default, root cannot own or chown the files, so a migration would break, and a copy restored from a carrier belongs to the user who restored it.
- **Refuse only the known dangerous elements of the XML.** Rejected in favour of an allowlist: libvirt has too many elements that run programs, open host files or make libvirt chown them to list them all.
- **Accept the folder and document that it must be trusted.** Rejected: the backup user's folder is exactly what malware as that user can write.
- **An option to define the XML as it is.** Rejected: the admin pressing Enter is not a check.
