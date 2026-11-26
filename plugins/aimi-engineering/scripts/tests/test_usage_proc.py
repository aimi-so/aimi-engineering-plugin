"""Tests for scripts/usage_proc.py, the module behind `usage-spawn` and `usage-sweep`.

Everything but the one library case goes through the CLI as a subprocess against
a throwaway layout: a git repository with an `.aimi/`, and a TMPDIR of its own so
the `aimi-usage-` temporary roots a spawn makes are countable and never mix with
another run's. The SIGTERM grace is shortened through AIMI_USAGE_SWEEP_GRACE.
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
CLI = os.path.join(SCRIPTS, "aimi-cli.sh")
sys.path.insert(0, SCRIPTS)

import usage_proc  # noqa: E402

needs_tools = pytest.mark.skipif(
    not (shutil.which("jq") and shutil.which("git")), reason="needs jq and git"
)

SLEEPER = """\
import os, subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
with open("child.pid", "w") as fh:
    fh.write(str(child.pid))
print("leader up", flush=True)
time.sleep(120)
"""

STUBBORN = """\
import os, signal, subprocess, sys, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
with open("child.pid", "w") as fh:
    fh.write(str(child.pid))
print("ignoring SIGTERM", flush=True)
time.sleep(120)
"""

ORPHANER = """\
import os, subprocess, sys
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
with open("child.pid", "w") as fh:
    fh.write(str(child.pid))
"""

EXIT3 = """\
import glob, os, sys, time
deadline = time.time() + 10
while not glob.glob(os.path.join(sys.argv[1], "processes", "*.json")) and time.time() < deadline:
    time.sleep(0.02)
with open("saw-record.txt", "w") as fh:
    fh.write(",".join(sorted(glob.glob(os.path.join(sys.argv[1], "processes", "*.json")))))
sys.exit(3)
"""


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    out = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], stdout=subprocess.PIPE, text=True)
    return bool(out.stdout.strip()) and not out.stdout.strip().startswith("Z")


def until(check, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.05)
    raise AssertionError("condition not reached in %ss" % seconds)


def read(path):
    with open(path) as fh:
        return fh.read()


def empty4():
    return {"swept": [], "orphaned": [], "gone": [], "refused": []}


class Layout:
    def __init__(self, root, tmp):
        self.root = root
        self.tmp = tmp
        self.evidence = os.path.join(root, ".aimi", "evidence")
        self.work = os.path.join(root, "work")
        os.makedirs(self.work)
        self.pids = []
        self.env = dict(
            os.environ, TMPDIR=tmp, AIMI_USAGE_SWEEP_GRACE="0.3", LANG="C.UTF-8",
            GITHUB_TOKEN="ghp_operator_secret", OPENAI_API_KEY="sk-operator-secret",
        )
        self.env.pop("AIMI_DEV_DIR", None)

    def git(self, *args):
        subprocess.run(["git", "-C", self.root, *args], check=True, stdout=subprocess.DEVNULL)

    def script(self, name, body):
        with open(os.path.join(self.work, name), "w") as fh:
            fh.write(body)

    def cli(self, *args, env=None, cwd=None):
        e = dict(self.env, **(env or {}))
        return subprocess.run([CLI, *args], cwd=cwd or self.root, env=e, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)

    def js(self, *args, **kw):
        out = self.cli(*args, **kw)
        assert out.returncode == 0, out.stderr
        return json.loads(out.stdout.strip().splitlines()[-1])

    def spawn_args(self, command, *extra):
        return ["usage-spawn", "--evidence-dir", self.evidence, "--workdir", self.work,
                "--command", command, *extra]

    def spawn(self, command, *extra, **kw):
        out = self.js(*self.spawn_args(command, *extra), **kw)
        if "pid" in out:
            self.pids.append(out["pid"])
        return out

    def sweep(self):
        return self.js("usage-sweep", "--evidence-dir", self.evidence)

    def temp_roots(self):
        return sorted(n for n in os.listdir(self.tmp) if n.startswith("aimi-usage-"))

    def processes(self):
        d = os.path.join(self.evidence, "processes")
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def child_pid(self):
        path = os.path.join(self.work, "child.pid")
        until(lambda: os.path.exists(path) and read(path))
        return int(read(path))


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
        for pid in layout.pids:
            try:
                os.killpg(pid, signal.SIGKILL)
            except OSError:
                pass


@needs_tools
def test_usage_proc_spawn_runs_detached_in_its_own_group(lay):
    lay.script("sleeper.py", SLEEPER)
    started = time.monotonic()
    out = lay.spawn("python3 sleeper.py")
    assert time.monotonic() - started < 10
    assert set(out) == {"pid", "pgid", "record", "log", "home"}
    pid = out["pid"]
    assert out["pgid"] == pid
    assert out["record"] == os.path.join(lay.evidence, "processes", "%d.json" % pid)

    child = lay.child_pid()
    assert os.getpgid(pid) == pid == os.getpgid(child)
    until(lambda: "leader up" in read(out["log"]))
    assert os.path.realpath(out["log"]).startswith(os.path.realpath(lay.evidence) + os.sep)

    record = json.loads(read(out["record"]))
    assert record["pid"] == pid and record["argv"] == ["python3", "sleeper.py"]
    assert record["workdir"] == os.path.realpath(lay.work)
    root = record["tempRoot"]
    assert os.path.dirname(root) == os.path.realpath(lay.tmp)
    assert os.path.basename(root).startswith("aimi-usage-") and os.path.isdir(root)
    assert out["home"].startswith(root + os.sep)

    swept = lay.sweep()
    assert swept == dict(empty4(), swept=[pid])
    until(lambda: not alive(pid) and not alive(child))
    assert not os.path.exists(out["record"]) and not os.path.exists(root)
    assert lay.temp_roots() == []

    assert lay.sweep() == empty4()
    none = lay.js("usage-sweep", "--evidence-dir", os.path.join(lay.root, ".aimi", "never-used"))
    assert none == empty4()


def env_lines(text):
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


EXPECTED_KEYS = {
    "PATH", "LANG", "HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
    "XDG_STATE_HOME", "TMPDIR",
}


def check_environment(lay, seen, passed):
    assert set(seen) == EXPECTED_KEYS | set(passed)
    root = None
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME", "TMPDIR"):
        assert seen[key].startswith(os.path.join(os.path.realpath(lay.tmp), "aimi-usage-")), key
        top = os.path.dirname(seen[key])
        root = root or top
        assert top == root
    assert seen["PATH"] == os.environ["PATH"] and seen["LANG"] == "C.UTF-8"
    for name, value in passed.items():
        assert seen[name] == value
    assert "ghp_operator_secret" not in str(seen) and "sk-operator-secret" not in str(seen)


@needs_tools
def test_usage_proc_environment_is_the_allow_list(lay):
    with open(os.path.join(lay.root, ".aimi", "pass.env"), "w") as fh:
        fh.write("# a comment\nAPI_TOKEN=abc def $HOME `x`\nUNUSED=nope\n\nQUOTED=\"kept\"\n")
    out = lay.spawn("env", "--env-file", os.path.join(lay.root, ".aimi", "pass.env"),
                    "--pass", "API_TOKEN", "--pass", "QUOTED")
    seen = env_lines(until(lambda: read(out["log"])))
    check_environment(lay, seen, {"API_TOKEN": "abc def $HOME `x`", "QUOTED": '"kept"'})
    assert "UNUSED" not in seen

    record_text = read(out["record"])
    assert json.loads(record_text)["passed"] == ["API_TOKEN", "QUOTED"]
    assert "abc def" not in record_text and "kept" not in record_text
    assert lay.sweep()["gone"] == [out["pid"]]
    assert lay.temp_roots() == []

    # No LANG in the caller: none in the process either.
    out = lay.js(*lay.spawn_args("env"), env={"LANG": ""})
    seen = env_lines(until(lambda: read(out["log"])))
    assert "LANG" not in seen and set(seen) == EXPECTED_KEYS - {"LANG"}
    lay.sweep()


REFUSALS = [
    ("no-command", lambda l: ["usage-spawn", "--evidence-dir", l.evidence, "--workdir", l.work],
     "--command is required"),
    ("no-workdir", lambda l: ["usage-spawn", "--evidence-dir", l.evidence, "--command", "env"],
     "--workdir is required"),
    ("no-evidence", lambda l: ["usage-spawn", "--workdir", l.work, "--command", "env"],
     "--evidence-dir is required"),
    ("first-word", lambda l: l.spawn_args("definitely-not-a-program-xyz"),
     "first word is not on PATH"),
    ("workdir-escapes", lambda l: ["usage-spawn", "--evidence-dir", l.evidence, "--workdir", os.path.dirname(l.root),
                                    "--command", "env"],
     "--workdir escapes the project"),
    ("evidence-escapes", lambda l: ["usage-spawn", "--evidence-dir", os.path.join(l.tmp, "ev"), "--workdir", l.work,
                                     "--command", "env"],
     "--evidence-dir escapes the project"),
    ("evidence-outside-aimi", lambda l: ["usage-spawn", "--evidence-dir", os.path.join(l.root, "ev"),
                                          "--workdir", l.work, "--command", "env"],
     "is outside"),
    ("env-file-escapes", lambda l: l.spawn_args("env", "--env-file", os.path.join(l.tmp, "x.env")),
     "--env-file escapes the project"),
    ("env-file-missing", lambda l: l.spawn_args("env", "--env-file", os.path.join(l.root, ".aimi", "none.env")),
     "is not a file"),
    ("pass-malformed", lambda l: l.spawn_args("env", "--pass", "9bad-name"),
     "--pass 9bad-name is not a valid variable name"),
    ("pass-reserved-path", lambda l: l.spawn_args("env", "--pass", "PATH"),
     "--pass PATH is reserved"),
    ("pass-reserved-xdg", lambda l: l.spawn_args("env", "--pass", "XDG_FOO"),
     "--pass XDG_FOO is reserved"),
    ("pass-absent", lambda l: l.spawn_args("env", "--pass", "NOT_THERE"),
     "--pass NOT_THERE is not in the env file"),
    ("timeout-without-wait", lambda l: l.spawn_args("env", "--timeout", "5"),
     "--timeout needs --wait"),
    ("timeout-zero", lambda l: l.spawn_args("env", "--wait", "--timeout", "0"),
     "--timeout must be an integer from 1 to 600"),
    ("timeout-large", lambda l: l.spawn_args("env", "--wait", "--timeout", "601"),
     "--timeout must be an integer from 1 to 600"),
    ("unknown-flag", lambda l: l.spawn_args("env", "--shell"),
     "unknown flag: --shell"),
]

NOT_PLAIN = ["env ; true", "env | cat", "env & true", "env $HOME", "env < /dev/null", "env > x",
             "env `true`", "env\ntrue"]


@needs_tools
def test_usage_proc_refusals_are_told_apart_by_text(lay):
    with open(os.path.join(lay.root, ".aimi", "ok.env"), "w") as fh:
        fh.write("A=1\n")
    before = lay.temp_roots()
    seen = {}
    for name, build, needle in REFUSALS:
        out = lay.cli(*build(lay))
        assert out.returncode == 1, (name, out.stdout, out.stderr)
        assert out.stdout == ""
        assert "usage-spawn" in out.stderr, name
        assert needle in out.stderr, (name, out.stderr)
        seen[name] = (needle, out.stderr)
    for name, (needle, _stderr) in seen.items():
        for other, (_n, text) in seen.items():
            if other != name and needle != seen[other][0]:
                assert needle not in text, "%s's text also appears in %s" % (name, other)
    assert not os.path.exists(os.path.join(lay.evidence, "processes"))
    assert lay.temp_roots() == before

    for command in NOT_PLAIN:
        out = lay.cli(*lay.spawn_args(command))
        assert out.returncode == 1 and "usage-spawn" in out.stderr and "not a plain command" in out.stderr, command
    assert not os.path.exists(os.path.join(lay.evidence, "processes"))
    assert lay.temp_roots() == before

    out = lay.cli("usage-sweep", "--evidence-dir", os.path.join(lay.root, "ev"))
    assert out.returncode == 1 and "usage-sweep" in out.stderr and "is outside" in out.stderr
    out = lay.cli("usage-sweep")
    assert out.returncode == 1 and "usage-sweep" in out.stderr and "--evidence-dir is required" in out.stderr


@needs_tools
def test_usage_proc_sweep_kills_group_and_is_idempotent(lay):
    lay.script("stubborn.py", STUBBORN)
    out = lay.spawn("python3 stubborn.py")
    child = lay.child_pid()
    until(lambda: "ignoring SIGTERM" in read(out["log"]))
    started = time.monotonic()
    assert lay.sweep() == dict(empty4(), swept=[out["pid"]])
    assert time.monotonic() - started < 15
    until(lambda: not alive(out["pid"]) and not alive(child))
    assert lay.processes() == [out["log"].rsplit("/", 1)[1]]
    assert lay.sweep() == empty4()
    assert lay.sweep() == empty4()


@needs_tools
def test_usage_proc_sweep_kills_child_of_exited_leader(lay):
    lay.script("orphaner.py", ORPHANER)
    out = lay.spawn("python3 orphaner.py")
    child = lay.child_pid()
    until(lambda: not alive(out["pid"]))
    assert alive(child)
    with pytest.raises(ProcessLookupError):
        os.kill(out["pid"], 0)
    os.killpg(out["pid"], 0)

    assert lay.sweep() == dict(empty4(), orphaned=[out["pid"]])
    until(lambda: not alive(child))
    assert not os.path.exists(out["record"])
    assert lay.temp_roots() == []
    assert lay.sweep() == empty4()


def plant(lay, name, doc):
    d = os.path.join(lay.evidence, "processes")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, name)
    with open(path, "w") as fh:
        fh.write(doc if isinstance(doc, str) else json.dumps(doc))
    return path


@needs_tools
def test_usage_proc_planted_record_is_never_signalled(lay):
    victim = subprocess.Popen(["sleep", "120"], start_new_session=True)
    bystander = os.path.join(lay.tmp, "aimi-usage-bystander")
    os.mkdir(bystander)
    try:
        path = plant(lay, "%d.json" % victim.pid, {
            "pid": victim.pid, "pgid": victim.pid, "argv": ["something", "else"], "tempRoot": bystander,
        })
        junk = [plant(lay, "1.json", {"pid": 1, "argv": ["init"]}),
                plant(lay, "2.json", {"pid": True, "argv": ["x"]}),
                plant(lay, "3.json", {"pid": "42", "argv": ["x"]}),
                plant(lay, "4.json", "not json"),
                plant(lay, "5.json", {"pid": 0, "argv": ["x"]})]
        out = lay.sweep()
        assert out["swept"] == out["orphaned"] == out["gone"] == []
        by_record = {r["record"]: r for r in out["refused"]}
        assert set(by_record) == {path, *junk}
        assert by_record[path]["pid"] == victim.pid and "another command" in by_record[path]["reason"]
        assert victim.poll() is None and alive(victim.pid)
        assert os.path.isdir(bystander) and os.path.exists(path)
        assert os.getpgid(victim.pid) == victim.pid
    finally:
        victim.kill()
        victim.wait()

    # A record for a dead pid names a temporary root: only a real aimi-usage-
    # directory directly under the system temp directory may be removed.
    dead = []
    for _ in range(3):
        p = subprocess.Popen(["true"])
        p.wait()
        dead.append(p.pid)
    outside = os.path.join(lay.root, "aimi-usage-inside-the-repo")
    plain = os.path.join(lay.tmp, "not-prefixed")
    real = os.path.join(lay.tmp, "aimi-usage-real")
    for d in (outside, plain, real):
        os.mkdir(d)
    for pid, root in zip(dead, (outside, plain, real)):
        plant(lay, "%d.json" % pid, {"pid": pid, "argv": ["true"], "tempRoot": root})
    for name in ("1.json", "2.json", "3.json", "4.json", "5.json", "%d.json" % victim.pid):
        os.unlink(os.path.join(lay.evidence, "processes", name))
    out = lay.sweep()
    assert out == dict(empty4(), gone=sorted(dead))
    assert os.path.isdir(outside) and os.path.isdir(plain) and not os.path.exists(real)
    assert lay.processes() == []


@needs_tools
def test_usage_proc_tracked_record_is_refused(lay):
    lay.script("sleeper.py", SLEEPER)
    out = lay.spawn("python3 sleeper.py")
    lay.child_pid()
    lay.git("add", "-f", out["record"])
    refused = lay.sweep()
    assert refused["swept"] == [] and len(refused["refused"]) == 1
    assert "tracked by git" in refused["refused"][0]["reason"] and refused["refused"][0]["pid"] == out["pid"]
    assert alive(out["pid"])
    lay.git("rm", "-q", "--cached", out["record"])
    assert lay.sweep() == dict(empty4(), swept=[out["pid"]])
    until(lambda: not alive(out["pid"]))


@needs_tools
def test_usage_proc_wait_reports_exit_code(lay):
    lay.script("exit3.py", EXIT3)
    out = lay.js(*lay.spawn_args("python3 exit3.py " + lay.evidence, "--wait"))
    assert set(out) == {"pid", "exitCode", "timedOut", "log", "durationMs"}
    assert out["exitCode"] == 3 and out["timedOut"] is False
    assert isinstance(out["durationMs"], int) and out["durationMs"] >= 0
    assert os.path.exists(out["log"])
    # The record was there while the command ran, and is gone with the temporary root now.
    saw = read(os.path.join(lay.work, "saw-record.txt"))
    assert saw.endswith("%d.json" % out["pid"])
    assert not [n for n in lay.processes() if n.endswith(".json")]
    assert lay.temp_roots() == []
    assert lay.sweep() == empty4()

    ok = lay.js(*lay.spawn_args("env", "--wait", "--timeout", "30"))
    assert ok["exitCode"] == 0 and ok["timedOut"] is False and "PATH=" in read(ok["log"])


@needs_tools
def test_usage_proc_wait_timeout_kills_group(lay):
    lay.script("sleeper.py", SLEEPER)
    out = lay.js(*lay.spawn_args("python3 sleeper.py", "--wait", "--timeout", "1"))
    assert out["timedOut"] is True and out["exitCode"] is None
    assert 1000 <= out["durationMs"] < 20000
    child = lay.child_pid()
    until(lambda: not alive(out["pid"]) and not alive(child))
    assert "leader up" in read(out["log"])
    assert not [n for n in lay.processes() if n.endswith(".json")]
    assert lay.temp_roots() == []
    assert lay.sweep() == empty4()


@needs_tools
def test_usage_proc_wait_environment_is_the_allow_list(lay):
    with open(os.path.join(lay.root, ".aimi", "pass.env"), "w") as fh:
        fh.write("API_TOKEN=s3cret value\n")
    out = lay.js(*lay.spawn_args("env", "--wait", "--env-file", os.path.join(lay.root, ".aimi", "pass.env"),
                                 "--pass", "API_TOKEN"))
    assert out["exitCode"] == 0
    seen = env_lines(read(out["log"]))
    check_environment(lay, seen, {"API_TOKEN": "s3cret value"})
    assert "s3cret" not in json.dumps(out)
    assert lay.temp_roots() == []


@needs_tools
def test_usage_proc_wait_crash_leaves_a_record_sweep_finds(lay):
    lay.script("sleeper.py", SLEEPER)
    proc = subprocess.Popen(
        [CLI, *lay.spawn_args("python3 sleeper.py", "--wait", "--timeout", "120")], cwd=lay.root, env=lay.env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
    )
    try:
        record = until(lambda: [n for n in lay.processes() if n.endswith(".json")])[0]
        pid = int(record.split(".")[0])
        lay.pids.append(pid)
        child = lay.child_pid()
    finally:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
    assert alive(pid) and alive(child)
    assert lay.sweep() == dict(empty4(), swept=[pid])
    until(lambda: not alive(pid) and not alive(child))
    assert lay.temp_roots() == []


@needs_tools
def test_usage_proc_functions_are_importable_and_share_the_rules(lay, monkeypatch):
    monkeypatch.setenv("AIMI_USAGE_SWEEP_GRACE", "0.3")
    monkeypatch.setenv("TMPDIR", lay.tmp)
    monkeypatch.setattr(usage_proc.tempfile, "tempdir", None)
    env = usage_proc.scrubbed_env("/x/aimi-usage-1", {"MINE": "v"}, base={"PATH": "/bin", "SECRET": "s"})
    assert env == {
        "PATH": "/bin", "HOME": "/x/aimi-usage-1/home", "XDG_CONFIG_HOME": "/x/aimi-usage-1/config",
        "XDG_DATA_HOME": "/x/aimi-usage-1/data", "XDG_CACHE_HOME": "/x/aimi-usage-1/cache",
        "XDG_STATE_HOME": "/x/aimi-usage-1/state", "TMPDIR": "/x/aimi-usage-1/tmp", "MINE": "v",
    }
    with pytest.raises(usage_proc.Refusal):
        usage_proc.scrubbed_env("/x", {"HOME": "evil"})

    sp = usage_proc.spawn(["cat"], lay.work, lay.evidence, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        sp.proc.stdin.write(b"hello\n")
        sp.proc.stdin.flush()
        assert sp.proc.stdout.readline() == b"hello\n"
        assert os.path.exists(sp.record) and sp.pgid == sp.pid
        assert os.getpgid(sp.pid) == sp.pid
        result = usage_proc.sweep(lay.evidence)
        assert result == dict(empty4(), swept=[sp.pid])
        # sweep reaps its own child, so Popen may see 0 instead of -SIGTERM
        assert sp.proc.wait(timeout=10) in (0, -signal.SIGTERM)
        assert not os.path.exists(sp.record) and not os.path.exists(sp.temp_root)
    finally:
        sp.proc.kill()
        sp.proc.wait()
        sp.proc.stdin.close()
        sp.proc.stdout.close()

    result = usage_proc.run(["env"], lay.work, lay.evidence, timeout=30)
    assert result["exitCode"] == 0 and result["timedOut"] is False
    assert lay.temp_roots() == []
