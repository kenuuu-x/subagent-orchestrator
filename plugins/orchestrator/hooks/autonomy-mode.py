#!/usr/bin/env python3
"""UserPromptSubmit, SessionStart and Stop hook of autonomous mode.

UserPromptSubmit, on what the human typed:
- `/orchestrator:autonomous [--merge-into <branch>]... [tasks]` turns the mode
  on for this session. `--merge-into` counts only before the first task.
- `/orchestrator:autonomous off` and `/orchestrator:orchestrate` turn it off.
- Any other prompt, and SessionStart `compact|resume`: a one-line reminder
  while the mode is on. Another session never inherits it.

Stop: the turn may not end while the run has work to do. It is refused only
when all of this holds:
1. the mode is on;
2. no subagent or workflow is running in the background;
3. an active run lists the session and its queue has a row that is not `done`;
4. the run file has no `- Autonomy stop: <reason>` line (or it says `none`);
5. fewer than MAX_BLOCKS refusals in the last hour. This limit, not
   `stop_hook_active`, is what ends a loop.

It reads the run file, not the reply, so it works in any chat language. The
reason line is written by the model: the hook cannot tell whether it is true.

Any error does nothing: the hook must never break the session.
"""

import json
import os
import re
import shlex
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import orchestrator_settings as settings_lib
except Exception:  # fail open
    settings_lib = None

SKILL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "autonomous", "SKILL.md")
AUTONOMOUS = re.compile(r"^/orchestrator:autonomous(?![\w-])(.*)$", re.DOTALL)
ORCHESTRATE = re.compile(r"^/(?:orchestrator:)?orchestrate(?![\w-])")
STOP_LINE = re.compile(r"^[ \t]*-[ \t]*Autonomy stop:[ \t]*(.*?)[ \t]*$", re.MULTILINE)
BRANCH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,99}")
AGENT_TASK_TYPES = ("subagent", "workflow", "teammate", "cloud session")
ENDED = ("completed", "done", "finished", "failed", "killed", "cancelled", "canceled", "stopped", "error")
MAX_BLOCKS = 3
WINDOW_SECONDS = 60 * 60

OFF = "Autonomous mode is OFF for this session: plans and merges need the human again."
BLOCK_REASON = (
    "Autonomous mode: do not end the turn while the run has unblocked work. Take the default, write the "
    "question to open-questions.md and continue (skills/autonomous/SKILL.md). If you must stop (the human "
    "asked to pause, usage limits, broken base branch, or nothing can move without the human), write "
    "`- Autonomy stop: <reason>` under Status in the run file, say the reason and stop."
)


def merge_branches(arguments):
    """Branches named by the `--merge-into` flags that lead the arguments."""
    try:
        tokens = shlex.split(arguments)
    except ValueError:  # unbalanced quotes: grant nothing
        return []
    branches, index = [], 0
    while index < len(tokens):
        if tokens[index] == "--merge-into" and index + 1 < len(tokens):
            branches.append(tokens[index + 1])
            index += 2
        elif tokens[index].startswith("--merge-into="):
            branches.append(tokens[index].split("=", 1)[1])
            index += 1
        else:
            break
    return [b for b in branches if BRANCH.fullmatch(b)]


def reminder(marker):
    allowed = ", ".join(marker.get("merge_into") or []) or "none"
    return (
        "Autonomous mode is ON for this session. Protected branches the human allows merging into: "
        f"{allowed}. Rules: {SKILL}"
    )


def emit(event_name, line):
    json.dump({"hookSpecificOutput": {"hookEventName": event_name, "additionalContext": line}}, sys.stdout)


def on_prompt(event, session_id):
    prompt = event.get("prompt")
    prompt = prompt.strip() if isinstance(prompt, str) else ""
    command = AUTONOMOUS.match(prompt)
    if command:
        arguments = command.group(1).strip()
        if [w.lower().rstrip(".!") for w in arguments.split()[:1]] == ["off"]:
            settings_lib.remove_marker(session_id)
            emit("UserPromptSubmit", OFF)
            return
        cwd = event.get("cwd") or os.getcwd()
        marker = {"home": settings_lib.find_home(cwd), "merge_into": merge_branches(arguments), "blocks": []}
        if settings_lib.save_marker(session_id, marker):
            emit("UserPromptSubmit", reminder(marker))
    elif ORCHESTRATE.match(prompt):
        if settings_lib.remove_marker(session_id):
            emit("UserPromptSubmit", OFF)
    else:
        marker = settings_lib.load_marker(session_id)
        if marker:
            emit("UserPromptSubmit", reminder(marker))


def agents_running(tasks):
    return isinstance(tasks, list) and any(
        isinstance(task, dict)
        and task.get("type") in AGENT_TASK_TYPES
        and str(task.get("status") or "").lower() not in ENDED
        for task in tasks
    )


def has_work(run_path):
    with open(run_path, encoding="utf-8", errors="ignore") as handle:
        match = STOP_LINE.search(handle.read())
    if match and match.group(1).strip().lower() not in ("", "none"):
        return False
    phases = [row.get("phase", "").lower() for row in settings_lib.queue_rows(run_path)]
    return any(p != "done" for p in phases)


def on_stop(event, session_id):
    if agents_running(event.get("background_tasks")):
        return
    marker = settings_lib.load_marker(session_id)
    if not marker:
        return
    runs = settings_lib.active_runs(marker["home"], session_id)
    if not runs or not has_work(runs[-1]["path"]):
        return
    now = time.time()
    blocks = [t for t in marker.get("blocks", []) if now - t < WINDOW_SECONDS]
    if len(blocks) >= MAX_BLOCKS:
        return
    marker["blocks"] = blocks + [now]
    settings_lib.save_marker(session_id, marker)
    json.dump({"decision": "block", "reason": BLOCK_REASON}, sys.stdout)


def main():
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict) or settings_lib is None:
            return
        session_id = event.get("session_id")
        name = event.get("hook_event_name")
        if name == "UserPromptSubmit":
            on_prompt(event, session_id)
        elif name == "Stop":
            on_stop(event, session_id)
        elif name == "SessionStart":
            marker = settings_lib.load_marker(session_id)
            if marker:
                emit(name, reminder(marker))
    except Exception:  # fail open
        return


if __name__ == "__main__":
    main()
