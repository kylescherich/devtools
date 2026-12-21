"""testdelta test-diff analysis (BRIEF-DEVWS-052): which tests and fixtures
changed between two revisions, and whether a change could weaken a test.

Pure functions over source text; git is reached only through _git.Git.
Only names, counts and flags leave this module: never source text.

Test files: test_*.py, *_test.py, conftest.py and any .py under a tests/
folder. Other changed files under tests/ (or named test_* / *_test) are
"changed, not analysed".

Items per file: module functions and class methods (nested classes too)
named test*, and fixtures: functions decorated fixture / pytest.fixture(...)
and the unittest / pytest setup and teardown hooks. An item's id is
path::Class.name.
"""
import ast
import copy
import hashlib
from collections import Counter
from dataclasses import dataclass, field

MAX_BLOB_BYTES = 5 * 1024 * 1024

FLAG_ORDER = ("FEWER-ASSERTS", "ASSERT-REMOVED", "SKIP-ADDED", "XFAIL-ADDED",
              "FEWER-CASES", "MOCK-ADDED", "FIXTURE-CHANGED")
SETUP_NAMES = frozenset({
    "setUp", "tearDown", "setUpClass", "tearDownClass", "setUpModule",
    "tearDownModule", "asyncSetUp", "asyncTearDown", "setup_method",
    "teardown_method", "setup_function", "teardown_function", "setup_module",
    "teardown_module", "setup_class", "teardown_class"})
SKIP_NAMES = frozenset({"skip", "skipif", "skipIf", "skipUnless"})
XFAIL_NAMES = frozenset({"xfail", "expectedFailure"})
SKIP_CALLS = frozenset({"self.skipTest", "pytest.skip"})
XFAIL_CALLS = frozenset({"pytest.xfail"})
PYTEST_FORMS = frozenset({"raises", "warns", "approx"})
MOCK_NAMES = frozenset({"Mock", "MagicMock", "AsyncMock", "NonCallableMock",
                        "create_autospec"})
MOCK_FIXTURES = frozenset({"monkeypatch", "mocker"})


@dataclass
class Item:
    id: str
    kind: str                      # "test" | "fixture"
    fingerprint: str
    asserts: Counter = field(default_factory=Counter)
    skips: int = 0
    xfails: int = 0
    cases: object = None           # None: not parametrized; int; "?" unknown
    mocks: int = 0


class Unparseable(Exception):
    pass


def is_python_test_path(path):
    parts = path.split("/")
    name = parts[-1]
    if not name.endswith(".py"):
        return False
    stem = name[:-3]
    return ("tests" in parts[:-1] or name == "conftest.py"
            or stem.startswith("test_") or stem.endswith("_test"))


def is_other_test_path(path):
    """A changed file that belongs to the tests but is not Python."""
    parts = path.split("/")
    name = parts[-1]
    stem = name.rsplit(".", 1)[0]
    return (not name.endswith(".py")
            and ("tests" in parts[:-1] or stem.startswith("test_")
                 or stem.endswith("_test")))


def _dotted(node):
    """'pytest.mark.skip' for a Name/Attribute chain (a Call is unwrapped)."""
    if isinstance(node, ast.Call):
        node = node.func
    names = []
    while isinstance(node, ast.Attribute):
        names.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        names.append(node.id)
        return ".".join(reversed(names))
    return ""


def _last(dotted):
    return dotted.rsplit(".", 1)[-1]


def _strip_docstring(body):
    if (body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)):
        return body[1:]
    return body


def _dump(node):
    return ast.dump(node, include_attributes=False)


def _fingerprint(node, class_decorators):
    parts = [type(node).__name__, _dump(node.args)]
    parts += [_dump(d) for d in class_decorators]
    parts += [_dump(d) for d in node.decorator_list]
    parts += [_dump(n) for n in _strip_docstring(node.body)]
    if node.returns is not None:
        parts.append(_dump(node.returns))
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def _assert_form(call):
    dotted = _dotted(call.func)
    if dotted.startswith("self.") and dotted.count(".") == 1:
        attr = dotted[5:]
        if attr.startswith("assert") or attr.startswith("fail"):
            return dotted
    if dotted in {f"pytest.{n}" for n in PYTEST_FORMS} or dotted in PYTEST_FORMS:
        return "pytest." + _last(dotted)
    return None


def _is_mock(dotted):
    if not dotted:
        return False
    parts = dotted.split(".")
    if parts[0] in MOCK_FIXTURES and len(parts) > 1:
        return True
    return "patch" in parts or parts[-1] in MOCK_NAMES


def _cases(decorators):
    total, seen = 1, False
    for dec in decorators:
        if not (isinstance(dec, ast.Call) and _last(_dotted(dec)) == "parametrize"):
            continue
        seen = True
        values = dec.args[1] if len(dec.args) > 1 else next(
            (k.value for k in dec.keywords if k.arg == "argvalues"), None)
        if isinstance(values, (ast.List, ast.Tuple, ast.Set)) and not any(
                isinstance(e, ast.Starred) for e in values.elts):
            if total != "?":
                total *= len(values.elts)
        else:
            total = "?"
    return total if seen else None


def _measure(item, node, class_decorators):
    decorators = list(class_decorators) + list(node.decorator_list)
    for dec in decorators:
        name = _last(_dotted(dec))
        if name in SKIP_NAMES:
            item.skips += 1
        elif name in XFAIL_NAMES:
            item.xfails += 1
        if _is_mock(_dotted(dec)):
            item.mocks += 1
    item.cases = _cases(node.decorator_list)
    arguments = node.args.posonlyargs + node.args.args + node.args.kwonlyargs
    item.mocks += sum(1 for a in arguments if a.arg in MOCK_FIXTURES)
    for stmt in _strip_docstring(node.body):
        for sub in ast.walk(stmt):
            if isinstance(sub, ast.Assert):
                item.asserts["assert"] += 1
            elif isinstance(sub, ast.Call):
                form = _assert_form(sub)
                if form:
                    item.asserts[form] += 1
                dotted = _dotted(sub.func)
                if dotted in SKIP_CALLS:
                    item.skips += 1
                elif dotted in XFAIL_CALLS:
                    item.xfails += 1
                if _is_mock(dotted):
                    item.mocks += 1


def _kind(node):
    if any(_last(_dotted(d)) == "fixture" for d in node.decorator_list):
        return "fixture"
    if node.name in SETUP_NAMES:
        return "fixture"
    if node.name.startswith("test"):
        return "test"
    return None


_FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _collect(body, path, prefix, class_decorators, items):
    """Items of one body; returns the body with item functions left out
    (the 'other code' of the file)."""
    rest = []
    for node in body:
        if isinstance(node, _FUNCS) and _kind(node):
            item_id = f"{path}::{prefix}{node.name}"
            item = Item(item_id, _kind(node), _fingerprint(node, class_decorators))
            _measure(item, node, class_decorators)
            items[item_id] = item
            continue
        if isinstance(node, ast.ClassDef):
            inner = _collect(node.body, path, f"{prefix}{node.name}.",
                             list(class_decorators) + list(node.decorator_list), items)
            node = copy.copy(node)
            node.body = inner
        rest.append(node)
    return rest


def parse(path, data):
    """(items {id: Item}, other-code fingerprint) for one file version;
    Unparseable with a fixed reason."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Unparseable("not UTF-8") from None
    try:
        tree = ast.parse(text, filename="<test-diff>")
    except (SyntaxError, ValueError):
        raise Unparseable("syntax error") from None
    items = {}
    rest = _collect(_strip_docstring(tree.body), path, "", [], items)
    other = hashlib.sha256("\n".join(_dump(n) for n in rest).encode("utf-8")).hexdigest()
    return items, other


@dataclass
class Report:
    base: str
    head: str
    added: list = field(default_factory=list)        # [{"id", "kind"}]
    removed: list = field(default_factory=list)
    renamed: list = field(default_factory=list)      # [{"from", "to", "kind"}]
    changed: list = field(default_factory=list)
    unparseable: list = field(default_factory=list)  # [{"path", "side", "reason"}]
    not_analysed: list = field(default_factory=list)  # [{"path", "reason"}]
    other_code_changed: list = field(default_factory=list)

    def counts(self):
        return {"added": len(self.added), "removed": len(self.removed),
                "renamed": len(self.renamed), "changed": len(self.changed)}

    def flagged_count(self):
        return (len(self.changed) + len(self.removed) + len(self.unparseable)
                + len(self.not_analysed) + len(self.other_code_changed))


def _compare(before, after):
    flags = []
    total_b, total_a = sum(before.asserts.values()), sum(after.asserts.values())
    removed_forms = sorted(f for f in before.asserts if after.asserts[f] < before.asserts[f])
    if total_a < total_b:
        flags.append("FEWER-ASSERTS")
    if removed_forms:
        flags.append("ASSERT-REMOVED")
    if after.skips > before.skips:
        flags.append("SKIP-ADDED")
    if after.xfails > before.xfails:
        flags.append("XFAIL-ADDED")
    if (isinstance(before.cases, int) and isinstance(after.cases, int)
            and after.cases < before.cases):
        flags.append("FEWER-CASES")
    if after.mocks > before.mocks:
        flags.append("MOCK-ADDED")
    if before.kind == "fixture" or after.kind == "fixture":
        flags.append("FIXTURE-CHANGED")
    cases = None
    if before.cases is not None or after.cases is not None:
        cases = {"before": before.cases, "after": after.cases}
    return {"id": after.id, "kind": after.kind, "flags": flags,
            "asserts": {"before": total_b, "after": total_a},
            "removed_forms": removed_forms, "cases": cases,
            "count_unchanged": total_a == total_b}


def _side(base_bad, head_bad):
    return "both" if base_bad and head_bad else ("base" if base_bad else "head")


def analyse(git, base, head):
    """Report for base..head; git is a _git.Git (or a test double with
    changed_paths() and blob())."""
    from testdelta._git import OutputLimit
    report = Report(base, head)
    before, after = {}, {}
    for path in git.changed_paths(base, head):
        if not is_python_test_path(path):
            if is_other_test_path(path):
                report.not_analysed.append({"path": path, "reason": "not Python"})
            continue
        versions, problems = [], []
        for rev in (base, head):
            try:
                versions.append(git.blob(rev, path, MAX_BLOB_BYTES))
            except OutputLimit:
                versions.append(None)
                problems.append((rev, "too large"))
        if versions == [None, None] and not problems:
            report.not_analysed.append({"path": path, "reason": "not a regular file"})
            continue
        parsed = []
        for rev, data in zip((base, head), versions):
            if data is None:
                parsed.append(None)
                continue
            try:
                parsed.append(parse(path, data))
            except Unparseable as exc:
                parsed.append(None)
                problems.append((rev, str(exc)))
        if problems:
            sides = {rev for rev, _ in problems}
            reasons = sorted({reason for _, reason in problems})
            report.unparseable.append({"path": path,
                                       "side": _side(base in sides, head in sides),
                                       "reason": ", ".join(reasons)})
            continue
        if parsed[0]:
            before.update(parsed[0][0])
        if parsed[1]:
            after.update(parsed[1][0])
        if parsed[0] and parsed[1] and parsed[0][1] != parsed[1][1]:
            report.other_code_changed.append(path)
    for item_id in sorted(before.keys() & after.keys()):
        if before[item_id].fingerprint != after[item_id].fingerprint:
            report.changed.append(_compare(before[item_id], after[item_id]))
    gone = [before[i] for i in sorted(before.keys() - after.keys())]
    new = [after[i] for i in sorted(after.keys() - before.keys())]
    used = set()
    for old in gone:
        match = next((n for n in new if n.id not in used and n.kind == old.kind
                      and n.fingerprint == old.fingerprint), None)
        if match is None:
            report.removed.append({"id": old.id, "kind": old.kind})
        else:
            used.add(match.id)
            report.renamed.append({"from": old.id, "to": match.id, "kind": old.kind})
    report.added = [{"id": n.id, "kind": n.kind} for n in new if n.id not in used]
    return report
