#!/usr/bin/env python3
"""Pin the determinism specification of `AllocationPolicy::budget`.

Issue #16, unit 2 (docs/premise-proofs.md, "Charge ownership: owner decisions
of 2026-11-30, third set", decision 1; rule "Pinned ownership induction" (c)).
Two calls of `budget` on one policy value name the same ledger: the same
`Accounting` variant with the same pointer (`core::ptr::eq`), with a ledger
transition and a `try_clone` of the policy between the calls. The fact is
proved by actual-Rust Kani harnesses on the real methods
(`budget::owned::proofs`, run by scripts/verify_budget_native.py).

The basis `instantiated-kani@method` admits exactly the two owning policies
(`OwnedBudget::budget`, `OwnedConcurrentBudget::budget`, both non-generic).
The simple policies (`Budget`, `Unmetered`, `ConcurrentBudget` and `&P`) get
the same fact from the other harnesses of the module; they are not
`instantiated-kani@method` rows.

This check requires:

- the real method bodies and the `ledger` getters equal to the pinned text,
  the field `inner` of each owning policy written only by the pinned
  constructor literals (`Self { inner }` in `try_new`, and `try_clone` of the
  same Rc/Arc), and the `Sealed` implementations of `AllocationPolicy` equal
  to the pinned list (the policy set is closed);
- the harness set and the assertion lines of each harness equal to the pinned
  ones, no `kani::assume` or `kani::any_where` in the proof module, and the
  pinned `kani::cover!` lines present (verify_budget_native.py requires every
  cover property of these harnesses satisfied).

It reads text only; the Kani run is recorded by the budget-native stage.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = 'src/budget/owned.rs'
PROOFS = 'src/budget/owned_proofs.rs'
POLICY = 'src/budget.rs'
CONCURRENT = 'src/budget/concurrent.rs'
HARNESS_MODULE = 'budget::owned::proofs'
TYPES = ('OwnedBudget', 'OwnedConcurrentBudget')
# The body-mutation control of verify_budget_native.py --mutations: the real
# OwnedBudget::budget returns Accounting::Unmetered and its harness fails.
CONTROL = 'owned-budget-changed'
CONTROL_ANCHOR = '        Accounting::Local(self.ledger())\n'
CONTROL_HARNESS = 'owned_budget_names_one_ledger_on_every_call'

# instantiated-kani@method admissions: (type, method) -> harness.
METHODS = {
    ('OwnedBudget', 'budget'): 'owned_budget_names_one_ledger_on_every_call',
    ('OwnedConcurrentBudget', 'budget'): 'owned_concurrent_budget_names_one_ledger_on_every_call',
}
# The simple policies: the same fact from Kani harnesses, not @method rows.
SIMPLE = {
    ('Budget', 'budget'): 'budget_and_unmetered_name_one_ledger_on_every_call',
    ('Unmetered', 'budget'): 'budget_and_unmetered_name_one_ledger_on_every_call',
    ('ConcurrentBudget', 'budget'): 'concurrent_budget_names_one_ledger_on_every_call',
    ('&P', 'budget'): 'reference_policies_name_one_ledger_on_every_call',
    ('&P (concurrent)', 'budget'): 'reference_concurrent_policies_name_one_ledger_on_every_call',
}
# The assertions of each harness (compared with whitespace removed), in order.
ASSERTIONS = {
    'owned_budget_names_one_ledger_on_every_call': [
        'assert!(matches!(first, Accounting::Local(a) if core::ptr::eq(a, policy.ledger())))',
        'assert!(matches!(second, Accounting::Local(b) if core::ptr::eq(b, policy.ledger())))'],
    'owned_concurrent_budget_names_one_ledger_on_every_call': [
        'assert!(matches!(first, Accounting::Concurrent(a) if core::ptr::eq(a, policy.ledger())))',
        'assert!(matches!(second, Accounting::Concurrent(b) if core::ptr::eq(b, policy.ledger())))'],
    'budget_and_unmetered_name_one_ledger_on_every_call': [
        'assert!(same(first, second))',
        'assert!(match policy { Budget::Limited(_) => matches!(second, Accounting::Local(b) if core::ptr::eq(b, &ledger)), '
        'Budget::Unmetered => matches!(second, Accounting::Unmetered), })',
        'assert!(matches!(first, Accounting::Unmetered) && matches!(second, Accounting::Unmetered))'],
    'concurrent_budget_names_one_ledger_on_every_call': [
        'assert!(same(first, second))',
        'assert!(matches!(second, Accounting::Concurrent(b) if core::ptr::eq(b, &ledger)))'],
    'reference_policies_name_one_ledger_on_every_call': [
        'assert!(same(first, second) && same(second, policy.budget()))',
        'assert!(same(first, second) && same(second, owned.budget()))'],
    'reference_concurrent_policies_name_one_ledger_on_every_call': [
        'assert!(same(first, second) && same(second, policy.budget()))',
        'assert!(same(first, second) && same(second, owned.budget()))'],
}
# Harnesses whose success path is reached only through a fallible
# construction: each has one kani::cover! that must be satisfied.
COVERED = ('owned_budget_names_one_ledger_on_every_call', 'owned_concurrent_budget_names_one_ledger_on_every_call',
           'reference_policies_name_one_ledger_on_every_call', 'reference_concurrent_policies_name_one_ledger_on_every_call')
# Helper functions of the proof module, compacted.
HELPERS = {
    'same': 'fnsame(a:Accounting<\'_>,b:Accounting<\'_>)->bool{match(a,b){(Accounting::Unmetered,Accounting::Unmetered)=>true,'
            '(Accounting::Local(x),Accounting::Local(y))=>core::ptr::eq(x,y),#[cfg(target_has_atomic="ptr")]'
            '(Accounting::Concurrent(x),Accounting::Concurrent(y))=>core::ptr::eq(x,y),_=>false,}}',
}
# The real methods, compacted.
REAL = {
    ('OwnedBudget', 'budget'): "#[inline]fnbudget(&self)->Accounting<'_>{Accounting::Local(self.ledger())}",
    ('OwnedConcurrentBudget', 'budget'): "#[inline]fnbudget(&self)->Accounting<'_>{Accounting::Concurrent(self.ledger())}",
    ('OwnedBudget', 'ledger'): '#[inline]pubfnledger(&self)->&MemoryBudget{self.inner.as_ref()}',
    ('OwnedConcurrentBudget', 'ledger'): '#[inline]pubfnledger(&self)->&ConcurrentMemoryBudget{self.inner.as_ref()}',
}
SIMPLE_REAL = {
    'impl<P:AllocationPolicy>AllocationPolicyfor&P{#[inline]fnbudget(&self)->Accounting<\'_>{P::budget(self)}}',
    "implAllocationPolicyforBudget<'_>{#[inline]fnbudget(&self)->Accounting<'_>{match*self{Budget::Limited(b)=>"
    "Accounting::Local(b),Budget::Unmetered=>Accounting::Unmetered,}}}",
    "implAllocationPolicyforUnmetered{#[inline]fnbudget(&self)->Accounting<'_>{Accounting::Unmetered}}",
    "implAllocationPolicyforConcurrentBudget<'_>{#[inline]fnbudget(&self)->Accounting<'_>{Accounting::Concurrent(self.0)}}",
}
SEALED = ("modsealed{pubtraitSealed{}implSealedforsuper::Budget<'_>{}implSealedforsuper::Unmetered{}"
          "#[cfg(feature=\"alloc\")]implSealedforsuper::OwnedBudget{}"
          "#[cfg(all(feature=\"alloc\",target_has_atomic=\"ptr\"))]implSealedforsuper::OwnedConcurrentBudget{}"
          "impl<P:super::AllocationPolicy>Sealedfor&P{}#[cfg(target_has_atomic=\"ptr\")]"
          "implSealedforsuper::ConcurrentBudget<'_>{}}")
# The writers of the field `inner`: the struct literals of the owning policies.
INNER_WRITERS = ['.map(|inner|Self{inner})', 'Ok(Self{inner:crate::rc::Rc::try_clone(&self.inner)?,})',
                 '.map(|inner|Self{inner})', 'Ok(Self{inner:crate::sync::Arc::try_clone(&self.inner)?,})']


def compact(text):
    return re.sub(r'\s+', '', text)


def strip_comments(text):
    return re.sub(r'//[^\n]*', '', text)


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


def impl_methods(text, owner):
    """method name -> compacted item (attributes included) of every `impl .. for owner` / `impl owner` block."""
    found = {}
    for m in re.finditer(r'(?m)^impl\b[^{]*\b' + owner + r'\s*\{', text):
        body = text[m.end() - 1:block_end(text, m.end() - 1)]
        for f in re.finditer(r'((?:#\[[^\]]*\]\s*)*)(?:pub(?:\([^)]*\))?\s+)?fn\s+(\w+)', body):
            start = f.start()
            item = body[start:block_end(body, body.index('{', f.end()))]
            found.setdefault(f.group(2), []).append(compact(item))
    return found


def assertions_of(body):
    """Each `assert!(..)` of a body, balanced, with whitespace removed."""
    out = []
    for m in re.finditer(r'assert!\(', body):
        depth, i = 0, m.end() - 1
        while True:
            depth += (body[i] == '(') - (body[i] == ')')
            i += 1
            if depth == 0:
                break
        out.append(compact(body[m.start():i]))
    return out


def harnesses(text):
    found = {}
    for m in re.finditer(r'#\[kani::proof\]\s*fn\s+(\w+)\(\)\s*\{', text):
        body = text[m.end() - 1:block_end(text, m.end() - 1)]
        found[m.group(1)] = body
    return found


def check(root=ROOT, assertions=None, real=None):
    root = Path(root)
    assertions = ASSERTIONS if assertions is None else assertions
    real = REAL if real is None else real
    source = strip_comments((root / SOURCE).read_text())
    for (owner, name), text in real.items():
        found = impl_methods(source, owner).get(name, [])
        assert found == [text], ('policy method changed', owner, name, found)
    assert compact(source).count('inner:') == 2 + 2, 'field inner declared or written outside the pinned sites'
    writers = re.findall(r'\.map\(\|inner\|Self\{inner\}\)|Ok\(Self\{inner:crate::(?:rc::Rc|sync::Arc)::try_clone\(&self\.inner\)\?,\}\)',
                         compact(source))
    assert writers == INNER_WRITERS, ('writers of the field inner changed', writers)
    assert not re.search(r'&mut(?:self)?\.?inner|inner\s*=[^=>]|mem::(?:swap|replace)', source), 'field inner lent or replaced'
    policy = compact(strip_comments((root / POLICY).read_text() + (root / CONCURRENT).read_text()))
    for text in SIMPLE_REAL:
        assert policy.count(text) == 1, ('simple policy method changed', text[:60])
    assert sum(compact(strip_comments(p.read_text())).count('AllocationPolicyfor') for p in (root / 'src').rglob('*.rs')) == 6, \
        'AllocationPolicy implementation set changed'
    m = re.search(r'modsealed\{.*?\}\}', compact(strip_comments((root / POLICY).read_text())))
    assert m and m.group(0) == SEALED, ('Sealed implementations changed', m and m.group(0))
    # `budget::sealed` is a private module: only src/budget.rs and the files of
    # its child modules (src/budget/**) can name it.
    budget_files = [root / POLICY, *sorted((root / 'src/budget').rglob('*.rs'))]
    assert sum(compact(strip_comments(p.read_text())).count('Sealedfor') for p in budget_files) == 6, \
        'a Sealed implementation outside the pinned list'
    proofs = strip_comments((root / PROOFS).read_text())
    assert 'kani::assume' not in proofs and 'any_where' not in proofs, 'a policy harness restricts its inputs'
    for name, text in HELPERS.items():
        m = re.search(r'\bfn\s+' + name + r'\(', proofs)
        assert m and compact(proofs[m.start():block_end(proofs, proofs.index('{', m.start()))]) == text, ('helper changed', name)
    found = harnesses(proofs)
    listed = set(METHODS.values()) | set(SIMPLE.values())
    assert set(found) == listed == set(assertions), ('policy harness set changed', sorted(found))
    for name, body in found.items():
        lines = assertions_of(body)
        assert lines == [compact(a) for a in assertions[name]], ('policy harness assertions changed', name, lines)
        covers = re.findall(r'kani::cover!', body)
        assert len(covers) == (1 if name in COVERED else 0), ('policy harness cover changed', name)
    return dict(source=SOURCE, proofs=PROOFS,
                harnesses=sorted(HARNESS_MODULE + '::' + h for h in set(METHODS.values())),
                simple_harnesses=sorted(HARNESS_MODULE + '::' + h for h in set(SIMPLE.values())),
                covered=sorted(HARNESS_MODULE + '::' + h for h in COVERED),
                clauses=[dict(operation=f'{t}::{m}', type=t, method=m, kani=[HARNESS_MODULE + '::' + h],
                              meaning='two calls on one value return the same Accounting variant with the same '
                                      'pointer, equal to ledger(), with a ledger transition and a try_clone between them')
                         for (t, m), h in METHODS.items()],
                simple=[dict(policy=t, kani=HARNESS_MODULE + '::' + h) for (t, _), h in SIMPLE.items()])


def harness_names():
    return sorted(HARNESS_MODULE + '::' + h for h in set(METHODS.values()) | set(SIMPLE.values()))


if __name__ == '__main__':
    import json
    print(json.dumps(check(), indent=1))
