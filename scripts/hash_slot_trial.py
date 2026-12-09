#!/usr/bin/env python3
"""Owner trial dc06a68 (issue #16, unit 5), part (1): the single-slot writers
of the real hash table with `mask` a free word, in actual-Rust Kani.

Runs each harness of `src/collections/hash_map/proofs.rs::slot_trial` alone
(one job at a time), recording the elapsed time, the peak RSS of the child
processes (`getrusage(RUSAGE_CHILDREN).ru_maxrss`, the largest single child,
normally CBMC), the result and the covers. With `--controls`, each control
applies one deliberate product defect to a scratch copy and reruns the
harness that must refuse it. Raw logs go to `target/verification/hash-trial/`.
No product file changes; the trial grants no basis and moves no row.
"""
import argparse
import json
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'target/verification/hash-trial'
MODULE = 'collections::hash_map::proofs::slot_trial::'
CAP_GIB = 11
HARNESSES = [
    'trial_set_control_writes_the_byte_and_its_mirror_only',
    'trial_insert_at_counts_follow_the_slot_class',
    'trial_erase_counts_follow_the_slot_class',
]
RAW = 'src/collections/hash_map/raw.rs'
# (name, file, old text, new text, harness that must fail)
CONTROLS = [
    ('set-control-no-mirror', RAW,
     '            self.ctrl.as_ptr().add(index).write(value);\n            self.ctrl.as_ptr().add(mirror).write(value)',
     '            self.ctrl.as_ptr().add(index).write(value);\n            let _ = mirror;',
     HARNESSES[0]),
    ('set-control-extra-byte', RAW,
     '            self.ctrl.as_ptr().add(mirror).write(value)\n',
     '            self.ctrl.as_ptr().add(mirror).write(value);\n            self.ctrl.as_ptr().add(add(self.mask, 1)).write(value)\n',
     HARNESSES[0]),
    ('insert-at-growth-on-tombstone', RAW,
     '            if self.control(index) == EMPTY {\n                self.growth = Checked::new(sub(self.growth.get(), 1));\n            }',
     '            self.growth = Checked::new(sub(self.growth.get(), 1));',
     HARNESSES[1]),
    ('erase-growth-on-tombstone', RAW,
     '            let value = if add(a as usize, b as usize) >= WIDTH {\n                DELETED\n            } else {',
     '            let value = if add(a as usize, b as usize) >= WIDTH {\n                self.growth = Checked::new(add(self.growth.get(), 1));\n                DELETED\n            } else {',
     HARNESSES[2]),
    ('erase-len-kept', RAW,
     '            self.set_control(index, value);\n            self.len = Checked::new(sub(self.len.get(), 1));',
     '            self.set_control(index, value);',
     HARNESSES[2]),
]


def run(harness, root=ROOT, log=None):
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    start = time.monotonic()
    cmd = ['cargo', 'kani', '--lib', '--exact', '--harness', MODULE + harness]
    # An address-space cap per job (CAP_GIB), so a solver that runs out of
    # memory fails by itself rather than taking the session down.
    def cap():
        resource.setrlimit(resource.RLIMIT_AS, (CAP_GIB << 30, CAP_GIB << 30))
    r = subprocess.run(cmd, cwd=root, capture_output=True, text=True, preexec_fn=cap)
    elapsed = time.monotonic() - start
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    text = r.stdout + r.stderr
    if log:
        Path(log).write_text(text)
    covers = re.findall(r'Check \d+: [^\n]*\n\s+- Status: (SATISFIED|UNSATISFIABLE|UNREACHABLE)\n\s+- Description: "([^"]*)"', text)
    failed = re.findall(r'Failed Checks: ([^\n]*)', text)
    # Kani prints FAILED also when CBMC itself fails (out of memory, crash):
    # only a run that names a failed check is a failure.
    if 'run out of memory' in text or 'CBMC failed' in text:
        status = 'oom' if 'run out of memory' in text else 'error'
    elif 'VERIFICATION:- SUCCESSFUL' in text:
        status = 'pass'
    elif 'VERIFICATION:- FAILED' in text and failed:
        status = 'fail'
    else:
        status = 'error'
    return dict(harness=harness, status=status, exit=r.returncode, seconds=round(elapsed, 1),
                peak_rss_mib_upper_bound=round(max(peak, before) / 1024, 1), peak_rss_new=peak > before,
                covers=[dict(status=s, description=d) for s, d in covers], failed=failed[:5], command=cmd)


def control(name, file, old, new, harness):
    tmp = Path(tempfile.mkdtemp(prefix='jzap-hash-trial-'))
    try:
        for part in ('src', 'examples'):
            shutil.copytree(ROOT / part, tmp / part)
        for part in ('Cargo.toml', 'Cargo.lock'):
            shutil.copyfile(ROOT / part, tmp / part)
        path = tmp / file
        text = path.read_text()
        assert text.count(old) == 1, ('control text not unique', name)
        path.write_text(text.replace(old, new))
        r = run(harness, tmp, OUT / ('control-' + name + '.log'))
        return dict(control=name, harness=harness, detected=r['status'] == 'fail', result=r['status'],
                    seconds=r['seconds'], failed=r['failed'])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--harness', action='append')
    p.add_argument('--controls', action='store_true')
    a = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    for h in a.harness or HARNESSES:
        r = run(h, log=OUT / (h + '.log'))
        results.append(r)
        print(json.dumps({k: v for k, v in r.items() if k != 'command'}), flush=True)
    controls = []
    if a.controls:
        for c in CONTROLS:
            if a.harness and c[4] not in a.harness:
                continue
            r = control(*c)
            controls.append(r)
            print(json.dumps(r), flush=True)
    (OUT / 'summary.json').write_text(json.dumps(dict(harnesses=results, controls=controls), indent=1) + '\n')
    return 0 if all(r['status'] == 'pass' for r in results) and all(c['detected'] for c in controls) else 1


if __name__ == '__main__':
    raise SystemExit(main())
