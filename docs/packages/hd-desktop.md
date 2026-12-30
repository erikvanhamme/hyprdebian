## Introduction
The package `hd-desktop` is the HyprDebian desktop. It depends on the packages of the desktop, so that they are installed with it and stay installed, and boots the system into Hyprland with greetd:
- Hyprland with uwsm, hyprpaper, hypridle and hyprlock, its dialogs from `hyprland-guiutils`, and XWayland for the programs that only speak X11;
- greetd, which logs the user in to Hyprland at the boot;
- the desktop portals of Hyprland and GTK, for screen sharing, the file chooser and the dark mode;
- kitty, mako, PipeWire with wiremix, its PulseAudio server and rtkit, and the screenshot tools grim, slurp and swappy;
- the dark GTK theme Adwaita-dark, with the colours of the HyprDebian theme over it, qt6ct and the Wayland plugin `qt6-wayland` for the Qt applications, the colour emoji of `fonts-noto-color-emoji`, and plymouth;
- yazi with [ouch](ouch.md) for its archives, and the applications audacious with its terminal interface, of [hd-audacious](hd-audacious.md), mpv, imv and firefox.

HyprDebian installs no recommends, see [hd-base](hd-base.md), so the package depends on everything the desktop needs.

Versions before 1.27 also depended on `git`, `git-delta`, `meld`, `nwg-look`, `pulseaudio-utils`, `qt5-gtk-platformtheme`, `qt6-gtk-platformtheme` and `libglib2.0-bin`, and had `.gitconfig` and the settings of nwg-look in `/etc/skel`. An upgrade removes those files, unless they were changed. `apt autoremove` then removes the packages, and the postinst says so; mark the ones that are still used as installed by hand first, such as `sudo apt-mark manual git`.

It holds the parts of the desktop, each with a page of its own:
- [hd-art](hd-art.md): the wallpapers;
- [hd-fonts](hd-fonts.md): JetBrains Mono with the icons of Nerd Fonts;
- [hd-menu](hd-menu.md): the keyboard-driven menu of the key bindings and the application launcher;
- [hd-message](hd-message.md): the message box, a title, a text and a row of buttons;
- [hd-theme](hd-theme.md): the theme engine;
- [hd-screensaver](hd-screensaver.md): the screensaver, which hypridle starts after 2 minutes;
- [hd-plymouth](hd-plymouth.md): the boot splash, which looks like the lock screen of hyprlock in the theme of the system and asks for the password of an encrypted ZFS dataset.

These were the packages `hd-art`, `hd-fonts`, `hd-menu`, `hd-theme`, `hd-screensaver` and `hd-plymouth` before. `hd-desktop` conflicts with them, replaces and provides them, so an upgrade removes them; the themes, the selected theme and the theme files of the users stay.

It also installs the files that new users get in their home directory, the commands that the key bindings run, the menu of the application launcher, the dark theme for GTK applications and the sudoers rule of the mount menus.

The package comes with the man pages `man 7 hd-desktop`, `man hd-desktop-render`, `man hd-launcher-cache`, `man hd-askpass`, `man hd-ssh-cert`, `man 8 hd-ssh-renew` and `man hd-firefox-policy`. The man pages of the parts are listed on their pages.

## Building the package
The package is built from `packages/hd-desktop` in this repository:
```
cd packages/hd-desktop
make deb
```

This builds `build/hd-desktop_<version>_<arch>.deb`. Its version is the version of HyprDebian, from `version.json` in the root of this repository, as for [hd-base](hd-base.md); hd-desktop has no version of its own. It depends on `hd-base` of exactly the same version, so the desktop and the base system always come from the same release. hd-menu and hd-message are compiled in a container, so the package is for the architecture of the build computer; see [hd-menu](hd-menu.md#building-the-package). The fonts are downloaded on the first build; see [hd-fonts](hd-fonts.md#building-the-package). Install it with:
```
sudo apt install ./build/hd-desktop_<version>_<arch>.deb
```

It needs the HyprDebian repository for `hd-base`, `hd-audacious`, `wiremix`, `yazi` and `ouch`.

The files involved are:
```
packages/hd-desktop/Makefile
version.json
packages/hd-desktop/deb/control
packages/hd-desktop/deb/copyright
packages/hd-desktop/deb/triggers
packages/hd-desktop/deb/preinst
packages/hd-desktop/deb/postinst
packages/hd-desktop/deb/postrm
packages/hd-desktop/hd-desktop-render
packages/hd-desktop/hd-launcher-cache
packages/hd-desktop/templates/greetd.toml.j2
packages/hd-desktop/hd-ask-poweroff, hd-ask-reboot, hd-mode-select, hd-mount, hd-mount-helper,
hd-unmount, hd-volume-down, hd-volume-mute, hd-volume-up
packages/hd-desktop/lib/hd_mount.py
packages/hd-desktop/tests/test_mount.py
packages/hd-desktop/hd-askpass
packages/hd-desktop/tests/test_askpass.py
packages/hd-desktop/usr/lib/environment.d/60-hd-askpass.conf
packages/hd-desktop/hd-ssh-cert
packages/hd-desktop/hd-ssh-renew
packages/hd-desktop/tests/test_ssh_cert.py
packages/hd-desktop/tests/test_session.py
packages/hd-desktop/usr/lib/systemd/system/hd-ssh-renew.socket
packages/hd-desktop/usr/lib/systemd/system/hd-ssh-renew@.service
packages/hd-desktop/usr/lib/systemd/user/hd-ssh-cert.service
packages/hd-desktop/usr/lib/systemd/user/hd-ssh-cert.timer
packages/hd-desktop/usr/lib/systemd/user/hd-session-agent.service
packages/hd-desktop/usr/share/hd-estate-ssh/client.d/hd-desktop.conf.j2
packages/hd-desktop/hd-firefox-policy
packages/hd-desktop/tests/test_firefox_policy.py
packages/hd-desktop/usr/lib/systemd/system/hd-firefox-policy.path
packages/hd-desktop/usr/lib/systemd/system/hd-firefox-policy.service
packages/hd-desktop/usr/share/hd-desktop/firefox/policies.json
packages/hd-desktop/templates/hd-theme/mako.j2
packages/hd-desktop/etc/...
packages/hd-desktop/usr/lib/systemd/system/greetd.service.d/hd-desktop.conf
packages/hd-desktop/usr/lib/systemd/system/hd-plymouth-handoff.service
packages/hd-desktop/usr/lib/systemd/system/plymouth-quit-wait.service.d/hd-desktop.conf
packages/hd-desktop/hd-plymouth-handoff
packages/hd-desktop/usr/share/hd-desktop/icons/warning.svg
packages/hd-desktop/hd-reboot-notify
packages/hd-desktop/hd-shutdown
packages/hd-desktop/usr/lib/systemd/user/hd-reboot-notify.path
packages/hd-desktop/usr/lib/systemd/user/hd-reboot-notify.service
packages/hd-desktop/man/hd-desktop.7
packages/hd-desktop/man/hd-desktop-render.8
packages/hd-desktop/man/hd-launcher-cache.1
packages/hd-desktop/man/hd-askpass.1
packages/hd-desktop/man/hd-ssh-cert.1
packages/hd-desktop/man/hd-ssh-renew.8
packages/hd-desktop/man/hd-firefox-policy.8
```

The files of the parts are listed on their pages.

`make test` runs the tests in `packages/hd-desktop/tests`, which need Python only; see [Mount menus](#mount-menus), [Security keys and ssh](#security-keys-and-ssh) and [The estate root in Firefox](#the-estate-root-in-firefox).

## Booting into Hyprland
greetd logs the user in to Hyprland on tty1 at the boot, without a password, with `uwsm start hyprland.desktop`. The output of Hyprland goes to `/var/log/hyprland.log`, which belongs to the user. greetd does this once per boot: after a logout from Hyprland, it starts the console on tty1 and stops.

The session runs on tty1, the VT of the boot splash, in the place of `getty@tty1.service`, so the splash stays on the screen until Hyprland has it; see [Handing over to Hyprland](hd-plymouth.md#handing-over-to-hyprland). greetd leaves the VT alone, as its config has `vt = "none"`, and `greetd.service` gives the session tty1 with `XDG_VTNR`. Until hyprpaper draws the wallpaper, Hyprland shows the colour `dark` of the theme, which `hd-theme.lua` sets, as `hyprland.lua` in `/etc/skel` turns the logo of Hyprland off.

greetd enables `greetd.service` on its installation. Its config, `/etc/greetd/config.toml`, is written by `hd-desktop-render` from the template `/usr/share/hd-desktop/templates/greetd.toml.j2`; the one of the package greetd is diverted to `/etc/greetd/config.toml.greetd`. The installation runs `hd-desktop-render`, and `greetd.service` runs it before every start, with the drop-in `/usr/lib/systemd/system/greetd.service.d/hd-desktop.conf`. A user that is made after the installation, as by the installer, is thus logged in from the first boot on. When `hd-desktop-render` fails, greetd starts with the config it has.

## Settings
The settings are the key `hd-desktop` of `/etc/hyprdebian/config.json`. There are no defaults: a missing setting is looked up on the system.

| Key | Without it | |
| --- | --- | --- |
| `user` | The user account with the lowest UID from `UID_MIN` to `UID_MAX` of `/etc/login.defs`, the first user that was made. | The user that greetd logs in to Hyprland. |

Without such an account, or when the user of the setting does not exist, greetd logs nobody in: it starts the console on tty1 and stops. To log in another user from the next boot on:
```
sudo hd-config-update hd-desktop '{"user": "alice"}'
sudo hd-desktop-render
```

`sudo hd-desktop-render --dry-run` shows the user and the config without writing it, and `hd-desktop-render --print-user` only prints the user.

## Files for new users
New users get these files in their home directory, from `/etc/skel`:

| Path | |
| --- | --- |
| `~/.config/hypr/hyprland.lua` | The config of Hyprland, with the [key bindings](../HyprDebian/Key%20Bindings.md). |
| `~/.config/hypr/hypridle.conf` | The screensaver of [hd-screensaver](hd-screensaver.md) after 2 minutes, hyprlock after 4, and the monitors off after that. |
| `~/.config/hypr/hyprlock.conf`, `hyprpaper.conf` | The lock screen and the wallpaper. |
| `~/.config/hypr/hyprtoolkit.conf` | The colours and the font of the dialogs of Hyprland, see [Dark theme](#dark-theme). |
| `~/.config/kitty`, `mako`, `mpv` | The terminal, the notifications and the media player. |
| `~/.config/alsa`, `pipewire` | The sound. |
| `~/.config/qt5ct`, `qt6ct` | The dark theme and the font of the Qt applications, see [Dark theme](#dark-theme). |
| `~/.config/gtk-3.0/gtk.css`, `~/.config/gtk-4.0/gtk.css` | The colours of the theme for the GTK applications, see [Dark theme](#dark-theme). |
| `~/.config/pam.d/hyprlock` | A PAM config for hyprlock, with the common config of the system. |
| `~/.config/VSCodium` | The settings of VSCodium: the font of the editor, and the colour theme HyprDebian. |
| `~/.icons`, `~/Pictures/Screenshots` | Empty directories for the cursor themes and the screenshots. |

The configs of Hyprland, hyprlock, hyprpaper, hyprtoolkit, kitty, mako, qt5ct, qt6ct, GTK 3, GTK 4 and VSCodium take their font, colours, borders, radius, gaps and background, as far as they have them, from the theme files that `hd-theme --apply` of [hd-theme](hd-theme.md) writes next to them, from the theme of the user, or the theme of the system while they have none. The user runs `hd-theme --apply` to write them, and again after another theme is selected. Settings below the line that uses the theme file take the place of the theme.

The installation of the package also gives these files to the user who is logged in to Hyprland, the one that `hd-desktop-render --print-user` prints, when that user exists: it copies the files of `/etc/skel` that are missing from their home directory, as that user, with `cp -a --update=none` of each entry of `/etc/skel`. Files that the user has are kept, and so is the mode of the home directory. Then it writes their theme files with `hd-theme --apply --no-reload`, as that user, so mako and hyprpaper, whose configs include them, start at the first login; when that fails, the installation goes on, and the user runs `hd-theme --apply` themselves. This is done on the first installation, and on an upgrade from a version before 0.3, which did not do it; later upgrades do not copy again, so a file that the user removed stays away. When the installer runs, the user does not exist yet, and the installer copies `/etc/skel` itself.

Other users keep their own files. To copy the files they are missing:
```
find /etc/skel -mindepth 1 -maxdepth 1 -exec cp -a --update=none -t ~/ {} +
```

## Commands
The key bindings run these commands, in `/usr/bin`:

| Command | |
| --- | --- |
| `hd-ask-reboot`, `hd-ask-poweroff` | Ask with [hd-menu](hd-menu.md) whether to reboot or power off, then run `hd-reboot` or `hd-poweroff` of [hd-base](hd-base.md). |
| `hd-mode-select` | Choose the resolution and refresh rate of a monitor with [hd-menu](hd-menu.md). |
| `hd-mount`, `hd-unmount` | Mount a drive that is plugged in or an `/etc/fstab` entry, and unmount it again, with [hd-menu](hd-menu.md); see [Mount menus](#mount-menus). |
| `hd-volume-up`, `hd-volume-down`, `hd-volume-mute` | Change the volume of the default output and show it in a notification. |

The menus above and the application launcher use [hd-menu](hd-menu.md), which has a lock of its own, so a second press of a key binding opens no second menu.

## Mount menus
`SUPER + M` runs `hd-mount` and `SUPER + U` `hd-unmount`. They offer two kinds of volumes, each with the least privilege it needs.

**Drives that are plugged in.** `hd-mount` lists the partitions and whole disks that `/usr/libexec/hd-desktop/hd-mount-helper` accepts, read with `lsblk` as the user, and runs the helper with sudo to mount the one chosen. `/etc/sudoers.d/hd-desktop` lets the users in the group `sudo` run the helper, and only the helper, as root without a password; `mount` and `umount` still ask for one. The user is always `SUDO_USER`, never an argument, and the helper takes only:

- `mount <device>`: a block device whose real path is under `/dev`, which `lsblk`, run by the helper itself, shows as `part` or `disk` with `HOTPLUG=1` or on a disk with `TRAN=usb`, not mounted, not in `/etc/fstab`, with vfat, exfat or ext4 and with a UUID that no other block device has. It refuses everything else: an option, a path outside `/dev`, a zvol, an internal disk, `zfs_member`, swap, LUKS, any other filesystem, one without a UUID. It mounts it on `/run/media/<user>/<UUID>` with `nosuid,nodev`, so a setuid binary on a stick does not run as root; vfat and exfat also get `uid=`, `gid=` of the user and `umask=077`, ext4 keeps its own owners.
- `unmount <mount point>`: a directory directly under `/run/media/<user>/` that `findmnt` shows with a block device as its source. It unmounts it and removes the directory.

The helper keeps no state: the mount point follows from the device, and what it mounted is what `findmnt` shows under `/run/media/<user>/`, which `hd-unmount` lists. It makes `/run/media` root:root 0755 and `/run/media/<user>` 0750, of root and the primary group of the user, so no directory on the path of a mount point belongs to the user and other users cannot read the drives. The kernel keeps the mount of a drive pulled without an unmount, and systemd leaves it, but its device is gone: `hd-unmount` does not list it, and each run of the helper unmounts it lazily and removes the empty mount points under `/run/media/<user>/` on which nothing is mounted.

lsblk shows `HOTPLUG=1` only when the firmware says that the USB port is removable, which QEMU and some boards never do; `TRAN=usb` covers those. Internal disks, SATA data disks and card readers that are neither hotplug nor on USB are not offered; they belong in `/etc/fstab`. The checks are in `/usr/lib/hd-desktop/hd_mount.py`, which the helper and `hd-mount` share, and `make test` gives them made-up output of `lsblk` and `findmnt`.

**Network volumes and other fstab entries** need no root at all, and the helper does not handle them:

- An entry with `noauto,x-systemd.automount` is mounted by systemd when its path is first used, and unmounted after `x-systemd.idle-timeout`. The menus do not show it. CIFS reads its credentials from a file of root with mode 0600, given with `credentials=`. For example:
  ```
  nas:/dpool /stor nfs noatime,noauto,nosuid,nodev,x-systemd.automount,x-systemd.idle-timeout=10min,x-systemd.mount-timeout=30s 0 0
  ```
- An entry with `user` or `users` is mounted by the setuid `mount(8)` for the user, with `nosuid,nodev,noexec` implied. `hd-mount` lists those that are not mounted and mounts them with `mount <target>`, and `hd-unmount` lists those that are mounted and unmounts them with `umount <target>`, both without sudo. With `user` only the user who mounted it can unmount it, with `users` anyone. For example:
  ```
  //nas/music /music cifs noauto,user,credentials=/etc/cifs-music 0 0
  ```

## Reboot and power off
In the desktop session, `hd-reboot` and `hd-poweroff` of [hd-base](hd-base.md#hd-reboot-and-hd-poweroff), and so `hd-ask-reboot` and `hd-ask-poweroff`, run `/usr/libexec/hd-desktop/hd-shutdown reboot` or `poweroff`. It asks every window to close, as `SUPER + W` does, and runs `systemctl reboot` or `systemctl poweroff` once all are gone.

An application that asks something first, such as whether to save a file, keeps its windows open. When the windows that are left have stayed the same for 3 seconds, [hd-message](hd-message.md) names their applications, one line per process with its window class, the name and pid of the process and the titles of its windows, and offers:

| Button | |
| --- | --- |
| Wait | Closes the message: answer the applications yourself, and the shutdown goes on once their windows are gone. Escape does the same. |
| Kill | Ends the processes of those windows with SIGTERM, and those still running 3 seconds later with SIGKILL. Their unsaved work is lost. |
| Cancel | Stops the shutdown. The applications that have closed stay closed. |

After Wait, the message comes back when an application closes the windows of its question but stays open, as when the question was cancelled, or when `hd-reboot` or `hd-poweroff` runs again, such as by its key binding. The windows of a question are those that `hd-shutdown` did not ask to close. An application that asks something, or closes, does not bring it back, so the questions can be answered in peace. A question inside the window itself, such as that of kitty, is not seen: when it is cancelled, run `hd-reboot` or `hd-poweroff` again to get the message back. An open message closes by itself when the windows change, and shows again with the windows that are left.

`hd-shutdown` does its work in the transient user unit `hd-shutdown.service`, so it is not stopped when it closes the terminal it was started from, and its output is in the journal:
```
journalctl --user -u hd-shutdown
```
While the unit runs, a second `hd-shutdown` sends it SIGUSR1, which shows the message again, and starts no second one.

## Pending reboot
The user unit `hd-reboot-notify.path` starts `hd-reboot-notify.service` in the desktop session when `/run/reboot-required` exists: when an upgrade writes it, and at every login until the reboot, see `hd-reboot-check` in [hd-base](hd-base.md#hd-reboot-check). It runs `/usr/libexec/hd-desktop/hd-reboot-notify`, which shows a notification with the reasons of `hd-reboot-check`. The service stays active after the notification, so it shows once per session. The postinst enables the unit for every user on its first installation, by its preset, and keeps the state the admin gave it over upgrades; a removal masks it, so a reinstall keeps that state, and a purge forgets it. To switch it off for a user:
```
systemctl --user disable --now hd-reboot-notify.path
```

## Security keys and ssh
`/usr/lib/environment.d/60-hd-askpass.conf` sets `SSH_ASKPASS` to `/usr/bin/hd-askpass` for the user manager of systemd, and so for the desktop session; `SSH_ASKPASS_REQUIRE` stays at its default, so ssh asks for a passphrase in the terminal when it has one. ssh runs `hd-askpass` with the prompt as its argument and its kind in `SSH_ASKPASS_PROMPT`.

- A notice, of the kind `none`, such as `Confirm user presence for key ...` when a FIDO2 key has to be touched: `hd-askpass` shows a notification of the app `hd-askpass` with `notify-send`, *ssh waits for a touch of the security key.*, with the key that the prompt names below it. It stays until ssh ends `hd-askpass` with SIGTERM, or until ssh is gone; `hd-askpass` then closes it with `makoctl dismiss`, without keeping it in the history of mako. SIGINT and SIGHUP do the same.
- Any other prompt, a passphrase or a question: `hd-askpass` prints nothing and exits 1, so ssh asks in the terminal or fails. Passphrases are typed in a terminal.

The config of mako ignores the timeout that a notification asks for, so the theme file of mako, `~/.config/mako/hd-theme`, holds a section `[app-name=hd-askpass]` with `default-timeout=0`. mako applies the global settings of its config first, so the `default-timeout` of `~/.config/mako/config` does not change it. An upgrade from a version before 1.148 writes the theme files of the user who is logged in to Hyprland again with `hd-theme --apply --no-reload`; mako reads them at the next login. Other users run `hd-theme --apply`.

To see the notification, until Ctrl+C:
```
SSH_ASKPASS_PROMPT=none hd-askpass "Confirm user presence for key ED25519-SK SHA256:..."
```

`make test` runs `hd-askpass` as ssh does, with a fake `notify-send` and `makoctl`. See `man hd-askpass`.

## The owner's ssh certificates
In an estate, the owner logs in on the hosts of the estate with a FIDO2 key and a login certificate of the user CA, and uploads to the repositories with an upload certificate of the same key (SSH-4 to SSH-11, SSH-17, SSH-18 and BLD-7 of the security spec). Both last 12 weeks and are renewed at 8. The certificates are files next to the key handle in `~/.ssh`, never in an agent; only the session certificate of 2 minutes lives in an agent of its own, see [The session certificate](#the-session-certificate):

| File | |
| --- | --- |
| `~/.ssh/<key>` | The key handle of the FIDO2 key, which `hd-manager enrol` copies to a desktop. |
| `~/.ssh/<key>-cert.pub` | The login certificate: the login name as its only principal. ssh loads it by itself. |
| `~/.ssh/<key>-upload-cert.pub` | The upload certificate: the principal `hd-repo-upload` alone. `make update-repo` gives it to ssh with `-o CertificateFile=...`; see [hd-repo](hd-repo.md). |
| `~/.ssh/hd-estate.conf` | The keys that ssh offers to the hosts of the estate, see below. |

`hd-ssh-cert`, run as the user, renews and writes them. It gets them from `hd-ssh-renew`, a root service that asks the issuer at `https://ca.<domain>/renew` over mTLS with the machine certificate of the system, which only root can read:

- `hd-ssh-renew.socket` listens on `/run/hd-ssh-renew.sock`, `root:sudo` 0660, so only the users of the group `sudo` can connect, and starts an `hd-ssh-renew@.service` for each connection. It reads one line of at most 8 KiB within 5 seconds. For one Ed25519 public key, on a security key or not, it asks the issuer for the login and the upload certificate of that key, and writes them back, or an error code: `bad-request`, `not-enrolled`, `refused`, `unreachable` or `failed`. The issuer gives them only for a key a manager enrolled with `hd-manager enrol-key`. It also takes `{"type": "check"}`, for which it fetches `/crl.pem` to see that the issuer answers, and a session request, which it passes to the issuer at `/session`, see [The session certificate](#the-session-certificate). Each connection gives a line in the journal with the uid and the pid of the caller and what it asked for: the fingerprint of the key, or the Key ID and the session key. The service runs without capabilities, writes nothing and has no access to the home directories. See `man 8 hd-ssh-renew`.
- `hd-ssh-cert renew` checks every answer before it writes it: `ssh-keygen -L` reads it, which checks the signature; it is a user certificate of the key, signed by a key of `/etc/hyprdebian/ca/user-ca.pub`, the online or the standby user CA, and valid now; a login certificate does not name `hd-repo-upload`, an upload certificate names only that; and its Key ID and principals are those of the certificate it replaces. It writes the certificate to a temporary file in `~/.ssh`, checks it there and renames it over the old one. Without keys named it takes the keys of `~/.ssh` on a security key and the keys that have a certificate already, and renews their certificates from two thirds of their lifetime, or when one is missing; `--force` renews them anyway.
- `hd-ssh-cert renew` also writes `~/.ssh/hd-estate.conf`, which the ssh config of the estate includes for the hosts of the estate: an `IdentityFile` for every key of `~/.ssh` with a login certificate. By itself ssh tries only the keys with a default name, such as `id_ed25519_sk`, and would never offer a second key of another name. One `IdentityFile` turns the default names off, so the file lists the keys with a default name that exist first, in the order of ssh: a system of 1.x still takes the owner's old key. It is written only when it changes, and removed when no key has a login certificate. A key outside `~/.ssh`, or with a name of other characters than letters, digits and `_.@+=-`, is not listed. `~/.ssh/config` is not touched, and ssh reads it first.

It runs:

- from the user timer `hd-ssh-cert.timer`, a minute after the login and every 6 hours after, with a random delay of up to 10 minutes; it does nothing without the estate root;
- from the hook that `hd-estate-ssh` of [hd-base](hd-base.md) writes into the ssh config of the estate, `/etc/ssh/ssh_config.d/20-hd-estate.conf`, from the template `/usr/share/hd-estate-ssh/client.d/hd-desktop.conf.j2`: `Match final host "*.<domain>" exec "/usr/bin/hd-ssh-cert hook %C"`. Right before ssh reads the certificates of a connection to a host of the estate, it renews those that end within a day, and gives up after 3 seconds, so ssh goes on with the old certificate when the issuer is down. Then it gets the session certificate when there is none, see below. It never matches, so it never changes the configuration of a connection;
- from `hd-manager enrol` of a desktop, as the owner, for the key handles it copied, see [hd-manager](hd-manager.md).

One touch of the security key opens a series of connections. For the hosts of the estate the same config sets `ControlMaster auto`, `ControlPath /run/user/%i/ssh-%C` and `ControlPersist 2m`: the first connection to a host becomes the master, and the next ones go through it without a touch. `/run/user/<uid>` is the `XDG_RUNTIME_DIR` of the user; ssh stops with an error where `${XDG_RUNTIME_DIR}` is not set, as under sudo, so the path is made from the uid. At every new connection the hook restarts the transient user timer `hd-ssh-stop-<hash>.timer`, 2 minutes ahead, which runs `ssh -O stop` on that socket: 2 minutes after the last new connection the master takes no new ones, and the next connection costs a touch again, while the sessions it has, such as a libvirt connection of virt-manager over `qemu+ssh://`, go on. A master without sessions ends after 2 minutes too. When the socket is not there after the 2 minutes, as after a login that nobody touched the key for, the timer does nothing. `ForwardAgent no` keeps the agent at home; `ProxyJump` goes through a host instead.

### The session certificate

Since 2.44, one touch of the security key opens new connections to every host of the estate for 2 minutes ([ADR 0016](../adr/0016-one-touch-opens-the-estate-for-2-minutes.md)). It needs hd-ca 0.8 or later on `ca`; an older issuer has no `/session`, so the request fails after the touch, and ssh logs in with the FIDO2 key. The touch gets a session certificate: a login certificate of 2 minutes, with the principal and the permits of the login certificate, for an Ed25519 key that the hook makes in memory. A dedicated `ssh-agent`, the session agent, holds key and certificate, and nothing else:

- The user unit `hd-session-agent.service` runs `ssh-agent -D -a /run/user/<uid>/hd-session-agent.sock`. It is enabled for every user by its preset, starts at the login, the first time at the login after the installation, and does nothing without the estate root.
- The ssh config of the estate sets `IdentityAgent /run/user/%i/hd-session-agent.sock` for the hosts of the estate, so ssh offers the session certificate first, and the FIDO2 keys of `~/.ssh/hd-estate.conf` after it. The owner's own agent is not asked for the hosts of the estate.

The hook gets the session certificate at a new connection to a host of the estate. It does nothing when the master of the connection is there, which carries it without a login; when ssh only prints its config (`-G`) or talks to a master (`-O`); when no FIDO2 key of `~/.ssh` has a login certificate that is valid now; or when the session agent holds a session certificate already: none is asked for while it holds one, and none is renewed without a new touch, so the window is fixed. Otherwise:

1. It takes the lock `/run/user/<uid>/hd-session.lock`, so only one connection asks for a touch.
2. It asks `hd-ssh-renew`, within what is left of the 3 seconds, whether the issuer answers, without a touch. If not, it gives up, and ssh logs in with the FIDO2 key, at a touch per host as before.
3. It makes the Ed25519 key with `openssl`, through pipes, and signs a session request, `hyprdebian.session_request` of [hd-base](hd-base.md), with `ssh-keygen -Y sign -n hd-session@<domain>`: one touch of the first FIDO2 key of `~/.ssh/hd-estate.conf` with a valid login certificate that is plugged in. `hd-askpass` shows the notification of the touch, and a line on the terminal says which key waits. It waits 30 seconds for the touch; without it, ssh logs in with the FIDO2 key.
4. It passes the request through `hd-ssh-renew` to the issuer, see [hd-ca](hd-ca.md), and checks the certificate it gets within 5 seconds as `renew` checks one: `ssh-keygen -L` reads it, it is a user certificate of the session key, of a user CA of `/etc/hyprdebian/ca/user-ca.pub`, valid now, with the Key ID `session:<Key ID>` and the principals of the login certificate. It adds key and certificate to the session agent through the protocol of `ssh-agent`, with the lifetime of the time left on the certificate, as `ssh-add -t` does, so the agent drops them when the certificate ends. The private key is never in a file, and never in another agent.

Connections that start together, as `hd-manager push-keys all`, wait on the lock up to 40 seconds, as long as the first one may take: 3 seconds for the issuer, 30 for the touch and 5 for the certificate. When they get it, they use the session key. When the first one got none, it marks that in `/run/user/<uid>/hd-session.failed`, and the connections that waited fall back to the FIDO2 key, one at a time: each keeps the lock, in a small process of its own, until its master is there, so its login is done, or its ssh is gone, for 30 seconds at most. So they do not ask the key for a signature all at once, which made a login fail with `device not found` while the key was plugged in. A connection that starts later asks for a touch again.

A master that was opened with a session certificate outlives it: for that one host, new connections go on without a touch while they come within 2 minutes of each other, as above. The upload certificate stays on the FIDO2 key, at one touch per upload.

`make test` runs the hook against the real issuer of hd-ca on localhost and a real `ssh-agent`, with the fake FIDO2 keys of `sk_fixture` of hd-base and a fake `ssh-keygen` that signs with them: one touch for several hosts and for many connections at once, the fallback after a failure, the issuer down, no touch in time, the checks of the certificate and its lifetime in the agent.

To see the keys and their certificates, and to renew them now:
```
hd-ssh-cert status
hd-ssh-cert renew --force
```

A new FIDO2 key is enrolled on a manager with `hd-manager enrol-key`; copy its key handle and `.pub` to `~/.ssh` of each desktop and run `hd-ssh-cert renew <key>` there. `make test` runs `hd-ssh-renew` and `hd-ssh-cert` against the real issuer of hd-ca on localhost, and the ssh config of the estate with the real ssh. See `man hd-ssh-cert`.

## The estate root in Firefox
In an estate, Firefox trusts the servers of the estate, such as `https://dash.<domain>/`, as the system store of [hd-base](hd-base.md) does (TLS-5 of the security spec). The name constraint of the estate root keeps it from vouching for any other name. hd-desktop ships the Firefox policy `/usr/share/hd-desktop/firefox/policies.json`:

```
{"policies": {"Certificates": {"Install": ["/etc/hyprdebian/ca/estate-root.pem"]}}}
```

Firefox reads the policy of the system at `/etc/firefox/policies/policies.json`, and at each start installs the root in the certificate store of the profile, where it stays. `hd-firefox-policy`, in `/usr/libexec/hd-desktop`, makes that file a symbolic link to the policy of hd-desktop once the estate root is installed, and removes the link, and the directory `/etc/firefox/policies` when it is empty, when the root is gone; so Firefox on a system outside an estate has no policy that names a file that is not there. The postinst runs it, and `hd-firefox-policy.path` runs it through `hd-firefox-policy.service` whenever `/etc/hyprdebian/ca/estate-root.pem` changes, as enrolment and `hd-ca init` install it. A `policies.json` that is not that link is the admin's own: it is left as it is, and the run says so in the journal; Firefox then gets no estate root from hd-desktop.

There is no managed bookmark (TLS-9): after the first visit, typing `dash` in the address bar completes to the full name. `about:policies` in Firefox shows the policy it took. `make test` runs `hd-firefox-policy` in a temporary directory. See `man hd-firefox-policy`.

## Application launcher
`SUPER + SPACE` opens the application launcher: the menu that `hd-launcher-cache` prints, in [hd-menu](hd-menu.md), 40% of the width and the height of the screen unless the key `hd-launcher` sets its size, see below. The application or item chosen is started with `uwsm app --`, as a systemd user unit of its own: its own cgroup, its output in the journal and a clean stop at the logout. The other applications of the key bindings, such as the terminal, the browser and VSCodium, are started with `uwsm app` too; the menus and short commands are not.

`hd-launcher-cache`, in `/usr/bin`, works for whoever runs it:

| | Root | Other users |
| --- | --- | --- |
| Settings, the keys `hd-launcher` and `hd-theme` | `/etc/hyprdebian/config.json` | `~/.config/hyprdebian/config.json` when it has the key, else `/etc/hyprdebian/config.json` |
| Cache | `/var/cache/hd-launcher` | `~/.cache/hd-launcher` |

```
hd-launcher-cache              print the menu for hd-menu
hd-launcher-cache --update     write the menu and its icons in the cache
hd-launcher-cache --update-all as root: write the cache of the system and of every user in the group users
hd-launcher-cache --dry-run    print the menu that --update would write, write nothing
```

Without arguments, it prints the menu in the cache of the user, else the one in the cache of the system. When neither has one, it prints a menu with the single option `No cache` and a warning icon, `/usr/share/hd-desktop/icons/warning.svg`, which does nothing when chosen. Root only looks in the cache of the system. The key binding in `~/.config/hypr/hyprland.lua` pipes it into `hd-menu`.

`--update` writes the menu from the `.desktop` files in `/usr/share/applications` and its subdirectories. An application is in it when its `.desktop` file is of the `Type` Application, has a `Name` and an `Exec`, is not `NoDisplay` or `Hidden`, is not left out for Hyprland by `OnlyShowIn` or `NotShowIn`, has its `TryExec` installed, when it has one, and is not left out by the settings below. The items added in the settings are in it too. The label is the `Name` of an application or the `name` of an item. The value is the command line that starts it, quoted for the shell, which the launcher runs with `sh -c`: `uwsm app --` with the desktop file ID of an application, such as `firefox.desktop`, or the command of an item. The options are sorted on the label, in ascending order, without regard to case.

The icon is looked up by the `Icon` of the application in the icon themes hicolor and Adwaita and in `/usr/share/pixmaps`, or taken from its path when it is one. A PNG is used as it is; an SVG is rendered to a PNG of the `icon_size` of the [theme](hd-theme.md) in `icons` of the cache, only when the PNG there was not rendered from that SVG at that size.

`--update-all`, for root only, writes the cache of the system and then runs `hd-launcher-cache --update` with `runuser` as each user whose primary or supplementary group is `users` and whose home directory exists, so each cache belongs to its user and is made from the settings of that user. A user whose cache cannot be written is reported; the others are still written.

The apt hook `/etc/apt/apt.conf.d/90hd-launcher` runs `hd-launcher-cache --update-all` each time apt has run dpkg: after an installation, an upgrade or a removal, so the menus of the system and of the users follow the applications. A failure is reported but does not fail apt. The installation of the package runs it too. The cache of a user who is not in the group `users` is only written when that user runs `hd-launcher-cache --update`. After another theme is selected, with another `icon_size`, or after the settings changed, run it again:
```
sudo hd-launcher-cache --update
hd-launcher-cache --update
```

The key `hd-launcher` of the configuration leaves applications out, adds items of its own and sets the size of the menu:
```json
"hd-launcher": {
    "exclude": ["debian-xterm.desktop", "debian-uxterm.desktop", "uuctl.desktop"],
    "add": [
        {
            "name": "Btop",
            "command": ["kitty", "-e", "btop"],
            "icon": "utilities-system-monitor"
        }
    ],
    "width": "60%",
    "height": 800
}
```

| Member | | |
| --- | --- | --- |
| `exclude` | Optional | The desktop file IDs to leave out; the `.desktop` at the end may be left out. `hd-launcher-cache --dry-run` shows the ID of every application. |
| `add` | Optional | The items to add. |
| `add[].name` | | The label. |
| `add[].command` | | The words of the command, a list of strings, run without a shell. For pipes, variables or `~`, use `["sh", "-c", "..."]`. |
| `add[].icon` | Optional | The path of a PNG or SVG, or the name of an icon, looked up as the `Icon` of an application. An icon that is not found is reported and left out. |
| `width`, `height` | Optional | The width and the height of the menu: a number of logical pixels above 0, or a percentage of the output above 0 and at most 100, a string such as `"60%"`. 40% each by default. |

Other members, or a key that is not such an object, are an error, and the menu is not written. Write the key with `hd-config-update`, then the menu; with sudo for the system, without for yourself only:
```
sudo hd-config-update hd-launcher '{"exclude": ["debian-xterm"], "add": [{"name": "Btop", "command": ["kitty", "-e", "btop"]}]}'
sudo hd-launcher-cache --update
hd-config-update hd-launcher '{"exclude": ["debian-xterm"]}'
hd-launcher-cache --update
```

## Dark theme
The GTK and the Qt applications and the dialogs of Hyprland look the same: dark, in the colours of the HyprDebian theme, in its font, and with the file chooser of GTK. Their base is the dark Adwaita theme in `JetBrainsMono NFM Medium 11`; `hd-theme --apply` of [hd-theme](hd-theme.md) puts the colours of the theme over it, and for GTK the font of the theme in its size `font-size-small`.

`/etc/dconf/db/local.d/00-dark-theme` asks GTK applications for the dark Adwaita theme, Adwaita-dark of `gnome-themes-extra-data`, and `01-font` for the font of HyprDebian, `JetBrainsMono NFM Medium 11`, of the interface, the documents and the monospaced text. `/etc/dconf/profile/user` adds the system database `local` to the one of the user, and the installation compiles it with `dconf update`. GTK applications on XWayland have no XSETTINGS and do not read dconf; they get the same from `/etc/gtk-3.0/settings.ini` and `/etc/gtk-4.0/settings.ini`.

The Qt applications get it from qt5ct and qt6ct, which `QT_QPA_PLATFORMTHEME=qt5ct` in `~/.config/hypr/hyprland.lua` loads for Qt 5 and Qt 6 alike: `~/.config/qt5ct/qt5ct.conf` and `~/.config/qt6ct/qt6ct.conf` give them the style Fusion with the colour scheme of the theme, `~/.config/qt5ct/colors/hd-theme.conf` and `~/.config/qt6ct/colors/hd-theme.conf`, which `hd-theme --apply` writes, the font, the Adwaita icons and the file chooser of the desktop portals. The commands `qt5ct` and `qt6ct` change them. The package depends on `qt6ct`, `qt6-xdgdesktopportal-platformtheme` and `qt6-wayland`, which lets the Qt 6 applications run on Wayland instead of XWayland, as `QT_QPA_PLATFORM=wayland;xcb` asks for first. It does not depend on qt5ct, as the desktop has no Qt 5 applications; for those, install:

```bash
sudo apt install qt5ct qt5-xdgdesktopportal-platformtheme qtwayland5
```

The colour scheme `hyprdebian` in `/usr/share/qt5ct/colors` and `/usr/share/qt6ct/colors` has the colours of Adwaita-dark, for those who choose it with qt5ct or qt6ct. The font of the Qt applications stays the one in `qt5ct.conf` and `qt6ct.conf`.

The GTK applications get the colours of the theme from `~/.config/gtk-3.0/gtk.css` and `~/.config/gtk-4.0/gtk.css`, which import the `hd-theme.css` that `hd-theme --apply` writes next to them. They set the named colours of Adwaita and libadwaita; the parts that Adwaita-dark of GTK 3 draws in colours of its own keep them. The font of the theme goes in the dconf database of the user.

The dialogs of Hyprland, of `hyprland-guiutils`, get the same colours, font and radius from `~/.config/hypr/hyprtoolkit.conf` of hyprtoolkit, which sources `hd-theme-hyprtoolkit.conf` of `hd-theme --apply`.

An upgrade from a version before 1.28 gives the user who is logged in to Hyprland the folders `~/.config/qt5ct` and `~/.config/qt6ct` and `~/.config/hypr/hyprtoolkit.conf`, as the first installation does, and says to set `QT_QPA_PLATFORMTHEME` to `qt5ct` in their `~/.config/hypr/hyprland.lua`, which still names `gtk3`, and to remove `QT_STYLE_OVERRIDE`, as in `/etc/skel/.config/hypr/hyprland.lua`.

An upgrade from a version before 1.56 gives that user the two files `gtk.css`, and says how to give the theme to their `qt5ct.conf`, `qt6ct.conf` and `hyprtoolkit.conf`: `color_scheme_path` set to `~/.config/qt5ct/colors/hd-theme.conf` and `~/.config/qt6ct/colors/hd-theme.conf`, and `source = ~/.config/hypr/hd-theme-hyprtoolkit.conf` in place of the colours, `font_family` and `font_family_monospace`, as in `/etc/skel`.

An upgrade from a version before 1.59 says to set `disable_hyprland_logo = true` in the `misc` section of `~/.config/hypr/hyprland.lua`, as in `/etc/skel`, and to run `hd-theme --apply`, so that Hyprland shows the colour `dark` of the theme instead of its logo until the wallpaper shows.

## Removing the package
Removing the package removes the greetd config of `hd-desktop-render` and puts back the one of the package greetd, which logs nobody in. It stops `hd-ssh-renew.socket` and `hd-firefox-policy.path`, masks the user units `hd-ssh-cert.timer`, `hd-reboot-notify.path` and `hd-session-agent.service`, removes the link of `hd-firefox-policy` in `/etc/firefox/policies`, and runs `hd-estate-ssh`, which takes the hook and the ControlMaster out of the ssh config of the estate; the certificates in `~/.ssh` stay. The files in `/etc/skel`, the dconf files, the sudoers rule, the apt hook and the menu of the launcher stay until the package is purged; the apt hook does nothing without `hd-launcher-cache`; the settings in `/etc/hyprdebian/config.json` and the caches and settings of the users in their home directories stay.

## Files
| Path | Purpose |
| --- | --- |
| `/usr/sbin/hd-desktop-render` | Writes the greetd config. |
| `/usr/share/hd-desktop/templates/greetd.toml.j2` | The template of the greetd config. |
| `/usr/lib/systemd/system/greetd.service.d/hd-desktop.conf` | Runs `hd-desktop-render` before greetd starts, and runs the session on tty1 in the place of `getty@tty1.service`. |
| `/usr/lib/systemd/system/hd-plymouth-handoff.service`, `/usr/lib/systemd/system/plymouth-quit-wait.service.d/hd-desktop.conf`, `/usr/libexec/hd-desktop/hd-plymouth-handoff` | Hand the boot splash over to Hyprland; see [hd-plymouth](hd-plymouth.md#handing-over-to-hyprland). |
| `/etc/greetd/config.toml` | The greetd config, written by `hd-desktop-render`. |
| `/etc/greetd/config.toml.greetd` | The config of the package greetd, diverted. |
| `/etc/hyprdebian/config.json` | The settings, in the keys `hd-desktop` and `hd-launcher`. |
| `~/.config/hyprdebian/config.json` | The settings of a user, in the key `hd-launcher`. |
| `/usr/bin/hd-launcher-cache` | Writes and prints the menu of the application launcher. |
| `/var/cache/hd-launcher/launcher.json`, `/var/cache/hd-launcher/icons` | The menu of the application launcher of the system and the PNGs rendered from SVG icons. |
| `~/.cache/hd-launcher/launcher.json`, `~/.cache/hd-launcher/icons` | The same, of a user. |
| `/usr/share/hd-desktop/icons/warning.svg` | The icon of the menu without a cache. |
| `/etc/apt/apt.conf.d/90hd-launcher` | Runs `hd-launcher-cache --update-all` each time apt has run dpkg. |
| `/var/log/hyprland.log` | The output of Hyprland. |
| `/usr/bin/hd-*` | The commands of the key bindings. |
| `/usr/libexec/hd-desktop/hd-mount-helper` | Mounts a drive that is plugged in on `/run/media/<user>/<UUID>` and unmounts it, for the mount menus, run with sudo. |
| `/usr/lib/hd-desktop/hd_mount.py` | The checks of the mount menus. |
| `/run/media/<user>/<UUID>` | The mount points of the drives. |
| `/usr/libexec/hd-desktop/hd-reboot-notify`, `/usr/lib/systemd/user/hd-reboot-notify.*` | The notification of a pending reboot. |
| `/usr/libexec/hd-desktop/hd-shutdown` | Closes the applications before a reboot or power off. |
| `/usr/bin/hd-askpass`, `/usr/lib/environment.d/60-hd-askpass.conf` | The askpass program of ssh, which shows the touch notice of a security key, and the setting of `SSH_ASKPASS`. |
| `/usr/bin/hd-ssh-cert`, `/usr/lib/systemd/user/hd-ssh-cert.*` | Renews the owner's ssh certificates in `~/.ssh`, and its user timer; its hook gets the session certificate. |
| `/usr/lib/systemd/user/hd-session-agent.service` | The session agent, the `ssh-agent` of the session certificate. |
| `/usr/libexec/hd-desktop/hd-ssh-renew`, `/usr/lib/systemd/system/hd-ssh-renew.socket`, `hd-ssh-renew@.service` | Asks the issuer for the owner's certificates of one key, and for session certificates, for `hd-ssh-cert`. |
| `/run/hd-ssh-renew.sock` | The socket of `hd-ssh-renew`, for the group `sudo`. |
| `/usr/libexec/hd-desktop/hd-firefox-policy`, `/usr/lib/systemd/system/hd-firefox-policy.path`, `hd-firefox-policy.service` | Links the policy of Firefox that installs the estate root, when the root changes. |
| `/usr/share/hd-desktop/firefox/policies.json` | The policy of Firefox that installs the estate root. |
| `/etc/firefox/policies/policies.json` | The policy of Firefox: the link to the one of hd-desktop, on a system in an estate. |
| `/usr/share/hd-estate-ssh/client.d/hd-desktop.conf.j2` | The ssh settings of the hosts of the estate that `hd-estate-ssh` adds to its client config: the hook of `hd-ssh-cert`, the ControlMaster, the session agent and the include of `~/.ssh/hd-estate.conf`. |
| `/run/user/<uid>/ssh-<hash>` | The ControlMaster sockets of the connections to the hosts of the estate. |
| `/run/user/<uid>/hd-session-agent.sock`, `hd-session.lock`, `hd-session.failed` | The socket of the session agent, the lock of the hook and the mark of a session certificate that was not got. |
| `/etc/sudoers.d/hd-desktop` | Lets the group `sudo` run `hd-mount-helper` without a password. |
| `/etc/dconf/profile/user`, `/etc/dconf/db/local.d/00-dark-theme`, `01-font` | The dark theme and the font for GTK applications. |
| `/etc/gtk-3.0/settings.ini`, `/etc/gtk-4.0/settings.ini` | The same, for GTK applications on XWayland. |
| `/usr/share/qt5ct/colors/hyprdebian.conf`, `/usr/share/qt6ct/colors/hyprdebian.conf` | The colours of Adwaita-dark for the Qt applications. |
| `/etc/skel/...` | The files for new users. |
