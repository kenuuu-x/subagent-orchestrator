# How it works

The details behind the [README](../README.md): each step of a task, how the
model is chosen, and which files appear on your disk.

## The steps of a task

1. **Intake.** You confirm the goal, the acceptance criteria, the repository and
   the base branch.
2. **Research.** The scout reads the code and writes a short summary with file
   paths and line numbers. Small tasks skip this step.
3. **Plan.** The planner writes `01-plan.md`: steps, files, checks, risks, the
   expected diff size and the complexity class with its reason.
4. **Your approval.** The orchestrator retells the plan in chat. No code is
   written before you say yes.
5. **Implementation.** The implementer works in the task's own worktree and
   branch, runs your project's checks and writes a change journal. The diff
   stays uncommitted.
6. **Review.** A fresh reviewer checks the diff. Its report starts with one of
   three verdicts:
   - `APPROVE (<n> findings)`: no blocker or major finding is open;
   - `REQUEST CHANGES (<n> findings)`: at least one blocker or major finding;
   - `BLOCKED (<n> findings): <reason>`: the review could not be done.

   Blocker and major findings go to a new implementer, and then the fixes are
   reviewed again. If two rounds do not help, the orchestrator stops and tells
   you what keeps failing.
7. **Pull request.** After `APPROVE` and green checks, a new implementer
   commits, pushes and opens the pull request. Minor findings that were not
   fixed are listed in its description. If the diff has more than 1000 changed
   lines, the orchestrator asks you first.
8. **Your review.** Comment on the pull request, then tell the orchestrator that
   you are done. An implementer fixes your comments and the fixes are reviewed.
   Then they are pushed and the threads are resolved. If a comment looks wrong
   or does not apply, the agent replies with the reason and leaves the thread
   open. Comments from other people are listed for you, not changed.
9. **Merge.** Only when you ask.

Tests are optional. When you ask for them, the tester writes them after the
implementation. They are run and reviewed before the pull request opens.

### Example

A shortened conversation. The real wording will differ.

> **You:** `/orchestrator:orchestrate #42`
>
> **Orchestrator:** #42 is "Login fails when the email has a trailing space".
> The default branch is `main`. Use it as the base?
>
> **You:** Yes.
>
> **Orchestrator:** The plan is ready. Trim the email in the login form and in
> the API check, and add two tests. Three files, about 40 lines. Class: light,
> because no shared contract changes. Check: `npm test`. Shall I start?
>
> **You:** Yes, but keep the API error text as it is.
>
> **Orchestrator:** Plan updated, the error text stays. Start now?
>
> **You:** Yes.
>
> **Orchestrator:** Review: `APPROVE (1 findings)`. Checks are green. Pull
> request #58 is open. The one minor finding is in its description.
>
> **You:** I left a comment on the pull request. Done reviewing.
>
> **Orchestrator:** Fixed, reviewed again and pushed. The thread is resolved.
>
> **You:** Merge it with squash.
>
> **Orchestrator:** Merged. Shall I remove the worktree?

### Without a code host

If the repository has no remote, or the host's command-line tool is missing or
not logged in, everything stays local. Publishing is a local commit, you give
your remarks in chat, and the merge is a local merge when you ask for it. The merge goes into your local base
branch, which may be checked out in your main copy. If that copy has uncommitted
changes, the merge stops.

## Complexity class

The planner picks the class from what the code does, not from the size of the
diff. You approve it together with the plan.

A task is **hard** when it touches:

- concurrency and races;
- lifecycle and state restoration;
- data migrations;
- offline caching or sync with a server;
- a public API with several consumers.

A large but straightforward UI change is **medium**. A small and simple change
is **light**.

Sometimes only a part of the task is hard. Then the plan names those files, a
short opus pass handles them, and sonnet does the rest.

### Models

Each cell shows model / effort.

| Role | Light | Medium | Hard |
|---|---|---|---|
| Scout `orchestrator:scout` | sonnet / medium | sonnet / medium | sonnet / high |
| Planner `orchestrator:planner` | opus / high | opus / high | opus / xhigh |
| Implementation `orchestrator:implementer` | sonnet / medium | sonnet / high | opus / medium (high if stuck) |
| Review `orchestrator:reviewer` | opus / medium | opus / high | opus / high (mandatory) |
| Tester `orchestrator:tester` | sonnet / medium | sonnet / medium | sonnet / medium |
| Review fixes / PR comments (new implementer, goals `review fixes`, `PR comments`) | sonnet / medium | sonnet / medium | sonnet / high; hard part: opus / medium |
| Publish: commit, push, PR (new implementer, goal `publish`) | sonnet / low | sonnet / medium | sonnet / medium |
| Re-review of small fixes `orchestrator:reviewer` | sonnet / high | sonnet / high | opus / high |
| Screenshots `orchestrator:visual-checker` | haiku / low | haiku / low | sonnet / medium |
| Merge (new implementer, goal `merge`) | sonnet / low | sonnet / low | sonnet / low |
| Merge base into branch, no conflicts (`general-purpose`) | haiku / low | haiku / low | haiku / low |
| Mechanics: tracker status/comments, running a given script (`general-purpose`) | haiku / low | haiku / low | haiku / low |
| Orchestrator session itself | sonnet / medium (opus also fine) | | |

Custom roles come from the settings, each with its own model tier and
effort.

## Parallel tasks

The orchestrator builds a dependency graph. Independent tasks run at the same
time, with at most three implementers. Dependent tasks run in order: the second
task branches from the first one only after the first one is published.

Each task has its own worktree next to your repository:
`<repo>-worktrees/<task-id>/`. It is removed only after the merge, and only if
you agree.

## Files it creates

Task notes live outside your repository, grouped by project:

```
~/.subagent-orchestrator/
  projects/<project-key>/
    settings.json            your setup answers
    settings.previous.*.json copies of earlier content
    roles/<name>.md          instructions of your custom roles
    runs/<run-id>.md         state of one run: queue, your decisions,
                             active subagents
    tasks/<task-id>/
      research.md            what the scout found
      01-plan.md             the plan you approve
      changes-N.md           change journal of pass N
      review-N.md            review report
      visual-N.md            verdict on the screenshots
      test-N.md              notes of the tester
      custom-<name>-N.md     output of a custom role
      remarks-N.md           your remarks, when there is no code host
      state.md               current state of the task
      logs/                  long command output
```

The project key is the name of your checkout directory. A second repository with
the same name gets the suffix `-2`.

Every run has its own file, so two sessions do not overwrite each other. At
start the orchestrator shows the active runs and asks which one to resume.

If you close the session, the plan, the notes and the code stay on disk. After a
resume, new subagents continue from these files.

Files from version 0.1.0 can be resumed once and are then moved to this layout.

## Limits

- The orchestrator cannot see which model a subagent really used. It passes the
  model explicitly and writes it to `state.md`, and the reviewer compares that
  with your settings.
- After a restart of the session, old subagents cannot be stopped. A crashed one
  can hold its worktree for up to 60 minutes. The message of the hook names the
  time when it is free again.
- The hooks have limits of their own. See
  [What the hooks cannot do](guard-hooks.md#what-the-hooks-cannot-do).

The exact instructions the agents follow are in
[workflow.md](../plugins/orchestrator/skills/orchestrator/references/workflow.md).
