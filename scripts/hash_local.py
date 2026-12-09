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


# Part C: the reviewed projection. (file, anchor, signature prefix, model
# functions). The anchor is unique in its file; the body is the first function
# with the signature after it, pinned whole (comments and whitespace removed).
R = 'src/collections/hash_map/raw.rs'
G = 'src/collections/hash_map/geometry.rs'
P = 'src/collections/hash_map/group.rs'
I = 'src/collections/hash_map/iter.rs'
H = 'src/collections/hash_map.rs'
TABLE = 'impl<K, V> RawTable<K, V> {'
PROJECTION = [
    (R, TABLE, 'pub(crate) unsafe fn set_control(', ['set_control', 'set_slot_counts']),
    (R, TABLE, 'fn groups(&self)', ['groups']),
    (R, TABLE, 'pub(crate) fn find(', ['find']),
    (R, TABLE, 'pub(crate) fn find_insert(', ['find_insert']),
    (R, TABLE, 'pub(crate) fn vacant(', ['vacant']),
    (R, TABLE, 'pub(crate) unsafe fn insert_at(', ['insert_keeps_table']),
    (R, TABLE, 'pub(crate) unsafe fn erase(', ['erase_keeps_table']),
    (R, TABLE, 'pub(crate) fn clear(', ['clear_run']),
    (R, TABLE, 'pub(crate) fn rehash(', ['rehash']),
    (R, TABLE, 'pub(crate) fn try_clone_copy(', ['try_clone_copy']),
    (R, "impl<K, V> Clear<'_, K, V> {", 'fn run(', ['clear_run']),
    (G, 'pub(crate) fn mirror(', 'pub(crate) fn mirror(', ['mirror', 'set_control']),
    (G, 'pub(crate) fn probe_next(', 'pub(crate) fn probe_next(', ['probe_next']),
    (P, 'pub(crate) unsafe fn matching(', 'pub(crate) unsafe fn matching(', ['read_group']),
    (P, 'pub(crate) unsafe fn vacant(', 'pub(crate) unsafe fn vacant(', ['read_vacant', 'read_group']),
    (P, 'pub(crate) unsafe fn any_empty(', 'pub(crate) unsafe fn any_empty(', ['read_group']),
    (P, 'pub(crate) unsafe fn first_vacant(', 'pub(crate) unsafe fn first_vacant(', ['read_vacant', 'first']),
    (P, 'impl Vacancy {', 'pub(crate) unsafe fn load(', ['read_vacant']),
    (P, 'pub(crate) fn first(', 'pub(crate) fn first(', ['first']),
    (P, 'pub(crate) fn clear_first(', 'pub(crate) fn clear_first(', ['clear']),
    (I, 'impl Scan {', 'pub(super) fn new<', ['scan_new']),
    (I, 'impl Scan {', 'fn fill_group(', ['fill_group']),
    (I, 'impl Scan {', 'fn take_cached(', ['take_cached']),
    (I, 'impl Scan {', 'pub(super) fn next(', ['scan_next']),
    (I, 'impl Scan {', 'fn fold_indices<', ['fold_indices']),
    (I, 'impl<K, V, P: AllocationPolicy> Iterator for IntoIter<K, V, P> {', 'fn next(', ['retire_next']),
    (I, 'impl<K, V, P: AllocationPolicy> Iterator for IntoIter<K, V, P> {', 'fn fold<', ['retire_fold']),
    (I, "impl<K, V, S, P: AllocationPolicy> Iterator for Drain<'_, K, V, S, P> {", 'fn next(', ['retire_next']),
    (I, "impl<K, V, S, P: AllocationPolicy> Iterator for Drain<'_, K, V, S, P> {", 'fn fold<', ['retire_fold']),
    (I, 'fn try_next(&mut self) -> Result<Option<Self::Item>, E> {\n        while let Some(index) = self.scan.next() {',
     'fn try_next(', ['extract_if_next']),
    (H, 'pub fn try_retain<E>(', 'pub fn try_retain<E>(', ['try_retain']),
    (H, 'fn resize(', 'fn resize(', ['resize']),
    (H, 'TryClone for HashMap<K, V, S, P> {', 'fn try_clone(&self)', ['try_clone']),
    (H, "fn try_clone_in(&self, budget: Budget<'a>)", "fn try_clone_in(&self, budget: Budget<'a>)", ['try_clone_in', 'insert_one']),
]
# Model loop functions every one of which some pinned body maps to.
MODEL_LOOPS = ['fill_group', 'take_cached', 'scan_next', 'fold_indices', 'clear_run', 'find', 'find_insert', 'vacant',
               'try_retain', 'extract_if_next', 'retire_next', 'retire_fold', 'try_clone', 'try_clone_copy',
               'try_clone_in', 'insert_one', 'resize', 'rehash']

# Compacted-body hashes of the reviewed product bodies.
PINS = {
    "src/collections/hash_map/raw.rs::impl<K, V> RawTable<K, V> {::pub(crate) unsafe fn set_control(": "1bc182c464a6b8251512212d596e5f31baa27fb76d15288d0f5f2243d636d938",
    "src/collections/hash_map/raw.rs::impl<K, V> RawTable<K, V> {::fn groups(&self)": "9e39e116170c1ac442d5f893eedd89e79adcccabb32ec0e8297af997474568c8",
    "src/collections/hash_map/raw.rs::impl<K, V> RawTable<K, V> {::pub(crate) fn find(": "c49b95c417b7df3f11e6f8c2a53928108c71538d4cf4e4bd9d51f089ea4e9fab",
    "src/collections/hash_map/raw.rs::impl<K, V> RawTable<K, V> {::pub(crate) fn find_insert(": "f9febb33c2781f26f0f4dfe7aba1dabf08780f5e57ef2d52cb90ca81c590e1b7",
    "src/collections/hash_map/raw.rs::impl<K, V> RawTable<K, V> {::pub(crate) fn vacant(": "84b7352f1cd2b76bf6e27f082c40d99f24bbab176db6ce9d710caeb695ba98ba",
    "src/collections/hash_map/raw.rs::impl<K, V> RawTable<K, V> {::pub(crate) unsafe fn insert_at(": "ab748ab0e92fd56f9f084682fd79b356c63feab61aa8cfd0db7038ff8da3c67a",
    "src/collections/hash_map/raw.rs::impl<K, V> RawTable<K, V> {::pub(crate) unsafe fn erase(": "1c03ca3ebf1fdef1c5491ea176f628b9b8ee3609cd7ea8c4416e49b06de5a296",
    "src/collections/hash_map/raw.rs::impl<K, V> RawTable<K, V> {::pub(crate) fn clear(": "da1bb4f312f07b132db36ac502a12d0156bf706c31270f335b9d56a6934639cd",
    "src/collections/hash_map/raw.rs::impl<K, V> RawTable<K, V> {::pub(crate) fn rehash(": "55ed0cbd6ea6287821fa6629b0f8ad8ec2f6f467613b24b4518880500fb28e02",
    "src/collections/hash_map/raw.rs::impl<K, V> RawTable<K, V> {::pub(crate) fn try_clone_copy(": "2c3041565e1d3c446f75299fb43d032f5a07b60f02b934b6964610a49d4e25d8",
    "src/collections/hash_map/raw.rs::impl<K, V> Clear<'_, K, V> {::fn run(": "dfb86a9be61b0093e687b26dfbf1db31abb8d588cf70ad0a829732778c8af8d8",
    "src/collections/hash_map/geometry.rs::pub(crate) fn mirror(::pub(crate) fn mirror(": "d13ec4f0bbc3d12b62e6a2fe7daeb5bd959650105394a04c914eba706d10b366",
    "src/collections/hash_map/geometry.rs::pub(crate) fn probe_next(::pub(crate) fn probe_next(": "2f58680a66204be6711c417181e24517f1dda749737df64c42cee483819034c8",
    "src/collections/hash_map/group.rs::pub(crate) unsafe fn matching(::pub(crate) unsafe fn matching(": "24d92f75dcea0f060a29e7ef18c985195f15c254331abb64d7538ad91b9622e7",
    "src/collections/hash_map/group.rs::pub(crate) unsafe fn vacant(::pub(crate) unsafe fn vacant(": "ab90c1d645e7b01b90e9b23ff3d639f030474676a80b6ebaec4850bbfc05532c",
    "src/collections/hash_map/group.rs::pub(crate) unsafe fn any_empty(::pub(crate) unsafe fn any_empty(": "a16237a8d2e65e026ec6161d1a35a9969b854c612eed7ef26afd7bce37efb6fd",
    "src/collections/hash_map/group.rs::pub(crate) unsafe fn first_vacant(::pub(crate) unsafe fn first_vacant(": "16cf059cff4105c93b1a541cf61062de2b87f2f7a22639cf2b6ed7c0871040a1",
    "src/collections/hash_map/group.rs::impl Vacancy {::pub(crate) unsafe fn load(": "63b0f8a5c912f6375d973196f68540729623be6ae95f841d136a4521a532db04",
    "src/collections/hash_map/group.rs::pub(crate) fn first(::pub(crate) fn first(": "9052c9309d06a73b0c5a73f099c7d41fce2b4f46b59026cc1b525b39c8d07027",
    "src/collections/hash_map/group.rs::pub(crate) fn clear_first(::pub(crate) fn clear_first(": "c14a436422545015157a06e41425e5e1958603a354ba3a5af24c1265362e2e49",
    "src/collections/hash_map/iter.rs::impl Scan {::pub(super) fn new<": "cc5fa4ce055c6c018dd628a1e4094462ceb091e898698b47b42b03a67424e9d4",
    "src/collections/hash_map/iter.rs::impl Scan {::fn fill_group(": "177c6a3b3db4941308e7efbfe10d8906e943c293c4372cd8cd4d51570cae7613",
    "src/collections/hash_map/iter.rs::impl Scan {::fn take_cached(": "0b8906f0a66c809240504e8ab36fc530e6e804b207522caae88857a50d716703",
    "src/collections/hash_map/iter.rs::impl Scan {::pub(super) fn next(": "01a560d1279a7b3aa2bf67ef21d06532bd2dda90c3b16fe5b650e15812765ef6",
    "src/collections/hash_map/iter.rs::impl Scan {::fn fold_indices<": "a85d7116ea6c02aaa45bb193e1680059376713f18a3dad103720daabe62d7a5b",
    "src/collections/hash_map/iter.rs::impl<K, V, P: AllocationPolicy> Iterator for IntoIter<K, V, P> {::fn next(": "fa58eff928f150d3acde8e6f215c4e3ca2b984840485328651ae819e6f5d00ad",
    "src/collections/hash_map/iter.rs::impl<K, V, P: AllocationPolicy> Iterator for IntoIter<K, V, P> {::fn fold<": "3810f80f2932b0f992fab69be48bd462ba019cd9aa1fd579bbe4559517e090d1",
    "src/collections/hash_map/iter.rs::impl<K, V, S, P: AllocationPolicy> Iterator for Drain<'_, K, V, S, P> {::fn next(": "fa58eff928f150d3acde8e6f215c4e3ca2b984840485328651ae819e6f5d00ad",
    "src/collections/hash_map/iter.rs::impl<K, V, S, P: AllocationPolicy> Iterator for Drain<'_, K, V, S, P> {::fn fold<": "3810f80f2932b0f992fab69be48bd462ba019cd9aa1fd579bbe4559517e090d1",
    "src/collections/hash_map/iter.rs::fn try_next(&mut self) -> Result<Option<Self::Item>, E> {::fn try_next(": "4f68ae070ac2ff48f440b8050d5791aa78af9c81cd1d78071afe23b2b6cc1c8c",
    "src/collections/hash_map.rs::pub fn try_retain<E>(::pub fn try_retain<E>(": "484dcbf1b27ffc09b8cf382a4590277c833e3750f116ca05dd2b6fb3a7d339a5",
    "src/collections/hash_map.rs::fn resize(::fn resize(": "738dd136bef98843328ed82a35c76b86b190f28ed2891fc56faa553d37d62644",
    "src/collections/hash_map.rs::TryClone for HashMap<K, V, S, P> {::fn try_clone(&self)": "c04185b370930f90b469f98d030c6c32f73ed02044d09fe144f1461221634494",
    "src/collections/hash_map.rs::fn try_clone_in(&self, budget: Budget<'a>)::fn try_clone_in(&self, budget: Budget<'a>)": "7f4993b9a562f4b91025e8a302488357c3d67598d91c178d05476a436d22092b"
}


def compact(text):
    return re.sub(r'\s+', '', strip_comments(text))


def body(text, anchor, signature):
    assert text.count(anchor) == 1, ('projection anchor not unique', anchor[:60])
    start = text.index(anchor)
    at = text.index(signature, start)
    brace = text.index('{', at)
    depth, k = 0, brace
    while True:
        if text[k] == '{':
            depth += 1
        elif text[k] == '}':
            depth -= 1
            if depth == 0:
                return text[at:k + 1]
        k += 1


def projection(root=ROOT):
    rows = []
    texts = {}
    for file, anchor, signature, model in PROJECTION:
        text = texts.setdefault(file, (Path(root) / file).read_text())
        b = compact(body(text, anchor, signature))
        rows.append(dict(key=file + '::' + anchor.splitlines()[0] + '::' + signature, file=file, function=signature,
                         model=model, sha256=hashlib.sha256(b.encode()).hexdigest()))
    return rows


def model_functions(root=ROOT):
    text = (Path(root) / MODEL).read_text()
    return set(re.findall(r'\bfn (\w+)', text))


def check_projection(root=ROOT, pins=None):
    """Every pinned body has its recorded hash and existing model functions;
    every model loop function is the image of some pinned body."""
    pins = PINS if pins is None else pins
    rows = projection(root)
    names = model_functions(root)
    for row in rows:
        key = row['key']
        assert key in pins, ('projection row without a pin', key)
        assert pins[key] == row['sha256'], ('pinned product body changed', key)
        for m in row['model']:
            assert m in names, ('projection names a missing model function', m)
    mapped = {m for row in rows for m in row['model']}
    missing = [m for m in MODEL_LOOPS if m not in mapped]
    assert not missing, ('model loop functions without a pinned body', missing)
    assert len(rows) == len(pins), 'pins without a projection row'
    return rows


# Step 4: I3 at every writer of `ctrl`. The product text (test modules and the
# cfg(kani) proof files removed) has no field assignment to `ctrl` or `mask`;
# its only `RawTable` literals are those of `empty`, `allocate` and
# `try_clone_copy` (pinned bodies; their pairing is proved by
# `hash_allocate_pairing_caller` and `hash_empty_pairing` in
# tools/memory-proof/hash-map.verus.rs); every other site moves a whole table
# value, from a pinned source.
WRITER_FILES = [H, R, I, 'src/collections/hash_map/entry.rs', G, P, 'src/collections/hash_map/hash.rs',
                'src/collections/hash_set.rs', 'src/collections/hash_set/algebra.rs', 'src/collections/hash_set/iter.rs']
WRITER_BODIES = [
    (R, TABLE, 'pub(crate) const fn empty(', 'hash_empty_pairing'),
    (R, TABLE, 'pub(crate) fn allocate(', 'hash_allocate_pairing_caller'),
    (R, TABLE, 'pub(crate) fn try_clone_copy(', 'hash_allocate_pairing_caller'),
]
I3_MODEL = 'tools/memory-proof/hash-map.verus.rs'


def without_tests(text):
    """The text with every `#[cfg(test)]` item (module or function) removed."""
    out, k = '', 0
    while True:
        at = text.find('#[cfg(test)]', k)
        if at < 0:
            return out + text[k:]
        out += text[k:at]
        brace = text.index('{', at)
        depth, j = 0, brace
        while True:
            if text[j] == '{':
                depth += 1
            elif text[j] == '}':
                depth -= 1
                if depth == 0:
                    break
            j += 1
        k = j + 1


def writer_sites(root=ROOT):
    """Every site that writes `ctrl`/`mask`, builds a `RawTable`, or moves a
    whole table value, as (file, compacted line)."""
    fields, literals, moves = [], [], []
    for file in WRITER_FILES:
        path = Path(root) / file
        if not path.exists():
            continue
        text = without_tests(strip_comments(path.read_text()))
        for line in text.split('\n'):
            c = re.sub(r'\s+', '', line)
            if re.search(r'\.(ctrl|mask)=(?!=)', c):
                fields.append((file, c))
            # Value moves of a table: assignments, field initializers (not
            # type declarations), and `mem::swap`/`mem::replace` of a table place.
            if re.search(r'\.table=(?!=)|^table:(?!RawTable<|&)', c) or 'mem::swap(' in c \
                    or re.search(r'mem::replace\(&mut[\w.]*\.table,', c):
                moves.append((file, c))
        if file == R:
            literals += [(file, m.start()) for m in re.finditer(r'(?:^|\W)Self\s*\{\s*ctrl', text)]
    return fields, literals, moves


# The pinned whole-table moves and sources (compacted lines).
WRITER_MOVES = [
    (H, 'table:RawTable::empty(),'),
    (H, 'table:RawTable::allocate(buckets,budget)?,'),
    (H, 'mem::swap(&mutself.table,&mutdestination.table);'),
    (H, 'lettable=mem::replace(&mutself.table,RawTable::empty());'),
    (H, 'result.table=self'),
    (H, 'result.table=RawTable::allocate(self.table.buckets(),result.policy.budget())?;'),
    (I, 'lettable=mem::replace(&mutself.table,RawTable::empty());'),
    (I, 'lettable=mem::replace(&mutmap.table,RawTable::empty());'),
    (I, 'mem::swap(self.source,self.drained)'),
    (R, 'table:self,'),
    (R, 'table:self,'),
]


WRITER_PINS = {
    "src/collections/hash_map/raw.rs::pub(crate) const fn empty(": "3c260560303d344dabe6cec31626e2056ea3c73331f262c600a006f0c52ba883",
    "src/collections/hash_map/raw.rs::pub(crate) fn allocate(": "556e2a81eb623fbfb522f690bc54bd081afb7217b5ea905ce9395d312388c6b6",
    "src/collections/hash_map/raw.rs::pub(crate) fn try_clone_copy(": "2c3041565e1d3c446f75299fb43d032f5a07b60f02b934b6964610a49d4e25d8"
}


def check_writers(root=ROOT):
    fields, literals, moves = writer_sites(root)
    assert not fields, ('field writer of ctrl or mask', fields)
    assert len(literals) == 3, ('RawTable literals changed', len(literals))
    texts = {}
    names = model_functions_i3(root)
    for file, anchor, signature, model in WRITER_BODIES:
        text = texts.setdefault(file, (Path(root) / file).read_text())
        b = compact(body(text, anchor, signature))
        key = file + '::' + signature
        assert WRITER_PINS.get(key) == hashlib.sha256(b.encode()).hexdigest(), ('pinned writer body changed', key)
        assert model in names, ('writer names a missing model function', model)
    assert sorted(moves) == sorted(WRITER_MOVES), ('whole-table moves changed', sorted(set(moves) ^ set(WRITER_MOVES)))
    return dict(literals=len(literals), moves=len(moves))


def model_functions_i3(root=ROOT):
    return set(re.findall(r'\bfn (\w+)', (Path(root) / I3_MODEL).read_text()))


# Part C: text defects; each must make `check_projection` refuse.
TEXT_CONTROLS = [
    ('scan-half-group', I, '            self.group = add(self.group, group::WIDTH);', '            self.group = add(self.group, 8);'),
    ('find-insert-stride-bound', R, '            if stride > self.mask {', '            if stride > add(self.mask, 16) {'),
    ('clear-run-len-kept', R, '                    self.table.set_control(index, EMPTY);\n                    self.table.len = Checked::new(sub(self.table.len.get(), 1));\n                    ptr::drop_in_place(self.table.slot(index));\n                }\n            }\n            self.index = add(base, WIDTH);',
     '                    self.table.set_control(index, EMPTY);\n                    ptr::drop_in_place(self.table.slot(index));\n                }\n            }\n            self.index = add(base, WIDTH);'),
    ('model-function-renamed', MODEL, 'fn fill_group(c: &Vec<u8>', 'fn fill_group_renamed(c: &Vec<u8>'),
    # Step 4 (I3 at the writers of ctrl).
    ('ctrl-field-write', H, '    pub fn try_shrink_to(&mut self, min_capacity: usize) -> Result<(), Error> {\n',
     '    pub fn try_shrink_to(&mut self, min_capacity: usize) -> Result<(), Error> {\n        self.table.ctrl = core::ptr::NonNull::dangling();\n'),
    ('allocate-offset-changed', R, '            let p = allocation.as_ptr().add(offset);', '            let p = allocation.as_ptr().add(add(offset, 16));'),
    ('extra-table-move', H, '    pub fn try_shrink_to(&mut self, min_capacity: usize) -> Result<(), Error> {\n',
     '    pub fn try_shrink_to(&mut self, min_capacity: usize) -> Result<(), Error> {\n        drop(mem::replace(&mut self.table, RawTable::empty()));\n'),
]


def text_controls():
    rows = []
    for name, file, old, new in TEXT_CONTROLS:
        with tempfile.TemporaryDirectory(prefix='jzap-hash-text-') as tmp:
            work = Path(tmp)
            shutil.copytree(ROOT / 'src', work / 'src')
            for extra in (MODEL, I3_MODEL):
                (work / extra).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / extra, work / extra)
            path = work / file
            text = path.read_text()
            assert text.count(old) == 1, ('text control not unique', name)
            path.write_text(text.replace(old, new))
            try:
                check_projection(work)
                check_writers(work)
                refused, reason = False, None
            except AssertionError as e:
                refused, reason = True, str(e.args[0][0]) if e.args and isinstance(e.args[0], tuple) else str(e)
        rows.append(dict(control=name, refused=refused, reason=reason))
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--verus', action='store_true')
    p.add_argument('--controls', action='store_true')
    a = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    report = dict(model_text=check_model_text(), projection=len(check_projection()), writers=check_writers())
    if a.verus:
        report['verus'] = run_verus()
        print('verus', json.dumps(report['verus']), flush=True)
    if a.controls:
        report['model_controls'] = model_controls()
        for c in report['model_controls']:
            print('control', json.dumps(c), flush=True)
        report['text_controls'] = text_controls()
        for c in report['text_controls']:
            print('text control', json.dumps(c), flush=True)
    (OUT / 'summary.json').write_text(json.dumps(report, indent=1) + '\n')
    ok = report['model_text'] and (not a.verus or report['verus']['success']) and \
        all(c['detected'] for c in report.get('model_controls', [])) and \
        all(c['refused'] for c in report.get('text_controls', []))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
