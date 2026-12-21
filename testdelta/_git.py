"""Read-only git runner for testdelta test-diff (BRIEF-DEVWS-052).

This is the only place testdelta starts a process, and only for test-diff;
the results comparison (testdelta BEFORE AFTER) never does. Modelled on
gitarch/gitcmd.py (a copy, no import between packages):

- subprocess.Popen([...], shell=False, start_new_session=True) with the
  absolute git path from a PATH of absolute entries only; git inside the
  repository or the current directory is refused.
- Only the subcommands in ALLOWED run (rev-parse, diff, show); anything
  else raises CommandRefused before a process starts. diff and show always
  carry --no-ext-diff --no-textconv. Nothing is ever checked out or written.
- Environment: os.environ without any GIT_* key, plus GIT_ENV.
- Every call: git --no-pager --literal-pathspecs -c core.hooksPath=/dev/null
  -c core.fsmonitor=false -c core.pager=cat -c color.ui=false
  -c log.showSignature=false -c core.attributesFile=/dev/null -C <repo> ...
- Per-call timeout (60 s) and streamed output caps; on a timeout the whole
  process group is killed (SIGTERM, SIGKILL after 2 s). git's stderr is
  never shown: errors carry fixed messages only.
"""
import os
import shutil
import signal
import subprocess
import threading
import time

ALLOWED = frozenset({"rev-parse", "diff", "show"})
DIFF_COMMANDS = frozenset({"diff", "show"})
CONFIG = ("core.hooksPath=/dev/null", "core.fsmonitor=false", "core.pager=cat",
          "color.ui=false", "log.showSignature=false", "core.attributesFile=/dev/null")
GLOBAL_FLAGS = ("--no-pager", "--literal-pathspecs")
NO_DIFF_DRIVERS = ("--no-ext-diff", "--no-textconv")
GIT_ENV = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
           "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C",
           "GIT_NO_LAZY_FETCH": "1", "GIT_LITERAL_PATHSPECS": "1", "GIT_ATTR_NOSYSTEM": "1"}
DEFAULT_TIMEOUT = 60
MAX_OUTPUT = 100 * 1024 * 1024
MAX_STDERR = 1024 * 1024
KILL_GRACE = 2.0
_CHUNK = 65536
_POLL = 0.02
_POSIX = os.name == "posix"


class GitError(Exception):
    """git missing, failed, timed out or overran (exit 4)."""


class OutputLimit(GitError):
    """stdout went over the cap of this call."""


class UsageError(Exception):
    """Bad user input, refused before git runs (exit 2)."""


class CommandRefused(Exception):
    """A subcommand outside ALLOWED; raised before any process starts."""


def safe_path(path=None):
    path = os.environ.get("PATH", "") if path is None else path
    return os.pathsep.join(p for p in path.split(os.pathsep) if p and os.path.isabs(p))


def git_env():
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_ENV)
    env["PATH"] = safe_path()
    return env


def check_rev(rev):
    """A revision from the user: non-empty and never option-like."""
    if not rev or rev.startswith("-"):
        raise UsageError(f"revision must not be empty or start with '-': {rev}")
    return rev


def _inside(path, root):
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        return False


def resolve_git(repo):
    found = shutil.which("git", path=safe_path())
    if not found:
        raise GitError("git not found (is it installed and on PATH?)")
    real = os.path.realpath(found)
    if _inside(real, os.path.realpath(repo)):
        raise GitError("refusing to run git from inside the repository")
    if os.path.dirname(real) == os.path.realpath(os.getcwd()):
        raise GitError("refusing to run git from the current directory")
    return os.path.abspath(found)


def build_argv(repo, subcommand, args, executable="git"):
    if subcommand not in ALLOWED:
        raise CommandRefused(f"git subcommand not allowed: {subcommand!r}")
    argv = [executable, *GLOBAL_FLAGS]
    for setting in CONFIG:
        argv += ["-c", setting]
    argv += ["-C", str(repo), subcommand]
    if subcommand in DIFF_COMMANDS:
        argv += NO_DIFF_DRIVERS
    argv += [str(a) for a in args]
    return argv


class _Reader(threading.Thread):
    """Drains one pipe to EOF, keeping at most cap bytes."""

    def __init__(self, pipe, cap):
        super().__init__(daemon=True)
        self.pipe, self.cap = pipe, cap
        self.chunks, self.kept = [], 0
        self.overflow = threading.Event()

    def run(self):
        try:
            while True:
                chunk = self.pipe.read1(_CHUNK) if hasattr(self.pipe, "read1") \
                    else self.pipe.read(_CHUNK)
                if not chunk:
                    break
                if len(chunk) > self.cap - self.kept:
                    self.overflow.set()
                    continue
                self.chunks.append(chunk)
                self.kept += len(chunk)
        except (OSError, ValueError):
            pass
        finally:
            try:
                self.pipe.close()
            except OSError:
                pass

    def data(self):
        return b"".join(self.chunks)


def _kill_group(proc):
    if not _POSIX:
        proc.kill()
        proc.wait()
        return
    for sig, grace in ((signal.SIGTERM, KILL_GRACE), (signal.SIGKILL, None)):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass
        if grace is not None:
            try:
                proc.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                pass
    proc.wait()


class Git:
    """One repository directory; every call bounded and read-only."""

    def __init__(self, repo, *, timeout=DEFAULT_TIMEOUT):
        if not os.path.isdir(repo):
            raise GitError("not a git repository: --repo is not a directory")
        self.repo = os.path.abspath(repo)
        self.timeout = timeout
        self.executable = resolve_git(self.repo)

    def run(self, subcommand, *args, max_output=MAX_OUTPUT):
        """(returncode, stdout bytes); GitError on timeout or a missing git,
        OutputLimit when stdout passes max_output."""
        argv = build_argv(self.repo, subcommand, args, self.executable)
        try:
            proc = subprocess.Popen(argv, shell=False, env=git_env(),
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, start_new_session=_POSIX)
        except FileNotFoundError:
            raise GitError("git not found (is it installed and on PATH?)") from None
        out = _Reader(proc.stdout, max_output)
        err = _Reader(proc.stderr, MAX_STDERR)
        out.start()
        err.start()
        deadline = time.monotonic() + self.timeout
        failure = None
        while True:
            if out.overflow.is_set() or err.overflow.is_set():
                failure = "output"
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                failure = "timeout"
                break
            step = min(_POLL, remaining)
            if proc.poll() is None:
                try:
                    proc.wait(timeout=step)
                except subprocess.TimeoutExpired:
                    pass
            elif out.is_alive() or err.is_alive():
                (out if out.is_alive() else err).join(timeout=step)
            else:
                if out.overflow.is_set() or err.overflow.is_set():
                    failure = "output"
                break
        if failure is not None:
            _kill_group(proc)
        for reader in (out, err):
            reader.join(timeout=KILL_GRACE + 1)
        if failure == "timeout":
            raise GitError(f"git timed out after {self.timeout:g} s (git {subcommand})")
        if failure == "output":
            raise OutputLimit(f"output limit exceeded (git {subcommand})")
        return proc.returncode, out.data()

    def verify_repo(self):
        code, _ = self.run("rev-parse", "--git-dir")
        if code:
            raise GitError("not a git repository: --repo")

    def resolve(self, rev):
        """Full commit hash; GitError 'unknown revision' otherwise."""
        check_rev(rev)
        code, out = self.run("rev-parse", "--verify", "--quiet", "--end-of-options",
                             rev + "^{commit}")
        text = out.decode("ascii", "replace").strip()
        if code or not text:
            raise GitError(f"unknown revision: {rev}")
        return text

    def changed_paths(self, base, head):
        code, out = self.run("diff", "--no-renames", "--name-only", "-z",
                             "--end-of-options", base, head)
        if code:
            raise GitError("git diff failed")
        return sorted(p.decode("utf-8", "surrogateescape")
                      for p in out.split(b"\0") if p)

    def blob(self, rev, path, max_bytes):
        """File bytes at rev, None when the path is absent there; OutputLimit
        past max_bytes."""
        code, out = self.run("show", "--end-of-options", f"{rev}:{path}",
                             max_output=max_bytes)
        if code:
            return None
        return out
