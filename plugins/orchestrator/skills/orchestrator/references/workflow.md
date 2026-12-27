# Workflow

Lifecycle of one task. Run it per task; several tasks may run in parallel per
[parallel-work.md](parallel-work.md).

## Phases

`intake` → `research` → `plan` → `approved` → `implementing` → `review` →
`fixes` → `publish` → `pr-review` → `merging` → `done`. Write the phase to `state.md` on
every change.

## Adapters

Everything that depends on the code host or the tracker lives in
[adapters/](adapters/index.md). Take them from the settings as index.md says,
and put the absolute path of the adapter in each brief that needs it
([briefs.md](briefs.md), "Adapters in the brief"). A host is a hosting service
or none (local commits). A tracker is GitHub Issues or the human's MCP server.

Tracker automation points, only in tracker mode `automate`, with the status
names from the settings: the start status when the plan is approved; the review status and
a comment with the PR link after `publish`; the done status after `merge`.
Each is one exact action for a `general-purpose` `haiku` mechanics subagent,
with the text written by you. A refused write is reported to the human, not
retried.

## Custom roles

Defined in the settings ([setup.md](setup.md)); the planner puts them in the
task's role table. The role's `tier` (its model: setup.md, "Tiers") and
`effort` come from the settings and go on the `Agent` call. In `state.md` the
role is `custom:<name>`, the goal is its phase. A role runs as `general-purpose` with its instruction file, or as the
agent type the settings name. Each brief carries the absolute instruction path.

Read-only roles (`writes: false`, the default) write only
`<task dir>/custom-<name>-N.md` and never touch the worktree. Phases:

- `research`: after the scout; the planner gets the file.
- `plan`: after `01-plan.md`, before the retell; retell the notes with the plan.
- `review`: in parallel with the reviewer, on the same uncommitted diff.
- `publish`: a gate after the clean review and the size check, before the
  `publish` pass.

In `review` and `publish` the file starts with a verdict line as in
[code-review](../../code-review/SKILL.md). A `REQUEST CHANGES` joins the fix
loop: the `review fixes` brief lists the file next to `review-N.md`. On the
next round the role checks only its own previous findings. `BLOCKED` stops the
phase: tell the human.

Writing roles (`writes: true`, phase `implementation`):

- They run in the task worktree after the implementer pass `implementation`,
  strictly one at a time: never together with an implementer or another writer.
- Their changes stay uncommitted and join the diff. The review starts after the
  last writer is done, so the normal review and re-review cover their changes.
- A writer runs the plan's checks and writes `custom-<name>-N.md` as a change
  journal with the sections of `changes-N.md`. It never commits.
- Review findings on its changes go to a normal `review fixes` implementer.

Roles in `roles_off` are skipped in every phase.

## Base branch confirmation

Before any branch or worktree, per task:

1. Find the repository default branch: `git remote show origin` (look for
   `HEAD branch`), or `git symbolic-ref refs/remotes/origin/HEAD`.
2. Propose a base: the default branch, or the predecessor branch for a
   dependent task. Ask the human to confirm. A guess is not a confirmation.
3. Record the base in `state.md`. Never change it silently.

No remote: the base is the current local branch; still ask.

Stacked task: the base is the predecessor's branch, and the branch is created
only after the predecessor's `publish`, so it contains the published commits.
The rule is the same with and without a remote. After the predecessor merges,
the base becomes the predecessor's base (the human confirms) and is merged
into the dependent branch.

## Worktree and branch

- Branch: `<type>/<task-id>`, `type` is `feat`, `fix`, `refactor`, `docs` or
  `chore`. Example: `fix/gh-42`, `feat/export-csv`. If the repository has its
  own branch convention (`AGENTS.md`, `CONTRIBUTING`, recent branches), follow
  it instead.
- Worktree: `<repo-parent>/<repo-name>-worktrees/<task-id>/`.
- Create from the confirmed base:
  `git -C <repo> worktree add -b <branch> <worktree> <base>`.
- Dirty main checkout: leave it alone. Never stash or reset the human's work.
- One worktree and one branch per writing task. A stacked task branches from its
  predecessor's branch.
- One writer per worktree at a time. Every implementer brief, every tester
  brief and every brief of a writing custom role carries the standalone line
  `Worktree: <absolute path>`; the hook denies a second writer while the first
  is unfinished (a subagent idle for over 60 minutes no longer counts, for
  example after a crash). Start one writer per message: writers started in the
  same message are not seen by the hook. After a resume the old subagents are
  gone; wait for the time in the deny reason, or ask the human.
- Record repo, base, worktree, branch and HEAD SHA in `state.md`.
- You run this git mechanics yourself, since it touches no code:
  `git fetch`, creating the branch and worktree, and `git worktree remove`
  after the merge. Everything else in git goes through a subagent.
- Remove the worktree only after the merge (the PR merged, or the local merge
  with no code host) and the human agrees. The branch stays; delete it only
  when the human asks.

## Checkpoints

1. No code before plan approval. The human says an explicit "yes" to a plan you
   retold in chat. Silence and "ok, later" are not approval.
2. The diff stays uncommitted until the review is clean. The reviewer sees the
   uncommitted diff only in the same worktree, so no commits in between.
3. Commit, push and PR (also for PR comment fixes) only after a clean review
   and green checks. Clean review: `APPROVE` = no open blocker or major
   finding; the PR may be published. Minor findings and nits listed under an
   APPROVE are not fixed before publishing; the publish implementer lists them
   in the PR description under "Known minor findings". `REQUEST CHANGES` = at
   least one blocker or major. Green checks = the commands the plan lists, run
   on the current state of the diff.
4. A change of the approved plan (scope, files, class) goes back to the human.
5. Merge only on the human's explicit request.

A fix pass resets checkpoint 3: new diff, new checks, new review.

## Fix loop

1. Reviewer returns `REQUEST CHANGES (<n> findings)`: save as `review-N.md`.
2. Start a new implementer, pass N+1, goal `review fixes`, with the path to
   `review-N.md` (and `visual-N.md`, and each `custom-<name>-N.md` with a
   `REQUEST CHANGES`).
3. Implementer fixes every confirmed blocker and major finding. A finding it
   believes is wrong gets a short reasoned note in `changes-N+1.md`; you decide,
   and ask the human if it changes the plan.
4. Re-review per the "Re-review" rows in
   [roles-and-models.md](roles-and-models.md). Two rounds without convergence:
   stop and tell the human what keeps failing.

## Tests

Only when the human asks. `orchestrator:tester` writes test code into the
worktree, so the tests join the diff. After the tester: have the tests run (a
`general-purpose` `haiku` subagent; failures go to an implementer pass
`review fixes` or mechanics, per the rules above), then a focused re-review of
the new diff before `publish`.

## PR comments loop

After the human says "done reviewing" (with no code host: after the human's
remarks in chat, saved as `remarks-N.md`, which go through a `review fixes` pass
and the same re-review, see [adapters/host-none.md](adapters/host-none.md)):

1. New implementer, goal `PR comments`: fixes the human's valid unresolved
   threads, replies only to invalid ones, leaves the diff uncommitted and lists
   the threads in `changes-N.md`. No code changed: stop here.
2. Focused re-review: reviewer, "Re-review" rows of
   [roles-and-models.md](roles-and-models.md). `REQUEST CHANGES`: fix loop above.
3. After `APPROVE`: new implementer, goal `publish`, with the fixed thread ids.
   It commits, pushes and resolves the fixed threads.

Nothing reaches the PR branch before step 3.

## Merge base and merge

- Merge the base into the task branch only on a clean worktree, that is after
  `publish`. If the base moves before `publish`, tell the human and keep
  working on the old base; do not merge it into uncommitted work.
- The base moved after `publish` and there are no conflicts: a `general-purpose`
  `haiku` mechanics subagent runs the merge. With conflicts: a new implementer,
  goal `merge base`. Re-review a conflict resolution before the next push.
- Merge: only when the human explicitly asks. Set the phase `merging`. New
  implementer, goal `merge`: checks green, approval present, the code-host
  adapter's merge command with the repository's merge method, then it reports.
- No code host: there is no PR. Goal `merge` merges the task branch into its
  confirmed base locally, as described in
  [adapters/host-none.md](adapters/host-none.md): find where the base is
  checked out, merge in a clean worktree (never stash a dirty one), method the
  human or repository names else `--no-ff --no-commit`, the plan's checks on
  the result, commit only when green; switch the task worktree back to the
  task branch. Then remove the worktree if the human agrees. When the merge is
  aborted (`git merge --abort`):
  - conflicts: run a `merge base` pass, then try the merge again;
  - red checks without conflicts: tell the human which checks failed and do not
    retry; a `merge base` pass cannot fix them.

## PR size check

Before the publish pass, count changed lines (added + removed) of everything
that will go into the PR: commits already on the branch plus uncommitted work.
Exclude lockfiles and generated files. Replace `<base>` with the confirmed base
and run in the worktree:

```bash
EX=(':(exclude)*.lock' ':(exclude)*lock.json' ':(exclude)*lock.yaml' ':(exclude)go.sum' ':(exclude)*.min.js' ':(exclude)*.snap' ':(exclude)*.generated.*' ':(exclude)dist')
{ git diff --numstat <base>...HEAD -- . "${EX[@]}"; git diff --numstat HEAD -- . "${EX[@]}"; } | awk '$1!="-"{s+=$1+$2} END{print s+0}'
```

Add the lines of new untracked files: `git ls-files --others --exclude-standard`,
then `wc -l` on the source files in that list (skip generated ones). Binary
files count as 0. Adjust the excludes to the repository's own generated paths.

Rules:

- Up to 1000 changed lines: go on.
- Over 1000: stop. Ask the human before publishing, not after. Show the count
  and offer a stack of PRs, each within 1000 lines, each reviewable and green on
  its own, with the merge order and the base of each. A larger single PR only on
  the human's explicit word.
- The planner estimates the size in `01-plan.md`. If the estimate is over 1000,
  the plan already proposes the stack, and the human approves it with the plan.
- For a stack, count each PR from its own base, not from the top of the stack.

## Red flags

Stop and return to the last confirmed checkpoint:

- code before an approved plan;
- base branch not confirmed;
- a worktree shared by two writing tasks, or by a writing custom role and an
  implementer at the same time;
- a review started before the writing custom roles finished;
- a stacked branch created before its predecessor's `publish`;
- commit, push or PR (PR comment fixes included) before a clean review and
  green checks;
- reviewer result not saved as `review-N.md`, or retold from memory;
- checks reported green without a command and its result;
- PR over 1000 lines published without asking;
- diff changed after the review without a new review;
- a plan change applied without the human's "yes".
