# subagent-orchestrator — design spec

A Claude Code plugin that coordinates one or more development tasks from a
single session. Every role (research, plan, code, review, tests, screenshots,
mechanics) is a subagent with its own model and effort. The human approves the
plan before any code and reviews the pull request at the end, unless the
human turned on autonomous mode.

This spec records the decisions, names and paths. Each behaviour is described
once, in the file that carries it out:

| Behaviour | File |
|---|---|
| Task flow, phases, checkpoints, branches, PR size, fix loop | `skills/orchestrator/SKILL.md`, `references/workflow.md` |
| Role and model table, complexity class, subagent economy | `references/roles-and-models.md` |
| Brief contents, pass goals | `references/briefs.md` |
| What may run in parallel | `references/parallel-work.md` |
| Project, run and task layout, templates, resume | `references/task-files.md` |
| Interview, settings schema, change path, custom roles | `references/setup.md` |
| Review procedure and report format | `skills/code-review/SKILL.md` |
| Publish, PR comments, merge | `skills/pull-request/SKILL.md` |
| Autonomous mode | `skills/autonomous/SKILL.md` |
| Host and tracker commands, adapter choice | `references/adapters/` |
| Hook rules and their limits | the header of each file in `hooks/` |

Paths in the table are relative to `plugins/orchestrator/`; `references/` means
`skills/orchestrator/references/`. Every file must agree with this spec.

## Decisions

- English everywhere in the plugin (skills, agents, commands, README, tests).
  The only exception is `README.ru.md`, the Russian translation of the README,
  and its diagrams (`docs/assets/*.ru*.svg`).
- Generic and stack-agnostic: no company or platform names. Build, test and
  lint commands come from the target repository (`AGENTS.md`, `CLAUDE.md`,
  `README`, its build and CI files), never from the plugin. Prefer no examples
  of them.
- One runtime: subagents inside one orchestrator session. No background
  sessions, no worker scripts, no external dashboards.
- The orchestrator never edits code, never commits and never opens a PR. It
  runs only the git mechanics that touch no code.
- No code before an explicit approval of the plan. The diff stays uncommitted
  until the review is clean. Merge only on the human's explicit request.
- Autonomous mode replaces the approval and the merge request with one command,
  `/orchestrator:autonomous`, that only the human types. A hook records it per
  session; no file, agent or other session can turn it on. Protected branches
  (the default branch, `main`, `master`, `release/*`) are merged into only when
  the command names them with `--merge-into`. The flag is part of the command
  and not a setting, because the orchestrator can change settings.
- Model names in the texts are aliases only: `opus`, `sonnet`, `haiku` (no
  version numbers). The settings name tiers (`strong`, `standard`, `light`);
  `resolve_model` in `hooks/orchestrator_settings.py` is the only place where
  code turns a tier into a model, and a project may map a tier itself.
  Effort values: `low`, `medium`, `high`, `xhigh`. Both are passed on every
  `Agent` call (only a custom role whose tier is `null` gets no model); agent
  files set neither.
- Code hosting and issue tracking go through adapters, one short file per
  integration with fixed headings. The flow text and the `pull-request` skill
  stay host-neutral.
  - Code hosts: GitHub (`gh`), GitLab (`glab`) or none. With no remote, or no
    login, `publish` is a local commit, remarks come in chat and `merge` is a
    local merge.
  - Trackers are optional. GitHub Issues uses `gh`; Jira, Linear,
    Yandex Tracker and any other go through the human's own MCP server. Adapters
    describe operations, never MCP tool names.
  - A task is an issue (`#123`, or a key such as `ABC-123`) or a free-text
    description.
- Integration names (`GitLab`, `glab`, `Yandex Tracker`) are product features.
  In instruction text and code they are allowed only in the adapters,
  `references/setup.md` and `hooks/orchestrator_settings.py` (schema enums);
  user documents (READMEs, `docs/`) may name them.
- Per-project choices (tracker, code host, roles, chat language) come from a
  settings file written by a first-run interview, never from guesses. The file
  lives in the work home, not in the repository, because the answers are
  personal. The plugin never stores a token, a password or a URL with
  credentials.
- Repository artifacts keep the project's own language (code, comments, commit
  messages, PR descriptions, tracker comments). Briefs and reports between
  agents stay in English. Only messages to the human use `chat_language`.
- Each subagent reads project knowledge from the target repository; none of it
  belongs in the plugin.
- Skills and agent files are instructions for a model: short and imperative.

### Word budgets

The contract test counts words. The start-up set (the orchestrator skill and
the six references it reads at start-up) and the whole instruction text (all
files of `skills/` and `agents/`) each have a ceiling, set in
`tests/check_contract.py`. A file that is read only on demand has its own
instead: `skills/autonomous/SKILL.md`, and a future
`adapters/runtime-codex.md`.
A new rule therefore replaces an old one. The targets are 8,000 words for the
start-up set and 17,500 for the whole text; the ceilings only go down.

### Confidentiality

This repository is public. The contract test refuses personal home paths
(other than `/home/dev`), e-mail addresses, private IP addresses, internal host
names, ticket keys other than the documentation samples, token shapes, `@login`
mentions, URLs outside a short allow list and Cyrillic text outside the
translations.

Words that are private to a maintainer are never written into the repository,
not even to ban them. They go into the optional local file
`private-words.txt` in `$SUBAGENT_ORCHESTRATOR_HOME`, else
`~/.subagent-orchestrator/`, one word or phrase per line. The test reads it
when it exists and reports a hit by file and line, without the word. CI has no
such file, so run `scripts/validate.sh` locally before a push.

## Repository layout

```
.claude-plugin/marketplace.json          marketplace "subagent-orchestrator"
.github/workflows/validate.yml           runs scripts/validate.sh, read-only
plugins/orchestrator/
  .claude-plugin/plugin.json             plugin "orchestrator", version 0.3.0
  commands/orchestrate.md                /orchestrator:orchestrate <tasks>
  commands/setup.md                      /orchestrator:setup [setting to change]
  commands/autonomous.md                 /orchestrator:autonomous [tasks] | off
  skills/orchestrator/SKILL.md           entry skill
  skills/orchestrator/references/
    workflow.md  roles-and-models.md  briefs.md  parallel-work.md
    task-files.md  setup.md
    adapters/index.md                    which adapter to use
    adapters/host-github.md  host-gitlab.md  host-none.md
    adapters/tracker-github-issues.md  tracker-mcp.md  tracker-jira.md
    adapters/tracker-linear.md  tracker-yandex-tracker.md  tracker-other.md
  skills/code-review/SKILL.md            read-only review and report format
  skills/pull-request/SKILL.md           host-neutral publish, comments, merge
  skills/autonomous/SKILL.md             what changes in autonomous mode
  agents/                                one file per role, see "Agents"
  hooks/hooks.json
  hooks/subagent-guard.py                PreToolUse rules
  hooks/orchestrator-context.py          re-injects run and settings
  hooks/orchestrator_settings.py         shared settings and path code
  hooks/autonomy-mode.py                 turns the mode on and off, holds a turn
  hooks/autonomy-guard.py                PreToolUse rules of autonomous mode
  scripts/settings_tool.py               checks and writes settings files
tests/check_contract.py                  the structural contract
tests/test_*.py                          unittest for the hooks and the contract
scripts/validate.sh                      runs the contract and the tests
docs/                                    this spec, user guides, README diagrams
README.md, README.ru.md, LICENSE (MIT), .gitignore
```

The four skills have `disable-model-invocation: true`, as do the commands:
they are read by path.

## Names and paths

- Plugin root: the command text has `${CLAUDE_PLUGIN_ROOT}` expanded. The
  orchestrator records it and builds absolute paths from it; subagents cannot
  open relative plugin links.
- Work home: env `SUBAGENT_ORCHESTRATOR_HOME`, else the line
  `Subagent orchestrator home: <absolute path>` in the project's `CLAUDE.md`,
  else `~/.subagent-orchestrator/`.
- Project directory: `<home>/projects/<project-key>/`, the key from the name of
  the main checkout directory.
- Settings file: `<home>/projects/<project-key>/settings.json`, schema version
  2, strict JSON, written by `scripts/settings_tool.py`, which keeps the old
  content beside it. A version 1 file is upgraded in memory and rewritten
  only after the human answered or changed a setting. Custom role instructions:
  `<home>/projects/<project-key>/roles/<name>.md`.
- Run file, one per run: `<home>/projects/<project-key>/runs/<run-id>.md`, run
  id `<YYYYMMDD-HHMM>`. Its `- Run id:`, `- Status: active|finished` and
  `- Sessions:` lines are machine-read. A run is never resumed silently.
- Task directory: `<home>/projects/<project-key>/tasks/<task-id>/` with
  `research.md`, `01-plan.md`, `changes-N.md`, `review-N.md`, `visual-N.md`,
  `test-N.md`, `custom-<name>-N.md`, `remarks-N.md`, `state.md`, `logs/`.
- Task id: `gh-<number>`, a tracker key in lowercase, or a kebab-case slug the
  human confirmed.
- Pass goals of the implementer, used verbatim everywhere: `implementation`,
  `review fixes`, `publish`, `PR comments`, `merge base`, `merge`.
- Verdict, the first line of a review: `APPROVE (<n> findings)`,
  `REQUEST CHANGES (<n> findings)` or `BLOCKED (<n> findings): <reason>`.
- Worktree: `<repo-parent>/<repo-name>-worktrees/<task-id>/`, branch
  `<type>/<task-id>` unless the repository has its own convention. A writer's
  brief carries the standalone line `Worktree: <absolute path>`; there is one
  writer per worktree.
- Brief lines the guard reads: `Task directory: <absolute path>`,
  `Worktree: <absolute path>`, `Complexity: hard`, `Hard part: <files>`.

## Agents

| Agent type | Role | Tools |
|---|---|---|
| `orchestrator:scout` | research | Read, Grep, Glob, Write |
| `orchestrator:planner` | plan | Read, Grep, Glob, Write |
| `orchestrator:implementer` | every pass goal | all but `Agent` |
| `orchestrator:reviewer` | independent review | Read, Grep, Glob, Bash (read-only git and checks) |
| `orchestrator:tester` | writes tests, never runs them | Read, Grep, Glob, Write, Edit |
| `orchestrator:visual-checker` | the only role that opens images | Read, Glob, Write |

Mechanics use the built-in `general-purpose` type. Scout, tester and
visual-checker can be switched off; the rest is the fixed core. A custom role
runs as `general-purpose` with an instruction file, or as an agent type the
human names, never in the plugin's own agent namespace. It is read-only unless
`writes: true`. Custom roles come from the settings, not from the role table;
no document writes the plugin's agent prefix followed by a custom role
name.

Every agent asks when its brief lacks the task directory or a required path,
answers briefly and puts details into files.

## User documents

`README.md`, with details allowed in `docs/`, covers: what the plugin is,
install, requirements, a quick start example, how a task flows, the role and
model table, the complexity class, setup and integrations, the files it
creates, customising, limitations and the license. `README.md` and
`README.ru.md` have the same content: change both together.

## Hooks

All hooks use only the Python standard library and share
`orchestrator_settings.py`. The guard denies a known bad state with a reason
that says how to fix it. The context hook adds the run and its settings to the
orchestrator session, and nothing to other sessions. Both fail open on an
unexpected error: a hook must never break a session. The rules, their order and
what they cannot enforce are in the headers of the hook files.

- The autonomous hooks refuse two things: ending a turn while the run has work,
  and commands that stay with the human. Both read files and command text, not
  the chat, so they work in any language.
- `autonomy-guard.py` names the host CLIs, so the contract allows integration
  names in it.

- The strong-model rule covers `opus` and `fable`, as aliases or full
  `claude-*` ids, except the model of the project's `standard` tier.
- After a crashed writer, check its `agent-<id>.meta.json` or stop it before
  waiting out the worktree lock.
- The context hook renders every value from the settings and the run file as
  quoted one-line data, so that a value cannot add a line or an
  instruction-like block to the context.
