# subagent-orchestrator

**Give Claude Code one or several development tasks: subagents plan, code and
review them, and you make the decisions.**

[Quick start](#quick-start) · [How it works](docs/how-it-works.md) ·
[FAQ](docs/faq.md) · [In Russian](README.ru.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/flow-dark.svg">
  <img src="docs/assets/flow-light.svg" width="560" alt="You give the tasks and approve each plan. Agents plan, code, review and open a pull request (PR). You review it and ask for the merge.">
</picture>

## Why use it

- **You approve the plan first.** Code comes after your yes.
- **Every change gets an independent review.** Serious findings are fixed before
  the pull request opens.
- **Several tasks, one chat.** Independent tasks run in parallel, each in its own
  git worktree.
- **Any stack.** Build and test commands come from your repository.

## Quick start

You need [Claude Code](https://code.claude.com/docs/en/overview), `git` 2.17+ and
`python3`. For pull requests, log in with `gh auth login` (GitHub) or
`glab auth login` (GitLab).

Install the plugin in Claude Code:

```
/plugin marketplace add kenuuu-x/subagent-orchestrator
/plugin install orchestrator@subagent-orchestrator
```

Run `/reload-plugins`, then start in your repository:

```
/orchestrator:orchestrate "add a dark theme toggle to settings"
```

A task is plain text, a GitHub issue number such as `#42`, or a tracker key such
as `ABC-123`. The first run asks five short setup questions.

## Autonomous mode

To let a run go on without you, type:

```
/orchestrator:autonomous #12 #13
```

The orchestrator then approves plans itself, takes a default instead of asking
and writes it to `open-questions.md`, and merges pull requests that passed the
review and the checks. Risky changes, such as sign-in, payments or migrations,
get two reviews and a "Needs your check" note.

It does not merge into `main`, `master`, `release/*` or your default branch: it
collects the work in an `autonomous/...` branch and leaves the last merge to
you. To allow a branch, name it right after the command:

```
/orchestrator:autonomous --merge-into main #12
```

`/orchestrator:autonomous off` turns the mode off. It works only in the session
where you typed it. For a run without permission prompts, choose the permission
mode of Claude Code yourself; the plugin does not change it.

## Roles

| Who | What they do |
|---|---|
| **You** | Approve plans, review pull requests, ask for the merge (autonomous mode: see above) |
| **Orchestrator** | Talks to you and starts the other agents |
| **Scout** | Finds the relevant code |
| **Planner** | Writes the plan |
| **Implementer** | Writes the code and opens the pull request |
| **Reviewer** | Checks the changes, never edits them |
| **Tester** | Writes tests when you ask |
| **Visual checker** | Looks at screenshots |

You can also add custom roles.

## Good to know

- **Cost.** A task takes at least four subagent runs, so it uses more tokens than
  one ordinary session. For a one-line fix, ask Claude Code directly.
- **Safety.** [Guard hooks](docs/guard-hooks.md) block some mistakes, but they
  are not a sandbox. Protect your main branch on the code host.
- **Files.** Task notes stay outside your repository, in
  `~/.subagent-orchestrator/`. To move them, add
  `Subagent orchestrator home: <absolute path>` to your `CLAUDE.md`.
- **Language.** Chat in any language. Code and commits keep the project's own
  language.

## More

[Settings, trackers and code hosts](docs/settings.md) ·
[Models and steps](docs/how-it-works.md) · [Design spec](docs/spec.md) ·
[Issues](https://github.com/kenuuu-x/subagent-orchestrator/issues)

Contributing: run `./scripts/validate.sh` before you open a pull request.

License: [MIT](LICENSE)
