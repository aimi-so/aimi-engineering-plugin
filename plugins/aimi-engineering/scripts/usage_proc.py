#!/usr/bin/env python3
"""usage_proc.py -- start the validator's processes scrubbed and tracked, and sweep them.

Real-usage validation starts processes on its own account (a stdio tool server,
a CLI under test, a helper) and must be able to stop every one of them, whatever
happens to the caller: a timeout, a crash, a `fails` outcome. This module is
behind two verbs of `aimi-cli.sh`: `usage-spawn` and `usage-sweep`. Shaped like
usage_env.py: an `_OPS` table, `main(argv)`, usage at exit 2.

  spawn  --aimi-root P --evidence-dir P --workdir P --command C
         [--wait [--timeout 1-600]] [--env-file P] [--pass NAME]...
  sweep  --aimi-root P --evidence-dir P

The wrapper in aimi-cli.sh owns the flags, `check_python3` and the first
confinement of each path argument; this module owns the rules.

THE ENVIRONMENT IS AN ALLOW-LIST. The process sees PATH, LANG (when the caller
has it), and HOME, XDG_CONFIG_HOME, XDG_DATA_HOME, XDG_CACHE_HOME,
XDG_STATE_HOME and TMPDIR pointing into a fresh `aimi-usage-` temporary root
under the system temp directory, plus each `--pass NAME`, whose value is read
only from `--env-file` (KEY=VALUE lines, no expansion). `scrubbed_env` builds it
from `ALLOWED_ENV` and never copies `os.environ`, so a token the operator holds
(GITHUB_TOKEN, an API key) cannot reach the process. A passed value is never
printed or written to the record, which keeps the names alone.

EVERYTHING RUNS AS ARGV WITH NO SHELL. The command goes through
usage_env._argv_for: no `; | & $ < >`, backtick or newline, and its first word
must be on PATH. The process starts in its own session (`start_new_session`;
macOS has no setsid), so its process group id is its pid.

THE RECORD IS WRITTEN AS SOON AS THE PROCESS STARTS, to
`<evidence-dir>/processes/<pid>.json`, so a crash of the caller leaves
something `usage-sweep` finds. It holds the pid, argv, workdir, temporary root,
log path and the NAMES of passed variables.

THE RECORD IS NEVER TRUSTED FOR WHAT TO SIGNAL. Sweep believes the pid in a
record (greater than 1, which is also the group id) and nothing else:
  * leader alive and its current command line is the recorded argv -> the group
    is signalled (SIGTERM, then SIGKILL) and listed under `swept`;
  * leader alive and running another command, a record git tracks, or a group
    that is the sweeper's own -> `refused`, with the reason, unsignalled;
  * leader gone and the group still has members (os.kill(pid, 0) raises
    ProcessLookupError while os.killpg(pid, 0) succeeds; a group id is not
    reused while the group has members) -> the group is killed and listed under
    `orphaned`, so a child that outlived its leader dies too;
  * leader gone and no member left -> `gone`, nothing signalled.
A temporary root is removed only when it is an `aimi-usage-` directory directly
under the system temp directory.

`scrubbed_env`, `spawn`, `run` and `sweep` are importable, and the verbs are thin
wrappers over them, so a process started from Python (a client holding a stdio
server's pipes) is recorded and swept under the same rules.
"""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

import deps_recipe as D
import usage_env as E

Refusal = D.Refusal

SPAWN_VERB = "usage-spawn"
SWEEP_VERB = "usage-sweep"

ALLOWED_ENV = ("PATH", "LANG")
RESERVED_ENV = frozenset({"PATH", "LANG", "HOME", "TMPDIR"})
RESERVED_PREFIX = "XDG_"
TEMP_PREFIX = "aimi-usage-"
PROCESSES_SUBDIR = "processes"
DEFAULT_WAIT_TIMEOUT = 60
MAX_WAIT_TIMEOUT = 600
DEFAULT_GRACE = 5.0
MAX_ENV_FILE_BYTES = 1 << 20

NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _grace():
    """SIGTERM grace in seconds; AIMI_USAGE_SWEEP_GRACE overrides it (tests)."""
    raw = os.environ.get("AIMI_USAGE_SWEEP_GRACE", "")
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_GRACE
    return value if 0 < value <= 60 else DEFAULT_GRACE


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _is_reserved(name):
    return name in RESERVED_ENV or name.startswith(RESERVED_PREFIX)


# --------------------------------------------------------------------------
# The environment
# --------------------------------------------------------------------------

def scrubbed_env(root, passed=None, base=None):
    """The whole environment of a spawned process, built from the allow-list.

    <root> is the fresh temporary root; <passed> maps names to values the
    caller already read from an env file. Nothing else of <base> (default
    os.environ) is copied."""
    base = os.environ if base is None else base
    env = {"PATH": base.get("PATH") or "/usr/local/bin:/usr/bin:/bin"}
    if base.get("LANG"):
        env["LANG"] = base["LANG"]
    env.update({
        "HOME": os.path.join(root, "home"),
        "XDG_CONFIG_HOME": os.path.join(root, "config"),
        "XDG_DATA_HOME": os.path.join(root, "data"),
        "XDG_CACHE_HOME": os.path.join(root, "cache"),
        "XDG_STATE_HOME": os.path.join(root, "state"),
        "TMPDIR": os.path.join(root, "tmp"),
    })
    for name, value in (passed or {}).items():
        if _is_reserved(name) or not NAME_RE.match(name):
            raise Refusal("a passed variable may not be named %s" % name)
        env[name] = value
    return env


def _make_temp_root():
    root = tempfile.mkdtemp(prefix=TEMP_PREFIX)
    for sub in ("home", "config", "data", "cache", "state", "tmp"):
        os.mkdir(os.path.join(root, sub), 0o700)
    return root


def _remove_temp_root(path):
    """Remove <path> only when it is an aimi-usage- directory directly under
    the system temp directory. True when it was removed."""
    if not isinstance(path, str) or not path or "\0" in path or os.path.normpath(path) != path:
        return False
    if not os.path.basename(path).startswith(TEMP_PREFIX):
        return False
    if os.path.realpath(os.path.dirname(path)) != os.path.realpath(tempfile.gettempdir()):
        return False
    if os.path.islink(path) or not os.path.isdir(path):
        return False
    shutil.rmtree(path, ignore_errors=True)
    return True


# --------------------------------------------------------------------------
# Process groups
# --------------------------------------------------------------------------

def _group_alive(pgid):
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _leader_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _reap(pid, proc=None):
    """Collect <pid> when it is our own child, so a dead leader is not a zombie."""
    try:
        if proc is not None:
            proc.poll()
        else:
            os.waitpid(pid, os.WNOHANG)
    except (ChildProcessError, OSError):
        pass


def _wait_group_gone(pgid, seconds, proc=None):
    deadline = time.monotonic() + seconds
    while True:
        _reap(pgid, proc)
        if not _group_alive(pgid):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)


def _terminate_group(pgid, proc=None):
    """SIGTERM the group, wait the grace, then SIGKILL it. True when it is gone."""
    try:
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    except OSError:
        return False
    if _wait_group_gone(pgid, _grace(), proc):
        return True
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        return True
    except OSError:
        return False
    return _wait_group_gone(pgid, 3.0, proc)


def _ps(pid):
    """(state, command line) of <pid> as ps prints them, or None when it is gone."""
    try:
        out = subprocess.run(
            ["ps", "-ww", "-o", "stat=", "-o", "args=", "-p", str(pid)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "?", None
    line = out.stdout.strip()
    if out.returncode != 0 or not line:
        return None
    parts = line.split(None, 1)
    return parts[0], (parts[1].strip() if len(parts) > 1 else "")


# --------------------------------------------------------------------------
# Records
# --------------------------------------------------------------------------

def _processes_dir(evidence_dir):
    return os.path.join(evidence_dir, PROCESSES_SUBDIR)


def _record_path(evidence_dir, pid):
    return os.path.join(_processes_dir(evidence_dir), "%d.json" % pid)


class Spawned:
    """A started process: its Popen handle and everything the verb prints."""

    def __init__(self, proc, pgid, record, log, home, temp_root, evidence_dir):
        self.proc = proc
        self.pid = proc.pid
        self.pgid = pgid
        self.record = record
        self.log = log
        self.home = home
        self.temp_root = temp_root
        self.evidence_dir = evidence_dir

    def finish(self):
        """Delete the record and the temporary root once the group is gone.
        False (nothing deleted) while a member is still alive."""
        if _group_alive(self.pgid):
            return False
        try:
            os.unlink(self.record)
        except OSError:
            pass
        _remove_temp_root(self.temp_root)
        return True


def spawn(argv, workdir, evidence_dir, passed=None, stdin=subprocess.DEVNULL, stdout=None, stderr=None):
    """Start <argv> detached in its own process group, with the scrubbed
    environment, and record it before returning.

    <argv> is already validated (usage_env._argv_for); <workdir> and
    <evidence_dir> are already confined -- this function does not decide
    that. A stdout or stderr left as None goes to the log file under
    <evidence_dir>/processes; a caller that passes its own (a pipe held by a
    client of a stdio server) keeps it, and so does a stdin of its own."""
    processes = _processes_dir(evidence_dir)
    os.makedirs(processes, exist_ok=True)
    root = _make_temp_root()
    log_fd, log_tmp = None, None
    proc = None
    try:
        env = scrubbed_env(root, passed)
        if stdout is None or stderr is None:
            log_fd, log_tmp = tempfile.mkstemp(dir=processes, prefix=".spawn-", suffix=".log")
        proc = subprocess.Popen(
            argv, cwd=workdir, env=env, stdin=stdin,
            stdout=log_fd if stdout is None else stdout,
            stderr=log_fd if stderr is None else stderr,
            start_new_session=True,
        )
        log = None
        if log_tmp is not None:
            log = os.path.join(processes, "%d.log" % proc.pid)
            os.replace(log_tmp, log)
            log_tmp = None
        record = _record_path(evidence_dir, proc.pid)
        doc = {
            "pid": proc.pid, "pgid": proc.pid, "argv": list(argv), "cmdline": None,
            "workdir": workdir, "tempRoot": root, "home": env["HOME"], "log": log,
            "passed": sorted(passed or {}), "startedAt": _now(),
        }
        # Written first, with what is known, so the window in which a started
        # process has no record is as short as a write; the command line it
        # actually runs under (a shebang script runs as its interpreter) is
        # filled in after.
        E._atomic_write(record, doc)
        seen = _ps(proc.pid)
        if seen and seen[1]:
            doc["cmdline"] = seen[1]
            E._atomic_write(record, doc)
    except BaseException:
        if proc is not None:
            _terminate_group(proc.pid, proc)
            if proc.poll() is None:
                proc.kill()
        _remove_temp_root(root)
        if log_tmp is not None:
            try:
                os.unlink(log_tmp)
            except OSError:
                pass
        raise
    finally:
        if log_fd is not None:
            os.close(log_fd)
    return Spawned(proc, proc.pid, record, log, env["HOME"], root, evidence_dir)


def run(argv, workdir, evidence_dir, passed=None, timeout=DEFAULT_WAIT_TIMEOUT):
    """The --wait mode: run <argv> to completion under the same rules.

    Returns {pid, exitCode, timedOut, log, durationMs}. Past <timeout> the group
    is killed and exitCode is None. The record exists from the start and is
    deleted, with the temporary root, once the group is gone."""
    started = time.monotonic()
    sp = spawn(argv, workdir, evidence_dir, passed)
    timed_out, code = False, None
    try:
        try:
            code = sp.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
    finally:
        # A member the command left behind dies with it; a hung command dies here.
        if timed_out or _group_alive(sp.pgid):
            _terminate_group(sp.pgid, sp.proc)
        try:
            sp.proc.wait(timeout=5)
        except (subprocess.TimeoutExpired, OSError):
            pass
        sp.finish()
    return {
        "pid": sp.pid, "exitCode": None if timed_out else code, "timedOut": timed_out,
        "log": sp.log, "durationMs": int((time.monotonic() - started) * 1000),
    }


# --------------------------------------------------------------------------
# Sweep
# --------------------------------------------------------------------------

def _record_pid(doc):
    pid = doc.get("pid") if isinstance(doc, dict) else None
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 1:
        return None
    return pid


def _recorded_commands(doc):
    out = []
    argv = doc.get("argv")
    if isinstance(argv, list) and argv and all(isinstance(a, str) for a in argv):
        out.append(" ".join(argv))
    cmdline = doc.get("cmdline")
    if isinstance(cmdline, str) and cmdline:
        out.append(cmdline)
    return out


def _sweep_one(path, results):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        results["refused"].append({"pid": None, "record": path, "reason": "the record is unreadable"})
        return
    pid = _record_pid(doc)
    if pid is None:
        results["refused"].append({"pid": None, "record": path, "reason": "the record names no pid above 1"})
        return

    def refuse(reason):
        results["refused"].append({"pid": pid, "record": path, "reason": reason})

    if D.config_is_tracked(path):
        refuse("the record is tracked by git, so nothing it names is signalled")
        return
    if pid == os.getpgrp() or pid == os.getpid():
        refuse("the pid is the sweeper's own process group")
        return

    _reap(pid)
    state = _ps(pid) if _leader_alive(pid) else None
    leader_alive = state is not None and not state[0].startswith("Z")

    if leader_alive:
        if state[1] is None:
            refuse("the leader's command line could not be read")
            return
        if state[1] not in _recorded_commands(doc):
            refuse("pid %d now runs another command: %s" % (pid, state[1]))
            return
        try:
            if os.getpgid(pid) != pid:
                refuse("pid %d is not the leader of its own process group" % pid)
                return
        except OSError:
            refuse("the process group of pid %d could not be read" % pid)
            return
        if not _terminate_group(pid):
            refuse("the process group of pid %d survived SIGKILL" % pid)
            return
        bucket = "swept"
    elif _group_alive(pid):
        if not _terminate_group(pid):
            refuse("the orphaned group of pid %d survived SIGKILL" % pid)
            return
        bucket = "orphaned"
    else:
        bucket = "gone"

    _remove_temp_root(doc.get("tempRoot"))
    try:
        os.unlink(path)
    except OSError:
        pass
    results[bucket].append(pid)


def sweep(evidence_dir):
    """Stop every process group recorded under <evidence_dir>/processes.

    Returns {swept, orphaned, gone, refused}; swept, orphaned and gone are lists
    of pids, refused a list of {pid, record, reason}."""
    results = {"swept": [], "orphaned": [], "gone": [], "refused": []}
    processes = _processes_dir(evidence_dir)
    try:
        names = os.listdir(processes)
    except OSError:
        return results
    records = sorted(
        (n for n in names if re.fullmatch(r"[0-9]+\.json", n)),
        key=lambda n: int(n.split(".")[0]),
    )
    for name in records:
        _sweep_one(os.path.join(processes, name), results)
    return results


# --------------------------------------------------------------------------
# The verbs
# --------------------------------------------------------------------------

def _evidence_dir(aimi_root, raw):
    """The real path of <raw> when it lies inside <aimi_root>/.aimi, else a refusal."""
    if not raw:
        raise Refusal("--evidence-dir is required")
    if "\0" in raw:
        raise Refusal("--evidence-dir holds a NUL byte")
    aimi = os.path.realpath(os.path.join(aimi_root, ".aimi"))
    real = os.path.realpath(raw)
    if not E._within(real, aimi):
        raise Refusal("--evidence-dir %s is outside %s" % (raw, aimi))
    return real


def _read_env_file(path):
    try:
        if os.path.getsize(path) > MAX_ENV_FILE_BYTES:
            raise Refusal("--env-file is larger than %d bytes" % MAX_ENV_FILE_BYTES)
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError):
        raise Refusal("--env-file %s could not be read" % path)
    values = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, eq, value = line.partition("=")
        name = name.strip()
        if eq and NAME_RE.match(name) and "\0" not in value:
            values[name] = value
    return values


def _op_spawn(args):
    try:
        f = E._parse_flags(
            args, ("--aimi-root", "--evidence-dir", "--workdir", "--command", "--timeout", "--env-file"),
            ("--pass",), ("--wait",),
        )
        if not f["--aimi-root"]:
            raise Refusal("--aimi-root is required")
        aimi_root = f["--aimi-root"]
        if not f["--command"]:
            raise Refusal("--command is required")
        if not f["--workdir"]:
            raise Refusal("--workdir is required")
        if not f["--evidence-dir"]:
            raise Refusal("--evidence-dir is required")
        timeout = DEFAULT_WAIT_TIMEOUT
        if f["--timeout"] is not None:
            if not f["--wait"]:
                raise Refusal("--timeout needs --wait")
            raw = f["--timeout"]
            if not (raw.isascii() and raw.isdigit()) or not 1 <= int(raw) <= MAX_WAIT_TIMEOUT:
                raise Refusal("--timeout must be an integer from 1 to %d" % MAX_WAIT_TIMEOUT)
            timeout = int(raw)

        evidence = _evidence_dir(aimi_root, f["--evidence-dir"])
        workdir = E._confined_dir(f["--workdir"], aimi_root)
        if workdir is None:
            raise Refusal("--workdir %s is not a directory inside the project" % f["--workdir"])

        values = {}
        if f["--env-file"] is not None:
            env_file = os.path.realpath(f["--env-file"])
            if not E._within(env_file, os.path.realpath(aimi_root)):
                raise Refusal("--env-file %s is outside the project" % f["--env-file"])
            if not os.path.isfile(env_file):
                raise Refusal("--env-file %s is not a file" % f["--env-file"])
            values = _read_env_file(env_file)
        passed = {}
        for name in f["--pass"]:
            if not NAME_RE.match(name):
                raise Refusal("--pass %s is not a valid variable name" % name)
            if _is_reserved(name):
                raise Refusal("--pass %s is reserved (PATH, LANG, HOME, TMPDIR and XDG_* are set by %s)" % (name, SPAWN_VERB))
            if name not in values:
                raise Refusal("--pass %s is not in the env file" % name)
            passed[name] = values[name]

        argv, problem = E._argv_for(f["--command"], workdir)
        if argv is None:
            raise Refusal("--command %s" % problem)

        if f["--wait"]:
            out = run(argv, workdir, evidence, passed, timeout)
        else:
            sp = spawn(argv, workdir, evidence, passed)
            out = {"pid": sp.pid, "pgid": sp.pgid, "record": sp.record, "log": sp.log, "home": sp.home}
        E._emit(out)
        return 0
    except Refusal as exc:
        sys.stderr.write("Error: %s: %s\n" % (SPAWN_VERB, exc))
        return 1
    except OSError as exc:
        sys.stderr.write("Error: %s: %s\n" % (SPAWN_VERB, exc.__class__.__name__ + (": %s" % exc.strerror if exc.strerror else "")))
        return 1


def _op_sweep(args):
    try:
        f = E._parse_flags(args, ("--aimi-root", "--evidence-dir"))
        if not f["--aimi-root"]:
            raise Refusal("--aimi-root is required")
        if not f["--evidence-dir"]:
            raise Refusal("--evidence-dir is required")
        evidence = _evidence_dir(f["--aimi-root"], f["--evidence-dir"])
        E._emit(sweep(evidence))
        return 0
    except Refusal as exc:
        sys.stderr.write("Error: %s: %s\n" % (SWEEP_VERB, exc))
        return 1
    except OSError as exc:
        sys.stderr.write("Error: %s: %s\n" % (SWEEP_VERB, exc.__class__.__name__ + (": %s" % exc.strerror if exc.strerror else "")))
        return 1


_OPS = {"spawn": _op_spawn, "sweep": _op_sweep}


def main(argv):
    if len(argv) < 2 or argv[1] not in _OPS:
        sys.stderr.write("Usage: usage_proc.py <" + "|".join(sorted(_OPS)) + "> [flags]\n")
        return 2
    return _OPS[argv[1]](argv[2:])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
