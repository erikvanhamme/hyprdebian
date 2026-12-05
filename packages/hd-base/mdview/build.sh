#!/usr/bin/env bash
# Compiles hd-mdview in a container of the build image of a suite,
# hd-build:trixie or hd-build:unstable, which has g++ and libmd4c-dev. The
# Makefile of hd-base runs it with docker, as the user who runs make, with
# the package directory at the same path as on the host and as the working
# directory. It compiles mdview/src/ with the hardening flags of Debian,
# strips the binary and writes to the directory given as its argument:
#
#   hd-mdview   the binary
#   depends     the Depends of the binary, from dpkg-shlibdeps
set -euo pipefail

out=$1

echo "--> Compiling hd-mdview..."
# shellcheck disable=SC2046
g++ $(dpkg-buildflags --get CPPFLAGS) $(dpkg-buildflags --get CXXFLAGS) \
  -std=c++23 -Wall -Wextra -Wno-missing-field-initializers \
  $(dpkg-buildflags --get LDFLAGS) \
  -o "${out}/hd-mdview" mdview/src/*.cpp -lmd4c
strip --strip-unneeded --remove-section=.comment --remove-section=.note "${out}/hd-mdview"

# dpkg-shlibdeps finds the packages of the libraries the binary links to, and wants a debian/control
# to run in.
echo "--> Finding the dependencies of hd-mdview..."
shlibdeps=$(mktemp -d)
binary=$(realpath "${out}/hd-mdview")
mkdir -p "${shlibdeps}/debian"
printf 'Source: hd-base\n\nPackage: hd-base\nArchitecture: any\n' > "${shlibdeps}/debian/control"
(cd "${shlibdeps}" && dpkg-shlibdeps -O "${binary}") | sed -n 's/^shlibs:Depends=//p' > "${out}/depends"
rm -rf "${shlibdeps}"
