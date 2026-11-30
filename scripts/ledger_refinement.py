#!/usr/bin/env python3
"""Pin the owner-credit refinement of the local ledger.

Issue #16, unit 2 (docs/premise-proofs.md, "Owner-credit refinement").
The direct Verus target `ledger-refinement` (tools/direct-verus/ledger-refinement.rs,
run by scripts/verify_direct_verus.py over src/lib.rs under --no-cheating)
includes the model ledger (tools/direct-verus/budget-ledger.rs) and the
projection (tools/memory-proof/owner-credit.verus.rs) unchanged, maps the
ghost of the real `MemoryBudget` to the model `Ledger` (`abs`), proves for
each product ledger step that the model transition applied to abs(pre)
equals abs(post), and proves the `requires`/`ensures` of the four credit
contracts for real product calls.

This check (text only; the solver run is the target) requires:

- the composition includes the two model files by path (no copy) and holds no
  `assume`, `admit`, `external_body`, `external`, `assume_new` or
  `assume_specification`;
- for each contract of CONTRACTS, the spec predicates `<name>_requires` and
  `<name>_ensures` of the composition are the projection's `requires` and
  `ensures` clauses, joined by `&&` (a clause with an implication in
  parentheses), compared with whitespace removed; their parameters are the
  contract's parameters (and `r` for the result);
- each theorem function of THEOREMS states both predicates of its contract in
  its `ensures`, and each step function of STEPS calls the real product
  method and its model transition.

`--controls` runs the multi-edit control: the commit ghost of the product
before this refinement (a fresh charge key, ensures without the map shape)
still verifies as `local-budget` but fails `ledger-refinement`.
"""
import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPOSITION = 'tools/direct-verus/ledger-refinement.rs'
PROJECTION = 'tools/memory-proof/owner-credit.verus.rs'
INCLUDES = ['include!("budget-ledger.rs");', 'include!("../memory-proof/owner-credit.verus.rs");']
CONTRACTS = ('allocation_credit', 'reallocation_credit', 'transferred_credit', 'released_credit')
THEOREMS = {
    'product_allocation_credit': 'allocation_credit',
    'product_reallocation_credit': 'reallocation_credit',
    'product_transferred_credit': 'transferred_credit',
    'product_released_credit': 'released_credit',
    'refined_charge_drop': 'released_credit',
}
# step function -> (product call, model transition)
STEPS = {
    'refined_reserve': ('budget.reserve(', 'ledger_reserve('),
    'refined_commit': ('res.commit(', 'ledger_commit('),
    'refined_cancel': ('res.drop_model(', 'ledger_cancel('),
    'refined_release': ('budget.release(', 'ledger_release('),
    'refined_charge_drop': ('charge.drop_model(', 'ledger_release('),
}
FORBIDDEN = re.compile(r'\b(assume|admit|external_body|external|assume_new|assume_specification)\b')
MARKER = 'ledger-refinement:checked'
TARGET = 'ledger-refinement'


def compact(text):
    return re.sub(r'\s+', '', text)


def strip_comments(text):
    return re.sub(r'//[^\n]*', '', text)


def split_top(text, sep=','):
    """Split at top-level separators (outside (), [], {})."""
    out, depth, cur = [], 0, ''
    for ch in text:
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
        if ch == sep and depth == 0:
            out.append(cur)
            cur = ''
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return [c.strip() for c in out if c.strip()]


def contract(text, name):
    """(parameter names, requires clauses, ensures clauses) of a projection proof fn."""
    m = re.search(r'proof fn ' + name + r'\(([^)]*)\)\s*(?:->\s*\(r:.*?\)\)?\s*)?requires(.*?)ensures(.*?)\{', text, re.S)
    assert m, ('projection contract not found', name)
    params = [p.split(':')[0].strip() for p in split_top(m.group(1))]
    return params, split_top(m.group(2)), split_top(m.group(3))


def joined(clauses):
    return '&&'.join('(' + compact(c) + ')' if '==>' in c else compact(c) for c in clauses)


def predicate(text, name):
    """(parameter names, compacted body) of a spec fn of the composition."""
    m = re.search(r'spec fn ' + name + r'\((.*?)\)\s*->\s*bool\s*\{', text, re.S)
    assert m, ('refinement predicate not found', name)
    start = m.end()
    depth, i = 1, start
    while depth:
        depth += {'{': 1, '}': -1}.get(text[i], 0)
        i += 1
    params = [p.split(':')[0].strip() for p in split_top(m.group(1))]
    return params, compact(text[start:i - 1])


def function(text, name):
    """Header (signature, requires, ensures) and body of a fn of the composition."""
    m = re.search(r'\bfn ' + name + r'\b', text)
    assert m, ('refinement function not found', name)
    head_end = re.compile(r'\n\{').search(text, m.end())
    assert head_end, ('refinement function body not found', name)
    depth, i = 1, head_end.end()
    while depth:
        depth += {'{': 1, '}': -1}.get(text[i], 0)
        i += 1
    return text[m.start():head_end.start()], text[head_end.end():i - 1]


def check(root=ROOT):
    root = Path(root)
    raw = (root / COMPOSITION).read_text()
    source = strip_comments(raw)
    projection = strip_comments((root / PROJECTION).read_text())
    for line in INCLUDES:
        assert source.count(line) == 1, ('model file not included by path', line)
    hit = FORBIDDEN.search(source)
    assert hit is None, ('trusted construct in the refinement', hit.group(0) if hit else None)
    assert 'verus!' in source and source.count('ghost struct Ledger') == 0, 'model ledger copied into the refinement'
    rows = []
    for name in CONTRACTS:
        params, requires, ensures = contract(projection, name)
        rp, rbody = predicate(source, name + '_requires')
        ep, ebody = predicate(source, name + '_ensures')
        assert rbody == joined(requires), ('requires predicate differs from the projection', name)
        assert ebody == joined(ensures), ('ensures predicate differs from the projection', name)
        assert all(p in params for p in rp), ('requires predicate parameter not of the contract', name, rp)
        assert all(p in params for p in ep[:-1]) and ep[-1] == 'r', ('ensures predicate parameters', name, ep)
        assert rp == [p for p in params if p in rp] and ep[:-1] == [p for p in params if p in ep[:-1]], \
            ('predicate parameters out of the contract order', name)
        rows.append(dict(contract=name, requires=len(requires), ensures=len(ensures)))
    for fn, name in THEOREMS.items():
        head, _ = function(source, fn)
        ens = head.split('ensures', 1)
        assert len(ens) == 2, ('theorem without ensures', fn)
        assert name + '_requires(' in ens[1] and name + '_ensures(' in ens[1], ('theorem does not state its contract', fn)
    for fn, (call, model) in STEPS.items():
        _, body = function(source, fn)
        assert body.count(call) == 1, ('step does not call the product method once', fn, call)
        assert model in body and 'determined(' in body, ('step does not compare with its model transition', fn)
    return dict(composition=COMPOSITION, projection=PROJECTION, contracts=rows,
                theorems=sorted(THEOREMS), steps=sorted(STEPS), status='pass')


# The control of --controls: the product commit before this refinement.
COMMIT_NEW_PROOF = ('            let tracked t = g.borrow_mut().commit_pending(token.get(), bytes);\n'
                    '            *charge_token.borrow_mut() = Some(t);')
COMMIT_OLD_PROOF = ('            g.borrow_mut().remove_pending(token.get(), bytes);\n'
                    '            let tracked t = g.borrow_mut().add_charge(bytes);\n'
                    '            *charge_token.borrow_mut() = Some(t);')
COMMIT_NEW_ENSURES = ('            final(charge_token)@.unwrap().key() == token@.key(),\n'
                      '            final(g)@.pending@ == old(g)@.pending@.remove(token@.key()),\n'
                      '            final(g)@.charged@ == old(g)@.charged@.insert(token@.key(), self.spec_bytes()),\n')
COMMIT_OLD_ENSURES = '            final(g)@.pending@ == old(g)@.pending@.remove(token@.key()),\n'


def controls(root=ROOT, out=None):
    import verify_direct_verus as vdv
    out = Path(out or ROOT / 'target/verification/ledger-refinement/controls')
    out.mkdir(parents=True, exist_ok=True)
    binary = vdv.executable()
    rows = []
    with tempfile.TemporaryDirectory(prefix='jzap-ledger-refinement-') as tmp:
        work = Path(tmp)
        shutil.copytree(Path(root) / 'src', work / 'src')
        shutil.copytree(Path(root) / 'tools/direct-verus', work / 'tools/direct-verus')
        shutil.copytree(Path(root) / 'tools/memory-proof', work / 'tools/memory-proof')
        path = work / 'src/budget.rs'
        text = path.read_text()
        for old, new in ((COMMIT_NEW_PROOF, COMMIT_OLD_PROOF), (COMMIT_NEW_ENSURES, COMMIT_OLD_ENSURES)):
            assert text.count(old) == 1, ('control anchor requires review', old)
            text = text.replace(old, new)
        path.write_text(text)
        product = vdv.run_target(work, out / 'commit-fresh-key' / 'local-budget', 'local-budget', binary)
        refinement = vdv.run_target(work, out / 'commit-fresh-key' / TARGET, TARGET, binary, True)
        log = Path(refinement['stderr']).read_text()
        where = re.findall(r'^error: [^\n]*\n\s*--> ([^:\n]+):', log, re.M)
        assert where and all(w.endswith(COMPOSITION) for w in where), ('control failed outside the refinement', where)
        rows.append(dict(name='commit-fresh-key', detected=True,
                         product_target=dict(target='local-budget', verified=product['verification']['verified'],
                                             errors=product['verification']['errors']),
                         refinement_target=dict(target=TARGET, errors=refinement['verification']['errors'])))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--controls', action='store_true')
    parser.add_argument('--output', type=Path, default=ROOT / 'target/verification/ledger-refinement')
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / 'scripts'))
    report = check()
    if args.controls:
        report['controls'] = controls(out=args.output / 'controls')
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'summary.json').write_text(json.dumps(report, indent=2) + '\n')
    print('ledger refinement pins: pass (%d contracts, %d steps)' % (len(report['contracts']), len(report['steps'])))
    for row in report.get('controls', []):
        print('control %s: local-budget passes (%d), ledger-refinement fails (%d errors)'
              % (row['name'], row['product_target']['verified'], row['refinement_target']['errors']))


if __name__ == '__main__':
    main()
