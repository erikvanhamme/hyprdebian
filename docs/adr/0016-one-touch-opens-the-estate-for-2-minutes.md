# One touch opens the estate for 2 minutes

One touch of the owner's FIDO2 key gets a session certificate: the issuer signs a login certificate of 2 minutes for an Ed25519 key made in memory on the desktop, which a dedicated `ssh-agent` of the owner holds until it ends, and with which ssh opens new connections to every host of the estate. Before, a touch opened new connections to one host only, through the `ControlMaster` of that host (SSH-11), and a series of connections to several hosts cost a touch per host (ticket 11 of post-2.0-fixes). The owner accepts that, for 2 minutes after a touch, a helper running as the owner (threat d) reaches every host of the estate, not only one.

The proof of the touch is a signature of the FIDO2 key with `ssh-keygen -Y sign`, in the namespace `hd-session@<domain>`, over the session public key and a timestamp. It travels with the request through `hd-ssh-renew`, which proves the machine with its machine certificate but takes any member of `sudo` as caller; so the issuer takes the signature, not the caller, as the owner's consent. It checks that the signature is of a FIDO2 key it certified for the owner, with the user-presence flag set, a timestamp within 60 seconds of its clock, and a FIDO signature counter above the last one it logged for that key.

## Considered Options

- **Login keys with `no-touch-required`.** Rejected: no touch at all, so threat d loses its one guard.
- **One touch per host, as SSH-6 said.** Rejected by the owner: a series to several hosts costs a touch per host.
- **A longer `ControlPersist`, or `ProxyJump` through one master.** Not possible: every login with an `sk` key is a signature over the session of that login, and a FIDO2 key asks for a touch for every signature.
- **A window that slides while connections keep coming, as the timer of SSH-11 does per host.** Rejected: a helper that keeps connecting would stretch one touch forever, to every host. The window is fixed and never extended without a new touch.
- **A nonce from the issuer instead of a timestamp.** Rejected: two round trips through the socket of `hd-ssh-renew`. The timestamp bounds a replay to 60 seconds, the counter rules out even that one, and the session public key inside the signed message keeps a captured signature from certifying another key.
- **The session key in the owner's ssh-agent, or in a file under `/run/user`.** Rejected: the owner's agent also holds the signing key of `hd-manager` and the commit keys of the build server, and gpg-agent competes for `SSH_AUTH_SOCK`; a file can be copied off the desktop, a key in an agent can only be used on it.

## Consequences

- Certificates of the owner are no longer only files next to the key handle (SSH-7): the session certificate lives in the dedicated agent, for `*.<domain>` only.
- Every session certificate is in the issuance log (ADR 0011), with a Key ID that marks it as one and the FIDO counter of its signature; none is ever put in a KRL, as it ends within 2 minutes. Its key cannot be renewed.
- The upload certificate (BLD-7) stays on the FIDO2 key, at one touch per upload: a session certificate is a login certificate only.
- With the issuer down, or no touch within 30 seconds, ssh logs in with the FIDO2 key, at a touch per host as before; the hook asks the issuer before it asks for a touch, so no touch is wasted on an issuer that is down.
- The masters of SSH-11 stay, and a master opened with a session certificate outlives it: for that one host, new connections go on without a touch while they come within 2 minutes of each other.
