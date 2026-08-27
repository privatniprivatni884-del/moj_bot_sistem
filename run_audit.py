#!/usr/bin/env python3
"""Audit script for moj_bot_sistem - runs security, quality, tests, and architecture checks."""

import asyncio
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path


def run(cmd, capture=True, cwd=None):
    """Run command without shell=True (list of args)."""
    result = subprocess.run(cmd, capture_output=capture, text=True, cwd=cwd)
    return result


def write_report(name, content, report_dir):
    """Write report to report_dir."""
    (report_dir / name).write_text(content)


def main():
    # Detect repo root dynamically (fallback to cwd if not in git repo)
    # Allow CI to override repo root via env var
    if "REPO_ROOT" in os.environ:
        repo_root = Path(os.environ["REPO_ROOT"])
    else:
        try:
            repo_root_result = run(["git", "rev-parse", "--show-toplevel"])
            repo_root = Path(repo_root_result.stdout.strip())
        except Exception:
            repo_root = Path.cwd()

    # Create timestamped report directory at execution time
    report_dir = repo_root / f"audit_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    report_dir.mkdir(parents=True, exist_ok=True)

    # Change to repo root
    os.chdir(repo_root)

    # 1. BASIC INFO
    info = f"Date: {datetime.now()}\n"
    info += f"Git commit: {run(['git', 'rev-parse', 'HEAD']).stdout.strip()}\n"
    info += f"Git branch: {run(['git', 'branch', '--show-current']).stdout.strip()}\n"
    info += f"Python: {sys.version}\n"
    write_report("00_basic_info.txt", info, report_dir)

    # 2. SECURITY AUDIT
    sec_out = []
    r = run(["pip-audit", "--format=json"])
    if r.stderr:
        sec_out.append("pip-audit stderr: " + r.stderr[:500])
    sec_out.append("=== pip-audit ===\n" + r.stdout)
    if r.returncode == 0:
        try:
            vulns = json.loads(r.stdout)
            sec_out.append(f"Vulnerabilities found: {len(vulns)}")
        except Exception:
            sec_out.append("No valid JSON from pip-audit")

    r = run(["bandit", "-r", "src", "-f", "json"])
    if r.stderr:
        sec_out.append("bandit stderr: " + r.stderr[:500])
    sec_out.append("\n=== bandit ===\n" + r.stdout)
    if r.returncode == 0:
        try:
            data = json.loads(r.stdout)
            sec_out.append(f"Issues found: {len(data.get('results', []))}")
        except Exception:
            pass

    write_report("10_security.txt", "\n".join(sec_out), report_dir)

    # 3. CODE QUALITY
    cq = []
    r = run(["ruff", "check", "src", "tests", "--output-format=json"])
    if r.returncode == 0:
        cq.append("ruff: clean")
    else:
        try:
            issues = json.loads(r.stdout)
            cq.append(f"ruff issues: {len(issues)}")
        except Exception:
            cq.append("ruff issues found (non-json output)")

    r = run(["mypy", "src", "--strict"])
    cq.append("\n=== mypy ===\n" + (r.stdout[-2000:] if r.stdout else "mypy failed"))

    r = run(["radon", "cc", "src", "-a", "-nc"])
    cq.append("\n=== radon complexity ===\n" + r.stdout[:3000])

    write_report("20_code_quality.txt", "\n".join(cq), report_dir)

    # 4. TESTS & COVERAGE
    r = run(["pytest", "tests/", "-q", "--no-cov", "--tb=no", "-x"])
    tests_out = "=== TESTS ===\n" + r.stdout + r.stderr

    r = run(["pytest", "tests/", "--cov=src", "--cov-report=term-missing", "--cov-fail-under=90", "-q"])
    tests_out += "\n=== Coverage ===\n" + r.stdout + r.stderr

    write_report("30_tests.txt", tests_out, report_dir)

    # N+1 queries
    n1 = []
    for fpath in ["src/handlers/booking/queries.py", "src/handlers/bulk_import/__init__.py", "src/services/monthly_report.py"]:
        if os.path.exists(fpath):
            with open(fpath) as f:
                content = f.read()
            if "for " in content and "await session.execute" in content:
                n1.append(f"--- {fpath} ---\nPotential N+1: loops with execute")

    for fpath in ["src/handlers/booking/queries.py", "src/handlers/bulk_import/__init__.py"]:
        if os.path.exists(fpath):
            with open(fpath) as f:
                content = f.read()
            if "for " in content and "await session.execute" in content:
                lines = [line for line in content.split("\n") if "for " in line and "execute" in line]
                n1.append(f"{fpath} potential N+1:\n" + "\n".join(lines[:10]))

    write_report("40_nplus1.txt", "\n".join(n1) if n1 else "No obvious N+1 patterns", report_dir)

    # DEPENDENCIES
    deps = "=== DEPENDENCY TREE ===\n"
    r = run(["pipdeptree"])
    deps += r.stdout[:10000]  # limit size

    r = run(["pip", "list", "--outdated", "--format=freeze"])
    deps += "\n=== OUTDATED ===\n" + r.stdout

    # Check circular imports
    def check_circular_imports():
        import ast
        import os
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
                    except Exception:
                        pass
        for k, v in imports.items():
            if len(v) > 5:
                print(f'{k}: {len(v)} imports')

    check_circular_imports()
    deps += "\n=== CIRCULAR IMPORTS CHECK ===\n"

    write_report("50_deps.txt", deps, report_dir)

    # ARCHITECTURE
    arc = []
    arc.append(f"Python files in src: {len(list(Path('src').rglob('*.py')))}")
    tests_count = len(list(Path('tests').rglob('*.py')))
    arc.append(f"Python files in tests: {tests_count}")

    # Count LOC using pure Python (cross-platform)
    def count_loc():
        total = 0
        for py_file in Path('src').rglob('*.py'):
            try:
                total += len(py_file.read_text().splitlines())
            except Exception:
                pass
        return total

    arc.append(f"Total LOC: {count_loc()}")

    # Count top imports using pure Python
    def get_top_imports():
        imports = {}
        for py_file in Path('src').rglob('*.py'):
            try:
                content = py_file.read_text()
                for line in content.splitlines():
                    if line.strip().startswith('from src.') and 'import' in line:
                        match = re.match(r'from (src\.[^ ]*) import', line)
                        if match:
                            mod = match.group(1)
                            imports[mod] = imports.get(mod, 0) + 1
            except Exception:
                pass
        return [f'{v} {k}' for k, v in sorted(imports.items(), key=lambda x: -x[1])[:20]]

    arc.append("Top imports:\n" + "\n".join(get_top_imports()))

    write_report("60_architecture.txt", "\n".join(arc), report_dir)

    # MIGRATION VERIFICATION
    mig = []
    try:
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from src.models.base import Base
        from src.models.persistence import PersistenceEntry

        async def verify():
            engine = create_async_engine("sqlite+aiosqlite:///:memory:")
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            sm = async_sessionmaker(bind=engine, expire_on_commit=False)
            async with sm() as session:
                session.add(PersistenceEntry(key="test:1", data=b'{"test": 1}'))
                await session.commit()
            sm = async_sessionmaker(bind=engine, expire_on_commit=False)
            async with sm() as s:
                from sqlalchemy import select
                r = await s.execute(select(PersistenceEntry))
                rows = r.all()
                print("Rows:", len(rows))
                for row in rows:
                    from src.services.serialization import json_loads
                    print(f"  {row.key}: {json_loads(row.data)}")

        asyncio.run(verify())
        mig.append("Migration check: OK")
    except Exception as e:
        mig.append(f"Migration check failed: {e}")

    write_report("80_migration.txt", "\n".join(mig), report_dir)

    # SUMMARY
    summary = []
    summary.append("=== AUDIT SUMMARY ===")
    summary.append(f"Date: {datetime.now()}")
    summary.append(f"Report dir: {report_dir.name}")

    for fname in ["00_basic_info.txt", "10_security.txt", "20_code_quality.txt", "30_tests.txt", "40_nplus1.txt", "50_deps.txt", "60_architecture.txt", "80_migration.txt"]:
        path = report_dir / fname
        if path.exists():
            with open(path) as f:
                content = f.read()
                if len(content) > 3000:
                    content = content[:3000] + "\n... (truncated)"
                summary.append(f"\n=== {fname} ===\n{content}")

    write_report("99_summary.txt", "\n".join(summary), report_dir)

    print("\n=== AUDIT COMPLETE ===")
    print(f"Report saved to: {report_dir}")
    print(f"Files: {list(report_dir.iterdir())}")


if __name__ == "__main__":
    main()
