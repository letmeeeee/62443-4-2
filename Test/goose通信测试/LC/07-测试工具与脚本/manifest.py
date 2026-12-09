#!/usr/bin/env python3
"""Create or verify a SHA256 manifest of all regular evidence files; reject symlinks."""
import argparse
import hashlib
from pathlib import Path


def digest(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('root', type=Path)
    p.add_argument('--verify', action='store_true')
    a = p.parse_args()
    root = a.root.resolve(strict=True)
    manifest = root/'SHA256SUMS.txt'
    found = {}
    for f in sorted(root.rglob('*')):
        if f.is_symlink():
            raise SystemExit('Refusing symlink: '+str(f))
        if not f.is_file() or f == manifest:
            continue
        name = f.relative_to(root).as_posix()
        if '\n' in name or '\r' in name:
            raise SystemExit('Unsupported newline in file name')
        found[name] = digest(f)
    if a.verify:
        expected = {}
        for line in manifest.read_text(encoding='utf-8').splitlines():
            sha, name = line.split('  ', 1)
            if name in expected:
                raise SystemExit('Duplicate manifest entry: '+name)
            expected[name] = sha
        errors = [name for name in sorted(set(expected) | set(found)) if expected.get(name) != found.get(name)]
        if errors:
            raise SystemExit('MISSING/ADDED/CHANGED:\n'+'\n'.join(errors))
        print('Verified', len(found), 'files')
    else:
        manifest.write_text(''.join(sha+'  '+name+'\n' for name, sha in found.items()), encoding='utf-8')
        print('Manifest created:', len(found), 'files')


if __name__ == '__main__':
    main()
