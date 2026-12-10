#!/usr/bin/env python3
"""Hash-only trust-row check for `HashMap::get_disjoint_unchecked_mut` (issue #16 unit 5).

Owner decision "a hash-only trust-row check for get_disjoint_unchecked_mut"
(claude/busy-turing-9o50cg `5957efd`, option 1). The existing
`premise_status.TRUST_BOUNDARY_ROWS`, `check_trusted_rows`,
`charge_closure.TRUST_DOCS` and `safety_docs` are not used and keep their
meaning.

Only the rows of `('src/collections/hash_map.rs', 'HashMap',
'get_disjoint_unchecked_mut')` bound to `hash_physical_duplicates` can take
the fixed item `public-unsafe-caller` (status `trust-boundary`). The premise
taken on trust is only the distinct-slot premise. `check` refuses unless:

1. the `# Safety` section of the one `pub unsafe fn` states SENTENCE;
2. its whole body (comments and whitespace removed) has the pinned hash;
3. the product text has no library use of the function: the identifier
   `get_disjoint_unchecked_mut` occurs in `src/` only in its definition,
   whatever follows it (a call or the function as a value), with test items
   and comments removed. Proof files under `src/` are scanned too, which is
   conservative.

`run` returns the token TOKEN only when `check` passes on the source and
every control is refused. `basis` gives `trust-boundary` only to the listed
rows, and only while the token is verified.
"""
import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

FILE = 'src/collections/hash_map.rs'
KEY = (FILE, 'HashMap', 'get_disjoint_unchecked_mut')
ITEM = 'public-unsafe-caller'
CONTRACTS = ('hash_physical_duplicates',)
SENTENCE = 'Every found value must occupy a distinct physical slot.'
SIGNATURE = 'pub unsafe fn get_disjoint_unchecked_mut<'
BODY_SHA256 = 'e168f88a34117ec88ee70e378a21c0616881b0c72c2600f96f62b80eb94d37c6'
TOKEN = 'hash-trust-row:' + FILE + '|get_disjoint_unchecked_mut'
# Any use of the identifier (a call, or the function as a value), whatever follows it.
CALL = re.compile(r'\bget_disjoint_unchecked_mut\b')


def body_hash(root=ROOT):
    import hash_local
    text = (Path(root) / FILE).read_text()
    assert text.count(SIGNATURE) == 1, ('not the one public unsafe fn', SIGNATURE)
    b = hash_local.compact(hash_local.body(text, SIGNATURE, SIGNATURE))
    assert b.startswith('pubunsafefnget_disjoint_unchecked_mut<'), ('not a public unsafe fn', b[:60])
    return hashlib.sha256(b.encode()).hexdigest()


def library_calls(root=ROOT):
    import hash_local
    found, definitions = [], 0
    for path in sorted((Path(root) / 'src').rglob('*.rs')):
        text = hash_local.without_tests(hash_local.strip_comments(path.read_text()))
        for m in CALL.finditer(text):
            # The single definition: `fn get_disjoint_unchecked_mut` in FILE.
            if re.search(r'\bfn\s+$', text[max(0, m.start() - 8):m.start()]) and path.relative_to(root) == Path(FILE) \
                    and definitions == 0:
                definitions += 1
                continue
            found.append(str(path.relative_to(root)))
    assert definitions == 1, ('definition of the public unsafe fn missing', definitions)
    return found


def check(root=ROOT):
    import premise_status as ps
    assert ITEM in ps.TRUST_BOUNDARY_ITEMS, ('item outside the fixed list', ITEM)
    assert KEY not in ps.TRUST_BOUNDARY_ROWS, 'the hash row is in the credit trust-row table'
    section = ps.safety_section(root, FILE, KEY[2])
    assert SENTENCE in section, ('the # Safety section does not state the distinct-slot sentence', KEY)
    assert body_hash(root) == BODY_SHA256, ('pinned body changed', KEY)
    calls = library_calls(root)
    assert not calls, ('library call of the public unsafe fn', calls)
    return True


def basis(contract, site, verified):
    """trust-boundary for a listed row while TOKEN is verified, else None."""
    if site is None or contract not in CONTRACTS:
        return None
    key = (site.get('file'), re.sub(r'\s+', '', site.get('context', '')).split('<')[0], site.get('function'))
    if key != KEY:
        return None
    import premise_status as ps
    return ps.TRUSTED if TOKEN in verified else None


CONTROLS = [
    ('library-call', FILE, '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n',
     '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n'
     '        let _ = unsafe { self.get_disjoint_unchecked_mut::<K, 0>([]) };\n'),
    ('fn-value-turbofish', FILE, '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n',
     '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n'
     '        let _f = Self::get_disjoint_unchecked_mut::<K, 0>;\n'),
    ('fn-value-plain', FILE, '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n',
     '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n'
     '        let _f: unsafe fn(&mut Self, [&K; 0]) -> _ = Self::get_disjoint_unchecked_mut;\n'),
    ('safety-without-sentence', FILE, '    /// Every found value must occupy a distinct physical slot.\n',
     '    /// Found values are returned as mutable references.\n'),
    ('body-changed', FILE, '            // SAFETY: caller promises distinct results; map borrow keeps them live.\n'
     '            Some(unsafe { &mut *ptr::addr_of_mut!((*self.table.slot(index)).1) })\n        })\n    }\n}',
     '            // SAFETY: caller promises distinct results; map borrow keeps them live.\n'
     '            Some(unsafe { &mut *ptr::addr_of_mut!((*self.table.slot(0)).1) })\n        })\n    }\n}'),
]


def controls(root=ROOT):
    rows = []
    for name, file, old, new in CONTROLS:
        with tempfile.TemporaryDirectory(prefix='jzap-hash-trust-') as tmp:
            work = Path(tmp)
            shutil.copytree(Path(root) / 'src', work / 'src')
            path = work / file
            text = path.read_text()
            assert text.count(old) == 1, ('control anchor requires review', name)
            path.write_text(text.replace(old, new))
            try:
                check(work)
                refused, reason = False, None
            except AssertionError as e:
                refused = True
                reason = str(e.args[0][0]) if e.args and isinstance(e.args[0], tuple) else str(e)
        rows.append(dict(control=name, refused=refused, reason=reason))
    # The check applied to any other function or row: never trust-boundary.
    verified = {TOKEN}
    site = dict(file=FILE, context='HashMap < K , V , S , P >', function='get_disjoint_unchecked_mut')
    others = [
        ('other-function', 'hash_physical_duplicates', dict(site, function='try_get_disjoint_mut')),
        ('other-file', 'hash_physical_duplicates', dict(site, file='src/collections/hash_set.rs')),
        ('other-contract', 'hash_slot_caller', site),
    ]
    for name, contract, other in others:
        rows.append(dict(control='applied-to-' + name, refused=basis(contract, other, verified) is None,
                         reason='basis is None'))
    return rows


def run(root=ROOT):
    ok, error = True, None
    try:
        check(root)
    except AssertionError as e:
        ok, error = False, str(e)
    result = dict(key=list(KEY), item=ITEM, sentence=SENTENCE, check=ok, error=error, controls=controls(root))
    tokens = {TOKEN} if ok and all(c['refused'] for c in result['controls']) else set()
    result['token'] = bool(tokens)
    return result, tokens


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output', default=str(ROOT / 'target/verification/hash-trust-row/summary.json'))
    args = parser.parse_args()
    result, tokens = run()
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(result, indent=1) + '\n')
    print(json.dumps(result, indent=1))
    return 0 if tokens else 1


if __name__ == '__main__':
    raise SystemExit(main())
