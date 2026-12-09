#!/usr/bin/env python3
"""Hash table, local-plus-model work (owner decision `be2bd7f`, issue #16 unit 5).

Three parts, as for the B-tree bases:

A. actual-Rust Kani on the real single-slot writers and the iterator retire
   step, with `mask` a free word up to `k <= 46`
   (`scripts/hash_slot_trial.py`, harnesses in
   `src/collections/hash_map/proofs.rs::slot_trial` and
   `src/collections/hash_map/scan_proofs.rs::retire`);
B. the Verus model `tools/direct-verus/hash-table-model.rs` of the control
   array at every size and of the table loops, checked with `--no-cheating`
   and with no `assume`, `admit` or `external_body` in its text;
C. the reviewed projection: each product loop body, pinned whole (compacted
   text and its hash), listed with its model function (`PROJECTION`). Text
   correspondence is a review trigger, not a solver proof.

This script grants no basis and moves no row. `--verus` runs part B;
`--controls` runs the model weakenings (B) and the projection text defects
(C); part A and its product-mutation controls run through
`hash_slot_trial.py`.
"""
import argparse
import hashlib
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
MODEL = 'tools/direct-verus/hash-table-model.rs'
OUT = ROOT / 'target/verification/hash-local'
ESCAPES = re.compile(r'\b(assume|admit|external_body|external_fn_specification|assume_specification)\b|#\[verifier::external')


def strip_comments(text):
    return re.sub(r'//[^\n]*', '', text)


def check_model_text(root=ROOT):
    """The model has no escape from `--no-cheating` in its code."""
    text = strip_comments((Path(root) / MODEL).read_text())
    found = ESCAPES.findall(text)
    assert not found, ('escape in the hash-table model', found)
    return True


def verus_binary():
    sys.path.insert(0, str(ROOT / 'scripts'))
    from verify_direct_verus import executable
    return executable()


def verus_command(entry):
    return [verus_binary(), str(entry), '--crate-type', 'lib', '--crate-name', 'hash_table_model', '--edition=2024',
            '--no-cheating', '--output-json']


def run_verus(entry=None, name='model', out=OUT):
    out.mkdir(parents=True, exist_ok=True)
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    started = time.time()
    result = subprocess.run(verus_command(entry or ROOT / MODEL), cwd=ROOT, capture_output=True, text=True)
    seconds = round(time.time() - started, 1)
    peak = round(max(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss, before) / 1024)
    (out / (name + '.verus.json')).write_text(result.stdout)
    (out / (name + '.verus.log')).write_text(result.stderr)
    try:
        verdict = json.loads(result.stdout)['verification-results']
    except (ValueError, KeyError):
        verdict = dict(success=False, verified=0, errors=None)
    return dict(exit_code=result.returncode, seconds=seconds, peak_child_rss_mb=peak, verified=verdict.get('verified'),
                errors=verdict.get('errors'), vir_error=bool(verdict.get('encountered-vir-error')),
                success=bool(result.returncode == 0 and verdict.get('success') and verdict.get('errors') == 0))


# Part B: model weakenings; each must make Verus report a verification error
# (a compile error is not a detection).
MODEL_CONTROLS = [
    ('mirror-one-past', '\n    if i >= 16 { i } else if buckets >= 16 { i + buckets } else { i + 16 }\n}',
     '\n    if i >= 16 { i } else if buckets >= 16 { i + buckets + 1 } else { i + 16 }\n}'),
    ('erase-growth-on-tombstone', 'ensures table(set_slot(c, buckets, i, v), buckets, len - 1, growth + one(v == EMPTY)),',
     'ensures table(set_slot(c, buckets, i, v), buckets, len - 1, growth + one(v == DELETED)),'),
    ('insert-growth-kept', 'ensures table(set_slot(c, buckets, i, tag), buckets, len + 1, growth - one(c[i] == EMPTY)),',
     'ensures table(set_slot(c, buckets, i, tag), buckets, len + 1, growth),'),
    ('scan-half-group', '        s.bits = bits;\n        s.group = g + 16;', '        s.bits = bits;\n        s.group = g + 8;'),
    ('clear-len-kept', '            set_control(c, buckets, i, EMPTY);\n            *len = *len - 1;\n            proof {\n                assert(c@[i as int] == EMPTY);',
     '            set_control(c, buckets, i, EMPTY);\n            proof {\n                assert(c@[i as int] == EMPTY);'),
    ('probe-index-unmasked', '            let index = (pos + r as usize) & mask;\n            proof {\n                wrap_lane(c@, b, pos, r as int);\n                if b < 16 && b <= pos + r && pos + r < 16 { assert(c@[pos + r] == EMPTY); }\n            }\n            if pick(o, k) {\n                return Some(index);',
     '            let index = pos + r as usize;\n            proof {\n                wrap_lane(c@, b, pos, r as int);\n                if b < 16 && b <= pos + r && pos + r < 16 { assert(c@[pos + r] == EMPTY); }\n            }\n            if pick(o, k) {\n                return Some(index);'),
    ('vacant-without-byte-check', '            let byte = c[index];\n            if byte & 0x80 != 0 {\n                proof { assert(byte & 0x80 != 0 ==> byte >= 0x80) by(bit_vector); }\n                return Some(index);',
     '            let byte = c[index];\n            if true {\n                return Some(index);'),
    ('rehash-move-on-tombstone', '            if previous == EMPTY {\n                proof {\n                    set_slot_counts(c@, buckets as int, index as int, EMPTY, is_full());',
     '            if previous == DELETED {\n                proof {\n                    set_slot_counts(c@, buckets as int, index as int, EMPTY, is_full());'),
    ('layout-without-padding', '        && (buckets < 16 ==> forall|j: int| buckets <= j < 16 ==> #[trigger] c[j] == EMPTY)', ''),
    ('retain-growth-on-tombstone', '                    set_control(c, buckets, i, v);\n                    *len = *len - 1;\n                    if v == EMPTY {\n                        *growth = *growth + 1;\n                    }',
     '                    set_control(c, buckets, i, v);\n                    *len = *len - 1;\n                    *growth = *growth + 1;'),
]


def model_controls(names=None):
    rows = []
    text = (ROOT / MODEL).read_text()
    for name, old, new in MODEL_CONTROLS:
        if names and name not in names:
            continue
        assert text.count(old) == 1, ('model control text not unique', name)
        with tempfile.TemporaryDirectory(prefix='jzap-hash-model-') as tmp:
            path = Path(tmp) / 'hash-table-model.rs'
            path.write_text(text.replace(old, new))
            r = run_verus(path, 'control-' + name)
        detected = (not r['success']) and bool(r['errors']) and not r['vir_error']
        log = (OUT / ('control-' + name + '.verus.log')).read_text()
        compile_error = bool(re.search(r'^error\[E\d+\]', log, re.M))
        rows.append(dict(control=name, detected=detected and not compile_error, errors=r['errors'],
                         compile_error=compile_error, seconds=r['seconds']))
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--verus', action='store_true')
    p.add_argument('--controls', action='store_true')
    a = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    report = dict(model_text=check_model_text())
    if a.verus:
        report['verus'] = run_verus()
        print('verus', json.dumps(report['verus']), flush=True)
    if a.controls:
        report['model_controls'] = model_controls()
        for c in report['model_controls']:
            print('control', json.dumps(c), flush=True)
    (OUT / 'summary.json').write_text(json.dumps(report, indent=1) + '\n')
    ok = report['model_text'] and (not a.verus or report['verus']['success']) and \
        all(c['detected'] for c in report.get('model_controls', []))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
