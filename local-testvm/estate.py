#!/usr/bin/python3
"""The test estate of HyprDebian 2.0: six VMs on beast for the tickets of the Estate CA.

A tool of the test estate, see .claude/skills/hyprdebian-test-vm and testestate.py, run from the
root of the repository. The VMs are ca, repo, dash, build, mgr and client; a VM argument is one of
those names, and leaving them out means all of them. The answers of their installations are in
estate.json next to this script (in .gitignore; estate.json.example shows it without the
password). The output of the long steps is in log/.

    estate.py setup                     the network, the zvols, the domains, and the snapshot
                                        empty of ca; done by install too
    estate.py freeze-v1                 copy the 1.x packages of build/ to estate/v1-debs
    estate.py install                   install repo, dash, build, mgr and client from scratch
                                        with the packages of estate/v1-debs, set up the 1.x
                                        baseline and save the snapshots clean and v1
    estate.py install client [--no-baseline]
                                        install only these VMs, and save clean
    estate.py reset [--no-boot]         roll every VM back to v1, ca to empty, and boot all but
                                        ca; with --destroy-newer past newer snapshots
    estate.py save|rollback|destroy <snapshot> [vm...]
                                        snapshots of the zvols; rollback takes --destroy-newer
                                        and --boot
    estate.py list [vm...]              the snapshots
    estate.py start|stop [vm...]        boot (and wait for ssh) or shut down
    estate.py status                    the state and the snapshots of each VM
    estate.py deploy <vm> <package dir|.deb>... [--no-build] [--no-deps] [--update]
                                        as deploy-test.py, to a VM of the estate
    estate.py ssh <vm> [--sudo] [command]
                                        ssh to a VM, as ssh-test; --user for another user
"""

import argparse
import glob
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import testestate as te
import testvm


def load(script):
    """A tool of the test vm with a dash in its name, as a module."""
    spec = importlib.util.spec_from_file_location(script.replace("-", "_").removesuffix(".py"),
                                                  os.path.join(te.HERE, script))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


deploy_test = load("deploy-test.py")
install_test = load("install-test.py")
update_installer = load("update-installer-vm.py")

SUITE_FOLDERS = {"both": ["trixie", "unstable"], "trixie": ["trixie"], "unstable": ["unstable"]}
REPO_URL = f"http://repo.{te.DOMAIN}/"
DASH_URL = f"http://dash.{te.DOMAIN}/"


def pick(names):
    """The VMs of the names, all when there are none."""
    if not names:
        return list(te.VMS.values())
    unknown = [n for n in names if n not in te.VMS]
    if unknown:
        sys.exit(f"Error: no VM {', '.join(unknown)}; the VMs are {', '.join(te.VMS)}.")
    return [te.VMS[n] for n in names]


def parallel(vms, work):
    """Runs work(vm) for each VM in a thread of its own and waits for all; exits when one
    failed."""
    failed = []

    def run(vm):
        try:
            work(vm)
        except SystemExit as e:
            if e.code not in (None, 0):
                print(f"{vm.name}: {e.code}", file=sys.stderr, flush=True)
                failed.append(vm.name)
        except Exception as e:  # noqa: BLE001 - every error of a thread is reported
            print(f"{vm.name}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            failed.append(vm.name)

    threads = [threading.Thread(target=run, args=(vm,)) for vm in vms]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    if failed:
        sys.exit(f"Error: failed for {', '.join(failed)}.")


def on(vm, command, sudo=False, stdin=b"", timeout=None, what=None):
    """Runs a command on the VM; exits with the end of its output when it fails, which is in
    log/ when what names the step. Returns the output as text."""
    result = vm.target.run(command, sudo=sudo, stdin=stdin, timeout=timeout)
    output = (result.stdout + result.stderr).decode(errors="replace")
    if what is not None:
        path = testvm.save_log(f"estate-{vm.name}-{what}", output)
    if result.returncode != 0:
        where = f", see {path}" if what is not None else ""
        sys.exit(f"Error: on {vm.name}, {what or command} failed{where}:\n{testvm.tail(output)}")
    return result.stdout.decode(errors="replace")


def apt_install(vm, *packages):
    print(f"{vm.name}: installing {', '.join(packages)}.", flush=True)
    on(vm, "sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y -q "
       + shlex.join(packages), sudo=True, what=f"apt-{packages[0]}")


# ----------------------------------------------------------------------------------------------
# The 1.x packages


def v1_debs():
    """The packages of estate/v1-debs as (suites, path)."""
    found = []
    for folder, suites in SUITE_FOLDERS.items():
        for path in sorted(glob.glob(os.path.join(te.V1_DEBS, folder, "*.deb"))):
            found.append((suites, path))
    if not found:
        sys.exit(f"Error: {te.V1_DEBS} has no packages; run estate.py freeze-v1 while build/ "
                 f"holds the packages of 1.x.")
    return found


def v1_deb(name):
    """The path of a package of estate/v1-debs, for the suite of the answers."""
    suite = te.answers()["suite"]
    for suites, path in v1_debs():
        if suite in suites and os.path.basename(path).startswith(f"{name}_"):
            return path
    sys.exit(f"Error: {te.V1_DEBS} has no package {name} for {suite}.")


def freeze_v1():
    """Copies the packages of build/ to estate/v1-debs, when those of hd-base are of 1.x."""
    build = os.path.join(testvm.ROOT, "build")
    bases = glob.glob(os.path.join(build, "*", "hd-base_*.deb"))
    if not bases or any(not os.path.basename(p).startswith("hd-base_1.") for p in bases):
        sys.exit("Error: build/ does not hold hd-base of 1.x: "
                 + ", ".join(os.path.basename(p) for p in bases))
    shutil.rmtree(te.V1_DEBS, ignore_errors=True)
    for folder in SUITE_FOLDERS:
        shutil.copytree(os.path.join(build, folder), os.path.join(te.V1_DEBS, folder))
    print(f"Copied {len(v1_debs())} packages to {te.V1_DEBS}: "
          + ", ".join(os.path.basename(p) for p in bases))


# ----------------------------------------------------------------------------------------------
# Setup


def check_owner_setup():
    """Exits with the commands of the owner when the origin of the installer clones is missing."""
    if not te.exists(te.INSTALLER_ORIGIN):
        sys.exit(f"Error: there is no snapshot {te.INSTALLER_ORIGIN}. The owner runs once:\n"
                 f"{te.OWNER_SETUP}")


def setup():
    """The network, the zvols and the domains, and the snapshot empty of ca."""
    te.ensure_network()
    os.makedirs(te.VAULT, mode=0o700, exist_ok=True)
    for vm in te.VMS.values():
        if not te.exists(vm.zvol):
            te.zfs("create", "-s", "-V", f"{vm.disk_gb}G", vm.zvol)
            te.wait_for_device(vm.zvol)
            print(f"Created {vm.zvol}, {vm.disk_gb} GB, sparse.", flush=True)
        if not te.defined(vm):
            te.define(vm)
            print(f"Defined {vm.domain}.", flush=True)
        if not vm.installed and te.EMPTY not in te.snapshots(vm):
            te.zfs("snapshot", f"{vm.zvol}@{te.EMPTY}")
            print(f"Saved {vm.name}@{te.EMPTY}.", flush=True)


# ----------------------------------------------------------------------------------------------
# Installation


def text_runner(vm):
    """The runner of install-test.install for the installer system of the VM: text in, text
    out."""
    def run(command, stdin=None):
        result = vm.target.run(command, stdin=(stdin or "").encode(), timeout=60)
        return subprocess.CompletedProcess(result.args, result.returncode,
                                           result.stdout.decode(errors="replace"),
                                           result.stderr.decode(errors="replace"))
    return run


def update_installer_system(vm, repo, installer):
    """Replaces the local repository of the installer system of the VM with the one in the folder
    repo and installs hd-installer from it, as update-installer-vm.py does."""
    unpack = (f"sudo rm -rf {update_installer.REPO_DIR} && "
              f"sudo mkdir -p {update_installer.REPO_DIR} && "
              f"sudo tar -C {update_installer.REPO_DIR} --no-same-owner -xf -")
    ssh = shlex.join(["ssh", *vm.target.options, vm.target.host, unpack])
    copy = f"tar -C {shlex.quote(repo)} -cf - . | {ssh}"
    result = subprocess.run(["bash", "-o", "pipefail", "-c", copy], capture_output=True,
                            text=True)
    if result.returncode != 0:
        sys.exit(f"Error: copying the repository to {vm.name} failed: "
                 f"{testvm.tail(result.stdout + result.stderr)}")
    deb, suite = installer
    on(vm, "sudo DEBIAN_FRONTEND=noninteractive apt-get install -qq -y --reinstall "
       + shlex.quote(f"{update_installer.REPO_DIR}/pool/{suite}/{deb}"), what="hd-installer")


def install_vm(vm, repo, installer, key):
    """Installs the VM from scratch from a clone of the installer disk, puts the key on it and
    leaves it running."""
    te.shut_down([vm])
    old = te.snapshots(vm)
    for name in reversed(old):
        te.zfs("destroy", f"{vm.zvol}@{name}")
    if old:
        print(f"{vm.name}: destroyed the snapshots {', '.join(old)}.", flush=True)
    if te.exists(vm.installer_zvol):
        te.zfs("destroy", vm.installer_zvol)
    te.zfs("clone", te.INSTALLER_ORIGIN, vm.installer_zvol)
    te.wait_for_device(vm.installer_zvol)
    te.define(vm, installer=True)
    te.start(vm)
    print(f"{vm.name}: boots the installer system.", flush=True)
    te.wait_ssh(vm, key_only=True)
    update_installer_system(vm, repo, installer)
    install_test.install(on=text_runner(vm), answers=json.dumps(te.answers(vm), indent=4),
                         name=vm.name)
    te.shut_down([vm])
    te.define(vm)
    te.zfs("destroy", vm.installer_zvol)
    te.start(vm)
    print(f"{vm.name}: boots HyprDebian.", flush=True)
    te.wait_ssh(vm)
    install_test.put_key(key, vm.target)


def save(vms, name):
    """Shuts the VMs down and snapshots each as name, after destroying an older one of that
    name."""
    te.shut_down(vms)
    for vm in vms:
        if name in te.snapshots(vm):
            te.zfs("destroy", f"{vm.zvol}@{name}")
        te.zfs("snapshot", f"{vm.zvol}@{name}")
    print(f"Saved {name} of {', '.join(vm.name for vm in vms)}.", flush=True)


def boot(vms):
    """Boots the VMs together and waits until each answers ssh with the key."""
    for vm in vms:
        te.start(vm)
    parallel(vms, lambda vm: te.wait_ssh(vm, key_only=True))


def install(vms, baseline_too, key):
    check_owner_setup()
    setup()
    vms = [vm for vm in vms if vm.installed]
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as repo:
        installer = update_installer.build_repo(repo, v1_debs())
        parallel(vms, lambda vm: install_vm(vm, repo, installer, key))
    save(vms, "clean")
    print(f"Installed {', '.join(vm.name for vm in vms)} in "
          f"{(time.monotonic() - start) / 60:.1f} minutes.", flush=True)
    if baseline_too:
        boot(vms)
        baseline(key)
        save(te.installed_vms(), te.BASELINE)
        print(f"The 1.x baseline is ready after {(time.monotonic() - start) / 60:.1f} minutes.")


# ----------------------------------------------------------------------------------------------
# The 1.x baseline


def put_file(vm, data, path, owner="root:root", mode="0644", append=False):
    """Writes data to path on the VM as root: copied to /tmp as the user first, as stdin does not
    reach a program run with sudo."""
    tmp = f"/tmp/estate-{os.path.basename(path)}"
    on(vm, f"cat > {tmp}", stdin=data.encode())
    verb = "cat {tmp} >> {path}" if append else "cat {tmp} > {path}"
    script = (f"install -d -o {owner.split(':')[0]} -g {owner.split(':')[1]} -m 0700 "
              f"{shlex.quote(os.path.dirname(path))} && {verb.format(tmp=tmp, path=path)} && "
              f"chown {owner} {path} && chmod {mode} {path} && rm {tmp}")
    on(vm, f"sudo sh -c {shlex.quote(script)}", sudo=True)


def upload_v1(repo_vm):
    """Uploads every package of estate/v1-debs to the repository on repo, as update-repo.py does:
    to the inbox of each suite as the user repo, then hd-repo-update."""
    per_suite = {}
    for suites, path in v1_debs():
        for suite in suites:
            per_suite.setdefault(suite, []).append(path)
    uploader = te.target(repo_vm.fqdn, user="repo")
    for suite, paths in per_suite.items():
        uploader.scp(paths, f"inbox/{suite}/")
    result = uploader.run("hd-repo-update " + " ".join(per_suite))
    output = (result.stdout + result.stderr).decode(errors="replace")
    path = testvm.save_log("estate-repo-update", output)
    if result.returncode != 0:
        sys.exit(f"Error: hd-repo-update failed, see {path}:\n{testvm.tail(output)}")
    print(f"repo: the 1.x repository has {sum(len(p) for p in per_suite.values())} uploads in "
          f"{', '.join(per_suite)}.", flush=True)


def baseline(key):
    """Sets up the 1.x estate on the running VMs: repo with its own repository key and every VM
    linked to it, the dashboard on dash and the agents reporting to it, mgr with hd-desktop and
    hd-manager, build with hd-buildserver uploading to repo. key is the public key of the host that
    uploads as the user repo."""
    vms = te.installed_vms()
    repo, dash, build, mgr = (te.VMS[n] for n in ("repo", "dash", "build", "mgr"))
    suite = te.answers()["suite"]

    # The user of every VM gets a key of its own, for hd-link-repo and ssh to repo.
    pubs = []
    for vm in vms:
        pubs.append(on(vm, "if [ ! -f ~/.ssh/id_ed25519 ]; then "
                           "ssh-keygen -q -t ed25519 -N '' -f ~/.ssh/id_ed25519; fi; "
                           "cat ~/.ssh/id_ed25519.pub"))

    deploy_test.deploy(repo.target, [v1_deb("hd-repo")], suite, build=False, deps=False)
    on(repo, "sudo ufw allow 80/tcp", sudo=True)
    on(repo, "cat >> ~/.ssh/authorized_keys", stdin="".join(pubs).encode())
    with open(key) as f:
        put_file(repo, f.read(), "/var/lib/hd-repo/.ssh/authorized_keys", "repo:repo", "0600",
                 append=True)
    upload_v1(repo)

    for vm in vms:
        on(vm, f"ssh-keyscan -t ed25519 repo.{te.DOMAIN} >> ~/.ssh/known_hosts 2>/dev/null")
        on(vm, f"sudo hd-link-repo {REPO_URL} --suite {suite}", sudo=True, what="link-repo")
        print(f"{vm.name}: linked to {REPO_URL}.", flush=True)

    apt_install(dash, "hd-dashboard")
    on(dash, "sudo hd-harden --ufw", sudo=True, what="harden-ufw")

    on(build, "sudo hd-config-update hd-buildserver "
       + shlex.quote(json.dumps({"repo": f"repo.{te.DOMAIN}"})), sudo=True)
    apt_install(build, "hd-buildserver")
    key = on(build, "sudo cat /var/lib/hd-buildserver/.ssh/id_ed25519.pub", sudo=True)
    put_file(repo, key, "/var/lib/hd-repo/.ssh/authorized_keys", "repo:repo", "0600",
             append=True)

    on(mgr, "hd-config-update hd-manager " + shlex.quote(json.dumps({"url": DASH_URL})))
    apt_install(mgr, "hd-desktop", "hd-manager")

    for vm in vms:
        on(vm, "sudo hd-config-update hd-agent " + shlex.quote(json.dumps({"url": DASH_URL})),
           sudo=True)
        apt_install(vm, "hd-agent")
        on(vm, "sudo systemctl start hd-agent.service", sudo=True, what="agent")

    check_baseline()


def check_baseline():
    """The checks of the baseline: ssh and apt-get update from mgr to repo, and the systems on the
    dashboard."""
    mgr, dash = te.VMS["mgr"], te.VMS["dash"]
    on(mgr, f"ssh -o BatchMode=yes repo.{te.DOMAIN} true", what="mgr-ssh-repo")
    print(f"mgr: ssh repo.{te.DOMAIN} works.", flush=True)
    on(mgr, "sudo apt-get update -q", sudo=True, what="mgr-apt-update")
    print("mgr: apt-get update works.", flush=True)
    hosts = on(dash, "sudo hd-dashboard hosts", sudo=True)
    print(f"dash: the dashboard knows:\n{hosts}", end="", flush=True)
    missing = [vm.name for vm in te.installed_vms() if vm.name not in hosts.split()]
    if missing:
        sys.exit(f"Error: the dashboard does not know {', '.join(missing)}.")


# ----------------------------------------------------------------------------------------------
# Snapshots


def rollback(vms, name, destroy_newer, names=None):
    """Shuts the VMs down and rolls each back to its snapshot: name, or names[vm.name]."""
    plan = []
    for vm in vms:
        snap = (names or {}).get(vm.name, name)
        have = te.snapshots(vm)
        if snap not in have:
            sys.exit(f"Error: {vm.name} has no snapshot {snap}.")
        newer = have[have.index(snap) + 1:]
        if newer and not destroy_newer:
            sys.exit(f"Error: the snapshots {', '.join(newer)} of {vm.name} are newer than "
                     f"{snap}; a rollback destroys them, so give --destroy-newer.")
        plan.append((vm, snap, newer))
    te.shut_down(vms)
    for vm, snap, newer in plan:
        te.zfs("rollback", *(["-r"] if newer else []), f"{vm.zvol}@{snap}")
        gone = f", destroyed {', '.join(newer)}" if newer else ""
        print(f"{vm.name}: rolled back to {snap}{gone}.", flush=True)


def status():
    for vm in te.VMS.values():
        snaps = ", ".join(te.snapshots(vm)) or "-"
        print(f"{vm.name:7} {vm.domain:20} {te.state(vm):10} {vm.ip:12} snapshots: {snaps}")


# ----------------------------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(description="The test estate of HyprDebian 2.0.")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("setup", help="the network, the zvols and the domains")
    sub.add_parser("freeze-v1", help="copy the 1.x packages of build/ to estate/v1-debs")
    p = sub.add_parser("install", help="install VMs from scratch")
    p.add_argument("vms", nargs="*")
    p.add_argument("--no-baseline", action="store_true",
                   help="without the 1.x baseline and v1, which need all VMs")
    p.add_argument("--key", default=os.path.expanduser("~/.ssh/id_rsa.pub"),
                   help="the public key to put on the VMs (~/.ssh/id_rsa.pub)")
    p = sub.add_parser("reset", help="every VM back to v1, ca to empty")
    p.add_argument("--no-boot", action="store_true", help="do not boot the VMs afterwards")
    p.add_argument("--destroy-newer", action="store_true",
                   help="destroy the snapshots newer than v1 and empty")
    for action in ("save", "rollback", "destroy"):
        p = sub.add_parser(action, help=f"{action} a snapshot")
        p.add_argument("name")
        p.add_argument("vms", nargs="*")
        if action == "rollback":
            p.add_argument("--destroy-newer", action="store_true")
            p.add_argument("--boot", action="store_true", help="boot the VMs afterwards")
    p = sub.add_parser("list", help="the snapshots")
    p.add_argument("vms", nargs="*")
    for action in ("start", "stop"):
        p = sub.add_parser(action, help=f"{action} VMs")
        p.add_argument("vms", nargs="*")
    sub.add_parser("status", help="the state and the snapshots of each VM")
    p = sub.add_parser("deploy", help="build packages and install them on a VM")
    p.add_argument("vm")
    p.add_argument("packages", nargs="+")
    p.add_argument("--no-build", action="store_true")
    p.add_argument("--no-deps", action="store_true")
    p.add_argument("--update", action="store_true")
    p = sub.add_parser("ssh", help="ssh to a VM")
    p.add_argument("--sudo", action="store_true",
                   help="give the command a function sudo that knows the password")
    p.add_argument("--user", help="log in as this user")
    p.add_argument("vm")
    p.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()

    names = getattr(args, "vms", None)
    if args.action in ("save", "rollback", "destroy") and not testvm.NAME_PATTERN.match(args.name):
        parser.error("give a snapshot name of lower case letters, digits, - and _")

    if args.action == "setup":
        check_owner_setup()
        setup()
    elif args.action == "freeze-v1":
        freeze_v1()
    elif args.action == "install":
        install(pick(names), not args.no_baseline and not names, args.key)
    elif args.action == "reset":
        rollback(list(te.VMS.values()), None, args.destroy_newer,
                 {vm.name: te.BASELINE if vm.installed else te.EMPTY for vm in te.VMS.values()})
        if not args.no_boot:
            boot(te.installed_vms())
    elif args.action == "save":
        save(pick(names), args.name)
    elif args.action == "rollback":
        vms = pick(names)
        if not names:
            vms = [vm for vm in vms if args.name in te.snapshots(vm)]
            if not vms:
                sys.exit(f"Error: no VM has a snapshot {args.name}.")
        rollback(vms, args.name, args.destroy_newer)
        if args.boot:
            boot(vms)
    elif args.action == "destroy":
        for vm in pick(names):
            if args.name in te.snapshots(vm):
                te.zfs("destroy", f"{vm.zvol}@{args.name}")
                print(f"{vm.name}: destroyed {args.name}.")
    elif args.action == "list":
        for vm in pick(names):
            print(f"{vm.name}: {', '.join(te.snapshots(vm)) or '-'}")
    elif args.action == "start":
        boot(pick(names) if names else te.installed_vms())
    elif args.action == "stop":
        te.shut_down(pick(names))
    elif args.action == "status":
        status()
    elif args.action == "deploy":
        vm = pick([args.vm])[0]
        deploy_test.deploy(vm.target, args.packages, te.answers(vm)["suite"],
                           build=not args.no_build, deps=not args.no_deps, update=args.update)
    elif args.action == "ssh":
        vm = pick([args.vm])[0]
        t = te.target(vm.fqdn, user=args.user)
        command = " ".join(args.command)
        if not args.sudo:
            ssh = ["ssh", *t.options, t.host] + ([command] if command else [])
            os.execvpe("ssh", ssh, t.env())
        if not command:
            parser.error("--sudo needs a command")
        stdin = b"" if sys.stdin.isatty() else sys.stdin.buffer.read()
        return t.run(command, sudo=True, stdin=stdin, capture=False).returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
