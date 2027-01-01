#!/usr/bin/env bash
# Builds a HyprDebian kernel of one suite in a container of the build image of that suite,
# hd-build:<suite> of buildenv/Dockerfile in the root of the repository, whose shared layer has its
# build dependencies; kernel.mk runs it with docker, for hd-kernel, hd-kernel-vm, hd-kernel-server
# and hd-kernel-desktop. MODE says what it does:
#
#   sources  print the versions of the source packages linux and zfs-linux that a build would use,
#            as "<suite> linux <version> zfs-linux <version>": the most recent ones in the suite,
#            or the linux of the fallback below; everything else it says goes to stderr
#   full     build the kernel with the config of Debian, and the ZFS module against it
#   test     the same, quicker: only the modules in /lsmod and no debug info
#
# A build gets the source packages and the config of Debian for amd64, linux-config-<series> of the
# same source, and builds the kernel with the patches of Debian and those of HyprDebian, see below,
# then the ZFS module against that kernel tree as DKMS would, and makes three packages in /out:
#
#   linux-image-<release>_<version>_amd64.deb     the kernel and its modules, zfs.ko and spl.ko
#                                                 of ZFS among them, in extra/zfs, without the
#                                                 module index; its postinst writes it, see INDEX.
#                                                 It provides zfs-modules, as zfs-modules of
#                                                 Debian does
#   <PACKAGE>_<version>_amd64.deb                 depends on it, see deb/<PACKAGE>/control
#   linux-headers-<release>_<version>_amd64.deb   the headers of the kernel, for DKMS, which
#                                                 nothing depends on
#
# PACKAGE is one of hd-kernel, hd-kernel-vm, hd-kernel-server and hd-kernel-desktop. The release is <x.y.z>+debNN-<TAG>-<id>-<key>-amd64, such as
# 6.12.122+deb13-hdvm-6adb5f-7a6e-amd64 (ADR 0014): debNN as in the release of the kernel of
# Debian, with its .N when it has one, such as deb13.1; TAG hd for hd-kernel, hdvm for
# hd-kernel-vm, hdserver for hd-kernel-server and hddesktop for hd-kernel-desktop, with test after
# it in the mode test; <id>, the input id, six hex digits of a sha256 of everything the packages
# are made of: the versions of linux, zfs-linux and PACKAGE, this script, the patches of HyprDebian
# that the sources get, the shared layer of the Dockerfile of the build image, in /Dockerfile, the
# templates of the parts of the maintainer scripts of linux-image and of the postinst of PACKAGE, the control file, the man page and the keep list of PACKAGE, and in the mode
# test the modules in /lsmod; and <key> the first four hex digits, lower case, of the key
# identifier of the module signing key of the build, as modinfo shows it in sig_key: the serial
# of its certificate. Every build signs the modules with a key of its own, so every build gets a
# release of its own, also two builds of the same sources: it installs next to the kernel that
# runs, whose modules stay signed with the key it trusts. The version of PACKAGE ends in +b<UTC time of the build>,
# YYYYMMDDHHMM, so of two builds of the same sources apt installs the newer.
#
# A build only builds when it has to. Once it knows the versions, those of the fallback below
# too, and so the input id: when /out already has the packages of a build of that id, it stops
# there. /out/build-id says which: the input id, the release and the three packages, written
# only at the end of a build that went through. A make clean removes them, and with them the
# reason to skip. Otherwise, when /cache has a build of the id, it copies its packages from
# there. Only then does it build, and first removes the packages of other builds from /out.
#
# A suite whose linux is newer than its zfs-linux supports, the Linux-Maximum of the META of ZFS
# with the patches of Debian, builds the newest linux that Debian uploaded to the suite and that
# zfs-linux supports instead, as ZFS would not build against the newest: of the uploads of linux
# that snapshot.debian.org lists, the newest of the form <x.y.z>-<n> (no ~bpo, +debNNuN, ~exp or
# ports) whose series is not newer than the Linux-Maximum. It takes the time that the .dsc of that
# version and its linux-config-<series> of amd64 were first seen in the archive debian there, and
# adds the suite of the snapshot archive of that time to apt, in
# /etc/apt/sources.list.d/snapshot.sources of the container, with Check-Valid-Until: no and the
# Signed-By of the suite, so apt checks what comes from there with the Debian archive keys as it
# does the suite. The API of snapshot.debian.org only gives the version and the time; the sources
# and the config come through apt. When that version is not in the suite at that time, the next
# older one is tried, up to FALLBACK_TRIES. The fallback is built as the newest would be, with the
# zfs-linux of the suite, and it ends by itself once the suite has a linux that zfs-linux
# supports. When no version is found, or snapshot.debian.org cannot be reached, the suite is not
# built: the build says so and stops without an error, and /out keeps what it has, so the other
# suite, the other packages and their uploads still go through and systems keep the last kernel
# with ZFS. The mode sources then prints the newest version.
#
# The Linux-Maximum comes from zfs-linux unpacked in /work/src, so the mode sources unpacks it
# too, under the lock of the suite, as a build does.
#
# The patches of HyprDebian go on top of those of Debian, for every kernel of the suite, as they
# share the sources: patches/<source>/*.patch in /src, for the source package <source>, linux or
# zfs-linux, in the order of their names, with patch -p1 and no fuzz, so a patch whose context
# changed stops the build. A patch has a header in the form of DEP-3 above its diff, up to the first
# line that starts with ---, and in it the fields:
#   Minimum-Version  the oldest upstream version of the source package that the patch is for
#   Maximum-Version  the newest
# both optional, compared with dpkg --compare-versions to as many parts of the upstream version as
# the field has, so Maximum-Version: 7.3 takes in 7.3.10. A source of another version does not get
# the patch, nor does its release have it in the sha256: a suite without patches keeps its release.
# The sources are unpacked anew when the patches that they get change, and the kernel trees start
# anew with them, as a source that lost a patch has the old times of the source package.
#
# ZFS is not copied into the kernel tree: with copy-builtin, the configure of ZFS takes it to be
# built into the kernel and skips its checks for the symbols that only GPL modules may use, so a
# zfs.ko built that way does not link. Built apart, configure checks them and zfs.ko uses its own
# code where it may not use the kernel's.
#
# ZFS stays a module of its own, in the kernel package, and is not built into the kernel
# (CONFIG_ZFS=y): the CDDL of ZFS in the image of the kernel would be the clearest form of its
# licence conflict with the GPL.
#
# The config is that of Debian, with these changes:
#   - with KEEP, the keep list of PACKAGE, only the modules it keeps (make localmodconfig)
#   - the kernel trusts no keys of Debian, and every module, zfs.ko too, is signed with a key that
#     the build makes in certs/signing_key.pem and certs/signing_key.x509 before it sets the
#     release, and removes once zfs.ko is signed
#   - the kernel release ends in the suffix above, set as CONFIG_LOCALVERSION once the key is made
#   - FAT, VFAT and the code page 437 and ASCII tables, the defaults of the mount of the ESP, are
#     built in (ESP_OPTIONS), so the ESP mounts without a module of the root, also with a kernel
#     whose modules a rollback of the root removed. They are built in before make localmodconfig,
#     which would turn them off and lose the default code page and character set of Debian, 437
#     and ascii. The build stops when one of them is not =y in the final config, or the defaults
#     are not those two.
# and in the mode test also only the modules in /lsmod (make localmodconfig) and no debug info, so
# no BTF. The mode full checks that every option Debian has on is on in the config before those
# changes, as olddefconfig silently turns off what the tools in the container cannot build, such
# as Rust, and with KEEP that the kernel has every module that the keep list names.
#
# The keep list KEEP, a file of /package, has a line per directory of the kernel tree, which ends
# in /, whose modules all stay, as do those of the directories below it; a ! in front of such a
# line leaves out that directory. Any other line names a module, as lsmod prints it, that stays,
# or names separated by |, the names of one module in different kernels, such as
# cirrus_qemu|cirrus: the kernel has to have one of them.
# Comments start with #. The modules of a directory are those its Makefiles build.
#
# The container gets:
#   /src    the directory of this script, read-only: the parts that go into the postinst and the
#           postrm of linux-image in deb/linux-image, and the postinst of PACKAGE in deb/meta, the
#           same for every kernel
#   /package
#           the package directory of PACKAGE, read-only: its control file in deb/<PACKAGE>,
#           its man page in man/<PACKAGE>.7 and its keep list; that of hd-kernel is /src
#   /work   the work of the suite, shared by the kernels of every package, kept for the next build:
#             src/linux, src/zfs-linux
#                     the sources of linux and zfs-linux, as apt source unpacks them, with the
#                     patches of Debian and those of HyprDebian; src/<name>.version holds their
#                     version, and with patches of HyprDebian a sum of those. The kernels build
#                     out of tree from src/linux, which stays as it was unpacked and patched, and
#                     ZFS builds in src/zfs-linux for one kernel after another
#             TREE/linux
#                     the kernel tree of this build, of make O=, with what src/linux.version
#                     says in TREE/linux.version; it starts anew with another version of linux or
#                     other patches, and when
#                     TREE/linux.building is there: a build makes that before it changes the tree
#                     and removes it once its packages are made, so it is left behind by a build
#                     that stopped halfway, which may have cut off a file of the tree
#             TREE    also the config of Debian, the packages of make bindeb-pkg and the stages
#                     of the other packages
#             lock    keeps a second build of the suite from starting before the first is done
#   /ccache the ccache of the compiler, of every package and suite, of at most CCACHE_SIZE. It
#           hashes neither the directory of the build nor the paths below /work, so a new
#           version of linux, whose sources and trees have the same paths, compiles from it what
#           it did not change
#   /out    the packages and their build-id, kept for the next build, which skips the build
#           when they are of its input id
#   /cache  only with HD_KERNEL_CACHE in the Makefile: the packages of the last build of each
#           package and suite, with its build-id, in <PACKAGE>/<suite>/<id>; a build of an input
#           id that is there copies its packages instead, with the release and the build time of
#           the build it copies
#   /lsmod  only in the mode test: the modules, as lsmod prints them
#
# HD_VERSION is the version of PACKAGE, SUITE the suite, JOBS the number of jobs, TREE the
# directory of this build in /work: PACKAGE, or PACKAGE-test in the mode test. make bindeb-pkg
# writes its own debian/ into the kernel tree of the build, not into src/linux. What the build
# writes in /work, /out and /cache ends up owned by HOST_UID:HOST_GID, the user who runs make.
set -euo pipefail

MAINTAINER_NAME="Erik Van Hamme"
MAINTAINER_EMAIL="erik.vanhamme@gmail.com"

# Hands what the build writes to the user who runs make; not all of /work, which also has the
# trees of the other packages, and only the files that are not that user's yet, as the ccache
# has many.
chown_back() {
  local path
  for path in /work/src "/work/${TREE}" /work/lock /ccache /out /cache; do
    if [[ -e "${path}" ]]; then
      find "${path}" \( ! -user "${HOST_UID}" -o ! -group "${HOST_GID}" \) \
        -exec chown -h "${HOST_UID}:${HOST_GID}" {} +
    fi
  done
}
trap chown_back EXIT

# Prints the most recent version of the source package $1 in the suite.
latest_source() {
  local latest="" version
  for version in $(apt-cache showsrc --only-source "$1" | sed -n 's/^Version: //p'); do
    if [[ -z "${latest}" ]] || dpkg --compare-versions "${version}" gt "${latest}"; then
      latest="${version}"
    fi
  done
  if [[ -z "${latest}" ]]; then
    echo "No source package $1 in ${SUITE}" >&2
    return 1
  fi
  echo "${latest}"
}

# Prints the lines of the keep list, without comments and blanks.
keep_lines() {
  sed -e 's/#.*//' -e 's/[[:space:]]//g' -e '/^$/d' "/package/${KEEP}"
}

# Prints the lines of the keep list that name modules, one per line: a module, or the names of
# one module separated by |.
keep_names() {
  keep_lines | sed -e '/\/$/d'
}

# Prints the modules that the keep list keeps, one per line, for make localmodconfig: those it
# names, and those that the Makefiles in its directories build with obj-$(CONFIG_...), with _ for
# -, as lsmod prints them. Run it in the kernel tree.
keep_modules() {
  local line dirs=() prune=()
  while read -r line; do
    case "${line}" in
      "!"*/) prune+=(-path "${line:1:-1}" -prune -o) ;;
      */) dirs+=("${line%/}") ;;
    esac
  done < <(keep_lines)
  keep_names | tr '|' '\n'
  if (( ${#dirs[@]} > 0 )); then
    find "${dirs[@]}" "${prune[@]}" \( -name Makefile -o -name Kbuild \) -print \
      | xargs -r awk '
          /\\$/ { sub(/\\$/, ""); text = text $0 " "; next }
          {
            text = text $0
            if (text ~ /^[[:space:]]*obj-\$\(CONFIG_[A-Za-z0-9_]+\)[[:space:]]*[+:]?=/) {
              sub(/^[^=]*=/, "", text)
              n = split(text, words)
              for (i = 1; i <= n; i++) {
                if (words[i] ~ /^[A-Za-z0-9_-]+\.o$/) {
                  sub(/\.o$/, "", words[i])
                  gsub(/-/, "_", words[i])
                  print words[i]
                }
              }
            }
            text = ""
          }'
  fi
}

# In the mode sources only the versions go to stdout, on fd 3, as make sources prints them; what
# the build says, and what apt prints, goes to stderr.
if [[ "${MODE}" == "sources" ]]; then
  exec 3>&1 1>&2
fi

# The build environment has the deb-src entries that apt source needs, but not the newest lists.
apt-get update -qq

KERNEL_VERSION="$(latest_source linux)"
ZFS_VERSION="$(latest_source zfs-linux)"

# One build of the suite at a time, as they share the sources: a build of another package waits
# here until this one is done.
exec 9> /work/lock
if ! flock -n 9; then
  echo "--> Waiting for the build of another package of ${SUITE}..."
  flock 9
fi

mkdir -p /work/src

# What the layouts before /ccache and the directories per package left in /work.
for old in ccache config zfs-deb meta-deb keep.lsmod; do
  if [[ -e "/work/${old}" ]]; then
    rm -rf "/work/${old:?}"
  fi
done

cd /work/src

# Everything else in src is of no use any more: the trees of the layout before src/linux, and
# what a get_source that stopped halfway left.
for old in *; do
  case "${old}" in
    linux | linux.version | zfs-linux | zfs-linux.version) ;;
    *)
      if [[ -e "${old}" ]]; then
        rm -rf "${old}"
      fi
      ;;
  esac
done

# Prints the field $2 of the header of the patch $1, the lines above the first that starts with ---;
# nothing when it has none.
patch_field() {
  sed -n -e '/^---/q' -e "s/^$2:[[:space:]]*//p" "$1" | sed -e 's/[[:space:]]*$//' -e 1q
}

# Prints as many parts of the version $1 as the version $2 has: 7.3 for 7.3.10 and 7.3.
version_prefix() {
  local dots
  dots="$(tr -cd . <<< "$2" | wc -c)"
  cut -d. -f"1-$((dots + 1))" <<< "$1"
}

# True when the patch $1 is for the upstream version $2, by its Minimum-Version and
# Maximum-Version, see the top.
patch_applies() {
  local minimum maximum
  minimum="$(patch_field "$1" Minimum-Version)"
  maximum="$(patch_field "$1" Maximum-Version)"
  if [[ -n "${minimum}" ]] \
    && dpkg --compare-versions "$(version_prefix "$2" "${minimum}")" lt "${minimum}"; then
    return 1
  fi
  if [[ -n "${maximum}" ]] \
    && dpkg --compare-versions "$(version_prefix "$2" "${maximum}")" gt "${maximum}"; then
    return 1
  fi
  return 0
}

# Prints the patches of HyprDebian that the source package $1 of the version $2 gets, see the top, a
# line each, by their path in /src, in the order they go on.
source_patches() {
  local patch
  if [[ ! -d "/src/patches/$1" ]]; then
    return 0
  fi
  while read -r patch; do
    if patch_applies "/src/${patch}" "${2%-*}"; then
      echo "${patch}"
    fi
  done < <(cd /src && find "patches/$1" -maxdepth 1 -type f -name '*.patch' | LC_ALL=C sort)
}

# Unpacks the source package $1 of the version $2 into /work/src/$1, with the patches of HyprDebian
# for it, unless it is there already: apt source unpacks it into $1-<upstream version>, with the
# patches of Debian, and $1.version says what /work/src/$1 has: the version, and when it has patches
# of HyprDebian also a sum of them. The source packages go once they are unpacked.
get_source() {
  local name="$1" version="$2" stamp patch patches=()
  mapfile -t patches < <(source_patches "${name}" "${version}")
  stamp="${version}"
  if (( ${#patches[@]} > 0 )); then
    stamp="${version} patches $(cd /src && sha256sum "${patches[@]}" | sha256sum | cut -c1-12)"
  fi
  if [[ -d "${name}" && -f "${name}.version" && "$(< "${name}.version")" == "${stamp}" ]]; then
    return 0
  fi
  echo "--> Getting ${name} ${version}..."
  rm -rf "${name}" "${name}.version"
  apt-get source --only-source "${name}=${version}"
  mv "${name}-${version%-*}" "${name}"
  rm -f "${name}_"*
  for patch in "${patches[@]}"; do
    echo "--> Patching ${name} with ${patch}..."
    if ! patch -d "${name}" -p1 --forward --batch --fuzz=0 --no-backup-if-mismatch \
      -i "/src/${patch}"; then
      echo "${patch} does not apply to ${name} ${version}" >&2
      exit 1
    fi
  done
  echo "${stamp}" > "${name}.version"
}
get_source zfs-linux "${ZFS_VERSION}"

# The newest series of linux that this zfs-linux builds against, with the patches of Debian.
ZFS_MAXIMUM="$(sed -n 's/^Linux-Maximum:[[:space:]]*//p' zfs-linux/META)"

# The fallback, see the top: snapshot.debian.org, how many of the newest versions of linux that
# zfs-linux supports are tried, and the sources list of the snapshot archive.
SNAPSHOT=https://snapshot.debian.org
FALLBACK_TRIES=5
SNAPSHOT_LIST=/etc/apt/sources.list.d/snapshot.sources

# Asks the API of snapshot.debian.org:
#   snapshot_query versions
#             the versions of the source package linux that it has, one per line
#   snapshot_query first-seen <version> <series>
#             the later of the times that the .dsc of linux <version> and the
#             linux-config-<series> of amd64 of that version were first seen in the archive
#             debian, as YYYYMMDDTHHMMSSZ; nothing when either is not there
# Fails when snapshot.debian.org cannot be reached or does not answer as expected.
snapshot_query() {
  QUERY="$1" VERSION="${2:-}" SERIES="${3:-}" SNAPSHOT="${SNAPSHOT}" python3 -I - <<'EOF'
import json
import os
import sys
import urllib.error
import urllib.request


def get(path):
    """The JSON that snapshot.debian.org answers for path, None when it has nothing there."""
    try:
        with urllib.request.urlopen(os.environ["SNAPSHOT"] + path, timeout=120) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def first_seen(answer, name):
    """When the file name was first seen in the archive debian, None when it was not."""
    if answer is None:
        return None
    for files in answer["fileinfo"].values():
        for file in files:
            if file["archive_name"] == "debian" and file["name"] == name:
                return file["first_seen"]
    return None


try:
    if os.environ["QUERY"] == "versions":
        answer = get("/mr/package/linux/")
        if answer is None:
            raise ValueError("no versions of linux")
        for entry in answer["result"]:
            print(entry["version"])
    else:
        version, series = os.environ["VERSION"], os.environ["SERIES"]
        times = [
            first_seen(get(f"/mr/package/linux/{version}/srcfiles?fileinfo=1"),
                       f"linux_{version}.dsc"),
            first_seen(get(f"/mr/binary/linux-config-{series}/{version}/binfiles?fileinfo=1"),
                       f"linux-config-{series}_{version}_amd64.deb"),
        ]
        if None not in times:
            print(max(times))
except (OSError, ValueError, KeyError, TypeError) as e:
    print(f"snapshot.debian.org: {e}", file=sys.stderr)
    sys.exit(1)
EOF
}

# Finds the newest linux of the suite that zfs-linux supports, see the top, and leaves the
# snapshot archive that has it in the sources of apt: sets FALLBACK to its version and
# FALLBACK_TIME to the time of that archive. Leaves FALLBACK empty, and the sources of apt as they
# were, when there is none or snapshot.debian.org cannot be reached, and says why.
find_fallback() {
  local versions version series signed_by tries=0
  FALLBACK=""
  FALLBACK_TIME=""
  if ! versions="$(snapshot_query versions)"; then
    echo "--> snapshot.debian.org cannot be reached."
    return 0
  fi
  signed_by="$(sed -n 's/^Signed-By:[[:space:]]*//p' /etc/apt/sources.list.d/debian.sources \
    | sed -n 1p)"
  # Only uploads of Debian to its own suites: no ~bpo, ~exp, ~rc, +debNNuN or ports.
  for version in $(grep -E '^[0-9]+\.[0-9]+(\.[0-9]+)?-[0-9]+$' <<< "${versions}" | sort -rV); do
    series="$(cut -d. -f1-2 <<< "${version%-*}")"
    if dpkg --compare-versions "${series}" gt "${ZFS_MAXIMUM}"; then
      continue
    fi
    if (( tries == FALLBACK_TRIES )); then
      break
    fi
    tries=$((tries + 1))
    if ! FALLBACK_TIME="$(snapshot_query first-seen "${version}" "${series}")"; then
      echo "--> snapshot.debian.org cannot be reached."
      rm -f "${SNAPSHOT_LIST}"
      return 0
    fi
    if [[ -z "${FALLBACK_TIME}" ]]; then
      echo "--> snapshot.debian.org has no linux ${version} with linux-config-${series} of amd64."
      continue
    fi
    cat > "${SNAPSHOT_LIST}" <<EOF
Types: deb deb-src
URIs: ${SNAPSHOT}/archive/debian/${FALLBACK_TIME}
Suites: ${SUITE}
Components: main
Architectures: amd64
Check-Valid-Until: no
Signed-By: ${signed_by}
EOF
    if ! apt-get update -qq; then
      echo "--> The snapshot archive of ${FALLBACK_TIME} cannot be read."
      rm -f "${SNAPSHOT_LIST}"
      return 0
    fi
    # grep reads all of the output, so apt-cache does not end on a closed pipe, as with grep -q.
    if apt-cache showsrc --only-source linux | grep -xF "Version: ${version}" > /dev/null \
      && apt-cache show "linux-config-${series}=${version}" > /dev/null 2>&1; then
      FALLBACK="${version}"
      return 0
    fi
    echo "--> linux ${version} is not in ${SUITE} in the snapshot archive of ${FALLBACK_TIME}."
  done
  echo "--> None of the ${FALLBACK_TRIES} newest versions of linux that zfs-linux ${ZFS_VERSION}" \
    "supports is one of ${SUITE} on snapshot.debian.org."
  FALLBACK_TIME=""
  rm -f "${SNAPSHOT_LIST}"
}

SERIES="$(cut -d. -f1-2 <<< "${KERNEL_VERSION%-*}")"
if [[ -n "${ZFS_MAXIMUM}" ]]; then
  if dpkg --compare-versions "${SERIES}" gt "${ZFS_MAXIMUM}"; then
    echo "--> zfs-linux ${ZFS_VERSION} supports linux up to ${ZFS_MAXIMUM}," \
      "not ${KERNEL_VERSION} of ${SUITE}."
    find_fallback
    if [[ -z "${FALLBACK}" ]]; then
      if [[ "${MODE}" == "sources" ]]; then
        echo "${SUITE} linux ${KERNEL_VERSION} zfs-linux ${ZFS_VERSION}" >&3
      else
        echo "    ${PACKAGE} of ${SUITE} is not built, the last build stays."
      fi
      exit 0
    fi
    echo "--> Building linux ${FALLBACK} instead of ${KERNEL_VERSION}: the newest of ${SUITE} that"
    echo "    zfs-linux ${ZFS_VERSION} supports, from the snapshot archive of ${FALLBACK_TIME}."
    KERNEL_VERSION="${FALLBACK}"
  fi
fi

if [[ "${MODE}" == "sources" ]]; then
  echo "${SUITE} linux ${KERNEL_VERSION} zfs-linux ${ZFS_VERSION}" >&3
  exit 0
fi

UPSTREAM="${KERNEL_VERSION%-*}"
SERIES="$(cut -d. -f1-2 <<< "${UPSTREAM}")"
ZFS_UPSTREAM="${ZFS_VERSION%-*}"
# The debNN of the release of the kernel of Debian, with its .N when it has one, from the name of
# its package in the record of that version. No such name is no output of the grep, not a failure
# of the pipe, so that the message below tells what is wrong.
DEBIAN_RELEASE="$(apt-cache showsrc --only-source linux \
  | awk -v version="${KERNEL_VERSION}" 'BEGIN { RS = "" } index($0, "\nVersion: " version "\n")' \
  | { grep -oE "linux-image-${UPSTREAM//./\\.}\+deb[0-9]+(\.[0-9]+)?-amd64" || true; } | sed -n 1p)"
if [[ -z "${DEBIAN_RELEASE}" ]]; then
  echo "No linux-image-${UPSTREAM}+debNN-amd64 in linux ${KERNEL_VERSION}" >&2
  exit 1
fi
DEBNN="$(grep -oE '\+deb[0-9]+(\.[0-9]+)?' <<< "${DEBIAN_RELEASE}")"
# The sums of the files the packages are made of, by their path in /src and /package, and of the
# shared layer of the Dockerfile without its comments and empty lines: everything before the
# layers of the suites, which have the packages of the other builds, so that a change to those
# does not make a new kernel.
inputs="$(cd /src && find build-kernel.sh deb/linux-image deb/meta -type f | LC_ALL=C sort | xargs sha256sum)"
# The patches of HyprDebian that the sources of this build get.
mapfile -t patches < <(source_patches linux "${KERNEL_VERSION}"
  source_patches zfs-linux "${ZFS_VERSION}")
if (( ${#patches[@]} > 0 )); then
  inputs="${inputs}"$'\n'"$(cd /src && sha256sum "${patches[@]}")"
fi
inputs="${inputs}"$'\n'"$(sed -e '/^FROM shared /,$d' -e '/^#/d' -e '/^$/d' /Dockerfile | sha256sum \
  | sed 's|-$|Dockerfile|')"
package_files=("deb/${PACKAGE}" "man/${PACKAGE}.7")
if [[ -n "${KEEP}" ]]; then
  package_files+=("${KEEP}")
fi
inputs="${inputs}"$'\n'"$(cd /package && find "${package_files[@]}" -type f | LC_ALL=C sort | xargs sha256sum)"
if [[ "${MODE}" == "test" ]]; then
  inputs="${inputs}"$'\n'"$(sha256sum /lsmod)"
fi
ID="$(printf '%s %s %s\n%s\n' "${KERNEL_VERSION}" "${ZFS_VERSION}" "${HD_VERSION}" "${inputs}" \
  | sha256sum | cut -c1-6)"
if [[ "${MODE}" == "test" ]]; then
  TAG="${TAG}test"
fi
KERNEL_DEB_VERSION="${KERNEL_VERSION}+hd${HD_VERSION}"
# The sources, and the directory of this build with its kernel tree. Their paths do not change
# with the versions.
KERNEL_DIR=/work/src/linux
ZFS_DIR=/work/src/zfs-linux
BUILD_DIR="/work/${TREE}"
OBJ_DIR="${BUILD_DIR}/linux"
CACHE="/cache/${PACKAGE}/${SUITE}"
# What a directory of packages has besides them: the input id, the release and the packages of
# the build, see the top.
BUILD_ID=build-id

echo "--> ${PACKAGE} of ${SUITE}: linux ${KERNEL_VERSION}, zfs-linux ${ZFS_VERSION}, input id ${ID}"

# Prints the release of the build of the input id in the directory $1, from its build-id; fails
# when there is none, or when one of its packages is missing.
built_release() {
  local key value release="" found=""
  if [[ ! -f "$1/${BUILD_ID}" ]]; then
    return 1
  fi
  while read -r key value; do
    case "${key}" in
      id) found="${value}" ;;
      release) release="${value}" ;;
      package)
        if [[ ! -f "$1/${value}" ]]; then
          return 1
        fi
        ;;
    esac
  done < "$1/${BUILD_ID}"
  if [[ "${found}" != "${ID}" || -z "${release}" ]]; then
    return 1
  fi
  echo "${release}"
}

if release="$(built_release /out)"; then
  echo "--> The packages of ${ID} are built already, release ${release}."
  exit 0
fi

if [[ -d /cache ]] && release="$(built_release "${CACHE}/${ID}")"; then
  echo "--> Copying the packages of ${ID}, release ${release}, from the cache..."
  rm -f /out/*.deb "/out/${BUILD_ID}"
  for package in $(sed -n 's/^package //p' "${CACHE}/${ID}/${BUILD_ID}"); do
    install -m 0644 "${CACHE}/${ID}/${package}" /out/
  done
  # The build-id last, as at the end of a build.
  install -m 0644 "${CACHE}/${ID}/${BUILD_ID}" /out/
  exit 0
fi

mkdir -p "${BUILD_DIR}"

rm -f /out/*.deb "/out/${BUILD_ID}"

get_source linux "${KERNEL_VERSION}"

# The kernel tree of this build starts anew with another version of linux, or other patches of
# HyprDebian, as src/linux.version has them: the files of a new source have the times of the source
# package, which can be older than the objects of the tree.
# It also does after a build that did not finish, as a file that build cut off would stop every
# build after it; the ccache makes up for most of the compiling.
if [[ -e "${OBJ_DIR}.building" ]]; then
  echo "--> The last build of ${TREE} did not finish, starting its kernel tree anew..."
  rm -rf "${OBJ_DIR}" "${OBJ_DIR}.version"
fi
touch "${OBJ_DIR}.building"
if [[ ! -f "${OBJ_DIR}.version" \
  || "$(< "${OBJ_DIR}.version")" != "$(< "${KERNEL_DIR}.version")" ]]; then
  rm -rf "${OBJ_DIR}"
  mkdir -p "${OBJ_DIR}"
  cp "${KERNEL_DIR}.version" "${OBJ_DIR}.version"
fi

# Runs make in the kernel tree of this build, with the source in src/linux.
kmake() {
  make -C "${KERNEL_DIR}" O="${OBJ_DIR}" "$@"
}

# The config of Debian for amd64 is in linux-config-<series>, built from the same source.
echo "--> Getting the config of Debian..."
rm -rf "${BUILD_DIR}/config"
mkdir -p "${BUILD_DIR}/config"
cd "${BUILD_DIR}/config"
apt-get download "linux-config-${SERIES}=${KERNEL_VERSION}"
dpkg-deb -x linux-config-*.deb root
xz -dc "root/usr/src/linux-config-${SERIES}/config.amd64_none_amd64.xz" > debian.config

echo "--> Setting up the config..."
cd "${OBJ_DIR}"
cp "${BUILD_DIR}/config/debian.config" .config
kmake olddefconfig

# The options of the support for the ESP, which are built in, and the settings of the final config
# that it needs: the default code page and character set of FAT have to be those built in.
ESP_OPTIONS=(FAT_FS VFAT_FS NLS_CODEPAGE_437 NLS_ASCII)
ESP_SETTINGS=(CONFIG_FAT_DEFAULT_CODEPAGE=437 'CONFIG_FAT_DEFAULT_IOCHARSET="ascii"')

# Prints the options that the config $1 has on, as y or m, sorted.
options_on() {
  grep -E '^CONFIG_[A-Z0-9_]+=[ym]$' "$1" | cut -d= -f1 | LC_ALL=C sort -u
}

if [[ "${MODE}" == "full" ]]; then
  missing="$(LC_ALL=C comm -23 <(options_on "${BUILD_DIR}/config/debian.config") <(options_on .config))"
  if [[ -n "${missing}" ]]; then
    echo "These options of the config of Debian are off in the config of the build:" >&2
    echo "${missing}" >&2
    exit 1
  fi
fi

for option in "${ESP_OPTIONS[@]}"; do
  "${KERNEL_DIR}/scripts/config" --file .config -e "${option}"
done
kmake olddefconfig

if [[ -n "${KEEP}" ]]; then
  (cd "${KERNEL_DIR}" && keep_modules) > "${BUILD_DIR}/keep.lsmod"
  kmake LSMOD="${BUILD_DIR}/keep.lsmod" localmodconfig < /dev/null
fi
if [[ "${MODE}" == "test" ]]; then
  # localmodconfig asks for the options that are new to the config; with no input it takes the
  # defaults, and says "Error in reading or end of file" for each.
  kmake LSMOD=/lsmod localmodconfig < /dev/null
  "${KERNEL_DIR}/scripts/config" --file .config \
    -d DEBUG_INFO_DWARF_TOOLCHAIN_DEFAULT -d DEBUG_INFO_DWARF4 -d DEBUG_INFO_DWARF5 \
    -e DEBUG_INFO_NONE -d DEBUG_INFO_BTF
fi
"${KERNEL_DIR}/scripts/config" --file .config \
  --set-str SYSTEM_TRUSTED_KEYS "" \
  --set-str SYSTEM_REVOCATION_KEYS "" \
  -e MODULE_SIG -e MODULE_SIG_ALL \
  --set-str MODULE_SIG_KEY "certs/signing_key.pem" \
  --set-str LOCALVERSION "" \
  -d LOCALVERSION_AUTO
kmake olddefconfig

missing=""
for option in "${ESP_OPTIONS[@]}"; do
  if ! grep -qxF "CONFIG_${option}=y" .config; then
    missing+="CONFIG_${option}=y"$'\n'
  fi
done
for setting in "${ESP_SETTINGS[@]}"; do
  if ! grep -qxF "${setting}" .config; then
    missing+="${setting}"$'\n'
  fi
done
if [[ -n "${missing}" ]]; then
  echo "The config of the build lacks these settings of the support for the ESP:" >&2
  printf '%s' "${missing}" >&2
  exit 1
fi

export CCACHE_DIR=/ccache CCACHE_MAXSIZE="${CCACHE_SIZE}" CCACHE_NOHASHDIR=true CCACHE_BASEDIR=/work
# The statistics at the end are those of this build.
ccache --zero-stats > /dev/null
export DEBFULLNAME="${MAINTAINER_NAME}" DEBEMAIL="${MAINTAINER_EMAIL}"
export KBUILD_BUILD_USER=hyprdebian KBUILD_BUILD_HOST="${PACKAGE}"

# A new key for every build, made before the release is set, as the release has its identifier:
# the key of an earlier build, or of a build that failed before it was removed, is removed now,
# and make of the directory certs makes certs/signing_key.pem and certs/signing_key.x509 as the
# build of the kernel would, by the rules of the kernel, so that build keeps them.
echo "--> Making the module signing key of this build..."
rm -f certs/signing_key.pem certs/signing_key.x509
kmake -j"${JOBS}" CC="ccache gcc" certs/
# The identifier of the key that modinfo shows in sig_key, by which the kernel finds the key of a
# signature: the serial of the certificate, as sign-file puts the issuer and serial in it.
KEY_ID="$(openssl x509 -inform DER -in certs/signing_key.x509 -noout -serial | sed 's/^serial=//')"
KEY="$(tr 'A-F' 'a-f' <<< "${KEY_ID:0:4}")"
if [[ ! "${KEY}" =~ ^[0-9a-f]{4}$ ]]; then
  echo "The serial of certs/signing_key.x509 is not hex: ${KEY_ID}" >&2
  exit 1
fi

LOCALVERSION_SUFFIX="${DEBNN}-${TAG}-${ID}-${KEY}-amd64"
RELEASE="${UPSTREAM}${LOCALVERSION_SUFFIX}"
# The time of the build, which the version of PACKAGE ends in, so the newest build of the same
# sources wins.
BUILD_TIME="$(date -u +%Y%m%d%H%M)"
# PACKAGE goes up with each of the three versions, so it pulls in every new build, and with the
# time of the build, so it pulls in the newest build of the same versions.
META_DEB_VERSION="${KERNEL_VERSION}+hd${HD_VERSION}+zfs${ZFS_VERSION//-/.}+b${BUILD_TIME}"
echo "--> Release ${RELEASE}, ${PACKAGE} ${META_DEB_VERSION}"
"${KERNEL_DIR}/scripts/config" --file .config --set-str LOCALVERSION "${LOCALVERSION_SUFFIX}"
kmake olddefconfig

echo "--> Building the kernel..."
# make bindeb-pkg puts the packages next to the kernel tree, in the directory of the build.
rm -f "${BUILD_DIR}"/*.deb "${BUILD_DIR}"/*.buildinfo "${BUILD_DIR}"/*.changes
# Not the package of the debug info, linux-image-<release>-dbg, which goes nowhere: it takes an
# objcopy of every module, one after the other, and a compression of gigabytes.
export DEB_BUILD_PROFILES="pkg.linux-upstream.nokerneldbg"
time kmake -j"${JOBS}" CC="ccache gcc" KDEB_PKGVERSION="${KERNEL_DEB_VERSION}" \
  KDEB_CHANGELOG_DIST="${SUITE}" bindeb-pkg
kernelrelease="$(kmake -s --no-print-directory kernelrelease)"
if [[ "${kernelrelease}" != "${RELEASE}" ]]; then
  echo "The kernel release is ${kernelrelease}, not ${RELEASE}" >&2
  exit 1
fi
image_deb="${BUILD_DIR}/linux-image-${RELEASE}_${KERNEL_DEB_VERSION}_amd64.deb"
headers_deb="${BUILD_DIR}/linux-headers-${RELEASE}_${KERNEL_DEB_VERSION}_amd64.deb"

# The modules of the kernel, from modules.order, and those built in, from modules.builtin, with _
# for - as lsmod prints them. In the mode test, localmodconfig turned off what /lsmod has not.
if [[ "${MODE}" == "full" && -n "${KEEP}" ]]; then
  built="$(sed -e 's|.*/||' -e 's/\.k\?o$//' -e 's/-/_/g' modules.order modules.builtin | sort -u)"
  missing="$(keep_names | while read -r names; do
      found=""
      for module in ${names//|/ }; do
        if grep -qxF "${module}" <<< "${built}"; then
          found="${module}"
        fi
      done
      if [[ -z "${found}" ]]; then
        echo "${names}"
      fi
    done)"
  if [[ -n "${missing}" ]]; then
    echo "These modules of the keep list are not in the kernel, as a module or built in:" >&2
    echo "${missing}" >&2
    exit 1
  fi
fi

# configure runs every build, as the kernel tree may have changed since the last one.
echo "--> Building the ZFS module..."
cd "${ZFS_DIR}"
if [[ ! -x configure ]]; then
  ./autogen.sh
fi
./configure --with-config=kernel --with-linux="${KERNEL_DIR}" --with-linux-obj="${OBJ_DIR}"
make -C module clean
time make -j"${JOBS}" -C module modules

# The modules of ZFS go where the other modules of the kernel package are, under extra/zfs as in
# zfs-modules of Debian. sed reads the whole list, so dpkg-deb does not end on a closed pipe, as it
# would with head.
moddir="$(dpkg-deb -c "${image_deb}" | grep -o "[a-z/.]*/modules/${RELEASE}/kernel/" | sed -n 1p)"
moddir="${moddir#.}"
moddir="${moddir%kernel/}"

# Fills in the @...@ of a template of deb/ into $2.
fill() {
  sed -e "s|@RELEASE@|${RELEASE}|g" \
    -e "s|@KERNEL_DEB_VERSION@|${KERNEL_DEB_VERSION}|g" \
    -e "s|@META_DEB_VERSION@|${META_DEB_VERSION}|g" \
    -e "s|@KERNEL_VERSION@|${KERNEL_VERSION}|g" \
    -e "s|@ZFS_VERSION@|${ZFS_VERSION}|g" \
    -e "s|@SUITE@|${SUITE}|g" \
    -e "s|@PACKAGE@|${PACKAGE}|g" \
    -e "s|@MODDIR@|${moddir}|g" \
    -e "s|@INDEX@|${INDEX[*]}|g" \
    -e "s|@INSTALLED_SIZE@|$(du -sk --apparent-size --exclude=DEBIAN "$3" | cut -f1)|g" \
    "$1" > "$2"
}

# The module index that depmod writes, in the directory of the modules of a kernel. make
# modules_install, and so make bindeb-pkg, writes it into the kernel package, with only the modules
# of the kernel tree. A reinstall of the kernel package would put that index back, without the
# modules that DKMS built for the kernel, and the hooks would build an initrd without them. So the
# package leaves out the index, as the kernels of Debian do, and its postinst writes it from the
# modules on the disk, before the hooks build the initrd, and its postrm removes it; modules.order,
# modules.builtin and modules.builtin.modinfo come from make modules_install and stay in the
# package.
INDEX=(modules.alias modules.alias.bin modules.builtin.alias.bin modules.builtin.bin modules.dep
  modules.dep.bin modules.devname modules.softdep modules.symbols modules.symbols.bin
  modules.weakdep)

# Inserts the template $1 of deb/linux-image into the maintainer script $2 of make bindeb-pkg, after
# its set -e.
insert_script() {
  local part
  if ! grep -qx 'set -e' "$2"; then
    echo "$2 of make bindeb-pkg has no line set -e" >&2
    exit 1
  fi
  part="$(mktemp)"
  fill "$1" "${part}" "${stage}"
  sed -i -e "/^set -e\$/r ${part}" "$2"
  rm -f "${part}"
}

echo "--> Signing the ZFS module..."
stage="${BUILD_DIR}/image-deb"
rm -rf "${stage}"
dpkg-deb -R "${image_deb}" "${stage}"
install -d "${stage}${moddir}extra/zfs"
find module -name '*.ko' -exec install -m 0644 {} "${stage}${moddir}extra/zfs/" \;
for module in "${stage}${moddir}"extra/zfs/*.ko; do
  strip --strip-debug "${module}"
  "${OBJ_DIR}/scripts/sign-file" sha256 "${OBJ_DIR}/certs/signing_key.pem" \
    "${OBJ_DIR}/certs/signing_key.x509" "${module}"
  # The release names the key that modinfo shows, the key the kernel trusts.
  sig_key="$(modinfo -F sig_key "${module}" | tr -d ':' | tr 'A-F' 'a-f')"
  if [[ "${sig_key:0:4}" != "${KEY}" ]]; then
    echo "${module##*/} is signed with the key ${sig_key}, not one that starts with ${KEY}" >&2
    exit 1
  fi
done
rm -f "${OBJ_DIR}/certs/signing_key.pem"
for module in zfs spl; do
  if [[ ! -f "${stage}${moddir}extra/zfs/${module}.ko" ]]; then
    echo "The build of ZFS made no ${module}.ko" >&2
    exit 1
  fi
done

echo "--> Adding the ZFS module to the kernel package, without the module index..."
# The copyright of ZFS goes below that of the kernel: a package has one copyright file.
doc="${stage}/usr/share/doc/linux-image-${RELEASE}"
if [[ ! -f "${doc}/copyright" ]]; then
  echo "The kernel package of make bindeb-pkg has no ${doc#"${stage}"}/copyright" >&2
  exit 1
fi
{
  echo
  echo "--- OpenZFS (zfs.ko, spl.ko), CDDL-1.0 ---"
  echo
  cat debian/copyright
} >> "${doc}/copyright"
for index in "${INDEX[@]}"; do
  rm -f "${stage}${moddir}${index}"
done
# The lines of md5sums are "<md5>  <path>", the path without its leading /: without the index, with
# the ZFS modules, and with the copyright file as it is now.
awk -v dir="${moddir#/}" -v index_files="${INDEX[*]}" -v copyright="${doc#"${stage}/"}/copyright" '
  BEGIN { n = split(index_files, names, " "); for (i = 1; i <= n; i++) drop[dir names[i]] = 1 }
  !($2 in drop) && $2 != copyright' "${stage}/DEBIAN/md5sums" > "${stage}/md5sums"
(cd "${stage}" && md5sum "${doc#"${stage}/"}/copyright" "${moddir#/}"extra/zfs/*.ko) \
  >> "${stage}/md5sums"
mv "${stage}/md5sums" "${stage}/DEBIAN/md5sums"
chmod 0644 "${stage}/DEBIAN/md5sums"
insert_script /src/deb/linux-image/postinst "${stage}/DEBIAN/postinst"
insert_script /src/deb/linux-image/postrm "${stage}/DEBIAN/postrm"
# It provides zfs-modules, as zfs-modules of Debian does, on the Provides line of make bindeb-pkg
# when it has one.
provides="zfs-modules (= ${ZFS_UPSTREAM})"
if grep -q '^Provides:' "${stage}/DEBIAN/control"; then
  sed -i -e "s|^Provides: .*|&, ${provides}|" "${stage}/DEBIAN/control"
else
  sed -i -e "/^Architecture:/a Provides: ${provides}" "${stage}/DEBIAN/control"
fi
sed -i -e "s|^Installed-Size: .*|Installed-Size: $(du -sk --apparent-size --exclude=DEBIAN "${stage}" | cut -f1)|" \
  "${stage}/DEBIAN/control"
dpkg-deb --root-owner-group -Zxz --build "${stage}" "${image_deb}"
rm -rf "${stage}"

echo "--> Packaging ${PACKAGE}..."
stage="${BUILD_DIR}/meta-deb"
rm -rf "${stage}"
install -d "${stage}/DEBIAN" "${stage}/usr/share/man/man7"
gzip -9n < "/package/man/${PACKAGE}.7" > "${stage}/usr/share/man/man7/${PACKAGE}.7.gz"
chmod 0644 "${stage}/usr/share/man/man7/${PACKAGE}.7.gz"
fill "/package/deb/${PACKAGE}/control" "${stage}/DEBIAN/control" "${stage}"
fill /src/deb/meta/postinst "${stage}/DEBIAN/postinst" "${stage}"
chmod 0755 "${stage}/DEBIAN/postinst"
meta_deb="${BUILD_DIR}/${PACKAGE}_${META_DEB_VERSION}_amd64.deb"
dpkg-deb --root-owner-group --build "${stage}" "${meta_deb}"

# The kernel tree is whole now.
rm -f "${OBJ_DIR}.building"

# The packages go to /out last, and their build-id after them, so a build that stops halfway
# leaves none that a later build takes for its own.
echo "--> Copying the packages to /out..."
install -m 0644 "${image_deb}" "${headers_deb}" "${meta_deb}" /out/
{
  echo "id ${ID}"
  echo "release ${RELEASE}"
  for deb in "${image_deb}" "${headers_deb}" "${meta_deb}"; do
    echo "package ${deb##*/}"
  done
} > "${BUILD_DIR}/${BUILD_ID}"
install -m 0644 "${BUILD_DIR}/${BUILD_ID}" /out/

# Into a directory of another name first, so the cache never has a build with only some of its
# packages. It keeps only the last build of the package and suite.
if [[ -d /cache ]]; then
  echo "--> Storing the packages of ${ID}, release ${RELEASE}, in the cache..."
  rm -rf "${CACHE}.new"
  install -d "${CACHE}.new/${ID}"
  install -m 0644 "${image_deb}" "${headers_deb}" "${meta_deb}" \
    "${BUILD_DIR}/${BUILD_ID}" "${CACHE}.new/${ID}/"
  rm -rf "${CACHE}"
  mv "${CACHE}.new" "${CACHE}"
fi
ccache -s
