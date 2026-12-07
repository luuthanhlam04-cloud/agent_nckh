#!/usr/bin/env python3
"""
Deterministic Skill Suite Auditor & Live Codebase Drift Detector for Digital Scholar.

Validates:
  1. Static Skill Hygiene:
     - Root AGENTS.md exists and stays well below Antigravity's 24 KB cap
     - Kebab-case skill folders, exact-case SKILL.md, no README.md inside skills
     - Valid YAML frontmatter (`name`, `description` <= 1024 chars)
     - Progressive disclosure line budget (<= 350 lines)
     - Relative Markdown links resolve cleanly
     - All skills listed in root AGENTS.md routing table
  2. Live Codebase Drift Detection:
     - Every pyqtSignal in src/ui/workers.py & spotlight.py documented in signal-catalog.md
     - Every ABC interface in src/core/interfaces.py documented in architecture-map.md
     - Every active AST rule_id in rules/tier_*.py documented in architecture-map.md
  3. Routing Evals Integrity:
     - evals/routing_cases.json references only existing skills
"""
import ast
import json
import os
import re
import sys

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
SKILLS_DIR = os.path.join(ROOT_DIR, ".agents", "skills")
AGENTS_MD = os.path.join(ROOT_DIR, "AGENTS.md")

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

KEBAB_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
LINK_RE = re.compile(r"\[[^\]]+\]\((\./[^)]+)\)")


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    fm_raw, body = parts[1], parts[2]
    data: dict[str, str] = {}
    current_key = None
    buf: list[str] = []
    for line in fm_raw.splitlines():
        m = re.match(r"^([a-zA-Z0-9_-]+):\s*(.*)$", line)
        if m and not line.startswith(" "):
            if current_key:
                data[current_key] = " ".join(buf).strip()
            current_key = m.group(1)
            val = m.group(2).strip()
            buf = [] if val in (">-", "|", ">", "|-") else [val.strip("'\"")]
        elif current_key:
            buf.append(line.strip())
    if current_key:
        data[current_key] = " ".join(buf).strip()
    return data, body


def extract_pyqt_signals(py_path: str) -> set[str]:
    signals: set[str] = set()
    if not os.path.isfile(py_path):
        return signals
    with open(py_path, encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=py_path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            fn = node.value.func
            is_sig = (
                (isinstance(fn, ast.Name) and fn.id == "pyqtSignal")
                or (isinstance(fn, ast.Attribute) and fn.attr == "pyqtSignal")
            )
            if is_sig:
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        signals.add(tgt.id)
    return signals


def extract_abc_interfaces(py_path: str) -> set[str]:
    ifaces: set[str] = set()
    if not os.path.isfile(py_path):
        return ifaces
    with open(py_path, encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=py_path)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            bases = {
                b.id if isinstance(b, ast.Name) else (b.attr if isinstance(b, ast.Attribute) else "")
                for b in node.bases
            }
            if "ABC" in bases:
                ifaces.add(node.name)
    return ifaces


def extract_ast_rule_ids(rules_dir: str) -> set[str]:
    ids: set[str] = set()
    if not os.path.isdir(rules_dir):
        return ids
    for fname in os.listdir(rules_dir):
        if not fname.startswith("tier_") or not fname.endswith(".py"):
            continue
        fpath = os.path.join(rules_dir, fname)
        with open(fpath, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=fpath)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and tgt.id == "rule_id":
                        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                            ids.add(node.value.value)
    return ids


def check_drift(errors: list[str], warnings: list[str]) -> None:
    print("\n=== LIVE CODEBASE DRIFT CHECK ===")
    # 1. Signals drift
    sig_ref = os.path.join(SKILLS_DIR, "scholar-pyqt-threading", "references", "signal-catalog.md")
    if os.path.isfile(sig_ref):
        with open(sig_ref, encoding="utf-8") as f:
            sig_doc = f.read()
        live_sigs = (
            extract_pyqt_signals(os.path.join(ROOT_DIR, "src", "ui", "workers.py"))
            | extract_pyqt_signals(os.path.join(ROOT_DIR, "src", "ui", "spotlight.py"))
        )
        missing_sigs = sorted(s for s in live_sigs if s not in sig_doc)
        if missing_sigs:
            warnings.append(f"[DRIFT] Undocumented pyqtSignal(s) in signal-catalog.md: {', '.join(missing_sigs)}")
        else:
            print(f"  [OK] Signals synced ({len(live_sigs)}/{len(live_sigs)} documented)")

    # 2. Interfaces & AST rule_id drift
    arch_ref = os.path.join(SKILLS_DIR, "scholar-architect", "references", "architecture-map.md")
    if os.path.isfile(arch_ref):
        with open(arch_ref, encoding="utf-8") as f:
            arch_doc = f.read()
        live_ifaces = extract_abc_interfaces(os.path.join(ROOT_DIR, "src", "core", "interfaces.py"))
        missing_ifaces = sorted(i for i in live_ifaces if i not in arch_doc)
        if missing_ifaces:
            warnings.append(f"[DRIFT] Undocumented ABC interface(s) in architecture-map.md: {', '.join(missing_ifaces)}")
        else:
            print(f"  [OK] Interfaces synced ({len(live_ifaces)}/{len(live_ifaces)} documented)")

        live_rules = extract_ast_rule_ids(os.path.join(ROOT_DIR, "rules"))
        missing_rules = sorted(r for r in live_rules if r not in arch_doc)
        if missing_rules:
            warnings.append(f"[DRIFT] Undocumented AST rule_id(s) in architecture-map.md: {', '.join(missing_rules)}")
        else:
            print(f"  [OK] AST rules synced ({len(live_rules)}/{len(live_rules)} documented)")


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []

    agents_content = ""
    if not os.path.isfile(AGENTS_MD):
        errors.append("Missing root AGENTS.md")
    else:
        size_bytes = os.path.getsize(AGENTS_MD)
        with open(AGENTS_MD, encoding="utf-8") as f:
            agents_content = f.read()
        print(f"[OK] AGENTS.md size: {size_bytes:,} bytes (limit: 24,000 bytes)")
        if size_bytes > 24000:
            errors.append(f"AGENTS.md exceeds 24 KB Antigravity cap ({size_bytes} bytes)")
        elif size_bytes > 8000:
            warnings.append(f"AGENTS.md is getting large ({size_bytes} bytes); offload details to skills")

    skill_dirs: list[str] = []
    if not os.path.isdir(SKILLS_DIR):
        errors.append("Missing .agents/skills/ directory")
    else:
        skill_dirs = sorted(
            d for d in os.listdir(SKILLS_DIR)
            if os.path.isdir(os.path.join(SKILLS_DIR, d))
        )
        print(f"Found {len(skill_dirs)} project skill(s): {', '.join(skill_dirs)}")

        for sdir in skill_dirs:
            spath = os.path.join(SKILLS_DIR, sdir)
            if not KEBAB_RE.match(sdir) or len(sdir) > 64:
                errors.append(f"[{sdir}] Folder name must be kebab-case <= 64 chars")

            actual_files = set(os.listdir(spath))
            if "SKILL.md" not in actual_files:
                errors.append(f"[{sdir}] Missing exact-case SKILL.md")
                continue
            if "README.md" in actual_files:
                warnings.append(f"[{sdir}] Remove README.md inside skill folder")

            skill_md_path = os.path.join(spath, "SKILL.md")
            with open(skill_md_path, encoding="utf-8") as f:
                raw = f.read()

            line_count = len(raw.splitlines())
            fm, _ = parse_frontmatter(raw)
            name = fm.get("name", "")
            desc = fm.get("description", "")

            if name != sdir:
                errors.append(f"[{sdir}] Frontmatter name '{name}' does not match folder '{sdir}'")
            if not desc:
                errors.append(f"[{sdir}] Missing frontmatter description")
            elif len(desc) > 1024:
                errors.append(f"[{sdir}] Description exceeds 1024 chars ({len(desc)})")

            if line_count > 350:
                errors.append(f"[{sdir}] SKILL.md too long ({line_count} lines > 350)")
            elif line_count > 200:
                warnings.append(f"[{sdir}] SKILL.md is {line_count} lines (recommended <= 200)")

            for rel_link in LINK_RE.findall(raw):
                target = os.path.normpath(os.path.join(spath, rel_link))
                if not os.path.exists(target):
                    errors.append(f"[{sdir}] Broken relative link: {rel_link}")

            if agents_content and sdir not in agents_content:
                warnings.append(f"[{sdir}] Not referenced in root AGENTS.md routing table")

            print(f"  [SKILL] {sdir:<24} | {line_count:>3} lines | desc={len(desc):>3} chars")

    # Drift check against real codebase
    check_drift(errors, warnings)

    # Routing evals integrity check
    eval_path = os.path.join(SKILLS_DIR, "scholar-skill-maintainer", "evals", "routing_cases.json")
    if os.path.isfile(eval_path):
        try:
            with open(eval_path, encoding="utf-8") as f:
                cases = json.load(f)
            known = set(skill_dirs)
            for idx, case in enumerate(cases, 1):
                for sk in case.get("expected_skills", []):
                    if sk not in known:
                        errors.append(f"[EVAL #{idx}] Unknown expected skill '{sk}'")
            print(f"  [OK] Routing evals valid ({len(cases)} scenarios)")
        except Exception as exc:
            errors.append(f"[EVAL] Failed parsing routing_cases.json: {exc}")

    print("\n=== SKILL AUDIT SUMMARY ===")
    for w in warnings:
        print(f"  [WARN]  {w}")
    for e in errors:
        print(f"  [ERROR] {e}")
    print(f"  Errors: {len(errors)} | Warnings: {len(warnings)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
