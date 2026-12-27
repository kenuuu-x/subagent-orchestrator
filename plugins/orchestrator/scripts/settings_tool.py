#!/usr/bin/env python3
"""Reads and writes a project's `settings.json`.

    settings_tool.py show  --project-dir <home>/projects/<key>
    settings_tool.py write --project-dir <home>/projects/<key> [--expect <revision>] < new.json

`show` prints a valid file in the version 2 shape and changes nothing. On
standard error it gives the revision of the file, also for a file it refuses.
It prints nothing of a file that holds a credential.

`write` takes the whole new object on standard input, sets `saved` to today and
stores it only when all of this holds:
- the object passes the version 2 rules, holds no credential and names existing
  files;
- the directory is not a checkout and lies in the work home of the working
  directory or of the `repo` of the object;
- an existing file is named by its revision (`--expect`), so that a change made
  since `show` is not overwritten;
- the old file is not from a newer plugin;
- the old file is a JSON object (`--replace-invalid` allows anything else);
- its `repo` is the same (`--change-repo`);
- no key that this plugin does not know would be dropped (`--drop-unknown`).

It prints the keys that changed. The old content is copied beside the file
first: a version 1 file to `settings.v1.json` (an earlier, different copy moves
to `settings.v1.<n>.json`), any other to
`settings.previous.<number>.<digest>.json`. The newest KEPT_COPIES of the latter
stay; a file that the tool did not write is never removed. The settings file is
replaced in one step, and a symlink keeps pointing to its target. A lock in the
directory makes writers take turns.

Exit 0: done, or nothing to change. 1: refused or invalid. 2: bad arguments or
a file error. After 1 and 2 `settings.json` is as it was.
"""

import argparse
import codecs
import contextlib
import fcntl
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hooks"))
import orchestrator_settings as lib  # noqa: E402

V1_COPY = "settings.v1.json"
PREVIOUS_COPY = re.compile(r"settings\.previous\.(\d+)\.([0-9a-f]{8})\.json")
KEPT_COPIES = 10
LOCK_FILE = ".settings.lock"
TEMPORARY_PREFIX = ".settings-tool-"
NEW_FILE_MODE = 0o600  # the file is personal


class Refused(Exception):
    """The reasons, one per argument."""


# ---------------------------------------------------------------- comparing


def shown_key(key):
    return "<a key that looks like a credential>" if lib.CREDENTIAL.search(key) else key


def known_keys(version):
    """The keys of a file of `version` as a tree: a dict for an object, a list
    of one item for an array, None for a value."""
    first = version == 1
    keys = dict.fromkeys
    tracker = keys(lib.TRACKER_KEYS_V1 if first else lib.TRACKER_KEYS)
    tracker["statuses"] = keys(lib.STATUS_KEYS)
    tree = keys(lib.TOP_KEYS_V1 if first else lib.TOP_KEYS)
    tree["tracker"] = tracker
    tree["custom_roles"] = [keys(lib.ROLE_KEYS_V1 if first else lib.ROLE_KEYS)]
    if not first:
        tree.update(
            host_client=keys(lib.CLIENT_KEYS), pr_size=keys(lib.SIZE_KEYS), naming=keys(lib.NAMING_KEYS),
            report_sections=keys(lib.REPORT_KEYS), models={name: keys(lib.TIERS) for name in lib.RUNTIMES},
        )
    return tree


def unknown_keys(value, tree, where=""):
    """Paths of the keys of `value` that `tree` does not have."""
    if isinstance(tree, list) and isinstance(value, list):
        return [p for i, item in enumerate(value) for p in unknown_keys(item, tree[0], f"{where}[{i}]")]
    if not isinstance(tree, dict) or not isinstance(value, dict):
        return []
    found = []
    for key, item in value.items():
        path = f"{where}.{shown_key(key)}" if where else shown_key(key)
        found += unknown_keys(item, tree[key], path) if key in tree else [path]
    return found


def lost_keys(old, new):
    """What a replacement of `old` by the valid `new` would drop for good."""
    lost = unknown_keys(old, known_keys(old.get("version")))
    # Reserved for a later version: this one cannot write a value back.
    if old.get("claims") is not None and new["claims"] is None:
        lost.append("claims")
    return lost


def changed_keys(old, new, where=""):
    """Paths whose value differs between two valid objects; an array counts as
    one value."""
    if isinstance(old, dict) and isinstance(new, dict):
        keys = list(new) + [key for key in old if key not in new]
        return [
            path for key in keys
            for path in changed_keys(old.get(key), new.get(key), f"{where}.{key}" if where else key)
        ]
    return [] if type(old) is type(new) and old == new else [where]


# ---------------------------------------------------------------- files


def read_bytes(path):
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except FileNotFoundError:
        return None


def parse(raw):
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        return None


def digest(data):
    return hashlib.sha256(data).hexdigest()


def revision(data):
    return digest(data)[:12]


@contextlib.contextmanager
def locked(project):
    handle = os.open(os.path.join(project, LOCK_FILE), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("waiting for another writer of these settings", file=sys.stderr, flush=True)
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        os.close(handle)


def replace_file(path, data, mode):
    """Writes `data` to `path` through a temporary file beside it, so that a
    reader sees the old content or the new one."""
    handle, temporary = tempfile.mkstemp(
        dir=os.path.dirname(path), prefix=f"{TEMPORARY_PREFIX}{os.path.basename(path)}.", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)


def remove_leftovers(project, target):
    """Temporary files of a writer that was killed, known by the whole name
    that `replace_file` gives them. The caller holds the lock."""
    destinations = {project: [r"settings\.v1\.json", PREVIOUS_COPY.pattern]}
    # Beside a linked file only those of that file: other projects may write there.
    destinations.setdefault(os.path.dirname(target), []).append(re.escape(os.path.basename(target)))
    for folder, names in destinations.items():
        if not os.path.isdir(folder):
            continue
        # The last part is what `mkstemp` adds.
        ours = re.compile(rf"{re.escape(TEMPORARY_PREFIX)}(?:{'|'.join(names)})\.[a-z0-9_]{{8}}\.tmp")
        for name in os.listdir(folder):
            if ours.fullmatch(name):
                os.unlink(os.path.join(folder, name))


def keep_v1_copy(project, data, mode):
    """Stores `data` as `settings.v1.json`, the file a rollback needs."""
    path = os.path.join(project, V1_COPY)
    present = read_bytes(path)
    if present == data:
        return path
    if present is not None:
        number = 1
        while os.path.lexists(os.path.join(project, f"settings.v1.{number}.json")):
            number += 1
        os.replace(path, os.path.join(project, f"settings.v1.{number}.json"))
    replace_file(path, data, mode)
    return path


def previous_copies(project):
    """`(number, path, digest in the name)`, oldest first."""
    matches = (PREVIOUS_COPY.fullmatch(name) for name in os.listdir(project))
    return sorted((int(m[1]), os.path.join(project, m[0]), m[2]) for m in matches if m)


def keep_previous_copy(project, data, mode):
    short = digest(data)[:8]
    present = previous_copies(project)
    if present and present[-1][2] == short and read_bytes(present[-1][1]) == data:
        return present[-1][1]
    number = present[-1][0] + 1 if present else 1
    path = os.path.join(project, f"settings.previous.{number:04d}.{short}.json")
    replace_file(path, data, mode)
    return path


def remove_old_copies(project):
    """Removes all but the newest copies. A file counts as written by the tool,
    and unchanged, only while its content fits the digest in its name."""
    own = [
        path for _, path, short in previous_copies(project)
        if os.path.isfile(path) and not os.path.islink(path) and digest(read_bytes(path))[:8] == short
    ]
    for path in own[:-KEPT_COPIES]:
        os.unlink(path)


# ---------------------------------------------------------------- write


def new_settings(text):
    """The checked object that `write` stores."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as error:
        raise Refused(f"the input is not valid JSON ({error})") from None
    if isinstance(data, dict):
        if type(data.get("version")) is int and data["version"] == 1:
            raise Refused("write version 2, the shape that `show` prints; version 1 is only read")
        data["saved"] = date.today().isoformat()
    errors = lib.validate_settings(data) or lib.check_instruction_paths(data)
    if errors:
        raise Refused(*errors)
    return data


def check_location(project, repo):
    """`project` is a project directory of a work home, not a repository."""
    if os.path.lexists(os.path.join(project, ".git")):
        raise Refused(f"{project} is a checkout, not a project directory of the work home")
    home = os.path.dirname(os.path.dirname(project))
    try:
        session, named = lib.find_home(os.getcwd()), lib.find_home(repo)
    except UnicodeError:
        raise Refused(
            "the CLAUDE.md of this repository or of the new `repo` is not UTF-8 text, so its work home line "
            "cannot be read: save it as UTF-8, or set SUBAGENT_ORCHESTRATOR_HOME"
        ) from None
    if not any(lib.same_path(home, known) for known in (session, named)):
        raise Refused(
            f"{project} is not in the work home of this directory ({session}/projects) or of the "
            "repository: check --project-dir, or set SUBAGENT_ORCHESTRATOR_HOME"
        )


def old_settings(path, raw, new, args):
    """The old object, or None for a content that `--replace-invalid` gives
    up; refuses what a replacement would lose."""
    old = parse(raw)
    if not isinstance(old, dict):
        if not args.replace_invalid:
            raise Refused(
                f"{path} is not a JSON object, so its version and keys cannot be checked. Ask the human, "
                "then repeat with --replace-invalid (a copy keeps the content)"
            )
        return None
    version = old.get("version")
    if type(version) is int and version > lib.VERSION:
        raise Refused(f"{path} has version {version}, from a newer plugin: keep it and update this plugin")
    repo = old.get("repo")
    if isinstance(repo, str) and repo and not args.change_repo and not lib.same_path(repo, new["repo"]):
        raise Refused(
            f"{path} belongs to another repository than the new object: check --project-dir. If the "
            "repository really moved, ask the human, then repeat with --change-repo"
        )
    lost = lost_keys(old, new)
    if lost and not args.drop_unknown:
        raise Refused(
            f"{path} has keys that this plugin would drop: {', '.join(lost)}. Ask the human, then repeat "
            "with --drop-unknown (the copy of the old file keeps them)"
        )
    return old


def holds_credential(raw, old):
    if lib.CREDENTIAL.search(raw.decode("utf-8", errors="ignore")):
        return True
    # The parsed values too: JSON escapes hide a token from the text.
    return old is not None and any("credential" in error for error in lib.credential_errors(old))


def replace_settings(project, new, args):
    """The part of `write` under the lock; returns the lines to print."""
    path = lib.settings_path(project)
    target = os.path.realpath(path)
    remove_leftovers(project, target)
    raw = read_bytes(target)
    if args.expect != (None if raw is None else revision(raw)):
        if args.expect is None:
            raise Refused(f"{path} exists: run `show` and pass the revision it gives as --expect")
        raise Refused(f"{path} changed since it was shown: run `show` again and redo the change on its result")
    old = None if raw is None else old_settings(path, raw, new, args)
    first = old is not None and type(old.get("version")) is int and old["version"] == 1
    changed = None
    if old is not None and not lib.validate_settings(old):
        changed = [key for key in changed_keys(lib.upgrade_settings(old), new) if key != "saved"]
        if not changed and not first and not raw.startswith(codecs.BOM_UTF8):
            return [f"unchanged: {path}", f"revision: {revision(raw)}"]
    lines = [f"saved: {path}"]
    mode = NEW_FILE_MODE if raw is None else stat.S_IMODE(os.stat(target).st_mode)
    if raw is not None:
        if changed is None:
            lines.append("changed: not compared, the old file broke the rules")
        else:
            lines.append("changed: " + (", ".join(changed) or "no value, only the format"))
        copy = (keep_v1_copy if first else keep_previous_copy)(project, raw, mode)
        lines.append(f"old content: {copy}")
        if holds_credential(raw, old):
            lines.append("that copy holds what looks like a credential: tell the human to delete it")
    content = (json.dumps(new, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    replace_file(target, content, mode)
    with contextlib.suppress(OSError):  # the settings are saved: do not report a failure
        remove_old_copies(project)
    return lines + [f"revision: {revision(content)}"]


def write(project, text, args):
    new = new_settings(text)
    check_location(project, new["repo"])
    if args.expect is not None and not os.path.lexists(lib.settings_path(project)):
        raise Refused(f"there is no {lib.settings_path(project)}: leave --expect out for a new file")
    os.makedirs(project, exist_ok=True)
    with locked(project):
        return replace_settings(project, new, args)


# ---------------------------------------------------------------- commands


def show(project):
    """The version 2 shape of a valid file; notes on stderr."""
    path = lib.settings_path(project)
    raw = read_bytes(path)
    if raw is None:
        raise Refused(f"{path}: missing")
    print(f"note: revision {revision(raw)}", file=sys.stderr)
    stored = parse(raw)
    # Before anything that prints a value: version 1 is not checked for these.
    secrets = lib.credential_errors(stored)
    if secrets:
        raise Refused(*secrets, "ask the human to remove it in an editor; opening the file would show it")
    data, errors = lib.load_settings(project)
    if errors:
        raise Refused(*errors)
    if stored.get("version") == 1:
        print("note: the file is version 1 and stays so until a write", file=sys.stderr)
    return [json.dumps(data, ensure_ascii=False, indent=2)]


def project_argument(value):
    path = os.path.expanduser(value)
    if not os.path.isabs(path) or os.path.basename(os.path.dirname(os.path.normpath(path))).lower() != "projects":
        raise argparse.ArgumentTypeError(f"an absolute path <home>/projects/<project-key> is required, not {value!r}")
    return os.path.normpath(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read and write a project's settings.json.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("show", "write"):
        command = commands.add_parser(name)
        command.add_argument("--project-dir", required=True, type=project_argument)
        if name == "write":
            command.add_argument("--expect", metavar="REVISION")
            for flag in ("--replace-invalid", "--change-repo", "--drop-unknown"):
                command.add_argument(flag, action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "show":
            lines = show(args.project_dir)
        else:
            text = sys.stdin.buffer.read().decode("utf-8")
            lines = write(args.project_dir, text, args)
    except Refused as refusal:
        print("refused:", *(f"- {reason}" for reason in refusal.args), sep="\n", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"settings_tool: {error}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
