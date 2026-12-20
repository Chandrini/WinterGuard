"""Offline starter checks only. No network, deployment or real sensor input."""
from datetime import datetime
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
METRICS = {'wall_c', 'pressure_gauge_pa', 'dry_flow_actual_m3h',
           'methane_dry_fraction', 'pool_depth_m'}
KEYS = METRICS | {'version', 'synthetic', 'run_id', 'variant', 'asset_id',
                  'step', 'observed_at', 'missing'}

def validate(d):
    if not isinstance(d, dict) or set(d) != KEYS:
        raise ValueError('unexpected fields')
    if type(d['version']) is not int or d['version'] != 1 or d['synthetic'] is not True:
        raise ValueError('demo fixture v1 only')
    if type(d['step']) is not int or d['step'] < 0:
        raise ValueError('bad step')
    for k in ('asset_id','run_id'):
        if not isinstance(d[k],str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',d[k]):
            raise ValueError('bad identifier')
    if d['variant'] not in ('baseline','candidate'):
        raise ValueError('bad variant')
    if not isinstance(d['observed_at'],str) or not d['observed_at'].endswith('Z'):
        raise ValueError('UTC required')
    datetime.strptime(d['observed_at'],'%Y-%m-%dT%H:%M:%SZ')
    missing = d['missing']
    if not isinstance(missing,list) or any(not isinstance(x,str) for x in missing):
        raise ValueError('bad missing list')
    if sorted(missing) != sorted(k for k in METRICS if d[k] is None):
        raise ValueError('missing list mismatch')
    for k in METRICS:
        v = d[k]
        if v is None:
            continue
        if type(v) not in (float,int) or not math.isfinite(v):
            raise ValueError('invalid number')
        if k == 'methane_dry_fraction' and not 0 <= v <= 1:
            raise ValueError('fraction required')
        if k == 'pool_depth_m' and v < 0:
            raise ValueError('negative pool')
        if k == 'wall_c' and v < -273.15:
            raise ValueError('below absolute zero')

def tracked_risks():
    git = subprocess.run(['git','ls-files','-z','--','.'],cwd=ROOT,capture_output=True)
    if git.returncode:
        print('No Git index. Tracked-file screening skipped. Repeat inside the repo.')
        return []
    deny = re.compile(r'(^|/)(\.aws|\.ssh|certs|secrets|private-data)(/|$)|(^|/)\.env($|\.)|\.(pem|pfx|p12|key|tfstate|tfvars|har|jks|crt|cer)$|(^|/)samconfig\.toml$',re.I)
    marker = re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}|gh[pousr]_[a-zA-Z0-9]{36,}')
    risks = []
    for raw in git.stdout.split(b'\0'):
        if not raw:
            continue
        name = raw.decode('utf-8','surrogateescape')
        p = ROOT / name
        if p.is_symlink() or (deny.search(name) and p.name != '.env.example'):
            risks.append(name)
        elif p.is_file() and marker.search(p.read_bytes()):
            risks.append(name)
    return risks

if __name__ == '__main__':
    risks = tracked_risks()
    for name in risks:
        print('Review tracked path:',repr(name))
    sys.path.insert(0,str(ROOT/'tools'))
    suite = unittest.defaultTestLoader.discover(str(ROOT/'tests'))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if not risks and result.wasSuccessful() and result.testsRun > 0 else 1)
