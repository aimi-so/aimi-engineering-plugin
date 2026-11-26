#!/usr/bin/env python3
"""mcp_client.py -- call MCP tools over the protocol, with the standard library only.

This module is behind the `mcp-call` verb of `aimi-cli.sh`. The agent-consumer
validator uses it to call the tools a product declares for real, over stdio (a
server this client starts from the run's worktree) or over loopback Streamable
HTTP (the recipe's running dev server), and to keep a redacted transcript as
re-checkable evidence. No SDK is involved, so a protocol fault is the server's
and not a library's.

  main(argv)   mcp_client.py --aimi-root P --evidence-dir P --input P
               (--command C --workdir P [--env-file P] [--pass NAME]... | --url U)
               [--label L] [--timeout 1-120]

The wrapper in aimi-cli.sh owns the flags, `check_python3` and the first
confinement of each path argument; this module owns every rule after that.

ONE SESSION, TWO ERAS. `run_session` drives era detection, request ids and the
outcome of each request over a transport object: `StdioTransport` holds the
pipes `usage_proc.spawn` returns and reads with `select` deadlines;
`HttpTransport` POSTs through urllib. `detect_era` sends `server/discover`
first on both. A discover result selects modern; a recognized modern error
(`UnsupportedProtocolVersionError`, `HeaderMismatch`) selects modern and, for the
version error, retries once with a version the error lists; anything else, or a
timeout, selects legacy: `initialize`, then `notifications/initialized`. Every
protocol literal is a named constant below, written once; the specification page
behind each is on the protocol sources line of docs/dev/usage-validation.md.

EVERY SERVER BEHAVIOUR IS AN ANSWER. Only a bad invocation exits 1. A tool error,
a protocol error, a timeout, a server that exits and a server that cannot be
reached are `outcome` values at exit 0, so the caller reads them as evidence. A
`timeout` or `server-exit` leaves the remaining requests `not-sent`.

NOTHING SECRET IS WRITTEN. Before the transcript is saved and the answer printed,
`redact` replaces the value of every body field and every header whose name
matches `REDACT_KEYS`, every string matching `TOKEN_PATTERNS`, and every value
passed to the server with `--pass`, with `[REDACTED]`.

The stdio server is started through `usage_proc.spawn`: its own process group, a
scrubbed environment, a record under `<evidence-dir>/processes`. At the end its
stdin is closed, then SIGTERM and SIGKILL go to its group through the same
helper `usage-sweep` uses.
"""

import http.client
import itertools
import json
import os
import re
import select
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import deps_recipe as D
import usage_env as E
import usage_proc as P
import usage_recipe as R

Refusal = D.Refusal

VERB = "mcp-call"

# --- Protocol literals (see docs/dev/usage-validation.md, protocol sources) ---
METHOD_DISCOVER = "server/discover"
METHOD_INITIALIZE = "initialize"
METHOD_INITIALIZED = "notifications/initialized"
METHOD_TOOLS_LIST = "tools/list"
METHOD_TOOLS_CALL = "tools/call"
ALLOWED_METHODS = (METHOD_TOOLS_LIST, METHOD_TOOLS_CALL)

META_PROTOCOL_VERSION = "io.modelcontextprotocol/protocolVersion"
META_CLIENT_INFO = "io.modelcontextprotocol/clientInfo"
META_CLIENT_CAPABILITIES = "io.modelcontextprotocol/clientCapabilities"
RESULT_TYPE_KEY = "resultType"

MODERN_VERSION = "2026-07-28"
LEGACY_VERSION = "2025-11-25"
ERR_UNSUPPORTED_VERSION = -32022
ERR_HEADER_MISMATCH = -32020
MODERN_ERROR_CODES = (ERR_UNSUPPORTED_VERSION, ERR_HEADER_MISMATCH)

HEADER_CONTENT_TYPE = "Content-Type"
HEADER_ACCEPT = "Accept"
HEADER_PROTOCOL_VERSION = "MCP-Protocol-Version"
HEADER_SESSION_ID = "MCP-Session-Id"
HEADER_METHOD = "Mcp-Method"
HEADER_NAME = "Mcp-Name"
ACCEPT_VALUE = "application/json, text/event-stream"
CONTENT_JSON = "application/json"
CONTENT_SSE = "text/event-stream"

CLIENT_INFO = {"name": "aimi-mcp-call", "version": "1"}

ERA_MODERN = "modern"
ERA_LEGACY = "legacy"

# --- Outcomes ---
OUT_RESULT = "result"
OUT_TOOL_ERROR = "tool-error"
OUT_PROTOCOL_ERROR = "protocol-error"
OUT_TIMEOUT = "timeout"
OUT_SERVER_EXIT = "server-exit"
OUT_NOT_SENT = "not-sent"

# --- Limits ---
MAX_REQUESTS = 60
MIN_TIMEOUT, DEFAULT_TIMEOUT, MAX_TIMEOUT = 1, 30, 120
DISCOVER_TIMEOUT = 5.0
MAX_INPUT_BYTES = 1 << 20
MAX_LINE_BYTES = 8 << 20
MAX_BODY_BYTES = 8 << 20
MAX_NOISE_LINES = 50
MAX_NOISE_CHARS = 500
MIN_SECRET_LEN = 4
DEFAULT_STDIN_GRACE = 3.0

TOOL_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
VERSION_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# --- Redaction ---
REDACTED = "[REDACTED]"
REDACT_KEYS = ("authorization", "token", "secret", "password", "api key", "cookie")
TOKEN_PATTERNS = (
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{6,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]*"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{16,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{16,}"),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{12,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
)


def _norm_key(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


_REDACT_NEEDLES = tuple(_norm_key(k) for k in REDACT_KEYS)


def _sensitive_key(key):
    if not isinstance(key, str):
        return False
    norm = _norm_key(key)
    return any(needle in norm for needle in _REDACT_NEEDLES)


def _redact_str(text, secrets):
    for pattern in TOKEN_PATTERNS:
        text = pattern.sub(REDACTED, text)
    for secret in secrets:
        text = text.replace(secret, REDACTED)
    return text


def redact(value, secrets=()):
    """A copy of <value> with nothing secret left in it.

    A dict entry whose key matches REDACT_KEYS keeps its key and loses its value
    (whatever its type); a string matching TOKEN_PATTERNS, or holding a value
    in <secrets>, is replaced in place."""
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            new_key = _redact_str(key, secrets) if isinstance(key, str) else key
            out[new_key] = REDACTED if _sensitive_key(key) else redact(item, secrets)
        return out
    if isinstance(value, (list, tuple)):
        return [redact(item, secrets) for item in value]
    if isinstance(value, str):
        return _redact_str(value, secrets)
    return value


# --------------------------------------------------------------------------
# The input
# --------------------------------------------------------------------------

def parse_requests(text):
    """The normalized request list of an input document, else a refusal.

    Each entry is {"method", "name"?, "arguments"?}; arguments, when present,
    are kept exactly as given, a non-object included."""
    try:
        doc = json.loads(text)
    except ValueError as exc:
        raise Refusal("--input is not valid JSON: %s" % exc)
    if not isinstance(doc, list):
        raise Refusal("--input must be a JSON array of requests")
    if not 1 <= len(doc) <= MAX_REQUESTS:
        raise Refusal("--input must hold 1 to %d requests, found %d" % (MAX_REQUESTS, len(doc)))
    out = []
    for i, item in enumerate(doc):
        where = "request %d" % i
        if not isinstance(item, dict):
            raise Refusal("%s is not an object" % where)
        method = item.get("method")
        if method not in ALLOWED_METHODS:
            raise Refusal("%s: method %s is not allowed (only %s)" % (
                where, json.dumps(method), " and ".join(ALLOWED_METHODS)))
        allowed = {"method"} if method == METHOD_TOOLS_LIST else {"method", "name", "arguments"}
        extra = sorted(set(item) - allowed)
        if extra:
            raise Refusal("%s: %s does not take %s" % (where, method, ", ".join(extra)))
        entry = {"method": method}
        if method == METHOD_TOOLS_CALL:
            name = item.get("name")
            if not isinstance(name, str) or not TOOL_NAME_RE.match(name):
                raise Refusal("%s: the tool name must match %s" % (where, TOOL_NAME_RE.pattern))
            entry["name"] = name
            if "arguments" in item:
                entry["arguments"] = item["arguments"]
        out.append(entry)
    return out


# --------------------------------------------------------------------------
# The transcript
# --------------------------------------------------------------------------

class Transcript:
    """Everything sent and received, in order, kept raw until it is written."""

    def __init__(self):
        self.started = time.monotonic()
        self.entries = []
        self.noise = []

    def _add(self, entry):
        entry["atMs"] = int((time.monotonic() - self.started) * 1000)
        self.entries.append(entry)

    def send(self, message, headers=None):
        entry = {"dir": "send", "message": message}
        if headers is not None:
            entry["headers"] = dict(headers)
        self._add(entry)

    def recv(self, message=None, text=None, status=None, headers=None):
        entry = {"dir": "recv"}
        if message is not None:
            entry["message"] = message
        if text is not None:
            entry["text"] = text
        if status is not None:
            entry["status"] = status
        if headers is not None:
            entry["headers"] = dict(headers)
        self._add(entry)

    def note(self, text):
        self._add({"dir": "note", "text": text})

    def stdout_noise(self, line):
        if len(self.noise) < MAX_NOISE_LINES:
            self.noise.append(line[:MAX_NOISE_CHARS])
        self.note("stdout line that is not a JSON-RPC message: %s" % line[:MAX_NOISE_CHARS])


# --------------------------------------------------------------------------
# Transports
# --------------------------------------------------------------------------

class Exchange:
    """What one send brought back.

    kind: response | accepted | timeout | exit | unreachable | closed | http-error."""

    def __init__(self, kind, message=None, status=None, headers=None, detail=None):
        self.kind = kind
        self.message = message
        self.status = status
        self.headers = headers or {}
        self.detail = detail


def _is_response(message, want_id):
    return (
        isinstance(message, dict)
        and "method" not in message
        and ("result" in message or "error" in message)
        and type(message.get("id")) is type(want_id)
        and message.get("id") == want_id
    )


def _describe_skipped(message):
    if isinstance(message, dict) and "method" in message:
        kind = "server request" if "id" in message else "notification"
        return "skipped %s: %s" % (kind, message.get("method"))
    if isinstance(message, dict):
        return "skipped message with a foreign id: %s" % json.dumps(message.get("id"))
    return "skipped a JSON value that is not a message"


class StdioTransport:
    """A server this client started, spoken to over its stdin and stdout."""

    name = "stdio"

    def __init__(self, argv, workdir, evidence_dir, passed, transcript):
        self.transcript = transcript
        self.spawned = P.spawn(argv, workdir, evidence_dir, passed,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.proc = self.spawned.proc
        self.pid = self.spawned.pid
        self._in = self.proc.stdin.fileno()
        self._out = self.proc.stdout.fileno()
        self._buf = b""
        self._eof = False
        self.transcript.note("started pid %d in %s; server log %s" % (
            self.pid, workdir, self.spawned.log))

    # -- bytes in and out
    def _write(self, data, deadline):
        view = memoryview(data)
        while view:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return "timeout"
            try:
                _, writable, _ = select.select([], [self._in], [], remaining)
                if not writable:
                    continue
                sent = os.write(self._in, view[:65536])
            except (BrokenPipeError, ConnectionResetError):
                return "exit"
            except OSError:
                return "exit"
            view = view[sent:]
        return None

    def _next_line(self, deadline):
        """(kind, text): kind is line | timeout | eof."""
        while True:
            cut = self._buf.find(b"\n")
            if cut >= 0:
                line, self._buf = self._buf[:cut], self._buf[cut + 1:]
                return "line", line.decode("utf-8", "replace").strip("\r")
            if self._eof:
                if self._buf:
                    line, self._buf = self._buf, b""
                    return "line", line.decode("utf-8", "replace").strip("\r")
                return "eof", None
            if len(self._buf) > MAX_LINE_BYTES:
                self._buf = b""
                self.transcript.stdout_noise("[a line longer than %d bytes was dropped]" % MAX_LINE_BYTES)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return "timeout", None
            ready, _, _ = select.select([self._out], [], [], remaining)
            if not ready:
                continue
            try:
                chunk = os.read(self._out, 65536)
            except OSError:
                chunk = b""
            if not chunk:
                self._eof = True
            else:
                self._buf += chunk

    # -- the exchange
    def exchange(self, message, timeout, want_reply=True):
        deadline = time.monotonic() + timeout
        self.transcript.send(message)
        failure = self._write((json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8"), deadline)
        if failure == "exit":
            self.transcript.note("the server closed its input")
            return Exchange("exit", detail="the server closed its standard input")
        if failure == "timeout":
            return Exchange("timeout", detail="the server did not read its standard input")
        if not want_reply:
            return Exchange("accepted")
        want_id = message["id"]
        while True:
            kind, text = self._next_line(deadline)
            if kind == "timeout":
                self.transcript.note("no response for id %s within %.0f s" % (want_id, timeout))
                return Exchange("timeout")
            if kind == "eof":
                self.transcript.note("the server closed its output")
                return Exchange("exit", detail="the server exited (%s)" % self._exit_text())
            if not text.strip():
                continue
            try:
                parsed = json.loads(text)
            except ValueError:
                self.transcript.stdout_noise(text)
                continue
            if not isinstance(parsed, dict):
                self.transcript.stdout_noise(text)
                continue
            if _is_response(parsed, want_id):
                self.transcript.recv(message=parsed)
                return Exchange("response", message=parsed)
            self.transcript.recv(message=parsed)
            self.transcript.note(_describe_skipped(parsed))

    def _exit_text(self):
        try:
            code = self.proc.wait(timeout=1)
        except (subprocess.TimeoutExpired, OSError):
            return "output closed"
        return "exit code %s" % code

    # -- the end
    def shutdown(self):
        """stdin closed, then SIGTERM and SIGKILL to the group, then the record
        and the temporary root removed once nothing of the group is left."""
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        deadline = time.monotonic() + _stdin_grace()
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                break
            time.sleep(0.02)
        self.proc.poll()
        if P._group_alive(self.spawned.pgid):
            P._terminate_group(self.spawned.pgid, self.proc)
        try:
            self.proc.wait(timeout=5)
        except (subprocess.TimeoutExpired, OSError):
            pass
        try:
            self.proc.stdout.close()
        except OSError:
            pass
        self.spawned.finish()


def _stdin_grace():
    raw = os.environ.get("AIMI_MCP_SHUTDOWN_GRACE", "")
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_STDIN_GRACE
    return value if 0 < value <= 30 else DEFAULT_STDIN_GRACE


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _set_read_timeout(resp, seconds):
    """Best effort: bound the next blocking read by what is left of the deadline."""
    try:
        resp.fp.raw._sock.settimeout(max(0.05, seconds))
    except (AttributeError, OSError):
        pass


def read_sse_response(resp, want_id, deadline, transcript):
    """Read a text/event-stream body until the response with id <want_id>.

    Returns (kind, message): kind is response, timeout or closed. Notifications
    and foreign ids are skipped and logged; `data:` lines of one event join with
    a newline; comment lines and the other SSE fields are ignored."""
    data = []

    def dispatch():
        if not data:
            return None
        text = "\n".join(data)
        del data[:]
        if not text.strip():
            return None
        try:
            parsed = json.loads(text)
        except ValueError:
            transcript.note("sse event that is not JSON: %s" % text[:MAX_NOISE_CHARS])
            return None
        for item in parsed if isinstance(parsed, list) else [parsed]:
            if _is_response(item, want_id):
                transcript.recv(message=item)
                return item
            transcript.recv(message=item)
            transcript.note(_describe_skipped(item))
        return None

    read = 0
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return "timeout", None
        _set_read_timeout(resp, remaining)
        try:
            raw = resp.readline(MAX_LINE_BYTES)
        except (socket.timeout, TimeoutError):
            return "timeout", None
        except (OSError, http.client.HTTPException):
            return "closed", None
        if not raw:
            found = dispatch()
            return ("response", found) if found else ("closed", None)
        read += len(raw)
        if read > MAX_BODY_BYTES:
            return "closed", None
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        if line == "":
            found = dispatch()
            if found:
                return "response", found
        elif line.startswith(":"):
            continue
        elif line.startswith("data:"):
            value = line[5:]
            data.append(value[1:] if value.startswith(" ") else value)


class HttpTransport:
    """A loopback Streamable HTTP endpoint: one POST per message, no process."""

    name = "http"
    pid = None

    def __init__(self, url, transcript):
        self.url = url
        self.transcript = transcript
        self.session_id = None
        self.legacy_version = None
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def _headers(self, message):
        headers = {HEADER_CONTENT_TYPE: CONTENT_JSON, HEADER_ACCEPT: ACCEPT_VALUE}
        params = message.get("params")
        meta = params.get("_meta") if isinstance(params, dict) else None
        version = meta.get(META_PROTOCOL_VERSION) if isinstance(meta, dict) else None
        if version:
            headers[HEADER_PROTOCOL_VERSION] = version
            headers[HEADER_METHOD] = message["method"]
            if message["method"] == METHOD_TOOLS_CALL and isinstance(params.get("name"), str):
                headers[HEADER_NAME] = params["name"]
        else:
            if self.legacy_version:
                headers[HEADER_PROTOCOL_VERSION] = self.legacy_version
            if self.session_id:
                headers[HEADER_SESSION_ID] = self.session_id
        return headers

    def exchange(self, message, timeout, want_reply=True):
        deadline = time.monotonic() + timeout
        headers = self._headers(message)
        self.transcript.send(message, headers=headers)
        body = json.dumps(message, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
        try:
            resp = self.opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as err:
            return self._from_error(err)
        except (socket.timeout, TimeoutError):
            self.transcript.note("no answer within %.0f s" % timeout)
            return Exchange("timeout")
        except urllib.error.URLError as err:
            if isinstance(err.reason, (socket.timeout, TimeoutError)):
                self.transcript.note("no answer within %.0f s" % timeout)
                return Exchange("timeout")
            self.transcript.note("could not reach the server: %s" % err.reason)
            return Exchange("unreachable", detail="could not reach the server: %s" % err.reason)
        except (OSError, http.client.HTTPException) as err:
            self.transcript.note("the connection failed: %s" % err)
            return Exchange("unreachable", detail="the connection failed: %s" % err)
        try:
            return self._from_response(resp, message, want_reply, deadline)
        finally:
            resp.close()

    def _from_error(self, err):
        try:
            raw = err.read(MAX_BODY_BYTES + 1)
        except (OSError, http.client.HTTPException):
            raw = b""
        text = raw.decode("utf-8", "replace")
        headers = {k.lower(): v for k, v in err.headers.items()}
        parsed = None
        try:
            parsed = json.loads(text)
        except ValueError:
            pass
        if isinstance(parsed, dict) and "error" in parsed:
            self.transcript.recv(message=parsed, status=err.code, headers=headers)
            return Exchange("response", message=parsed, status=err.code, headers=headers)
        self.transcript.recv(text=text[:MAX_NOISE_CHARS], status=err.code, headers=headers)
        return Exchange("http-error", status=err.code, headers=headers,
                        detail="HTTP %d: %s" % (err.code, text[:200].strip()))

    def _from_response(self, resp, message, want_reply, deadline):
        status = resp.status
        headers = {k.lower(): v for k, v in resp.getheaders()}
        if not want_reply:
            try:
                resp.read(MAX_BODY_BYTES)
            except (OSError, http.client.HTTPException):
                pass
            self.transcript.recv(status=status, headers=headers)
            return Exchange("accepted", status=status, headers=headers)
        want_id = message["id"]
        kind = headers.get(HEADER_CONTENT_TYPE.lower(), "").split(";")[0].strip().lower()
        if kind == CONTENT_SSE:
            self.transcript.recv(status=status, headers=headers)
            outcome, found = read_sse_response(resp, want_id, deadline, self.transcript)
            if outcome == "response":
                return Exchange("response", message=found, status=status, headers=headers)
            if outcome == "timeout":
                self.transcript.note("no response for id %s within the timeout" % want_id)
                return Exchange("timeout", status=status, headers=headers)
            return Exchange("closed", status=status, headers=headers,
                            detail="the response stream ended without a response for id %s" % want_id)
        try:
            raw = resp.read(MAX_BODY_BYTES + 1)
        except (socket.timeout, TimeoutError):
            return Exchange("timeout", status=status, headers=headers)
        except (OSError, http.client.HTTPException):
            raw = b""
        text = raw.decode("utf-8", "replace")
        if kind == CONTENT_JSON:
            try:
                parsed = json.loads(text)
            except ValueError:
                parsed = None
            self.transcript.recv(status=status, headers=headers)
            for item in parsed if isinstance(parsed, list) else [parsed]:
                if _is_response(item, want_id):
                    self.transcript.recv(message=item)
                    return Exchange("response", message=item, status=status, headers=headers)
                if item is not None:
                    self.transcript.recv(message=item)
                    self.transcript.note(_describe_skipped(item))
            return Exchange("closed", status=status, headers=headers,
                            detail="the body held no response for id %s" % want_id)
        self.transcript.recv(text=text[:MAX_NOISE_CHARS], status=status, headers=headers)
        return Exchange("closed", status=status, headers=headers,
                        detail="HTTP %d with content type %s" % (status, kind or "none"))

    def shutdown(self):
        return None


# --------------------------------------------------------------------------
# The session
# --------------------------------------------------------------------------

def _meta(version):
    return {
        META_PROTOCOL_VERSION: version,
        META_CLIENT_INFO: dict(CLIENT_INFO),
        META_CLIENT_CAPABILITIES: {},
    }


def _modern_message(msg_id, method, version, params=None):
    body = dict(params or {})
    body["_meta"] = _meta(version)
    return {"jsonrpc": "2.0", "id": msg_id, "method": method, "params": body}


def _legacy_message(msg_id, method, params=None):
    return {"jsonrpc": "2.0", "id": msg_id, "method": method, "params": dict(params or {})}


def _request_params(request):
    if request["method"] == METHOD_TOOLS_CALL:
        params = {"name": request["name"]}
        if "arguments" in request:
            params["arguments"] = request["arguments"]
        return params
    return {}


def _error_of(message):
    err = message.get("error")
    if isinstance(err, dict):
        return err
    return {"code": None, "message": str(err)}


def _is_modern_version(text):
    return isinstance(text, str) and VERSION_RE.match(text) is not None and text >= MODERN_VERSION


def _pick_modern(listed):
    versions = [v for v in listed if _is_modern_version(v)] if isinstance(listed, list) else []
    if MODERN_VERSION in versions:
        return MODERN_VERSION
    if versions:
        return max(versions)
    return None


def detect_era(transport, timeout, ids):
    """(era, protocolVersion) after a `server/discover` probe.

    A result selects modern. A recognized modern error selects modern, and the
    version error is answered by one retry with a version it lists. Anything
    else, or no answer, selects legacy (protocolVersion None until initialize)."""
    probe = min(float(timeout), DISCOVER_TIMEOUT)
    version = MODERN_VERSION
    retried = False
    while True:
        ex = transport.exchange(_modern_message(next(ids), METHOD_DISCOVER, version), probe)
        message = ex.message if ex.kind == "response" else None
        if message is not None and "result" in message:
            result = message["result"]
            listed = result.get("supportedVersions") if isinstance(result, dict) else None
            return ERA_MODERN, _pick_modern(listed) or version
        if message is not None and "error" in message:
            err = _error_of(message)
            if err.get("code") in MODERN_ERROR_CODES:
                if err.get("code") == ERR_UNSUPPORTED_VERSION and not retried:
                    data = err.get("data")
                    listed = data.get("supported") if isinstance(data, dict) else None
                    chosen = _pick_modern(listed)
                    if chosen and chosen != version:
                        version, retried = chosen, True
                        continue
                return ERA_MODERN, version
        return ERA_LEGACY, None


def _handshake(transport, timeout, ids):
    """Legacy `initialize` and `notifications/initialized`. (version, failure)."""
    message = _legacy_message(next(ids), METHOD_INITIALIZE, {
        "protocolVersion": LEGACY_VERSION,
        "capabilities": {},
        "clientInfo": dict(CLIENT_INFO),
    })
    ex = transport.exchange(message, timeout)
    failure = _failure_of(ex)
    if failure:
        failure["phase"] = "handshake"
        return None, failure
    result = ex.message["result"]
    version = result.get("protocolVersion") if isinstance(result, dict) else None
    version = version if isinstance(version, str) and version else LEGACY_VERSION
    if transport.name == "http":
        transport.legacy_version = version
        sid = ex.headers.get(HEADER_SESSION_ID.lower())
        if sid:
            transport.session_id = sid
    transport.exchange({"jsonrpc": "2.0", "method": METHOD_INITIALIZED}, timeout, want_reply=False)
    return version, None


def _failure_of(ex):
    """The outcome dict of an exchange that did not bring a usable response, else None."""
    if ex.kind == "response":
        message = ex.message
        if "error" in message:
            return {"outcome": OUT_PROTOCOL_ERROR, "error": _error_of(message)}
        return None
    if ex.kind == "timeout":
        return {"outcome": OUT_TIMEOUT}
    if ex.kind in ("exit", "unreachable"):
        out = {"outcome": OUT_SERVER_EXIT}
    elif ex.kind == "closed":
        out = {"outcome": OUT_TIMEOUT}
    else:
        out = {"outcome": OUT_PROTOCOL_ERROR,
               "error": {"code": None, "message": ex.detail or "no JSON-RPC response"}}
    if ex.detail:
        out["detail"] = ex.detail
    return out


def run_session(transport, requests, timeout, ids=None):
    """Send every request, in order, over one session. (era, protocolVersion, responses).

    A timeout or a server that exited ends the session: the requests after it
    are `not-sent`. A failed handshake is reported on the first request."""
    ids = ids or itertools.count(1)
    era, version = detect_era(transport, timeout, ids)
    failure = None
    if era == ERA_LEGACY:
        version, failure = _handshake(transport, timeout, ids)
    responses = []
    stopped = False
    for index, request in enumerate(requests):
        entry = {"index": index, "method": request["method"], "name": request.get("name")}
        responses.append(entry)
        if stopped:
            entry["outcome"] = OUT_NOT_SENT
            continue
        if failure is not None:
            entry.update(failure)
            stopped = True
            continue
        params = _request_params(request)
        msg_id = next(ids)
        if era == ERA_MODERN:
            message = _modern_message(msg_id, request["method"], version, params)
        else:
            message = _legacy_message(msg_id, request["method"], params)
        started = time.monotonic()
        ex = transport.exchange(message, timeout)
        entry["durationMs"] = int((time.monotonic() - started) * 1000)
        bad = _failure_of(ex)
        if bad is not None:
            entry.update(bad)
            if bad["outcome"] in (OUT_TIMEOUT, OUT_SERVER_EXIT):
                stopped = True
            continue
        result = ex.message["result"]
        entry["outcome"] = OUT_TOOL_ERROR if isinstance(result, dict) and result.get("isError") is True else OUT_RESULT
        entry["result"] = result
        if isinstance(result, dict) and RESULT_TYPE_KEY in result:
            entry["resultType"] = result[RESULT_TYPE_KEY]
    return era, version, responses


# --------------------------------------------------------------------------
# The verb
# --------------------------------------------------------------------------

def _label_default():
    return "mcp-%s-%d" % (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), os.getpid())


def _read_input(aimi_root, raw):
    real = os.path.realpath(raw)
    if not E._within(real, os.path.realpath(aimi_root)):
        raise Refusal("--input %s escapes the project" % raw)
    if not os.path.isfile(real):
        raise Refusal("--input %s is not a file" % raw)
    try:
        if os.path.getsize(real) > MAX_INPUT_BYTES:
            raise Refusal("--input is larger than %d bytes" % MAX_INPUT_BYTES)
        with open(real, "r", encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError):
        raise Refusal("--input %s could not be read" % raw)


def _check_url(url):
    if not isinstance(url, str) or not url:
        raise Refusal("--url is empty")
    if not R.is_loopback_origin(url, ("http", "https")):
        try:
            parts = urlsplit(url)
            host = parts.hostname
            scheme = parts.scheme
        except ValueError:
            host, scheme = None, None
        if scheme not in ("http", "https"):
            raise Refusal("--url must be an http or https URL on the loopback host, got scheme %s" % (scheme or "none"))
        raise Refusal("--url host %s is not loopback (only localhost, 127.0.0.1 and [::1], with no credentials in the URL, are called)" % (host or "none"))
    return url


def _transcript_path(evidence, label):
    directory = os.path.join(evidence, "transcripts")
    return directory, os.path.join(directory, "%s.json" % label)


def _write_transcript(directory, path, doc):
    os.makedirs(directory, exist_ok=True)
    tmp = os.path.join(directory, ".%s.%d.tmp" % (os.path.basename(path), os.getpid()))
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.chmod(tmp, 0o600)
    try:
        os.link(tmp, path)
    except FileExistsError:
        raise Refusal("transcript %s already exists" % path)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _passed_values(aimi_root, env_file, names):
    values = {}
    if env_file is not None:
        real = os.path.realpath(env_file)
        if not E._within(real, os.path.realpath(aimi_root)):
            raise Refusal("--env-file %s is outside the project" % env_file)
        if not os.path.isfile(real):
            raise Refusal("--env-file %s is not a file" % env_file)
        values = P._read_env_file(real)
    passed = {}
    for name in names:
        if not P.NAME_RE.match(name):
            raise Refusal("--pass %s is not a valid variable name" % name)
        if P._is_reserved(name):
            raise Refusal("--pass %s is reserved (PATH, LANG, HOME, TMPDIR and XDG_* are set by usage-spawn)" % name)
        if name not in values:
            raise Refusal("--pass %s is not in the env file" % name)
        passed[name] = values[name]
    return passed


def main(argv):
    try:
        f = E._parse_flags(
            argv[1:],
            ("--aimi-root", "--evidence-dir", "--workdir", "--command", "--url", "--input",
             "--label", "--timeout", "--env-file"),
            ("--pass",),
        )
        aimi_root = f["--aimi-root"]
        if not aimi_root:
            raise Refusal("--aimi-root is required")
        if not f["--evidence-dir"]:
            raise Refusal("--evidence-dir is required")
        if not f["--input"]:
            raise Refusal("--input is required")
        have_command, have_url = f["--command"] is not None, f["--url"] is not None
        if have_command and have_url:
            raise Refusal("--command and --url are mutually exclusive")
        if not have_command and not have_url:
            raise Refusal("one of --command or --url is required")

        label = f["--label"] if f["--label"] is not None else _label_default()
        if not LABEL_RE.match(label):
            raise Refusal("--label must match %s" % LABEL_RE.pattern)
        timeout = DEFAULT_TIMEOUT
        if f["--timeout"] is not None:
            raw = f["--timeout"]
            if not (raw.isascii() and raw.isdigit()) or not MIN_TIMEOUT <= int(raw) <= MAX_TIMEOUT:
                raise Refusal("--timeout must be an integer from %d to %d" % (MIN_TIMEOUT, MAX_TIMEOUT))
            timeout = int(raw)

        workdir = argv_cmd = None
        if have_url:
            _check_url(f["--url"])
            if f["--pass"] or f["--env-file"] is not None:
                raise Refusal("--pass and --env-file apply to --command only; a --url server is already running")
        else:
            if not f["--workdir"]:
                raise Refusal("--workdir is required with --command")
            if not os.path.isabs(f["--workdir"]):
                raise Refusal("--workdir must be an absolute path inside the project, got %s" % f["--workdir"])
            workdir = E._confined_dir(f["--workdir"], aimi_root)
            if workdir is None:
                raise Refusal("--workdir %s is not a directory inside the project" % f["--workdir"])

        evidence = P._evidence_dir(aimi_root, f["--evidence-dir"])
        requests = parse_requests(_read_input(aimi_root, f["--input"]))
        directory, path = _transcript_path(evidence, label)
        if os.path.lexists(path):
            raise Refusal("transcript %s already exists" % path)

        passed = {}
        if have_command:
            passed = _passed_values(aimi_root, f["--env-file"], f["--pass"])
            argv_cmd, problem = E._argv_for(f["--command"], workdir)
            if argv_cmd is None:
                raise Refusal("--command %s" % problem)
        secrets = tuple(v for v in passed.values() if len(v) >= MIN_SECRET_LEN)

        transcript = Transcript()
        transport = None
        try:
            if have_command:
                transport = StdioTransport(argv_cmd, workdir, evidence, passed, transcript)
            else:
                transport = HttpTransport(f["--url"], transcript)
            era, version, responses = run_session(transport, requests, timeout)
        finally:
            if transport is not None:
                transport.shutdown()

        doc = {
            "label": label,
            "transport": transport.name,
            "era": era,
            "protocolVersion": version,
            "pid": transport.pid,
            "target": f["--url"] if have_url else f["--command"],
            "entries": transcript.entries,
        }
        _write_transcript(directory, path, redact(doc, secrets))
        answer = redact({
            "era": era,
            "protocolVersion": version,
            "transport": transport.name,
            "pid": transport.pid,
            "transcript": path,
            "responses": responses,
            "stdoutNoise": transcript.noise,
        }, secrets)
        answer["transcript"] = path
        E._emit(answer)
        return 0
    except Refusal as exc:
        sys.stderr.write("Error: %s: %s\n" % (VERB, exc))
        return 1
    except OSError as exc:
        sys.stderr.write("Error: %s: %s\n" % (VERB, exc.__class__.__name__ + (": %s" % exc.strerror if exc.strerror else "")))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
