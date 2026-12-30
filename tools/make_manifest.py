#!/usr/bin/env python3
"""Regenerate meta-files.json (sha256 + bytes of every deliverable file)."""
import hashlib, json, os
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(root)
files = []
for top in ['harbor_task', 'docs', 'checks', 'tools', 'README.md', 'SOURCES.md']:
    if os.path.isfile(top):
        files.append(top)
        continue
    for b, _, fs in os.walk(top):
        for f in sorted(fs):
            files.append(os.path.relpath(os.path.join(b, f), root))
# docs/runs/ 是盲测试做的现场副本（含试做者改动与判分输出），属过程证据，不进交付清单。
files = [f for f in files if not f.replace(os.sep, '/').startswith('docs/runs/')]
items = []
for rel in sorted(files):
    d = open(rel, 'rb').read()
    items.append({'path': rel, 'bytes': len(d), 'sha256': hashlib.sha256(d).hexdigest()})
doc = {'task': '18706-daas-esignature-license-shared-ledger', 'file_count': len(items), 'files': items}
json.dump(doc, open('meta-files.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
m = json.load(open('meta.json', encoding='utf-8'))
m['file_count'] = len(items)
m['total_bytes'] = sum(i['bytes'] for i in items)
json.dump(m, open('meta.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('manifest files=%d bytes=%d' % (len(items), sum(i['bytes'] for i in items)))
