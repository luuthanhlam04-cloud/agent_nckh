#!/usr/bin/env python3
"""
AST Refactoring X-Ray Analyzer for Digital Scholar (agent_nckh).

Given a target Python file (especially >500-1000 lines), computes:
  1. Structural metrics (lines, classes, methods, Tier B length violations).
  2. Blast Radius: every file across src/, main.py, tests/, tools/ importing from it.
  3. Self-Attribute Coupling Map for classes (to reveal natural extraction seams).
  4. Leaf-Node Candidates (functions/methods with minimal internal state coupling).
  5. Layer & Filename-Keyed AST Rule warnings (A006, A008, C004, etc.).

Usage:
  .\\venv\\Scripts\\python.exe .agents\\skills\\scholar-safe-refactor\\scripts\\analyze_refactor.py src\\ui\\spotlight.py
"""
import argparse
import ast
import collections
import os
import sys

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

from rules.dependency_map import get_layer  # noqa: E402

FILENAME_KEYED_RULES = {
    "spotlight.py": ["A001 SleepBan (UI file)", "Audit drift: signal-catalog.md"],
    "workers.py": ["A002 UIImportBan", "Audit drift: signal-catalog.md"],
    "voice_engine.py": ["C004 GCDiscipline (transcribe* must call gc.collect())"],
    "semantic_interceptor.py": ["A008 PureRouter (no subprocess/yt_dlp/webbrowser/os.startfile)"],
    "main.py": ["A001 SleepBan", "A003 LoadDotenvOnce (allowed entry point)"],
    "config.py": ["B005 ConfigRule (central os.getenv home)"],
    "interfaces.py": ["Audit drift: architecture-map.md (ABC inventory)"],
}


def module_name_from_path(rel_path: str) -> str:
    norm = rel_path.replace("\\", "/")
    if norm.endswith(".py"):
        norm = norm[:-3]
    if norm.endswith("/__init__"):
        norm = norm[:-9]
    return norm.replace("/", ".")


def scan_blast_radius(target_mod: str, target_abs: str) -> list[tuple[str, list[str]]]:
    callers: list[tuple[str, list[str]]] = []
    scan_roots = ["src", "tests", "tools"]
    candidate_files = []
    for root_name in scan_roots:
        rpath = os.path.join(ROOT_DIR, root_name)
        if not os.path.isdir(rpath):
            continue
        for dp, dns, fns in os.walk(rpath):
            dns[:] = [d for d in dns if d != "__pycache__"]
            for fn in fns:
                if fn.endswith(".py"):
                    candidate_files.append(os.path.join(dp, fn))
    for top in ("main.py", "run_tests.py", "production_check.py"):
        tp = os.path.join(ROOT_DIR, top)
        if os.path.isfile(tp):
            candidate_files.append(tp)

    for fpath in sorted(candidate_files):
        if os.path.abspath(fpath) == target_abs:
            continue
        try:
            with open(fpath, encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=fpath)
        except Exception:
            continue
        imported_syms: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module == target_mod or node.module.startswith(target_mod + "."):
                    imported_syms.extend(a.name for a in node.names)
            elif isinstance(node, ast.Import):
                for a in node.names:
                    if a.name == target_mod or a.name.startswith(target_mod + "."):
                        imported_syms.append(a.name)
        if imported_syms:
            callers.append((os.path.relpath(fpath, ROOT_DIR), sorted(set(imported_syms))))
    return callers


def analyze_class_seams(cls_node: ast.ClassDef) -> None:
    cls_len = (cls_node.end_lineno or cls_node.lineno) - cls_node.lineno
    print(f"\n--- CLASS: {cls_node.name} ({cls_len} lines) ---")
    attr_to_methods: dict[str, list[str]] = collections.defaultdict(list)
    leaf_methods: list[tuple[str, int]] = []
    long_methods: list[tuple[str, int]] = []

    for item in cls_node.body:
        if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        mlen = (item.end_lineno or item.lineno) - item.lineno
        if mlen > 80:
            long_methods.append((item.name, mlen))

        attrs: set[str] = set()
        for sub in ast.walk(item):
            if isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name) and sub.value.id == "self":
                if sub.attr.startswith("_"):
                    attrs.add(sub.attr)
        for a in attrs:
            attr_to_methods[a].append(item.name)
        if not attrs and not item.name.startswith("__"):
            leaf_methods.append((item.name, mlen))

    if long_methods:
        print("  Long methods (>80 lines):")
        for m, l in sorted(long_methods, key=lambda x: -x[1]):
            print(f"    - {m}: {l} lines")

    # Group by top shared private attributes (natural controller seams)
    hot_attrs = sorted(attr_to_methods.items(), key=lambda kv: -len(kv[1]))[:12]
    if hot_attrs:
        print("  Top shared `self._*` state hubs (seam indicators):")
        for attr, methods in hot_attrs:
            uniq = sorted(set(methods))
            preview = ", ".join(uniq[:6]) + (" ..." if len(uniq) > 6 else "")
            print(f"    self.{attr:<22} ({len(uniq):>2} methods): {preview}")

    if leaf_methods:
        print(f"  Leaf methods (0 `self._*` deps — safest Mikado extraction targets): {len(leaf_methods)}")
        for m, l in leaf_methods[:10]:
            print(f"    - {m} ({l} lines)")


def main() -> int:
    parser = argparse.ArgumentParser(description="AST Refactoring X-Ray Analyzer")
    parser.add_argument("target", help="Relative or absolute path to target .py file")
    args = parser.parse_args()

    target_abs = os.path.abspath(os.path.join(ROOT_DIR, args.target) if not os.path.isabs(args.target) else args.target)
    if not os.path.isfile(target_abs):
        print(f"[ERROR] File not found: {target_abs}")
        return 1

    rel_path = os.path.relpath(target_abs, ROOT_DIR)
    target_mod = module_name_from_path(rel_path)
    filename = os.path.basename(target_abs)

    with open(target_abs, encoding="utf-8") as f:
        source = f.read()
    lines = len(source.splitlines())
    tree = ast.parse(source, filename=target_abs)

    classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    top_funcs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    layer = get_layer(target_abs)

    print("=" * 70)
    print(f"  REFACTOR X-RAY: {rel_path}")
    print("=" * 70)
    print(f"  Module Path   : {target_mod}")
    print(f"  Total Lines   : {lines} {'[GODFILE > 1000]' if lines > 1000 else ('[LARGE > 500]' if lines > 500 else '[OK]')}")
    print(f"  Arch Layer    : {layer}")
    print(f"  Top-level Defs: {len(classes)} class(es), {len(top_funcs)} function(s)")

    if filename in FILENAME_KEYED_RULES:
        print("  Filename-Keyed Guardrails:")
        for rule_note in FILENAME_KEYED_RULES[filename]:
            print(f"    ! {rule_note}")

    callers = scan_blast_radius(target_mod, target_abs)
    print(f"\n=== BLAST RADIUS ({len(callers)} external caller file(s)) ===")
    if not callers:
        print("  (No static internal callers found — verify dynamic imports if any)")
    for cpath, syms in callers:
        print(f"  - {cpath:<42} imports: {', '.join(syms)}")

    if top_funcs:
        print("\n=== TOP-LEVEL FUNCTIONS ===")
        for fn in top_funcs:
            flen = (fn.end_lineno or fn.lineno) - fn.lineno
            flag = " [LONG >80]" if flen > 80 else ""
            print(f"  - {fn.name:<32} ({flen:>3} lines){flag}")

    for cls in classes:
        analyze_class_seams(cls)

    print("\n=== RECOMMENDED NEXT STEP ===")
    print("  1. Lock callers above with facade re-exports when splitting.")
    print("  2. Extract 1 cohesive seam (leaf functions or 1 state-cluster controller) at a time.")
    print("  3. Run verify_gate.py + audit_skills.py after EACH atomic extraction.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
