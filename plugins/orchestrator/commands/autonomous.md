---
description: "Turn on autonomous mode, where the orchestrator approves plans, takes defaults and merges clean pull requests itself. The argument off turns it off"
argument-hint: '[--merge-into <branch>] [#issue | "task description" ...] or off'
disable-model-invocation: true
---

Plugin root: `${CLAUDE_PLUGIN_ROOT}`

Arguments: `$ARGUMENTS`

If the first argument is `off`: autonomous mode is over. Say so, record it in the run file and follow the orchestrator skill alone from now on. Do nothing else.

Otherwise read `${CLAUDE_PLUGIN_ROOT}/skills/orchestrator/SKILL.md`, then `${CLAUDE_PLUGIN_ROOT}/skills/autonomous/SKILL.md`, and follow both. Record the plugin root above in your run file.

If the project has no valid settings file, run the setup interview first (`${CLAUDE_PLUGIN_ROOT}/skills/orchestrator/references/setup.md`).

The tasks are the arguments other than `--merge-into <branch>`. With none, continue the queue of the active run; if there is none, ask which tasks to run.
