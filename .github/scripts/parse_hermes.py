#!/usr/bin/env python3
import re, json, os, sys

with open('hermes_output.txt', 'r') as f:
    content = f.read()

if 'NO_CHANGES_NEEDED' in content:
    print('has_changes=false')
    print('changes_json=[]')
else:
    print('has_changes=true')
    pattern = r'([^|]+)\|([^|]*)\|([^|]*)'
    matches = re.findall(pattern, content)
    changes = []
    for match in matches:
        file_path = match[0].strip()
        old_code = match[1].strip()
        new_code = match[2].strip()
        if file_path and old_code != new_code:
            changes.append({'file': file_path, 'old': old_code, 'new': new_code})
    print(f'changes_json={json.dumps(changes)}')