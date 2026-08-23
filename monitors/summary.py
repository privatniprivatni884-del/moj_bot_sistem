#!/usr/bin/env python3
"""Monitor 5: read all monitor reports and produce a summary."""
import os

BASE = os.path.expanduser("~/ai-workspace/development/moj_bot_sistem/monitors")
FILES = {
    "user": "report_user.log",
    "father": "report_father.log",
    "db": "report_db.log",
    "code": "report_code.log",
}

def read_last(n: int, path: str) -> list[str]:
    if not os.path.exists(path):
        return [f"(no file: {path})"]
    with open(path) as f:
        lines = f.readlines()
    return lines[-n:]

def main():
    print("=" * 60)
    print("MONITOR SUMMARY")
    print("=" * 60)

    for name, fname in FILES.items():
        path = os.path.join(BASE, fname)
        lines = read_last(20, path)
        print(f"\n--- {name.upper()} (last {len(lines)} lines) ---")
        for line in lines:
            print(line, end="")

    print("\n" + "=" * 60)
    print("END SUMMARY")
    print("=" * 60)

if __name__ == "__main__":
    main()
