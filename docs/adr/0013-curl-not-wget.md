# curl is the one download tool, not wget

HyprDebian systems download over HTTP(S) with `curl` alone. hd-base depends on `curl`, and every command, script, Makefile and page that downloads a file uses it; none uses `wget`. The choice was made in 2.0, for the download of the live ISO from the repository over https (TLS-8 of [Security](../Requirements/Security.md)), the first download a HyprDebian system itself needs: until then hd-base had neither, and the docs used `wget`. The other packages and pages move to curl later.

## Considered Options

- **wget.** Rejected: it brings GnuTLS, a second TLS library next to the OpenSSL that hd-base uses already for `openssl` and Python, and its check against a CRL file depends on how it was built. Fewer packages (5 against 12 on a minimal system, without recommends) did not outweigh that.
- **Both.** Rejected: two tools with different options for the same job, and two sets of TLS settings to keep right.
- **No download tool, only `apt-helper download-file` of apt.** Rejected: it takes one URL per call, lies outside the PATH, and is no tool to check a server by hand.

## Consequences

- A download states the rules of the estate on the command line, as apt applies them to the repository: `--cacert /etc/hyprdebian/ca/estate-root.pem --crlfile /etc/hyprdebian/ca/crl.pem --tlsv1.3`.
- curl pulls in libcurl with its libraries (nghttp2/3, ngtcp2, ldap, sasl, brotli, psl, lmdb) on every system.
- The `wget` of the build Makefiles of hd-desktop and orcaslicer, and of their doc pages and the build requirements, is replaced by curl in a later change.
