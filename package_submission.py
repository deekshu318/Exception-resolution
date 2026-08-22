"""Builds a clean submission ZIP of this project.

Guaranteed exclusions (never enter the archive):
    backend/.env        <- real Gemini API key stays local-only
    backend/workbench.db / any *.db
    node_modules/
    __pycache__/ and *.pyc
    .pytest_cache/
    dist/
    venv/ .venv/ .git/ .DS_Store

Usage:  py -3 package_submission.py
"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "exception-resolution-workbench-submission.zip"

EXCLUDED_DIRS = {"node_modules", "__pycache__", ".pytest_cache", "dist",
                 "venv", ".venv", ".git", ".idea", ".vscode"}
EXCLUDED_FILES = {".env", ".DS_Store"}          # by exact name, anywhere in tree
EXCLUDED_SUFFIXES = {".pyc", ".db", ".zip"}

included = []
for path in sorted(ROOT.rglob("*")):
    if not path.is_file():
        continue
    rel = path.relative_to(ROOT)
    if any(p in EXCLUDED_DIRS for p in rel.parts):
        continue
    if path.name in EXCLUDED_FILES or path.suffix.lower() in EXCLUDED_SUFFIXES:
        continue
    if path == OUT:
        continue
    included.append((path, rel.as_posix()))

with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as zf:
    for path, arcname in included:
        zf.write(path, arcname)

# ---- self-verification: nothing forbidden may have slipped in ----
FORBIDDEN_PARTS = {"node_modules", "__pycache__", ".pytest_cache", "dist", "venv", ".venv", ".git"}
problems = []
essentials = []
with zipfile.ZipFile(OUT) as zf:
    names = zf.namelist()
    for n in names:
        parts = Path(n).parts
        if "backend/.env" == n or ".env" in parts:
            problems.append(f"SECRET FILE LEAKED: {n}")
        if any(p in FORBIDDEN_PARTS for p in parts):
            problems.append(f"forbidden dir leaked: {n}")
        if n.endswith((".pyc", ".db")):
            problems.append(f"forbidden file type leaked: {n}")
    have = set(names)
    for must in ("README.md", "backend/main.py", "backend/.env.example",
                 "backend/requirements.txt", "frontend/package.json",
                 "frontend/src/App.jsx"):
        if must not in have:
            problems.append(f"missing expected file: {must}")
        essentials.append((must, must in have))

print(f"archive: {OUT.name}")
print(f"files included: {len(included)}")
print(f"archive size: {OUT.stat().st_size / 1024:.0f} KB")
print("\nessentials present:")
for name, ok in essentials:
    print(f"  {'OK ' if ok else 'MISSING '} {name}")
print("\nself-check:", "FAIL" if problems else "CLEAN - no .env, no db, no caches, no build output")
for p in problems:
    print("  !", p)
raise SystemExit(1 if problems else 0)
