#!/usr/bin/env python3
import json
import os
import sys

changes_json = os.environ.get('CHANGES_JSON', '[]')
changes = json.loads(changes_json)

for change in changes:
    file_path = change['file']
    old_code = change['old']
    new_code = change['new']
    if not os.path.exists(file_path):
        print(f'File not found: {file_path}')
        continue
    with open(file_path, 'r') as f:
        content = f.read()
    if old_code in content:
        content = content.replace(old_code, new_code)
        with open(file_path, 'w') as f:
            f.write(content)
        print(f'Applied fix to {file_path}')
    else:
        print(f'OLD_CODE not found in {file_path}')
        print(f'Looking for: {old_code[:100]}...')
        sys.exit(1)
