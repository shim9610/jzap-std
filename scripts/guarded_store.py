#!/usr/bin/env python3
"""Rule D of issue #16 (approved by the owner on 2026-11-29): guarded-store.

docs/premise-proofs.md, "Guarded store", has the rule. A store of the owner
length inside a loop keeps the owner invariant `len <= cap` when the bound is
immutable (1), an admission that returns early unless `new_len <= cap`
dominates the loop (2), the store is the loop's last statement and publishes
`initialized_next(index, new_len)` with `index` read after the loop guard
`len() < new_len` (3), and the arithmetic of the two product kernels is
verified by Verus on the product source (4). Only the sites of `SITES` are
admitted (5).

`check(root, key, pin=True)` returns the accepted conditions or raises
AssertionError. With `pin=False` the whole-body hash is not compared, so that
the controls show the structural checks themselves detect each defect.

The parse is of the pinned comment-stripped source text, not of MIR; the
meaning of `?`, `while` and immutable bindings is the compiler item of the
fixed trust boundary.
"""
import argparse
import hashlib
import re
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRATCH = 'src/scratch.rs'
GEOMETRY = 'src/slice/geometry.rs'
COMPOSITION = 'tools/direct-verus/scratch-slice.rs'


def strip_comments(text):
    return re.sub(r'//[^\n]*', '', text)


def compact(text):
    return re.sub(r'\s+', '', text)


def block(text, start):
    opening = text.index('{', start)
    end, depth = opening + 1, 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[opening + 1:end - 1]


def statements(text, raw=False):
    """Top-level statements of a block body, each compacted: `;` at depth 0
    ends a statement; a block that closes at depth 0 ends a statement that
    opened with a keyword block (`if`, `while`, `loop`, `for`, `match`) or a
    bare block, unless `else` follows. Attributes stay with their statement."""
    text = re.sub(r'\s+', ' ', text).strip()
    assert '"' not in text and "'" not in text.replace("'_", ''), 'literal in a parsed body'
    out, current, depth = [], '', 0
    for i, c in enumerate(text):
        current += c
        if c in '([{':
            depth += 1
        elif c in ')]}':
            depth -= 1
            head = re.sub(r'^\s*(#\[[^\]]*\]\s*)*', '', current)
            if c == '}' and depth == 0 and re.match(r'(if|while|loop|for|match)\s|\{', head) \
                    and not text[i + 1:].lstrip().startswith('else'):
                out.append(current.strip() if raw else compact(current))
                current = ''
        elif c == ';' and depth == 0:
            out.append(current.strip() if raw else compact(current))
            current = ''
    if compact(current):
        out.append(current.strip() if raw else compact(current))
    return out


# The pinned table of rule D sites. Each entry names its owner site (the
# owner_closure.py key), the function and the exact texts the check requires.
SITES = {
    ('Scratch', 'write', SCRATCH, 'Scratch', 'try_resize_with_init', 'guard.owner.len=Checked::new(next)', 1): dict(
        head='pub fn try_resize_with_init<E>(',
        signature='pubfntry_resize_with_init<E>(&mutself,new_len:usize,mutinitialize:implFnMut(usize,&mutInitSlot<\'_,T>)->Result<(),E>,)->Result<(),InitError<E>>',
        body_sha256='264e74e4a5e8e658b5607bd10544f2133b5eb171e52350729ffff7668a011c62',
        admission='geometry::admitted_end(0,new_len,self.capacity()).ok_or(InitError::Storage(Error::Capacity))?;',
        guard='letguard=Rollback{owner:self,original,};',
        loop='whileguard.owner.len()<new_len{',
        index='letindex=guard.owner.len();',
        value='letnext=geometry::initialized_next(index,new_len);',
        store='guard.owner.len=Checked::new(next);',
        bound='new_len', owner_guard='guard', words=('len', 'storage')),
}
# (1) The bound getter and the length getter, whole definitions in src/scratch.rs.
GETTERS = ['pubfncapacity(&self)->usize{self.storage.len()}', 'pubfnlen(&self)->usize{self.len.get()}']
# Methods of the bound field that cannot replace or shorten it.
FIELD_METHODS = ('len', 'as_ptr', 'as_mut_ptr', 'get_mut', 'get_unchecked')
# (4) The kernel specifications and the maintained arithmetic, as compacted text.
KERNEL_SPECS = {
    'admitted_end': 'ensuresmatchout{Some(end)=>start<=capacity&&end<=capacity&&endasint==startasint+countasint,'
                    'None=>start>capacity||startasint+countasint>capacityasint,},',
    'initialized_next': 'requiresindex<_limit,ensuresout<=_limit,outasint==indexasint+1,',
}
STEP = ('#[cfg_attr(verus_keep_ghost,verus_verify)]#[cfg_attr(verus_keep_ghost,verus_spec(out=>requiresindex<new_len,'
        'ensuresmatchout{Some(next)=>nextasint==indexasint+1&&next<=new_len&&new_len<=cap,None=>new_len>cap,},))]'
        'pubfnguarded_store_step(new_len:usize,cap:usize,index:usize)->Option<usize>{'
        'matchgeometry::admitted_end(0,new_len,cap){Some(_)=>Some(geometry::initialized_next(index,new_len)),None=>None,}}')


def files(root):
    """The non-proof files that can name the private Scratch fields."""
    root = Path(root)
    return [SCRATCH] + sorted(str(p.relative_to(root)) for p in (root / 'src/scratch').rglob('*.rs')
                              if not p.name.endswith('proofs.rs'))


def check_bound(root, row):
    """(1) The bound field is written only by the one constructor literal."""
    root = Path(root)
    text = compact(strip_comments((root / SCRATCH).read_text()))
    for getter in GETTERS:
        assert text.count(getter) == 1, ('bound getter changed', getter)
    m = re.search(r'pubstructScratch<\'a,T>\{([^}]*)\}', text)
    assert m and m.group(1) == "storage:&'amut[MaybeUninit<T>],len:Checked<usize>,", ('owner fields changed', m and m.group(1))
    literals = 0
    for f in files(root):
        source = strip_comments((root / f).read_text())
        for target in re.findall(r'#\[path\s*=\s*"([^"]+)"\]', source):
            assert target.endswith('proofs.rs'), ('owner module includes another file', f, target)
        for m in re.finditer(r'\.\s*storage\b', source):
            rest = compact(source[m.end():m.end() + 40])
            method = re.match(r'\.(\w+)\(', rest)
            assert method and method.group(1) in FIELD_METHODS, ('bound field used outside the reviewed methods', f, rest[:30])
        c = compact(source)
        literals += c.count('Self{storage,len:Checked::new(0),}')
    assert literals == 1, ('the bound field has another constructor literal', literals)
    from caller_bindings import inventory
    out = Path(tempfile.mkdtemp(prefix='guarded-store-'))
    try:
        for r in inventory(root, out):
            if r['file'] not in files(root):
                continue
            if r['kind'] in ('write', 'compound_write'):
                target = compact(r['detail'].get('target', ''))
                assert target.lstrip('*').split('.')[-1] != 'storage', ('write of the bound field', r['file'], r['line'])
            if r['kind'] in ('field_borrow', 'field_pattern'):
                members = r['detail'].get('members', [r['detail'].get('member')])
                assert 'storage' not in members, ('borrow or binding of the bound field', r['file'], r['line'])
            if r['kind'] == 'field':
                ctor = compact(r['detail']['constructor'])
                context = compact(r.get('context', '')).split('<')[0]
                if compact(r['detail']['field']).split(':')[0] == 'storage' and (ctor == 'Scratch' or (ctor == 'Self' and context == 'Scratch')):
                    assert r['function'] == 'new', ('bound field set outside new', r['file'], r['line'])
    finally:
        shutil.rmtree(out, ignore_errors=True)
    return 'storage is set only by the literal of Scratch::new, read through len/as_ptr/as_mut_ptr/get_mut/get_unchecked, never written, borrowed or bound'


def check_flow(root, row, pin=True):
    """(2) and (3) on the structural parse of the pinned function body."""
    source = strip_comments((Path(root) / SCRATCH).read_text())
    assert source.count(row['head']) == 1, ('guarded function missing or duplicated', row['head'])
    start = source.index(row['head'])
    signature = compact(source[start:source.index('{', start)])
    assert signature == row['signature'], ('guarded function signature changed', signature)
    body = block(source, start)
    digest = hashlib.sha256(compact(body).encode()).hexdigest()
    if pin:
        assert digest == row['body_sha256'], ('guarded function body changed', digest)
    bound, guard = row['bound'], row['owner_guard']
    flat = compact(body)
    # The bound and the owner guard are never rebound, assigned or borrowed mutably.
    assert not re.search(r'(?<![\w.])let(mut)?' + bound + r'\b', flat), ('bound rebound', bound)
    assert not re.search(r'(?<![\w.])' + bound + r'(=(?!=)|[-+*/]=)', flat), ('bound assigned', bound)
    assert '&mut' + bound not in flat, ('bound borrowed mutably', bound)
    assert flat.count('let' + guard + '=') == 1 and 'letmut' + guard not in flat, ('owner guard rebound', guard)
    assert not re.search(r'(?<![\w.])\*?' + guard + r'(\.owner)?=(?!=)', flat), ('owner guard assigned', guard)
    assert not re.search(r'\*' + guard + r'\.owner=(?!=)', flat), ('owner replaced', guard)
    assert not re.search(r'mem::(swap|replace|take)\(', flat), ('whole-value exchange in the guarded function',)
    # The store is the only length write of the function.
    writes = re.findall(r'\.len(=(?!=)|[-+*/]=)', flat)
    assert len(writes) == 1 and flat.count(row['store']) == 1, ('the store is not the only length write', len(writes))
    top = statements(body)
    top_text = statements(body, raw=True)
    admissions = [i for i, s in enumerate(top) if s == row['admission']]
    loops = [i for i, s in enumerate(top) if re.sub(r'^(#\[[^\]]*\])*', '', s).startswith(row['loop'])]
    assert len(admissions) == 1, ('no dominating admission statement at the top level',)
    assert len(loops) == 1 and admissions[0] < loops[0], ('the admission does not precede the loop',)
    for s in top[:admissions[0]]:
        assert not re.search(r'(?<![\w])(while|loop|for)\b|\'\w+:|' + re.escape(row['store']), s), \
            ('a statement before the admission loops or stores', s[:60])
    assert row['guard'] in top[admissions[0] + 1:loops[0]], ('the owner guard is not bound between admission and loop',)
    assert all(row['store'] not in s for i, s in enumerate(top) if i != loops[0]), ('a store outside the loop',)
    loop = re.sub(r'^(#\[[^\]]*\])*', '', top[loops[0]])
    inner = statements(block(re.sub(r'^(#\[[^\]]*\]\s*)*', '', top_text[loops[0]]), 0))
    assert inner[:2] == [row['index'], row['value']], ('the loop does not read the index and the value first', inner[:2])
    assert inner[-1] == row['store'], ('the store is not the last statement of the loop', inner[-1][:60])
    for s in inner[2:-1]:
        assert not re.search(r'(?<![\w.])(index|next)=(?!=)|(?<![\w.])let(mut)?(index|next)\b|\.len=(?!=)', s), \
            ('the index or value is rebound in the loop', s[:60])
    return digest


def check_kernels(root):
    """(4) The pinned kernel specifications and the verified arithmetic."""
    import verify_direct_verus
    text = compact(strip_comments((Path(root) / GEOMETRY).read_text()))
    for name, spec in KERNEL_SPECS.items():
        m = re.search(r'verus_spec\(out=>((?:(?!verus_spec).)*?)\)\)\]#\[inline\]pub\(crate\)fn' + name + r'\(', text)
        assert m and m.group(1) == spec, ('kernel specification changed', name)
    composition = compact(strip_comments((Path(root) / COMPOSITION).read_text()))
    assert composition.count(STEP) == 1, 'guarded_store_step changed'
    target = verify_direct_verus.TARGETS['scratch-slice']
    assert target['entry'] == COMPOSITION and GEOMETRY in target['sources'] and target['minimum'] >= 10, \
        'the scratch-slice direct target no longer verifies the guarded-store arithmetic'
    return 'direct Verus target scratch-slice: admitted_end, initialized_next and guarded_store_step'


def check(root=ROOT, key=None, pin=True):
    """Accept one site of SITES or fail; returns the record of the five conditions."""
    assert key in SITES, ('guarded-store site not in the pinned table', key)
    row = SITES[key]
    return dict(bound=check_bound(root, row), body_sha256=check_flow(root, row, pin), kernels=check_kernels(root),
                scope='the pinned table of scripts/guarded_store.py')


KEY = next(iter(SITES))
# Controls: product or kernel changes in a disposable copy that the check must refuse.
CONTROLS = [
    ('admission-removed', SCRATCH, "        geometry::admitted_end(0, new_len, self.capacity())\n            .ok_or(InitError::Storage(Error::Capacity))?;\n", '',
     'no dominating admission'),
    ('admission-after-loop', SCRATCH, "        geometry::admitted_end(0, new_len, self.capacity())\n            .ok_or(InitError::Storage(Error::Capacity))?;\n        let original",
     '        let original', None),
    ('admission-ignored', SCRATCH, "        geometry::admitted_end(0, new_len, self.capacity())\n            .ok_or(InitError::Storage(Error::Capacity))?;\n",
     "        let _ = geometry::admitted_end(0, new_len, self.capacity())\n            .ok_or(InitError::Storage(Error::Capacity));\n", 'no dominating admission'),
    ('bound-rebound', SCRATCH, '            original,\n        };\n        while guard.owner.len() < new_len {',
     '            original,\n        };\n        let new_len = new_len.saturating_add(1);\n        while guard.owner.len() < new_len {', 'bound rebound'),
    ('value-plus-two', SCRATCH, '            guard.owner.len = Checked::new(next);',
     '            guard.owner.len = Checked::new(crate::arithmetic::bounded::wrapping_add(index, 2));', 'the store is not the only length write'),
    ('bound-field-write', SCRATCH, '        self.len = Checked::new(len);\n        if !mem::needs_drop::<T>() {',
     '        self.len = Checked::new(len);\n        self.storage = &mut [];\n        if !mem::needs_drop::<T>() {', 'bound field'),
    ('bound-field-shortened', SCRATCH, '        let index = self.len();\n        let Some(place) = self.storage.get_mut(index) else {',
     '        let index = self.len();\n        let _ = self.storage.split_off_first_mut();\n        let Some(place) = self.storage.get_mut(index) else {', 'bound field used outside'),
    ('second-store', SCRATCH, '            guard.owner.len = Checked::new(next);',
     '            guard.owner.len = Checked::new(next);\n            guard.owner.len = Checked::new(next);', 'the store is not the only length write'),
    ('changed-body', SCRATCH, '                .ok_or(InitError::Storage(Error::Bounds))?;', '                .ok_or(InitError::Storage(Error::Capacity))?;',
     'guarded function body changed'),
    ('kernel-spec', GEOMETRY, '    ensures out <= _limit, out as int == index as int + 1,', '    ensures out <= _limit + 1, out as int == index as int + 1,',
     'kernel specification changed'),
    ('step-changed', COMPOSITION, 'match geometry::admitted_end(0, new_len, cap) {', 'match geometry::admitted_end(0, index, cap) {',
     'guarded_store_step changed'),
]


def controls(root=ROOT):
    results = []
    for name, file, old, new, expected in CONTROLS:
        with tempfile.TemporaryDirectory(prefix='guarded-store-') as tmp:
            work = Path(tmp)
            shutil.copytree(Path(root) / 'src', work / 'src')
            shutil.copytree(Path(root) / 'tools/direct-verus', work / 'tools/direct-verus')
            path = work / file
            text = path.read_text()
            assert text.count(old) == 1, ('control anchor', name)
            if name == 'admission-after-loop':
                admission = "        geometry::admitted_end(0, new_len, self.capacity())\n            .ok_or(InitError::Storage(Error::Capacity))?;\n"
                text = text.replace(old, new).replace('        mem::forget(guard);\n        Ok(())\n    }\n    pub fn try_resize(',
                                                      '        mem::forget(guard);\n' + admission + '        Ok(())\n    }\n    pub fn try_resize(')
                expected = 'the admission does not precede the loop'
            else:
                text = text.replace(old, new)
            path.write_text(text)
            # Structural detection without the body hash, except the hash control itself.
            try:
                check(work, KEY, pin=(name == 'changed-body'))
                results.append(dict(name=name, detected=False))
            except AssertionError as error:
                results.append(dict(name=name, detected=expected in str(error), error=str(error)[:200]))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--controls', action='store_true')
    args = parser.parse_args()
    for key in SITES:
        print(key, check(ROOT, key))
    if args.controls:
        results = controls(ROOT)
        for r in results:
            print(f"control {r['name']}: {'detected' if r['detected'] else 'NOT DETECTED'}" + ('' if r['detected'] else ' ' + r.get('error', '')))
        assert all(r['detected'] for r in results), 'a guarded-store control was not detected'


if __name__ == '__main__':
    main()
