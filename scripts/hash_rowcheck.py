#!/usr/bin/env python3
"""Per-row checker of the hash basis `model-projection@kani-k46` (issue #16 unit 5).

Owner decisions `be2bd7f` (local-plus-model direction) and `d2be10c` (the basis
is closed as a follow-up, not as completion). This checker decides, row by row,
whether a stated hash-table row meets every condition of the basis. `run`
returns one token per granted row; `premise_status.disposition` gives the basis
only to a row whose token is in the verified set. A granted row leaves
`premise-stated-not-proved` but still BLOCKS completion: the certificate lists
it in the separate "follow-up" group and never adds it to a proved or
completed count. Rows count only after the coordinator's verification.

Limit of `d2be10c`: a row in `IntoIter::fold` (Kani covers tables of at most
2^4 buckets there) or in `Drain::fold` does not take the basis (`LIMITED`).

A stated row would move only when all of these hold:

1. Mapping. Its contract is in `CONTRACTS` with model functions (and Kani
   harnesses where the row is a single-slot writer or a retire step), and is
   not marked as staying.
2. Model. Each listed model function is in the verified loop model
   (`tools/direct-verus/hash-table-model.rs`) or the I3 model
   (`tools/memory-proof/hash-map.verus.rs`).
3. Kani. Each listed harness passed in the receipt of
   `hash_slot_trial.py --controls`, and every product control there was
   detected.
4. Projection. The product function holding the row is a pinned body of
   `hash_local.PROJECTION` or `hash_local.WRITER_BODIES`, and
   `hash_local.check_projection()` and `check_writers()` pass on the
   current source.
5. Receipts. `hash_local.py --verus --controls` succeeded (every model and
   text control detected), and `verify_hash_map.py --kani --mutations` passed
   (the I3 model and its controls).

Each row that would move is printed with the basis, the label of `d2be10c`,
and the Kani bound of its harnesses.
"""
import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

BASIS = 'model-projection@kani-k46'
LABEL = ('relies on a reviewed projection; Kani covers tables of at most 2^46 buckets, not 2^47 or more; '
         'the model covers every size')
# Owner decision d2be10c: rows in these functions stay stated until they are covered.
LIMITED = {
    ('src/collections/hash_map/iter.rs', 'IntoIter', 'fold'):
        'owner decision d2be10c: IntoIter::fold is covered by Kani only for tables of at most 2^4 buckets',
    ('src/collections/hash_map/iter.rs', 'Drain', 'fold'):
        'owner decision d2be10c: a row relying on Drain::fold does not take the basis',
}
T = 'trial_'
RT = 'retire_'
# contract -> dict(model=[...], kani={function: [harnesses]} or [], stays=reason or None)
CONTRACTS = {
    'hash_allocate_caller': dict(model=['hash_allocate_pairing_caller', 'buckets_for', 'allocated_shape'], kani=[]),
    'hash_allocation_caller': dict(model=['hash_allocate_pairing_caller', 'paired_table_valid', 'allocated_shape'], kani=[]),
    'hash_auto_trait_owner': dict(model=[], kani=[],
                                  stays='auto-trait rows need the owner condition (O); the hash types have no owner closure'),
    'hash_clear_run_caller': dict(model=['clear_run', 'set_control'], kani=[]),
    'hash_clone_caller': dict(model=['try_clone'], kani=[]),
    'hash_erase_caller': dict(model=['erase_keeps_table', 'try_retain', 'extract_if_next', 'lookup'],
                              kani=['trial_erase_counts_follow_the_slot_class']),
    'hash_find_insert_caller': dict(model=['find_insert'], kani=[]),
    'hash_insert_at_caller': dict(model=['insert_keeps_table', 'insert_one', 'prepare_insert_at', 'insert_vacant_at'],
                                  kani=['trial_insert_at_counts_follow_the_slot_class']),
    'hash_physical_duplicates': dict(model=['disjoint_check', 'lookup'], kani=[]),
    'hash_probe_caller': dict(model=['read_group', 'read_vacant', 'first', 'find', 'vacant', 'wrap_lane'], kani=[]),
    'hash_rehash_pending': dict(model=['rehash'], kani=[]),
    'hash_reset_caller': dict(model=['clear_run'], kani=[]),
    'hash_resize_caller': dict(model=['resize'], kani=[]),
    'hash_retire_caller': dict(model=['retire_next', 'retire_fold', 'clear_run', 'retire_keeps_len'], kani={
        ('IntoIter', 'next'): ['retire_into_iter_next_changes_len_and_slot_together'],
        ('Drain', 'next'): ['retire_drain_next_changes_len_and_slot_together'],
        ('IntoIter', 'fold'): ['retire_into_iter_fold_changes_len_and_slot_together'],
        ('Drain', 'fold'): ['retire_drain_fold_changes_len_and_slot_together'],
        ('Clear', 'run'): ['trial_set_control_writes_the_byte_and_its_mirror_only'],
    }),
    'hash_scan_caller': dict(model=['fill_group', 'scan_next', 'fold_indices'], kani=[]),
    'hash_set_control_caller': dict(model=['set_control', 'set_slot_counts', 'prepare_insert_at'],
                                    kani=['trial_set_control_writes_the_byte_and_its_mirror_only']),
    'hash_slot_caller': dict(model=['scan_next', 'find', 'find_insert', 'try_retain', 'extract_if_next', 'lookup',
                                    'occupied', 'iter_next', 'iter_fold', 'insert_vacant_at'], kani=[]),
    # replace_key writes the key field only (no control byte, len or growth);
    # its index is the occupied answer of find_insert.
    'kani:collections::hash_map::proofs::hash_set_replace_preserves_slot_class_length_and_credit':
        dict(model=['occupied'], kani=[]),
}
# Kani bounds of the harnesses, printed with each row.
BOUNDS = {
    'retire_into_iter_fold_changes_len_and_slot_together': 'k <= 4',
    'retire_drain_fold_changes_len_and_slot_together': 'k <= 4',
}


def pinned_functions():
    """(file, impl head, function) of every pinned body."""
    import hash_local
    out = set()
    for file, anchor, signature, _ in hash_local.PROJECTION + [(f, a, s, None) for f, a, s, _ in hash_local.WRITER_BODIES]:
        name = signature.split('fn ')[1].split('(')[0].split('<')[0]
        head = anchor if anchor.startswith('impl') else ''
        owner = owner_of(head) or OWNERS.get((file, name), '')
        out.add((file, owner, name))
    return out


# Rows that never take this basis: their premise is a promise of the caller of
# a public unsafe fn. They are bound by scripts/hash_trust_row.py (trust-boundary,
# owner decision 5957efd), not here.
FUNCTION_STAYS = {
    ('src/collections/hash_map.rs', 'HashMap', 'get_disjoint_unchecked_mut'):
        'the distinct-slot premise is the safety promise of the caller of the public unsafe get_disjoint_unchecked_mut '
        '(bound by scripts/hash_trust_row.py, not by this basis)',
}
# Owners of pinned bodies whose anchor is not an impl header.
OWNERS = {
    ('src/collections/hash_map.rs', 'try_retain'): 'HashMap',
    ('src/collections/hash_map.rs', 'resize'): 'HashMap',
    ('src/collections/hash_map.rs', 'try_clone'): 'HashMap',
    ('src/collections/hash_map.rs', 'try_clone_in'): 'HashMap',
    **{('src/collections/hash_map.rs', f): 'HashMap' for f in (
        'find', 'get', 'get_key_value', 'get_mut', 'remove_entry', 'try_get_disjoint_mut', 'get_disjoint_unchecked_mut',
        'try_replace_key', 'try_reserve', 'try_shrink_to', 'try_with_capacity_and_hasher_in', 'prepare_insert',
        'prepare_insert_at', 'insert_vacant', 'insert_vacant_at', 'try_insert', 'entry')},
    ('src/collections/hash_map/iter.rs', 'try_next'): 'ExtractIf',
}


def owner_of(head):
    """The self type of an impl header (`impl<..> Trait for Type<..> {` or `impl<..> Type<..> {`)."""
    if not head:
        return ''
    h = head.split('{')[0]
    h = h.split(' for ')[-1] if ' for ' in h else h.split('>', 1)[-1] if h.startswith('impl<') else h[4:]
    return h.strip().split('<')[0].strip().split()[-1]


def receipts(root=ROOT):
    def load(p):
        p = Path(root) / p
        return json.loads(p.read_text()) if p.exists() else None
    return dict(local=load('target/verification/hash-local/summary.json'),
                trial=load('target/verification/hash-trial/summary.json'),
                hash_map=load('target/verification/hash-map/proofs/summary.json'))


def receipt_reasons(r):
    reasons, passed = [], set()
    local, trial, hm = r['local'], r['trial'], r['hash_map']
    if not local or 'callers' not in local:
        reasons.append('the hash_local.py receipt has no caller check (step 6)')
    if not local or not local.get('verus', {}).get('success'):
        reasons.append('no passing hash_local.py --verus receipt')
    if not local or not local.get('model_controls') or not all(c['detected'] for c in local['model_controls']):
        reasons.append('a model control of hash_local.py was not detected (or not run)')
    if not local or not local.get('text_controls') or not all(c['refused'] for c in local['text_controls']):
        reasons.append('a text control of hash_local.py was not refused (or not run)')
    if not trial or not trial.get('controls') or not all(c['detected'] for c in trial['controls']):
        reasons.append('a product control of hash_slot_trial.py was not detected (or not run)')
    if trial:
        passed = {h['harness'] for h in trial.get('harnesses', []) if h['status'] == 'pass'}
    if not hm or hm.get('status') != 'pass':
        reasons.append('no passing verify_hash_map.py --kani --mutations receipt')
    return reasons, passed


def evaluate(root=ROOT, rows=None, rcpt=None, contracts=None, pinned=None, limited=None):
    import hash_local
    import premise_status
    contracts = CONTRACTS if contracts is None else contracts
    rcpt = receipts(root) if rcpt is None else rcpt
    common, passed = receipt_reasons(rcpt)
    try:
        hash_local.check_projection(root)
        hash_local.check_writers(root)
        hash_local.check_callers(root)
    except AssertionError as e:
        common.append('projection or writer check fails on the current source: ' + str(e.args[0][0] if e.args else e))
    pinned = pinned_functions() if pinned is None else pinned
    limited = LIMITED if limited is None else limited
    names = hash_local.model_functions(root) | hash_local.model_functions_i3(root)
    if rows is None:
        import hash_map_bindings
        r = hash_map_bindings.check()
        bindings = r[1] if isinstance(r, tuple) else r
        rows = [(b['contract'], premise_status.premise(b['contract'])['status'], b['site']) for b in bindings]
    out = []
    for contract, status, site in rows:
        if status != 'stated-not-proved':
            continue
        file = site['file']
        owner = site.get('context', '').split('<')[0].strip()
        function = site.get('function', '')
        reasons = list(common)
        if (file, owner, function) in limited:
            reasons.append(limited[(file, owner, function)])
        if (file, owner, function) in FUNCTION_STAYS:
            reasons.append(FUNCTION_STAYS[(file, owner, function)])
        entry = contracts.get(contract)
        harnesses = []
        if entry is None:
            reasons.append('contract not mapped')
        else:
            if entry.get('stays'):
                reasons.append(entry['stays'])
            for m in entry['model']:
                if m not in names:
                    reasons.append(f'model function {m} is not in the verified model')
            kani = entry['kani']
            harnesses = kani.get((owner, function), []) if isinstance(kani, dict) else kani
            if isinstance(kani, dict) and (owner, function) not in kani:
                reasons.append(f'no Kani harness for {owner}::{function}')
            for h in harnesses:
                if h not in passed:
                    reasons.append(f'Kani harness {h} not passed in the receipt')
            if (file, owner, function) not in pinned:
                reasons.append(f'{owner}::{function} ({file}) is not a pinned body')
        out.append(dict(contract=contract, file=file, owner=owner, function=function, would_move=not reasons,
                        basis=BASIS if not reasons else None, kani=harnesses,
                        labels=[LABEL] + [f'{h}: {BOUNDS[h]}' for h in harnesses if h in BOUNDS],
                        reasons=reasons))
    moving = [r for r in out if r['would_move']]
    stays = collections.Counter(r['reasons'][0] for r in out if not r['would_move'])
    return dict(basis=BASIS, label=LABEL, blocks_completion=True, stated=len(out),
                would_move=dict(rows=len(moving), by_contract=dict(collections.Counter(r['contract'] for r in moving))),
                stays=dict(rows=len(out) - len(moving), first_reason=dict(stays)), rows=out)


def controls(rcpt):
    """Each defect must change the verdict of at least one row that moves."""
    base = evaluate(rcpt=rcpt)
    moving = [r for r in base['rows'] if r['would_move']]
    rows = []

    def count(result):
        return result['would_move']['rows']
    import copy
    # 1. A receipt whose Kani harness failed.
    bad = copy.deepcopy(rcpt)
    for h in bad['trial']['harnesses']:
        if h['harness'] == 'trial_erase_counts_follow_the_slot_class':
            h['status'] = 'fail'
    r = evaluate(rcpt=bad)
    rows.append(dict(name='kani-harness-failed', detected=count(r) < len(moving)))
    # 2. A model control not detected.
    bad = copy.deepcopy(rcpt)
    bad['local']['model_controls'][0]['detected'] = False
    r = evaluate(rcpt=bad)
    rows.append(dict(name='model-control-missed', detected=count(r) == 0 and len(moving) > 0))
    # 3. A pinned body dropped from the projection.
    pinned = pinned_functions() - {('src/collections/hash_map/raw.rs', 'Clear', 'run')}
    r = evaluate(rcpt=rcpt, pinned=pinned)
    rows.append(dict(name='body-not-pinned', detected=count(r) < len(moving)))
    # 4. A mapping naming a missing model function.
    contracts = copy.deepcopy(CONTRACTS)
    contracts['hash_resize_caller']['model'] = ['resize_missing']
    r = evaluate(rcpt=rcpt, contracts=contracts)
    rows.append(dict(name='model-function-missing', detected=count(r) < len(moving)))
    # 5. The verify_hash_map receipt failing.
    bad = copy.deepcopy(rcpt)
    bad['hash_map']['status'] = 'fail'
    r = evaluate(rcpt=bad)
    rows.append(dict(name='i3-receipt-failed', detected=count(r) == 0 and len(moving) > 0))
    # 6b. A hash_local receipt without the step-6 caller check.
    bad = copy.deepcopy(rcpt)
    bad['local'].pop('callers', None)
    r = evaluate(rcpt=bad)
    rows.append(dict(name='caller-check-missing', detected=count(r) == 0 and len(moving) > 0))
    # 6. The limit of d2be10c dropped: the fold rows would then move.
    r = evaluate(rcpt=rcpt, limited={})
    rows.append(dict(name='fold-limit-dropped', detected=count(r) > len(moving)))
    return rows


def token(contract, site):
    """The verified-set token of one granted row."""
    owner = site.get('context', '').split('<')[0].strip()
    return '%s:%s:%s:%s::%s' % (BASIS, contract, site.get('file'), owner, site.get('function', ''))


def run(root=ROOT, rcpt=None):
    """Evaluate with the controls; tokens only when every control is detected."""
    rcpt = receipts(root) if rcpt is None else rcpt
    result = evaluate(root, rcpt=rcpt)
    result['controls'] = controls(rcpt)
    tokens = set()
    if all(c['detected'] for c in result['controls']):
        tokens = {token(r['contract'], dict(file=r['file'], context=r['owner'], function=r['function']))
                  for r in result['rows'] if r['would_move']}
    result['tokens'] = len(tokens)
    return result, tokens


def basis(contract, site, verified):
    """BASIS for a row whose token is verified, else None. The row still blocks completion."""
    if site is None or contract not in CONTRACTS:
        return None
    return BASIS if token(contract, site) in verified else None


def lines(result):
    """The follow-up group: every granted row with the label."""
    out = []
    for r in result['rows']:
        if r['would_move']:
            out.append('%s %s::%s (%s): %s' % (r['contract'], r['owner'], r['function'], r['file'], '; '.join(r['labels'])))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--controls', action='store_true')
    parser.add_argument('--output', default=str(ROOT / 'target/verification/hash-rowcheck/summary.json'))
    args = parser.parse_args()
    rcpt = receipts()
    result = evaluate(rcpt=rcpt)
    if args.controls:
        result['controls'] = controls(rcpt)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(result, indent=1) + '\n')
    print(json.dumps(dict(stated=result['stated'], would_move=result['would_move'],
                          stays=result['stays'], controls=[(c['name'], c['detected']) for c in result.get('controls', [])]),
                     indent=1))
    if args.controls:
        assert all(c['detected'] for c in result['controls']), 'a row-checker control was not detected'


if __name__ == '__main__':
    main()
