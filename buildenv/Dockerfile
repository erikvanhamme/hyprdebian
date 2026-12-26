# The build images of HyprDebian, one per suite: hd-build:trixie and hd-build:unstable, built with
# --build-arg SUITE=trixie or unstable from debian:<suite>. buildenv.mk next to this file builds
# them and runs the builds in containers of them; see docs/adr/0002-one-build-image-per-suite.md.
# Every build dependency of HyprDebian is here, those of the containers of make iso and
# hd-buildserver too: add one of a new or changed package here, in the layer of the suite it is
# built on, and not on the computer that runs make. What the binaries compiled here need to run on
# that computer, for make test and the tryouts, is listed in docs/HyprDebian/Build requirements.md.
#
# The first layer is shared: the build tools of the kernel, and the deb-src entries that apt
# source needs, also in contrib for zfs-linux and in the stanzas of the security updates. It also
# moves the Debian sources of the image to https://deb.debian.org/debian and
# https://security.debian.org/debian-security, checked against the public CAs of ca-certificates,
# and fails when a URI is left on http. debian:<suite> has no ca-certificates, so that one package
# comes first from the image's own http sources, whose packages apt checks against the archive key;
# every apt-get update after it, in this layer and those of the suites, uses https only. After it
# comes only the layer of the suite itself, so a change to the packages of one suite does not
# install the kernel tools again, nor touch the image of the other suite. The release of the
# kernels has the shared layer in its sha256, without comments, so a change to it builds new
# kernels, and a change to the layer of a suite does not.
#
# make iso builds the live ISO in a --privileged container of hd-build:trixie, with livecd/build.sh
# as the command.
#
# hd-buildserver builds this without arguments, so of trixie, as its build environment: it runs
# make iso in a container of it, with the checkout at the same path as on the host and the docker
# socket of the host, and the builds start their own containers with the docker of the host.

ARG SUITE=trixie

FROM debian:${SUITE} AS shared

LABEL org.hyprdebian.image=hd-build

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ca-certificates \
    && sed -i -e 's/^Types: deb$/Types: deb deb-src/' -e 's/^Components: main$/Components: main contrib/' \
        -e 's|^URIs: http://deb\.debian\.org/debian/\?$|URIs: https://deb.debian.org/debian|' \
        -e 's|^URIs: http://deb\.debian\.org/debian-security/\?$|URIs: https://security.debian.org/debian-security|' \
        /etc/apt/sources.list.d/debian.sources \
    && if grep -q '^URIs:.*http://' /etc/apt/sources.list.d/debian.sources; then \
        echo "/etc/apt/sources.list.d/debian.sources has a URI that is not https" >&2; exit 1; fi \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        build-essential bc bison flex libssl-dev libelf-dev libdw-dev kmod cpio rsync python3 perl \
        dpkg-dev debhelper fakeroot xz-utils zstd ccache autoconf automake libtool gawk \
        rustc rust-src bindgen pahole ca-certificates \
    && rm -rf /var/lib/apt/lists/*

FROM shared AS trixie

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        clang lld gnu-efi wget unzip tar util-linux docker-cli docker-buildx \
    && rm -rf /var/lib/apt/lists/*

# The programs of hd-base, which are compiled for both suites: hd-mdview links to md4c, and
# hd-recovery-check to libcrypt, whose -dev package the libc6-dev of unstable no longer brings.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        libmd4c-dev libcrypt-dev \
    && rm -rf /var/lib/apt/lists/*

# The live ISO of livecd/build.sh: live-build and what it runs, the boot loaders of the ISO, and
# apt-utils for apt-ftparchive, which indexes the local repository of the hd-* packages.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        live-build debootstrap apt-utils dosfstools mtools squashfs-tools xorriso \
        grub-efi-amd64-bin grub-pc-bin isolinux syslinux syslinux-efi syslinux-utils \
    && rm -rf /var/lib/apt/lists/*

FROM shared AS unstable

# rustup of Debian conflicts with the rustc that the kernel is built with, so the toolchain comes
# from the installer of rustup, in /opt/rust and not in the PATH: the Rust builds source
# $CARGO_HOME/env and run rustup update stable, so they use the latest stable toolchain. They mount
# the docker volume hd-rust on /opt/rust, RUST_VOLUME of buildenv.mk, as rustup cannot replace a
# toolchain in this layer.
# wiremix needs libpipewire-0.3-dev, and libclang-dev for the bindings that bindgen makes of it.
ENV RUSTUP_HOME=/opt/rust/rustup CARGO_HOME=/opt/rust/cargo

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        git curl pkg-config libpipewire-0.3-dev libclang-dev \
    && rm -rf /var/lib/apt/lists/* \
    && curl --proto =https --tlsv1.2 -sSf https://sh.rustup.rs \
        | sh -s -- -y --no-modify-path --profile minimal --default-toolchain stable

# The -dev packages of the programs of hd-desktop, hd-menu and hd-message, and of the screensavers
# of hd-screensavers, in a layer after rustup, so a change to them does not install rustup again.
# libdav1d-dev is for pkg-config only: librsvg-2.0.pc requires dav1d, but librsvg2-dev does not
# depend on libdav1d-dev. glslang-tools compiles the shaders of the screensavers, and rsvg-convert
# of librsvg2-bin renders the logo of hd-logo to its mask.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        libwayland-dev wayland-protocols libxkbcommon-dev libcairo2-dev librsvg2-dev libdav1d-dev \
        libvulkan-dev glslang-tools librsvg2-bin \
    && rm -rf /var/lib/apt/lists/*

# The build dependencies of the forks of audacious and audacious-plugins of hd-audacious: meson,
# and the -dev packages of the core and of its plugins for the terminal interface, FLAC, MP3 and
# WAV; PipeWire is in the layer of rustup already. libnotcurses-core-dev does not exist in trixie.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        meson ninja-build gettext libglib2.0-dev zlib1g-dev libnotcurses-core-dev libflac-dev \
        libmpg123-dev libsndfile1-dev \
    && rm -rf /var/lib/apt/lists/*

# The programs of hd-base, which are compiled for both suites: hd-mdview links to md4c, and
# hd-recovery-check to libcrypt, whose -dev package the libc6-dev of unstable no longer brings.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        libmd4c-dev libcrypt-dev \
    && rm -rf /var/lib/apt/lists/*

FROM ${SUITE}
