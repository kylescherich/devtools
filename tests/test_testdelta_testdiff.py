"""testdelta test-diff (BRIEF-DEVWS-052): every test whose code changed
between two revisions, with weakening flags. Every repository is synthetic,
built at test time in a temp dir (tests/testdiff_fixtures.py). Every test
asserts its output is non-empty before checking content (DEC-071)."""
import contextlib
import io
import json
import tempfile
import unittest
from unittest import mock

from testdelta import _git
from testdelta.cli import main
from tests import testdiff_fixtures as fx

EXIT_OK, EXIT_FLAGGED, EXIT_USAGE, EXIT_INPUT = 0, 1, 2, 4
SENTINEL = "bodysentinel" + "_q7x9"     # built at runtime, never in output


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(["test-diff", *[str(a) for a in argv]])
    return code, out.getvalue(), err.getvalue()


TEST_A = '''\
import pytest


def test_math():
    """Adds."""
    x = 3
    assert x == 3
    assert x > 0
'''


class _Repo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def diff(self, base_files, head_files, fmt="json"):
        repo, base, head = fx.two_commits(self.dir, base_files, head_files)
        self.repo = repo
        code, out, err = run(base, head, "--repo", repo, "--format", fmt)
        self.assertTrue(out.strip(), f"empty output, stderr: {err!r}")
        return code, (json.loads(out) if fmt == "json" else out), err

    def diff_again(self, fmt):
        base = fx.git(self.repo, "rev-parse", "HEAD~1").decode().strip()
        code, out, err = run(base, "HEAD", "--repo", self.repo, "--format", fmt)
        self.assertTrue(out.strip(), f"empty output, stderr: {err!r}")
        return code, out, err

    def changed(self, report, test_id):
        found = [c for c in report["changed"] if c["id"] == test_id]
        self.assertEqual(len(found), 1, report["changed"])
        return found[0]


class TestKinds(_Repo):
    def test_unchanged_test_reports_nothing(self):
        head = TEST_A.replace('"""Adds."""', '"""Adds two numbers."""') + "# note\n"
        code, report, _ = self.diff({"tests/test_a.py": TEST_A},
                                    {"tests/test_a.py": head})
        self.assertEqual(report["counts"],
                         {"added": 0, "removed": 0, "renamed": 0, "changed": 0})
        self.assertEqual(report["changed"], [])
        self.assertFalse(report["flagged"])
        self.assertEqual(code, EXIT_OK)

    def test_assert_removed(self):
        head = TEST_A.replace("    assert x > 0\n", "")
        code, report, _ = self.diff({"tests/test_a.py": TEST_A},
                                    {"tests/test_a.py": head})
        item = self.changed(report, "tests/test_a.py::test_math")
        self.assertIn("FEWER-ASSERTS", item["flags"])
        self.assertIn("ASSERT-REMOVED", item["flags"])
        self.assertEqual(item["asserts"], {"before": 2, "after": 1})
        self.assertEqual(item["removed_forms"], ["assert"])
        self.assertEqual(code, EXIT_FLAGGED)

    def test_self_assert_form_removed(self):
        base = ("import unittest\n\nclass T(unittest.TestCase):\n"
                "    def test_x(self):\n        self.assertEqual(1, 1)\n"
                "        self.assertIn(1, [1])\n")
        head = base.replace("self.assertIn(1, [1])", "self.assertEqual(2, 2)")
        code, report, _ = self.diff({"test_t.py": base}, {"test_t.py": head})
        item = self.changed(report, "test_t.py::T.test_x")
        self.assertNotIn("FEWER-ASSERTS", item["flags"])
        self.assertIn("ASSERT-REMOVED", item["flags"])
        self.assertEqual(item["removed_forms"], ["self.assertIn"])
        self.assertEqual(code, EXIT_FLAGGED)

    def test_loosened_assert_changed_count_unchanged(self):
        head = TEST_A.replace("assert x == 3", "assert x")
        code, report, _ = self.diff({"tests/test_a.py": TEST_A},
                                    {"tests/test_a.py": head})
        item = self.changed(report, "tests/test_a.py::test_math")
        self.assertEqual(item["flags"], [])
        self.assertTrue(item["count_unchanged"])
        self.assertEqual(code, EXIT_FLAGGED)
        _, text, _ = self.diff_again("text")
        self.assertIn("changed, count unchanged", text)

    def test_renamed_identical_body(self):
        head = TEST_A.replace("def test_math", "def test_arithmetic")
        code, report, _ = self.diff({"tests/test_a.py": TEST_A},
                                    {"tests/test_a.py": head})
        self.assertEqual(report["counts"],
                         {"added": 0, "removed": 0, "renamed": 1, "changed": 0})
        self.assertEqual(report["renamed"][0]["from"], "tests/test_a.py::test_math")
        self.assertEqual(report["renamed"][0]["to"], "tests/test_a.py::test_arithmetic")
        self.assertEqual(code, EXIT_OK)

    def test_renamed_across_files(self):
        code, report, _ = self.diff({"tests/test_a.py": TEST_A},
                                    {"tests/test_b.py": TEST_A})
        self.assertEqual(report["counts"]["renamed"], 1)
        self.assertEqual(report["renamed"][0]["to"], "tests/test_b.py::test_math")
        self.assertEqual(report["removed"], [])

    def test_skip_added(self):
        head = TEST_A.replace("def test_math", "@pytest.mark.skip\ndef test_math")
        code, report, _ = self.diff({"tests/test_a.py": TEST_A},
                                    {"tests/test_a.py": head})
        item = self.changed(report, "tests/test_a.py::test_math")
        self.assertIn("SKIP-ADDED", item["flags"])
        self.assertEqual(code, EXIT_FLAGGED)

    def test_unittest_skip_and_skiptest_call(self):
        base = ("import unittest\n\nclass T(unittest.TestCase):\n"
                "    def test_x(self):\n        self.assertTrue(1)\n")
        head = base.replace("        self.assertTrue(1)",
                            "        self.skipTest('later')\n        self.assertTrue(1)")
        _, report, _ = self.diff({"tests/test_t.py": base}, {"tests/test_t.py": head})
        self.assertIn("SKIP-ADDED", self.changed(report, "tests/test_t.py::T.test_x")["flags"])

    def test_xfail_added(self):
        head = TEST_A.replace("def test_math", "@pytest.mark.xfail(strict=False)\ndef test_math")
        _, report, _ = self.diff({"tests/test_a.py": TEST_A},
                                 {"tests/test_a.py": head})
        self.assertIn("XFAIL-ADDED", self.changed(report, "tests/test_a.py::test_math")["flags"])

    def test_class_skip_applies_to_methods(self):
        base = ("import unittest\n\nclass T(unittest.TestCase):\n"
                "    def test_x(self):\n        self.assertTrue(1)\n")
        head = base.replace("class T", "@unittest.skip('x')\nclass T")
        _, report, _ = self.diff({"tests/test_t.py": base}, {"tests/test_t.py": head})
        self.assertIn("SKIP-ADDED", self.changed(report, "tests/test_t.py::T.test_x")["flags"])

    def test_parametrize_fewer_cases(self):
        base = ("import pytest\n\n@pytest.mark.parametrize('n', [1, 2, 3, 4])\n"
                "def test_n(n):\n    assert n > 0\n")
        head = base.replace("[1, 2, 3, 4]", "[1, 2]")
        code, report, _ = self.diff({"tests/test_p.py": base}, {"tests/test_p.py": head})
        item = self.changed(report, "tests/test_p.py::test_n")
        self.assertIn("FEWER-CASES", item["flags"])
        self.assertEqual(item["cases"], {"before": 4, "after": 2})
        self.assertEqual(code, EXIT_FLAGGED)

    def test_mock_added_check(self):
        base = ("import app\n\ndef test_fetch():\n    assert app.fetch() == 1\n")
        head = ("import app\nfrom unittest import mock\n\ndef test_fetch():\n"
                "    with mock.patch('app.fetch', return_value=1):\n"
                "        assert app.fetch() == 1\n")
        code, report, _ = self.diff({"tests/test_m.py": base}, {"tests/test_m.py": head})
        self.assertIn("MOCK-ADDED", self.changed(report, "tests/test_m.py::test_fetch")["flags"])
        _, text, _ = self.diff_again("text")
        self.assertIn("MOCK-ADDED (check)", text)

    def test_conftest_fixture_changed(self):
        base = ("import pytest\n\n@pytest.fixture\ndef db():\n    return {'rows': 3}\n")
        head = base.replace("3", "0")
        code, report, _ = self.diff({"tests/conftest.py": base},
                                    {"tests/conftest.py": head})
        item = self.changed(report, "tests/conftest.py::db")
        self.assertEqual(item["kind"], "fixture")
        self.assertIn("FIXTURE-CHANGED", item["flags"])
        self.assertEqual(code, EXIT_FLAGGED)

    def test_added_only_exits_zero(self):
        head = TEST_A + "\n\ndef test_more():\n    assert 1\n"
        code, report, _ = self.diff({"tests/test_a.py": TEST_A},
                                    {"tests/test_a.py": head})
        self.assertEqual(report["counts"]["added"], 1)
        self.assertEqual(report["added"][0]["id"], "tests/test_a.py::test_more")
        self.assertEqual(code, EXIT_OK)

    def test_removed_is_flagged(self):
        code, report, _ = self.diff({"tests/test_a.py": TEST_A,
                                     "tests/test_b.py": "def test_b():\n    assert 2\n"},
                                    {"tests/test_a.py": TEST_A})
        self.assertEqual(report["removed"][0]["id"], "tests/test_b.py::test_b")
        self.assertEqual(code, EXIT_FLAGGED)

    def test_non_test_files_ignored(self):
        code, report, _ = self.diff({"src/app.py": "x = 1\n"}, {"src/app.py": "x = 2\n"})
        self.assertEqual(report["counts"]["changed"], 0)
        self.assertEqual(report["not_analysed"], [])
        self.assertEqual(code, EXIT_OK)


class TestFiles(_Repo):
    def test_syntax_error_reported_run_continues(self):
        bad = TEST_A.replace("def test_math():", "def test_math(:")
        other = TEST_A.replace("    assert x > 0\n", "")
        code, report, _ = self.diff({"tests/test_a.py": TEST_A, "tests/test_b.py": TEST_A},
                                    {"tests/test_a.py": bad, "tests/test_b.py": other})
        self.assertEqual(report["unparseable"],
                         [{"path": "tests/test_a.py", "side": "head",
                           "reason": "syntax error"}])
        self.assertIn("FEWER-ASSERTS",
                      self.changed(report, "tests/test_b.py::test_math")["flags"])
        self.assertEqual(code, EXIT_FLAGGED)

    def test_non_python_test_file_not_analysed(self):
        code, report, _ = self.diff({"tests/data.json": "{}\n"},
                                    {"tests/data.json": "[]\n"})
        self.assertEqual(report["not_analysed"],
                         [{"path": "tests/data.json", "reason": "not Python"}])
        self.assertEqual(code, EXIT_FLAGGED)
        _, text, _ = self.diff_again("text")
        self.assertIn("changed, not analysed", text)

    def test_helper_code_changed_noted(self):
        base = TEST_A + "\n\ndef helper():\n    return 3\n"
        head = base.replace("return 3", "return 0")
        code, report, _ = self.diff({"tests/test_a.py": base}, {"tests/test_a.py": head})
        self.assertEqual(report["other_code_changed"], ["tests/test_a.py"])
        self.assertEqual(code, EXIT_FLAGGED)


class TestFormatsAndPrivacy(_Repo):
    def test_text_and_md(self):
        head = TEST_A.replace("    assert x > 0\n", "")
        for fmt, marker in (("text", "CHANGED (1)"), ("md", "## CHANGED (1)")):
            with self.subTest(fmt=fmt):
                self._tmp.cleanup()
                self._tmp = tempfile.TemporaryDirectory()
                self.dir = self._tmp.name
                code, out, _ = self.diff({"tests/test_a.py": TEST_A},
                                         {"tests/test_a.py": head}, fmt=fmt)
                self.assertIn(marker, out)
                self.assertIn("FEWER-ASSERTS", out)
                self.assertIn("redaction: on", out)
                self.assertEqual(code, EXIT_FLAGGED)

    def test_json_schema(self):
        _, report, _ = self.diff({"tests/test_a.py": TEST_A}, {"tests/test_a.py": TEST_A + "#\n"})
        self.assertEqual(report["schema"], "testdelta-testdiff/1")
        self.assertEqual(list(report), ["schema", "base", "head", "counts", "flagged",
                                        "added", "removed", "renamed", "changed",
                                        "unparseable", "not_analysed",
                                        "other_code_changed"])
        self.assertEqual(len(report["base"]), 12)

    def test_reproducible(self):
        head = TEST_A.replace("assert x == 3", "assert x")
        _, first, _ = self.diff({"tests/test_a.py": TEST_A}, {"tests/test_a.py": head},
                                fmt="text")
        _, second, _ = self.diff_again("text")
        self.assertEqual(first, second)

    def test_body_text_never_printed(self):
        body = (f"def test_secret():\n    {SENTINEL} = '{SENTINEL}'\n"
                f"    assert {SENTINEL}  # {SENTINEL}\n")
        changed = body.replace(f"    assert {SENTINEL}  # {SENTINEL}\n", "")
        base_files = {"tests/test_s.py": body, "tests/test_r.py": body.replace(
            "test_secret", "test_gone"), "tests/test_n.py": body.replace(
            "test_secret", "test_old"), "tests/data.txt": SENTINEL}
        head_files = {"tests/test_s.py": changed, "tests/test_n.py": body.replace(
            "test_secret", "test_new"), "tests/test_bad.py": body + "def (:\n",
            "tests/data.txt": SENTINEL + "2"}
        for fmt in ("text", "md", "json"):
            with self.subTest(fmt=fmt):
                self._tmp.cleanup()
                self._tmp = tempfile.TemporaryDirectory()
                self.dir = self._tmp.name
                code, out, err = self.diff(base_files, head_files, fmt=fmt)
                text = out if isinstance(out, str) else json.dumps(out)
                self.assertIn("test_secret", text)
                self.assertNotIn(SENTINEL, text)
                self.assertNotIn(SENTINEL, err)
                self.assertEqual(code, EXIT_FLAGGED)


class TestGitSafety(_Repo):
    def test_repo_left_unchanged(self):
        repo, base, head = fx.two_commits(
            self.dir, {"tests/test_a.py": TEST_A},
            {"tests/test_a.py": TEST_A.replace("assert x > 0", "pass")})
        fx.write(repo, "tests/test_a.py", "uncommitted\n")
        before = fx.status(repo)
        code, out, err = run(base, head, "--repo", repo)
        self.assertTrue(out.strip(), err)
        self.assertEqual(fx.status(repo), before)
        self.assertEqual(code, EXIT_FLAGGED)

    def test_only_allowed_subcommands_run(self):
        repo, base, head = fx.two_commits(self.dir, {"tests/test_a.py": TEST_A},
                                          {"tests/test_a.py": TEST_A + "#\n"})
        seen = []
        real = _git.build_argv

        def spy(repo_, subcommand, args, executable="git"):
            seen.append(subcommand)
            return real(repo_, subcommand, args, executable)
        with mock.patch.object(_git, "build_argv", spy):
            code, out, err = run(base, head, "--repo", repo)
        self.assertTrue(out.strip(), err)
        self.assertTrue(seen)
        self.assertLessEqual(set(seen), {"rev-parse", "diff", "show"})

    def test_allow_list_refuses_checkout(self):
        with self.assertRaises(_git.CommandRefused):
            _git.build_argv("/nonexistent", "checkout", ["main"])

    def test_option_like_rev_is_usage_error(self):
        repo, base, _ = fx.two_commits(self.dir, {"tests/test_a.py": TEST_A},
                                       {"tests/test_a.py": TEST_A})
        code, out, err = run("--output=/tmp/x", base, "--repo", repo)
        self.assertTrue(err.strip())
        self.assertEqual(code, EXIT_USAGE)
        code, out, err = run(base, "-x", "--repo", repo)
        self.assertTrue(err.strip())
        self.assertEqual(code, EXIT_USAGE)

    def test_unknown_rev_and_not_a_repo(self):
        repo, base, _ = fx.two_commits(self.dir, {"tests/test_a.py": TEST_A},
                                       {"tests/test_a.py": TEST_A})
        code, out, err = run(base, "deadbeef" * 5, "--repo", repo)
        self.assertTrue(err.strip())
        self.assertIn("unknown revision", err)
        self.assertEqual(code, EXIT_INPUT)
        plain = tempfile.TemporaryDirectory()
        self.addCleanup(plain.cleanup)
        code, out, err = run("HEAD~1", "HEAD", "--repo", plain.name)
        self.assertTrue(err.strip())
        self.assertIn("not a git repository", err)
        self.assertEqual(code, EXIT_INPUT)

    def test_bad_format_is_usage_error(self):
        code, out, err = run("a", "b", "--format", "html")
        self.assertTrue(err.strip())
        self.assertEqual(code, EXIT_USAGE)


if __name__ == "__main__":
    unittest.main()
