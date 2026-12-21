#!/usr/bin/env python3
"""Per-row checker of the two B-tree bases (issue #16 unit 3).

Owner decisions of 2026-12-09: the rule text (second version) with the names
`local-induction@projection` and `model-projection@sampled-kani`, item 2 as a
temporary non-blocking exception, and item 5 option (a) (the map-word closure
in `scripts/owner_closure.py`). This checker decides, row by row, whether a
stated B-tree row meets every condition of its basis. It MOVES NO ROW: it
reports the rows that would move. `premise_status.py` is not changed.

A contract of `btree_rowmap.MAP` would move only when all of these hold:

1. Local steps. Each kernel the row's function calls has a statement of
   `btree_local.STATEMENTS` (exhaustive Kani at a free height). A kernel with
   an internal-children form also needs its samples (condition 8) and makes
   the basis `model-projection@sampled-kani`; the campaign status is printed.
   The receipt of `btree_local.py --kani --verus --controls` must be complete,
   pass, carry the pins of the current source, and show every control
   detected; the samples receipt likewise for a sampled row.
2. Extension. Each named theorem is in the verified model (the receipt's
   Verus run, `btree_local.THEOREMS` or `MAP_WORD_THEOREMS`).
3. One statement text: `btree_local.check()` passes on the current source.
4. Projection. Every product function that calls one of the row's kernels
   (found by a scan of the B-tree sources, not taken from the mapping) is a
   pinned projected body (`btree_local.PROJECTED`), or is itself a kernel
   with a local step. Every use of an entry the mapping names (a private
   `unsafe fn` whose premise the contract's theorems give at its calls) lies
   inside a pinned projected body, found by the same scan.
5. Controls: as in 1, plus the controls of this checker (`--controls`).
6. Coverage: as in 4; and the mapping lists nothing as missing or as a pin
   still needed.
7. Map words: a row whose premise names a map word needs the map-word closure
   closed (`owner_closure.map_word_report`).

Each row that would move is printed with its basis, its instantiation
(`K = V = ()`, free height), its statements, theorems, projected bodies, the
temporary exception label, and for a sampled row "sampled" with the campaign
status; a row relying on the map-word closure also with "map words by model
projection".
"""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

LOCAL = 'local-induction@projection'
SAMPLED = 'model-projection@sampled-kani'
EXCEPTION = ('temporary non-blocking exception (owner, 2026-12-09); relies on a reviewed projection')
INSTANTIATION = 'K = V = (), free height'
# Memory accesses no verified model covers (coordinator decision, 2026-12-18). A row whose
# expression makes one of these calls is held back whatever its contract's mapping says: a row
# counts only when the model covers every memory access of its block.
UNMODELLED = {
    'node :: drop_pair': 'drop_pair on a possibly deferred node is not modelled',
}


def unmodelled(site):
    expression = (site or {}).get('expression', '')
    return [reason for call, reason in UNMODELLED.items() if call in expression]
# Kernel names of btree_rowmap.MAP -> (product function name, exhaustive statement, internal-children form or None)
KERNELS = {
    'insert': ('insert', 'insert', None),
    'split': ('split', 'split', None),
    'set_child (root link)': ('set_child', 'root-link', None),
    'merge': ('merge', 'merge-leaves', 'merge-internal'),
    'steal_left': ('steal_left', 'steal-left-leaves', 'steal-left-internal'),
    'steal_right': ('steal_right', 'steal-right-leaves', 'steal-right-internal'),
    'set_child (link)': ('set_child', 'link', None),
    'move_suffix': ('move_suffix', 'move-suffix', None),
    'remove_leaf': ('remove_leaf', 'remove-leaf', None),
}
# The writers of a map's tree (coordinator stop-and-report of 2026-12-17): a row
# on local induction assumes a valid tree at entry, so every writer must leave
# its map valid. Each writer names the model theorem that says so and the
# product functions whose pinned projected bodies it composes. Every function
# that stores a map word must belong to a writer or be a reset to the empty map.
WRITERS = {
    'insert': (['insert_root_keeps_valid', 'ins_keeps_valid', 'searched_insert_premises'],
               ['commit_insert', 'commit_fit', 'plan_insert', 'try_insert_at', 'try_insert_split', 'search']),
    'removal': (['removal_valid', 'pred_path_ok', 'first_path_ok', 'last_path_ok', 'remove_at_live'],
                ['remove_at', 'shrink_root', 'pop_first', 'pop_last', 'remove_entry', 'first_cursor', 'last_cursor',
                 'first', 'last']),
    'split_off': (['split_off_valid', 'split_path_ok'], ['try_split_off', 'fix_border', 'shrink_root']),
    'packed': (['packed_construction_valid'], ['try_from_sorted_source', 'try_append', 'bulk_push', 'pillar_from_pool',
                                               'fix_packed_border']),
    'clone': (['clone_links_give_the_source', 'clone_words'], ['clone_node', 'try_clone', 'try_clone_from',
                                                              'try_clone_in']),
}
RESETS = {'new_in', 'clear', 'into_iter'}
CAMPAIGN_RESULTS = ROOT / 'target/verification/btree-campaign/results.json'


def campaign_status(root=ROOT):
    """`not run`, `partial n of 3,388` or `complete on <digest>`; read, never run."""
    path = Path(root) / 'target/verification/btree-campaign/results.json'
    if not path.exists():
        return 'not run'
    data = json.loads(path.read_text())
    done = sum(1 for r in data.get('cases', []) if r.get('outcome') == 'pass')
    if done == 3388 and data.get('source_digest'):
        return 'complete on ' + data['source_digest']
    return f'partial {done} of 3,388'


def kernel_callers(root, kernels):
    """kernel -> {(file, context, function, (first line, last line))} of every product function that calls it."""
    import owner_closure
    from caller_bindings import inventory
    rows = inventory(root, Path(root) / 'target/verification/btree-rowcheck/inventory')
    bodies = owner_closure.btree_bodies(rows)
    by_file = collections.defaultdict(list)
    for key, (span, _) in bodies.items():
        by_file[key[0]].append((span, key))
    files = sorted({r['file'] for r in rows if owner_closure.btree_file(r['file'])})
    found = collections.defaultdict(set)
    for file in files:
        text = owner_closure.strip_comments((Path(root) / file).read_text())
        skip = owner_closure.btree_kani_regions(text)
        for kernel in kernels:
            for m in re.finditer(r'(?<![\w.])(?:node::)?' + kernel + r'(?:::<[^>]*>)?\s*\(', text):
                before = text[max(0, m.start() - 3):m.start()]
                if before.endswith('fn '):
                    continue
                line = text.count('\n', 0, m.start()) + 1
                if any(a <= line <= b for a, b in skip):
                    continue
                inside = [x for x in by_file.get(file, []) if x[0][0] <= line <= x[0][1]]
                assert inside, ('kernel call outside any scanned body', kernel, file, line)
                body = min(inside, key=lambda x: x[0][1] - x[0][0])
                found[kernel].add(body[1] + (tuple(body[0]),))
    return found


def entry_calls(root, names):
    """name -> [(file, line)] of every call of a private `unsafe fn` named in a mapping's
    `entries`, in the B-tree sources outside the `cfg(kani)` regions (scanner, not the mapping)."""
    import owner_closure
    from caller_bindings import inventory
    rows = inventory(root, Path(root) / 'target/verification/btree-rowcheck/inventory')
    files = sorted({r['file'] for r in rows if owner_closure.btree_file(r['file'])})
    found = collections.defaultdict(list)
    for file in files:
        text = owner_closure.strip_comments((Path(root) / file).read_text())
        skip = owner_closure.btree_kani_regions(text)
        for name in names:
            # A name ending in '{' is a struct literal (group C: `NodeGuard {`): only constructions
            # count, not type positions such as `NodeGuard<'_, ..>`.
            pattern = (r'(?<![\w.])' + re.escape(name[:-1].rstrip()) + r'\s*\{' if name.endswith('{')
                       else r'(?<!\w)' + re.escape(name) + r'\b')
            for m in re.finditer(pattern, text):
                if text[max(0, m.start() - 3):m.start()] == 'fn ':
                    continue
                line = text.count('\n', 0, m.start()) + 1
                if not any(a <= line <= b for a, b in skip):
                    found[name].append((file, line))
    return found


def projected_spans(root=ROOT):
    """file -> [(first line, last line)] of every pinned projected body, located the way
    `btree_local.check` locates it for its pin (anchor, then the head, then its block)."""
    import btree_local
    out = collections.defaultdict(list)
    for file, anchor, head in btree_local.PROJECTED:
        rel = 'src/collections/btree_map.rs' if file == 'btree_map.rs' else 'src/collections/btree_map/' + file
        text = (Path(root) / rel).read_text()
        start = text.index(head, text.index(anchor) if anchor else 0)
        end = text.index('{', start) + 1
        depth = 1
        while depth:
            depth += (text[end] == '{') - (text[end] == '}')
            end += 1
        out[rel].append((text.count('\n', 0, start) + 1, text.count('\n', 0, end) + 1))
    return out


def inside_projected(spans, file, line):
    return line is not None and any(a <= line <= b for a, b in spans.get(file, ()))


def twin_sites(spans, names, bindings):
    """Sites in a function that shares its name with a pinned body of the same file but lies
    outside every pinned span. When the source has none (every same-named body is pinned), the
    controls use a synthetic one: a real binding line outside the pinned spans of a file with a
    pinned body, renamed to that body's function, so the same defect is still checked."""
    twins = [b['site'] for b in bindings if (b['site']['file'], b['site']['function']) in names
             and not inside_projected(spans, b['site']['file'], b['site'].get('line'))]
    if twins:
        return twins
    for file, function in sorted(names):
        for b in bindings:
            site = b['site']
            if site['file'] == file and not inside_projected(spans, file, site.get('line')):
                return [dict(site, function=function, synthetic=True)]
    return []


def projected_functions():
    import btree_local
    out = set()
    for file, _, head in btree_local.PROJECTED:
        name = re.search(r'fn\s+(\w+)', head).group(1)
        out.add(('src/collections/btree_map.rs' if file == 'btree_map.rs' else 'src/collections/btree_map/' + file, name))
    return out


def check_receipt(receipt, current_pins, need_kani=True):
    """Reasons a btree_local receipt does not count (empty when it counts)."""
    reasons = []
    if receipt is None:
        return ['no receipt']
    if receipt.get('connection', {}).get('pins') != current_pins:
        reasons.append('receipt pins differ from the current source')
    if receipt.get('status') != 'pass':
        reasons.append('receipt status is not pass')
    if need_kani:
        if not receipt.get('complete'):
            reasons.append('receipt is not a complete --kani --verus --controls run')
        if not all(c.get('refused') for c in receipt.get('text_controls') or []):
            reasons.append('a text control was not refused')
        if not all(c.get('detected') for c in receipt.get('solver_controls') or []):
            reasons.append('a solver control was not detected')
        if not all(k.get('outcome') == 'pass' for k in receipt.get('kani') or []):
            reasons.append('a local step did not pass')
    return reasons


def writer_reasons(theorems, projected, map_words, writers=None, spans=None):
    """Reasons the writers of a map's tree are not all covered (empty when they are)."""
    writers = WRITERS if writers is None else writers
    reasons = []
    names = {function for _, function in projected}
    for name, (needed, functions) in sorted(writers.items()):
        for theorem in needed:
            if theorem not in theorems:
                reasons.append(f'writer {name}: theorem {theorem} is not in the verified model')
        for function in functions:
            if function not in names:
                reasons.append(f'writer {name}: {function} is not a pinned projected body')
    covered = {f for _, functions in writers.values() for f in functions}
    # Coordinator decision of 2026-12-19: a store is covered by a writer only inside a pinned body
    # (by line, not by name); a reset is a BTreeMap function of RESETS.
    spans = projected_spans() if spans is None else spans
    for site in (map_words or {}).get('sites', []):
        if site.get('disposition') != 'model-theorem':
            continue
        function = site.get('function')
        if function in RESETS and site.get('context', 'BTreeMap') == 'BTreeMap':
            continue
        if function not in covered:
            reasons.append(f"map word stored in {function}, which no writer covers")
        elif 'line' in site and not inside_projected(spans, site.get('file'), site.get('line')):
            reasons.append(f"map word stored in {function} outside its pinned body "
                           f"({site.get('file')}:{site.get('line')})")
    return reasons


def evaluate(root=ROOT, local_receipt=None, samples_receipt=None, map_words=None, mapping=None, rows=None,
             writers=None, view_builders=None, iter_states=None):
    import btree_local
    import btree_rowmap
    mapping = btree_rowmap.MAP if mapping is None else mapping
    connection = btree_local.check()
    current = connection['pins']
    local_reasons = check_receipt(local_receipt, current)
    if local_receipt is not None and local_receipt.get('verus', {}).get('verified', 0) < btree_local.MINIMUM_VERIFIED:
        local_reasons.append('receipt Verus run verified fewer than the minimum')
    sample_reasons = check_receipt(samples_receipt, current, need_kani=False)
    if samples_receipt is not None:
        names = {s['sample'] for s in samples_receipt.get('samples') or [] if s.get('outcome') == 'pass'}
        if not set(btree_local.SAMPLES) <= names:
            sample_reasons.append('a sample did not pass')
    passed = {k['statement'] for k in (local_receipt or {}).get('kani') or [] if k.get('outcome') == 'pass'}
    theorems = set(btree_local.THEOREMS) | set(btree_local.MAP_WORD_THEOREMS)
    if local_receipt is not None and not local_reasons:
        # The counting receipt verified the whole pinned model file (--no-cheating).
        theorems |= btree_rowmap.model_theorems()  # the model pinned by btree_local.check()
    callers = kernel_callers(root, sorted({v[0] for v in KERNELS.values()}))
    projected = projected_functions()
    spans = projected_spans(root)
    kernel_functions = {('src/collections/btree_map/node.rs', v[0]) for v in KERNELS.values()}
    entries = entry_calls(root, sorted({e for r in mapping.values() for e in r.get('entries', [])}))
    status = campaign_status(root)
    writers_open = writer_reasons(theorems, projected, map_words, writers)
    if rows is None:
        import btree_bindings
        import premise_status
        _, bindings = btree_bindings.check()
        rows = [(b['contract'], premise_status.premise(b['contract'])['status'], b['site']) for b in bindings]
    stated = collections.Counter(r[0] for r in rows if r[1] != 'established')
    # Owner decision of 2026-12-17: a node-level use of a model theorem only inside a pinned projected
    # body. Each row's enclosing function must be one, or a kernel with a local step.
    enclosing = collections.defaultdict(set)
    held = collections.defaultdict(list)
    for r in rows:
        if len(r) > 2 and r[1] != 'established':
            enclosing[r[0]].add((r[2]['file'], r[2]['function'], r[2].get('line')))
            for reason in unmodelled(r[2]):
                held[r[0]].append(dict(file=r[2]['file'], function=r[2]['function'], line=r[2].get('line'),
                                       reason=reason))
    assert set(stated) == set(mapping), 'mapping does not cover the stated contracts'
    out = {}
    for contract, count in sorted(stated.items()):
        row = mapping[contract]
        reasons, statements, sampled = [], [], False
        for kernel in row.get('kernels', []):
            if kernel not in KERNELS:
                reasons.append(f'no local step for {kernel}')
                continue
            name, exhaustive, internal = KERNELS[kernel]
            statements.append(exhaustive)
            if exhaustive not in passed:
                reasons.append(f'local step {exhaustive} not in a counting receipt')
            if internal:
                sampled = True
                statements.append(internal + ' (samples)')
            for file, context, function, (first, last) in sorted(callers.get(name, ())):
                # The caller's body holds a pinned body (the pin starts inside it).
                pinned = any(first <= a <= last for a, _ in spans.get(file, ()))
                if not pinned and (file, function) not in kernel_functions:
                    reasons.append(f'caller {function} of {name} is not a projected body ({file})')
        if local_reasons:
            # Every row rests on the counting receipt: its kernels' local steps and the
            # verified model file that holds its theorems.
            reasons += local_reasons
        if sampled and sample_reasons:
            reasons += ['samples: ' + r for r in sample_reasons]
        named = [t.strip() for t in re.split(r'[;,]', row.get('theorem') or '') if t.strip()]
        if not named:
            reasons.append('no model theorem listed')
        for t in named:
            if t not in theorems:
                reasons.append(f'theorem {t} is not in the verified model')
        # The row's line must lie inside a pinned body (a body of the same name in another impl,
        # e.g. `Iter::next` beside the pinned `Cursor::next`, does not count).
        for file, function, line in sorted(enclosing.get(contract, ()), key=str):
            if not inside_projected(spans, file, line) and (file, function) not in kernel_functions:
                reasons.append(f'row in {function} is not inside a pinned projected body ({file})')
        # Every use of an entry (a private unsafe fn whose premise this contract's theorems give at
        # its calls) lies inside a pinned projected body; a use that is not a call is refused too.
        for name in row.get('entries', []):
            if not entries.get(name):
                reasons.append(f'no call of entry {name} found')
            for file, line in entries.get(name, []):
                if not inside_projected(spans, file, line):
                    reasons.append(f'use of entry {name} outside a pinned projected body ({file}:{line})')
        reasons += writers_open
        if row.get('missing'):
            reasons += ['missing: ' + m for m in row['missing']]
        if row.get('pins_needed'):
            reasons += ['pin needed: ' + p for p in row['pins_needed']]
        uses_map_words = row.get('map_words') or row.get('status') == 'needs-map-word'
        if uses_map_words and not (map_words or {}).get('closed'):
            reasons.append('the map-word closure of BTreeMap is not closed')
        # Coordinator decision of 2026-12-18: a row that reads `view_at` for every NodeView
        # needs the builder closure from the scanner inventory (owner_closure.view_builder_report).
        if row.get('view_builders'):
            if view_builders is None:
                reasons.append('the NodeView builder closure was not run')
            elif not view_builders.get('closed'):
                reasons += ['NodeView builders: ' + r for r in view_builders.get('reasons', [])[:3]] or \
                    ['the NodeView builder closure is not closed']
        # Coordinator decision of 2026-12-19 (A-iterator (a), (c)): a row that reads a cursor out of
        # an iterator state or an occupied entry needs the iterator-state builder closure
        # (owner_closure.iter_state_report) from the same scanner inventory.
        if row.get('iter_states'):
            if iter_states is None:
                reasons.append('the iterator-state builder closure was not run')
            elif not iter_states.get('closed'):
                reasons += ['iterator states: ' + r for r in iter_states.get('reasons', [])[:3]] or \
                    ['the iterator-state builder closure is not closed']
        basis = SAMPLED if sampled else LOCAL
        labels = [EXCEPTION, 'instantiation: ' + INSTANTIATION]
        if sampled:
            labels.append('sampled; campaign ' + status)
        if uses_map_words:
            labels.append('map words by model projection')
        labels += row.get('labels', [])
        movable = count - len(held[contract])
        if movable <= 0:
            reasons.append('every row is held back: ' + '; '.join(sorted({h['reason'] for h in held[contract]})))
        out[contract] = dict(rows=movable, held=held[contract], would_move=not reasons,
                             basis=basis if not reasons else None,
                             candidate_basis=basis, statements=statements, theorems=named, labels=labels,
                             blockers=row.get('blockers'),
                             reasons=reasons)
    moving = {c: r for c, r in out.items() if r['would_move']}
    return dict(moved=0, note='no row moved; premise_status.py is unchanged',
                would_move=dict(contracts=sorted(moving), rows=sum(r['rows'] for r in moving.values()),
                                by_basis=dict(collections.Counter(r['basis'] for r in moving.values() for _ in range(r['rows'])))),
                stays=sum(r['rows'] for r in out.values() if not r['would_move'])
                + sum(len(r['held']) for r in out.values()),
                held=sum(len(r['held']) for r in out.values()), campaign=status, contracts=out)


def load(path):
    return json.loads(Path(path).read_text()) if path and Path(path).exists() else None


def controls(local_receipt, samples_receipt, map_words, view_builders=None, iter_states=None):
    """Defects the checker must refuse; each control's contract must not move."""
    import copy
    import btree_rowmap
    results = []
    base = evaluate(local_receipt=local_receipt, samples_receipt=samples_receipt, map_words=map_words,
                    view_builders=view_builders, iter_states=iter_states)
    if not base['would_move']['contracts']:
        # A control is meaningful only against a row that moves at baseline.
        return [dict(name='all', detected=False, status='not run: no row would move at baseline')]
    moving = base['would_move']['contracts']
    with_kernels = [c for c in moving if btree_rowmap.MAP[c].get('kernels')]
    if not with_kernels:
        return [dict(name='all', detected=False, status='not run: no row with a kernel would move at baseline')]
    # The kernel controls need a row with a local step; rows without one are checked
    # against the receipt controls below.
    target = with_kernels[0]

    def refused(name, on=None, **kw):
        t = on or target
        r = evaluate(**{**dict(local_receipt=local_receipt, samples_receipt=samples_receipt, map_words=map_words,
                     view_builders=view_builders, iter_states=iter_states), **kw})
        results.append(dict(name=name, target=t, detected=not r['contracts'][t]['would_move'],
                            reasons=r['contracts'][t]['reasons'][:3]))
    stale = copy.deepcopy(local_receipt) or {}
    stale.setdefault('connection', {})['pins'] = {k: '0' * 64 for k in (stale['connection'].get('pins') or {'x': 0})}
    refused('stale-receipt', local_receipt=stale)
    missed = copy.deepcopy(local_receipt) or {}
    if missed.get('solver_controls'):
        missed['solver_controls'][0]['detected'] = False
    else:
        missed['solver_controls'] = [dict(name='x', detected=False)]
    refused('receipt-with-a-missed-control', local_receipt=missed)
    failed = copy.deepcopy(local_receipt) or {}
    for k in failed.get('kani') or []:
        k['outcome'] = 'fail'
    refused('receipt-with-a-failed-step', local_receipt=failed)
    refused('no-receipt', local_receipt=None)
    for other in [c for c in moving if not btree_rowmap.MAP[c].get('kernels')][:1]:
        refused('stale-receipt-row-without-a-kernel', on=other, local_receipt=stale)
        refused('no-receipt-row-without-a-kernel', on=other, local_receipt=None)
    mapping = copy.deepcopy(btree_rowmap.MAP)
    mapping[target]['theorem'] = 'a_theorem_not_in_the_model'
    refused('theorem-not-in-the-model', mapping=mapping)
    mapping = copy.deepcopy(btree_rowmap.MAP)
    mapping[target]['missing'] = ['a missing piece']
    refused('mapping-lists-a-missing-piece', mapping=mapping)
    mapping = copy.deepcopy(btree_rowmap.MAP)
    mapping[target]['status'] = 'needs-map-word'
    refused('map-word-row-with-an-open-closure', mapping=mapping, map_words=dict(closed=False))
    # A row of the target moved outside the pinned projected bodies (owner decision of 2026-12-17).
    import btree_bindings
    import premise_status
    _, bindings = btree_bindings.check()
    moved = [(b['contract'], premise_status.premise(b['contract'])['status'],
              dict(b['site'], function='an_unprojected_function') if b['contract'] == target else b['site'])
             for b in bindings]
    refused('row-outside-a-projected-body', rows=moved)
    # A row moved into a function that shares its name with a pinned body of the same file but is
    # not that body (e.g. `Pool::next` beside the pinned `PlanningStream::next`).
    spans = projected_spans()
    names = projected_functions()
    twins = twin_sites(spans, names, bindings)
    if twins:
        twin = twins[0]
        moved = [(b['contract'], premise_status.premise(b['contract'])['status'],
                  dict(b['site'], file=twin['file'], function=twin['function'], line=twin['line'])
                  if b['contract'] == target else b['site']) for b in bindings]
        refused('row-in-a-same-named-unpinned-body', rows=moved)
        # The receipt names the twin used: natural (in the source) or synthetic (no natural twin).
        results[-1]['twin'] = dict(kind='synthetic' if twin.get('synthetic') else 'natural',
                                   file=twin['file'], function=twin['function'], line=twin['line'])
    else:
        results.append(dict(name='row-in-a-same-named-unpinned-body', detected=False,
                            status='not run: no same-named unpinned body in the source'))
    # A row with an unmodelled memory access (coordinator decision, 2026-12-18): it must be held
    # back, both where it stands and when the access is added to a row of a moving contract.
    for name, contract, rows_ in (('unmodelled-access-row-is-held', 'btree_actual_drop_skip', None),
                                  ('unmodelled-access-added-to-a-moving-row', target, [
                                      (b['contract'], premise_status.premise(b['contract'])['status'],
                                       dict(b['site'], expression=b['site'].get('expression', '')
                                            + ' ; node :: drop_pair (n , i)') if b['contract'] == target
                                       else b['site']) for b in bindings])):
        r = evaluate(**dict(local_receipt=local_receipt, samples_receipt=samples_receipt, map_words=map_words,
                     view_builders=view_builders, iter_states=iter_states),
                     **({} if rows_ is None else dict(rows=rows_)))
        row = r['contracts'].get(contract, {})
        before = base['contracts'].get(contract, {})
        if rows_ is None:
            # Held in the report and where the certificate disposes of the row.
            grant = {CONTROLS_CHECKED, GRANT + contract + ':' + LOCAL, GRANT + contract + ':' + SAMPLED}
            sites = [b['site'] for b in bindings if b['contract'] == contract and b['site'].get('line') == 973]
            detected = any(h['function'] == 'drop_next' for h in row.get('held', [])) and bool(sites) and \
                all(basis(contract, site, grant) is None for site in sites)
        else:
            detected = len(row.get('held', [])) > len(before.get('held', [])) and \
                row.get('rows', 0) < before.get('rows', 0) + len(before.get('held', []))
        results.append(dict(name=name, target=contract, detected=detected, reasons=[h['reason'] for h in
                                                                                    row.get('held', [])][:3]))
    # A writer whose output validity is not in the verified model.
    import copy as _copy
    writers = _copy.deepcopy(WRITERS)
    writers['split_off'] = (['a_validity_theorem_not_in_the_model'], writers['split_off'][1])
    refused('writer-without-a-validity-theorem', writers=writers)
    # A map word stored in a function that no writer covers.
    stray = dict(map_words or {}, sites=list((map_words or {}).get('sites', [])) +
                 [dict(disposition='model-theorem', function='an_uncovered_writer')])
    refused('map-word-store-outside-every-writer', map_words=stray)
    # A map word stored in a function that shares a writer's name but is not its pinned body.
    import btree_bindings as _bb
    _, _bindings = _bb.check()
    _spans = projected_spans()
    _names = projected_functions()
    _covered = {f for _, functions in WRITERS.values() for f in functions}
    _twins = twin_sites(_spans, _names, _bindings)
    if _twins:
        twin = _twins[0]
        writer = sorted(_covered)[0]
        stray = dict(map_words or {}, sites=list((map_words or {}).get('sites', [])) +
                     [dict(disposition='model-theorem', function=writer, file=twin['file'], line=twin['line'],
                           context='BTreeMap')])
        refused('map-word-store-in-a-same-named-unpinned-writer', map_words=stray)
        # The receipt names the twin used: natural (in the source) or synthetic (no natural twin).
        results[-1]['twin'] = dict(kind='synthetic' if twin.get('synthetic') else 'natural',
                                   file=twin['file'], function=twin['function'], line=twin['line'])
    else:
        results.append(dict(name='map-word-store-in-a-same-named-unpinned-writer', detected=False,
                            status='not run: no unpinned line in a file with a pinned body'))
    # A new product caller of the target's kernel outside the projected bodies (condition 6).
    import shutil
    import tempfile
    kernel = KERNELS[btree_rowmap.MAP[target]['kernels'][0]][0]
    work = Path(tempfile.mkdtemp(prefix='btree-rowcheck-', dir=ROOT / 'target/verification'))
    shutil.copytree(ROOT / 'src', work / 'src')
    path = work / 'src/collections/btree_map.rs'
    text = path.read_text()
    # The anchor is an unpinned body (`is_empty`); `clear` is pinned since the destruction model.
    anchor = '    pub fn is_empty(&self) -> bool {\n'
    assert text.count(anchor) == 1, 'control anchor'
    path.write_text(text.replace(anchor, anchor + '        if let Some(root) = self.root { if false { let _ = node::'
                                 + kernel + '(root); } }\n'))
    try:
        refused('unprojected-caller-of-the-kernel', root=work)
    finally:
        shutil.rmtree(work)
    # Entries (group A, bytes): a use of an entry outside the pinned bodies, as a call and as a
    # function item, refuses every contract that names the entry.
    plan = '        let (mut left, mut right) = (PlanningStream::new(self), PlanningStream::new(other));\n'
    entry_defects = [
        ('unpinned-call-of-an-entry', 'allocated_bytes',
         '        if let Some(n) = other.root {\n'
         '            let _ = unsafe { Self::allocated_bytes(n, 0) };\n        }\n'),
        ('unpinned-entry-as-a-function-item', 'allocated_bytes',
         '        let _walk: unsafe fn(_, usize) -> Result<usize, Error> = Self::allocated_bytes;\n'),
        ('unpinned-call-of-take-with', 'take_with',
         '        let _ = |s: &mut IntoIter<K, V, P>| s.take_with(false, |_, _| {});\n'),
        ('unpinned-call-of-advance-owned', 'advance_owned',
         '        if let Some(c) = left.state.front {\n'
         '            unsafe { left.state.advance_owned(c, false, |_, _| {}) };\n        }\n'),
        ('unpinned-call-of-take-state', 'take_state',
         '        let _ = |s: &mut IntoIter<K, V, P>| IntoIter::take_state(&mut s.state, false, |_, _| {});\n'),
        # Descend (coordinator decision of 2026-12-20): a descent from an unpinned place.
        ('unpinned-call-of-cursor-first', 'Cursor::first',
         '        if let Some(r) = self.root {\n            let _ = unsafe { Cursor::first(r, 0) };\n        }\n'),
        ('unpinned-call-of-cursor-last', 'Cursor::last',
         '        if let Some(r) = self.root {\n            let _ = unsafe { Cursor::last(r, 0) };\n        }\n'),
        ('unpinned-call-of-self-first', 'Self::first',
         '        let _ = |r| unsafe { Self::first(r, 0) };\n'),
        ('unpinned-call-of-self-last', 'Self::last',
         '        let _ = |r| unsafe { Self::last(r, 0) };\n'),
        ('unpinned-call-of-self-edge', 'Self::edge',
         '        let _ = |r| unsafe { Self::edge(r, 0, false) };\n'),
        # Destruction (owner decision of 2026-12-21, group C): a destroy, a drain and a guard built
        # from an unpinned place.
        ('unpinned-call-of-destroy', 'destroy',
         '        if let Some(r) = self.root {\n            unsafe { node::destroy(r, 0, &self.policy) };\n        }\n'),
        ('unpinned-call-of-drain', 'drain',
         "        let _ = |g: &mut node::NodeGuard<'_, K, V, P>| g.drain();\n"),
        ('unpinned-node-guard-construction', 'NodeGuard {',
         '        if let Some(r) = self.root {\n'
         '            drop(node::NodeGuard { node: r, height: 0, pairs: 1, children: 0, policy: &self.policy });\n'
         '        }\n'),
    ]
    for name, entry, extra in entry_defects:
        entry_rows = [c for c in moving if entry in btree_rowmap.MAP[c].get('entries', [])]
        if not entry_rows:
            results.append(dict(name=name, detected=False,
                                status=f'not run: no row naming the entry {entry} would move at baseline'))
            continue
        work = Path(tempfile.mkdtemp(prefix='btree-rowcheck-', dir=ROOT / 'target/verification'))
        shutil.copytree(ROOT / 'src', work / 'src')
        path = work / 'src/collections/btree_map/bulk.rs'
        text = path.read_text()
        assert text.count(plan) == 1, ('control anchor', name)
        path.write_text(text.replace(plan, plan + extra))
        try:
            for contract in entry_rows:
                refused(name, on=contract, root=work)
        finally:
            shutil.rmtree(work)
    # NodeView builder closure (coordinator decision of 2026-12-18): a new builder and a field
    # write, each found by the scanner inventory of a defective copy, refuse every view contract.
    import owner_closure
    views = [c for c in moving if btree_rowmap.MAP[c].get('view_builders')]
    view_defects = [
        ('view-builder-closure-not-run', None, None, None),
        ('new-node-view-builder', 'src/collections/btree_map.rs',
         '    pub fn root_view(&self) -> Option<view::NodeView<\'_, K, V>> {\n',
         '    pub fn other_view(&self) -> Option<view::NodeView<\'_, K, V>> {\n'
         '        self.root.map(|node| view::NodeView { node, height: 0, marker: PhantomData })\n    }\n'
         '    pub fn root_view(&self) -> Option<view::NodeView<\'_, K, V>> {\n'),
        ('node-view-field-write', 'src/collections/btree_map/view.rs',
         '    pub fn height(self) -> usize {\n        self.height\n',
         '    pub fn height(self) -> usize {\n        let mut other = self;\n        other.node = self.node;\n'
         '        self.height\n'),
    ]
    for name, file, old, new in view_defects:
        if not views:
            results.append(dict(name=name, detected=False, status='not run: no view row would move at baseline'))
            continue
        if file is None:
            report = None
        else:
            work = Path(tempfile.mkdtemp(prefix='btree-rowcheck-', dir=ROOT / 'target/verification'))
            shutil.copytree(ROOT / 'src', work / 'src')
            path = work / file
            text = path.read_text()
            assert text.count(old) == 1, ('control anchor', name)
            path.write_text(text.replace(old, new))
            try:
                report = owner_closure.view_builder_report(work, work / 'view-builders', map_words)
            finally:
                shutil.rmtree(work)
        for contract in views:
            refused(name, on=contract, view_builders=report)
    # Iterator-state builder closure (coordinator decision of 2026-12-19): each defect, found by the
    # scanner inventory of a defective copy, refuses every flagged contract.
    flagged = [c for c in moving if btree_rowmap.MAP[c].get('iter_states')]
    range_rs = 'src/collections/btree_map/view/bplus/fixed/range.rs'
    size_hint = ("    fn size_hint(&self) -> (usize, Option<usize>) {\n        let n = self.state.remaining.get();\n"
                 "        (n, Some(n))\n    }\n}\nimpl<K, V> DoubleEndedIterator for Iter<'_, K, V> {")
    state_defects = [
        ('iter-state-closure-not-run', None, None, None),
        ('new-iterator-state-builder', 'src/collections/btree_map.rs',
         '    pub fn root_view(&self) -> Option<view::NodeView<\'_, K, V>> {\n',
         '    fn other_state(&self) -> iter::State<K, V> {\n'
         '        iter::State { front: None, back: None, remaining: self.len }\n    }\n'
         '    pub fn root_view(&self) -> Option<view::NodeView<\'_, K, V>> {\n'),
        ('iterator-state-field-write', 'src/collections/btree_map/iter.rs', size_hint,
         size_hint.replace('        let n = self.state.remaining.get();\n',
                           '        let mut other = self.state.clone();\n        other.remaining = Checked::new(0);\n'
                           '        let n = self.state.remaining.get();\n')),
        ('iterator-state-field-borrow', 'src/collections/btree_map/iter.rs', size_hint,
         size_hint.replace('        let n = self.state.remaining.get();\n',
                           '        let _front = &mut self.state.front;\n        let n = self.state.remaining.get();\n')),
        ('occupied-entry-map-mutation', 'src/collections/btree_map/entry.rs',
         '        core::mem::replace(self.get_mut(), value)\n',
         '        let _ = self.map.pop_first();\n        core::mem::replace(self.get_mut(), value)\n'),
        ('qualified-literal-beside-a-namesake-struct', range_rs, None,
         '\nstruct Iter {\n    x: u8,\n}\nfn stray<K, V>(s: crate::collections::btree_map::iter::BorrowState<K, V>) {\n'
         '    let _ = crate::collections::btree_map::iter::Iter { state: s, marker: core::marker::PhantomData };\n}\n'),
        # Range-wrapper field closure (coordinator decision of 2026-12-20, option (ii)): the inner Iter of an
        # interval state taken out of its wrapper outside the pinned bodies, so that the exact take could run.
        ('range-field-exact-take-outside-pinned', 'src/collections/btree_map.rs',
         '    pub fn root_view(&self) -> Option<view::NodeView<\'_, K, V>> {\n',
         '    fn range_exact_probe(&self) -> Option<(&K, &V)>\n    where\n        K: Ord,\n    {\n'
         '        let mut r = self.try_range::<K, _>(..).ok()?;\n        r.0.next()\n    }\n'
         '    pub fn root_view(&self) -> Option<view::NodeView<\'_, K, V>> {\n'),
        ('range-pattern-outside-the-pinned-bodies', 'src/collections/btree_map.rs',
         '    pub fn root_view(&self) -> Option<view::NodeView<\'_, K, V>> {\n',
         '    fn range_pattern_probe(&self) -> Option<(&K, &V)>\n    where\n        K: Ord,\n    {\n'
         '        let Range(mut it) = self.try_range::<K, _>(..).ok()?;\n        it.next()\n    }\n'
         '    pub fn root_view(&self) -> Option<view::NodeView<\'_, K, V>> {\n'),
        ('range-field-in-a-wrapper-impl', 'src/collections/btree_map/iter.rs',
         "for Range<'_, K, V> {\n    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {\n"
         "        f.debug_list().entries(self.clone()).finish()",
         "for Range<'_, K, V> {\n    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {\n"
         "        f.debug_list().entries(self.0.clone()).finish()"),
        ('range-field-through-a-shadowed-local', 'src/collections/btree_map/iter.rs',
         '        let guard = Cleanup(self);\n        while guard.0.drop_next() {}\n',
         '        let guard = Cleanup(self);\n        let guard = guard;\n        while guard.0.drop_next() {}\n'),
        ('range-wrapper-through-a-macro-impl', 'src/collections/btree_map/iter.rs',
         'owned_projection!(IntoValues,V,(k,v)=>{drop(k);v});\n',
         'owned_projection!(IntoValues,V,(k,v)=>{drop(k);v});\nowned_projection!(Range,V,(k,v)=>{drop(k);v});\n'),
    ]
    for name, file, old, new in state_defects:
        if not flagged:
            results.append(dict(name=name, detected=False, status='not run: no flagged row would move at baseline'))
            continue
        if file is None:
            report = None
        else:
            work = Path(tempfile.mkdtemp(prefix='btree-rowcheck-', dir=ROOT / 'target/verification'))
            shutil.copytree(ROOT / 'src', work / 'src')
            path = work / file
            text = path.read_text()
            if old is None:
                path.write_text(text + new)
            else:
                assert text.count(old) == 1, ('control anchor', name)
                path.write_text(text.replace(old, new))
            try:
                report = owner_closure.iter_state_report(work, work / 'iter-states', map_words)
            finally:
                shutil.rmtree(work)
        for contract in flagged:
            refused(name, on=contract, iter_states=report)
    return results



GRANT = 'btree-rowcheck:grant:'
CONTROLS_CHECKED = 'btree-rowcheck:controls'
RECEIPTS = dict(local=ROOT / 'target/verification/btree-local/summary.json',
                samples=ROOT / 'target/verification/btree-local/samples-summary.json')


def run(root=ROOT, out=None, local=None, samples=None):
    """The checker with its controls; returns (report, verified tokens).

    A grant token is issued for a contract only when the checker passes it and
    every checker control is detected against a row that moves at baseline."""
    import owner_closure
    out = Path(out or ROOT / 'target/verification/btree-rowcheck')
    out.mkdir(parents=True, exist_ok=True)
    local = load(local or RECEIPTS['local'])
    samples = load(samples or RECEIPTS['samples'])
    map_words = owner_closure.map_word_report(root, out / 'map-words', verus=True)
    view_builders = owner_closure.view_builder_report(root, out / 'view-builders', map_words)
    iter_states = owner_closure.iter_state_report(root, out / 'iter-states', map_words)
    result = evaluate(root, local_receipt=local, samples_receipt=samples, map_words=map_words,
                      view_builders=view_builders, iter_states=iter_states)
    result['map_words'] = dict(closed=map_words['closed'], counts=map_words['counts'])
    result['view_builders'] = dict(closed=view_builders['closed'], builders=view_builders['builders'],
                                   reasons=view_builders['reasons'])
    result['iter_states'] = dict(closed=iter_states['closed'], builders=iter_states['builders'],
                                 reasons=iter_states['reasons'])
    result['controls'] = controls(local, samples, map_words, view_builders, iter_states)
    tokens = set()
    if result['controls'] and all(c['detected'] for c in result['controls']):
        tokens.add(CONTROLS_CHECKED)
        for contract, row in result['contracts'].items():
            if row['would_move']:
                tokens.add(GRANT + contract + ':' + row['basis'])
    # The certificate disposes of each row through premise_status.disposition, which reads these
    # tokens per contract. Its count on the two B-tree bases must equal the checker's would-move
    # total; on a mismatch no token is issued.
    certified = certificate_rows(tokens)
    result['certificate'] = dict(rows=sum(certified.values()), by_basis=dict(certified),
                                 would_move=result['would_move']['rows'])
    if tokens and sum(certified.values()) != result['would_move']['rows']:
        result['certificate']['refused'] = 'certificate rows differ from the checker would-move total'
        tokens = set()
    result['tokens'] = sorted(tokens)
    (out / 'summary.json').write_text(json.dumps(result, indent=1) + '\n')
    return result, tokens


def certificate_rows(verified):
    """Rows of the mapped B-tree contracts that premise_status.disposition moves to a B-tree basis.

    The mapped contracts are taken as verified here; source_certificate.py repeats the comparison
    with the certificate's own verified set and its final row dispositions."""
    import btree_bindings
    import btree_rowmap
    import premise_status
    _, bindings = btree_bindings.check()
    verified = set(verified) | set(btree_rowmap.MAP)
    counted = collections.Counter()
    for b in bindings:
        if b['contract'] not in btree_rowmap.MAP:
            continue
        if premise_status.premise(b['contract'])['status'] == 'established':
            continue
        got = premise_status.disposition(b['contract'], verified, site=b['site'])
        if got in (LOCAL, SAMPLED):
            counted[got] += 1
    return counted


def is_btree_site(site):
    file = (site or {}).get('file', '')
    return file == 'src/collections/btree_map.rs' or file.startswith('src/collections/btree_map/') \
        or file == 'src/collections/btree_set.rs' or file.startswith('src/collections/btree_set/')


def basis(contract, site, verified):
    """LOCAL or SAMPLED for a B-tree row of a contract the checker granted, else None."""
    if not is_btree_site(site) or CONTROLS_CHECKED not in verified:
        return None
    if unmodelled(site):
        # Held back per row (coordinator decision of 2026-12-18): the grant is per contract,
        # so the hold must also apply here, where the certificate disposes of each row.
        return None
    for name in (LOCAL, SAMPLED):
        if GRANT + contract + ':' + name in verified:
            return name
    return None


def lines(result):
    """Printed lines: each granted contract with its labels; the counts that stay."""
    out = []
    for contract, row in sorted(result['contracts'].items()):
        if row['would_move']:
            out.append(f"{row['basis']} {contract} ({row['rows']} rows): statements {', '.join(row['statements'])}; "
                       f"theorems {', '.join(row['theorems'])}; " + '; '.join(row['labels']))
    out.append(f"stated: {result['stays']} rows; campaign {result['campaign']}; map-word closure "
               f"closed={str(result['map_words']['closed']).lower()} {result['map_words']['counts']}")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--local', default=str(ROOT / 'target/verification/btree-local/summary.json'),
                        help='receipt of btree_local.py --kani --verus --controls (JSON on its stdout)')
    parser.add_argument('--samples', default=str(ROOT / 'target/verification/btree-local/samples-summary.json'),
                        help='receipt of btree_local.py --samples')
    parser.add_argument('--controls', action='store_true')
    parser.add_argument('--output', default=str(ROOT / 'target/verification/btree-rowcheck/summary.json'))
    args = parser.parse_args()
    import owner_closure
    map_words = owner_closure.map_word_report(ROOT, ROOT / 'target/verification/btree-rowcheck/map-words', verus=True)
    local, samples = load(args.local), load(args.samples)
    view_builders = owner_closure.view_builder_report(ROOT, ROOT / 'target/verification/btree-rowcheck/view-builders',
                                                      map_words)
    iter_states = owner_closure.iter_state_report(ROOT, ROOT / 'target/verification/btree-rowcheck/iter-states',
                                                  map_words)
    result = evaluate(local_receipt=local, samples_receipt=samples, map_words=map_words, view_builders=view_builders,
                      iter_states=iter_states)
    result['iter_states'] = dict(closed=iter_states['closed'], builders=iter_states['builders'],
                                 reasons=iter_states['reasons'])
    result['map_words'] = dict(closed=map_words['closed'], counts=map_words['counts'])
    result['view_builders'] = dict(closed=view_builders['closed'], builders=view_builders['builders'],
                                   reasons=view_builders['reasons'])
    result['receipts'] = dict(local=args.local if local else None, samples=args.samples if samples else None)
    if args.controls:
        result['controls'] = controls(local, samples, map_words, view_builders, iter_states)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(result, indent=1) + '\n')
    print(json.dumps(dict(moved=result['moved'], would_move=result['would_move'], stays=result['stays'],
                          campaign=result['campaign'], map_words=result['map_words'],
                          controls=[(c['name'], c['detected']) for c in result.get('controls', [])]), indent=1))
    if args.controls:
        assert all(c['detected'] for c in result['controls']), 'a row-checker control was not detected'


if __name__ == '__main__':
    main()
