#!/usr/bin/env bash
# Compiles the programs of hd-base in a container of the build image of a suite, hd-build:trixie
# or hd-build:unstable, which has g++, libmd4c-dev and, from build-essential, libcrypt-dev. The
# Makefile of hd-base runs it with docker, as the user who runs make, with the package directory
# at the same path as on the host and as the working directory. It compiles each with the
# hardening flags of Debian, strips it and writes to the directory given as its argument:
#
#   hd-mdview           the binary of mdview/src/
#   hd-recovery-check   the binary of recovery-check/src/, which checks the recovery password in
#                       the initrd; it links to libcrypt and libc alone, as it uses no part of
#                       libstdc++ that is not in its headers, so the initrd gets no libstdc++
#   depends             the Depends of the binaries, from dpkg-shlibdeps
set -euo pipefail

out=$1

# shellcheck disable=SC2207
cppflags=($(dpkg-buildflags --get CPPFLAGS))
# shellcheck disable=SC2207
cxxflags=($(dpkg-buildflags --get CXXFLAGS))
# shellcheck disable=SC2207
ldflags=($(dpkg-buildflags --get LDFLAGS))
warnings=(-std=c++23 -Wall -Wextra -Wno-missing-field-initializers)

echo "--> Compiling hd-mdview..."
g++ "${cppflags[@]}" "${cxxflags[@]}" "${warnings[@]}" "${ldflags[@]}" \
  -o "${out}/hd-mdview" mdview/src/*.cpp -lmd4c

echo "--> Compiling hd-recovery-check..."
g++ "${cppflags[@]}" "${cxxflags[@]}" "${warnings[@]}" -fno-exceptions -fno-rtti \
  "${ldflags[@]}" -Wl,--as-needed \
  -o "${out}/hd-recovery-check" recovery-check/src/*.cpp -lcrypt

for binary in hd-mdview hd-recovery-check; do
  strip --strip-unneeded --remove-section=.comment --remove-section=.note "${out}/${binary}"
done

# dpkg-shlibdeps finds the packages of the libraries the binaries link to, and wants a
# debian/control to run in.
echo "--> Finding the dependencies of the programs..."
shlibdeps=$(mktemp -d)
binaries=("$(realpath "${out}/hd-mdview")" "$(realpath "${out}/hd-recovery-check")")
mkdir -p "${shlibdeps}/debian"
printf 'Source: hd-base\n\nPackage: hd-base\nArchitecture: any\n' > "${shlibdeps}/debian/control"
(cd "${shlibdeps}" && dpkg-shlibdeps -O "${binaries[@]}") | sed -n 's/^shlibs:Depends=//p' > "${out}/depends"
rm -rf "${shlibdeps}"
