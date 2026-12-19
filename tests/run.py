"""Run the unit suite in parallel, stdlib only (N5): one `python3 -m
unittest` process per test class, at most N at a time. Prints the full
output of each class that failed or whose summary carries counts (skips,
expected failures), then one total. Exits non-zero
when any class fails, a module fails to import, or no test is discovered.

Usage: python3 tests/run.py [N]   (default N: CPU count)
"""
import os
import re
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent


def test_ids(suite):
    for test in suite:
        yield from test_ids(test) if isinstance(test, unittest.TestSuite) else [test.id()]


def run_class(name):
    return subprocess.run([sys.executable, "-m", "unittest", name], cwd=HERE, capture_output=True, text=True)


def main():
    loader = unittest.TestLoader()
    suite = loader.discover(str(HERE), top_level_dir=str(HERE))
    if loader.errors:
        print(*loader.errors, sep="\n", file=sys.stderr)
        return 1
    classes = {}
    for test_id in test_ids(suite):
        classes.setdefault(test_id.rsplit(".", 1)[0], []).append(test_id)
    if not classes:
        print("no tests discovered", file=sys.stderr)
        return 1
    # Largest classes first, so a long one does not start last.
    names = sorted(classes, key=lambda name: -len(classes[name]))
    with ThreadPoolExecutor(int(sys.argv[1]) if len(sys.argv) > 1 else os.cpu_count() or 1) as pool:
        results = list(pool.map(run_class, names))
    ran = 0
    for result in results:
        count = re.search(r"^Ran (\d+) test", result.stderr, re.MULTILINE)
        ran += int(count[1]) if count else 0
        if result.returncode or re.search(r"^(OK|FAILED) \(", result.stderr, re.MULTILINE):
            sys.stdout.write(result.stdout)
            sys.stderr.write(result.stderr)
    failed = sum(1 for result in results if result.returncode)
    print(f"Ran {ran} tests in {len(names)} classes", file=sys.stderr)
    print(f"FAILED ({failed} classes)" if failed else "OK", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
