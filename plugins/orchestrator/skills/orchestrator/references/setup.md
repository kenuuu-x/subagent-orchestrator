# Setup and settings

Each project has one settings file. The orchestrator reads it at start-up;
subagents get only what their brief says.

## Where and when

- File: `<home>/projects/<project-key>/settings.json`. Home and project key:
  [task-files.md](task-files.md). The file is personal and stays outside the
  repository: you never write the repository, and answers such as your chat
  language or MCP server names must not reach teammates.
- Run the interview before the intake of the first task, when the project has
  no settings file or the file fails the rules below. Also run it on
  `/orchestrator:setup`.
- Write the file only after the human answered. Never fill answers in yourself
  or "fix" an invalid file silently.
- The file never holds a token, a password or a URL with credentials. Logins
  stay in the `gh`/`glab` CLIs and in the human's MCP servers.

## Settings tool

The hook denies direct edits of `settings.json`. `<dir>` is
`<home>/projects/<project-key>`:

```
python3 "<plugin root>/scripts/settings_tool.py" show --project-dir "<dir>"
python3 "<plugin root>/scripts/settings_tool.py" write --project-dir "<dir>" --expect <revision> <<'EOF'
<the whole version 2 object>
EOF
```

`show` prints a valid file as version 2, and its revision. Pass that as
`--expect` (a new file has none); if the file changed since, run `show` again
and redo the change. Check the `changed:` list that `write` prints. A refused
write changes nothing: fix what it names. Its override flags need the human's
yes.

## Interview

1. Detect defaults with read-only commands: `git remote get-url origin`,
   `gh auth status`, `glab auth status`, and the MCP servers whose tools are
   visible in the session. With an existing file, its values are the defaults.
2. Ask the five numbered questions in one message, each with its default:
   1. Tracker and mode. Tracker: GitHub Issues (`gh`), Jira, Linear,
      Yandex Tracker, another tracker, or none. Every tracker except GitHub
      Issues is read through the human's MCP server: ask for its name. If its
      tools are not visible, tell the human to add the server, and set access
      `none` for now (tasks are free text). Mode: `read-only` (only read tasks)
      or `automate` (also set statuses and comment); `automate` needs the
      status names for start, review and done, and whether they are labels.
   2. Code host: `github`, `gitlab` or `none` (local commits only). With a
      host: is its own CLI (`gh`/`glab`) logged in to the right account for
      this project? If not: an MCP server (its name), or a command (its path,
      and a file that says how to open a PR and handle threads).
   3. Roles. The core is fixed: intake, plan approval, planner, implementer,
      read-only reviewer, checkpoints. Scout, tester and visual-checker can be
      switched off. Custom roles are optional: see "Custom roles".
   4. Chat language: the language of your messages to the human.
   5. Other settings: show in one line max writers, PR size limit, test globs,
      name templates, fix findings, report headings, merge method, tier models;
      ask what to change.
3. An answer that breaks a rule below: ask that question again. Fix only
   formatting mistakes yourself, and tell the human what you changed.
4. Write the instruction files (custom roles, client command) first, then the
   settings with the tool; keys that no question covers get the defaults of the
   table below. Retell the result in two lines: tracker with mode, host and
   client, roles, language.

Repository artifacts keep the project's own language (SKILL.md, "Language");
`chat_language` is only for your messages to the human.

### Custom roles

A custom role is an extra subagent of one project. Ask for each: name, what it
does, phase, tier and effort. Phases: [workflow.md](workflow.md), "Custom
roles". Suggest `strong` / `high` for `review` and `plan`, `standard` /
`medium` for `research` and `publish`.

- Default: read-only (`writes: false`), a `general-purpose` agent with an
  instruction file. Write the human's description to
  `<home>/projects/<project-key>/roles/<name>.md` (purpose, checks or actions,
  what to report), or use an absolute path the human gives. Or the human names
  an agent type defined in the project's or the user's `.claude/agents/`.
- A role that writes (`writes: true`, phase `implementation`): say once that
  this is normally the implementer's job, and ask whether an extra implementer
  pass or a reviewer-style role would do. The human's choice wins.

## Change path

Changes apply from the next phase; a running subagent keeps its brief.

1. `/orchestrator:setup` runs the interview again, with the current values as
   defaults, or only for one answer.
2. During a run the human says "change setting X". Ask only that question,
   write the whole object with the tool, and note the decision in your run file.
3. The human edits the JSON by hand. Check it with `show` when you next read it.

A rewrite keeps every untouched value.

### Version 1 files

A version 1 file stays valid and is read as version 2, with the defaults of
the table below. Never rewrite it on your own. When a run first reads one,
with a code host, say in one line which defaults apply and ask: is the host's
own CLI the right account here? Write the answer, like any later change, as
version 2; the tool keeps `settings.v1.json`. A role's `model` becomes its
`tier`: `opus` `strong`, `sonnet` `standard`, `haiku` `light`. To go back to
plugin 0.2.0, copy that file over the new one: 0.2.0 denies every plugin agent
on a version 2 file, and without the copy needs a new setup.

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

The file is one JSON object:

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
the phase `merge`: checked, but they change nothing. Say so when the human
picks one; with a `host_client.kind` other than `cli`, warn that agents still
use `gh`/`glab`.

### Tiers

`strong` is `opus`, `standard` is `sonnet`, `light` is `haiku`, unless
`models.claude-code` names another alias (`opus`, `sonnet`, `haiku`, `fable`; no
full ids). For a tier set to `null` there, leave `model` out of the call: the
agent file's own model applies, else the session's. Tiers apply to custom
roles; the plugin's own follow [roles-and-models.md](roles-and-models.md).
An implementer on `opus` or `fable` needs the hard line, unless that is the
`standard` model.

## Work home of the hooks

The hooks find the home from the session's working directory:
`$SUBAGENT_ORCHESTRATOR_HOME`, else the home line in its repository's
`CLAUDE.md`, else `~/.subagent-orchestrator/`. Another home in a brief is
accepted only when the repository in that project's `settings.json` names it in
its `CLAUDE.md`. So a home line works for a session started inside that
repository or in its parent folder. Otherwise, and for repositories with
different homes, set `$SUBAGENT_ORCHESTRATOR_HOME`.
