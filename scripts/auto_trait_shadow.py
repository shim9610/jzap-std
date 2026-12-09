#!/usr/bin/env python3
"""Condition (E) of the draft rule `auto-trait-shadow` (issue #16).

For a type with an `unsafe impl Send` or `Sync`, the compiler decides whether
a *shadow* of the type, in which each raw pointer field is replaced by what
it stands for, has the auto trait under exactly the impl's bounds.

The shadow is generated, not written by hand: every product struct of the
domain is copied field by field from the census (`tools/panic-audit`
`shared_access`), in the same order and with the same type text, except the
fields of the pinned replacement table `REPLACE` (each with its reading and
reason); names of shadowed structs inside field types are replaced by their
shadow names. A raw pointer or `NonNull` field that is not in the table
refuses the domain, and so does a table entry without its field. Type
parameters that no field of the shadow names any more are kept by a
`PhantomData<fn() -> (..)>` marker, which is `Send` and `Sync` for every
argument, so it adds no bound. Defaults of struct generics are dropped (they
do not take part in auto traits).

For every impl, a generic assertion function is generated whose generics and
`where` clause are the impl's text, and whose argument is a reference to the
shadow (so that the compiler adds the implied outlives bounds). It compiles
only if the impl's bounds imply the auto trait of the shadow for every type
argument; this is a compiler proof for every instantiation, not a test of a
few. Then, for each `Send`/`Sync` bound of the impl, a copy without that bound
must fail to compile, unless the bound is listed in `CONSERVATIVE` with its
reason, in which case it must compile.

What this does not establish: that a raw pointer is used only as the reading
the table gives it (ownership, condition (O)), and that no shared method
writes through it (condition (W)).
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

# Domains: the product files, the structs shadowed, and the types whose
# impls are checked. Only the hash table so far (issue #16 unit 5).
DOMAINS = {
    'hash': dict(
        files=('src/collections/hash_map.rs', 'src/collections/hash_map/iter.rs', 'src/collections/hash_map/raw.rs'),
        shadowed=('HashMap', 'RawTable', 'Iter', 'IterMut', 'IntoIter', 'Drain', 'ExtractIf'),
        checked=('HashMap', 'Iter', 'IterMut', 'IntoIter', 'Drain', 'ExtractIf'),
        imports='use core::marker::PhantomData;\nuse jzap::Checked;\nuse jzap::budget::AllocationPolicy;\n',
    ),
}

# (struct, field) -> (shadow type, reading, reason). A reading is one of
# 'owner', 'shared', 'exclusive', 'index', 'marker'.
REPLACE = {
    ('RawTable', 'ctrl'): ('Box<[(K, V)]>', 'owner',
                           'ctrl points into the one allocation the table owns: its slots of (K, V) and its control '
                           'bytes (u8, no drop glue)'),
    ('Iter', 'scan'): ("&'a RawTableShadow<K, V>", 'shared',
                       "Scan holds a copy of the table pointer; Iter::new takes table: &'a RawTable<K, V>"),
    ('IterMut', 'scan'): ("&'a mut RawTableShadow<K, V>", 'exclusive',
                          "Scan holds a copy of the table pointer; IterMut::new takes table: &'a mut RawTable<K, V>"),
    ('IterMut', 'marker'): ("PhantomData<&'a mut (K, V)>", 'marker',
                            "the product marker (&'a K, &'a mut V) states variance; the borrow it stands for is the "
                            "exclusive borrow of the whole table, as for std's IterMut"),
    ('IntoIter', 'scan'): ('usize', 'index', 'Scan copies the pointer of the table the iterator owns in table'),
    ('Drain', 'scan'): ('usize', 'index', 'Scan copies the pointer of the detached table the drain owns in table'),
    ('Drain', 'map'): ("&'a mut RawTableShadow<K, V>", 'exclusive',
                       'the drain reaches its map only as map.table (access pin ACCESS)'),
    ('ExtractIf', 'scan'): ('usize', 'index', 'Scan copies the pointer of map.table, which the &mut map holds'),
    ('ExtractIf', 'map'): ("&'a mut RawTableShadow<K, V>", 'exclusive',
                           'the extractor reaches its map only as map.table (access pin ACCESS)'),
}
# The constructor signatures the borrow readings rest on (compact text).
CONSTRUCTORS = {
    ('Iter', 'new'): ["table:&'aRawTable<K,V>"],
    ('IterMut', 'new'): ["table:&'amutRawTable<K,V>"],
    ('Drain', 'new'): ["map:&'amutHashMap<K,V,S,P>"],
    ('ExtractIf', 'new'): ["map:&'amutHashMap<K,V,S,P>", 'predicate:F'],
}
# A field read only through one sub-field: (struct, field) -> sub-field.
ACCESS = {('Drain', 'map'): 'table', ('ExtractIf', 'map'): 'table'}
# Impl bounds the shadow does not need: (type, trait, parameter, bound) -> reason.
CONSERVATIVE = {
    ('Drain', 'Send', 'P', 'Send'): 'the drain never reaches the policy (access pin); kept as in the product',
    ('Drain', 'Sync', 'P', 'Sync'): 'the drain never reaches the policy (access pin); kept as in the product',
    ('ExtractIf', 'Send', 'P', 'Send'): 'the extractor never reaches the policy (access pin); kept as in the product',
    ('ExtractIf', 'Sync', 'P', 'Sync'): 'the extractor never reaches the policy (access pin); kept as in the product',
}


# The owners with an owner closure or ownership induction (issue #16 unit 5,
# owner decision of 2026-12-08 on the form of (W)): Vec, VecDeque, Box and the
# boxed slice iterator. Each raw pointer owns the elements it points to.
OWNED_REPLACE = {
    ('Vec', 'ptr'): ('std::boxed::Box<[T]>', 'owner', 'ptr is the unique owner of the buffer of cap elements of T'),
    ('VecDeque', 'ptr'): ('std::boxed::Box<[T]>', 'owner', 'ptr is the unique owner of the ring buffer of T'),
    ('Box', 'ptr'): ('std::boxed::Box<T>', 'owner', 'ptr is the unique owner of one T (sized or unsized)'),
    ('IntoIter', 'ptr'): ('std::boxed::Box<[T]>', 'owner',
                          'ptr is the unique owner of the remaining elements of the boxed slice'),
}
DOMAINS['owned'] = dict(
    files=('src/vec.rs', 'src/deque.rs', 'src/boxed.rs', 'src/boxed/slice.rs', 'src/capacity.rs', 'src/span.rs'),
    shadowed=('Vec', 'VecDeque', 'Box', 'IntoIter', 'Capacity', 'Span'),
    checked=('Vec', 'VecDeque', 'Box', 'IntoIter'),
    imports='use core::marker::PhantomData;\nuse core::alloc::Layout;\nuse jzap::Checked;\n'
            'use jzap::budget::AllocationPolicy;\nuse jzap::vec::LengthPolicy;\n',
    replace=OWNED_REPLACE, constructors={}, access={}, conservative={})
DOMAINS['hash'].update(replace=REPLACE, constructors=CONSTRUCTORS, access=ACCESS, conservative=CONSERVATIVE)


def census(root, files):
    import shared_writes
    return shared_writes.census(root, list(files))


def split_top(text, sep=','):
    out, depth, cur = [], 0, ''
    for ch in text:
        if ch in '<([':
            depth += 1
        elif ch in '>)]':
            depth -= 1
        if ch == sep and depth == 0:
            out.append(cur)
            cur = ''
            continue
        cur += ch
    if cur.strip():
        out.append(cur)
    return [x.strip() for x in out]


def params(generics):
    """`<'a,K,V,S=RandomState,P:AllocationPolicy=Unmetered>` -> list of (name, bounds or '')."""
    g = generics.strip()
    if g.startswith('<'):
        g = g[1:-1]
    out = []
    for p in split_top(g):
        p = p.split('=')[0].strip()
        name, _, bounds = p.partition(':')
        out.append((name.strip(), bounds.strip()))
    return out


def raw_pointer(type_text):
    t = re.sub(r'\s+', '', type_text)
    return 'NonNull' in t or '*const' in t or '*mut' in t


def shadow_name(n):
    return n + 'Shadow'


def rename(text, shadowed):
    for n in shadowed:
        text = re.sub(r'\b' + n + r'\b', shadow_name(n), text)
    return text


def generate(data, domain, replace=None):
    d = DOMAINS[domain]
    replace = d['replace'] if replace is None else replace
    structs = {s['name']: s for s in data['structs'] if s['file'] in d['files'] and s['name'] in d['shadowed']}
    missing = set(d['shadowed']) - set(structs)
    assert not missing, ('shadowed struct not found', sorted(missing))
    used = set()
    out = ['// Generated by scripts/auto_trait_shadow.py; not a product file.',
           '#![allow(dead_code, non_snake_case, unused_imports)]', d['imports'],
           'fn assert_send<T: ?Sized + Send>() {}', 'fn assert_sync<T: ?Sized + Sync>() {}', '']
    for name in d['shadowed']:
        s = structs[name]
        ps = params(s['generics'])
        fields = []
        for f in s['fields']:
            key = (name, f['name'])
            if key in replace:
                used.add(key)
                fields.append((f['name'], replace[key][0]))
                continue
            assert not raw_pointer(f['type']), ('raw pointer field without a reading', name, f['name'], f['type'])
            # A crate path to a shadowed struct names its shadow.
            ft = re.sub(r'\bcrate\s*::\s*(?:\w+\s*::\s*)*(?=(' + '|'.join(d['shadowed']) + r')\b)', '', f['type'])
            fields.append((f['name'], rename(ft, d['shadowed'])))
        text = ' '.join(t for _, t in fields)
        unused = [p for p, _ in ps if not re.search(r"(?<![\w'])" + re.escape(p) + r'\b', text)]
        gen = ', '.join(p + (': ' + b if b else '') for p, b in ps)
        out.append('struct %s<%s> {' % (shadow_name(name), gen))
        for n, t in fields:
            out.append('    %s: %s,' % (n, t))
        if unused:
            lifetimes = [p for p in unused if p.startswith("'")]
            types = [p for p in unused if not p.startswith("'")]
            marker = ', '.join(["&%s ()" % l for l in lifetimes] + types)
            out.append('    __unused: PhantomData<fn() -> (%s,)>,' % marker)
        out.append('}')
    stale = set(k for k in replace if k[0] in d['shadowed']) - used
    assert not stale, ('replacement without its field', sorted(stale))
    return '\n'.join(out) + '\n'


def impls(data, domain):
    d = DOMAINS[domain]
    import shared_writes
    rows = []
    for i in data['impls']:
        if i['unsafe'] and i['trait'] in ('Send', 'Sync') and i['file'] in d['files']:
            t = shared_writes.head(i['self'])
            if t in d['checked']:
                rows.append(dict(i, type=t))
    return rows


def assertion(impl, shadowed, drop=None):
    """The generic assertion for one impl; `drop` = (param, bound) removed."""
    ps = params('<' + impl['generics'] + '>')
    self_ty = rename(impl['self'], shadowed).replace("'_", "'a")
    if "'a" in self_ty and not any(p == "'a" for p, _ in ps):
        ps = [("'a", '')] + ps
    gen = []
    for p, b in ps:
        if drop and p == drop[0]:
            parts = [x for x in split_top(b, '+') if x != drop[1]]
            b = ' + '.join(parts)
        gen.append(p + (': ' + b if b else ''))
    where = (' ' + impl['where']) if impl['where'] else ''
    tag = '' if drop is None else '_without_%s_%s' % (drop[0], drop[1])
    return ('fn %s_%s_%d%s<%s>(_: &%s)%s { assert_%s::<%s>(); }' %
            (impl['trait'].lower(), impl['type'], impl['line'], tag, ', '.join(gen), self_ty, where,
             impl['trait'].lower(), self_ty))


def auto_bounds(impl):
    out = []
    for p, b in params('<' + impl['generics'] + '>'):
        for part in split_top(b, '+'):
            if part in ('Send', 'Sync'):
                out.append((p, part))
    return out


def library(root, out):
    lib = out / 'libjzap.rlib'
    r = subprocess.run(['rustc', '--edition=2024', '--crate-type=rlib', '--crate-name=jzap', '--cfg=feature="alloc"',
                        str(Path(root) / 'src/lib.rs'), '-o', str(lib)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-3000:]
    return lib


def compile_source(source, lib, out, name):
    path = out / (name + '.rs')
    path.write_text(source)
    r = subprocess.run(['rustc', '--edition=2024', '--crate-type=lib', '--crate-name=shadow', '--extern',
                        'jzap=' + str(lib), str(path), '-o', str(out / (name + '.rlib'))],
                       capture_output=True, text=True)
    return r.returncode == 0, r.stderr


def check_pins(data, domain):
    """Constructor signatures of the borrow readings and the access pins."""
    import shared_writes
    d = DOMAINS[domain]
    fns = [f for f in data['functions'] if f['file'] in d['files']]
    for (t, name), expected in d.get('constructors', {}).items():
        found = [f for f in fns if shared_writes.head(f['context']) == t and f['function'] == name]
        assert len(found) == 1, ('constructor of a borrow reading missing or duplicated', t, name)
        got = [re.sub(r'\s+', '', p['name'] + ':' + p['type']) for p in found[0]['params']]
        assert got == expected, ('constructor of a borrow reading changed', t, name, got)
    for (t, field), sub in d.get('access', {}).items():
        for f in fns:
            holders = {'self'} if shared_writes.head(f['context']) == t else set()
            holders |= {'param:' + p['name'] for p in f['params'] if shared_writes.head(p['type']) == t}
            texts = [r for w in f['writes'] for r in w['dest']]
            texts += [r for c in f['calls'] for a in (c['args'] + [c['receiver'] or []]) for r in a]
            texts += [r for b in f['bindings'] for r in b['roots']] + list(f['returns'])
            for c in f['calls']:
                if c['kind'] == 'struct':
                    texts += [r for rs in c['fields'].values() for r in rs]
            for r in texts:
                parts = r.split('.')
                for h in holders:
                    if parts[0] == h and len(parts) > 1 and parts[1] == field:
                        assert len(parts) > 2 and parts[2] == sub, \
                            ('access pin: %s.%s reached other than as .%s' % (t, field, sub), f['function'], r)
    return dict(constructors=len(d.get('constructors', {})), access=len(d.get('access', {})))


def check(root=ROOT, domain='hash', out=None, data=None, replace=None):
    d = DOMAINS[domain]
    data = data if data is not None else census(root, d['files'])
    pins = check_pins(data, domain)
    rows = impls(data, domain)
    assert rows, 'no unsafe impl Send/Sync in the domain'
    out = Path(out or (ROOT / 'target/verification/auto-trait-shadow' / domain))
    out.mkdir(parents=True, exist_ok=True)
    base = generate(data, domain, replace)
    lib = library(root, out)
    positive = base + '\n'.join(assertion(i, d['shadowed']) for i in rows) + '\n'
    ok, err = compile_source(positive, lib, out, 'positive')
    results = dict(domain=domain, impls=len(rows), positive=ok, shadow_sha256=hashlib.sha256(base.encode()).hexdigest(),
                   pins=pins, negatives=[], conservative=[])
    if not ok:
        results['error'] = err[-4000:]
        results['passes'] = False
        return results
    for i in rows:
        for p, b in auto_bounds(i):
            key = (i['type'], i['trait'], p, b)
            src = base + assertion(i, d['shadowed'], (p, b)) + '\n'
            compiled, err = compile_source(src, lib, out, 'negative_%s_%s_%d_%s_%s' % (i['type'], i['trait'], i['line'], p.strip("'"), b))
            row = dict(type=i['type'], trait=i['trait'], line=i['line'], param=p, bound=b, compiled=compiled)
            if key in d.get('conservative', {}):
                row['expected'] = 'compiles (conservative)'
                row['ok'] = compiled
                results['conservative'].append(row)
            else:
                row['expected'] = 'fails'
                row['ok'] = not compiled
                results['negatives'].append(row)
    results['passes'] = ok and all(r['ok'] for r in results['negatives'] + results['conservative'])
    return results


def _copy(root):
    import shutil
    tmp = Path(tempfile.mkdtemp(prefix='jzap-shadow-'))
    shutil.copytree(Path(root) / 'src', tmp / 'src')
    return tmp


def _edit(root, file, old, new):
    path = Path(root) / file
    text = path.read_text()
    assert text.count(old) == 1, ('control text not unique', file, old)
    path.write_text(text.replace(old, new))


def controls(domain='hash'):
    """Deliberate defects; each must be refused or make the check fail."""
    import shutil
    rows = []

    def expect(name, fn, refusal):
        try:
            r = fn()
        except AssertionError as e:
            ok = refusal in str(e)
            rows.append(dict(control=name, result='refused: ' + str(e)[:160], detected=ok))
            return
        rows.append(dict(control=name, result='passes=%s' % r.get('passes'), detected=not r.get('passes')))

    def on_copy(edits, dom=None, **kw):
        tmp = _copy(ROOT)
        try:
            for file, old, new in edits:
                _edit(tmp, file, old, new)
            return check(root=tmp, domain=dom or domain, out=tmp / 'out', **kw)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    if domain == 'owned':
        expect('owned-raw-pointer-field-without-reading',
               lambda: on_copy([('src/deque.rs', '    marker: PhantomData<T>,\n}\n',
                                 '    marker: PhantomData<T>,\n    spare: NonNull<T>,\n}\n')]),
               'raw pointer field without a reading')
        expect('owned-impl-bound-removed',
               lambda: on_copy([('src/vec.rs', 'unsafe impl<T: Sync, P: AllocationPolicy + Sync, L: LengthPolicy + Sync> Sync',
                                 'unsafe impl<T, P: AllocationPolicy + Sync, L: LengthPolicy + Sync> Sync')]), '')
        expect('owned-reading-changed-to-shared',
               lambda: on_copy([], replace={**OWNED_REPLACE, ('Vec', 'ptr'): ('&\'static [T]', 'shared', 'control')}), '')
        return rows

    expect('raw-pointer-field-without-reading',
           lambda: on_copy([('src/collections/hash_map/iter.rs', '    marker: PhantomData<&\'a (K, V)>,\n}',
                             '    marker: PhantomData<&\'a (K, V)>,\n    spare: NonNull<u8>,\n}')]),
           'raw pointer field without a reading')
    expect('impl-bound-removed',
           lambda: on_copy([('src/collections/hash_map.rs', 'unsafe impl<K: Send, V: Send, S: Send, P',
                             'unsafe impl<K: Send, V, S: Send, P')]), '')
    expect('reading-changed-to-exclusive',
           lambda: on_copy([], replace={**REPLACE, ('Iter', 'scan'): ("&'a mut RawTableShadow<K, V>", 'exclusive', 'control')}), '')
    expect('access-pin-hasher',
           lambda: on_copy([('src/collections/hash_map/iter.rs', '            source: &mut self.map.table,',
                             '            source: { let _ = &self.map.hasher; &mut self.map.table },')]),
           'access pin')
    expect('constructor-borrow-changed',
           lambda: on_copy([('src/collections/hash_map/iter.rs', '    pub(super) fn new(table: &\'a mut RawTable<K, V>) -> Self {',
                             '    pub(super) fn new(table: &\'a RawTable<K, V>) -> Self {')]),
           'constructor of a borrow reading changed')
    expect('stale-replacement',
           lambda: on_copy([], replace={**REPLACE, ('Iter', 'gone'): ('usize', 'index', 'control')}),
           'replacement without its field')
    saved = dict(CONSERVATIVE)
    try:
        CONSERVATIVE[('HashMap', 'Send', 'K', 'Send')] = 'control: a needed bound listed as conservative'
        expect('needed-bound-listed-conservative', lambda: on_copy([]), '')
    finally:
        CONSERVATIVE.clear()
        CONSERVATIVE.update(saved)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--domain', default='hash')
    parser.add_argument('--controls', action='store_true')
    args = parser.parse_args()
    r = check(domain=args.domain)
    if args.controls:
        r['controls'] = controls(args.domain)
        r['controls_detected'] = all(c['detected'] for c in r['controls'])
    out = ROOT / 'target/verification/auto-trait-shadow' / args.domain / 'summary.json'
    out.write_text(json.dumps(r, indent=1) + '\n')
    print(json.dumps({k: v for k, v in r.items() if k not in ('negatives', 'conservative')}, indent=1))
    print('negatives: %d, all fail to compile: %s; conservative: %d, all compile: %s' % (
        len(r.get('negatives', [])), all(x['ok'] for x in r.get('negatives', [])),
        len(r.get('conservative', [])), all(x['ok'] for x in r.get('conservative', []))))
    sys.exit(0 if r.get('passes') and r.get('controls_detected', True) else 1)


if __name__ == '__main__':
    main()
