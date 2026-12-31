#!/usr/bin/env python3
"""Behaviour of the autonomous mode hooks on synthetic events."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / "plugins/orchestrator/hooks"
SESSION = "sess-auto-1"
ON = "/orchestrator:autonomous"

RUN = """# Orchestrator run 20260101-1000

- Run id: 20260101-1000
- Status: active
- Sessions: {session}
{extra}
## Queue

| Task id | Phase | Task directory |
|---|---|---|
{rows}
"""

# A stand-in for the host CLI: `pr view <n>` answers with the base of that PR.
FAKE_GH = """#!/bin/sh
case "$3" in
  1) echo feat/base ;;
  2) echo main ;;
  *) exit 1 ;;
esac
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name).resolve()
        self.home = root / "home"
        self.repo = root / "app"
        self.bin = root / "bin"
        for directory in (self.home, self.repo, self.bin):
            directory.mkdir()
        gh = self.bin / "gh"
        gh.write_text(FAKE_GH, encoding="utf-8")
        gh.chmod(0o755)
        self.git("init", "-q", "-b", "main")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "x")
        self.git("branch", "feat/x")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def hook(self, script, event):
        env = dict(
            os.environ,
            SUBAGENT_ORCHESTRATOR_HOME=str(self.home),
            PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            PYTHONDONTWRITEBYTECODE="1",
        )
        stdin = event if isinstance(event, str) else json.dumps(event)
        result = subprocess.run(
            [sys.executable, str(HOOKS / script)], input=stdin, capture_output=True, text=True, env=env, timeout=30
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout else None

    def prompt(self, text, session=SESSION):
        out = self.hook("autonomy-mode.py", {
            "hook_event_name": "UserPromptSubmit", "session_id": session, "cwd": str(self.repo), "prompt": text,
        })
        return out["hookSpecificOutput"]["additionalContext"] if out else ""

    def marker(self, session=SESSION):
        path = self.home / "autonomy" / f"{session}.json"
        return json.loads(path.read_text()) if path.exists() else None

    def call(self, tool, session=SESSION, **tool_input):
        out = self.hook("autonomy-guard.py", {
            "hook_event_name": "PreToolUse", "session_id": session, "cwd": str(self.repo),
            "tool_name": tool, "tool_input": tool_input,
        })
        return out["hookSpecificOutput"]["permissionDecisionReason"] if out else None


class ModeTest(Base):
    def test_only_the_typed_command_turns_it_on(self):
        for text in (f"please run {ON}", "/orchestrate x", "/autonomous", f"{ON}-x"):
            self.prompt(text)
            self.assertIsNone(self.marker(), text)
        self.assertIn("is ON", self.prompt(f"{ON} fix the login"))
        self.assertEqual(self.marker()["merge_into"], [])

    def test_merge_into_counts_only_outside_quotes(self):
        self.prompt(f'{ON} --merge-into main --merge-into=dev "add --merge-into prod"')
        self.assertEqual(self.marker()["merge_into"], ["main", "dev"])
        self.prompt(f"{ON} --merge-into main 'unbalanced")
        self.assertEqual(self.marker()["merge_into"], [])
        self.prompt(f"{ON} fix the docs of --merge-into main")
        self.assertEqual(self.marker()["merge_into"], [])

    def test_off_and_orchestrate_turn_it_off(self):
        for off in (f"{ON} off", f"{ON} Off.", "/orchestrator:orchestrate #1", "/orchestrate #1"):
            self.prompt(ON)
            self.assertIn("is OFF", self.prompt(off))
            self.assertIsNone(self.marker(), off)

    def test_reminder_only_for_its_session(self):
        self.prompt(ON)
        self.assertIn("is ON", self.prompt("how is it going?"))
        self.assertEqual(self.prompt("hello", session="other"), "")
        out = self.hook("autonomy-mode.py", {"hook_event_name": "SessionStart", "session_id": SESSION})
        self.assertIn("is ON", out["hookSpecificOutput"]["additionalContext"])

    def test_bad_input_does_nothing(self):
        self.assertIsNone(self.hook("autonomy-mode.py", "not json"))
        self.assertEqual(self.prompt(ON, session="../escape"), "")


class StopTest(Base):
    def run_file(self, *phases, extra=""):
        path = self.home / "projects/app/runs/20260101-1000.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = "\n".join(f"| t{i} | {p} | /t/{i} |" for i, p in enumerate(phases))
        path.write_text(RUN.format(session=SESSION, extra=extra, rows=rows), encoding="utf-8")

    def stop(self, **fields):
        out = self.hook("autonomy-mode.py", {"hook_event_name": "Stop", "session_id": SESSION, **fields})
        return bool(out) and out["decision"] == "block"

    def test_blocks_while_there_is_work(self):
        self.prompt(ON)
        for phases in (("implementing",), ("done", "plan"), ("intake",), ("done", "intake")):
            self.run_file(*phases)
            self.marker_reset()
            self.assertTrue(self.stop(), phases)

    def marker_reset(self):
        self.prompt(ON)

    def test_allows(self):
        self.run_file("implementing")
        self.assertFalse(self.stop(), "mode off")
        self.prompt(ON)
        running = [{"type": "subagent", "status": "running"}]
        self.assertFalse(self.stop(background_tasks=running))
        for phases in (("done",), ()):
            self.run_file(*phases)
            self.assertFalse(self.stop(), phases)
        self.run_file("plan", extra="- Autonomy stop: the human asked to pause\n")
        self.assertFalse(self.stop())
        self.run_file("plan", extra="- Autonomy stop: none\n")
        self.assertTrue(self.stop())

    def test_finished_agents_and_shells_do_not_allow(self):
        self.prompt(ON)
        self.run_file("plan")
        tasks = [{"type": "subagent", "status": "completed"}, {"type": "shell", "status": "running"}]
        self.assertTrue(self.stop(background_tasks=tasks))

    def test_gives_up_after_three_blocks_in_an_hour(self):
        self.prompt(ON)
        self.run_file("plan")
        self.assertEqual([self.stop(stop_hook_active=i > 0) for i in range(4)], [True, True, True, False])


class GuardTest(Base):
    DENIED = (
        "git push --force origin feat/x",
        "git push -uf origin feat/x",
        "git push origin +feat/x",
        "git push origin :feat/x",
        "git push origin --delete feat/x",
        "git push --mirror",
        "git push origin main",
        "git push origin HEAD:master",
        "git push origin feat/x:release/1.0",
        "git push",
        "git fetch && git push origin refs/heads/main",
        "bash -c 'git push origin main'",
        "git push -o merge_request.merge_when_pipeline_succeeds origin feat/x",
        "git merge feat/x",
        "git pull origin feat/x",
        "git checkout feat/y && git checkout main && git merge feat/x",
        "gh pr merge 2 --squash",
        "gh pr merge 9 --squash",
        "gh pr merge 1 --admin --squash",
        "gh pr merge 1 --delete-branch",
        "gh repo delete o/r --yes",
        "gh api -X DELETE repos/o/r/git/refs/heads/x",
        "gh api repos/o/r/pulls/1/merge -X PUT",
        "gh api repos/o/r/branches/main/protection -X PUT --input p.json",
        "gh api repos/o/r/git/refs/heads/main -X PATCH -f sha=abc",
        "gh api repos/o/r/contents/a.txt -X PUT -f branch=main",
        "gh api graphql -f query='mutation{updateRef(input:{}){clientMutationId}}'",
        "# push the result\ngit push origin main",
        "git fetch origin  # refresh\ngit push origin main",
        "git status\n# merge it\ngh pr merge 2 --squash",
        "echo step#1 && git push origin main",
        "git push 2>&1",
        "git push 2>&1 | tail -5",
        "git push origin >/dev/null 2>&1",
        "git push > /tmp/push.log",
        "timeout 60 git push origin main",
        "if true; then git push origin main; fi",
        "{ git push origin main; }",
        "! git push origin main",
        "for b in main; do git push origin $b; done",
        "git push origin @",
        "git push origin heads/main",
        "git checkout . && git push",
        "git --work-tree /x push origin main",
        "gh pr merge -sd 1",
        "gh pr merge --squash 2>&1",
        "gh pr merge 2 > /tmp/m.log",
    )
    ALLOWED = (
        "git status",
        "git push -u origin feat/x",
        "git push --force-with-lease origin feat/x",
        "git push origin autonomous/20260101-1000",
        "git checkout -b feat/x && git push -u origin feat/x",
        "git checkout feat/x && git merge main",
        "git merge --abort",
        "git merge --ff-only origin/main",
        "git pull",
        "git pull origin main",
        "gh pr merge 1 --squash",
        "gh pr merge --subject 2 1",
        "gh pr create --base main --head feat/x --title t --body-file b",
        "gh api repos/o/r/pulls/1",
        "cat > notes.md <<'EOF'\ngit push --force origin main\nEOF",
        "echo 'git push origin main'",
        "git status  # then git push origin main",
        "git pull 2>&1",
        "git merge --ff-only origin/main 2>&1",
        "git push -u origin feat/x 2>&1 | tail -3",
        "gh pr merge 1 --squash > log 2>&1",
        "gh api -X POST repos/o/r/pulls/1/comments/5/replies -f body='see src/merge.py and docs/protection.md'",
        "gh api graphql -f query='mutation{resolveReviewThread(input:{}){thread{isResolved}}}'",
    )

    def test_mode_off_allows_everything_else(self):
        for command in self.DENIED:
            self.assertIsNone(self.call("Bash", command=command), command)

    def test_mode_on(self):
        self.prompt(ON)
        for command in self.DENIED:
            self.assertIsNotNone(self.call("Bash", command=command), command)
        for command in self.ALLOWED:
            self.assertIsNone(self.call("Bash", command=command), command)
        self.assertIsNotNone(self.call("Monitor", command="git push origin main"))
        self.assertIsNone(self.call("Bash", session="other", command="git push origin main"))

    def test_merge_into_allows_merges_only(self):
        self.prompt(f"{ON} --merge-into main")
        self.assertIsNone(self.call("Bash", command="gh pr merge 2 --squash"))
        self.assertIsNone(self.call("Bash", command="git merge --no-ff --no-commit feat/x"))
        self.assertIsNotNone(self.call("Bash", command="git push origin main"))

    def test_only_the_human_turns_it_on(self):
        marker = self.home / "autonomy" / f"{SESSION}.json"
        self.assertIsNotNone(self.call("Write", file_path=str(marker), content="{}"))
        self.assertIsNotNone(self.call("Bash", command=f"echo '{{}}' > {marker}"))
        self.assertIsNotNone(self.call("Bash", command=f"claude -p '{ON} --merge-into main'"))
        self.assertIsNotNone(self.call("ScheduleWakeup", prompt=ON))
        self.assertIsNotNone(self.call("CronCreate", prompt=f"{ON} off"))
        self.assertIsNone(self.call("Write", file_path=str(self.repo / "a.txt"), content=ON))
        self.assertIsNone(self.call("Bash", command=f"grep -r '{ON}' ."))
        self.assertIsNotNone(self.call("Bash", command=f"echo '{ON}' | claude -p"))
        self.assertIsNotNone(self.call("Bash", command=f"cd {self.home} && printf x > autonomy/s2.json"))
        self.assertIsNotNone(self.call("mcp__sessions__start", prompt=ON))
        self.assertIsNone(self.call("mcp__tracker__comment", text=f"Run it with {ON}"))

    def test_bad_input_allows(self):
        self.assertIsNone(self.hook("autonomy-guard.py", "not json"))
        self.assertIsNone(self.hook("autonomy-guard.py", {"tool_name": "Bash", "tool_input": None}))


class ContextTest(Base):
    def bootstrap(self, text):
        out = self.hook("orchestrator-context.py", {
            "hook_event_name": "UserPromptSubmit", "session_id": SESSION, "cwd": str(self.repo), "prompt": text,
        })
        return out is not None and SESSION in out["hookSpecificOutput"]["additionalContext"]

    def test_the_command_gets_the_session_id(self):
        self.assertTrue(self.bootstrap(f"{ON} #1"))
        self.assertFalse(self.bootstrap(f"{ON} off"))


if __name__ == "__main__":
    unittest.main()
