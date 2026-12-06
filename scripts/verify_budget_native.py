#!/usr/bin/env python3
"""Verify actual local-budget Rust transitions, including an unmodeled-branch control.

The runtime numeric functions have direct Verus dual specifications. Caller's
charge ownership, allocator and unsafe payload operations have separate checks.
"""
import argparse, fcntl, hashlib, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HARNESSES = [
    'proofs::budget_arithmetic_and_raii',
    'budget::panic_proofs::reservation_and_commit_preserve_every_valid_state',
    'budget::panic_proofs::release_preserves_every_valid_owned_charge_partition',
    'budget::panic_proofs::every_other_owner_transition_preserves_existing_entitlements',
    # The real-build LedgerCell over every machine word (issue #16 unit 2);
    # their assertions are pinned by scripts/ledger_cell_spec.py.
    'budget::ledger_cell::proofs::ledger_cell_new_holds_every_word',
    'budget::ledger_cell::proofs::ledger_cell_get_reads_without_writing',
    'budget::ledger_cell::proofs::ledger_cell_set_stores_every_word_and_leaves_other_cells',
    'budget::ledger_cell::proofs::ledger_cell_debug_reads_without_writing',
    # Determinism of AllocationPolicy::budget on the real policies (issue #16
    # unit 2, third set of decisions of 2026-11-30); pinned by scripts/policy_spec.py.
    'budget::owned::proofs::owned_budget_names_one_ledger_on_every_call',
    'budget::owned::proofs::owned_concurrent_budget_names_one_ledger_on_every_call',
    'budget::owned::proofs::budget_and_unmetered_name_one_ledger_on_every_call',
    'budget::owned::proofs::concurrent_budget_names_one_ledger_on_every_call',
    'budget::owned::proofs::reference_policies_name_one_ledger_on_every_call',
    'budget::owned::proofs::reference_concurrent_policies_name_one_ledger_on_every_call',
]
# The charge harnesses of the Box and Vec owners (pinned-ownership-induction (b));
# pinned by scripts/charge_closure.py.
sys.path.insert(0, str(ROOT / 'scripts'))
import charge_closure
HARNESSES += sorted(charge_closure.harness_names())


def harness_blocks(text):
    """Kani log text of each checked harness."""
    parts = re.split(r'(?m)^Checking harness ([\w:]+)\.\.\.$', text)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2)}


def covers_satisfied(text, harnesses):
    """Every cover property of each listed harness is satisfied (no vacuous success path)."""
    blocks = harness_blocks(text)
    for harness in harnesses:
        m = re.search(r'\*\* (\d+) of (\d+) cover properties satisfied', blocks.get(harness, ''))
        assert m and m.group(1) == m.group(2) and int(m.group(2)) >= 1, ('cover property not satisfied', harness)


LOOP_CONTRACTS = '--cfg jzap_loop_contracts'
# Flags or settings that would turn the unwinding assertions off (or pass raw
# CBMC options that could): none of them may appear in a command or in Cargo.toml.
UNWINDING_OFF = ('--no-unwinding-checks', 'no-unwinding-checks', 'unwinding-checks', '--no-unwinding-assertions',
                 'no-unwinding-assertions', '--cbmc-args', 'cbmc-args', '--no-assertions', 'unwinding')


def plan():
    """The Kani invocations: (log, cargo features, RUSTFLAGS or None, harnesses). Every
    harness runs with the loop contracts except the pinned UNROLLED_HARNESSES, which
    run in their own invocation without them (owner approval of 2026-12-06)."""
    std_only = set(charge_closure.STD_HARNESSES)
    unrolled = set(charge_closure.UNROLLED_HARNESSES)
    return [('native.log', [], LOOP_CONTRACTS, [h for h in HARNESSES if h not in std_only | unrolled]),
            ('native-std.log', ['--features', 'std'], LOOP_CONTRACTS, [h for h in HARNESSES if h in std_only]),
            ('native-unrolled.log', [], None, [h for h in HARNESSES if h in unrolled])]


def command(features, harnesses, extra=()):
    out = ['cargo', 'kani', '--lib', *features, '-Z', 'loop-contracts', '--exact', *extra]
    for harness in harnesses:
        out += ['--harness', harness]
    return out


def check_plan(invocations, cargo_toml):
    """Refuse a plan that runs a harness twice or not at all, runs an unlisted harness
    without the loop contracts (or a listed one with them), sets other RUSTFLAGS, or
    turns the unwinding assertions off."""
    unrolled = sorted(charge_closure.UNROLLED_HARNESSES)
    names = [h for _, _, _, group, _ in invocations for h in group]
    assert sorted(names) == sorted(HARNESSES) and len(names) == len(set(names)), 'a harness runs twice or not at all'
    without = sorted(h for _, _, flags, group, _ in invocations if flags is None for h in group)
    assert without == unrolled, ('harness run without the loop contracts is not in UNROLLED_HARNESSES', without)
    for _, _, flags, group, cmd in invocations:
        assert flags in (LOOP_CONTRACTS, None), ('other RUSTFLAGS', flags)
        assert not any(off in arg for arg in cmd for off in UNWINDING_OFF), ('unwinding assertions turned off', cmd)
        assert cmd == command(cmd[3:cmd.index('-Z')], group), ('command differs from the pinned form', cmd)
    assert not any(off in cargo_toml for off in UNWINDING_OFF), 'Cargo.toml turns the unwinding assertions off'


def check_logs(texts):
    """Each log checked exactly the harnesses of its invocation."""
    for (log_name, _, _, group, _), text in texts:
        checked = sorted(re.findall(r'(?m)^Checking harness ([\w:]+)\.\.\.$', text))
        assert checked == sorted(group), ('harnesses checked differ from the invocation', log_name, checked)


def expected_controls():
    """Names of the Kani controls a --mutations run records, in run order."""
    import policy_spec
    return (['unmodeled-reserve-panic', 'ledger-cell-get-changed', policy_spec.CONTROL]
            + sorted(charge_closure.CONTROLS) + ['unrolled-unwind-too-small'])


PLAN_CONTROLS = ['unlisted-harness-without-loop-contracts', 'listed-harness-with-loop-contracts', 'unwinding-checks-off',
                 'unwinding-assertions-off-by-cbmc-args', 'unwinding-checks-off-in-cargo-toml']


def plan_controls(invocations, cargo_toml):
    """The plan check refuses each listed change (no Kani run)."""
    out = []
    unrolled = next(i for i in invocations if i[2] is None)
    other = next(h for h in invocations[0][3])
    for name, changed, toml in (
            ('unlisted-harness-without-loop-contracts',
             [(l, f, r, [x for x in g if x != other], c if r is None else command(f, [x for x in g if x != other])) for l, f, r, g, c in invocations[:1]]
             + [(l, f, r, g + [other], command(f, g + [other])) if r is None else (l, f, r, g, c) for l, f, r, g, c in invocations[1:]], cargo_toml),
            ('listed-harness-with-loop-contracts',
             [(l, f, LOOP_CONTRACTS, g, c) if r is None else (l, f, r, g, c) for l, f, r, g, c in invocations], cargo_toml),
            ('unwinding-checks-off', [(l, f, r, g, command(f, g, ['--no-unwinding-checks'])) if r is None else (l, f, r, g, c)
                                      for l, f, r, g, c in invocations], cargo_toml),
            ('unwinding-assertions-off-by-cbmc-args', [(l, f, r, g, c + ['--cbmc-args', '--no-unwinding-assertions']) if r is None else (l, f, r, g, c)
                                                       for l, f, r, g, c in invocations], cargo_toml),
            ('unwinding-checks-off-in-cargo-toml', invocations, cargo_toml + '\n[package.metadata.kani.flags]\nno-unwinding-checks = true\n')):
        try:
            check_plan(changed, toml)
        except AssertionError as error:
            out.append(dict(name=name, refused=True, reason=str(error)[:200]))
            continue
        raise AssertionError(('plan control not refused', name))
    assert unrolled[3], 'no unrolled harness'
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    out = ROOT / 'target/verification/budget-native'
    out.mkdir(parents=True, exist_ok=True)
    lock = (out / '.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    (out / 'summary.json').unlink(missing_ok=True)
    files = sorted((ROOT / 'src').rglob('*.rs')) + [ROOT / 'Cargo.toml', ROOT / 'Cargo.lock', Path(__file__)]
    digest = lambda: hashlib.sha256(b''.join(str(p.relative_to(ROOT)).encode()+b'\0'+p.read_bytes() for p in files)).hexdigest()
    before = digest()
    env = dict(os.environ, RUSTFLAGS=LOOP_CONTRACTS)
    env.pop('CARGO_ENCODED_RUSTFLAGS', None)
    # The OsStr and Path charge harnesses need the `std` feature: they run in a
    # second invocation with `--features std`. The UNROLLED_HARNESSES run in a
    # third invocation without `--cfg jzap_loop_contracts` (no RUSTFLAGS), in
    # their own target directory; unwinding assertions stay on in every one.
    invocations = [(l, f, r, g, command(f, g)) for l, f, r, g in plan()]
    cargo_toml = (ROOT / 'Cargo.toml').read_text()
    check_plan(invocations, cargo_toml)
    plan_checks = plan_controls(invocations, cargo_toml)
    text = ''
    logs = []
    for invocation in invocations:
        log_name, features, flags, group, cmd = invocation
        if flags is None:
            run_env = {k: v for k, v in env.items() if k != 'RUSTFLAGS'}
            run_env['CARGO_TARGET_DIR'] = str(ROOT / 'target/kani-unrolled')
        else:
            run_env = dict(env, RUSTFLAGS=flags)
        with (out / log_name).open('w') as log:
            result = subprocess.run(cmd, cwd=ROOT, env=run_env, stdout=log, stderr=log)
        part = (out / log_name).read_text()
        group_count = len(group)
        assert result.returncode == 0 and f'Complete - {group_count} successfully verified harnesses, 0 failures, {group_count} total.' in part, \
            f'actual budget verification failed; see {log_name}'
        logs.append((invocation, part))
        text += part
    check_logs(logs)
    count = len(HARNESSES)
    import sys
    sys.path.insert(0, str(ROOT / 'scripts'))
    import ledger_cell_spec
    assert sorted(h for h in HARNESSES if h.startswith(ledger_cell_spec.HARNESS_MODULE + '::')) == ledger_cell_spec.harness_names(), 'LedgerCell harness list differs from the pinned clauses'
    cell_spec = ledger_cell_spec.check(ROOT)
    import policy_spec
    assert sorted(h for h in HARNESSES if h.startswith(policy_spec.HARNESS_MODULE + '::')) == policy_spec.harness_names(), 'policy harness list differs from the pinned specification'
    determinism = policy_spec.check(ROOT)
    covers_satisfied(text, determinism['covered'])
    covers_satisfied(text, charge_closure.harness_names())
    controls = []
    if args.mutations:
        with tempfile.TemporaryDirectory(prefix='jzap-budget-native-') as temporary:
            work = Path(temporary)
            for folder in ('src', 'examples'):
                shutil.copytree(ROOT / folder, work / folder)
            for name in ('Cargo.toml', 'Cargo.lock'):
                shutil.copy(ROOT / name, work / name)
            path = work / 'src/budget.rs'
            source = path.read_text()
            anchor = '        Ok(Reservation {\n'
            assert source.count(anchor) == 1, 'budget control anchor requires review'
            injected = '        if bytes == 1 { panic!("unmodeled admission side effect"); }\n'
            source = source.replace(anchor, injected + anchor)
            path.write_text(source)
            line = source[:source.index(injected)].count('\n') + 1
            mutant_env = dict(env, CARGO_TARGET_DIR=str(out / 'mutant-target'))
            mutation = ['cargo', 'kani', '--manifest-path', str(work / 'Cargo.toml'), '--lib', '-Z', 'loop-contracts', '--exact', '--harness', HARNESSES[1]]
            with (out / 'mutation.log').open('w') as log:
                result = subprocess.run(mutation, cwd=ROOT, env=mutant_env, stdout=log, stderr=log)
            text = (out / 'mutation.log').read_text()
            assert result.returncode != 0 and 'Complete - 0 successfully verified harnesses, 1 failures, 1 total.' in text, 'mutation did not reach the expected solver failure'
            assert re.search(r'Check \d+: budget::MemoryBudget::reserve.assertion.\d+\s+- Status: FAILURE', text)
            assert re.search(r'Location: src/budget\.rs:'+str(line)+r':\d+ in function budget::MemoryBudget::reserve', text), 'mutation failed at a different location'
            controls.append(dict(name='unmodeled-reserve-panic', detected=True, location=f'src/budget.rs:{line}'))
            # A changed real-build LedgerCell body must fail its Kani harness.
            cell = work / 'src/budget/ledger_cell.rs'
            cell_source = cell.read_text()
            cell_anchor = '        self.0.get()\n'
            assert cell_source.count(cell_anchor) == 1, 'LedgerCell control anchor requires review'
            cell.write_text(cell_source.replace(cell_anchor, '        self.0.get() ^ 1\n'))
            cell_harness = 'budget::ledger_cell::proofs::ledger_cell_new_holds_every_word'
            mutation = ['cargo', 'kani', '--manifest-path', str(work / 'Cargo.toml'), '--lib', '-Z', 'loop-contracts', '--exact', '--harness', cell_harness]
            with (out / 'mutation-ledger-cell.log').open('w') as log:
                result = subprocess.run(mutation, cwd=ROOT, env=mutant_env, stdout=log, stderr=log)
            text = (out / 'mutation-ledger-cell.log').read_text()
            assert result.returncode != 0 and 'Complete - 0 successfully verified harnesses, 1 failures, 1 total.' in text, 'LedgerCell mutation did not reach the expected solver failure'
            controls.append(dict(name='ledger-cell-get-changed', detected=True, harness=cell_harness))
            # A changed real OwnedBudget::budget must fail its determinism harness
            # (instantiated-kani@method, scripts/policy_spec.py).
            # Isolate this control: undo the two earlier mutations of the copy.
            path.write_text((ROOT / 'src/budget.rs').read_text())
            cell.write_text((ROOT / 'src/budget/ledger_cell.rs').read_text())
            owned = work / policy_spec.SOURCE
            owned_source = owned.read_text()
            assert owned_source.count(policy_spec.CONTROL_ANCHOR) == 1, 'OwnedBudget control anchor requires review'
            owned.write_text(owned_source.replace(policy_spec.CONTROL_ANCHOR, '        Accounting::Unmetered\n'))
            owned_harness = policy_spec.HARNESS_MODULE + '::' + policy_spec.CONTROL_HARNESS
            mutation = ['cargo', 'kani', '--manifest-path', str(work / 'Cargo.toml'), '--lib', '-Z', 'loop-contracts', '--exact', '--harness', owned_harness]
            with (out / 'mutation-owned-budget.log').open('w') as log:
                result = subprocess.run(mutation, cwd=ROOT, env=mutant_env, stdout=log, stderr=log)
            text = (out / 'mutation-owned-budget.log').read_text()
            assert result.returncode != 0 and 'Complete - 0 successfully verified harnesses, 1 failures, 1 total.' in text, 'OwnedBudget mutation did not reach the expected solver failure'
            failures = re.findall(r'Status: FAILURE\s+- Description: "([^"]*)"\s+- Location: (\S+)', text)
            assert failures and all(d.startswith('assertion failed: matches!') and loc.startswith(policy_spec.PROOFS + ':')
                                    for d, loc in failures), ('OwnedBudget mutation failed elsewhere', failures)
            controls.append(dict(name=policy_spec.CONTROL, detected=True, harness=owned_harness))
            owned.write_text((ROOT / policy_spec.SOURCE).read_text())
            # Charge controls 3 to 5 of pinned-ownership-induction: each changed Box
            # body must fail an assertion of its charge harness.
            for name, control in sorted(charge_closure.CONTROLS.items()):
                target = work / control['file']
                original = (ROOT / control['file']).read_text()
                assert original.count(control['old']) == 1, ('charge control anchor requires review', name)
                target.write_text(original.replace(control['old'], control['new']))
                harness = charge_closure.qualify(control['harness'])
                mutation = ['cargo', 'kani', '--manifest-path', str(work / 'Cargo.toml'), '--lib', '-Z', 'loop-contracts', '--exact', '--harness', harness]
                with (out / f'mutation-{name}.log').open('w') as log:
                    result = subprocess.run(mutation, cwd=ROOT, env=mutant_env, stdout=log, stderr=log)
                text = (out / f'mutation-{name}.log').read_text()
                target.write_text(original)
                assert result.returncode != 0 and 'Complete - 0 successfully verified harnesses, 1 failures, 1 total.' in text, ('charge control not detected', name)
                failures = re.findall(r'Status: FAILURE\s+- Description: "([^"]*)"\s+- Location: (\S+)', text)
                assert any(d.startswith('assertion failed: committed(ledger) ==') and loc.startswith(control.get('proofs', charge_closure.PROOFS) + ':')
                           for d, loc in failures), ('charge control failed elsewhere', name, failures)
                controls.append(dict(name=name, detected=True, harness=harness))
            # The unrolled invocation keeps the unwinding assertions: the exchange
            # harness with too small a bound for the swap loop must fail one.
            name, harness = 'unrolled-unwind-too-small', charge_closure.DQ_EXCHANGE[0]
            target = work / charge_closure.DEQUE_PROOFS
            original = (ROOT / charge_closure.DEQUE_PROOFS).read_text()
            anchor = '#[kani::unwind(8)]\nfn deque_try_clone_from_exchange_fixed() {\n'
            assert original.count(anchor) == 1, 'unrolled control anchor requires review'
            target.write_text(original.replace(anchor, anchor.replace('(8)', '(2)')))
            unrolled_env = {k: v for k, v in mutant_env.items() if k != 'RUSTFLAGS'}
            unrolled_env['CARGO_TARGET_DIR'] = str(out / 'mutant-target-unrolled')
            mutation = command([], [harness])
            mutation[2:2] = ['--manifest-path', str(work / 'Cargo.toml')]
            with (out / f'mutation-{name}.log').open('w') as log:
                result = subprocess.run(mutation, cwd=ROOT, env=unrolled_env, stdout=log, stderr=log)
            text = (out / f'mutation-{name}.log').read_text()
            target.write_text(original)
            assert result.returncode != 0 and 'Complete - 0 successfully verified harnesses, 1 failures, 1 total.' in text, ('unrolled control not detected', name)
            failures = re.findall(r'Status: FAILURE\s+- Description: "([^"]*)"', text)
            assert failures and all(f.startswith('unwinding assertion loop') for f in failures), ('unrolled control failed elsewhere', failures)
            controls.append(dict(name=name, detected=True, harness=harness))
    assert digest() == before, 'budget verification inputs changed'
    assert [c['name'] for c in plan_checks] == PLAN_CONTROLS, 'plan controls changed'
    assert not args.mutations or [c['name'] for c in controls] == expected_controls(), ('Kani controls changed', [c['name'] for c in controls])
    report = dict(status='pass', source_sha256=before, source_unchanged=True,
                  kani_harnesses=HARNESSES, controls=controls, plan_controls=plan_checks,
                  invocations=[dict(log=l, features=f, rustflags=r, harnesses=g, command=c) for l, f, r, g, c in invocations],
                  unrolled={h: dict(unwind=u, basis=b) for h, (u, b) in charge_closure.UNROLLED_HARNESSES.items()}, mutations_run=args.mutations, ledger_cell_spec=cell_spec, policy_spec=determinism,
                  scope='Actual Rust transitions over valid local-budget word states; charge ownership is a release precondition, with caller conservation checked separately.')
    (out / 'summary.json').write_text(json.dumps(report, indent=2)+'\n')
    print(f'{count} actual Rust budget harnesses passed; unmodeled-branch control='+str(bool(controls)), flush=True)


if __name__ == '__main__':
    main()
