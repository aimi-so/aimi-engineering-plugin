"""Tests for scripts/usage_recipe.py, the module behind `usage-recipe-record` and `usage-recipe-get`.

Document rules are driven through `main`; the CLI wiring, the lock race and the
python3-less refusal go through aimi-cli.sh as a subprocess. Every fixture is a
tempfile root outside the repository.
"""

import json
import os
import subprocess
import sys
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
sys.path.insert(0, SCRIPTS)

import usage_recipe as U  # noqa: E402

CLI = os.path.join(SCRIPTS, "aimi-cli.sh")
BASE = ["--serve", "npm run dev", "--ready", "/"]


@pytest.fixture
def root():
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, ".aimi"))
        yield tmp


def cfg(root):
    return os.path.join(root, ".aimi", "config.json")


def rec(root, *flags, project="."):
    return U.main(["usage_recipe.py", "record", "--config", cfg(root), "--project", project, *flags])


def get(root, project="."):
    return U.main(["usage_recipe.py", "get", "--config", cfg(root), "--project", project])


def load(root):
    with open(cfg(root)) as fh:
        return json.load(fh)


def raw(root):
    with open(cfg(root), "rb") as fh:
        return fh.read()


def test_record_and_get_full_recipe(root, capsys):
    flags = ["--setup", "make deps", "--setup", "make db", "--serve", "npm run dev", "--port", "3000",
             "--ready", "http://localhost:3000/health", "--login", "manual", "--login-url", "/login",
             "--browser", "chrome", "--cleanup", "make down", "--cleanup", "make clean",
             "--external-services", "stripe is stubbed"]
    assert rec(root, *flags) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "recorded"
    assert get(root) == 0
    out = json.loads(capsys.readouterr().out)
    assert out == {"status": "recorded", "project": ".", "recipe": {
        "setup": ["make deps", "make db"], "serve": "npm run dev", "port": 3000,
        "ready": "http://localhost:3000/health", "login": {"method": "manual", "url": "/login"},
        "browser": "chrome", "cleanup": ["make down", "make clean"],
        "externalServices": "stripe is stubbed"}}


def test_only_supplied_fields_and_no_defaults(root, capsys):
    assert rec(root, *BASE) == 0
    capsys.readouterr()
    assert load(root)["usage"]["recipe"]["."] == {"serve": "npm run dev", "ready": "/"}


def test_cli_only_recipe(root):
    assert rec(root, "--cli", "mytool run") == 0
    assert load(root)["usage"]["recipe"]["."] == {"cli": "mytool run"}


def test_absent_key_exit_zero(root, capsys):
    assert get(root) == 0
    assert json.loads(capsys.readouterr().out) == {"status": "absent", "recipe": None}
    rec(root, *BASE)
    capsys.readouterr()
    assert get(root, "other") == 0
    assert json.loads(capsys.readouterr().out) == {"status": "absent", "recipe": None}


@pytest.mark.parametrize("cmd", ["a;b", "a|b", "a&b", "a$b", "a<b", "a>b", "a`b`", "a\nb", "x" * 513, "  "])
@pytest.mark.parametrize("flag", ["--serve", "--cli", "--setup", "--cleanup"])
def test_unsafe_commands_refused_config_absent(root, flag, cmd, capsys):
    flags = [flag, cmd] + ([] if flag == "--serve" else ["--cli", "ok"])
    if flag == "--serve":
        flags += ["--ready", "/"]
    assert rec(root, *flags) == 1
    err = capsys.readouterr().err
    assert "Error: usage-recipe-record:" in err and flag in err
    assert not os.path.exists(cfg(root))


def test_step_refusal_names_the_step(root, capsys):
    assert rec(root, *BASE, "--setup", "ok", "--setup", "a;b") == 1
    assert "--setup step 2" in capsys.readouterr().err


def test_step_limits(root):
    ok = [x for i in range(20) for x in ("--setup", "s%d" % i)]
    assert rec(root, *BASE, *ok) == 0
    assert rec(root, *BASE, *ok, "--setup", "one more") == 1
    over = [x for i in range(21) for x in ("--cleanup", "c%d" % i)]
    assert rec(root, *BASE, *over, project="p2") == 1


@pytest.mark.parametrize("port", ["1023", "65536", "abc", "-1", "80.5", ""])
def test_bad_port(root, port):
    assert rec(root, *BASE, "--port", port) == 1
    assert not os.path.exists(cfg(root))


@pytest.mark.parametrize("port", ["1024", "65535"])
def test_port_bounds_accepted(root, port):
    assert rec(root, *BASE, "--port", port) == 0


@pytest.mark.parametrize("url", [
    "http://evil.com/", "https://example.org", "http://user:pw@localhost/", "http://localhost@evil.com/",
    "ftp://localhost/", "//evil.com/x", "relative", "http://localhost:abc/", "/a b", "/a\\b", "http://0.0.0.0/",
    "http://127.0.0.2:3000/", "http://u@localhost:3000/", "ws://localhost:3000/", "http://localhost.:3000/",
])
@pytest.mark.parametrize("flag", ["--ready", "--login-url"])
def test_non_loopback_refused(root, flag, url, capsys):
    flags = ["--serve", "x", "--ready", "/"] if flag == "--login-url" else ["--serve", "x"]
    flags += ["--login", "manual"] if flag == "--login-url" else []
    flags += [flag, url] if flag == "--login-url" else ["--ready", url]
    if flag == "--ready":
        flags = ["--serve", "x", "--ready", url]
    assert rec(root, *flags) == 1
    assert not os.path.exists(cfg(root))


@pytest.mark.parametrize("url", ["/", "/health", "http://localhost:3000/", "https://127.0.0.1/x", "http://[::1]:8080/ok"])
def test_loopback_accepted(root, url):
    assert rec(root, "--serve", "x", "--ready", url) == 0


def test_host_named_in_refusal(root, capsys):
    rec(root, "--serve", "x", "--ready", "http://evil.com/")
    assert "evil.com" in capsys.readouterr().err


def test_login_browser_external_rules(root):
    assert rec(root, *BASE, "--login", "none") == 0
    assert rec(root, *BASE, "--login", "oauth") == 1
    assert rec(root, *BASE, "--login", "manual") == 1
    assert rec(root, *BASE, "--login", "none", "--login-url", "/l") == 1
    assert rec(root, *BASE, "--login-url", "/l") == 1
    assert rec(root, *BASE, "--browser", "firefox") == 1
    assert rec(root, *BASE, "--browser", "agent-browser") == 0
    assert rec(root, *BASE, "--external-services", "x" * 501) == 1
    assert rec(root, *BASE, "--external-services", "a\x01b") == 1
    assert rec(root, *BASE, "--external-services", "x" * 500) == 0


def test_cross_field_rules(root):
    assert rec(root) == 1
    assert rec(root, "--ready", "/") == 1
    assert rec(root, "--serve", "x") == 1
    for extra in (["--port", "3000"], ["--ready", "/"], ["--login", "none"], ["--browser", "chrome"]):
        assert rec(root, "--cli", "tool", *extra) == 1
    assert not os.path.exists(cfg(root))


def test_duplicate_single_flag_refused(root, capsys):
    assert rec(root, *BASE, "--serve", "other") == 1
    assert "more than once" in capsys.readouterr().err
    assert rec(root, *BASE, "--port", "3000", "--port", "3001") == 1


def test_replace_whole_and_unchanged(root, capsys):
    rec(root, *BASE, "--browser", "chrome")
    capsys.readouterr()
    before = os.stat(cfg(root)).st_mtime_ns
    rec(root, *BASE, "--browser", "chrome")
    assert json.loads(capsys.readouterr().out)["status"] == "unchanged"
    assert os.stat(cfg(root)).st_mtime_ns == before
    rec(root, "--cli", "tool")
    assert load(root)["usage"]["recipe"]["."] == {"cli": "tool"}


def test_other_keys_order_and_deps_survive(root):
    with open(cfg(root), "w") as fh:
        json.dump({"z": 1, "dependencies": {"install": {".": "make"}}, "a": 3}, fh)
    assert rec(root, *BASE) == 0
    doc = load(root)
    assert list(doc) == ["z", "dependencies", "a", "usage"]
    assert doc["dependencies"] == {"install": {".": "make"}}


@pytest.mark.parametrize("text", ["not json", "[1]", '{"usage": 3}', '{"usage": {"recipe": []}}'])
def test_bad_config_refused_byte_identical(root, text):
    with open(cfg(root), "w") as fh:
        fh.write(text)
    assert rec(root, *BASE) == 1
    assert raw(root) == text.encode()


def test_tracked_config(root, capsys):
    subprocess.run(["git", "init", "-q", root], check=True)
    with open(cfg(root), "w") as fh:
        fh.write('{"usage": {"recipe": {".": {"serve": "x", "ready": "/"}}}}\n')
    subprocess.run(["git", "-C", root, "add", "-f", ".aimi/config.json"], check=True)
    before = raw(root)
    assert rec(root, *BASE) == 1
    assert "tracked by git" in capsys.readouterr().err
    assert raw(root) == before
    assert get(root) == 0
    assert json.loads(capsys.readouterr().out) == {"status": "untrusted", "recipe": None}


@pytest.mark.parametrize("entry", [
    {"serve": "a;b", "ready": "/"},
    {"serve": "x"},
    {"serve": "x", "ready": "http://evil.com/"},
    {"serve": "x", "ready": "/", "port": 80},
    {"serve": "x", "ready": "/", "bogus": 1},
    {"cli": "x", "browser": "chrome"},
    "string",
])
def test_get_refuses_hand_edited_entry(root, entry, capsys):
    with open(cfg(root), "w") as fh:
        json.dump({"usage": {"recipe": {".": entry}}}, fh)
    assert get(root) == 1
    cap = capsys.readouterr()
    assert cap.out == "" and "Error: usage-recipe-get:" in cap.err


def test_usage_exit_two():
    assert U.main(["usage_recipe.py"]) == 2


def run(root, *args, **kw):
    return subprocess.run([CLI, *args], cwd=root, capture_output=True, text=True, **kw)


def test_cli_roundtrip_from_subdirectory(root):
    sub = os.path.join(root, "sub")
    os.makedirs(sub)
    r = subprocess.run([CLI, "usage-recipe-record", "--project", ".", *BASE], cwd=sub, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    g = subprocess.run([CLI, "usage-recipe-get", "--project", "."], cwd=sub, capture_output=True, text=True)
    assert json.loads(g.stdout)["recipe"] == {"serve": "npm run dev", "ready": "/"}


def test_cli_unknown_flag_and_help(root):
    assert run(root, "usage-recipe-get", "--project", ".", "--serve", "x").returncode == 1
    assert run(root, "usage-recipe-record", "--bogus", "x").returncode == 1
    h = run(root, "help").stdout
    assert "usage-recipe-record" in h and "usage-recipe-get" in h


def test_lock_race_with_each_other_and_deps(root):
    procs = [subprocess.Popen([CLI, "usage-recipe-record", "--project", "k%d" % i, *BASE], cwd=root,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for i in range(6)]
    procs += [subprocess.Popen([CLI, "deps-recipe-record", "--project", "d%d" % i, "--command", "make"], cwd=root,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for i in range(6)]
    assert [p.wait() for p in procs] == [0] * 12
    doc = load(root)
    assert sorted(doc["usage"]["recipe"]) == ["k%d" % i for i in range(6)]
    assert sorted(doc["dependencies"]["install"]) == ["d%d" % i for i in range(6)]
    assert [n for n in os.listdir(os.path.join(root, ".aimi")) if n.endswith(".tmp")] == []


def test_refuses_without_python3(root):
    bindir = tempfile.mkdtemp()
    for tool in ("bash", "dirname", "cat", "env", "sed", "mkdir", "pwd", "readlink", "ls", "jq", "grep", "awk", "tr", "sort", "head", "tail", "date", "mktemp", "git", "cut", "wc", "basename", "rm", "uname", "id", "tee", "xargs", "find", "stat"):
        for d in ("/usr/bin", "/bin"):
            p = os.path.join(d, tool)
            if os.path.exists(p):
                os.symlink(p, os.path.join(bindir, tool))
                break
    env = dict(os.environ, PATH=bindir)
    for verb in ("usage-recipe-record", "usage-recipe-get"):
        r = subprocess.run(["/bin/bash", CLI, verb, "--project", ".", *(BASE if verb.endswith("record") else [])],
                           cwd=root, capture_output=True, text=True, env=env)
        assert r.returncode == 1
        assert "python3" in r.stderr
    assert not os.path.exists(cfg(root))


@pytest.mark.parametrize("url,schemes,ok", [
    ("http://localhost", None, True),
    ("https://127.0.0.1:8443/x?y#z", None, True),
    ("http://[::1]:3000", None, True),
    ("http://127.0.0.2:3000", None, False),
    ("http://u@localhost:3000", None, False),
    ("http://localhost:99999", None, False),
    ("http://local host", None, False),
    ("ws://localhost:3000", None, False),
    ("ws://localhost:3000", ("ws",), True),
    ("wss://[::1]", U.WEB_SCHEMES + U.SOCKET_SCHEMES, True),
    ("ws://127.0.0.2", U.WEB_SCHEMES + U.SOCKET_SCHEMES, False),
    ("/relative", None, False),
    (None, None, False),
])
def test_is_loopback_origin_is_the_one_rule(url, schemes, ok):
    args = (url,) if schemes is None else (url, schemes)
    assert U.is_loopback_origin(*args) is ok


# ---- usage-recipe-sources ----


def _touch(base, rel, text=""):
    path = os.path.join(base, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


def _sources(root, *projects):
    args = []
    for p in projects:
        args += ["--project", p]
    return U.main(["usage_recipe.py", "sources", "--aimi-root", root, *args])


def _src_out(root, capsys, *projects):
    capsys.readouterr()
    assert _sources(root, *projects) == 0
    return json.loads(capsys.readouterr().out)


def test_sources_two_repositories_in_order_and_kind_order(root, capsys):
    _touch(root, "web/README.md")
    _touch(root, "web/CONTRIBUTING.md")
    _touch(root, "web/CLAUDE.md")
    _touch(root, "web/AGENTS.md")
    _touch(root, "web/Makefile")
    _touch(root, "web/justfile")
    _touch(root, "web/docker-compose.yml")
    _touch(root, "web/.devcontainer/devcontainer.json")
    _touch(root, "web/.github/workflows/b.yaml")
    _touch(root, "web/.github/workflows/a.yml")
    _touch(root, "web/.github/workflows/notes.txt")
    _touch(root, "web/package.json", json.dumps({"scripts": {"dev": "x"}}))
    os.makedirs(os.path.join(root, "api"))
    out = _src_out(root, capsys, "web", "api")
    assert [r["project"] for r in out["repositories"]] == ["web", "api"]
    assert out["repositories"][1]["sources"] == []
    kinds = [s["kind"] for s in out["repositories"][0]["sources"]]
    assert kinds == ["readme", "contributing", "claude-md", "agents-md", "makefile", "justfile",
                     "package-scripts", "compose", "devcontainer", "workflow", "workflow"]
    wf = [s["path"] for s in out["repositories"][0]["sources"] if s["kind"] == "workflow"]
    assert wf == [".github/workflows/a.yml", ".github/workflows/b.yaml"]


def test_sources_prints_no_content(root, capsys):
    _touch(root, "r/README.md", "SECRET-CONTENT-123")
    _touch(root, "r/package.json", json.dumps({"scripts": {"dev": "SECRET-CONTENT-123"}}))
    capsys.readouterr()
    assert _sources(root, "r") == 0
    assert "SECRET-CONTENT-123" not in capsys.readouterr().out


def test_sources_package_json_without_scripts_or_malformed_is_no_source(root, capsys):
    _touch(root, "a/package.json", json.dumps({"name": "x"}))
    _touch(root, "b/package.json", "{not json")
    out = _src_out(root, capsys, "a", "b")
    assert [r["sources"] for r in out["repositories"]] == [[], []]


def test_sources_workspaces_array_and_packages_object(root, capsys):
    _touch(root, "a/package.json", json.dumps({"workspaces": ["pkgs/*"]}))
    _touch(root, "a/pkgs/x/package.json", json.dumps({"scripts": {"s": "t"}}))
    _touch(root, "a/pkgs/y/package.json", json.dumps({"name": "noscripts"}))
    _touch(root, "b/package.json", json.dumps({"workspaces": {"packages": ["apps/*"]}}))
    _touch(root, "b/apps/z/package.json", json.dumps({"scripts": {"s": "t"}}))
    out = _src_out(root, capsys, "a", "b")
    assert out["repositories"][0]["sources"] == [{"kind": "package-scripts", "path": "pkgs/x/package.json"}]
    assert out["repositories"][1]["sources"] == [{"kind": "package-scripts", "path": "apps/z/package.json"}]


def test_sources_workspace_absolute_dotdot_and_symlink_escape_are_skipped(root, capsys):
    outside = tempfile.mkdtemp()
    try:
        _touch(outside, "o/package.json", json.dumps({"scripts": {"s": "t"}}))
        _touch(root, "a/package.json", json.dumps({"workspaces": [outside + "/o", "../*", "ok/../../*", "link"]}))
        os.symlink(os.path.join(outside, "o"), os.path.join(root, "a", "link"))
        _touch(root, "a/README.md")
        os.symlink(os.path.join(outside, "o", "package.json"), os.path.join(root, "a", "CONTRIBUTING.md"))
        out = _src_out(root, capsys, "a")
        assert out["repositories"][0]["sources"] == [{"kind": "readme", "path": "README.md"}]
    finally:
        import shutil
        shutil.rmtree(outside, ignore_errors=True)


@pytest.mark.parametrize(
    "projects,text",
    [
        ((), "at least one --project"),
        (("a", "a"), "given more than once"),
        (("../x",), "usage-recipe-sources:"),
        (("missing",), "not a directory inside the layout"),
    ],
)
def test_sources_refusals(root, capsys, projects, text):
    os.makedirs(os.path.join(root, "a"))
    capsys.readouterr()
    assert _sources(root, *projects) == 1
    err = capsys.readouterr().err
    assert err.startswith("Error: usage-recipe-sources: ") and text in err


def _cli_sources(root, *projects):
    args = []
    for p in projects:
        args += ["--project", p]
    return subprocess.run(["bash", CLI, "usage-recipe-sources", *args], cwd=root, capture_output=True, text=True)


def test_sources_cli_is_read_only_and_confines_the_key(root):
    _touch(root, "a/README.md")
    before = sorted(os.listdir(os.path.join(root, ".aimi")))
    res = _cli_sources(root, "a")
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout)["repositories"][0]["sources"] == [{"kind": "readme", "path": "README.md"}]
    assert sorted(os.listdir(os.path.join(root, ".aimi"))) == before
    bad = _cli_sources(root, "../elsewhere")
    assert bad.returncode != 0 and bad.stdout == ""
    assert _cli_sources(root).returncode == 1


# ---- agent channel and simulations ----

CHAN = ["--agent-transport", "stdio", "--agent-entry", "python3 -m app.mcp_server",
        "--agent-state-read", "python3 scripts/dump_state.py"]
FULL_CHAN = CHAN + ["--agent-store", "sqlite file data/dev.db", "--agent-env", "APP_DB_PATH",
                    "--simulation", "send_email=MAIL_SIMULATOR"]
FULL_ENTRY = {
    "agentChannel": {"transport": "stdio", "entry": "python3 -m app.mcp_server",
                     "stateRead": "python3 scripts/dump_state.py", "store": "sqlite file data/dev.db",
                     "env": ["APP_DB_PATH"]},
    "simulations": {"send_email": "MAIL_SIMULATOR"},
}


def test_agent_channel_roundtrip(root, capsys):
    assert rec(root, *FULL_CHAN) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "recorded"
    assert get(root) == 0
    out = json.loads(capsys.readouterr().out)
    assert out == {"status": "recorded", "project": ".", "recipe": FULL_ENTRY}
    assert list(out["recipe"]) == ["agentChannel", "simulations"]
    assert list(out["recipe"]["agentChannel"]) == ["transport", "entry", "stateRead", "store", "env"]


def test_agent_channel_cli_roundtrip(root):
    r = run(root, "usage-recipe-record", "--project", ".", *FULL_CHAN)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["status"] == "recorded"
    g = run(root, "usage-recipe-get", "--project", ".")
    assert g.returncode == 0, g.stderr
    assert json.loads(g.stdout)["recipe"] == FULL_ENTRY
    assert run(root, "usage-recipe-get", "--project", ".", "--agent-only").returncode == 1
    for flag in ("--agent-transport", "--agent-entry", "--agent-state-read", "--agent-store", "--agent-env", "--simulation"):
        assert run(root, "usage-recipe-get", "--project", ".", flag, "x").returncode == 1


def test_agent_channel_key_order_and_no_defaults(root):
    assert rec(root, "--agent-env", "B", "--agent-state-read", "dump", "--agent-entry", "serve-it",
               "--agent-transport", "harness", "--agent-env", "A") == 0
    chan = load(root)["usage"]["recipe"]["."]
    assert chan == {"agentChannel": {"transport": "harness", "entry": "serve-it", "stateRead": "dump", "env": ["B", "A"]}}
    assert list(chan["agentChannel"]) == ["transport", "entry", "stateRead", "env"]
    assert "simulations" not in chan and "store" not in chan["agentChannel"]


def test_agent_channel_transport_entry_rules(root, capsys):
    ok = ["--agent-state-read", "dump"]
    assert rec(root, "--agent-transport", "stdio", "--agent-entry", "a b", *ok) == 0
    assert rec(root, "--agent-transport", "harness", "--agent-entry", "a b", *ok) == 0
    for bad in ("a;b", "a|b", "a&b", "a$b", "a<b", "a>b", "a`b`", "x" * 513):
        assert rec(root, "--agent-transport", "stdio", "--agent-entry", bad, *ok) == 1
        assert rec(root, "--agent-transport", "harness", "--agent-entry", bad, *ok) == 1
    capsys.readouterr()
    assert rec(root, "--agent-transport", "http", "--agent-entry", "http://localhost:8080/mcp", *ok) == 0
    assert rec(root, "--agent-transport", "http", "--agent-entry", "https://[::1]:8443/mcp", *ok) == 0
    capsys.readouterr()
    for bad in ("http://example.com/mcp", "http://u@localhost/", "ftp://localhost/", "/mcp", "python3 -m app", "http://127.0.0.2/"):
        assert rec(root, "--agent-transport", "http", "--agent-entry", bad, *ok) == 1
    assert rec(root, "--agent-transport", "http", "--agent-entry", "http://example.com/mcp", *ok) == 1
    assert "example.com" in capsys.readouterr().err
    assert rec(root, "--agent-transport", "http", "--agent-entry", "http://localhost/x", "--agent-state-read", "a;b") == 1
    assert rec(root, "--agent-transport", "carrier-pigeon", "--agent-entry", "x", *ok) == 1


def test_agent_channel_cross_field_refusals(root, capsys):
    for flags, named in (
        (["--agent-entry", "x"], "--agent-entry"),
        (["--agent-state-read", "x"], "--agent-state-read"),
        (["--agent-store", "x"], "--agent-store"),
        (["--agent-env", "X"], "--agent-env"),
        (["--agent-transport", "stdio"], "--agent-entry"),
        (["--agent-transport", "stdio", "--agent-entry", "x"], "--agent-state-read"),
        (["--agent-transport", "stdio", "--agent-state-read", "x"], "--agent-entry"),
    ):
        assert rec(root, *flags) == 1, flags
        assert named in capsys.readouterr().err
    assert rec(root, "--agent-transport", "stdio", "--agent-entry", "x", "--agent-state-read", "y",
               "--agent-transport", "http") == 1
    assert "more than once" in capsys.readouterr().err
    assert not os.path.exists(cfg(root))


def test_agent_channel_store_and_env_limits(root):
    assert rec(root, *CHAN, "--agent-store", "x" * 200) == 0
    assert rec(root, *CHAN, "--agent-store", "x" * 201) == 1
    assert rec(root, *CHAN, "--agent-store", "  ") == 1
    assert rec(root, *CHAN, "--agent-store", "a\x01b") == 1
    names = [x for i in range(20) for x in ("--agent-env", "N%d" % i)]
    assert rec(root, *CHAN, *names) == 0
    assert rec(root, *CHAN, *names, "--agent-env", "ONE_MORE") == 1
    assert rec(root, *CHAN, "--agent-env", "A", "--agent-env", "A") == 1
    for bad in ("1A", "A-B", "A B", "", "A=B"):
        assert rec(root, *CHAN, "--agent-env", bad) == 1


def test_agent_channel_needed_without_serve_or_cli(root, capsys):
    assert rec(root, "--setup", "make deps") == 1
    err = capsys.readouterr().err
    assert "--serve" in err and "--cli" in err and "--agent-transport" in err
    assert rec(root, "--simulation", "t=X") == 1
    assert "--agent-transport" in capsys.readouterr().err
    assert rec(root, *CHAN, "--port", "3000") == 1
    assert rec(root, *CHAN, "--ready", "/") == 1
    assert rec(root, *CHAN, "--login", "none") == 1
    assert rec(root, *CHAN, "--browser", "chrome") == 1
    assert rec(root, "--serve", "x", *CHAN) == 1
    assert rec(root, "--serve", "x", "--ready", "/", *CHAN) == 0
    assert rec(root, "--cli", "tool", *CHAN, project="p2") == 0
    assert rec(root, "--cli", "tool", "--simulation", "t=X", project="p3") == 0


def test_agent_channel_refusal_leaves_config_byte_identical(root):
    assert rec(root, *BASE) == 0
    before = raw(root)
    for flags in (["--agent-entry", "x"], [*CHAN, "--agent-env", "1bad"], ["--simulation", "noequals"],
                  ["--agent-only", "--serve", "x"], ["--agent-only"], ["--setup", "x"]):
        assert rec(root, *flags) == 1, flags
        assert raw(root) == before
    assert rec(root, *CHAN, "--agent-only", "--agent-env", "1bad") == 1
    assert raw(root) == before


def test_agent_channel_tracked_config(root, capsys):
    subprocess.run(["git", "init", "-q", root], check=True)
    with open(cfg(root), "w") as fh:
        fh.write('{"usage": {"recipe": {".": {"agentChannel": {"transport": "stdio", "entry": "a", "stateRead": "b"}}}}}\n')
    subprocess.run(["git", "-C", root, "add", "-f", ".aimi/config.json"], check=True)
    before = raw(root)
    assert rec(root, *CHAN) == 1
    assert "tracked by git" in capsys.readouterr().err
    assert rec(root, *CHAN, "--agent-only") == 1
    assert raw(root) == before
    assert get(root) == 0
    assert json.loads(capsys.readouterr().out) == {"status": "untrusted", "recipe": None}


GOOD_CHAN = {"transport": "stdio", "entry": "a", "stateRead": "b"}


@pytest.mark.parametrize("entry,named", [
    ({"agentChannel": {**GOOD_CHAN, "extra": 1}}, "agentChannel"),
    ({"agentChannel": {**GOOD_CHAN, "transport": "pigeon"}}, "agentChannel.transport"),
    ({"agentChannel": {**GOOD_CHAN, "transport": "http", "entry": "http://example.com/x"}}, "agentChannel.entry"),
    ({"agentChannel": {**GOOD_CHAN, "entry": "a;b"}}, "agentChannel.entry"),
    ({"agentChannel": {**GOOD_CHAN, "stateRead": "a|b"}}, "agentChannel.stateRead"),
    ({"agentChannel": {"transport": "stdio", "stateRead": "b"}}, "agentChannel.entry"),
    ({"agentChannel": {**GOOD_CHAN, "store": "a\x01"}}, "agentChannel.store"),
    ({"agentChannel": {**GOOD_CHAN, "env": ["1A"]}}, "agentChannel.env"),
    ({"agentChannel": {**GOOD_CHAN, "env": ["A", "A"]}}, "agentChannel.env"),
    ({"agentChannel": "stdio"}, "agentChannel"),
])
def test_agent_channel_get_refuses_hand_edited_entry(root, entry, named, capsys):
    with open(cfg(root), "w") as fh:
        json.dump({"usage": {"recipe": {".": entry}}}, fh)
    assert get(root) == 1
    cap = capsys.readouterr()
    assert cap.out == "" and "Error: usage-recipe-get:" in cap.err and named in cap.err


def test_agent_channel_merge_keeps_web_fields_byte_identical(root):
    web = ["--setup", "make deps", *BASE, "--port", "3000", "--login", "manual", "--login-url", "/login",
           "--browser", "chrome", "--cleanup", "make down", "--external-services", "stripe is stubbed"]
    assert rec(root, *web) == 0
    before = load(root)["usage"]["recipe"]["."]
    assert rec(root, "--agent-only", *FULL_CHAN) == 0
    after = load(root)["usage"]["recipe"]["."]
    for key, value in before.items():
        assert json.dumps(after[key]) == json.dumps(value)
    assert list(after) == list(before) + ["agentChannel", "simulations"]
    assert after["agentChannel"] == FULL_ENTRY["agentChannel"]
    assert U.validate_entry(after, stored=True) == after
    # a second channel replaces the first and keeps the simulations it did not restate
    assert rec(root, "--agent-only", "--agent-transport", "harness", "--agent-entry", "h", "--agent-state-read", "d") == 0
    again = load(root)["usage"]["recipe"]["."]
    assert again["agentChannel"] == {"transport": "harness", "entry": "h", "stateRead": "d"}
    assert again["simulations"] == {"send_email": "MAIL_SIMULATOR"}
    assert {k: v for k, v in again.items() if k not in U.AGENT_FIELDS} == {k: v for k, v in before.items()}


def test_agent_channel_merge_simulation_alone_keeps_stored_channel(root):
    assert rec(root, "--serve", "npm run dev", "--ready", "/", *FULL_CHAN) == 0
    assert rec(root, "--agent-only", "--simulation", "charge=PAY_SIM", "--simulation", "ping=ping_cmd") == 0
    entry = load(root)["usage"]["recipe"]["."]
    assert entry["agentChannel"] == FULL_ENTRY["agentChannel"]
    assert entry["simulations"] == {"charge": "PAY_SIM", "ping": "ping_cmd"}
    assert entry["serve"] == "npm run dev"


def test_agent_channel_merge_into_empty_config(root):
    assert rec(root, "--agent-only", *CHAN) == 0
    assert load(root)["usage"]["recipe"]["."] == {"agentChannel": {
        "transport": "stdio", "entry": "python3 -m app.mcp_server", "stateRead": "python3 scripts/dump_state.py"}}
    other = os.path.join(root, "other")
    os.makedirs(os.path.join(other, ".aimi"))
    assert U.main(["usage_recipe.py", "record", "--config", cfg(other), "--project", ".", "--agent-only", *CHAN]) == 0
    assert load(other) == load(root)
    # a simulation alone has no channel to sit beside
    assert rec(root, "--agent-only", "--simulation", "t=X", project="fresh") == 1


def test_agent_channel_merge_refuses_mixed_flags(root, capsys):
    assert rec(root, *BASE) == 0
    before = raw(root)
    for flag, value in (("--serve", "x"), ("--cli", "x"), ("--setup", "x"), ("--cleanup", "x"), ("--port", "3000"),
                        ("--ready", "/"), ("--login", "none"), ("--login-url", "/l"), ("--browser", "chrome"),
                        ("--external-services", "x")):
        assert rec(root, "--agent-only", *CHAN, flag, value) == 1, flag
        assert flag in capsys.readouterr().err
        assert raw(root) == before


def test_agent_channel_merge_refuses_no_agent_flag(root, capsys):
    assert rec(root, *BASE) == 0
    before = raw(root)
    assert rec(root, "--agent-only") == 1
    assert "--agent-only" in capsys.readouterr().err
    assert rec(root, "--agent-only", "--agent-only", *CHAN) == 1
    assert raw(root) == before
    assert not os.path.exists(os.path.join(root, ".aimi", "config.json.tmp"))


@pytest.mark.parametrize("sim,ok", [
    ("send_email=MAIL_SIMULATOR", True), ("a.b-c_9=python3 sim.py --fast", True), ("t=a=b", True),
    ("t" * 64 + "=X", True), ("t" * 65 + "=X", False), ("noequals", False), ("=X", False), ("t=", False),
    ("bad name=X", False), ("t/x=X", False), ("t=a;b", False), ("t=$VAR", False), ("t= ", False),
])
def test_simulation_parse_and_limits(root, sim, ok):
    assert rec(root, *CHAN, "--simulation", sim) == (0 if ok else 1)
    if ok:
        tool, _, value = sim.partition("=")
        assert load(root)["usage"]["recipe"]["."]["simulations"] == {tool: value.strip()}
    else:
        assert not os.path.exists(cfg(root))
    assert rec(root, *CHAN, "--simulation", "t=A", "--simulation", "t=B", project="dup") == 1
    many = [x for i in range(50) for x in ("--simulation", "t%d=V" % i)]
    assert rec(root, *CHAN, *many, project="fifty") == 0
    assert rec(root, *CHAN, *many, "--simulation", "extra=V", project="fiftyone") == 1


def test_simulation_beside_serve(root):
    assert rec(root, *BASE, "--simulation", "send_email=MAIL_SIMULATOR") == 0
    assert load(root)["usage"]["recipe"]["."] == {
        "serve": "npm run dev", "ready": "/", "simulations": {"send_email": "MAIL_SIMULATOR"}}
    assert rec(root, "--cli", "tool", "--simulation", "x=Y", project="c") == 0


@pytest.mark.parametrize("sims,named", [
    ({"bad name": "X"}, "simulations"),
    ({"t" * 65: "X"}, "simulations"),
    ({"t": "a;b"}, "simulations.t"),
    ({"t": 5}, "simulations.t"),
    ({}, "simulations"),
    ([], "simulations"),
    ({"t%d" % i: "V" for i in range(51)}, "simulations"),
])
def test_simulation_get_refuses_hand_edited_entry(root, sims, named, capsys):
    with open(cfg(root), "w") as fh:
        json.dump({"usage": {"recipe": {".": {"cli": "x", "simulations": sims}}}}, fh)
    assert get(root) == 1
    cap = capsys.readouterr()
    assert cap.out == "" and "Error: usage-recipe-get:" in cap.err and named in cap.err


def test_agent_channel_older_recipe_reads_back_unchanged(root, capsys):
    old = {"serve": "x", "ready": "/", "browser": "chrome"}
    with open(cfg(root), "w") as fh:
        json.dump({"usage": {"recipe": {".": old}}}, fh)
    assert get(root) == 0
    assert json.loads(capsys.readouterr().out)["recipe"] == old
