#!/usr/bin/env python3
"""PreToolUse hook of autonomous mode: what stays with the human.

In every session, so that only the human turns the mode on:
- `Write`, `Edit`, `MultiEdit`, `NotebookEdit`, `Bash` or `Monitor` that
  targets the marker directory;
- a shell command that runs `claude` and holds the autonomous command, a
  scheduled prompt that holds it, and an MCP tool input that starts with it.

While the mode is on for the session (its subagents included), a shell command
is also denied for:
- a force push (`--force-with-lease` to a task branch is allowed), `--mirror`,
  `--all`, `--prune`, deleting a remote branch;
- a direct push to a protected branch: `main`, `master`, `release/*` and the
  default branch of `origin`; a push to a branch written as a variable;
- `git merge` or `git pull` of another branch on a protected branch, and
  `gh pr merge` or `glab mr merge` into one, unless the human named it with
  `--merge-into`; a merge whose target cannot be read; `--admin` and `--auto`;
  deleting a branch with a merge;
- deleting a repository, and through `gh api` or `glab api`: `DELETE`, merges,
  writes to refs, file contents, commits or branch protection.

This is a safety net against an agent's mistake, not a sandbox. It reads the
command text: a script file, a variable, another program or an unusual spelling
gets past it. Keep the branch protection of the code host on.

Any error allows the call: the hook must never break the session.
"""

import json
import os
import re
import shlex
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import orchestrator_settings as settings_lib
except Exception:  # fail open
    settings_lib = None

COMMAND_NAME = "/orchestrator:autonomous"
EDIT_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
SHELL_TOOLS = ("Bash", "Monitor")
SCHEDULE_TOOLS = ("ScheduleWakeup", "CronCreate")
HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_]\w*)\1([^\n]*)\n.*?\n[ \t]*\2[ \t]*(?=\n|$)", re.DOTALL)
PUNCTUATION = re.compile(r"[();<>&|]+")
DESCRIPTOR = re.compile(r"\d+(?=[<>])")
ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=.*", re.DOTALL)
KEYWORDS = ("if", "then", "else", "elif", "while", "until", "do", "{", "!")
WRAPPERS = ("env", "command", "time", "nohup", "nice", "sudo", "xargs", "exec", "timeout")
SHELLS = ("bash", "sh", "zsh")
GIT_VALUE_OPTIONS = ("-c", "--git-dir", "--work-tree", "--namespace")
PUSH_VALUE_OPTIONS = ("-o", "--push-option", "--repo", "--receive-pack", "--exec")
# Flags of the merge commands whose next word is a value, not the PR.
MERGE_VALUE_OPTIONS = {
    "gh": ("-t", "--subject", "-b", "--body", "-F", "--body-file", "-A", "--author-email", "--match-head-commit"),
    "glab": ("-m", "--message", "--squash-message", "--sha"),
}
API_FIELD_OPTIONS = ("-f", "-F", "--field", "--raw-field", "--input")
API_VALUE_OPTIONS = API_FIELD_OPTIONS + (
    "-X", "--method", "-H", "--header", "-q", "--jq", "-t", "--template", "--hostname", "--cache", "-p", "--preview",
)
GRAPHQL_WRITES = re.compile(
    r"mergePullRequest|enablePullRequestAutoMerge|mergeRequestAccept|mergeBranch|createCommitOnBranch"
    r"|(create|update|delete)Ref|(create|update|delete)BranchProtection"
)
LOOKUP_TIMEOUT = 5
MAX_DEPTH = 3


class Denied(Exception):
    """A command that stays with the human."""


class Unreadable(Denied):
    """A command the guard cannot judge; a clearer spelling may pass."""


def one_line(command):
    """The command without comments, with unquoted newlines turned into `;`."""
    text = HEREDOC.sub(lambda m: m.group(3), command.replace("\\\n", " "))
    out, quote, index = [], None, 0
    while index < len(text):
        char = text[index]
        if char == "\\" and quote != "'":
            out.append(text[index:index + 2])
            index += 2
            continue
        word_start = index == 0 or text[index - 1] in " \t\n;&|()"
        if quote:
            quote = None if char == quote else quote
        elif char in "'\"":
            quote = char
        elif word_start and DESCRIPTOR.match(text, index):  # the `2` of `2>&1`
            index = DESCRIPTOR.match(text, index).end()
            continue
        elif char == "#" and word_start:
            end = text.find("\n", index)
            index = len(text) if end == -1 else end
            continue
        elif char == "\n":
            char = " ; "
        out.append(char)
        index += 1
    return "".join(out)


def segments(command):
    """The simple commands of a shell line, each as a list of words without
    its redirections."""
    text = one_line(command)
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:  # unbalanced quotes: split roughly
        tokens = re.sub(r"([;&|()])", r" \1 ", text).split()
    words, target = [], False
    for token in tokens:
        if PUNCTUATION.fullmatch(token):
            if re.search(r"[<>]", token) and not re.search(r"[()]", token):
                target = True
                continue
            if words:
                yield words
            words = []
        elif not target:
            words.append(token)
        target = False
    if words:
        yield words


def program(words):
    """The words from the program on: keywords, assignments and wrappers like
    `timeout 60` are dropped."""
    while words:
        name = os.path.basename(words[0])
        if words[0] in KEYWORDS or ASSIGNMENT.fullmatch(words[0]):
            words = words[1:]
        elif name in WRAPPERS:
            words = words[1:]
            while words and words[0].startswith("-"):
                words = words[2:] if words[0] in ("-n", "-s", "-k") else words[1:]
            if name == "timeout":
                words = words[1:]  # the duration
        else:
            break
    return words


def output(args, cwd):
    """Trimmed stdout of a command, or None when it fails."""
    try:
        result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=LOOKUP_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def short_flag(args, letter):
    """True when a bundle of one-letter flags holds `letter`."""
    return any(re.fullmatch(r"-[a-zA-Z]*" + letter + r"[a-zA-Z]*", a) for a in args)


class Check:
    def __init__(self, cwd, merge_into):
        self.cwd = cwd
        self.merge_into = merge_into
        self.switched = {}  # directory -> branch checked out earlier in this command

    def branch(self, cwd):
        return self.switched.get(cwd) or output(["git", "symbolic-ref", "--quiet", "--short", "HEAD"], cwd)

    def protected(self, branch, cwd):
        if branch in ("main", "master") or branch.startswith("release/"):
            return True
        head = output(["git", "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"], cwd)
        return bool(head) and branch == head.split("/", 1)[-1]

    def may_merge(self, branch, cwd):
        return branch in self.merge_into or not self.protected(branch, cwd)

    def run(self, command, depth=0):
        for words in segments(command):
            words = program(words)
            if not words:
                continue
            name, rest = os.path.basename(words[0]), words[1:]
            if name == "cd" and rest:
                target = os.path.expanduser(os.path.expandvars(rest[0]))
                self.cwd = os.path.normpath(os.path.join(self.cwd, target))
            elif name == "git":
                self.git(rest)
            elif name in ("gh", "glab"):
                self.host(name, rest)
            elif depth < MAX_DEPTH and name == "eval":
                self.run(" ".join(rest), depth + 1)
            elif depth < MAX_DEPTH and name in SHELLS:
                for index, word in enumerate(rest[:-1]):
                    if re.fullmatch(r"-[a-z]*c", word):
                        self.run(rest[index + 1], depth + 1)
                        break

    def git(self, words):
        cwd = self.cwd
        while words and words[0].startswith("-"):
            if words[0] == "-C" and len(words) > 1:
                cwd = os.path.normpath(os.path.join(cwd, os.path.expanduser(words[1])))
                words = words[2:]
            elif words[0] in GIT_VALUE_OPTIONS:
                words = words[2:]
            else:
                words = words[1:]
        if not os.path.isdir(cwd):
            cwd = self.cwd
        if not words:
            return
        sub, args = words[0], words[1:]
        if sub in ("checkout", "switch"):
            self.switch(args, cwd)
        elif sub == "push":
            self.push(args, cwd)
        elif sub == "merge":
            self.merge(args, cwd)
        elif sub == "pull":
            self.pull(args, cwd)

    def switch(self, args, cwd):
        """Remembers the branch a `checkout` or `switch` moves to. A path such
        as `.` is not a branch."""
        if "--" in args:
            return
        for index, arg in enumerate(args[:-1]):
            if arg in ("-b", "-B", "-c", "-C"):
                self.switched[cwd] = args[index + 1]
                return
        names = [a for a in args if not a.startswith("-")]
        if names and any(
            output(["git", "rev-parse", "--verify", "--quiet", prefix + names[0]], cwd)
            for prefix in ("refs/heads/", "refs/remotes/origin/")
        ):
            self.switched[cwd] = names[0]

    def push(self, args, cwd):
        positional, index = [], 0
        while index < len(args):
            arg = args[index]
            if "merge_request.merge" in arg:
                raise Denied("merging through a push option")
            if arg in PUSH_VALUE_OPTIONS:
                if "merge_request.merge" in " ".join(args[index + 1:index + 2]):
                    raise Denied("merging through a push option")
                index += 2
                continue
            if arg == "--force" or short_flag([arg], "f"):
                raise Denied("a force push")
            if arg == "--delete" or short_flag([arg], "d"):
                raise Denied("deleting a remote branch")
            if arg in ("--mirror", "--all", "--prune"):
                raise Denied(f"git push {arg}")
            if not arg.startswith("-"):
                positional.append(arg)
            index += 1
        targets = []
        for spec in positional[1:]:
            if spec.startswith("+"):
                raise Denied("a force push")
            if spec.startswith(":"):
                raise Denied("deleting a remote branch")
            targets.append(spec.split(":", 1)[-1])
        if not targets:
            targets = ["HEAD"]
            # With these settings a bare push goes to the upstream branch.
            if output(["git", "config", "push.default"], cwd) in ("upstream", "tracking"):
                upstream = output(["git", "rev-parse", "--abbrev-ref", "@{upstream}"], cwd)
                if upstream:
                    targets.append(upstream.split("/", 1)[-1])
        for target in targets:
            if target in ("HEAD", "@"):
                target = self.branch(cwd) or ""
            if "$" in target or "`" in target:
                raise Unreadable("a push to a branch written as a variable; write the branch name itself")
            target = re.sub(r"^(refs/)?heads/", "", target)
            if target and self.protected(target, cwd):
                raise Denied(f"a direct push to the protected branch {target}")

    def merge(self, args, cwd):
        if "--abort" in args or "--quit" in args:
            return
        branch = self.branch(cwd)
        refs = [a for a in args if not a.startswith("-")]
        if "--ff-only" in args and refs and all(r.startswith("origin/") for r in refs):
            return  # updating a local branch from its remote
        if branch and not self.may_merge(branch, cwd):
            raise Denied(f"a merge into the protected branch {branch}")

    def pull(self, args, cwd):
        branch = self.branch(cwd)
        sources = [a for a in args if not a.startswith("-")][1:]
        if branch and any(s != branch for s in sources) and not self.may_merge(branch, cwd):
            raise Denied(f"a merge into the protected branch {branch}")

    def host(self, name, words):
        repo, plain, index = [], [], 0
        while index < len(words):
            word = words[index]
            if word in ("-R", "--repo") and index + 1 < len(words):
                repo = ["-R", words[index + 1]]
                index += 2
                continue
            if word.startswith("--repo="):
                repo = ["-R", word.split("=", 1)[1]]
            else:
                plain.append(word)
            index += 1
        if plain[:2] == ["repo", "delete"]:
            raise Denied("deleting a repository")
        if plain[:1] == ["api"]:
            self.api(plain[1:])
        group = "pr" if name == "gh" else "mr"
        if len(plain) < 2 or plain[0] != group or plain[1] not in ("merge", "accept"):
            return
        args = plain[2:]
        if "--delete-branch" in args or "--remove-source-branch" in args or short_flag(args, "d"):
            raise Denied("deleting a branch with a merge")
        if "--admin" in args or "--auto" in args:
            raise Denied("a merge that skips the checks or happens later (--admin, --auto)")
        selector, index = None, 0
        while index < len(args) and selector is None:
            if args[index] in MERGE_VALUE_OPTIONS[name]:
                index += 2
                continue
            if not args[index].startswith("-"):
                selector = args[index]
            index += 1
        query = [name, group, "view"] + ([selector] if selector else []) + repo
        if name == "gh":
            target = output(query + ["--json", "baseRefName", "--jq", ".baseRefName"], self.cwd)
        else:
            try:
                target = json.loads(output(query + ["--output", "json"], self.cwd) or "")["target_branch"]
            except (ValueError, KeyError, TypeError):
                target = None
        if not target:
            raise Unreadable("a merge whose target branch cannot be read; name the PR number and repository")
        if not self.may_merge(target, self.cwd):
            raise Denied(f"a merge into the protected branch {target}")

    def api(self, args):
        """Judges the endpoint, not the text of the fields: a reply that names
        a file is not a merge."""
        method, fields, endpoint, index = None, False, "", 0
        while index < len(args):
            arg = args[index]
            if arg in ("-X", "--method") and index + 1 < len(args):
                method = args[index + 1].upper()
            elif arg.startswith("--method="):
                method = arg.split("=", 1)[1].upper()
            elif arg.startswith("-X") and len(arg) > 2:
                method = arg[2:].upper()
            elif arg.split("=", 1)[0] in API_FIELD_OPTIONS:
                fields = True
            if arg in API_VALUE_OPTIONS:
                index += 2
                continue
            if not arg.startswith("-") and not endpoint:
                endpoint = arg.split("?", 1)[0]
            index += 1
        method = method or ("POST" if fields else "GET")
        if endpoint.rstrip("/").endswith("graphql"):
            if GRAPHQL_WRITES.search(" ".join(args)):
                raise Denied("merging or changing branches through the API")
            return
        if method == "DELETE":
            raise Denied("a DELETE request")
        if method == "GET":
            return
        if re.search(r"/merges?(/|$)", endpoint):
            raise Denied("a merge through the API (use the merge command of the CLI)")
        if re.search(r"/git/refs|/contents/|/repository/(commits|branches|files)", endpoint):
            raise Denied("writing to a branch through the API")
        if re.search(r"/protection|protected_branches|rulesets", endpoint):
            raise Denied("changing branch protection")


def marker_forms(directory):
    """The ways a command can spell a directory."""
    forms = [directory]
    home = os.path.expanduser("~")
    if directory.startswith(home + os.sep):
        tail = directory[len(home):]
        forms += ["~" + tail, "$HOME" + tail, "${HOME}" + tail]
    return forms


def touches_marker(command):
    directory = settings_lib.marker_dir()
    if any(form in command for form in marker_forms(directory)):
        return True
    # `cd <home> && ... autonomy/<file>`
    base = marker_forms(os.path.dirname(directory))
    return bool(re.search(r"\bautonomy/", command)) and any(form in command for form in base)


def only_the_human(what):
    return f"{what}: only the human turns autonomous mode on"


def judge(event):
    """Raises Denied for a call that stays with the human."""
    tool = event.get("tool_name")
    tool_input = event.get("tool_input")
    if not isinstance(tool, str) or not isinstance(tool_input, dict):
        return
    cwd = event.get("cwd") or os.getcwd()
    if tool in EDIT_TOOLS:
        path = tool_input.get("file_path") or tool_input.get("notebook_path")
        if isinstance(path, str) and settings_lib.is_inside(path, settings_lib.marker_dir(), cwd):
            raise Denied(only_the_human("writing the mode marker"))
        return
    if tool in SCHEDULE_TOOLS:
        if COMMAND_NAME in str(tool_input.get("prompt", "")):
            raise Denied(only_the_human("scheduling the autonomous command"))
        return
    if tool.startswith("mcp__"):
        if any(isinstance(v, str) and v.lstrip().startswith(COMMAND_NAME) for v in tool_input.values()):
            raise Denied(only_the_human("sending the autonomous command"))
        return
    command = tool_input.get("command")
    if tool not in SHELL_TOOLS or not isinstance(command, str):
        return
    if touches_marker(command):
        raise Denied(only_the_human("touching the mode marker"))
    if COMMAND_NAME in command and any(
        program(words) and os.path.basename(program(words)[0]) == "claude" for words in segments(command)
    ):
        raise Denied(only_the_human("passing the autonomous command to another session"))
    marker = settings_lib.load_marker(event.get("session_id"))
    if marker:
        Check(cwd, marker.get("merge_into") or []).run(command)


def main():
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict) or settings_lib is None:
            return
        judge(event)
        return
    except Unreadable as denied:
        reason = f"Refused: {denied}."
    except Denied as denied:
        reason = (
            f"Refused: {denied}. In autonomous mode this stays with the human. Do not work around it: "
            "write it to open-questions.md and continue other work."
        )
    except Exception:  # fail open
        return
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        },
        sys.stdout,
    )


if __name__ == "__main__":
    main()
