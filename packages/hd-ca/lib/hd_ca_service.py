"""The service of the issuer of the Estate CA: HTTPS on port 443, run by hd-ca serve.

The package hd-ca installs this as /usr/lib/hd-ca/hd_ca_service.py. hd-ca.service runs it on the
system ca of the estate, with Python's ssl and no proxy in front (TLS-2): TLS 1.3 only, with the
server certificate of ca in SERVER_DIR, which hd-ca init makes. It asks every client for a
certificate without requiring one (one port), and checks one that is given against the X.509
root and the combined CRL file of the issuer.

    GET  /crl.pem /host.krl /user.krl /log
                     the lists and the issuance log, to anyone, without a client certificate
                     (CA-11)
    GET  /hosts      the short names of the hosts with a valid host certificate, one per line,
                     sorted, made from the log at each request (hd_ca.Issuer.hosts), to anyone,
                     without a client certificate (CA-16)
    POST /renew      a renewal, for a system proven by its current machine certificate as client
                     certificate (CA-8): {"type": "machine", "csr": "<PEM>"}, the same for
                     server, or {"type": "host", "public_key": "<.pub line>"}, the same for login
                     and upload; the answer is {"type": ..., "certificate": ..., "serial": ...,
                     "not_after": ...}
    POST /session    a session request signed by a FIDO2 key of the owner, see
                     hyprdebian.session_request (ADR 0016), for a system proven by its current
                     machine certificate as client certificate, as a renewal: {"request":
                     {"key_id": ..., "public_key": ..., "time": ...}, "signature": ...}; the
                     answer is {"type": "session", "certificate": ..., "serial": ...,
                     "not_after": ...}
    POST /request    a request signed by a manager key, see hyprdebian.ca_request (CA-9); the
                     answer is that of hd_ca.Issuer.request

Every connection is served in a thread of its own, at most max_connections at the same time, and
the TLS handshake runs in that thread: every read and write times out after read_seconds, and the
socket is shut down connection_seconds after it was accepted, handshake included (EST-8). Every
renewal, session request and request gives one line in the journal with its caller (AUD-5); a
refusal says which check failed. SIGHUP, which systemctl reload sends, and every request that
changed the lists make a new TLS context, with the new CRL file and server certificate.
"""

import json
import os
import signal
import socket
import ssl
import sys
import threading
import time

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import hd_ca

CONFIG_FILE = "/etc/hyprdebian/config.json"
CONFIG_KEY = "hd-ca"
DEFAULTS_FILE = "/usr/share/hd-ca/defaults.json"
# The server key and certificate of ca, followed by its intermediate, which hd-ca init writes and
# the renewal of hd-base replaces.
SERVER_DIR = os.path.join(hd_ca.STATE_DIR, "server")
SERVER_KEY = "key.pem"
SERVER_CERTIFICATE = "certificate.pem"
# The largest body of a renewal or a request.
MAX_BODY = 64 * 1024
# The files anyone may read, by path: the file of the state folder and its content type.
OPEN_FILES = {
    "/crl.pem": (hd_ca.CRL, "application/x-pem-file"),
    "/host.krl": (hd_ca.KRL["host"], "application/octet-stream"),
    "/user.krl": (hd_ca.KRL["user"], "application/octet-stream"),
    "/log": (hd_ca.LOG, "text/plain; charset=utf-8"),
}
# How long the nonce of a request whose signature verified is kept in memory, in seconds: a
# request is refused once it is more than CLOCK_LIMIT off the clock, so twice that and a margin.
NONCE_SECONDS = 1000


class ConfigError(Exception):
    pass


def ca_request_module():
    return hd_ca.ca_request_module()


def defaults_file():
    """The defaults of the package, or those of the repository when hd-ca runs from there."""
    if os.path.exists(DEFAULTS_FILE):
        return DEFAULTS_FILE
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "defaults.json")


def parse_config(config, defaults):
    """The settings: the key hd-ca of the configuration over the defaults. Raises ConfigError on a
    value of the wrong type."""
    settings = dict(defaults)
    if isinstance(config, dict) and config.get(CONFIG_KEY) is not None:
        if not isinstance(config[CONFIG_KEY], dict):
            raise ConfigError(f"the key {CONFIG_KEY} is not a JSON object")
        settings.update(config[CONFIG_KEY])
    if not isinstance(settings.get("listen"), str) or not settings["listen"]:
        raise ConfigError("listen is not an address")
    # The timings of a connection; 0 disables a timeout or the deadline.
    for key, low, high in [("port", 1, 65535), ("read_seconds", 0, None),
                           ("connection_seconds", 0, None), ("max_connections", 1, None)]:
        value = settings.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < low or (high and value > high):
            raise ConfigError(f"{key} is not a whole number from {low}" + (f" to {high}" if high else " up"))
    if 0 < settings["connection_seconds"] < settings["read_seconds"]:
        raise ConfigError("connection_seconds is below read_seconds")
    # The public keys of the managers, which the requests must be signed with.
    ca_request = ca_request_module()
    try:
        ca_request.allowed_signers(settings.get("manager_keys"))
    except ca_request.RequestError as error:
        raise ConfigError(str(error))
    return settings


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        raise ConfigError(f"cannot read {path}: {error}")


def load_config(path=CONFIG_FILE):
    defaults = load_json(defaults_file())
    if not isinstance(defaults, dict):
        raise ConfigError(f"no defaults in {defaults_file()}")
    return parse_config(load_json(path), defaults)


def make_context(issuer, server_dir=SERVER_DIR):
    """The TLS context of the service: TLS 1.3 only, the server certificate of ca, a client
    certificate asked for but not required, and one that is given checked against the root and
    every CRL of the combined CRL file of the issuer. The intermediates are not trusted: a
    client sends its own with its certificate."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(os.path.join(server_dir, SERVER_CERTIFICATE),
                            os.path.join(server_dir, SERVER_KEY))
    context.verify_mode = ssl.CERT_OPTIONAL
    context.load_verify_locations(cafile=issuer.path(hd_ca.ROOT))
    context.load_verify_locations(cafile=issuer.path(hd_ca.CRL))
    context.verify_flags = (ssl.VERIFY_X509_TRUSTED_FIRST | ssl.VERIFY_X509_STRICT
                            | ssl.VERIFY_CRL_CHECK_CHAIN)
    return context


class Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Handler(BaseHTTPRequestHandler):
    """Serves one connection: the TLS handshake and the requests on it, with the read timeout
    and the deadline of its Server. A failed handshake, a timeout or the deadline give one line
    in the journal, no traceback."""
    server_version = "hd-ca"

    def setup(self):
        # The socket timeout of StreamRequestHandler; None waits without end, where 0 would make
        # the socket non-blocking.
        self.timeout = self.server.read_seconds or None
        self.expired = threading.Event()
        self.logged_close = False
        self.log_lock = threading.Lock()
        self.deadline = None
        # A second descriptor of the socket, so the deadline can shut it down while the TLS
        # socket that wraps it is in a handshake, a read or a write in this thread.
        self.shutter = socket.socket(fileno=os.dup(self.request.fileno()))
        if self.server.connection_seconds:
            self.deadline = threading.Timer(self.server.connection_seconds, self.expire)
            self.deadline.daemon = True
            self.deadline.start()
        self.request.settimeout(self.timeout)
        self.handshake_failed = False
        try:
            self.request = self.server.context.wrap_socket(self.request, server_side=True,
                                                           do_handshake_on_connect=False)
            self.request.do_handshake()
        except (OSError, ValueError) as error:
            self.handshake_failed = True
            if not self.expired.is_set():
                self.log_close(f"TLS handshake failed: {error}")
        super().setup()

    def expire(self):
        """The deadline passed: shuts the socket down, so a handshake, a read or a write that
        blocks returns at once."""
        self.expired.set()
        self.log_close(f"closed the connection after the deadline of {self.server.connection_seconds} s")
        try:
            self.shutter.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def log_close(self, message):
        """Logs why a connection was closed, once per connection."""
        with self.log_lock:
            if self.logged_close:
                return
            self.logged_close = True
        self.server.log(f"{self.client_address[0]} - {message}")

    def handle(self):
        if self.handshake_failed:
            return
        try:
            super().handle()
        except OSError:
            # A read or a write on the socket the deadline shut down.
            if not self.expired.is_set():
                raise

    def finish(self):
        if self.deadline is not None:
            self.deadline.cancel()
        try:
            super().finish()
        finally:
            # The server closes the socket it accepted, which wrap_socket detached: the TLS socket
            # is closed here.
            try:
                socket.socket.shutdown(self.request, socket.SHUT_WR)
            except OSError:
                pass
            self.request.close()
            self.shutter.close()

    def parse_request(self):
        parsed = super().parse_request()
        if self.expired.is_set():
            self.close_connection = True
            return False
        return parsed

    def respond(self, status, content_type, data):
        if isinstance(data, str):
            data = data.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def answer(self, status, value):
        self.respond(status, "application/json", json.dumps(value, indent=1) + "\n")

    def do_GET(self):
        if self.path == "/hosts":
            return self.hosts()
        found = OPEN_FILES.get(self.path)
        if found is None:
            return self.answer(404, {"error": "not found"})
        name, content_type = found
        try:
            with open(self.server.issuer.path(name), "rb") as f:
                data = f.read()
        except FileNotFoundError:
            return self.answer(404, {"error": "not published yet"})
        self.respond(200, content_type, data)

    def hosts(self):
        """The list of hosts, made from the log now: it changes without a log entry when a
        certificate expires."""
        try:
            names = self.server.issuer.hosts()
        except Exception as error:
            self.server.log(f"{self.client_address[0]} - the list of hosts failed: {error!r}")
            return self.answer(500, {"error": "the issuer failed"})
        self.respond(200, "text/plain; charset=utf-8", "".join(name + "\n" for name in names))

    def read_body(self):
        """The body of a POST, as JSON. Raises Refused."""
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise Refused(411, "Content-Length needed")
        if length < 0 or length > MAX_BODY:
            raise Refused(413, "too large")
        body = self.rfile.read(length)
        if self.expired.is_set() or len(body) != length:
            raise Refused(400, "the body is cut off")
        try:
            return json.loads(body)
        except ValueError:
            raise Refused(400, "the body is not JSON")

    def do_POST(self):
        if self.path not in ("/renew", "/session", "/request"):
            return self.answer(404, {"error": "not found"})
        address = self.client_address[0]
        try:
            body = self.read_body()
            if self.path == "/renew":
                answer = self.server.renew(address, self.request.getpeercert(binary_form=True), body)
            elif self.path == "/session":
                answer = self.server.session(address, self.request.getpeercert(binary_form=True), body)
            else:
                answer = self.server.request(address, body)
        except Refused as refused:
            if self.expired.is_set():
                self.close_connection = True
                return
            return self.answer(refused.status, {"error": str(refused)})
        self.answer(200, answer)

    def log_message(self, format, *args):
        # After the deadline, expire logged the one line of the connection.
        if self.expired.is_set():
            return
        if format.startswith("Request timed out"):
            return self.log_close(f"closed the connection after {self.server.read_seconds} s without data")
        # The lists are fetched every 15 minutes by every system, and the renewals and requests
        # log their own line: the line of each request is left out.
        if format.startswith('"%s"'):
            return
        self.server.log(f"{self.client_address[0]} - {format % args}")


class Server(ThreadingHTTPServer):
    """Serves the issuer, each connection in a thread of its own, at most max_connections at the
    same time; a connection beyond that is closed at once, without a thread or a line in the
    journal."""

    def __init__(self, address, issuer, config, server_dir=SERVER_DIR, out=sys.stderr):
        self.issuer = issuer
        self.manager_keys = config["manager_keys"]
        self.read_seconds = config["read_seconds"]
        self.connection_seconds = config["connection_seconds"]
        self.slots = threading.BoundedSemaphore(config["max_connections"])
        self.server_dir = server_dir
        self.out = out
        self.out_lock = threading.Lock()
        # The nonces of the requests whose signature verified, with when they came, and the lock
        # that lets one request through at a time.
        self.nonces = {}
        self.request_lock = threading.Lock()
        self.context = make_context(issuer, server_dir)
        self.address_family = socket.getaddrinfo(address[0], address[1], type=socket.SOCK_STREAM)[0][0]
        super().__init__(address, Handler)

    def log(self, line):
        with self.out_lock:
            self.out.write(line + "\n")
            self.out.flush()

    def reload(self):
        """A new TLS context, with the CRL file and the server certificate as they are now. The
        old one stays when the new one cannot be made."""
        try:
            self.context = make_context(self.issuer, self.server_dir)
        except (OSError, ssl.SSLError) as error:
            self.log(f"kept the TLS context: a new one failed: {error}")
            return False
        return True

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        error = sys.exc_info()[1]
        self.log(f"{client_address[0]} - closed the connection after an error: {error!r}")

    # Renewals.

    @staticmethod
    def caller(certificate_der, what):
        """The machine certificate of the client, a Certificate. Raises Refused."""
        if not certificate_der:
            raise Refused(403, f"a {what} needs the machine certificate as client certificate")
        try:
            return hd_ca.Certificate(ssl.DER_cert_to_PEM_cert(certificate_der))
        except hd_ca.IssuerError:
            raise Refused(400, "the client certificate cannot be read")

    def renew(self, address, certificate_der, body):
        """A renewal for the system of the client certificate. Returns the answer; raises
        Refused."""
        caller = self.caller(certificate_der, "renewal")
        name = caller.subject.removeprefix("CN=")
        type_ = body.get("type") if isinstance(body, dict) else None
        field = "csr" if type_ in hd_ca.X509_TYPES else "public_key"
        what = f"renew {type_} of {name} by machine {caller.serial}"
        if not isinstance(body, dict) or sorted(body) != sorted(["type", field]) \
                or not isinstance(body[field], str):
            self.log(f"{address} - {what}: refused: malformed")
            raise Refused(400, f"the body is not an object with type and {field}")
        try:
            issued = self.issuer.renew(caller.serial, type_, body[field])
        except hd_ca.RefusedError as error:
            self.log(f"{address} - {what}: refused: {error}")
            raise Refused(403, str(error))
        except hd_ca.IssuerError as error:
            self.log(f"{address} - {what}: refused: {error}")
            raise Refused(400, str(error))
        except Exception as error:
            self.log(f"{address} - {what}: failed: {error!r}")
            raise Refused(500, "the issuer failed")
        entry = issued.entry
        self.log(f"{address} - {what}: issued {entry['serial']}, until {entry['not_after']}")
        return {"type": type_, "certificate": issued.certificate, "serial": entry["serial"],
                "not_after": entry["not_after"]}

    # Session requests.

    def session(self, address, certificate_der, body):
        """A session request for the system of the client certificate. Returns the answer;
        raises Refused."""
        caller = self.caller(certificate_der, "session request")
        name = caller.subject.removeprefix("CN=")
        request = body.get("request") if isinstance(body, dict) else None
        key_id = request.get("key_id") if isinstance(request, dict) else None
        key_id = key_id if isinstance(key_id, str) and hd_ca.KEY_ID.match(key_id) else "?"
        what = f"session of {key_id} on {name} by machine {caller.serial}"
        try:
            issued = self.issuer.session(caller.serial, body)
        except hd_ca.RefusedError as error:
            self.log(f"{address} - {what}: refused: {error}")
            raise Refused(403, str(error))
        except hd_ca.IssuerError as error:
            self.log(f"{address} - {what}: refused: {error}")
            raise Refused(400, str(error))
        except Exception as error:
            self.log(f"{address} - {what}: failed: {error!r}")
            raise Refused(500, "the issuer failed")
        entry = issued.entry
        self.log(f"{address} - {what}: issued {entry['serial']}, counter {entry['counter']}, "
                 f"until {entry['not_after']}")
        return {"type": "session", "certificate": issued.certificate, "serial": entry["serial"],
                "not_after": entry["not_after"]}

    # Manager requests.

    def request(self, address, signed):
        """A signed manager request. Returns the answer; raises Refused."""
        ca_request = ca_request_module()
        try:
            request, signer = ca_request.verify(signed, self.manager_keys)
        except ca_request.SignatureError as error:
            self.log(f"{address} - request: refused: {error}")
            raise Refused(403, str(error))
        except ca_request.RequestError as error:
            self.log(f"{address} - request: refused: {error}")
            raise Refused(400, str(error))
        what = (f"request {request['kind']} of {request.get('name') or request.get('key_id')} "
                f"by manager {signer}")
        with self.request_lock:
            now = time.time()
            for nonce, seen in list(self.nonces.items()):
                if seen < now - NONCE_SECONDS:
                    del self.nonces[nonce]
            if request["nonce"] in self.nonces:
                self.log(f"{address} - {what}: refused: the nonce was seen before")
                raise Refused(403, f"the nonce {request['nonce']} was seen before")
            self.nonces[request["nonce"]] = now
            counters = self.issuer.counters()
            try:
                answer = self.issuer.request(request, signer)
            except hd_ca.RefusedError as error:
                self.log(f"{address} - {what}: refused: {error}")
                raise Refused(403, str(error))
            except (hd_ca.IssuerError, ca_request.RequestError) as error:
                self.log(f"{address} - {what}: refused: {error}")
                raise Refused(400, str(error))
            except Exception as error:
                self.log(f"{address} - {what}: failed: {error!r}")
                raise Refused(500, "the issuer failed")
            # A cut-off takes effect here at once: no renewal with a revoked certificate gets
            # through the handshake from now on (REV-8).
            if self.issuer.counters() != counters:
                self.reload()
        self.log(f"{address} - {what}: done{summary(answer)}")
        return answer


def summary(answer):
    """What a request did, for the journal."""
    parts = [f"issued {key}" for key in ("machine", "server", "host", "login", "upload")
             if answer.get(key)]
    revoked = answer.get("revoked", []) + (answer.get("cut_off") or {}).get("revoked", [])
    if revoked:
        parts.append(f"revoked {len(revoked)}")
    if "crl_number" in answer or answer.get("cut_off"):
        counters = answer if "crl_number" in answer else answer["cut_off"]
        parts.append(f"CRL Number {counters['crl_number']}, krl_version {counters['krl_version']}")
    return (": " + ", ".join(parts)) if parts else ""


def serve(config, issuer=None, server_dir=SERVER_DIR):
    """Runs the service until it is stopped. SIGHUP makes a new TLS context."""
    issuer = issuer or hd_ca.Issuer()
    server = Server((config["listen"], config["port"]), issuer, config, server_dir)

    def reload(signum, frame):
        if server.reload():
            server.log("made a new TLS context")
    signal.signal(signal.SIGHUP, reload)
    server.log(f"hd-ca listening on {config['listen']}:{config['port']} for {issuer.domain()}, "
               f"{len(config['manager_keys'])} manager keys")
    server.serve_forever()
