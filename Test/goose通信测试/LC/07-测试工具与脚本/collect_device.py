#!/usr/bin/env python3
"""Read-only LC evidence collector. Does not read private keys or change services."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', required=True)
    p.add_argument('--since', required=True, help='Explicit journal start, include UTC/time zone')
    p.add_argument('--service', default='goose_middle.service')
    p.add_argument('--binary', default='/home/zlg/goose_middle')
    p.add_argument('--pki', default='/etc/ems/goose/current')
    p.add_argument('--log-dir', default='/mnt/nvme/goose_log')
    a = p.parse_args()
    out = Path(a.output)
    out.mkdir(parents=True, exist_ok=False)
    status = {'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'since': a.since, 'commands': [], 'files': []}
    def run(name, argv):
        try:
            r = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               timeout=45, check=False)
            data, code = r.stdout, r.returncode
        except (OSError, subprocess.TimeoutExpired) as e:
            data, code = str(e).encode(), -1
        (out / name).write_bytes(data)
        status['commands'].append({'output': name, 'argv': argv, 'returncode': code})
    run('utc.txt', ['date', '-u', '--iso-8601=ns'])
    run('clock.txt', ['timedatectl', 'status'])
    run('boot-id.txt', ['cat', '/proc/sys/kernel/random/boot_id'])
    run('kernel.txt', ['uname', '-a'])
    run('interfaces.txt', ['ip', '-details', 'address', 'show'])
    run('listeners.txt', ['ss', '-lntup'])
    run('service.txt', ['systemctl', 'show', a.service, '--property=Id,ActiveState,SubState,MainPID,ExecMainStartTimestamp,FragmentPath,User'])
    run('journal-full.log', ['journalctl', '-u', a.service, '--since', a.since,
                            '--utc', '--no-pager', '-o', 'short-iso-precise'])
    run('openssl-version.txt', ['openssl', 'version', '-a'])
    run('tcpdump-version.txt', ['tcpdump', '--version'])
    run('binary-sha256.txt', ['sha256sum', a.binary])
    run('pki-generation.txt', ['readlink', '-f', a.pki])
    # Metadata only for the private key. Never copy it or print its contents.
    for name in ['enc.key', 'enc.crt', 'ca-roots.crt', 'crls.pem']:
        run(name + '.permissions.txt', ['stat', '-Lc', '%n mode=%a uid=%u gid=%g size=%s', str(Path(a.pki)/name)])
    for name in ['enc.crt', 'ca-roots.crt', 'crls.pem']:
        src = Path(a.pki)/name
        try:
            data = src.read_bytes()
            if b'PRIVATE KEY' in data:
                raise ValueError('Public material unexpectedly contains private key; not copied')
            (out/name).write_bytes(data)
            status['files'].append({'source': str(src), 'output': name, 'sha256': hashlib.sha256(data).hexdigest()})
        except (OSError, ValueError) as e:
            status['files'].append({'source': str(src), 'error': str(e)})
    run('identity-info.txt', ['openssl', 'x509', '-in', str(out/'enc.crt'), '-noout', '-subject', '-issuer', '-serial', '-dates', '-fingerprint', '-sha256'])
    run('crl-first-info.txt', ['openssl', 'crl', '-in', str(out/'crls.pem'), '-noout', '-text'])
    # CRL command describes the first PEM CRL only; archived bundle is authoritative.
    logs = Path(a.log_dir)
    if not logs.is_dir():
        status['files'].append({'source': str(logs), 'error': 'Log directory missing or inaccessible'})
    else:
        for src in sorted(logs.glob('*.log')):
            if src.is_symlink():
                status['files'].append({'source': str(src), 'error': 'Symlink skipped'})
                continue
            dest = out/'business-logs'/src.name
            try:
                dest.parent.mkdir(exist_ok=True)
                shutil.copyfile(src, dest)
                status['files'].append({'source': str(src), 'output': str(dest.relative_to(out)), 'sha256': hashlib.sha256(dest.read_bytes()).hexdigest()})
            except OSError as e:
                status['files'].append({'source': str(src), 'error': str(e)})
    status['finished_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    status['limitations'] = 'Live logs are snapshots, not atomic. Export again after case end. Review logs for secrets before submission. Firmware version and management audit require separate collection. First CRL text only; inspect every CRL in bundle.'
    status['complete'] = all(c['returncode'] == 0 for c in status['commands']) and not any('error' in f for f in status['files'])
    (out/'collection-status.json').write_text(json.dumps(status, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(str(out), 'complete=' + str(status['complete']))
    return 0 if status['complete'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
