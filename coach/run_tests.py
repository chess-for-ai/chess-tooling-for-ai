#!/usr/bin/env python3
"""Run the test suite without pytest (stdlib only).

Usage: python3 run_tests.py
Discovers test_* functions in tests/test_*.py, runs each, reports
pass/fail per test and exits non-zero on any failure. The tests
themselves only need python-chess (via error_anatomy/ensemble);
Blunder Tutor is not required.
"""
import importlib.util
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def main() -> int:
    if sys.version_info < (3, 11):
        print(f"Python 3.11 or later is needed. This is {sys.version.split()[0]}.")
        return 1
    tests_dir = os.path.join(HERE, "tests")
    passed = failed = 0
    for name in sorted(os.listdir(tests_dir)):
        if not (name.startswith("test_") and name.endswith(".py")):
            continue
        path = os.path.join(tests_dir, name)
        spec = importlib.util.spec_from_file_location(name[:-3], path)
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except Exception:
            failed += 1
            print(f"FAIL {name} (import)")
            traceback.print_exc()
            continue
        for attr in sorted(dir(module)):
            if not attr.startswith("test_"):
                continue
            fn = getattr(module, attr)
            if not callable(fn):
                continue
            try:
                fn()
            except Exception:
                failed += 1
                print(f"FAIL {name}::{attr}")
                traceback.print_exc()
            else:
                passed += 1
                print(f"pass {name}::{attr}")
    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
