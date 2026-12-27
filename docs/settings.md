# Settings

Each project has one settings file. The first run in a repository asks five
questions and saves the answers. Nothing is written to your repository.

## The five questions

1. **Tracker and mode.** Where your tasks are, or `none`.
   In mode `read-only` the plugin only reads tasks. In mode `automate` it also
   sets statuses and writes comments, and you give it three status names: start,
   review and done.
2. **Code host.** Where pull requests go, or `none` for local commits. It also
   asks whether `gh` or `glab` is logged in to the right account for this
   project; if not, you name an MCP server or your own client command. This
   version saves that answer but does not use it yet. See
   [Trackers and code hosts](#trackers-and-code-hosts).
3. **Roles.** You can switch off the scout, the tester and the visual checker,
   and add custom roles.
4. **Chat language.** The language of the messages to you. Code, commits, pull
   requests and tracker comments follow the rules of your repository.
5. **Other settings.** It shows the defaults and asks what to change. Most of
   them are saved but not used yet; the plugin tells you when you pick one.

## Change a setting

Any of these works:

- run `/orchestrator:setup`;
- say "change setting X" during a run;
- edit `settings.json` by hand.

A change applies from the next phase. A subagent that is already running keeps
its instructions.

The plugin changes the file with its
[settings tool](../plugins/orchestrator/scripts/settings_tool.py). The tool
checks the new content, prints which keys changed and refuses to overwrite a
change made meanwhile. It keeps the old content beside the file: the last ten
as `settings.previous.<number>.<id>.json`, and a version 1 file as
`settings.v1.json`. Direct edits by Claude are refused. Your own edits in an
editor are not affected.

A file from plugin 0.2.0 keeps working. With a code host, the first run asks
about the `gh` or `glab` account and saves the file in the new format; with
`none` the file stays as it is. To go back to 0.2.0, copy `settings.v1.json`
over `settings.json`.

## Custom roles

A custom role is an extra subagent for one project, for example a security
reviewer. You choose:

- a name and what the role checks or does;
- the phase when it runs;
- the strength of its model (`strong`, `standard` or `light`: opus, sonnet or
  haiku) and the effort.

A role is **read-only by default**. It runs in the phase `research`, `plan`,
`review` or `publish`, and writes only its own notes.

A role with `writes: true` runs in the phase `implementation`. It works in the
task's worktree after the implementer, one role at a time. Its changes are
reviewed with the rest of the diff. Writing code is normally the implementer's
job, so the setup asks once whether you really want this. Your choice wins.

## Where files live

The default folder is `~/.subagent-orchestrator/`. There are two ways to change
it. The first one wins:

1. Set the environment variable `SUBAGENT_ORCHESTRATOR_HOME`.
2. Add this line to your project's `CLAUDE.md`:

   ```
   Subagent orchestrator home: <absolute path>
   ```

The `CLAUDE.md` line works when you start the session in that repository or in
the folder directly above it. In other cases, or when one run covers
repositories with different folders, use the environment variable.

What is inside the folder: [Files it creates](how-it-works.md#files-it-creates).

## Trackers and code hosts

| | Supported | How it connects |
|---|---|---|
| **Code host** | GitHub | [`gh`](https://cli.github.com/), logged in |
| | GitLab | [`glab`](https://gitlab.com/gitlab-org/cli), logged in |
| | None | Local commits, your remarks in chat, local merge when you ask |
| **Tracker** | GitHub Issues | `gh`, logged in |
| | Jira, Linear, Yandex Tracker, others | An [MCP server](https://code.claude.com/docs/en/mcp) that you add to Claude Code |
| | None | You describe the task in plain text |

Log in with `gh auth login` or `glab auth login`. A task number such as `#42`
works only with GitHub Issues. Other trackers use keys such as `ABC-123`. Plain
text always works.

Everything that is specific to one tracker or code host is in one short file,
called an adapter. The rest of the plugin does not depend on it. See the
[list of adapters](../plugins/orchestrator/skills/orchestrator/references/adapters/index.md).

The settings file never holds a token or a password. The logins stay in your
command-line tools and MCP servers.

## Project rules

Build, test and lint commands and the rules for branches and commits come from
`AGENTS.md` or `CLAUDE.md` in your repository. Every role reads them.

## Full format

The complete example and the strict rules for `settings.json` are in the
[setup reference](../plugins/orchestrator/skills/orchestrator/references/setup.md#schema-version-2).
