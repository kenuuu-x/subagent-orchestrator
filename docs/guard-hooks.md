# Guard hooks

The plugin has local Python scripts that Claude Code runs as hooks. They use
only the Python standard library. One of them, the autonomous guard, asks
`gh` or `glab` for the target of a merge; the others make no network calls.

## The guard

[`subagent-guard.py`](../plugins/orchestrator/hooks/subagent-guard.py) runs
before a subagent call, a message to a subagent, a file read or a file edit. When
it refuses an action, it gives the reason and says how to fix it.

### Setup and runs

- An agent of this plugin starts only with a valid `settings.json` and from a
  session that is listed in an active run.
- Its brief must name the task directory, and that directory must be in the
  work folder of the project.
- A role that you switched off is not started.

### Cost

- Every agent of this plugin needs an explicit model.
- An implementer on opus or fable needs the line `Complexity: hard` or
  `Hard part: <files>` in its brief, unless that is the model of your
  `standard` tier.
- A finished implementer is not continued when its history is over 200k tokens
  or when it was idle for more than an hour. A new one starts from the task
  files.
- Of the plugin's roles, only the visual checker opens images. The others read
  its text verdict.

### One writer per worktree

- The brief of an implementer, a tester or a writing custom role must name its
  worktree.
- A second writer in the same worktree is refused while the first one is
  unfinished. A subagent that was idle for more than 60 minutes no longer
  counts.

### Settings file

- A direct edit of `settings.json` by Claude is refused. The orchestrator
  changes the file with the plugin's settings tool, which checks the content and
  keeps a copy of the old one.
- The hook covers the work home of the session and a home that the project's
  repository names. A session with another home is not checked.
- The hook checks the path as written and resolved, so a symlinked file or
  project folder is covered. An edit of the link's target under its own name is
  not.

### Custom roles

- A custom role runs on the model that your settings give its tier. The effort
  is checked when the call names one.
- A read-only custom role can write only inside its task directory.
- If a role uses your own agent type, its model is checked in every session in
  that repository, also outside a run.

### Broken settings

Invalid settings block every agent of this plugin. Other subagents are blocked
only when they run a custom role, or when they are called from a session in an
active run or name a task directory of that project.

## The reminder

[`orchestrator-context.py`](../plugins/orchestrator/hooks/orchestrator-context.py)
helps the orchestrator keep its place in a long session. It acts only in a
session that is listed in an active run, and when you start the orchestrator.

- With every prompt it adds a short reminder: the run, the chat language, the
  roles that are off and your custom roles.
- After a compaction or a resume it adds more: the code host, the tracker, the
  active tasks, and the instruction to read the state files again.

Values from your files are added as short quoted data, one line each.

## Autonomous mode

[`autonomy-mode.py`](../plugins/orchestrator/hooks/autonomy-mode.py) turns the
mode on when you type `/orchestrator:autonomous`, and off with `off` or with
`/orchestrator:orchestrate`. While the mode is on:

- The orchestrator cannot end its turn while the run has unfinished tasks. It may
  stop after it writes the reason into the run file. The hook gives up after
  three refusals in an hour.
- [`autonomy-guard.py`](../plugins/orchestrator/hooks/autonomy-guard.py)
  refuses force pushes, direct pushes to protected branches, merges into them
  that you did not allow, deleting remote branches or repositories, and merges,
  deletions, branch writes and protection changes through the host's API.

In every session the guard also refuses Claude's attempts to turn the mode on:
writing its marker file, starting `claude` with the command or scheduling it.

The guard reads the text of a command. A script, another program or an unusual
spelling gets past it, so keep the branch protection of your code host on.

## What the hooks cannot do

- **The settings rules do not check shell commands.** A settings file changed
  through the shell is not noticed, and a subagent that runs the settings tool is not
  stopped. The same is true for a read-only role that writes through the shell.
  The reviewer has no edit tools, but it does have a shell.
- **They do not enforce the workflow.** Plan approval, review before commit,
  the limit of three implementers and "merge only when asked" are instructions
  to the model. Only autonomous mode adds the checks above.
- **They do not see the real model.** They check the model that was requested.
- **They miss writers started in the same message.** The check sees only
  subagents that already exist. The orchestrator is told to start one writer
  per message.
- **They can hold a worktree too long.** After a crash the lock can last up to
  60 minutes.
- **They let the call through on an unexpected error.** A broken hook must not
  break your session. This also means that nothing is checked when `python3` is
  missing.

For a hard guarantee, use the protection rules of your code host and the
permission settings of Claude Code.

The full technical description is in the [design spec](spec.md).
