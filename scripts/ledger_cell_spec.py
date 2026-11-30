#!/usr/bin/env python3
"""Pin the one specification of `LedgerCell` that its two cfg forms share.

Issue #16, unit 2 (docs/premise-proofs.md, "LedgerCell: real-build form").
`src/budget/ledger_cell.rs` has a real-build form (`Cell<usize>`, compiled in
every build without `verus_keep_ghost`) and a Verus form (`PCell<usize>` with a
ghost ledger, compiled only under `verus_keep_ghost`). The ledger proof
(direct target `local-budget`) uses the Verus form's `requires`/`ensures`. The
real-build form is proved by actual-Rust Kani harnesses over every machine word
(`budget::ledger_cell::proofs`, run by scripts/verify_budget_native.py).

This check binds the two: for each operation it requires

- the Verus form's `requires` and `ensures` text, and the text of every ghost
  definition they use (`src/budget/ledger_ghost.rs`), equal to the pinned text;
- the assertions of the Kani harness for that operation equal to the pinned
  assertions (a weakened or removed assertion fails), every input of the
  harness a `kani::any()` with no `kani::assume` (the whole word range);
- the real-build bodies (`new`, `get`, `set`, `Debug::fmt`) and the struct
  declaration equal to the pinned text;
- the postcondition of the auxiliary VeriFast specification of each method
  (`tools/verifast/proofs/budget/verified/budget/ledger_cell.rs`, supplementary
  evidence, not the basis) equal to the pinned line.

The pairing of each Verus clause with its Kani assertions is the reviewed
correspondence recorded in CLAUSES; this check makes it fail closed when either
side changes. It reads text only; the Kani run itself is recorded by the
budget-native stage.
"""
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = 'src/budget/ledger_cell.rs'
VERIFAST = 'tools/verifast/proofs/budget/verified/budget/ledger_cell.rs'
GHOST = 'src/budget/ledger_ghost.rs'
HARNESS_MODULE = 'budget::ledger_cell::proofs'
# The type of the rows and the body-mutation control of the real-build form
# (scripts/verify_budget_native.py --mutations: `get` returns `self.0.get() ^ 1`
# and ledger_cell_new_holds_every_word fails). The basis instantiated-kani@method
# (scripts/premise_status.py) needs this control detected.
TYPE = 'LedgerCell'
CONTROL = 'ledger-cell-get-changed'

# One shared clause per operation: the Verus form's specification (whitespace
# removed), the ghost definitions it names, and the Kani assertions of the
# real-build form that state the same clause for every machine word.
CLAUSES = {
    'new': dict(
        meaning='new(v) holds v',
        verus_requires='old(opening)@.second.is_none(),',
        verus_ensures='final(opening)@.added(old(opening)@,r.id(),value),',
        ghost=('added',),
        kani={'ledger_cell_new_holds_every_word': ['assert!(cell.get() == value);']},
        verifast='//@ ens std::cell::Cell_value(result.0) == value;'),
    'get': dict(
        meaning='get returns the value held and does not change it',
        verus_requires='g@.word(self.id()),',
        verus_ensures='r==g@.value_of(self.id()),',
        ghost=('word', 'value_of'),
        kani={'ledger_cell_get_reads_without_writing': ['assert!(first == value && cell.get() == value);']},
        verifast='//@ ens [f](*ref_origin(self) |-> c) &*& result == std::cell::Cell_value(c.0);'),
    'set': dict(
        meaning='after set(v) the cell holds v; no other cell changes',
        verus_requires='old(g)@.word(self.id()),',
        verus_ensures='final(g)@.updated(old(g)@,self.id(),value),',
        ghost=('updated', 'word', 'value_of'),
        kani={'ledger_cell_set_stores_every_word_and_leaves_other_cells':
              ['assert!(cell.get() == stored && other.get() == other_value);']},
        verifast='//@ ens (*ref_origin(self)).0 |-> ?c1 &*& std::cell::Cell_value(c1) == value;'),
    'fmt': dict(
        meaning='Debug::fmt reads the word and does not change it (real build only; the Verus form '
                'prints a fixed name and is not compiled in any real build)',
        verus_requires=None, verus_ensures=None, ghost=(),
        kani={'ledger_cell_debug_reads_without_writing': ['assert!(cell.get() == value);']},
        verifast=None),
}
# sha256 of each ghost definition (from `pub open spec fn NAME` to its closing brace).
GHOST_PINS = {
    'added': 'c0bd4ba89e329b98d820449cbb65bd01a7ca0f8245cb3b2b9986967d15fb28c5',
    'word': '81c2fce68e99b7e073a3aa3a0a39fb3e3f0a4b010775d7d9095f1f3f821615c6',
    'value_of': '38dd983fc948a0e409c61571e69e1fe77f24e624ecab53a6d0198545bc0eb20c',
    'updated': '0e492d817a38c4d9337061f97c7a339b13b35db8c453707da2ca151eb0129213',
}
# The real-build form, whitespace removed.
REAL_BUILD = {
    'struct': '#[cfg(not(verus_keep_ghost))]#[repr(transparent)]pub(super)structLedgerCell(Cell<usize>);',
    'new': '#[inline]pub(super)constfnnew(value:usize)->Self{Self(Cell::new(value))}',
    'get': '#[inline]pub(super)fnget(&self)->usize{self.0.get()}',
    'set': '#[inline]pub(super)fnset(&self,value:usize){self.0.set(value)}',
    'fmt': "#[inline]fnfmt(&self,f:&mutfmt::Formatter<'_>)->fmt::Result{fmt::Debug::fmt(&self.0,f)}",
}


def compact(text):
    return re.sub(r'\s+', '', text)


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def block_end(text, start):
    depth = 0
    for i in range(start, len(text)):
        if text[i] == '{':
            depth += 1
        elif text[i] == '}':
            depth -= 1
            if depth == 0:
                return i + 1
    raise AssertionError('unbalanced block')


def once(text, needle, what):
    assert text.count(needle) == 1, ('LedgerCell spec: expected exactly one', what, text.count(needle))
    return text.index(needle)


def real_build(text):
    """The real-build struct, inherent methods and Debug body, whitespace removed."""
    found = {}
    at = once(text, '#[cfg(not(verus_keep_ghost))]\n#[repr(transparent)]', 'real-build struct')
    found['struct'] = compact(text[at:text.index(';', at) + 1])
    impl = once(text, '#[cfg(not(verus_keep_ghost))]\nimpl LedgerCell {', 'real-build impl')
    body = text[impl:block_end(text, text.index('{', impl))]
    for name in ('new', 'get', 'set'):
        head = re.search(r'#\[inline\]\s*pub\(super\)\s*(?:const\s+)?fn\s+' + name + r'\b', body)
        assert head, ('real-build method missing', name)
        found[name] = compact(body[head.start():block_end(body, body.index('{', head.start()))])
    assert compact(body).count('fn') == 3, 'real-build impl holds more than new, get and set'
    debug = once(text, '#[cfg(not(verus_keep_ghost))]\nimpl fmt::Debug for LedgerCell {', 'real-build Debug')
    block = text[debug:block_end(text, text.index('{', debug))]
    head = block.index('#[inline]')
    found['fmt'] = compact(block[head:block_end(block, block.index('{', block.index('fn fmt')))])
    return found


def verus_specs(text):
    """requires/ensures of the Verus form's new, get and set."""
    at = once(text, '#[cfg(verus_keep_ghost)]\nverus! {\npub(super) struct LedgerCell(PCell<usize>);', 'Verus form')
    block = text[at:]
    specs = {}
    for name in ('new', 'get', 'set'):
        head = re.search(r'pub\(super\)\s*(?:const\s+)?fn\s+' + name + r'\b', block)
        assert head, ('Verus-form method missing', name)
        sig = block[head.start():block.index('{', block.index(')', head.start()))]
        m = re.search(r'\brequires\b(.*?)\bensures\b(.*)$', sig, re.S)
        assert m, ('Verus-form method without requires/ensures', name)
        specs[name] = (compact(m.group(1)), compact(m.group(2)))
    return specs


def ghost_definitions(text):
    out = {}
    for name in GHOST_PINS:
        m = list(re.finditer(r'pub open spec fn ' + name + r'\(', text))
        assert len(m) == 1, ('ghost definition missing or duplicated', name, len(m))
        start = m[0].start()
        out[name] = text[start:block_end(text, text.index('{', start))]
    return out


def harnesses(text):
    """Kani harness name -> (body, assertion lines) of the real-build proofs module."""
    at = once(text, '#[cfg(all(kani, not(verus_keep_ghost)))]\nmod proofs {', 'Kani proofs module')
    module = text[at:block_end(text, text.index('{', at))]
    found = {}
    for m in re.finditer(r'#\[kani::proof\]\s*fn\s+(\w+)\(\)\s*\{', module):
        body = module[m.end() - 1:block_end(module, m.end() - 1)]
        found[m.group(1)] = (body, [line.strip() for line in body.splitlines() if 'assert' in line])
    return module, found


def check(root=ROOT, clauses=None, ghost_pins=None, real=None):
    clauses = CLAUSES if clauses is None else clauses
    ghost_pins = GHOST_PINS if ghost_pins is None else ghost_pins
    real = REAL_BUILD if real is None else real
    text = (Path(root) / SOURCE).read_text()
    ghost_text = (Path(root) / GHOST).read_text()
    assert real_build(text) == real, ('LedgerCell real-build form changed', real_build(text))
    specs = verus_specs(text)
    definitions = ghost_definitions(ghost_text)
    for name, pin in ghost_pins.items():
        assert sha(definitions[name]) == pin, ('ghost definition changed', name, sha(definitions[name]))
    module, found = harnesses(text)
    assert 'kani::assume' not in module, 'a LedgerCell harness restricts its inputs'
    listed = {h for clause in clauses.values() for h in clause['kani']}
    assert set(found) == listed, ('LedgerCell harness set changed', sorted(found))
    verifast = (Path(root) / VERIFAST).read_text() if (Path(root) / VERIFAST).exists() else None
    rows = []
    for op, clause in clauses.items():
        if clause.get('verifast') is not None:
            assert verifast is not None, 'VeriFast LedgerCell specification missing'
            head = re.search(r'unsafe\s+fn\s+' + op + r'\b|const\s+fn\s+' + op + r'\b', verifast)
            assert head, ('VeriFast LedgerCell method missing', op)
            ens = [l.strip() for l in verifast[head.end():verifast.index('{', head.end())].splitlines()
                   if l.strip().startswith('//@ ens')]
            assert ens == [clause['verifast']], ('VeriFast LedgerCell postcondition changed', op, ens)
        if clause['verus_ensures'] is not None:
            assert specs[op] == (clause['verus_requires'], clause['verus_ensures']), \
                ('Verus-form specification changed', op, specs[op])
        for name in clause['ghost']:
            assert name in ghost_pins, ('unpinned ghost definition', op, name)
        for harness, assertions in clause['kani'].items():
            body, lines = found[harness]
            assert lines == assertions, ('Kani assertions changed', harness, lines)
            for binding in re.findall(r'let\s+(\w+)\s*:\s*usize\s*=\s*([^;]+);', body):
                assert compact(binding[1]) == 'kani::any()', ('harness input is not a whole word', harness, binding)
        rows.append(dict(operation=op, meaning=clause['meaning'],
                         verus=None if clause['verus_ensures'] is None else dict(requires=clause['verus_requires'],
                                                                              ensures=clause['verus_ensures'],
                                                                              ghost=list(clause['ghost'])),
                         kani=[HARNESS_MODULE + '::' + h for h in clause['kani']]))
    return dict(source=SOURCE, clauses=rows,
                harnesses=sorted(HARNESS_MODULE + '::' + h for h in listed),
                ghost_sha256={name: sha(definitions[name]) for name in ghost_pins})


def harness_names():
    return sorted(HARNESS_MODULE + '::' + h for clause in CLAUSES.values() for h in clause['kani'])


if __name__ == '__main__':
    import json
    print(json.dumps(check(), indent=1))
