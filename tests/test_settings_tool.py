#!/usr/bin/env python3
"""Behaviour of plugins/orchestrator/scripts/settings_tool.py. Every test uses
its own temporary work home."""

import contextlib
import fcntl
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "plugins/orchestrator/scripts/settings_tool.py"
sys.dont_write_bytecode = True
sys.path.insert(0, str(TOOL.parent))
import settings_tool  # noqa: E402
import orchestrator_settings as lib  # noqa: E402  (the tool put it on the path)

TOKEN = "ghp_" + "a1" * 18  # built here, so that no file holds a token shape


def v1(**changes):
    data = {
        "version": 1,
        "repo": "/home/dev/work/my-app",
        "tracker": {
            "type": "jira", "name": None, "access": "mcp", "mcp_server": "jira", "mode": "automate",
            "statuses": {"start": "In Progress", "review": "In Review", "done": "Done"},
        },
        "code_host": "github",
        "roles_off": ["tester"],
        "custom_roles": [],
        "chat_language": "German",
        "saved": "2026-11-12",
    }
    data.update(changes)
    return data


def v2(**changes):
    data = lib.upgrade_settings(v1())
    data.update(changes)
    return data


class ToolFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / "home"
        self.project = self.home / "projects" / "my-app"
        self.settings = self.project / "settings.json"
        self.env = dict(os.environ, SUBAGENT_ORCHESTRATOR_HOME=str(self.home), PYTHONDONTWRITEBYTECODE="1")

    def put(self, content, path=None):
        path = path or self.settings
        path.parent.mkdir(parents=True, exist_ok=True)
        data = content if isinstance(content, (str, bytes)) else json.dumps(content)
        data = data.encode("utf-8") if isinstance(data, str) else data
        path.write_bytes(data)
        return data

    def command(self, name, *flags, project=None):
        return [sys.executable, str(TOOL), name, "--project-dir", str(project or self.project), *flags]

    def run_tool(self, name, content=None, *flags, project=None):
        data = content if isinstance(content, (str, bytes)) or content is None else json.dumps(content)
        data = data.encode("utf-8") if isinstance(data, str) else data or b""
        return subprocess.run(
            self.command(name, *flags, project=project), input=data, capture_output=True, timeout=20,
            env=self.env, cwd=self.tmp.name,
        )

    def expect(self):
        """What a caller that has just run `show` passes."""
        return ["--expect", settings_tool.revision(self.settings.read_bytes())] if self.settings.is_file() else []

    def write(self, content, *flags):
        result = self.run_tool("write", content, *self.expect(), *flags)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        return result.stdout.decode()

    def stored(self):
        return json.loads(self.settings.read_text(encoding="utf-8"))

    def files(self, folder=None):
        folder = folder or self.project
        return sorted(name for name in os.listdir(folder) if name != ".settings.lock")

    def copies(self):
        return [path for _, path, _ in settings_tool.previous_copies(str(self.project))]

    def tree(self):
        """Every file under the temporary root with its content."""
        return {str(p): p.read_bytes() for p in self.root.rglob("*") if p.is_file() and p.name != ".settings.lock"}

    def refused(self, content, needle, *flags, project=None):
        """The write is refused with `needle`, and no file changes."""
        before = self.tree()
        result = self.run_tool("write", content, *flags, project=project)
        self.assertEqual((result.returncode, result.stdout), (1, b""), result.stderr)
        error = result.stderr.decode()
        self.assertIn(needle, error)
        self.assertEqual(self.tree(), before)
        return error


class ShowTest(ToolFixture):
    def test_version_2(self):
        before = self.put(v2())
        result = self.run_tool("show")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), v2())
        self.assertIn(f"note: revision {settings_tool.revision(before)}".encode(), result.stderr)
        self.assertEqual(self.settings.read_bytes(), before)

    def test_version_1_is_shown_as_2_and_kept(self):
        before = self.put(v1())
        result = self.run_tool("show")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), v2())
        self.assertIn(b"version 1", result.stderr)
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertEqual(self.files(), ["settings.json"])

    def test_missing_and_invalid(self):
        result = self.run_tool("show")
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"missing", result.stderr)
        for content in ("{oops", json.dumps(v2(max_writers=9))):
            before = self.put(content)
            result = self.run_tool("show")
            self.assertEqual((result.returncode, result.stdout), (1, b""))
            self.assertIn(b"refused", result.stderr)
            self.assertIn(settings_tool.revision(before).encode(), result.stderr)

    def test_credential_of_a_version_1_file_is_not_printed(self):
        valid = v1()
        valid["tracker"]["mcp_server"] = TOKEN
        for content, place in ((valid, "tracker.mcp_server"), (v1(chat_language=TOKEN), "chat_language")):
            self.put(content)
            result = self.run_tool("show")
            self.assertEqual((result.returncode, result.stdout), (1, b""), result.stderr)
            self.assertIn(place.encode(), result.stderr)
            self.assertNotIn(TOKEN.encode(), result.stderr)
            self.assertIn(b"in an editor", result.stderr)


class WriteTest(ToolFixture):
    def test_new_project(self):
        out = self.write(v2(saved="2000-01-01"))
        self.assertIn(f"saved: {self.settings}", out)
        self.assertEqual(self.stored(), v2(saved=date.today().isoformat()))
        self.assertEqual(self.files(), ["settings.json"])
        self.assertEqual(stat.S_IMODE(self.settings.stat().st_mode), 0o600)
        self.assertIn(f"revision: {settings_tool.revision(self.settings.read_bytes())}", out)

    def test_change_prints_the_keys_and_keeps_the_old_content(self):
        first = self.put(v2())
        data = v2(chat_language="French", max_writers=1)
        data["pr_size"]["limit"] = None
        del data["saved"]
        out = self.write(data)
        self.assertIn("changed: max_writers, pr_size.limit, chat_language\n", out)
        self.assertEqual(len(self.copies()), 1)
        self.assertEqual(Path(self.copies()[0]).read_bytes(), first)
        self.assertIn(f"old content: {self.copies()[0]}", out)

    def test_only_the_newest_copies_stay(self):
        v1_bytes = self.put(v1())
        self.write(v2())
        own = self.project / "settings.previous.0000.00000000.json"  # not what the name says
        own.write_text("mine", encoding="utf-8")
        link = self.project / f"settings.previous.0000.{settings_tool.digest(b'mine')[:8]}.json"
        link.symlink_to(own)  # fits its name, but the tool makes no links
        for number in range(settings_tool.KEPT_COPIES + 3):
            self.write(v2(max_writers=1 + number % 2, chat_language="x" * (number + 1)))
        self.assertEqual(len(self.copies()), settings_tool.KEPT_COPIES + 2)
        self.assertEqual(own.read_text(encoding="utf-8"), "mine")
        self.assertTrue(link.is_symlink())
        self.assertEqual((self.project / "settings.v1.json").read_bytes(), v1_bytes)
        newest = json.loads(Path(self.copies()[-1]).read_bytes())
        self.assertEqual(len(newest["chat_language"]), settings_tool.KEPT_COPIES + 2)

    def test_upgrade_of_version_1(self):
        before = self.put(v1())
        out = self.write(self.run_tool("show").stdout)
        self.assertIn("changed: no value, only the format", out)
        self.assertEqual((self.project / "settings.v1.json").read_bytes(), before)
        self.assertEqual(self.stored(), v2(saved=date.today().isoformat()))
        self.assertEqual(self.files(), ["settings.json", "settings.v1.json"])

    def test_second_upgrade_keeps_the_first_copy(self):
        first = self.put(v1())
        self.write(v2())
        second = self.put(v1(chat_language="French"))  # rolled back, then changed
        self.write(v2(chat_language="French"))
        self.assertEqual((self.project / "settings.v1.json").read_bytes(), second)
        self.assertEqual((self.project / "settings.v1.1.json").read_bytes(), first)

    def test_same_content_changes_nothing(self):
        before = self.put(v2())
        self.assertIn("unchanged", self.write(v2(saved="2030-01-01")))
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertEqual(self.files(), ["settings.json"])

    def test_byte_order_mark(self):
        self.put(b"\xef\xbb\xbf" + json.dumps(v2()).encode())
        self.assertIn("saved:", self.write(v2()))  # the hooks cannot read the old file
        self.assertEqual(lib.load_settings(str(self.project))[1], [])
        self.put(b"\xef\xbb\xbf" + json.dumps(v2(extra=1)).encode())
        self.refused(v2(), "extra", *self.expect())

    def test_mode_of_the_file_is_kept(self):
        self.put(v2())
        self.settings.chmod(0o640)
        self.write(v2(chat_language="Français"))
        self.assertEqual(stat.S_IMODE(self.settings.stat().st_mode), 0o640)
        self.assertIn("Français", self.settings.read_bytes().decode("utf-8"))

    def test_symlink_keeps_pointing_to_its_target(self):
        real = self.root / "dotfiles" / "my-app.json"
        before = self.put(v2(), real)
        self.project.mkdir(parents=True)
        self.settings.symlink_to(real)
        self.write(v2(chat_language="French"))
        self.assertTrue(self.settings.is_symlink())
        self.assertEqual(json.loads(real.read_bytes())["chat_language"], "French")
        self.assertEqual(Path(self.copies()[0]).read_bytes(), before)
        self.assertEqual(os.listdir(real.parent), ["my-app.json"])

    def test_leftovers_of_a_killed_writer_are_removed(self):
        real = self.root / "dotfiles" / "my-app.json"
        self.put(v2(), real)
        self.project.mkdir(parents=True)
        self.settings.symlink_to(real)
        ours = [
            self.project / ".settings-tool-settings.previous.0001.ab12cd34.json.k3_9fq0z.tmp",
            self.project / ".settings-tool-settings.v1.json.abcdefgh.tmp",
            real.parent / ".settings-tool-my-app.json.abcdefgh.tmp",
        ]
        others = [
            self.project / ".settings-tool-mine.tmp", self.project / ".settings-tool-settings.v1.json.old.tmp",
            real.parent / ".settings-tool-other.json.abcdefgh.tmp",
        ]
        for path in ours + others:
            path.write_text("x", encoding="utf-8")
        self.write(v2(chat_language="French"))
        self.assertEqual([p.exists() for p in ours + others], [False] * 3 + [True] * 3)

    def test_credential_in_the_old_file_is_named(self):
        escaped = json.dumps(v1(chat_language=TOKEN)).replace("ghp_", "ghp\\u005f")
        for content in (json.dumps(v1(chat_language=TOKEN)), escaped):
            self.put(content)
            out = self.write(v2())
            self.assertIn("tell the human to delete it", out)
            self.assertNotIn(TOKEN, out)


class RefusalTest(ToolFixture):
    def test_bad_input(self):
        self.put(v2())
        for content, needle in (
            ("", "not valid JSON"),
            ("{oops", "not valid JSON"),
            ("[" * 100_000, "not valid JSON"),
            ("[]", "one JSON object"),
            (json.dumps(v1()), "write version 2"),
            (json.dumps(v2(extra=1)), "extra: unknown key"),
            (json.dumps(v2(max_writers=0)), "max_writers"),
            (json.dumps({**v2(), "version": 3}), "newer than this plugin"),
        ):
            with self.subTest(needle=needle):
                self.refused(content, needle, *self.expect())

    def test_new_project_creates_nothing(self):
        self.refused(v2(max_writers=0), "max_writers")
        self.refused(v2(), "leave --expect out", "--expect", "0" * 12)
        self.assertFalse(self.home.exists())

    def test_secrets(self):
        self.put(v2())
        data = v2()
        data["tracker"]["mcp_server"] = TOKEN
        self.assertNotIn(TOKEN, self.refused(data, "looks like a credential", *self.expect()))
        data["tracker"]["mcp_server"] = "https:" + "//user:secret@example.com/x"
        self.refused(data, "looks like a credential", *self.expect())

    def test_missing_instruction_file(self):
        role = {
            "name": "gate", "agent_type": "general-purpose", "instructions": str(self.root / "gate.md"),
            "phase": "review", "writes": False, "tier": "strong", "effort": "high",
        }
        self.refused(v2(custom_roles=[role]), "does not exist")
        (self.root / "gate.md").write_text("Check.", encoding="utf-8")
        self.write(v2(custom_roles=[role]))

    def test_change_since_show(self):
        self.put(v2())
        stale = self.expect()
        self.put(v2(max_writers=1))  # another session
        self.refused(v2(chat_language="French"), "changed since it was shown", *stale)
        self.refused(v2(chat_language="French"), "pass the revision")

    def test_file_of_a_newer_plugin(self):
        self.put({**v2(), "version": 3, "new_key": 1})
        for flag in ("--drop-unknown", "--replace-invalid"):
            self.refused(v2(), "from a newer plugin", *self.expect(), flag)

    def test_old_file_that_cannot_be_read_as_an_object(self):
        broken = json.dumps({**v2(), "version": 3})[:-1] + ",}"
        for content in (broken, "[1]", "[" * 100_000):
            with self.subTest(content=content[:20]):
                before = self.put(content)
                self.refused(v2(), "--replace-invalid", *self.expect())
                out = self.write(v2(), "--replace-invalid")
                self.assertIn("not compared", out)
                self.assertEqual(Path(self.copies()[-1]).read_bytes(), before)

    def test_another_repository(self):
        self.put(v2(repo="/home/dev/work/other"))
        self.refused(v2(), "another repository", *self.expect())
        self.write(v2(), "--change-repo")
        self.assertEqual(self.stored()["repo"], "/home/dev/work/my-app")

    def test_unknown_keys_are_not_lost(self):
        data = v2(extra=1, claims={"label": "a"})
        data["tracker"]["colour"] = "red"
        data["tracker"]["statuses"]["blocked"] = "B"
        data["models"]["claude-code"] = {"strong": "opus", "standard": "sonnet", "light": "haiku", "tiny": "x"}
        data["custom_roles"] = [{"name": "x", "note": "y"}]
        data[TOKEN] = 1
        before = self.put(data)
        error = self.refused(v2(), "--drop-unknown", *self.expect())
        for path in ("extra", "claims", "tracker.colour", "tracker.statuses.blocked",
                     "models.claude-code.tiny", "custom_roles[0].note", "looks like a credential"):
            self.assertIn(path, error)
        self.assertNotIn(TOKEN, error)
        self.write(v2(), "--drop-unknown")
        self.assertEqual(Path(self.copies()[0]).read_bytes(), before)
        self.assertEqual(self.stored()["claims"], None)

    def test_project_directory_argument(self):
        for path in ("relative/projects/app", str(self.root / "app"), str(self.root / "projects")):
            with self.subTest(path=path):
                result = self.run_tool("write", v2(), project=path)
                self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(os.listdir(self.root), [])

    def test_repository_is_not_a_project_directory(self):
        checkout = self.root / "Projects" / "my-app"
        self.put("// a file of the repository", checkout / "settings.json")
        self.refused(v2(), "work home", project=checkout)
        (self.project / ".git").mkdir(parents=True)
        self.refused(v2(), "is a checkout")

    def test_home_named_by_the_repository(self):
        repo = self.root / "repos" / "my-app"
        (repo / ".git").mkdir(parents=True)
        del self.env["SUBAGENT_ORCHESTRATOR_HOME"]
        self.env["HOME"] = str(self.root / "user")
        self.refused(v2(repo=str(repo)), "work home")
        (repo / "CLAUDE.md").write_text(f"Subagent orchestrator home: {self.home}\n", encoding="utf-8")
        self.write(v2(repo=str(repo)))
        # The home of the session counts too, when the new `repo` names another.
        (self.root / ".git").mkdir()
        (self.root / "CLAUDE.md").write_text(f"Subagent orchestrator home: {self.home}\n", encoding="utf-8")
        (repo / "CLAUDE.md").write_text("Subagent orchestrator home: /home/dev/other\n", encoding="utf-8")
        self.write(v2(repo=str(repo), chat_language="French"))

    def test_claude_md_that_is_not_utf_8(self):
        (self.root / ".git").mkdir()
        (self.root / "CLAUDE.md").write_bytes(b"\xff\xfe")
        del self.env["SUBAGENT_ORCHESTRATOR_HOME"]
        self.env["HOME"] = str(self.root / "user")
        self.refused(v2(), "not UTF-8 text")

    def test_input_that_is_not_utf_8(self):
        result = self.run_tool("write", b"\xff\xfe{")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertFalse(self.home.exists())


class LockTest(ToolFixture):
    def test_a_writer_waits_for_the_lock_and_then_reads(self):
        self.put(v2())
        stale = self.expect()
        request = self.root / "request.json"
        request.write_text(json.dumps(v2(chat_language="French")), encoding="utf-8")
        handle = os.open(self.project / settings_tool.LOCK_FILE, os.O_RDWR | os.O_CREAT, 0o600)
        with request.open("rb") as stdin:
            process = None
            try:
                fcntl.flock(handle, fcntl.LOCK_EX)
                process = subprocess.Popen(
                    self.command("write", *stale), stdin=stdin, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, env=self.env, cwd=self.tmp.name,
                )
                with self.assertRaises(subprocess.TimeoutExpired):
                    process.wait(timeout=1)
                theirs = self.put(v2(max_writers=1))  # the holder of the lock saves
            finally:
                os.close(handle)
        _, error = process.communicate(timeout=20)
        self.assertEqual(process.returncode, 1, error)
        self.assertIn(b"waiting for another writer", error)
        self.assertIn(b"changed since it was shown", error)
        self.assertEqual(self.settings.read_bytes(), theirs)


class FileErrorTest(ToolFixture):
    """A failing disk leaves the settings as they were, without temporary files."""

    def write_in_process(self, content):
        stdin = mock.Mock(buffer=io.BytesIO(json.dumps(content).encode("utf-8")))
        errors = io.StringIO()
        with mock.patch.dict(os.environ, self.env), mock.patch.object(sys, "stdin", stdin), \
                contextlib.redirect_stderr(errors), contextlib.redirect_stdout(io.StringIO()):
            code = settings_tool.main(["write", "--project-dir", str(self.project), *self.expect()])
        return code, errors.getvalue()

    def test_failing_replace_of_the_settings(self):
        before = self.put(v2())
        real = os.replace

        def replace(source, target):
            if target == str(self.settings):
                raise OSError("disk full")
            real(source, target)

        with mock.patch.object(os, "replace", replace):
            code, errors = self.write_in_process(v2(chat_language="French"))
        self.assertEqual(code, 2)
        self.assertIn("disk full", errors)
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertEqual(len(self.files()), 2)  # the settings and the copy

    def test_failing_write_of_the_copy(self):
        before = self.put(v2())
        with mock.patch.object(os, "fsync", side_effect=OSError("disk full")):
            code, errors = self.write_in_process(v2(chat_language="French"))
        self.assertEqual(code, 2, errors)
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertEqual(self.files(), ["settings.json"])

    def test_temporary_file_is_made_beside_the_target(self):
        real = self.root / "dotfiles" / "my-app.json"
        self.put(v2(), real)
        self.project.mkdir(parents=True)
        self.settings.symlink_to(real)
        with mock.patch.object(tempfile, "mkstemp", wraps=tempfile.mkstemp) as mkstemp:
            code, errors = self.write_in_process(v2(chat_language="French"))
        self.assertEqual(code, 0, errors)
        folders = [call.kwargs["dir"] for call in mkstemp.call_args_list]
        self.assertEqual(folders, [str(self.project), str(real.parent)])

    def test_unreadable_file(self):
        self.settings.mkdir(parents=True)
        code, errors = self.write_in_process(v2())
        self.assertEqual(code, 2, errors)


if __name__ == "__main__":
    unittest.main()
