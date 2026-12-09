#!/usr/bin/env python3
"""The basis `auto-trait-shadow` for eight `unsafe impl Send/Sync` rows (issue #16).

Owner decisions on `claude/busy-turing-9o50cg`: the basis with its two
conditions (`a31ffad`) and the copy-witness exemption of condition 2
(`7492d77`), both in `docs/premise-proofs.md`. A row listed in `ROWS` takes
the basis only while every part holds on this source:

- (E) `scripts/auto_trait_shadow.py`, domain `owned`: the shadow types derive
  exactly the impl's bounds (the positive assertions compile, every bound
  removed fails to compile), and the domain's controls are detected.
- (O) the type's owner closure (`scripts/owner_closure.py`, closed in the
  certificate's closure report) where the decision cites one, and the charge
  closure (`scripts/charge_closure.py`, `CHARGE_CHECKED`).
- (W) `scripts/shared_writes_mir.py` passes for the type on the host MIR,
  fails on no other target that ran, and every control is detected. A target
  that is not run or gives no MIR is printed with the row as unverified
  (condition 1). Sites exempted by the copy witness are printed with the row.

Each row is pinned by its file, its impl text (whitespace removed) and its
kind; a change of the bounds or the self type unmatches the row. The stated
limits are printed with every row: a reduction argument, not a direct proof
of concurrent executions; the compiler's auto-trait derivation and MIR and
the documented behaviour of the core and alloc functions of the pinned tables
are trusted; a pointer taken out through a public unsafe or raw API is the
user's; parameter code relies on the impl's bounds.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

AUTO_TRAIT = 'auto-trait-shadow'
E_CHECKED = 'auto-trait-shadow:E:owned'
W_CONTROLS = 'auto-trait-shadow:W:controls'
LIMITS = ('reduction argument, not a direct proof of concurrent executions; trusted: the compiler auto-trait derivation '
          'and the MIR the pinned compiler prints, and the documented behaviour of the core/alloc functions of the '
          'pinned tables; a pointer taken out through a public unsafe or raw-pointer API is the user\'s responsibility; '
          'parameter-code relies on the impl bounds, which Rust enforces')


def compact(text):
    return re.sub(r'\s+', '', text or '')


def _row(file, line, mir, shadow, trait, impl, owner):
    return dict(file=file, line=line, mir=mir, shadow=shadow, trait=trait, impl=compact(impl), owner=owner)


# (file, line, MIR type path, (E) type name, trait, pinned impl text, owner closure owner or None).
ROWS = [
    _row('src/vec.rs', 93, 'vec::Vec', 'Vec', 'Send',
         'unsafe impl<T: Send, P: AllocationPolicy + Send, L: LengthPolicy + Send> Send for Vec<T, P, L> {}', 'Vec'),
    _row('src/vec.rs', 94, 'vec::Vec', 'Vec', 'Sync',
         'unsafe impl<T: Sync, P: AllocationPolicy + Sync, L: LengthPolicy + Sync> Sync for Vec<T, P, L> {}', 'Vec'),
    _row('src/deque.rs', 36, 'deque::VecDeque', 'VecDeque', 'Send',
         'unsafe impl<T: Send, P: AllocationPolicy + Send, L: LengthPolicy + Send> Send for VecDeque<T, P, L> {}', 'VecDeque'),
    _row('src/deque.rs', 40, 'deque::VecDeque', 'VecDeque', 'Sync',
         'unsafe impl<T: Sync, P: AllocationPolicy + Sync, L: LengthPolicy + Sync> Sync for VecDeque<T, P, L> {}', 'VecDeque'),
    _row('src/boxed.rs', 229, 'boxed::Box', 'Box', 'Send',
         'unsafe impl<T: ?Sized + Send, P: AllocationPolicy + Send> Send for Box<T, P> {}', None),
    _row('src/boxed.rs', 232, 'boxed::Box', 'Box', 'Sync',
         'unsafe impl<T: ?Sized + Sync, P: AllocationPolicy + Sync> Sync for Box<T, P> {}', None),
    _row('src/boxed/slice.rs', 275, 'boxed::slice::IntoIter', 'IntoIter', 'Send',
         'unsafe impl<T: Send, P: AllocationPolicy + Send> Send for IntoIter<T, P> {}', None),
    _row('src/boxed/slice.rs', 277, 'boxed::slice::IntoIter', 'IntoIter', 'Sync',
         'unsafe impl<T: Sync, P: AllocationPolicy + Sync> Sync for IntoIter<T, P> {}', None),
]
TYPES = sorted({r['mir'] for r in ROWS})


def w_token(mir, target):
    return 'auto-trait-shadow:W:%s:%s' % (mir, target)


def row(site):
    """The ROWS entry of an `unsafe_impl` site, or None."""
    if site is None or site.get('kind') != 'unsafe_impl':
        return None
    for r in ROWS:
        if site.get('file') == r['file'] and compact(site.get('expression')) == r['impl']:
            return r
    return None


def check_rows(root=ROOT):
    """Every ROWS entry is present on this source at its line, with its pinned text."""
    for r in ROWS:
        lines = (Path(root) / r['file']).read_text().split('\n')
        start = r['line'] - 1
        text = compact(' '.join(lines[start:start + 5]))
        assert text.startswith(r['impl']), ('auto-trait row moved or changed', r['file'], r['line'])
    return len(ROWS)


def charge_owners():
    import charge_closure
    return set(charge_closure.OWNERS)


def needed(r):
    import premise_status as ps
    import shared_writes_mir as swm
    return [E_CHECKED, W_CONTROLS, ps.CHARGE_CHECKED, w_token(r['mir'], swm.HOST)]


def basis(contract, site, verified, closure=None):
    """AUTO_TRAIT for a row of ROWS while every condition holds, else None."""
    r = row(site)
    if r is None:
        return None
    if not all(x in verified for x in needed(r)):
        return None
    if any(x.startswith('auto-trait-shadow:W-failed:%s:' % r['mir']) for x in verified):
        return None
    if r['owner'] is not None and not (closure or {}).get(r['owner'], {}).get('closed'):
        return None
    if r['shadow'] not in charge_owners():
        return None
    return AUTO_TRAIT


def run(root=ROOT, out=None):
    """Run (E) and (W) with their controls; returns (report, verified tokens)."""
    import auto_trait_shadow as ats
    import shared_writes_mir as swm
    out = Path(out or (ROOT / 'target/verification/auto-trait-basis'))
    out.mkdir(parents=True, exist_ok=True)
    check_rows(root)
    tokens = set()
    e = ats.check(root, 'owned', out / 'E')
    e['controls'] = ats.controls('owned')
    e_ok = bool(e.get('passes')) and all(c['detected'] for c in e['controls'])
    covered = {(n['type'], n['trait']) for n in e.get('negatives', [])}
    if e_ok and all((r['shadow'], r['trait']) in covered for r in ROWS):
        tokens.add(E_CHECKED)
    targets = {}
    for target in swm.TARGETS:
        try:
            res = swm.check(TYPES, root=root, target=target)
        except swm.MirError as err:
            targets[target] = dict(status='unverified', reason='no MIR: ' + str(err)[:300])
            continue
        types = {}
        for t, v in res['types'].items():
            types[t] = dict(passes=v['passes'], counts=v['counts'],
                            exempt=[dict(function=x['function'], op=x['op'], text=x['text'])
                                    for x in v['findings'] if x['kind'] == 'exempt'],
                            failures=[dict(kind=x['kind'], function=x['function'], op=x['op'])
                                      for x in v['findings'] if x['kind'] in ('violation', 'unresolved')])
            tokens.add(w_token(t, target) if v['passes'] else 'auto-trait-shadow:W-failed:%s:%s' % (t, target))
        targets[target] = dict(status='run', meta=res['meta'], types=types)
    controls = swm.controls()
    if controls and all(c['detected'] for c in controls):
        tokens.add(W_CONTROLS)
    report = dict(rows=[dict(r) for r in ROWS], E=dict(passes=e_ok, impls=e.get('impls'), negatives=len(e.get('negatives', [])),
                                                    controls=e['controls']),
                  W=dict(targets=targets, controls=controls), tokens=sorted(tokens), limits=LIMITS)
    (out / 'summary.json').write_text(json.dumps(report, indent=1) + '\n')
    return report, tokens


def lines(report, dispositions=None):
    """The printed lines of every row: its basis or why not, unverified targets, exempted sites, limits."""
    import shared_writes_mir as swm
    out = []
    for r in ROWS:
        where = '%s:%d %s for %s' % (r['file'], r['line'], r['trait'], r['shadow'])
        disp = (dispositions or {}).get((r['file'], r['line']), '?')
        out.append('%s: %s' % (where, disp))
        for target in swm.TARGETS:
            t = report['W']['targets'].get(target, dict(status='unverified', reason='not run'))
            if t['status'] != 'run':
                out.append('    (W) %s: unverified (%s)' % (target, t['reason'][:120]))
                continue
            v = t['types'][r['mir']]
            out.append('    (W) %s: %s' % (target, 'pass' if v['passes'] else 'FAIL ' + json.dumps(v['failures'])[:200]))
            for x in v['exempt']:
                out.append('        exempt (copy witness) %s | %s' % (x['function'], x['text']))
        out.append('    limits: ' + LIMITS)
    return out


def main():
    report, tokens = run()
    for line in lines(report):
        print(line)
    print('tokens:', ', '.join(sorted(tokens)))
    ok = E_CHECKED in tokens and W_CONTROLS in tokens and all(
        w_token(t, __import__('shared_writes_mir').HOST) in tokens for t in TYPES)
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
