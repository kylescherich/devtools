"""Render a test-diff Report as text, md or json (BRIEF-DEVWS-052).

Names, counts and flags only, never test bodies. Paths and test names are
untrusted: escaped for the format here, and redacted by cli._write. Output
is deterministic (sorted, no dates)."""
import json

from testdelta.report import escape_md, escape_text

FORMATS = ("text", "md", "json")
SCHEMA = "testdelta-testdiff/1"
_SHOWN_FLAG = {"MOCK-ADDED": "MOCK-ADDED (check)"}


def _flags(change):
    words = [_SHOWN_FLAG.get(f, f) for f in change["flags"]]
    if change["count_unchanged"]:
        words.append("changed, count unchanged")
    words.append(f"asserts {change['asserts']['before']} -> {change['asserts']['after']}")
    if change["removed_forms"]:
        words.append("removed forms: " + ", ".join(change["removed_forms"]))
    if change["cases"] is not None:
        cases = change["cases"]
        show = lambda v: "-" if v is None else str(v)   # noqa: E731
        words.append(f"cases {show(cases['before'])} -> {show(cases['after'])}")
    return "; ".join(words)


def _lines(report, esc):
    """(section title, [entry line]) in report order, non-empty sections only."""
    sections = [
        ("CHANGED", [f"{esc(c['id'])} [{c['kind']}]: {_flags(c)}" for c in report.changed]),
        ("REMOVED", [f"{esc(r['id'])} [{r['kind']}]" for r in report.removed]),
        ("RENAMED", [f"{esc(r['from'])} -> {esc(r['to'])} [{r['kind']}]"
                     for r in report.renamed]),
        ("ADDED", [f"{esc(a['id'])} [{a['kind']}]" for a in report.added]),
        ("UNPARSEABLE", [f"{esc(u['path'])}: {u['side']}: {u['reason']}, not analysed"
                         for u in report.unparseable]),
        ("NOT ANALYSED", [f"{esc(n['path'])}: changed, not analysed ({n['reason']})"
                          for n in report.not_analysed]),
        ("OTHER CODE CHANGED", [f"{esc(p)}: code outside tests and fixtures changed"
                                for p in report.other_code_changed]),
    ]
    return [(title, entries) for title, entries in sections if entries]


def _head(report):
    counts = report.counts()
    flagged = report.flagged_count()
    result = (f"{flagged} flagged (open the diff for each)" if flagged
              else "nothing flagged")
    return [f"base {report.base[:12]} -> head {report.head[:12]}",
            "redaction: on",
            f"result: {result}",
            "counts: " + ", ".join(f"{k} {v}" for k, v in counts.items())]


def render_text(report):
    out = ["testdelta test-diff", *_head(report)]
    for title, entries in _lines(report, escape_text):
        out += ["", f"{title} ({len(entries)})", *(f"  {e}" for e in entries)]
    return "\n".join(out) + "\n"


def render_md(report):
    out = ["# testdelta test-diff", ""] + [f"- {line}" for line in _head(report)]
    for title, entries in _lines(report, escape_md):
        out += ["", f"## {title} ({len(entries)})", "", *(f"- {e}" for e in entries)]
    return "\n".join(out) + "\n"


def render_json(report):
    document = {
        "schema": SCHEMA,
        "base": report.base[:12],
        "head": report.head[:12],
        "counts": report.counts(),
        "flagged": report.flagged_count() > 0,
        "added": report.added,
        "removed": report.removed,
        "renamed": report.renamed,
        "changed": report.changed,
        "unparseable": report.unparseable,
        "not_analysed": report.not_analysed,
        "other_code_changed": report.other_code_changed,
    }
    return json.dumps(document, indent=2, ensure_ascii=True) + "\n"


def render(report, fmt):
    return {"text": render_text, "md": render_md, "json": render_json}[fmt](report)
