"""Run the full unittest suite (discover -s tests -t .) and also write JUnit XML.

CI only (BRIEF-DEVWS-057). Standard library only. The -v text still goes to stderr,
as with `python -m unittest discover -s tests -t . -v`. Exit 0 if all pass, else 1.
Usage: python -I .github/scripts/junit_unittest.py [--junit junit.xml]
"""
import argparse
import sys
import time
import unittest
import xml.etree.ElementTree as ET


class JUnitResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cases = {}  # test id -> [test, seconds, outcome, message, detail]
        self._start = {}

    def _case(self, test):
        return self.cases.setdefault(test.id(), [test, 0.0, "pass", "", ""])

    def _set(self, test, outcome, message="", detail=""):
        case = self._case(test)
        if case[2] in ("pass", "skipped") or outcome == "error":
            case[2:] = [outcome, message, detail]

    def startTest(self, test):
        self._start[test.id()] = time.perf_counter()
        super().startTest(test)

    def stopTest(self, test):
        super().stopTest(test)
        self._case(test)[1] = time.perf_counter() - self._start.pop(test.id(), time.perf_counter())

    def addSuccess(self, test):
        super().addSuccess(test)
        self._case(test)

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._set(test, "failure", str(err[1]), self.failures[-1][1])

    def addError(self, test, err):
        super().addError(test, err)
        self._set(test, "error", str(err[1]), self.errors[-1][1])

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            kind = "failure" if issubclass(err[0], test.failureException) else "error"
            listing = self.failures if kind == "failure" else self.errors
            self._set(test, kind, f"{subtest.id()}: {err[1]}", listing[-1][1])

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._set(test, "skipped", reason)

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self._case(test)

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._set(test, "failure", "unexpected success")


def write_junit(result, path, seconds):
    counts = {"failure": 0, "error": 0, "skipped": 0}
    suite = ET.Element("testsuite", name="devtools")
    for test, secs, outcome, message, detail in result.cases.values():
        classname, _, name = test.id().rpartition(".")
        case = ET.SubElement(suite, "testcase", classname=classname, name=name, time=f"{secs:.3f}")
        if outcome != "pass":
            counts[outcome] += 1
            ET.SubElement(case, outcome, message=message.splitlines()[0] if message else "").text = detail or None
    attrs = {"tests": str(len(result.cases)), "failures": str(counts["failure"]),
             "errors": str(counts["error"]), "skipped": str(counts["skipped"]), "time": f"{seconds:.3f}"}
    suite.attrib.update(attrs)
    root = ET.Element("testsuites", attrs)
    root.append(suite)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--junit", default="junit.xml", help="JUnit XML output path")
    args = parser.parse_args(argv)
    suite = unittest.TestLoader().discover("tests", top_level_dir=".")
    runner = unittest.TextTestRunner(verbosity=2, resultclass=JUnitResult)
    start = time.perf_counter()
    result = runner.run(suite)
    write_junit(result, args.junit, time.perf_counter() - start)
    print(f"JUnit: {len(result.cases)} test cases written to {args.junit}", file=sys.stderr)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
