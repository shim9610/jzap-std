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
# Owner decision be2bd7f, step 1: the iterator retire step (harnesses in the
# cfg(kani) module iter::scan_proofs::retire). Group 0 always holds the
# visited slot, so `Scan::fill_group` exits after one pass; its loop is bounded
# at 2 (CBMC unwinding assertions stay on, so a second pass would fail).
RETIRE = 'collections::hash_map::iter::scan_proofs::retire::'
FILL_GROUP_LOOP = '_RNvMNtNtNtCsfSrrNDWuhSc_4jzap11collections8hash_map4iterNtB2_4Scan10fill_group.0'
RETIRE_ARGS = ['-Z', 'unstable-options', '--cbmc-args', '--unwindset', FILL_GROUP_LOOP + ':2']
RETIRE_HARNESSES = [
    'retire_into_iter_next_changes_len_and_slot_together',
    'retire_drain_next_changes_len_and_slot_together',
    'retire_into_iter_fold_changes_len_and_slot_together',
    'retire_drain_fold_changes_len_and_slot_together',
]
ITER = 'src/collections/hash_map/iter.rs'
# (name, file, line, old line, new line, harness): applied in place (the loop
# id above names this crate build) and restored, the file hash checked after.
RETIRE_CONTROLS = [
    ('into-iter-next-len-kept', ITER, 221, '                self.table.len = Checked::new(sub(self.table.len.get(), 1));',
     '                let _ = 0;', RETIRE_HARNESSES[0]),
    ('drain-next-byte-kept', ITER, 382, '                self.table.set_control(index, group::EMPTY);',
     '                let _ = index;', RETIRE_HARNESSES[1]),
    ('into-iter-fold-byte-kept', ITER, 234, '                    table.set_control(index, group::EMPTY);',
     '                    let _ = index;', RETIRE_HARNESSES[2]),
    ('drain-fold-byte-kept', ITER, 396, '                    table.set_control(index, group::EMPTY);',
     '                    let _ = index;', RETIRE_HARNESSES[3]),
]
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


# `fold` with `len == 1` and one group (k <= 4): the scan loops of
# `fold_indices` and the three loops of `Clear::run` (the table drop at the
# end: after the retire the group is all EMPTY) each need at most one pass.
FOLD_LOOPS = [
    '_RINvMNtNtNtCsfSrrNDWuhSc_4jzap11collections8hash_map4iterNtB3_4Scan12fold_indicesmNCINvXsb_B3_INtB3_8IntoIterhNtNtNtB3_11scan_proofs6retire1DENtNtNtNtCs8xvirJzNMvV_4core4iter6traits8iterator8Iterator4foldmNCNvB1M_51retire_into_iter_fold_changes_len_and_slot_together0E0EB9_.0',
    '_RINvMNtNtNtCsfSrrNDWuhSc_4jzap11collections8hash_map4iterNtB3_4Scan12fold_indicesmNCINvXsb_B3_INtB3_8IntoIterhNtNtNtB3_11scan_proofs6retire1DENtNtNtNtCs8xvirJzNMvV_4core4iter6traits8iterator8Iterator4foldmNCNvB1M_51retire_into_iter_fold_changes_len_and_slot_together0E0EB9_.1',
    '_RNvMs_NtNtNtCsfSrrNDWuhSc_4jzap11collections8hash_map3rawINtB4_5ClearhNtNtNtNtB6_4iter11scan_proofs6retire1DE3runBa_.0',
    '_RNvMs_NtNtNtCsfSrrNDWuhSc_4jzap11collections8hash_map3rawINtB4_5ClearhNtNtNtNtB6_4iter11scan_proofs6retire1DE3runBa_.1',
    '_RNvMs_NtNtNtCsfSrrNDWuhSc_4jzap11collections8hash_map3rawINtB4_5ClearhNtNtNtNtB6_4iter11scan_proofs6retire1DE3runBa_.2',
]


# The same loops of `Drain::fold` (its own monomorphizations).
DRAIN_FOLD_LOOPS = [
    '_RINvMNtNtNtCsfSrrNDWuhSc_4jzap11collections8hash_map4iterNtB3_4Scan12fold_indicesmNCINvXsq_B3_INtB3_5DrainhNtNtNtB3_11scan_proofs6retire1DENtNtNtNtCs8xvirJzNMvV_4core4iter6traits8iterator8Iterator4foldmNCNvB1J_47retire_drain_fold_changes_len_and_slot_together0E0EB9_.0',
    '_RINvMNtNtNtCsfSrrNDWuhSc_4jzap11collections8hash_map4iterNtB3_4Scan12fold_indicesmNCINvXsq_B3_INtB3_5DrainhNtNtNtB3_11scan_proofs6retire1DENtNtNtNtCs8xvirJzNMvV_4core4iter6traits8iterator8Iterator4foldmNCNvB1J_47retire_drain_fold_changes_len_and_slot_together0E0EB9_.1',
    '_RNvMs_NtNtNtCsfSrrNDWuhSc_4jzap11collections8hash_map3rawINtB4_5ClearhNtNtNtNtB6_4iter11scan_proofs6retire1DE3runBa_.0',
    '_RNvMs_NtNtNtCsfSrrNDWuhSc_4jzap11collections8hash_map3rawINtB4_5ClearhNtNtNtNtB6_4iter11scan_proofs6retire1DE3runBa_.1',
    '_RNvMs_NtNtNtCsfSrrNDWuhSc_4jzap11collections8hash_map3rawINtB4_5ClearhNtNtNtNtB6_4iter11scan_proofs6retire1DE3runBa_.2',
]


def full(harness):
    if harness == RETIRE_HARNESSES[3]:
        bounds = [a for x in [FILL_GROUP_LOOP] + DRAIN_FOLD_LOOPS for a in ('--unwindset', x + ':2')]
        return RETIRE + harness, ['-Z', 'unstable-options', '--cbmc-args', *bounds]
    if harness == RETIRE_HARNESSES[2]:
        bounds = [a for x in [FILL_GROUP_LOOP] + FOLD_LOOPS for a in ('--unwindset', x + ':2')]
        return RETIRE + harness, ['-Z', 'unstable-options', '--cbmc-args', *bounds]
    return (RETIRE + harness, RETIRE_ARGS) if harness in RETIRE_HARNESSES else (MODULE + harness, [])


def run(harness, root=ROOT, log=None):
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    start = time.monotonic()
    path, extra = full(harness)
    cmd = ['cargo', 'kani', '--lib', '--exact', '--harness', path, *extra]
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


def retire_control(name, file, line, old, new, harness):
    import hashlib
    path = ROOT / file
    original = path.read_bytes()
    digest = hashlib.sha256(original).hexdigest()
    lines = original.decode().split('\n')
    assert lines[line - 1] == old, ('control line moved', name)
    try:
        lines[line - 1] = new
        path.write_text('\n'.join(lines))
        r = run(harness, ROOT, OUT / ('control-' + name + '.log'))
    finally:
        path.write_bytes(original)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, ('product file not restored', file)
    return dict(control=name, harness=harness, detected=r['status'] == 'fail', result=r['status'],
                seconds=r['seconds'], failed=r['failed'])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--harness', action='append')
    p.add_argument('--controls', action='store_true')
    a = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    for h in a.harness or HARNESSES + RETIRE_HARNESSES:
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
        for c in RETIRE_CONTROLS:
            if a.harness and c[5] not in a.harness:
                continue
            r = retire_control(*c)
            controls.append(r)
            print(json.dumps(r), flush=True)
    (OUT / 'summary.json').write_text(json.dumps(dict(harnesses=results, controls=controls), indent=1) + '\n')
    return 0 if all(r['status'] == 'pass' for r in results) and all(c['detected'] for c in controls) else 1


if __name__ == '__main__':
    raise SystemExit(main())
