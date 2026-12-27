"""Hit and miss tests for the structural contract.

Samples that the contract itself would refuse are assembled at run time.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import check_contract as contract

ROOT = Path(__file__).resolve().parent.parent
AT = "@"
HTTP = "https:" + "//"


def join(*parts):
    return "".join(parts)


# An invented private word. It is never written out here: this file is scanned
# with the temporary list too.
WORD = join("zor", "blat")


class CategoryTest(unittest.TestCase):
    cases = {
        "personal home path": (
            [join("/Us", "ers/jdoe/work"), join("see /ho", "me/jdoe"), join("C:\\Us", "ers\\jdoe")],
            ["/home/dev/work/my-app", "<home>/projects/app", "~/.subagent-orchestrator/", "$HOME/home/x"],
        ),
        "e-mail address": (
            [join("jane.doe", AT, "mail.invalid"), join("Jane <jane", AT, "corp.io>")],
            [join("jane", AT, "example.com"), join("git", AT, "github.com:o/r.git"),
             "orchestrator@subagent-orchestrator"],
        ),
        "private IP address": (
            [join("host 10.", "1.2.3"), join("192.", "168.0.10:8080"), join("172.", "31.0.1.")],
            ["127.0.0.1", "8.8.8.8", "version 2.10.1", "172.32.0.1", "110.1.2.3"],
        ),
        "internal host name": (
            [join("git.acme.", "internal/repo"), join("see build.", "corp.")],
            [".claude/settings.local.json", "threading.local()", "~/.local/bin", "the internal API"],
        ),
        "ticket key": (
            [join("fixes PROJ", "-42"), join("(AB2", "-7)"), join("feat/PROJ", "-42-fix")],
            ["ABC-123", "`ENG-123`", "QUEUE-123", "UTF-8", "SHA-256", "gh-12", "x-ABC"],
        ),
        "token or key": (
            [join("ghp", "_", "a" * 36), join("glpat", "-", "b" * 20), join("AK", "IA", "A" * 16),
             join("-----BEGIN RSA PRIV", "ATE KEY-----")],
            ["ghp_<token>", "task-" + "c" * 30, "a token or a password"],
        ),
        "@login mention": (
            [join("thanks ", AT, "jdoe"), join("cc `", AT, "some-user`"), join("ask ", AT, "jdoe.")],
            ["a plain `@login` in the text", "--assignee @me", "actions/checkout@v4",
             "orchestrator@subagent-orchestrator", '"$@"'],
        ),
        "URL outside the allow list": (
            [join(HTTP, "tracker.acme.io/T/1"), join(HTTP, "user:pw", AT, "evil.test/x"),
             join(HTTP, "github.com.evil.io/"), join("ssh:", "//box.acme.io/r"),
             join("HTTPS:", "//acme.io"), join("git:", "//acme.io/r.git")],
            [join(HTTP, "github.com/o/r"), join(HTTP, "api.example.com/v1"),
             join(HTTP, "user:pw", AT, "example.com/x"), join("http:", "//localhost:3000")],
        ),
    }

    cases["service host name"] = (
        [join("clone git.", "acme-corp.com"), join("see Jira.", "acme.io.")],
        [join("ci.", "example.com"), "ci.yml", "a git repository.", "docs.github.com"],
    )

    def test_every_category_has_cases(self):
        self.assertEqual(set(self.cases), {name for name, _, _ in contract.CATEGORIES})

    def test_hit_and_miss(self):
        for name, (hits, misses) in self.cases.items():
            for line in hits:
                with self.subTest(category=name, hit=line):
                    self.assertIn(name, contract.category_hits(line))
            for line in misses:
                with self.subTest(category=name, miss=line):
                    self.assertNotIn(name, contract.category_hits(line))

    def test_decorator_is_not_a_mention_in_python_only(self):
        line = "    " + AT + "classmethod"
        self.assertEqual(contract.category_hits(line, python=True), [])
        self.assertEqual(contract.category_hits(line), ["@login mention"])


class PlatformWordTest(unittest.TestCase):
    def test_hit_and_miss(self):
        for line in (join("uses Gra", "dle"), join("an Andr", "oid app"), join("for i", "OS"),
                     join("an emu", "lator")):
            with self.subTest(hit=line):
                self.assertTrue(contract.PLATFORM_WORDS.search(line))
        for line in (join("Yan", "dex Tracker"), join("yan", "dex-tracker"), "scenarios", "a local build"):
            with self.subTest(miss=line):
                self.assertIsNone(contract.PLATFORM_WORDS.search(line))


class RoleTableTest(unittest.TestCase):
    reference = "\n".join([
        "| Role | Light | Medium | Hard |",
        "|---|---|---|---|",
        "| Scout `orchestrator:scout` | sonnet / medium | sonnet / medium | sonnet / high |",
        "| Planner `orchestrator:planner` | opus / high | opus / high | opus / xhigh |",
    ])

    def errors(self, readme):
        return contract.role_table_errors(readme, self.reference)

    def test_reworded_or_partial_table_passes(self):
        readme = "| Who | Small | Usual | Difficult |\n|---|---|---|---|\n" \
            "| **Researcher** | `sonnet / medium` | sonnet / medium | Sonnet / high |\n"
        self.assertEqual(self.errors(readme), [])
        self.assertEqual(self.errors("no table at all, opus / low in prose"), [])

    def test_reworded_note_beside_a_value_passes(self):
        row = "| Scout | sonnet / medium (usual) | sonnet / medium | sonnet / high, \u0438\u043d\u043e\u0433\u0434\u0430 |"
        self.assertEqual(self.errors(row), [])

    def test_wrong_value_fails(self):
        self.assertTrue(self.errors("| Scout | sonnet / medium | sonnet / medium | opus / high |"))

    def test_row_of_another_agent_fails(self):
        row = "| `orchestrator:scout` | opus / high | opus / high | opus / xhigh |"
        self.assertTrue(self.errors(row))

    def test_rows_of_one_agent_are_matched_in_order(self):
        review = "| Review `orchestrator:reviewer` | opus / medium | opus / high | opus / high |"
        again = "| Re-review `orchestrator:reviewer` | sonnet / high | sonnet / high | opus / high |"
        reference = review + "\n" + again
        self.assertEqual(contract.role_table_errors(reference, reference), [])
        self.assertEqual(contract.role_table_errors(review, reference), [])
        self.assertTrue(contract.role_table_errors(again, reference))

    def test_unknown_model_or_effort_fails(self):
        for cell in ("sonet / medium", "sonnet / max"):
            with self.subTest(cell=cell):
                self.assertTrue(self.errors(f"| Scout | {cell} |"))
        self.assertEqual(self.errors("| Efforts | low / medium / high |\n| opus / sonnet |"), [])


class PrivateWordTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)

    def test_load(self):
        path = self.temp / "private-words.txt"
        self.assertEqual(contract.load_private_words(path), [])
        path.write_text(f"# comment\n\n  {WORD.title()}  \nquux corp\n", encoding="utf-8")
        self.assertEqual(contract.load_private_words(path), [WORD.title(), "quux corp"])

    def test_mask(self):
        self.assertEqual(contract.mask(f"a {WORD.upper()}-x {WORD}", [WORD]), "a ***-x ***")


class RepositoryRunTest(unittest.TestCase):
    """The whole contract on a copy of the repository."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        temp = Path(temp.name)
        self.repo, self.home = temp / "repo", temp / "work-home"
        shutil.copytree(ROOT, self.repo, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        self.home.mkdir()

    def run_contract(self):
        env = dict(os.environ, SUBAGENT_ORCHESTRATOR_HOME=str(self.home), PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run(
            [sys.executable, str(self.repo / "tests" / "check_contract.py")],
            capture_output=True, text=True, env=env,
        )

    def private_list(self, text):
        (self.home / "private-words.txt").write_text(text, encoding="utf-8")

    def test_without_a_private_list(self):
        (self.repo / "docs" / "note.md").write_text(f"about {WORD}\n", encoding="utf-8")
        result = self.run_contract()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("no local list, not checked", result.stdout)

    def test_private_list_with_no_hit(self):
        self.private_list(WORD + "\n")
        result = self.run_contract()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("private words: 1 words", result.stdout)

    def test_private_word_is_reported_and_never_printed(self):
        self.private_list(WORD + "\n")
        (self.repo / "docs" / "note.md").write_text(f"one\nabout {WORD.title()}\n", encoding="utf-8")
        (self.repo / "tests" / f"{WORD}.cfg").write_text("x\n", encoding="utf-8")
        with (self.repo / "tests" / "check_contract.py").open("a", encoding="utf-8") as checker:
            checker.write(f"# {WORD}\n")
        result = self.run_contract()
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, output)
        self.assertIn("docs/note.md: line 2: private word", output)
        self.assertIn("tests/check_contract.py: line", output)
        self.assertIn("private word in the file name", output)
        self.assertNotIn(WORD, output.lower())

    def test_unreadable_private_list_fails(self):
        (self.home / "private-words.txt").write_bytes(b"\xff\xfe\xff")
        self.assertEqual(self.run_contract().returncode, 1)

    def test_category_hit_fails_without_printing_the_match(self):
        address = join("jane", AT, "mail.invalid")
        (self.repo / "docs" / "note.md").write_text(address + "\n", encoding="utf-8")
        result = self.run_contract()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("docs/note.md: line 1: e-mail address", result.stdout)
        self.assertNotIn(address, result.stdout)

    def test_cyrillic_only_in_the_russian_readme_and_diagrams(self):
        russian = "\u043f\u0440\u0438\u0432\u0435\u0442\n"
        (self.repo / "docs" / "assets").mkdir(exist_ok=True)
        for name in ("README.ru.md", "docs/assets/flow.ru-dark.svg", "docs/assets/flow.ru-light.svg"):
            (self.repo / name).write_text(russian, encoding="utf-8")
        result = self.run_contract()
        self.assertEqual(result.returncode, 0, result.stdout)
        for name in (
            "README.md", "docs/guide.ru.md", "docs/assets/flow-dark.svg", "tests/README.ru.md",
            "plugins/orchestrator/README.ru.md", "plugins/orchestrator/flow.ru-dark.svg",
        ):
            path = self.repo / name
            before = path.read_bytes() if path.exists() else None
            path.write_text(russian, encoding="utf-8")
            self.assertIn(f"{name}: line 1: Cyrillic text", self.run_contract().stdout)
            path.unlink() if before is None else path.write_bytes(before)

    def test_integration_names_in_user_documents_only(self):
        name = join("Git", "Lab") + "\n"
        (self.repo / "README.ru.md").write_text(name, encoding="utf-8")
        (self.repo / "docs" / "guide.md").write_text(name, encoding="utf-8")
        self.assertEqual(self.run_contract().returncode, 0)
        (self.repo / "plugins" / "orchestrator" / "note.md").write_text(name, encoding="utf-8")
        self.assertIn("plugins/orchestrator/note.md: line 1: integration name", self.run_contract().stdout)

    def test_role_table_in_docs_is_checked(self):
        (self.repo / "docs" / "guide.md").write_text(
            "| Scout | opus / low | opus / low | opus / low |\n", encoding="utf-8")
        self.assertIn("docs/guide.md: models differ", self.run_contract().stdout)

    def test_word_budget(self):
        skill = self.repo / "plugins" / "orchestrator" / "skills" / "orchestrator" / "SKILL.md"
        with skill.open("a", encoding="utf-8") as handle:
            handle.write("word " * 200)
        output = self.run_contract().stdout
        self.assertIn("start-up set has", output)
        self.assertIn("skills, references and agents have", output)

    def test_codex_adapter_has_its_own_budget(self):
        adapter = self.repo / "plugins" / "orchestrator" / "skills" / "orchestrator" \
            / "references" / "adapters" / "runtime-codex.md"
        adapter.write_text("word " * 900, encoding="utf-8")
        self.assertEqual(self.run_contract().returncode, 0)
        adapter.write_text("word " * 901, encoding="utf-8")
        self.assertIn("over the budget of 900 words", self.run_contract().stdout)

    def test_non_utf8_file_fails(self):
        (self.repo / "docs" / "note.md").write_bytes(b"\xff\xfe\x00")
        self.assertIn("docs/note.md: not UTF-8 text", self.run_contract().stdout)

    def test_role_table_must_exist_somewhere(self):
        readme = self.repo / "README.md"
        text = "\n".join(l for l in readme.read_text(encoding="utf-8").splitlines() if not l.startswith("|"))
        readme.write_text(text, encoding="utf-8")
        for path in (self.repo / "docs").rglob("*.md"):
            path.write_text("", encoding="utf-8")
        self.assertIn("no role and model table", self.run_contract().stdout)

    def test_readme_may_be_rewritten(self):
        (self.repo / "README.md").write_text(
            "| Scout `orchestrator:scout` | sonnet / medium | sonnet / medium | sonnet / high |\n"
            "# Title\n\nAdd `Subagent orchestrator home: /home/dev/notes` if you like.\n"
            "Your repository keeps its own\nlanguage. A custom role is yours.\n", encoding="utf-8")
        result = self.run_contract()
        self.assertEqual(result.returncode, 0, result.stdout)
        (self.repo / "README.md").write_text("# Title\n", encoding="utf-8")
        output = self.run_contract().stdout
        self.assertIn("own\\\\s+language", output)
        self.assertIn("Subagent orchestrator home:", output)


if __name__ == "__main__":
    unittest.main()
