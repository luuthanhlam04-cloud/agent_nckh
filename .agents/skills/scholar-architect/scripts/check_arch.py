#!/usr/bin/env python3
"""
Fast AST Architecture Police runner for Digital Scholar (agent_nckh).
Runs Phase 1 static analysis (Tier A/B/C) without network-dependent integration tests.
Exit code: 0 if 0 Tier A FAIL, 1 if any Tier A FAIL.
"""
import os
import sys

# Ensure project root is on sys.path regardless of CWD
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

from production_check import run_linter  # noqa: E402


def main() -> int:
    os.chdir(ROOT_DIR)
    fail_count = run_linter()
    if fail_count > 0:
        print(f"\n[ARCH-CHECK FAILED] {fail_count} Tier A violation(s) found. Fix before proceeding.")
        return 1
    print("\n[ARCH-CHECK PASSED] 0 Tier A violations.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
