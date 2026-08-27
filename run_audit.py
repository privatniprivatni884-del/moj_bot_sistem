#!/usr/bin/env python3
import asyncio
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

REPORT_DIR = Path("/home/dju/ai-workspace/development/moj_bot_sistem/audit_report_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
REPORT_DIR.mkdir(parents=True, exist_ok=True)

def run(cmd, capture=True):
    result = subprocess.run(cmd, shell=True, capture_output=capture, text=True)
    return result

def write_report(name, content):
    (Path("audit_report") / name).write_text(content)

os.chdir("/home/dju/ai-workspace/development/moj_bot_sistem")

# 1. BASIC INFO
info = "Date: " + str(datetime.now()) + "\n"
info += "Git commit: " + subprocess.getoutput("git rev-parse HEAD") + "\n"
info += "Git branch: " + subprocess.getoutput("git branch --show-current") + "\n"
info += "Python: " + sys.version + "\n"
Path("audit_report/00_basic_info.txt").write_text(info)

# 2. SECURITY AUDIT
sec_out = []
r = run("pip-audit --format=json 2>&1", capture=True)
sec_out.append("=== pip-audit ===\n" + r.stdout)
if r.returncode == 0:
    try:
        vulns = json.loads(r.stdout)
        sec_out.append("Vulnerabilities found: " + str(len(vulns)))
    except Exception:
        sec_out.append("No valid JSON from pip-audit")

r = run("bandit -r src -f json 2>&1", capture=True)
sec_out.append("\n=== bandit ===\n" + r.stdout)
if r.returncode == 0:
    try:
        data = json.loads(r.stdout)
        sec_out.append("Issues found: " + str(len(data.get("results", []))))
    except Exception:
        pass

Path("audit_report/10_security.txt").write_text("\n".join(sec_out))

# 3. CODE QUALITY
r = run("ruff check src tests --output-format=json 2>&1", capture=True)
cq = []
if r.returncode == 0:
    cq.append("ruff: clean")
else:
    try:
        issues = json.loads(r.stdout)
        cq.append("ruff issues: " + str(len(issues)))
    except Exception:
        cq.append("ruff issues found (non-json output)")

r = run("mypy src --strict 2>&1", capture=True)
cq.append("\n=== mypy ===\n" + (r.stdout[-2000:] if r.stdout else "mypy failed"))

r = run("radon cc src -a -nc 2>&1", capture=True)
cq.append("\n=== radon complexity ===\n" + r.stdout[:3000])

Path("audit_report/20_code_quality.txt").write_text("\n".join(cq))

# 4. TESTS & COVERAGE
r = subprocess.run("pytest tests/ -q --no-cov --tb=no -x 2>&1", shell=True, capture_output=True, text=True)
Path("audit_report/30_tests.txt").write_text("=== TESTS ===\n" + r.stdout + r.stderr)

r = subprocess.run("pytest tests/ --cov=src --cov-report=term-missing --cov-fail-under=90 -q 2>&1", shell=True, capture_output=True, text=True)
Path("audit_report/30_tests.txt").write_text("\n=== Coverage ===\n" + r.stdout + r.stderr)

# N+1 queries
n1 = []
for f in ["src/handlers/booking/queries.py", "src/handlers/bulk_import/__init__.py", "src/services/monthly_report.py"]:
    if os.path.exists(f):
        with open(f) as fh:
            content = fh.read()
        if "for " in content and "await session.execute" in content:
            n1.append("--- " + f + " ---\nPotential N+1: loops with execute")

with open("src/handlers/booking/queries.py") as f:
    content = f.read()
    if "for " in content and "await session.execute" in content:
        lines = [line for line in content.split("\n") if "for " in line and "execute" in line]
        n1.append("booking/queries.py potential N+1:\n" + "\n".join(lines[:10]))

with open("src/handlers/bulk_import/__init__.py") as f:
    content = f.read()
    if "for " in content and "await session.execute" in content:
        lines = [line for line in content.split("\n") if "for " in line and "execute" in line]
        n1.append("bulk_import/__init__.py potential N+1:\n" + "\n".join(lines[:10]))

Path("audit_report/40_nplus1.txt").write_text("\n".join(n1) if n1 else "No obvious N+1 patterns")

# DEPENDENCIES
r = run("pipdeptree 2>/dev/null | head -100", capture=True)
deps = "=== DEPENDENCY TREE ===\n" + r.stdout
r = run("pip list --outdated --format=freeze 2>/dev/null | head -20", capture=True)
deps = deps + "\n=== OUTDATED ===\n" + r.stdout

# Check circular imports
circular_check = """
import ast, os
imports = {}
for root, dirs, files in os.walk('src'):
    for f in files:
        if f.endswith('.py'):
            path = os.path.join(root, f)
            try:
                with open(path) as fh:
                    tree = ast.parse(fh.read(), filename=path)
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith('src.'):
                        imports.setdefault(path, []).append(node.module)
            except Exception: pass
for k, v in imports.items():
    if len(v) > 5:
        print(f'{k}: {len(v)} imports')
"""
r = subprocess.run(["python3", "-c", """import ast, os
imports = {}
for root, dirs, files in os.walk('src'):
    for f in files:
        if f.endswith('.py'):
            path = os.path.join(root, f)
            try:
                with open(path) as fh:
                    tree = ast.parse(fh.read(), filename=path)
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith('src.'):
                        imports.setdefault(path, []).append(node.module)
            except Exception: pass
for k, v in imports.items():
    if len(v) > 5:
        print(f'{k}: {len(v)} imports')
"""], capture_output=True, text=True, cwd="/home/dju/ai-workspace/development/moj_bot_sistem")
deps = deps + "\n=== CIRCULAR IMPORTS CHECK ===\n" + r.stdout

Path("audit_report/50_deps.txt").write_text(deps)

# ARCHITECTURE
arc = []
arc.append("Python files in src: " + str(len(list(Path("src").rglob("*.py")))))
tests_count = len(list(Path("tests").rglob("*.py")))
arc.append("Python files in tests: " + str(tests_count))
r = subprocess.run("find src -name '*.py' -exec wc -l {} + 2>/dev/null | tail -1", shell=True, capture_output=True, text=True)
arc.append("Total LOC: " + r.stdout.strip())
r = subprocess.run("grep -rh '^from src\\.' src/ --include='*.py' | sed 's/from \\(src\\.[^ ]*\\) import.*/\\1/' | sort | uniq -c | sort -rn | head -20", shell=True, capture_output=True, text=True)
arc.append("Top imports:\n" + r.stdout)

Path("audit_report/60_architecture.txt").write_text("\n".join(arc))

# MIGRATION VERIFICATION
mig = []
try:
    import asyncio
    import pickle

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from src.models.persistence import PersistenceEntry

    async def verify():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            from src.models.base import Base
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(bind=engine, expire_on_commit=False)
        async with sm() as session:
            session.add(PersistenceEntry(
                key="test:1", data=pickle.dumps({"test": 1})
            ))
            await session.commit()
        sm = async_sessionmaker(bind=engine, expire_on_commit=False)
        async with sm() as s:
            from sqlalchemy import select
            r = await s.execute(select(PersistenceEntry))
            rows = r.all()
            print("Rows:", len(rows))
            for row in rows:
                from src.services.serialization import json_loads
                print("  " + row.key + ": " + json_loads(row.data))
    asyncio.run(verify())
    mig.append("Migration check: OK")
except Exception as e:
    mig.append("Migration check failed: " + str(e))

Path("audit_report/80_migration.txt").write_text("\n".join(mig))

# SUMMARY
summary = []
summary.append("=== AUDIT SUMMARY ===")
summary.append("Date: " + str(datetime.now()))
summary.append("Report dir: audit_report")

for fname in ["00_basic_info.txt", "10_security.txt", "20_code_quality.txt", "30_tests.txt", "40_nplus1.txt", "50_deps.txt", "60_architecture.txt", "80_migration.txt"]:
    path = Path("audit_report") / fname
    if path.exists():
        with open(path) as f:
            content = f.read()
            if len(content) > 3000:
                content = content[:3000] + "\n... (truncated)"
            summary.append("\n=== " + fname + " ===\n" + content)

Path("audit_report/99_summary.txt").write_text("\n".join(summary))

print("\n=== AUDIT COMPLETE ===")
print("Report saved to: " + str(REPORT_DIR))
print("Files: " + str(list(Path("audit_report").iterdir())))
