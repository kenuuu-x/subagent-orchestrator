#!/usr/bin/env python3
"""Structural contract for the plugin.

Fails when:
- a file mentions a platform-specific word, or has Cyrillic text outside the
  Russian README and its diagrams (`README.ru.md`, `docs/assets/*.ru*.svg`);
- a file holds something that looks private (see CATEGORIES);
- a file or a file name holds a word of the local private list (optional,
  never committed: `private-words.txt` in `$SUBAGENT_ORCHESTRATOR_HOME`, else
  `~/.subagent-orchestrator/`; one word or phrase per line, `#` comments,
  matched without case as a substring; the word is never printed);
- the instruction texts exceed their word budget;
- a skill, agent or command has broken frontmatter;
- a relative markdown link does not resolve;
- an `orchestrator:<name>` reference names neither an agent nor a command that
  exists;
- manifests disagree on name or version;
- neither a README nor `docs/` has a role and model table;
- a table of a README or of `docs/` states models and efforts that no row of the role table in
  roles-and-models.md has;
- a user-facing marker (home override line, pass goal, verdict line) is spelled
  differently from the spec;
- a stale work-home path from 0.1.0 appears anywhere;
- the implementer description does not name all six pass goals;
- a tracker or code-host adapter is missing or lacks one of its fixed headings;
- an integration name (a code host or tracker product) appears outside the
  adapters, the setup reference, the settings hook module and the user
  documents (READMEs, `docs/`);
- a settings marker (path, language rule, custom-roles rule) is missing from
  the spec, the skill, the setup reference or the README (the README is held
  to short phrases, not to exact sentences);
- the settings example in the setup reference fails `validate_settings()`;
- the PreToolUse matcher does not cover the settings-file writes;
- a hook command runs a missing script;
- the context hook is not registered for UserPromptSubmit and SessionStart
  `compact|resume`.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "orchestrator"

# Stack words: the plugin is generic. Private names are not listed here, they
# come from the local private list.
PLATFORM_WORDS = re.compile(
    r"yandex(?![ -]tracker)|gradle|android|\bios\b"
    r"|maestro|emulator|figma|studioprojects",
    re.IGNORECASE,
)
CYRILLIC = re.compile(r"[а-яё]", re.IGNORECASE)
# The only Russian files: the translated README and its diagrams.
TRANSLATION = re.compile(r"README\.ru\.md|docs/assets/[^/]+\.ru(?:-[a-z]+)?\.svg")

# Public categories of text that must not appear in a public repository. Each
# entry is (name, pattern, allowed(match) -> bool). The matched text is never
# printed.
SAMPLE_TICKETS = {"ABC-123", "QUEUE-123", "ENG-123"}
STANDARD_PREFIXES = {"UTF", "SHA", "ISO", "RFC"}
EXAMPLE_DOMAINS = ("example.com", "example.org", "example.net")
ADDRESS_SAMPLES = {"git@github.com", "git@gitlab.com", "noreply@anthropic.com"}
MENTION_SAMPLES = {"login", "me"}
URL_HOSTS = {
    "agentskills.io", "cli.github.com", "code.claude.com", "developers.openai.com",
    "docs.claude.com", "docs.github.com", "docs.gitlab.com", "github.com",
    "gitlab.com", "img.shields.io", "learn.chatgpt.com", "semver.org",
    "www.conventionalcommits.org", "www.w3.org", "localhost", "127.0.0.1",
}


def _is_example_host(host):
    return any(host == d or host.endswith("." + d) for d in EXAMPLE_DOMAINS)


def _allowed_email(match):
    text = match.group(0).lower()
    return text in ADDRESS_SAMPLES or _is_example_host(text.rsplit("@", 1)[1])


def _allowed_ticket(match):
    return match.group(0) in SAMPLE_TICKETS or match.group(1) in STANDARD_PREFIXES


def _allowed_url(match):
    host = match.group(1).lower().rstrip(".")
    return host in URL_HOSTS or _is_example_host(host)


def _never(match):
    return False


CATEGORIES = (
    ("personal home path", re.compile(
        r"(?:(?<![\w.>}-])/(?:Users|home)/|\b[A-Z]:\\+Users\\+)(?!dev(?![\w.-]))\w[\w.-]*"
    ), _never),
    ("e-mail address", re.compile(
        r"[\w.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
    ), _allowed_email),
    ("private IP address", re.compile(
        r"(?<![\d.])(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01])"
        r"|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7]))\.\d{1,3}\.\d{1,3}(?!\.?\d)"
    ), _never),
    ("internal host name", re.compile(
        r"(?<![\w.-])(?:[a-z0-9-]+\.)+(?:internal|local|corp|lan|intranet)(?![\w(-]|\.\w)",
        re.IGNORECASE,
    ), _never),
    ("ticket key", re.compile(r"(?<![\w-])([A-Z][A-Z0-9]+)-\d+(?!\w)"), _allowed_ticket),
    ("token or key", re.compile(
        r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|glpat-[\w-]{20,}"
        r"|(?<![\w-])sk-[\w-]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}"
        r"|AIza[\w-]{35}|eyJ[\w-]{10,}\.eyJ[\w-]{10,}\.|-----BEGIN [A-Z ]*PRIVATE KEY"
    ), _never),
    ("@login mention", re.compile(
        r"(?<![\w.@/$+-])@([A-Za-z][A-Za-z0-9-]*)(?![\w(-]|\.\w)"
    ), lambda match: match.group(1).lower() in MENTION_SAMPLES),
    ("URL outside the allow list", re.compile(
        r"(?:https?|ssh|git|s?ftp|wss?)://(?:[^\s/\"'`<>]*@)?([A-Za-z0-9.-]+)", re.IGNORECASE
    ), _allowed_url),
    ("service host name", re.compile(
        r"(?<![\w.@/-])((?:git|gitlab|jira|confluence|wiki|ci|jenkins|vpn|registry|nexus"
        r"|grafana|youtrack|teamcity|artifactory)(?:\.[a-z0-9-]+)+\.[a-z]{2,})(?![\w-]|\.\w)",
        re.IGNORECASE,
    ), _allowed_url),
)
DECORATOR = re.compile(r"^\s*@[A-Za-z_][\w.]*(?:\(.*)?$")

# Word budgets of the instruction texts. A new rule has to replace an old one.
# The first two are today's size, rounded up; the targets are 8000 and 17500.
START_SET_LIMIT = 9450
TOTAL_LIMIT = 17600
CODEX_ADAPTER_LIMIT = 900
# Read only when the human turns the mode on, so it has its own ceiling.
AUTONOMOUS_LIMIT = 850

# Integration names are product features, not company words: the adapters, the
# setup reference and the settings hook module (both hold the schema enums) and
# the README may name them.
# Any other file (the generic flow text) may not.
INTEGRATION = re.compile(r"gitlab|\bglab\b|yandex[ -]tracker", re.IGNORECASE)
REFS = PLUGIN / "skills" / "orchestrator" / "references"
ADAPTERS = REFS / "adapters"
HOOKS = PLUGIN / "hooks"
INTEGRATION_ALLOWED = {
    REFS / "setup.md", HOOKS / "orchestrator_settings.py", HOOKS / "autonomy-guard.py",
}
# This file spells out the platform words and integration names on purpose.
# Private words and the public categories are checked here too.
SELF = Path(__file__).resolve()
AUTONOMOUS_SKILL = PLUGIN / "skills" / "autonomous" / "SKILL.md"
CODEX_ADAPTER = ADAPTERS / "runtime-codex.md"
# Read at the start of every run.
START_SET = (PLUGIN / "skills" / "orchestrator" / "SKILL.md",) + tuple(
    REFS / f"{name}.md"
    for name in ("workflow", "roles-and-models", "briefs", "parallel-work", "task-files", "setup")
)

TRACKER_ADAPTERS = (
    "tracker-github-issues", "tracker-mcp", "tracker-jira", "tracker-linear",
    "tracker-yandex-tracker", "tracker-other",
)
TRACKER_HEADINGS = ("Read a task", "Task id", "Change status", "Comment", "Link a pull request")
HOST_ADAPTERS = ("host-github", "host-gitlab", "host-none")
HOST_HEADINGS = (
    "Check access", "Find or open", "Review threads", "Reply and resolve",
    "Checks and approval", "Merge",
)

# Work-home paths of 0.1.0. The layout is per project now, so they must not
# come back. This test is the only file that spells them out.
STALE_PATHS = re.compile(r"<home>/(?:orchestrator\.md|tasks\b)")
PASS_GOALS = ("implementation", "review fixes", "publish", "PR comments", "merge base", "merge")

TEXT_SUFFIXES = {".md", ".json", ".py", ".sh", ".yaml", ".yml", ".txt"}
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
AGENT_REF = re.compile(r"orchestrator:([a-z][a-z-]*)")

errors = []


def fail(path, message):
    errors.append(f"{path.relative_to(ROOT)}: {message}")


def text_files():
    for path in sorted(ROOT.rglob("*")):
        if ".git" in path.parts or not path.is_file():
            continue
        if path.suffix in TEXT_SUFFIXES or path.name in {"LICENSE", ".gitignore"}:
            yield path


def frontmatter(path):
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 4)
    if end == -1:
        return None
    fields = {}
    for line in text[4:end].splitlines():
        if ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    return fields


def repository_files():
    """Every file that could be committed: tracked and untracked but not
    ignored. Without git, everything but caches."""
    if (ROOT / ".git").exists():
        listed = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True, check=True,
        ).stdout.decode("utf-8")
        paths = [ROOT / name for name in listed.split("\0") if name]
    else:
        paths = [p for p in ROOT.rglob("*") if "__pycache__" not in p.parts]
    return sorted(p for p in paths if p.is_file())


def private_words_path():
    home = os.environ.get("SUBAGENT_ORCHESTRATOR_HOME") or "~/.subagent-orchestrator"
    return Path(home).expanduser() / "private-words.txt"


def load_private_words(path):
    """The words of the local private list; empty when there is no list."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return []
    lines = (line.strip() for line in text.splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def mask(text, words):
    for word in sorted(words, key=len, reverse=True):
        text = re.sub(re.escape(word), "***", text, flags=re.IGNORECASE)
    return text


def user_document(path):
    """A README or a file of `docs/`: text for people, not an instruction."""
    parts = path.relative_to(ROOT).parts
    return parts[0] == "docs" or (len(parts) == 1 and parts[0].startswith("README"))


def translation(path):
    return bool(TRANSLATION.fullmatch(path.relative_to(ROOT).as_posix()))


def category_hits(line, python=False):
    """Names of the public categories that the line matches."""
    hits = []
    for name, pattern, allowed in CATEGORIES:
        if python and name == "@login mention" and DECORATOR.match(line):
            continue
        if any(not allowed(match) for match in pattern.finditer(line)):
            hits.append(name)
    return hits


def check_content(words):
    for path in repository_files():
        relative = str(path.relative_to(ROOT))
        if any(word.casefold() in relative.casefold() for word in words):
            fail(path, "private word in the file name")
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            fail(path, "not UTF-8 text, cannot be checked")
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if any(word.casefold() in line.casefold() for word in words):
                fail(path, f"line {number}: private word")
            for name in category_hits(line, path.suffix == ".py"):
                fail(path, f"line {number}: {name}")
            if path == SELF:
                continue
            if not translation(path) and CYRILLIC.search(line):
                fail(path, f"line {number}: Cyrillic text")
            match = PLATFORM_WORDS.search(line)
            if match:
                fail(path, f"line {number}: forbidden word {match.group(0)!r}")
            match = INTEGRATION.search(line)
            allowed = path in INTEGRATION_ALLOWED or ADAPTERS in path.parents or user_document(path)
            if match and not allowed:
                fail(path, f"line {number}: integration name {match.group(0)!r} outside the adapters")


def word_count(path):
    return len(path.read_text(encoding="utf-8").split())


def check_budgets():
    for path in START_SET:
        if not path.is_file():
            fail(path, "start-up file missing")
            return
    start = sum(word_count(path) for path in START_SET)
    if start > START_SET_LIMIT:
        fail(START_SET[0], f"start-up set has {start} words, budget {START_SET_LIMIT}")
    texts = [
        path for folder in ("skills", "agents")
        for path in (PLUGIN / folder).rglob("*.md") if path not in (CODEX_ADAPTER, AUTONOMOUS_SKILL)
    ]
    total = sum(word_count(path) for path in texts)
    if total > TOTAL_LIMIT:
        fail(PLUGIN, f"skills, references and agents have {total} words, budget {TOTAL_LIMIT}")
    if AUTONOMOUS_SKILL.is_file() and word_count(AUTONOMOUS_SKILL) > AUTONOMOUS_LIMIT:
        fail(AUTONOMOUS_SKILL, f"over the budget of {AUTONOMOUS_LIMIT} words")
    if CODEX_ADAPTER.is_file() and word_count(CODEX_ADAPTER) > CODEX_ADAPTER_LIMIT:
        fail(CODEX_ADAPTER, f"over the budget of {CODEX_ADAPTER_LIMIT} words")


def check_adapters():
    for names, headings in ((TRACKER_ADAPTERS, TRACKER_HEADINGS), (HOST_ADAPTERS, HOST_HEADINGS)):
        for name in names:
            path = ADAPTERS / f"{name}.md"
            if not path.is_file():
                fail(path, "adapter missing")
                continue
            lines = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()}
            for heading in headings:
                if f"## {heading}" not in lines:
                    fail(path, f"missing heading '## {heading}'")


def check_stale_paths():
    for path in text_files():
        if path == Path(__file__).resolve():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            match = STALE_PATHS.search(line)
            if match:
                fail(path, f"line {number}: stale path {match.group(0)!r}")


def check_implementer_description():
    path = PLUGIN / "agents" / "implementer.md"
    description = (frontmatter(path) or {}).get("description", "")
    for goal in PASS_GOALS:
        # "merge" alone must not be satisfied by "merge base".
        tail = r"(?! base)" if goal == "merge" else ""
        if not re.search(rf"(?<![\w-]){re.escape(goal)}(?![\w-]){tail}", description):
            fail(path, f"description does not name the pass goal {goal!r}")


def check_frontmatter():
    agents = set()
    for path in sorted((PLUGIN / "agents").glob("*.md")):
        fields = frontmatter(path)
        if not fields:
            fail(path, "missing frontmatter")
            continue
        if fields.get("name") != path.stem:
            fail(path, f"name {fields.get('name')!r} does not match file name")
        if not fields.get("description"):
            fail(path, "missing description")
        if "model" in fields or "effort" in fields:
            fail(path, "model/effort must come from the caller, not frontmatter")
        agents.add(path.stem)
    for path in sorted((PLUGIN / "skills").glob("*/SKILL.md")):
        fields = frontmatter(path)
        if not fields:
            fail(path, "missing frontmatter")
            continue
        if fields.get("name") != path.parent.name:
            fail(path, f"name {fields.get('name')!r} does not match directory")
        if not fields.get("description", "").startswith("Use when"):
            fail(path, "description must start with 'Use when'")
        if fields.get("disable-model-invocation") != "true":
            fail(path, "skills are read by path and need disable-model-invocation: true")
    for path in sorted((PLUGIN / "commands").glob("*.md")):
        fields = frontmatter(path)
        if not fields or not fields.get("description"):
            fail(path, "missing description")
        elif fields.get("disable-model-invocation") != "true":
            fail(path, "commands need disable-model-invocation: true")
    expected = {"scout", "planner", "implementer", "reviewer", "tester", "visual-checker"}
    if agents != expected:
        fail(PLUGIN / "agents", f"agents {sorted(agents)} != {sorted(expected)}")
    return agents


def check_links_and_refs(agents):
    # `orchestrator:<name>` is an agent or a command of this plugin.
    names = agents | {path.stem for path in (PLUGIN / "commands").glob("*.md")}
    for path in text_files():
        if path.suffix != ".md":
            continue
        text = path.read_text(encoding="utf-8")
        for target in LINK.findall(text):
            if re.match(r"^[a-z]+:", target) or target.startswith("#"):
                continue
            file_part = target.split("#", 1)[0]
            if file_part and not (path.parent / file_part).exists():
                fail(path, f"broken link {target}")
        for name in AGENT_REF.findall(text):
            if name not in names:
                fail(path, f"unknown agent or command orchestrator:{name}")


def check_manifests():
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    plugin = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    entry = next((p for p in market["plugins"] if p["name"] == plugin["name"]), None)
    if entry is None:
        fail(ROOT / ".claude-plugin" / "marketplace.json", "plugin entry missing")
    elif entry["version"] != plugin["version"]:
        fail(PLUGIN / ".claude-plugin" / "plugin.json", "version differs from marketplace")
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())
    if "PreToolUse" not in hooks.get("hooks", {}):
        fail(PLUGIN / "hooks" / "hooks.json", "PreToolUse hook missing")


MODELS = "opus|sonnet|haiku"
EFFORTS = "low|medium|high|xhigh"
# `model / effort`; one known half is enough, so a misspelled or unknown other
# half is compared (and refused) instead of being overlooked.
MODEL_CELL = re.compile(
    rf"\b(?:({MODELS})\s*/\s*(?!(?:{MODELS})\b)([a-z]+)"
    rf"|(?!(?:{EFFORTS})\b)([a-z]+)\s*/\s*({EFFORTS}))\b"
)


def model_rows(text):
    """`(agent names, model cells)` of every table row that states a model
    with an effort."""
    rows = []
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = [re.sub(r"[`*]", "", c).lower() for c in line.strip().strip("|").split("|")]
        # Only the pairs count: notes around them may be reworded or translated.
        models = tuple(
            " + ".join(" / ".join(filter(None, pair)) for pair in MODEL_CELL.findall(c))
            for c in cells[1:] if MODEL_CELL.search(c)
        )
        if models:
            rows.append((set(AGENT_REF.findall(cells[0])), models))
    return rows


def role_table_errors(readme, reference):
    """Rows of a user document that contradict the reference table. The n-th
    row naming an agent is compared with the n-th reference row naming it (the
    review row, then the re-review row); a row naming none may match any. A
    document may drop or reword rows."""
    known = model_rows(reference)
    errors, seen = [], {}
    for agents, models in model_rows(readme):
        allowed = [other for _, other in known]
        for agent in agents:
            index = seen.get(agent, 0)
            seen[agent] = index + 1
            own = [other for names, other in known if agent in names]
            allowed = [o for o in allowed if o in own[index:index + 1]]
        if models not in allowed:
            errors.append(" | ".join(models))
    return errors


def check_role_tables():
    reference = REFS / "roles-and-models.md"
    text = reference.read_text(encoding="utf-8")
    if "| Role | Light | Medium | Hard |" not in text:
        fail(reference, "role table missing")
        return
    documents = sorted([*ROOT.glob("README*.md"), *ROOT.glob("docs/**/*.md")])
    if not any(model_rows(path.read_text(encoding="utf-8")) for path in documents):
        fail(ROOT / "README.md", "no role and model table in the README or docs/")
    for path in documents:
        for row in role_table_errors(path.read_text(encoding="utf-8"), text):
            fail(path, f"models differ from roles-and-models.md: {row}")


def check_markers():
    home = "Subagent orchestrator home: <absolute path>"
    goals = PASS_GOALS
    runs = "<home>/projects/<project-key>/runs/<run-id>.md"
    settings = "<home>/projects/<project-key>/settings.json"
    language = "Repository artifacts keep the project's own language"
    # The rule under the role table: custom roles are not rows of the table.
    roles_rule = "Custom roles come from the settings"
    tasks = "<home>/projects/<project-key>/tasks/<task-id>/"
    verdicts = ("APPROVE (<n> findings)", "REQUEST CHANGES (<n> findings)", "BLOCKED (<n> findings): <reason>")
    refs = PLUGIN / "skills" / "orchestrator" / "references"
    wanted = [
        (ROOT / "README.md", ["Subagent orchestrator home:"]),
        (ROOT / "docs" / "spec.md", [home, runs, tasks, settings, language, roles_rule, *verdicts]),
        (PLUGIN / "skills" / "orchestrator" / "SKILL.md", [home, runs, tasks, settings, language]),
        (refs / "task-files.md", [home, runs, tasks, settings, "- Status:", "- Sessions:"]),
        (refs / "setup.md", [settings, language]),
        (refs / "roles-and-models.md", [roles_rule]),
        (PLUGIN / "skills" / "code-review" / "SKILL.md", list(verdicts)),
        (PLUGIN / "agents" / "reviewer.md", list(verdicts)),
        (refs / "briefs.md", [f"`{goal}`" for goal in goals]),
        (PLUGIN / "agents" / "implementer.md", [f"`{goal}`" for goal in goals]),
    ]
    for path, needles in wanted:
        text = path.read_text(encoding="utf-8")
        for needle in needles:
            if needle not in text:
                fail(path, f"missing {needle!r}")
    # The README is prose for people: hold it to short phrases.
    readme = ROOT / "README.md"
    text = " ".join(readme.read_text(encoding="utf-8").split())
    for phrase in (r"own\s+language", r"custom\s+roles?"):
        if not re.search(phrase, text, re.IGNORECASE):
            fail(readme, f"missing a sentence matching {phrase!r}")
    template = refs / "task-files.md"
    if "Complexity class:" in template.read_text(encoding="utf-8"):
        fail(template, "state.md uses 'Complexity:', never 'Complexity class:'")


def check_settings_example():
    """The JSON example of the setup reference passes the hook's schema check
    (not the existence check: the example's instruction file does not exist)."""
    sys.path.insert(0, str(HOOKS))
    import orchestrator_settings

    path = REFS / "setup.md"
    text = path.read_text(encoding="utf-8")
    section = text.find("## Schema, version 2")
    match = re.search(r"```json\n(.*?)\n```", text[section:], re.DOTALL) if section != -1 else None
    if not match:
        fail(path, "settings example (```json block under '## Schema, version 2') missing")
    else:
        try:
            data = json.loads(match.group(1))
        except ValueError as error:
            fail(path, f"settings example is not valid JSON: {error}")
        else:
            for error in orchestrator_settings.validate_settings(data):
                fail(path, f"settings example: {error}")


def check_settings_matcher():
    """The PreToolUse matcher covers every tool that can change a settings
    file, so the hook can check the write."""
    hooks = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))
    matchers = [entry.get("matcher", "") for entry in hooks.get("hooks", {}).get("PreToolUse", [])]
    for tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        if not any(tool in matcher.split("|") for matcher in matchers):
            fail(HOOKS / "hooks.json", f"PreToolUse matcher does not cover {tool}")


def check_hook_scripts():
    """Every hook command runs a script that exists."""
    hooks = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8")).get("hooks", {})
    for event, entries in hooks.items():
        for entry in entries:
            for hook in entry.get("hooks", []):
                for name in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([^\"\s]+)", hook.get("command", "")):
                    if not (PLUGIN / name).is_file():
                        fail(HOOKS / "hooks.json", f"{event} runs a missing script {name}")


def check_context_hook():
    """The context hook is registered for every prompt and for compaction
    and resume."""
    hooks = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8")).get("hooks", {})
    context = "hooks/orchestrator-context.py"
    for event, matcher in (("UserPromptSubmit", None), ("SessionStart", "compact|resume")):
        if not any(
            entry.get("matcher") == matcher
            and any(context in hook.get("command", "") for hook in entry.get("hooks", []))
            for entry in hooks.get(event, [])
        ):
            fail(HOOKS / "hooks.json", f"{event} does not run {context} (matcher {matcher})")


def main():
    path = private_words_path()
    try:
        words = load_private_words(path)
    except (OSError, UnicodeDecodeError):
        print("private word list exists but cannot be read")
        return 1
    check_content(words)
    # The other checks read text: stop here when a file cannot be read.
    if any("not UTF-8 text" in error for error in errors):
        print(mask("\n".join(errors), words))
        return 1
    check_budgets()
    check_stale_paths()
    check_adapters()
    agents = check_frontmatter()
    check_implementer_description()
    check_links_and_refs(agents)
    check_manifests()
    check_role_tables()
    check_markers()
    check_settings_example()
    check_settings_matcher()
    check_hook_scripts()
    check_context_hook()
    if errors:
        print(mask("\n".join(errors), words))
        print(f"\n{len(errors)} contract error(s)")
        return 1
    checked = f"{len(words)} words" if words else "no local list, not checked"
    print(f"private words: {checked}")
    print("contract OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
