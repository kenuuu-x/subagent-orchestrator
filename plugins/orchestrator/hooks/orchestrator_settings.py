"""Shared settings code of the orchestrator hooks (Python standard library only).

The schema and the project lookup are defined in
`skills/orchestrator/references/setup.md` and `references/task-files.md`.
Keep this module and those two files in step.

- `find_home(cwd)`: the work home.
- `main_checkout(path)`: the main checkout of the repository that holds `path`.
- `project_key(repo)`, `project_dir(home, repo)`: the project lookup.
- `load_settings(project_dir)`: `(settings, errors)`, always in the version 2
  shape; a version 1 file is upgraded in memory and never rewritten.
- `credential_errors(data)`: the places that look like a credential.
- `validate_settings(data)`: the pure schema check of version 1 or 2 (no file
  system access).
- `upgrade_settings(data)`: a valid version 1 object in the version 2 shape.
- `resolve_model(settings, tier, runtime)`: the only place where a tier name
  becomes a model name.
- `check_instruction_paths(data)`: the separate existence check.
- `active_runs(home, session_id)`: the active run files that list a session.
- `task_dir_from_brief(prompt)`: the `Task directory:` line of a brief.
- `trusted_task(prompt, cwd)`: that line checked against `find_home(cwd)`,
  or against the home that the project's own repository names
  (`repo_names_home`).
- `path_key`, `same_path`, `is_inside`: path checks that resolve symlinks and
  ignore case on case-insensitive file systems.
- `brief_line(prompt, label)`: a standalone `<label>: <value>` line.
- `queue_rows(run_path)`: the rows of a run file's Queue table.
- `load_marker`, `save_marker`, `remove_marker`: the autonomous mode marker.
"""

import copy
import json
import os
import re
import unicodedata
from datetime import datetime

HOME_ENV = "SUBAGENT_ORCHESTRATOR_HOME"
DEFAULT_HOME = "~/.subagent-orchestrator"
SETTINGS_FILE = "settings.json"
PLUGIN_PREFIX = "orchestrator:"
SESSION_ID = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}")

HOME_LINE = re.compile(
    r"^[ \t]*(?:[-*][ \t]+)?Subagent orchestrator home:[ \t]*`?([^`\n]*?)`?[ \t]*$",
    re.MULTILINE,
)
TASK_DIR_LINE = re.compile(
    r"^[ \t]*(?:[-*][ \t]+)?Task directory:[ \t]*`?([^`\n]*?)`?[ \t]*$",
    re.MULTILINE,
)
# <home>/projects/<key>/tasks/<id>; greedy, so a home that itself contains
# "/projects/" still splits at the last one.
TASK_DIR_LAYOUT = re.compile(r"^(/.+)/projects/([^/]+)/tasks/([^/]+)/?$")
RUN_LINE = re.compile(r"^[ \t]*-[ \t]*(Status|Sessions|Run id):[ \t]*(.*?)[ \t]*$", re.MULTILINE)

VERSION = 2
TOP_KEYS_V1 = ("version", "repo", "tracker", "code_host", "roles_off", "custom_roles", "chat_language", "saved")
TOP_KEYS = (
    "version", "repo", "tracker", "code_host", "host_client", "merge_method", "models", "roles_off",
    "custom_roles", "max_writers", "pr_size", "naming", "fix_findings", "report_sections", "claims",
    "chat_language", "saved",
)
TRACKER_KEYS_V1 = ("type", "name", "access", "mcp_server", "mode", "statuses")
TRACKER_KEYS = TRACKER_KEYS_V1 + ("status_kind",)
STATUS_KEYS = ("start", "review", "done")
STATUS_KINDS = ("workflow", "label")
ROLE_KEYS_V1 = ("name", "agent_type", "instructions", "phase", "writes", "model", "effort")
ROLE_KEYS = ("name", "agent_type", "instructions", "phase", "writes", "tier", "effort")
TRACKER_TYPES = ("none", "github-issues", "jira", "linear", "yandex-tracker", "other")
ACCESS = ("gh", "mcp", "none")
MODES = ("read-only", "automate")
CODE_HOSTS = ("github", "gitlab", "none")
CLIENT_KEYS = ("kind", "command", "mcp_server", "instructions")
CLIENT_KINDS = ("cli", "mcp", "command", "none")
MERGE_METHODS = ("merge", "squash", "rebase")
OPTIONAL_ROLES = ("scout", "tester", "visual-checker")
PLUGIN_ROLES = ("scout", "planner", "implementer", "reviewer", "tester", "visual-checker")
GENERAL_PURPOSE = "general-purpose"
PHASES_V1 = ("research", "plan", "review", "publish", "implementation")
PHASES = ("research", "plan", "review", "publish", "merge", "implementation")
EFFORTS = ("low", "medium", "high", "xhigh")
MAX_WRITERS = 6
SIZE_KEYS = ("limit", "test_globs")
NAMING_KEYS = ("branch", "worktree")
FIX_FINDINGS = ("blocking", "all")
REPORT_KEYS = ("pr", "chat")
HEADING_LIMIT = 80
TEXT_LIMIT = 200

CLAUDE_CODE = "claude-code"
RUNTIMES = (CLAUDE_CODE, "codex")
TIERS = ("strong", "standard", "light")
# Adapter defaults. A runtime or a tier without an entry inherits the model of
# the session.
DEFAULT_MODELS = {CLAUDE_CODE: {"strong": "opus", "standard": "sonnet", "light": "haiku"}}
# The `model` values of a version 1 custom role.
TIER_OF_V1_MODEL = {"opus": "strong", "sonnet": "standard", "haiku": "light"}
# The Agent tool takes a model alias on a call, not a full id or `inherit`.
CLAUDE_CODE_ALIASES = ("opus", "sonnet", "haiku", "fable")
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@\[\]-]{0,199}")

PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
BRANCH_FIELDS = ("type", "task_id", "issue", "slug")
WORKTREE_FIELDS = BRANCH_FIELDS + ("repo_parent", "repo_name", "branch")
SAMPLE_TASK = {"type": "feat", "task_id": "abc-123", "issue": "123", "slug": "sample"}
# What git refuses in a branch name (git check-ref-format).
BAD_BRANCH = re.compile(r"[\s~^:?*\[\\\x00-\x1f\x7f]|\.\.|@\{|//|^[-/]|(?:^|/)\.|[/.]$|\.lock(?:/|$)")
CREDENTIAL = re.compile(
    # A URL with a login; the bare `git` user of an SSH address is fine.
    r"(?i:https?:/{2}[^/\s@]+@|:/{2}[^/\s:@]*:[^/\s@]+@)"
    r"|(?i:(?:^|[?&;#\s(\"'`])-{0,2}(?:\w[\w-]*[_-])?(?:token|password|passwd|secret|api[_-]?key)=[^\s&]{6})"
    # Token shapes: case-sensitive, at a word start, with a mixed body where
    # the prefix alone could start an ordinary name.
    r"|(?<![\w-])(?:gh[pousr]_[A-Za-z0-9]{30}|github_pat_\w{30}|glpat-(?=[\w.-]*\d)[\w-]{20}"
    r"|sk-ant-[a-z]+\d\d-[\w-]{20}|sk-(?=\w*\d)[A-Za-z0-9]{32}"
    r"|sk-(?:proj|svcacct|admin)-(?=[\w-]*\d)(?=[\w-]*[A-Z])[\w-]{32}"
    r"|xox[abeprs]-\d[\w-]{10}|AKIA[0-9A-Z]{16}(?![\w-])|AIza[\w-]{35}(?![\w-])"
    r"|eyJ[\w-]{10,}\.eyJ[\w-]{10,}\.)"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY"
)
MAX_DEPTH = 8  # more than any valid file has
# Literal parts of a template end up in paths, names and shell commands.
SHELL_CHARACTERS = re.compile(r"[$`\"'\\;&|<>()*?!#~\[\]]")
ROLE_NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def expand(path):
    return os.path.abspath(os.path.expanduser(path))


# ---------------------------------------------------------------- locations


def main_checkout(path):
    """Parent of the git common dir for `path`, or None outside a repository."""
    try:
        current = os.path.realpath(expand(path))
    except (TypeError, ValueError):
        return None
    if os.path.isfile(current):
        current = os.path.dirname(current)
    while True:
        dot_git = os.path.join(current, ".git")
        if os.path.isdir(dot_git):
            return current
        if os.path.isfile(dot_git):
            return _checkout_from_gitfile(current, dot_git)
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _checkout_from_gitfile(worktree, dot_git):
    try:
        with open(dot_git, encoding="utf-8") as handle:
            text = handle.read().strip()
    except OSError:
        return None
    if not text.startswith("gitdir:"):
        return None
    git_dir = os.path.realpath(os.path.join(worktree, text[len("gitdir:"):].strip()))
    common = git_dir
    try:
        with open(os.path.join(git_dir, "commondir"), encoding="utf-8") as handle:
            common = os.path.realpath(os.path.join(git_dir, handle.read().strip()))
    except OSError:
        pass
    return os.path.dirname(common)


def find_home(cwd):
    """`$SUBAGENT_ORCHESTRATOR_HOME`, else the home line of the main checkout's
    CLAUDE.md, else ~/.subagent-orchestrator. Always an absolute path."""
    env = os.environ.get(HOME_ENV, "").strip()
    if env:
        return expand(env)
    checkout = main_checkout(cwd) if cwd else None
    if checkout:
        try:
            with open(os.path.join(checkout, "CLAUDE.md"), encoding="utf-8") as handle:
                match = HOME_LINE.search(handle.read())
        except OSError:
            match = None
        if match and match.group(1).strip():
            candidate = os.path.expanduser(match.group(1).strip())
            if os.path.isabs(candidate):
                return os.path.abspath(candidate)
    return expand(DEFAULT_HOME)


def _case_insensitive(path):
    """True when the file system that holds `path` ignores letter case,
    tested on the nearest existing component that has letters."""
    current = path
    while True:
        name = os.path.basename(current)
        if name and name.lower() != name.upper() and os.path.exists(current):
            variant = os.path.join(os.path.dirname(current), name.swapcase())
            try:
                return os.path.exists(variant) and os.path.samefile(current, variant)
            except OSError:
                return False
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def path_key(path, cwd=None):
    """Comparable form of `path`: `~` expanded, joined to `cwd` when relative,
    symlinks resolved, case folded on a case-insensitive file system."""
    path = os.path.expanduser(path)
    if cwd and not os.path.isabs(path):
        path = os.path.join(cwd, path)
    real = os.path.realpath(os.path.abspath(path))
    return os.path.normcase(real).casefold() if _case_insensitive(real) else real


def same_path(a, b):
    return path_key(a) == path_key(b)


def is_inside(path, directory, cwd=None):
    """True when `path` is `directory` or below it (both through path_key)."""
    path, directory = path_key(path, cwd), path_key(directory)
    return path == directory or path.startswith(directory.rstrip(os.sep) + os.sep)


def project_key(repo):
    """Name of the main checkout directory in lowercase kebab-case."""
    name = os.path.basename(os.path.normpath(repo)).lower()
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-") or "project"


def repo_names_home(project, repo=None):
    """True when the repository of `project` (`<home>/projects/<key>`) names
    that home: `repo` (default: the `repo` of the project's settings file) is
    a main checkout, the project key fits it, and `find_home(repo)` is the
    home. A brief alone cannot satisfy this: the repository's CLAUDE.md (or
    `$SUBAGENT_ORCHESTRATOR_HOME`) must name the home."""
    home = os.path.dirname(os.path.dirname(project))
    if repo is None:
        data, error = _parse(settings_path(project))
        repo = data.get("repo") if not error and isinstance(data, dict) else None
    if not isinstance(repo, str) or not repo.startswith("/"):
        return False
    key = re.escape(project_key(repo))
    if not re.fullmatch(key + r"(-[0-9]+)?", os.path.basename(project)):
        return False
    checkout = main_checkout(repo)
    return bool(checkout) and same_path(checkout, repo) and same_path(find_home(repo), home)


def trusted_task(prompt, cwd):
    """`(task, home)`: the brief's task directory (or None) and the trusted
    home `find_home(cwd)`. `task["trusted"]` is True when the brief's home is
    that home, or when the project's repository names the brief's home
    (`repo_names_home`). So a brief cannot point the hooks at a home of its
    own choice."""
    home = find_home(cwd)
    task = task_dir_from_brief(prompt)
    if task is not None:
        task["trusted"] = same_path(task["home"], home) or repo_names_home(task["project_dir"])
    return task, home


def project_dir(home, repo):
    """Steps 1-3 of the task-files.md lookup.

    Returns `(path, None)` for the project whose settings name `repo`,
    `(None, None)` when no project matches (run setup), and `(None, error)` for
    a settings file that cannot be parsed or has no string `repo` (never
    skipped).
    """
    base = os.path.join(expand(home), "projects", project_key(repo))
    suffix = 1
    while True:
        candidate = base if suffix == 1 else f"{base}-{suffix}"
        if not os.path.isdir(candidate):
            return None, None
        settings = os.path.join(candidate, SETTINGS_FILE)
        if os.path.exists(settings):
            data, error = _parse(settings)
            if error:
                return None, error
            stored = data.get("repo") if isinstance(data, dict) else None
            if not isinstance(stored, str) or not stored:
                return None, f"{settings}: no string 'repo'"
            if same_path(stored, repo):
                return candidate, None
        suffix += 1


def _parse(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle), None
    except OSError as error:
        return None, f"{path}: cannot read ({error.strerror or error})"
    except (ValueError, RecursionError) as error:
        return None, f"{path}: not valid JSON ({error})"


def settings_path(project):
    return os.path.join(project, SETTINGS_FILE)


def load_settings(project):
    """`(settings, errors)`. `errors` is empty only for a valid file, and
    `settings` then has the version 2 shape, whatever version the file has. The
    file itself is never changed. `settings` is None when the file is missing or
    cannot be parsed, and the raw content when it breaks the schema."""
    path = settings_path(project)
    if not os.path.exists(path):
        return None, [f"{path}: missing"]
    data, error = _parse(path)
    if error:
        return None, [error]
    errors = validate_settings(data)
    if not errors:
        data = upgrade_settings(data)
        errors = check_instruction_paths(data)
    return data, errors


def upgrade_settings(data):
    """A valid settings object in the version 2 shape. The added values keep the
    behaviour of version 1. The input is not changed."""
    data = copy.deepcopy(data)
    if data["version"] == VERSION:
        return data
    tracker = data["tracker"]
    kind = None
    if tracker["statuses"] is not None:
        kind = "label" if tracker["type"] == "github-issues" else "workflow"
    for role in data["custom_roles"]:
        role["tier"] = TIER_OF_V1_MODEL[role.pop("model")]
    data.update({
        "version": VERSION,
        "tracker": {**tracker, "status_kind": kind},
        "host_client": {
            "kind": "none" if data["code_host"] == "none" else "cli",
            "command": None, "mcp_server": None, "instructions": None,
        },
        "merge_method": None,
        "models": {runtime: None for runtime in RUNTIMES},
        "max_writers": 3,
        "pr_size": {"limit": 1000, "test_globs": []},
        "naming": {"branch": None, "worktree": None},
        "fix_findings": "blocking",
        "report_sections": {"pr": [], "chat": []},
        "claims": None,
    })
    return {key: data[key] for key in TOP_KEYS}


def resolve_model(settings, tier, runtime=CLAUDE_CODE):
    """The model name of `tier` for `runtime`: the `models` setting, else the
    adapter default. None means: inherit the model of the session."""
    chosen = settings["models"][runtime]
    if chosen is None:
        chosen = DEFAULT_MODELS.get(runtime, {})
    return chosen.get(tier)


# ---------------------------------------------------------------- schema


def _is_text(value):
    return isinstance(value, str) and value.strip() != ""


def _is_language(value):
    """One line of at most 40 letters, spaces, hyphens and parentheses.

    Combining marks (Unicode category M*) count as part of a letter: vowel
    signs in Indic scripts, or a decomposed accent as in an NFD "Français".
    """
    return (
        _is_text(value)
        and len(value) <= 40
        and all(
            c.isalpha() or c in " -()" or unicodedata.category(c).startswith("M")
            for c in value
        )
    )


def _short(value):
    text = repr(value)
    return text if len(text) <= 60 else text[:57] + "..."


def _exact_keys(obj, keys, where, errors):
    for key in keys:
        if key not in obj:
            errors.append(f"{where}{key}: required (use null when it does not apply)")
    for key in obj:
        if key not in keys:
            errors.append(f"{where}{key}: unknown key")


def _enum(value, allowed, where, errors):
    if not isinstance(value, str) or value not in allowed:
        errors.append(f"{where}: {value!r} is not one of {', '.join(allowed)}")
        return False
    return True


def _text_or_null(value, required, where, why, errors):
    if required and not _is_text(value):
        errors.append(f"{where}: a non-empty string is required {why}")
    elif not required and value is not None:
        errors.append(f"{where}: must be null {why}")


def _is_line(value, limit=TEXT_LIMIT):
    """Non-empty text on one line, without control or invisible characters
    (the two joiners that some scripts need are fine)."""
    return (
        _is_text(value) and len(value) <= limit
        and not any(
            unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") and c not in "\u200c\u200d" for c in value
        )
    )


def _object(value, keys, where, errors):
    """True when `value` is an object; its keys are checked too."""
    if not isinstance(value, dict):
        errors.append(f"{where}: must be an object")
        return False
    _exact_keys(value, keys, where + ".", errors)
    return True


def _version_error(data):
    if "version" not in data:
        return f"version: required (the integer {VERSION} for a new file)"
    version = data["version"]
    if type(version) is int and version > VERSION:
        return (
            f"version: {version} is newer than this plugin knows (1 to {VERSION}); "
            "update the orchestrator plugin and keep this file"
        )
    if type(version) is not int or version < 1:
        # Never print a text: it could be a misplaced credential.
        shown = type(version).__name__ if isinstance(version, (str, list, dict)) else version
        return f"version: must be the integer 1 or {VERSION}, not {shown}"
    return None


def _content_errors(data, credentials):
    """Checks before the schema, without recursion: a nesting that no valid
    file has and, with `credentials`, each place that looks like a credential
    (named, its value never printed)."""
    errors, todo = [], [(data, "", 0)]
    while todo:
        value, where, depth = todo.pop()
        if depth > MAX_DEPTH:
            return [f"settings: nested deeper than {MAX_DEPTH} levels"]
        if isinstance(value, dict):
            for key, item in value.items():
                if credentials and CREDENTIAL.search(key):
                    errors.append(f"{where or 'settings'}: a key looks like a credential; remove it")
                else:
                    todo.append((item, f"{where}.{key}" if where else key, depth + 1))
        elif isinstance(value, list):
            todo.extend((item, f"{where}[{index}]", depth + 1) for index, item in enumerate(value))
        elif credentials and isinstance(value, str) and CREDENTIAL.search(value):
            errors.append(f"{where}: looks like a credential; remove it, logins stay in the client itself")
    return sorted(errors)


def credential_errors(data):
    """Each place of `data` that looks like a credential, without its value;
    for a nesting that no valid file has, only that."""
    return _content_errors(data, credentials=True)


def validate_settings(data):
    """Pure schema check of setup.md. Version 1 keeps exactly its own rules.
    Returns a list of errors; a credential or an unknown version is reported
    alone, because the other checks would print values or make no sense."""
    if not isinstance(data, dict):
        return ["settings: must be one JSON object"]
    errors = _content_errors(data, credentials=False)
    error = None if errors else _version_error(data)
    if errors or error:
        return errors or [error]
    first = data["version"] == 1
    errors = _content_errors(data, credentials=not first)
    if errors:
        return errors
    _exact_keys(data, TOP_KEYS_V1 if first else TOP_KEYS, "", errors)
    if "repo" in data:
        repo = data["repo"]
        if not _is_text(repo) or not repo.startswith("/"):
            errors.append(f"repo: must be the absolute path of the main checkout, not {repo!r}")
    if "tracker" in data:
        _validate_tracker(data["tracker"], errors, first)
    if "code_host" in data:
        _enum(data["code_host"], CODE_HOSTS, "code_host", errors)
    if "roles_off" in data:
        _validate_roles_off(data["roles_off"], errors)
    if "custom_roles" in data:
        _validate_custom_roles(data["custom_roles"], errors, first)
    if not first:
        _validate_added_keys(data, errors)
    if "chat_language" in data and not _is_language(data["chat_language"]):
        errors.append(
            "chat_language: a language name of at most 40 characters (letters, spaces, "
            f"hyphens, parentheses) is required, not {_short(data['chat_language'])}"
        )
    if "saved" in data:
        saved = data["saved"]
        valid = isinstance(saved, str) and DATE.match(saved)
        if valid:
            try:
                datetime.strptime(saved, "%Y-%m-%d")
            except ValueError:
                valid = False
        if not valid:
            errors.append(f"saved: must be a date YYYY-MM-DD, not {saved!r}")
    return errors


def _validate_added_keys(data, errors):
    """The top-level keys that version 2 adds. A missing key is already
    reported."""
    if "host_client" in data:
        _validate_client(data["host_client"], data.get("code_host"), errors)
    if data.get("merge_method") is not None:
        _enum(data["merge_method"], MERGE_METHODS, "merge_method", errors)
    if "models" in data:
        _validate_models(data["models"], errors)
    if "max_writers" in data:
        writers = data["max_writers"]
        if type(writers) is not int or not 1 <= writers <= MAX_WRITERS:
            errors.append(f"max_writers: must be an integer from 1 to {MAX_WRITERS}, not {_short(writers)}")
    if "pr_size" in data and _object(data["pr_size"], SIZE_KEYS, "pr_size", errors):
        limit = data["pr_size"].get("limit")
        if limit is not None and (type(limit) is not int or limit < 1):
            errors.append(f"pr_size.limit: must be a positive integer or null, not {_short(limit)}")
        for where, glob in _unique_lines(data["pr_size"], "test_globs", "pr_size.", TEXT_LIMIT, errors):
            if glob.startswith("/") or ".." in glob.split("/"):
                errors.append(f"{where}: must be relative to the repository root, not {_short(glob)}")
    if "naming" in data:
        _validate_naming(data["naming"], data.get("repo"), errors)
    if "fix_findings" in data:
        _enum(data["fix_findings"], FIX_FINDINGS, "fix_findings", errors)
    if "report_sections" in data and _object(data["report_sections"], REPORT_KEYS, "report_sections", errors):
        for key in REPORT_KEYS:
            _unique_lines(data["report_sections"], key, "report_sections.", HEADING_LIMIT, errors)
    if data.get("claims") is not None:
        errors.append("claims: reserved for a later version, must be null")


def _unique_lines(parent, key, prefix, limit, errors):
    """Checks an array of unique one-line texts; `(where, text)` of the good
    ones."""
    if key not in parent:
        return []
    items, good, seen = parent[key], [], set()
    if not isinstance(items, list):
        errors.append(f"{prefix}{key}: must be an array")
        return []
    for index, item in enumerate(items):
        where = f"{prefix}{key}[{index}]"
        if not _is_line(item, limit):
            errors.append(f"{where}: one line of 1 to {limit} characters is required")
        elif item in seen:
            errors.append(f"{where}: duplicate {_short(item)}")
        else:
            seen.add(item)
            good.append((where, item))
    return good


def _validate_client(client, code_host, errors):
    if not _object(client, CLIENT_KEYS, "host_client", errors):
        return
    kind = client.get("kind")
    if not _enum(kind, CLIENT_KINDS, "host_client.kind", errors):
        return
    if code_host in CODE_HOSTS and (kind == "none") != (code_host == "none"):
        errors.append("host_client.kind: none and code_host none go together")
    if "mcp_server" in client:
        why = "when kind is mcp" if kind == "mcp" else "unless kind is mcp"
        _text_or_null(client["mcp_server"], kind == "mcp", "host_client.mcp_server", why, errors)
    for key, optional in (("command", ()), ("instructions", ("mcp",))):
        path, where = client.get(key), f"host_client.{key}"
        if key not in client or (path is None and kind in optional):
            continue
        if kind != "command" and kind not in optional:
            _text_or_null(path, False, where, f"when kind is {kind}", errors)
        elif not _is_line(path, 4096) or not path.startswith("/"):
            errors.append(f"{where}: an absolute path is required when kind is {kind}, not {_short(path)}")


def _validate_models(models, errors):
    if not _object(models, RUNTIMES, "models", errors):
        return
    for runtime in RUNTIMES:
        tiers, where = models.get(runtime), f"models.{runtime}"
        if tiers is None or not _object(tiers, TIERS, where, errors):
            continue
        for tier in TIERS:
            model = tiers.get(tier)
            if runtime == CLAUDE_CODE:
                if model is not None and model not in CLAUDE_CODE_ALIASES:
                    errors.append(
                        f"{where}.{tier}: must be one of the aliases {', '.join(CLAUDE_CODE_ALIASES)}, "
                        f"or null to leave the model out of the call, not {_short(model)}"
                    )
            elif model is not None and not (isinstance(model, str) and MODEL_ID.fullmatch(model)):
                errors.append(f"{where}.{tier}: must be a model name or null, not {_short(model)}")


def _render(template, values):
    return PLACEHOLDER.sub(lambda match: values[match.group(1)], template)


def _template_ok(template, fields, where, errors):
    """One line, known placeholders only, and different for every task."""
    if not _is_line(template):
        errors.append(f"{where}: one line of 1 to {TEXT_LIMIT} characters or null is required")
        return False
    used = PLACEHOLDER.findall(template)
    unknown = [name for name in used if name not in fields]
    if unknown or re.search(r"[{}]", PLACEHOLDER.sub("", template)):
        errors.append(f"{where}: use only the placeholders " + ", ".join("{%s}" % f for f in fields))
        return False
    if SHELL_CHARACTERS.search(PLACEHOLDER.sub("", template)):
        errors.append(f"{where}: must not contain quotes, wildcards or other shell characters")
        return False
    if not ("task_id" in used or "branch" in used or {"issue", "slug"} <= set(used)):
        errors.append(f"{where}: must contain {{task_id}}, or both {{issue}} and {{slug}}")
        return False
    return True


def _validate_naming(naming, repo, errors):
    if not _object(naming, NAMING_KEYS, "naming", errors):
        return
    branch, worktree = naming.get("branch"), naming.get("worktree")
    sample = "feat/abc-123"
    if branch is not None:
        if not _template_ok(branch, BRANCH_FIELDS, "naming.branch", errors):
            return
        sample = _render(branch, SAMPLE_TASK)
        if BAD_BRANCH.search(sample):
            errors.append(f"naming.branch: gives {_short(sample)}, which is not a valid branch name")
    if worktree is None or not _template_ok(worktree, WORKTREE_FIELDS, "naming.worktree", errors):
        return
    if not _is_text(repo) or not repo.startswith("/"):
        return  # reported at repo
    repo = "/" + os.path.normpath(repo).lstrip("/")
    path = _render(worktree, {
        **SAMPLE_TASK, "branch": sample,
        "repo_parent": os.path.dirname(repo), "repo_name": os.path.basename(repo),
    })
    if not path.startswith("/") or ".." in path.split("/"):
        errors.append("naming.worktree: must give an absolute path without '..'")
        return
    # Compared without case: the file system may ignore it.
    path = "/" + os.path.normpath(path).lstrip("/")
    if (path + "/").casefold().startswith(repo.rstrip("/").casefold() + "/"):
        errors.append("naming.worktree: must give a path outside the repository")


def _validate_tracker(tracker, errors, first):
    if not _object(tracker, TRACKER_KEYS_V1 if first else TRACKER_KEYS, "tracker", errors):
        return
    kind = tracker.get("type")
    kind_ok = _enum(kind, TRACKER_TYPES, "tracker.type", errors)
    if "name" in tracker and kind_ok:
        _text_or_null(tracker["name"], kind == "other", "tracker.name", "when type is other" if kind == "other" else "unless type is other", errors)
    access = tracker.get("access")
    access_ok = _enum(access, ACCESS, "tracker.access", errors)
    if kind_ok and access_ok:
        allowed = {"github-issues": ("gh",), "none": ("none",)}.get(kind, ("mcp", "none"))
        if access not in allowed:
            errors.append(f"tracker.access: {access!r} does not fit type {kind!r} (use {' or '.join(allowed)})")
    if "mcp_server" in tracker and access_ok:
        _text_or_null(tracker["mcp_server"], access == "mcp", "tracker.mcp_server", "when access is mcp" if access == "mcp" else "unless access is mcp", errors)
    mode = tracker.get("mode")
    mode_ok = _enum(mode, MODES, "tracker.mode", errors)
    if mode_ok and access_ok and access == "none" and mode != "read-only":
        errors.append("tracker.mode: access none requires read-only")
    if "statuses" in tracker and mode_ok:
        statuses = tracker["statuses"]
        if mode == "automate":
            if not isinstance(statuses, dict):
                errors.append("tracker.statuses: an object with start, review and done is required when mode is automate")
            else:
                _exact_keys(statuses, STATUS_KEYS, "tracker.statuses.", errors)
                for key in STATUS_KEYS:
                    if key in statuses and not _is_text(statuses[key]):
                        errors.append(f"tracker.statuses.{key}: a non-empty status name is required")
        elif statuses is not None:
            errors.append("tracker.statuses: must be null unless mode is automate")
    if not first and "status_kind" in tracker and mode_ok:
        if mode == "automate":
            _enum(tracker["status_kind"], STATUS_KINDS, "tracker.status_kind", errors)
        elif tracker["status_kind"] is not None:
            errors.append("tracker.status_kind: must be null unless mode is automate")


def _validate_roles_off(roles_off, errors):
    if not isinstance(roles_off, list):
        errors.append("roles_off: must be an array")
        return
    seen = set()
    for index, item in enumerate(roles_off):
        where = f"roles_off[{index}]"
        if _enum(item, OPTIONAL_ROLES, where, errors):
            if item in seen:
                errors.append(f"{where}: duplicate {item!r}")
            seen.add(item)


def _validate_custom_roles(roles, errors, first):
    if not isinstance(roles, list):
        errors.append("custom_roles: must be an array")
        return
    names, agent_types, paths = set(), set(), set()
    for index, role in enumerate(roles):
        where = f"custom_roles[{index}]"
        if not isinstance(role, dict):
            errors.append(f"{where}: must be an object")
            continue
        _exact_keys(role, ROLE_KEYS_V1 if first else ROLE_KEYS, where + ".", errors)
        name = role.get("name")
        if not isinstance(name, str) or not ROLE_NAME.fullmatch(name):
            errors.append(f"{where}.name: {name!r} is not kebab-case")
        elif name in PLUGIN_ROLES or name == GENERAL_PURPOSE:
            errors.append(f"{where}.name: {name!r} is a reserved role name")
        elif name in names:
            errors.append(f"{where}.name: duplicate {name!r}")
        else:
            names.add(name)
        agent_type = role.get("agent_type")
        if not _is_text(agent_type):
            errors.append(f"{where}.agent_type: a non-empty string is required")
        elif agent_type.startswith(PLUGIN_PREFIX):
            errors.append(f"{where}.agent_type: must not use the plugin's own prefix {PLUGIN_PREFIX!r}")
        elif agent_type != GENERAL_PURPOSE:
            if agent_type in agent_types:
                errors.append(f"{where}.agent_type: duplicate {agent_type!r}")
            agent_types.add(agent_type)
        if "instructions" in role:
            path = role["instructions"]
            if path is None:
                if agent_type == GENERAL_PURPOSE:
                    errors.append(f"{where}.instructions: required for general-purpose")
            elif not _is_text(path) or not path.startswith("/"):
                errors.append(f"{where}.instructions: must be an absolute path or null, not {path!r}")
            elif path in paths:
                errors.append(f"{where}.instructions: duplicate path {path!r}")
            else:
                paths.add(path)
        phase = role.get("phase")
        phases = PHASES_V1 if first else PHASES
        phase_ok = _enum(phase, phases, where + ".phase", errors)
        writes = role.get("writes")
        if not isinstance(writes, bool):
            errors.append(f"{where}.writes: must be true or false")
        elif phase_ok and writes and phase != "implementation":
            errors.append(f"{where}.writes: true requires phase implementation")
        elif phase_ok and not writes and phase == "implementation":
            read_only = [p for p in phases if p != "implementation"]
            errors.append(
                f"{where}.writes: false requires phase {', '.join(read_only[:-1])} or {read_only[-1]}"
            )
        if first:
            _enum(role.get("model"), tuple(TIER_OF_V1_MODEL), where + ".model", errors)
        else:
            _enum(role.get("tier"), TIERS, where + ".tier", errors)
        _enum(role.get("effort"), EFFORTS, where + ".effort", errors)


def check_instruction_paths(data):
    """Existence check of the files that valid settings name: the instruction
    files of the custom roles, and the command and instructions of the host
    client."""
    errors = []
    client = data.get("host_client") if isinstance(data, dict) else None
    if isinstance(client, dict):
        command, text = client.get("command"), client.get("instructions")
        if _is_text(command) and not (os.path.isfile(command) and os.access(command, os.X_OK)):
            errors.append(f"host_client.command: {command} is not an executable file")
        if _is_text(text) and not os.path.isfile(text):
            errors.append(f"host_client.instructions: file {text} does not exist")
    roles = data.get("custom_roles") if isinstance(data, dict) else None
    for index, role in enumerate(roles if isinstance(roles, list) else []):
        path = role.get("instructions") if isinstance(role, dict) else None
        if _is_text(path) and not os.path.isfile(path):
            errors.append(f"custom_roles[{index}].instructions: file {path} does not exist")
    return errors


# ---------------------------------------------------------------- runs and briefs


def parse_run_file(path):
    """`{"path", "run_id", "status", "sessions"}` from the machine-read lines."""
    with open(path, encoding="utf-8", errors="ignore") as handle:
        text = handle.read()
    fields = {}
    for match in RUN_LINE.finditer(text):
        fields.setdefault(match.group(1), match.group(2))
    sessions = [s for s in re.split(r"[,\s]+", fields.get("Sessions", "")) if s and not s.startswith("<")]
    return {
        "path": path,
        "run_id": fields.get("Run id") or os.path.splitext(os.path.basename(path))[0],
        "status": fields.get("Status", "").strip("`").lower(),
        "sessions": sessions,
    }


def active_runs(home, session_id=None):
    """Run files with `- Status: active` in every project of `home`; with a
    `session_id`, only those whose `Sessions` line lists it."""
    found = []
    projects = os.path.join(expand(home), "projects")
    try:
        keys = sorted(os.listdir(projects))
    except OSError:
        return found
    for key in keys:
        runs = os.path.join(projects, key, "runs")
        try:
            names = sorted(os.listdir(runs))
        except OSError:
            continue
        for name in names:
            if not name.endswith(".md"):
                continue
            try:
                run = parse_run_file(os.path.join(runs, name))
            except OSError:
                continue
            if run["status"] != "active":
                continue
            if session_id is None or session_id in run["sessions"]:
                run["project"] = key
                found.append(run)
    return found


def queue_rows(run_path):
    """The rows of the Queue table of a run file, as dicts keyed by the
    lowercased header. An unreadable file has no rows."""
    try:
        with open(run_path, encoding="utf-8", errors="ignore") as handle:
            text = handle.read()
    except OSError:
        return []
    match = re.search(r"^## Queue[ \t]*$(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    if not match:
        return []
    header, rows = None, []
    for line in match.group(1).splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if header is None:
            header = [c.lower() for c in cells]
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        rows.append(dict(zip(header, cells)))
    return rows


# ---------------------------------------------------------- autonomous mode
# A marker `<base>/autonomy/<session-id>.json` says that the human turned the
# mode on. `<base>` is $SUBAGENT_ORCHESTRATOR_HOME, else the default home: it
# does not follow a project's home line, so every working directory finds it.
# Only `autonomy-mode.py` writes it; `autonomy-guard.py` denies tool calls
# that would.


def marker_dir():
    return os.path.join(find_home(None), "autonomy")


def _marker_path(session_id):
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        return None
    return os.path.join(marker_dir(), session_id + ".json")


def load_marker(session_id):
    """The marker of the session, or None when the mode is off."""
    path = _marker_path(session_id)
    if not path:
        return None
    data, error = _parse(path)
    return data if not error and isinstance(data, dict) else None


def save_marker(session_id, data):
    path = _marker_path(session_id)
    if not path:
        return False
    os.makedirs(marker_dir(), exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    os.replace(temporary, path)
    return True


def remove_marker(session_id):
    path = _marker_path(session_id)
    if not path or not os.path.exists(path):
        return False
    os.remove(path)
    return True


def brief_line(prompt, label):
    """The value of the first standalone `<label>: <value>` line (optional
    `- `/`* ` bullet and backticks), or None."""
    pattern = r"^[ \t]*(?:[-*][ \t]+)?" + re.escape(label) + r":[ \t]*`?([^`\n]*?)`?[ \t]*$"
    match = re.search(pattern, prompt or "", re.MULTILINE)
    return match.group(1).strip() or None if match else None


def task_dir_line(prompt):
    """The raw value of the first `Task directory:` line, or None."""
    match = TASK_DIR_LINE.search(prompt or "")
    return match.group(1).strip() if match else None


def task_dir_from_brief(prompt):
    """The brief's task directory in the 0.2.0 layout, as
    `{"task_dir", "home", "project", "project_dir", "task_id"}`, or None."""
    value = task_dir_line(prompt)
    if not value:
        return None
    match = TASK_DIR_LAYOUT.match(os.path.normpath(value) if value.startswith("/") else value)
    if not match:
        return None
    home, key, task_id = match.groups()
    if key in (".", "..") or task_id in (".", ".."):
        return None
    return {
        "task_dir": os.path.join(home, "projects", key, "tasks", task_id),
        "home": home,
        "project": key,
        "project_dir": os.path.join(home, "projects", key),
        "task_id": task_id,
    }
