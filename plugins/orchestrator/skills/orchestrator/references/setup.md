# Setup and settings

Each project has one settings file. A first-run interview creates it, and
`/orchestrator:setup` changes it. The orchestrator reads this file at
start-up; subagents get only what their brief says.

## Where and when

- File: `<home>/projects/<project-key>/settings.json`. Home and project key:
  [task-files.md](task-files.md). The file is personal and stays outside the
  repository: you never write the repository, and answers such as your chat
  language or MCP server names must not reach teammates.
- Run the interview before the intake of the first task, when the project has
  no settings file or the file fails the rules below. Also run it on
  `/orchestrator:setup`.
- Write the file only after the human answered, with the Write tool and the
  whole file. The hook refuses Edit; never write it through Bash. Never fill
  answers in yourself or "fix" an invalid file silently: ask, then rewrite.
- The file never holds a token, a password or a URL with credentials. Logins
  stay in the `gh`/`glab` CLIs and in the human's MCP servers.

## Interview

1. Detect defaults with read-only commands: `git remote get-url origin`,
   `gh auth status`, `glab auth status`, and the MCP servers whose tools are
   visible in the session. With an existing file, its values are the defaults.
2. Ask the four numbered questions in one message, each with its default:
   1. Tracker and mode. Tracker: GitHub Issues (`gh`), Jira, Linear,
      Yandex Tracker, another tracker, or none. Every tracker except GitHub
      Issues is read through the human's MCP server: ask for its name. If its
      tools are not visible, tell the human to add the server, and set access
      `none` for now (tasks are free text). Mode: `read-only` (only read tasks)
      or `automate` (also set statuses and comment); `automate` needs three
      status names: start, review, done.
   2. Code host: `github` (`gh`), `gitlab` (`glab`) or `none` (local commits
      only).
   3. Roles. The core is fixed: intake, plan approval, planner, implementer,
      read-only reviewer, checkpoints. Scout, tester and visual-checker can be
      switched off. Custom roles are optional: see "Custom roles".
   4. Chat language: the language of your messages to the human.
3. Validate the answers against the rules below before any write. A rule fails
   because of an answer: ask that question again. Fix only formatting mistakes
   yourself, and tell the human what you changed.
4. Write the instruction file of each custom role first, then write
   `settings.json` with the Write tool, in version 2. The keys that no question
   covers get the defaults of the table below. Set `saved` to today's date.
   Retell the result in two lines: tracker with mode, host, roles, language.

### Language rule

Repository artifacts keep the project's own language. Code, code comments,
commit messages, PR descriptions and tracker comments follow the project's
`AGENTS.md` / `CLAUDE.md` or its history. Briefs and reports between agents stay
in English. Only your messages to the human in chat use `chat_language`.

### Custom roles

A custom role is an extra subagent of one project. Ask for each role: a name,
what it checks or does, its phase, tier and effort. Phases and the rules for
running them: [workflow.md](workflow.md), "Custom roles". Suggest defaults and
let the human change them: `strong` / `high` for `review` and `plan`,
`standard` / `medium` for `research` and `publish`.

- Default: read-only (`writes: false`). Run it as a `general-purpose` agent with
  an instruction file. Write the human's description to
  `<home>/projects/<project-key>/roles/<name>.md` (purpose, what to check or
  do, what to report), or use an absolute path the human gives. Or the human
  names an agent type defined in the project's or the user's `.claude/agents/`.
- A role that writes (`writes: true`, phase `implementation`): say once that
  this is normally the implementer's job, and ask whether an extra implementer
  pass or a reviewer-style role would do. The human's choice wins.

## Change path

Changes apply from the next phase; a running subagent keeps its brief.

1. `/orchestrator:setup` runs the interview again, with the current values as
   defaults, or only for one answer.
2. During a run the human says "change setting X". Ask only that question,
   rewrite the whole file with Write, and note the decision in your run file.
3. The human edits the JSON by hand. Validate it when you next read it.

A rewrite keeps `repo` and every untouched value, and sets `saved`.

### Version 1 files

A version 1 file stays valid and is read as version 2, with the defaults of
the table below. Never rewrite it on your own. Only when the human changes a
setting: save the old content unchanged as `settings.v1.json` beside it, then
write version 2. A role's `model` becomes its `tier`: `opus` `strong`, `sonnet`
`standard`, `haiku` `light`. To go back, copy the old file over the new one: plugin 0.2.0 denies every plugin
agent on a version 2 file. Without such a copy 0.2.0 needs a new setup.

A version above 2 comes from a newer plugin: keep the file and ask the human to
update this plugin.

## Schema, version 2

```json
{
  "version": 2,
  "repo": "/home/dev/work/my-app",
  "tracker": {
    "type": "jira",
    "name": null,
    "access": "mcp",
    "mcp_server": "jira",
    "mode": "automate",
    "statuses": {"start": "In Progress", "review": "In Review", "done": "Done"},
    "status_kind": "workflow"
  },
  "code_host": "gitlab",
  "host_client": {"kind": "cli", "command": null, "mcp_server": null, "instructions": null},
  "merge_method": null,
  "models": {"claude-code": null, "codex": null},
  "roles_off": ["visual-checker"],
  "custom_roles": [
    {
      "name": "security-reviewer",
      "agent_type": "general-purpose",
      "instructions": "/home/dev/.subagent-orchestrator/projects/my-app/roles/security-reviewer.md",
      "phase": "review",
      "writes": false,
      "tier": "strong",
      "effort": "high"
    }
  ],
  "max_writers": 3,
  "pr_size": {"limit": 1000, "test_globs": []},
  "naming": {"branch": null, "worktree": null},
  "fix_findings": "blocking",
  "report_sections": {"pr": [], "chat": []},
  "claims": null,
  "chat_language": "German",
  "saved": "2026-11-12"
}
```

The file is one JSON object, and a program checks it:

- Every key is required; one that does not apply holds `null`. An unknown key is
  an error, at every level. Strings are non-empty. A value that looks like a
  credential is an error.
- `version`: the integer `2`.
- `repo`: the absolute path of the main checkout, as `task-files.md` defines it.
- `tracker`: an object with exactly these keys:
  - `type`: `none`, `github-issues`, `jira`, `linear`, `yandex-tracker` or
    `other`.
  - `name`: the tracker's name when `type` is `other`, else `null`.
  - `access`: `gh`, `mcp` or `none`. `github-issues` takes `gh`, `none` takes
    `none`, every other type takes `mcp` or `none`.
  - `mcp_server`: the MCP server's name when `access` is `mcp`, else `null`.
  - `mode`: `read-only` or `automate`. `access` `none` requires `read-only`.
  - `statuses`: an object with exactly `start`, `review` and `done` (the
    status names) when `mode` is `automate`, else `null`.
  - `status_kind`: `workflow` or `label` when `mode` is `automate`, else `null`.
- `code_host`: `github`, `gitlab` or `none`.
- `roles_off`: an array without duplicates; each item is `scout`, `tester` or
  `visual-checker`.
- `custom_roles`: an array, possibly empty, with unique `name` values. Each item
  has exactly these keys:
  - `name`: matches `^[a-z0-9]+(-[a-z0-9]+)*$` (`security-reviewer`), not the
    name of a plugin role (`scout`, `planner`, `implementer`, `reviewer`,
    `tester`, `visual-checker`), and not `general-purpose`.
  - `agent_type`: `general-purpose` or the name of a project-defined or
    user-defined agent type. It never starts with the plugin's own prefix.
    Among roles that are not `general-purpose`, each value is unique.
  - `instructions`: required for `general-purpose`; `null` or a path
    otherwise. A non-null value is an absolute path to a file that must exist,
    and all non-null paths are unique.
  - `phase`: `research`, `plan`, `review`, `publish`, `merge` or
    `implementation`.
  - `writes`: `true` or `false`. `true` requires `phase` `implementation`;
    `false` requires one of the other phases.
  - `tier`: `strong`, `standard` or `light`; see "Tiers".
  - `effort`: `low`, `medium`, `high` or `xhigh`.
- `chat_language`: a language name: at most 40 letters, spaces, hyphens and
  parentheses.
- `saved`: the date of the last write, `YYYY-MM-DD`.

| Key | Values | Default |
|---|---|---|
| `tracker.status_kind` | see above | `label` for GitHub Issues with statuses, `workflow` for others |
| `host_client.kind` | `cli`, `mcp`, `command`; `none` exactly when `code_host` is `none` | `cli` |
| `host_client.command` | absolute path of an executable file for `command`, else `null` | `null` |
| `host_client.mcp_server` | server name for `mcp`, else `null` | `null` |
| `host_client.instructions` | absolute path of an existing file: required for `command`, optional for `mcp`, else `null` | `null` |
| `merge_method` | `merge`, `squash`, `rebase` or `null` | `null` |
| `models.<runtime>` | `null`, or an object with `strong`, `standard` and `light` | `null` |
| `max_writers` | 1 to 6 | 3 |
| `pr_size.limit` | positive integer, or `null` for no limit | 1000 |
| `pr_size.test_globs` | unique globs, relative to the repository root | `[]` |
| `naming.branch` | `null`, or a template with `{type}`, `{task_id}`, `{issue}`, `{slug}` | `null` |
| `naming.worktree` | `null`, or a template that may also use `{repo_parent}`, `{repo_name}`, `{branch}`; absolute, outside the repository | `null` |
| `fix_findings` | `blocking` or `all` | `blocking` |
| `report_sections.pr`, `.chat` | unique one-line headings, at most 80 characters | `[]` |
| `claims` | reserved, only `null` | `null` |

A template contains `{task_id}`, or both `{issue}` and `{slug}`; a worktree
template may contain `{branch}` instead. Its literal text has no quotes,
brackets, wildcards or other shell characters.

**Not in use yet:** every key of this table except `models.claude-code`, and
the phase `merge`. They are checked but change nothing. Say so when the human asks for
one of them.

### Tiers

`strong` is `opus`, `standard` is `sonnet`, `light` is `haiku`, unless
`models.claude-code` names another alias (`opus`, `sonnet`, `haiku`, `fable`; no
full ids). For a tier set to `null` there, leave `model` out of the call: the
agent file's own model applies, else the session's. Tiers apply to custom roles
only; the plugin's own roles follow [roles-and-models.md](roles-and-models.md).

## Use

- Code host adapter: from `code_host` ([adapters/index.md](adapters/index.md)).
  Tracker adapter: from `tracker.type`, with `access` and `mode` deciding what
  you may do.
- Roles in `roles_off` are skipped everywhere.
- Pass the settings path to the planner and the reviewer.

## Work home of the hooks

The hooks find the home from the session's working directory: `$SUBAGENT_ORCHESTRATOR_HOME`, else the home line in the `CLAUDE.md`
of the repository that holds that directory, else `~/.subagent-orchestrator/`.
A brief's task directory in another home is accepted only when the repository
recorded in that project's `settings.json` names that home in its own
`CLAUDE.md`. The context hook finds the run in the same home, and, for a
session started in a folder above the repositories, in the homes that the
repositories directly below it name. So a `CLAUDE.md` home line works for a
session started inside that repository or in its parent folder. In every other
case, and for a run over repositories with different homes, set
`$SUBAGENT_ORCHESTRATOR_HOME`.
