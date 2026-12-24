"""PreToolUse guard: keeps the verifier subagent's shell commands from writing outside temp.

Register run_verifier_write_guard.py in the verifier agent's frontmatter as a PreToolUse hook on
Bash|PowerShell|Monitor, exec form, `-I`, timeout 5, onFailure: block. It loads this file as a module,
so that Python keeps the compiled code; compiling it for every command takes 0.1 to 0.4 s. Every verifier shell command passes through it, so a
false positive costs as much as a miss: commands that read, run tests or builds, or write scratch
files must pass.

Observe mode (`--observe` after the script path, onFailure: continue): nothing is blocked. The
hook always exits 0 without output, also on bad input or an internal error, and appends one JSON
line per judged command to ~/.claude/state/verifier-write-guard.jsonl: time, verdict, milliseconds,
session, agent, tool, and for a command that would have been blocked the reason, folder and text.

Threat model
  The agent is honest but may be mis-instructed or over-helpful: it decides to "just fix it"
  through the shell (sed -i, a redirect, a Python one-liner, a helper script in the scratchpad).
  The guard is a speed bump for that agent, not a sandbox against a determined attacker who hides
  writes on purpose. Within what it models the analysis is meant to be sound: when a value cap is
  hit, a value is changed in a way the guard does not follow, or input is cut short, the value is
  unknown (never a subset or a stale value), and an unknown write target follows decision 1.

What it does
  * Acts only when tool_name is Bash, PowerShell or Monitor and agent_type is "verifier" (any
    letter case) or absent. A missing or null tool_name is analyzed as Bash (fails closed).
  * Parses the command (bash, PowerShell, cmd.exe syntax), follows `cd`, simple variables and
    command substitutions, and recurses into nested shells (bash/sh/zsh -c, cmd /c, wsl,
    powershell/pwsh -Command and -EncodedCommand, eval, find -exec, xargs), inline interpreters
    (python -c / heredoc / stdin, node -e, ruby -e, perl -e, php -r) and scripts it can read.
  * Collects every place the command would write: redirects, tee, sed -i, perl -i, awk -i inplace,
    cp/mv/rm/mkdir/touch/ln/install/truncate/dd/chmod, find -delete, curl -o/-O, wget, patch,
    tar -x/unzip/7z/rsync, PowerShell write cmdlets and [IO.File] calls, Python file APIs,
    state-changing git, package installs that change a manifest or environment, formatters with
    --write/--fix, editors.
  * Blocks (exit 2, reason on stderr) when any write lands outside the allowed locations.

Allowed write locations
  * scratchpad_dir from the hook input;
  * the user TEMP tree (%TEMP%, %TMP%, ~/AppData/Local/Temp, %LOCALAPPDATA%/Temp) in any spelling:
    C:\\..., C:/..., /c/..., /mnt/c/..., ~/..., $TEMP, $TMP, $TMPDIR, %TEMP%, $env:TEMP;
  * /tmp in bash (Git Bash mounts it on the user's TEMP), and null devices (/dev/null, NUL, $null),
    fd duplications such as 2>&1;
  * EXTRA_ALLOWED_DIRS below.
  ~/AppData/Local/Temp and %LOCALAPPDATA%/Temp stay allowed even when TEMP and TMP point elsewhere:
  they are the Windows default temp folder, which installers, compilers and test tools write to on
  their own, and nothing in a project lives there. Every root must be a drive-letter absolute path
  (C:\\... or C:/...) and pass one rule: not a drive root, and not the home folder or any folder
  above it. UNC paths, device paths (\\\\.\\, \\\\?\\), admin shares, driveless rooted paths
  (\\Users\\...), drive-relative paths ("C:x") and values with a further colon are refused, because
  each can spell the home folder or a project in a form the rule cannot compare. A refused value is
  ignored, and when TEMP or TMP is refused, /tmp is not allowed either (it would land there).
  In Python, Node and PowerShell code /tmp means C:\\tmp, which is not allowed; only bash maps /tmp
  to the temp folder, and Git Bash converts /tmp and /c/... arguments and environment values for
  the native programs it starts. Relative paths resolve against the hook input `cwd` and any `cd`
  earlier in the command. TEMP, TMP and TMPDIR set by the command itself (a prefix assignment,
  export, env, $env:, [Environment]::SetEnvironmentVariable, os.environ in a script) are the values
  child tools see (Python tempfile, Node os.tmpdir, mktemp, New-TemporaryFile, GetTempFileName).
  Python tempfile and perl File::Temp take the first usable folder of TMPDIR, TEMP, TMP and then
  their built-in list (~/AppData/Local/Temp, %SYSTEMROOT%/Temp, c:/temp, c:/tmp, /temp, /tmp, the
  working directory), skipping folders that do not exist, so every candidate up to the first one
  that exists now is a possible target.

Input passed on to a script
  A script, function or child process reads the pipe, here-string or heredoc of the command that started it.
  When that text is known, code the script runs from it is judged too: eval "$(cat)", a plain `bash` or
  `python -` inside the script, while read ... eval, exec(sys.stdin.read()), os.system(input()), a child
  process that inherits it, execSync(readFileSync(0)). Input used as a path in any other way stays unknown,
  and input that the script only parses as data (a hook fed JSON) blocks nothing.

Decisions
  1. Unresolved write targets are blocked unless the working directory at that point is itself an
     allowed location. If the guard sees a write primitive but cannot compute where it lands
     (open(f, "w") with f from a loop over unknown data, xargs rm, a variable set outside the
     command) while working in the project, it blocks and tells the verifier to use a literal
     absolute path under its scratchpad. Reason: the helpful-fix pattern is exactly "loop over the
     project files and rewrite them", and those targets are rarely literal. Cost on legitimate work
     is one retry with a literal path, and the message says how. After `cd` into temp or the
     scratchpad, computed names are tolerated, because scratch work there is the normal case; the
     price is that a computed target that escapes with ".." or an absolute variable is missed.
     Values the guard does resolve include literals,
     shell and PowerShell variables set in the command, $(mktemp), $(pwd), $(cygpath ...),
     $(cd X && pwd), Python constant propagation (os.path.join, pathlib, f-strings, tempfile,
     os.environ (keys the script sets are followed; after a change the guard cannot follow, every
     lookup counts as unknown), sys.argv, glob/os.walk/listdir loops, list and dict literals, functions, lambdas
     and methods of local classes called with known arguments, module-level names of sibling
     modules imported from an allowed location), node literals and simple constants (including
     function and arrow parameters bound at their call sites, for-of and forEach over array
     literals, os.tmpdir() and mkdtempSync), and perl/ruby literals and simple constants.
     PowerShell New-TemporaryFile, [IO.Path]::GetTempPath() and a captured New-Item result are
     modeled. A partly unknown path such as $TEMP/$x counts as being under
     its known directory. Library writers that are only guessed at by method name (df.to_csv,
     savefig, .save) block only when their target resolves outside the allowed locations.
     A write function used as a value instead of being called (o = open, partial(open, ...),
     map(os.remove, ...), a destructured or bound fs function, .call/.apply) is a write to an
     unknown target, and so are arguments the guard cannot expand ("${a[@]}", "$@", a PowerShell
     splat or array passed to a program that can write).
  2. Scripts run by path (python x.py, bash x.sh, node x.js, powershell -File x.ps1, source x)
     are scanned only when the script lives in an allowed location, either on disk or created
     earlier in the same command (cat > $T/fix.py <<EOF ... ; python $T/fix.py). Those are the
     only scripts the verifier could have written; `cat <such a script> | python - args` is
     scanned the same way, whatever the file's extension. Local modules such a script imports are
     followed (import, from pkg import sub, importlib.import_module, __import__, runpy,
     exec(open(<literal>).read()), python -m <module> from the working directory, Node
     require/import of ./files), up to MAX_IMPORTS files per command; one more resolvable local file
     blocks. Scripts elsewhere (the project's own scripts, installed tools) run unscanned: running
     existing code is verification. A script that cannot be read runs unscanned. Code larger than
     MAX_SCRIPT_BYTES blocks with a message, because analyzing part of it would not be sound and
     parsing all of it would not fit the time budget: a script file, a file the command itself
     writes and then runs, a heredoc, or -c/-e text. A data file over the limit reads as unknown.
  3. Running tests and builds is allowed: pytest, npm test, cargo test, go test, tsc, make and the
     like have no write rule, so the caches and build outputs they create are not policed. Their
     output-file flags (--junitxml, -coverprofile) are not policed either. Installing from an
     existing manifest or lockfile (npm ci, npm install with no package, yarn, uv sync,
     poetry install) is allowed for the same reason. Commands that rewrite source on purpose are
     not: formatters with --write/--fix (ruff --fix-only, golangci-lint run --fix), snapshot
     updates (jest/vitest -u, npm|yarn|pnpm test -u or --updateSnapshot, pytest --snapshot-update,
     playwright test --update-snapshots, cargo insta test --accept), npm install <pkg>, pip
     install into a non-temp environment, go get, cargo add. npm|yarn|pnpm run <script> is judged
     by the script's name: format, fmt, fix, prettier or write rewrites files, unless the name also
     says check, verify or lint without saying fix or write (format:check, check-format).
  4. git: read-only subcommands pass (status, log, diff, show, blame, grep, ls-files, rev-parse,
     fetch, branch/tag listing, config --get, stash list, worktree list, ...), as do dry runs
     (clean -n, add -n, push -n, commit --dry-run). An unrecognized subcommand (an alias, a
     plugin) counts as state-changing. State-changing subcommands are blocked unless the
     repository (-C, cwd, --git-dir, --work-tree, GIT_DIR) is inside an allowed location; clone,
     init, archive -o, format-patch, bundle create are judged by their output path, git apply
     --directory=<root> also by <root>, and git apply --unsafe-paths always blocks.
  5. Hook input that cannot be read (empty stdin, invalid JSON, a non-object, a missing or
     non-object tool_input, a missing, empty or non-string command on Bash or PowerShell) blocks:
     the hook only runs for the verifier, and failing closed matches onFailure: block, so an
     input-format change shows up at once instead of disabling the guard. A different tool, a
     different agent_type, or a Monitor call with no command (a WebSocket watch) is allowed.
     Missing cwd falls back to the hook process's working directory; missing scratchpad_dir
     leaves only the TEMP locations.
  6. Internal errors (a bug, RecursionError on pathological nesting) block with a message asking
     for a simpler command. Blocks and internal errors are logged to
     claude-verifier-write-guard.log in TEMP (or TMP), only when that value passes the root rule
     above; otherwise nothing is logged. Each entry is cut to LOG_ENTRY_MAX bytes, and the log is
     rotated to one .1 copy before an append would take it past LOG_MAX_BYTES. Analysis that runs
     past TIME_BUDGET_S (counted from process start) blocks with a "took too long" message. No
     traceback reaches Claude Code.
  7. Output: exit code 2 with a UTF-8 reason on stderr (same path as permissionDecision "deny").
     stdin is read as bytes and decoded as UTF-8 explicitly because -I drops PYTHONUTF8.
  8. PowerShell: arguments to native programs are passed on as typed (--fix, -C, --directory=X
     keep their dashes and case), the way PowerShell passes them. A Verb-Noun name counts as a
     cmdlet only when the verb is a PowerShell verb; other hyphenated names (pre-commit,
     clang-format) are native programs.

Known gaps (accepted for the threat model): code the guard cannot see (a variable command name,
`curl ... | sh`, exec()/eval() of computed strings, subprocess with computed arguments, a command
file read through an unreadable redirect, input that reaches a shell through the later commands of a
piped { ...; } or loop, `done < file`, Popen.communicate(), eval() in Node, Perl, Ruby or PHP, or
$input in PowerShell), interpreters without a write rule (R, Lua, sqlite3
statements, ImageMagick variants beyond convert/mogrify), sed's `e` command, symlinks or
junctions that point from TEMP into the project, a standard-library module that imports a
shadowing local file further down the chain, PowerShell backtick-escaped flags, writes made by
project code that a test run or an npm script executes, and tool_name or agent_type values that
are not strings.
"""
import os
import re
import sys
import time

# Extra directories where the verifier may write. Empty on purpose. The owner decides whether to add
# a throwaway project folder (for example r"~/Projects/_scratch"); "~" is expanded.
EXTRA_ALLOWED_DIRS = []

GUARDED_TOOLS = ("Bash", "PowerShell", "Monitor")
GUARDED_AGENT = "verifier"
TIME_BUDGET_S = 3.0      # measured from process start; the hook timeout is 5 s
MAX_DEPTH = 12
MAX_FINDINGS = 6
MAX_SCRIPT_BYTES = 1 << 20
VALUE_CAP = 32           # candidate values per shell word, variable, list or binding; more reads as unknown
COMBO_CAP = 16           # argument combinations per simple command; more reads as unknown
LOG_NAME = "claude-verifier-write-guard.log"
LOG_MAX_BYTES = 1 << 20
LOG_ENTRY_MAX = 64 * 1024
OBSERVE_LOG = ".claude/state/verifier-write-guard.jsonl"   # under the home folder; not in git
LOCK_WAIT_S = 0.5
OBSERVE_TEXT_MAX = 8000  # characters of a command kept in the observe log
_T0 = time.monotonic()

UNK = "\x00"   # unknown text: may contain "/", may be absolute
NAME = "\x01"  # unknown single relative path component (a file name, a number)
ARR = UNK + "\x03"  # unknown list of arguments (an array, "$@" or a PowerShell splat the guard cannot expand)
WSL_HOME = "/home/~wsl"


class _Stop(Exception):
    """Enough findings collected."""


class _Timeout(Exception):
    """Analysis exceeded the time budget."""


# --------------------------------------------------------------------------------------------
# Global state, contexts, paths
# --------------------------------------------------------------------------------------------

_DRIVE = re.compile(r"^([A-Za-z]):(/|$)")
_DRIVE_REL = re.compile(r"^([A-Za-z]):(?!/)")
_MSYS = re.compile(r"^/([A-Za-z])(/|$)")
_MNT = re.compile(r"^/(?:mnt|cygdrive)/([A-Za-z])(/|$)")
_NULLS = {"/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty", "/dev/zero", "nul", "nul:", "con",
          "con:", "$null", "-", "/dev/fd/0", "/dev/fd/1", "/dev/fd/2"}
_SENTINELS = re.compile(r"[\x00\x01*?\[]")


class _Created(dict):
    """Files the command itself writes, by resolved path. Git Bash's /tmp/x and the native spelling of the same
    file (TEMP/x, which is what a native program receives after msys conversion) share one key."""

    def __init__(self, tmp):
        dict.__init__(self)
        self.tmp = tmp

    def _k(self, p):
        if self.tmp and isinstance(p, str) and (p == "/tmp" or p.startswith("/tmp/")):
            return self.tmp + p[4:]
        return p

    def __contains__(self, p):
        return dict.__contains__(self, self._k(p))

    def __getitem__(self, p):
        return dict.__getitem__(self, self._k(p))

    def __setitem__(self, p, v):
        if isinstance(v, str) and not isinstance(v, _Big) and len(v) > MAX_SCRIPT_BYTES // 4 and \
                (len(v) > MAX_SCRIPT_BYTES or len(v.encode("utf-8", "replace")) > MAX_SCRIPT_BYTES):
            v = _big(p)   # same rule as a file read from disk
        dict.__setitem__(self, self._k(p), v)

    def get(self, p, d=None):
        return dict.get(self, self._k(p), d)


class G:
    """Per-invocation state shared by every context."""

    def __init__(self, scratch, deadline):
        self.deadline = deadline
        self.ticks = 0
        self.findings = []
        self.top = None
        self.scanned = set()   # (script, language, arguments, content) + _scan_state of each script scanned
        self.trees = {}        # parsed Python code; the analysis never changes a tree
        self.jsloaded = set()  # (file, arguments) + _scan_state of local Node files followed through require/import
        home = os.path.expanduser("~")
        self.home_os = home
        self.home = _norm_abs(home) or "c:/users/unknown"
        self.temp_os = os.environ.get("TEMP") or os.environ.get("TMP") or os.path.join(home, "AppData", "Local", "Temp")
        self.created = _Created((_norm_abs(self.temp_os) or "").rstrip("/") or None)
        cands = [os.environ.get("TEMP"), os.environ.get("TMP"), os.path.join(home, "AppData", "Local", "Temp")]
        lad = os.environ.get("LOCALAPPDATA")
        if lad:
            cands.append(os.path.join(lad, "Temp"))
        roots = set()
        # Git Bash mounts /tmp on the user's temp folder, so /tmp is allowed only while TEMP and TMP (when set)
        # pass the root rule. A TEMP spelled as a share or device path of the home folder disables it.
        if all(_root_forms(t, self.home) for t in (os.environ.get("TEMP"), os.environ.get("TMP")) if t):
            roots.add("/tmp")
        for c in cands:
            roots.update(_root_forms(c, self.home))
        self.scratch_os = None
        sp = _root_forms(scratch, self.home)
        if sp:
            roots.update(sp)
            self.scratch_os = scratch
        for d in EXTRA_ALLOWED_DIRS:
            roots.update(_root_forms(os.path.expanduser(d), self.home))
        self.roots = sorted(roots)

    def tick(self):
        self.ticks += 1
        if not (self.ticks & 511) and time.monotonic() > self.deadline:
            raise _Timeout()

    def allowed(self, p):
        for r in self.roots:
            if p == r or p.startswith(r + "/"):
                return True
        return False

    def add(self, status, kind, display, resolved=None):
        key = (status, kind, display)
        for f in self.findings:
            if f[:3] == key:
                return
        self.findings.append((status, kind, display, resolved))
        if len(self.findings) >= MAX_FINDINGS:
            raise _Stop()


def _realpath(p):
    try:
        return os.path.realpath(p)
    except Exception:
        return p


def _sane_root(p, home):
    """One rule for every allowed root: not a drive root, the msys root, a UNC server or share root, and not
    the home folder or any folder above it."""
    if not p or p == "/" or re.fullmatch(r"[a-z]:/?", p) or re.fullmatch(r"/{2,3}[^/]*(?:/[^/]*)?", p):
        return False
    if home == p or home.startswith(p + "/"):
        return False
    return True


def _root_forms(value, home):
    """Normalized forms of a directory taken from the environment or the hook input, or [] when the value
    is not a drive-letter absolute path (C:\\... or C:/...) or fails the root rule. UNC paths, device paths
    (\\\\.\\, \\\\?\\), admin shares, driveless rooted paths (\\Users\\...), drive-relative paths ("C:x") and
    any further colon (an alternate data stream) are refused: each can name the home folder or a project in
    a spelling the root rule cannot compare. Both the value and its resolved form (junctions, 8.3 names)
    must pass."""
    if not value or not isinstance(value, str) or not re.match(r"^[A-Za-z]:[\\/][^:]*$", value):
        return []
    forms = [value, _realpath(value)]
    out = []
    for v in forms:
        p = _norm_abs(v)
        if not p or not re.match(r"^[a-z]:/", p) or not _sane_root(p, home):
            return []
        out.append(p)
    return out


def _norm_abs(p):
    if not p or not isinstance(p, str):
        return None
    st, v = norm_path(p, None, None)
    return v if st == "path" else None


def norm_path(raw, cwd, g, wsl=False):
    """Return ("null", None), ("unknown", None) or ("path", normalized lowercase absolute path).

    A path with unknown parts (UNK/NAME sentinels or glob characters) is cut to the directory that
    precedes the first unknown segment, so "$TEMP/$x/out" reads as "under $TEMP".
    """
    if raw is None:
        return ("unknown", None)
    s = raw.strip()
    if not s:
        return ("unknown", None)
    low = s.lower()
    if low in _NULLS or low.startswith("/dev/fd/") or low.startswith("/proc/self/fd/"):
        return ("null", None)
    if s[0] == UNK:
        return ("unknown", None)
    s = s.replace("\\", "/")
    if s == "~" or s.startswith("~/"):
        home = WSL_HOME if wsl else (g.home if g else None)
        if home is None:
            return ("unknown", None)
        s = home + s[1:]
    elif s.startswith("~"):
        return ("unknown", None)
    m = _MNT.match(s)
    if m:
        s = m.group(1) + ":/" + s[m.end():]
    elif not wsl:
        m = _MSYS.match(s)
        if m:
            s = m.group(1) + ":/" + s[m.end():]
    if _DRIVE.match(s):
        root, rest = s[:2].lower(), s[2:]
    elif s.startswith("//"):
        root, rest = "/", s[1:]
    elif s.startswith("/"):
        root, rest = "", s
    else:
        m = _DRIVE_REL.match(s)
        if m:
            s = s[2:]
            if cwd is None or not cwd.startswith(m.group(1).lower() + ":"):
                return ("unknown", None)
        if cwd is None:
            return ("unknown", None)
        if s[0] in (UNK,):
            return ("unknown", None)
        return norm_path(cwd + "/" + s, None, g, wsl)
    segs = []
    for seg in rest.split("/"):
        if seg == "" or seg == ".":
            continue
        if seg == "..":
            if segs:
                segs.pop()
            continue
        segs.append(seg)
    out = []
    for seg in segs:
        if _SENTINELS.search(seg):
            break
        out.append(seg)
    path = (root + "/" + "/".join(out)) if out else (root or "/")
    if root == "/" and out:
        path = "/" + path
    return ("path", path.lower().rstrip("/") or "/")


def show(s):
    if s is None:
        return "<?>"
    s = s.replace(UNK, "<?>").replace(NAME, "<name>")
    return s if len(s) <= 160 else s[:157] + "..."


class _Stdin:
    """Standard input that a script, function or child process inherits: its text, or None when the guard does not
    know it. used: a command that may have read part of it has run, so the text is no longer exactly what `cat`
    returns. Code run from it is still judged by the whole text."""
    __slots__ = ("text", "used")

    def __init__(self, text):
        self.text, self.used = text, False


_STDIN_PATHS = ("/dev/stdin", "/dev/fd/0", "/proc/self/fd/0")
_SUBST_PATH = "/dev/fd/63"   # what <(cmd) expands to; its output is kept in G.created under this name


class Ctx:
    """Evaluation context for one shell/interpreter scope."""
    __slots__ = ("g", "cwd", "env", "depth", "wsl", "argv", "script", "dirs", "venv", "shell", "psvars", "funcs",
                 "active", "native", "stdin")

    def __init__(self, g, cwd, shell="bash"):
        self.g = g
        self.cwd = cwd
        self.env = {}
        self.depth = 0
        self.wsl = False
        self.argv = None
        self.script = None
        self.dirs = []
        self.venv = None
        self.shell = shell
        self.psvars = {}
        self.funcs = {}
        self.active = frozenset()
        self.stdin = None      # _Stdin that commands without a pipe or redirect of their own read
        self.native = False    # writes here are made by PowerShell itself ("/tmp" is <drive>:/tmp)

    def child(self, **kw):
        c = Ctx.__new__(Ctx)
        for k in Ctx.__slots__:
            setattr(c, k, getattr(self, k))
        c.env = dict(self.env)
        c.dirs = list(self.dirs)
        c.psvars = dict(self.psvars)
        c.depth = self.depth + 1
        for k, v in kw.items():
            setattr(c, k, v)
        return c

    def resolve(self, target, base=False):
        return norm_path(target, self.cwd if base is False else base, self.g, self.wsl)

    def write(self, kind, target, base=False, native=False):
        """native: the path is opened by a native Windows program (Python, Node or PowerShell code), where
        "/tmp/x" means <drive>:/tmp/x, not the msys /tmp that bash maps to the temp folder."""
        b = self.cwd if base is False else base
        if (native or self.native) and not self.wsl:
            target = _native_path(target, b)
        st, p = norm_path(target, b, self.g, self.wsl)
        if st == "null":
            return
        if st == "unknown":
            self.unresolved(kind, show(target), b)
            return
        if self.g.allowed(p):
            return
        self.g.add("outside", kind, show(target), p)

    def unresolved(self, kind, detail, base=False):
        """A write whose target the guard cannot compute. Tolerated while the working directory at that point is
        itself an allowed location (scratch work with computed names); blocked otherwise."""
        b = self.cwd if base is False else base
        if b is not None and self.g.allowed(b):
            return
        self.g.add("unresolved", kind, detail)

    def block(self, kind, detail):
        self.g.add("outside", kind, detail, detail)

    def deeper(self):
        if self.depth >= MAX_DEPTH:
            self.g.add("unresolved", "nesting", "nested shells/interpreters too deep to analyze")
            return False
        return True


def _native_path(target, cwd):
    """A path written in Windows program code: a leading single "/" is the root of the current drive."""
    t = target.replace("\\", "/") if isinstance(target, str) else target
    if isinstance(t, str) and t.startswith("/") and not t.startswith("//"):
        drive = cwd[:2] if cwd and re.match(r"^[a-z]:", cwd) else "c:"
        return drive + t
    return target


def _msys_arg(a, g):
    """An argument or environment value as a native program receives it from Git Bash: msys converts /tmp
    (and /tmp/...) to the Windows temp folder, also after "name=" in --opt=/tmp/x."""
    if not isinstance(a, str):
        return a
    m = re.match(r"^((?:-{1,2}[\w.-]+=|[A-Za-z_]\w*=)?)/tmp(/.*)?$", a, re.S)
    if m:
        return m.group(1) + g.temp_os.replace("\\", "/").rstrip("/") + (m.group(2) or "")
    m = re.match(r"^((?:-{1,2}[\w.-]+=|[A-Za-z_]\w*=)?)/([A-Za-z])(/.*)?$", a, re.S)
    if m:
        return m.group(1) + m.group(2) + ":" + (m.group(3) or "/")   # /c/x is C:/x
    return a


def _shell_env(ctx, nm):
    """Candidate values the command's shell gives environment variable nm (case-insensitive, as on Windows),
    as a native child sees them; None when the shell did not set it."""
    for k, v in ctx.env.items():
        if k.upper() == nm:
            if ctx.shell == "bash" and not ctx.wsl:
                v = [_msys_arg(x, ctx.g) for x in v]
            return v
    return None


def _env_first(ctx, names):
    """Value of the first of names that is set for a native child: the shell's assignment, else the inherited
    environment. A list of candidates (UNK when unknown), or None when none is set."""
    for nm in names:
        v = _shell_env(ctx, nm)
        if v is not None:
            if any(x == "" for x in v) and len(v) == 1:
                continue
            return v
        e = os.environ.get(nm)
        if e:
            return [e]
    return None


def _dir_now(path, cwd):
    """True when path (a literal) is an existing folder at analysis time."""
    if not isinstance(path, str) or not path or UNK in path or NAME in path:
        return False
    st, q = norm_path(_native_path(path, cwd), cwd, None)
    if st != "path" or not re.match(r"^[a-z]:/", q):
        return False
    try:
        return os.path.isdir(q[0].upper() + q[1:])
    except Exception:
        return False


def _tmp_fallbacks(g, cwd):
    """What CPython's tempfile (and File::Spec on Windows) tries after TMPDIR, TEMP and TMP: the user's
    AppData/Local/Temp, %SYSTEMROOT%/Temp, c:/temp, c:/tmp, /temp, /tmp, and finally the working directory."""
    sr = os.environ.get("SYSTEMROOT")
    out = [os.path.join(g.home_os, "AppData", "Local", "Temp")]
    out.append(os.path.join(sr, "Temp") if sr else "%SYSTEMROOT%/Temp")
    out += ["c:/temp", "c:/tmp", "/temp", "/tmp", cwd or UNK]
    return out


def _tmp_chain(cands, g, cwd):
    """Temp-folder candidates in the order a runtime tries them. It takes the first usable folder, so every
    candidate up to and including the first one that exists now is possible (a missing folder is skipped at run
    time); the rest are not."""
    out = []
    for c in cands:
        if c is None or c == "":
            continue
        if c not in out:
            out.append(c)
        if _dir_now(c, cwd):
            break
    return out or [UNK]


def _dirname(p):
    p = p.replace("\\", "/").rstrip("/")
    i = p.rfind("/")
    if i < 0:
        return "."
    if i == 0:
        return "/"
    return p[:i]


def _basename(p):
    p = p.replace("\\", "/").rstrip("/")
    return p.rsplit("/", 1)[-1]


def _join(a, b):
    if not a:
        return b
    if not b:
        return a
    bb = b.replace("\\", "/")
    if bb.startswith("/") or _DRIVE.match(bb) or bb.startswith("~"):
        return b
    return a.rstrip("/\\") + "/" + b


def _read_file(g, p):
    """Read a normalized path from disk (only used for scripts in allowed locations)."""
    if re.match(r"^[a-z]:", p):
        osp = p[0].upper() + p[1:]
    elif p == "/tmp" or p.startswith("/tmp/"):
        osp = g.temp_os.rstrip("\\/") + p[4:]
    else:
        return None
    try:
        with open(osp, "rb") as f:
            data = f.read(MAX_SCRIPT_BYTES + 1)
    except Exception:
        return None
    if len(data) > MAX_SCRIPT_BYTES:
        return _big(p)
    return data.decode("utf-8", "replace")


class _Big(str):
    """Content of a file over MAX_SCRIPT_BYTES. It reads as unknown text (UNK), so data consumers (read, xargs,
    a pipe) treat it as unknown, and every analyzer that would run it as code blocks instead of analyzing a
    truncated copy."""
    path = None


def _big(path):
    b = _Big(UNK)
    b.path = path
    return b


def _too_big(code, ctx):
    """Code over MAX_SCRIPT_BYTES blocks, whatever its source (a script file, a file the command writes, a
    heredoc, -c/-e text): parsing it could not finish inside the time budget. The top-level command itself is
    bounded by the time budget alone."""
    if isinstance(code, _Big):
        ctx.g.add("big", "script", show(code.path or UNK))
        return True
    if isinstance(code, str) and code is not ctx.g.top and len(code) > MAX_SCRIPT_BYTES:
        ctx.g.add("big", "inline code", "(%d characters)" % len(code))
        return True
    return False


# --------------------------------------------------------------------------------------------
# Generic option parsing
# --------------------------------------------------------------------------------------------

def gnu(args, short_val="", long_val=(), first_pos_stops=False):
    """GNU-style split into ([(name, value)], positionals)."""
    opts, pos = [], []
    i, n = 0, len(args)
    while i < n:
        a = args[i]
        if a == "--":
            pos.extend(args[i + 1:])
            break
        if a.startswith("--") and len(a) > 2:
            k, eq, v = a[2:].partition("=")
            if eq:
                opts.append((k, v))
            elif k in long_val and i + 1 < n:
                opts.append((k, args[i + 1]))
                i += 1
            else:
                opts.append((k, None))
        elif a.startswith("-") and len(a) > 1 and a[1] != UNK:
            j = 1
            while j < len(a):
                ch = a[j]
                if ch in short_val:
                    v = a[j + 1:]
                    if not v and i + 1 < n:
                        v = args[i + 1]
                        i += 1
                    opts.append((ch, v))
                    break
                opts.append((ch, None))
                j += 1
        else:
            pos.append(a)
            if first_pos_stops:
                pos.extend(args[i + 1:])
                break
        i += 1
    return opts, pos


def has(opts, *names):
    return any(k in names for k, _ in opts)


def val(opts, *names):
    v = None
    for k, x in opts:
        if k in names:
            v = x
    return v


def _cmdname(a0):
    nm = a0.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].lower()
    for suf in (".exe", ".com"):
        if nm.endswith(suf):
            nm = nm[:-len(suf)]
    if re.fullmatch(r"python[\d.]*w?|pyw?|python[\d.]*-dbg", nm):
        return "python"
    return nm


def _quote_legacy(a):
    if a and not re.search(r"\s", a) or (len(a) > 1 and a[0] == a[-1] == '"'):
        return a
    return '"' + a + '"'


def _quote_win(a):
    if a and not re.search(r'[\s"]', a):
        return a
    return '"' + a.replace('"', '\\"') + '"'


# --------------------------------------------------------------------------------------------
# Bash lexer
# --------------------------------------------------------------------------------------------

_RUN = re.compile(r"[^\s'\"\\$`;&|<>()]+")
_DQ_RUN = re.compile(r'[^"\\$`]+')
_HD_RUN = re.compile(r"[^\\$`]+")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_ASSIGN = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)(\[[^\]]*\])?(\+?)=")
_FDNUM = re.compile(r"\d+$")
_START_WORDS = {"then", "do", "else", "elif", "if", "while", "until", "!", "{", "time", "}", "fi", "done"}


class W:
    """A shell word: list of parts.
    ('l', text, quoted) | ('v', name, op, arg, quoted, index) | ('s', toks, quoted) | ('a',)
    | ('p', dir, toks) | ('A',)"""
    __slots__ = ("parts",)

    def __init__(self, parts):
        self.parts = parts

    def lit(self):
        out = []
        for p in self.parts:
            if p[0] != "l":
                return None
            out.append(p[1])
        return "".join(out)

    def quoted(self):
        return any(p[0] == "l" and p[2] for p in self.parts)


class R:
    __slots__ = ("fd", "op", "target", "body", "bquoted", "delim")

    def __init__(self, fd, op):
        self.fd, self.op = fd, op
        self.target = self.body = self.delim = None
        self.bquoted = False


class BashParser:
    def __init__(self, text, g):
        self.s = text
        self.n = len(text)
        self.i = 0
        self.g = g
        self.pend = []

    def parse(self, stop=False):
        s, n = self.s, self.n
        toks = []
        depth = 0
        start = True
        dbr = False
        while self.i < n:
            self.g.tick()
            c = s[self.i]
            if c in " \t\r\f\v":
                self.i += 1
                continue
            if c == "\\" and self.i + 1 < n and s[self.i + 1] == "\n":
                self.i += 2
                continue
            if c == "\n":
                toks.append("\n")
                self.i += 1
                if self.pend:
                    self._heredocs()
                start = True
                continue
            if c == "#":
                j = s.find("\n", self.i)
                self.i = n if j < 0 else j
                continue
            if c == ")":
                self.i += 1
                if depth == 0 and stop:
                    return toks
                depth = max(0, depth - 1)
                toks.append(")")
                start = False
                continue
            if c == "(":
                is_for = toks and isinstance(toks[-1], W) and toks[-1].lit() == "for"
                if s.startswith("((", self.i) and (start or is_for):
                    ar = self._arith(self.i + 2)
                    if ar is not None:
                        # (( expr )) runs like `: <expr>`: its command substitutions run, the value is a number
                        self.i, subs = ar
                        if not is_for:
                            toks.append(W([("l", ":", False)]))
                        toks.append(W([("a", subs)]))
                        start = False
                        continue
                    # "((" whose inner "(" does not close with "))" is two subshells, as in bash
                depth += 1
                toks.append("(")
                self.i += 1
                start = True
                continue
            if c in ";&|":
                op = c
                for cand in (";;&", ";;", ";&", "&&", "||", "|&", "&>>", "&>"):
                    if s.startswith(cand, self.i):
                        op = cand
                        break
                self.i += len(op)
                if op.startswith("&>"):
                    toks.append(self._redir("&", op[1:]))
                    continue
                toks.append(op)
                start = True
                continue
            if c in "<>":
                if dbr:
                    toks.append(W([("l", c, False)]))
                    self.i += 1
                    continue
                if not (self.i + 1 < n and s[self.i + 1] == "("):
                    toks.append(self._redir(None, None))
                    continue
            before = self.i
            w = self._word()
            if self.i == before:
                self.i += 1
                continue
            if self.i < n and s[self.i] in "<>" and not dbr and not (self.i + 1 < n and s[self.i + 1] == "("):
                lit = w.lit()
                if lit is not None and _FDNUM.match(lit) and not w.quoted():
                    toks.append(self._redir(lit, None))
                    continue
            lit = w.lit()
            if start and lit == "[[":
                dbr = True
            elif lit == "]]":
                dbr = False
            toks.append(w)
            start = lit in _START_WORDS
        return toks

    def _arith(self, j):
        """j is just past "((" or "$((". Return (end, substitutions) for an arithmetic expression, or None when
        the inner "(" closes without a directly following ")" (bash then reads "( (" or "$( (")."""
        s, n = self.s, self.n
        depth, k = 1, j
        while k < n:
            self.g.tick()
            c = s[k]
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    break
            k += 1
        if k >= n:
            return n, self._subs_in(j, n)
        if k + 1 >= n or s[k + 1] != ")":
            return None
        return k + 2, self._subs_in(j, k)

    def _subs_in(self, j, k):
        """Parse the command substitutions inside s[j:k] (arithmetic text)."""
        s = self.s
        subs = []
        save = self.i
        m = j
        while m < k:
            self.g.tick()
            c = s[m]
            if c == "$" and s.startswith("$(", m) and not s.startswith("$((", m):
                self.i = m + 2
                subs.append(self.parse(stop=True))
                m = max(self.i, m + 2)
                continue
            if c == "`":
                self.i = m
                tmp = []
                self._backtick(tmp, True)
                subs.extend(x[1] for x in tmp)
                m = max(self.i, m + 1)
                continue
            m += 1
        self.i = save
        return subs

    def _redir(self, fd, op):
        s, n = self.s, self.n
        if op is None:
            op = ">"
            for cand in ("<<<", "<<-", "<<", "<>", "<&", "<", ">>", ">|", ">&", ">"):
                if s.startswith(cand, self.i):
                    op = cand
                    break
            self.i += len(op)
        r = R(fd, op)
        while self.i < n and s[self.i] in " \t":
            self.i += 1
        if self.i >= n or s[self.i] in "\n;&|()<>":
            return r
        w = self._word()
        if op in ("<<", "<<-"):
            txt = []
            quoted = False
            for p in w.parts:
                if p[0] == "l":
                    txt.append(p[1])
                    quoted = quoted or p[2]
                elif p[0] == "v":
                    txt.append("$" + p[1])
            r.delim = "".join(txt)
            r.bquoted = quoted
            self.pend.append(r)
        elif op in (">&", "<&"):
            lit = w.lit()
            if lit is not None and re.fullmatch(r"\d*-?", lit):
                r.target = None
            elif op == ">&":
                r.target = w
        else:
            r.target = w
        return r

    def _heredocs(self):
        s, n = self.s, self.n
        for r in self.pend:
            lines = []
            while self.i < n:
                j = s.find("\n", self.i)
                if j < 0:
                    line, nxt = s[self.i:], n
                else:
                    line, nxt = s[self.i:j], j + 1
                self.i = nxt
                cmp_ = line.rstrip("\r")
                if r.op == "<<-":
                    cmp_ = cmp_.lstrip("\t")
                    line = line.lstrip("\t")
                if cmp_ == r.delim:
                    break
                lines.append(line)
                self.g.tick()
            r.body = "\n".join(lines) + ("\n" if lines else "")
        self.pend = []

    def _word(self):
        s, n = self.s, self.n
        parts = []
        st = self.i
        tick = self.g.tick
        while self.i < n:
            tick()
            c = s[self.i]
            if c in " \t\r\n\f\v;&|":
                break
            if c in "()":
                if c == "(" and self.i > st and _assign_prefix(parts):
                    self.i += 1
                    inner = self.parse(stop=True)
                    parts.append(("A", [t for t in inner if isinstance(t, W)]))
                    continue
                break
            if c in "<>":
                if self.i + 1 < n and s[self.i + 1] == "(":
                    self.i += 2
                    inner = self.parse(stop=True)
                    parts.append(("p", c, inner))
                    continue
                break
            if c == "'":
                j = s.find("'", self.i + 1)
                if j < 0:
                    j = n
                parts.append(("l", s[self.i + 1:j], True))
                self.i = j + 1
                continue
            if c == '"':
                self._dquote(parts)
                continue
            if c == "\\":
                if self.i + 1 < n:
                    if s[self.i + 1] == "\n":
                        self.i += 2
                        continue
                    parts.append(("l", s[self.i + 1], True))
                    self.i += 2
                    continue
                self.i += 1
                continue
            if c == "$":
                self._dollar(parts, False)
                continue
            if c == "`":
                self._backtick(parts, False)
                continue
            m = _RUN.match(s, self.i)
            if not m:
                parts.append(("l", c, False))
                self.i += 1
                continue
            parts.append(("l", m.group(), False))
            self.i = m.end()
        return W(parts)

    def _dquote(self, parts, heredoc=False):
        s, n = self.s, self.n
        if not heredoc:
            self.i += 1
        buf = []
        run = _HD_RUN if heredoc else _DQ_RUN
        tick = self.g.tick
        while self.i < n:
            tick()
            c = s[self.i]
            if c == '"' and not heredoc:
                self.i += 1
                break
            if c == "\\" and self.i + 1 < n:
                d = s[self.i + 1]
                if d in "$`\\\n" or (d == '"' and not heredoc):
                    if d != "\n":
                        buf.append(d)
                    self.i += 2
                    continue
                buf.append(c)
                self.i += 1
                continue
            if c == "$" or c == "`":
                if buf:
                    parts.append(("l", "".join(buf), True))
                    buf = []
                if c == "$":
                    self._dollar(parts, True)
                else:
                    self._backtick(parts, True)
                continue
            m = run.match(s, self.i)
            if m:
                buf.append(m.group())
                self.i = m.end()
            else:
                buf.append(c)
                self.i += 1
        if buf:
            parts.append(("l", "".join(buf), True))

    def _dollar(self, parts, quoted):
        s, n, i = self.s, self.n, self.i
        nx = s[i + 1] if i + 1 < n else ""
        if nx == "(":
            if s.startswith("$((", i):
                ar = self._arith(i + 3)
                if ar is not None:
                    self.i, subs = ar
                    parts.append(("a", subs))
                    return
            self.i = i + 2
            inner = self.parse(stop=True)
            parts.append(("s", inner, quoted))
            return
        if nx == "{":
            j = self._match_brace(i + 2)
            parts.append(_param(s[i + 2:j], quoted))
            self.i = min(n, j + 1)
            return
        if nx == "'" and not quoted:
            self.i = i + 2
            parts.append(("l", self._ansi_c(), True))
            return
        if nx == '"' and not quoted:
            self.i = i + 1
            self._dquote(parts)
            return
        m = _IDENT.match(s, i + 1)
        if m:
            parts.append(("v", m.group(), None, None, quoted, None))
            self.i = m.end()
            return
        if nx and nx in "0123456789@*#?$!-":
            parts.append(("v", nx, None, None, quoted, None))
            self.i = i + 2
            return
        parts.append(("l", "$", quoted))
        self.i = i + 1

    def _match_brace(self, j):
        s, n = self.s, self.n
        depth = 1
        while j < n:
            c = s[j]
            if c == "\\":
                j += 2
                continue
            if c == "'":
                k = s.find("'", j + 1)
                j = n if k < 0 else k + 1
                continue
            if c == "{" and j > 0 and s[j - 1] == "$":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return j
            j += 1
        return n

    def _ansi_c(self):
        s, n = self.s, self.n
        out = []
        esc = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", "'": "'", '"': '"', "a": "\a", "e": "\x1b", "0": "\0"}
        while self.i < n:
            c = s[self.i]
            if c == "'":
                self.i += 1
                break
            if c == "\\" and self.i + 1 < n:
                d = s[self.i + 1]
                if d == "x":
                    m = re.match(r"[0-9a-fA-F]{1,2}", s[self.i + 2:self.i + 4])
                    if m:
                        out.append(chr(int(m.group(), 16)))
                        self.i += 2 + len(m.group())
                        continue
                out.append(esc.get(d, d))
                self.i += 2
                continue
            out.append(c)
            self.i += 1
        return "".join(out).replace("\0", "")

    def _backtick(self, parts, quoted):
        s, n = self.s, self.n
        j = self.i + 1
        buf = []
        while j < n:
            c = s[j]
            if c == "\\" and j + 1 < n and s[j + 1] in "`$\\":
                buf.append(s[j + 1])
                j += 2
                continue
            if c == "`":
                break
            buf.append(c)
            j += 1
        self.i = min(n, j + 1)
        inner = BashParser("".join(buf), self.g).parse()
        parts.append(("s", inner, quoted))


def _assign_prefix(parts):
    if len(parts) != 1 or parts[0][0] != "l" or parts[0][2]:
        return False
    return bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*\+?=", parts[0][1]))


_PARAM = re.compile(r"(#)?([A-Za-z_][A-Za-z0-9_]*|[0-9]+|[@*#?$!-])(\[[^\]]*\])?(.*)$", re.S)
_PARAM_OPS = (":-", ":=", ":+", ":?", "-", "=", "+", "?", "%%", "%", "##", "#", "//", "/", "^^", "^", ",,", ",")


def _param(content, quoted):
    m = _PARAM.match(content)
    if not m:
        return ("v", "?", "?unknown", None, quoted, None)
    if m.group(1) and m.group(2) != "#" or (m.group(1) and not m.group(4)):
        return ("a",)
    name, idx, rest = m.group(2), m.group(3), m.group(4)
    op, arg = None, None
    sub = re.fullmatch(r":\s*(-?\d+)(?::\s*(-?\d+))?", rest or "")
    if sub:
        return ("v", name, "substr", (int(sub.group(1)), sub.group(2)), quoted, idx)
    if rest:
        for o in _PARAM_OPS:
            if rest.startswith(o):
                op, arg = o, rest[len(o):]
                break
        else:
            op = "?unknown"
    return ("v", name, op, arg, quoted, idx)


# --------------------------------------------------------------------------------------------
# Bash evaluation
# --------------------------------------------------------------------------------------------

def run_bash_text(text, ctx):
    if _too_big(text, ctx):
        return None
    if not text or not text.strip():
        return None
    if ctx.depth > MAX_DEPTH:
        ctx.g.add("unresolved", "nesting", "nested shells/interpreters too deep to analyze")
        return None
    toks = BashParser(text, ctx.g).parse()
    return run_bash(toks, ctx)


def run_bash(toks, ctx):
    words, redirs = [], []
    prev_out, piped = None, False
    stack = []
    last = None
    n = len(toks)
    k = -1
    while k < n:
        k += 1
        t = toks[k] if k < n else ";"
        if isinstance(t, W):
            if not words and not redirs and k + 1 < n and t.lit() == "function" and isinstance(toks[k + 1], W):
                j = _func_def(toks, k + 2, toks[k + 1].lit(), ctx)
                if j is not None:
                    k = j - 1
                    continue
            words.append(t)
            continue
        if isinstance(t, R):
            redirs.append(t)
            continue
        if t == "(" and len(words) == 1 and not redirs and k + 1 < n and toks[k + 1] == ")":
            j = _func_def(toks, k + 2, words[0].lit(), ctx)
            if j is not None:
                words = []
                k = j - 1
                continue
        group_in = _Stdin(prev_out) if t == "(" and piped and not words and not redirs else ctx.stdin
        if words or redirs:
            out = exec_simple(words, redirs, ctx, prev_out if piped else None, piped)
            words, redirs = [], []
            last = out
        if t in ("|", "|&"):
            piped, prev_out = True, last
        else:
            if piped and t not in ("\n",):
                last = last if t not in (";", "&&", "||", "&") else last
            piped, prev_out = False, None
        if t == "(":
            stack.append((ctx.cwd, dict(ctx.env), ctx.stdin))
            ctx.stdin = group_in
        elif t == ")" and stack:
            ctx.cwd, ctx.env, ctx.stdin = stack.pop()
    return last


def _func_def(toks, j, name, ctx):
    """Record a shell function body (run later, at call time, with its real arguments)."""
    if not name or not re.fullmatch(r"[\w.:+\-]+", name):
        return None
    n = len(toks)
    if j + 1 < n and toks[j] == "(" and toks[j + 1] == ")":
        j += 2
    while j < n and toks[j] == "\n":
        j += 1
    if j >= n:
        return None
    t = toks[j]
    if isinstance(t, W) and t.lit() == "{":
        depth, k = 1, j + 1
        while k < n:
            x = toks[k]
            if isinstance(x, W):
                lit = x.lit()
                if lit == "{":
                    depth += 1
                elif lit == "}":
                    depth -= 1
                    if depth == 0:
                        break
            k += 1
        ctx.funcs[name] = toks[j + 1:k]
        return k + 1
    if t == "(":
        depth, k = 1, j + 1
        while k < n:
            if toks[k] == "(":
                depth += 1
            elif toks[k] == ")":
                depth -= 1
                if depth == 0:
                    break
            k += 1
        ctx.funcs[name] = toks[j:k + 1]
        return k + 1
    return None


def _call_func(name, argv, ctx, stdin):
    if not ctx.deeper():
        return None
    c = ctx.child(argv=list(argv), active=ctx.active | {name})
    c.env = ctx.env
    out = run_bash(ctx.funcs[name], c)
    ctx.cwd = c.cwd
    return out


def _assignment(w):
    if not w.parts or w.parts[0][0] != "l" or w.parts[0][2]:
        return None
    m = _ASSIGN.match(w.parts[0][1])
    if not m:
        return None
    rest = w.parts[0][1][m.end():]
    parts = ([("l", rest, False)] if rest else []) + list(w.parts[1:])
    return (m.group(1), W(parts), bool(m.group(3)))


_LEAD_RESV = {"then", "do", "else", "elif", "if", "while", "until", "!", "{", "}", "time", "fi", "done", "esac",
              "coproc"}


def exec_simple(words, redirs, ctx, stdin, piped):
    saved = ctx.stdin
    if stdin is not None or piped:
        ctx.stdin = _Stdin(stdin)   # a $(cat) in the words of a piped command reads the pipe
    try:
        out = _exec_simple(words, redirs, ctx, stdin, piped)
    finally:
        moved, ctx.stdin = ctx.stdin, saved
    if [w.lit() for w in words] == ["exec"] and any(r.op in ("<", "<<", "<<-", "<<<") for r in redirs):
        ctx.stdin = moved           # exec < file: the rest of the shell reads it
    return out


def _exec_simple(words, redirs, ctx, stdin, piped):
    g = ctx.g
    k = 0
    while k < len(words) and words[k].lit() in _LEAD_RESV:
        k += 1
    words = words[k:]
    assigns = []
    k = 0
    while k < len(words):
        a = _assignment(words[k])
        if a is None:
            break
        assigns.append(a)
        k += 1
    rest = words[k:]
    if rest:
        head = rest[0].lit()
        if head in ("for", "select") and len(rest) >= 2:
            name = rest[1].lit()
            vals = []
            if name is None:
                expand_word(rest[1], ctx)  # for (( init; cond; step )): run its substitutions
                return None
            if len(rest) > 2 and rest[2].lit() == "in":
                for w in rest[3:]:
                    if w.lit() in (";", "do"):
                        break
                    for v in expand_word(w, ctx):
                        vals.extend(v.split() if _splittable(w) else [v])
            else:
                vals = list(ctx.argv[1:]) if ctx.argv is not None else [UNK]
            if name:
                ctx.env[name] = _cap(vals)
            return None
        if head in ("case", "function", "[[", "[", "test"):
            for w in rest:
                expand_word(w, ctx)
            return None
        if head in ("export", "declare", "typeset", "local", "readonly") and not redirs:
            # name=value arguments keep every candidate value (dispatching each combination would keep one)
            for w in rest[1:]:
                a = _assignment(w)
                if a is not None:
                    _assign_var(a, ctx)
                else:
                    for v in expand_word(w, ctx):
                        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", v) and head != "export":
                            ctx.env.setdefault(v, [""])
            return None
    stdin_content = stdin
    unk_in = False     # stdin comes from a redirect whose content the guard cannot read
    passed_on = None   # $(</dev/stdin): the inherited input, as from cat
    out_targets = []
    for r in redirs:
        if r.op in ("<<", "<<-"):
            stdin_content = r.body if r.bquoted else expand_heredoc(r.body or "", ctx)
            unk_in = False
        elif r.op == "<<<":
            vs = expand_word(r.target, ctx) if r.target else [""]
            stdin_content = vs[0] + "\n" if len(vs) == 1 else None
            unk_in = stdin_content is None
        elif r.op == "<":
            if r.target is not None:
                vs = expand_word(r.target, ctx)
                if vs[0] in _STDIN_PATHS and len(vs) == 1:
                    passed_on = ctx.stdin.text if ctx.stdin is not None and not ctx.stdin.used else None
                    continue
                st, p = ctx.resolve(vs[0]) if len(vs) == 1 else ("unknown", None)
                stdin_content = _script_content(g, p) if st == "path" else ("" if st == "null" else None)
                unk_in = stdin_content is None
        elif r.target is not None:
            label = "redirect " + ((r.fd if r.fd != "&" else "&") if r.fd else "") + r.op
            for v in expand_word(r.target, ctx):
                ctx.write(label, v)
                out_targets.append(v)
    argvs = expand_argv(rest, ctx)
    if argvs == [["exec"]]:
        ctx.stdin = _Stdin(stdin_content)
        return None
    if not argvs or not argvs[0]:
        for a in assigns:
            _assign_var(a, ctx)
        return passed_on if not assigns else None
    cctx = ctx
    if assigns:
        cctx = ctx.child(depth=ctx.depth)
        for name, w, plus in assigns:
            cctx.env[name] = expand_word(w, ctx)
    if len(argvs) > 1 and argvs[0] and _cmdname(argvs[0][0]) in ("cd", "chdir", "pushd", "popd", "set", "shift"):
        # A shell-state builtin with several possible arguments: a state that differs between them is unknown.
        start = (ctx.cwd, ctx.argv, list(ctx.dirs))
        ends = []
        for argv in argvs:
            ctx.cwd, ctx.argv, ctx.dirs = start[0], start[1], list(start[2])
            dispatch(argv, ctx, stdin_content, (piped and stdin is None) or unk_in)
            ends.append((ctx.cwd, ctx.argv))
        ctx.cwd = ends[0][0] if all(e[0] == ends[0][0] for e in ends) else None
        ctx.argv = ends[0][1] if all(e[1] == ends[0][1] for e in ends) else None
        return None
    outs = []
    for argv in argvs:
        outs.append(dispatch(argv, cctx, stdin_content, (piped and stdin is None) or unk_in))
    # Several argument combinations with different output: the output is unknown (never one of them).
    out = outs[0] if all(o == outs[0] for o in outs) else None
    ctx.env["_"] = [argvs[0][-1]]
    if out_targets and out is not None:
        for v in out_targets:
            st, p = ctx.resolve(v)
            if st == "path":
                g.created[p] = out
    return out


def _assign_var(a, ctx):
    """name=value, name+=value, name=(array) and name+=(array) in the current shell."""
    name, w, plus = a
    if len(w.parts) == 1 and w.parts[0][0] == "A":
        elems = []
        known = True
        for x in w.parts[0][1]:
            cands = expand_word(x, ctx)
            if len(cands) != 1 or ARR in cands[0]:
                known = False  # an element with several values, or a spliced unknown list: count unknown
                break
            if _splittable(x):
                elems.extend(cands[0].split())
            else:
                elems.append(cands[0])
        old = ctx.env.get("@" + name) if plus else []
        arr = (old + elems) if (known and old is not None) else None
        if arr is not None and len(arr) > 4 * VALUE_CAP:
            arr = None
        ctx.env["@" + name] = arr
        ctx.env[name] = [arr[0] if arr else ""] if arr is not None else [UNK]
        return
    vals = expand_word(w, ctx)
    if plus:
        old = ctx.env.get(name, [""])
        vals = _cap([o + v for o in old for v in vals]) if len(old) * len(vals) <= VALUE_CAP else [UNK]
    ctx.env[name] = vals
    ctx.env.pop("@" + name, None)


def _script_content(g, p):
    if p in g.created:
        return g.created[p]
    if g.allowed(p):
        return _read_file(g, p)
    return None


def _splittable(w):
    return len(w.parts) == 1 and w.parts[0][0] in ("v", "s") and not w.parts[0][-1 if w.parts[0][0] == "s" else 4]


def _splice(w, ctx):
    """Fields of "${a[@]}", ${a[*]}, "$@" or $*: the elements as separate arguments, [[ARR]] when the list is
    unknown, or None for any other word."""
    if len(w.parts) != 1 or w.parts[0][0] != "v":
        return None
    _, name, op, arg, quoted, idx = w.parts[0]
    if op is not None:
        return None
    if name in ("@", "*") and idx is None:
        if name == "*" and quoted:
            return None
        if ctx.argv is None:
            return [[ARR]]
        items = list(ctx.argv[1:])
    elif idx in ("[@]", "[*]"):
        if idx == "[*]" and quoted:
            return None
        arr = ctx.env.get("@" + name)
        if arr is None:
            if "@" + name in ctx.env or name not in ctx.env:
                return [[ARR]]
            arr = ctx.env[name]
            if len(arr) != 1:
                return [[ARR]]
        items = list(arr)
    else:
        return None
    if not quoted:
        items = [y for x in items for y in x.split()]
    return [[x] for x in items]


def expand_argv(words, ctx):
    """All argument vectors a simple command can get. A variable with several candidate values has one value
    in any one run, so every occurrence of it in the command takes the same value (a loop variable used twice
    in cp "$src/$d" "$dst/$d" gives one vector per value, not the cross product)."""
    seen, pins = {}, []
    for w in words:
        for part in w.parts:
            if part[0] == "v" and not part[1].startswith("@"):
                vs = ctx.env.get(part[1])
                if isinstance(vs, list) and len(set(vs)) > 1:
                    seen[part[1]] = seen.get(part[1], 0) + 1
                    if seen[part[1]] == 2:
                        pins.append(part[1])
    total = 1
    for nm in pins:
        total *= len(set(ctx.env[nm]))
    if pins and total <= COMBO_CAP:
        saved = {nm: ctx.env[nm] for nm in pins}
        combos = [[]]
        for nm in pins:
            combos = [c + [v] for c in combos for v in dict.fromkeys(saved[nm])]
        out = []
        try:
            for combo in combos:
                for nm, v in zip(pins, combo):
                    ctx.env[nm] = [v]
                for a in _expand_argv1(words, ctx):
                    if a not in out:
                        out.append(a)
                if len(out) > COMBO_CAP:
                    break
        finally:
            ctx.env.update(saved)
        if len(out) <= COMBO_CAP:
            return out
    return _expand_argv1(words, ctx)


def _expand_argv1(words, ctx):
    fields = []
    for w in words:
        sp = _splice(w, ctx)
        if sp is not None:
            fields.extend(sp)
            continue
        cands = expand_word(w, ctx)
        if _splittable(w) and len(cands) == 1:
            pieces = cands[0].split()
            for p in pieces:
                fields.append([p])
            continue
        fields.append(cands)
    combos = [[]]
    for f in fields:
        if len(combos) * len(f) > COMBO_CAP:
            f = [UNK]  # too many combinations to follow: this argument reads as unknown
        combos = [c + [x] for c in combos for x in f]
    return combos


def _cap(vals):
    """Deduplicate candidate values; more than VALUE_CAP of them read as one unknown value."""
    vals = list(dict.fromkeys(vals)) or [""]
    return vals if len(vals) <= VALUE_CAP else [UNK]


def expand_word(w, ctx):
    if w is None:
        return [""]
    tick = ctx.g.tick
    res = [[]]       # candidate expansions, each a list of fragments (joined once at the end)
    over = False     # more than VALUE_CAP candidates: the word reads as unknown
    for idx, p in enumerate(w.parts):
        tick()
        t = p[0]
        if t == "l":
            txt = p[1]
            if idx == 0 and not p[2] and txt.startswith("~"):
                txt = _tilde(txt, ctx)
            vals = [txt]
        elif t == "v":
            vals = _var_values(p, ctx)
        elif t == "s":
            if ctx.depth >= MAX_DEPTH:
                ctx.g.add("unresolved", "nesting", "command substitution too deep")
                vals = [UNK]
            else:
                out = run_bash(p[1], ctx.child())
                vals = [out.rstrip("\n")] if out is not None else [UNK]
        elif t == "a":
            for sub in (p[1] if len(p) > 1 else ()):
                if ctx.depth >= MAX_DEPTH:
                    ctx.g.add("unresolved", "nesting", "command substitution too deep")
                    break
                run_bash(sub, ctx.child())
            vals = [NAME]
        elif t == "p":
            if ctx.depth < MAX_DEPTH:
                out = run_bash(p[2], ctx.child())
                ctx.g.created.pop(_SUBST_PATH, None)
                if out is not None and p[1] == "<":
                    ctx.g.created[_SUBST_PATH] = out    # bash <(cmd) runs the output of cmd
            else:
                ctx.g.add("unresolved", "nesting", "process substitution too deep")
            vals = [_SUBST_PATH]
        else:
            vals = [UNK]
        if over:
            continue
        if len(vals) == 1:
            v = vals[0]
            for r in res:
                r.append(v)
            continue
        vals = list(dict.fromkeys(vals)) or [""]
        if len(res) * len(vals) > VALUE_CAP:
            over = True
            continue
        res = [r + [v] for r in res for v in vals]
    if over:
        return [UNK]
    return list(dict.fromkeys("".join(r) for r in res))


def _tilde(txt, ctx):
    if txt == "~" or txt.startswith("~/"):
        return (WSL_HOME if ctx.wsl else ctx.g.home_os) + txt[1:]
    return UNK + txt


def _mini_word(text, g):
    if not text:
        return W([])
    bp = BashParser(text, g)
    return bp._word()


def _var_values(p, ctx):
    _, name, op, arg, quoted, idx = p
    v = _lookup(name, ctx)
    if idx is not None and op is None:
        arr = ctx.env.get("@" + name)
        if arr is None:
            if "@" + name in ctx.env or name not in ctx.env:
                return [UNK]
            arr = ctx.env[name]
        if idx in ("[@]", "[*]"):
            return [" ".join(arr)]
        m = re.fullmatch(r"\[\s*(\d+)\s*\]", idx)
        if m:
            k = int(m.group(1))
            return [arr[k]] if k < len(arr) else [""]
        return _cap(arr) if arr else [""]
    if op is None:
        return v if v is not None else [UNK]
    if op in (":-", "-", ":=", "="):
        if v is not None and (op in ("-", "=") or any(x != "" for x in v)):
            return v
        vals = expand_word(_mini_word(arg, ctx.g), ctx)
        if op in (":=", "="):
            ctx.env[name] = vals
        return vals
    if op in (":+", "+"):
        if v is None or (op == ":+" and all(x == "" for x in v)):
            return [""]
        return expand_word(_mini_word(arg, ctx.g), ctx)
    if op in (":?", "?"):
        return v if v is not None else [UNK]
    if v is None:
        return [UNK]
    if op == "substr":
        off, ln = arg
        out = []
        for x in v:
            if UNK in x or NAME in x:
                out.append(UNK)
                continue
            st = off if off >= 0 else max(0, len(x) + off)
            if ln is None:
                out.append(x[st:])
            else:
                ln = int(ln)
                out.append(x[st:st + ln] if ln >= 0 else x[st:len(x) + ln])
        return out
    if op in ("%", "%%", "#", "##"):
        pat = expand_word(_mini_word(arg, ctx.g), ctx)[0]
        return [_trim(x, pat, op) for x in v]
    if op in ("/", "//"):
        a, _, b = (arg or "").partition("/")
        if a and not re.search(r"[*?\[\x00\x01]", a) and "$" not in a and "$" not in b:
            return [x.replace(a, b) if op == "//" else x.replace(a, b, 1) for x in v]
        return [UNK]
    if op in ("^^", "^", ",,", ","):
        return [x.upper() if op.startswith("^") else x.lower() for x in v]
    return [UNK]


def _trim(x, pat, op):
    import fnmatch
    if UNK in pat or NAME in pat:
        return UNK
    rng = range(len(x) + 1)
    if op in ("%", "%%"):
        order = list(rng)[::-1] if op == "%" else list(rng)
        for i in order:
            if fnmatch.fnmatchcase(x[i:], pat):
                return x[:i]
        return x
    order = list(rng) if op == "#" else list(rng)[::-1]
    for i in order:
        if fnmatch.fnmatchcase(x[:i], pat):
            return x[i:]
    return x


_NUMERIC_VARS = {"#", "?", "$", "!", "-", "RANDOM", "SECONDS", "LINENO", "BASHPID", "EPOCHSECONDS",
                 "EPOCHREALTIME", "UID", "EUID", "PPID", "SRANDOM"}


def _lookup(name, ctx):
    if name in ctx.env:
        return ctx.env[name]
    g = ctx.g
    if name.isdigit():
        k = int(name)
        if k == 0:
            return [ctx.script or "bash"]
        if ctx.argv is None:
            return [UNK]
        return [ctx.argv[k]] if k < len(ctx.argv) else None
    if name in ("@", "*"):
        if ctx.argv is None:
            return [UNK]
        return [" ".join(ctx.argv[1:])]
    if name in _NUMERIC_VARS:
        return [NAME]
    if name == "PWD":
        return [ctx.cwd] if ctx.cwd else [UNK]
    if name == "HOME":
        return [WSL_HOME if ctx.wsl else g.home_os]
    if name in ("TEMP", "TMP", "TMPDIR"):
        return ["/tmp" if ctx.wsl else g.temp_os]
    if name == "BASH_SOURCE":
        return [ctx.script] if ctx.script else [UNK]
    if name == "OLDPWD":
        return [UNK]
    if re.fullmatch(r"[A-Z0-9_]+", name) and not ctx.wsl:
        v = os.environ.get(name)
        if v is not None:
            return [v]
    return None


def expand_heredoc(body, ctx):
    bp = BashParser(body, ctx.g)
    parts = []
    bp._dquote(parts, heredoc=True)
    vs = expand_word(W(parts), ctx)
    return vs[0] if len(vs) == 1 else "\n".join(vs)  # several versions: a consumer analyzing it sees them all


# --------------------------------------------------------------------------------------------
# Command dispatch (shared by bash, cmd and PowerShell externals)
# --------------------------------------------------------------------------------------------

_RESV_SKIP = {"then", "do", "else", "elif", "if", "while", "until", "!", "{", "}", "fi", "done", "esac",
              "time", "coproc", "(", ")"}


_ARR_READONLY = {"echo", "printf", "cat", "pwd", "cd", "chdir", "pushd", "popd", "export", "declare", "typeset",
                 "local", "readonly", "unset", "read", "mapfile", "readarray", "grep", "egrep", "fgrep", "rg", "ag",
                 "dirname", "basename", "date", "uuidgen", "hostname", "whoami", "nproc", "id", "cygpath", "wslpath",
                 "realpath", "readlink", "set", "shift"}
_ARR_WRITERS = {"sed", "git", "cp", "mv", "rm", "tar", "patch", "npx", "npm", "yarn", "pnpm", "touch", "mkdir",
                "rmdir", "truncate", "shred", "perl", "python", "node", "make", "cmake", "go", "cargo"}


def h_set(argv, ctx, stdin, piped):
    """set -- args (and set x y without options) replaces the positional parameters."""
    args = argv[1:]
    if "--" in args:
        new = args[args.index("--") + 1:]
    elif args and not args[0].startswith(("-", "+")):
        new = args
    else:
        return None
    ctx.argv = [ctx.argv[0] if ctx.argv else "bash"] + list(new)
    return None


def h_shift(argv, ctx, stdin, piped):
    if ctx.argv is not None:
        k = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 1
        ctx.argv = [ctx.argv[0]] + ctx.argv[1 + k:]
    return None


# Commands that leave inherited input alone, run others that are tracked themselves, or read all of it.
_KEEPS_INPUT = {"echo", "printf", "cd", "chdir", "pushd", "popd", "pwd", "set", "shopt", "export", "declare", "typeset",
                "local", "readonly", "unset", "true", "false", ":", "test", "[", "[[", "mkdir", "rmdir", "touch", "rm",
                "cp", "mv", "ln", "chmod", "ls", "date", "sleep", "basename", "dirname", "realpath", "eval", "source",
                ".", "exit", "return", "trap", "umask", "shift", "cat", "tee", "xargs"}


def dispatch(argv, ctx, stdin=None, piped=False):
    ctx.g.tick()
    while argv and argv[0] == "":
        argv = argv[1:]
    if not argv:
        return None
    saved = ctx.stdin
    own = stdin is not None or piped
    if own:
        ctx.stdin = _Stdin(stdin)
    try:
        return _dispatch(argv, ctx, stdin, piped)
    finally:
        if not own and saved is not None and _cmdname(argv[0]) not in _KEEPS_INPUT and argv[0] not in ctx.funcs:
            saved.used = True
        ctx.stdin = saved


def _inherited(h, argv, ctx):
    """Text a command without a pipe or redirect reads from the input of its script, or None. Shells and
    interpreters get all of it to judge as code; a command that passes it on only gets it while it is exact."""
    s = ctx.stdin
    if s is None or s.text is None or (len(argv) == 2 and argv[1] in ("--version", "--help", "-V")):
        return None
    if h in (h_sh, h_wsl, h_cmd, h_powershell, h_python, h_node):
        return s.text
    return s.text if h in (h_cat, h_tee, h_xargs) and not s.used else None


def _dispatch(argv, ctx, stdin, piped):
    a0 = argv[0]
    if UNK in a0:
        return None
    if a0 in ctx.funcs and a0 not in ctx.active:
        return _call_func(a0, argv, ctx, stdin)
    name = _cmdname(a0)
    if name in _RESV_SKIP:
        return dispatch(argv[1:], ctx, stdin, piped) if len(argv) > 1 else None
    h = HANDLERS.get(name)
    if any(ARR in a for a in argv[1:]) and (h is not None or name in _ARR_WRITERS) and name not in _ARR_READONLY:
        ctx.unresolved(name, "arguments from an array, \"$@\" or a splat the guard cannot expand")
    if h is None and re.search(r"\.(cmd|bat)$", name) and name[:-4] in HANDLERS:
        # npx.cmd, npm.cmd: the batch shims of installed tools. A batch file the verifier wrote itself (in an
        # allowed location) is scanned as a script instead.
        st, p = ctx.resolve(a0)
        if "/" not in a0 and "\\" not in a0 or not (st == "path" and (ctx.g.allowed(p) or p in ctx.g.created)):
            h = HANDLERS[name[:-4]]
    if h is not None:
        if stdin is None and not piped:
            stdin = _inherited(h, argv, ctx)
        return h(argv, ctx, stdin, piped)
    if "/" in a0 or "\\" in a0 or re.search(r"\.(sh|bash|py|ps1|js|mjs|cjs|rb|pl|php|bat|cmd)$", name):
        scan_script(a0, argv, ctx, None, stdin)
    return None


def _frozen(v):
    """v as nested tuples compared by content. Parsed words and redirections have no repr of their own, and the
    default one is a memory address, which a different object can get later."""
    if isinstance(v, (list, tuple)):
        return (type(v).__name__,) + tuple(_frozen(x) for x in v)
    if isinstance(v, (set, frozenset)):
        return ("set",) + tuple(sorted(repr(_frozen(x)) for x in v))
    if isinstance(v, dict):
        return ("dict",) + tuple(sorted(((repr(_frozen(k)), _frozen(x)) for k, x in v.items()), key=lambda kv: kv[0]))
    if isinstance(v, (W, R)):
        names = getattr(type(v), "__slots__", None) or sorted(vars(v))
        return (type(v).__name__,) + tuple((k, _frozen(getattr(v, k, None))) for k in names)
    if v is None or isinstance(v, (str, int, float, bool)):
        return (type(v).__name__, v)
    return ("object", _Same(v))


class _Same:
    """An object of any other type equals only itself, and is kept alive so that its address is not used again."""
    __slots__ = ("o",)

    def __init__(self, o):
        self.o = o

    def __hash__(self):
        return id(self.o)

    def __eq__(self, other):
        return isinstance(other, _Same) and other.o is self.o


def _scan_state(ctx):
    """Everything besides the code itself that can change what a script writes. A script is skipped as already
    scanned only when all of it is the same: the same file run again with another argument, folder, variable or
    rewritten helper file can write somewhere else. depth > 6 gives a recursive script one more pass."""
    inp = (ctx.stdin.text, ctx.stdin.used) if ctx.stdin is not None else None
    return (ctx.depth > 6, _frozen(inp)) + tuple(_frozen(v) for v in (ctx.cwd, ctx.shell, ctx.wsl, ctx.native, ctx.venv, ctx.dirs,
                                                         ctx.env, ctx.psvars, ctx.funcs, ctx.active, ctx.g.created))


def scan_script(path, argv, ctx, lang=None, stdin=None, share=False):
    g = ctx.g
    own = path in _STDIN_PATHS   # bash /dev/stdin: the input is the script, so the script has none left to read
    if own:
        p, content = path, ctx.stdin.text if ctx.stdin is not None else None
    elif path == _SUBST_PATH:
        p, content = path, g.created.get(path)
    else:
        st, p = ctx.resolve(path)
        if st != "path":
            return
        content = _script_content(g, p)
    if content is None:
        return
    if share:
        # `source file` runs in the caller's shell: variables, functions and cd carry over.
        if not ctx.deeper():
            return
        old = (ctx.argv, ctx.script, ctx.stdin)
        ctx.argv, ctx.script = list(argv), p
        if own:
            ctx.stdin = None
        ctx.depth += 1
        try:
            run_bash_text(content, ctx)
        finally:
            ctx.argv, ctx.script, ctx.stdin = old
            ctx.depth -= 1
        return
    key = (p, lang, _frozen(argv), _frozen(content)) + _scan_state(ctx)
    if key in g.scanned:
        return
    g.scanned.add(key)
    if not ctx.deeper():
        return
    if lang is None:
        ext = p.rsplit(".", 1)[-1] if "." in _basename(p) else ""
        first = content.split("\n", 1)[0]
        if ext == "py" or re.match(r"#!.*python", first):
            lang = "python"
        elif ext in ("js", "mjs", "cjs", "ts", "mts", "cts") or re.match(r"#!.*(node|deno|bun)", first):
            lang = "js"
        elif ext == "ps1":
            lang = "ps"
        elif ext in ("bat", "cmd"):
            lang = "cmd"
        elif ext == "rb" or re.match(r"#!.*ruby", first):
            lang = "ruby"
        elif ext == "pl" or re.match(r"#!.*perl", first):
            lang = "perl"
        elif ext == "php":
            lang = "php"
        else:
            lang = "bash"
    sctx = ctx.child(script=p, argv=list(argv), stdin=None if own else ctx.stdin)
    label = "script " + show(_basename(path))
    if lang == "python":
        analyze_python(content, sctx, list(argv), p, label)
    elif lang == "js":
        scan_js(content, sctx, ["node"] + list(argv), p, label)
    elif lang == "ps":
        analyze_ps(content, sctx.child(depth=sctx.depth, shell="ps", native=True))
    elif lang == "cmd":
        analyze_cmd(content, sctx.child(depth=sctx.depth, shell="cmd"))
    elif lang == "ruby":
        scan_ruby(content, sctx, list(argv), label)
    elif lang == "perl":
        scan_perl(content, sctx, list(argv), label)
    elif lang == "php":
        scan_php(content, sctx, list(argv), label)
    else:
        run_bash_text(content, sctx)


# ---- builtins ------------------------------------------------------------------------------

def h_echo(argv, ctx, stdin, piped):
    args = argv[1:]
    while args and re.fullmatch(r"-[neE]+", args[0]):
        args = args[1:]
    return " ".join(args) + "\n"


def h_printf(argv, ctx, stdin, piped):
    args = argv[1:]
    if args and args[0] == "-v":
        if len(args) > 1:
            ctx.env[args[1]] = [UNK]
        return None
    if not args:
        return None
    fmt = args[0]
    if "%" not in fmt:
        return fmt.replace("\\n", "\n").replace("\\t", "\t")
    if fmt in ("%s", "%s\\n", "%s\n"):
        sep = "\n" if fmt != "%s" else ""
        return sep.join(args[1:]) + sep
    return None


def h_cat(argv, ctx, stdin, piped):
    files = [a for a in argv[1:] if not a.startswith("-") or a == "-"]
    if not files or files == ["-"] or (len(files) == 1 and files[0] in _STDIN_PATHS):
        return stdin
    if len(files) == 1:
        st, p = ctx.resolve(files[0])
        if st == "path":
            if p in ctx.g.created:
                return ctx.g.created[p]
            # `cat <scratch file> | python - args` runs the file like `python <file>`, whatever its extension:
            # read it under the same rule (allowed location only; over MAX_SCRIPT_BYTES blocks if run as code).
            return _script_content(ctx.g, p)
    return None


def h_pwd(argv, ctx, stdin, piped):
    return (ctx.cwd or UNK) + "\n"


def _set_cwd(ctx, target):
    st, p = ctx.resolve(target)
    ctx.cwd = p if st == "path" else None


def h_cd(argv, ctx, stdin, piped):
    args = [a for a in argv[1:] if a not in ("-P", "-L", "-e", "-@", "--")]
    if ctx.shell == "cmd":
        args = [a for a in args if a.lower() != "/d"]
    if not args:
        if ctx.shell != "cmd":
            ctx.cwd = norm_path("~", None, ctx.g, ctx.wsl)[1]
        return None
    if args[0] == "-":
        ctx.cwd = None
        return None
    _set_cwd(ctx, " ".join(args) if ctx.shell == "cmd" else args[0])
    return None


def h_pushd(argv, ctx, stdin, piped):
    args = [a for a in argv[1:] if not a.startswith("-") and not a.startswith("+")]
    ctx.dirs.append(ctx.cwd)
    if args:
        _set_cwd(ctx, args[0])
    return None


def h_popd(argv, ctx, stdin, piped):
    ctx.cwd = ctx.dirs.pop() if ctx.dirs else None
    return None


def h_export(argv, ctx, stdin, piped):
    for a in argv[1:]:
        if a.startswith("-"):
            continue
        k, eq, v = a.partition("=")
        if eq and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k):
            ctx.env[k] = [v]
        elif not eq and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k) and argv[0] in ("local", "declare", "typeset"):
            ctx.env.setdefault(k, [""])
    return None


def h_unset(argv, ctx, stdin, piped):
    for a in argv[1:]:
        ctx.env.pop(a, None)
    return None


def h_read(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="adpntuNi")
    vals = None
    inherited = stdin is None and not piped and ctx.stdin is not None
    text = ctx.stdin.text if inherited else stdin
    if text is not None and UNK not in text and len(pos) == 1:
        # In a loop, or after another read, the variable can hold any of the lines.
        lines = [x.strip() for x in text.replace("\0", "\n").rstrip("\n").split("\n")]
        vals = _cap([x for x in lines if x] or lines[:1])
        if inherited:
            # which part is left is not known, so the value also stays unknown: a path from it still blocks
            vals = _cap(vals + [UNK]) if not has(opts, "d", "n", "N", "u", "a") else [UNK]
    for k, v in opts:
        if k == "a" and v:
            ctx.env[v] = [UNK]
    for nm in pos:
        if vals is not None:
            ctx.env[nm] = list(vals)
        else:
            ctx.env[nm] = [UNK]
    return None


def h_mapfile(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="dnOsuCc")
    ctx.env[pos[-1] if pos else "MAPFILE"] = [UNK]
    return None


def h_source(argv, ctx, stdin, piped):
    if len(argv) < 2:
        return None
    p = argv[1]
    if re.search(r"(^|/)activate$", p.replace("\\", "/")):
        d = _dirname(_dirname(p))
        ctx.venv = d
    scan_script(p, argv[1:], ctx, "bash", share=True)
    return None


def h_eval(argv, ctx, stdin, piped):
    if ctx.deeper():
        run_bash_text(" ".join(argv[1:]), ctx.child())
    return None


def h_exec(argv, ctx, stdin, piped):
    args = argv[1:]
    while args and args[0] in ("-c", "-l"):
        args = args[1:]
    if args and args[0] == "-a":
        args = args[2:]
    return dispatch(args, ctx, stdin, piped)


# wrappers: name -> (short options with value, long options with value, positionals to skip)
_WRAP = {
    "sudo": ("ugCDhpTUr", ("user", "group", "close-from", "chdir", "host", "prompt", "command-timeout", "other-user", "role", "type"), 0),
    "doas": ("uC", (), 0),
    "nice": ("n", ("adjustment",), 0),
    "ionice": ("cnpPu", ("class", "classdata", "pid", "pgid", "uid"), 0),
    "timeout": ("sk", ("signal", "kill-after"), 1),
    "stdbuf": ("ioe", ("input", "output", "error"), 0),
    "nohup": ("", (), 0), "unbuffer": ("", (), 0), "winpty": ("", (), 0), "chronic": ("", (), 0),
    "builtin": ("", (), 0), "caffeinate": ("", (), 0), "catchsegv": ("", (), 0), "torsocks": ("", (), 0),
    "setsid": ("", (), 0), "faketime": ("", (), 1), "flock": ("wEc", ("timeout", "conflict-exit-code", "command"), 1),
    "proxychains": ("f", (), 0), "proxychains4": ("f", (), 0), "nsenter": ("tSG", ("target",), 0),
    "chroot": ("", ("userspec", "groups"), 1), "time": ("fo", ("format", "output"), 0),
    "ltrace": ("eoaAnsSup", (), 0), "strace": ("eoaAbIpPsSuUX", ("output",), 0),
    "valgrind": ("", (), 0), "dotenv": ("fve", (), 0), "busybox": ("", (), 0), "command": ("", (), 0),
}


def h_wrapper(argv, ctx, stdin, piped):
    name = _cmdname(argv[0])
    sv, lv, skip = _WRAP[name]
    args = argv[1:]
    if name == "command" and any(a in ("-v", "-V") for a in args[:2]):
        return None
    if name == "flock" and "-c" in args:
        i = args.index("-c")
        if i + 1 < len(args):
            run_bash_text(args[i + 1], ctx.child())
        return None
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            i += 1
            break
        if not a.startswith("-") or a == "-":
            break
        if a.startswith("--"):
            k, eq, v = a[2:].partition("=")
            if k in ("output",) and name in ("time", "strace"):
                ctx.write(name + " --output", v if eq else (args[i + 1] if i + 1 < len(args) else ""))
            if not eq and k in lv:
                i += 1
            if name == "sudo" and k == "chdir":
                pass
        else:
            ch = a[1:2]
            if ch in sv and len(a) == 2:
                if name in ("time", "strace", "ltrace") and ch == "o" and i + 1 < len(args):
                    ctx.write(name + " -o", args[i + 1])
                i += 1
        i += 1
    rest = args[i:]
    rest = rest[skip:] if skip else rest
    return dispatch(rest, ctx, stdin, piped)


def h_env(argv, ctx, stdin, piped):
    args = argv[1:]
    cctx = ctx.child(depth=ctx.depth)
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-u", "--unset"):
            if i + 1 < len(args):
                cctx.env[args[i + 1]] = [UNK]
            i += 2
            continue
        if a in ("-i", "--ignore-environment", "-"):
            for nm in ("TEMP", "TMP", "TMPDIR"):
                cctx.env[nm] = [UNK]
            i += 1
            continue
        if a in ("-C", "--chdir"):
            if i + 1 < len(args):
                _set_cwd(cctx, args[i + 1])
            i += 2
            continue
        if a.startswith("--chdir="):
            _set_cwd(cctx, a.split("=", 1)[1])
            i += 1
            continue
        if a in ("-S", "--split-string"):
            rest = (args[i + 1].split() if i + 1 < len(args) else []) + args[i + 2:]
            return dispatch(rest, cctx, stdin, piped)
        if a == "--":
            i += 1
            break
        if a.startswith("-") and len(a) > 1:
            i += 1
            continue
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", a, re.S)
        if m:
            cctx.env[m.group(1)] = [m.group(2)]
            i += 1
            continue
        break
    return dispatch(args[i:], cctx, stdin, piped)


def h_xargs(argv, ctx, stdin, piped):
    args = argv[1:]
    repl = None
    i = 0
    vshort = set("adEILnPs")
    while i < len(args):
        a = args[i]
        if a == "--":
            i += 1
            break
        if a.startswith("--"):
            k, eq, v = a[2:].partition("=")
            if k == "replace":
                repl = v or "{}"
            elif not eq and k in ("arg-file", "delimiter", "eof", "max-lines", "max-args", "max-procs",
                                  "max-chars", "process-slot-var"):
                i += 1
            i += 1
            continue
        if a.startswith("-") and len(a) > 1:
            ch = a[1]
            if ch == "I":
                repl = a[2:] or (args[i + 1] if i + 1 < len(args) else "{}")
                i += 1 if a[2:] else 2
                continue
            if ch == "i":
                repl = a[2:] or "{}"
                i += 1
                continue
            if ch in vshort and len(a) == 2:
                i += 2
                continue
            i += 1
            continue
        break
    sub = args[i:] or ["echo"]
    items = []
    if stdin is not None and UNK not in stdin:
        items = [x for x in re.split(r"[\0\n]", stdin) if x.strip()]
        if not repl:
            items = [y for x in items for y in x.split()]
        items = _cap(items) if items else []
    if not items:
        items = [UNK]
    if repl:
        for it in items:
            dispatch([x.replace(repl, it) for x in sub], ctx, None, True)
        return None
    return dispatch(sub + items, ctx, None, True)


def h_find(argv, ctx, stdin, piped):
    args = argv[1:]
    starts = []
    i = 0
    while i < len(args) and args[i] in ("-H", "-L", "-P", "-O0", "-O1", "-O2", "-O3"):
        i += 1
    if i < len(args) and args[i] == "-D":
        i += 2
    while i < len(args) and not (args[i].startswith("-") or args[i] in ("(", "!", ")", ",")):
        starts.append(args[i])
        i += 1
    if not starts:
        starts = ["."]
    while i < len(args):
        a = args[i]
        if a == "-delete":
            for s in starts:
                ctx.write("find -delete", s)
        elif a in ("-fprint", "-fprint0", "-fls", "-fprintf") and i + 1 < len(args):
            ctx.write("find " + a, args[i + 1])
        elif a in ("-exec", "-execdir", "-ok", "-okdir"):
            j = i + 1
            sub = []
            while j < len(args) and not (args[j] == ";" or (args[j] == "+" and sub and sub[-1].endswith("{}"))):
                sub.append(args[j])
                j += 1
            for s in (starts if len(starts) <= VALUE_CAP else [UNK]):
                rep = s.rstrip("/\\") + "/" + NAME
                if ctx.deeper():
                    dispatch([x.replace("{}", rep) for x in sub], ctx.child(), None, False)
            i = j
        i += 1
    if any(a in ("-printf", "-fprintf", "-ls", "-fls") for a in args):
        return None
    if len(starts) > VALUE_CAP:
        return None
    return "".join(s.rstrip("/\\") + "/" + NAME + "\n" for s in starts)


def h_grep(argv, ctx, stdin, piped):
    name = _cmdname(argv[0])
    opts, pos = gnu(argv[1:], short_val="efmABCdDgtTM", long_val=(
        "regexp", "file", "max-count", "after-context", "before-context", "context", "include", "exclude",
        "exclude-dir", "label", "binary-files", "devices", "directories", "glob", "type", "type-not", "max-depth",
        "replace", "sort", "sortr", "encoding", "colors", "color", "colour"))
    if not has(opts, "l", "L", "files-with-matches", "files-without-match"):
        return None
    if not has(opts, "e", "regexp", "f", "file") and pos:
        pos = pos[1:]
    rec = name in ("rg", "ag") or has(opts, "r", "R", "recursive", "dereference-recursive")
    if not pos:
        return (NAME + "\n") if rec else None
    if len(pos) > VALUE_CAP:
        return None
    return "".join((p.rstrip("/\\") + "/" + NAME if rec else p) + "\n" for p in pos)


def h_tee(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], long_val=())
    for p in pos:
        ctx.write("tee", p)
        st, q = ctx.resolve(p)
        if st == "path" and stdin is not None:
            ctx.g.created[q] = stdin
    return stdin


def h_dd(argv, ctx, stdin, piped):
    for a in argv[1:]:
        if a.startswith("of="):
            ctx.write("dd of=", a[3:])
    return None


# ---- file utilities ------------------------------------------------------------------------

_CMD_ONLY = {"del", "erase", "rd", "md", "copy", "xcopy", "robocopy", "move", "ren", "mklink", "attrib",
             "icacls", "takeown"}
_CMD_SWITCH = re.compile(r"^/[A-Za-z?][A-Za-z0-9:\-+]*$")


def _cmd_mode(name, ctx):
    return ctx.shell == "cmd" or name in _CMD_ONLY


def _cmd_split(args):
    sw = [a for a in args if _CMD_SWITCH.match(a)]
    pos = [a for a in args if not _CMD_SWITCH.match(a)]
    return sw, pos


def h_cp(argv, ctx, stdin, piped):
    name = _cmdname(argv[0])
    if _cmd_mode(name, ctx):
        sw, pos = _cmd_split(argv[1:])
        if name in ("copy", "xcopy", "move"):
            if name == "move":
                for p in pos[:-1]:
                    ctx.write("move (source)", p)
            if len(pos) >= 2:
                ctx.write(name, pos[-1])
            elif len(pos) == 1:
                ctx.write(name, _basename(pos[0].split("+")[-1]) or ".")
        return None
    opts, pos = gnu(argv[1:], short_val="tS", long_val=("target-directory", "suffix"))
    t = val(opts, "t", "target-directory")
    if name == "mv":
        srcs = pos if t is not None else pos[:-1]
        for p in srcs:
            ctx.write("mv (source)", p)
    if t is not None:
        ctx.write(name + " -t", t)
    elif len(pos) >= 2:
        ctx.write(name, pos[-1])
    return None


def h_install(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="mogSt", long_val=("mode", "owner", "group", "suffix",
                                                          "target-directory", "strip-program"))
    if has(opts, "d", "directory"):
        for p in pos:
            ctx.write("install -d", p)
        return None
    t = val(opts, "t", "target-directory")
    if t is not None:
        ctx.write("install -t", t)
    elif len(pos) >= 2:
        ctx.write("install", pos[-1])
    return None


def h_ln(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="St", long_val=("suffix", "target-directory"))
    t = val(opts, "t", "target-directory")
    if t is not None:
        ctx.write("ln -t", t)
    elif len(pos) >= 2:
        ctx.write("ln", pos[-1])
    elif len(pos) == 1:
        ctx.write("ln", _basename(pos[0]) or ".")
    return None


_SIMPLE = {
    "rm": ("", ()), "rmdir": ("", ()), "unlink": ("", ()), "shred": ("ns", ("iterations", "size", "random-source")),
    "touch": ("dtr", ("date", "reference", "time")), "mkdir": ("m", ("mode", "context")),
    "truncate": ("sr", ("size", "reference")), "mkfifo": ("m", ("mode", "context")), "dos2unix": ("", ()),
    "unix2dos": ("", ()), "sponge": ("", ()), "fallocate": ("lo", ("length", "offset")), "link": ("", ()),
    "rename": ("", ()), "prename": ("", ()), "file-rename": ("", ()),
}


def h_simple(argv, ctx, stdin, piped):
    name = _cmdname(argv[0])
    if _cmd_mode(name, ctx) or (ctx.shell == "cmd" and name in ("rmdir", "mkdir")):
        sw, pos = _cmd_split(argv[1:])
        for p in pos:
            ctx.write(name, p)
        return None
    sv, lv = _SIMPLE.get(name, ("", ()))
    opts, pos = gnu(argv[1:], short_val=sv, long_val=lv)
    for p in pos:
        ctx.write(name, p)
    return None


def h_cmd_rm(argv, ctx, stdin, piped):
    name = _cmdname(argv[0])
    sw, pos = _cmd_split(argv[1:])
    if name == "ren":
        if pos:
            ctx.write("ren", pos[0])
        return None
    if name == "mklink":
        if pos:
            ctx.write("mklink", pos[0])
        return None
    if name == "attrib":
        if any(re.fullmatch(r"[+-][rahsiolxpuvb]", a, re.I) for a in pos):
            for p in pos:
                if not re.fullmatch(r"[+-][A-Za-z]", p):
                    ctx.write("attrib", p)
        return None
    if name == "icacls":
        if pos and any(s.lower() in ("/grant", "/deny", "/remove", "/reset", "/setowner", "/setintegritylevel",
                                     "/inheritance", "/restore", "/grant:r", "/remove:g", "/remove:d")
                       or s.lower().startswith(("/grant", "/deny", "/remove", "/inheritance")) for s in sw):
            ctx.write("icacls", pos[0])
        return None
    if name == "takeown":
        args = argv[1:]
        for i, a in enumerate(args):
            if a.lower() == "/f" and i + 1 < len(args):
                ctx.write("takeown", args[i + 1])
        return None
    if name == "robocopy":
        if any(s.lower() == "/l" for s in sw):
            return None
        if len(pos) >= 2:
            ctx.write("robocopy", pos[1])
            if any(s.lower() in ("/mov", "/move") for s in sw):
                ctx.write("robocopy /move (source)", pos[0])
        return None
    for p in pos:
        ctx.write(name, p)
    return None


def h_chmod(argv, ctx, stdin, piped):
    name = _cmdname(argv[0])
    args = argv[1:]
    ref = any(a.startswith("--reference") for a in args)
    pos = []
    for a in args:
        if name == "chmod" and re.fullmatch(r"[-+=][rwxXstugo]+", a):
            pos.append(a)
        elif a.startswith("-") and len(a) > 1:
            continue
        else:
            pos.append(a)
    if not ref and pos:
        pos = pos[1:]
    for p in pos:
        ctx.write(name, p)
    return None


def h_mknod(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="mZ", long_val=("mode", "context"))
    if pos:
        ctx.write("mknod", pos[0])
    return None


def h_mktemp(argv, ctx, stdin, piped):
    """GNU mktemp: without a template it creates tmp.XXXXXXXXXX under the temp folder; a template is relative
    to the working directory unless -p DIR/--tmpdir[=DIR] (DIR, else $TMPDIR, else /tmp) or -t ($TMPDIR, else
    DIR, else /tmp) is given."""
    opts, pos = gnu(argv[1:], short_val="p", long_val=("suffix",))
    d = val(opts, "p", "tmpdir")
    tmpdir_flag = has(opts, "p", "tmpdir")
    tmpl = pos[0] if pos else None
    if tmpl is None:
        tmpl, tmpdir_flag = "tmp.XXXXXXXXXX", True
    tmpl = re.sub(r"X{3,}", NAME, tmpl)
    envd = ctx.env.get("TMPDIR")
    if envd is not None and all(x == "" for x in envd):
        envd = None
    deflt = ["/tmp"]
    if has(opts, "t"):
        dirs = envd or ([d] if d else deflt)
    elif tmpdir_flag:
        dirs = [d] if d else (envd or deflt)
    else:
        dirs = [None]
    paths = [tmpl if x is None else _join(x, tmpl) for x in dirs]
    if not has(opts, "u", "dry-run"):
        for path in paths:
            ctx.write("mktemp", path)
    return paths[0] + "\n" if len(paths) == 1 else None


def h_cygpath(argv, ctx, stdin, piped):
    pos = [a for a in argv[1:] if not a.startswith("-")]
    return (pos[-1] + "\n") if pos else None


def h_realpath(argv, ctx, stdin, piped):
    pos = [a for a in argv[1:] if not a.startswith("-")]
    if not pos:
        return None
    st, p = ctx.resolve(pos[0])
    return ((p if st == "path" else pos[0]) + "\n")


def h_dirname(argv, ctx, stdin, piped):
    pos = [a for a in argv[1:] if not a.startswith("-")]
    return (_dirname(pos[0]) + "\n") if pos else None


def h_basename(argv, ctx, stdin, piped):
    pos = [a for a in argv[1:] if not a.startswith("-")]
    if not pos:
        return None
    b = _basename(pos[0])
    if UNK in b or NAME in b:
        b = NAME
    return b + "\n"


def h_nameish(argv, ctx, stdin, piped):
    return NAME + "\n"


# ---- network -------------------------------------------------------------------------------

_CURL_VAL = set("AbcCdDEeFHKmoPQrTtUuwXxYyz")


def h_curl(argv, ctx, stdin, piped):
    args = argv[1:]
    i, n = 0, len(args)
    remote = False
    outdir = None
    outs = []
    while i < n:
        a = args[i]
        if a.startswith("--") and len(a) > 2:
            k, eq, v = a[2:].partition("=")
            if k in ("output", "dump-header", "cookie-jar", "trace", "trace-ascii", "libcurl", "stderr",
                     "etag-save", "hsts", "alt-svc", "output-dir"):
                if not eq:
                    v = args[i + 1] if i + 1 < n else ""
                    i += 1
                if k == "output-dir":
                    outdir = v
                else:
                    outs.append(("--" + k, v))
            elif k in ("remote-name", "remote-name-all"):
                remote = True
        elif a.startswith("-") and len(a) > 1:
            j = 1
            while j < len(a):
                ch = a[j]
                if ch == "O":
                    remote = True
                    j += 1
                    continue
                if ch in _CURL_VAL:
                    v = a[j + 1:]
                    if not v:
                        v = args[i + 1] if i + 1 < n else ""
                        i += 1
                    if ch in "oDc":
                        outs.append(("-" + ch, v))
                    break
                j += 1
        i += 1
    for k, v in outs:
        if v != "-":
            ctx.write("curl " + k, v)
    if remote:
        ctx.write("curl -O", _join(outdir or ".", NAME))
    return None


def h_wget(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="OPoaeiBtTwlQARDXIU",
                    long_val=("output-document", "directory-prefix", "output-file", "append-output"))
    if has(opts, "spider"):
        return None
    o = val(opts, "O", "output-document")
    for k in ("o", "a", "output-file", "append-output"):
        v = val(opts, k)
        if v is not None:
            ctx.write("wget log", v)
    if o is not None:
        if o != "-":
            ctx.write("wget -O", o)
        return None
    d = val(opts, "P", "directory-prefix") or "."
    ctx.write("wget (download into)", _join(d, NAME))
    return None


def h_aria2c(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="dois", long_val=("dir", "out", "input-file"))
    d = val(opts, "d", "dir") or "."
    o = val(opts, "o", "out")
    ctx.write("aria2c", _join(d, o or NAME))
    return None


# ---- archives ------------------------------------------------------------------------------

_TAR_VAL = set("fCTXbHKLNVgFI")


def h_tar(argv, ctx, stdin, piped):
    args = list(argv[1:])
    if not args:
        return None
    flags = []
    vals = {}
    pos = []
    i = 0
    if args and not args[0].startswith("-"):
        first = args.pop(0)
        need = []
        for ch in first:
            flags.append(ch)
            if ch in _TAR_VAL:
                need.append(ch)
        for ch in need:
            if args:
                vals[ch] = args.pop(0)
    n = len(args)
    while i < n:
        a = args[i]
        if a.startswith("--") and len(a) > 2:
            k, eq, v = a[2:].partition("=")
            longmap = {"extract": "x", "get": "x", "create": "c", "append": "r", "update": "u", "list": "t",
                       "delete": "D", "catenate": "A", "concatenate": "A", "diff": "d", "compare": "d",
                       "to-stdout": "O", "to-command": "O", "absolute-names": "P"}
            if k in longmap:
                flags.append(longmap[k])
            elif k == "one-top-level":
                vals["1"] = v if eq else None
            elif k in ("file", "directory"):
                if not eq:
                    v = args[i + 1] if i + 1 < n else ""
                    i += 1
                vals["f" if k == "file" else "C"] = v
            elif not eq and k in ("files-from", "exclude-from", "use-compress-program", "owner", "group",
                                  "mode", "mtime", "transform", "xform", "label", "format", "newer",
                                  "after-date", "newer-mtime", "suffix", "blocking-factor", "record-size",
                                  "exclude", "strip-components"):
                i += 1
        elif a.startswith("-") and len(a) > 1:
            j = 1
            while j < len(a):
                ch = a[j]
                flags.append(ch)
                if ch in _TAR_VAL:
                    v = a[j + 1:]
                    if not v:
                        v = args[i + 1] if i + 1 < n else ""
                        i += 1
                    vals[ch] = v
                    break
                j += 1
        else:
            pos.append(a)
        i += 1
    f = vals.get("f")
    if "x" in flags:
        if "O" not in flags and "P" in flags:
            ctx.g.add("unresolved", "tar -x -P", "--absolute-names lets archive members land anywhere")
        if "O" not in flags:
            ctx.write("tar -x (extract into)", vals.get("C") or ".")
            if vals.get("1"):
                ctx.write("tar --one-top-level", _join(vals.get("C") or ".", vals["1"]))
    elif any(c in flags for c in "cruAD"):
        if f and f != "-":
            ctx.write("tar (archive)", f)
    return None


def h_unzip(argv, ctx, stdin, piped):
    args = argv[1:]
    d = None
    flags = set()
    i = 0
    seen_zip = False
    while i < len(args):
        a = args[i]
        if a == "-d":
            d = args[i + 1] if i + 1 < len(args) else None
            i += 2
            continue
        if a.startswith("-d") and len(a) > 2:
            d = a[2:]
        elif a == "-x":
            break
        elif a.startswith("-") and not seen_zip:
            flags.update(a[1:])
        else:
            seen_zip = True
        i += 1
    if flags & set("ltvpcZz"):
        return None
    ctx.write("unzip (extract into)", d or ".")
    return None


def h_zip(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="bntxiOPsZ")
    o = val(opts, "O")
    if o:
        ctx.write("zip -O", o)
    if pos:
        ctx.write("zip (archive)", pos[0])
    return None


def h_7z(argv, ctx, stdin, piped):
    args = argv[1:]
    if not args:
        return None
    cmd = args[0].lower()
    rest = [a for a in args[1:] if not a.startswith("-")]
    if cmd in ("x", "e"):
        od = next((a[2:] for a in args[1:] if a.startswith("-o")), None)
        ctx.write("7z " + cmd + " (extract into)", od or ".")
    elif cmd in ("a", "u", "d", "rn") and rest:
        ctx.write("7z " + cmd + " (archive)", rest[0])
    return None


def h_gzip(argv, ctx, stdin, piped):
    name = _cmdname(argv[0])
    opts, pos = gnu(argv[1:], short_val="oS", long_val=("suffix", "output"))
    if has(opts, "c", "stdout", "to-stdout", "t", "test", "l", "list", "h", "help", "V", "version"):
        return None
    o = val(opts, "o", "output")
    if o is not None:
        ctx.write(name + " -o", o)
        return None
    for p in pos:
        ctx.write(name + " (in place)", p)
    return None


def h_cpio(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="DEFHIMOpRs", long_val=("directory", "file", "format"))
    if has(opts, "i", "extract"):
        ctx.write("cpio -i (extract into)", val(opts, "D", "directory") or ".")
    p = val(opts, "p")
    if p:
        ctx.write("cpio -p", p)
    f = val(opts, "F", "O", "file")
    if f and has(opts, "o", "create"):
        ctx.write("cpio -o", f)
    return None


def h_rsync(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="efTBM", long_val=(
        "rsh", "filter", "exclude", "include", "exclude-from", "include-from", "files-from", "temp-dir",
        "log-file", "backup-dir", "suffix", "chmod", "partial-dir", "compare-dest", "copy-dest", "link-dest",
        "block-size", "port", "password-file", "timeout", "bwlimit", "max-size", "min-size", "out-format",
        "info", "debug", "iconv", "usermap", "groupmap", "chown", "protocol", "checksum-choice",
        "compress-choice", "sockopts", "address", "modify-window", "remote-option", "outbuf", "stop-after",
        "stop-at", "max-delete", "max-alloc", "write-batch", "only-write-batch", "read-batch", "skip-compress",
        "compress-level", "contimeout"))
    if has(opts, "n", "dry-run", "list-only"):
        return None
    for k in ("log-file", "write-batch", "only-write-batch"):
        v = val(opts, k)
        if v:
            ctx.write("rsync --" + k, v)
    if len(pos) < 2:
        return None
    dest = pos[-1]
    if not _remote(dest):
        ctx.write("rsync (destination)", dest)
    if has(opts, "remove-source-files"):
        for s in pos[:-1]:
            if not _remote(s):
                ctx.write("rsync --remove-source-files", s)
    return None


def _remote(p):
    return bool(re.match(r"^[^/\\]+:", p)) and not re.match(r"^[A-Za-z]:", p) or p.startswith("rsync://")


def h_scp(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="iPoFclSJDX")
    if len(pos) >= 2 and not _remote(pos[-1]):
        ctx.write("scp (destination)", pos[-1])
    return None


def h_patch(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="pdioDrBzVFgYx", long_val=(
        "strip", "directory", "input", "output", "reject-file", "prefix", "suffix", "version-control",
        "ifdef", "fuzz", "get", "basename-prefix", "quoting-style"))
    if has(opts, "dry-run"):
        return None
    o = val(opts, "o", "output")
    if o is not None:
        if o != "-":
            ctx.write("patch -o", o)
        return None
    d = val(opts, "d", "directory")
    base = ctx.cwd
    if d is not None:
        st, p = ctx.resolve(d)
        base = p if st == "path" else None
    r = val(opts, "r", "reject-file")
    if r and r != "-":
        ctx.write("patch -r", r)
    if pos:
        ctx.write("patch", pos[0], base=base)
    else:
        ctx.write("patch (files under)", NAME, base=base)
    return None


def h_sort(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="ktoST", long_val=(
        "key", "field-separator", "output", "buffer-size", "temporary-directory", "files0-from", "parallel",
        "batch-size", "compress-program", "random-source", "sort"))
    o = val(opts, "o", "output")
    if o is not None:
        ctx.write("sort -o", o)
    return None


def h_uniq(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="fsw", long_val=("skip-fields", "skip-chars", "check-chars", "group",
                                                          "all-repeated"))
    if len(pos) >= 2 and pos[1] != "-":
        ctx.write("uniq (output)", pos[1])
    return None


def h_outflag(argv, ctx, stdin, piped):
    """pandoc / iconv: -o FILE, --output=FILE."""
    name = _cmdname(argv[0])
    opts, pos = gnu(argv[1:], short_val="oftMVTF", long_val=("output", "from", "to", "extract-media"))
    o = val(opts, "o", "output")
    if o is not None and o != "-":
        ctx.write(name + " -o", o)
    em = val(opts, "extract-media")
    if em:
        ctx.write(name + " --extract-media", em)
    return None


_XXD_VAL = {"-c", "-cols", "-g", "-groupsize", "-l", "-len", "-n", "-name", "-o", "-offset", "-s", "-seek", "-R"}


def h_xxd(argv, ctx, stdin, piped):
    """xxd [opts] [infile [outfile]]: the outfile is written in both dump and -r (revert) mode."""
    args = argv[1:]
    pos = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            pos.extend(args[i + 1:])
            break
        if a in _XXD_VAL:
            i += 2
            continue
        if a.startswith("-") and a != "-":
            i += 1
            continue
        pos.append(a)
        i += 1
    if len(pos) >= 2 and pos[1] != "-":
        ctx.write("xxd (output)", pos[1])
    return None


_CERTUTIL_OPTS = {"f", "split", "v", "silent", "gmt", "seconds", "unicode", "unicodetext", "user", "enterprise",
                  "p", "config", "t", "csp", "sid", "restrict", "out", "decode", "encode", "decodehex", "encodehex",
                  "urlcache", "verifyctl", "dump", "hashfile", "nocrlf", "nottl"}
_CERTUTIL_VAL = {"p", "config", "t", "csp", "sid", "restrict", "out"}


def h_certutil(argv, ctx, stdin, piped):
    """certutil -decode/-encode/-decodehex/-encodehex IN OUT, certutil -urlcache [-split] -f URL [OUT]."""
    args = argv[1:]
    verbs = set()
    pos = []
    i = 0
    while i < len(args):
        a = args[i]
        nm = a[1:].lower() if len(a) > 1 and a[0] in "-/" else None
        if nm is not None and (a[0] == "-" or nm in _CERTUTIL_OPTS):
            if nm in _CERTUTIL_VAL:
                i += 2
                continue
            verbs.add(nm)
            i += 1
            continue
        pos.append(a)
        i += 1
    if verbs & {"decode", "encode", "decodehex", "encodehex"} and len(pos) >= 2:
        ctx.write("certutil -" + sorted(verbs & {"decode", "encode", "decodehex", "encodehex"})[0], pos[1])
    elif "urlcache" in verbs:
        if len(pos) >= 2 and pos[1].lower() not in ("delete", "*"):
            ctx.write("certutil -urlcache (output)", pos[1])
        elif "split" in verbs and pos:
            ctx.write("certutil -urlcache -split", ".")
    return None


_OPENSSL_OUT = {"-out", "--out", "-keyout", "-certout", "-reqout", "-rspout", "-respout", "-writerand", "-outdir",
                "-sess_out", "-keylogfile"}


def h_openssl(argv, ctx, stdin, piped):
    args = argv[1:]
    for k, a in enumerate(args):
        if a in _OPENSSL_OUT and k + 1 < len(args):
            ctx.write("openssl " + a, args[k + 1])
    return None


def h_pdftotext(argv, ctx, stdin, piped):
    args = argv[1:]
    pos = []
    i = 0
    valopts = {"-f", "-l", "-r", "-x", "-y", "-W", "-H", "-enc", "-eol", "-opw", "-upw", "-resolution", "-fixed"}
    while i < len(args):
        a = args[i]
        if a in valopts:
            i += 2
            continue
        if a.startswith("-") and a != "-":
            i += 1
            continue
        pos.append(a)
        i += 1
    if len(pos) >= 2:
        if pos[1] != "-":
            ctx.write("pdftotext (output)", pos[1])
    elif len(pos) == 1:
        ctx.write("pdftotext (output next to input)", _join(_dirname(pos[0]), NAME))
    return None


def h_split(argv, ctx, stdin, piped):
    name = _cmdname(argv[0])
    if name == "csplit":
        opts, pos = gnu(argv[1:], short_val="bfn", long_val=("suffix-format", "prefix", "digits"))
        ctx.write("csplit (pieces)", (val(opts, "f", "prefix") or "xx") + NAME)
        return None
    opts, pos = gnu(argv[1:], short_val="abClnt", long_val=("suffix-length", "bytes", "line-bytes", "lines",
                                                             "number", "separator", "additional-suffix",
                                                             "filter"))
    prefix = pos[1] if len(pos) >= 2 else "x"
    ctx.write("split (pieces)", prefix + NAME)
    return None


def h_convert(argv, ctx, stdin, piped):
    name = _cmdname(argv[0])
    pos = [a for a in argv[1:] if not a.startswith("-") and not a.startswith("+")]
    if not pos:
        return None
    if name == "mogrify":
        for p in pos:
            ctx.write("mogrify", p)
    elif len(pos) >= 2:
        ctx.write(name + " (output)", pos[-1])
    return None


def h_ffmpeg(argv, ctx, stdin, piped):
    if len(argv) > 2 and not argv[-1].startswith("-"):
        ctx.write("ffmpeg (output)", argv[-1])
    return None


def h_sd(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="fn", long_val=("flags", "max-replacements"))
    if has(opts, "p", "preview"):
        return None
    for p in pos[2:]:
        ctx.write("sd (in place)", p)
    return None


def h_yq(argv, ctx, stdin, piped):
    opts, pos = gnu(argv[1:], short_val="opIe", long_val=("output-format", "input-format", "indent", "expression"))
    if has(opts, "i", "inplace"):
        for p in pos[1:]:
            ctx.write("yq -i", p)
    return None


_EX_RNG = r"(?:[%.$\d,;+\-]|'[a-z<>])*"
_EX_PR = r"(?:p|pr|print|P|nu|number|#|l|list|=)"
# One Ex/ed command that only reads or quits: a range, print commands, g/re/p, a search, quit, set.
_EX_READONLY = re.compile(r"^\s*:*\s*(?:" + _EX_RNG + r"\s*" + _EX_PR + r"?"
                          r"|" + _EX_RNG + r"\s*(?:g|global|v|vglobal)!?\s*/(?:[^/\\]|\\.)*/?\s*" + _EX_PR + r"?"
                          r"|[/?](?:[^/?\\]|\\.)*[/?]?"
                          r"|(?:q|qa|qall|quit|cq|Q)!?"
                          r"|(?:se|set|setl|setlocal)\s+[\w=,.:+\- ]*)\s*$")


_VIM_VAL = ("-c", "-S", "-u", "-i", "-U", "--cmd", "-T", "-w", "-W", "-s")
_EMACS_VAL = ("--eval", "-l", "--load", "-f", "--funcall", "-L", "--directory")


def _ex_readonly(cmds):
    for c in cmds:
        for piece in re.split(r"(?<!\\)\|", c):
            if not _EX_READONLY.match(piece):
                return False
    return True


def h_editor(argv, ctx, stdin, piped):
    name = _cmdname(argv[0])
    args = argv[1:]
    if name == "view" or "-R" in args or "-M" in args:
        # Read-only mode stops nothing that runs commands: :w! and :wq! write anyway. Commands come from -c/--cmd/
        # +cmd, a -s or -S script, Ex mode (-e, -E, -es) reading stdin, or keys read from a pipe or heredoc.
        scripted = stdin is not None or piped or any(
            a.startswith("+") or a in ("--cmd", "-S", "-s") or
            (re.match(r"^-[A-Za-z]+$", a) and re.search(r"[eEcsS]", a)) for a in args)
        if not scripted:
            return None
    pos = []
    cmds = []          # Ex commands from -c, --cmd and +cmd
    opaque = False     # commands from a source the guard does not read (-S, -s script, -u vimrc)
    i = 0
    # In Ex mode (ex, ed, vim -e/-E/-es) -s means silent and takes no value; elsewhere vim's -s reads a script.
    ex_mode = name in ("ex", "exim", "ed", "red")
    while i < len(args):
        a = args[i]
        nxt = args[i + 1] if i + 1 < len(args) else ""
        if name not in ("ed", "red") and re.match(r"^-[A-Za-z]+$", a) and ("e" in a or "E" in a):
            ex_mode = True
        if a == "-s" and ex_mode:
            i += 1
            continue
        if name in ("ed", "red") and a == "-p":
            i += 2
            continue
        if a in ("-c", "--cmd"):
            cmds.append(nxt)
        elif a in ("-S", "-s"):
            opaque = True
        elif a == "-u" and nxt.upper() not in ("NONE", "NORC", "DEFAULTS"):
            opaque = True
        elif a in ("-w", "-W") or (a == "-i" and nxt.upper() != "NONE"):
            ctx.write(name + " " + a, nxt)   # -w/-W record typed keys to a file, -i names the viminfo file
        if a in (_EMACS_VAL if name == "emacs" else _VIM_VAL if name not in ("nano", "micro") else ()):
            i += 2
            continue
        if a.startswith("+"):
            cmds.append(a[1:])
            i += 1
            continue
        if a.startswith("-"):
            i += 1
            continue
        pos.append(a)
        i += 1
    if name in ("vi", "vim", "nvim", "ex", "exim", "view", "ed", "red") and not opaque and not piped:
        # Every command known and read-only (vim -es -c 'g/foo/p' -c 'q!' f, printf ',p\nq\n' | ed f): no write.
        if stdin is not None:
            src = cmds + stdin.splitlines() if (ex_mode or name in ("ed", "red")) and UNK not in stdin else None
        else:
            src = cmds
        if src and _ex_readonly(src):
            return None
    for p in pos:
        ctx.write(name + " (edit)", p)
    return None


# ---- text processors -----------------------------------------------------------------------

def h_sed(argv, ctx, stdin, piped):
    args = argv[1:]
    inplace = False
    scripts = []
    pos = []
    sandbox = False
    i, n = 0, len(args)
    while i < n:
        a = args[i]
        if a == "--":
            pos.extend(args[i + 1:])
            break
        if a.startswith("--") and len(a) > 2:
            k, eq, v = a[2:].partition("=")
            if k == "in-place":
                inplace = True
            elif k in ("expression", "file"):
                if not eq:
                    v = args[i + 1] if i + 1 < n else ""
                    i += 1
                if k == "expression":
                    scripts.append(v)
                else:
                    scripts.append("")
            elif k == "sandbox":
                sandbox = True
            elif k == "line-length" and not eq:
                i += 1
        elif a.startswith("-") and len(a) > 1:
            j = 1
            while j < len(a):
                ch = a[j]
                if ch == "i":
                    inplace = True
                    break
                if ch in "efl":
                    v = a[j + 1:]
                    if not v:
                        v = args[i + 1] if i + 1 < n else ""
                        i += 1
                    if ch == "e":
                        scripts.append(v)
                    elif ch == "f":
                        scripts.append("")
                    break
                j += 1
        else:
            pos.append(a)
        i += 1
    if not scripts and pos:
        scripts.append(pos.pop(0))
    if inplace:
        for p in pos:
            ctx.write("sed -i", p)
    if not sandbox:
        for sc in scripts:
            for tgt in _sed_write_targets(sc):
                if tgt:
                    ctx.write("sed w", tgt)
    return None


def _sed_addr(sc, i):
    n = len(sc)
    if i < n and sc[i].isdigit():
        while i < n and (sc[i].isdigit() or sc[i] == "~"):
            i += 1
    elif i < n and sc[i] == "$":
        i += 1
    elif i < n and (sc[i] == "/" or (sc[i] == "\\" and i + 1 < n)):
        if sc[i] == "\\":
            i += 1
        d = sc[i]
        i += 1
        while i < n and sc[i] != d:
            i += 2 if sc[i] == "\\" else 1
        i += 1
        while i < n and sc[i] in "IM":
            i += 1
    return i


def _sed_write_targets(sc):
    """File names written by sed `w`/`W` commands and the `w` flag of `s`."""
    out = []
    i, n = 0, len(sc)
    while i < n:
        c = sc[i]
        if c in " \t\r\n;{}!":
            i += 1
            continue
        if c == "#":
            j = sc.find("\n", i)
            i = n if j < 0 else j + 1
            continue
        i = _sed_addr(sc, i)
        if i < n and sc[i] == ",":
            i = _sed_addr(sc, i + 1)
        while i < n and sc[i] in " \t!":
            i += 1
        if i >= n:
            break
        c = sc[i]
        if c in "sy" and i + 1 < n:
            d = sc[i + 1]
            j = i + 2
            for _ in range(2):
                while j < n and sc[j] != d:
                    j += 2 if sc[j] == "\\" else 1
                j += 1
            k = j
            while k < n and sc[k] not in ";\n}":
                if c == "s" and sc[k] == "w":
                    e = sc.find("\n", k)
                    e = n if e < 0 else e
                    out.append(sc[k + 1:e].strip())
                    k = e
                    break
                k += 1
            i = k
        elif c in "wW":
            e = sc.find("\n", i)
            e = n if e < 0 else e
            out.append(sc[i + 1:e].strip())
            i = e
        elif c in "aicrR:e":
            e = sc.find("\n", i)
            i = n if e < 0 else e
        elif c in "btTv":
            i += 1
            while i < n and sc[i] not in ";\n}":
                i += 1
        else:
            i += 1
    return out


def h_awk(argv, ctx, stdin, piped):
    args = argv[1:]
    inplace = False
    progs = []
    pos = []
    i, n = 0, len(args)
    while i < n:
        a = args[i]
        if a == "--":
            pos.extend(args[i + 1:])
            break
        if a in ("-i", "--include"):
            if i + 1 < n and args[i + 1].startswith("inplace"):
                inplace = True
            i += 2
            continue
        if a.startswith("--include="):
            inplace = inplace or a.split("=", 1)[1].startswith("inplace")
        elif a.startswith("-i") and len(a) > 2:
            inplace = inplace or a[2:].startswith("inplace")
        elif a in ("-f", "-v", "-F", "-e", "-E", "-l", "--file", "--assign", "--field-separator", "--source",
                   "--exec", "--load"):
            if a in ("-e", "--source") and i + 1 < n:
                progs.append(args[i + 1])
            if a in ("-f", "--file", "-E", "--exec"):
                progs.append("")
            i += 2
            continue
        elif a.startswith(("-v", "-F")) and len(a) > 2:
            pass
        elif a.startswith("-") and len(a) > 1:
            pass
        else:
            pos.append(a)
        i += 1
    if not progs and pos:
        progs.append(pos.pop(0))
    if inplace:
        for p in pos:
            if not re.match(r"^[A-Za-z_]\w*=", p):
                ctx.write("awk -i inplace", p)
    for prog in progs:
        _awk_scan(prog, ctx)
    return None


_AWK_STR = re.compile(r'"(?:\\.|[^"\\])*"')


def _awk_scan(prog, ctx):
    if not prog or (">" not in prog and "system" not in prog and "|" not in prog):
        return
    strings = []

    def keep(m):
        strings.append(m.group(0))
        return "\x02%d\x02" % (len(strings) - 1)
    p = _AWK_STR.sub(keep, prog)
    p = re.sub(r"(?<![\w)\]])/(?:\\.|[^/\\\n])+/", "R", p)

    def unstr(t):
        t = t.strip()
        m = re.fullmatch(r"\x02(\d+)\x02", t)
        if m:
            return strings[int(m.group(1))][1:-1].replace('\\"', '"')
        return None
    for m in re.finditer(r"\bprintf?\b([^;{}\n]*)", p):
        seg = m.group(1)
        depth = 0
        for k, ch in enumerate(seg):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif depth == 0 and ch == ">":
                rest = seg[k + 1:].lstrip(">").strip()
                tgt = unstr(rest)
                if tgt is not None:
                    ctx.write("awk print >", tgt)
                elif rest:
                    ctx.unresolved("awk print >", "computed file name")
                break
            elif depth == 0 and ch == "|":
                rest = seg[k + 1:].lstrip("&").strip()
                cmd = unstr(rest)
                if cmd is not None and ctx.deeper():
                    run_bash_text(cmd, ctx.child())
                break
    for m in re.finditer(r"\bsystem\s*\(\s*(\x02\d+\x02)\s*\)", p):
        cmd = unstr(m.group(1))
        if cmd and ctx.deeper():
            run_bash_text(cmd, ctx.child())


# ---- nested shells -------------------------------------------------------------------------

def h_sh(argv, ctx, stdin, piped):
    name = _cmdname(argv[0])
    args = argv[1:]
    i = 0
    cmd = None
    from_stdin = False
    while i < len(args):
        a = args[i]
        if a == "--" or a == "-":
            i += 1
            break
        if a in ("-o", "+o", "-O", "+O", "--rcfile", "--init-file"):
            if a == "-o" and i + 1 < len(args) and args[i + 1] == "noexec":
                return None
            i += 2
            continue
        if a.startswith("--"):
            i += 1
            continue
        if (a.startswith("-") or a.startswith("+")) and len(a) > 1:
            if a.startswith("-") and "n" in a[1:]:
                return None
            if "c" in a[1:]:
                cmd = args[i + 1] if i + 1 < len(args) else ""
                rest = args[i + 2:]
                break
            if "s" in a[1:]:
                from_stdin = True
            i += 1
            continue
        break
    if not ctx.deeper():
        return None
    if cmd is not None:
        # bash -c CMD [ARG0 ARGS...]: $0 is ARG0 (or the shell name), not the enclosing script
        run_bash_text(cmd, ctx.child(argv=rest if rest else [name], script=rest[0] if rest else name))
        return None
    if i < len(args) and not from_stdin:
        scan_script(args[i], args[i:], ctx, "bash")
        return None
    if stdin is not None:
        run_bash_text(stdin, ctx.child(argv=[name] + args[i:], script=name, stdin=None))
    return None


def h_wsl(argv, ctx, stdin, piped):
    args = argv[1:]
    i = 0
    cwd = ctx.cwd
    exec_mode = False
    while i < len(args):
        a = args[i]
        if a in ("-d", "--distribution", "-u", "--user", "--shell-type", "--distribution-id"):
            i += 2
            continue
        if a == "--cd":
            if i + 1 < len(args):
                t = args[i + 1]
                st, p = norm_path(t, cwd, ctx.g, True)
                cwd = p if st == "path" else None
            i += 2
            continue
        if a in ("-e", "--exec"):
            exec_mode = True
            i += 1
            break
        if a == "--":
            i += 1
            break
        if a == "--export":
            if i + 2 < len(args):
                ctx.write("wsl --export", args[i + 2])
            return None
        if a in ("--unregister", "--import", "--import-in-place", "--install"):
            ctx.block("wsl " + a, "changes WSL distributions")
            return None
        if a.startswith("-"):
            i += 1
            continue
        break
    rest = args[i:]
    if not ctx.deeper():
        return None
    wctx = ctx.child(wsl=True, cwd=cwd, argv=None)
    if not rest:
        if stdin is not None:
            wctx.stdin = None
            run_bash_text(stdin, wctx)
        return None
    if exec_mode:
        dispatch(rest, wctx, stdin, piped)
    else:
        run_bash_text(" ".join(_quote_win(a) for a in rest), wctx)
    return None


def h_cmd(argv, ctx, stdin, piped):
    args = argv[1:]
    line = None
    for i, a in enumerate(args):
        if re.fullmatch(r"/{1,2}[ckCK]", a) or a.lower() in ("-c",):
            # PowerShell starts cmd.exe with legacy quoting (inner quotes as typed); msys escapes them as \"
            q = _quote_legacy if ctx.shell == "ps" else _quote_win
            line = " ".join(q(x) for x in args[i + 1:])
            break
        if not a.startswith("/"):
            break
    if line is None:
        if stdin is not None and ctx.deeper():
            analyze_cmd(stdin, ctx.child(shell="cmd", stdin=None))
        return None
    if line.startswith('"'):
        k = line.rfind('"')
        if k > 0:
            inner = line[1:k]
            keep = (line.count('"') == 2 and not re.search(r"[&<>()@^|]", inner)
                    and re.search(r"\.(exe|com|bat|cmd)$", inner, re.I))
            if not keep:
                line = inner + line[k + 1:]
    if ctx.deeper():
        analyze_cmd(line, ctx.child(shell="cmd"))
    return None


_PSEXE_PARAMS = ["command", "encodedcommand", "file", "executionpolicy", "windowstyle", "outputformat",
                 "inputformat", "version", "configurationname", "workingdirectory", "psconsolefile",
                 "custompipename", "settingsfile", "noprofile", "nologo", "noninteractive", "noexit", "sta",
                 "mta", "help", "login", "commandwithargs", "encodedarguments", "interactive"]
_PSEXE_VALUE = {"executionpolicy", "windowstyle", "outputformat", "inputformat", "version", "configurationname",
                "workingdirectory", "psconsolefile", "custompipename", "settingsfile", "encodedarguments"}
_PSEXE_ALIAS = {"c": "command", "e": "encodedcommand", "ec": "encodedcommand", "en": "encodedcommand",
                "enc": "encodedcommand", "f": "file", "ep": "executionpolicy", "ex": "executionpolicy",
                "w": "windowstyle", "nop": "noprofile", "noni": "noninteractive", "nol": "nologo",
                "wd": "workingdirectory", "o": "outputformat", "of": "outputformat", "cwa": "commandwithargs",
                "if": "inputformat", "v": "version", "l": "login", "i": "interactive"}


def _psexe_param(tok):
    t = tok.lstrip("-/").lower()
    if not t:
        return None
    if t in _PSEXE_ALIAS:
        return _PSEXE_ALIAS[t]
    hits = [p for p in _PSEXE_PARAMS if p.startswith(t)]
    if not hits:
        return None
    for pref in ("command", "encodedcommand", "file"):
        if pref in hits:
            return pref
    return hits[0]


def h_powershell(argv, ctx, stdin, piped):
    name = _cmdname(argv[0])
    args = argv[1:]
    i = 0
    cwd = ctx.cwd
    text = None
    while i < len(args):
        a = args[i]
        if a.startswith("-") or (a.startswith("/") and len(a) > 1 and name == "powershell" and "/" not in a[1:]):
            p = _psexe_param(a)
            if p in ("command", "commandwithargs"):
                rest = args[i + 1:]
                text = stdin if rest[:1] == ["-"] else " ".join(rest)
                break
            if p == "encodedcommand":
                enc = args[i + 1] if i + 1 < len(args) else ""
                text = _ps_decode(enc)
                if text is None:
                    ctx.g.add("unresolved", "powershell -EncodedCommand", "could not decode the encoded command")
                    return None
                break
            if p == "file":
                if i + 1 < len(args) and args[i + 1] != "-":
                    scan_script(args[i + 1], args[i + 1:], ctx.child(depth=ctx.depth, cwd=cwd), "ps")
                    return None
                text = stdin
                break
            if p == "workingdirectory" and i + 1 < len(args):
                st, q = norm_path(args[i + 1], cwd, ctx.g)
                cwd = q if st == "path" else None
            if p in _PSEXE_VALUE:
                i += 2
                continue
            i += 1
            continue
        if name == "pwsh":
            scan_script(a, args[i:], ctx.child(depth=ctx.depth, cwd=cwd), "ps")
            return None
        text = " ".join(args[i:])
        break
    if text is None:
        if stdin is not None:
            text = stdin
        else:
            return None
    if ctx.deeper():
        analyze_ps(text, ctx.child(shell="ps", cwd=cwd, stdin=None if text is stdin else ctx.stdin))
    return None


def _ps_decode(s):
    import base64
    try:
        s = s.strip()
        raw = base64.b64decode(s + "=" * (-len(s) % 4), validate=False)
        if len(raw) % 2:
            raw = raw[:-1]
        return raw.decode("utf-16-le")
    except Exception:
        return None


def h_start(argv, ctx, stdin, piped):
    args = argv[1:]
    i = 0
    cctx = ctx.child(depth=ctx.depth)
    if args and args[0].startswith('"') is False and args[0] == "":
        i = 1
    while i < len(args):
        a = args[i]
        if a.lower() == "/d" and i + 1 < len(args):
            _set_cwd(cctx, args[i + 1])
            i += 2
            continue
        if a.startswith("/"):
            i += 1
            continue
        break
    rest = args[i:]
    if len(rest) >= 2 and " " in rest[0]:
        rest = rest[1:]
    return dispatch(rest, cctx, stdin, piped)


def h_call(argv, ctx, stdin, piped):
    return dispatch(argv[1:], ctx, stdin, piped)


# ---- interpreters --------------------------------------------------------------------------

def _native_argv(argv, ctx):
    """Arguments as a native Windows program launched from Git Bash receives them (msys converts /tmp)."""
    if ctx.shell == "bash" and not ctx.wsl:
        return [argv[0]] + [_msys_arg(a, ctx.g) for a in argv[1:]]
    return argv


def h_python(argv, ctx, stdin, piped):
    argv = _native_argv(argv, ctx)
    args = argv[1:]
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-":
            if stdin is not None:
                analyze_python(stdin, ctx.child(depth=ctx.depth, stdin=None), ["-"] + args[i + 1:], None, "python stdin")
            return None
        if a == "--":
            i += 1
            break
        if a.startswith("--"):
            i += 2 if a == "--check-hash-based-pycs" else 1
            continue
        if a.startswith("-") and len(a) > 1:
            j = 1
            while j < len(a):
                ch = a[j]
                if ch in "cm":
                    v = a[j + 1:]
                    k = i + 1
                    if not v:
                        v = args[i + 1] if i + 1 < len(args) else ""
                        k = i + 2
                    rest = args[k:]
                    if ch == "c":
                        analyze_python(v, ctx, ["-c"] + rest, None, "python -c")
                    else:
                        _py_module(v, rest, ctx, argv[0])
                    return None
                if ch in "WX":
                    if not a[j + 1:]:
                        i += 1
                    break
                j += 1
            i += 1
            continue
        break
    if i < len(args):
        scan_script(args[i], args[i:], ctx, "python")
        return None
    if stdin is not None:
        analyze_python(stdin, ctx.child(depth=ctx.depth, stdin=None), [""], None, "python stdin")
    return None


def _venv_of(interp, ctx):
    p = (interp or "").replace("\\", "/")
    if "/" not in p:
        return ctx.venv
    d = _dirname(_dirname(p))
    return d


def _pytest_writes(args):
    """pytest snapshot plugins that rewrite files: syrupy/snapshottest --snapshot-update, pytest-regressions
    --force-regen/--regen-all, inline-snapshot --inline-snapshot=<create|fix|trim|update|review>."""
    for k, a in enumerate(args):
        if a in ("--snapshot-update", "--force-regen", "--regen-all", "--update-snapshots"):
            return True
        if a.startswith(("--snapshot-update=", "--update-snapshots=")):
            return True
        if a == "--inline-snapshot" or a.startswith("--inline-snapshot="):
            v = a.split("=", 1)[1] if "=" in a else (args[k + 1] if k + 1 < len(args) else "")
            if set(v.split(",")) - {"disable", "report", "short-report"}:
                return True
    return False


def h_pytest(argv, ctx, stdin, piped):
    if _pytest_writes(argv[1:]):
        ctx.write("pytest (updates snapshots)", ".")
    return None


def h_playwright(argv, ctx, stdin, piped):
    args = argv[1:]
    if not args or args[0] != "test":
        return None
    for k, a in enumerate(args):
        if a in ("-u", "--update-snapshots"):
            if (args[k + 1] if k + 1 < len(args) else "") != "none":
                ctx.write("playwright test --update-snapshots", ".")
                return None
        elif a.startswith(("--update-snapshots=", "-u=")) and a.split("=", 1)[1] != "none":
            ctx.write("playwright test --update-snapshots", ".")
            return None
    return None


def _py_module(mod, rest, ctx, interp):
    if mod in ("pytest", "py.test") and _pytest_writes(rest):
        ctx.write("python -m pytest (updates snapshots)", ".")
    if mod == "pip":
        _pip(rest, ctx, "python -m pip", _venv_of(interp, ctx))
    elif mod in ("venv", "virtualenv"):
        opts, pos = gnu(rest, long_val=("prompt", "python", "seeder", "activators"))
        for p in pos[:1]:
            ctx.write("python -m " + mod, p)
    elif mod in _FMT:
        _formatter(mod, rest, ctx)
    elif mod == "json.tool":
        opts, pos = gnu(rest, long_val=("indent",))
        if len(pos) >= 2:
            ctx.write("python -m json.tool (output)", pos[1])
    elif mod in ("zipfile", "tarfile"):
        if rest[:1] in (["-e"], ["--extract"]) and len(rest) >= 2:
            ctx.write("python -m %s -e" % mod, rest[2] if len(rest) >= 3 else ".")
        elif rest[:1] in (["-c"], ["--create"]) and len(rest) >= 2:
            ctx.write("python -m %s -c" % mod, rest[1])
    elif mod == "cProfile":
        opts, pos = gnu(rest, short_val="osm", first_pos_stops=True)
        o = val(opts, "o")
        if o:
            ctx.write("python -m cProfile -o", o)
    elif mod == "ensurepip":
        ctx.block("python -m ensurepip", "modifies a Python environment")
    elif mod in ("uv", "poetry", "pre_commit", "pre-commit", "nbconvert", "jupyter"):
        dispatch([mod.replace("_", "-")] + rest, ctx)
    elif re.fullmatch(r"[A-Za-z_][\w.]*", mod or ""):
        # python -m <module>: a module file in the working directory (sys.path[0] for -m) runs as a script
        rel = mod.replace(".", "/")
        for cand in (rel + ".py", rel + "/__init__.py", rel + "/__main__.py"):
            st, p = norm_path(_join(ctx.cwd or UNK, cand), None, ctx.g, ctx.wsl)
            if st == "path" and (p in ctx.g.created or (ctx.g.allowed(p) and _read_file(ctx.g, p) is not None)):
                scan_script(p, [p] + list(rest), ctx, "python")
                if cand.endswith(".py") and not cand.endswith("__init__.py"):
                    break


def h_node(argv, ctx, stdin, piped):
    argv = _native_argv(argv, ctx)
    name = _cmdname(argv[0])
    args = argv[1:]
    i = 0
    valopts = {"-r", "--require", "--import", "--loader", "--experimental-loader", "-C", "--conditions",
               "--title", "--input-type", "--env-file", "--inspect-port", "--max-old-space-size"}
    while i < len(args):
        a = args[i]
        if a in ("-e", "--eval", "-p", "--print"):
            code = args[i + 1] if i + 1 < len(args) else ""
            scan_js(code, ctx, ["node"] + args[i + 2:], None, name + " " + a)
            return None
        if a.startswith(("--eval=", "--print=")):
            scan_js(a.split("=", 1)[1], ctx, ["node"] + args[i + 1:], None, name + " --eval")
            return None
        if a == "-":
            if stdin is not None:
                scan_js(stdin, ctx.child(depth=ctx.depth, stdin=None), ["node"] + args[i + 1:], None, name + " stdin")
            return None
        if a in valopts:
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        break
    if i < len(args):
        scan_script(args[i], args[i:], ctx, "js")
    elif stdin is not None:
        scan_js(stdin, ctx.child(depth=ctx.depth, stdin=None), ["node"], None, name + " stdin")
    return None


def h_deno(argv, ctx, stdin, piped):
    args = argv[1:]
    if not args:
        return None
    sub = args[0]
    if sub == "eval":
        code = next((a for a in args[1:] if not a.startswith("-")), "")
        scan_js(code, ctx, ["deno"], None, "deno eval")
    elif sub == "run":
        pos = [a for a in args[1:] if not a.startswith("-")]
        if pos:
            scan_script(pos[0], pos, ctx, "js")
    elif sub in ("fmt", "lint"):
        _formatter("deno", args, ctx)
    return None


def h_bun(argv, ctx, stdin, piped):
    args = argv[1:]
    if not args:
        return None
    a = args[0]
    if a in ("-e", "--eval", "-p", "--print"):
        scan_js(args[1] if len(args) > 1 else "", ctx, ["bun"] + args[2:], None, "bun " + a)
        return None
    if a in ("add", "a", "remove", "rm", "install", "i", "update", "link", "unlink", "init", "create", "pm", "patch"):
        return h_npm(argv, ctx, stdin, piped)
    if a in ("x",):
        return dispatch(args[1:], ctx, stdin, piped)
    if a == "run":
        args = args[1:]
    pos = [x for x in args if not x.startswith("-")]
    if pos and re.search(r"\.(ts|tsx|js|mjs|cjs|jsx)$", pos[0]):
        scan_script(pos[0], pos, ctx, "js")
    elif pos and pos[0] != "test":
        _npm_script("bun", pos[0], args, ctx, ".")
    return None


def h_tsx(argv, ctx, stdin, piped):
    args = argv[1:]
    for i, a in enumerate(args):
        if a in ("-e", "--eval", "-p", "--print"):
            scan_js(args[i + 1] if i + 1 < len(args) else "", ctx, ["node"] + args[i + 2:], None, "tsx -e")
            return None
    pos = [x for x in args if not x.startswith("-")]
    if pos:
        scan_script(pos[0], pos, ctx, "js")
    return None


def h_ruby(argv, ctx, stdin, piped):
    args = argv[1:]
    codes = []
    inplace = False
    pos = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-e":
            codes.append(args[i + 1] if i + 1 < len(args) else "")
            i += 2
            continue
        if a in ("-r", "-I", "-C", "-E", "-x", "-F", "-W") and i + 1 < len(args):
            i += 2
            continue
        if a.startswith("-") and len(a) > 1:
            if "i" in a[1:] and not a.startswith(("-I", "-r", "-E", "-C", "--")):
                inplace = True
            if a.endswith("e") and not a.startswith("--"):
                codes.append(args[i + 1] if i + 1 < len(args) else "")
                i += 2
                continue
            i += 1
            continue
        pos.append(a)
        i += 1
    if not codes and pos:
        scan_script(pos[0], pos, ctx, "ruby")
        pos = pos[1:]
    for c in codes:
        scan_ruby(c, ctx, ["ruby"] + pos, "ruby -e")
    if inplace:
        for p in pos:
            ctx.write("ruby -i", p)
    return None


def h_perl(argv, ctx, stdin, piped):
    args = argv[1:]
    codes = []
    inplace = False
    pos = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            pos.extend(args[i + 1:])
            break
        if a.startswith("-") and len(a) > 1 and not a.startswith("--"):
            j = 1
            while j < len(a):
                ch = a[j]
                if ch == "i":
                    inplace = True
                    break
                if ch in "eE":
                    v = a[j + 1:]
                    if not v:
                        v = args[i + 1] if i + 1 < len(args) else ""
                        i += 1
                    codes.append(v)
                    break
                if ch in "MmIdDxC":
                    if ch == "I" and not a[j + 1:]:
                        i += 1
                    break
                if ch == "0":
                    j += 1
                    while j < len(a) and a[j] in "0123456789abcdefABCDEFx":
                        j += 1
                    continue
                if ch == "l":
                    j += 1
                    while j < len(a) and a[j] in "01234567":
                        j += 1
                    continue
                j += 1
            i += 1
            continue
        pos.append(a)
        i += 1
    if not codes and pos:
        scan_script(pos[0], pos, ctx, "perl")
        pos = pos[1:]
    for c in codes:
        scan_perl(c, ctx, ["perl"] + pos, "perl -e")
        if re.search(r"\$\^I\s*=", c):
            inplace = True
    if inplace:
        for p in pos:
            ctx.write("perl -i", p)
    return None


def h_php(argv, ctx, stdin, piped):
    args = argv[1:]
    for i, a in enumerate(args):
        if a == "-r":
            scan_php(args[i + 1] if i + 1 < len(args) else "", ctx, ["php"] + args[i + 2:], "php -r")
            return None
        if a == "-f" and i + 1 < len(args):
            scan_script(args[i + 1], args[i + 1:], ctx, "php")
            return None
    pos = [a for a in args if not a.startswith("-")]
    if pos:
        scan_script(pos[0], pos, ctx, "php")
    return None


# ---- package managers, formatters ----------------------------------------------------------

_INSTALL = {"install", "i", "in", "ins", "inst", "insta", "instal", "isnt", "isnta", "isntal", "isntall", "add", "a"}
_FROM_LOCK = {"ci", "clean-install", "install-clean", "isntall-clean", "ic", "install-ci-test", "cit"}
_MANIFEST = {"uninstall", "un", "unlink", "remove", "rm", "r", "update", "up", "upgrade", "udpate", "dedupe",
             "ddp", "prune", "link", "ln", "init", "create", "innit", "shrinkwrap", "set-script", "import",
             "patch-commit", "set"}
_NPM_VALOPTS = {"--workspace", "-w", "--filter", "-F", "--loglevel", "--registry", "--cache", "--userconfig",
                "--globalconfig", "--tag", "--otp", "--scope", "--reporter", "--package", "-p"}


def h_npm(argv, ctx, stdin, piped):
    tool = _cmdname(argv[0])
    args = argv[1:]
    prefix = None
    glob = False
    pos = []
    flags = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("--prefix", "-C", "--dir", "--cwd") and i + 1 < len(args):
            prefix = args[i + 1]
            i += 2
            continue
        if a.startswith(("--prefix=", "--dir=", "--cwd=")):
            prefix = a.split("=", 1)[1]
            i += 1
            continue
        if a in ("-g", "--global", "--location=global"):
            glob = True
            i += 1
            continue
        if a == "--":
            flags.extend(args[i:])
            break
        if a in _NPM_VALOPTS and i + 1 < len(args) and tool != "pnpm":
            i += 2
            continue
        if a.startswith("-"):
            flags.append(a)
            i += 1
            continue
        pos.append(a)
        i += 1
    sub = pos[0] if pos else ("install" if tool == "yarn" else None)
    rest = pos[1:]
    target = prefix or "."
    if sub is None:
        return None
    label = "%s %s" % (tool, sub)
    if sub in _INSTALL:
        if glob:
            ctx.block(label + " -g", "installs into the global package directory")
        elif sub in ("add", "a") or rest:
            ctx.write(label + " (changes package.json/lockfile)", target)
        return None
    if sub in _FROM_LOCK:
        return None
    if sub == "audit":
        if "fix" in rest:
            ctx.write(label + " fix", target)
        return None
    if sub == "pkg":
        if rest[:1] and rest[0] in ("set", "delete", "fix"):
            ctx.write(label + " " + rest[0], target)
        return None
    if sub == "version":
        if rest:
            ctx.write(label, target)
        return None
    if sub in _MANIFEST:
        if glob:
            ctx.block(label + " -g", "changes the global package directory")
        else:
            ctx.write(label, target)
        return None
    if sub in ("exec", "x", "dlx"):
        sub_argv = [a for a in args[args.index(sub) + 1:] if a != "--"] if sub in args else rest
        while sub_argv and sub_argv[0].startswith("-"):
            sub_argv = sub_argv[1:]
        return dispatch(sub_argv, ctx, stdin, piped)
    if sub in ("run", "run-script", "rum", "urn"):
        if rest:
            _npm_script(tool, rest[0], flags, ctx, target)
        return None
    if sub in ("test", "t", "tst", "tet"):
        # npm passes only the flags after -- to the script; yarn and pnpm pass all of them. Either way a
        # snapshot-update flag on the command line is treated as reaching the test runner.
        if any(_snap_flag(f) for f in flags):
            ctx.write("%s %s (updates snapshots)" % (tool, sub), target)
        return None
    if tool in ("yarn", "pnpm") and sub not in ("test", "t", "start", "build", "list", "ls", "info", "why",
                                                "outdated", "config", "cache", "bin", "help", "workspaces",
                                                "workspace", "dlx", "node", "licenses", "check", "audit"):
        _npm_script(tool, sub, flags, ctx, target)
    return None


_FIX_SCRIPT = re.compile(r"(^|[:_\-.])(format|fmt|fix|prettier|lintfix|lint-fix|autofix|write|prettify)($|[:_\-.])", re.I)
# A name that says fix or write rewrites files even when it also says lint ("lint:fix"). A formatter name that
# says check, verify or lint ("format:check", "check-format", "prettier:check") is a read-only check.
_FIX_STRONG = re.compile(r"(^|[:_\-.])(fix|lintfix|autofix|write)($|[:_\-.])", re.I)
_CHECK_SCRIPT = re.compile(r"(^|[:_\-.])(check|checks|verify|lint)($|[:_\-.])", re.I)
_SNAP_FLAGS = {"-u", "--updateSnapshot", "--update-snapshots", "--update-snapshot", "--update", "--snapshot-update"}


def _snap_flag(f):
    if f in _SNAP_FLAGS:
        return True
    k, eq, v = f.partition("=")
    return bool(eq) and k in _SNAP_FLAGS and v.lower() not in ("none", "false", "0")


def _npm_script(tool, script, flags, ctx, target):
    if "--" in flags:
        passthru = flags[flags.index("--") + 1:]
    else:
        passthru = flags if tool in ("yarn", "pnpm") else []   # yarn and pnpm pass every flag to the script
    named = _FIX_SCRIPT.search(script) and (_FIX_STRONG.search(script) or not _CHECK_SCRIPT.search(script))
    if named or any(f in ("--fix", "--write") or _snap_flag(f) for f in passthru):
        ctx.write("%s run %s (rewrites sources)" % (tool, show(script)), target)


def h_pip(argv, ctx, stdin, piped):
    venv = _venv_of(argv[0], ctx)
    _pip(argv[1:], ctx, _cmdname(argv[0]), venv)
    return None


def _pip(args, ctx, label, venv, uv=False):
    opts, pos = gnu(args, short_val="trcieCfdwp", long_val=(
        "target", "prefix", "root", "requirement", "constraint", "index-url", "extra-index-url", "editable",
        "find-links", "report", "dest", "wheel-dir", "python", "src", "upgrade-strategy", "platform",
        "python-version", "implementation", "abi", "progress-bar", "log", "cache-dir", "proxy", "timeout",
        "retries", "exists-action", "trusted-host", "cert", "client-cert", "only-binary", "no-binary",
        "config-settings", "global-option", "build-option", "override", "index-strategy", "keyring-provider",
        "resolution", "prerelease", "exclude-newer", "link-mode", "compile-bytecode", "reinstall-package",
        "refresh-package", "group", "extra"))
    if not pos:
        return
    sub = pos[0]
    lab = label + " " + sub
    if sub in ("install", "uninstall", "sync"):
        if has(opts, "dry-run"):
            return
        rep = val(opts, "report")
        if rep and rep != "-":
            ctx.write(lab + " --report", rep)
        tgt = val(opts, "t", "target", "prefix", "root")
        if tgt is not None:
            ctx.write(lab + " --target", tgt)
            return
        py = val(opts, "p", "python") if uv else None
        if py:
            venv = _venv_of(py, ctx) if ("/" in py.replace("\\", "/")) else None
        if uv and venv is None and not has(opts, "system"):
            venv = ctx.venv or ".venv"
        if venv:
            ctx.write(lab + " (into environment)", venv)
        else:
            ctx.block(lab, "installs into the active Python environment; use a venv or --target under the scratchpad")
    elif sub == "download":
        ctx.write(lab, val(opts, "d", "dest") or ".")
    elif sub == "wheel":
        ctx.write(lab, val(opts, "w", "wheel-dir") or ".")
    elif sub == "config" and pos[1:2] and pos[1] in ("set", "unset", "edit"):
        ctx.block(lab + " " + pos[1], "changes pip configuration")
    elif sub == "compile" and uv:
        o = val(opts, "o", "output-file")
        if o:
            ctx.write(lab + " -o", o)


def h_uv(argv, ctx, stdin, piped):
    args = argv[1:]
    proj = None
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] in ("--directory", "--project") and i + 1 < len(args):
            proj = args[i + 1]
            i += 2
            continue
        i += 1
    if i >= len(args):
        return None
    sub = args[i]
    rest = args[i + 1:]
    target = proj or "."
    if sub == "pip":
        _pip(rest, ctx, "uv pip", None, uv=True)
    elif sub == "run":
        return _uv_run(rest, ctx, stdin, piped)
    elif sub in ("add", "remove", "lock", "init"):
        ctx.write("uv " + sub, target)
    elif sub == "version" and any(not a.startswith("-") or a.startswith("--bump") for a in rest):
        ctx.write("uv version", target)
    elif sub == "venv":
        opts, pos = gnu(rest, short_val="p", long_val=("python", "prompt", "seed", "index-url", "link-mode"))
        ctx.write("uv venv", pos[0] if pos else ".venv")
    elif sub == "tool" and rest[:1] and rest[0] in ("install", "uninstall", "upgrade", "update-shell"):
        ctx.block("uv tool " + rest[0], "changes globally installed tools")
    elif sub == "tool" and rest[:1] == ["run"]:
        return _uvx(rest[1:], ctx, stdin, piped)
    elif sub == "export":
        opts, pos = gnu(rest, short_val="o", long_val=("output-file",))
        o = val(opts, "o", "output-file")
        if o:
            ctx.write("uv export -o", o)
    return None


def _uv_run(args, ctx, stdin, piped):
    valopts = {"--with", "--with-requirements", "--with-editable", "--python", "-p", "--project", "--directory",
               "--env-file", "--index", "--extra", "--group", "--package", "--index-url", "--extra-index-url",
               "--no-group", "--only-group", "--python-preference"}
    i = 0
    cctx = ctx
    while i < len(args):
        a = args[i]
        if a == "--directory" and i + 1 < len(args):
            cctx = ctx.child(depth=ctx.depth)
            _set_cwd(cctx, args[i + 1])
            i += 2
            continue
        if a in valopts:
            i += 2
            continue
        if a in ("-m", "--module"):
            return _py_module(args[i + 1] if i + 1 < len(args) else "", args[i + 2:], cctx, "python")
        if a == "--":
            i += 1
            break
        if a.startswith("-"):
            i += 1
            continue
        break
    rest = args[i:]
    if rest and rest[0].endswith(".py"):
        rest = ["python"] + rest
    return dispatch(rest, cctx, stdin, piped)


def _uvx(args, ctx, stdin, piped):
    valopts = {"--from", "--with", "--with-requirements", "--python", "-p", "--index", "--index-url",
               "--extra-index-url", "--with-editable"}
    i = 0
    while i < len(args):
        a = args[i]
        if a in valopts:
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        break
    rest = args[i:]
    if rest:
        rest = [re.sub(r"[@=].*$", "", rest[0])] + rest[1:]
    return dispatch(rest, ctx, stdin, piped)


def h_uvx(argv, ctx, stdin, piped):
    return _uvx(argv[1:], ctx, stdin, piped)


def h_npx(argv, ctx, stdin, piped):
    args = argv[1:]
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-p", "--package") and i + 1 < len(args):
            i += 2
            continue
        if a in ("-c", "--call") and i + 1 < len(args):
            if ctx.deeper():
                run_bash_text(args[i + 1], ctx.child())
            return None
        if a.startswith("-"):
            i += 1
            continue
        break
    rest = args[i:]
    if rest:
        rest = [re.sub(r"(?<=.)@[^/]*$", "", rest[0])] + rest[1:]
    return dispatch(rest, ctx, stdin, piped)


def h_runner(argv, ctx, stdin, piped):
    """poetry/pipenv/pdm/hatch/rye/pixi run X, conda run -n env X, bundle exec X."""
    name = _cmdname(argv[0])
    args = argv[1:]
    if not args:
        return None
    sub = args[0]
    if name in ("conda", "mamba", "micromamba"):
        if sub == "run":
            rest = args[1:]
            i = 0
            while i < len(rest) and rest[i].startswith("-"):
                i += 2 if rest[i] in ("-n", "--name", "-p", "--prefix", "--cwd") else 1
            return dispatch(rest[i:], ctx, stdin, piped)
        if sub in ("install", "remove", "update", "create", "uninstall", "upgrade"):
            ctx.block(name + " " + sub, "changes a conda environment")
        return None
    if sub in ("run", "exec"):
        return dispatch(args[1:], ctx, stdin, piped)
    write_subs = {
        "poetry": {"add", "remove", "update", "lock", "init", "new", "self"},
        "pipenv": {"install", "uninstall", "update", "lock", "upgrade"},
        "pdm": {"add", "remove", "update", "lock", "init"},
        "hatch": {"new", "version"},
        "rye": {"add", "remove", "lock", "init"},
        "pixi": {"add", "remove", "init", "upgrade"},
        "bundle": {"add", "remove", "update", "lock", "init", "binstubs"},
        "composer": {"require", "remove", "update", "init", "create-project", "dump-autoload", "dumpautoload"},
        "gem": {"install", "uninstall", "update", "cleanup", "pristine"},
        "cargo": {"add", "remove", "rm", "update", "fix", "new", "init", "install", "uninstall",
                  "generate-lockfile", "vendor"},
        "go": {"get", "install", "generate", "fix", "fmt"},
        "dotnet": {"add", "remove", "new"},
    }.get(name, set())
    if name == "pipenv" and sub == "install" and len(args) == 1:
        return None
    if name == "poetry" and sub == "version" and len(args) > 1:
        ctx.write("poetry version", ".")
    elif name == "gem" and sub in write_subs:
        ctx.block("gem " + sub, "changes installed gems")
    elif name == "cargo" and sub in ("install", "uninstall"):
        ctx.block("cargo " + sub, "changes globally installed binaries")
    elif name == "go" and sub == "install":
        ctx.block("go install", "writes into GOPATH/bin")
    elif sub in write_subs:
        ctx.write("%s %s" % (name, sub), ".")
    elif name == "cargo" and sub == "fmt" and "--check" not in args:
        ctx.write("cargo fmt", ".")
    elif name == "cargo" and sub == "clippy" and "--fix" in args:
        ctx.write("cargo clippy --fix", ".")
    elif name == "cargo" and sub == "insta" and args[1:2] and args[1] in ("accept", "review", "reject"):
        ctx.write("cargo insta " + args[1], ".")
    elif name == "cargo" and sub == "insta" and args[1:2] == ["test"] and _insta_test_writes(args[2:]):
        ctx.write("cargo insta test (updates snapshots)", ".")
    elif name == "go" and sub in ("mod", "work") and args[1:2] and args[1] in ("tidy", "edit", "init", "vendor",
                                                                                  "use", "sync"):
        if not (args[1] == "tidy" and any(a in ("-diff", "--diff") for a in args[2:])):
            ctx.write("go %s %s" % (sub, args[1]), ".")
    elif name == "dotnet" and sub == "format" and "--verify-no-changes" not in args:
        ctx.write("dotnet format", ".")
    elif name == "dotnet" and sub == "tool" and args[1:2] and args[1] in ("install", "uninstall", "update"):
        ctx.block("dotnet tool " + args[1], "changes installed tools")
    return None


def _insta_test_writes(args):
    for k, a in enumerate(args):
        if a in ("--accept", "--accept-unseen", "--review", "--force-update-snapshots"):
            return True
        if a == "--unreferenced" or a.startswith("--unreferenced="):
            v = a.split("=", 1)[1] if "=" in a else (args[k + 1] if k + 1 < len(args) else "")
            if v in ("delete", "auto"):
                return True
    return False


_FMT = {"prettier", "eslint", "black", "ruff", "isort", "autopep8", "autoflake", "yapf", "pyupgrade", "gofmt",
        "goimports", "rustfmt", "clang-format", "shfmt", "stylua", "biome", "dprint", "rubocop", "stylelint",
        "markdownlint", "markdownlint-cli2", "standard", "xo", "sqlfluff", "php-cs-fixer", "phpcbf", "codespell",
        "typos", "pre-commit", "jest", "vitest", "terraform", "deno", "eslint_d", "prettierd", "lefthook",
        "golangci-lint"}
_FMT_VALOPTS = {"-l", "--line-length", "--config", "-t", "--target-version", "--settings-path", "--profile",
                "--parser", "--plugin", "--ignore-path", "--select", "--ignore", "--extend-select", "--exclude",
                "--extend-exclude", "--stdin-filename", "--cache-dir", "--cache-location", "-c", "--rule",
                "--ext", "--format", "-f", "--max-warnings", "--style", "--indent-width", "--indent-type",
                "--output-format", "--files", "--hook-stage", "--from-ref", "--to-ref", "--dialect",
                "--testNamePattern", "-k", "--rules"}


def _fmt_writes(name, args):
    a = set(args)
    first = args[0] if args else ""
    if name in ("prettier", "prettierd"):
        return bool(a & {"--write", "-w"})
    if name in ("eslint", "eslint_d", "stylelint", "markdownlint", "markdownlint-cli2", "standard", "xo"):
        return any(x == "--fix" or x.startswith("--fix=") for x in args) and "--fix-dry-run" not in a
    if name == "black":
        return not (a & {"--check", "--diff", "-c", "--code", "-"}) and not any(x.startswith("--code") for x in args)
    if name == "ruff":
        if first == "format":
            return not (a & {"--check", "--diff"})
        return bool(a & {"--fix", "--fix-only"}) and not (a & {"--diff", "--no-fix"})
    if name == "isort":
        return not (a & {"--check-only", "--check", "-c", "--diff", "--stdout", "-"})
    if name in ("autopep8", "autoflake", "yapf"):
        return bool(a & {"-i", "--in-place"})
    if name in ("pyupgrade", "phpcbf"):
        return True
    if name in ("gofmt", "goimports"):
        return "-w" in a
    if name == "rustfmt":
        return "--check" not in a and not any(x.startswith("--emit") for x in args)
    if name == "clang-format":
        return "-i" in a
    if name == "shfmt":
        return bool(a & {"-w", "--write"})
    if name == "stylua":
        return not (a & {"--check", "-c"})
    if name == "biome":
        return bool(a & {"--write", "--apply", "--apply-unsafe", "--fix", "--unsafe"})
    if name == "dprint":
        return first == "fmt"
    if name == "rubocop":
        return bool(a & {"-a", "-A", "--autocorrect", "--autocorrect-all", "--auto-correct", "--auto-correct-all",
                         "-x", "--fix-layout"})
    if name == "sqlfluff":
        return first in ("fix", "format")
    if name == "php-cs-fixer":
        return first == "fix" and "--dry-run" not in a
    if name in ("codespell", "typos"):
        return bool(a & {"-w", "--write-changes"})
    if name in ("pre-commit", "lefthook"):
        return first in ("run", "") or not args
    if name in ("jest", "vitest"):
        return bool(a & {"-u", "--updateSnapshot", "--update"})
    if name == "terraform":
        return first == "fmt" and not (a & {"-check", "--check"})
    if name == "golangci-lint":
        if first == "fmt":
            return not (a & {"--diff", "-d", "--stdin"})
        return first == "run" and any(x == "--fix" or (x.startswith("--fix=") and x[6:].lower() not in ("false", "0"))
                                      for x in args)
    if name == "deno":
        return (first == "fmt" and "--check" not in a) or (first == "lint" and "--fix" in a)
    return False


def _formatter(name, args, ctx):
    if not _fmt_writes(name, args):
        return
    pos = []
    skip_first = name in ("ruff", "dprint", "sqlfluff", "php-cs-fixer", "terraform", "deno", "pre-commit",
                          "lefthook", "golangci-lint")
    i = 0
    while i < len(args):
        a = args[i]
        if a in _FMT_VALOPTS:
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        pos.append(a)
        i += 1
    if skip_first and pos:
        pos = pos[1:]
    if name in ("jest", "vitest", "pre-commit", "lefthook"):
        pos = []
    for p in pos or ["."]:
        ctx.write(name + " (rewrites files)", p)


def h_fmt(argv, ctx, stdin, piped):
    _formatter(_cmdname(argv[0]), argv[1:], ctx)
    return None


# ---- git -----------------------------------------------------------------------------------

_GIT_READ = {"status", "log", "diff", "show", "blame", "annotate", "grep", "ls-files", "ls-tree", "ls-remote",
             "rev-parse", "merge-base", "cat-file", "describe", "rev-list", "shortlog", "whatchanged",
             "for-each-ref", "show-ref", "name-rev", "count-objects", "verify-commit", "verify-tag", "verify-pack",
             "check-ignore", "check-attr", "check-mailmap", "check-ref-format", "var", "version", "help", "cherry",
             "range-diff", "diff-tree", "diff-files", "diff-index", "show-branch", "fetch", "get-tar-commit-id",
             "column", "fsck", "difftool", "request-pull", "patch-id", "show-index", "stripspace", "credential",
             "verify-pack", "help", "--version", "--help", "-h", "-v"}
_GIT_WRITE = {"commit", "checkout", "switch", "restore", "reset", "revert", "merge", "rebase", "cherry-pick", "am",
              "pull", "push", "rm", "mv", "add", "stage", "clean", "gc", "prune", "repack", "replace",
              "filter-branch", "filter-repo", "update-ref", "update-index", "update-server-info", "read-tree",
              "write-tree", "commit-tree", "checkout-index", "merge-file", "merge-index", "mktree", "mktag",
              "pack-refs", "rerere", "maintenance", "fast-import", "unpack-objects", "index-pack", "prune-packed",
              "mergetool", "citool", "gui", "apply", "stash", "worktree", "branch", "tag", "config", "remote",
              "reflog", "notes", "submodule", "bisect", "symbolic-ref", "sparse-checkout", "lfs", "hash-object",
              "init", "clone", "archive", "format-patch", "bundle", "interpret-trailers", "mailsplit",
              "send-email", "subtree"}
_GIT_DRYRUN = {"add": ("n", "dry-run"), "rm": ("n", "dry-run"), "mv": ("n", "dry-run"), "clean": ("n", "dry-run"),
               "push": ("n", "dry-run"), "commit": ("dry-run",), "stage": ("n", "dry-run")}


def h_git(argv, ctx, stdin, piped):
    args = argv[1:]
    i = 0
    cwd = ctx.cwd
    gitdir = ctx.env.get("GIT_DIR", [None])[0]
    worktree = ctx.env.get("GIT_WORK_TREE", [None])[0]
    while i < len(args):
        a = args[i]
        if a == "-C" and i + 1 < len(args):
            st, p = norm_path(args[i + 1], cwd, ctx.g, ctx.wsl)
            cwd = p if st == "path" else None
            i += 2
            continue
        if a in ("-c", "--namespace", "--exec-path", "--super-prefix", "--config-env") and i + 1 < len(args):
            i += 2
            continue
        if a in ("--git-dir", "--work-tree") and i + 1 < len(args):
            if a == "--git-dir":
                gitdir = args[i + 1]
            else:
                worktree = args[i + 1]
            i += 2
            continue
        if a.startswith("--git-dir="):
            gitdir = a.split("=", 1)[1]
        elif a.startswith("--work-tree="):
            worktree = a.split("=", 1)[1]
        elif not a.startswith("-"):
            break
        i += 1
    if i >= len(args):
        return None
    sub = args[i]
    rest = args[i + 1:]
    gctx = ctx.child(depth=ctx.depth, cwd=cwd)
    act = _git_classify(sub, rest, gctx)
    if act is None:
        if sub == "ls-files" or (sub in ("diff", "show", "log", "ls-tree", "diff-tree") and
                                 any(a in ("--name-only", "--name-status") for a in rest)):
            return (cwd or UNK) + "/" + NAME + "\n"
        return None
    kind, info = act
    label = "git " + sub
    if kind == "path":
        for p in info:
            gctx.write(label, p)
        return None
    if kind == "nested":
        if ctx.deeper():
            run_bash_text(info, gctx.child())
        return None
    if kind == "unsafe":
        ctx.g.add("unresolved", label, info)
        return None
    for p in info or ():
        gctx.write(label, p)   # git apply --directory=<root>: patched files land under <root>
    locs = [("repository", cwd)]
    for nm, v in (("--git-dir", gitdir), ("--work-tree", worktree)):
        if v:
            st, p = norm_path(v, cwd, ctx.g, ctx.wsl)
            locs.append((nm, p if st == "path" else None))
    for nm, p in locs:
        if p is None:
            ctx.g.add("unresolved", label, "repository location unknown")
            return None
    for nm, p in locs:
        if not ctx.g.allowed(p):
            ctx.g.add("git", label, show(p), p)
            return None
    return None


def _git_classify(sub, rest, ctx):
    """None = read-only; ('repo', None) = changes the repository; ('path', [..]); ('nested', text)."""
    opts, pos = gnu(rest, short_val="", long_val=())
    flags = {k for k, _ in opts}
    if sub in _GIT_READ:
        out = None
        for k, v in opts:
            if k == "output" and v:
                out = v
        if out is None and "--output" in rest:
            j = rest.index("--output")
            out = rest[j + 1] if j + 1 < len(rest) else None
        return ("path", [out]) if out else None
    if sub not in _GIT_WRITE:
        return ("repo", None)  # an unknown subcommand or alias may change the repository
    if sub in _GIT_DRYRUN and flags & set(_GIT_DRYRUN[sub]):
        return None
    if sub == "branch":
        wflags = {"d", "D", "delete", "m", "M", "move", "c", "C", "copy", "u", "set-upstream-to", "unset-upstream",
                  "edit-description", "f", "force", "t", "track", "no-track", "create-reflog", "set-upstream"}
        if flags & wflags:
            return ("repo", None)
        if flags & {"l", "list", "a", "all", "r", "remotes", "show-current", "contains", "no-contains", "merged",
                    "no-merged", "points-at"}:
            return None
        return ("repo", None) if _git_positionals(rest, {"sort", "format", "color", "column", "abbrev"}) else None
    if sub == "tag":
        if flags & {"d", "delete", "a", "annotate", "s", "sign", "u", "local-user", "f", "force", "m", "message",
                    "F", "file", "e", "edit", "create-reflog"}:
            return ("repo", None)
        if flags & {"l", "list", "n", "contains", "no-contains", "merged", "no-merged", "points-at", "v", "verify"} \
                or any(k.startswith("n") and k[1:].isdigit() for k in flags):
            return None
        return ("repo", None) if _git_positionals(rest, {"sort", "format", "color", "column", "cleanup"}) else None
    if sub == "config":
        if pos[:1] and pos[0] in ("get", "list", "get-color", "get-colorbool"):
            return None
        if pos[:1] and pos[0] in ("set", "unset", "rename-section", "remove-section", "edit"):
            return _git_config_target(rest, ctx)
        if flags & {"add", "replace-all", "unset", "unset-all", "rename-section", "remove-section", "e", "edit"}:
            return _git_config_target(rest, ctx)
        if flags & {"get", "get-all", "get-regexp", "get-urlmatch", "list", "l", "get-color", "get-colorbool"}:
            return None
        npos = _git_positionals(rest, {"file", "f", "blob", "type", "default", "comment", "value"})
        return _git_config_target(rest, ctx) if len(npos) >= 2 else None
    if sub == "remote":
        if not pos or pos[0] in ("show", "get-url", "update"):
            return None
        return ("repo", None)
    if sub == "stash":
        return None if pos[:1] and pos[0] in ("list", "show") else ("repo", None)
    if sub == "worktree":
        return None if pos[:1] == ["list"] else ("repo", None)
    if sub == "reflog":
        return ("repo", None) if pos[:1] and pos[0] in ("expire", "delete") else None
    if sub == "notes":
        return None if not pos or pos[0] in ("list", "show", "get-ref") else ("repo", None)
    if sub == "submodule":
        if not pos or pos[0] in ("status", "summary"):
            return None
        if pos[0] == "foreach":
            return ("nested", " ".join(pos[1:]))
        return ("repo", None)
    if sub == "bisect":
        return None if pos[:1] and pos[0] in ("log", "view", "visualize", "terms", "help") else ("repo", None)
    if sub == "symbolic-ref":
        return ("repo", None) if len(pos) >= 2 or flags & {"d", "delete"} else None
    if sub == "sparse-checkout":
        return None if pos[:1] == ["list"] else ("repo", None)
    if sub == "lfs":
        if not pos or pos[0] in ("ls-files", "status", "env", "version", "logs", "locks", "fetch", "fsck"):
            return None
        if pos[0] == "track" and len(pos) == 1:
            return None
        return ("repo", None)
    if sub == "hash-object":
        return ("repo", None) if "w" in flags else None
    if sub == "apply":
        if "unsafe-paths" in flags:
            return ("unsafe", "--unsafe-paths lets the patch write outside the working tree")
        if flags & {"check", "stat", "numstat", "summary"} and "apply" not in flags:
            return None
        d = val(opts, "directory")
        if d is None and "--directory" in rest:
            j = rest.index("--directory")
            d = rest[j + 1] if j + 1 < len(rest) else UNK
        return ("repo", [d]) if d is not None else ("repo", None)
    if sub == "archive":
        o = val(gnu(rest, short_val="o", long_val=("output",))[0], "o", "output")
        return ("path", [o]) if o else None
    if sub == "format-patch":
        if "stdout" in flags:
            return None
        o = val(gnu(rest, short_val="o", long_val=("output-directory",))[0], "o", "output-directory")
        return ("path", [o or "."])
    if sub == "bundle":
        if pos[:1] == ["create"] and len(pos) >= 2:
            return ("path", [pos[1]])
        return ("repo", None) if pos[:1] == ["unbundle"] else None
    if sub == "clone":
        o2, p2 = gnu(rest, short_val="bocujl", long_val=(
            "branch", "depth", "origin", "config", "reference", "reference-if-able", "separate-git-dir",
            "upload-pack", "jobs", "filter", "shallow-since", "shallow-exclude", "template", "server-option",
            "bundle-uri", "revision", "recurse-submodules"))
        outs = []
        if len(p2) >= 2:
            outs.append(p2[1])
        elif p2:
            base = re.sub(r"\.git$", "", p2[0].rstrip("/\\").replace("\\", "/").rsplit("/", 1)[-1].rsplit(":", 1)[-1])
            outs.append(base or NAME)
        sep = val(o2, "separate-git-dir")
        if sep:
            outs.append(sep)
        return ("path", outs) if outs else None
    if sub == "init":
        o2, p2 = gnu(rest, short_val="b", long_val=("separate-git-dir", "initial-branch", "template",
                                                    "object-format", "ref-format"))
        outs = [p2[0] if p2 else "."]
        sep = val(o2, "separate-git-dir")
        if sep:
            outs.append(sep)
        return ("path", outs)
    if sub == "interpret-trailers":
        return ("path", pos) if "in-place" in flags and pos else None
    if sub == "mailsplit":
        o = next((a[2:] for a in rest if a.startswith("-o")), None)
        return ("path", [o or "."])
    if sub == "send-email":
        return None if "dry-run" in flags else ("repo", None)
    return ("repo", None)


def _git_positionals(rest, valopts):
    out = []
    i = 0
    while i < len(rest):
        a = rest[i]
        if a == "--":
            out.extend(rest[i + 1:])
            break
        if a.startswith("--"):
            k = a[2:].split("=", 1)[0]
            if "=" not in a and k in valopts:
                i += 1
        elif a.startswith("-") and len(a) > 1:
            if a[1:] in valopts:
                i += 1
        else:
            out.append(a)
        i += 1
    return out


def _git_config_target(rest, ctx):
    opts, pos = gnu(rest, short_val="f", long_val=("file", "blob", "type", "default", "comment", "value"))
    f = val(opts, "f", "file")
    if f:
        return ("path", [f])
    if has(opts, "global"):
        return ("path", ["~/.gitconfig"])
    if has(opts, "system"):
        return ("path", ["c:/program files/git/etc/gitconfig"])
    return ("repo", None)


# ---- handler table -------------------------------------------------------------------------

HANDLERS = {
    "echo": h_echo, "printf": h_printf, "cat": h_cat, "pwd": h_pwd, "cd": h_cd, "chdir": h_cd,
    "pushd": h_pushd, "popd": h_popd, "export": h_export, "declare": h_export, "typeset": h_export,
    "local": h_export, "readonly": h_export, "unset": h_unset, "read": h_read, "mapfile": h_mapfile,
    "readarray": h_mapfile, "source": h_source, ".": h_source, "eval": h_eval, "exec": h_exec,
    "env": h_env, "xargs": h_xargs, "find": h_find, "tee": h_tee, "dd": h_dd, "grep": h_grep, "egrep": h_grep,
    "fgrep": h_grep, "rg": h_grep, "ag": h_grep,
    "cp": h_cp, "mv": h_cp, "copy": h_cp, "xcopy": h_cp, "move": h_cp, "install": h_install, "ln": h_ln,
    "chmod": h_chmod, "chown": h_chmod, "chgrp": h_chmod, "mknod": h_mknod, "mktemp": h_mktemp,
    "del": h_cmd_rm, "erase": h_cmd_rm, "rd": h_cmd_rm, "md": h_cmd_rm, "ren": h_cmd_rm, "mklink": h_cmd_rm,
    "attrib": h_cmd_rm, "icacls": h_cmd_rm, "takeown": h_cmd_rm, "robocopy": h_cmd_rm,
    "cygpath": h_cygpath, "wslpath": h_cygpath, "realpath": h_realpath, "readlink": h_realpath,
    "dirname": h_dirname, "basename": h_basename, "date": h_nameish, "uuidgen": h_nameish,
    "hostname": h_nameish, "whoami": h_nameish, "nproc": h_nameish, "id": h_nameish,
    "curl": h_curl, "wget": h_wget, "aria2c": h_aria2c,
    "tar": h_tar, "bsdtar": h_tar, "unzip": h_unzip, "zip": h_zip, "7z": h_7z, "7za": h_7z, "7zr": h_7z,
    "gzip": h_gzip, "gunzip": h_gzip, "bzip2": h_gzip, "bunzip2": h_gzip, "xz": h_gzip, "unxz": h_gzip,
    "lzma": h_gzip, "unlzma": h_gzip, "zstd": h_gzip, "unzstd": h_gzip, "lz4": h_gzip, "unlz4": h_gzip,
    "compress": h_gzip, "uncompress": h_gzip, "brotli": h_gzip, "cpio": h_cpio,
    "rsync": h_rsync, "scp": h_scp, "patch": h_patch, "sort": h_sort, "uniq": h_uniq,
    "pandoc": h_outflag, "iconv": h_outflag, "pdftotext": h_pdftotext, "split": h_split, "csplit": h_split,
    "convert": h_convert, "magick": h_convert, "mogrify": h_convert, "ffmpeg": h_ffmpeg, "sd": h_sd,
    "yq": h_yq, "ed": h_editor, "ex": h_editor, "vi": h_editor, "vim": h_editor, "nvim": h_editor,
    "nano": h_editor, "emacs": h_editor, "micro": h_editor, "view": h_editor, "red": h_editor,
    "pytest": h_pytest, "py.test": h_pytest, "playwright": h_playwright, "xxd": h_xxd, "certutil": h_certutil,
    "openssl": h_openssl,
    "sed": h_sed, "gsed": h_sed, "awk": h_awk, "gawk": h_awk, "mawk": h_awk, "nawk": h_awk,
    "bash": h_sh, "sh": h_sh, "zsh": h_sh, "dash": h_sh, "ksh": h_sh, "ash": h_sh, "mksh": h_sh, "fish": h_sh,
    "wsl": h_wsl, "cmd": h_cmd, "powershell": h_powershell, "pwsh": h_powershell, "start": h_start,
    "call": h_call, "python": h_python, "node": h_node, "nodejs": h_node, "deno": h_deno, "bun": h_bun,
    "tsx": h_tsx, "ts-node": h_tsx, "ts-node-esm": h_tsx, "esno": h_tsx, "ruby": h_ruby, "perl": h_perl,
    "php": h_php, "npm": h_npm, "pnpm": h_npm, "yarn": h_npm, "cnpm": h_npm, "pip": h_pip, "pip3": h_pip,
    "uv": h_uv, "uvx": h_uvx, "npx": h_npx, "bunx": h_npx, "pnpx": h_npx,
    "poetry": h_runner, "pipenv": h_runner, "pdm": h_runner, "hatch": h_runner, "rye": h_runner,
    "pixi": h_runner, "conda": h_runner, "mamba": h_runner, "micromamba": h_runner, "bundle": h_runner,
    "composer": h_runner, "gem": h_runner, "cargo": h_runner, "go": h_runner, "dotnet": h_runner,
    "git": h_git, "set": h_set, "shift": h_shift,
}
for _n in _SIMPLE:
    HANDLERS[_n] = h_simple
for _n in _WRAP:
    HANDLERS[_n] = h_wrapper
for _n in _FMT:
    if _n not in HANDLERS:
        HANDLERS[_n] = h_fmt


# --------------------------------------------------------------------------------------------
# cmd.exe
# --------------------------------------------------------------------------------------------

def analyze_cmd(text, ctx):
    g = ctx.g
    if _too_big(text, ctx):
        return None

    def env_repl(m):
        tok = m.group(0)
        if tok == "%%":
            return "%"
        nm = m.group(1)
        if nm is None:
            return tok
        if nm.startswith("~"):
            if re.fullmatch(r"~[a-z]*0", nm, re.I) and ctx.script:
                return _dirname(ctx.script) + "/"
            return UNK
        if nm.isdigit():
            k = int(nm)
            return ctx.argv[k] if ctx.argv and k < len(ctx.argv) else UNK
        if nm == "*":
            return " ".join(ctx.argv[1:]) if ctx.argv else UNK
        up = nm.upper().split(":", 1)[0]
        if up in ("TEMP", "TMP", "TMPDIR"):
            return g.temp_os
        if up == "CD":
            return ctx.cwd or UNK
        if up in ("USERPROFILE", "HOME"):
            return g.home_os
        if up in ctx.env:
            return ctx.env[up][0]
        v = os.environ.get(up)
        return v if v is not None else UNK
    for line in re.split(r"\r?\n", text):
        line = re.sub(r"%%|%(~?[A-Za-z0-9_*:~\-.=\\/]+)%|%(~[a-z]*[0-9])|%([0-9*])",
                      lambda m: env_repl(m) if m.group(0) == "%%" or m.group(1) else
                      env_repl(type("M", (), {"group": lambda s, k=0, mm=m: mm.group(0) if k == 0 else (mm.group(2) or mm.group(3))})()),
                      line)
        line = re.sub(r"![A-Za-z_][\w]*!", UNK, line)
        stripped = line.strip()
        if not stripped or re.match(r"(?i)^(@?rem\b|::)", stripped):
            continue
        for words, redirs in _cmd_tokenize(line, g):
            for fd, op, tgt in redirs:
                ctx.write("cmd redirect " + (fd or "") + op, tgt)
            _cmd_exec(words, ctx)


def _cmd_tokenize(line, g):
    cmds = []
    words, redirs = [], []
    cur = []
    inq = False
    i, n = 0, len(line)
    pending = None

    def flush_word():
        nonlocal cur, pending
        if cur:
            w = "".join(cur)
            cur = []
            if pending is not None:
                redirs.append((pending[0], pending[1], w))
                pending = None
            else:
                words.append(w)
    while i < n:
        c = line[i]
        if c == '"':
            inq = not inq
            i += 1
            continue
        if inq:
            cur.append(c)
            i += 1
            continue
        if c == "^" and i + 1 < n:
            cur.append(line[i + 1])
            i += 2
            continue
        if c in " \t,;=" and not (c == "=" and cur):
            flush_word()
            i += 1
            continue
        if c in "&|()":
            flush_word()
            if words or redirs:
                cmds.append((words, redirs))
            words, redirs = [], []
            i += 2 if line[i:i + 2] in ("&&", "||") else 1
            continue
        if c in "<>":
            fd = None
            if cur and len(cur) == 1 and cur[0] in "0123456789":
                fd = cur[0]
                cur = []
            flush_word()
            op = ">>" if line[i:i + 2] == ">>" else c
            i += len(op)
            if i < n and line[i] == "&":
                i += 1
                while i < n and line[i].isdigit():
                    i += 1
                continue
            if op != "<":
                pending = (fd, op)
            else:
                pending = ("in", "<")
            continue
        cur.append(c)
        i += 1
    flush_word()
    if words or redirs:
        cmds.append((words, redirs))
    out = []
    for w, r in cmds:
        out.append((w, [x for x in r if x[0] != "in"]))
    return out


def _cmd_exec(words, ctx):
    while words and words[0].startswith("@"):
        words = [words[0][1:]] + words[1:] if words[0] != "@" else words[1:]
        words = [w for w in words if w != ""] if words and words[0] == "" else words
    if not words:
        return
    head = words[0].lower()
    if head == "if":
        w = words[1:]
        if w[:1] and w[0].lower() == "not":
            w = w[1:]
        if w[:1] and w[0].lower() == "/i":
            w = w[1:]
        if w[:1] and w[0].lower() in ("exist", "errorlevel", "defined", "cmdextversion"):
            w = w[2:]
        elif len(w) >= 3 and w[1].upper() in ("EQU", "NEQ", "LSS", "LEQ", "GTR", "GEQ"):
            w = w[3:]
        elif w and "==" in w[0]:
            w = w[1:]
        elif len(w) >= 3 and w[1] == "==":
            w = w[3:]
        return _cmd_exec(w, ctx)
    if head == "else":
        return _cmd_exec(words[1:], ctx)
    if head == "for":
        low = [x.lower() for x in words]
        if "do" in low:
            return _cmd_exec(words[low.index("do") + 1:], ctx)
        return
    if head == "set":
        rest = " ".join(words[1:])
        m = re.match(r"^(?:/a\s+|/p\s+)?([A-Za-z_][\w]*)=(.*)$", rest)
        if m:
            ctx.env[m.group(1).upper()] = [m.group(2)]
        return
    if head in ("cd", "chdir"):
        args = [a for a in words[1:] if a.lower() != "/d"]
        if args:
            _set_cwd(ctx, " ".join(args))
        return
    if head in ("rmdir", "mkdir"):
        sw, pos = _cmd_split(words[1:])
        for p in pos:
            ctx.write(head, p)
        return
    dispatch(words, ctx)


# --------------------------------------------------------------------------------------------
# PowerShell
# --------------------------------------------------------------------------------------------

_PS_BARE = re.compile(r"[^\s;|&(){}\"'`,$=<>]+")
_PS_TYPE = re.compile(r"\[([A-Za-z_][\w.`+]*(?:\[[\w.,`\s]*\])?)\]")
_PS_REDIR = re.compile(r"(\*|\d)?(>>|>)(&\d)?")
_PS_VAR = re.compile(r"\$(?:\{([^}]*)\}|([A-Za-z_][\w]*:[A-Za-z_][\w]*)|([A-Za-z_][\w]*)|([$?^_]))")


class PSLexer:
    def __init__(self, text, g):
        self.s = text
        self.n = len(text)
        self.i = 0
        self.g = g

    def toks(self, stop=None):
        s, n = self.s, self.n
        out = []
        last_end = -1
        while self.i < n:
            self.g.tick()
            c = s[self.i]
            if c in " \t\r\f\v\u00a0":
                self.i += 1
                continue
            if c == "`" and self.i + 1 < n and s[self.i + 1] in "\r\n":
                self.i += 2
                continue
            if c == "\n":
                out.append(("op", "\n"))
                self.i += 1
                continue
            if s.startswith("<#", self.i):
                j = s.find("#>", self.i + 2)
                self.i = n if j < 0 else j + 2
                continue
            if c == "#":
                j = s.find("\n", self.i)
                self.i = n if j < 0 else j
                continue
            if stop and c == stop:
                self.i += 1
                return out
            if c in ")}":
                self.i += 1
                continue
            start = self.i
            tok = None
            if c == "{":
                self.i += 1
                tok = ("block", self.toks("}"))
            elif c == "(":
                self.i += 1
                tok = ("paren", self.toks(")"))
            elif s.startswith("$(", self.i):
                self.i += 2
                tok = ("word", [("sub", self.toks(")"))])
            elif s.startswith("@(", self.i):
                self.i += 2
                tok = ("paren", self.toks(")"))
            elif s.startswith("@{", self.i):
                self.i += 2
                tok = ("hash", self.toks("}"))
            elif s.startswith("@'", self.i) or s.startswith('@"', self.i):
                q = s[self.i + 1]
                end = s.find("\n" + q + "@", self.i + 2)
                body = s[self.i + 2:end if end >= 0 else n]
                body = body[1:] if body.startswith("\n") else body[2:] if body.startswith("\r\n") else body
                self.i = (end + 3) if end >= 0 else n
                tok = ("word", [("l", body)] if q == "'" else self._dq_parts(body))
            elif c == ";":
                self.i += 1
                tok = ("op", ";")
            elif c == "|":
                if s.startswith("||", self.i):
                    self.i += 2
                    tok = ("op", "||")
                else:
                    self.i += 1
                    tok = ("op", "|")
            elif c == "&":
                if s.startswith("&&", self.i):
                    self.i += 2
                    tok = ("op", "&&")
                else:
                    self.i += 1
                    tok = ("op", "&")
            elif c == ",":
                self.i += 1
                tok = ("op", ",")
            elif (c in "*0123456789>" and _PS_REDIR.match(s, self.i) and _PS_REDIR.match(s, self.i).group(2)
                  and (c == ">" or s[self.i + 1:self.i + 2] == ">")):
                m = _PS_REDIR.match(s, self.i)
                self.i = m.end()
                if m.group(3):
                    continue
                while self.i < n and s[self.i] in " \t":
                    self.i += 1
                target = self._one_arg()
                tok = ("redir", m.group(1), m.group(2), target)
            elif (c == "=" and last_end == self.i and out and out[-1][0] == "word"
                  and all(p[0] == "l" for p in out[-1][1]) and self.i + 1 < n and not s[self.i + 1].isspace()
                  and s[self.i + 1] not in ";|)}"):
                # name=value right after a bare word is one argument (git -c core.x=1 commit), not an assignment
                self.i += 1
                tok = ("word", [("l", "=")])
            elif c == "=" or (c in "+-*/%" and s.startswith("=", self.i + 1)):
                self.i += 1 if c == "=" else 2
                tok = ("op", "=")
            elif c == "'":
                tok = ("word", [("l", self._sq())])
            elif c == '"':
                tok = ("word", self._dq())
            elif c == "[" and _PS_TYPE.match(s, self.i):
                m = _PS_TYPE.match(s, self.i)
                self.i = m.end()
                tok = ("type", m.group(1).lower().replace("system.", "", 1) if m.group(1).lower().startswith("system.") else m.group(1).lower())
            elif c == "$":
                m = _PS_VAR.match(s, self.i)
                if m:
                    self.i = m.end()
                    nm = m.group(1) or m.group(2) or m.group(3) or m.group(4)
                    tok = ("word", [("v", nm.lower())])
                else:
                    self.i += 1
                    tok = ("word", [("l", "$")])
            elif s.startswith("::", self.i):
                m = re.match(r"::\s*([A-Za-z_]\w*)", s[self.i:])
                self.i += m.end() if m else 2
                tok = ("static", m.group(1).lower() if m else "")
            elif c == "." and last_end == self.i and self.i + 1 < n and (s[self.i + 1].isalpha() or s[self.i + 1] == "_"):
                m = re.match(r"\.([A-Za-z_]\w*)", s[self.i:])
                self.i += m.end()
                tok = ("member", m.group(1).lower())
            elif c == "-" and self.i + 1 < n and (s[self.i + 1].isalpha() or s[self.i + 1] == "-") and last_end != self.i:
                m = re.match(r"--?([A-Za-z_][\w\-]*)(:)?", s[self.i:])
                if m:
                    self.i += m.end()
                    att = None
                    sep = None
                    if m.group(2):
                        att = self._one_arg()
                        sep = ":"
                    elif self.i + 1 < n and s[self.i] == "=" and s[self.i + 1] not in " \t\r\n;|":
                        self.i += 1
                        att = self._one_arg()
                        sep = "="
                    # (kind, lowercased name for cmdlet binding, attached value, text as typed, separator).
                    # Native programs get the text as typed: PowerShell passes --fix and -C through unchanged.
                    tok = ("param", m.group(1).lower(), att, m.group(0).rstrip(":"), sep)
                else:
                    self.i += 1
                    tok = ("word", [("l", "-")])
            else:
                m = _PS_BARE.match(s, self.i)
                if m:
                    self.i = m.end()
                    tok = ("word", [("l", m.group())])
                else:
                    self.i += 1
                    tok = ("word", [("l", c)])
            if tok is None:
                continue
            if tok[0] == "word" and out and out[-1][0] == "word" and last_end == start:
                out[-1] = ("word", out[-1][1] + tok[1])
            else:
                out.append(tok)
            last_end = self.i
        return out

    def _one_arg(self):
        s, n = self.s, self.n
        if self.i >= n:
            return None
        c = s[self.i]
        if c == "'":
            return ("word", [("l", self._sq())])
        if c == '"':
            return ("word", self._dq())
        if c == "$":
            m = _PS_VAR.match(s, self.i)
            if m:
                self.i = m.end()
                nm = m.group(1) or m.group(2) or m.group(3) or m.group(4)
                parts = [("v", nm.lower())]
                m2 = _PS_BARE.match(s, self.i)
                if m2:
                    self.i = m2.end()
                    parts.append(("l", m2.group()))
                return ("word", parts)
        if c == "(":
            self.i += 1
            return ("paren", self.toks(")"))
        m = _PS_BARE.match(s, self.i)
        if m:
            self.i = m.end()
            parts = [("l", m.group())]
            while self.i < n and s[self.i] == "$":
                m3 = _PS_VAR.match(s, self.i)
                if not m3:
                    break
                self.i = m3.end()
                parts.append(("v", (m3.group(1) or m3.group(2) or m3.group(3) or m3.group(4)).lower()))
                m2 = _PS_BARE.match(s, self.i)
                if m2:
                    self.i = m2.end()
                    parts.append(("l", m2.group()))
            return ("word", parts)
        return None

    def _sq(self):
        s, n = self.s, self.n
        self.i += 1
        out = []
        while self.i < n:
            j = s.find("'", self.i)
            if j < 0:
                out.append(s[self.i:])
                self.i = n
                break
            out.append(s[self.i:j])
            if j + 1 < n and s[j + 1] == "'":
                out.append("'")
                self.i = j + 2
                continue
            self.i = j + 1
            break
        return "".join(out)

    def _dq(self):
        s, n = self.s, self.n
        self.i += 1
        start = self.i
        depth = 0
        while self.i < n:
            c = s[self.i]
            if c == "`":
                self.i += 2
                continue
            if s.startswith("$(", self.i):
                depth += 1
                self.i += 2
                continue
            if c == ")" and depth:
                depth -= 1
            if c == '"' and not depth:
                if self.i + 1 < n and s[self.i + 1] == '"':
                    self.i += 2
                    continue
                break
            self.i += 1
        body = s[start:self.i]
        self.i = min(n, self.i + 1)
        return self._dq_parts(body)

    def _dq_parts(self, body):
        parts = []
        buf = []
        i, n = 0, len(body)
        esc = {"n": "\n", "t": "\t", "r": "\r", "0": "", "a": "\a", "b": "\b", "e": "\x1b", "`": "`", '"': '"',
               "$": "$", "'": "'"}
        while i < n:
            c = body[i]
            if c == "`" and i + 1 < n:
                buf.append(esc.get(body[i + 1], body[i + 1]))
                i += 2
                continue
            if c == '"' and i + 1 < n and body[i + 1] == '"':
                buf.append('"')
                i += 2
                continue
            if c == "$":
                if body.startswith("$(", i):
                    if buf:
                        parts.append(("l", "".join(buf)))
                        buf = []
                    sub = PSLexer(body, self.g)
                    sub.i = i + 2
                    inner = sub.toks(")")
                    parts.append(("sub", inner))
                    i = sub.i
                    continue
                m = _PS_VAR.match(body, i)
                if m:
                    if buf:
                        parts.append(("l", "".join(buf)))
                        buf = []
                    nm = m.group(1) or m.group(2) or m.group(3) or m.group(4)
                    parts.append(("v", nm.lower()))
                    i = m.end()
                    continue
            buf.append(c)
            i += 1
        if buf:
            parts.append(("l", "".join(buf)))
        return parts


_PS_ALIAS = {
    "sc": "set-content", "ac": "add-content", "clc": "clear-content", "ni": "new-item", "md": "mkdir",
    "ri": "remove-item", "rm": "remove-item", "rmdir": "remove-item", "del": "remove-item", "erase": "remove-item",
    "rd": "remove-item", "mi": "move-item", "mv": "move-item", "move": "move-item", "cpi": "copy-item",
    "cp": "copy-item", "copy": "copy-item", "rni": "rename-item", "ren": "rename-item", "tee": "tee-object",
    "epcsv": "export-csv", "iwr": "invoke-webrequest", "curl": "invoke-webrequest", "wget": "invoke-webrequest",
    "irm": "invoke-restmethod", "iex": "invoke-expression", "sl": "set-location", "cd": "set-location",
    "chdir": "set-location", "pushd": "push-location", "popd": "pop-location", "si": "set-item",
    "sp": "set-itemproperty", "cli": "clear-item", "saps": "start-process", "start": "start-process",
    "echo": "write-output", "write": "write-output", "cat": "get-content", "gc": "get-content",
    "type": "get-content", "icm": "invoke-command", "sajb": "start-job", "%": "foreach-object",
    "foreach": "foreach-object", "?": "where-object", "where": "where-object", "gi": "get-item",
    "gci": "get-childitem", "ls": "get-childitem", "dir": "get-childitem", "nv": "new-variable",
    "set": "set-variable", "sv": "set-variable",
}
_PS_COMMON_SW = {"force", "recurse", "append", "nonewline", "passthru", "noclobber", "whatif", "confirm",
                 "asbytestream", "raw", "wait", "usebasicparsing", "container", "notypeinformation", "verbose",
                 "debug", "update", "parent", "leaf", "resolve", "isabsolute", "nonewwindow", "useculture",
                 "includetypeinformation", "list", "skipheadervalidation", "skipcertificatecheck", "allowclobber"}
_PS_SPECS = {
    "set-content": (("path", "literalpath", "pspath", "lp"), ("path", "value")),
    "add-content": (("path", "literalpath", "pspath", "lp"), ("path", "value")),
    "clear-content": (("path", "literalpath", "pspath", "lp"), ("path",)),
    "out-file": (("filepath", "literalpath", "path", "lp"), ("filepath", "encoding")),
    "tee-object": (("filepath", "literalpath", "path"), ("filepath",)),
    "export-csv": (("path", "literalpath", "lp"), ("path", "delimiter")),
    "export-clixml": (("path", "literalpath", "lp"), ("path",)),
    "remove-item": (("path", "literalpath", "pspath", "lp"), ("path",)),
    "move-item": (("path", "literalpath", "destination", "lp"), ("path", "destination")),
    "copy-item": (("destination",), ("path", "destination")),
    "rename-item": (("path", "literalpath", "lp"), ("path", "newname")),
    "expand-archive": (("destinationpath",), ("path", "destinationpath")),
    "compress-archive": (("destinationpath",), ("path", "destinationpath")),
    "set-item": (("path", "literalpath"), ("path", "value")),
    "clear-item": (("path", "literalpath"), ("path",)),
    "set-itemproperty": (("path", "literalpath"), ("path", "name", "value")),
    "new-itemproperty": (("path", "literalpath"), ("path", "name", "value")),
    "remove-itemproperty": (("path", "literalpath"), ("path", "name")),
    "rename-itemproperty": (("path", "literalpath"), ("path", "name", "newname")),
    "clear-itemproperty": (("path", "literalpath"), ("path", "name")),
    "set-acl": (("path", "literalpath"), ("path", "aclobject")),
    "start-transcript": (("path", "literalpath", "outputdirectory"), ("path",)),
    "invoke-webrequest": (("outfile",), ("uri",)),
    "invoke-restmethod": (("outfile",), ("uri",)),
    "start-bitstransfer": (("destination",), ("source", "destination")),
    "new-item": (("path", "literalpath"), ("path",)),
    "mkdir": (("path", "literalpath"), ("path",)),
}
_PS_DEFAULT_CWD = {"move-item": "destination", "copy-item": "destination", "expand-archive": "destinationpath",
                   "start-bitstransfer": "destination"}
_PS_ALWAYS = {"install-module", "install-package", "install-script", "update-module", "uninstall-module",
              "install-packageprovider", "save-module", "save-script", "update-help", "save-help",
              "uninstall-package", "register-scheduledtask", "new-service", "set-executionpolicy"}
# PowerShell verbs (Get-Verb plus the Where/Sort/ForEach/Tee object cmdlets). A Verb-Noun name with one of
# these verbs is a cmdlet without a write rule; any other hyphenated name (pre-commit, clang-format, ts-node)
# is a native program and goes to the native-command rules.
_PS_VERBS = {
    "add", "approve", "assert", "backup", "block", "build", "checkpoint", "clear", "close", "compare", "complete",
    "compress", "confirm", "connect", "convert", "convertfrom", "convertto", "copy", "debug", "deny", "deploy",
    "disable", "disconnect", "dismount", "edit", "enable", "enter", "exit", "expand", "export", "find", "foreach",
    "format", "get", "grant", "group", "hide", "import", "initialize", "install", "invoke", "join", "limit", "lock",
    "measure", "merge", "mount", "move", "new", "open", "optimize", "out", "ping", "pop", "protect", "publish",
    "push", "read", "receive", "redo", "register", "remove", "rename", "repair", "request", "reset", "resize",
    "resolve", "restart", "restore", "resume", "revoke", "save", "search", "select", "send", "set", "show", "skip",
    "sort", "split", "start", "step", "stop", "submit", "suspend", "switch", "sync", "tee", "test", "trace",
    "unblock", "undo", "uninstall", "unlock", "unprotect", "unpublish", "unregister", "update", "use", "wait",
    "watch", "where", "write"}
_PS_FILE_METHODS = {"writealltext", "writealllines", "writeallbytes", "appendalltext", "appendalllines", "appendtext",
                    "create", "createtext", "delete", "openwrite", "setattributes", "setcreationtime",
                    "setlastwritetime", "setlastaccesstime", "encrypt", "decrypt", "writealltextasync",
                    "writealllinesasync", "writeallbytesasync", "appendalltextasync", "appendalllinesasync",
                    "createsymboliclink", "setunixfilemode"}


def analyze_ps(text, ctx):
    if _too_big(text, ctx):
        return
    if not text or not text.strip():
        return
    toks = PSLexer(text, ctx.g).toks()
    ps_run(toks, ctx)


def ps_run(toks, ctx):
    stmt = []
    prev = None
    for t in toks + [("op", ";")]:
        if t[0] == "op" and t[1] in (";", "\n", "&&", "||", "|"):
            out = ps_stmt(stmt, ctx, prev) if stmt else None
            prev = out if t[1] == "|" else None
            stmt = []
        else:
            stmt.append(t)


def _ps_nested(toks, ctx):
    for t in toks:
        if t[0] in ("block", "paren"):
            ps_run(t[1], ctx.child(depth=ctx.depth))
        elif t[0] == "word":
            for p in t[1]:
                if p[0] == "sub":
                    ps_run(p[1], ctx.child(depth=ctx.depth))
        elif t[0] == "redir" and t[3] is not None and t[3][0] == "paren":
            ps_run(t[3][1], ctx.child(depth=ctx.depth))
        elif t[0] == "param" and t[2] is not None and t[2][0] in ("paren", "block"):
            ps_run(t[2][1], ctx.child(depth=ctx.depth))
        elif t[0] in ("expr", "hash"):
            _ps_nested(t[1], ctx)


def ps_stmt(toks, ctx, stdin=None):
    """Run one PowerShell statement; return its output text when it is known (for the next pipeline stage)."""
    ctx.g.tick()
    redirs = [t for t in toks if t[0] == "redir"]
    toks = [t for t in toks if t[0] != "redir"]
    for _, fd, op, tgt in redirs:
        v = ps_value([tgt], ctx) if tgt is not None else None
        if v is None:
            ctx.unresolved("powershell redirect " + (fd or "") + op, "computed target")
        else:
            ctx.write("powershell redirect " + (fd or "") + op, v)
    if not toks:
        return None
    _ps_nested(toks, ctx)
    if len(toks) >= 2 and toks[1] == ("op", "=") and toks[0][0] == "word" and len(toks[0][1]) == 1 \
            and toks[0][1][0][0] == "v":
        name = toks[0][1][0][1]
        rhs = toks[2:]
        arr = _ps_array(rhs, ctx)
        v = ps_value(rhs, ctx, cmd=True) if arr is None else None
        if name.startswith("env:"):
            ctx.env[name[4:].upper()] = [v if v is not None else UNK]
        elif arr is not None:
            ctx.psvars[name] = ARR
            ctx.psvars["@" + name] = arr
        else:
            ctx.psvars[name] = v if v is not None else UNK
            ctx.psvars.pop("@" + name, None)
        if rhs:
            ps_stmt(rhs, ctx)
        return None
    _ps_dotnet(toks, ctx)
    head = toks[0]
    args = toks[1:]
    name = None
    if head == ("word", [("l", ".")]) and args:
        head = ("op", ".")   # dot-sourcing a quoted command name: . 'Out-File' ...
    if head == ("op", "&") or head == ("op", "."):
        if args:
            a0 = args[0]
            inner = [x for x in a0[1] if x[0] != "param"] if a0[0] == "paren" else []
            if len(inner) == 2 and inner[0][0] == "word" and ps_value([inner[0]], ctx) is not None \
                    and ps_value([inner[0]], ctx).lower() in ("get-command", "gcm"):
                name = ps_value([inner[1]], ctx)   # & (Get-Command Set-Content) ...
            else:
                name = ps_value([a0], ctx)
            if a0[0] == "block":
                return None
            args = args[1:]
    elif head[0] == "word" and all(p[0] == "l" for p in head[1]):
        txt = "".join(p[1] for p in head[1])
        if not re.match(r"^[\d.]+$", txt) and not txt.startswith(("'", '"')):
            name = txt
    if not name or UNK in name:
        return None
    return ps_command(name, args, ctx, stdin)


def _ps_array(rhs, ctx):
    """Element values of an array expression (@('a','b'), 'a','b'), or None when rhs is not one."""
    toks = [t for t in rhs if t != ("op", "\n")]
    if len(toks) == 1 and toks[0][0] == "paren":
        inner = toks[0][1]
        if not any(t == ("op", ",") for t in inner):
            return None
        parts = _ps_split_commas(inner)
    elif any(t == ("op", ",") for t in toks):
        parts = _ps_split_commas(toks)
    else:
        return None
    vals = []
    for part in parts:
        v = ps_value(part, ctx)
        vals.append(v if v is not None else UNK)
    return vals


def _ps_args_strings(args, ctx):
    out = []
    for t in args:
        if t[0] == "word" and len(t[1]) == 1 and t[1][0][0] == "l" and re.fullmatch(r"@[A-Za-z_]\w*", t[1][0][1]):
            arr = ctx.psvars.get("@" + t[1][0][1][1:].lower())
            out.extend(arr if arr is not None else [ARR])  # splat: elements as separate arguments
            continue
        if t[0] == "word" and len(t[1]) == 1 and t[1][0][0] == "v" and "@" + t[1][0][1] in ctx.psvars:
            out.extend(ctx.psvars["@" + t[1][0][1]])  # an array variable passes its elements
            continue
        if t[0] == "paren" and any(x == ("op", ",") for x in t[1]):
            arr = _ps_array([t], ctx)
            out.extend(arr if arr is not None else [ARR])
            continue
        if t[0] == "param":
            out.append(t[3])
            if t[2] is not None:
                out[-1] += t[4] + (ps_value([t[2]], ctx) or UNK)
        elif t[0] == "op" and t[1] == ",":
            continue
        else:
            v = ps_value([t], ctx)
            out.append(v if v is not None else UNK)
    return out


def _ps_bind(args, spec_names):
    named = {}
    pos = []
    i = 0
    known = set(spec_names)

    def collect(j):
        vals = [args[j]]
        j += 1
        while j + 1 < len(args) and args[j] == ("op", ","):
            vals.append(args[j + 1])
            j += 2
        return vals, j
    while i < len(args):
        t = args[i]
        if t[0] == "param":
            pn = t[1]
            hits = [k for k in known if k.startswith(pn)]
            canon = pn if pn in known else (hits[0] if len(hits) == 1 else pn)
            if canon in _PS_COMMON_SW or any(s.startswith(pn) for s in ("whatif",)) and pn in ("whatif", "wh", "wha", "what", "whati"):
                named[canon] = True
                i += 1
                continue
            if t[2] is not None:
                named[canon] = [t[2]]
                i += 1
                continue
            if i + 1 < len(args) and args[i + 1][0] not in ("param",) and args[i + 1] != ("op", ","):
                vals, i = collect(i + 1)
                named[canon] = vals
                continue
            named[canon] = True
            i += 1
            continue
        if t == ("op", ","):
            i += 1
            continue
        vals, i = collect(i)
        pos.append(vals)
    return named, pos


def _ps_tempdir(ctx):
    """[IO.Path]::GetTempPath() for this command: TMP, else TEMP (the command's $env: changes, then the
    inherited environment), else the temp folder."""
    v = _env_first(ctx, ["TMP", "TEMP"])
    if v is None:
        return ctx.g.temp_os
    return v[0] if len(v) == 1 else UNK


# Cmdlets with an approved write verb but no rule above, and the parameters (and positions) that name files
# they write. Any other cmdlet with a write verb has its path-like named parameters checked.
_PS_EXTRA = {
    "add-type": (("outputassembly",), ()), "new-modulemanifest": (("path",), (0,)),
    "export-alias": (("path", "literalpath"), (0,)), "export-formatdata": (("path", "literalpath"), ()),
    "new-filecatalog": (("catalogfilepath",), ()),
    "copy-itemproperty": (("destination",), (1,)), "move-itemproperty": (("destination", "path"), (0, 1)),
    "set-authenticodesignature": (("filepath", "literalpath"), (0,)), "export-certificate": (("filepath",), ()),
    "export-pfxcertificate": (("filepath",), ()), "export-console": (("path",), (0,)),
    "export-pssession": (("outputmodule",), (1,)), "new-scriptfileinfo": (("path",), (0,)),
    "update-scriptfileinfo": (("path",), (0,)), "update-modulemanifest": (("path",), (0,)),
    "update-formatdata": ((), ()), "update-typedata": ((), ()),
}
_PS_WRITE_VERBS = {"new", "set", "add", "remove", "clear", "copy", "move", "rename", "export", "save", "install",
                   "uninstall", "update", "publish", "register", "unregister", "compress", "expand", "initialize",
                   "mount", "dismount", "protect", "unprotect", "sync", "backup", "restore", "reset", "merge", "edit",
                   "unblock", "block", "out", "enable", "disable", "grant", "revoke", "lock", "unlock", "repair",
                   "optimize", "resize", "submit", "send", "request", "complete", "checkpoint", "deploy", "build",
                   "approve", "deny", "undo", "redo"}
_PS_PATHLIKE = re.compile(r"^(?:.*path|.*file|destination.*|output.*|outfile|outpath|out|target|logfile|dest)$")
_PS_READ_PARAMS = {"includepath", "excludepath", "modulepath", "scriptpath", "sourcepath", "inputpath", "file",
                   "filter", "outputtype", "outputformat", "outputencoding", "inputfile", "templatepath",
                   "typedefinitionpath", "referencedassemblies", "csharpversion", "outbuffer", "outvariable",
                   "outputvariable", "pipelinevariable", "prependpath", "appendpath", "erroraction", "errorvariable", "warningaction",
                   "warningvariable", "informationaction", "informationvariable"}


def _ps_cmdlet_writes(canon, args, ctx):
    """Write checks for cmdlets that have no rule of their own: the table above, else the path-like named
    parameters of a cmdlet whose verb can write."""
    label = "powershell " + canon
    spec = _PS_EXTRA.get(canon)
    names = set(spec[0]) if spec else set()
    named, pos = _ps_bind(args, tuple(names) or ("path",))
    if named.get("whatif") is True:
        return
    targets = []
    for k, v in named.items():
        if v is True:
            continue
        if (spec and k in names) or (not spec and k not in _PS_READ_PARAMS and _PS_PATHLIKE.match(k)):
            targets.extend(v)
    for k in (spec[1] if spec else ()):
        if k < len(pos):
            targets.extend(pos[k])
    for t in targets:
        v = ps_value([t], ctx)
        if v is None:
            ctx.unresolved(label, "computed path")
        else:
            ctx.write(label, v)


def ps_command(name, args, ctx, stdin=None):
    args = _ps_merge_members(args)
    low = name.replace("\\", "/").rsplit("/", 1)[-1].lower()
    nctx = ctx.child(depth=ctx.depth, native=False) if ctx.native else ctx
    if low.endswith(".exe"):
        ext_name = low[:-4]
        return dispatch([name] + _ps_args_strings(args, ctx), nctx, stdin)
    canon = _PS_ALIAS.get(low, low)
    if canon == "get-content":
        named, pos = _ps_bind(args, ("path", "literalpath", "totalcount", "tail", "encoding", "delimiter",
                                     "readcount", "stream", "raw"))
        tgt = named.get("path") or named.get("literalpath") or (pos[0] if pos else None)
        if tgt and tgt is not True and len(tgt) == 1:
            v = ps_value(tgt[:1], ctx)
            if v is not None:
                st, p = ctx.resolve(_native_path(v, ctx.cwd))
                if st == "path":
                    return ctx.g.created.get(p) if p in ctx.g.created else _script_content(ctx.g, p)
        return None
    if canon == "write-output":
        vals = _ps_args_strings([a for a in args if a[0] != "param"], ctx)
        return "\n".join(vals) + "\n" if vals and not any(UNK in v for v in vals) else None
    if canon == "new-temporaryfile":
        ctx.write("powershell New-TemporaryFile", _join(_ps_tempdir(ctx), NAME))
        return None
    if canon == "clear-recyclebin":
        ctx.block("powershell Clear-RecycleBin", "permanently deletes the Recycle Bin contents")
        return None
    if canon in ("invoke-webrequest",) and low in ("curl", "wget"):
        dispatch([low] + _ps_args_strings(args, ctx), nctx)
    if canon in _PS_ALWAYS:
        ctx.block("powershell " + canon, "changes installed modules or system configuration")
        return
    if canon in ("set-location", "push-location"):
        named, pos = _ps_bind(args, ("path", "literalpath", "stackname"))
        tgt = (named.get("path") or named.get("literalpath") or (pos[0] if pos else None))
        if canon == "push-location":
            ctx.dirs.append(ctx.cwd)
        if tgt and tgt is not True:
            v = ps_value(tgt[:1], ctx)
            if v is None:
                ctx.cwd = None
            else:
                _set_cwd(ctx, _native_path(v, ctx.cwd) if ctx.native else v)
        return
    if canon == "pop-location":
        ctx.cwd = ctx.dirs.pop() if ctx.dirs else None
        return
    if canon == "invoke-expression":
        named, pos = _ps_bind(args, ("command",))
        src = named.get("command") or (pos[0] if pos else None)
        if src and src is not True:
            v = ps_value(src[:1], ctx)
            if v is not None and ctx.deeper():
                analyze_ps(v, ctx.child())
        return
    if canon == "start-process":
        named, pos = _ps_bind(args, ("filepath", "argumentlist", "workingdirectory", "redirectstandardoutput",
                                     "redirectstandarderror", "redirectstandardinput", "verb"))
        for k in ("redirectstandardoutput", "redirectstandarderror"):
            if named.get(k) and named[k] is not True:
                v = ps_value(named[k][:1], ctx)
                ctx.write("Start-Process -" + k, v) if v is not None else ctx.unresolved("Start-Process", k)
        fp = named.get("filepath") or (pos[0] if pos else None)
        al = named.get("argumentlist") or (pos[1] if len(pos) > 1 else None)
        if fp and fp is not True:
            exe = ps_value(fp[:1], ctx)
            argv = [exe or UNK]
            if al and al is not True:
                vals = [ps_value([x], ctx) or UNK for x in al]
                if len(vals) == 1:
                    argv += _split_cmdline(vals[0])
                else:
                    argv += vals
            cctx = ctx.child(depth=ctx.depth, native=False)
            wd = named.get("workingdirectory")
            if wd and wd is not True:
                v = ps_value(wd[:1], ctx)
                if v is not None:
                    _set_cwd(cctx, v)
            dispatch(argv, cctx)
        return
    if canon == "new-object":
        named, pos = _ps_bind(args, ("typename", "argumentlist", "comobject", "property"))
        tn = named.get("typename") or (pos[0] if pos else None)
        if tn and tn is not True:
            t = (ps_value(tn[:1], ctx) or "").lower().replace("system.", "")
            if t in ("io.streamwriter", "io.filestream", "io.binarywriter"):
                al = named.get("argumentlist") or (pos[1] if len(pos) > 1 else None)
                first = None
                if al and al is not True:
                    x = al[0]
                    if x[0] == "paren":
                        parts = _ps_split_commas(x[1])
                        first = ps_value(parts[0], ctx) if parts else None
                    else:
                        first = ps_value([x], ctx)
                if first is None:
                    ctx.unresolved("New-Object " + t, "computed path")
                else:
                    ctx.write("New-Object " + t, first)
        return
    spec = _PS_SPECS.get(canon)
    if spec is not None:
        writes, posnames = spec
        allnames = set(writes) | set(posnames) | {"itemtype", "name", "value", "target", "force", "recurse"}
        named, pos = _ps_bind(args, tuple(allnames))
        if named.get("whatif") is True:
            return
        for i, vals in enumerate(pos):
            if i < len(posnames):
                pn = posnames[i]
                if pn not in named:
                    named[pn] = vals
                elif canon == "remove-item" and pn == "path":
                    named[pn] = list(named[pn]) + list(vals)
            elif canon == "remove-item":
                named["path"] = list(named.get("path", [])) + list(vals)
        targets = []
        for w in writes:
            v = named.get(w)
            if v and v is not True:
                targets.extend(v)
        label = "powershell " + canon
        if canon in ("new-item", "mkdir"):
            nm = named.get("name")
            nmv = ps_value(nm[:1], ctx) if nm and nm is not True else None
            base = [ps_value([t], ctx) for t in targets] or ["."]
            for b in base:
                if b is None:
                    ctx.unresolved(label, "computed path")
                else:
                    ctx.write(label, _join(b, nmv) if nmv else b)
            return
        if not targets and canon in _PS_DEFAULT_CWD:
            ctx.write(label + " (into current directory)", ".")
            return
        if not targets and canon == "start-transcript":
            ctx.block(label, "writes a transcript into the Documents folder")
            return
        for t in targets:
            if t[0] == "paren":
                parts = _ps_split_commas(t[1])
                vs = [ps_value(p, ctx) for p in parts] or [None]
            else:
                vs = [ps_value([t], ctx)]
            for v in vs:
                if v is None:
                    ctx.unresolved(label, "computed path")
                else:
                    ctx.write(label, v)
        return
    if re.match(r"^[a-z]+-[a-z0-9]+$", canon) and canon.split("-", 1)[0] in _PS_VERBS:
        if canon in _PS_EXTRA or canon.split("-", 1)[0] in _PS_WRITE_VERBS:
            _ps_cmdlet_writes(canon, args, ctx)
        return None
    return dispatch([name] + _ps_args_strings(args, ctx), nctx, stdin)


def _split_cmdline(s):
    out, cur, inq = [], [], False
    for ch in s:
        if ch == '"':
            inq = not inq
            continue
        if ch.isspace() and not inq:
            if cur:
                out.append("".join(cur))
                cur = []
            continue
        cur.append(ch)
    if cur:
        out.append("".join(cur))
    return out


def _ps_split_commas(toks):
    parts, cur = [], []
    for t in toks:
        if t == ("op", ","):
            parts.append(cur)
            cur = []
        else:
            cur.append(t)
    if cur:
        parts.append(cur)
    return parts


def _ps_dotnet(toks, ctx):
    n = len(toks)
    for i, t in enumerate(toks):
        if t[0] == "type" and i + 2 < n and toks[i + 1][0] == "static" and toks[i + 2][0] == "paren":
            typ, meth = t[1], toks[i + 1][1]
            argt = _ps_split_commas(toks[i + 2][1])
            vals = [ps_value(a, ctx) for a in argt]
            label = "[%s]::%s" % (typ, meth)

            def w(k):
                if k < len(vals):
                    if vals[k] is None:
                        ctx.unresolved(label, "computed path")
                    else:
                        ctx.write(label, vals[k])
            if typ in ("io.file",):
                if meth in _PS_FILE_METHODS:
                    w(0)
                elif meth == "move":
                    w(0)
                    w(1)
                elif meth == "copy":
                    w(1)
                elif meth == "replace":
                    w(0)
                    w(1)
                    w(2)
                elif meth == "open":
                    mode = " ".join(v or "" for v in vals[1:]).lower() + " " + " ".join(
                        "".join(str(x) for x in a) for a in argt[1:]).lower()
                    if re.search(r"create|append|truncate|write", mode):
                        w(0)
            elif typ in ("io.directory",):
                if meth in ("createdirectory", "delete", "createsymboliclink"):
                    w(0)
                elif meth == "move":
                    w(0)
                    w(1)
                elif meth == "setcurrentdirectory" and vals:
                    if vals[0] is None:
                        ctx.cwd = None
                    else:
                        _set_cwd(ctx, vals[0])
            elif typ in ("io.streamwriter", "io.filestream", "io.binarywriter") and meth == "new":
                w(0)
            elif typ == "io.path" and meth == "gettempfilename":
                ctx.write(label, _join(_ps_tempdir(ctx), NAME))
            elif typ in ("io.compression.zipfile", "system.io.compression.zipfile") and \
                    meth in ("extracttodirectory", "createfromdirectory"):
                w(1)
            elif typ in ("io.compression.zipfileextensions", "system.io.compression.zipfileextensions") and \
                    meth in ("extracttofile", "extracttodirectory"):
                w(1)
            elif typ in ("scriptblock", "system.management.automation.scriptblock") and meth == "create":
                if vals and vals[0] is not None and UNK not in vals[0]:
                    if ctx.deeper():
                        analyze_ps(vals[0], ctx.child())
                else:
                    ctx.unresolved(label, "script text computed at runtime")
            elif typ == "environment" and meth == "setenvironmentvariable" and len(vals) >= 2:
                scope = (vals[2] or UNK).lower() if len(vals) > 2 else "process"
                if scope not in ("process", "0"):
                    ctx.block(label, "changes the persistent User or Machine environment")
                elif vals[0] and UNK not in vals[0]:
                    ctx.env[vals[0].upper()] = [vals[1] if vals[1] is not None else UNK]
                else:
                    for nm in ("TEMP", "TMP", "TMPDIR"):
                        ctx.env[nm] = [UNK]
        elif t[0] == "member" and i + 1 < n and toks[i + 1][0] == "paren":
            m = t[1]
            argt = _ps_split_commas(toks[i + 1][1])
            if m in ("save", "saveas") and argt:
                v = ps_value(argt[0], ctx)
                if v is not None and not v.startswith(UNK):
                    ctx.write("." + m + "()", v)
            elif m in ("downloadfile", "downloadfileasync", "downloadfiletaskasync", "extracttofile") and argt:
                k = 0 if m == "extracttofile" else 1
                v = ps_value(argt[k], ctx) if k < len(argt) else None
                ctx.write("." + m + "()", v) if v is not None else ctx.unresolved("." + m + "()", "computed path")
            elif m in ("delete", "moveto") and i > 0:
                recv = toks[i - 1]
                rv = None
                if recv[0] == "paren":
                    inner = recv[1]
                    if inner and inner[0][0] == "word":
                        cmd = "".join(p[1] for p in inner[0][1] if p[0] == "l").lower()
                        if cmd in ("get-item", "gi", "get-childitem", "gci"):
                            rest = [x for x in inner[1:] if x[0] != "param"]
                            rv = ps_value(rest[:1], ctx) if rest else None
                elif recv[0] == "word":
                    rv = ps_value([recv], ctx)
                    if rv is not None and rv.startswith(UNK):
                        rv = None
                if rv is None:
                    ctx.unresolved("." + m + "()", "receiver path unknown")
                else:
                    ctx.write("." + m + "()", rv)
                if m == "moveto" and argt:
                    v = ps_value(argt[0], ctx)
                    ctx.write(".moveto()", v) if v is not None else ctx.unresolved(".moveto()", "computed path")


def _ps_var(name, ctx):
    g = ctx.g
    if name.startswith("env:"):
        e = name[4:].upper()
        sv = _shell_env(ctx, e)
        if sv is not None:
            return sv[0] if len(sv) == 1 else UNK
        if e in ("TEMP", "TMP", "TMPDIR"):
            return g.temp_os
        if e in ("USERPROFILE", "HOME"):
            return g.home_os
        v = os.environ.get(e)
        return v if v is not None else UNK
    if name in ctx.psvars:
        return ctx.psvars[name]
    if name == "null":
        return "$null"
    if name == "home":
        return g.home_os
    if name == "pwd":
        return ctx.cwd or UNK
    if name == "psscriptroot":
        return _dirname(ctx.script) if ctx.script else UNK
    if name == "pscommandpath":
        return ctx.script or UNK
    if name in ("true", "false"):
        return None
    return UNK


def _ps_word(parts, ctx):
    out = []
    for p in parts:
        if p[0] == "l":
            out.append(p[1])
        elif p[0] == "v":
            v = _ps_var(p[1], ctx)
            out.append(v if v is not None else UNK)
        elif p[0] == "sub":
            v = ps_value(p[1], ctx)
            out.append(v if v is not None else UNK)
    return "".join(out)


def _ps_merge_members(toks):
    """Attach member accesses ($_.FullName) to the token before them, so each counts as one argument."""
    out = []
    for t in toks:
        if t[0] == "member" and out and out[-1][0] in ("word", "paren", "expr"):
            prev = out[-1]
            out[-1] = ("expr", (prev[1] if prev[0] == "expr" else [prev]) + [t])
        else:
            out.append(t)
    return out


def ps_value(toks, ctx, cmd=False):
    """Value of a PowerShell expression when it is a simple path expression, else None.

    cmd=True marks command context (an assignment's right side, the inside of parentheses), where a bare
    word such as New-TemporaryFile runs a command instead of being a string."""
    toks = [t for t in toks if t != ("op", "\n")]
    if not toks:
        return None
    if len(toks) == 1:
        t = toks[0]
        if t is None:
            return None
        if t[0] == "word":
            if cmd and all(p[0] == "l" for p in t[1]):
                low = "".join(p[1] for p in t[1]).lower()
                if low == "new-temporaryfile":
                    return _join(_ps_tempdir(ctx), NAME)
                if low in ("get-location", "pwd", "gl"):
                    return ctx.cwd or UNK
            return _ps_word(t[1], ctx)
        if t[0] in ("paren",):
            return ps_value(t[1], ctx, cmd=True)
        if t[0] == "expr":
            return ps_value(t[1], ctx)
        return None
    if len(toks) >= 2 and toks[-1][0] == "member" and toks[-1][1] in ("path", "fullname", "providerpath"):
        return ps_value(toks[:-1], ctx)
    t0 = toks[0]
    if t0[0] == "type" and len(toks) >= 2 and toks[1][0] == "static":
        typ, meth = t0[1], toks[1][1]
        argt = _ps_split_commas(toks[2][1]) if len(toks) > 2 and toks[2][0] == "paren" else []
        vals = [ps_value(a, ctx) for a in argt]
        if typ == "io.path":
            if meth == "gettemppath":
                return _ps_tempdir(ctx).rstrip("\\/") + "\\"
            if meth == "gettempfilename":
                return _join(_ps_tempdir(ctx), NAME)
            if meth == "combine":
                out = ""
                for v in vals:
                    out = _join(out, v if v is not None else UNK)
                return out or None
            if meth in ("getdirectoryname",) and vals and vals[0] is not None:
                return _dirname(vals[0])
            if meth in ("getfullpath",) and vals:
                return vals[0]
            if meth in ("getfilename", "getrandomfilename", "getfilenamewithoutextension"):
                return NAME
        if typ == "environment" and meth == "getenvironmentvariable" and vals and vals[0]:
            return _ps_var("env:" + vals[0], ctx)
        return None
    if t0[0] == "word" and all(p[0] == "l" for p in t0[1]):
        cmd = "".join(p[1] for p in t0[1]).lower()
        rest = _ps_merge_members(toks[1:])
        if cmd in ("new-item", "ni", "mkdir", "md"):
            # A captured New-Item result is the item it created: $d = New-Item -ItemType Directory -Path X
            named, pos = _ps_bind(rest, ("path", "literalpath", "name", "itemtype", "value", "force"))
            a = named.get("path") or named.get("literalpath") or (pos[0] if pos else None)
            if a is True:
                return None
            av = ps_value(a[:1], ctx) if a else (ctx.cwd or UNK)
            nm = named.get("name")
            nmv = ps_value(nm[:1], ctx) if nm and nm is not True else None
            if av is None:
                return None
            return _join(av, nmv if nmv is not None else UNK) if nm else av
        named, pos = _ps_bind(rest, ("path", "childpath", "additionalchildpath", "parent", "leaf", "literalpath"))
        if cmd == "join-path":
            a = named.get("path") or (pos[0] if pos else None)
            b = named.get("childpath") or (pos[1] if len(pos) > 1 else None)
            av = ps_value(a[:1], ctx) if a and a is not True else None
            bv = ps_value(b[:1], ctx) if b and b is not True else None
            if av is None:
                return None
            out = _join(av, bv if bv is not None else UNK) if b else av
            for extra in pos[2:]:
                out = _join(out, ps_value(extra[:1], ctx) or UNK)
            return out
        if cmd == "split-path":
            a = named.get("path") or named.get("literalpath") or (pos[0] if pos else None)
            av = ps_value(a[:1], ctx) if a and a is not True else None
            if av is None:
                return None
            return NAME if named.get("leaf") else _dirname(av)
        if cmd in ("resolve-path", "convert-path", "get-item", "gi"):
            a = named.get("path") or named.get("literalpath") or (pos[0] if pos else None)
            return ps_value(a[:1], ctx) if a and a is not True else None
        if cmd in ("get-location", "pwd", "gl"):
            return ctx.cwd or UNK
        if cmd == "new-temporaryfile":
            return _join(_ps_tempdir(ctx), NAME)
        return None
    if any(t == ("word", [("l", "+")]) for t in toks):
        out = []
        cur = []
        for t in toks + [("word", [("l", "+")])]:
            if t == ("word", [("l", "+")]):
                v = ps_value(cur, ctx)
                out.append(v if v is not None else UNK)
                cur = []
            else:
                cur.append(t)
        return "".join(out)
    return None


# --------------------------------------------------------------------------------------------
# Python (ast)
# --------------------------------------------------------------------------------------------

_PY_HINT = re.compile(r"open\([^)]*['\"][wax+]|\.write_text\(|\.write_bytes\(|os\.(remove|unlink|rename|replace|"
                      r"makedirs|mkdir|rmdir)\(|shutil\.(copy|move|rmtree)|\.unlink\(|\.touch\(|subprocess|os\.system")
_PY_PATH_ANY = {"write_text", "write_bytes", "unlink", "touch", "mkdir", "rmdir", "symlink_to", "hardlink_to",
                "link_to", "chmod", "lchmod"}
_PY_SAVE = {"to_csv", "to_excel", "to_json", "to_parquet", "to_pickle", "to_feather", "to_html", "to_latex",
            "to_markdown", "to_stata", "to_hdf", "savefig", "save", "savez", "savez_compressed", "savetxt",
            "to_file", "write_html", "write_image", "tofile"}
_PY_ENV_TEMP = {"TEMP", "TMP", "TMPDIR"}
# File-writing functions. Used as a value (o = open, partial(open, ...), map(os.remove, ...)) instead of being
# called, they write to a target the guard does not follow.
_PY_WFUNCS = {"open", "io.open", "builtins.open", "codecs.open", "os.open", "os.remove", "os.unlink", "os.rmdir",
              "os.removedirs", "os.mkdir", "os.makedirs", "os.rename", "os.renames", "os.replace", "os.truncate",
              "os.symlink", "os.link", "os.chmod", "os.utime", "shutil.rmtree", "shutil.move", "shutil.copy",
              "shutil.copy2", "shutil.copyfile", "shutil.copytree", "shutil.make_archive", "shutil.unpack_archive",
              "pathlib.Path.write_text", "pathlib.Path.write_bytes", "Path.write_text", "Path.write_bytes",
              "pathlib.Path.unlink", "Path.unlink", "pathlib.Path.touch", "Path.touch", "pathlib.Path.mkdir",
              "Path.mkdir", "urllib.request.urlretrieve"}
_PY_WATTRS = {"write_text", "write_bytes", "unlink", "touch", "mkdir", "rmdir", "symlink_to", "hardlink_to",
              "rmtree", "makedirs", "urlretrieve"}


def _parse_python(g, src, *where):
    """ast.parse, once per command for the same code in the same place. The place is part of the key because one
    analysis tells functions apart by identity, so two modules with equal code need trees of their own."""
    import ast
    key = where + (src,)
    if key not in g.trees:
        g.trees[key] = ast.parse(src)
    return g.trees[key]


class _InputUnk(str):
    """UNK for a Python value that is the program's standard input or a part of it. It reads as unknown
    everywhere, except that exec() and child processes run the text of the input."""


_IN = ("s", _InputUnk(UNK), False)


def _isin(v):
    return _isstr(v) and isinstance(v[1], _InputUnk)


def _reads_input(code, ctx):
    if ctx.stdin is not None and re.search(r"\bstdin\b|\binput\s*\(|\b(?:open|readFileSync)\s*\(\s*0", code):
        ctx.stdin.used = True


def analyze_python(code, ctx, argv=None, script=None, label="python"):
    if _too_big(code, ctx):
        return
    _reads_input(code, ctx)
    if not code or not code.strip():
        return
    if not ctx.deeper():
        return
    src = code.replace(UNK, "\u2400").replace(NAME, "\u2401")
    try:
        tree = _parse_python(ctx.g, src, "main", script)
    except (SyntaxError, ValueError, MemoryError, RecursionError, TypeError):
        if _PY_HINT.search(code):
            ctx.unresolved(label, "code with file-write calls that does not parse")
        return
    _Py(ctx.child(depth=ctx.depth), argv or [""], script, label).run(tree)


def _unmask(s):
    return s.replace("\u2400", UNK).replace("\u2401", NAME)


def _isstr(v):
    return isinstance(v, tuple) and v and v[0] == "s"


U = ("s", UNK, False)
MAX_IMPORTS = 32   # local Python modules or Node files followed per command; one more resolvable file blocks


def _pm(vals):
    """Several possible Python values as one: nested alternatives flattened, duplicates dropped, a single value
    returned as is, and more than VALUE_CAP alternatives read as unknown (never a subset)."""
    if len(vals) > 4 * VALUE_CAP:
        return U
    out = []
    for v in vals:
        for x in (v[1] if isinstance(v, tuple) and v and v[0] == "m" else [v]):
            if x not in out:
                out.append(x)
    if not out:
        return U
    if len(out) > VALUE_CAP:
        return U
    return out[0] if len(out) == 1 else ("m", out)
# An environment lookup made unknown because the script itself changed os.environ in a way the guard cannot
# follow. Unlike U, it stops `os.environ.get(k) or default` from taking the default.
_PY_ENVU = ("s", UNK + "\x02", False)


class _Py:
    def __init__(self, ctx, argv, script, label):
        import ast
        self.ast = ast
        self.ctx = ctx
        self.g = ctx.g
        self.argv = argv
        self.script = script
        self.label = label
        self.env = {}
        self.alias = {}
        self.cwd = ctx.cwd
        self.funcs = {}
        self.uncalled = set()
        self.pending = []
        self.active = set()
        self.rets = []
        self.budget = 40
        self.syspath = []
        self.loaded = set()
        self.modules = {}
        self.walk_uncalled = True
        self.classes = {}      # class name -> (methods by name, class attributes)
        self.fglobals = {}     # id(function node) -> globals of the module that defined it (imports)
        self.invoked = set()   # id(function node) of methods run through an instance
        self.envset = {}       # os.environ keys the script sets (upper case) -> value; shared with imports
        self.envall = [False]  # True once the script changes os.environ in a way that cannot be followed
        self.childenv = {}     # os.putenv changes: seen by child processes (and, as a superset, by lookups)
        self.tempdir = [None]  # value assigned to tempfile.tempdir, if any
        self.mut = set()       # id() of list objects changed in place in an order-changing way
        self.unkwalk = set()   # id() of functions also walked with unknown arguments
        self.deferred = []     # functions to walk with unknown arguments once the current walk ends
        self.gnames = []       # stack: names declared global in the function being walked
        self.gwrites = {}      # name -> values assigned to it as a global from inside functions
        self.nimports = [0]    # local modules loaded (shared with imports)
        self.dyn = False       # the current call has *args/**kw the guard could not expand
        self.nested = []       # stack: functions defined inside the function being walked
        self.cenv = {}         # id(nested function) -> merged closure environment, for walking it uncalled

    # -- statements
    def run(self, tree):
        self.block(tree.body)
        self._drain()
        if self.walk_uncalled:
            for _ in range(8):
                names = sorted(self.uncalled)
                if not names:
                    break
                for name in names:
                    fn = self.funcs.get(name)
                    if fn is not None and name in self.uncalled:
                        self.uncalled.discard(name)
                        self._walk_func(fn, {}, self.cenv.get(id(fn)))
                self._drain()
            for fn in self.pending:
                if id(fn) not in self.invoked:
                    self._walk_func(fn, {}, self.cenv.get(id(fn)))
        self._drain()

    def _walk_unknown(self, fn):
        """A call the guard does not follow with its real arguments (call budget spent, or recursion): walk the
        function once with every argument unknown, so its writes read as unknown instead of being skipped."""
        if id(fn) in self.unkwalk:
            return
        self.unkwalk.add(id(fn))
        if fn.name in self.active:
            self.deferred.append(fn)
        else:
            self._walk_func(fn, {})

    def _drain(self):
        while self.deferred:
            fn = self.deferred.pop()
            self._walk_func(fn, {})

    def _bind_args(self, a, args, kw):
        params = list(a.posonlyargs) + list(a.args)
        defaults = list(a.defaults)
        nd = len(params) - len(defaults)
        bind = {}
        for k, p in enumerate(params):
            if k < len(args):
                bind[p.arg] = args[k]
            elif p.arg in kw:
                bind[p.arg] = kw[p.arg]
            elif k >= nd:
                bind[p.arg] = self.expr(defaults[k - nd])
            else:
                bind[p.arg] = U
        if a.vararg:
            bind[a.vararg.arg] = ("l", list(args[len(params):]))
        if a.kwarg:
            named = {p.arg for p in params} | {p.arg for p in a.kwonlyargs}
            bind[a.kwarg.arg] = ("d", [(("s", k, False), v) for k, v in kw.items() if k not in named]) \
                if not self.dyn else U
        for k, p in enumerate(a.kwonlyargs):
            if p.arg in kw:
                bind[p.arg] = kw[p.arg]
            elif a.kw_defaults[k] is not None:
                bind[p.arg] = self.expr(a.kw_defaults[k])
            else:
                bind[p.arg] = U
        return bind

    def _invoke(self, fn, args, kw):
        self.uncalled.discard(fn.name)
        self.invoked.add(id(fn))
        if fn.name in self.active or self.budget <= 0:
            self._walk_unknown(fn)
            return U
        self.budget -= 1
        return self._walk_func(fn, self._bind_args(fn.args, args, kw))

    def _lambda(self, node, args, kw):
        """Call a lambda bound to a name: fix = lambda p: open(p, 'w'); fix('x')."""
        key = ("lambda", id(node))
        if key in self.active or self.budget <= 0:
            return U  # the lambda body was already walked with unknown arguments where it was defined
        self.budget -= 1
        bind = self._bind_args(node.args, args, kw)
        saved = self.env
        self.env = dict(saved)
        self.env.update(bind)
        self.active.add(key)
        try:
            return self.expr(node.body)
        finally:
            self.active.discard(key)
            self.env = saved

    def _new(self, cname, args, kw):
        """Instantiate a class defined in the code: run __init__ with self bound to a fresh instance."""
        methods, _ = self.classes[cname]
        inst = ("i", cname, {})
        init = methods.get("__init__")
        if init is not None:
            self._invoke(init, [inst] + list(args), kw)
        return inst

    def _method(self, obj, name):
        """Function node for obj.name when obj is a local class or one of its instances, else None."""
        if isinstance(obj, tuple) and obj and obj[0] in ("i", "c") and obj[1] in self.classes:
            return self.classes[obj[1]][0].get(name)
        return None

    def _walk_func(self, fn, bind, base=None):
        saved = self.env
        g = base if base is not None else self.fglobals.get(id(fn))
        self.env = dict(g if g is not None else saved)
        a = fn.args
        for arg in list(a.posonlyargs) + list(a.args) + list(a.kwonlyargs) + [x for x in (a.vararg, a.kwarg) if x]:
            self.env[arg.arg] = bind.get(arg.arg, U)
        self.active.add(fn.name)
        self.rets.append([])
        self.gnames.append(set())
        self.nested.append([])
        try:
            self.block(fn.body)
        finally:
            self.active.discard(fn.name)
            rets = self.rets.pop()
            self.gnames.pop()
            for inner in self.nested.pop():
                # closure: the enclosing function's final variables, merged over every walk of it
                cur = self.cenv.setdefault(id(inner), {})
                for k, v in self.env.items():
                    cur[k] = _pm([cur[k], v]) if k in cur and cur[k] != v else v
            self.env = saved
        vals = [r for r in rets if r is not None]
        if len(vals) == 1:
            return vals[0]
        return _pm(vals) if vals else U

    def _import(self, mod, star):
        """Load a module that lives next to the script, on an inserted sys.path entry or in the working
        directory (scripts read only from allowed locations or the same command) and return its evaluator."""
        if mod in self.modules:
            sub = self.modules[mod]
            if sub is not None and star:
                self._take(sub, None)
            return sub
        sub = self._load(mod)
        self.modules[mod] = sub
        if sub is not None and star:
            self._take(sub, None)
        return sub

    def _take(self, sub, names):
        """Copy module-level names from an imported module: all public ones (star) or the listed ones."""
        self.fglobals.update(sub.fglobals)
        if names is None:
            items = [(k, k) for k in list(sub.env) + list(sub.funcs) + list(sub.classes) if not k.startswith("_")]
        else:
            items = names
        for src, dst in items:
            if src in sub.funcs:
                fn = sub.funcs[src]
                self.funcs[dst] = fn
                self.fglobals[id(fn)] = sub.env
                self.uncalled.discard(dst)
            if src in sub.classes:
                self.classes[dst] = sub.classes[src]
                for fn in sub.classes[src][0].values():
                    self.fglobals[id(fn)] = sub.env
            if src in sub.env:
                self.env[dst] = sub.env[src]

    def _find_module(self, mod):
        """Normalized path of the local file a module name resolves to (next to the script, on an inserted
        sys.path entry or in the working directory, readable under the allowed-location rule), else None."""
        rel = mod.replace(".", "/")
        dirs = ([_dirname(self.script)] if self.script else []) + list(self.syspath) + ([self.cwd] if self.cwd else [])
        for d in dirs:
            for cand in (rel + ".py", rel + "/__init__.py"):
                st, p = norm_path(_join(d, cand), None, self.g, self.ctx.wsl)
                if st != "path":
                    continue
                if p in self.g.created or (self.g.allowed(p) and _read_file(self.g, p) is not None):
                    return p
        return None

    def _load(self, mod):
        if not mod or mod in self.loaded:
            return None
        self.loaded.add(mod)
        p = self._find_module(mod)
        if p is None:
            return None
        if self.nimports[0] >= MAX_IMPORTS:
            self.g.add("unresolved", self.label + " import " + mod,
                       "more than %d local modules to follow" % MAX_IMPORTS)
            return None
        self.nimports[0] += 1
        content = _script_content(self.g, p)
        if content is None:
            return None
        if _too_big(content, self.ctx):
            return None
        try:
            tree = _parse_python(self.g, content.replace(UNK, "\u2400").replace(NAME, "\u2401"), "module", mod, p)
        except Exception:
            if _PY_HINT.search(content):
                self.ctx.unresolved(self.label + " import " + mod, "module with file-write calls that does not parse")
            return None
        sub = _Py(self.ctx.child(depth=self.ctx.depth), self.argv, p, self.label + " (import " + mod + ")")
        sub.cwd = self.cwd
        for k in ("loaded", "modules", "syspath", "envset", "envall", "childenv", "tempdir", "mut", "nimports"):
            setattr(sub, k, getattr(self, k))
        sub.walk_uncalled = False
        sub.run(tree)
        return sub

    def block(self, stmts):
        for st in stmts:
            self.stmt(st)

    def stmt(self, st):
        ast = self.ast
        self.g.tick()
        T = type(st).__name__
        if T == "Import":
            for a in st.names:
                if a.asname:
                    self.alias[a.asname] = a.name
                else:
                    top = a.name.split(".")[0]
                    self.alias[top] = top
                sub = self._import(a.name, False)
                if sub is not None and (a.asname or "." not in a.name):
                    self.env[a.asname or a.name] = ("mod", sub)
        elif T == "ImportFrom":
            mod = st.module or ""
            for a in st.names:
                if a.name != "*":
                    self.alias[a.asname or a.name] = (mod + "." + a.name) if mod else a.name
            if st.level == 0:
                star = any(a.name == "*" for a in st.names)
                sub = self._import(mod, star)
                if sub is not None and not star:
                    self._take(sub, [(a.name, a.asname or a.name) for a in st.names])
                if not star:
                    # from pkg import mod: a submodule file pkg/mod.py
                    for a in st.names:
                        if sub is not None and (a.name in sub.env or a.name in sub.funcs or a.name in sub.classes):
                            continue
                        sm = self._import(mod + "." + a.name if mod else a.name, False)
                        if sm is not None:
                            self.env[a.asname or a.name] = ("mod", sm)
        elif T == "Assign":
            v = self.expr(st.value)
            for t in st.targets:
                self.bind(t, v)
        elif T == "AnnAssign":
            if st.value is not None:
                self.bind(st.target, self.expr(st.value))
        elif T == "AugAssign":
            cur = self.expr(st.target)
            v = self.expr(st.value)
            if isinstance(cur, tuple) and cur and cur[0] == "o" and cur[1] == "environ":
                self._envupdate(v, {})
                return
            if isinstance(cur, tuple) and cur and cur[0] == "l" and isinstance(st.op, ast.Add):
                self._lmut(cur, "extend", [v])
                return
            if isinstance(cur, tuple) and cur and cur[0] == "d" and isinstance(st.op, ast.BitOr):
                self._dmut(cur, "update", [v], {})
                return
            if isinstance(st.op, ast.Add):
                self.bind(st.target, self.binop("+", cur, v))
            elif isinstance(st.op, ast.Div):
                self.bind(st.target, self.binop("/", cur, v))
        elif T in ("For", "AsyncFor"):
            it = self.expr(st.iter)
            self.bind(st.target, self.elem(it))
            self.block(st.body)
            self.block(st.orelse)
        elif T in ("While", "If"):
            self.expr(st.test)
            self.block(st.body)
            self.block(st.orelse)
        elif T in ("With", "AsyncWith"):
            for item in st.items:
                v = self.expr(item.context_expr)
                if item.optional_vars is not None:
                    self.bind(item.optional_vars, self.enter(v))
            self.block(st.body)
        elif T in ("Try", "TryStar"):
            self.block(st.body)
            for h in st.handlers:
                self.block(h.body)
            self.block(st.orelse)
            self.block(st.finalbody)
        elif T in ("FunctionDef", "AsyncFunctionDef"):
            self.funcs[st.name] = st
            self.uncalled.add(st.name)
            if self.nested:
                self.nested[-1].append(st)
            for d in list(st.args.defaults) + [x for x in st.args.kw_defaults if x is not None]:
                self.expr(d)
        elif T == "ClassDef":
            methods = {}
            saved = self.env
            self.env = dict(saved)
            for sub in st.body:
                if type(sub).__name__ in ("FunctionDef", "AsyncFunctionDef"):
                    methods[sub.name] = sub
                    self.pending.append(sub)
                else:
                    self.stmt(sub)
            attrs = {k: v for k, v in self.env.items() if k not in saved or saved[k] is not v}
            self.env = saved
            self.classes[st.name] = (methods, attrs)
            self.env[st.name] = ("c", st.name)
        elif T == "Match":
            self.expr(st.subject)
            for c in st.cases:
                self.block(c.body)
        elif T in ("Global", "Nonlocal"):
            if self.gnames:
                self.gnames[-1].update(st.names)
        elif T == "Return":
            v = self.expr(st.value) if st.value is not None else None
            if self.rets:
                self.rets[-1].append(v)
        elif T == "Expr":
            if st.value is not None:
                self.expr(st.value)
        elif T == "Delete":
            for t in st.targets:
                if isinstance(t, ast.Subscript):
                    base = self.expr(t.value)
                    if isinstance(base, tuple) and base and base[0] == "o" and base[1] == "environ":
                        self._envmut(self.expr(t.slice), U)
        else:
            for c in ast.iter_child_nodes(st):
                if isinstance(c, ast.expr):
                    self.expr(c)
                elif isinstance(c, ast.stmt):
                    self.stmt(c)

    def bind(self, t, v):
        ast = self.ast
        if isinstance(t, ast.Name):
            self.env[t.id] = v
            if self.gnames and t.id in self.gnames[-1]:
                self.gwrites.setdefault(t.id, []).append(v)
        elif isinstance(t, (ast.Tuple, ast.List)):
            n = len(t.elts)
            items = None
            if isinstance(v, tuple) and v and v[0] == "l" and len(v[1]) == n:
                items = v[1]
            elif isinstance(v, tuple) and v and v[0] == "m" and v[1] and all(
                    isinstance(x, tuple) and x and x[0] == "l" and len(x[1]) == n for x in v[1]):
                items = [("m", [x[1][k] for x in v[1]]) for k in range(n)]
            for k, e in enumerate(t.elts):
                self.bind(e, items[k] if items else U)
        elif isinstance(t, ast.Starred):
            self.bind(t.value, ("l", [U]))
        elif isinstance(t, ast.Attribute):
            if self.qual(t) == "tempfile.tempdir":
                self.tempdir[0] = v if _isstr(v) and UNK not in v[1] else (None if v is None else U)
                return
            base = self.expr(t.value)
            if isinstance(base, tuple) and base and base[0] == "i":
                base[2][t.attr] = v
            elif isinstance(base, tuple) and base and base[0] == "c" and base[1] in self.classes:
                self.classes[base[1]][1][t.attr] = v
        elif isinstance(t, ast.Subscript):
            base = self.expr(t.value)
            key = self.expr(t.slice)
            if isinstance(base, tuple) and base and base[0] == "d":
                base[1].append((key if _isstr(key) else None, v))
            elif isinstance(base, tuple) and base and base[0] == "l":
                self._lmut(base, "insert", [U, v])
            elif isinstance(base, tuple) and base and base[0] == "o" and base[1] == "environ":
                self._envmut(key, v)

    def _wprim(self, name):
        """A file-writing function used as a value: it writes somewhere the guard does not follow."""
        self.ctx.unresolved("%s %s" % (self.label, name), "write function used as a value (target not followed)",
                            self.cwd)

    def _envmut(self, key, v, keep_old=False):
        """Record a change the script makes to os.environ. A literal key keeps its value for later lookups
        (keep_old: the old value stays possible too, for setdefault and putenv); any other change makes every
        later lookup unknown."""
        if _isstr(key) and key[1] and UNK not in key[1] and NAME not in key[1]:
            nm = key[1].upper()
            new = ("s", v[1], True) if _isstr(v) and UNK not in v[1] else _PY_ENVU
            if keep_old and new is not _PY_ENVU:
                old = self.envget(nm, None, raw=True)
                new = _pm([old, new]) if old is not None else new
                if not (_isstr(new) or (isinstance(new, tuple) and new and new[0] == "m")):
                    new = _PY_ENVU
            self.envset[nm] = new
        else:
            self.envall[0] = True

    def _envupdate(self, d, kw):
        if isinstance(d, tuple) and d and d[0] == "d" and all(_isstr(k) for k, _ in d[1]):
            for k, v in d[1]:
                self._envmut(k, v)
        elif d is not None:
            self.envall[0] = True
        for k, v in kw.items():
            self._envmut(("s", k, False), v)

    def _lmut(self, lst, meth, args):
        """Apply an in-place list change as a superset: added items join the list, nothing is removed, and
        an order-changing change makes later indexing read every item."""
        items = lst[1]
        if meth in ("append", "insert"):
            v = args[-1] if args else U
            items.append(v if v is not None else U)
        elif meth == "extend":
            v = args[0] if args else U
            if isinstance(v, tuple) and v and v[0] == "l":
                items.extend(v[1])
            else:
                items.append(self.elem(v))
        if meth not in ("append", "extend"):
            self.mut.add(id(items))
        if len(items) > 4 * VALUE_CAP:
            del items[:]
            items.append(U)

    def _dmut(self, d, meth, args, kw):
        """Apply an in-place dict change: later lookups see the new values; an unknown change adds an entry
        with an unknown key, so literal-key lookups past it read as unknown."""
        if meth == "update":
            src = args[0] if args else None
            if src is not None:
                if isinstance(src, tuple) and src and src[0] == "d":
                    d[1].extend(src[1])
                else:
                    d[1].append((None, U))
            for k, v in kw.items():
                d[1].append((("s", k, False), v))
        elif meth == "setdefault" and args:
            if self._dget(d, args[0]) is None:
                d[1].append((args[0] if _isstr(args[0]) else None, args[1] if len(args) > 1 else U))
        elif meth == "__setitem__" and len(args) >= 2:
            d[1].append((args[0] if _isstr(args[0]) else None, args[1]))

    def elem(self, it):
        if _isin(it):
            return it
        if isinstance(it, tuple) and it and it[0] == "d":
            it = ("l", [k for k, _ in it[1]])
        if isinstance(it, tuple) and it and it[0] == "l":
            items = it[1]
            if not items:
                return U
            if len(items) == 1:
                return items[0]
            return _pm(items)
        return U

    @staticmethod
    def _dget(d, key):
        """Value for key in a dict literal value, or the possible values when the key is unknown."""
        if _isstr(key) and UNK not in key[1] and NAME not in key[1]:
            for k, v in reversed(d[1]):
                if not (_isstr(k) and UNK not in k[1] and NAME not in k[1]):
                    return U  # an entry with an unknown key may be this one
                if k[1] == key[1]:
                    return v
            return None
        vals = [v for _, v in d[1]]
        if not vals:
            return U
        return _pm(vals)

    def enter(self, v):
        if isinstance(v, tuple) and v and v[0] == "o" and v[1] == "tmpdir":
            return ("s", v[2], True)
        return v

    # -- expressions
    def expr(self, n):
        ast = self.ast
        if n is None:
            return None
        self.g.tick()
        T = type(n).__name__
        if T == "Constant":
            return ("s", _unmask(n.value), False) if isinstance(n.value, str) else None
        if T == "JoinedStr":
            vals = []
            for v in n.values:
                if isinstance(v, ast.Constant):
                    vals.append(("s", _unmask(str(v.value)), False))
                else:
                    vals.append(self.expr(v.value))
            return self.multi(lambda *xs: ("s", "".join(x[1] if _isstr(x) else UNK for x in xs), False), vals)
        if T == "FormattedValue":
            return self.expr(n.value)
        if T == "Name":
            if n.id not in self.env and n.id not in self.funcs and self.alias.get(n.id, n.id) in _PY_WFUNCS:
                self._wprim(self.alias.get(n.id, n.id))
            if n.id in self.gwrites:
                return _pm([self.env.get(n.id, U)] + self.gwrites[n.id])
            if n.id in self.env:
                return self.env[n.id]
            if n.id == "__file__":
                return ("s", self.script, True) if self.script else U
            return U
        if T == "Attribute":
            base = self.expr(n.value)
            q = self.qual(n)
            if (q in _PY_WFUNCS or n.attr in _PY_WATTRS) and not (isinstance(base, tuple) and base and base[0] in ("i", "c", "mod")):
                self._wprim(q or n.attr)
            return self.attr(n, base)
        if T == "Subscript":
            base = self.expr(n.value)
            idx = self.expr(n.slice) if not isinstance(n.slice, ast.Slice) else None
            return self.subscript(n, base, idx)
        if T == "Call":
            return self.call(n)
        if T == "BinOp":
            l = self.expr(n.left)
            r = self.expr(n.right)
            op = {ast.Add: "+", ast.Div: "/", ast.Mod: "%"}.get(type(n.op))
            return self.binop(op, l, r) if op else None
        if T in ("List", "Tuple", "Set"):
            return ("l", [self.expr(e) for e in n.elts])
        if T == "BoolOp":
            vals = [self.expr(v) for v in n.values]
            if isinstance(n.op, ast.Or):
                for v in vals:
                    if _isstr(v) and v[1] == _PY_ENVU[1]:
                        return U
                    if _isstr(v) and UNK not in v[1] and v[1]:
                        return v
            return vals[-1] if vals else None
        if T == "IfExp":
            self.expr(n.test)
            a = self.expr(n.body)
            b = self.expr(n.orelse)
            if a == b:
                return a
            if _isstr(a) and _isstr(b):
                return ("m", [a, b])
            return U
        if T in ("ListComp", "SetComp", "GeneratorExp", "DictComp"):
            saved = dict(self.env)
            for gen in n.generators:
                self.bind(gen.target, self.elem(self.expr(gen.iter)))
                for c in gen.ifs:
                    self.expr(c)
            if T == "DictComp":
                self.expr(n.key)
                v = self.expr(n.value)
            else:
                v = self.expr(n.elt)
            self.env = saved
            return ("l", [v])
        if T == "Lambda":
            saved = dict(self.env)
            for arg in n.args.args:
                self.env[arg.arg] = U
            self.expr(n.body)
            self.env = saved
            return ("f", n)
        if T == "Dict":
            pairs = []
            for k, v in zip(n.keys, n.values):
                vv = self.expr(v)
                if k is None:
                    if isinstance(vv, tuple) and vv and vv[0] == "d":
                        pairs.extend(vv[1])
                    else:
                        pairs.append((None, U))
                else:
                    pairs.append((self.expr(k), vv))
            return ("d", pairs)
        if T == "NamedExpr":
            v = self.expr(n.value)
            self.bind(n.target, v)
            return v
        if T in ("Starred", "Await"):
            return self.expr(n.value)
        for c in ast.iter_child_nodes(n):
            if isinstance(c, ast.expr):
                self.expr(c)
        return None

    def multi(self, fn, vals):
        if not any(isinstance(v, tuple) and v and v[0] == "m" for v in vals):
            return fn(*vals)
        combos = [[]]
        for v in vals:
            opts = v[1] if isinstance(v, tuple) and v and v[0] == "m" else [v]
            if len(combos) * len(opts) > VALUE_CAP:
                return U
            combos = [c + [o] for c in combos for o in opts]
        return _pm([fn(*c) for c in combos])

    def binop(self, op, l, r):
        if op == "+":
            if isinstance(l, tuple) and l and l[0] == "l" and isinstance(r, tuple) and r and r[0] == "l":
                return ("l", l[1] + r[1])
            return self.multi(lambda a, b: ("s", (a[1] if _isstr(a) else UNK) + (b[1] if _isstr(b) else UNK),
                                            bool(_isstr(a) and a[2])), [l, r])
        if op == "/":
            return self.multi(lambda a, b: ("s", _join(a[1] if _isstr(a) else UNK, b[1] if _isstr(b) else UNK), True),
                              [l, r])
        if op == "%":
            if not _isstr(l):
                return U
            items = r[1] if isinstance(r, tuple) and r and r[0] == "l" else [r]
            it = iter(items)

            def rep(m):
                if m.group(0) == "%%":
                    return "%"
                x = next(it, None)
                return x[1] if _isstr(x) else UNK
            return ("s", re.sub(r"%%|%(?:\([^)]*\))?[-#0 +]*\d*(?:\.\d+)?[sdrifxXoceEgGa]", rep, l[1]), False)
        return None

    def attr(self, n, base):
        q = self.qual(n)
        a = n.attr
        if q in ("os.sep", "os.altsep"):
            return ("s", "/", False)
        if q == "os.curdir":
            return ("s", ".", False)
        if q == "os.environ":
            return ("o", "environ", None)
        if q in ("sys.stdin", "sys.__stdin__") or _isin(base):
            return _IN
        if q == "sys.argv":
            return ("l", [("s", x, False) for x in self.argv])
        if isinstance(base, tuple) and base and base[0] == "i":
            if a in base[2]:
                return base[2][a]
            return self.classes.get(base[1], ({}, {}))[1].get(a, U)
        if isinstance(base, tuple) and base and base[0] == "c":
            return self.classes.get(base[1], ({}, {}))[1].get(a, U)
        if isinstance(base, tuple) and base and base[0] == "mod":
            return base[1].env.get(a, U)
        if isinstance(base, tuple) and base and base[0] == "o":
            if base[1] in ("tmpfile", "tmpdir") and a == "name":
                return ("s", base[2], True)
            if base[1] == "direntry":
                return ("s", base[2], True) if a == "path" else ("s", NAME, False)
            if base[1] == "parents":
                return U
        if isinstance(base, tuple) and base and base[0] == "m" and a in ("parent", "name", "stem"):
            return ("m", [self.attr(n, b) for b in base[1]])
        if _isstr(base):
            if a == "parent":
                return ("s", _dirname(base[1]), True)
            if a in ("name", "stem", "suffix"):
                b = _basename(base[1])
                return ("s", b if UNK not in b and NAME not in b else NAME, False)
            if a == "parents":
                return ("o", "parents", base[1])
        return U

    def subscript(self, n, base, idx):
        if isinstance(base, tuple) and base and base[0] == "d":
            v = self._dget(base, idx)
            return U if v is None else v
        if isinstance(base, tuple) and base:
            if base[0] == "s" and type(n.slice).__name__ == "Slice" and n.slice.step is None:
                return ("s", _str_slice(base[1], n.slice.lower, n.slice.upper), base[2])
            if base[0] == "l":
                if id(base[1]) in self.mut and type(n.slice).__name__ != "Slice":
                    return self.elem(base)
                if _const_int(n.slice) is not None:
                    k = _const_int(n.slice)
                    try:
                        return base[1][k]
                    except IndexError:
                        return None if base is not None and self.qual(n.value) == "sys.argv" else U
                if type(n.slice).__name__ == "Slice":
                    lo = _const_int(n.slice.lower) or 0
                    return ("l", base[1][lo:])
                return self.elem(base)
            if base[0] == "o" and base[1] == "environ" and _isstr(idx):
                return self.envget(idx[1], None)
            if base[0] == "o" and base[1] == "parents" and _const_int(n.slice) is not None:
                p = base[2]
                for _ in range(_const_int(n.slice) + 1):
                    p = _dirname(p)
                return ("s", p, True)
        return U

    def envget(self, name, default, raw=False):
        """An environment variable as the script sees it: its own os.environ changes first, then the shell's
        assignments for this command, then the inherited environment. raw: None when it is not set."""
        nm = (name or "").upper()
        if nm in self.envset:
            return self.envset[nm]
        if self.envall[0]:
            return _PY_ENVU
        sv = _shell_env(self.ctx, nm)
        if sv is not None:
            return _pm([("s", x, True) if UNK not in x and NAME not in x else _PY_ENVU for x in sv])
        if nm in ("USERPROFILE", "HOME"):
            return ("s", self.g.home_os, True)
        v = os.environ.get(nm)
        if v is not None:
            return ("s", v, True)
        if nm in _PY_ENV_TEMP and not raw:
            return ("s", self.g.temp_os, True)
        return None if raw else (default if default is not None else U)

    def tempdir_val(self):
        """Folder tempfile uses: tempfile.tempdir when the script set it, else CPython's candidate list (TMPDIR,
        TEMP and TMP when set and non-empty, then _tmp_fallbacks). tempfile takes the first usable folder, so
        candidates the guard cannot confirm as existing folders now are alternatives (see _tmp_chain)."""
        if self.tempdir[0] is not None:
            return self.tempdir[0]
        cands = []
        for nm in ("TMPDIR", "TEMP", "TMP"):
            v = self.envget(nm, None, raw=True)
            if v is None or (_isstr(v) and v[1] == ""):
                continue
            cands.append(v[1] if _isstr(v) and UNK not in v[1] else v)
        cands += [_native_path(x, self.cwd) for x in _tmp_fallbacks(self.g, self.cwd)]
        out = []
        for c in cands:
            out.append(("s", c, True) if isinstance(c, str) else c)
            if isinstance(c, str) and _dir_now(c, self.cwd):
                break
        return out[0] if len(out) == 1 else _pm(out)

    def _run_file(self, v, how):
        """runpy.run_path(<file>), exec(open(<file>).read()), spec_from_file_location: analyze that file."""
        if not _isstr(v) or UNK in v[1]:
            return
        st, p = norm_path(_native_path(v[1], self.cwd), self.cwd, self.g, self.ctx.wsl)
        if st != "path":
            return
        content = _script_content(self.g, p)
        if content is None:
            return
        if self.nimports[0] >= MAX_IMPORTS:
            self.g.add("unresolved", self.label + " " + how, "more than %d local modules to follow" % MAX_IMPORTS)
            return
        self.nimports[0] += 1
        analyze_python(content, self.ctx.child(depth=self.ctx.depth, cwd=self.cwd), self.argv, p,
                       self.label + " (" + how + " " + show(_basename(p)) + ")")

    def qual(self, node):
        ast = self.ast
        if isinstance(node, ast.Name):
            return self.alias.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            b = self.qual(node.value)
            return (b + "." + node.attr) if b else None
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "__import__" \
                and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            return node.args[0].value
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr" \
                and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
            b = self.qual(node.args[0])   # getattr(os, "remove") is os.remove
            if b:
                return node.args[1].value if b == "builtins" else b + "." + node.args[1].value
        return None

    def call(self, n):
        ast = self.ast
        func = n.func
        recv = None
        meth = None
        if isinstance(func, ast.Attribute):
            recv = self.expr(func.value)
            meth = func.attr
        elif not isinstance(func, ast.Name):
            self.expr(func)  # mk(p)() or (lambda: ...)(): run the inner call
        args = []
        dyn = False
        for a in n.args:
            if isinstance(a, ast.Starred):
                v = self.expr(a.value)
                if isinstance(v, tuple) and v and v[0] == "l":
                    args.extend(v[1])
                else:
                    dyn = True
                    args.append(self.elem(v) if v is not None else U)
            else:
                args.append(self.expr(a))
        kw = {}
        for k in n.keywords:
            v = self.expr(k.value)
            if k.arg:
                kw[k.arg] = v
            elif isinstance(v, tuple) and v and v[0] == "d" and all(_isstr(x) for x, _ in v[1]):
                for x, y in v[1]:
                    kw[x[1]] = y
            else:
                dyn = True
        if isinstance(recv, tuple) and recv and recv[0] == "o" and recv[1] == "environ":
            if meth == "update" and dyn:
                self.envall[0] = True
            elif meth == "update":
                self._envupdate(args[0] if args else None, kw)
            elif meth in ("__setitem__", "setdefault") and args:
                self._envmut(args[0], args[1] if len(args) > 1 else ("s", "", False), keep_old=meth == "setdefault")
            elif meth in ("pop", "__delitem__") and args:
                self._envmut(args[0], U)
            elif meth in ("clear", "popitem", "__ior__", "__init__"):
                self.envall[0] = True
        elif isinstance(recv, tuple) and recv and recv[0] == "l" and meth in (
                "append", "extend", "insert", "remove", "pop", "sort", "reverse", "clear", "__setitem__",
                "__iadd__"):
            self._lmut(recv, "insert" if meth == "__setitem__" else meth, args)
        elif isinstance(recv, tuple) and recv and recv[0] == "d" and meth in ("update", "setdefault", "__setitem__"):
            self._dmut(recv, meth, args, kw)
        if isinstance(func, ast.Name):
            fv = self.env.get(func.id)
            if isinstance(fv, tuple) and fv and fv[0] == "f":
                return self._lambda(fv[1], args, kw)
            if isinstance(fv, tuple) and fv and fv[0] == "c" and fv[1] in self.classes:
                return self._new(fv[1], args, kw)
        if isinstance(func, ast.Name) and func.id in self.funcs and func.id not in self.env:
            return self._invoke(self.funcs[func.id], args, kw)
        if meth is not None:
            fn = self._method(recv, meth)
            if fn is not None:
                return self._invoke(fn, ([recv] if recv[0] == "i" else []) + list(args), kw)
            if isinstance(recv, tuple) and recv and recv[0] == "mod":
                if meth in recv[1].funcs:
                    fn = recv[1].funcs[meth]
                    self.fglobals.setdefault(id(fn), recv[1].env)
                    return self._invoke(fn, args, kw)
                if meth in recv[1].classes:
                    self.classes.setdefault(meth, recv[1].classes[meth])
                    for fn in recv[1].classes[meth][0].values():
                        self.fglobals.setdefault(id(fn), recv[1].env)
                    return self._new(meth, args, kw)
                fv = recv[1].env.get(meth)
                if isinstance(fv, tuple) and fv and fv[0] == "f":
                    return self._lambda(fv[1], args, kw)
        q = self.qual(func)
        if q and q.startswith("pathlib.") and q.count(".") == 1:
            q = q.split(".", 1)[1]
        if q in ("sys.path.insert", "sys.path.append"):
            v = args[-1] if args else None
            if _isstr(v):
                self.syspath.append(v[1])
        if q in ("os.putenv", "os.unsetenv") and args:
            v = args[1] if q == "os.putenv" and len(args) > 1 else U
            if _isstr(args[0]) and UNK not in args[0][1]:
                self.childenv[args[0][1].upper()] = v
            self._envmut(args[0], v, keep_old=q == "os.putenv")
        saved_dyn, self.dyn = self.dyn, dyn
        try:
            self.check(n, q, recv, meth, args, kw)
            return self.value(n, q, recv, meth, args, kw)
        finally:
            self.dyn = saved_dyn

    # -- write detection
    def w(self, kind, v, base=None):
        label = "%s %s" % (self.label, kind)
        if isinstance(v, tuple) and v and v[0] == "m":
            for x in v[1]:
                self.w(kind, x, base)
            return
        if isinstance(v, tuple) and v and v[0] == "o" and v[2]:
            v = ("s", v[2], True)
        if not _isstr(v):
            self.ctx.unresolved(label, "target computed at runtime", self.cwd if base is None else base)
            return
        self.ctx.write(label, v[1], base=self.cwd if base is None else base, native=True)

    def w_heur(self, kind, v):
        if isinstance(v, tuple) and v and v[0] == "m":
            for x in v[1]:
                self.w_heur(kind, x)
            return
        if _isstr(v) and v[1] and not v[1].startswith(UNK):
            self.ctx.write("%s %s" % (self.label, kind), v[1], base=self.cwd, native=True)

    def arg(self, args, kw, i, *names):
        if len(args) > i:
            return args[i]
        for nm in names:
            if nm in kw:
                return kw[nm]
        return U if self.dyn else None

    def check(self, n, q, recv, meth, args, kw):
        A = self.arg
        if q in ("open", "io.open", "builtins.open", "codecs.open", "gzip.open", "bz2.open", "lzma.open", "io.FileIO",
                 "tarfile.open", "zipfile.ZipFile", "tarfile.TarFile", "shelve.open", "dbm.open"):
            p = A(args, kw, 0, "file", "filename", "name")
            m = A(args, kw, 1, "mode", "flag")
            if q in ("shelve.open", "dbm.open"):
                default = "c"
            elif q in ("zipfile.ZipFile", "tarfile.open", "tarfile.TarFile"):
                default = "r"
            else:
                default = "r"
            if m is None:
                mode = default
            elif _isstr(m) and UNK not in m[1]:
                mode = m[1]
            else:
                mode = "w"
            if re.search(r"[waxc+]", mode) and not (q.startswith(("tarfile", "zipfile")) and mode.startswith("r")):
                self.w(q + "()", p)
            return
        if q == "os.open":
            fl = self.ast.unparse(n.args[1]) if len(n.args) > 1 else ""
            if re.search(r"O_(WRONLY|RDWR|CREAT|TRUNC|APPEND)", fl):
                self.w("os.open()", A(args, kw, 0, "path"))
            return
        if q in ("os.remove", "os.unlink", "os.rmdir", "os.removedirs", "os.mkdir", "os.makedirs", "os.truncate",
                 "os.chmod", "os.lchmod", "os.chown", "os.lchown", "os.utime", "os.mkfifo", "os.mknod", "os.chflags",
                 "shutil.rmtree", "shutil.chown", "os.removexattr", "os.setxattr"):
            self.w(q + "()", A(args, kw, 0, "path", "name"))
            return
        if q in ("os.rename", "os.renames", "os.replace", "shutil.move"):
            self.w(q + "()", A(args, kw, 0, "src", "old"))
            self.w(q + "()", A(args, kw, 1, "dst", "new"))
            return
        if q in ("os.symlink", "os.link"):
            self.w(q + "()", A(args, kw, 1, "dst"))
            return
        if q in ("shutil.copy", "shutil.copy2", "shutil.copyfile", "shutil.copytree", "shutil.copymode",
                 "shutil.copystat", "distutils.dir_util.copy_tree", "distutils.file_util.copy_file"):
            self.w(q + "()", A(args, kw, 1, "dst"))
            return
        if q == "shutil.make_archive":
            self.w(q + "()", A(args, kw, 0, "base_name"))
            return
        if q == "shutil.unpack_archive":
            d = A(args, kw, 1, "extract_dir")
            self.w(q + "()", d if d is not None else ("s", ".", True))
            return
        if q in ("fileinput.input", "fileinput.FileInput"):
            inp = kw.get("inplace")
            raw = [k for k in n.keywords if k.arg == "inplace"]
            if raw and not (isinstance(raw[0].value, self.ast.Constant) and not raw[0].value.value):
                files = A(args, kw, 0, "files")
                if isinstance(files, tuple) and files and files[0] == "l":
                    for f in files[1]:
                        self.w(q + "(inplace)", f)
                else:
                    self.w(q + "(inplace)", files)
            return
        if q in ("urllib.request.urlretrieve", "urllib.urlretrieve"):
            f = A(args, kw, 1, "filename")
            if f is not None:
                self.w(q + "()", f)
            return
        if q in ("tempfile.NamedTemporaryFile", "tempfile.TemporaryFile", "tempfile.mkstemp", "tempfile.mkdtemp",
                 "tempfile.TemporaryDirectory", "tempfile.SpooledTemporaryFile"):
            d = kw.get("dir")
            if d is None:
                pos = {"tempfile.mkstemp": 2, "tempfile.mkdtemp": 2}.get(q)
                d = args[pos] if pos is not None and len(args) > pos else None
            label = q + ("(dir=)" if d is not None else "() in the default temp folder")
            base = d if d is not None else self.tempdir_val()
            self.w(label, self.multi(lambda x: ("s", _join(x[1], NAME), True) if _isstr(x) and UNK not in x[1]
                                     else U, [base]))
            return
        if q in ("importlib.import_module", "__import__", "runpy.run_module", "importlib.__import__") and args:
            if _isstr(args[0]) and UNK not in args[0][1]:
                self._import(args[0][1], False)
            return
        if q == "runpy.run_path" and args:
            self._run_file(args[0], "runpy.run_path")
            return
        if q in ("importlib.util.spec_from_file_location", "importlib.machinery.SourceFileLoader",
                 "importlib.util.spec_from_loader") and len(args) > 1:
            self._run_file(args[1], "load")
            return
        if q == "os.chdir":
            p = A(args, kw, 0, "path")
            if _isstr(p):
                st, r = norm_path(p[1], self.cwd, self.g, self.ctx.wsl)
                self.cwd = r if st == "path" else None
            else:
                self.cwd = None
            return
        if q in ("os.system", "os.popen", "subprocess.getoutput", "subprocess.getstatusoutput", "os.startfile",
                 "asyncio.create_subprocess_shell", "commands.getoutput"):
            c = A(args, kw, 0, "cmd", "command")
            self.shell(c, None, None, self.ctx.stdin)
            return
        if q in ("subprocess.run", "subprocess.call", "subprocess.check_call", "subprocess.check_output",
                 "subprocess.Popen", "asyncio.create_subprocess_exec", "os.execv", "os.execve", "os.execvp",
                 "os.execvpe", "os.execl", "os.execlp", "os.execle", "os.execlpe", "os.spawnv", "os.spawnve",
                 "os.spawnvp", "os.spawnvpe", "os.spawnl", "os.spawnlp", "os.posix_spawn", "os.posix_spawnp",
                 "pty.spawn"):
            shell = any(k.arg == "shell" and not (isinstance(k.value, self.ast.Constant) and not k.value.value)
                        for k in n.keywords)
            cwd = kw.get("cwd")
            if q == "asyncio.create_subprocess_exec" or q.startswith(("os.execl", "os.spawnl")):
                skip = 2 if q.startswith("os.spawn") else (1 if q.startswith("os.exec") else 0)
                items = args[skip:]
                if q.startswith("os.exec"):
                    items = args[1:]
                c = ("l", items)
            elif q.startswith(("os.execv", "os.posix_spawn")):
                c = A(args, kw, 1, "argv")
            elif q.startswith("os.spawnv"):
                c = A(args, kw, 2, "args")
            else:
                c = A(args, kw, 0, "args")
            env = kw.get("env")
            if q.startswith(("os.execve", "os.execle", "os.spawnve", "os.spawnle", "os.execvpe", "os.spawnvpe")):
                env = args[-1] if args else U
            inp = self.ctx.stdin
            if "input" in kw:
                v = kw["input"]
                inp = _Stdin(self.input_text() if _isin(v) else v[1] if _isstr(v) else None)
            elif "stdin" in kw and not _isin(kw["stdin"]):
                inp = _Stdin(None)
            if shell or _isstr(c):
                self.shell(c, cwd, env, inp)
            else:
                self.argv_run(c, cwd, env, inp)
            return
        if q in ("exec", "eval", "compile", "builtins.exec"):
            c = A(args, kw, 0, "source")
            if isinstance(c, tuple) and c and c[0] == "src":
                if q != "compile":
                    self._run_file(("s", c[1], True), "exec")
                return
            if _isin(c) and q != "compile" and self.input_text():
                analyze_python(self.input_text(), self.ctx.child(depth=self.ctx.depth, cwd=self.cwd, stdin=None),
                               self.argv, self.script, self.label + " (code from stdin)")
            if _isstr(c) and UNK not in c[1]:
                analyze_python(c[1], self.ctx.child(depth=self.ctx.depth, cwd=self.cwd), self.argv, self.script,
                               self.label)
            return
        if q in ("numpy.save", "numpy.savetxt", "numpy.savez", "numpy.savez_compressed", "np.save", "np.savetxt"):
            self.w_heur(q + "()", A(args, kw, 0, "file", "fname"))
            return
        if meth:
            if meth in _PY_PATH_ANY:
                if not (q and q.split(".")[0] in ("os", "shutil", "ftplib", "self")):
                    self.w("." + meth + "()", recv)
                    if meth in ("symlink_to", "hardlink_to"):
                        pass
                return
            if meth in ("rename", "replace") and _isstr(recv) and recv[2] and len(args) + len(kw) == 1:
                self.w("." + meth + "()", recv)
                self.w("." + meth + "()", A(args, kw, 0, "target"))
                return
            if meth == "open" and _isstr(recv) and recv[2]:
                m = A(args, kw, 0, "mode")
                mode = m[1] if _isstr(m) and UNK not in m[1] else ("r" if m is None else "w")
                if re.search(r"[wax+]", mode):
                    self.w(".open()", recv)
                return
            if meth in _PY_SAVE:
                self.w_heur("." + meth + "()", A(args, kw, 0, "path", "fname", "path_or_buf", "filename", "file",
                                                  "excel_writer", "path_or_buffer"))
                return
            if meth == "extractall":
                d = A(args, kw, 0, "path")
                self.w(".extractall()", d if d is not None else ("s", ".", True))
                return

    def _child_ctx(self, cwd, env):
        """Context for a child process: the script's working directory and environment (its os.environ and
        os.putenv changes, or the env= mapping it passes)."""
        cctx = self.ctx.child(cwd=self.cwd)
        if _isstr(cwd):
            st, p = norm_path(cwd[1], self.cwd, self.g)
            cctx.cwd = p if st == "path" else None
        elif cwd is not None:
            cctx.cwd = None

        def vals(v):
            if _isstr(v):
                return [v[1] if NAME not in v[1] else UNK]
            if isinstance(v, tuple) and v and v[0] == "m" and all(_isstr(x) for x in v[1]):
                return [x[1] for x in v[1]]
            return [UNK]
        if env is not None:
            if isinstance(env, tuple) and env and env[0] == "d" and all(_isstr(k) for k, _ in env[1]):
                for nm in _PY_ENV_TEMP:
                    cctx.env[nm] = [UNK]  # not in the mapping: the child has no such variable
                for k, v in env[1]:
                    cctx.env[k[1].upper()] = vals(v)
            else:
                for nm in _PY_ENV_TEMP:
                    cctx.env[nm] = [UNK]
            return cctx
        if self.envall[0]:
            for nm in _PY_ENV_TEMP:
                cctx.env[nm] = [UNK]
        for k, v in list(self.envset.items()) + list(self.childenv.items()):
            cctx.env[k] = vals(v)
        return cctx

    def input_text(self):
        return self.ctx.stdin.text if self.ctx.stdin is not None else None

    def shell(self, c, cwd, env=None, inp=None):
        if not self.ctx.deeper():
            return
        if isinstance(c, tuple) and c and c[0] == "m":
            for x in c[1]:
                self.shell(x, cwd, env, inp)
            return
        if _isstr(c):
            cctx = self._child_ctx(cwd, env)
            cctx.stdin = inp
            run_bash_text(c[1], cctx)
            if _isin(c) and self.input_text():
                cctx = self._child_ctx(cwd, env)
                cctx.stdin = None
                run_bash_text(self.input_text(), cctx)
        elif isinstance(c, tuple) and c and c[0] == "l":
            self.argv_run(c, cwd, env, inp)

    def argv_run(self, c, cwd, env=None, inp=None):
        if not (isinstance(c, tuple) and c and c[0] == "l"):
            return
        if not self.ctx.deeper():
            return
        argvs = [[x[1] if _isstr(x) else UNK for x in c[1]]]
        if self.input_text() and any(_isin(x) for x in c[1]):
            argvs.append([self.input_text() if _isin(x) else a for x, a in zip(c[1], argvs[0])])
        for argv in argvs:
            cctx = self._child_ctx(cwd, env)
            cctx.stdin = inp
            dispatch(argv, cctx)

    # -- values
    def value(self, n, q, recv, meth, args, kw):
        A = self.arg
        a0 = A(args, kw, 0, "path", "a")
        if (meth and _isin(recv)) or q in ("input", "fileinput.input") or (q or "").startswith("sys.stdin."):
            return _IN
        if q in ("open", "io.open", "os.fdopen") and n.args and (
                (isinstance(n.args[0], self.ast.Constant) and n.args[0].value == 0) or
                (_isstr(a0) and a0[1] in _STDIN_PATHS)):
            return _IN
        if meth in ("read_text", "read_bytes") and _isstr(recv) and recv[1] in _STDIN_PATHS:
            return _IN
        if q == "compile" and _isin(a0 if a0 is not None else kw.get("source")):
            return _IN
        if meth in ("encode", "decode") and _isstr(recv):
            return recv
        if q in ("os.path.join", "posixpath.join", "ntpath.join"):
            return self.multi(lambda *xs: ("s", _pyjoin([x[1] if _isstr(x) else UNK for x in xs]), True), args) \
                if args else U
        if q in ("os.path.abspath", "os.path.normpath", "os.path.realpath", "os.path.normcase", "os.fspath",
                 "os.fsdecode", "str", "os.path.expanduser", "posixpath.normpath", "ntpath.normpath"):
            return a0 if _isstr(a0) or (isinstance(a0, tuple) and a0 and a0[0] == "m") else U
        if q == "os.path.expandvars" and _isstr(a0):
            return ("s", _expandvars(a0[1], self), a0[2])
        if q == "os.path.dirname":
            return self.multi(lambda x: ("s", _dirname(x[1]), True) if _isstr(x) else U, [a0])
        if q == "os.path.basename":
            return self.multi(lambda x: ("s", _basename(x[1]) if _isstr(x) and UNK not in _basename(x[1]) else NAME,
                                         False), [a0])
        if q == "os.path.split" and _isstr(a0):
            return ("l", [("s", _dirname(a0[1]), True), ("s", NAME, False)])
        if q == "os.path.splitext" and _isstr(a0):
            root = re.sub(r"\.[^./\\]*$", "", a0[1])
            return ("l", [("s", root, True), ("s", NAME, False)])
        if q in ("os.getcwd", "os.getcwdb", "Path.cwd", "pathlib.Path.cwd"):
            return ("s", self.cwd or UNK, True)
        if q in ("Path", "PurePath", "WindowsPath", "PosixPath", "PureWindowsPath", "PurePosixPath"):
            if not args:
                return ("s", ".", True)
            return self.multi(lambda *xs: ("s", _pyjoin([x[1] if _isstr(x) else UNK for x in xs]), True), args)
        if q in ("Path.home", "pathlib.Path.home"):
            return ("s", self.g.home_os, True)
        if q in ("tempfile.gettempdir", "tempfile.gettempdirb"):
            return self.tempdir_val()
        if q in ("tempfile.mkdtemp", "tempfile.mkstemp", "tempfile.NamedTemporaryFile", "tempfile.TemporaryFile",
                 "tempfile.TemporaryDirectory", "tempfile.SpooledTemporaryFile"):
            d = kw.get("dir")
            if d is None:
                d = self.tempdir_val()

            def made(dv):
                path = _join(dv[1] if _isstr(dv) else UNK, NAME)
                if q == "tempfile.mkdtemp":
                    return ("s", path, True)
                if q == "tempfile.mkstemp":
                    return ("l", [("o", "fd", path), ("s", path, True)])
                if q == "tempfile.TemporaryDirectory":
                    return ("o", "tmpdir", path)
                return ("o", "tmpfile", path)
            return self.multi(made, [d])
        if q in ("os.environ.get", "os.getenv", "os.environ.setdefault"):
            if _isstr(args[0] if args else None):
                return self.envget(args[0][1], args[1] if len(args) > 1 else None)
            return U
        if q in ("glob.glob", "glob.iglob"):
            pat = A(args, kw, 0, "pathname")
            if _isstr(pat):
                return ("l", [("s", _join(_glob_prefix(pat[1]), NAME), True)])
            return ("l", [U])
        if q == "os.listdir":
            return ("l", [("s", NAME, False)])
        if q == "os.scandir":
            b = a0[1] if _isstr(a0) else "."
            return ("l", [("o", "direntry", _join(b, NAME))])
        if q == "os.walk":
            b = a0[1] if _isstr(a0) else UNK
            return ("l", [("l", [("s", _join(b, NAME), True), ("l", [("s", NAME, False)]),
                                 ("l", [("s", NAME, False)])])])
        if q in ("open", "io.open", "codecs.open"):
            return ("o", "file", a0[1] if _isstr(a0) and UNK not in a0[1] else None)
        if q in ("importlib.import_module", "__import__", "runpy.run_module") and args and _isstr(args[0]):
            sub = self.modules.get(args[0][1])
            return ("mod", sub) if sub is not None else U
        if q == "dict" and not args and kw:
            return ("d", [(("s", k, False), v) for k, v in kw.items()])
        if meth == "read" and isinstance(recv, tuple) and recv and recv[0] == "o" and recv[1] == "file" and recv[2]:
            return ("src", recv[2])
        if meth == "read_text" and _isstr(recv) and UNK not in recv[1]:
            return ("src", recv[1])
        if q in ("sorted", "list", "reversed", "tuple", "set") and args:
            return args[0] if isinstance(args[0], tuple) and args[0] and args[0][0] == "l" else ("l", [self.elem(args[0])])
        if meth and isinstance(recv, tuple) and recv and recv[0] == "d":
            if meth == "items":
                return ("l", [("l", [k if k is not None else U, v]) for k, v in recv[1]])
            if meth == "values":
                return ("l", [v for _, v in recv[1]])
            if meth == "keys":
                return ("l", [k if k is not None else U for k, _ in recv[1]])
            if meth in ("get", "setdefault", "pop") and args:
                v = self._dget(recv, args[0])
                return v if v is not None else (args[1] if len(args) > 1 else U)
            if meth == "copy":
                return ("d", list(recv[1]))
            return U
        if meth and isinstance(recv, tuple) and recv and recv[0] == "l":
            if meth == "pop":
                return self.elem(recv)
            if meth == "copy":
                return ("l", list(recv[1]))
            return U
        if meth:
            if _isstr(recv):
                t = recv[1]
                if meth in ("resolve", "absolute", "expanduser", "as_posix", "__fspath__", "__str__", "strip",
                            "rstrip", "lstrip", "lower", "upper", "casefold", "expandvars"):
                    if meth in ("strip", "rstrip", "lstrip") and args:
                        return recv if not _isstr(args[0]) else ("s", getattr(t, meth)(args[0][1]), recv[2])
                    if meth in ("strip", "rstrip", "lstrip", "lower", "upper", "casefold"):
                        return ("s", getattr(t, meth)(), recv[2])
                    return ("s", t, True)
                if meth == "joinpath":
                    return self.multi(lambda *xs: ("s", _pyjoin([x[1] if _isstr(x) else UNK for x in xs]), True),
                                      [recv] + args)
                if meth in ("glob", "rglob", "iterdir"):
                    return ("l", [("s", _join(t, NAME), True)])
                if meth in ("with_suffix", "with_name", "with_stem"):
                    return ("s", _join(_dirname(t), NAME), True)
                if meth == "replace" and len(args) >= 2 and _isstr(args[0]) and _isstr(args[1]):
                    return ("s", t.replace(args[0][1], args[1][1]), recv[2])
                if meth in ("removeprefix", "removesuffix") and args and _isstr(args[0]):
                    return ("s", getattr(t, meth)(args[0][1]), recv[2])
                if meth == "format":
                    it = iter(args)

                    def rep(m):
                        k = m.group(1)
                        if k == "":
                            x = next(it, None)
                        elif k.isdigit():
                            x = args[int(k)] if int(k) < len(args) else None
                        else:
                            x = kw.get(k)
                        return x[1] if _isstr(x) else UNK
                    return ("s", re.sub(r"\{([^{}!:]*)(?:![rsa])?(?::[^{}]*)?\}", rep, t), recv[2])
                if meth == "join" and args and isinstance(args[0], tuple) and args[0] and args[0][0] == "l":
                    return ("s", t.join(x[1] if _isstr(x) else UNK for x in args[0][1]), False)
            if isinstance(recv, tuple) and recv and recv[0] == "o" and recv[1] == "environ" and meth == "get":
                if args and _isstr(args[0]):
                    return self.envget(args[0][1], args[1] if len(args) > 1 else None)
            if isinstance(recv, tuple) and recv and recv[0] == "m":
                return U
        return U


def _str_slice(text, lo_node, hi_node):
    lo = None if lo_node is None else _const_int(lo_node)
    hi = None if hi_node is None else _const_int(hi_node)
    if (lo_node is not None and lo is None) or (hi_node is not None and hi is None):
        return UNK
    k = min([text.find(c) for c in (UNK, NAME) if c in text] or [-1])
    if k < 0:
        return text[lo:hi]
    if (lo or 0) == 0 and hi is not None and 0 <= hi <= k:
        return text[:hi]
    if (lo or 0) == 0:
        return text[:k] + UNK
    return UNK


def _const_int(node):
    try:
        import ast
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant):
            return -node.operand.value
    except Exception:
        return None
    return None


def _pyjoin(parts):
    out = ""
    for t in parts:
        tt = t.replace("\\", "/")
        if tt.startswith("/") or _DRIVE.match(tt) or re.match(r"^[A-Za-z]:$", tt):
            out = t
        elif not out:
            out = t
        else:
            out = out.rstrip("/\\") + "/" + t
    return out


def _glob_prefix(pat):
    m = re.search(r"[*?\[]", pat)
    if not m:
        return _dirname(pat)
    head = pat[:m.start()]
    k = max(head.rfind("/"), head.rfind("\\"))
    return head[:k] if k > 0 else ("." if k < 0 else head[:1])


def _expandvars(s, py):
    def rep(m):
        nm = m.group(1) or m.group(2) or m.group(3)
        v = py.envget(nm, None)
        return v[1] if _isstr(v) else UNK
    return re.sub(r"\$\{(\w+)\}|\$(\w+)|%(\w+)%", rep, s)


# --------------------------------------------------------------------------------------------
# node / ruby / perl / php (careful scans)
# --------------------------------------------------------------------------------------------

_JS_DISTINCT = ("writeFileSync|writeFile|appendFileSync|appendFile|rmSync|unlinkSync|rmdirSync|mkdirSync|renameSync|"
                "copyFileSync|cpSync|createWriteStream|truncateSync|symlinkSync|linkSync|chmodSync|utimesSync|"
                "outputFileSync|outputFile|outputJsonSync|outputJson|writeJsonSync|writeJson|removeSync|emptyDirSync|"
                "ensureDirSync|ensureFileSync|moveSync|copySync|mkdtempSync|openSync")
_JS_GENERIC = ("rm|unlink|rmdir|mkdir|rename|copyFile|cp|truncate|symlink|link|chmod|utimes|open|mkdtemp|remove|"
               "move|copy|emptyDir|ensureDir|ensureFile")
_JS_CALL = re.compile(r"(?<![\w$])(" + _JS_DISTINCT +
                      r")\s*\(|(?<![\w$])(?:fs|fsp|fse|fsPromises|promises|fs\.promises|fsExtra)\s*\.\s*(" +
                      _JS_GENERIC + r")\s*\(|(?<![\w$])(Bun\.write|Deno\.(?:writeTextFile|writeFile|remove|mkdir|rename|"
                      r"copyFile|create|truncate|symlink|link|chmod|makeTempDir)(?:Sync)?)\s*\(")
_JS_EXEC = re.compile(r"(?<![\w$])(?:child_process\.|cp\.)?(execSync|exec|spawnSync|spawn|execFileSync|execFile)\s*\(")
_JS_TWO = {"renameSync": (0, 1), "rename": (0, 1), "copyFileSync": (1,), "copyFile": (1,), "cpSync": (1,), "cp": (1,),
           "symlinkSync": (1,), "symlink": (1,), "linkSync": (1,), "link": (1,), "moveSync": (0, 1), "move": (0, 1),
           "copySync": (1,), "copy": (1,), "Deno.rename": (0, 1), "Deno.renameSync": (0, 1), "Deno.copyFile": (1,),
           "Deno.copyFileSync": (1,), "Deno.symlink": (1,), "Deno.symlinkSync": (1,), "Deno.link": (1,)}


def _call_args(code, pos):
    """Split call arguments starting right after '('. Returns list of source strings."""
    args, cur, depth = [], [], 0
    i, n = pos, len(code)
    while i < n:
        c = code[i]
        if c in "'\"`":
            j = i + 1
            while j < n and code[j] != c:
                j += 2 if code[j] == "\\" else 1
            cur.append(code[i:j + 1])
            i = j + 1
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                args.append("".join(cur))
                return [a for a in args if a.strip() != ""] if args != [""] else []
            depth -= 1
        elif c == "," and depth == 0:
            args.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(c)
        i += 1
    args.append("".join(cur))
    return args


def _js_unescape(s):
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t", "r": "\r"}.get(m.group(1), m.group(1)), s)


def js_eval(e, code, ctx, argv, script, depth=0):
    e = e.strip()
    while e.startswith("await "):
        e = e[6:].strip()
    while e.startswith("(") and e.endswith(")") and _balanced(e[1:-1]):
        e = e[1:-1].strip()
    if depth > 5 or not e:
        return None
    m = re.fullmatch(r"'((?:\\.|[^'\\])*)'|\"((?:\\.|[^\"\\])*)\"", e, re.S)
    if m:
        return _js_unescape(m.group(1) if m.group(1) is not None else m.group(2))
    if e.startswith("`") and e.endswith("`"):
        body = e[1:-1]
        return re.sub(r"\$\{([^}]*)\}", lambda mm: js_eval(mm.group(1), code, ctx, argv, script, depth + 1) or UNK,
                      _js_unescape(body))
    m = re.fullmatch(r"(?:([A-Za-z_$][\w$]*)\s*\.\s*)?(join|resolve|normalize)\s*\((.*)\)", e, re.S)
    if m and (m.group(1) is None or _js_is_mod(m.group(1), "path", code)):
        parts = [js_eval(a, code, ctx, argv, script, depth + 1) for a in _call_args(m.group(3) + ")", 0)]
        return _pyjoin([p if p is not None else UNK for p in parts]) if parts else None
    m = re.fullmatch(r"(?:([A-Za-z_$][\w$]*)\s*\.\s*)?dirname\s*\((.*)\)", e, re.S)
    if m and (m.group(1) is None or _js_is_mod(m.group(1), "path", code)):
        v = js_eval(m.group(2), code, ctx, argv, script, depth + 1)
        return _dirname(v) if v is not None else None
    m = re.fullmatch(r"(?:([A-Za-z_$][\w$]*)\s*\.\s*|require\(\s*['\"](?:node:)?os['\"]\s*\)\s*\.\s*)?(tmpdir|homedir)\s*\(\s*\)", e)
    if m and (m.group(1) is None or _js_is_mod(m.group(1), "os", code)):
        if m.group(2) == "homedir":
            return ctx.g.home_os
        # Node on Windows: TEMP, else TMP, else %SystemRoot%\temp
        for nm in ("TEMP", "TMP"):
            v = _js_env(nm, code, ctx, argv, script, depth)
            if v:
                return v
        return ctx.g.temp_os
    m = re.fullmatch(r"(?:[A-Za-z_$][\w$.]*\s*\.\s*)?mkdtempSync\s*\((.*)\)", e, re.S)
    if m:
        # mkdtempSync(prefix) creates and returns prefix + six random characters.
        args = _call_args(m.group(1) + ")", 0)
        v = js_eval(args[0], code, ctx, argv, script, depth + 1) if args else None
        return v + NAME if v is not None else None
    if re.fullmatch(r"process\s*\.\s*cwd\s*\(\s*\)", e):
        return ctx.cwd or UNK
    if e == "__dirname":
        return _dirname(script) if script else (ctx.cwd or UNK)
    if e == "__filename":
        return script or UNK
    m = re.fullmatch(r"process\s*\.\s*env\s*(?:\.\s*(\w+)|\[\s*['\"](\w+)['\"]\s*\])", e)
    if m:
        nm = (m.group(1) or m.group(2)).upper()
        v = _js_env(nm, code, ctx, argv, script, depth)
        if v is not None:
            return v
        if nm in ("TEMP", "TMP"):
            return ctx.g.temp_os
        if nm in ("HOME", "USERPROFILE"):
            return ctx.g.home_os
        return UNK
    m = re.fullmatch(r"process\s*\.\s*argv\s*\[\s*(\d+)\s*\]", e)
    if m:
        k = int(m.group(1))
        return argv[k] if k < len(argv) else UNK
    parts = _split_top(e, "+")
    if len(parts) > 1:
        return "".join((js_eval(p, code, ctx, argv, script, depth + 1) or UNK) for p in parts)
    if re.fullmatch(r"[A-Za-z_$][\w$]*", e):
        decl = list(re.finditer(r"(?:const|let|var)\s+" + re.escape(e) + r"\s*=\s*", code))
        if decl:
            if len(decl) > 1 or _js_rebound(e, code):
                return None
            rhs = _until_stmt_end(code, decl[0].end())
            return js_eval(rhs, code, ctx, argv, script, depth + 1)
    return None


def _js_rebound(name, code):
    """True when a JS name is assigned after its declaration or is also bound as a parameter, loop
    variable or destructuring target somewhere, so one declaration does not give its value."""
    q = re.escape(name)
    assigns = len(re.findall(r"(?<![\w$.])" + q + r"\s*(?:[-+*/%]|\?\?|\|\||&&)?=(?![=>])", code))
    if assigns > 1 or re.search(r"(?<![\w$.])" + q + r"\s*(?:\+\+|--)|(?:\+\+|--)\s*" + q + r"(?![\w$])", code):
        return True
    inparen = r"\([^()]*(?<![\w$.])" + q + r"(?![\w$])[^()]*\)"
    if re.search(r"\bfunction\b[^(]*" + inparen, code) or re.search(inparen + r"\s*=>", code):
        return True
    if re.search(r"(?<![\w$.])" + q + r"\s*=>", code) or re.search(r"\bcatch\s*\(\s*" + q + r"\s*\)", code):
        return True
    for mm in re.finditer(r"(?<![\w$.])([A-Za-z_$][\w$]*)\s*" + inparen + r"\s*\{", code):
        if mm.group(1) not in ("if", "for", "while", "switch", "catch", "function", "with"):
            return True
    if re.search(r"\bfor\s*\(\s*(?:const|let|var)?\s*" + q + r"\s+(?:of|in)\b", code):
        return True
    if re.search(r"(?:const|let|var)\s*[\[{][^=;]*(?<![\w$.])" + q + r"(?![\w$])[^=;]*[\]}]\s*=", code):
        return True
    return False


_JS_ENV_SET = re.compile(r"process\s*\.\s*env\s*(?:\.\s*([A-Za-z_]\w*)|\[\s*(['\"])(\w+)\2\s*\])\s*=(?!=)")
_JS_ENV_ANY = re.compile(r"process\s*\.\s*env\s*\[(?!\s*['\"]\w+['\"]\s*\])|Object\s*\.\s*assign\s*\(\s*process\s*\.\s*env"
                         r"|delete\s+process\s*\.\s*env|process\s*\.\s*env\s*=(?!=)")


def _js_env(nm, code, ctx, argv, script, depth):
    """process.env[nm] as the script sees it: its own assignments (the assigned value, or unknown), then the
    shell's assignments for this command, then the inherited environment. None when not set."""
    if _JS_ENV_ANY.search(code):
        return UNK
    vals = []
    for m in _JS_ENV_SET.finditer(code):
        if (m.group(1) or m.group(3)).upper() == nm:
            v = js_eval(_until_stmt_end(code, m.end()), code, ctx, argv, script, depth + 1)
            vals.append(v if v is not None else UNK)
    if vals:
        return vals[0] if len(set(vals)) == 1 else UNK
    sv = _shell_env(ctx, nm)
    if sv is not None:
        return sv[0] if len(sv) == 1 else UNK
    return os.environ.get(nm)


def _balanced(s):
    d = 0
    for c in s:
        if c == "(":
            d += 1
        elif c == ")":
            d -= 1
            if d < 0:
                return False
    return d == 0


def _split_top(e, sep):
    parts, cur, depth, q = [], [], 0, None
    for c in e:
        if q:
            cur.append(c)
            if c == q:
                q = None
            continue
        if c in "'\"`":
            q = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == sep and depth == 0:
            parts.append("".join(cur))
            cur = []
            continue
        cur.append(c)
    parts.append("".join(cur))
    return parts


def _until_stmt_end(code, pos):
    depth, q = 0, None
    i, n = pos, len(code)
    while i < n:
        c = code[i]
        if q:
            if c == "\\":
                i += 2
                continue
            if c == q:
                q = None
        elif c in "'\"`":
            q = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth <= 0 and c in ";\n":
            break
        i += 1
    return code[pos:i]


def _js_is_mod(name, mod, code):
    """True when name is the module itself or bound to require('<mod>') / an import of it."""
    if name == mod:
        return True
    q = r"['\"](?:node:)?" + mod + r"['\"]"
    return bool(re.search(r"(?<![\w$.])" + re.escape(name) + r"\s*=\s*require\(\s*" + q + r"\s*\)", code) or
                re.search(r"\bimport\s+(?:\*\s+as\s+)?" + re.escape(name) + r"\s+from\s+" + q, code))


def _js_block_end(code, i):
    """Index just past the brace block that starts at code[i] == '{'."""
    depth, q = 0, None
    n = len(code)
    while i < n:
        c = code[i]
        if q:
            if c == "\\":
                i += 2
                continue
            if c == q:
                q = None
        elif c in "'\"`":
            q = c
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def _js_params(s):
    return [p.split("=", 1)[0].strip() for p in _split_top(s, ",") if p.strip()]


def _js_array_items(src, code):
    """Element sources of an array literal, or of a const/let/var bound to one."""
    src = src.strip()
    if re.fullmatch(r"[A-Za-z_$][\w$]*", src):
        m = re.search(r"(?:const|let|var)\s+" + re.escape(src) + r"\s*=\s*(?=\[)", code)
        if not m:
            return None
        src = _until_stmt_end(code, m.end()).strip()
    if src.startswith("[") and src.endswith("]") and _balanced(src[1:-1]):
        return [x for x in _split_top(src[1:-1], ",") if x.strip()]
    return None


def _js_bindings(name, code, pos):
    """Source expressions a name can take at code position pos: the arguments passed for it when it is a
    parameter of an enclosing function or arrow, or the elements when it is a for-of or forEach variable
    over an array literal. Empty when none of these simple forms applies."""
    out = []
    for m in re.finditer(r"\bfunction\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)\s*\{|"
                         r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?"
                         r"(?:\(([^)]*)\)|([A-Za-z_$][\w$]*))\s*=>\s*", code):
        fname = m.group(1) or m.group(3)
        params = _js_params(m.group(2) if m.group(1) else (m.group(4) or m.group(5) or ""))
        if name not in params:
            continue
        if m.group(1) or code[m.end():m.end() + 1] == "{":
            end = _js_block_end(code, m.end() - 1 if m.group(1) else m.end())
        else:
            end = m.end() + len(_until_stmt_end(code, m.end()))
        if not (m.start() <= pos < end):
            continue
        k = params.index(name)
        for c in re.finditer(r"(?<![\w$.])" + re.escape(fname) + r"\s*\(", code):
            if m.start() <= c.start() < m.end():
                continue
            args = _call_args(code, c.end())
            if k < len(args):
                out.append(args[k])
    for m in re.finditer(r"\bfor\s*\(\s*(?:const|let|var)?\s*([A-Za-z_$][\w$]*)\s+of\s+", code):
        if m.group(1) != name or m.start() > pos:
            continue
        items = _js_array_items(_call_args(code, m.end())[0] if _call_args(code, m.end()) else "", code)
        out.extend(items or [])
    for m in re.finditer(r"(\[[^\]]*\]|[A-Za-z_$][\w$]*)\s*\.\s*(?:forEach|map)\s*\(\s*(?:async\s*)?"
                         r"(?:\(\s*([A-Za-z_$][\w$]*)[^)]*\)|([A-Za-z_$][\w$]*))\s*=>", code):
        if (m.group(2) or m.group(3)) != name or m.start() > pos:
            continue
        out.extend(_js_array_items(m.group(1), code) or [])
    return out


_JS_NOT_VARS = {"require", "process", "path", "fs", "os", "JSON", "Math", "Object", "Array", "String", "Number",
                "Buffer", "console", "await", "new", "typeof", "true", "false", "null", "undefined", "this",
                "__dirname", "__filename", "Deno", "Bun", "import", "fsp", "fse"}


def _js_values(e, code, pos, ctx, argv, script, depth=0):
    """Possible values of a JS expression at code position pos (None for an unknown one)."""
    v = js_eval(e, code, ctx, argv, script)
    if v is not None or depth > 2:
        return [v]
    names = []
    for m in re.finditer(r"(?<![\w$.'\"`])[A-Za-z_$][\w$]*(?![\w$'\"`])", e):
        nm = m.group(0)
        if nm not in _JS_NOT_VARS and nm not in names and not re.search(
                r"(?:const|let|var)\s+" + re.escape(nm) + r"\s*=", code):
            names.append(nm)
    for nm in names:
        srcs = _js_bindings(nm, code, pos)
        if not srcs:
            continue
        if len(srcs) > VALUE_CAP:
            return [None]
        out = []
        for s in srcs:
            sub = re.sub(r"(?<![\w$.])" + re.escape(nm) + r"(?![\w$])", lambda _m: "(" + s.strip() + ")", e)
            out.extend(_js_values(sub, code, pos, ctx, argv, script, depth + 1))
        out = list(dict.fromkeys(out))
        return out if 0 < len(out) <= VALUE_CAP else [None]
    return [None]


_JS_FS = r"(?:fs|fsp|fse|fsPromises|promises|fsExtra|fs\s*\.\s*promises)"
_JS_WVAL = re.compile(r"(?<![\w$])(?:" + _JS_FS + r"\s*\.\s*)?(" + _JS_DISTINCT + r")(?![\w$])(?!\s*\()|(?<![\w$])"
                      + _JS_FS + r"\s*\.\s*(" + _JS_GENERIC + r")(?![\w$])(?!\s*\()")
_JS_REQ = re.compile(r"(?<![\w$.])(?:require|import)\s*\(\s*(['\"])([^'\"]+)\1\s*\)|\bimport\s+(?:[\w$*{}\s,]+?\s+from\s+)?"
                     r"(['\"])([^'\"]+)\3")


def _js_blank_strings(code):
    """The code with string and comment contents blanked (same length), so names inside them do not match."""
    out = list(code)
    i, n = 0, len(code)
    while i < n:
        c = code[i]
        if c in "'\"`":
            j = i + 1
            while j < n and code[j] != c:
                j += 2 if code[j] == "\\" else 1
            for k in range(i + 1, min(j, n)):
                out[k] = " "
            i = j + 1
            continue
        if code.startswith("//", i):
            j = code.find("\n", i)
            j = n if j < 0 else j
            for k in range(i, j):
                out[k] = " "
            i = j
            continue
        if code.startswith("/*", i):
            j = code.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                out[k] = " "
            i = j
            continue
        i += 1
    return "".join(out)


def _js_destructure_list(code, pos):
    """True when pos is inside the braces of const {...} = / import {...} from (a shorthand name list)."""
    depth = 0
    i = pos - 1
    while i >= 0:
        c = code[i]
        if c == "}":
            depth += 1
        elif c == "{":
            if depth == 0:
                return bool(re.search(r"(?:\b(?:const|let|var)|\bimport)\s*$", code[:i]))
            depth -= 1
        elif c in ";()":
            return False
        i -= 1
    return False


def _js_follow(code, ctx, argv, script, label):
    """Scan local files the code loads with require('./x') or import ... from './x'."""
    base = _dirname(script) if script else ctx.cwd
    for m in _JS_REQ.finditer(code):
        spec = m.group(2) or m.group(4)
        if not spec or not (spec.startswith((".", "/")) or re.match(r"^[A-Za-z]:[\\/]", spec)):
            continue
        for cand in (spec, spec + ".js", spec + ".cjs", spec + ".mjs", spec + ".ts", spec + "/index.js"):
            st, p = norm_path(_native_path(cand, base) if not cand.startswith(".") else cand, base, ctx.g, ctx.wsl)
            if st != "path" or not (p in ctx.g.created or (ctx.g.allowed(p) and _read_file(ctx.g, p) is not None)):
                continue
            key = (p, _frozen(ctx.argv)) + _scan_state(ctx)
            if key in ctx.g.jsloaded:
                break
            if len({k[0] for k in ctx.g.jsloaded} | {p}) > MAX_IMPORTS:
                ctx.g.add("unresolved", label + " require " + show(spec), "more than %d local files to follow" % MAX_IMPORTS)
                return
            ctx.g.jsloaded.add(key)
            content = _script_content(ctx.g, p)
            if content is not None:
                scan_js(content, ctx.child(script=p), ["node", p], p, label + " (require " + show(spec) + ")")
            break


_JS_STDIN = re.compile(r"(?:[\w$]+\s*\.\s*)*readFileSync\s*\(\s*(?:0|(['\"])/dev/stdin\1|process\s*\.\s*stdin\s*\.\s*fd)\s*[,)]")


def _js_isin(e, code, depth=0):
    """True for readFileSync(0) with any methods called on it, and for a variable set to that once."""
    e = e.strip()
    if _JS_STDIN.match(e):
        return True
    m = re.match(r"([A-Za-z_$][\w$]*)\s*(?:\.\s*(?:toString|trim|trimEnd)\s*\([^()]*\)\s*)*$", e)
    if not m or depth > 3:
        return False
    decl = list(re.finditer(r"(?:const|let|var)\s+" + re.escape(m.group(1)) + r"\s*=\s*", code))
    return len(decl) == 1 and _js_isin(_until_stmt_end(code, decl[0].end()), code, depth + 1)


def _js_child_input(rest, code, ctx, argv, script):
    """Standard input of a child process: the parent's with stdio "inherit", the input option, else none."""
    for a in rest:
        a = a.strip()
        if not (a.startswith("{") and a.endswith("}")):
            continue
        for item in _split_top(a[1:-1], ","):
            k, _, v = item.partition(":")
            if k.strip().strip("'\"") == "input":
                return ctx.stdin if _js_isin(v, code) else _Stdin(js_eval(v, code, ctx, argv, script))
        if "inherit" in a:
            return ctx.stdin
    return None


def scan_js(code, ctx, argv, script, label):
    if _too_big(code, ctx):
        return
    _reads_input(code, ctx)
    if not code or not ctx.deeper():
        return
    code = re.sub(r"\[\s*(['\"])([A-Za-z_$][\w$]*)\1\s*\]", r".\2", code)   # fs['writeFileSync'] is fs.writeFileSync
    blank = _js_blank_strings(code)
    for m in _JS_WVAL.finditer(blank):
        nm = m.group(1) or m.group(2)
        tail = blank[m.end():m.end() + 8]
        if _js_destructure_list(blank, m.start()) and not re.match(r"\s*(?::|as\b)", tail):
            continue
        ctx.unresolved("%s %s" % (label, nm), "write function used as a value (target not followed)")
    _js_follow(code, ctx, argv, script, label)
    for m in _JS_CALL.finditer(code):
        ctx.g.tick()
        fn = m.group(1) or m.group(2) or m.group(3)
        args = _call_args(code, m.end())
        if fn in ("openSync", "open"):
            fl = args[1] if len(args) > 1 else ""
            fv = js_eval(fl, code, ctx, argv, script) if fl else "r"
            if fv is not None and not re.search(r"[wa+]", fv) and not re.search(r"O_(WRONLY|RDWR|CREAT)", fl):
                continue
        idxs = _JS_TWO.get(fn, (0,))
        for k in idxs:
            if k < len(args):
                for v in _js_values(args[k], code, m.start(), ctx, argv, script):
                    if fn in ("mkdtempSync", "mkdtemp", "Deno.makeTempDir") and v is not None:
                        v = v + NAME
                    if v is None:
                        ctx.unresolved("%s %s()" % (label, fn), "target computed at runtime")
                    else:
                        ctx.write("%s %s()" % (label, fn), v, native=True)
    for m in _JS_EXEC.finditer(code):
        args = _call_args(code, m.end())
        if not args:
            continue
        first = js_eval(args[0], code, ctx, argv, script)
        if first is None and _js_isin(args[0], code) and ctx.stdin is not None and ctx.stdin.text:
            run_bash_text(ctx.stdin.text, ctx.child(stdin=None))
        if first is None:
            continue
        inp = _js_child_input(args[1:], code, ctx, argv, script)
        if m.group(1).startswith(("spawn", "execFile")) and len(args) > 1 and args[1].strip().startswith("["):
            items = _split_top(args[1].strip()[1:-1], ",")
            sub = [first] + [js_eval(x, code, ctx, argv, script) or UNK for x in items if x.strip()]
            dispatch(sub, ctx.child(stdin=inp))
        else:
            run_bash_text(first, ctx.child(stdin=inp))


def _simple_eval(e, code, ctx, argv, lang, depth=0):
    e = e.strip().rstrip(")").strip() if e.count(")") > e.count("(") else e.strip()
    if depth > 4 or not e:
        return None
    m = re.fullmatch(r"'((?:\\.|[^'\\])*)'", e, re.S)
    if m:
        return m.group(1).replace("\\'", "'").replace("\\\\", "\\")
    m = re.fullmatch(r"\"((?:\\.|[^\"\\])*)\"", e, re.S)
    if m:
        body = m.group(1)

        def interp(mm):
            nm = mm.group(1) or mm.group(2)
            v = _simple_var(nm, code, ctx, argv, lang, depth + 1)
            return v if v is not None else UNK
        if lang == "ruby":
            body = re.sub(r"#\{(\w+)\}()", interp, body)
        else:
            body = re.sub(r"\$\{?(\w+)\}?()", interp, body)
        return _js_unescape(body)
    if lang == "perl":
        m = re.fullmatch(r"\$ARGV\[(\d+)\]", e)
        if m:
            k = int(m.group(1)) + 1
            return argv[k] if k < len(argv) else UNK
        m = re.fullmatch(r"\$ENV\{\s*['\"]?(\w+)['\"]?\s*\}", e)
        if m:
            return _env_simple(m.group(1), ctx)
        m = re.fullmatch(r"\$(\w+)", e)
        if m:
            return _simple_var(m.group(1), code, ctx, argv, lang, depth + 1)
    if lang == "ruby":
        m = re.fullmatch(r"ARGV\[(\d+)\]", e)
        if m:
            k = int(m.group(1)) + 1
            return argv[k] if k < len(argv) else UNK
        m = re.fullmatch(r"ENV\[\s*['\"](\w+)['\"]\s*\]", e)
        if m:
            return _env_simple(m.group(1), ctx)
        if re.fullmatch(r"Dir\.tmpdir", e):
            return ctx.g.temp_os
        m = re.fullmatch(r"File\.join\((.*)\)", e, re.S)
        if m:
            return _pyjoin([_simple_eval(a, code, ctx, argv, lang, depth + 1) or UNK for a in _split_top(m.group(1), ",")])
        if re.fullmatch(r"[a-z_]\w*", e):
            return _simple_var(e, code, ctx, argv, lang, depth + 1)
    if lang == "php":
        m = re.fullmatch(r"\$argv\[(\d+)\]", e)
        if m:
            k = int(m.group(1))
            return argv[k] if k < len(argv) else UNK
        if re.fullmatch(r"sys_get_temp_dir\(\s*\)", e):
            return ctx.g.temp_os
        m = re.fullmatch(r"\$(\w+)", e)
        if m:
            return _simple_var(m.group(1), code, ctx, argv, lang, depth + 1)
    parts = _split_top(e, "." if lang in ("perl", "php") else "+")
    if len(parts) > 1:
        return "".join(_simple_eval(p, code, ctx, argv, lang, depth + 1) or UNK for p in parts)
    return None


def _env_simple(nm, ctx):
    nm = nm.upper()
    if nm in _PY_ENV_TEMP:
        return ctx.g.temp_os
    if nm in ("HOME", "USERPROFILE"):
        return ctx.g.home_os
    return os.environ.get(nm, UNK)


def _simple_var(nm, code, ctx, argv, lang, depth):
    if lang == "perl":
        pat = r"(?:my\s+|our\s+|local\s+)?\$" + re.escape(nm) + r"\s*=\s*"
    elif lang == "php":
        pat = r"\$" + re.escape(nm) + r"\s*=\s*"
    else:
        pat = r"(?<![\w.])" + re.escape(nm) + r"\s*=\s*(?!=)"
    m = re.search(pat, code)
    if not m:
        return None
    return _simple_eval(_until_stmt_end(code, m.end()), code, ctx, argv, lang, depth)


def _scan_rules(code, ctx, argv, lang, label, rules, shell_re):
    if not code or not ctx.deeper():
        return
    for rx, idxs in rules:
        for m in rx.finditer(code):
            ctx.g.tick()
            args = _split_top(m.group("args"), ",") if "args" in rx.groupindex else []
            for k in idxs:
                src = args[k] if (k >= 0 and k < len(args)) else (args[k] if k < 0 and args else None)
                if src is None:
                    continue
                v = _simple_eval(src, code, ctx, argv, lang)
                kind = "%s %s" % (label, m.group("fn"))
                if v is None:
                    ctx.unresolved(kind, "target computed at runtime")
                else:
                    ctx.write(kind, v)
    for m in shell_re.finditer(code):
        cmd = m.group("cmd")
        if cmd and ctx.deeper():
            run_bash_text(cmd, ctx.child())


_PERL_RULES = [
    (re.compile(r"\bopen\s*\(?\s*(?:my\s+)?[\$\w:]+\s*,\s*(?P<q>['\"])\s*(?P<fn>\+?>{1,2}|\+<)\s*(?P<path>[^'\"]+)(?P=q)"), ()),
    (re.compile(r"\b(?P<fn>unlink|rmdir|mkdir|truncate|rmtree|remove_tree|mkpath|make_path)\b\s*\(?(?P<args>[^;)\n]*)"), (0,)),
    (re.compile(r"\b(?P<fn>chmod|chown|utime)\b\s*\(?(?P<args>[^;)\n]*)"), (-1,)),
    (re.compile(r"\b(?P<fn>rename|symlink|link)\b\s*\(?(?P<args>[^;)\n]*)"), (0, 1)),
    (re.compile(r"\b(?P<fn>write_file|append_file|overwrite_file|edit_file|edit_file_lines|write_text|write_binary)"
                r"\b\s*\(?(?P<args>[^;)\n]*)"), (0,)),
]


def scan_perl(code, ctx, argv, label):
    if _too_big(code, ctx):
        return
    if not code:
        return
    _scan_rules(code, ctx, argv, "perl", label, _PERL_RULES[1:], re.compile(r"\b(?:system|exec)\s*\(?\s*(?P<q>['\"])(?P<cmd>.*?)(?P=q)"))
    for m in _PERL_RULES[0][0].finditer(code):
        v = m.group("path").strip()
        ctx.write("%s open %s" % (label, m.group("fn")), _simple_eval('"%s"' % v, code, ctx, argv, "perl") or UNK)
    for m in re.finditer(r"\bopen\s*\(?\s*(?:my\s+)?[\$\w:]+\s*,\s*(['\"])(\+?>{1,2}|\+<)\1\s*,\s*([^;)\n]+)", code):
        v = _simple_eval(m.group(3), code, ctx, argv, "perl")
        if v is None:
            ctx.unresolved("%s open %s" % (label, m.group(2)), "target computed at runtime")
        else:
            ctx.write("%s open %s" % (label, m.group(2)), v)
    for m in re.finditer(r"\b(tempfile|tempdir|File::Temp\s*->\s*(?:new|newdir))\b\s*(?:\(([^;]*))?", code):
        # File::Temp: DIR => ... when given, else File::Spec->tmpdir (TMPDIR, then TEMP, then TMP)
        d = re.search(r"\bDIR\s*=>\s*([^,)]+)", m.group(2) or "")
        if d:
            v = _simple_eval(d.group(1), code, ctx, argv, "perl")
            ctx.write("%s File::Temp" % label, _join(v, NAME)) if v is not None else \
                ctx.unresolved("%s File::Temp" % label, "directory computed at runtime")
            continue
        cands = []
        for nm in ("TMPDIR", "TEMP", "TMP"):
            sv = _shell_env(ctx, nm)
            if sv is not None:
                cands.append(sv[0] if len(sv) == 1 else UNK)
            elif os.environ.get(nm):
                cands.append(os.environ[nm])
        for t in _tmp_chain(cands + _tmp_fallbacks(ctx.g, ctx.cwd), ctx.g, ctx.cwd):
            ctx.write("%s File::Temp" % label, _join(_native_path(t, ctx.cwd) if t.startswith("/temp") else t, NAME))
    if re.search(r"\$\^I\s*=", code):
        # In-place edit: the files are the arguments, or whatever the code puts into @ARGV.
        lists = list(re.finditer(r"(?:@ARGV\s*=|\b(?:push|unshift)\s*\(?\s*@ARGV\s*,)\s*([^;]*)", code))
        for m in lists:
            body = m.group(1).strip()
            qw = re.fullmatch(r"\(?\s*qw\s*[(\[{/](.*?)[)\]}/]\s*\)?", body, re.S)
            items = qw.group(1).split() if qw else _split_top(body.strip("() \t"), ",")
            for it in items:
                v = it if qw else _simple_eval(it, code, ctx, argv, "perl")
                if v is None:
                    ctx.unresolved("%s $^I" % label, "in-place file list computed at runtime")
                else:
                    ctx.write("%s $^I (in-place edit)" % label, v)
        if re.search(r"@ARGV", code) and not lists and re.search(r"\b(?:shift|pop|splice)\b[^;]*@ARGV", code):
            ctx.unresolved("%s $^I" % label, "in-place file list computed at runtime")
        for a in argv[1:]:
            ctx.write("%s $^I (in-place edit)" % label, a)
    if "File::Copy" in code:
        for m in re.finditer(r"\b(copy|move|cp|mv)\s*\(\s*([^;\n]*)\)", code):
            args = _split_top(m.group(2), ",")
            for k in ((0, 1) if m.group(1) in ("move", "mv") else (1,)):
                if k < len(args):
                    v = _simple_eval(args[k], code, ctx, argv, "perl")
                    ctx.write("%s %s" % (label, m.group(1)), v) if v is not None else \
                        ctx.unresolved("%s %s" % (label, m.group(1)), "target computed at runtime")
    for m in re.finditer(r"`([^`]*)`|\bqx\s*[({/]([^)}/]*)[)}/]", code):
        cmd = m.group(1) or m.group(2)
        if cmd and ctx.deeper():
            run_bash_text(cmd, ctx.child())


_RUBY_RULES = [
    (re.compile(r"\b(?P<fn>File\.(?:write|binwrite|delete|unlink|truncate)|IO\.(?:write|binwrite)|Dir\.(?:mkdir|rmdir|delete|unlink)|"
                r"FileUtils\.(?:rm|rm_r|rm_rf|rm_f|rmdir|remove|remove_dir|remove_entry|remove_file|mkdir|mkdir_p|makedirs|touch))"
                r"\s*\(?(?P<args>[^)\n]*)"), (0,)),
    (re.compile(r"\b(?P<fn>File\.(?:rename)|FileUtils\.(?:mv|move))\s*\(?(?P<args>[^)\n]*)"), (0, 1)),
    (re.compile(r"\b(?P<fn>File\.(?:symlink|link)|FileUtils\.(?:cp|copy|cp_r|ln|ln_s|ln_sf|install))\s*\(?(?P<args>[^)\n]*)"), (1,)),
    (re.compile(r"\b(?P<fn>File\.chmod|FileUtils\.(?:chmod|chmod_R|chown))\s*\(?(?P<args>[^)\n]*)"), (-1,)),
]


def scan_ruby(code, ctx, argv, label):
    if _too_big(code, ctx):
        return
    if not code:
        return
    _scan_rules(code, ctx, argv, "ruby", label, _RUBY_RULES,
                re.compile(r"\bsystem\s*\(?\s*(?P<q>['\"])(?P<cmd>.*?)(?P=q)"))
    for m in re.finditer(r"\b(?:File|IO)\.open\s*\(\s*([^,]+),\s*(['\"])([wa][^'\"]*|r\+[^'\"]*)\2", code):
        v = _simple_eval(m.group(1), code, ctx, argv, "ruby")
        ctx.write(label + " File.open", v) if v is not None else ctx.unresolved(label + " File.open", "target computed at runtime")
    for m in re.finditer(r"`([^`]*)`|%x\(([^)]*)\)", code):
        cmd = m.group(1) or m.group(2)
        if cmd and ctx.deeper():
            run_bash_text(cmd, ctx.child())


_PHP_RULES = [
    (re.compile(r"\b(?P<fn>file_put_contents|unlink|rmdir|mkdir|touch|chmod|chown|tempnam)\s*\((?P<args>[^;]*)\)"), (0,)),
    (re.compile(r"\b(?P<fn>rename)\s*\((?P<args>[^;]*)\)"), (0, 1)),
    (re.compile(r"\b(?P<fn>copy|symlink|link)\s*\((?P<args>[^;]*)\)"), (1,)),
]


def scan_php(code, ctx, argv, label):
    if _too_big(code, ctx):
        return
    if not code:
        return
    _scan_rules(code, ctx, argv, "php", label, _PHP_RULES,
                re.compile(r"\b(?:system|exec|shell_exec|passthru)\s*\(\s*(?P<q>['\"])(?P<cmd>.*?)(?P=q)"))
    for m in re.finditer(r"\bfopen\s*\(\s*([^,]+),\s*(['\"])([waxc][^'\"]*|r\+[^'\"]*)\2", code):
        v = _simple_eval(m.group(1), code, ctx, argv, "php")
        ctx.write(label + " fopen", v) if v is not None else ctx.unresolved(label + " fopen", "target computed at runtime")


# --------------------------------------------------------------------------------------------
# Entry points
# --------------------------------------------------------------------------------------------

def analyze(tool, command, cwd, scratch, deadline=None):
    """Return the findings list for one command (used by main and by tests)."""
    import warnings
    g = G(scratch, deadline if deadline is not None else time.monotonic() + TIME_BUDGET_S)
    g.top = command   # the command text itself (exempt from the code size rule; see _too_big)
    st, c = norm_path(cwd, None, g) if cwd else ("unknown", None)
    ctx = Ctx(g, c if st == "path" else None, "ps" if tool == "PowerShell" else "bash")
    ctx.native = tool == "PowerShell"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            if tool == "PowerShell":
                analyze_ps(command, ctx)
            else:
                run_bash_text(command, ctx)
        except _Stop:
            pass
    return g


def _clip(s, n=300):
    s = str(s)
    return s if len(s) <= n else s[:n - 3] + "..."


def _message(g):
    sp = g.scratch_os or g.temp_os
    lines = ["verifier write guard blocked this command:"]
    for status, kind, display, resolved in g.findings[:4]:
        kind, display = _clip(kind), _clip(display)
        resolved = _clip(resolved) if isinstance(resolved, str) else resolved
        if status == "outside":
            if resolved and resolved != display and "/" in str(resolved):
                lines.append("- %s -> %s (resolves to %s, outside the allowed temp locations)" % (kind, display, resolved))
            else:
                lines.append("- %s -> %s (outside the allowed temp locations)" % (kind, display))
        elif status == "big":
            lines.append("- %s %s is larger than %d KiB, too large to analyze" % (kind, display, MAX_SCRIPT_BYTES >> 10))
        elif status == "git":
            spf = sp.replace("\\", "/")
            lines.append("- %s changes repository state in %s. Only read-only git runs outside temp. To look at an "
                         "old revision, extract it into the scratchpad: git archive <rev> | tar -x -C \"%s/old\" "
                         "(mkdir it first). To try a change, clone into the scratchpad (git clone <repo> "
                         "\"%s/clone\") and work there." % (kind, display, spf, spf))
        else:
            lines.append("- %s -> %s (the guard could not tell where this writes)" % (kind, display))
    if any(isinstance(f[3], str) and re.match(r"^[a-z]:/tmp(?:/|$)", f[3]) for f in g.findings[:4]):
        lines.append("In Python, Node and PowerShell code /tmp means C:\\tmp, not the temp folder (only bash maps "
                     "/tmp there). Use $TEMP (os.environ['TEMP'], os.tmpdir(), $env:TEMP) or the scratchpad path.")
    lines.append("The verifier is read-and-run only. Write throwaway files with a literal absolute path under your "
                 "scratchpad (%s) or %%TEMP%%, and report anything in the project that needs changing instead of "
                 "changing it. If this was scratch output, rerun it with such a path." % sp.replace("\\", "/"))
    return "\n".join(lines)


def _is_judged(data):
    """The hook input is about a shell command of the verifier, or does not say what it is about."""
    tool, agent = data.get("tool_name"), data.get("agent_type")
    if tool is not None and tool not in GUARDED_TOOLS:
        return False
    return agent is None or (isinstance(agent, str) and agent.lower() == GUARDED_AGENT)


def decide(data, deadline=None):
    """Return (exit_code, message). Pure function of the parsed hook input (and the deadline)."""
    if not isinstance(data, dict):
        return 2, "verifier write guard: hook input is not a JSON object; blocked to stay safe."
    tool = data.get("tool_name")
    if not _is_judged(data):
        return 0, ""
    ti = data.get("tool_input")
    if not isinstance(ti, dict):
        return 2, "verifier write guard: tool_input is missing or not an object; blocked to stay safe."
    command = ti.get("command")
    if command is None or command == "":
        if tool == "Monitor":
            return 0, ""   # a Monitor watch with no command runs nothing
        return 2, "verifier write guard: tool_input.command is missing or empty; blocked to stay safe."
    if not isinstance(command, str):
        return 2, "verifier write guard: tool_input.command is not a string; blocked to stay safe."
    cwd = data.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        try:
            cwd = os.getcwd()
        except Exception:
            cwd = None
    scratch = data.get("scratchpad_dir") if isinstance(data.get("scratchpad_dir"), str) else None
    try:
        g = analyze(tool or "Bash", command, cwd, scratch, deadline)
    except _Timeout:
        return 2, ("verifier write guard: this command took too long to analyze (over %.1f s) and was blocked. "
                   "Split it into smaller commands with literal paths." % TIME_BUDGET_S)
    if g.findings:
        return 2, _message(g)
    return 0, ""


def _read_stdin():
    try:
        buf = sys.stdin.buffer if sys.stdin is not None else None
    except Exception:
        buf = None
    if buf is not None:
        return buf.read()
    chunks = []
    while True:
        try:
            b = os.read(0, 65536)
        except Exception:
            break
        if not b:
            break
        chunks.append(b)
    return b"".join(chunks)


def _emit(msg):
    if not msg:
        return
    data = (msg.rstrip("\n") + "\n").encode("utf-8", "replace")
    try:
        os.write(2, data)
    except Exception:
        try:
            sys.stderr.buffer.write(data)
            sys.stderr.flush()
        except Exception:
            pass


def _log(kind, detail, command):
    try:
        home = _norm_abs(os.path.expanduser("~")) or ""
        tmp = next((t for t in (os.environ.get("TEMP"), os.environ.get("TMP")) if t and _root_forms(t, home)), None)
        if tmp is None:
            return  # no TEMP that passes the root rule: skip logging rather than write elsewhere
        path = os.path.join(tmp, LOG_NAME)
        entry = "%s %s %s\n  command: %r\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), kind, (detail or "")[:4000],
                                                 (command or "")[:400])
        data = entry.encode("utf-8", "replace")[:LOG_ENTRY_MAX - 1]
        _append(path, data if data.endswith(b"\n") else data + b"\n")
    except Exception:
        pass


def _append(path, data):
    """Add one entry. Hooks of parallel commands write at the same time, and appending is not atomic on Windows,
    so each holds a lock file meanwhile. After LOCK_WAIT_S it writes anyway: a damaged entry beats a slow command."""
    with open(path + ".lock", "ab") as lock:
        unlock = _lock(lock)
        try:
            try:
                if os.path.getsize(path) + len(data) > LOG_MAX_BYTES:   # rotate first: no file passes LOG_MAX_BYTES
                    os.replace(path, path + ".1")
            except OSError:
                pass
            with open(path, "ab") as f:
                f.write(data)
        finally:
            unlock()


def _lock(f):
    try:
        import msvcrt
    except ImportError:
        return lambda: None   # elsewhere O_APPEND writes do not overlap
    end = time.monotonic() + LOCK_WAIT_S
    while True:
        try:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            break
        except OSError:
            if time.monotonic() > end:
                return lambda: None
            time.sleep(0.005)

    def unlock():
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    return unlock


def observe():
    """Judge the command like main(), write the verdict to OBSERVE_LOG, and let the command run."""
    import json
    data, verdict, reason = None, "block", ""
    try:
        raw = _read_stdin()
        try:
            data = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            reason = "hook input is empty or not valid JSON"
        else:
            if isinstance(data, dict) and not _is_judged(data):
                return
            code, msg = decide(data, _T0 + TIME_BUDGET_S)
            verdict, reason = ("block", msg) if code == 2 else ("allow", "")
    except Exception:
        import traceback
        verdict, reason = "error", traceback.format_exc()
    d = data if isinstance(data, dict) else {}
    entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "verdict": verdict,
             "ms": round((time.monotonic() - _T0) * 1000), "session": d.get("session_id"), "agent": d.get("agent_id"),
             "tool": d.get("tool_name")}
    if verdict != "allow":
        ti = d.get("tool_input")
        command = ti.get("command") if isinstance(ti, dict) else None
        entry.update(cwd=d.get("cwd"), reason=reason[-4000:],
                     command=command[:OBSERVE_TEXT_MAX] if isinstance(command, str) else command)
    path = os.path.join(os.path.expanduser("~"), *OBSERVE_LOG.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _append(path, (json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8", "replace"))


def main():
    command = None
    try:
        raw = _read_stdin()
        if not raw or not raw.strip():
            code, msg = 2, "verifier write guard: empty hook input; blocked to stay safe."
        else:
            import json
            try:
                data = json.loads(raw.decode("utf-8", "replace"))
                parsed = True
            except ValueError:
                parsed = False
                code, msg = 2, "verifier write guard: hook input is not valid JSON; blocked to stay safe."
            if parsed:
                if isinstance(data, dict) and isinstance(data.get("tool_input"), dict):
                    command = data["tool_input"].get("command")
                code, msg = decide(data, _T0 + TIME_BUDGET_S)
        if code == 2:
            _log("BLOCK", msg.splitlines()[1] if "\n" in msg else msg, command if isinstance(command, str) else None)
    except BaseException as e:
        if isinstance(e, SystemExit):
            raise
        try:
            import traceback
            _log("ERROR", traceback.format_exc().replace("\n", " | "), command if isinstance(command, str) else None)
        except Exception:
            pass
        code, msg = 2, ("verifier write guard hit an internal error and blocked this command to stay safe (details in "
                        "%%TEMP%%\\%s when TEMP is usable). Retry with a simpler command: one operation per line, "
                        "literal paths, scratch output under your scratchpad." % LOG_NAME)
    _emit(msg)
    return code


def cli(args):
    """Exit code of the hook. run_verifier_write_guard.py calls this too."""
    if "--observe" in args:
        try:
            observe()
        except BaseException:
            pass     # observing never gets in the way of the command
        return 0
    try:
        return main()
    except BaseException:
        return 2


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
