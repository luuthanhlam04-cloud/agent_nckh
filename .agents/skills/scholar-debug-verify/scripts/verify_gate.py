#!/usr/bin/env python3
"""
Deterministic Verification Gate for Digital Scholar (agent_nckh).
Runs:
  1. Phase 1 AST Architecture Police (Tier A/B/C static rules)
  2. Offline-safe pytest unit suite (tests/)
  3. Git working tree hygiene summary

Exit code: 0 only if Tier A FAIL == 0 AND all unit tests pass.
"""
import os
import subprocess
import sys

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

from production_check import run_linter  # noqa: E402


def main() -> int:
    os.chdir(ROOT_DIR)
    print("=== [GATE 1/3] AST ARCHITECTURE POLICE ===")
    tier_a_fails = run_linter()

    print("\n=== [GATE 2/3] UNIT TESTS (unittest discover tests/) ===")
    test_cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py", "-v"]
    res = subprocess.run(test_cmd, cwd=ROOT_DIR)
    tests_ok = res.returncode == 0

    print("\n=== [GATE 3/3] GIT HYGIENE CHECK ===")
    git_res = subprocess.run(["git", "status", "--short"], cwd=ROOT_DIR, capture_output=True, text=True)
    if git_res.returncode == 0:
        lines = [ln for ln in git_res.stdout.splitlines() if ln.strip()]
        print(f"Modified/Untracked paths: {len(lines)}")
        for ln in lines[:20]:
            print(f"  {ln}")
        if any(".env" in ln and ".env.example" not in ln for ln in lines):
            print("WARNING: .env appears in git status! Never commit secrets.")
    else:
        print("(git status unavailable)")

    print("\n=== VERIFICATION RECEIPT ===")
    print(f"  Tier A Fails : {tier_a_fails}")
    print(f"  Unit Tests   : {'PASS' if tests_ok else 'FAIL'}")

    if tier_a_fails == 0 and tests_ok:
        print("  VERDICT      : PASS")
        return 0
    print("  VERDICT      : FAIL")
    return 1


if __name__ == "__main__":
    sys.exit(main())
