"""The parts of the test estate that estate.py uses, see .claude/skills/hyprdebian-test-vm.

The test estate is six VMs on qemu:///system of beast, apart from the live estate and from the
test vm debian13: ca, repo, dash, build, mgr and client. Each has a libvirt domain and a zvol
with the prefix v2dot0-test- (domain v2dot0-test-repo, zvol rpool/vmdk/v2dot0-test-repo) and the
short host name, in the domain hdtest.internal of the libvirt network v2dot0-test-net. Its dnsmasq
gives every VM a fixed address and its name, answers the live domain of the host with nothing,
and forwards no plain names; the nwfilter v2dot0-test-no-lan drops what the VMs send to the LAN
of the host, so they reach the internet through NAT, but not the live repo or dash.

beast does not resolve hdtest.internal: the tools reach the VMs with ssh and the config
estate/ssh_config, which they write, so `ssh -F local-testvm/estate/ssh_config repo` works too.

A VM is installed with hd-installer from a clone of the installer disk of debian13, the snapshot
rpool/vmdk/installer@v2dot0-test, which is its second disk for the install only.
"""

import ipaddress
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass

import testvm

HERE = testvm.HERE
URI = testvm.URI
PREFIX = "v2dot0-test-"
NETWORK = "v2dot0-test-net"
BRIDGE = "v2dot0-test-br"
NWFILTER = "v2dot0-test-no-lan"
DOMAIN = "hdtest.internal"
SUBNET = "10.29.0"
GATEWAY = f"{SUBNET}.1"
POOL = "rpool/vmdk"
INSTALLER_ORIGIN = f"{POOL}/installer@v2dot0-test"
ANSWERS = os.path.join(HERE, "estate.json")
STATE = os.path.join(HERE, "estate")
SSH_CONFIG = os.path.join(STATE, "ssh_config")
V1_DEBS = os.path.join(STATE, "v1-debs")
VAULT = os.path.join(HERE, "vault")
ASKPASS = os.path.join(HERE, "askpass-estate")
# Core 0 of beast, host CPUs 0 and 8, stays free for the desktop of the owner.
HOST_CPUS = "1-7,9-15"
# The GPU of beast that renders the desktop of mgr, as for debian13.
RENDER_NODE = "/dev/dri/by-path/pci-0000:03:00.0-render"
SERIAL_SYSTEM = "vmdk-system"
SERIAL_INSTALLER = "vmdk-installer"
SHUTDOWN_SECONDS = 180
SSH_SECONDS = 300
# The snapshot of the 1.x baseline, and the one of ca before its install.
BASELINE = "v1"
EMPTY = "empty"

# What the owner runs once, so the tools can make the zvols and the clones of the installer disk,
# and destroy, snapshot and roll back only those they made.
OWNER_SETUP = f"""sudo zfs allow -u $USER create,clone,mount,volsize {POOL}
sudo zfs allow -c destroy,snapshot,rollback,mount {POOL}
sudo zfs snapshot {INSTALLER_ORIGIN}    # with debian13 shut off
# The create time permissions do not reach the snapshots of a zvol, which a rollback past newer
# ones destroys. Once estate.py setup has made the zvols:
for vm in ca repo dash build mgr client; do
    sudo zfs allow -d -u $USER destroy,mount {POOL}/{PREFIX}$vm
done"""


@dataclass(frozen=True)
class VM:
    name: str
    number: int
    vcpus: int = 2
    disk_gb: int = 20
    ram_gb: int = 4
    desktop: bool = False
    # The vCPUs pinned one to one to HOST_CPUS, as two threads per core.
    pinned: bool = False
    # ca is not installed by the tools, but from a 2.0 ISO.
    installed: bool = True

    @property
    def domain(self):
        return PREFIX + self.name

    @property
    def zvol(self):
        return f"{POOL}/{PREFIX}{self.name}"

    @property
    def installer_zvol(self):
        return f"{POOL}/{PREFIX}{self.name}-installer"

    @property
    def ip(self):
        return f"{SUBNET}.{self.number}"

    @property
    def mac(self):
        return f"52:54:00:29:00:{self.number:02x}"

    @property
    def fqdn(self):
        return f"{self.name}.{DOMAIN}"

    @property
    def target(self):
        return target(self.fqdn)


VMS = {vm.name: vm for vm in [
    VM("ca", 10, installed=False),
    VM("repo", 11, disk_gb=40),
    VM("dash", 12),
    VM("build", 13, vcpus=14, disk_gb=512, ram_gb=32, pinned=True),
    VM("mgr", 14, desktop=True),
    VM("client", 15),
]}


def installed_vms():
    return [vm for vm in VMS.values() if vm.installed]


def answers(vm=None):
    """The answers of estate.json: the common ones, with those of the VM over them."""
    with open(ANSWERS) as f:
        data = json.load(f)
    result = dict(data["answers"])
    if vm is not None:
        result.update(data.get("vms", {}).get(vm.name, {}))
    return result


def target(host, user=None):
    """The testvm.Target of a VM, by its name, with the user of estate.json or the given one."""
    write_ssh_config()
    if user is not None:
        host = f"{user}@{host}"
    return testvm.Target(host, ["-F", SSH_CONFIG], lambda: answers()["password"], ASKPASS)


def write_ssh_config():
    """Writes estate/ssh_config: the address of each VM by its short and its full name, and no
    check of the host keys, which every installation makes new."""
    lines = ["# Written by local-testvm/estate.py: the VMs of the test estate by name."]
    for vm in VMS.values():
        lines += [f"Host {vm.name} {vm.fqdn}", f"    HostName {vm.ip}"]
    lines += ["Host *", "    StrictHostKeyChecking no", "    UserKnownHostsFile /dev/null",
              "    LogLevel ERROR", "    ConnectTimeout 10", ""]
    os.makedirs(STATE, exist_ok=True)
    text = "\n".join(lines)
    try:
        with open(SSH_CONFIG) as f:
            if f.read() == text:
                return
    except FileNotFoundError:
        pass
    with open(SSH_CONFIG, "w") as f:
        f.write(text)


# ----------------------------------------------------------------------------------------------
# Commands of the host


def run(args, stdin=None):
    """Runs a command and returns the CompletedProcess, with the output as text."""
    return subprocess.run(args, input=stdin, capture_output=True, text=True)


def virsh(*args, stdin=None, check=True):
    """Runs virsh on qemu:///system and returns its output; exits with its error when it fails and
    check is true, and returns None then otherwise."""
    result = run(["virsh", "-c", URI, *args], stdin=stdin)
    if result.returncode != 0:
        if check:
            sys.exit(f"Error: virsh {' '.join(args)} failed: {result.stderr.strip()}")
        return None
    return result.stdout


def zfs(*args):
    """Runs zfs and returns its output; exits with the error of zfs when it fails, with the
    commands of the owner when it lacks a permission."""
    result = run(["zfs", *args])
    if result.returncode != 0:
        error = result.stderr.strip()
        if "permission denied" in error:
            error += f"\nThe owner gives the permissions once with:\n{OWNER_SETUP}"
        sys.exit(f"Error: zfs {' '.join(args)} failed: {error}")
    return result.stdout


def exists(dataset):
    return run(["zfs", "list", "-H", "-o", "name", dataset]).returncode == 0


def snapshots(vm):
    """The names of the snapshots of the zvol of the VM, the oldest first."""
    if not exists(vm.zvol):
        return []
    out = zfs("list", "-H", "-t", "snapshot", "-o", "name", "-s", "createtxg", vm.zvol)
    return [line.split("@", 1)[1] for line in out.splitlines()]


def wait_for_device(dataset, seconds=30):
    """Waits until udev made the device of the zvol."""
    path = f"/dev/zvol/{dataset}"
    for _ in range(seconds * 2):
        if os.path.exists(path):
            return
        time.sleep(0.5)
    sys.exit(f"Error: {path} did not appear in {seconds} seconds.")


# ----------------------------------------------------------------------------------------------
# The network


def lan_networks():
    """The IPv4 networks of the interface of the default route of the host: the LAN, which the
    VMs must not reach."""
    route = json.loads(run(["ip", "-j", "-4", "route", "show", "default"]).stdout or "[]")
    if not route:
        sys.exit("Error: the host has no IPv4 default route.")
    addrs = json.loads(run(["ip", "-j", "-4", "addr", "show", "dev", route[0]["dev"]]).stdout)
    networks = set()
    for link in addrs:
        for info in link.get("addr_info", []):
            networks.add(ipaddress.ip_interface(f"{info['local']}/{info['prefixlen']}").network)
    return sorted(networks)


def live_domains():
    """The search domains of the host, those of the live estate, which the network answers with
    nothing."""
    domains = []
    with open("/etc/resolv.conf") as f:
        for line in f:
            words = line.split()
            if words and words[0] in ("search", "domain"):
                domains += [d.rstrip(".") for d in words[1:] if d.rstrip(".") != DOMAIN]
    return domains


def with_uuid(xml, dump):
    """The XML with the UUID of the existing object after its first line, which libvirt needs to
    define an object of the same name again; dump is the virsh command that prints it."""
    out = virsh(*dump, check=False)
    match = re.search(r"<uuid>([^<]+)</uuid>", out or "")
    if match is None:
        return xml
    first, rest = xml.split("\n", 1)
    return f"{first}\n  <uuid>{match.group(1)}</uuid>\n{rest}"


def nwfilter_xml():
    rules = "".join(f"""
  <rule action='drop' direction='out' priority='500'>
    <ip dstipaddr='{net.network_address}' dstipmask='{net.prefixlen}'/>
  </rule>""" for net in lan_networks())
    return f"""<filter name='{NWFILTER}' chain='ipv4' priority='-700'>{rules}
</filter>
"""


def network_xml():
    # dnsmasq answers the live domains with nothing, as local=/<domain>/, and does not read the
    # /etc/hosts of the host. A <forwarder domain> without addr of libvirt still forwards.
    options = "".join(f"\n    <dnsmasq:option value='local=/{d}/'/>" for d in live_domains())
    hosts = "".join(f"""
    <host ip='{vm.ip}'>
      <hostname>{vm.fqdn}</hostname>
      <hostname>{vm.name}</hostname>
    </host>""" for vm in VMS.values())
    dhcp = "".join(f"\n      <host mac='{vm.mac}' name='{vm.name}' ip='{vm.ip}'/>"
                   for vm in VMS.values())
    return f"""<network xmlns:dnsmasq='http://libvirt.org/schemas/network/dnsmasq/1.0'>
  <name>{NETWORK}</name>
  <forward mode='nat'/>
  <bridge name='{BRIDGE}' stp='on' delay='0'/>
  <domain name='{DOMAIN}' localOnly='yes'/>
  <dns forwardPlainNames='no'>{hosts}
  </dns>
  <ip address='{GATEWAY}' netmask='255.255.255.0'>
    <dhcp>
      <range start='{SUBNET}.100' end='{SUBNET}.199'/>{dhcp}
    </dhcp>
  </ip>
  <dnsmasq:options>
    <dnsmasq:option value='no-hosts'/>{options}
  </dnsmasq:options>
</network>
"""


def ensure_network():
    """Defines the nwfilter and the network, which a running network takes at its next start, and
    starts the network when it does not run."""
    virsh("nwfilter-define", "/dev/stdin",
          stdin=with_uuid(nwfilter_xml(), ["nwfilter-dumpxml", NWFILTER]))
    virsh("net-define", "/dev/stdin",
          stdin=with_uuid(network_xml(), ["net-dumpxml", "--inactive", NETWORK]))
    if "Active:         yes" not in virsh("net-info", NETWORK):
        virsh("net-start", NETWORK)
        print(f"Started the network {NETWORK}.", flush=True)


# ----------------------------------------------------------------------------------------------
# The domains


def cpu_xml(vm):
    """The vCPUs and their pinning: every VM and its qemu threads on HOST_CPUS; the vCPUs of build
    one to one on them, the two of a guest core on the two threads of a host core."""
    if vm.pinned:
        pins = []
        for core in range(vm.vcpus // 2):
            pins.append(f"    <vcpupin vcpu='{2 * core}' cpuset='{core + 1}'/>")
            pins.append(f"    <vcpupin vcpu='{2 * core + 1}' cpuset='{core + 9}'/>")
        return f"""  <vcpu placement='static'>{vm.vcpus}</vcpu>
  <cputune>
{chr(10).join(pins)}
    <emulatorpin cpuset='{HOST_CPUS}'/>
  </cputune>
  <cpu mode='host-passthrough' check='none' migratable='on'>
    <topology sockets='1' dies='1' cores='{vm.vcpus // 2}' threads='2'/>
  </cpu>"""
    return f"""  <vcpu placement='static' cpuset='{HOST_CPUS}'>{vm.vcpus}</vcpu>
  <cputune>
    <emulatorpin cpuset='{HOST_CPUS}'/>
  </cputune>
  <cpu mode='host-passthrough' check='none' migratable='on'/>"""


def disk_xml(dataset, serial, order):
    return f"""    <disk type='block' device='disk'>
      <driver name='qemu' type='raw' cache='none' io='native' discard='unmap'/>
      <source dev='/dev/zvol/{dataset}'/>
      <target dev='{"vda" if serial == SERIAL_SYSTEM else "vdb"}' bus='virtio'/>
      <serial>{serial}</serial>
      <boot order='{order}'/>
    </disk>"""


def domain_xml(vm, installer=False, uuid=None):
    """The domain of the VM. With installer, the clone of the installer disk is its second disk and
    boots first. Each disk has a boot order of its own, see boot_order in testvm.py; ca also has an
    empty CD drive, which boots after its disk, for the ISO."""
    disks = [disk_xml(vm.zvol, SERIAL_SYSTEM, 2 if installer else 1)]
    if installer:
        disks.append(disk_xml(vm.installer_zvol, SERIAL_INSTALLER, 1))
    if not vm.installed:
        disks.append("""    <disk type='file' device='cdrom'>
      <driver name='qemu' type='raw'/>
      <target dev='sda' bus='sata'/>
      <readonly/>
      <boot order='2'/>
    </disk>""")
    if vm.desktop:
        display = f"""    <graphics type='spice' autoport='yes' listen='127.0.0.1'>
      <listen type='address' address='127.0.0.1'/>
      <image compression='off'/>
    </graphics>
    <graphics type='egl-headless'>
      <gl rendernode='{RENDER_NODE}'/>
    </graphics>
    <video>
      <model type='virtio' heads='1' primary='yes' device='virtio-vga-gl'>
        <acceleration accel3d='yes'/>
      </model>
    </video>"""
    else:
        display = """    <graphics type='spice' autoport='yes' listen='127.0.0.1'>
      <listen type='address' address='127.0.0.1'/>
    </graphics>
    <video>
      <model type='virtio' heads='1' primary='yes'/>
    </video>"""
    uuid_line = f"\n  <uuid>{uuid}</uuid>" if uuid else ""
    return f"""<domain type='kvm'>
  <name>{vm.domain}</name>{uuid_line}
  <description>The {vm.name} of the HyprDebian test estate, see local-testvm/testestate.py.</description>
  <memory unit='GiB'>{vm.ram_gb}</memory>
  <currentMemory unit='GiB'>{vm.ram_gb}</currentMemory>
{cpu_xml(vm)}
  <os firmware='efi'>
    <type arch='x86_64' machine='q35'>hvm</type>
    <firmware>
      <feature enabled='no' name='enrolled-keys'/>
      <feature enabled='no' name='secure-boot'/>
    </firmware>
  </os>
  <features>
    <acpi/>
    <apic/>
    <vmport state='off'/>
  </features>
  <clock offset='utc'>
    <timer name='rtc' tickpolicy='catchup'/>
    <timer name='pit' tickpolicy='delay'/>
    <timer name='hpet' present='no'/>
  </clock>
  <on_poweroff>destroy</on_poweroff>
  <on_reboot>restart</on_reboot>
  <on_crash>destroy</on_crash>
  <devices>
{chr(10).join(disks)}
    <controller type='usb' model='qemu-xhci' ports='15'/>
    <interface type='network'>
      <mac address='{vm.mac}'/>
      <source network='{NETWORK}'/>
      <model type='virtio'/>
      <filterref filter='{NWFILTER}'/>
      <address type='pci' domain='0x0000' bus='0x01' slot='0x00' function='0x0'/>
    </interface>
    <channel type='unix'>
      <target type='virtio' name='org.qemu.guest_agent.0'/>
    </channel>
    <input type='tablet' bus='usb'/>
{display}
    <memballoon model='virtio' autodeflate='on' freePageReporting='on'>
      <stats period='10'/>
    </memballoon>
    <rng model='virtio'>
      <backend model='random'>/dev/urandom</backend>
    </rng>
  </devices>
</domain>
"""


def defined(vm):
    return virsh("domuuid", vm.domain, check=False) is not None


def define(vm, installer=False):
    """Defines the domain of the VM, keeping its UUID, and so its NVRAM, when it exists."""
    uuid = virsh("domuuid", vm.domain, check=False)
    virsh("define", "/dev/stdin", stdin=domain_xml(vm, installer, uuid.strip() if uuid else None))


def state(vm):
    out = virsh("domstate", vm.domain, check=False)
    return "undefined" if out is None else out.strip()


def running(vm):
    return state(vm) not in ("shut off", "undefined")


def shut_down(vms):
    """Shuts the running VMs down together, and waits until all are off."""
    vms = [vm for vm in vms if running(vm)]
    for vm in vms:
        virsh("shutdown", vm.domain)
    start = time.monotonic()
    while any(running(vm) for vm in vms):
        if time.monotonic() - start > SHUTDOWN_SECONDS:
            names = ", ".join(vm.name for vm in vms if running(vm))
            sys.exit(f"Error: {names} did not shut down in {SHUTDOWN_SECONDS} seconds.")
        time.sleep(1)


def start(vm):
    ensure_network()
    if not running(vm):
        virsh("start", vm.domain)


def wait_ssh(vm, key_only=False, seconds=SSH_SECONDS):
    """Waits until the VM answers ssh; with key_only, until a login with the key works."""
    begin = time.monotonic()
    t = vm.target
    while True:
        if key_only:
            result = t.run("true", timeout=20, options=["-o", "BatchMode=yes"])
            if result.returncode == 0:
                break
        elif t.answers_ssh():
            break
        if time.monotonic() - begin > seconds:
            sys.exit(f"Error: {vm.name} does not answer ssh after {seconds} seconds.")
        time.sleep(3)
    print(f"{vm.name} answers ssh after {round(time.monotonic() - begin)} seconds.", flush=True)
