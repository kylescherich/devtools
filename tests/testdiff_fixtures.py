"""Synthetic git repositories for testdelta test-diff tests (BRIEF-DEVWS-052),
built at test time in temp dirs. The git primitives (fixed names, dates and
config) come from tests/gitarch_fixtures.py; this module only adds the
two-commit BASE -> HEAD shape every test-diff test uses."""
from tests.gitarch_fixtures import commit, git, init_repo, write

BASE_DATE = "2026-02-01T10:00:00Z"
HEAD_DATE = "2026-02-02T10:00:00Z"


def two_commits(directory, base_files, head_files, name="repo"):
    """A repo whose first commit holds base_files and whose second holds
    head_files ({path: text}; a path missing from head_files is deleted).
    Returns (repo, base_hash, head_hash)."""
    repo = init_repo(directory, name)
    for path, text in base_files.items():
        write(repo, path, text)
    write(repo, "README.txt", "fixture\n")
    base = commit(repo, "base", BASE_DATE)
    for path in base_files:
        if path not in head_files:
            git(repo, "rm", "-q", path, date=HEAD_DATE)
    for path, text in head_files.items():
        write(repo, path, text)
    head = commit(repo, "head", HEAD_DATE)
    return repo, base, head


def status(repo):
    """Porcelain status bytes and HEAD, for the read-only check."""
    return (git(repo, "status", "--porcelain", "--ignored"),
            git(repo, "rev-parse", "HEAD"))
