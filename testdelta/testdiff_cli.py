"""testdelta test-diff BASE HEAD [--repo PATH] [--format text|md|json]
(BRIEF-DEVWS-052). Read-only git through _git; everything printed passes
through cli._write (redacted)."""
import argparse
import sys

from testdelta import _git
from testdelta.cli import EXIT_INPUT, EXIT_OK, EXIT_USAGE, _ArgError, _fail, _Parser, _write
from testdelta.testdiff import analyse
from testdelta.testdiff_report import FORMATS, render

EXIT_FLAGGED = 1

EPILOG = """\
exit codes:
  code  meaning
  0     nothing flagged: no test changed or removed (added and renamed
        tests only, or no test edits at all)
  1     flagged: a test or fixture changed or was removed, a test file is
        unparseable, a non-Python test file changed, or code outside the
        tests of a test file changed; open the diff for each
  2     usage error, or a revision starting with '-'
  4     not a git repository, unknown revision, git missing, git timed out
        or an output limit

test-diff runs read-only git only (rev-parse, diff, show): it never checks
out, never writes and never runs tests. The report holds test names, counts
and flags only, never test code.
"""


def _build_parser():
    parser = _Parser(prog="testdelta test-diff", epilog=EPILOG,
                     formatter_class=argparse.RawDescriptionHelpFormatter,
                     description="Show every test whose code changed between two "
                                 "git revisions, with flags for changes that can "
                                 "weaken a test.")
    parser.add_argument("base", help="base revision")
    parser.add_argument("head", help="head revision")
    parser.add_argument("--repo", default=".", metavar="PATH",
                        help="git repository (default: current directory)")
    parser.add_argument("--format", choices=FORMATS, default="text",
                        help="report format (default: text)")
    return parser


def main(argv):
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except _ArgError as exc:
        _write(sys.stderr, parser.format_usage())
        return _fail(str(exc), EXIT_USAGE)
    except SystemExit as exc:          # --help
        return exc.code or EXIT_OK
    try:
        _git.check_rev(args.base)
        _git.check_rev(args.head)
    except _git.UsageError as exc:
        return _fail(str(exc), EXIT_USAGE)
    try:
        git = _git.Git(args.repo)
        git.verify_repo()
        base, head = git.resolve(args.base), git.resolve(args.head)
        report = analyse(git, base, head)
    except _git.GitError as exc:
        return _fail(str(exc), EXIT_INPUT)
    _write(sys.stdout, render(report, args.format))
    return EXIT_FLAGGED if report.flagged_count() else EXIT_OK
