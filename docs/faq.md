# FAQ

## What does it cost?

Every subagent uses the same Claude account and limits as your session. Even a
small task needs at least four subagent runs: plan, code, review and publish.
Research, fixes and your comments add more. The planner and the first review
always run on opus.

## When should I not use it?

- For a typo or a one-line fix. Ask Claude Code directly.
- For a quick experiment without a clear goal.
- For tasks that all change the same files. They run one after another, so you
  save no time.
- For work that must finish without you, unless you turn on autonomous mode. By
  default it waits for your approval.

## Can it merge by itself?

It is told to merge only after you ask, with green checks and the required
approvals. On GitHub, also name the method (squash, merge or rebase), unless
your repository's rules name one. This is an instruction, not a hook rule: see
[What the hooks cannot do](guard-hooks.md#what-the-hooks-cannot-do).

In [autonomous mode](guard-hooks.md#autonomous-mode) your command is that
request. It merges clean pull requests itself, but not into protected branches
unless you name them.

## Does it change my other Claude Code sessions?

It starts only when you run its command. The hooks are called in every session,
but stay silent in ordinary work. The exception is a
[custom role with your own agent type](guard-hooks.md#custom-roles).

## How do I remove it?

Run `claude plugin uninstall orchestrator@subagent-orchestrator` in a terminal.
Your notes in `~/.subagent-orchestrator/` and the worktrees stay until you
delete them.

## What is planned?

Not available yet: safer pause and resume, waiting for checks before a merge you
asked for, more project settings, and later support for Codex.
