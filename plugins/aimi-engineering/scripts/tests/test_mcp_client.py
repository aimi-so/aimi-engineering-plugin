"""Tests for scripts/mcp_client.py, the module behind the `mcp-call` verb.

Everything goes through the CLI as a subprocess against a throwaway layout (a git
repository with an `.aimi/`) and a TMPDIR of its own, so the `aimi-usage-`
temporary roots a stdio server gets are countable. The servers are fake: one
script for stdio (its behaviour chosen by its first argument) and a thread of
`http.server` on 127.0.0.1 port 0 for loopback HTTP. Timeouts are 1 to 2 s and
the shutdown graces are shortened through AIMI_USAGE_SWEEP_GRACE and
AIMI_MCP_SHUTDOWN_GRACE.
"""

import http.server
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
CLI = os.path.join(SCRIPTS, "aimi-cli.sh")
sys.path.insert(0, SCRIPTS)

import mcp_client  # noqa: E402

needs_tools = pytest.mark.skipif(
    not (shutil.which("jq") and shutil.which("git")), reason="needs jq and git"
)

PLANTED = {
    "bearer": "Bearer planted-bearer-credential-0123",
    "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJwbGFudGVkIn0.c2lnbmF0dXJlcGxhbnRlZA",
    "sk": "sk-plantedapikey0123456789abcdef",
    "field": "planted-field-value-9876",
    "header": "planted-header-value-5555",
}

STDIO_SERVER = r'''
import glob, json, os, signal, sys, time

mode = sys.argv[1]
evidence = sys.argv[2] if len(sys.argv) > 2 else ""
MODERN = "2026-07-28"
SUPPORTED = ["2026-09-30"] if mode == "mismatch" else [MODERN]


def send(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def ok(i, result):
    send({"jsonrpc": "2.0", "id": i, "result": result})


def err(i, code, message, data=None):
    body = {"code": code, "message": message}
    if data is not None:
        body["data"] = data
    send({"jsonrpc": "2.0", "id": i, "error": body})


def meta_version(msg):
    meta = (msg.get("params") or {}).get("_meta") or {}
    return meta.get("io.modelcontextprotocol/protocolVersion")


TOOLS = [{"name": "echo", "inputSchema": {"type": "object"}}]


def call_tool(i, name, args, extra):
    if name == "echo":
        ok(i, dict(extra, content=[{"type": "text", "text": json.dumps(args)}]))
    elif name == "boom":
        ok(i, dict(extra, isError=True, content=[{"type": "text", "text": "it broke"}]))
    elif name == "whoami":
        info = {
            "cwd": os.getcwd(), "home": os.environ.get("HOME"),
            "planted": os.environ.get("AIMI_PLANTED_SECRET"),
            "passed_len": len(os.environ.get("APP_DB_PATH", "")),
            "pgid": os.getpgrp(), "pid": os.getpid(),
            "records": len(glob.glob(os.path.join(evidence, "processes", "*.json"))),
        }
        ok(i, dict(extra, content=[{"type": "text", "text": json.dumps(info)}]))
    elif name == "leak":
        ok(i, dict(extra, content=[{"type": "text", "text": "ok " + sys.argv[3]}],
                   structuredContent={"api_key": "planted-field-value-9876", "fine": 1}))
    elif name == "envdump":
        ok(i, dict(extra, content=[{"type": "text", "text": os.environ.get("APP_DB_PATH", "")}]))
    else:
        err(i, -32602, "Unknown tool: %s" % name)


if mode == "noisy":
    sys.stdout.write("starting up, not json\n")
    sys.stdout.flush()
if mode == "stubborn":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)

calls = 0
for line in sys.stdin:
    if not line.strip():
        continue
    msg = json.loads(line)
    method, i = msg.get("method"), msg.get("id")
    if i is None:
        continue
    modern = mode in ("modern", "mismatch")
    if method == "server/discover":
        if modern:
            if meta_version(msg) in SUPPORTED:
                ok(i, {"resultType": "complete", "supportedVersions": SUPPORTED, "capabilities": {"tools": {}}})
            else:
                err(i, -32022, "Unsupported protocol version", {"supported": SUPPORTED, "requested": meta_version(msg)})
        elif mode == "silent":
            pass
        else:
            err(i, -32601, "Method not found")
        continue
    if method == "initialize":
        if modern:
            err(i, -32601, "Method not found")
        else:
            ok(i, {"protocolVersion": msg["params"]["protocolVersion"], "capabilities": {"tools": {}},
                   "serverInfo": {"name": "fake", "version": "1"}})
        continue
    extra = {}
    if modern:
        if meta_version(msg) not in SUPPORTED:
            err(i, -32022, "Unsupported protocol version", {"supported": SUPPORTED})
            continue
        extra = {"resultType": "complete"}
    if mode == "noisy":
        send({"jsonrpc": "2.0", "method": "notifications/message", "params": {"data": "working"}})
        send({"jsonrpc": "2.0", "id": 9999, "result": {"foreign": True}})
        sys.stdout.write("another stray line\n")
        sys.stdout.flush()
    if method == "tools/list":
        ok(i, dict(extra, tools=TOOLS))
    elif method == "tools/call":
        calls += 1
        params = msg.get("params") or {}
        if mode in ("hang", "stubborn") and calls >= 2:
            time.sleep(120)
        if mode == "exits" and calls >= 2:
            sys.exit(0)
        call_tool(i, params.get("name"), params.get("arguments"), extra)
    else:
        err(i, -32601, "Method not found")
'''


class Layout:
    def __init__(self, root, tmp):
        self.root = root
        self.tmp = tmp
        self.evidence = os.path.join(root, ".aimi", "evidence")
        self.work = os.path.join(root, "work")
        os.makedirs(self.work)
        with open(os.path.join(self.work, "server.py"), "w") as fh:
            fh.write(STDIO_SERVER)
        self.env = dict(
            os.environ, TMPDIR=tmp, AIMI_USAGE_SWEEP_GRACE="0.3", AIMI_MCP_SHUTDOWN_GRACE="0.3",
            LANG="C.UTF-8", AIMI_PLANTED_SECRET="planted-parent-secret-value",
        )
        self.env.pop("AIMI_DEV_DIR", None)
        self.count = 0
        self.pgids = []

    def git(self, *args):
        subprocess.run(["git", "-C", self.root, *args], check=True, stdout=subprocess.DEVNULL)

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def requests(self, items):
        self.count += 1
        return self.write(".aimi/req-%d.json" % self.count, json.dumps(items))

    def cli(self, *args):
        return subprocess.run([CLI, *args], cwd=self.root, env=self.env, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)

    def stdio_args(self, mode, items, *extra, label="t", server_args=None, timeout="2"):
        cmd = "python3 server.py %s %s" % (mode, self.evidence)
        if server_args:
            cmd += " " + server_args
        return ["mcp-call", "--evidence-dir", self.evidence, "--command", cmd, "--workdir", self.work,
                "--input", self.requests(items), "--label", label, "--timeout", timeout, *extra]

    def url_args(self, url, items, *extra, label="t", timeout="2"):
        return ["mcp-call", "--evidence-dir", self.evidence, "--url", url,
                "--input", self.requests(items), "--label", label, "--timeout", timeout, *extra]

    def call(self, args):
        out = self.cli(*args)
        assert out.returncode == 0, out.stderr
        return json.loads(out.stdout.strip().splitlines()[-1]), out

    def transcript(self, label="t"):
        path = os.path.join(self.evidence, "transcripts", "%s.json" % label)
        with open(path) as fh:
            return json.load(fh)

    def temp_roots(self):
        return sorted(n for n in os.listdir(self.tmp) if n.startswith("aimi-usage-"))

    def processes(self):
        d = os.path.join(self.evidence, "processes")
        return sorted(n for n in os.listdir(d) if n.endswith(".json")) if os.path.isdir(d) else []


@pytest.fixture
def lay():
    with tempfile.TemporaryDirectory() as tmp_root:
        base = os.path.realpath(tmp_root)
        root = os.path.join(base, "layout")
        tmp = os.path.join(base, "tmp")
        os.makedirs(root)
        os.makedirs(tmp)
        layout = Layout(root, tmp)
        layout.git("init", "-q")
        layout.git("config", "user.email", "t@example.com")
        layout.git("config", "user.name", "t")
        layout.git("commit", "-q", "--allow-empty", "-m", "i")
        os.makedirs(os.path.join(root, ".aimi"))
        yield layout
        layout.cli("usage-sweep", "--evidence-dir", layout.evidence)
        for pgid in layout.pgids:
            try:
                os.killpg(pgid, signal.SIGKILL)
            except OSError:
                pass


LIST = {"method": "tools/list"}


def call(name, arguments=None, **kw):
    item = {"method": "tools/call", "name": name}
    if arguments is not None or kw.get("with_args"):
        item["arguments"] = arguments
    return item


def outcomes(answer):
    return [r["outcome"] for r in answer["responses"]]


def text_of(response):
    return response["result"]["content"][0]["text"]


# --------------------------------------------------------------------------
# stdio
# --------------------------------------------------------------------------

@needs_tools
def test_legacy_era_server_lists_and_calls_tools(lay):
    answer, _ = lay.call(lay.stdio_args("legacy", [LIST, call("echo", {"a": 1})]))
    assert set(answer) == {"era", "protocolVersion", "transport", "pid", "transcript", "responses", "stdoutNoise"}
    assert answer["era"] == "legacy" and answer["transport"] == "stdio"
    assert answer["protocolVersion"] == mcp_client.LEGACY_VERSION
    assert isinstance(answer["pid"], int) and answer["stdoutNoise"] == []
    assert outcomes(answer) == ["result", "result"]
    first, second = answer["responses"]
    assert (first["index"], first["method"], first["name"]) == (0, "tools/list", None)
    assert (second["index"], second["method"], second["name"]) == (1, "tools/call", "echo")
    assert first["result"]["tools"][0]["name"] == "echo"
    assert json.loads(text_of(second)) == {"a": 1}
    assert answer["transcript"] == os.path.join(lay.evidence, "transcripts", "t.json")
    entries = lay.transcript()["entries"]
    methods = [e["message"].get("method") for e in entries if e["dir"] == "send"]
    assert methods == ["server/discover", "initialize", "notifications/initialized", "tools/list", "tools/call"]
    assert lay.temp_roots() == [] and lay.processes() == []


@needs_tools
def test_modern_era_is_detected_by_server_discover(lay):
    answer, _ = lay.call(lay.stdio_args("modern", [LIST, call("echo", {"a": 1})]))
    assert answer["era"] == "modern" and answer["protocolVersion"] == "2026-07-28"
    assert outcomes(answer) == ["result", "result"]
    assert answer["responses"][0]["resultType"] == "complete"
    sent = [e["message"] for e in lay.transcript()["entries"] if e["dir"] == "send"]
    assert [m["method"] for m in sent] == ["server/discover", "tools/list", "tools/call"]
    for message in sent:
        meta = message["params"]["_meta"]
        assert meta["io.modelcontextprotocol/protocolVersion"] == "2026-07-28"
        assert meta["io.modelcontextprotocol/clientCapabilities"] == {}
    assert not any(m["method"] == "initialize" for m in sent)


@needs_tools
def test_modern_version_mismatch_retries_with_a_listed_version(lay):
    answer, _ = lay.call(lay.stdio_args("mismatch", [call("echo", {"a": 1})]))
    assert answer["era"] == "modern" and answer["protocolVersion"] == "2026-09-30"
    assert outcomes(answer) == ["result"]
    sent = [e["message"] for e in lay.transcript()["entries"] if e["dir"] == "send"]
    versions = [m["params"]["_meta"]["io.modelcontextprotocol/protocolVersion"] for m in sent]
    assert [m["method"] for m in sent] == ["server/discover", "server/discover", "tools/call"]
    assert versions == ["2026-07-28", "2026-09-30", "2026-09-30"]


@needs_tools
def test_a_server_silent_to_discover_falls_back_to_legacy(lay):
    started = time.monotonic()
    answer, _ = lay.call(lay.stdio_args("silent", [LIST], timeout="1"))
    assert answer["era"] == "legacy" and outcomes(answer) == ["result"]
    assert time.monotonic() - started < 30


@needs_tools
def test_responses_are_matched_by_id_past_notifications(lay):
    answer, _ = lay.call(lay.stdio_args("noisy", [call("echo", {"k": "v"})]))
    assert outcomes(answer) == ["result"]
    assert json.loads(text_of(answer["responses"][0])) == {"k": "v"}
    notes = [e["text"] for e in lay.transcript()["entries"] if e["dir"] == "note"]
    assert any("skipped notification: notifications/message" in n for n in notes)
    assert any("foreign id" in n and "9999" in n for n in notes)


@needs_tools
def test_non_json_stdout_line_is_reported(lay):
    answer, _ = lay.call(lay.stdio_args("noisy", [LIST]))
    assert "starting up, not json" in answer["stdoutNoise"]
    assert "another stray line" in answer["stdoutNoise"]
    assert outcomes(answer) == ["result"]


@needs_tools
def test_hanging_server_times_out_and_is_stopped(lay):
    answer, _ = lay.call(lay.stdio_args("hang", [call("echo", {}), call("echo", {}), call("echo", {})],
                                        timeout="1"))
    assert outcomes(answer) == ["result", "timeout", "not-sent"]
    assert lay.temp_roots() == [] and lay.processes() == []


@needs_tools
def test_a_server_that_ignores_sigterm_is_killed(lay):
    answer, _ = lay.call(lay.stdio_args("stubborn", [call("echo", {}), call("echo", {})], timeout="1"))
    assert outcomes(answer) == ["result", "timeout"]
    assert lay.temp_roots() == [] and lay.processes() == []


@needs_tools
def test_server_exit_leaves_later_requests_not_sent(lay):
    answer, _ = lay.call(lay.stdio_args("exits", [call("echo", {}), call("echo", {}), call("echo", {})]))
    assert outcomes(answer) == ["result", "server-exit", "not-sent"]
    assert "exited" in answer["responses"][1]["detail"]
    assert lay.processes() == []


@needs_tools
def test_tool_error_and_protocol_error_are_told_apart(lay):
    answer, _ = lay.call(lay.stdio_args("legacy", [
        call("boom", {}), call("no_such_tool", {}), call("echo", [1, "two"], with_args=True),
    ]))
    assert outcomes(answer) == ["tool-error", "protocol-error", "result"]
    assert answer["responses"][1]["error"]["code"] == -32602
    assert "Unknown tool" in answer["responses"][1]["error"]["message"]
    # a non-object argument reaches the server unchanged
    assert json.loads(text_of(answer["responses"][2])) == [1, "two"]


@needs_tools
def test_server_starts_in_workdir_scrubbed_in_its_own_group(lay):
    answer, _ = lay.call(lay.stdio_args("legacy", [call("whoami", {})]))
    info = json.loads(text_of(answer["responses"][0]))
    assert info["cwd"] == os.path.realpath(lay.work)
    assert os.path.basename(os.path.dirname(info["home"])).startswith("aimi-usage-")
    assert os.path.dirname(os.path.dirname(info["home"])) == os.path.realpath(lay.tmp)
    assert info["planted"] is None
    assert info["pgid"] == info["pid"] == answer["pid"]
    assert info["records"] == 1  # usage_proc.spawn wrote <evidence>/processes/<pid>.json
    time.sleep(0.2)
    with pytest.raises(ProcessLookupError):
        os.killpg(info["pgid"], 0)
    assert lay.temp_roots() == [] and lay.processes() == []


@needs_tools
def test_pass_hands_named_variables_to_the_server_without_printing_them(lay):
    secret = "/var/data/planted-db-path-value"
    env_file = lay.write(".aimi/agent.env", "APP_DB_PATH=%s\nOTHER=not-passed\n" % secret)
    args = lay.stdio_args("legacy", [call("whoami", {}), call("envdump", {})],
                          "--env-file", env_file, "--pass", "APP_DB_PATH")
    answer, out = lay.call(args)
    info = json.loads(text_of(answer["responses"][0]))
    assert info["passed_len"] == len(secret)
    # the server echoed the value back; the client still wrote none of it
    assert secret not in out.stdout and secret not in out.stderr
    with open(answer["transcript"]) as fh:
        assert secret not in fh.read()
    assert "[REDACTED]" in text_of(answer["responses"][1])


@needs_tools
def test_pass_is_refused_for_a_url_and_for_a_name_not_in_the_file(lay):
    env_file = lay.write(".aimi/agent.env", "APP_DB_PATH=x1234\n")
    out = lay.cli(*lay.url_args("http://127.0.0.1:1/mcp", [LIST], "--pass", "APP_DB_PATH", "--env-file", env_file))
    assert out.returncode == 1 and "--pass and --env-file apply to --command only" in out.stderr
    out = lay.cli(*lay.stdio_args("legacy", [LIST], "--env-file", env_file, "--pass", "MISSING_ONE"))
    assert out.returncode == 1 and "--pass MISSING_ONE is not in the env file" in out.stderr
    out = lay.cli(*lay.stdio_args("legacy", [LIST], "--env-file", env_file, "--pass", "HOME"))
    assert out.returncode == 1 and "reserved" in out.stderr
    assert lay.temp_roots() == []


@needs_tools
def test_transcript_and_answer_redact_planted_tokens(lay):
    # the token rides in a tool argument too, so the request side is covered
    args = lay.stdio_args("legacy", [
        call("leak", {"authorization": PLANTED["field"], "note": PLANTED["sk"], "jwt": PLANTED["jwt"],
                      "header_line": PLANTED["bearer"]}),
    ], server_args=PLANTED["sk"])
    answer, out = lay.call(args)
    with open(answer["transcript"]) as fh:
        saved = fh.read()
    for needle in (PLANTED["sk"], PLANTED["jwt"], PLANTED["field"], PLANTED["bearer"].split()[1]):
        assert needle not in out.stdout, needle
        assert needle not in saved, needle
    assert "[REDACTED]" in saved and "[REDACTED]" in out.stdout
    assert answer["responses"][0]["result"]["structuredContent"]["api_key"] == "[REDACTED]"
    assert answer["responses"][0]["result"]["structuredContent"]["fine"] == 1


def test_redact_unit_rules():
    doc = {
        "Authorization": "Bearer abcdefghij", "x-api-key": {"nested": 1}, "Set-Cookie": "a=b",
        "plain": "use Bearer abcdefghijkl and ghp_abcdefghijklmnopqrstu now",
        "list": [{"password": 1}, "AKIAABCDEFGHIJKLMNOP"], "n": 5,
    }
    out = mcp_client.redact(doc, secrets=("hunter22",))
    assert out["Authorization"] == out["x-api-key"] == out["Set-Cookie"] == "[REDACTED]"
    assert out["plain"] == "use [REDACTED] and [REDACTED] now"
    assert out["list"] == [{"password": "[REDACTED]"}, "[REDACTED]"] and out["n"] == 5
    assert mcp_client.redact("pw hunter22 end", secrets=("hunter22",)) == "pw [REDACTED] end"
    assert doc["Authorization"] == "Bearer abcdefghij"  # the original is untouched


# --------------------------------------------------------------------------
# loopback HTTP
# --------------------------------------------------------------------------

class FakeHttp:
    """A loopback MCP endpoint. era: legacy | modern; body: json | sse;
    session: whether the legacy initialize response issues Mcp-Session-Id."""

    def __init__(self, era, body, session=False):
        outer = self
        self.era, self.body, self.session = era, body, session
        self.seen = []
        self.sid = "sess-planted-0001"

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                msg = json.loads(raw or b"{}")
                outer.seen.append({"headers": {k.lower(): v for k, v in self.headers.items()}, "message": msg})
                outer.handle(self, msg)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/mcp" % self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def _send(self, h, status, payload=None, headers=None, sse=False, raw=None):
        h.send_response(status)
        for k, v in (headers or {}).items():
            h.send_header(k, v)
        if raw is not None:
            h.send_header("Content-Type", "text/plain")
            h.end_headers()
            h.wfile.write(raw)
            return
        if payload is None:
            h.send_header("Content-Length", "0")
            h.end_headers()
            return
        if sse:
            h.send_header("Content-Type", "text/event-stream")
            h.end_headers()
            h.wfile.write(b": keep-alive\n\n")
            h.wfile.write(b"id: 1\ndata:\n\n")
            note = {"jsonrpc": "2.0", "method": "notifications/progress", "params": {"progress": 1}}
            h.wfile.write(("data: %s\n\n" % json.dumps(note)).encode())
            foreign = {"jsonrpc": "2.0", "id": 4242, "result": {}}
            h.wfile.write(("data: %s\n\n" % json.dumps(foreign)).encode())
            body = json.dumps(payload)
            h.wfile.write(("event: message\ndata: %s\n\n" % body).encode())
            h.wfile.flush()
            return
        data = json.dumps(payload).encode()
        h.send_header("Content-Type", "application/json")
        h.send_header("Content-Length", str(len(data)))
        h.end_headers()
        h.wfile.write(data)

    def handle(self, h, msg):
        method, i = msg.get("method"), msg.get("id")
        extra = {"X-Api-Key": PLANTED["header"], "Set-Cookie": "sid=%s" % PLANTED["header"]}
        sse = self.body == "sse"
        if self.era == "modern":
            if "mcp-protocol-version" not in {k.lower() for k in h.headers.keys()}:
                return self._send(h, 400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32020, "message": "Header mismatch"}})
            if method == "server/discover":
                result = {"resultType": "complete", "supportedVersions": ["2026-07-28"]}
            elif method == "tools/list":
                result = {"resultType": "complete", "tools": [{"name": "echo"}]}
            else:
                result = {"resultType": "complete", "content": [{"type": "text", "text": json.dumps(msg["params"].get("arguments"))}]}
            hdr = dict(extra, **{"MCP-Session-Id": "must-never-be-echoed"})
            return self._send(h, 200, {"jsonrpc": "2.0", "id": i, "result": result}, hdr, sse=sse)
        # legacy
        if method == "server/discover":
            return self._send(h, 400, raw=b"Bad Request")
        if method == "initialize":
            hdr = dict(extra)
            if self.session:
                hdr["MCP-Session-Id"] = self.sid
            result = {"protocolVersion": msg["params"]["protocolVersion"], "capabilities": {}}
            return self._send(h, 200, {"jsonrpc": "2.0", "id": i, "result": result}, hdr, sse=sse)
        if method == "notifications/initialized":
            return self._send(h, 202)
        if self.session and h.headers.get("MCP-Session-Id") != self.sid:
            return self._send(h, 400, raw=b"missing session")
        if method == "tools/list":
            result = {"tools": [{"name": "echo"}]}
        else:
            result = {"content": [{"type": "text", "text": json.dumps(msg["params"].get("arguments"))}]}
        return self._send(h, 200, {"jsonrpc": "2.0", "id": i, "result": result}, dict(extra), sse=sse)


@pytest.fixture
def http_server():
    made = []

    def make(era, body, session=False):
        server = FakeHttp(era, body, session)
        made.append(server)
        return server

    yield make
    for server in made:
        server.close()


@needs_tools
def test_http_legacy_era_json_body_carries_issued_session_id(lay, http_server):
    server = http_server("legacy", "json", session=True)
    answer, _ = lay.call(lay.url_args(server.url, [LIST, call("echo", {"x": 2})]))
    assert answer["era"] == "legacy" and answer["transport"] == "http" and answer["pid"] is None
    assert outcomes(answer) == ["result", "result"]
    by_method = {}
    for seen in server.seen:
        by_method.setdefault(seen["message"].get("method"), []).append(seen["headers"])
    assert "accept" in by_method["server/discover"][0]
    assert by_method["initialize"][0]["accept"] == "application/json, text/event-stream"
    assert "mcp-session-id" not in by_method["initialize"][0]
    assert "mcp-protocol-version" not in by_method["initialize"][0]
    for method in ("notifications/initialized", "tools/list", "tools/call"):
        assert by_method[method][0]["mcp-session-id"] == server.sid
        assert by_method[method][0]["mcp-protocol-version"] == mcp_client.LEGACY_VERSION
    assert lay.processes() == [] and lay.temp_roots() == []


@needs_tools
def test_http_legacy_session_header_is_never_invented(lay, http_server):
    server = http_server("legacy", "json", session=False)
    answer, _ = lay.call(lay.url_args(server.url, [LIST]))
    assert outcomes(answer) == ["result"]
    assert all("mcp-session-id" not in s["headers"] for s in server.seen)


@needs_tools
def test_http_modern_era_sse_body_sends_no_session_id(lay, http_server):
    server = http_server("modern", "sse")
    answer, _ = lay.call(lay.url_args(server.url, [LIST, call("echo", {"x": 3})]))
    assert answer["era"] == "modern" and answer["protocolVersion"] == "2026-07-28"
    assert outcomes(answer) == ["result", "result"]
    assert json.loads(text_of(answer["responses"][1])) == {"x": 3}
    assert all("mcp-session-id" not in s["headers"] for s in server.seen)
    last = server.seen[-1]["headers"]
    assert last["mcp-protocol-version"] == "2026-07-28"
    assert last["mcp-method"] == "tools/call" and last["mcp-name"] == "echo"
    notes = [e["text"] for e in lay.transcript()["entries"] if e["dir"] == "note"]
    assert any("skipped notification: notifications/progress" in n for n in notes)
    assert any("foreign id" in n and "4242" in n for n in notes)
    assert not any(s["message"].get("method") == "initialize" for s in server.seen)


@needs_tools
def test_http_modern_era_json_body(lay, http_server):
    server = http_server("modern", "json")
    answer, _ = lay.call(lay.url_args(server.url, [call("echo", "text", with_args=True)]))
    assert answer["era"] == "modern" and outcomes(answer) == ["result"]
    assert json.loads(text_of(answer["responses"][0])) == "text"


@needs_tools
def test_http_headers_are_redacted(lay, http_server):
    server = http_server("modern", "json")
    answer, out = lay.call(lay.url_args(server.url, [LIST]))
    with open(answer["transcript"]) as fh:
        saved = fh.read()
    assert PLANTED["header"] not in saved and PLANTED["header"] not in out.stdout
    headers = [e["headers"] for e in lay.transcript()["entries"] if e["dir"] == "recv" and "headers" in e]
    assert headers and all(h.get("x-api-key") == "[REDACTED]" and h.get("set-cookie") == "[REDACTED]" for h in headers)


@needs_tools
def test_http_unreachable_server_is_an_answer(lay):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    answer, _ = lay.call(lay.url_args("http://127.0.0.1:%d/mcp" % port, [LIST, LIST]))
    assert outcomes(answer) == ["server-exit", "not-sent"]
    assert "could not reach" in answer["responses"][0]["detail"]


# --------------------------------------------------------------------------
# refusals
# --------------------------------------------------------------------------

@needs_tools
def test_non_loopback_url_is_refused_without_contacting_it(lay):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    listener.settimeout(0.5)
    port = listener.getsockname()[1]
    try:
        for url, host in ((f"http://127.0.0.2:{port}/mcp", "127.0.0.2"),
                          ("http://example.com/mcp", "example.com"),
                          (f"http://user:pw@127.0.0.1:{port}/mcp", "127.0.0.1")):
            out = lay.cli(*lay.url_args(url, [LIST]))
            assert out.returncode == 1, url
            assert "mcp-call" in out.stderr and host in out.stderr and "loopback" in out.stderr
        out = lay.cli(*lay.url_args("ftp://127.0.0.1/mcp", [LIST]))
        assert out.returncode == 1 and "scheme ftp" in out.stderr
        with pytest.raises(socket.timeout):
            listener.accept()
    finally:
        listener.close()
    assert not os.path.exists(os.path.join(lay.evidence, "transcripts"))


@needs_tools
def test_bad_invocations_are_refused_by_name(lay):
    good = lay.requests([LIST])
    base = ["mcp-call", "--evidence-dir", lay.evidence]
    cmd = "python3 server.py legacy"
    outside = tempfile.mkdtemp()
    try:
        outside_req = os.path.join(outside, "r.json")
        with open(outside_req, "w") as fh:
            fh.write("[]")
        cases = [
            (base + ["--command", cmd, "--workdir", lay.work], "--input is required"),
            (["mcp-call", "--command", cmd, "--workdir", lay.work, "--input", good], "--evidence-dir is required"),
            (base + ["--input", good], "one of --command or --url is required"),
            (base + ["--command", cmd, "--workdir", lay.work, "--url", "http://127.0.0.1:1/", "--input", good],
             "mutually exclusive"),
            (base + ["--command", cmd, "--input", good], "--workdir is required with --command"),
            (base + ["--command", cmd, "--workdir", "work", "--input", good], "absolute"),
            (base + ["--command", cmd, "--workdir", os.path.join(lay.work, "nope"), "--input", good],
             "not a directory inside the project"),
            (base + ["--command", cmd, "--workdir", outside, "--input", good], "escapes the project"),
            (["mcp-call", "--evidence-dir", outside, "--command", cmd, "--workdir", lay.work, "--input", good],
             "escapes the project"),
            (base + ["--command", cmd, "--workdir", lay.work, "--input", outside_req], "escapes the project"),
            (base + ["--command", cmd, "--workdir", lay.work, "--input", good, "--label", "../evil"], "--label must match"),
            (base + ["--command", cmd, "--workdir", lay.work, "--input", good, "--label", "-x"], "--label must match"),
            (base + ["--command", cmd, "--workdir", lay.work, "--input", good, "--timeout", "0"], "--timeout must be"),
            (base + ["--command", cmd, "--workdir", lay.work, "--input", good, "--timeout", "121"], "--timeout must be"),
            (base + ["--command", cmd, "--workdir", lay.work, "--input", good, "--timeout", "abc"], "--timeout must be"),
            (base + ["--command", "python3 server.py legacy; id", "--workdir", lay.work, "--input", good],
             "not a plain command"),
            (base + ["--command", "no-such-binary-xyz", "--workdir", lay.work, "--input", good], "not on PATH"),
            (base + ["--command", cmd, "--workdir", lay.work, "--input", good, "--bogus", "1"], "unknown flag: --bogus"),
            (base + ["--command"], "--command requires a value"),
        ]
        for args, expected in cases:
            out = lay.cli(*args)
            assert out.returncode == 1, (args, out.stdout)
            assert "mcp-call" in out.stderr and expected in out.stderr, (args, out.stderr)
    finally:
        shutil.rmtree(outside, ignore_errors=True)
    assert lay.temp_roots() == [] and lay.processes() == []


@needs_tools
def test_mcp_call_refuses_without_python3(lay):
    stub = os.path.join(os.path.dirname(lay.root), "nopy")
    os.makedirs(stub)
    for tool in ("bash", "env", "dirname", "basename", "realpath", "readlink", "cat", "grep", "egrep", "sed",
                 "awk", "git", "jq", "cut", "tr", "sort", "head", "tail", "mktemp", "rm", "ls", "uname",
                 "date", "wc", "mkdir", "pwd", "id", "sleep", "find", "xargs", "tee", "uniq", "touch", "cp", "mv"):
        found = shutil.which(tool)
        if found:
            os.symlink(found, os.path.join(stub, tool))
    env = dict(lay.env, PATH=stub)
    assert shutil.which("python3", path=stub) is None
    args = lay.stdio_args("legacy", [LIST])
    out = subprocess.run([CLI, *args], cwd=lay.root, env=env, text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    assert out.returncode == 1 and "python3 is required" in out.stderr
    assert out.stdout == "" and lay.temp_roots() == []
    assert not os.path.exists(os.path.join(lay.evidence, "transcripts"))


@needs_tools
@pytest.mark.parametrize("payload,expected", [
    ("not json", "not valid JSON"),
    ("{}", "must be a JSON array"),
    ("[]", "1 to 60 requests"),
    (json.dumps([{"method": "tools/list"}] * 61), "1 to 60 requests"),
    ("[1]", "request 0 is not an object"),
    ('[{"method":"resources/list"}]', "method \"resources/list\" is not allowed"),
    ('[{"method":"tools/call"}]', "the tool name must match"),
    ('[{"method":"tools/call","name":"has space"}]', "the tool name must match"),
    ('[{"method":"tools/call","name":"%s"}]' % ("a" * 65), "the tool name must match"),
    ('[{"method":"tools/list","name":"x"}]', "does not take name"),
    ('[{"method":"tools/call","name":"x","extra":1}]', "does not take extra"),
])
def test_invalid_request_arrays_are_refused(lay, payload, expected):
    path = lay.write(".aimi/bad.json", payload)
    out = lay.cli("mcp-call", "--evidence-dir", lay.evidence, "--command", "python3 server.py legacy",
                  "--workdir", lay.work, "--input", path)
    assert out.returncode == 1 and expected in out.stderr and "mcp-call" in out.stderr
    assert lay.temp_roots() == []


@needs_tools
def test_an_existing_transcript_is_refused_and_not_overwritten(lay):
    args = lay.stdio_args("legacy", [LIST])
    first, _ = lay.call(args)
    with open(first["transcript"]) as fh:
        before = fh.read()
    out = lay.cli(*lay.stdio_args("legacy", [LIST, LIST]))
    assert out.returncode == 1 and "already exists" in out.stderr
    with open(first["transcript"]) as fh:
        assert fh.read() == before
    assert lay.temp_roots() == []


def test_parse_requests_keeps_arguments_verbatim():
    got = mcp_client.parse_requests(json.dumps([
        {"method": "tools/call", "name": "a.b-c_9", "arguments": [1, None, "x"]},
        {"method": "tools/call", "name": "n", "arguments": None},
        {"method": "tools/call", "name": "m"},
        {"method": "tools/list"},
    ]))
    assert got[0]["arguments"] == [1, None, "x"]
    assert "arguments" in got[1] and got[1]["arguments"] is None
    assert "arguments" not in got[2]
    assert got[3] == {"method": "tools/list"}


# --------------------------------------------------------------------------
# help, dispatch, hook list
# --------------------------------------------------------------------------

def test_mcp_call_is_listed_in_help_and_dispatched():
    out = subprocess.run([CLI, "help"], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert "    mcp-call --evidence-dir" in out.stdout
    with open(CLI) as fh:
        text = fh.read()
    assert 'mcp-call) shift; cmd_mcp_call "$@" ;;' in text
    assert "\ncmd_mcp_call() {" in text
    hook_test = os.path.join(os.path.dirname(SCRIPTS), "hooks", "tests", "test_auto_approve_cli.py")
    with open(hook_test) as fh:
        assert '"mcp-call ' in fh.read()
    with open(os.path.join(os.path.dirname(SCRIPTS), "hooks", "auto-approve-cli.sh")) as fh:
        assert "mcp-call" not in fh.read()
