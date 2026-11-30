#!/usr/bin/env python3
"""Pin the relaxed projection of the concurrent ledger word.

Issue #16, unit 2 (docs/premise-proofs.md, rule section, basis
`relaxed-projection`, approved by the owner on 2026-11-30). The concurrent
ledger `ConcurrentMemoryBudget` keeps one word, `used`, in the crate-private
wrapper `LedgerAtomic` (`src/budget/concurrent/ledger_atomic.rs`). In every real
build the wrapper is an `AtomicUsize` (the loom type under `jzap_loom`) with
exactly `new`, `load`, `compare_exchange` and `fetch_sub`, all `Relaxed`. In
the Verus build (`verus_keep_ghost`) it is a vstd `PAtomicUsize` in an
`AtomicInvariant`. The approved trusted fact is only: each `compare_exchange`
and `fetch_sub` on this one location is an atomic read-modify-write reading
its immediate predecessor in the location's modification order (true for
every ordering); `load` gets a weak specification related to no ghost state.

This check makes the projection fail closed:

- the real-build wrapper is the pinned text (whitespace removed): the struct,
  the two `new` forms (core and loom), `load`, `compare_exchange`, `fetch_sub`
  and the `Debug` body, every ordering `Ordering::Relaxed`, no other method;
- the Verus form has exactly these operations; `load` has no `ensures`; the
  `requires`/`ensures` of `new`, `compare_exchange` and `fetch_sub` and the
  invariant predicate equal the pinned text;
- condition (a), no data published through `used`: in
  `src/budget/concurrent.rs` the word is reached only through `self.used.load()`,
  `self.used.compare_exchange(` and `self.used.fetch_sub(` (and the two
  `LedgerAtomic::new(` constructors), and neither file names another atomic
  type, ordering or fence.
"""
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = 'src/budget/concurrent/ledger_atomic.rs'
USER = 'src/budget/concurrent.rs'
BASIS = 'relaxed-projection'
REAL_BUILD = {
    'struct': '#[cfg(not(verus_keep_ghost))]#[repr(transparent)]pub(super)structLedgerAtomic(AtomicUsize);',
    'impl': ('#[cfg(not(verus_keep_ghost))]implLedgerAtomic{'
             '#[cfg(not(jzap_loom))]#[inline]pub(super)constfnnew(value:usize)->Self{Self(AtomicUsize::new(value))}'
             '#[cfg(jzap_loom)]#[inline]pub(super)fnnew(value:usize)->Self{Self(AtomicUsize::new(value))}'
             '#[inline]pub(super)fnload(&self)->usize{self.0.load(Ordering::Relaxed)}'
             '#[inline]pub(super)fncompare_exchange(&self,current:usize,new:usize)->Result<usize,usize>'
             '{self.0.compare_exchange(current,new,Ordering::Relaxed,Ordering::Relaxed)}'
             '#[inline]pub(super)fnfetch_sub(&self,value:usize)->usize{self.0.fetch_sub(value,Ordering::Relaxed)}}'),
    'debug': ("#[cfg(not(verus_keep_ghost))]implfmt::DebugforLedgerAtomic{#[inline]"
              "fnfmt(&self,f:&mutfmt::Formatter<'_>)->fmt::Result{fmt::Debug::fmt(&self.0,f)}}"),
    'imports': ['#[cfg(all(not(verus_keep_ghost),not(jzap_loom)))]usecore::sync::atomic::{AtomicUsize,Ordering};',
                '#[cfg(all(not(verus_keep_ghost),jzap_loom))]useloom::sync::atomic::{AtomicUsize,Ordering};'],
}
# The Verus form: (requires, ensures) per operation, whitespace removed; None = no clause.
VERUS = {
    'new': ('value==0,', 'r.wf(),r.limit()==limit,'),
    'load': ('self.wf(),', None),
    'compare_exchange': ('self.wf(),current<=new,new<=self.limit(),old(token)@.is_none(),',
                         'matchr{Ok(v)=>v==current&&final(token)@.is_some()'
                         '&&self.token(final(token)@.unwrap(),(new-current)asusize),'
                         'Err(_)=>final(token)@.is_none(),},'),
    'fetch_sub': ('self.wf(),self.token(token@,value),', None),
}
PREDICATE = ('openspecfninv(k:LedgerKey,s:LedgerWord)->bool{s.perm.view().patomic==k.atomic&&s.tokens.id()==k.tokens'
             '&&s.tokens@.dom().finite()&&(forall|i:nat|s.tokens@.contains_key(i)==>i<s.next)'
             '&&s.perm.view().valueasnat==sum(s.tokens@)&&s.perm.view().value<=k.limit}')
USES = {'self.used.load()': 2, 'self.used.compare_exchange(': 1, 'self.used.fetch_sub(': 1,
        'LedgerAtomic::new(': 2}
FORBIDDEN = ('SeqCst', 'Acquire', 'Release', 'AcqRel', 'fence', 'compiler_fence', 'AtomicU', 'AtomicI',
             'AtomicBool', 'AtomicPtr', 'Ordering::')


def compact(text):
    return re.sub(r'\s+', '', text)


def strip_comments(text):
    text = re.sub(r'//[^\n]*', '', text)
    return re.sub(r'/\*.*?\*/', '', text, flags=re.S)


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
    assert text.count(needle) == 1, ('relaxed projection: expected exactly one', what, text.count(needle))
    return text.index(needle)


def real_build(text):
    found = {}
    at = once(text, '#[cfg(not(verus_keep_ghost))]\n#[repr(transparent)]', 'real-build struct')
    found['struct'] = compact(text[at:text.index(';', at) + 1])
    at = once(text, '#[cfg(not(verus_keep_ghost))]\nimpl LedgerAtomic {', 'real-build impl')
    found['impl'] = compact(strip_comments(text[at:block_end(text, text.index('{', at))]))
    at = once(text, '#[cfg(not(verus_keep_ghost))]\nimpl fmt::Debug for LedgerAtomic {', 'real-build Debug')
    found['debug'] = compact(strip_comments(text[at:block_end(text, text.index('{', at))]))
    found['imports'] = [compact(m.group(0)) for m in
                        re.finditer(r'#\[cfg\([^\n]*\)\]\nuse (?:core|loom)::sync::atomic::[^;]*;', text)]
    return found


def verus_form(text):
    at = once(text, '#[cfg(verus_keep_ghost)]\nverus! {', 'Verus form')
    block = text[at:block_end(text, text.index('{', at))]
    impl = once(block, 'impl LedgerAtomic {', 'Verus-form impl')
    body = block[impl:block_end(block, block.index('{', impl))]
    ops = {}
    for m in re.finditer(r'pub\(super\)\s*(?:const\s+)?fn\s+(\w+)', body):
        sig_end = re.compile(r'\n\s*\{\n').search(body, m.end()).start()
        sig = body[m.end():sig_end]
        req = re.search(r'\brequires\b(.*?)(?:\bensures\b|$)', sig, re.S)
        ens = re.search(r'\bensures\b(.*)$', sig, re.S)
        ops[m.group(1)] = (compact(req.group(1)) if req else None, compact(ens.group(1)) if ens else None)
    pred = once(block, 'open spec fn inv(', 'invariant predicate')
    predicate = compact(block[pred:block_end(block, block.index('{', pred))])
    return ops, predicate


def check(root=ROOT):
    root = Path(root)
    text = (root / SOURCE).read_text()
    real = real_build(text)
    assert real == REAL_BUILD, ('relaxed projection: real-build wrapper changed',
                                {k: v for k, v in real.items() if REAL_BUILD.get(k) != v})
    code = compact(strip_comments(text))
    real_impl = REAL_BUILD['impl']
    assert real_impl.count('Ordering::') == real_impl.count('Ordering::Relaxed') == 4, 'an ordering other than Relaxed'
    ops, predicate = verus_form(text)
    assert ops == VERUS, ('relaxed projection: Verus-form operations or specifications changed', ops)
    assert ops['load'][1] is None, 'load must have no postcondition (related to no ghost state)'
    assert predicate == PREDICATE, ('relaxed projection: ledger predicate changed', predicate)
    for word in ('external_body', 'assume_specification', 'admit(', 'assume(', 'assume_new', 'external_fn'):
        assert word not in text, ('relaxed projection may not hold', word)
    user = (root / USER).read_text()
    plain = strip_comments(user)
    # Specification code (the verus! blocks) is not executed; only exec code counts.
    while '#[cfg(verus_keep_ghost)]\nverus! {' in plain:
        at = plain.index('#[cfg(verus_keep_ghost)]\nverus! {')
        plain = plain[:at] + plain[block_end(plain, plain.index('{', at)):]
    for needle, count in USES.items():
        assert plain.count(needle) == count, ('access to the ledger word changed', needle, plain.count(needle))
    assert plain.count('self.used.') == USES['self.used.load()'] + USES['self.used.compare_exchange('] + \
        USES['self.used.fetch_sub('], 'another access to the ledger word'
    assert len(re.findall(r'\.used\b(?!\s*\()', plain)) == plain.count('self.used.'), 'the ledger word is reached otherwise'
    for word in FORBIDDEN:
        assert word not in plain, ('the concurrent ledger names another atomic or ordering', word)
    verus_part = code[code.index('#[cfg(verus_keep_ghost)]verus!{'):]
    for word in FORBIDDEN[:6]:
        assert word not in verus_part, ('ordering in the Verus form', word)
    return dict(source=SOURCE, basis=BASIS, real_build_sha256=hashlib.sha256(''.join(
        str(v) for v in REAL_BUILD.values()).encode()).hexdigest(),
                operations=sorted(VERUS), load_postcondition=None,
                trusted='for the single location ConcurrentMemoryBudget::used, each compare_exchange and fetch_sub '
                        '(Relaxed) is an atomic RMW reading its immediate predecessor in that location\'s '
                        'modification order; load is related to no ghost state',
                conditions=['no data is published through used', 'the load result is related to no ghost state'])


if __name__ == '__main__':
    import json
    print(json.dumps(check(), indent=1))
