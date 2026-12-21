#!/usr/bin/env python3
"""Exercise selection and real process failures without invoking Rust tools."""
import contextlib,io,json,sys,tempfile,unittest
from unittest.mock import patch
from pathlib import Path
from verify import ROOT,AREAS,CHECKS,FULL,execute,plan,prepare_python_modules
import re,shutil
def compact_text(text):
    return re.sub(r'\s+', '', text)
class ReplayTests(unittest.TestCase):
    def test_throughput_profiles_keep_loop_alignment_opt_in(self):
        import importlib.util
        spec=importlib.util.spec_from_file_location('prepare_range',ROOT/'tools/throughput-analysis/prepare_range.py')
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.selected_profiles('both'),{'default','aligned'})
        for profile in ('default','aligned','loops32'):
            self.assertEqual(module.selected_profiles(profile),{profile})

    def test_box_kani_names_every_box_harness_and_enables_loop_contracts(self):
        jobs=plan('box',['kani'],ROOT/'target/probe')
        self.assertEqual(len(jobs),8)
        for job in jobs:
            self.assertIn('--exact' if not job['command'][job['command'].index('--harness')+1].endswith('::') else '--harness',job['command'])
            loop='loop-contracts' in job['command']
            self.assertEqual(loop,job['environment'].get('RUSTFLAGS')=='--cfg jzap_loop_contracts')
        self.assertEqual(sum('loop-contracts' in job['command'] for job in jobs),3)

    def test_explicit_runtime_targets_remain_partial_and_isolated(self):
        for area in ('vec','all'):
            for job in plan(area,['tests','miri','miri-32','miri-tree','asan'],ROOT/'target/probe',['vec']):
                self.assertEqual(job['command'].count('--test'),1)
                self.assertIn('vec',job['command'])
                self.assertNotIn('vec_properties',job['command'])
                if job['name'].startswith('miri'):
                    self.assertEqual(job['environment']['PROPTEST_DISABLE_FAILURE_PERSISTENCE'],'1')
                    self.assertEqual(job['environment']['PROPTEST_RNG_SEED'],'1')
                    self.assertNotIn('disable-isolation',job['environment']['MIRIFLAGS'])
                    self.assertEqual(job['environment']['PROPTEST_RNG_ALGORITHM'],'xs')
                    for name in ('PROPTEST_DISABLE_FAILURE_PERSISTENCE','PROPTEST_RNG_SEED','PROPTEST_RNG_ALGORITHM'):
                        self.assertIn('-Zmiri-env-forward='+name,job['environment']['MIRIFLAGS'])
        for targets,checks in [(['shared'],['miri']),(['vec','vec'],['tests']),([],['tests']),(['vec'],['certificate']),(['vec'],['verus'])]:
            with self.assertRaises(ValueError):plan('vec',checks,ROOT/'target/probe',targets)

    def test_state_composition_compiles_the_original_crate(self):
        from verus_composition import run
        # Patching subprocess.run replaces it for every module, including the
        # rustc queries of the std specification build, so that build is
        # replaced too and only its import flags are checked here.
        flags=['--import','jzap_verus_std_specs=specs.vir']
        with patch('verus_composition.verus_std_specs.build',return_value=flags) as specs, \
             patch('verus_composition.subprocess.run') as invoke:
            command,_=run('verus',ROOT,ROOT/'target/calls.rs','actual_product',{})
            specs.assert_called_once_with('verus')
            self.assertEqual(command[-len(flags):],flags)
            self.assertIn(str(ROOT/'src/lib.rs'),command)
            self.assertIn('--no-cheating',command)
            self.assertNotIn('--verify-module',command)
            self.assertEqual(invoke.call_args.kwargs['env']['JZAP_PROOF_COMPOSITION'],str(ROOT/'target/calls.rs'))
            self.assertEqual(invoke.call_args.kwargs['cwd'],ROOT)

    def test_migrated_direct_groups_are_selectable_without_legacy_models(self):
        job=plan('foundation',['direct-source'],ROOT/'target/probe')[0]
        self.assertEqual(job['kind'],'direct-product-source-proof')
        self.assertIn('verify_source.py',' '.join(job['command']))
        self.assertIn('slot',job['command'])
        self.assertIn('init-prefix',plan('box',['direct-source'],ROOT/'target/probe')[0]['command'])
        self.assertIn('clone',job['command'])
        self.assertIn('vec-cursors',job['command'])
        self.assertEqual(plan('vec',['models'],ROOT/'target/probe')[0]['kind'],'direct-product-source-proof')
        self.assertIn('budget',job['command'])
        self.assertIn('vec-geometry',plan('vec',['direct-source'],ROOT/'target/probe')[0]['command'])
        for group in ('vec-compaction','vec-compaction-values','vec-extraction','vec-extraction-values','vec-staging'):
            self.assertIn(group,plan('vec',['direct-source'],ROOT/'target/probe')[0]['command'])
        self.assertIn('vec-geometry',plan('vec',['verus'],ROOT/'target/probe')[0]['command'])
        self.assertIn('budget',plan('budget',['direct-source'],ROOT/'target/probe')[0]['command'])
        self.assertNotIn('verify_verus.py',' '.join(job['command']))
        self.assertNotIn('source_certificate.py',' '.join(job['command']))
        self.assertIn('btree-search-cursors',plan('btree',['direct-source'],ROOT/'target/probe')[0]['command'])
        self.assertIn('btree-plan-counts',plan('btree',['direct-source'],ROOT/'target/probe')[0]['command'])
        self.assertIn('btree-frontiers',plan('btree',['direct-source'],ROOT/'target/probe')[0]['command'])
        self.assertIn('btree-delete-decisions',plan('btree',['direct-source'],ROOT/'target/probe')[0]['command'])
        self.assertIn('btree-packed-shape',plan('btree',['direct-source'],ROOT/'target/probe')[0]['command'])
        self.assertIn('btree-node-spans',plan('btree',['direct-source'],ROOT/'target/probe')[0]['command'])
        self.assertIn('btree-search-cursors',plan('btree',['verus'],ROOT/'target/probe')[0]['command'])
        self.assertIn('btree-plan-counts',plan('btree',['verus'],ROOT/'target/probe')[0]['command'])
        for area in ('btree','btree-set'):
            self.assertIn('btree-node-spans',plan(area,['verus'],ROOT/'target/probe')[0]['command'])
        with self.assertRaises(ValueError):plan('hash-map',['direct-source'],ROOT/'target/probe')

    def test_certificate_runs_every_closure_group_and_pins_its_controls(self):
        import verify_source
        from source_certificate import FOUNDATION_CONTROLS, FOUNDATION_GROUPS
        self.assertIn('vec-element-loops', FOUNDATION_GROUPS)
        self.assertTrue(set(FOUNDATION_GROUPS) <= set(verify_source.GROUPS))
        self.assertEqual(FOUNDATION_CONTROLS,
                         sum(row[1] in FOUNDATION_GROUPS for row in verify_source.CONTROLS))
        # Every group that holds a closure harness is one the certificate runs.
        self.assertTrue(set(verify_source.CLOSURE) | set(verify_source.EXTRA) <= set(FOUNDATION_GROUPS))
        for area in ('vec', 'foundation', 'all'):
            self.assertIn('vec-element-loops', plan(area, ['direct-source'], ROOT/'target/probe')[0]['command'])
        for area in ('deque', 'foundation', 'all'):
            self.assertIn('deque-closure', plan(area, ['direct-source'], ROOT/'target/probe')[0]['command'])
        for area in ('binary-heap', 'foundation', 'all'):
            self.assertIn('heap-closure', plan(area, ['direct-source'], ROOT/'target/probe')[0]['command'])
        for area in ('scratch-slice', 'foundation', 'all'):
            self.assertIn('scratch-closure', plan(area, ['direct-source'], ROOT/'target/probe')[0]['command'])

    def test_string_model_harnesses_are_selected_by_exact_name(self):
        # Issue #16, unit 9: a harness added under string::proofs:: must not
        # change the selection or count of the nine String model harnesses.
        import verify
        import verify_string
        self.assertEqual(['string::proofs::' + n for n in verify.STRING_MODEL_HARNESSES], verify_string.HARNESSES)
        self.assertEqual(len(verify_string.HARNESSES), 9)
        jobs = [j for j in plan('string', ['kani'], ROOT/'target/probe') if 'kani' in j['command']]
        self.assertEqual(len(jobs), 1)
        self.assertIn('--exact', jobs[0]['command'])
        self.assertNotIn('--cbmc-args', jobs[0]['command'])
        self.assertEqual([jobs[0]['command'][i + 1] for i, a in enumerate(jobs[0]['command']) if a == '--harness'],
                         verify_string.HARNESSES)
        source = (ROOT / 'scripts/verify_string.py').read_text()
        self.assertIn("'--exact',*[a for n in HARNESSES for a in ('--harness',n)]", source)
        self.assertNotIn("'--harness','string::proofs::'", source)

    def test_shared_raw_count_rows_are_exactly_the_public_unsafe_caller_contract(self):
        # Issue #16, unit 6: the one unsafe block of Strong::try_increment_strong_count and of
        # Strong::decrement_strong_count is bound to its own contract, whose requires is
        # exactly the documented contract of the public unsafe caller.
        import shutil
        import premise_status
        import shared_bindings
        from premise_status import STATED_NOT_PROVED, TRUSTED, UNPROVED, check_trusted, disposition
        names = {'try_increment_strong_count': 'shared_raw_increment_caller',
                 'decrement_strong_count': 'shared_raw_decrement_caller'}
        self.assertEqual(shared_bindings.RAW_COUNT, names)
        bound = [(r['site'], r['contract']) for r in shared_bindings.check() if r['contract'] in names.values()]
        self.assertEqual(sorted((s['function'], re.sub(r'\s+', '', s['expression']), c) for s, c in bound),
                         [('decrement_strong_count', 'unsafe{Self::from_raw(ptr)}', 'shared_raw_decrement_caller'),
                          ('try_increment_strong_count', 'unsafe{counts(ptr)}', 'shared_raw_increment_caller')])
        self.assertEqual({n: check_trusted(ROOT)[n] for n in names.values()},
                         dict.fromkeys(names.values(), 'public-unsafe-caller'))
        check_trusted(ROOT, bound)
        for function, name in names.items():
            self.assertEqual(disposition(name, {name}), TRUSTED)
            self.assertEqual(disposition(name, set()), UNPROVED)
            site = dict(file='src/shared.rs', function=function, context='Strong < T , C , P >')
            # A row of another function, file or type is refused; so is the other function's row.
            other = [f for f in names if f != function][0]
            for moved in (dict(site, function='from_raw'), dict(site, function=other), dict(site, file='src/shared/value.rs'),
                          dict(site, context='Weak < T , C , P >')):
                with self.assertRaisesRegex(AssertionError, 'outside its public unsafe fn'):
                    check_trusted(ROOT, [(moved, name)])
        # The contracts the two rows were bound to stay stated.
        for old in ('shared_header_caller', 'shared_typed_transfer', 'shared_count_credit'):
            self.assertEqual(disposition(old, {old}), STATED_NOT_PROVED)
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
            shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
            shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
            model = Path(tmp) / 'tools/memory-proof/shared.verus.rs'
            text = model.read_text()
            for name in names.values():
                old = 'fn ' + name + '(h:RawStorage,strong:usize)->(address:usize)\n    requires shared_raw_credit_contract(h,strong),\n'
                self.assertEqual(text.count(old), 1)
                head = old.split('    requires')[0]
                # A second conjunct, a conjunct before the item, and another premise are refused.
                for changed in ('    requires shared_raw_credit_contract(h,strong), strong>1,\n',
                                '    requires raw_valid(h), shared_raw_credit_contract(h,strong),\n',
                                '    requires raw_valid(h),\n'):
                    model.write_text(text.replace(old, head + changed))
                    with self.assertRaisesRegex(AssertionError, 'not exactly its item'):
                        check_trusted(tmp)
            model.write_text(text.replace('    raw_valid(h) && strong>=1\n', '    raw_valid(h) && strong>=1 && h.cap==1\n'))
            with self.assertRaisesRegex(AssertionError, 'spec changed'):
                check_trusted(tmp)
            model.write_text(text)
            product = Path(tmp) / 'src/shared.rs'
            source = product.read_text()
            for function in names:
                product.write_text(source.replace('pub unsafe fn ' + function + '(', 'pub(crate) unsafe fn ' + function + '('))
                with self.assertRaisesRegex(AssertionError, 'not the public unsafe fn'):
                    check_trusted(tmp)
            # The documented contract is pinned: a weaker # Safety text is refused.
            for old, new in (('/// ptr names a live allocation of this exact type with an existing strong\n',
                              '/// ptr names an allocation of this exact type.\n'),
                             ('/// ptr owns one live strong credit of this exact type, which is consumed.\n',
                              '/// ptr is a control pointer.\n')):
                self.assertEqual(source.count(old), 1)
                product.write_text(source.replace(old, new))
                with self.assertRaisesRegex(AssertionError, 'documented contract of the public unsafe fn changed'):
                    check_trusted(tmp)
            # The body is pinned: a function that derives the pointer itself is refused.
            for old, new in (('let (strong, weak) = unsafe { counts(ptr) };\n        if strong.upgrade(weak)? {',
                              'let (strong, weak) = unsafe { counts(ptr.cast()) };\n        if strong.upgrade(weak)? {'),
                             ('drop(unsafe { Self::from_raw(ptr) });', 'drop(unsafe { Self::from_raw(ptr.cast()) });')):
                self.assertEqual(source.count(old), 1)
                product.write_text(source.replace(old, new))
                with self.assertRaisesRegex(AssertionError, 'public unsafe fn body changed'):
                    check_trusted(tmp)
            product.write_text(source)
            check_trusted(tmp)
        saved = dict(premise_status.TRUST_BOUNDARY)
        try:
            premise_status.TRUST_BOUNDARY['shared_raw_decrement_caller'] = 'core-semantics-of-nonnull'
            with self.assertRaisesRegex(AssertionError, 'outside the fixed list'):
                check_trusted(ROOT)
        finally:
            premise_status.TRUST_BOUNDARY.clear()
            premise_status.TRUST_BOUNDARY.update(saved)

    def test_credit_closure_pins_every_rc_handle_and_counter_site(self):
        # Issue #16, unit 6 (owner decision 1 of 2026-12-08): the Rc credit closure.
        import credit_closure as cc
        rows = cc.check(ROOT)
        self.assertEqual(len(rows), 90)
        self.assertEqual({d: sum(r['disposition'] == d for r in rows) for d in ('harness', 'trust', 'arc', 'other')},
                         {'harness': 84, 'trust': 2, 'arc': 2, 'other': 2})
        self.assertEqual(len(cc.HARNESSES), 15)
        # Every harness is needed by a site, and the closure is open without any one of them.
        verified = {'kani:' + cc.qualify(n) for n in cc.HARNESSES}
        state = cc.status(verified, ROOT, rows)
        self.assertEqual((state['state'], state['waiting'], state['arc']), ('closed+trust', [], ['arc_unsize', 'arc_weak_unsize']))
        self.assertEqual(state['trust'], [('src/shared.rs', 'Strong<T,C,P>', 'from_raw'), ('src/shared.rs', 'Weak<T,C,P>', 'from_raw')])
        self.assertEqual(cc.status(set(), ROOT, rows)['state'], 'open')
        # The deliberate defects: 10 on copies of the tree, 5 on the tables, 1 on the verified set.
        refused = cc.controls(ROOT)
        self.assertEqual(len(refused), len(cc.TEXT_CONTROLS) + 6)
        self.assertEqual(len(cc.KANI_CONTROLS), 8)
        # The shared Kani job counts the model harnesses and the credit harnesses.
        self.assertIn("('kani','shared::proofs::',20+len(credit_closure.HARNESSES)+len(allocation_closure.DEFAULT_HARNESSES)+len(handle_closure.HARNESSES))",
                      (ROOT / 'scripts/verify_shared.py').read_text())

    def test_group_c_budget_kernels_hold_for_every_word(self):
        # Issue #16 group C: question 4 of unit 6 applied by precedent to 9 budget bodies (2026-12-10).
        import shutil
        import premise_status as ps
        import shared_bindings as sb
        bindings = sb.check()
        rows = [(b['site'], b['contract']) for b in bindings]
        count = lambda name: sum(c == name for _, c in rows)
        self.assertEqual({n: count(n) for n in ps.BUDGET_KERNEL_CONTRACTS},
                         {'budget_same_domain_caller': 1, 'budget_is_metered_caller': 1, 'budget_field_caller': 4,
                          'budget_copy_clone_caller': 1, 'budget_retain_caller': 2})
        self.assertEqual(ps.check_budget_kernels(ROOT, rows), ps.BUDGET_KERNEL_CONTRACTS)
        for name in ps.BUDGET_KERNEL_CONTRACTS:
            self.assertEqual(ps.disposition(name, {name}), ps.PROVED)
            self.assertEqual(ps.disposition(name, set()), ps.UNPROVED)
        # Control: a row outside the named body.
        kernel = next(s for s, c in rows if c == 'budget_field_caller')
        for moved in (dict(kernel, function='used'), dict(kernel, file='src/budget/owned.rs'),
                      dict(kernel, context='OwnedBudget'), dict(kernel, kind='unsafe_block')):
            with self.assertRaisesRegex(AssertionError, 'budget kernel row outside its body'):
                ps.check_budget_kernels(ROOT, [(moved, 'budget_field_caller')])
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
            shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
            model = Path(tmp) / 'tools/memory-proof/shared.verus.rs'
            text = model.read_text()
            # Control: a requires added to a contract.
            head = 'fn budget_retain_caller(used:usize)->(out:usize)\n'
            self.assertEqual(text.count(head), 1)
            model.write_text(text.replace(head, head + '    requires used<=1,\n'))
            with self.assertRaisesRegex(AssertionError, 'budget kernel contract with a requires'):
                ps.check_budget_kernels(tmp)
            model.write_text(text)
            ps.check_budget_kernels(tmp)
        # Control: a changed product body is refused by the PHASES pin.
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
            source = Path(tmp) / 'src/budget/concurrent.rs'
            original = source.read_text()
            old = '    pub fn bytes(&self) -> usize {\n        self.bytes\n    }\n'
            self.assertEqual(original.count(old), 2)
            source.write_text(original.replace(old, '    pub fn bytes(&self) -> usize {\n        self.bytes - 1\n    }\n', 1))
            with self.assertRaisesRegex(AssertionError, 'shared phase/actual-argument binding changed'):
                sb.check(Path(tmp))

    def test_unit6_rows_applied_by_precedent_keep_their_pins(self):
        # Issue #16, unit 6: the owner's precedent rule of 2026-12-08 applied to questions 4 to 7.
        import shutil
        import credit_closure as cc
        import premise_status as ps
        import shared_bindings as sb
        bindings = sb.check()
        rows = [(b['site'], b['contract']) for b in bindings]
        count = lambda name: sum(c == name for _, c in rows)
        # Question 4: 8 LocalCount bodies on contracts without a requires.
        self.assertEqual({n: count(n) for n in ps.TOTAL_KERNEL_CONTRACTS},
                         {'shared_count_read_caller': 5, 'shared_take_last_caller': 1, 'shared_unique_caller': 1,
                          'shared_publish_caller': 1})
        # The AtomicCount bodies keep their stated contracts (owner decision on question 3).
        atomic = [(s, c) for s, c in rows if s['file'] == 'src/shared/count.rs' and s['context'] == 'AtomicCount']
        self.assertEqual(len(atomic), 17)
        self.assertEqual(sum(ps.disposition(c, {c}, None, s) == ps.STATED_NOT_PROVED for s, c in atomic), 14)
        # The three that were no-premise before this unit (their maintained callers run product kernels).
        self.assertEqual(sorted(s['function'] for s, c in atomic if ps.disposition(c, {c}, None, s) == ps.PROVED),
                         ['clone_weak', 'increment', 'upgrade'])
        self.assertEqual(ps.check_total_kernels(ROOT, rows), ps.TOTAL_KERNEL_CONTRACTS)
        for name in ps.TOTAL_KERNEL_CONTRACTS:
            self.assertEqual(ps.disposition(name, {name}), ps.PROVED)
            self.assertEqual(ps.disposition(name, set()), ps.UNPROVED)
        kernel = next(s for s, c in rows if c == 'shared_take_last_caller')
        for moved in (dict(kernel, function='release'), dict(kernel, file='src/shared.rs'), dict(kernel, context='AtomicCount'),
                      dict(kernel, kind='unsafe_block')):
            with self.assertRaisesRegex(AssertionError, 'total kernel row outside its method'):
                ps.check_total_kernels(ROOT, [(moved, 'shared_take_last_caller')])
        # Question 5: 8 bare NonNull::new_unchecked blocks, trust-boundary under core-semantics.
        self.assertEqual(count('shared_non_null_caller'), 8)
        self.assertEqual(len(sb.NON_NULL_ROWS), 8)
        self.assertEqual(ps.check_trusted(ROOT, rows)['shared_non_null_caller'], 'core-semantics')
        self.assertEqual(ps.disposition('shared_non_null_caller', {'shared_non_null_caller'}), ps.TRUSTED)
        block = next(s for s, c in rows if c == 'shared_non_null_caller')
        for moved in (dict(block, function='clone_into'), dict(block, expression='unsafe { NonNull::new_unchecked(q) }'),
                      dict(block, file='src/shared.rs')):
            with self.assertRaisesRegex(AssertionError, 'outside its pinned rows'):
                ps.check_trusted(ROOT, [(moved, 'shared_non_null_caller')])
        # The blocks that also call from_raw are not rows of the contract.
        self.assertFalse([k for k in sb.NON_NULL_ROWS if 'from_raw' in k[2]])
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
            shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
            shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
            model = Path(tmp) / 'tools/memory-proof/shared.verus.rs'
            text = model.read_text()
            model.write_text(text.replace('    requires shared_non_null_source(address),\n', '    requires shared_non_null_source(address), address>1,\n'))
            with self.assertRaisesRegex(AssertionError, 'not exactly its item'):
                ps.check_trusted(tmp)
            model.write_text(text.replace('    address!=0\n}', '    true\n}'))
            with self.assertRaisesRegex(AssertionError, 'spec changed'):
                ps.check_trusted(tmp)
            head = 'fn shared_take_last_caller(old:usize)->(out:Option<usize>)\n'
            self.assertEqual(text.count(head), 1)
            model.write_text(text.replace(head, head + '    requires old<=1,\n'))
            with self.assertRaisesRegex(AssertionError, 'total kernel contract with a requires'):
                ps.check_trusted(tmp)
            model.write_text(text)
            value = Path(tmp) / 'src/shared/value.rs'
            source = value.read_text()
            # The operand no longer read from a NonNull directly before the block.
            old = 'let raw = NonNull::slice_from_raw_parts(a.ptr.cast::<MaybeUninit<T>>(), len);'
            self.assertEqual(source.count(old), 1)
            value.write_text(source.replace(old, old + '\n        let raw = raw;'))
            with self.assertRaisesRegex(AssertionError, 'pinned NonNull row changed'):
                ps.check_trusted(tmp)
            value.write_text(source)
            ps.check_trusted(tmp)
        saved = dict(ps.TRUST_BOUNDARY)
        try:
            ps.TRUST_BOUNDARY['shared_non_null_caller'] = 'public-unsafe-caller'
            with self.assertRaisesRegex(AssertionError, 'row-pinned trust contract of another item'):
                ps.check_trusted(ROOT)
            ps.TRUST_BOUNDARY['shared_non_null_caller'] = 'core-semantics'
            ps.TRUST_BOUNDARY['shared_raw_decrement_caller'] = 'core-semantics'
            with self.assertRaisesRegex(AssertionError, 'signature-pinned trust contract of another item'):
                ps.check_trusted(ROOT)
        finally:
            ps.TRUST_BOUNDARY.clear()
            ps.TRUST_BOUNDARY.update(saved)
        # Questions 6 and 7: 32 rows of the credit closure, reported as the +trust form.
        hit = cc.check_rows(ROOT, bindings)
        self.assertEqual((sum(hit.values()), len(hit)), (32, 30))
        self.assertIn(ps.CREDIT, ps.DISPOSITIONS)
        self.assertIn(ps.CREDIT_TRUST, ps.NAMED_BASES)
        full = {c for _, c in rows} | {ps.CREDIT_CHECKED} | {'kani:' + cc.qualify(n) for n in cc.HARNESSES} \
            | {'kani-control:' + c[0] for c in cc.KANI_CONTROLS}
        credit = [(s, c) for s, c in rows if ps.disposition(c, full, None, s) == ps.CREDIT_TRUST]
        self.assertEqual(len(credit), 32)
        self.assertEqual(sum(cc.row(c, s)['instantiation'] == cc.RC_ONLY for s, c in credit), 8)
        self.assertEqual({c: sum(x == c for _, x in credit) for c in {c for _, c in credit}},
                         {'shared_header_caller': 19, 'shared_release_caller': 5, 'shared_last_strong': 1, 'shared_typed_transfer': 7})
        # Without the checked closure, any one harness or any one product-defect control: stated.
        for missing in (ps.CREDIT_CHECKED, 'kani:' + cc.qualify(cc.HARNESSES[3]), 'kani-control:' + cc.KANI_CONTROLS[5][0]):
            for site, contract in credit:
                self.assertEqual(ps.disposition(contract, full - {missing}, None, site), ps.STATED_NOT_PROVED)
        # Rows that need more than the credit stay stated: payload rows, the fresh-allocation rows of
        # try_make_mut, the retirement rows, the Arc forwarding rows.
        stays = [(s, c) for s, c in rows if c in ('shared_value_caller', 'shared_source_retirement', 'shared_payload_extent',
                                                  'shared_bytes_copy_caller', 'shared_slice_copy_caller', 'shared_data_caller')
                 or 'OwnedConcurrentBudget' in s['context']]
        self.assertTrue(stays)
        for site, contract in stays:
            self.assertEqual(ps.disposition(contract, full, None, site), ps.STATED_NOT_PROVED)
        make_mut = [(s, c) for s, c in rows if s['function'] == 'try_make_mut' and c == 'shared_header_caller']
        self.assertEqual(sorted(ps.disposition(c, full, None, s) for s, c in make_mut),
                         [ps.CREDIT_TRUST, ps.CREDIT_TRUST, ps.STATED_NOT_PROVED, ps.STATED_NOT_PROVED])
        # A row entry without a bound row is refused.
        saved_rows = dict(cc.ROWS)
        try:
            cc.ROWS[('src/shared.rs', 'Strong<T,C,P>', 'ptr_eq')] = dict(contracts=('shared_header_caller',), instantiation=cc.RC)
            with self.assertRaisesRegex(AssertionError, 'credit row entry without a bound row'):
                cc.check_rows(ROOT, bindings)
        finally:
            cc.ROWS.clear()
            cc.ROWS.update(saved_rows)

    def test_allocation_guard_rows_need_the_checked_closure(self):
        # Issue #16, unit 6 (owner decision on question 2 of 2026-12-08): Allocation<C, P> as an owner.
        import allocation_closure as ac
        import premise_status as ps
        import shared_bindings as sb
        bindings = sb.check()
        rows = [(b['site'], b['contract']) for b in bindings]
        self.assertEqual(len(ac.check(ROOT)), 59)
        self.assertEqual(ac.check_rows(ROOT, bindings), 32)
        self.assertEqual((len(ac.HARNESSES), len(ac.DEFAULT_HARNESSES), len(ac.KANI_CONTROLS), len(ac.SPLIT)), (11, 10, 9, 8))
        self.assertEqual(ac.STD_HARNESSES, ('allocation_native_shape_constructors_place_every_byte',))
        # Every widening has a Kani product-defect control.
        self.assertEqual({c[1] for c in ac.KANI_CONTROLS}, {'closure', 'widening 1', 'widening 2', 'widening 3'})
        full = {c for _, c in rows} | {ps.ALLOCATION_CHECKED} | {'kani:' + ac.qualify(n) for n in ac.HARNESSES} \
            | {'kani-control:' + c[0] for c in ac.KANI_CONTROLS}
        moved = [(s, c) for s, c in rows if ac.row(c, s)]
        self.assertEqual(len(moved), 32)
        self.assertEqual(sorted(ps.disposition(c, full, None, s) for s, c in moved),
                         [ps.INSTANTIATED] + [ps.INSTANTIATED_LOCAL] * 31)
        self.assertEqual([s['function'] for s, c in moved if ps.disposition(c, full, None, s) == ps.INSTANTIATED], ['data'])
        for site, contract in moved:
            self.assertTrue(ac.row(contract, site)['instantiation'])
            # Without the checked closure, any one harness or any one control: stated.
            for missing in (ps.ALLOCATION_CHECKED, 'kani:' + ac.qualify(ac.HARNESSES[4]), 'kani-control:' + ac.KANI_CONTROLS[2][0]):
                self.assertEqual(ps.disposition(contract, full - {missing}, None, site), ps.STATED_NOT_PROVED)
        # Rows that need more stay stated: payload rows reached through an existing handle, the
        # bytes copy of try_make_mut (its source is the old block).
        for function, contract in (('try_unwrap', 'shared_value_caller'), ('get_mut', 'shared_value_caller'),
                                   ('as_ref', 'shared_value_caller'), ('try_make_mut', 'shared_bytes_copy_caller'),
                                   ('try_make_mut', 'shared_value_caller')):
            found = [(s, c) for s, c in rows if s['function'] == function and c == contract]
            self.assertTrue(found, function)
            for site, c in found:
                self.assertEqual(ps.disposition(c, full, None, site), ps.STATED_NOT_PROVED, function)
        # The deliberate defects of the text and table checks.
        self.assertEqual(len(ac.controls(ROOT)), 12)

    def test_handle_composition_rows_need_every_closure(self):
        # Issue #16, unit 6: the composition of the credit and allocation closures
        # (owner decisions 699434f, 07fe4e4 and cffb6b5).
        import handle_closure as hc
        import premise_status as ps
        import shared_bindings as sb
        bindings = sb.check()
        self.assertEqual(len(hc.check_sources(ROOT)), 14)
        self.assertEqual(len(hc.check_inline(ROOT)), 3)
        self.assertEqual(len(hc.check_from_raw(ROOT)), 10)
        self.assertTrue(hc.check_initialization(ROOT) and hc.B_DECIDED)
        self.assertEqual(hc.check_rows(ROOT, bindings), 21)
        self.assertEqual(len(hc.check_transfers(ROOT)), 7)
        self.assertEqual((len(hc.HARNESSES), len(hc.KANI_CONTROLS)), (7, 12))
        full = set(hc.needed())
        self.assertEqual(hc.status(full)['state'], 'ready')
        rows = [(b['site'], b['contract']) for b in bindings if hc.row(b['contract'], b['site'])]
        self.assertEqual(len(rows), 21)
        # The Arc macro rows are not in the decision of 2026-12-09.
        self.assertFalse([s for s, c in rows if s['function'] in ('arc_unsize', 'arc_weak_unsize', 'pin_arc_unsize')])
        verified = full | {c for _, c in rows}
        for site, contract in rows:
            self.assertEqual(ps.disposition(contract, verified, None, site), ps.HANDLE_TRUST)
            for missing in (hc.HANDLE_CHECKED, ps.CREDIT_CHECKED, ps.ALLOCATION_CHECKED, 'kani:' + hc.qualify(hc.HARNESSES[5]),
                            'kani-control:' + hc.KANI_CONTROLS[4][0]):
                self.assertEqual(ps.disposition(contract, verified - {missing}, None, site), ps.STATED_NOT_PROVED)
        self.assertIn(ps.HANDLE_TRUST, ps.NAMED_BASES)
        self.assertEqual(len(hc.controls(ROOT)), len(hc.TEXT_CONTROLS) + 6)

    def test_trust_boundary_contract_is_exactly_one_fixed_item(self):
        # Issue #16, unit 9: the String::from_raw_parts block is bound to its own
        # contract, whose requires is exactly the public unsafe caller's contract.
        import shutil
        import premise_status
        import verify_string
        from premise_status import TRUSTED, check_trusted, disposition
        self.assertEqual(verify_string.CONTRACTS[('src/string/convert.rs', 'from_raw_parts')], ['string_raw_parts_caller'])
        self.assertEqual(check_trusted(ROOT)['string_raw_parts_caller'], 'public-unsafe-caller')
        for _name, _item in (('hash_entropy_caller', 'entropy-source'), ('hash_neon_mask_octet', 'core-semantics'), ('hash_neon_nibble_pair', 'core-semantics')):
            self.assertEqual(check_trusted(ROOT)[_name], _item)
        self.assertEqual(check_trusted(ROOT)['raw_parts_owner'], 'public-unsafe-caller')
        self.assertEqual(disposition('string_raw_parts_caller', {'string_raw_parts_caller'}), TRUSTED)
        self.assertNotEqual(disposition('string_raw_parts_caller', set()), TRUSTED)
        site = dict(file='src/string/convert.rs', function='from_raw_parts', context='String < P , L >')
        check_trusted(ROOT, [(site, 'string_raw_parts_caller')])
        for other in (dict(site, function='into_std'), dict(site, file='src/string.rs'), dict(site, context='Vec < u8 >')):
            with self.assertRaisesRegex(AssertionError, 'outside its public unsafe fn'):
                check_trusted(ROOT, [(other, 'string_raw_parts_caller')])
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
            shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
            shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
            model = Path(tmp) / 'tools/memory-proof/string.verus.rs'
            text = model.read_text()
            old = '    requires string_raw_parts_contract(s,len,cap,limit),\n'
            self.assertEqual(text.count(old), 1)
            # A second, unrelated conjunct beside the trust item is refused.
            for changed in ('    requires string_raw_parts_contract(s,len,cap,limit), len>0,\n',
                            '    requires len<=cap, string_raw_parts_contract(s,len,cap,limit),\n',
                            '    requires len<=cap,\n'):
                model.write_text(text.replace(old, changed))
                with self.assertRaisesRegex(AssertionError, 'not exactly its item'):
                    check_trusted(tmp)
            model.write_text(text.replace('s.size==1 && s.align==1', 's.size==1 && s.align==1 && len>0'))
            with self.assertRaisesRegex(AssertionError, 'spec changed'):
                check_trusted(tmp)
            model.write_text(text)
            convert = Path(tmp) / 'src/string/convert.rs'
            source = convert.read_text()
            convert.write_text(source.replace('pub unsafe fn from_raw_parts(', 'pub(crate) unsafe fn from_raw_parts('))
            with self.assertRaisesRegex(AssertionError, 'not the public unsafe fn'):
                check_trusted(tmp)
            convert.write_text(source)
            check_trusted(tmp)
            # Issue #16 unit 5: the entropy rows are trust-boundary only for the pinned calls.
            entropy = Path(tmp) / 'src/collections/hash_map/entropy.rs'
            source = entropy.read_text()
            for old, new in (('buffer.len(), flags)', 'buffer.len() + 1, flags)'),
                             ('unsafe { close(fd) };', 'unsafe { close(fd) };\n        unsafe { close(fd) };')):
                self.assertEqual(source.count(old), 1)
                entropy.write_text(source.replace(old, new))
                with self.assertRaisesRegex(AssertionError, 'entropy'):
                    check_trusted(tmp)
            entropy.write_text(source)
            model = Path(tmp) / 'tools/memory-proof/hash-map.verus.rs'
            text = model.read_text()
            old = '    requires entropy_source_contract(length, written),\n'
            self.assertEqual(text.count(old), 1)
            model.write_text(text.replace(old, '    requires entropy_source_contract(length, written), length > 0,\n'))
            with self.assertRaisesRegex(AssertionError, 'not exactly its item'):
                check_trusted(tmp)
            model.write_text(text.replace('    written <= length\n', '    written <= length + 1\n'))
            with self.assertRaisesRegex(AssertionError, 'spec changed'):
                check_trusted(tmp)
            model.write_text(text)
            check_trusted(tmp)
        # The NEON rows: the pinned reductions, their calls and the one-spec requires.
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
            shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
            shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
            group = Path(tmp) / 'src/collections/hash_map/group.rs'
            source = group.read_text()
            for old, new in (('[1, 2, 4, 8, 16, 32, 64, 128]', '[1, 2, 4, 8, 16, 32, 64, 129]'),
                             ('let lanes = unsafe { vcltzq_s8(vld1q_s8(ptr.cast())) };', 'let lanes = unsafe { vld1q_u8(ptr) };'),
                             ('        unsafe { vmaxvq_u8(vld1q_u8(ptr)) == EMPTY }',
                              '        neon_nibbles(unsafe { vld1q_u8(ptr) }) != 0')):
                self.assertEqual(source.count(old), 1)
                group.write_text(source.replace(old, new))
                with self.assertRaisesRegex(AssertionError, 'NEON'):
                    check_trusted(tmp)
            group.write_text(source)
            model = Path(tmp) / 'tools/memory-proof/hash-map.verus.rs'
            text = model.read_text()
            old = '    requires neon_comparison_pair(lo, hi),\n'
            self.assertEqual(text.count(old), 1)
            model.write_text(text.replace(old, '    requires neon_comparison_pair(lo, hi), lo == hi,\n'))
            with self.assertRaisesRegex(AssertionError, 'not exactly its item'):
                check_trusted(tmp)
            model.write_text(text.replace('(lo == 0 || lo == 255) && (hi', '(lo == 0 || lo == 254) && (hi'))
            with self.assertRaisesRegex(AssertionError, 'spec changed'):
                check_trusted(tmp)
            model.write_text(text)
            check_trusted(tmp)
        lane = dict(file='src/collections/hash_map/group.rs', function='neon_mask', context='', kind='unsafe_block')
        check_trusted(ROOT, [(lane, 'hash_neon_mask_octet'), (dict(lane, function='neon_nibbles'), 'hash_neon_nibble_pair')])
        for other, contract in ((lane, 'hash_neon_nibble_pair'), (dict(lane, function='matching'), 'hash_neon_mask_octet')):
            with self.assertRaisesRegex(AssertionError, 'outside its pinned calls'):
                check_trusted(ROOT, [(other, contract)])
        call = dict(file='src/collections/hash_map/entropy.rs', function='read_urandom', context='', kind='unsafe_block')
        check_trusted(ROOT, [(call, 'hash_entropy_caller')])
        self.assertEqual(disposition('hash_entropy_caller', {'hash_entropy_caller'}), TRUSTED)
        self.assertNotEqual(disposition('hash_entropy_caller', set()), TRUSTED)
        for other in (dict(call, function='fill_seed'), dict(call, file='src/collections/hash_map/hash.rs'),
                      dict(call, kind='unsafe_fn'), dict(call, context='RandomState')):
            with self.assertRaisesRegex(AssertionError, 'outside its pinned calls'):
                check_trusted(ROOT, [(other, 'hash_entropy_caller')])
        with self.assertRaisesRegex(AssertionError, 'without a pinned text'):
            check_trusted(ROOT, table={})
        saved = dict(premise_status.TRUST_BOUNDARY)
        try:
            premise_status.TRUST_BOUNDARY['string_raw_parts_caller'] = 'not-an-item'
            with self.assertRaisesRegex(AssertionError, 'outside the fixed list'):
                check_trusted(ROOT)
        finally:
            premise_status.TRUST_BOUNDARY.clear()
            premise_status.TRUST_BOUNDARY.update(saved)

    def test_auto_trait_shadow_generation_refuses_unread_pointers_and_stale_readings(self):
        # Issue #16 unit 5, draft rule auto-trait-shadow, condition (E): the
        # shadow is generated from the census; a raw pointer field without a
        # reading, a reading without its field and a broken access pin refuse.
        import copy
        import auto_trait_shadow as ats
        data = ats.census(ROOT, ats.DOMAINS['hash']['files'])
        text = ats.generate(data, 'hash')
        self.assertIn('ctrl: Box<[(K, V)]>,', text)
        self.assertIn("scan: &'a RawTableShadow<K, V>,", text)
        self.assertIn('__unused: PhantomData<fn() -> (S, P,)>,', text)
        self.assertEqual(len(ats.impls(data, 'hash')), 12)
        ats.check_pins(data, 'hash')
        bad = copy.deepcopy(data)
        next(s for s in bad['structs'] if s['name'] == 'Iter')['fields'].append(dict(name='spare', type='NonNull < u8 >', cfg=[]))
        with self.assertRaisesRegex(AssertionError, 'raw pointer field without a reading'):
            ats.generate(bad, 'hash')
        with self.assertRaisesRegex(AssertionError, 'replacement without its field'):
            ats.generate(data, 'hash', {**ats.REPLACE, ('Iter', 'gone'): ('usize', 'index', 'test')})
        bad = copy.deepcopy(data)
        drop = next(f for f in bad['functions'] if f['function'] == 'drop' and 'Drain' in f['context']
                    and f['file'].endswith('hash_map/iter.rs'))
        drop['returns'] = list(drop['returns']) + ['self.map.hasher']
        with self.assertRaisesRegex(AssertionError, 'access pin'):
            ats.check_pins(bad, 'hash')
        self.assertEqual(ats.auto_bounds(dict(generics="K:Send,V:Send,S,P:AllocationPolicy+Send")),
                         [('K', 'Send'), ('V', 'Send'), ('P', 'Send')])

    def test_shared_writes_mir_finds_a_shared_write_through_the_pointer(self):
        # Issue #16 unit 5, draft rule auto-trait-shadow, condition (W) on MIR
        # (owner decision of 2026-12-08): a `&self` method that writes through
        # the raw pointer field fails, a read passes, and a pointer handed to
        # an external function outside the tables is unresolved.
        import shared_writes
        import shared_writes_mir as swm
        self.assertEqual(swm.strip_generics('a::B::<K, V>::f::<T>'), 'a::B::f')
        self.assertEqual(swm.strip_generics('core::ptr::mut_ptr::<impl *mut u8>::write'),
                         'core::ptr::mut_ptr::<impl *mut u8>::write')
        self.assertEqual(swm.Checker.core_write('core::ptr::mut_ptr::<impl *mut u8>::write'), (0,))
        self.assertTrue(swm.Checker.core_read('core::ptr::NonNull::<u8>::as_ptr'))
        template = """fn demo::<impl at src/demo.rs:1:1: 1:10>::poke(_1: &demo::T) -> () {
    debug self => _1;
    let mut _0: ();
    let mut _2: core::ptr::NonNull<u8>;
    let mut _3: *mut u8;

    bb0: {
        _2 = copy ((*_1).0: core::ptr::NonNull<u8>);
        _3 = core::ptr::NonNull::<u8>::as_ptr(move _2) -> [return: bb1, unwind continue];
    }

    bb1: {
        _0 = CALL -> [return: bb2, unwind continue];
    }

    bb2: {
        return;
    }
}
"""
        census = shared_writes.census(ROOT)
        cases = {'core::ptr::mut_ptr::<impl *mut u8>::write(move _3, const 0_u8)': 'violation',
                 'core::ptr::mut_ptr::<impl *mut u8>::read(move _3)': None,
                 'core::ptr::addr_eq(move _3, move _3)': 'unresolved'}
        for call, expected in cases.items():
            checker = swm.Checker(swm.parse(template.replace('CALL', call)), census)
            r = checker.run('demo::T')
            self.assertEqual(r['entries'], 1)
            kinds = {f['kind'] for f in r['findings']}
            if expected is None:
                self.assertFalse(kinds & {'violation', 'unresolved'}, call)
            else:
                self.assertIn(expected, kinds, call)

    def test_shared_writes_mir_condition_two_flags_consumed_read_out_values(self):
        # Owner's acceptance of auto-trait-shadow (2026-12-09), condition 2: a
        # value read out of the pointed memory on a `&self` path and then
        # dropped, moved or returned is a violation; a read of a `Copy` value,
        # a copy of a field of the shared object itself and an unconsumed read
        # are not. Condition 1: every target not run is reported unverified.
        import shared_writes
        import shared_writes_mir as swm
        self.assertTrue(swm.may_drop('T'))
        self.assertTrue(swm.may_drop('(K, V)'))
        self.assertFalse(swm.may_drop('usize'))
        self.assertFalse(swm.may_drop('&T'))
        self.assertFalse(swm.may_drop('core::ptr::NonNull<T>'))
        self.assertFalse(swm.may_drop('budget::Budget<\'_>'))
        # Copy types by full path (coordinator review of a324865): a crate type
        # named like a Copy one in another module may own.
        self.assertFalse(swm.may_drop('collections::btree_map::iter::Cursor<K, V>'))
        self.assertTrue(swm.may_drop('vec::Cursor'))
        self.assertTrue(swm.may_drop('Budget'))
        # A no-drop wrapper of an owning type carries ownership bits.
        self.assertFalse(swm.may_drop('core::mem::MaybeUninit<T>'))
        self.assertTrue(swm.latent('core::mem::MaybeUninit<T>'))
        self.assertTrue(swm.latent('core::mem::ManuallyDrop<(K, V)>'))
        self.assertFalse(swm.latent('core::mem::MaybeUninit<usize>'))
        self.assertFalse(swm.latent('&T'))
        self.assertEqual(swm.TARGETS[0], swm.HOST)
        self.assertTrue({'aarch64-unknown-linux-gnu', 'x86_64-pc-windows-msvc',
                         'aarch64-apple-darwin'} <= set(swm.TARGETS))
        template = """fn demo::<impl at src/demo.rs:1:1: 1:10>::peek(_1: &demo::T) -> RET {
    debug self => _1;
    let mut _0: RET;
    let mut _2: core::ptr::NonNull<ELEM>;
    let mut _3: *mut ELEM;
    let _4: ELEM;

    bb0: {
        _2 = copy ((*_1).0: core::ptr::NonNull<ELEM>);
        _3 = core::ptr::NonNull::<ELEM>::as_ptr(move _2) -> [return: bb1, unwind continue];
    }

    bb1: {
        READ
    }

    bb2: {
        USE
    }

    bb3: {
        return;
    }
}
"""
        census = shared_writes.census(ROOT)
        read = '_4 = core::ptr::mut_ptr::<impl *mut ELEM>::read(move _3) -> [return: bb2, unwind continue];'
        inlined = '_4 = copy (*_3);\n        goto -> bb2;'
        cases = [
            ('X', '()', read, '_0 = core::mem::drop::<X>(copy _4) -> [return: bb3, unwind continue];', True),
            ('X', '()', inlined, '_0 = core::mem::drop::<X>(move _4) -> [return: bb3, unwind continue];', True),
            ('X', '()', read, 'drop(_4) -> [return: bb3, unwind continue];', True),
            ('X', 'X', read, '_0 = move _4;\n        goto -> bb3;', True),
            ('usize', '()', read, '_0 = core::mem::drop::<usize>(copy _4) -> [return: bb3, unwind continue];', False),
            ('X', '()', read, '_0 = const ();\n        goto -> bb3;', False),
        ]
        for elem, ret, r, use, expected in cases:
            text = template.replace('READ', r).replace('USE', use).replace('ELEM', elem).replace('RET', ret)
            checker = swm.Checker(swm.parse(text), census)
            res = checker.run('demo::T')
            self.assertEqual(res['entries'], 1)
            found = [f for f in res['findings'] if f['kind'] == 'violation']
            self.assertEqual(bool(found), expected, (elem, ret, r, use, found))
        # A copy of a field of the shared object itself is not a read-out value.
        own = template.replace('READ', '_4 = copy ((*_1).1: X);\n        goto -> bb2;').replace(
            'USE', '_0 = core::mem::drop::<X>(copy _4) -> [return: bb3, unwind continue];').replace(
            'ELEM', 'X').replace('RET', '()')
        res = swm.Checker(swm.parse(own), census).run('demo::T')
        self.assertFalse([f for f in res['findings'] if f['kind'] == 'violation'])
        # The copy-witness exemption (owner, 2026-12-09): only a read and its
        # write into storage not reached from the shared object, both inside
        # the `Some` arm of a witness of the read type; printed as `exempt`.
        dup = """fn demo::<impl at src/demo.rs:1:1: 1:10>::dup(_1: &demo::T) -> () {
    debug self => _1;
    let mut _0: ();
    let mut _2: core::ptr::NonNull<X>;
    let mut _3: *mut X;
    let _4: X;
    let mut _5: core::option::Option<clone::CopyWitness<X>>;
    let mut _6: &core::option::Option<clone::CopyWitness<X>>;
    let mut _7: bool;
    let mut _8: *mut X;

    bb0: {
        _5 = <GUARD_TY as clone::TryClone>::copy_witness() -> [return: bb1, unwind continue];
    }

    bb1: {
        _6 = &_5;
        _7 = core::option::Option::<clone::CopyWitness<X>>::is_some(move _6) -> [return: bb2, unwind continue];
    }

    bb2: {
        BRANCH
    }

    bb3: {
        _2 = copy ((*_1).0: core::ptr::NonNull<X>);
        _3 = core::ptr::NonNull::<X>::as_ptr(move _2) -> [return: bb4, unwind continue];
    }

    bb4: {
        _4 = core::ptr::mut_ptr::<impl *mut X>::read(copy _3) -> [return: bb5, unwind continue];
    }

    bb5: {
        _0 = core::ptr::mut_ptr::<impl *mut X>::write(DEST, move _4) -> [return: bb6, unwind continue];
    }

    bb6: {
        return;
    }
}
"""
        guarded = 'switchInt(move _7) -> [0: bb6, otherwise: bb3];'
        dup_cases = [
            ('X', guarded, 'copy _8', 'exempt'),
            ('X', 'goto -> bb3;', 'copy _8', 'violation'),
            ('X', guarded, 'copy _3', 'violation'),
            ('Y', guarded, 'copy _8', 'violation'),
            ('X', 'switchInt(move _7) -> [0: bb3, otherwise: bb6];', 'copy _8', 'violation'),
        ]
        for wit, switch, dest, expected in dup_cases:
            text = dup.replace('GUARD_TY', wit).replace('BRANCH', switch).replace('DEST', dest)
            res = swm.Checker(swm.parse(text), census).run('demo::T')
            kinds = {f['kind'] for f in res['findings']}
            self.assertIn(expected, kinds, (wit, switch, dest, res['findings']))
            if expected == 'exempt':
                self.assertNotIn('violation', kinds)

    def test_auto_trait_basis_gates_the_eight_rows(self):
        # Owner decisions a31ffad and 7492d77: the eight unsafe impl Send/Sync rows of
        # auto_trait_basis.ROWS take auto-trait-shadow only with (E), (W) on the host and
        # its controls, the charge closure and, for Vec/VecDeque, the owner closure.
        import auto_trait_basis as atb
        import premise_status as ps
        import shared_writes_mir as swm
        self.assertEqual(atb.check_rows(ROOT), 8)
        self.assertIn(ps.AUTO_TRAIT, ps.DISPOSITIONS)
        self.assertIn(ps.AUTO_TRAIT, ps.NAMED_BASES)
        self.assertEqual({(r['file'], r['line']) for r in atb.ROWS},
                         {('src/vec.rs', 93), ('src/vec.rs', 94), ('src/deque.rs', 36), ('src/deque.rs', 40),
                          ('src/boxed.rs', 229), ('src/boxed.rs', 232), ('src/boxed/slice.rs', 275), ('src/boxed/slice.rs', 277)})
        closure = {'Vec': dict(closed=True), 'VecDeque': dict(closed=True)}
        for r in atb.ROWS:
            site = dict(file=r['file'], line=r['line'], kind='unsafe_impl', expression=r['impl'], context='', function='')
            full = set(atb.needed(r))
            self.assertEqual(atb.basis('c', site, full, closure), ps.AUTO_TRAIT, r)
            for x in atb.needed(r):
                self.assertIsNone(atb.basis('c', site, full - {x}, closure), (r, x))
            self.assertIsNone(atb.basis('c', site, full | {'auto-trait-shadow:W-failed:%s:%s' % (r['mir'], swm.TARGETS[1])}, closure))
            self.assertIsNone(atb.basis('c', dict(site, expression=r['impl'].replace('Send>', '>').replace('Sync>', '>')), full, closure))
            self.assertIsNone(atb.basis('c', dict(site, kind='unsafe_block'), full, closure))
            if r['owner']:
                self.assertIsNone(atb.basis('c', site, full, {r['owner']: dict(closed=False)}))
        # A row outside ROWS (a hash impl) never takes the basis.
        hash_site = dict(file='src/collections/hash_map.rs', line=51, kind='unsafe_impl', expression='unsafe impl<K: Send> Send for HashMap<K> {}')
        self.assertIsNone(atb.basis('c', hash_site, set().union(*(atb.needed(r) for r in atb.ROWS)), closure))

    def test_hash_followup_rows_block_completion(self):
        # Owner decision d2be10c: model-projection@kani-k46 is a follow-up basis. A granted row
        # leaves premise-stated-not-proved, yet it blocks completion, is not a named basis and is
        # never counted as proved; rows in IntoIter::fold or Drain::fold never take it.
        import hash_map_bindings
        import hash_rowcheck as hr
        import premise_status as ps
        from source_certificate import obligation_counts
        self.assertIn(ps.HASH_FOLLOWUP, ps.DISPOSITIONS)
        self.assertNotIn(ps.HASH_FOLLOWUP, ps.NAMED_BASES)
        self.assertIn(ps.HASH_FOLLOWUP, ps.FOLLOW_UP)
        self.assertIn(ps.HASH_FOLLOWUP, ps.BLOCKING)
        self.assertEqual(hr.BASIS, ps.HASH_FOLLOWUP)
        self.assertEqual(hr.LABEL, 'relies on a reviewed projection; Kani covers tables of at most 2^46 buckets, '
                                   'not 2^47 or more; the model covers every size')
        found = hash_map_bindings.check()
        bindings = found[1] if isinstance(found, tuple) else found
        probe = next(b for b in bindings if b['contract'] == 'hash_probe_caller')
        contract, site = probe['contract'], probe['site']
        self.assertEqual(ps.disposition(contract, {contract}, {}, site), ps.STATED_NOT_PROVED)
        granted = ps.disposition(contract, {contract, hr.token(contract, site)}, {}, site)
        self.assertEqual(granted, ps.HASH_FOLLOWUP)
        # A token of another row or contract does not grant it.
        self.assertEqual(ps.disposition(contract, {contract, hr.token('hash_scan_caller', site)}, {}, site), ps.STATED_NOT_PROVED)
        # Counted as blocking: a certificate with only this row and proved rows is not complete.
        counts = obligation_counts([dict(disposition=granted), dict(disposition=ps.PROVED)])
        self.assertEqual(sum(counts[n] for n in ps.BLOCKING), 1)
        self.assertEqual(counts[ps.PROVED], 1)
        text = (ROOT / 'scripts/source_certificate.py').read_text()
        self.assertIn('open_source=counts[UNPROVED]+counts[STATED_NOT_PROVED]+sum(counts[name] for name in FOLLOW_UP)', text)
        self.assertIn("'hash-map': ('verus kani panic-audit', ('hash-map','hash-local','hash-trial'))", text)
        # The fold limit: with every receipt passing, a fold row still stays stated.
        fold = [b for b in bindings if b['site'].get('function') == 'fold'
                and b['site'].get('context', '').split('<')[0].strip() in ('IntoIter', 'Drain')
                and b['site']['file'] == 'src/collections/hash_map/iter.rs']
        self.assertTrue(fold)
        rcpt = dict(local=dict(verus=dict(success=True), model_controls=[dict(detected=True)], text_controls=[dict(refused=True)],
                              callers={}),
                    trial=dict(harnesses=[dict(harness=h, status='pass') for e in hr.CONTRACTS.values()
                                          for hs in (e['kani'].values() if isinstance(e['kani'], dict) else [e['kani']]) for h in hs],
                               controls=[dict(detected=True)]),
                    hash_map=dict(status='pass'))
        rows = [(b['contract'], 'stated-not-proved', b['site']) for b in fold]
        result = hr.evaluate(ROOT, rows=rows, rcpt=rcpt)
        self.assertFalse(any(r['would_move'] for r in result['rows']), result['rows'])
        self.assertTrue(all(any('d2be10c' in x for x in r['reasons']) for r in result['rows']))
        result = hr.evaluate(ROOT, rows=rows, rcpt=rcpt, limited={})
        self.assertTrue(all(r['would_move'] for r in result['rows']), result['rows'])

    def test_hash_trust_row_binds_only_get_disjoint_unchecked_mut(self):
        # Owner decision 5957efd: a hash-only trust-row check, item public-unsafe-caller; the
        # credit trust-row table and TRUST_DOCS are unchanged and do not hold this row.
        import charge_closure as cc
        import hash_trust_row as htr
        import premise_status as ps
        self.assertNotIn(htr.KEY, ps.TRUST_BOUNDARY_ROWS)
        self.assertNotIn((htr.FILE, htr.KEY[2]), cc.TRUST_DOCS)
        self.assertIn(htr.ITEM, ps.TRUST_BOUNDARY_ITEMS)
        self.assertTrue(htr.check(ROOT))
        result, tokens = htr.run(ROOT)
        self.assertEqual(tokens, {htr.TOKEN})
        self.assertTrue(all(c['refused'] for c in result['controls']), result['controls'])
        self.assertEqual({c['control'] for c in result['controls']},
                         {'library-call', 'fn-value-turbofish', 'fn-value-plain', 'safety-without-sentence', 'body-changed', 'applied-to-other-function',
                          'applied-to-other-file', 'applied-to-other-contract'})
        site = dict(file=htr.FILE, context='HashMap < K , V , S , P >', function='get_disjoint_unchecked_mut')
        c = 'hash_physical_duplicates'
        self.assertEqual(ps.disposition(c, {c, htr.TOKEN}, {}, site), ps.TRUSTED)
        self.assertEqual(ps.disposition(c, {c}, {}, site), ps.STATED_NOT_PROVED)
        self.assertEqual(ps.disposition(c, {c, htr.TOKEN}, {}, dict(site, function='try_get_disjoint_mut')),
                         ps.STATED_NOT_PROVED)

    def test_scratch_model_harnesses_are_selected_by_exact_name(self):
        # The closure harnesses of scratch::proofs::closure (issue #16, unit 8)
        # must not change the selection or count of the four scratch model harnesses.
        import verify
        import verify_scratch_slice
        import verify_source
        self.assertEqual(['scratch::proofs::' + n for n in verify.SCRATCH_MODEL_HARNESSES],
                         verify_scratch_slice.HARNESSES[:4])
        jobs = [j for j in plan('scratch-slice', ['kani'], ROOT/'target/probe') if 'kani' in j['command']]
        scratch = [j for j in jobs if any(a.startswith('scratch::') for a in j['command'])]
        self.assertEqual(len(scratch), 1)
        self.assertIn('--exact', scratch[0]['command'])
        self.assertEqual([scratch[0]['command'][i + 1] for i, a in enumerate(scratch[0]['command']) if a == '--harness'],
                         verify_scratch_slice.HARNESSES[:4])
        closure = verify_source.CLOSURE['scratch-closure']
        self.assertTrue(closure and all(n.startswith('scratch::proofs::closure::') for n in closure))
        self.assertFalse(set(closure) & set(verify_scratch_slice.HARNESSES))
        source = (ROOT / 'scripts/verify_scratch_slice.py').read_text()
        self.assertIn("'--exact',*[a for n in names for a in ('--harness',n)]", source)

    def test_deque_model_harnesses_are_selected_by_exact_name(self):
        # The closure harnesses of deque::proofs::closure (issue #16, unit 4)
        # must not change the selection or the count of the nine model harnesses.
        import verify
        import verify_deque
        import verify_source
        self.assertEqual(['deque::proofs::' + n for n in verify.DEQUE_MODEL_HARNESSES], verify_deque.HARNESSES)
        [job] = plan('deque', ['kani'], ROOT/'target/probe')
        self.assertIn('--exact', job['command'])
        self.assertEqual([job['command'][i + 1] for i, a in enumerate(job['command']) if a == '--harness'],
                         verify_deque.HARNESSES)
        closure = verify_source.CLOSURE['deque-closure']
        self.assertTrue(closure and all(n.startswith('deque::proofs::closure::') for n in closure))
        self.assertFalse(set(closure) & set(verify_deque.HARNESSES))

    def test_heap_model_harnesses_are_selected_by_exact_name(self):
        # The closure harnesses of collections::binary_heap::proofs::closure
        # (issue #16, unit 7) must not change the selection or count of the six.
        import verify
        import verify_binary_heap
        import verify_source
        self.assertEqual(['collections::binary_heap::proofs::' + n for n in verify.HEAP_MODEL_HARNESSES],
                         verify_binary_heap.HARNESSES)
        [job] = plan('binary-heap', ['kani'], ROOT/'target/probe')
        self.assertIn('--exact', job['command'])
        self.assertEqual([job['command'][i + 1] for i, a in enumerate(job['command']) if a == '--harness'],
                         verify_binary_heap.HARNESSES)
        closure = verify_source.CLOSURE['heap-closure']
        # Issue #16, group B: the guard harnesses of PeekMut and of the heap Drain.
        self.assertTrue(closure and all(n.startswith(('collections::binary_heap::proofs::closure::',
                                                      'collections::binary_heap::proofs::peek_guard::',
                                                      'collections::binary_heap::iter::drain_guard_proofs::'))
                                        for n in closure))
        self.assertFalse(set(closure) & set(verify_binary_heap.HARNESSES))
        source = (ROOT / 'scripts/verify_binary_heap.py').read_text()
        self.assertIn("'--exact',*[a for n in HARNESSES for a in ('--harness',n)]", source)

    def test_actual_source_negative_control_requires_a_solver_result(self):
        from types import SimpleNamespace
        from verify_source import kani
        for diagnostic in ('error[E0000]: compilation failure',
                           'Complete - 0 successfully verified harnesses, 1 failures, 1 total.'):
            with self.subTest(diagnostic=diagnostic),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)
                def failed_compile(*args,**kwargs):
                    kwargs['stdout'].write(diagnostic)
                    return SimpleNamespace(returncode=1)
                with patch('verify_source.subprocess.run',side_effect=failed_compile):
                    with self.assertRaises(RuntimeError):kani(root,root,['actual::harness'],failure=True)

    def test_same_size_same_second_edits_use_current_helper(self):
        import os,py_compile,subprocess
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);directory=root/'scripts';directory.mkdir()
            source=directory/'cache_fixture.py'
            def write(value):
                source.write_text('VALUE='+str(value)+'\n')
                os.utime(source,(1700000000,1700000000))
            command=[sys.executable]
            if sys.pycache_prefix is not None:
                command+=['-X','pycache_prefix='+sys.pycache_prefix]
            command+=['-c','import sys;sys.path.insert(0,sys.argv[1]);import cache_fixture;print(cache_fixture.VALUE)',str(directory)]
            write(1)
            py_compile.compile(str(source),doraise=True,invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
            write(2)
            self.assertEqual(subprocess.check_output(command,text=True).strip(),'1')
            prepare_python_modules(root)
            self.assertEqual(subprocess.check_output(command,text=True).strip(),'2')
            write(3)
            self.assertEqual(subprocess.check_output(command,text=True).strip(),'3')

    def test_optimized_python_cannot_claim_verification(self):
        import subprocess
        r=subprocess.run([sys.executable,'-O',str(ROOT/'scripts/verify.py'),'--check','runner'],
            cwd=ROOT,capture_output=True,text=True)
        self.assertNotEqual(r.returncode,0)
        self.assertIn('Verification requires Python assertions',r.stderr)

    def test_deque_selection_and_closed_review_domain(self):
        import shutil
        from verify_deque import FILES,bindings,is_deque
        for job in plan('deque',['tests','miri-tree','verus','kani'],ROOT/'target/probe'):
            self.assertIn('deque',' '.join(job['command']))
            self.assertNotIn('source_certificate.py',' '.join(job['command']))
        with tempfile.TemporaryDirectory() as tmp:
            work=Path(tmp)
            shutil.copytree(ROOT/'src/deque',work/'src/deque')
            shutil.copyfile(ROOT/'src/deque.rs',work/'src/deque.rs')
            self.assertTrue(all(is_deque(f) for f in FILES))
            self.assertFalse(is_deque('src/deque/new_owner.rs'))
            with patch('verify_deque.subprocess.check_output',return_value='[]'):
                self.assertEqual(len(bindings(work)[0]),5)
                new=work/'src/deque/new_owner.rs';new.write_text('fn changed() {}')
                with self.assertRaisesRegex(AssertionError,'domain changed'):bindings(work)
                new.unlink();source=work/'src/deque.rs';source.write_text(source.read_text()+'\nfn changed() {}\n')
                with self.assertRaisesRegex(AssertionError,'requires review'):bindings(work)
    def test_heap_receipt_includes_shared_source_and_control_dependencies(self):
        from verify_binary_heap import inputs
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ['src/collections/binary_heap.rs','src/vec.rs','src/budget.rs',
                         'tests/binary_heap.rs','tests/common/mod.rs',
                         'Cargo.toml','Cargo.lock','scripts/verify_binary_heap.py','scripts/heap_callers.py',
                         'scripts/maintained_callers.py','tools/memory-proof/binary-heap.verus.rs',
                         'tools/memory-proof/core-contracts.verus.rs','tools/memory-proof/pointer-checks.verus.rs',
                         'tools/memory-proof/extent.verus.rs','tools/memory-proof/storage.verus.rs',
                         'scripts/pointer_predicates.py','scripts/storage_kernel.py']:
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('original')
            before=inputs(root)
            for name in ['src/vec.rs','src/budget.rs','tests/common/mod.rs','Cargo.lock','scripts/heap_callers.py',
                         'tools/memory-proof/binary-heap.verus.rs','tools/memory-proof/storage.verus.rs',
                         'tools/memory-proof/core-contracts.verus.rs','scripts/storage_kernel.py']:
                p=root/name;p.write_text('changed')
                self.assertNotEqual(inputs(root),before,name)
                p.write_text('original');self.assertEqual(inputs(root),before)
            new=root/'src/new_dependency.rs';new.write_text('new')
            self.assertNotEqual(inputs(root),before)
            new.unlink()
            ignored=root/'target/verification/run.log';ignored.parent.mkdir(parents=True);ignored.write_text('log')
            self.assertEqual(inputs(root),before)
    def test_memory_census_delegates_only_registered_heap_modules(self):
        from verify_binary_heap import FILES
        from verify_wrapping_memory import inventory,coverage
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            unknown='src/collections/binary_heap/unreviewed.rs'
            for name in [*FILES,unknown,'src/span.rs']:
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text('')
            with patch('verify_wrapping_memory.subprocess.check_output',return_value='[]') as parse:
                inventory(root)
                selected=set(parse.call_args.args[0][1:])
            self.assertEqual(selected,{unknown,'src/span.rs'})
            row=dict(file=unknown,kind='modular_call',context='',function='rogue',expression='wrapping_add(n,1)')
            with self.assertRaisesRegex(AssertionError,'modular call has no verified contract'):
                coverage([row])

    def test_memory_census_delegates_only_registered_scratch_modules(self):
        from verify_scratch_slice import FILES
        from verify_wrapping_memory import inventory,coverage
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            unknown='src/scratch/unreviewed.rs'
            for name in [*FILES,unknown,'src/span.rs']:
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text('')
            with patch('verify_wrapping_memory.subprocess.check_output',return_value='[]') as parse:
                inventory(root)
                selected=set(parse.call_args.args[0][1:])
            self.assertEqual(selected,{unknown,'src/span.rs'})
            row=dict(file=unknown,kind='modular_call',context='',function='rogue',expression='wrapping_add(n,1)')
            with self.assertRaisesRegex(AssertionError,'modular call has no verified contract'):
                coverage([row])
    def test_hash_set_separate_domain_rejects_new_files_and_changed_delegation(self):
        import shutil
        from verify_hash_set import bindings, is_hash_set
        self.assertTrue(is_hash_set('src/collections/hash_set.rs'))
        self.assertFalse(is_hash_set('src/collections/hash_set/new_owner.rs'))
        with tempfile.TemporaryDirectory() as tmp:
            work=Path(tmp);dest=work/'src/collections'
            dest.mkdir(parents=True)
            shutil.copyfile(ROOT/'src/collections/hash_set.rs',dest/'hash_set.rs')
            shutil.copytree(ROOT/'src/collections/hash_set',dest/'hash_set')
            with patch('verify_hash_set.subprocess.check_output',return_value='[]'):
                self.assertEqual(len(bindings(work)),3)
                new=dest/'hash_set/new_owner.rs';new.write_text('pub struct NewOwner;')
                with self.assertRaisesRegex(AssertionError,'domain changed'):bindings(work)
                new.unlink()
                source=dest/'hash_set.rs';source.write_text(source.read_text()+'\nfn unreviewed() {}\n')
                with self.assertRaisesRegex(AssertionError,'requires review'):bindings(work)
    def test_selected_memory_scope_and_no_implicit_full_proof(self):
        jobs=plan('btree-set',['tests','miri'],ROOT/'target/probe')
        self.assertEqual(len(jobs),2)
        for job in jobs:
            self.assertIn('btree_set',job['command'])
            self.assertNotIn('source_certificate.py',' '.join(job['command']))
            self.assertNotIn('--test shared',' '.join(job['command']))
    def test_direct_and_model_evidence_are_distinct(self):
        direct=plan('budget',['verus'],ROOT/'target/probe')[0]
        model=plan('string',['models'],ROOT/'target/probe')[0]
        self.assertEqual(direct['kind'],'direct-product-source-proof')
        self.assertEqual(model['kind'],'projected-model-proof')
        self.assertIn('budget-admit',direct['command'])
        self.assertIn('local-budget',direct['command'])
        self.assertIn('btree-search-cursors',plan('btree-set',['verus'],ROOT/'target/probe')[0]['command'])
        with self.assertRaises(ValueError):plan('box',['verus'],ROOT/'target/probe')
        with self.assertRaises(ValueError):plan('vec',['certificate'],ROOT/'target/probe')
        self.assertIn('integer',plan('arithmetic',['verus'],ROOT/'target/probe')[0]['command'])
        self.assertIn('arithmetic',plan('arithmetic',['direct-source'],ROOT/'target/probe')[0]['command'])
        with self.assertRaisesRegex(ValueError,'projections have been removed'):
            plan('arithmetic',['models'],ROOT/'target/probe')
    def test_loom_plan_instruments_actual_atomics_and_reduced_limits(self):
        job=plan('shared',['loom'],ROOT/'target/probe')[0]
        self.assertEqual(job['environment']['RUSTFLAGS'],'--cfg jzap_loom --cfg jzap_small_counts')
    def test_inventory_is_independent_of_solver_and_review_seals(self):
        job=plan('btree-set',['inventory'],ROOT/'target/probe')[-1]
        self.assertTrue(job['command'][0].endswith('/unsafe_sites'))
        self.assertIn('src/collections/btree_set/algebra.rs',job['command'])
        self.assertNotIn('source_certificate.py',' '.join(job['command']))
    def test_consolidated_drivers_keep_unique_checks(self):
        self.assertTrue({'small-counts','sbom'}<=set(FULL))
        job=plan('shared',['small-counts'],ROOT/'target/probe')[0]
        self.assertEqual(job['environment']['RUSTFLAGS'],'--cfg jzap_small_counts')
        self.assertIn('tools/shared-loom/Cargo.lock',' '.join(str(j['command']) for j in plan('all',['audit'],ROOT/'target/probe')))
    def test_btree_deep_fuzz_seeds_are_reproduced(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            jobs=plan('btree',['fuzz'],Path(tmp))
            subprocess.run(jobs[0]['command'],check=True)
            self.assertIn('-max_len=16384',jobs[1]['command'])
            self.assertIn(str(Path(tmp)/'btree-corpus'),jobs[1]['command'])
            for count in (12,144,1200):
                data=(Path(tmp)/'btree-corpus'/str(count)).read_bytes()
                self.assertEqual(len(data),count*4+28)
                self.assertEqual(data[:4],bytes([255,0,0,0]))
                self.assertEqual(data[-4:],bytes([8,53,0,7]))
    def test_every_selectable_plan_resolves_script_paths(self):
        for area in AREAS:
            for check in CHECKS:
                try:jobs=plan(area,[check],ROOT/'target/probe')
                except ValueError:continue
                for job in jobs:
                    for token in job['command']:
                        if token.startswith('scripts/'):self.assertTrue((ROOT/token).is_file(),(area,check,token))
    def test_sbom_requires_a_new_result_and_preserves_existing_files(self):
        import os,subprocess
        with tempfile.TemporaryDirectory() as tmp:
            work=Path(tmp);out=work/'out';out.mkdir()
            cargo=work/'cargo';cargo.write_text('#!/bin/sh\nexit 0\n');cargo.chmod(0o755)
            command=plan('all',['sbom'],out)[0]['command']
            def run():return subprocess.run(command,cwd=work,env=dict(os.environ,PATH=str(work)),capture_output=True)
            self.assertNotEqual(run().returncode,0)
            self.assertFalse((out/'jzap-sbom.json').exists())
            existing=work/'jzap-sbom.json';existing.write_text('original')
            self.assertNotEqual(run().returncode,0)
            self.assertEqual(existing.read_text(),'original')
    def run_jobs(self,commands,kind='test-fixture',**kwargs):
        jobs=[dict(name=str(i),command=cmd,kind=kind,environment={}) for i,cmd in enumerate(commands)]
        with tempfile.TemporaryDirectory(prefix='jzap-replay-test-') as tmp:
            out=Path(tmp)
            with contextlib.redirect_stdout(io.StringIO()):code=execute(jobs,out,**kwargs)
            return code,json.loads((out/'summary.json').read_text())
    def test_failed_command_leaves_remaining_work_unrun(self):
        code,r=self.run_jobs([[sys.executable,'-c','pass'],[sys.executable,'-c','raise SystemExit(7)'],[sys.executable,'-c','pass']])
        self.assertEqual(code,1);self.assertFalse(r['passed_all_selected'])
        self.assertEqual([x['status'] for x in r['results']],['passed','failed','not-run'])
        self.assertEqual(r['results'][1]['exit_code'],7)
    def test_keep_going_does_not_hide_a_failure(self):
        code,r=self.run_jobs([[sys.executable,'-c','raise SystemExit(2)'],[sys.executable,'-c','pass']],keep_going=True)
        self.assertEqual(code,1);self.assertEqual([x['status'] for x in r['results']],['failed','passed'])
    def test_missing_tool_and_timeout_are_not_passes(self):
        code,r=self.run_jobs([['/nonexistent/jzap-verification-tool']]);self.assertEqual(code,1);self.assertEqual(r['results'][0]['status'],'missing-tool')
        code,r=self.run_jobs([[sys.executable,'-c','import time;time.sleep(30)']],timeout=0.05)
        self.assertEqual(code,1);self.assertEqual(r['results'][0]['status'],'timed-out')
    def test_all_selected_successes(self):
        code,r=self.run_jobs([[sys.executable,'-c','print("checked")']]);self.assertEqual(code,0);self.assertTrue(r['passed_all_selected'])
    def test_kani_zero_exit_without_proofs_is_not_success(self):
        from types import SimpleNamespace
        for output in ['', 'Complete - 0 successfully verified harnesses, 0 failures, 0 total.',
                       'Complete - 1 successfully verified harnesses, 1 failures, 2 total.']:
            with patch('verify.source_identity',return_value={'input_sha256':'fixed'}),patch('verify.subprocess.Popen') as popen:
                def process(*args,**kwargs):
                    kwargs['stdout'].write(output);kwargs['stdout'].flush()
                    return SimpleNamespace(wait=lambda timeout=None:0)
                popen.side_effect=process
                code,r=self.run_jobs([['cargo','kani']],kind='actual-Rust-model-check')
            self.assertEqual(code,1);self.assertEqual(r['results'][0]['status'],'no-verification-result')
    def test_timeout_escalates_for_process_ignoring_termination(self):
        code,r=self.run_jobs([[sys.executable,'-c','import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);print("ready",flush=True);time.sleep(30)']],timeout=0.2)
        self.assertEqual(code,1);self.assertEqual(r['results'][0]['status'],'timed-out')
    def test_failed_direct_proof_cannot_retain_an_old_success(self):
        from verify_direct_verus import verify
        with tempfile.TemporaryDirectory(prefix='jzap-direct-receipt-') as tmp:
            out=Path(tmp);summary=out/'summary.json';summary.write_text('{"status":"pass"}')
            with patch('verify_direct_verus.executable',side_effect=RuntimeError('tool unavailable')):
                with self.assertRaises(RuntimeError):verify(out=out,targets=['bounded'])
            self.assertFalse(summary.exists())
    def test_changed_source_invalidates_otherwise_successful_run(self):
        with patch('verify.source_identity',side_effect=[{'input_sha256':'before'},{'input_sha256':'after'}]):
            code,r=self.run_jobs([[sys.executable,'-c','pass']])
        self.assertEqual(code,1);self.assertFalse(r['source_unchanged']);self.assertFalse(r['passed_all_selected'])
class CampaignTests(unittest.TestCase):
    def test_resumed_campaign_runs_each_step_once_and_rejects_changed_evidence(self):
        import source_certificate as certificate
        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw);out=root/'out';out.mkdir();receipt=root/'receipt.json'
            step=[sys.executable,'-c','import pathlib,time;pathlib.Path("receipt.json").write_text(str(time.time_ns()))']
            with patch.dict(certificate.RECEIPTS,{'probe':['receipt.json']}),contextlib.redirect_stdout(io.StringIO()):
                first=certificate.Campaign(out,'a',False,root=root)
                self.assertEqual(first.run('probe',step),0);written=receipt.read_text()
                second=certificate.Campaign(out,'a',True,root=root)
                self.assertEqual(second.run('probe',step),0)
                self.assertEqual(receipt.read_text(),written)
                self.assertEqual(second.steps[0]['invocation'],1)
                self.assertEqual(len(second.state['invocations']),2)
                with self.assertRaises(AssertionError):second.run('probe',step+['other'])
                with self.assertRaises(AssertionError):certificate.Campaign(out,'b',True,root=root)
                (out/'probe.log').write_text('edited')
                with self.assertRaises(AssertionError):certificate.Campaign(out,'a',True,root=root).run('probe',step)
                (out/'probe.log').write_text('')
                receipt.write_text('edited')
                with self.assertRaises(AssertionError):certificate.Campaign(out,'a',True,root=root).run('probe',step)
                fresh=certificate.Campaign(out,'a',False,root=root)
                self.assertEqual(fresh.run('probe',step),0)
                self.assertNotEqual(receipt.read_text(),'edited')
                self.assertEqual(fresh.steps[0]['invocation'],1)
                killed=[sys.executable,'-c','import os,signal;os.kill(os.getpid(),signal.SIGKILL)']
                self.assertLess(fresh.run('killed',killed),0)
                self.assertNotIn('killed',fresh.state['steps'])

class DistributedCampaignTests(unittest.TestCase):
    def setUp(self):
        from certificate_artifacts import collect, publish
        from source_certificate import Campaign

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.directory = root / 'evidence'
        self.bundle = self.directory / 'certificate-test'
        self.manifest = self.bundle / 'manifest.json'
        self.context = dict(commit='abc', source_sha256='fingerprint', repository='owner/repo',
                            run_id='1000', run_attempt='1')
        self.stages = {'test': ('', ('probe',))}
        self.receipts = {'probe': ['receipt.json']}
        self.command = [sys.executable, '-c', 'from pathlib import Path; Path("receipt.json").write_text("{}")']
        output = root / 'output'
        output.mkdir()
        with patch.dict('source_certificate.RECEIPTS', self.receipts), contextlib.redirect_stdout(io.StringIO()):
            campaign = Campaign(output, self.context['source_sha256'], False, root=root)
            self.assertEqual(campaign.run('probe', self.command), 0)
        publish(self.bundle, 'test', self.context, campaign.steps, root, output)
        self.collect = lambda: collect(self.directory, self.context, self.stages, self.receipts,
                                       {'probe': (self.command, {})}, ('release',))

    def change_manifest(self, change):
        manifest = json.loads(self.manifest.read_text())
        change(manifest)
        self.manifest.write_text(json.dumps(manifest))

    def test_collects_fresh_evidence_without_repeating_step(self):
        steps, files = self.collect()
        self.assertEqual(steps['probe']['exit_code'], 0)
        self.assertEqual(files['checkout/receipt.json'].read_text(), '{}')
        self.assertIn('output/probe.log', files)

    def test_rejects_different_commit_fingerprint_or_run_attempt(self):
        for key in self.context:
            with self.subTest(key=key), patch.dict(self.context, {key: 'different'}):
                with self.assertRaisesRegex(AssertionError, 'stale or mismatched'):
                    self.collect()

    def test_rejects_missing_job_or_receipt(self):
        self.stages['missing'] = ('', ('absent',))
        with self.assertRaisesRegex(AssertionError, 'stage artifacts'):
            self.collect()
        del self.stages['missing']
        self.change_manifest(lambda manifest: manifest['steps'][0]['files'].pop('checkout/receipt.json'))
        with self.assertRaisesRegex(AssertionError, 'evidence files'):
            self.collect()

    def test_rejects_modified_receipt(self):
        (self.bundle / 'checkout/receipt.json').write_text('modified')
        with self.assertRaisesRegex(AssertionError, 'digest differs'):
            self.collect()

    def test_rejects_failed_step(self):
        self.change_manifest(lambda manifest: manifest['steps'][0].update(exit_code=1))
        with self.assertRaisesRegex(AssertionError, 'failed step'):
            self.collect()

    def test_rejects_changed_command(self):
        self.change_manifest(lambda manifest: manifest['steps'][0]['command'].append('--reuse-models'))
        with self.assertRaisesRegex(AssertionError, 'unexpected command'):
            self.collect()

    def test_rejects_unlisted_artifact_file(self):
        (self.bundle / 'unlisted.txt').touch()
        with self.assertRaisesRegex(AssertionError, 'unlisted artifact files'):
            self.collect()

class LinkCampaignTests(unittest.TestCase):
    def test_bplus_route_rejects_changed_ancestor_publication(self):
        from bplus_bindings import LOOKUP, SOURCES, check

        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            for name in SOURCES:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((ROOT / name).read_bytes())
            check(root)
            lookup = root / LOOKUP
            original = lookup.read_text()
            self.assertIn('slot.write(id);', original)
            lookup.write_text(original.replace('slot.write(id);', ''))
            with self.assertRaisesRegex(AssertionError, r'unbound B\+ source'):
                check(root)

    def test_retained_bplus_guard_requires_reviewed_callers(self):
        from link_call_graph import PAIR_WINDOW_NEXT, PAIR_WINDOW_PATH, SLICE_INDEX_FAIL, bind_pair_window_edges
        from source_certificate import classify

        edge = dict(function=f'10 <{PAIR_WINDOW_NEXT}>:',
                    target=SLICE_INDEX_FAIL, location='/rust/core/src/slice/index.rs:569')
        assembly = [
            edge['function'],
            f'20 <{PAIR_WINDOW_PATH[0]}>:',
            f'   20: call 10 <{PAIR_WINDOW_NEXT}>',
            f'30 <{PAIR_WINDOW_PATH[1]}>:',
            f'   30: call 20 <{PAIR_WINDOW_PATH[0]}>',
            f'40 <{PAIR_WINDOW_PATH[2]}>:',
            f'   40: call 30 <{PAIR_WINDOW_PATH[1]}>',
        ]
        with self.assertRaisesRegex(AssertionError, r'unbound B\+ pair-window caller'):
            classify(edge)
        bind_pair_window_edges([edge], '\n'.join(assembly), '')
        self.assertEqual(classify(edge), ('bplus-pair-window-advance', ['pair_window_advance']))
        with self.assertRaisesRegex(ValueError, 'unexpected callers'):
            bind_pair_window_edges([edge], '\n'.join([*assembly, '50 <unexpected>:', *assembly[-1:]]), '')


class PremiseTests(unittest.TestCase):
    def test_spec_functions_are_not_verified_names(self):
        from premise_status import verified_function_names
        text = """verus! {
            spec fn a() -> bool { true }
            pub open spec fn b() -> bool { true }
            pub(crate) closed spec fn c() -> bool { true }
            spec(checked) fn d() -> bool { true }
            proof fn e() {}
            pub broadcast proof fn f() {}
            fn g() {}
            pub(crate) fn h<T>(x: T) {}
            exec fn i() {}
        }"""
        self.assertEqual(verified_function_names(text), {'e', 'f', 'g', 'h', 'i'})

    def test_guarded_increments_are_pinned_next_to_their_guards(self):
        from premise_status import premise
        from verify_wrapping_memory import FAMILIES, guarded_stores
        files = ('src/init/driver.rs', 'src/vec/staging_driver.rs')
        texts = {name: (ROOT / name).read_text() for name in files}
        guarded_stores(texts)
        self.assertEqual(premise('guarded_increment')['basis'], 'no-premise')
        for name in files:
            self.assertEqual(FAMILIES[(name, '', 'run')], (1, ['guarded_increment']))
        # The functions' own numeric requires stays a stated premise.
        self.assertEqual(premise('admitted_cursor')['status'], 'stated-not-proved')
        self.assertEqual(premise('staged_collection_extent')['status'], 'stated-not-proved')
        for name, old, new in [
                (files[0], 'while state.get() < end {', 'while state.get() <= end {'),
                (files[0], 'let index = state.get();', 'let index = state.get(); let index = end;'),
                (files[1], 'if len >= limit {', 'if len > limit {'),
                (files[1], 'let next = wrapping_add(len, 1);', 'let len = limit; let next = wrapping_add(len, 1);')]:
            self.assertIn(old, texts[name])
            with self.assertRaises(AssertionError):
                guarded_stores({**texts, name: texts[name].replace(old, new)})

    def test_disposition_requires_a_verified_contract_and_an_established_premise(self):
        from premise_status import PROVED, STATED_NOT_PROVED, UNPROVED, disposition
        verified = {'c_keep_next', 'c_keep_live', 'adopted_owner', 'direct:bplus-partial', 'lookup_path_read', 'unknown_contract'}
        self.assertEqual(disposition('c_keep_next', verified), PROVED)
        # Issue #16, group B (owner decision of 2026-12-10): the second caller is accepted
        # under rule A, so c_keep_live needs both owners closed.
        with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
            disposition('c_keep_live', verified)
        closed = {'Vec': dict(closed=True), 'VecDeque': dict(closed=True)}
        self.assertEqual(disposition('c_keep_live', verified, closed), 'instantiated-kani+local')
        with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
            disposition('c_keep_live', verified, {'Vec': dict(closed=True), 'VecDeque': dict(closed=False)})
        self.assertEqual(disposition('direct:bplus-partial', verified), PROVED)
        self.assertEqual(disposition('adopted_owner', verified), STATED_NOT_PROVED)
        # A projection-only backing is never reported as connected.
        self.assertEqual(disposition('lookup_path_read', verified), STATED_NOT_PROVED)
        self.assertEqual(disposition('btree_cursor', verified), UNPROVED)
        with self.assertRaisesRegex(AssertionError, 'contract has no recorded premise status'):
            disposition('unknown_contract', verified)

    def test_every_modular_family_contract_has_a_premise_status(self):
        from premise_status import premise
        from verify_wrapping_memory import FAMILIES
        for _, contracts in FAMILIES.values():
            for contract in contracts:
                # instantiated-kani since issue #16 (Vec local premises): spare_view_before_slice. The modular
                # ledger still reports such a call as stated (row_premise accepts established contracts only).
                self.assertIn(premise(contract)['status'], ('established', 'stated-not-proved', 'pinned-drop-model', 'instantiated-kani',
                                                            'instantiated-kani+local'))

    def test_modular_ledger_reports_each_call_premise(self):
        from verify_wrapping_memory import FAMILIES, coverage
        census = [dict(file=file, context=context, function=function, kind='modular_call', expression='')
                  for (file, context, function), (count, _) in FAMILIES.items() for _ in range(count)]
        premises = {(row['site']['file'], row['site']['function']): row['premise'] for row in coverage(census)}
        self.assertEqual(premises[('src/compaction.rs', 'keep_live')], 'stated-not-proved')
        self.assertEqual(premises[('src/collections/btree_map/view/bplus/partial.rs', 'pass_over')], 'established')
        self.assertEqual(premises[('src/vec/edit.rs', 'restore_tail')], 'stated-not-proved')
        # One stated contract makes the whole call stated.
        self.assertEqual(premises[('src/span.rs', 'next')], 'stated-not-proved')

    def test_a_verified_function_does_not_discharge_its_own_requires(self):
        from premise_status import premise, row_premise
        # Both stores follow a guard inside a directly verified function, but
        # that function's numeric requires is met only by unverified callers.
        for contract, function, requires in [
                ('admitted_cursor', 'init::driver::run', '`old(state)@ <= end`'),
                ('staged_collection_extent', 'vec::staging_driver::run', '`initial_cap <= limit`')]:
            entry = premise(contract)
            self.assertEqual(entry['status'], 'stated-not-proved')
            for text in (function, requires, 'not verified'):
                self.assertIn(text, entry['evidence'])
            self.assertEqual(row_premise([contract]), 'stated-not-proved')
        for file, function, target in [('src/init/driver.rs', 'run', 'init-prefix'),
                                       ('src/vec/staging_driver.rs', 'run', 'vec-staging')]:
            source = (ROOT / file).read_text()
            head = source.index('pub(crate) fn ' + function + '<')
            spec = source[source.rfind('verus_spec(', 0, head):head]
            # The requires the evidence names is the one on the product function.
            self.assertIn('requires', spec)
            from verify_direct_verus import TARGETS
            self.assertIn(target, TARGETS)

    def test_certificate_rows_have_no_fixed_disposition(self):
        from source_certificate import BPLUS_ANCESTOR, obligation_counts, obligations
        from premise_status import PROVED, STATED_NOT_PROVED, UNPROVED
        site = dict(file='src/x.rs', function='f')
        owner = dict(source_bindings=dict(bindings=[
            dict(site=site, contract='c_keep_next', role='state-publication'),
            dict(site=site, contract='adopted_owner', role='state-publication'),
            dict(site=site, contract='kani:within_capacity_push_preserves_every_numeric_owner', role='state-publication')]))
        string = dict(bindings=[dict(site=site, contract='UTF-8-owner-transfer')])
        area = dict(bindings=[dict(site=site, contract='btree_cursor', role='cursor')])
        lookup = (ROOT / BPLUS_ANCESTOR['file']).read_text()
        verified = {'c_keep_next', 'adopted_owner', 'btree_cursor', 'lookup_path_read'}
        rows = obligations(owner, string, (area,), verified, lookup)
        self.assertEqual([r['disposition'] for r in rows],
                         [PROVED, STATED_NOT_PROVED, UNPROVED, UNPROVED, STATED_NOT_PROVED, STATED_NOT_PROVED])
        self.assertEqual(rows[-1]['contract'], 'lookup_path_read')
        from premise_status import INSTANTIATED, TRUSTED
        self.assertEqual(obligation_counts(rows), {PROVED: 1, INSTANTIATED: 0, 'instantiated-kani@method': 0, 'instantiated-kani+local': 0, 'instantiated-kani+trust': 0, 'instantiated-kani+guard': 0, TRUSTED: 0, 'pinned-drop-model': 0, 'relaxed-projection': 0, 'pinned-ownership-induction': 0, 'pinned-ownership-induction+trust': 0, 'pinned-credit-induction': 0, 'pinned-credit-induction+trust': 0, 'pinned-handle-induction': 0, 'pinned-handle-induction+trust': 0, 'auto-trait-shadow': 0, 'no-premise@pinned-chain': 0, 'instantiated-kani+trust@fresh-allocation': 0, 'local-induction@projection': 0, 'model-projection@sampled-kani': 0, 'model-projection@kani-k46': 0, STATED_NOT_PROVED: 3, UNPROVED: 2})
        # Without a verified lemma the B+ ancestor row is unproved, not connected.
        self.assertEqual(obligations(owner, string, (area,), verified - {'lookup_path_read'}, lookup)[-1]['disposition'], UNPROVED)
        with self.assertRaisesRegex(AssertionError, 'B\\+ ancestor read moved'):
            obligations(owner, string, (area,), verified, lookup.replace(BPLUS_ANCESTOR['expression'], 'ancestor.read()'))

    def test_instantiated_kani_needs_a_closed_owner_and_the_exact_invariant(self):
        import shutil
        from premise_status import (INSTANTIATED, INSTANTIATED_KANI, STATED_NOT_PROVED, TRUSTED, TRUST_BOUNDARY,
                                    check_instantiated, disposition, premise)
        from source_certificate import BPLUS_ANCESTOR, obligation_counts, obligations
        closed = {'Buffer': dict(closed=True), 'Vec': dict(closed=True), 'BinaryHeap': dict(closed=True),
                  'ScratchBuf': dict(closed=True), 'Scratch': dict(closed=True), 'VecDeque': dict(closed=True),
                  'IntoIter': dict(closed=True), 'Capacity': dict(closed=True)}
        vec = {'checked_owner_length', 'split_owner', 'shortened_owner', 'owner_to_array',
               'memory_reserve', 'insertion_before_moves', 'internal_copy_before_append', 'drain_constructor'}
        # Issue #16, Vec and Box local premises: seven more, restated as the exact invariant.
        restated = {'checked_index_before_access', 'removal_before_moves', 'swap_remove_before_moves',
                    'spare_view_before_slice', 'owned_resize_in_owner', 'clone_within_owner', 'owned_iterator_constructor'}
        vec |= restated | {'owner_bulk_commit'}
        # Owner decisions and the precedent rule of 2026-12-08: two owners, call_requires, harness contracts.
        decided = {'append_owner', 'exchanged_owners', 'initialized_operation', 'complete_splice', 'retained_in_owner',
                   'dedup_in_owner', 'kani:suffix_guard_restores_every_admitted_original_length',
                   'kani:within_capacity_push_preserves_every_numeric_owner'}
        self.assertEqual(set(INSTANTIATED_KANI), {'buffer_reserve', 'buffer_push', 'buffer_finish', 'buffer_collect', 'buffer_append',
                                                  'owned_iterator_cursor'} | vec | decided
                         # Owner decision of 2026-12-17: Capacity closed as an owner.
                         | {'capacity_bytes'}
                         # Owner decision 8ade2a6: InitSlot and Prefix, closed jointly by scripts/slot_owners.py.
                         | {'init_slot_owner', 'prefix_owner'})
        self.assertEqual({c for c, r in INSTANTIATED_KANI.items() if r.get('form') == 'expanded'},
                         {'memory_reserve', 'insertion_before_moves', 'internal_copy_before_append', 'drain_constructor'} | restated
                         | {'retained_in_owner', 'dedup_in_owner'})
        self.assertEqual(TRUST_BOUNDARY, {'string_raw_parts_caller': 'public-unsafe-caller',
                                          'shared_raw_increment_caller': 'public-unsafe-caller',
                                          'shared_raw_decrement_caller': 'public-unsafe-caller',
                                          'shared_non_null_caller': 'core-semantics',
                                          'hash_entropy_caller': 'entropy-source',
                                          'hash_neon_mask_octet': 'core-semantics', 'hash_neon_nibble_pair': 'core-semantics',
                                          'deque_raw_parts_caller': 'std-adoption',
                                          'raw_parts_owner': 'public-unsafe-caller',
                                          # Issue #16, group A (applied by precedent on 2026-12-10).
                                          **{n: 'public-unsafe-caller' for n in ('init_from_raw_caller', 'init_mark_initialized_caller',
                                                                                 'init_disarm_field_caller')},
                                          **{n: 'core-semantics' for n in ('copy_slice_trust_caller', 'array_slice_trust_caller',
                                                                           'local_array_initialize_caller', 'slice_capacity_caller')},
                                          'scratch_bytes_storage_caller': 'core-semantics'})
        verified = set(INSTANTIATED_KANI) | {'buffer_span', 'reservation_before_bulk_write', 'adopted_owner'}
        slots = {'InitSlot': dict(closed=True), 'Prefix': dict(closed=True)}
        for contract in INSTANTIATED_KANI:
            self.assertEqual(premise(contract)['status'], INSTANTIATED)
            self.assertEqual(disposition(contract, verified, {**closed, **slots}), INSTANTIATED)
            owner = INSTANTIATED_KANI[contract]['owner']
            if owner in slots:
                # An open slot owner leaves its rows stated rather than failing the certificate.
                for closure in (None, {**closed, owner: dict(closed=False)}, {}):
                    self.assertEqual(disposition(contract, verified, closure), STATED_NOT_PROVED)
                continue
            for closure in (None, {**closed, owner: dict(closed=False)}, {}):
                with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                    disposition(contract, verified, closure)
        # Premises that are not exactly an owner invariant stay stated.
        stays = ('buffer_span', 'reservation_before_bulk_write', 'commit_reserved_owner',
                 'adopted_owner', 'clone_within_operation', 'owner_storage_release',
                 'owned_resize_operation', 'retained_loop', 'dedup_loop')
        verified |= set(stays)
        for contract in stays:
            self.assertEqual(disposition(contract, verified, closed), STATED_NOT_PROVED)
        # 30 instantiated-kani contracts, 11 instantiated-kani+local heap contracts,
        # the eight scratch contracts (rules A and C, issue #16 unit 8), the VecDeque callers
        # (issue #16 unit 4) and the two
        # Vec capacity contracts of rule A, and the nine group B contracts (issue #16:
        # scratch_pop_caller, seven heap guard callers and the set_len wrapper), and the two
        # compaction contracts (owner decision of 2026-12-10).
        self.assertEqual(len(check_instantiated(ROOT, closed)), 91)
        self.assertEqual(len(check_instantiated(ROOT, {**closed, **slots})), 93)
        with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
            check_instantiated(ROOT, {'Buffer': dict(closed=False), 'Vec': dict(closed=True)})
        with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
            check_instantiated(ROOT, {'Buffer': dict(closed=True), 'Vec': dict(closed=False)})
        vsite = dict(file='src/vec/edit.rs', function='try_drain', context='Vec < T , P , L >')
        check_instantiated(ROOT, closed, [(vsite, 'drain_constructor')])
        for other in (dict(vsite, file='src/clone.rs'), dict(vsite, context='Vec < u8 , P , L >')):
            with self.assertRaisesRegex(AssertionError, 'outside a function of the owner'):
                check_instantiated(ROOT, closed, [(other, 'drain_constructor')])
        # Owner decision of 2026-12-17: Capacity has the element as its one type parameter.
        csite = dict(file='src/capacity.rs', function='layout', context='Capacity < T >')
        check_instantiated(ROOT, closed, [(csite, 'capacity_bytes')])
        for other in (dict(csite, file='src/vec.rs'), dict(csite, context='Capacity < u8 >'),
                      dict(csite, context='Capacity < [T ; 2] >')):
            with self.assertRaisesRegex(AssertionError, 'outside a function of the owner'):
                check_instantiated(ROOT, closed, [(other, 'capacity_bytes')])
        site = dict(file='src/boxed/buffer.rs', function='push', context='Buffer < T , P >')
        check_instantiated(ROOT, closed, [(site, 'buffer_push')])
        for other in (dict(site, file='src/vec.rs'), dict(site, context='Buffer < u8 , P >')):
            with self.assertRaisesRegex(AssertionError, 'outside a function of the owner'):
                check_instantiated(ROOT, closed, [(other, 'buffer_push')])
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
            shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
            shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
            path = Path(tmp) / 'tools/memory-proof/operation-closure.verus.rs'
            text = path.read_text()
            old = 'fn buffer_finish(len:usize,cap:usize,size:usize,accepted:bool)->(r:Option<OwnerState>)\n    requires len<=cap,byte_valid(cap,size),'
            self.assertEqual(text.count(old), 1)
            path.write_text(text.replace(old, old + 'len>0,'))
            with self.assertRaisesRegex(AssertionError, 'not exactly the owner invariant'):
                check_instantiated(tmp, closed)
            path.write_text(text)
            # The second accepted text (the expanded Vec invariant) is exact too:
            # a weaker or a stronger expanded requires is refused.
            path = Path(tmp) / 'tools/memory-proof/wrapping-memory.verus.rs'
            text = path.read_text()
            old = 'fn memory_reserve(len: usize, cap: usize, limit: usize'
            self.assertEqual(text.count(old), 1)
            head = text.index(old)
            clause = text.index('requires', head)
            line_end = text.index('\n', clause)
            for changed in ('requires len <= cap, byte_valid(cap, size),', 'requires len <= cap <= limit, byte_valid(cap, size), len > 0,'):
                path.write_text(text[:clause] + changed + text[line_end:])
                with self.assertRaisesRegex(AssertionError, 'not exactly the owner invariant'):
                    check_instantiated(tmp, closed)
            path.write_text(text)
            check_instantiated(tmp, closed)
        owner = dict(source_bindings=dict(bindings=[
            dict(site=site, contract='buffer_push', role='state-publication'),
            dict(site=site, contract='buffer_span', role='state-lend')]))
        lookup = (ROOT / BPLUS_ANCESTOR['file']).read_text()
        import local_acceptance
        # The direct target of compact_one (issue #16, group B: the compaction discharge).
        verified |= set(local_acceptance.CONTRACTS) | set(local_acceptance.ENTRIES) | {'direct:vec-compaction'}
        rows = obligations(owner, dict(bindings=[]), (), verified | {'lookup_path_read'}, lookup, closed)
        self.assertEqual(obligation_counts(rows)[INSTANTIATED], 1)
        self.assertEqual(obligation_counts(rows)[TRUSTED], 0)
        with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
            obligations(owner, dict(bindings=[]), (), verified | {'lookup_path_read'}, lookup, {'Buffer': dict(closed=False)})

    def test_heap_contracts_take_only_the_local_rule(self):
        # Issue #16, unit 7: no heap caller is accepted as plain instantiated-kani
        # (its requires is not exactly the Vec invariant); 11 are
        # instantiated-kani+local (rule A), two stay stated.
        import premise_status
        from premise_status import INSTANTIATED_LOCAL, STATED_NOT_PROVED, check_instantiated, disposition
        import local_acceptance
        heap = list(local_acceptance.verify_binary_heap_contracts())
        closed = {'Buffer': dict(closed=True), 'Vec': dict(closed=True), 'BinaryHeap': dict(closed=True),
                  'ScratchBuf': dict(closed=True), 'Scratch': dict(closed=True), 'VecDeque': dict(closed=True),
                  'IntoIter': dict(closed=True), 'Capacity': dict(closed=True)}
        self.assertEqual(set(local_acceptance.LEFT), {'heap_peek_caller', 'heap_restore_caller'})
        for contract in heap:
            expected = STATED_NOT_PROVED if contract in local_acceptance.LEFT else INSTANTIATED_LOCAL
            self.assertEqual(disposition(contract, set(heap), closed), expected)
            if expected == INSTANTIATED_LOCAL:
                for open_owner in ('Vec', 'BinaryHeap'):
                    with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                        disposition(contract, set(heap), {**closed, open_owner: dict(closed=False)})
            for form in ('requires', 'expanded'):
                row = dict(owner='Vec', maintained='tools/memory-proof/binary-heap.verus.rs', form=form,
                           words=dict(s='s', len='len', cap='cap', limit='limit'), call_requires=())
                with patch.dict(premise_status.INSTANTIATED_KANI, {contract: row}):
                    with self.assertRaisesRegex(AssertionError, 'not exactly the owner invariant'):
                        check_instantiated(ROOT, closed)
        site = dict(file='src/collections/binary_heap.rs', function='pop', context='BinaryHeap < T , P , L >')
        with self.assertRaisesRegex(AssertionError, 'outside a function of the owner'):
            check_instantiated(ROOT, closed, [(site, 'shortened_owner')])

    def test_local_rule_refuses_each_unsound_case(self):
        # Rule A (approved 2026-11-28): the controls the owner asked for.
        import local_acceptance as la
        import heap_callers
        closed = {'Buffer': dict(closed=True), 'Vec': dict(closed=True), 'BinaryHeap': dict(closed=True),
                  'ScratchBuf': dict(closed=True), 'Scratch': dict(closed=True), 'VecDeque': dict(closed=True),
                  'IntoIter': dict(closed=True), 'Capacity': dict(closed=True)}
        self.assertEqual(set(la.check(ROOT, closed)), set(la.CONTRACTS))

        def copy(tmp):
            shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
            shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
            shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
            return Path(tmp)

        def edit(root, file, old, new):
            path = root / file
            text = path.read_text()
            self.assertEqual(text.count(old), 1, (file, old))
            path.write_text(text.replace(old, new))
        # (1) An extra, undischarged conjunct in an entry caller's requires.
        with tempfile.TemporaryDirectory() as tmp:
            root = copy(tmp)
            edit(root, la.MODEL, 'paired_storage(s,cap,size),len>0,\n{', 'paired_storage(s,cap,size),len>0,len>1,\n{')
            with self.assertRaisesRegex(AssertionError, 'undischarged or missing local fact'):
                la.check(root, closed)
        # ... and a caller-discharged contract whose requires gains a conjunct
        # that no accepted caller establishes: the verified set refuses it.
        with self.assertRaisesRegex(AssertionError, 'not verified'):
            la.check(ROOT, closed, verified=set(la.CONTRACTS) - {'heap_sift_up_caller'} | set(la.ENTRIES))
        # (2) A discharging harness removed from its group, its stub weakened,
        # its stub attribute removed, or a discharging caller that no longer
        # reaches the contract.
        import owner_closure
        groups = owner_closure.harness_groups()
        groups.pop(la.H + 'push_establishes_its_local_fact')
        with self.assertRaisesRegex(AssertionError, 'not in a group'):
            la.check(ROOT, closed, groups=groups)
        for old, new, message in [('        assert!(data.len() > 0);\n    }', '        assert!(true);\n    }', 'precondition stub changed'),
                                  ('    #[kani::stub(crate::collections::binary_heap::core::sift_up, sift_up_precondition)]\n', '',
                                   'does not stub the row callee'),
                                  ('        let result = heap.try_push(());', '        let result: Result<(), ()> = Ok(());',
                                   'does not run the product function'),
                                  ('        let mut heap = closure_heap(Unmetered, limit);\n        let result = heap.try_push(());',
                                   '        let mut heap = closure_heap(Unmetered, limit);\n        kani::assume(heap.len() > 0);\n        let result = heap.try_push(());',
                                   'not admissible')]:
            with self.subTest(message=message), tempfile.TemporaryDirectory() as tmp:
                root = copy(tmp)
                edit(root, la.PROOF, old, new)
                with self.assertRaisesRegex(AssertionError, message):
                    la.check(root, closed)
        weakened = dict(heap_callers.CALLERS, heap_push_caller=['crate::arithmetic::bounded::wrapping_sub(len,1)'])
        with patch.object(heap_callers, 'CALLERS', weakened), patch('verify_binary_heap.CALLERS', weakened):
            with self.assertRaisesRegex(AssertionError, 'does not reach the contract'):
                la.check(ROOT, closed)
        # (3) The owner or the wrapper not closed.
        for open_owner in ('Vec', 'BinaryHeap'):
            with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                la.check(ROOT, {**closed, open_owner: dict(closed=False)})
        # (4) A row outside the pinned functions, or a block that does not call
        # the product function (the PeekMut::pop set_len block).
        good = dict(file='src/collections/binary_heap/core.rs', function='pop_nonempty', context='', expression='unsafe { x }')
        la.check(ROOT, closed, [(good, 'heap_pop_caller')])
        for site in (dict(good, function='pop_unrelated'), dict(good, file='src/vec.rs'),
                     dict(file='src/collections/binary_heap.rs', function='pop', context="PeekMut < '_ , T , P , L >",
                          expression='unsafe { core :: set_len (& mut this . heap . data , len . get ()) }')):
            with self.assertRaisesRegex(AssertionError, 'outside its pinned functions'):
                la.check(ROOT, closed, [(site, 'heap_pop_caller')])
        # The pinned call table refuses a new product call of a kernel.
        with tempfile.TemporaryDirectory() as tmp:
            root = copy(tmp)
            edit(root, 'src/collections/binary_heap.rs', '    pub fn clear(&mut self) {\n        self.data.clear()',
                 '    pub fn clear(&mut self) {\n        core::rebuild(self.data.as_mut_slice());\n        self.data.clear()')
            with self.assertRaisesRegex(AssertionError, 'heap files changed|call table changed'):
                la.check(root, closed)

    def test_deque_entries_refuse_each_unsound_case(self):
        # Issue #16, deque local premises: the VecDeque entry callers under rule A
        # (the closed invariant and the pairing only, no local fact).
        import deque_callers
        import local_acceptance as la
        from premise_status import INSTANTIATED_LOCAL, STATED_NOT_PROVED, disposition, premise
        closed = {'Buffer': dict(closed=True), 'Vec': dict(closed=True), 'BinaryHeap': dict(closed=True),
                  'ScratchBuf': dict(closed=True), 'Scratch': dict(closed=True), 'VecDeque': dict(closed=True)}
        entries = set(la.DEQUE_ENTRIES)
        self.assertEqual(len(entries), 18)
        self.assertEqual(entries | set(la.DEQUE_GROWTH) | set(la.DEQUE_GUARDS) | set(la.DEQUE_KERNELS) | set(la.DEQUE_LEFT)
                         | {'deque_empty_owner', 'deque_raw_parts_caller'}, set(deque_callers.SITES.values()))
        # The constructor caller has no premise; a requires clause on it is refused.
        self.assertEqual((premise('deque_empty_owner')['basis'], disposition('deque_empty_owner', {'deque_empty_owner'}, closed)),
                         ('no-premise', 'solver-and-source-connected'))
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
            shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
            shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
            path = Path(tmp) / la.DEQUE_MODEL
            text = path.read_text()
            old = '->(out:(usize,usize,usize))\n ensures out.0==0,out.1==0,'
            self.assertEqual(text.count(old), 1)
            path.write_text(text.replace(old, '->(out:(usize,usize,usize))\n requires size==0,\n ensures out.0==0,out.1==0,'))
            with self.assertRaisesRegex(AssertionError, 'no-premise deque caller has a requires clause'):
                la.check(Path(tmp), closed)
        accepted = la.check(ROOT, closed)
        for name in entries:
            row = la.CONTRACTS[name]
            self.assertEqual((la.owners(row), row['local'], la.basis(name)), (('VecDeque',), {}, INSTANTIATED_LOCAL))
            self.assertEqual(la.split(ROOT, name, row), [])
            self.assertIn('T = ()', accepted[name][0])
            self.assertEqual(disposition(name, entries, closed), INSTANTIATED_LOCAL)
            self.assertEqual(disposition(name, set(), closed), 'unproved')
            for closure in (None, {}, {**closed, 'VecDeque': dict(closed=False)}):
                with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                    disposition(name, entries, closure)
        # The callers left stated are not contracts of the rule.
        for name in la.DEQUE_LEFT:
            self.assertNotIn(name, la.CONTRACTS)
            self.assertEqual(premise(name)['status'], 'stated-not-proved')
            self.assertEqual(disposition(name, set(la.DEQUE_LEFT), closed), STATED_NOT_PROVED)
        # (1) The owner not closed. Vec closed alone is not enough.
        with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
            la.check(ROOT, {**closed, 'VecDeque': dict(closed=False)})

        def copy(tmp):
            shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
            shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
            shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
            return Path(tmp)
        inv = 'len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),'
        get = '->(out:Option<usize>)\n requires ' + inv + '\n ensures out.is_some()==(index<len),'
        # (2) The exact split: a local fact in the requires (the guard result
        # stated instead of modeled), a missing or weakened owner conjunct, the
        # raw storage in place of the pairing, a repeated pairing.
        for new, message in [(inv + 'index<len,', 'undischarged or missing local fact'),
                             (inv.replace('ring_head(head,cap,size),', ''), 'does not have the owner invariant'),
                             (inv.replace('len<=cap<=limit', 'len<=cap'), 'does not have the owner invariant'),
                             (inv.replace('byte_valid(cap,size),', ''), 'does not have the owner invariant'),
                             (inv.replace('paired_storage(s,cap,size),', 'raw_valid(s),s.cap==cap,'), 'no paired storage'),
                             (inv + 'paired_storage(s,cap,size),', 'repeats the paired storage')]:
            with self.subTest(new=new), tempfile.TemporaryDirectory() as tmp:
                root = copy(tmp)
                path = root / la.DEQUE_MODEL
                text = path.read_text()
                self.assertEqual(text.count(get), 1)
                path.write_text(text.replace(get, get.replace(inv, new)))
                with self.assertRaisesRegex(AssertionError, message):
                    la.check(root, closed)
        # (3) The pinned definitions: a weaker head conjunct, a lemma with another
        # premise, a rule B definition that differs from the heap model.
        for old, new, message in [('    if size==0 || cap==0 { head==0 } else { head<cap }', '    if size==0 || cap==0 { head==0 } else { head<=cap }',
                                   'deque invariant definition changed'),
                                  (' ensures raw_valid(s),s.cap==cap,ring(head,len,cap,size==0),\n{\n paired_raw(s,cap,size);',
                                   ' ensures raw_valid(s),s.cap==cap,ring(head,len,cap,size==0),\n{\n assume(false);',
                                   'deque invariant definition changed'),
                                  ('        && if cap==0 || size==0 { s.base==s.align } else { from_allocation(s) }\n}\nproof fn paired_raw',
                                   '        && if cap==0 || size==0 { true } else { from_allocation(s) }\n}\nproof fn paired_raw',
                                   'rule B definition differs')]:
            with self.subTest(old=old), tempfile.TemporaryDirectory() as tmp:
                root = copy(tmp)
                path = root / la.DEQUE_MODEL
                text = path.read_text()
                self.assertEqual(text.count(old), 1)
                path.write_text(text.replace(old, new))
                with self.assertRaisesRegex(AssertionError, message):
                    la.check(root, closed)
        # The head conjunct is the one of the pinned Kani closure invariant.
        import owner_closure
        owner = dict(owner_closure.OWNERS['VecDeque'])
        owner['invariant'] = (owner['invariant'][0], owner['invariant'][1].replace('owner.head.get()<owner.cap.get()', 'true'))
        with patch.dict(owner_closure.OWNERS, {'VecDeque': owner}):
            with self.assertRaisesRegex(AssertionError, 'no longer has the head conjunct'):
                la.check(ROOT, closed)
        # (4) Rows: inside the pinned functions only. A Drain row, the unsafe fn
        # slot, a growth function and another file are refused for the get entry.
        good = dict(file='src/deque.rs', function='get', context='VecDeque < T , P , L >', expression='unsafe { & * self . slot (index) }')
        la.check(ROOT, closed, [(good, 'deque_get_entry'), (dict(good, function='get_mut'), 'deque_get_entry')])
        for site in (dict(good, function='slot'), dict(good, function='try_push_back'), dict(good, file='src/vec.rs'),
                     dict(file='src/deque/iter.rs', function='next', context="Drain < '_ , T , P , L >", expression='x'),
                     dict(good, context="Drain < '_ , T , P , L >")):
            with self.subTest(site=site), self.assertRaisesRegex(AssertionError, 'outside its pinned functions'):
                la.check(ROOT, closed, [(site, 'deque_get_entry')])
        # (5) Bindings: a site bound back to the caller it left, a new bound caller
        # that is neither an entry nor listed as left, a product body that changed.
        with patch.dict(deque_callers.SITES, {('deque.rs', 'get', None): 'deque_swap_entry'}):
            with self.assertRaisesRegex(AssertionError, 'deque site not bound to'):
                la.check(ROOT, closed)
        with patch.dict(deque_callers.SITES, {('deque.rs', 'grow', None): 'deque_physical'}):
            with self.assertRaisesRegex(AssertionError, 'deque contract list changed'):
                la.check(ROOT, closed)
        with tempfile.TemporaryDirectory() as tmp:
            root = copy(tmp)
            path = root / 'src/deque.rs'
            text = path.read_text()
            old = '    pub fn get(&self, index: usize) -> Result<&T, Error> {\n        if index >= self.len() {'
            self.assertEqual(text.count(old), 1)
            path.write_text(text.replace(old, old.replace('>=', '>')))
            with self.assertRaisesRegex(AssertionError, 'deque files changed'):
                la.check(root, closed)
        # A maintained entry that lost its guard no longer has its pinned text.
        weakened = dict(deque_callers.CALLERS, deque_get_entry=deque_callers.CALLERS['deque_get_entry'] + ['ifindex>len{returnNone;}'])
        with patch.object(deque_callers, 'CALLERS', weakened), patch('verify_deque.CALLERS', weakened):
            with self.assertRaisesRegex(AssertionError, 'caller lost a product call'):
                la.check(ROOT, closed)

    def test_deque_growth_and_guard_refuse_each_unsound_case(self):
        # Issue #16, unit 4, owner decisions of 2026-12-08: the reservation result
        # as a local fact (question 2) and the draft guard induction (question 3).
        import deque_callers
        import local_acceptance as la
        import owner_closure
        from premise_status import INSTANTIATED_GUARD, INSTANTIATED_LOCAL, INSTANTIATED_TRUST, disposition
        closed = {'Buffer': dict(closed=True), 'Vec': dict(closed=True), 'BinaryHeap': dict(closed=True),
                  'ScratchBuf': dict(closed=True), 'Scratch': dict(closed=True), 'VecDeque': dict(closed=True)}
        la.check(ROOT, closed)
        names = set(la.DEQUE_GROWTH) | set(la.DEQUE_GUARDS) | set(la.DEQUE_KERNELS)
        self.assertEqual({n: la.basis(n) for n in names}, {
            **{n: INSTANTIATED_LOCAL for n in ('deque_push_back_entry', 'deque_push_front_entry', 'deque_push_front_mut_entry', 'deque_insert_entry')},
            **{n: INSTANTIATED_TRUST for n in ('deque_extend_copy_entry', 'deque_resize_entry')},
            **{n: INSTANTIATED_GUARD for n in (*la.DEQUE_GUARDS, *la.DEQUE_KERNELS)}})
        for name in names:
            self.assertEqual(disposition(name, names, closed), la.basis(name))
            with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                disposition(name, names, {**closed, 'VecDeque': dict(closed=False)})
        # Every growth fact has a reservation discharge and lists its instantiation.
        for name, (_, _, local, trust) in la.DEQUE_GROWTH.items():
            self.assertTrue(local and all(d['kind'] == 'reservation' and d['harness'] == la.RESERVATION for d in local.values()))
            self.assertTrue(any(la.RESERVATION in line for line in la.instantiations(la.CONTRACTS[name])))
            self.assertTrue(all(item == 'core-semantics' for item in trust.values()))

        def copy(tmp):
            shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
            shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
            shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
            return Path(tmp)

        def edited(file, old, new, message, count=1):
            with self.subTest(old=old), tempfile.TemporaryDirectory() as tmp:
                root = copy(tmp)
                text = (root / file).read_text()
                self.assertEqual(text.count(old), count, (file, old))
                (root / file).write_text(text.replace(old, new))
                with self.assertRaisesRegex(AssertionError, message):
                    la.check(root, closed)
        # (1) The reservation harness: out of its group, with an assumption, with a
        # weaker assertion, with another idiom; a product idiom that is not pinned.
        groups = owner_closure.harness_groups()
        self.assertIn(la.RESERVATION, groups)
        with self.assertRaisesRegex(AssertionError, 'not in a group'):
            la.check(ROOT, closed, groups={k: v for k, v in groups.items() if k != la.RESERVATION})
        edited(la.DEQUE_PROOF, '    if !(len == owner.capacity() && owner.grow(1, false).is_err()) {\n',
               '    kani::assume(len < owner.capacity());\n    if !(len == owner.capacity() && owner.grow(1, false).is_err()) {\n', 'not admissible')
        edited(la.DEQUE_PROOF, 'assert!(owner.len() == len && owner.len() < owner.capacity());',
               'assert!(owner.len() == len && owner.len() <= owner.capacity());', 'does not assert the fact after the idiom')
        edited(la.DEQUE_PROOF, '    if !(index > owner.len()) && owner.try_reserve(1).is_ok() {',
               '    if !(index > owner.len()) {', 'does not assert the fact after the idiom')
        row = dict(la.CONTRACTS['deque_insert_entry'])
        row['local'] = {f: dict(d, idiom=d['idiom'].replace('try_reserve(1)', 'try_reserve(0)')) for f, d in row['local'].items()}
        with patch.dict(la.CONTRACTS, {'deque_insert_entry': row}):
            with self.assertRaisesRegex(AssertionError, 'reservation idiom is not in the pinned product body'):
                la.check(ROOT, closed)
        # A growth fact without a discharge, and an extra conjunct.
        edited(la.DEQUE_MODEL, 'paired_storage(s,cap,size),index<=len,len<cap,', 'paired_storage(s,cap,size),index<=len,len<cap,index>0,',
               'undischarged or missing local fact')
        # Rule C: a source conjunct under an item the rule does not admit.
        row = dict(la.CONTRACTS['deque_extend_copy_entry'])
        row['trust'] = dict(row['trust'], **{'apart(source,s)': 'allocator-storage'})
        with patch.dict(la.CONTRACTS, {'deque_extend_copy_entry': row}):
            with self.assertRaisesRegex(AssertionError, 'does not admit'):
                la.check(ROOT, closed)
        # (2) The guard: a weaker predicate, a constructor that does not ensure
        # it, a caller that does not preserve it, a requires without it.
        edited(la.DEQUE_MODEL, 'span@.back<=end && end as int+tail as int<=cap as int', 'span@.back<=end', 'guard invariant definition changed')
        edited(la.DEQUE_MODEL, '  && drain_guard(out.unwrap().0,out.unwrap().1,out.unwrap().2,cap,out.unwrap().3),', ',',
               'guard constructor does not ensure the invariant')
        edited(la.DEQUE_MODEL, 'drain_guard(start,end,tail,cap,*old(span)),\n ensures drain_guard(start,end,tail,cap,*final(span)),\n{\n'
               ' let length=crate::arithmetic::bounded::wrapping_add(end,tail);\n proof { closed_ring(s,head,length,cap,limit,size); }\n match span.next() {',
               'drain_guard(start,end,tail,cap,*old(span)),\n ensures true,\n{\n'
               ' let length=crate::arithmetic::bounded::wrapping_add(end,tail);\n proof { closed_ring(s,head,length,cap,limit,size); }\n match span.next() {',
               'guard caller does not preserve the invariant')
        tail = (',\n ensures drain_guard(start,end,tail,cap,*final(span)),\n{\n let length=crate::arithmetic::bounded::wrapping_add(end,tail);\n'
                ' proof { closed_ring(s,head,length,cap,limit,size); }\n match span.next_back() {')
        edited(la.DEQUE_MODEL, 'drain_guard(start,end,tail,cap,*old(span))' + tail, 'old(span).wf()' + tail, 'undischarged or missing local fact')
        # The writer set of the guard words in the product file (the hash pin is
        # lifted here to reach the scan): an assignment of a guard word, a second
        # literal, another span transition, an owner store outside Finish.
        import verify_deque
        for old, new, message in [
                ('            self.span.clear();', '            self.span.clear();\n            self.end = self.start;', 'guard writer set changed'),
                ('        Ok(Drain {\n            owner: self,', '        let _ = |owner| Drain { owner, span, start, end, tail };\n        Ok(Drain {\n            owner: self,',
                 'guard writer set changed'),
                ('        self.span.next().map(|i| {', '        self.span.next();\n        self.span.next().map(|i| {', 'guard (writer set|span uses) changed'),
                ('        self.span.next_back().map(|i| {', '        self.owner.len = Checked::new(self.end);\n        self.span.next_back().map(|i| {',
                 'guard writer set changed')]:
            with self.subTest(old=old), tempfile.TemporaryDirectory() as tmp:
                root = copy(tmp)
                text = (root / la.DEQUE_ITER).read_text()
                self.assertEqual(text.count(old), 1, old)
                (root / la.DEQUE_ITER).write_text(text.replace(old, new))
                with patch.object(la, 'check_deque', lambda root: None):
                    with self.assertRaisesRegex(AssertionError, message):
                        la.check(root, closed)
                with self.assertRaisesRegex(AssertionError, 'deque files changed'):
                    la.check(root, closed)
        # The Kani proof of the product guard (owner decision of 2026-12-08): a
        # harness out of its group, with an assumption or a weaker assertion, a
        # weaker pair invariant, a missing product defect control.
        import verify_source
        self.assertEqual(set(la.GUARD_NEEDS), set(la.DEQUE_GUARDS))
        for short in la.GUARD_HARNESSES:
            with self.assertRaisesRegex(AssertionError, 'guard harness not in a group'):
                la.check(ROOT, closed, groups={k: v for k, v in groups.items() if k != la.GUARD_H + short})
        edited(la.GUARD_PROOF, '    let mut drain = closure_guard(&mut owner);\n', '    let mut drain = closure_guard(&mut owner);\n    kani::assume(drain.tail == 0);\n',
               'guard harness not admissible')
        edited(la.GUARD_PROOF, '    assert!(closure_guard_invariant(&drain));\n    assert!(drain.end == end && drain.tail == tail);',
               '    assert!(drain.end == end && drain.tail == tail);', 'guard harness assertion changed')
        edited(la.GUARD_PROOF, '    assert!(owner.len() == start + tail);', '    assert!(owner.len() >= start);', 'guard harness assertion changed')
        edited(la.GUARD_PROOF, '        && drain.span.back() <= drain.end\n', '', 'Kani guard invariant changed')
        without = [row for row in verify_source.CONTROLS if row[0] != 'guard-deque-finish-length']
        with patch.object(verify_source, 'CONTROLS', without):
            with self.assertRaisesRegex(AssertionError, 'without its product defect control'):
                la.check(ROOT, closed)
        # Debug for Drain and the helper `slot` are not accepted: no Kani run of fmt.
        self.assertTrue({'deque_drain_fmt_guard', 'deque_slot_caller'} <= set(la.DEQUE_LEFT))
        for name in ('deque_drain_fmt_guard', 'deque_slot_caller'):
            self.assertEqual(disposition(name, {name}, closed), 'premise-stated-not-proved')
        # (3) The helpers: a new product call of `slot` or `copy_ring`, a caller
        # that is not accepted, a caller that no longer reaches the helper, a
        # call from a function outside the caller's rows.
        with tempfile.TemporaryDirectory() as tmp:
            root = copy(tmp)
            text = (root / la.DEQUE).read_text()
            old = '    pub fn is_empty(&self) -> bool {\n        self.len() == 0\n    }'
            self.assertEqual(text.count(old), 1)
            (root / la.DEQUE).write_text(text.replace(old, old + '\n    fn shift(&mut self) {\n        unsafe { self.copy_ring(0, 0, 0, false) }\n    }'))
            with patch.object(la, 'check_deque', lambda root: None):
                with self.assertRaisesRegex(AssertionError, 'deque call table changed'):
                    la.check(root, closed)
        kernel = dict(la.DEQUE_KERNELS['deque_copy_ring_caller'])
        kernel['calls'] = {**kernel['calls'], (la.DEQUE_ITER, 'Finish', 'drop'): (2, 'deque_drain_drop_caller')}
        with patch.dict(la.DEQUE_KERNELS, {'deque_copy_ring_caller': kernel}):
            with self.assertRaises((AssertionError, KeyError)):
                la.check(ROOT, closed)
        kernel['calls'] = {**kernel['calls'], (la.DEQUE_ITER, 'Finish', 'drop'): (2, 'deque_get_entry')}
        with patch.dict(la.DEQUE_KERNELS, {'deque_copy_ring_caller': kernel}):
            with self.assertRaisesRegex(AssertionError, 'outside the rows of its maintained caller'):
                la.check(ROOT, closed)
        weakened = dict(deque_callers.CALLERS, deque_drain_finish_guard=['span.next()'])
        with patch.object(deque_callers, 'CALLERS', weakened), patch('verify_deque.CALLERS', weakened):
            with self.assertRaisesRegex(AssertionError, 'does not reach the contract'):
                la.check(ROOT, closed)
        # Rows: a guard caller is refused for a row of another Drain method.
        site = dict(file='src/deque/iter.rs', function='next', context="Drain < '_ , T , P , L >", expression='x')
        la.check(ROOT, closed, [(site, 'deque_drain_next_guard')])
        for other in (dict(site, function='next_back'), dict(site, context='VecDeque < T , P , L >')):
            with self.assertRaisesRegex(AssertionError, 'outside its pinned functions'):
                la.check(ROOT, closed, [(other, 'deque_drain_next_guard')])

    def test_deque_std_adoption_row_refuses_each_unsound_case(self):
        # Issue #16 unit 4, question 4 (owner decision of 2026-12-08): the row of
        # VecDeque::try_from_std_in is trust-boundary under the std-adoption item.
        import local_acceptance as la
        from premise_status import TRUSTED, TRUST_BOUNDARY, TRUST_TEXT, check_trusted, disposition
        name = 'deque_raw_parts_caller'
        self.assertEqual((TRUST_BOUNDARY[name], disposition(name, {name}, None)), ('std-adoption', TRUSTED))
        site = dict(file='src/deque.rs', function='try_from_std_in', context='VecDeque < T , P , L >', expression='x')
        check_trusted(ROOT, [(site, name)])
        for other in (dict(site, function='into_vec'), dict(site, file='src/vec/ownership.rs'), dict(site, context='Vec < T , P , L >')):
            with self.assertRaisesRegex(AssertionError, 'trust-boundary row outside'):
                check_trusted(ROOT, [(other, name)])
        # Another item, a missing std conversion pin, a requires with more than the item.
        with patch.dict(TRUST_BOUNDARY, {name: 'core-semantics'}):
            with self.assertRaisesRegex(AssertionError, 'another item'):
                check_trusted(ROOT)
        row = dict(TRUST_TEXT[name], adopts=('alloc::vec::Vec::from(other)',))
        with self.assertRaisesRegex(AssertionError, 'without its pinned std conversion'):
            check_trusted(ROOT, table={**TRUST_TEXT, name: row})
        for old, new, message in [(' requires std_adopted_storage(s),', ' requires std_adopted_storage(s),s.cap>0,', 'not exactly its item'),
                                  (' requires std_adopted_storage(s),', ' requires raw_valid(s),', 'not exactly its item'),
                                  ('spec fn std_adopted_storage(s:RawStorage)->bool {\n    raw_valid(s)', 'spec fn std_adopted_storage(s:RawStorage)->bool {\n    true',
                                   'trust-boundary spec changed')]:
            with self.subTest(new=new), tempfile.TemporaryDirectory() as tmp:
                shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
                shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
                shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
                path = Path(tmp) / la.DEQUE_MODEL
                text = path.read_text()
                self.assertEqual(text.count(old), 1)
                path.write_text(text.replace(old, new))
                with self.assertRaisesRegex(AssertionError, message):
                    check_trusted(Path(tmp))
        # A changed product body (the std conversion replaced) is refused by its pin.
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
            shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
            shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
            path = Path(tmp) / 'src/deque.rs'
            text = path.read_text()
            old = '                vec.len(),\n                cap,\n                policy,'
            self.assertEqual(text.count(old), 1)
            path.write_text(text.replace(old, '                cap,\n                cap,\n                policy,'))
            with self.assertRaisesRegex(AssertionError, 'body changed'):
                check_trusted(Path(tmp))

    def test_group_b_rows_refuse_each_unsound_case(self):
        # Issue #16, group B (applied by precedent on 2026-12-10): the Scratch rows,
        # the PeekMut and heap Drain guards and the set_len wrapper.
        import heap_callers
        import local_acceptance as la
        import owner_closure
        import verify_source
        from premise_status import (INSTANTIATED_GUARD, INSTANTIATED_TRUST, TRUSTED, TRUST_BOUNDARY, TRUST_TEXT,
                                    check_trusted, disposition, premise)
        closed = {o: dict(closed=True) for o in ('Buffer', 'Vec', 'BinaryHeap', 'ScratchBuf', 'Scratch', 'VecDeque', 'IntoIter')}
        accepted = la.check(ROOT, closed)
        guards = set(la.HEAP_GUARD_CALLERS) | {'heap_set_len_caller'}
        self.assertTrue(guards <= set(accepted))
        for name in guards:
            self.assertEqual(la.basis(name), INSTANTIATED_GUARD)
            self.assertEqual(disposition(name, guards, closed), INSTANTIATED_GUARD)
            for open_owner in ('Vec', 'BinaryHeap'):
                with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                    disposition(name, guards, {**closed, open_owner: dict(closed=False)})
        self.assertEqual(la.basis('scratch_pop_caller'), INSTANTIATED_TRUST)
        for name in ('scratch_empty_owner', 'scratch_rollback_original', 'heap_drain_set_len_zero'):
            self.assertEqual(premise(name)['basis'], 'no-premise')
        self.assertEqual((TRUST_BOUNDARY['scratch_bytes_storage_caller'], disposition('scratch_bytes_storage_caller',
                          {'scratch_bytes_storage_caller'}, None)), ('core-semantics', TRUSTED))

        def copy(tmp):
            shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
            shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
            shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
            return Path(tmp)

        def edited(file, old, new, message, check=la.check):
            with self.subTest(old=old), tempfile.TemporaryDirectory() as tmp:
                root = copy(tmp)
                text = (root / file).read_text()
                self.assertEqual(text.count(old), 1, (file, old))
                (root / file).write_text(text.replace(old, new))
                with self.assertRaisesRegex(AssertionError, message):
                    check(root, closed) if check is la.check else check(root)
        # (1) Guard predicates, constructors and preservation.
        edited(la.MODEL, ' 0<len && (original==0 || (len==1 && 1<original && original<=cap))', ' 0<len',
               'guard invariant definition changed')
        edited(la.MODEL, ' ensures heap_drain_guard(0,cap,out),', ' ensures true,', 'guard constructor does not ensure the invariant')
        edited(la.MODEL, ' ensures peek_guard(out.0,out.1,cap),out.0<=cap,', ' ensures out.0<=cap,', 'guard caller does not preserve the invariant')
        edited(la.MODEL, 'heap_drain_guard(len,cap,*old(span)),\n ensures heap_drain_guard(len,cap,*final(span)),\n{\n proof { paired_raw(s,cap,size); }\n match span.next_back() {',
               'span.wf(),\n ensures heap_drain_guard(len,cap,*final(span)),\n{\n proof { paired_raw(s,cap,size); }\n match span.next_back() {',
               'undischarged or missing local fact')
        edited(la.MODEL, 'fn heap_drain_set_len_zero(cap:usize)->(out:usize)\n ensures out==0,',
               'fn heap_drain_set_len_zero(cap:usize)->(out:usize)\n requires cap>0,\n ensures out==0,', 'no-premise heap caller has a requires clause')
        # (2) The Kani proofs: out of the group, an assumption, a weaker invariant or
        # assertion, a missing product defect control.
        groups = owner_closure.harness_groups()
        for guard in la.HEAP_GUARDS.values():
            for harness in guard['harnesses']:
                with self.subTest(harness=harness), self.assertRaisesRegex(AssertionError, 'guard harness not in a group'):
                    la.check(ROOT, closed, groups={k: v for k, v in groups.items() if k != harness})
        edited('src/collections/binary_heap/peek_guard_proofs.rs', '    let mut guard = closure_peek(&mut heap);\n',
               '    let mut guard = closure_peek(&mut heap);\n    kani::assume(guard.original_len.is_none());\n', 'guard harness not admissible')
        edited('src/collections/binary_heap/drain_guard_proofs.rs', '        && drain.span.back() <= drain.heap.capacity()\n', '\n',
               'Kani guard invariant changed')
        edited('src/collections/binary_heap/drain_guard_proofs.rs', '    assert!(heap.len() == 0 && heap.capacity() == cap);',
               '    assert!(heap.capacity() == cap);', 'guard harness assertion changed')
        without = [row for row in verify_source.CONTROLS if row[0] != 'guard-heap-peek-construct']
        with patch.object(verify_source, 'CONTROLS', without):
            with self.assertRaisesRegex(AssertionError, 'without its product defect control'):
                la.check(ROOT, closed)
        # (3) The writer sets and the set_len call table (hash pins lifted to reach the scan).
        for file, old, new, message in [
                ('src/collections/binary_heap.rs', '    pub fn peek_mut(&mut self) -> Option<PeekMut<\'_, T, P, L>> {',
                 '    fn reset_peek(guard: &mut PeekMut<\'_, T, P, L>) {\n        guard.original_len = None;\n    }\n'
                 '    pub fn peek_mut(&mut self) -> Option<PeekMut<\'_, T, P, L>> {', 'guard (writer set|word uses) changed'),
                ('src/collections/binary_heap/iter.rs', '        self.span.clear();\n', '        self.span.clear();\n        self.span.clear();\n',
                 'guard (writer set|word uses) changed'),
                ('src/collections/binary_heap/iter.rs', '        unsafe { super::core::set_len(&mut heap.data, 0) };\n',
                 '        unsafe { super::core::set_len(&mut heap.data, 0) };\n        unsafe { super::core::set_len(&mut heap.data, 0) };\n',
                 'heap set_len call table changed')]:
            with self.subTest(old=old), tempfile.TemporaryDirectory() as tmp:
                root = copy(tmp)
                text = (root / file).read_text()
                self.assertEqual(text.count(old), 1, old)
                (root / file).write_text(text.replace(old, new))
                with patch.object(la, 'check_scratch', lambda root: None), \
                        patch('verify_binary_heap.REVIEWED', {f: __import__('hashlib').sha256((root / f).read_bytes()).hexdigest()
                                                             for f in __import__('verify_binary_heap').FILES}), \
                        patch('verify_binary_heap.correspondence', lambda root: None), \
                        patch.object(la, 'call_table', lambda root: la.CALLS):
                    with self.assertRaisesRegex(AssertionError, message):
                        la.check(root, closed)
                with self.assertRaisesRegex(AssertionError, 'heap files changed'):
                    la.check(root, closed)
        # (4) Rows: a guard caller refused for a row of another method or type.
        site = dict(file='src/collections/binary_heap.rs', function='deref', context="PeekMut < '_ , T , P , L >", expression='x')
        la.check(ROOT, closed, [(site, 'heap_peek_deref_guard')])
        for other in (dict(site, function='deref_mut'), dict(site, context='BinaryHeap < T , P , L >'),
                      dict(site, file='src/collections/binary_heap/iter.rs')):
            with self.assertRaisesRegex(AssertionError, 'outside its pinned functions'):
                la.check(ROOT, closed, [(other, 'heap_peek_deref_guard')])
        # (5) A set_len caller that no longer reaches the wrapper.
        weakened = dict(heap_callers.CALLERS, heap_peek_restore_guard=['iforiginal!=0{'])
        with patch.object(heap_callers, 'CALLERS', weakened), patch('verify_binary_heap.CALLERS', weakened):
            with self.assertRaisesRegex(AssertionError, 'does not reach the contract'):
                la.check(ROOT, closed)
        # (6) Scratch: the no-premise callers and the from_bytes trust row.
        edited(la.SCRATCH_MODEL, ' requires safe_byte_slice(s),', ' requires safe_byte_slice(s),s.cap>0,', 'not exactly its item', check_trusted)
        edited('src/scratch.rs', '            slice::from_raw_parts_mut(bytes.as_mut_ptr().cast::<MaybeUninit<u8>>(), bytes.len())',
               '            slice::from_raw_parts_mut(bytes.as_mut_ptr().cast::<MaybeUninit<u8>>(), 1)', 'pinned product function changed', check_trusted)
        site = dict(file='src/scratch.rs', function='from_bytes', context="Scratch < 'a , u8 >", expression='x')
        for other in (dict(site, function='new'), dict(site, file='src/scratch/owned.rs')):
            with self.assertRaisesRegex(AssertionError, 'trust-boundary row outside'):
                check_trusted(ROOT, [(other, 'scratch_bytes_storage_caller')])
        import verify_scratch_slice
        with tempfile.TemporaryDirectory() as tmp:
            root = copy(tmp)
            path = root / la.SCRATCH_MODEL
            old = ' if len==0 {\n  return None;\n }\n let index=crate::slice::geometry::retired_last(len);'
            self.assertEqual(path.read_text().count(old), 1)
            path.write_text(path.read_text().replace(old, ' let index=crate::slice::geometry::retired_last(len);'))
            with patch.object(verify_scratch_slice, 'MODEL', path):
                with self.assertRaisesRegex(AssertionError, 'lost a product call'):
                    verify_scratch_slice.correspondence(root)

    def test_compaction_discharge_across_two_owners_refuses_each_unsound_case(self):
        # Issue #16, group B (owner decision of 2026-12-10): keep_live and remove_live take
        # the verified-caller discharge across two owners; the four controls of the decision.
        import deque_callers
        import local_acceptance as la
        closed = {o: dict(closed=True) for o in ('Buffer', 'Vec', 'BinaryHeap', 'ScratchBuf', 'Scratch', 'VecDeque', 'IntoIter')}
        verified = set(la.CONTRACTS) | set(la.ENTRIES) | {'direct:vec-compaction'}
        accepted = la.check(ROOT, closed, verified=verified)
        self.assertTrue({'c_keep_live', 'c_remove_live'} <= set(accepted))

        def copy(tmp):
            shutil.copytree(ROOT / 'tools', Path(tmp) / 'tools')
            shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
            return Path(tmp)

        def refused(file, old, new, message, scan_only=False):
            with self.subTest(old=old), tempfile.TemporaryDirectory() as tmp:
                root = copy(tmp)
                text = (root / file).read_text()
                self.assertEqual(text.count(old), 1, (file, old))
                (root / file).write_text(text.replace(old, new))
                with self.assertRaisesRegex(AssertionError, message):
                    la.check_compaction(root, 'c_keep_live', verified)
        # (1) A new call in another product function, also in a test-free, kani-free item.
        refused('src/vec/compaction_driver.rs', 'fn compact_one<',
                'fn extra(state: &mut Compaction) {\n    state.keep_live();\n}\nfn compact_one<', 'compaction call sites changed')
        # A call inside a cfg(kani) item or a test is not a product call.
        with tempfile.TemporaryDirectory() as tmp:
            root = copy(tmp)
            path = root / 'src/vec/compaction_driver.rs'
            path.write_text(path.read_text() + '\n#[cfg(kani)]\nfn probe(state: &mut Compaction) {\n    state.keep_live();\n}\n'
                            '#[cfg(test)]\nmod t {\n    fn probe(state: &mut super::Compaction) {\n        state.remove_live();\n    }\n}\n')
            self.assertEqual(la.compaction_scan(root), la.COMPACTION_SITES)
        # (2) A changed pinned call site: the direct caller, or the deque body.
        refused('src/vec/compaction_driver.rs', '        state.keep_live();\n    } else {\n        state.remove_live();',
                '        state.remove_live();\n    } else {\n        state.keep_live();', 'pinned compaction call site changed')
        key = la.COMPACTION_DEQUE[1]
        with patch.dict(deque_callers.BODIES, {key: deque_callers.BODIES[key].replace('guard.state.keep_live();', 'guard.state.keep();')}):
            with self.assertRaisesRegex(AssertionError, 'pinned compaction call site changed'):
                la.check_compaction(ROOT, 'c_keep_live', verified)
        # (3) A caller whose basis is removed: the direct target, the maintained caller, the owner.
        with self.assertRaisesRegex(AssertionError, 'not verified'):
            la.check(ROOT, closed, verified=verified - {'direct:vec-compaction'})
        with self.assertRaisesRegex(AssertionError, 'not verified'):
            la.check(ROOT, closed, verified=verified - {'deque_retain_caller'})
        with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
            la.check(ROOT, {**closed, 'VecDeque': dict(closed=False)})
        weakened = dict(deque_callers.CALLERS, deque_retain_caller=[c for c in deque_callers.CALLERS['deque_retain_caller']
                                                                    if c != 'state.keep_live()'])
        with patch.object(deque_callers, 'CALLERS', weakened), patch('verify_deque.CALLERS', weakened):
            with self.assertRaisesRegex(AssertionError, 'lost'):
                la.check(ROOT, closed)
        # (4) The discharge applied to another function of src/compaction.rs.
        with self.assertRaisesRegex(AssertionError, 'outside its two functions'):
            la.check_compaction(ROOT, 'c_keep_next', verified)
        row = dict(la.CONTRACTS['c_keep_live'])
        with patch.dict(la.CONTRACTS, {'c_keep_next': row}):
            with self.assertRaisesRegex(AssertionError, 'outside its two functions'):
                la.check(ROOT, closed)
        site = dict(file='src/compaction.rs', function='keep_live', context='Compaction', expression='x')
        la.check(ROOT, closed, [(site, 'c_keep_live')])
        for other in (dict(site, function='keep_next'), dict(site, function='remove_live')):
            with self.assertRaisesRegex(AssertionError, 'outside its pinned functions'):
                la.check(ROOT, closed, [(other, 'c_keep_live')])

    def test_trust_rule_refuses_each_unsound_case(self):
        # Rule C (approved 2026-11-29): the ScratchBuf copy caller lists the
        # five source conjuncts under core-semantics; the clone caller has none.
        import local_acceptance as la
        import premise_status
        from premise_status import INSTANTIATED_LOCAL, INSTANTIATED_TRUST, STATED_NOT_PROVED, disposition
        closed = {'Buffer': dict(closed=True), 'Vec': dict(closed=True), 'BinaryHeap': dict(closed=True),
                  'ScratchBuf': dict(closed=True), 'Scratch': dict(closed=True), 'VecDeque': dict(closed=True),
                  'IntoIter': dict(closed=True), 'Capacity': dict(closed=True)}
        self.assertEqual(la.basis('scratch_buf_copy_caller'), INSTANTIATED_TRUST)
        self.assertEqual(la.basis('scratch_buf_cloned_caller'), INSTANTIATED_LOCAL)
        self.assertEqual({n for n in la.CONTRACTS if la.basis(n) == INSTANTIATED_TRUST},
                         {'scratch_buf_copy_caller', 'scratch_prefix_caller', 'scratch_push_caller', 'scratch_truncate_caller',
                          'scratch_resize_init_caller', 'scratch_copy_caller', 'deque_extend_copy_entry', 'deque_resize_entry',
                          'scratch_pop_caller'})
        closed['Scratch'] = dict(closed=True)
        names = {n for n in la.CONTRACTS if n.startswith('scratch_')} | {'scratch_pop_caller'}
        self.assertEqual(disposition('scratch_buf_copy_caller', names, closed), INSTANTIATED_TRUST)
        self.assertEqual(disposition('scratch_buf_cloned_caller', names, closed), INSTANTIATED_LOCAL)
        # The borrowed Scratch (closed with its rule D site): rule C for the five
        # with slice premises, rule A for the clone caller; pop stays stated.
        for name in ('scratch_prefix_caller', 'scratch_push_caller', 'scratch_truncate_caller',
                     'scratch_resize_init_caller', 'scratch_copy_caller'):
            self.assertEqual(disposition(name, names, closed), INSTANTIATED_TRUST)
            self.assertEqual(la.CONTRACTS[name]['owner'], 'Scratch')
            with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                disposition(name, names, {**closed, 'Scratch': dict(closed=False)})
        self.assertEqual(disposition('scratch_cloned_caller', names, closed), INSTANTIATED_LOCAL)
        # Issue #16, group B: pop models its is_empty guard (rule C, no local fact).
        self.assertEqual(disposition('scratch_pop_caller', names, closed), INSTANTIATED_TRUST)
        with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
            la.check(ROOT, {**closed, 'Scratch': dict(closed=False)})
        # A Scratch row outside its owner's pinned functions (another function, the u8 constructor).
        site = dict(file='src/scratch.rs', function='try_push', context="Scratch < 'a , T >", expression='x')
        la.check(ROOT, closed, [(site, 'scratch_push_caller')])
        for other in (dict(site, function='pop'), dict(site, function='from_bytes', context="Scratch < 'a , u8 >")):
            with self.assertRaisesRegex(AssertionError, 'outside its pinned functions'):
                la.check(ROOT, closed, [(other, 'scratch_push_caller')])
        # A trust conjunct of the storage removed from the listed set is an
        # extra conjunct; the owner invariant missing is refused.
        row = dict(la.CONTRACTS['scratch_push_caller'], trust={'raw_valid(s)': 'core-semantics'})
        with patch.dict(la.CONTRACTS, {'scratch_push_caller': row}):
            with self.assertRaisesRegex(AssertionError, 'undischarged or missing local fact'):
                la.check(ROOT, closed)
        row = dict(la.CONTRACTS['scratch_push_caller'], owner_words=dict(la.WORDS, len='index', cap='cap'))
        with patch.dict(la.CONTRACTS, {'scratch_push_caller': row}):
            with self.assertRaisesRegex(AssertionError, 'does not have the owner invariant'):
                la.check(ROOT, closed)
        self.assertEqual(set(la.check(ROOT, closed)), set(la.CONTRACTS))

        def copy(tmp):
            shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
            shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
            shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
            return Path(tmp)
        head = ' requires len<=cap<=limit,byte_valid(cap,size),paired_storage(s,cap,size),\n  raw_valid(source),source.cap==count,'
        # (1) An extra conjunct that is not listed; (2) a listed trust conjunct
        # whose text changed; and a repeated paired storage.
        for new, message in [(head.replace('raw_valid(source),', 'raw_valid(source),count>0,'), 'undischarged or missing local fact'),
                             (head.replace('source.cap==count,', 'source.cap>=count,'), 'missing or repeated trust conjunct'),
                             (head.replace('raw_valid(source),', 'raw_valid(source),raw_valid(source),'), 'missing or repeated trust conjunct'),
                             (head.replace('raw_valid(source),', 'paired_storage(s,cap,size),raw_valid(source),'), 'repeats the paired storage')]:
            with self.subTest(message=message), tempfile.TemporaryDirectory() as tmp:
                root = copy(tmp)
                path = root / la.SCRATCH_MODEL
                text = path.read_text()
                self.assertEqual(text.count(head), 1)
                path.write_text(text.replace(head, new))
                with self.assertRaisesRegex(AssertionError, message):
                    la.check(root, closed)
        # (2) A trust conjunct listed under an item rule C does not admit, or
        # under a name outside the fixed list.
        for item in ('allocator-storage', 'public-unsafe-caller', 'not-an-item'):
            row = dict(la.CONTRACTS['scratch_buf_copy_caller'])
            row['trust'] = dict(row['trust'], **{'raw_valid(source)': item})
            with self.subTest(item=item), patch.dict(la.CONTRACTS, {'scratch_buf_copy_caller': row}):
                with self.assertRaisesRegex(AssertionError, 'does not admit'):
                    la.check(ROOT, closed)
        # (3) The owner or the wrapper not closed.
        for open_owner in ('Vec', 'ScratchBuf'):
            with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                la.check(ROOT, {**closed, open_owner: dict(closed=False)})
            for name in ('scratch_buf_copy_caller', 'scratch_buf_cloned_caller'):
                with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                    disposition(name, names, {**closed, open_owner: dict(closed=False)})
        # (4) A row outside the wrapper's pinned functions: the borrowed Scratch's
        # copy, another ScratchBuf function, another file.
        good = dict(file='src/scratch/owned.rs', function='copy_admitted', context='ScratchBuf < T , P , L >',
                    expression='unsafe { x }')
        la.check(ROOT, closed, [(good, 'scratch_buf_copy_caller')])
        for site in (dict(good, file='src/scratch.rs', context="Scratch < 'a , T >"),
                     dict(good, function='try_clone_from'), dict(good, file='src/vec.rs')):
            with self.assertRaisesRegex(AssertionError, 'outside its pinned functions'):
                la.check(ROOT, closed, [(site, 'scratch_buf_copy_caller')])
        # The rule B definitions of the scratch model are the heap model's text.
        with tempfile.TemporaryDirectory() as tmp:
            root = copy(tmp)
            path = root / la.SCRATCH_MODEL
            text = path.read_text()
            old = '        && if cap==0 || size==0 { s.base==s.align } else { from_allocation(s) }'
            self.assertEqual(text.count(old), 1)
            path.write_text(text.replace(old, '        && (cap==0 || size==0 || from_allocation(s))'))
            with self.assertRaisesRegex(AssertionError, 'differs from the heap model'):
                la.check(root, closed)
        # A split site no longer bound to its contract.
        import scratch_callers
        sites = dict(scratch_callers.SITES)
        sites[('owned.rs', 'copy_admitted')] = 'scratch_copy_caller'
        with patch.object(scratch_callers, 'SITES', sites):
            with self.assertRaisesRegex(AssertionError, 'scratch site not bound'):
                la.check(ROOT, closed)
        self.assertIn('core-semantics', premise_status.PREMISES['scratch_buf_copy_caller']['trust'])


    def test_guarded_store_rule_refuses_each_defect(self):
        # Rule D (approved 2026-11-29): one pinned site; every control is refused.
        import guarded_store as g
        self.assertEqual(list(g.SITES), [('Scratch', 'write', 'src/scratch.rs', 'Scratch', 'try_resize_with_init',
                                          'guard.owner.len=Checked::new(next)', 1)])
        g.check(ROOT, g.KEY)
        with self.assertRaisesRegex(AssertionError, 'not in the pinned table'):
            g.check(ROOT, ('Scratch', 'write', 'src/scratch.rs', 'Scratch', 'try_resize', 'self.len=Checked::new(new_len)', 1))
        results = g.controls(ROOT)
        self.assertEqual([r['name'] for r in results],
                         ['admission-removed', 'admission-after-loop', 'admission-ignored', 'bound-rebound',
                          'value-plus-two', 'bound-field-write', 'bound-field-shortened', 'second-store',
                          'changed-body', 'kernel-spec', 'step-changed'])
        self.assertTrue(all(r['detected'] for r in results), results)


class OwnerWordTests(unittest.TestCase):
    @staticmethod
    def borrow(file, function, expression, kind='field_borrow'):
        members = expression.replace('&mut', '').split('.')[1:]
        return dict(file=file, function=function, context='', kind=kind, expression=expression,
                    detail=dict(member=members[-1], members=members, raw=False))

    def product(self):
        from caller_bindings import LENDS
        return [self.borrow(file, function, expression)
                for (file, function), (_, expressions) in LENDS.items() for expression in expressions]

    def test_every_owner_word_borrow_is_bound_and_stays_stated(self):
        from caller_bindings import lend_bindings
        from premise_status import premise
        bindings, other = lend_bindings(self.product(), lambda name: name)
        self.assertEqual(len(bindings), 10)
        self.assertEqual({b['role'] for b in bindings}, {'state-lend'})
        self.assertEqual({b['contract'] for b in bindings}, {'buffer_span', 'splice_fill_loop', 'exchanged_owners'})
        for binding in bindings:
            # The six swap operands of try_reuse_larger_buffer are instantiated-kani since the owner
            # decision of 2026-12-08 (a contract over two Vec owners); the other lends stay stated.
            expected = 'instantiated-kani' if binding['contract'] == 'exchanged_owners' else 'stated-not-proved'
            self.assertEqual(premise(binding['contract'])['status'], expected)
        self.assertEqual(other, {})

    def test_an_unbound_owner_word_channel_is_refused(self):
        from caller_bindings import lend_bindings
        proof = lambda name: name
        rows = self.product()
        for extra, message in [
                # A new lend in a function without a binding, and a second one in a bound function.
                (self.borrow('src/vec.rs', 'clear', '&mutself.len'), 'unbound owner-word borrow'),
                (self.borrow('src/boxed/buffer.rs', 'collect', '&mutself.cap'), 'unbound owner-word borrow'),
                # A borrow of a part of an owner word is a borrow of the word.
                (self.borrow('src/vec.rs', 'clear', '&mutself.len.0'), 'unbound owner-word borrow'),
                # No area filter may drop the row.
                (self.borrow('src/deque.rs', 'clear', '&mutself.len'), 'owner-word borrow in a separately bound area'),
                (self.borrow('src/string.rs', 'clear', '&mutself.bytes.len'), 'owner-word borrow in a separately bound area'),
                (self.borrow('src/vec.rs', 'clear', '&mutself.len', kind='field_pattern'), 'unbound owner-word pattern binding'),
        ]:
            with self.assertRaisesRegex(AssertionError, message):
                lend_bindings(rows + [extra], proof)
        with self.assertRaisesRegex(AssertionError, 'missing expected owner-word borrow'):
            lend_bindings(rows[1:], proof)
        with self.assertRaisesRegex(AssertionError, 'unbound owner-word borrow'):
            lend_bindings(list(reversed(rows)), proof)

    def test_lend_harnesses_repeat_the_pinned_product_statements(self):
        from caller_bindings import LEND_HARNESSES, LENDS, lend_harness_texts
        rows = lend_harness_texts(ROOT)
        self.assertEqual([(r['file'], r['function']) for r in rows],
                         [('src/boxed/buffer.rs', 'collect'), ('src/boxed/buffer.rs', 'collect_rest')])
        self.assertTrue(set(LEND_HARNESSES) <= set(LENDS))
        files = ('src/boxed/buffer.rs', 'src/boxed/buffer_proofs.rs')
        for file, old, new, message in [
                # The product lend changes its end, its pointer or its order.
                (files[0], 'fill(self.ptr, &mut self.len, reserved_end, &mut iter)',
                 'fill(self.ptr, &mut self.len, reserved_end.wrapping_add(0), &mut iter)', 'exactly once'),
                (files[0], 'fill(self.ptr, &mut self.len, self.cap.get(), &mut iter)',
                 'fill(self.ptr, &mut self.len, self.len.get(), &mut iter)', 'exactly once'),
                (files[0], 'let reserved_end = self.reserve(lower, lower)', 'let reserved_end = self.reserve(lower, 0)',
                 'exactly once'),
                # The harness lends something else, or lends twice.
                (files[1], 'fill(owner.ptr, &mut owner.len, owner.cap.get(), &mut iter)',
                 'fill(owner.ptr, &mut owner.len, owner.cap.get().wrapping_sub(0), &mut iter)', 'exactly once'),
                (files[1], 'let result = unsafe {\n        crate::init::collection::fill(owner.ptr, &mut owner.len, reserved_end, &mut iter)\n    };',
                 'let result = unsafe {\n        crate::init::collection::fill(owner.ptr, &mut owner.len, reserved_end, &mut iter);\n'
                 '        crate::init::collection::fill(owner.ptr, &mut owner.len, reserved_end, &mut iter)\n    };',
                 'exactly once'),
                # The reservation moves after the lend in the harness.
                (files[1], '    let Ok(reserved_end) = owner.reserve(lower, lower) else {',
                 '    let _ = crate::init::collection::fill(owner.ptr, &mut owner.len, reserved_end, &mut iter);\n'
                 '    let Ok(reserved_end) = owner.reserve(lower, lower) else {', 'exactly once')]:
            with tempfile.TemporaryDirectory() as tmp:
                for name in files:
                    (Path(tmp) / name).parent.mkdir(parents=True, exist_ok=True)
                    (Path(tmp) / name).write_text((ROOT / name).read_text())
                path = Path(tmp) / file
                text = path.read_text()
                self.assertEqual(text.count(old), 1, old)
                path.write_text(text.replace(old, new))
                with self.assertRaisesRegex(AssertionError, message):
                    lend_harness_texts(tmp)

    def test_owner_closure_of_the_product(self):
        import owner_closure
        result = owner_closure.report(ROOT, ROOT / 'target/verification/test-owner-closure')
        self.assertTrue(result['Buffer']['closed'])
        self.assertEqual(result['Buffer']['counts'], {'harness': 8})
        # Issue #16, unit 4: Vec and VecDeque close together (the joint closure).
        self.assertTrue(result['Vec']['closed'])
        self.assertTrue(result['VecDeque']['closed'])
        self.assertEqual((result['Vec']['depends_on'], result['VecDeque']['depends_on']), (['VecDeque'], ['Vec']))
        self.assertEqual(result['VecDeque']['counts'], {'harness': 42, 'unobservable': 2})
        self.assertEqual(sum(bool(s.get('dead')) for s in result['VecDeque']['sites']), 15)
        calls = {s['function']: s for s in result['Vec']['sites'] if s['kind'] == 'call' and s['file'] == 'src/deque.rs'}
        self.assertEqual(sorted(calls), ['into_vec', 'try_from_std_in'])
        self.assertEqual(calls['try_from_std_in']['disposition'], 'harness')
        self.assertIn('from_vec', calls['try_from_std_in']['observed'])
        finish = [s for s in result['Vec']['sites'] if s['function'] == 'try_finish']
        self.assertEqual(len(finish), 1)
        self.assertEqual(finish[0]['path_assumption']['assumption'], 'tail_len != 0')
        # Issue #16, unit 7: BinaryHeap is a wrapper of one Vec word, closed with Vec.
        heap = result['BinaryHeap']
        self.assertTrue(heap['closed'])
        self.assertEqual((heap['wrapper_of'], heap['depends_on']), ('Vec', ['Vec']))
        self.assertEqual(heap['counts'], {'harness': 12, 'inner-closure': 4})
        self.assertEqual(sorted({s['kind'] for s in heap['sites']}), ['constructor', 'lend', 'swap'])

    def test_owner_closure_refuses_stale_entries_and_extra_assumptions_elsewhere(self):
        import owner_closure
        out = ROOT / 'target/verification/test-owner-closure'
        push = ('Buffer', 'write', 'src/boxed/buffer.rs', 'Buffer', 'push', 'self.len=Checked::new(needed)', 1)
        pop = ('Vec', 'write', 'src/vec.rs', 'Vec', 'pop', 'self.len=next', 1)
        table = dict(owner_closure.SITES)
        table[push] = owner_closure.h(owner_closure.B + 'collect_preserves_the_invariant_for_every_unit_owner_and_two_value_source')
        table[pop] = owner_closure.h(owner_closure.E + 'splice_finish_with_a_tail_preserves_the_invariant',
                                     path_assumption='tail_len != 0')
        result = owner_closure.report(ROOT, out, table=table)
        rows = {(s['function'], s['expression']): s for o in result.values() for s in o['sites']}
        # An extra-assumption harness is evidence for no other site, and a path
        # assumption is accepted only for the store it is checked for.
        self.assertEqual(rows[('push', 'self.len=Checked::new(needed)')]['disposition'], 'uncovered')
        self.assertFalse(result['Buffer']['closed'])
        self.assertEqual(rows[('pop', 'self.len=next')]['disposition'], 'uncovered')
        sites = owner_closure.SITES
        for change, message in [
                ({**sites, ('Vec', 'write', 'src/vec.rs', 'Vec', 'clear', 'self.len=next', 1):
                  owner_closure.h(owner_closure.M + 'pop_preserves_the_invariant')}, 'entry without a site'),
                ({k: v for k, v in sites.items() if k != pop}, 'site without an entry'),
                ({**sites, pop: owner_closure.d('trust-boundary', 'x', item='public-unsafe-caller')},
                 'trust-boundary only for a constructor'),
                ({**sites, pop: owner_closure.h('vec::metadata_proofs::not_a_harness')}, 'not in a group')]:
            with self.assertRaisesRegex(AssertionError, message):
                owner_closure.report(ROOT, out, table=change)

    def test_owner_closure_checks_the_deque_pins(self):
        import owner_closure
        site = lambda file, line, function, expression: dict(file=file, line=line, function=function,
                                                           expression=expression, key=(file, function, expression))
        files = ('src/deque.rs', 'src/deque/iter.rs', 'src/vec/ownership.rs', 'src/vec.rs')
        for file, old, new, check, message in [
                # A dead store whose guard is dropped, or a return that no longer precedes it.
                ('src/deque.rs', '        if mem::size_of::<T>() != 0 {\n            self.head = Checked::new(geometry::retreat(',
                 '        if true {\n            self.head = Checked::new(geometry::retreat(',
                 ('dead', 'try_push_front', 'self.head=Checked::new(geometry::retreat(self.head.get(),1,self.capacity()))',
                  owner_closure.ZST_GUARD), 'not inside its guard'),
                ('src/deque.rs', '        if mem::size_of::<T>() == 0 || new >= self.capacity() {',
                 '        if new >= self.capacity() {',
                 ('dead', 'try_shrink_to', 'self.cap=cap', owner_closure.ZST_RETURN), 'no early return'),
                # IntoIter::fold uses self after the guard.
                ('src/deque/iter.rs', '        b.iter().fold(value, consume)\n    }',
                 '        let _ = self.len();\n        b.iter().fold(value, consume)\n    }', ('fold',), 'shape changed'),
                # from_vec no longer copies the words verbatim.
                ('src/deque.rs', '            len: Checked::new(len),\n            head: Checked::new(0),',
                 '            len: Checked::new(len.min(1)),\n            head: Checked::new(0),',
                 ('observed',), 'pinned body changed'),
                # A Vec getter that closure_vec_owner reads changes.
                ('src/vec.rs', '    pub fn capacity(&self) -> usize {\n        self.cap.get()',
                 '    pub fn capacity(&self) -> usize {\n        self.len.get()', ('getters',), 'Vec getter')]:
            with tempfile.TemporaryDirectory() as tmp:
                shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
                path = Path(tmp) / file
                text = path.read_text()
                self.assertEqual(text.count(old), 1, old)
                path.write_text(text.replace(old, new))
                lines = (ROOT / file).read_text().split('\n')
                with self.assertRaisesRegex(AssertionError, message):
                    if check[0] == 'dead':
                        start = next(i for i, l in enumerate(lines) if 'fn ' + check[1] + '(' in l)
                        line = next(i + 1 for i, l in enumerate(lines) if i > start and compact_text(l).startswith(check[2][:12]))
                        owner_closure.check_dead(tmp, site(file, line, check[1], check[2]), check[3])
                    elif check[0] == 'fold':
                        owner_closure.check_retire_fold(tmp)
                    elif check[0] == 'observed':
                        line = next(i + 1 for i, l in enumerate(lines) if 'pub fn try_from_std_in(' in l) + 5
                        owner_closure.check_observed(tmp, site(file, line, 'try_from_std_in', 'Vec::from_raw_parts'), 'from_vec')
                    else:
                        owner_closure.check_fixtures(tmp)

    def test_owner_closure_is_a_joint_fixpoint(self):
        # An other-unit entry for the into_vec call, or the retain store
        # without a harness, opens both owners.
        import owner_closure
        out = ROOT / 'target/verification/test-owner-closure'
        table = dict(owner_closure.SITES)
        result = owner_closure.report(ROOT, out, table={**table, owner_closure.RETAIN_SITE: owner_closure.d('uncovered', 'x')})
        self.assertFalse(result['Vec']['closed'] or result['VecDeque']['closed'])
        table[('Vec', 'call', 'src/deque.rs', 'VecDeque', 'into_vec', 'Vec::from_raw_parts', 1)] = owner_closure.d('other-unit:4', 'x')
        result = owner_closure.report(ROOT, out, table=table)
        self.assertFalse(result['Vec']['closed'] or result['VecDeque']['closed'])

    def test_owner_closure_defect_controls_are_detected(self):
        import owner_closure
        results = owner_closure.controls(ROOT, ROOT / 'target/verification/test-owner-closure')
        self.assertEqual([r['name'] for r in results],
                         ['unmapped-write', 'harness-assumption', 'harness-out-of-group', 'other-unit-site',
                          'deque-unmapped-write', 'retain-harness-assumption', 'into-vec-harness-assumption',
                          'from-vec-harness-assumption', 'retain-uncovered', 'heap-inner-not-closed',
                          'heap-harness-assumption', 'heap-unmapped-lend', 'heap-second-field', 'heap-field-write',
                          'heap-helper-changed', 'scratch-guarded-removed', 'scratch-harness-assumption',
                          'scratch-unmapped-write', 'scratch-guarded-admission-ignored', 'scratch-storage-borrow',
                          'scratchbuf-inner-not-closed', 'scratchbuf-harness-assumption',
                          'scratchbuf-unmapped-lend', 'scratchbuf-second-field', 'scratchbuf-field-write',
                          'scratchbuf-unmapped-literal',
                          # Issue #16, Vec and Box local premises: the pair owner IntoIter.
                          'iterator-inner-not-closed', 'iterator-harness-assumption', 'iterator-unmapped-transition',
                          'iterator-field-write', 'iterator-field-lend', 'iterator-unmapped-literal', 'iterator-pattern',
                          'iterator-third-field', 'iterator-getter-writes',
                          # Owner decision of 2026-12-17: core-semantics at the for_slice literal only.
                          'core-semantics-other-capacity-site', 'core-semantics-other-owner-site',
                          'core-semantics-body-changed'])
        self.assertTrue(all(r['detected'] for r in results), results)

    def test_borrows_of_other_fields_are_counted_not_bound(self):
        from caller_bindings import lend_bindings
        rows = self.product() + [self.borrow('src/vec/edit.rs', 'try_retain_mut', '&mutg.state'),
                                 self.borrow('src/deque/iter.rs', 'next', '&mutself.state'),
                                 self.borrow('src/deque/iter.rs', 'next', '&mutself.inner', kind='field_pattern')]
        bindings, other = lend_bindings(rows, lambda name: name)
        self.assertEqual(len(bindings), 10)
        self.assertEqual(other, {'deque': 2, 'foundation': 1})

    def test_scanner_records_borrows_and_pattern_bindings(self):
        import json, subprocess, tempfile
        from scanner_tools import scanner
        source = '''struct V { len: usize, cap: usize, items: [u8; 2] }
impl V {
    fn f(&mut self, other: &mut V) {
        core::mem::swap(&mut self.len, &mut other.len);
        let _ = core::mem::replace(&mut (self.cap), 3);
        let _ = core::mem::take(&mut (*other).len);
        let _ = &raw mut self.len;
        let _ = &mut self.len.0;
        let _ = &self.len;
        let _ = &raw const self.cap;
        let _ = &mut self.items[0];
        let V { len, cap: ref mut c, .. } = self;
        let V { len: _, .. } = other;
    }
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'sample.rs'
            path.write_text(source)
            rows = json.loads(subprocess.check_output([str(scanner('state_sites')), 'sample.rs'], cwd=tmp, text=True))
        compact = lambda text: ''.join(text.split())
        borrows = [(r['line'], compact(r['expression']), r['detail']['members'], r['detail']['raw'])
                   for r in rows if r['kind'] == 'field_borrow']
        self.assertEqual(borrows, [
            (4, '&mutself.len', ['len'], False), (4, '&mutother.len', ['len'], False),
            (5, '&mut(self.cap)', ['cap'], False), (6, '&mut(*other).len', ['len'], False),
            (7, '&rawmutself.len', ['len'], True), (8, '&mutself.len.0', ['len', '0'], False)])
        patterns = [(r['line'], r['detail']['structure'], r['detail']['member'], r['detail']['ref_mut'])
                    for r in rows if r['kind'] == 'field_pattern']
        self.assertEqual(patterns, [(12, 'V', 'len', False), (12, 'V', 'cap', True)])


def load_verifast_check():
    import importlib.util
    spec=importlib.util.spec_from_file_location('verifast_check',ROOT/'tools/verifast/check.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


class VeriFastTests(unittest.TestCase):
    """Manifest, identity and comment-strip logic of tools/verifast/check.py (no VeriFast run)."""
    def setUp(self):
        self.vf=load_verifast_check()

    def fixture(self,tmp,annotated,product='pub fn f(x: usize) -> usize {\n    x\n}\n// tail\nfn g() {}\n',cut=None):
        import hashlib
        tmp=Path(tmp);(tmp/'src').mkdir();(tmp/'proof'/'verified').mkdir(parents=True)
        (tmp/'src'/'m.rs').write_text(product);(tmp/'proof'/'lib.rs').write_text('mod m;\n')
        (tmp/'proof'/'verified'/'m.rs').write_text(annotated)
        data=product.encode();original={'kind':'product'}
        if cut:
            lines=data.splitlines(keepends=True)
            original={'kind':'product-cut','keep_lines':[1,cut],'dropped_sha256':hashlib.sha256(b''.join(lines[cut:])).hexdigest()}
        manifest={'root':{'path':'lib.rs','stored':'lib.rs'},'modules':[{'path':'m.rs','product':'src/m.rs',
            'product_sha256':hashlib.sha256(data).hexdigest(),'original':original,
            'verified':{'kind':'annotations-only','stored':'verified/m.rs'}}]}
        return tmp,manifest

    def test_identity_and_strip_accept_annotations_only(self):
        annotated='pub fn f(x: usize) -> usize \n//@ req x < 10;\n/*@ ens result == x; @*/\n{\n    x\n}\n// tail\nfn g() {}\n'
        with tempfile.TemporaryDirectory() as tmp:
            tmp,manifest=self.fixture(tmp,annotated)
            sides=self.vf.assemble(tmp/'out',manifest,product_root=tmp,proof=tmp/'proof')
            self.assertEqual(sides['original']['m.rs'],(tmp/'src'/'m.rs').read_bytes())
            self.assertEqual(self.vf.check_identity(tmp/'out',manifest,product_root=tmp),[])
            self.assertTrue(self.vf.check_strip(manifest,sides)['m.rs']['passed'])

    def test_changed_product_fails_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp,manifest=self.fixture(tmp,'pub fn f(x: usize) -> usize {\n    x\n}\n// tail\nfn g() {}\n')
            (tmp/'src'/'m.rs').write_text('pub fn f(x: usize) -> usize {\n    x + 0\n}\n// tail\nfn g() {}\n')
            self.vf.assemble(tmp/'out',manifest,product_root=tmp,proof=tmp/'proof')
            errors=self.vf.check_identity(tmp/'out',manifest,product_root=tmp)
            self.assertEqual(len(errors),1);self.assertIn('changed',errors[0])

    def test_cut_keeps_a_prefix_and_pins_the_dropped_part(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp,manifest=self.fixture(tmp,'pub fn f(x: usize) -> usize {\n    x\n}\n',cut=3)
            sides=self.vf.assemble(tmp/'out',manifest,product_root=tmp,proof=tmp/'proof')
            self.assertEqual(sides['original']['m.rs'],b'pub fn f(x: usize) -> usize {\n    x\n}\n')
            self.assertTrue(self.vf.check_strip(manifest,sides)['m.rs']['passed'])
            manifest['modules'][0]['original']['dropped_sha256']='0'*64
            with self.assertRaises(self.vf.CheckError):self.vf.original_side(manifest['modules'][0],tmp)

    def test_strip_rejects_code_changes(self):
        same=self.vf.annotation_only_equal
        original='fn f() -> u8 { let s = "a"; s.len() as u8 } // note\n'
        self.assertTrue(same('fn f() -> u8 /*@ req true; @*/ { let s = "a";\n s.len() as u8 } // note\n',original))
        for edited in ['#[inline(never)] fn f() -> u8 { let s = "a"; s.len() as u8 } // note\n',
                       'fn f() - > u8 { let s = "a"; s.len() as u8 } // note\n',
                       'fn f() -> u8 { let s = "a/*@ x @*/"; s.len() as u8 } // note\n',
                       'fn f() -> u8 { let s = "a"; s.len() as u8 } // changed note\n',
                       'fn f() -> u8 { let s = "a"; /*@ /* nested */ @*/ s.len() as u8 + 0 } // note\n']:
            self.assertFalse(same(edited,original),edited)
        # Block comments nest as in rustc: the whole nested annotation is removed, and text
        # after the point where rustc closes the comment is code.
        self.assertTrue(same('fn f() -> u8 /*@ a /* b */ c @*/ { let s = "a"; s.len() as u8 } // note\n',original))
        self.assertFalse(same('fn f() -> u8 /*@ a /* b @*/ c */ @*/ { let s = "a"; s.len() as u8 } // note\n',original))
        self.assertEqual(self.vf.strip_annotations("let c = '/'; let r = r#\"//@\"#; //@ x\n"),"let c = '/'; let r = r#\"//@\"#; \n")

    def test_function_inventory_and_trusted_assumes(self):
        text='fn a() {}\nstruct S(PhantomData<fn() -> u8>);\n// fn hidden()\nconst X: &str = "fn quoted";\nmacro_rules! m { () => { fn $name() {} } }\nfn a2<\'x>(c: char) { let _ = \'f\'; }\n'
        self.assertEqual(self.vf.fn_names(text),{'a':1,'$name':1,'a2':1})
        ghost='/*@\nlem ok()\n    req true;\n    ens true;\n{ assume(false); }\nlem other() req true; ens true; {}\n@*/\nfn f() { /*@ assume(x); @*/ }\n'
        self.assertEqual(self.vf.assumes_in_lemmas(ghost),['ok',None])

    def test_repository_manifest_is_complete(self):
        manifest=self.vf.load_manifest()
        proof=ROOT/'tools/verifast/proofs/capacity'
        kinds={m['verified']['kind'] for m in manifest['modules']}
        self.assertLessEqual(kinds,{'product','annotations-only','rewrite'})
        for module in manifest['modules']:
            self.assertTrue(module['product'].startswith('src/'))
            self.assertFalse((proof/module['path']).exists(),'no copies of product files beside the manifest')
            if module['verified']['kind']!='product':self.assertTrue((proof/module['verified']['stored']).is_file())
        classes={f['class'] for f in manifest['functions']}
        self.assertLessEqual(classes,{'verified','verified-rewrite-refined','skipped-specless','not-compiled'})
        self.assertTrue(all(('vf_name' in f)==f['class'].startswith('verified') for f in manifest['functions']))
        controls=json.loads((proof/'controls.json').read_text())
        self.assertTrue({'refinement','verifast','strip','identity'}<={c for row in controls for c in row['expect']})

    def test_drop_lines_pin_each_range_and_require_a_cfg_attribute(self):
        import hashlib
        product='fn a() {}\n#[cfg(x)]\nfn b() {}\nfn c() {}\n'
        with tempfile.TemporaryDirectory() as tmp:
            tmp,manifest=self.fixture(tmp,'fn a() {}\nfn c() {}\n',product=product)
            drop={'lines':[2,3],'sha256':hashlib.sha256(b'#[cfg(x)]\nfn b() {}\n').hexdigest()}
            manifest['modules'][0]['original']={'kind':'product-drop-lines','drop':[drop]}
            self.assertEqual(self.vf.original_side(manifest['modules'][0],tmp),b'fn a() {}\nfn c() {}\n')
            drop['sha256']='0'*64
            with self.assertRaises(self.vf.CheckError):self.vf.original_side(manifest['modules'][0],tmp)
            drop.update(lines=[3,3],sha256=hashlib.sha256(b'fn b() {}\n').hexdigest())
            with self.assertRaises(self.vf.CheckError):self.vf.original_side(manifest['modules'][0],tmp)

    def test_rewrite_must_equal_the_listed_edits(self):
        product="fn f(x: usize) {\n    g(x);\n}\nimpl Drop for S<'_> {}\n"
        verified="fn f(x: usize) //@ req true;\n{\n    unsafe { g(x) };\n}\nimpl<'a> Drop for S<'a> {}\n"
        with tempfile.TemporaryDirectory() as tmp:
            tmp,manifest=self.fixture(tmp,verified,product=product)
            module=manifest['modules'][0]
            module['desugar']=[{'old':"impl Drop for S<'_> {",'new':"impl<'a> Drop for S<'a> {"}]
            module['verified']={'kind':'rewrite','stored':'verified/m.rs','edits':[{'old':'    g(x);\n','new':'    unsafe { g(x) };\n'}]}
            sides=self.vf.assemble(tmp/'out',manifest,product_root=tmp,proof=tmp/'proof')
            self.assertIn("impl<'a> Drop",sides['desugared']['m.rs'].decode())
            self.assertTrue(self.vf.check_strip(manifest,sides)['m.rs']['passed'])
            module['verified']['edits']=[]
            self.assertFalse(self.vf.check_strip(manifest,sides)['m.rs']['passed'])

    def test_budget_manifest_is_complete(self):
        proof=ROOT/'tools/verifast/proofs/budget'
        manifest=self.vf.load_manifest(proof)
        self.assertEqual(manifest['trusted_lemmas'],[])
        self.assertNotIn('-allow_assume',manifest['verifast_flags'])
        for module in manifest['modules']:
            self.assertFalse((proof/module['path']).exists(),'no copies of product files beside the manifest')
        classes={f['class'] for f in manifest['functions']}
        self.assertLessEqual(classes,{'verified','verified-rewrite-refined','skipped-specless','not-compiled'})
        self.assertTrue(all(bool(f.get('vf_name'))==f['class'].startswith('verified') for f in manifest['functions']))
        controls=json.loads((proof/'controls.json').read_text())
        self.assertTrue({'refinement','verifast','strip','identity','mir','autotrait'}<={c for row in controls for c in row['expect']})
        # Narrowed on 2026-11-30: the ledger conservation is the Verus target's, not VeriFast's.
        self.assertFalse([f for f in manifest['functions'] if f['file']=='budget.rs' and f['class']!='skipped-specless'])
        self.assertNotIn('/*@',(proof/'verified/budget.rs').read_text())
        self.assertEqual({f['name'] for f in manifest['functions'] if f['file']=='budget/ledger_cell.rs' and f.get('vf_name')},{'new','get','set'})

    def test_verifast_check_is_local_and_outside_the_profiles(self):
        from verify import QUICK
        self.assertNotIn('verifast',FULL);self.assertNotIn('verifast',QUICK)
        job=plan('all',['verifast'],ROOT/'target/probe')[0]
        self.assertEqual(job['command'][1],'tools/verifast/check.py');self.assertTrue((ROOT/job['command'][1]).is_file())
        self.assertEqual(job['command'][-4:],['--proof','capacity','--proof','budget'])
        self.assertEqual(plan('budget',['verifast'],ROOT/'target/probe')[0]['command'][-2:],['--proof','budget'])
        with self.assertRaises(ValueError):plan('btree',['verifast'],ROOT/'target/probe')


class PinnedDropTests(unittest.TestCase):
    """The two ledger Drop bodies stand for their verified models only while pinned."""
    def setUp(self):
        import pinned_drop
        self.pd=pinned_drop
        self.source=(ROOT/'src/budget.rs').read_text()

    def run_on(self,text,pins=None,concurrent=None):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/'src/budget').mkdir(parents=True)
            (Path(tmp)/'src/budget.rs').write_text(text)
            (Path(tmp)/'src/budget/concurrent.rs').write_text(concurrent if concurrent is not None else (ROOT/'src/budget/concurrent.rs').read_text())
            return self.pd.check(Path(tmp),pins)

    def test_repository_drop_bodies_match_their_pinned_models(self):
        report=self.pd.check(ROOT)
        self.assertEqual([r['type'] for r in report['models']],['Reservation','Charge','ConcurrentReservation','ConcurrentCharge'])
        tokens={r['type']:r['executable_tokens'] for r in report['models']}
        self.assertEqual(tokens['Charge'],'self.budget.release(self.bytes);')
        self.assertEqual(tokens['Reservation'],'self.budget.available.set(budget_numeric::credit(self.budget.available.get(),self.bytes));')

    def test_each_defect_is_refused(self):
        drop=self.pd.drop_item(self.source,'Reservation')[0]
        model=self.pd.model_item(self.source,'Charge')[0]
        defects={
            'changed Drop body':self.source.replace(drop,drop.replace('self.bytes,','self.bytes + 1,')),
            'changed model body':self.source.replace(model,model.replace('        self.budget.release(','        let _x = self.bytes;\n        self.budget.release(')),
            'model with assume_new':self.source.replace(model,model.replace('            g,\n','            &mut Tracked::assume_new(),\n',1)),
            'second Drop impl':self.source+"\nimpl Drop for Charge<'_> {}\n",
        }
        for name,text in defects.items():
            self.assertNotEqual(text,self.source,name)
            with self.assertRaises(AssertionError,msg=name):self.run_on(text)
        # A changed body with an updated pin still fails the token comparison.
        changed=defects['changed Drop body']
        pins={k:dict(v) for k,v in self.pd.PINS.items()}
        pins['Reservation']['drop']=self.pd.sha(self.pd.drop_item(changed,'Reservation')[0])
        with self.assertRaises(AssertionError):self.run_on(changed,pins)
        # A changed pin fails on the unchanged source.
        pins={k:dict(v) for k,v in self.pd.PINS.items()};pins['Charge']['model']='0'*64
        with self.assertRaises(AssertionError):self.run_on(self.source,pins)
        self.assertEqual(len(self.run_on(self.source)['models']),4)

    def test_ghost_stripping_removes_only_cfg_arguments_and_proof_blocks(self):
        body='f(a, #[cfg(verus_keep_ghost)] g); #[cfg(verus_keep_ghost)] proof! { x(); } h(#[cfg(verus_keep_ghost)] &mut T::assume_new(), b)'
        stripped,removed=self.pd.strip_ghost(body)
        self.assertEqual(self.pd.tokens(stripped),'f(a);h(b)')
        self.assertEqual(removed,['g','&mut T::assume_new()'])

    def test_local_budget_target_runs_the_pin_check(self):
        text=(ROOT/'scripts/verify_direct_verus.py').read_text()
        self.assertIn("if name in ('local-budget','concurrent-budget') and not expect_failure:",text)
        self.assertIn('pinned=pinned_drop.check(root)',text)

    def test_concurrent_drop_bodies_are_pinned(self):
        report=self.pd.check(ROOT)
        rows={r['type']:r for r in report['models']}
        for ty in ('ConcurrentReservation','ConcurrentCharge'):
            self.assertEqual(rows[ty]['executable_tokens'],'self.budget.release(self.bytes);')
            self.assertEqual(rows[ty]['target'],'concurrent-budget')
            self.assertEqual(rows[ty]['drop_ghost_arguments'],['Tracked::assume_new()'])
        concurrent=(ROOT/'src/budget/concurrent.rs').read_text()
        drop=self.pd.drop_item(concurrent,'ConcurrentCharge')[0]
        model=self.pd.model_item(concurrent,'ConcurrentReservation',self.pd.CONCURRENT_HEADER)[0]
        for name,text in {'changed concurrent Drop body':concurrent.replace(drop,drop.replace('self.bytes,','0,')),
                          'changed concurrent model':concurrent.replace(model,model.replace('            self.bytes,','            self.bytes + 0,')),
                          'concurrent model with assume_new':concurrent.replace(model,model.replace('            token,','            Tracked::assume_new(),'))}.items():
            self.assertNotEqual(text,concurrent,name)
            with self.assertRaises(AssertionError,msg=name):self.run_on(self.source,concurrent=text)


class LedgerBasisTests(unittest.TestCase):
    """Issue #16 unit 2 (owner decisions of 2026-11-30): row bases, verified callers, pinned-drop-model."""
    def setUp(self):
        import premise_status
        self.ps=premise_status
        self.source=(ROOT/'src/budget.rs').read_text()

    def tree(self,tmp,text,cell=None,atomic=None,concurrent=None,owned=None,owned_proofs=None):
        (Path(tmp)/'src/budget').mkdir(parents=True)
        (Path(tmp)/'src/budget.rs').write_text(text)
        for rel in ('src/budget/ledger_cell.rs','src/budget/ledger_ghost.rs','tools/verifast/proofs/budget/verified/budget/ledger_cell.rs',
                    'src/budget/concurrent.rs','src/budget/concurrent/ledger_atomic.rs','src/storage.rs',
                    'src/budget/owned.rs','src/budget/owned_proofs.rs'):
            (Path(tmp)/rel).parent.mkdir(parents=True,exist_ok=True)
            (Path(tmp)/rel).write_text((ROOT/rel).read_text())
        if cell is not None:(Path(tmp)/'src/budget/ledger_cell.rs').write_text(cell)
        if atomic is not None:(Path(tmp)/'src/budget/concurrent/ledger_atomic.rs').write_text(atomic)
        if concurrent is not None:(Path(tmp)/'src/budget/concurrent.rs').write_text(concurrent)
        if owned is not None:(Path(tmp)/'src/budget/owned.rs').write_text(owned)
        if owned_proofs is not None:(Path(tmp)/'src/budget/owned_proofs.rs').write_text(owned_proofs)
        return Path(tmp)

    def site(self,context,function,file='src/budget.rs'):
        return dict(file=file,context=context,function=function)

    def test_rows_inside_the_verified_methods_move_and_the_rest_stay_stated(self):
        ps=self.ps
        kani={'kani:'+h for h in ps.ROW_KANI['src/budget/ledger_cell.rs']['harnesses']}|{'kani-control:ledger-cell-get-changed'}
        verified={'ledger_reserve','ledger_commit','ledger_release','ledger_cancel',ps.ROW_BASIS_TARGET}|kani
        cases=[('ledger_reserve',self.site('MemoryBudget','reserve'),ps.PROVED),
               ('ledger_commit',self.site("Reservation < 'a >",'commit'),ps.PROVED),
               ('ledger_release',self.site('MemoryBudget','release'),ps.PROVED),
               ('ledger_cancel',self.site("Reservation < '_ >",'drop'),ps.PINNED_DROP),
               ('ledger_cancel',self.site("Charge < '_ >",'drop_model'),ps.PINNED_DROP),
               # The real-build LedgerCell bodies: instantiated-kani@method with their harnesses
               # and their body-mutation control.
               ('ledger_release',self.site('LedgerCell','set','src/budget/ledger_cell.rs'),ps.METHOD_KANI),
               ('ledger_release',dict(self.site('LedgerCell','fmt','src/budget/ledger_cell.rs'),expression='{ fmt :: Debug :: fmt (& self . 0 , f) }'),ps.METHOD_KANI),
               # The Verus-form Debug body (verification build only) stays stated.
               ('ledger_release',dict(self.site('LedgerCell','fmt','src/budget/ledger_cell.rs'),expression='{ f . write_str ("LedgerCell") }'),ps.STATED_NOT_PROVED),
               # A row of the contract in another function stays stated.
               ('ledger_reserve',self.site('Accounting','reserve'),ps.STATED_NOT_PROVED),
               ('ledger_cancel',self.site("Charge < '_ >",'retain'),ps.STATED_NOT_PROVED)]
        for contract,site,expected in cases:
            self.assertEqual(ps.disposition(contract,verified,None,site),expected,(contract,site))
        # Without the local-budget target in the verified set nothing moves.
        for contract,site,_ in cases:
            self.assertEqual(ps.disposition(contract,verified-{ps.ROW_BASIS_TARGET},None,site),ps.STATED_NOT_PROVED)
        # Without a site (a caller that does not pass it) the contract stays stated.
        self.assertEqual(ps.disposition('ledger_reserve',verified),ps.STATED_NOT_PROVED)
        self.assertEqual(ps.check_row_bases(ROOT,[(s,c) for c,s,_ in cases],verified),
                         {'ledger_reserve':{'direct-source':1},'ledger_commit':{'direct-source':1},
                          'ledger_release':{'direct-source':1,ps.METHOD_KANI:2},'ledger_cancel':{ps.PINNED_DROP:2}})
        # Without one LedgerCell harness, or without the detected body-mutation
        # control, in the verified set its rows stay stated.
        cell=self.site('LedgerCell','get','src/budget/ledger_cell.rs')
        self.assertEqual(ps.disposition('ledger_release',verified,None,cell),ps.METHOD_KANI)
        for missing in sorted(kani):
            self.assertEqual(ps.disposition('ledger_release',verified-{missing},None,cell),ps.STATED_NOT_PROVED,missing)

    def test_concurrent_rows_move_only_with_the_concurrent_target(self):
        ps=self.ps
        verified={'concurrent_commit_preserves_tokens','shared_release_credit',ps.CONCURRENT_TARGET}
        c="src/budget/concurrent.rs";a="src/budget/concurrent/ledger_atomic.rs"
        new=dict(self.site('ConcurrentMemoryBudget','new',c),expression='{ Self { limit , used : LedgerAtomic :: new (0 , # [cfg (verus_keep_ghost)] limit ,) , } }')
        loom=dict(self.site('ConcurrentMemoryBudget','new',c),expression='{ Self { limit , used : LedgerAtomic :: new (0) , } }')
        cases=[('concurrent_commit_preserves_tokens',new,ps.PROVED),
               ('concurrent_commit_preserves_tokens',loom,ps.STATED_NOT_PROVED),
               ('concurrent_commit_preserves_tokens',self.site('ConcurrentMemoryBudget','used',c),ps.PROVED),
               ('concurrent_commit_preserves_tokens',self.site("ConcurrentReservation < 'a >",'commit',c),ps.PROVED),
               ('concurrent_commit_preserves_tokens',self.site("ConcurrentReservation < 'a >",'bytes',c),ps.STATED_NOT_PROVED),
               ('concurrent_commit_preserves_tokens',self.site("ConcurrentCharge < '_ >",'drop',c),ps.PINNED_DROP),
               ('concurrent_commit_preserves_tokens',self.site("ConcurrentCharge < '_ >",'drop_model',c),ps.PINNED_DROP),
               ('concurrent_commit_preserves_tokens',self.site('LedgerAtomic','compare_exchange',a),ps.RELAXED),
               ('concurrent_commit_preserves_tokens',dict(self.site('LedgerAtomic','fmt',a),expression='{ f . write_str ("LedgerAtomic") }'),ps.STATED_NOT_PROVED),
               ('shared_release_credit',self.site('ConcurrentMemoryBudget','release',c),ps.PROVED),
               # The Accounting forwarders are not verified.
               ('concurrent_commit_preserves_tokens',self.site("Accounting < 'a >",'reserve'),ps.STATED_NOT_PROVED)]
        for contract,site,expected in cases:
            self.assertEqual(ps.disposition(contract,verified,None,site),expected,(contract,site))
            # The local-budget target does not stand in for the concurrent one.
            if site['file']!='src/budget.rs':
                self.assertEqual(ps.disposition(contract,(verified-{ps.CONCURRENT_TARGET})|{ps.ROW_BASIS_TARGET},None,site),ps.STATED_NOT_PROVED)
        used=ps.check_row_bases(ROOT,[(s,c) for c,s,_ in cases],verified|{ps.ROW_BASIS_TARGET})
        self.assertEqual(used['concurrent_commit_preserves_tokens'],{'direct-source':3,ps.PINNED_DROP:2,ps.RELAXED:1})
        self.assertIn(ps.RELAXED,ps.NAMED_BASES);self.assertIn(ps.RELAXED,ps.DISPOSITIONS)

    def test_relaxed_projection_pin_refuses_each_defect(self):
        import ledger_atomic_spec as las
        report=las.check(ROOT)
        self.assertEqual(report['operations'],['compare_exchange','fetch_sub','load','new'])
        self.assertIsNone(report['load_postcondition'])
        atomic=(ROOT/'src/budget/concurrent/ledger_atomic.rs').read_text()
        concurrent=(ROOT/'src/budget/concurrent.rs').read_text()
        def swap(text,old,new):
            self.assertEqual(text.count(old),1,old)
            return text.replace(old,new)
        load_spec='    pub(super) fn load(&self) -> usize\n        requires self.wf(),\n'
        defects={
            # A load specification that relates the result to the ledger: Verus proves
            # these from the invariant, so only the pin refuses them.
            'load bounded by the ledger':(dict(atomic=swap(atomic,load_spec,load_spec+'        ensures r as nat <= self.limit(),\n')),'Verus-form operations or specifications changed'),
            'load related to a live token':(dict(atomic=swap(atomic,load_spec,load_spec.replace('requires self.wf(),','requires self.wf(), self.token(t@, b),')+'        ensures b <= r,\n')),'Verus-form operations or specifications changed'),
            # A changed ordering in the real-build wrapper.
            'SeqCst load':(dict(atomic=swap(atomic,'self.0.load(Ordering::Relaxed)','self.0.load(Ordering::SeqCst)')),'real-build wrapper changed'),
            'Acquire on failure':(dict(atomic=swap(atomic,'.compare_exchange(current, new, Ordering::Relaxed, Ordering::Relaxed)','.compare_exchange(current, new, Ordering::Relaxed, Ordering::Acquire)')),'real-build wrapper changed'),
            # A changed operation in the wrapper.
            'fetch_add for fetch_sub':(dict(atomic=swap(atomic,'self.0.fetch_sub(value, Ordering::Relaxed)','self.0.fetch_add(value, Ordering::Relaxed)')),'real-build wrapper changed'),
            'an added operation':(dict(atomic=swap(atomic,'    #[inline]\n    pub(super) fn load(&self) -> usize {','    #[inline]\n    pub(super) fn swap(&self, v: usize) -> usize {\n        self.0.swap(v, Ordering::Relaxed)\n    }\n    #[inline]\n    pub(super) fn load(&self) -> usize {')),'real-build wrapper changed'),
            # A weakened invariant of the Verus form.
            'weakened ledger predicate':(dict(atomic=swap(atomic,'        && s.perm.view().value <= k.limit\n','\n')),'ledger predicate changed'),
            # Data published through the word, or another access to it.
            'fence in the ledger':(dict(concurrent=swap(concurrent,'        let mut used = self.used.load();','        core::sync::atomic::fence(core::sync::atomic::Ordering::SeqCst);\n        let mut used = self.used.load();')),'another atomic or ordering'),
            'second load':(dict(concurrent=swap(concurrent,'        self.limit.saturating_sub(self.used())','        self.limit.saturating_sub(self.used.load())')),'access to the ledger word changed'),
        }
        for name,(files,message) in defects.items():
            with tempfile.TemporaryDirectory() as tmp:
                root=self.tree(tmp,self.source,**files)
                with self.assertRaisesRegex(AssertionError,message,msg=name):las.check(root)
                with self.assertRaisesRegex(AssertionError,message,msg=name):self.ps.check_row_bases(root)

    def test_ledger_cell_spec_pin_refuses_each_defect(self):
        import ledger_cell_spec as lcs
        report=lcs.check(ROOT)
        self.assertEqual([r['operation'] for r in report['clauses']],['new','get','set','fmt'])
        self.assertEqual(report['harnesses'],sorted(self.ps.ROW_KANI['src/budget/ledger_cell.rs']['harnesses']))
        cell=(ROOT/'src/budget/ledger_cell.rs').read_text()
        def swap(old,new):
            self.assertEqual(cell.count(old),1,old)
            return cell.replace(old,new)
        defects={
            # The Verus form assumes another specification.
            'changed spec':(swap('ensures r == g@.value_of(self.id()),','ensures r == g@.value_of(self.id()) || r == 0,'),'Verus-form specification changed'),
            # The real-build body changes.
            'changed body':(swap('        self.0.get()\n','        self.0.get() ^ 1\n'),'real-build form changed'),
            # A Kani postcondition is weakened.
            'weakened postcondition':(swap('assert!(cell.get() == stored && other.get() == other_value);','assert!(cell.get() == stored);'),'Kani assertions changed'),
            # A harness input is restricted.
            'restricted input':(swap('        let stored: usize = kani::any();\n','        let stored: usize = kani::any();\n        kani::assume(stored < 8);\n'),'restricts its inputs'),
            'harness input not a whole word':(swap('        let stored: usize = kani::any();\n','        let stored: usize = 7;\n'),'not a whole word'),
        }
        for name,(text,message) in defects.items():
            with tempfile.TemporaryDirectory() as tmp:
                root=self.tree(tmp,self.source,cell=text)
                with self.assertRaisesRegex(AssertionError,message,msg=name):lcs.check(root)
                with self.assertRaisesRegex(AssertionError,message,msg=name):self.ps.check_row_bases(root)
        # A changed ghost definition the Verus form relies on.
        with tempfile.TemporaryDirectory() as tmp:
            root=self.tree(tmp,self.source)
            ghost=(root/'src/budget/ledger_ghost.rs').read_text()
            (root/'src/budget/ledger_ghost.rs').write_text(ghost.replace('self.value_of(id) == value && self.occupied_id','self.occupied_id'))
            with self.assertRaisesRegex(AssertionError,'ghost definition changed'):lcs.check(root)
        # A changed VeriFast postcondition of the auxiliary specification.
        with tempfile.TemporaryDirectory() as tmp:
            root=self.tree(tmp,self.source)
            vf=root/'tools/verifast/proofs/budget/verified/budget/ledger_cell.rs'
            vf.write_text(vf.read_text().replace('//@ ens std::cell::Cell_value(result.0) == value;','//@ ens true;'))
            with self.assertRaisesRegex(AssertionError,'VeriFast LedgerCell postcondition changed'):lcs.check(root)
        # The Verus-form Debug body cannot be given the basis.
        from unittest.mock import patch
        with patch.dict(self.ps.ROW_BASES,{'ledger_release':{('src/budget/ledger_cell.rs','LedgerCell','fmt','{f.write_str("LedgerCell")}'):self.ps.METHOD_KANI}}):
            with self.assertRaisesRegex(AssertionError,'only the real-build Debug body'):self.ps.check_row_bases(ROOT)

    def test_method_kani_basis_is_separate_and_refused_off_the_spec(self):
        """instantiated-kani@method (owner decision of 2026-11-30): its own name, only on pinned rows."""
        ps=self.ps
        from unittest.mock import patch
        self.assertEqual(ps.METHOD_KANI,'instantiated-kani@method')
        self.assertNotEqual(ps.METHOD_KANI,ps.INSTANTIATED)
        self.assertIn(ps.METHOD_KANI,ps.DISPOSITIONS);self.assertIn(ps.METHOD_KANI,ps.NAMED_BASES)
        self.assertEqual(sorted(k[2] for k,b in ps.ROW_BASES['ledger_release'].items() if b==ps.METHOD_KANI),['fmt','get','new','set'])
        self.assertNotIn(ps.INSTANTIATED,{b for table in ps.ROW_BASES.values() for b in table.values()})
        self.assertEqual(ps.ROW_KANI['src/budget/ledger_cell.rs']['control'],'ledger-cell-get-changed')
        # Rows not pinned by scripts/ledger_cell_spec.py are refused by the certificate check.
        unpinned={
            'row of another file':('src/budget.rs','MemoryBudget','occupied'),
            'unpinned method of the wrapper':('src/budget/ledger_cell.rs','LedgerCell','replace'),
            'another type in the wrapper file':('src/budget/ledger_cell.rs','OtherCell','get'),
        }
        for name,key in unpinned.items():
            with patch.dict(ps.ROW_BASES,{'ledger_release':{key:ps.METHOD_KANI}}):
                with self.assertRaisesRegex(AssertionError,'instantiated-kani@method row',msg=name):ps.check_row_bases(ROOT)
        # The owner-closure basis cannot be used as a row basis.
        with patch.dict(ps.ROW_BASES,{'ledger_release':{('src/budget/ledger_cell.rs','LedgerCell','get'):ps.INSTANTIATED}}):
            with self.assertRaisesRegex(AssertionError,'not a row basis'):ps.check_row_bases(ROOT)
        # A ROW_KANI control that is not the pinned body mutation is refused.
        cell=dict(ps.ROW_KANI['src/budget/ledger_cell.rs'],control='unmodeled-reserve-panic')
        with patch.dict(ps.ROW_KANI,{'src/budget/ledger_cell.rs':cell}):
            with self.assertRaisesRegex(AssertionError,'not the pinned body mutation'):ps.check_row_bases(ROOT)
        # The certificate builds the control marker from the budget-native summary.
        text=(ROOT/'scripts/source_certificate.py').read_text()
        self.assertIn("verified|={'kani-control:'+c['name'] for c in budget_native['controls'] if c['detected']}",text)
        self.assertIn('instantiated_kani_method_rows',text)

    def test_policy_spec_pin_refuses_each_defect(self):
        """Condition (c) (third set of decisions of 2026-11-30): the determinism of budget, pinned."""
        import policy_spec as pol
        ps=self.ps
        report=pol.check(ROOT)
        self.assertEqual([r['operation'] for r in report['clauses']],['OwnedBudget::budget','OwnedConcurrentBudget::budget'])
        self.assertEqual(report['harnesses'],sorted(ps.ROW_KANI['src/budget/owned.rs']['harnesses']))
        self.assertEqual(ps.ROW_KANI['src/budget/owned.rs']['control'],'owned-budget-changed')
        owned=(ROOT/'src/budget/owned.rs').read_text();proofs=(ROOT/'src/budget/owned_proofs.rs').read_text()
        def swap(text,old,new):
            self.assertEqual(text.count(old),1,old)
            return text.replace(old,new)
        defects={
            'changed budget body':(dict(owned=swap(owned,'        Accounting::Local(self.ledger())\n','        Accounting::Unmetered\n')),'policy method changed'),
            'changed ledger getter':(dict(owned=swap(owned,'    pub fn ledger(&self) -> &MemoryBudget {\n        self.inner.as_ref()','    pub fn ledger(&self) -> &MemoryBudget {\n        &*self.inner')),'policy method changed'),
            'a new writer of inner':(dict(owned=swap(owned,'    #[inline]\n    pub fn ledger(&self) -> &MemoryBudget {','    pub fn reset(&mut self, other: Self) {\n        self.inner = other.inner;\n    }\n    #[inline]\n    pub fn ledger(&self) -> &MemoryBudget {')),'inner'),
            'weakened assertion':(dict(owned_proofs=swap(proofs,'assert!(matches!(second, Accounting::Local(b) if core::ptr::eq(b, policy.ledger())));','assert!(matches!(second, Accounting::Local(_)));')),'assertions changed'),
            'restricted input':(dict(owned_proofs=swap(proofs,'fn concurrent_budget_names_one_ledger_on_every_call() {\n    let ledger = ConcurrentMemoryBudget::new(kani::any());','fn concurrent_budget_names_one_ledger_on_every_call() {\n    let limit: usize = kani::any();\n    kani::assume(limit < 8);\n    let ledger = ConcurrentMemoryBudget::new(limit);')),'restricts its inputs'),
            'removed cover':(dict(owned_proofs=swap(proofs,'    match OwnedBudget::try_new(kani::any()) {\n        Ok(policy) => {\n            kani::cover!(true, "policy built");\n','    match OwnedBudget::try_new(kani::any()) {\n        Ok(policy) => {\n')),'cover changed'),
        }
        for name,(files,message) in defects.items():
            with tempfile.TemporaryDirectory() as tmp:
                root=self.tree(tmp,self.source,**files)
                with self.assertRaisesRegex(AssertionError,message,msg=name):pol.check(root)
                with self.assertRaisesRegex(AssertionError,message,msg=name):ps.check_row_bases(root)
        # A new policy type outside the sealed list.
        with tempfile.TemporaryDirectory() as tmp:
            root=self.tree(tmp,swap(self.source,'    impl Sealed for super::Unmetered {}\n','    impl Sealed for super::Unmetered {}\n    impl Sealed for u8 {}\n'))
            with self.assertRaisesRegex(AssertionError,'Sealed implementations changed'):pol.check(root)
        # The basis admits exactly the two owning policies' budget methods.
        from unittest.mock import patch
        for key in (('src/budget/owned.rs','OwnedBudget','budget'),('src/budget/owned.rs','OwnedConcurrentBudget','budget')):
            with patch.dict(ps.ROW_BASES,{'ledger_release':{key:ps.METHOD_KANI}}):ps.check_row_bases(ROOT)
        for key in (('src/budget/owned.rs','OwnedBudget','limit'),('src/budget/owned.rs','OwnedBudget','reserve'),('src/budget.rs','Budget','budget')):
            with patch.dict(ps.ROW_BASES,{'ledger_release':{key:ps.METHOD_KANI}}):
                with self.assertRaisesRegex(AssertionError,'instantiated-kani@method row',msg=key):ps.check_row_bases(ROOT)
        with patch.dict(ps.ROW_KANI,{'src/budget/owned.rs':dict(ps.ROW_KANI['src/budget/owned.rs'],control='ledger-cell-get-changed')}):
            with self.assertRaisesRegex(AssertionError,'not the pinned body mutation'):ps.check_row_bases(ROOT)
        # Condition (c) holds only with every harness and the control verified.
        names={'kani:'+h for h in pol.harness_names()}
        self.assertTrue(ps.policy_determinism(names|{'kani-control:owned-budget-changed'}))
        self.assertFalse(ps.policy_determinism(names))
        for h in names:self.assertFalse(ps.policy_determinism(names-{h}|{'kani-control:owned-budget-changed'}))
        text=(ROOT/'scripts/verify_budget_native.py').read_text()
        self.assertIn('covers_satisfied(text, determinism[\'covered\'])',text)
        self.assertIn("controls.append(dict(name=policy_spec.CONTROL, detected=True, harness=owned_harness))",text)

    def test_charge_basis_needs_every_proved_fact(self):
        """pinned-ownership-induction (third and fourth sets of 2026-11-30): granted only with every fact proved."""
        import charge_closure as cc, policy_spec
        ps=self.ps
        self.assertIn(ps.OWNERSHIP,ps.DISPOSITIONS);self.assertIn(ps.OWNERSHIP,ps.NAMED_BASES)
        cell=ps.ROW_KANI['src/budget/ledger_cell.rs']
        base={ps.CHARGE_CHECKED,*ps.OWNERSHIP_TARGETS,*ps.REFINEMENT_FACTS,*('kani:'+h for h in cell['harnesses']),'kani-control:'+cell['control'],
              *('kani:'+h for h in policy_spec.harness_names()),'kani-control:'+policy_spec.CONTROL,
              *('kani:'+h for h in cc.harness_names()),*('kani-control:'+c for c in cc.CONTROLS),*cc.CONTRACTS}
        create=dict(file='src/boxed.rs',context='Box < T , P >',function='try_new_in')
        consume=dict(file='src/boxed/buffer.rs',context='Buffer < T , P >',function='reserve')
        stays=dict(file='src/boxed.rs',context='Box < T , P >',function='drop')
        self.assertEqual(ps.disposition('allocation_credit',base,None,create),ps.OWNERSHIP)
        self.assertEqual(ps.disposition('reallocation_credit',base,None,consume),ps.OWNERSHIP)
        # Box::drop consumes an existing Box: +trust with the closed group (2026-12-08),
        # stated without a Strong::try_from_box_with harness.
        self.assertEqual(ps.disposition('transferred_credit',base,None,stays),ps.OWNERSHIP_TRUST)
        self.assertEqual(ps.disposition('transferred_credit',base-{'kani:'+cc.H+cc.STRONG_FROM_BOX[0]},None,stays),ps.STATED_NOT_PROVED)
        self.assertEqual(ps.disposition('allocation_credit',base,None,dict(create,file='src/vec.rs')),ps.STATED_NOT_PROVED)
        # Each required fact, when missing, leaves the row stated.
        others={'kani:'+h for h in cc.harness_names()}-{'kani:'+cc.H+h for h in cc.NEW}
        for fact in sorted(base-set(cc.CONTRACTS)-others):
            self.assertEqual(ps.disposition('allocation_credit',base-{fact},None,create),ps.STATED_NOT_PROVED,fact)
        # A consume row needs its owner closed: one harness of a Buffer site missing.
        self.assertEqual(ps.disposition('reallocation_credit',base-{'kani:'+cc.H+cc.BUFFER[0]},None,consume),ps.STATED_NOT_PROVED)
        # Since the Strong::try_from_box_with harnesses (owner approval of 2026-12-08)
        # every group site is harness or trust, so the Box owner is closed with every
        # harness verified, and open again without one of the Strong harnesses.
        strong={'kani:'+cc.H+x for x in cc.STRONG_FROM_BOX}
        self.assertTrue(cc.closed('Box',base));self.assertTrue(cc.closed('Buffer',base))
        for x in strong:self.assertFalse(cc.closed('Box',base-{x}),x)
        # The Vec step: the std adoption creates its charge and gets the basis; every
        # other Vec row consumes an existing Vec, whose owner is closed with the group
        # (from_raw_parts is a trust site), so it is pinned-ownership-induction+trust.
        adopt=dict(file='src/vec/ownership.rs',context='Vec < T , P , L >',function='try_from_std_in')
        self.assertEqual(ps.disposition('allocation_credit',base,None,adopt),ps.OWNERSHIP)
        self.assertEqual(ps.disposition('allocation_credit',base-{'kani:'+cc.VEC_STD[1]},None,adopt),ps.STATED_NOT_PROVED)
        for function in ('resize_storage','drop','into_std','into_raw_parts','try_into_boxed_slice'):
            row=dict(file='src/vec.rs' if function in ('resize_storage','drop') else 'src/vec/ownership.rs',context='Vec < T , P , L >',function=function)
            self.assertEqual(ps.disposition('transferred_credit',base,None,row),ps.OWNERSHIP_TRUST,function)
            self.assertEqual(ps.disposition('transferred_credit',base-strong,None,row),ps.STATED_NOT_PROVED,function)
        self.assertTrue(cc.closed('Vec',base));self.assertTrue(cc.closed('Allocation',base))
        self.assertFalse(cc.closed('Vec',base-strong));self.assertFalse(cc.closed('Allocation',base-strong))
        # Trust sites (owner rule of 2026-12-01) and the joint group (course correction of
        # 2026-12-01): Box, IntoIter, AllocationGuard, CallRelease, Vec and Allocation close
        # together, and only with Buffer closed; the public unsafe constructors count as the
        # caller's promise, so a consume row of a group owner is pinned-ownership-induction+trust.
        self.assertIn(ps.OWNERSHIP_TRUST,ps.DISPOSITIONS);self.assertIn(ps.OWNERSHIP_TRUST,ps.NAMED_BASES)
        self.assertEqual(cc.trusted('Vec'),[('src/boxed/owned.rs','from_raw'),('src/boxed/owned.rs','from_raw_parts'),
                                            ('src/string/convert.rs','from_raw_parts'),('src/vec/ownership.rs','from_raw_parts')])
        self.assertEqual(cc.trusted('Box'),cc.trusted('Vec'))
        self.assertEqual(cc.trusted('Buffer'),[])
        # Step 5: the consuming Box functions and the cross-owner Box/Vec sites have harnesses,
        # and so have the four macro bodies. Since 2026-12-06 the VecDeque exchange is
        # harnessed (unrolled), and since 2026-12-08 the Strong release: no group site is
        # open or excluded, so the consume rows are pinned-ownership-induction+trust, and
        # stated again without a Strong harness.
        for function in ('into_inner','take','into_raw_parts'):
            row=dict(file='src/boxed/owned.rs',context='Box < T , P >',function=function)
            self.assertEqual(ps.disposition('transferred_credit',base,None,row),ps.OWNERSHIP_TRUST,function)
            self.assertEqual(ps.disposition('transferred_credit',base-strong,None,row),ps.STATED_NOT_PROVED,function)
        self.assertEqual(sorted(k[4] for k,e in cc.SITES.items() if k[0] in cc.GROUP and e['disposition'] in ('open','excluded')),[])
        key=('Box','extract','src/shared/convert.rs','Strong','try_from_box_with','crate::boxed::Box::into_raw_parts',1)
        self.assertEqual(cc.SITES[key],cc.h(*cc.STRONG_FROM_BOX))
        for k,e in cc.SITES.items():
            if k[1]=='macro':self.assertEqual(e['disposition'],'harness',k)
        for owner in cc.GROUP:self.assertTrue(cc.closed(owner,base),owner)
        for owner in cc.GROUP:self.assertFalse(cc.closed(owner,base-strong),owner)
        self.assertEqual(sorted(c['name'] for c in cc.closure_controls()),
                         ['group-with-external-creation-open','group-without-a-buffer-harness','group-without-a-deque-harness',
                          'group-without-one-intra-group-harness','group-without-the-box-drop-harness'])
        saved=dict(cc.SITES)
        try:
            # The Strong release open again: the group is open.
            cc.SITES[key]=cc.d('open','what-if: the Strong release open')
            self.assertFalse(cc.closed('Box',base))
            cc.SITES[key]=saved[key]
            for k,e in saved.items():
                if k[0] in cc.GROUP and e['disposition'] in ('open','excluded'):cc.SITES[k]=cc.h(*cc.NEW)
            for owner in cc.GROUP:self.assertTrue(cc.closed(owner,base),owner)
            into_inner=dict(file='src/boxed/owned.rs',context='Box < T , P >',function='into_inner')
            vec_drop=dict(file='src/vec.rs',context='Vec < T , P , L >',function='drop')
            self.assertEqual(ps.disposition('transferred_credit',base,None,into_inner),ps.OWNERSHIP_TRUST)
            self.assertEqual(ps.disposition('transferred_credit',base,None,vec_drop),ps.OWNERSHIP_TRUST)
            # One intra-group harness missing (Vec from Box): every member is open again.
            self.assertEqual(ps.disposition('transferred_credit',base-{'kani:'+cc.VEC_FROM_BOX[0]},None,into_inner),ps.STATED_NOT_PROVED)
            self.assertEqual(ps.disposition('transferred_credit',base-{'kani:'+cc.H+cc.INTO_INNER[0]},None,into_inner),ps.STATED_NOT_PROVED)
            # A creation from an external owner, open, blocks the group (step 6: the
            # VecDeque conversions are inside the group and harnessed).
            key=('Vec','raw-call','src/deque.rs','VecDeque','into_vec','Vec::from_raw_parts',1)
            self.assertEqual(saved[key],cc.h(*cc.DQ_INTO_VEC))
            cc.SITES[key]=cc.d('open','what-if: a creation from an external owner')
            self.assertFalse(cc.closed('Vec',base));self.assertFalse(cc.closed('VecDeque',base))
            cc.SITES[key]=cc.h(*cc.NEW)
            # One VecDeque harness missing: the whole group is open.
            self.assertEqual(ps.disposition('transferred_credit',base-{'kani:'+cc.DQ_GROW[1]},None,vec_drop),ps.STATED_NOT_PROVED)
            for k,e in saved.items():
                if e['disposition']=='trust':cc.SITES[k]=cc.d('open','what-if: trust withdrawn')
            self.assertFalse(cc.closed('Vec',base))
        finally:
            cc.SITES.clear();cc.SITES.update(saved)

    def test_step6_row_bindings(self):
        """Step 6 row bindings (owner approval of 2026-12-02): trust-boundary credit rows in the public
        unsafe constructors, the Pinned functions and the Drop-local Allocation release."""
        import charge_closure as cc, policy_spec
        ps=self.ps
        cell=ps.ROW_KANI['src/budget/ledger_cell.rs']
        base={ps.CHARGE_CHECKED,*ps.OWNERSHIP_TARGETS,*ps.REFINEMENT_FACTS,*('kani:'+h for h in cell['harnesses']),'kani-control:'+cell['control'],
              *('kani:'+h for h in policy_spec.harness_names()),'kani-control:'+policy_spec.CONTROL,
              *('kani:'+h for h in cc.harness_names()),*('kani-control:'+c for c in cc.CONTROLS),*cc.CONTRACTS}
        marks={ps.TRUST_DOC+f+'|'+n for f,n in cc.stated_safety_clauses(ROOT)}
        self.assertEqual(sorted(marks),['trust-doc:src/boxed/owned.rs|from_raw','trust-doc:src/boxed/owned.rs|from_raw_parts',
                                        'trust-doc:src/string/convert.rs|from_raw_parts','trust-doc:src/vec/ownership.rs|from_raw_parts'])
        self.assertEqual(ps.check_trusted_rows(ROOT),{('src/boxed/owned.rs','Box','from_raw_parts'):'public-unsafe-caller',
                                                     ('src/vec/ownership.rs','Vec','from_raw_parts'):'public-unsafe-caller'})
        box_raw=dict(file='src/boxed/owned.rs',context='Box < T , P >',function='from_raw_parts')
        vec_raw=dict(file='src/vec/ownership.rs',context='Vec < T , P , L >',function='from_raw_parts')
        from_raw=dict(file='src/boxed/owned.rs',context='Box < T >',function='from_raw')
        # Trust-boundary now, without the group: only with the clause marked stated.
        for row in (box_raw,vec_raw):
            self.assertEqual(ps.disposition('transferred_credit',base|marks,None,row),ps.TRUSTED)
            self.assertEqual(ps.disposition('transferred_credit',base,None,row),ps.STATED_NOT_PROVED)
            self.assertEqual(ps.disposition('transferred_credit',(base|marks)-{'transferred_credit'},None,row),ps.UNPROVED)
        # Box::from_raw (owner approval of 2026-12-08): the caller's clause and the Kani policy fact
        # together, as instantiated-kani+trust; stated without either, never trust-boundary.
        self.assertEqual(ps.disposition('transferred_credit',base|marks,None,from_raw),ps.INSTANTIATED_TRUST)
        self.assertEqual(ps.disposition('transferred_credit',base,None,from_raw),ps.STATED_NOT_PROVED)
        unmetered='kani:'+policy_spec.HARNESS_MODULE+'::'+policy_spec.SIMPLE[('Unmetered','budget')]
        self.assertEqual(ps.disposition('transferred_credit',(base|marks)-{unmetered},None,from_raw),ps.STATED_NOT_PROVED)
        self.assertEqual(ps.disposition('transferred_credit',(base|marks)-{'kani-control:'+policy_spec.CONTROL},None,from_raw),ps.STATED_NOT_PROVED)
        self.assertEqual(ps.disposition('released_credit',base|marks,None,from_raw),ps.STATED_NOT_PROVED)
        self.assertEqual(ps.check_kani_trust_rows(ROOT),{('src/boxed/owned.rs','Box','from_raw'):'public-unsafe-caller'})
        key=('src/boxed/owned.rs','Box','from_raw')
        for bad in (dict(ps.KANI_TRUST_ROWS[key],text=ps.KANI_TRUST_ROWS[key]['text'].replace('Unmetered','policy')),
                    dict(ps.KANI_TRUST_ROWS[key],item='core-semantics'),
                    dict(ps.KANI_TRUST_ROWS[key],fact=('OwnedBudget','budget')),
                    dict(ps.KANI_TRUST_ROWS[key],contracts=('raw_parts_owner',))):
            with self.assertRaises(AssertionError):
                ps.check_kani_trust_rows(ROOT,rows={key:bad})
        with self.assertRaises(AssertionError):
            ps.check_kani_trust_rows(ROOT,rows={('src/boxed/owned.rs','Box','into_raw'):dict(ps.KANI_TRUST_ROWS[key],text='pubfninto_raw(')})
        self.assertEqual(sorted(r['name'] for r in cc.trust_row_controls(ROOT)),
                         ['kani-trust-row-without-clause','kani-trust-row-without-control','kani-trust-row-without-harness',
                          'trust-row-other-contract','trust-row-unlisted-function','trust-row-without-box-clause','trust-row-without-vec-clause'])
        # A changed body, an item outside the fixed list or a function without a TRUST_DOCS clause is refused.
        key=('src/boxed/owned.rs','Box','from_raw_parts')
        with self.assertRaises(AssertionError):
            ps.check_trusted_rows(ROOT,text={**ps.TRUST_ROW_TEXT,key:dict(ps.TRUST_ROW_TEXT[key],text=ps.TRUST_ROW_TEXT[key]['text'].replace('policy,marker','policy:policy,marker'))})
        with self.assertRaises(AssertionError):
            ps.check_trusted_rows(ROOT,rows={**ps.TRUST_BOUNDARY_ROWS,key:'core-semantics'})
        with self.assertRaises(AssertionError):
            ps.check_trusted_rows(ROOT,rows={**ps.TRUST_BOUNDARY_ROWS,('src/boxed/owned.rs','Box','into_raw_parts'):'public-unsafe-caller'},
                                  text={**ps.TRUST_ROW_TEXT,('src/boxed/owned.rs','Box','into_raw_parts'):dict(contracts=('transferred_credit',),text='pubfninto_raw_parts(')})
        # The Pinned rows and the Drop-local Allocation release are consume rows of group owners.
        pinned=[dict(file='src/boxed/pinned.rs',context='Box < T , P >',function='into_pin'),
                dict(file='src/boxed/pinned.rs',context='Pinned < T , P >',function='as_ref'),
                dict(file='src/boxed/pinned.rs',context='Pinned < T , P >',function='as_mut'),
                dict(file='src/boxed/pinned.rs',context='Pinned < T >',function='into_std'),
                dict(file='src/boxed/pinned.rs',context='Pinned < T >',function='from_std')]
        release=dict(file='src/vec.rs',context="Allocation < '_ >",function='drop')
        self.assertEqual(cc.CHARGE_ROWS[('src/vec.rs','Allocation','drop')],('consume','Allocation',cc.VEC_DROP))
        # Since 2026-12-08 the group is closed on this tree; without a Strong harness it is open.
        strong={'kani:'+cc.H+x for x in cc.STRONG_FROM_BOX}
        for row in pinned:
            self.assertEqual(ps.disposition('transferred_credit',base|marks,None,row),ps.OWNERSHIP_TRUST,row)
            self.assertEqual(ps.disposition('transferred_credit',(base|marks)-strong,None,row),ps.STATED_NOT_PROVED,row)
        self.assertEqual(ps.disposition('released_credit',base|marks,None,release),ps.OWNERSHIP_TRUST)
        self.assertEqual(ps.disposition('released_credit',(base|marks)-strong,None,release),ps.STATED_NOT_PROVED)
        # Wrong keys: the VecDeque's own Allocation, another function of the struct, another file.
        wrong=[dict(release,file='src/deque.rs'),dict(release,function='new'),dict(release,file='src/vec/ownership.rs'),
               dict(release,context="AllocationGuard < '_ >"),dict(pinned[0],context='Vec < T , P , L >')]
        saved=dict(cc.SITES)
        try:
            for k,e in saved.items():
                if k[0] in cc.GROUP and e['disposition'] in ('open','excluded'):cc.SITES[k]=cc.h(*cc.NEW)
            for row in pinned:
                self.assertEqual(ps.disposition('transferred_credit',base|marks,None,row),ps.OWNERSHIP_TRUST,row)
            self.assertEqual(ps.disposition('released_credit',base|marks,None,release),ps.OWNERSHIP_TRUST)
            for row in wrong:
                self.assertEqual(ps.disposition('released_credit',base|marks,None,row),ps.STATED_NOT_PROVED,row)
            # Each new harness is required.
            self.assertEqual(ps.disposition('transferred_credit',(base|marks)-{'kani:'+cc.H+cc.PINNED[0]},None,pinned[1]),ps.STATED_NOT_PROVED)
            self.assertEqual(ps.disposition('transferred_credit',(base|marks)-{'kani:'+cc.H+cc.PINNED_STD[0]},None,pinned[4]),ps.STATED_NOT_PROVED)
            self.assertEqual(ps.disposition('released_credit',(base|marks)-{'kani:'+cc.VEC_DROP[1]},None,release),ps.STATED_NOT_PROVED)
            # The trust-boundary rows do not change with the group.
            self.assertEqual(ps.disposition('transferred_credit',base|marks,None,box_raw),ps.TRUSTED)
            self.assertEqual(ps.disposition('transferred_credit',base|marks,None,from_raw),ps.INSTANTIATED_TRUST)
        finally:
            cc.SITES.clear();cc.SITES.update(saved)

    def test_ledger_refinement_pin_refuses_each_defect(self):
        """The owner-credit refinement predicates are the projection's clauses; each defect is refused."""
        import ledger_refinement as lr, premise_status as ps
        self.assertEqual(lr.MARKER,ps.REFINEMENT_FACTS[1]);self.assertEqual('direct:'+lr.TARGET,ps.REFINEMENT_FACTS[0])
        self.assertIn(lr.TARGET,__import__('verify_direct_verus').TARGETS)
        self.assertEqual(lr.check(ROOT)['status'],'pass')
        comp,proj=lr.COMPOSITION,lr.PROJECTION
        cases=[
            ('requires changed',comp,'    l.wf() && bytes<=l.available\n','    l.wf()\n'),
            ('ensures changed',comp,'    r.wf() && !r.charged.dom().contains(c.key)','    r.wf()'),
            ('projection changed',proj,'    ensures owns(l,r),r.key==c.key,','    ensures owns(l,r),'),
            ('model copied',comp,'include!("budget-ledger.rs");','// copied'),
            ('assume',comp,'    proof { abs_wf(budget, g@, id); }\n}','    proof { assume(false); }\n}'),
            ('theorem without contract',comp,'        released_credit_requires(abs(budget, old(g)@, id), credit_of(token@, id)),\n        released_credit_ensures(abs(budget, old(g)@, id), credit_of(token@, id), abs(budget, final(g)@, id)),\n{\n    let ghost pre = g@;\n    proof {\n        abs_wf','        released_credit_requires(abs(budget, old(g)@, id), credit_of(token@, id)),\n{\n    let ghost pre = g@;\n    proof {\n        abs_wf'),
            ('step without model',comp,'let m = ledger_cancel(abs(budget, pre, id), key);','let m = abs(budget, pre, id);'),
        ]
        for name,file,old,new in cases:
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)
                for f in (comp,proj):
                    (root/f).parent.mkdir(parents=True,exist_ok=True);(root/f).write_text((ROOT/f).read_text())
                text=(root/file).read_text();self.assertEqual(text.count(old),1,name)
                (root/file).write_text(text.replace(old,new))
                with self.assertRaises(AssertionError,msg=name):lr.check(root)

    def test_unrolled_exchange_harness(self):
        """Owner approval of 2026-12-06, option (a): the exchange harness runs alone without the loop contracts."""
        import charge_closure as cc, verify_budget_native as vbn
        name=cc.DQ_EXCHANGE[0]
        self.assertEqual(cc.UNROLLED_HARNESSES,{name:(8,'unrolled without the loop contract, unwinding assertions on, unwind 8, '
                                                     'length 1 / (0, 1), fixed ledger (256, 0)')})
        key=('VecDeque','swap','src/deque/traits.rs','VecDeque','try_clone_from','mem::swap(self,&mutreplacement)',1)
        self.assertEqual(cc.SITES[key],dict(disposition='harness',harnesses=[name],basis=cc.UNROLLED_BASIS))
        self.assertTrue(cc.INSTANTIATIONS[name.rsplit('::',1)[-1]].startswith(cc.UNROLLED_BASIS))
        invocations=[(l,f,r,g,vbn.command(f,g)) for l,f,r,g in vbn.plan()]
        self.assertEqual([(l,r,g) for l,f,r,g,c in invocations if r is None],[('native-unrolled.log',None,[name])])
        toml=(ROOT/'Cargo.toml').read_text()
        vbn.check_plan(invocations,toml)
        self.assertEqual(sorted(c['name'] for c in vbn.plan_controls(invocations,toml) if c['refused']),
                         ['listed-harness-with-loop-contracts','unlisted-harness-without-loop-contracts','unwinding-assertions-off-by-cbmc-args',
                          'unwinding-checks-off','unwinding-checks-off-in-cargo-toml'])
        with tempfile.TemporaryDirectory() as tmp:result=cc.report(ROOT,Path(tmp))
        self.assertEqual(result['unrolled'],[dict(key=list(key),harnesses=[name],basis=cc.UNROLLED_BASIS)])
        self.assertEqual(result['group']['blocking'],[])
        self.assertTrue(result['group']['statically_closed'])
        text=(ROOT/'scripts/verify_budget_native.py').read_text()
        self.assertIn("name, harness = 'unrolled-unwind-too-small', charge_closure.DQ_EXCHANGE[0]",text)

    def test_charge_closure_refuses_each_scanner_control(self):
        """Rule controls 1, 2, 6, a changed constructor body and the two trust-site checks are refused by the checker."""
        import charge_closure as cc
        with tempfile.TemporaryDirectory() as tmp:
            done=cc.controls(ROOT,Path(tmp))
        self.assertEqual(sorted(r['name'] for r in done if r['refused']),
                         ['constructor-body-changed','deque-new-charge-field-writer','deque-storage-word-borrowed',
                          'harness-assumes','ledger-writer-outside-verified',
                          'macro-body-changed','macro-harness-removed','macro-harness-without-expansion','new-charge-field-writer',
                          'safety-doc-without-charge','shared-key-body-changed','std-harness-ungated','strong-from-box-release-changed',
                          'trust-site-not-public-unsafe',
                          'unrolled-harness-bound-changed','unrolled-harness-unmarked','unrolled-mark-on-another-harness',
                          'vec-harness-assumes','vec-new-charge-field-writer','vec-storage-word-borrowed'])
        text=(ROOT/'scripts/verify_budget_native.py').read_text()
        self.assertIn('for name, control in sorted(charge_closure.CONTROLS.items()):',text)
        self.assertEqual(sorted(cc.CONTROLS),['box-call-release-other-bytes','box-into-inner-release-other-bytes','box-into-iter-release-other-policy',
                                              'charge-construct-other-accounting','charge-release-other-bytes','charge-release-other-policy',
                                              'deque-reallocate-other-bytes','deque-release-other-bytes','deque-release-other-policy',
                                              'strong-from-box-release-other-bytes','strong-from-box-release-other-policy',
                                              'vec-construct-other-accounting','vec-reallocate-other-bytes','vec-release-other-bytes','vec-release-other-policy'])

    def test_ghost_constructor_in_unsafe_block_only_as_cfg_argument(self):
        """storage::deallocate callers pass cfg(verus_keep_ghost) ghost tokens inside unsafe blocks."""
        import copy,json,subprocess
        from scanner_tools import scanner
        from caller_bindings import audit_operations
        rows=json.loads(subprocess.check_output([str(scanner('unsafe_sites')),'src/boxed.rs','src/storage.rs','src/vec.rs'],cwd=ROOT,text=True))
        with tempfile.TemporaryDirectory() as tmp:
            audit_operations(rows,Path(tmp))
            hits=[r for r in rows if 'assume_new' in r.get('expression','')]
            self.assertEqual(sorted((r['file'],r['function']) for r in hits),[('src/boxed.rs','drop'),('src/storage.rs','reallocate'),('src/vec.rs','drop')])
            bad=copy.deepcopy(rows)
            row=next(r for r in bad if 'assume_new' in r.get('expression',''))
            cut=row['expression'].rfind('# [cfg (verus_keep_ghost)]')
            row['expression']=row['expression'][:cut]+row['expression'][cut+len('# [cfg (verus_keep_ghost)]'):]
            with self.assertRaisesRegex(AssertionError,'outside a cfg\\(verus_keep_ghost\\) argument'):audit_operations(bad,Path(tmp))

    def test_deallocate_rows_move_and_its_callers_stay_stated(self):
        """storage::deallocate (2026-11-30): direct-source; its unverified callers stay stated."""
        ps=self.ps
        verified={'released_credit','reallocation_credit',ps.ROW_BASIS_TARGET}
        s='src/storage.rs'
        cases=[('released_credit',dict(file=s,context='',function='deallocate',expression='unsafe { alloc :: alloc :: dealloc (ptr . as_ptr () , layout) ; }'),ps.PROVED),
               ('released_credit',dict(file=s,context='',function='deallocate',expression='budget . release (layout . size () , # [cfg (verus_keep_ghost)] g , # [cfg (verus_keep_ghost)] token ,)'),ps.PROVED),
               ('released_credit',dict(file=s,context='',function='reallocate',expression='deallocate (ptr , old , budget)'),ps.STATED_NOT_PROVED),
               ('released_credit',dict(file='src/boxed.rs',context="AllocationGuard < '_ >",function='drop',expression=''),ps.STATED_NOT_PROVED),
               ('reallocation_credit',dict(file=s,context='',function='reallocate',expression=''),ps.STATED_NOT_PROVED)]
        for contract,site,expected in cases:
            self.assertEqual(ps.disposition(contract,verified,None,site),expected,(contract,site))
            self.assertEqual(ps.disposition(contract,verified-{ps.ROW_BASIS_TARGET},None,site),ps.STATED_NOT_PROVED)
        self.assertEqual(ps.check_row_bases(ROOT,[(s_,c) for c,s_,_ in cases],verified)['released_credit'],{'direct-source':2})
        # deallocate without its verus_spec (or without verus_verify) is refused.
        source=(ROOT/'src/storage.rs').read_text()
        spec='#[cfg_attr(verus_keep_ghost, verus_spec(\n    requires budget.charged_by('
        verify='#[cfg_attr(verus_keep_ghost, verus_verify)]\n#[cfg_attr(verus_keep_ghost, verus_spec(\n    requires budget.charged_by('
        for name,old,new,message in [('no verus_spec',spec,'#[cfg_attr(verus_keep_ghost, verus_spec_removed(\n    requires budget.charged_by(','no verus_spec'),
                                     ('no verus_verify',verify,'#[cfg_attr(verus_keep_ghost, verus_spec(\n    requires budget.charged_by(','not verus_verify')]:
            self.assertEqual(source.count(old),1,name)
            with tempfile.TemporaryDirectory() as tmp:
                root=self.tree(tmp,self.source)
                (root/'src/storage.rs').write_text(source.replace(old,new))
                with self.assertRaisesRegex(AssertionError,message,msg=name):ps.check_row_bases(root)

    def test_budget_numeric_bases(self):
        ps=self.ps
        self.assertEqual(ps.check_verified_callers(ROOT),{'reserved':'verified-caller','reserve':'verified-caller',
            'release':'verified-caller','commit':ps.PINNED_DROP,'cancel':ps.PINNED_DROP})
        for name in ('reserved','reserve','release'):
            self.assertEqual(ps.premise(name)['basis'],'verified-caller')
            self.assertEqual(ps.disposition(name,{name}),ps.PROVED)
        for name in ('commit','cancel'):
            self.assertEqual(ps.disposition(name,{name,ps.ROW_BASIS_TARGET}),ps.PINNED_DROP)
            self.assertEqual(ps.disposition(name,{name}),ps.STATED_NOT_PROVED)
        from verify_wrapping_memory import FAMILIES, coverage
        census=[dict(file=f,context=c,function=fn,kind='modular_call',expression='')
                for (f,c,fn),(n,_) in FAMILIES.items() for _ in range(n)]
        premises={r['site']['function']:r['premise'] for r in coverage(census) if r['site']['file']=='src/budget_numeric.rs'}
        self.assertEqual(premises,{'pending':'established','reserve':'established','retire':'established','credit':ps.PINNED_DROP})

    def test_each_defect_is_refused(self):
        ps=self.ps
        reserve_spec='    #[inline]\n    #[cfg_attr(verus_keep_ghost, verus_spec(r =>\n        requires self.wf(old(g)@), old(token)@.is_none(),'
        self.assertEqual(self.source.count(reserve_spec),1)
        defects={
            # A new product call of a pinned function from an unverified function.
            'new caller':(self.source.replace('    pub const fn limit(&self) -> usize {\n        self.limit',
                          '    pub const fn limit(&self) -> usize {\n        budget_numeric::retire(self.limit, 0)'),'caller set changed'),
            # The verified caller loses its specification.
            'no verus_spec':(self.source.replace(reserve_spec,'    #[inline]\n    #[cfg_attr(verus_keep_ghost, verus_spec_removed(r =>\n        requires self.wf(old(g)@), old(token)@.is_none(),'),'no verus_spec'),
            # A changed Drop body (the pin check refuses it).
            'changed Drop':(self.source.replace('                self.bytes,\n            ),\n            #[cfg(verus_keep_ghost)]\n            &mut Tracked::assume_new(),',
                            '                self.bytes + 1,\n            ),\n            #[cfg(verus_keep_ghost)]\n            &mut Tracked::assume_new(),'),'pinned Drop'),
        }
        for name,(text,message) in defects.items():
            self.assertNotEqual(text,self.source,name)
            with tempfile.TemporaryDirectory() as tmp:
                root=self.tree(tmp,text)
                for check in (ps.check_verified_callers,ps.check_row_bases):
                    if name=='new caller' and check is ps.check_row_bases:continue
                    with self.assertRaisesRegex(AssertionError,message,msg=(name,check.__name__)):check(root)
        # A call outside src/budget.rs.
        with tempfile.TemporaryDirectory() as tmp:
            root=self.tree(tmp,self.source)
            (root/'src/other.rs').write_text('fn f() { crate::budget_numeric::credit(1, 2); }\n')
            with self.assertRaisesRegex(AssertionError,'outside src/budget.rs'):ps.check_verified_callers(root)
        # A verified-caller contract whose callee gains a pinned caller is refused.
        from unittest.mock import patch
        callers={**ps.BUDGET_NUMERIC_CALLERS,'retire':{('MemoryBudget','release'):'verified',('Reservation','drop'):'pinned'}}
        with patch.dict(ps.BUDGET_NUMERIC_CALLERS,callers):
            with self.assertRaisesRegex(AssertionError,'caller set changed'):ps.check_verified_callers(ROOT)
        with patch.dict(ps.BUDGET_NUMERIC_CONTRACTS,{'release':('credit','verified-caller')}):
            with self.assertRaisesRegex(AssertionError,'not verified'):ps.check_verified_callers(ROOT)
        # A row basis on a contract that is not stated by default is refused.
        with patch.dict(ps.ROW_BASES,{'reserved':{('src/budget.rs','MemoryBudget','reserved'):'direct-source'}}):
            with self.assertRaisesRegex(AssertionError,'default to stated'):ps.check_row_bases(ROOT)
        # A pinned-drop-model row on a function that is not a pinned Drop body is refused.
        with patch.dict(ps.ROW_BASES,{'ledger_cancel':{('src/budget.rs','Charge','retain'):ps.PINNED_DROP}}):
            with self.assertRaisesRegex(AssertionError,'unpinned Drop row'):ps.check_row_bases(ROOT)

    def test_certificate_reports_the_new_basis_separately(self):
        ps=self.ps
        self.assertIn(ps.PINNED_DROP,ps.DISPOSITIONS)
        self.assertIn(ps.PINNED_DROP,ps.NAMED_BASES)
        self.assertNotEqual(ps.PINNED_DROP,ps.PROVED)
        text=(ROOT/'scripts/source_certificate.py').read_text()
        self.assertIn('disposition(contract,verified,closure,site)',text)
        self.assertIn('open_source=counts[UNPROVED]+counts[STATED_NOT_PROVED]',text)


class VecLocalPremiseTests(unittest.TestCase):
    """Issue #16, Vec and Box local premises: each basis assignment is refused under its controls."""
    CLOSED = {'Buffer': dict(closed=True), 'Vec': dict(closed=True), 'BinaryHeap': dict(closed=True),
              'ScratchBuf': dict(closed=True), 'Scratch': dict(closed=True), 'IntoIter': dict(closed=True),
              'VecDeque': dict(closed=True), 'Capacity': dict(closed=True)}

    def copy(self, tmp):
        shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
        shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
        shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
        return Path(tmp)

    def edit(self, root, file, old, new):
        path = root / file
        text = path.read_text()
        self.assertEqual(text.count(old), 1, (file, old))
        path.write_text(text.replace(old, new))

    def test_restated_vec_contracts_are_exactly_the_invariant_inside_vec(self):
        from premise_status import INSTANTIATED, STATED_NOT_PROVED, check_instantiated, disposition
        closed = self.CLOSED
        memory = 'tools/memory-proof/wrapping-memory.verus.rs'
        heads = {'checked_index_before_access': 'fn checked_index_before_access(index: usize, len: usize, cap: usize, limit: usize, size: usize) -> (r: bool)\n',
                 'removal_before_moves': 'fn removal_before_moves(len: usize, cap: usize, limit: usize, size: usize, index: usize) -> (r: bool)\n',
                 'swap_remove_before_moves': 'fn swap_remove_before_moves(len: usize, cap: usize, limit: usize, size: usize, index: usize) -> (r: bool)\n',
                 'spare_view_before_slice': 'fn spare_view_before_slice(len: usize, cap: usize, limit: usize, size: usize) -> (count: usize)\n',
                 'owned_resize_in_owner': 'fn owned_resize_in_owner(len: usize, cap: usize, limit: usize, size: usize, target: usize,\n'
                                          '                         storage_accepts: bool, fail_at: usize) -> (r: (bool, usize))\n',
                 'clone_within_owner': 'fn clone_within_owner(len: usize, cap: usize, limit: usize, size: usize, start: usize, end: usize,\n'
                                       '                      storage_accepts: bool, fail_at: usize) -> (r: (bool, usize))\n',
                 'owned_iterator_constructor': 'fn owned_iterator_constructor(len: usize, cap: usize, limit: usize, size: usize)\n'}
        clause = '    requires len <= cap <= limit, byte_valid(cap, size),\n'
        for contract, head in heads.items():
            self.assertEqual(disposition(contract, {contract}, closed), INSTANTIATED)
            with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                disposition(contract, {contract}, {**closed, 'Vec': dict(closed=False)})
            # The earlier, weaker text and a stronger one are both refused.
            for changed in ('    requires len <= cap, byte_valid(cap, size),\n', '    requires len <= cap <= limit,\n',
                            '    requires len <= cap <= limit, byte_valid(cap, size), len > 0,\n'):
                with self.subTest(contract=contract, changed=changed), tempfile.TemporaryDirectory() as tmp:
                    root = self.copy(tmp)
                    self.edit(root, memory, head + clause, head + changed)
                    with self.assertRaisesRegex(AssertionError, 'not exactly the owner invariant'):
                        check_instantiated(root, closed)
        with tempfile.TemporaryDirectory() as tmp:
            root = self.copy(tmp)
            self.edit(root, 'tools/memory-proof/owner-state.verus.rs',
                      'fn owner_bulk_commit(s:OwnerState,size:usize,additional:usize,accepted:bool)\n    ->(r:Option<OwnerState>)\n    requires owner_valid(s,size),',
                      'fn owner_bulk_commit(s:OwnerState,size:usize,additional:usize,accepted:bool)\n    ->(r:Option<OwnerState>)\n    requires owner_valid(s,size),additional>0,')
            with self.assertRaisesRegex(AssertionError, 'not exactly the owner invariant'):
                check_instantiated(root, closed)
        # Buffer::append: exactly the Buffer invariant (no limit), rows inside Buffer<T, P>.
        self.assertEqual(disposition('buffer_append', {'buffer_append'}, closed), INSTANTIATED)
        with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
            disposition('buffer_append', {'buffer_append'}, {**closed, 'Buffer': dict(closed=False)})
        head = 'fn buffer_append(len:usize,cap:usize,size:usize,count:usize,accepted:bool)\n    ->(r:Option<(usize,usize)>)\n'
        for changed in ('    requires len<=cap,\n', '    requires len<=cap,byte_valid(cap,size),count<=cap-len,\n'):
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as tmp:
                root = self.copy(tmp)
                self.edit(root, 'tools/memory-proof/operation-closure.verus.rs', head + '    requires len<=cap,byte_valid(cap,size),\n', head + changed)
                with self.assertRaisesRegex(AssertionError, 'not exactly the owner invariant'):
                    check_instantiated(root, closed)
        buffer = dict(file='src/boxed/buffer.rs', function='append', context='Buffer < T , P >')
        check_instantiated(ROOT, closed, [(buffer, 'buffer_append')])
        for other in (dict(buffer, file='src/vec.rs'), dict(buffer, context='Vec < T , P , L >'), dict(buffer, context='Buffer < u8 , P >')):
            with self.assertRaisesRegex(AssertionError, 'outside a function of the owner'):
                check_instantiated(ROOT, closed, [(other, 'buffer_append')])
        # The iterator constructor: the rows of Vec::into_iter only, not the iterator's own methods
        # and not the Box slice iterator.
        into_iter = dict(file='src/vec/ownership.rs', function='into_iter', context='Vec < T , P , L >')
        check_instantiated(ROOT, closed, [(into_iter, 'owned_iterator_constructor')])
        for other in (dict(into_iter, function='next', context='IntoIter < T , P , L >'),
                      dict(file='src/boxed/slice.rs', function='into_iter', context='Box < [T] , P >')):
            with self.assertRaisesRegex(AssertionError, 'outside a function of the owner'):
                check_instantiated(ROOT, closed, [(other, 'owned_iterator_constructor')])
        # The methods of the Vec iterator: exactly the pair invariant, rows inside vec::IntoIter<T, P, L>,
        # and only while the pair owner IntoIter is closed.
        self.assertEqual(disposition('owned_iterator_cursor', {'owned_iterator_cursor'}, closed), INSTANTIATED)
        for closure in ({**closed, 'IntoIter': dict(closed=False)}, {k: v for k, v in closed.items() if k != 'IntoIter'}):
            with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                disposition('owned_iterator_cursor', {'owned_iterator_cursor'}, closure)
        head = 'fn owned_iterator_cursor(front: usize, back: usize, cap: usize, size: usize, reverse: bool)\n'
        for changed in ('    requires front <= back, byte_valid(cap, size),\n', '    requires front <= back <= cap,\n',
                        '    requires front <= back <= cap, byte_valid(cap, size), front < back,\n'):
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as tmp:
                root = self.copy(tmp)
                self.edit(root, memory, head + '    requires front <= back <= cap, byte_valid(cap, size),\n', head + changed)
                with self.assertRaisesRegex(AssertionError, 'not exactly the owner invariant'):
                    check_instantiated(root, closed)
        step = dict(file='src/vec/ownership.rs', function='next', context='IntoIter < T , P , L >')
        check_instantiated(ROOT, closed, [(step, 'owned_iterator_cursor')])
        for other in (dict(step, file='src/boxed/slice.rs', context='IntoIter < T , P >'), dict(step, file='src/boxed/slice.rs'),
                      dict(step, file='src/vec/edit.rs', context="Drain < '_ , T , P , L >"), dict(step, context='Vec < T , P , L >')):
            with self.assertRaisesRegex(AssertionError, 'outside a function of the owner'):
                check_instantiated(ROOT, closed, [(other, 'owned_iterator_cursor')])
        # Rows: inside Vec<T, P, L> only. The release in the local guard of Drop for Vec, the
        # dispatch row of src/clone.rs and a Vec<u8> row are refused under these contracts.
        inside = dict(file='src/vec.rs', function='as_slice', context='Vec < T , P , L >')
        check_instantiated(ROOT, closed, [(inside, 'checked_index_before_access'), (inside, 'owner_bulk_commit')])
        for site, contract in ((dict(file='src/vec.rs', function='drop', context="Allocation < '_ >"), 'checked_index_before_access'),
                               (dict(file='src/clone.rs', function='try_extend_vec', context=''), 'owner_bulk_commit'),
                               (dict(inside, context='Vec < u8 , P , L >'), 'spare_view_before_slice'),
                               (dict(inside, file='src/boxed/slice.rs'), 'removal_before_moves')):
            with self.assertRaisesRegex(AssertionError, 'outside a function of the owner'):
                check_instantiated(ROOT, closed, [(site, contract)])
        # What the split leaves behind stays stated.
        for contract in ('owner_storage_release', 'commit_reserved_owner', 'clone_within_operation', 'owned_resize_operation'):
            self.assertEqual(disposition(contract, {contract}, closed), STATED_NOT_PROVED)

    def test_iterator_pair_owner_is_closed_with_every_field_use_mapped(self):
        import owner_closure
        result = owner_closure.report(ROOT, ROOT / 'target/verification/test-owner-closure')
        pair = result['IntoIter']
        self.assertTrue(pair['closed'] and pair['pair_of'] == 'Vec' and result['Vec']['closed'])
        self.assertEqual(pair['counts'], {'harness': 4, 'read': 19})
        self.assertEqual(sorted((s['kind'], s['function'], s['expression']) for s in pair['sites'] if s['disposition'] == 'harness'),
                         [('constructor', 'into_iter', 'IntoIter{owner,span}'), ('swap', 'try_clone_from', 'mem::swap(self,&mutreplacement)'),
                          ('use', 'next', 'self.span.next()'), ('use', 'next_back', 'self.span.next_back()')])
        # A read is only one of the pinned getter and copy forms.
        self.assertEqual({s['expression'] for s in pair['sites'] if s['disposition'] == 'read'},
                         {'self.span.front()', 'self.span.len()', 'self.owner.ptr.as_ptr()', 'self.owner.policy.try_clone()',
                          'self.owner.limit'})
        # A cursor step mapped as a read, a harness that is not registered, and a stale entry are refused.
        row = owner_closure.PAIRS['IntoIter']
        key = ('use', 'next', 'self.span.next()', 1)
        with self.assertRaisesRegex(AssertionError, 'not in a group'):
            owner_closure.report(ROOT, ROOT / 'target/verification/test-owner-closure',
                                 pairs={'IntoIter': {**row, 'sites': {**row['sites'], key: owner_closure.h('vec::ownership::panic_proofs::closure_missing')}}})
        with self.assertRaisesRegex(AssertionError, 'pair entry without a site'):
            owner_closure.report(ROOT, ROOT / 'target/verification/test-owner-closure',
                                 pairs={'IntoIter': {**row, 'sites': {**row['sites'], ('use', 'next', 'self.span.clear()', 1): owner_closure.pr('x')}}})
        with self.assertRaisesRegex(AssertionError, 'only a field use can be a read'):
            owner_closure.report(ROOT, ROOT / 'target/verification/test-owner-closure',
                                 pairs={'IntoIter': {**row, 'sites': {**row['sites'], ('constructor', 'into_iter', 'IntoIter{owner,span}', 1): owner_closure.pr('x')}}})
        # A harness that does not take its iterator or owner from a pinned helper is not evidence.
        opened = owner_closure.report(ROOT, ROOT / 'target/verification/test-owner-closure', pairs={'IntoIter': {
            **row, 'sites': {**row['sites'], key: owner_closure.h('vec::ownership::panic_proofs::closure_iter_default_establishes_the_pair_invariant')}}})
        self.assertFalse(opened['IntoIter']['closed'])

    def test_two_owner_contracts_compare_the_invariant_once_per_owner(self):
        # Owner decision of 2026-12-08 (question 1).
        import premise_status
        from premise_status import INSTANTIATED, check_instantiated, disposition, expected_requires
        closed = self.CLOSED
        model = 'tools/memory-proof/owner-state.verus.rs'
        texts = {'append_owner': ('destination', 'source'), 'exchanged_owners': ('a', 'b')}
        for contract, (first, second) in texts.items():
            self.assertEqual(expected_requires(contract), f'owner_valid({first},size),owner_valid({second},size),')
            self.assertEqual(disposition(contract, {contract}, closed), INSTANTIATED)
            with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                disposition(contract, {contract}, {**closed, 'Vec': dict(closed=False)})
            old = f'    requires owner_valid({first},size),owner_valid({second},size),\n'
            # One of the two invariants weakened or missing, a third conjunct, and one owner stated twice.
            for changed in (f'    requires owner_valid({first},size),{second}.len<={second}.cap,\n',
                            f'    requires {first}.len<={first}.cap<={first}.limit,owner_valid({second},size),\n',
                            f'    requires owner_valid({first},size),\n', f'    requires owner_valid({second},size),\n',
                            f'    requires owner_valid({first},size),owner_valid({second},size),{first}.len>0,\n',
                            f'    requires owner_valid({first},size),owner_valid({first},size),\n'):
                with self.subTest(contract=contract, changed=changed), tempfile.TemporaryDirectory() as tmp:
                    root = self.copy(tmp)
                    self.edit(root, model, old, changed)
                    with self.assertRaisesRegex(AssertionError, 'not exactly the owner invariant'):
                        check_instantiated(root, closed)
        row = premise_status.INSTANTIATED_KANI['append_owner']
        for words in ([dict(s='destination'), dict(s='destination')], [dict(s='destination'), dict(s='source'), dict(s='other')], []):
            with patch.dict(premise_status.INSTANTIATED_KANI, {'append_owner': {**row, 'words': words}}):
                with self.assertRaisesRegex(AssertionError, 'repeated or too many owners'):
                    check_instantiated(ROOT, closed)
        inside = dict(file='src/vec.rs', function='try_append', context='Vec < T , P , L >')
        check_instantiated(ROOT, closed, [(inside, 'append_owner'), (dict(inside, function='try_reuse_larger_buffer'), 'exchanged_owners')])
        for other in (dict(inside, file='src/collections/binary_heap.rs', context='BinaryHeap < T , P , L >'), dict(inside, context='Vec < u8 , P , L >')):
            with self.assertRaisesRegex(AssertionError, 'outside a function of the owner'):
                check_instantiated(ROOT, closed, [(other, 'append_owner')])

    def test_call_requires_beside_the_vec_invariant_is_exact(self):
        # Applied by precedent on 2026-12-08 (question 2): the rule text and buffer_collect.
        import premise_status
        from premise_status import INSTANTIATED, STATED_NOT_PROVED, check_instantiated, disposition
        closed = self.CLOSED
        loops = 'tools/memory-proof/edit-loops.verus.rs'
        closure = 'tools/memory-proof/operation-closure.verus.rs'
        cases = {
            'initialized_operation': (closure, '    requires owner_valid(s,size),forall|i:usize| call_requires(*cb,(i,)),\n',
                                      ('    requires s.len<=s.cap,forall|i:usize| call_requires(*cb,(i,)),\n',
                                       '    requires owner_valid(s,size),forall|i:usize| call_requires(*cb,(i,)),target<=s.limit,\n',
                                       '    requires owner_valid(s,size),\n')),
            'complete_splice': (closure, '    requires owner_valid(original,size),forall|i:usize| call_requires(*cb,(i,)),\n        forall|i:usize| call_requires(*alloc,(i,)),\n    ensures match r {Some((ok,s))',
                                ('    requires owner_valid(original,size),forall|i:usize| call_requires(*cb,(i,)),\n        forall|i:usize| call_requires(*alloc,(i,)),start<=end,\n    ensures match r {Some((ok,s))',
                                 '    requires forall|i:usize| call_requires(*cb,(i,)),\n        forall|i:usize| call_requires(*alloc,(i,)),\n    ensures match r {Some((ok,s))')),
            'retained_in_owner': (loops, '    len: usize, cap: usize, limit: usize, size: usize, cb: F) -> (r: (bool, usize))\n    requires len <= cap <= limit, byte_valid(cap, size),\n        forall|i: usize| call_requires(cb, (i,)),\n',
                                  ('    len: usize, cap: usize, limit: usize, size: usize, cb: F) -> (r: (bool, usize))\n    requires len <= cap, byte_valid(cap, size),\n        forall|i: usize| call_requires(cb, (i,)),\n',
                                   '    len: usize, cap: usize, limit: usize, size: usize, cb: F) -> (r: (bool, usize))\n    requires len <= cap <= limit, byte_valid(cap, size), len > 0,\n        forall|i: usize| call_requires(cb, (i,)),\n')),
            'dedup_in_owner': (loops, '    requires len <= cap <= limit, byte_valid(cap, size),\n        forall|i: usize,j: usize| call_requires(cb, (i,j)),\n',
                               ('    requires len <= cap, byte_valid(cap, size),\n        forall|i: usize,j: usize| call_requires(cb, (i,j)),\n',
                                '    requires len <= cap <= limit, byte_valid(cap, size),\n        forall|i: usize,j: usize| call_requires(cb, (i,j)), len > 1,\n')),
        }
        for contract, (file, old, changes) in cases.items():
            self.assertEqual(disposition(contract, {contract}, closed), INSTANTIATED)
            with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                disposition(contract, {contract}, {**closed, 'Vec': dict(closed=False)})
            for changed in changes:
                with self.subTest(contract=contract, changed=changed), tempfile.TemporaryDirectory() as tmp:
                    root = self.copy(tmp)
                    self.edit(root, file, old, changed)
                    with self.assertRaisesRegex(AssertionError, 'not exactly the owner invariant'):
                        check_instantiated(root, closed)
        # Only a call_requires of a callback may be listed beside the invariant.
        row = premise_status.INSTANTIATED_KANI['retained_in_owner']
        for conjunct in ('len>0', 'forall|i:usize|i<len', 'forall|i:usize|call_requires(cb,(i,))&&len>0'):
            with patch.dict(premise_status.INSTANTIATED_KANI, {'retained_in_owner': {**row, 'callbacks': (conjunct,)}}):
                with self.assertRaisesRegex(AssertionError, 'not a call_requires of a callback'):
                    check_instantiated(ROOT, closed)
        inside = dict(file='src/vec/edit.rs', function='try_dedup_by', context='Vec < T , P , L >')
        check_instantiated(ROOT, closed, [(inside, 'dedup_in_owner'), (dict(inside, function='try_retain_mut'), 'retained_in_owner'),
                                          (dict(inside, file='src/vec.rs', function='try_resize_with_init'), 'initialized_operation'),
                                          (dict(inside, function='try_splice'), 'complete_splice')])
        # The two driver rows of compact_one are not in Vec<T, P, L>: they stay on dedup_loop, stated.
        driver = dict(file='src/vec/compaction_driver.rs', function='compact_one', context='')
        with self.assertRaisesRegex(AssertionError, 'outside a function of the owner'):
            check_instantiated(ROOT, closed, [(driver, 'dedup_in_owner')])
        for contract in ('dedup_loop', 'retained_loop', 'extend_operation', 'buffer_span'):
            self.assertEqual(disposition(contract, {contract}, closed), STATED_NOT_PROVED)
        text = (ROOT / 'scripts/caller_bindings.py').read_text()
        self.assertEqual(text.count("bindings.append(dict(site=row,contract=proof('dedup_loop'),role='direct-admitted-cursor-step'))"), 1)

    def test_harness_contract_needs_an_admissible_registered_closure_harness(self):
        # Owner decision of 2026-12-08 (question 3): one control per condition.
        import owner_closure
        import premise_status
        from premise_status import INSTANTIATED, STATED_NOT_PROVED, check_instantiated, disposition
        closed = self.CLOSED
        names = ('kani:suffix_guard_restores_every_admitted_original_length', 'kani:within_capacity_push_preserves_every_numeric_owner')
        for contract in names:
            self.assertEqual(disposition(contract, {contract}, closed), INSTANTIATED)
            with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                disposition(contract, {contract}, {**closed, 'Vec': dict(closed=False)})
            with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                check_instantiated(ROOT, {**closed, 'Vec': dict(closed=False)})
            # (c) not registered in a certificate group.
            groups = owner_closure.harness_groups()
            groups.pop(premise_status.INSTANTIATED_KANI[contract]['harness'])
            with self.assertRaisesRegex(AssertionError, 'not in a group that the certificate runs'):
                check_instantiated(ROOT, closed, groups=groups)
        proof = 'src/vec/cursor_proofs.rs'
        fixture = '    let mut owner = closure_owner::<(), _, _>(Unmetered, LengthLimit::new(kani::any()));\n'
        for old, new, message in (
                # (a) the owner not from the pinned fixture helper: the earlier numeric fixture, and a literal.
                (fixture, '    let mut owner = super::query_proofs::numeric_unit_owner(kani::any(), kani::any(), LengthLimit::new(kani::any()));\n',
                 'builds an owner outside the fixture helpers'),
                (fixture, '    let mut owner = Vec::<()>::with_limit(kani::any());\n', 'takes no owner from a fixture helper'),
                ('    let mut owner = closure_owner::<(), _, _>(Unmetered, policy);\n',
                 '    let mut owner = unsafe { Vec::<(), _, _>::from_raw_parts(NonNull::dangling(), 0, usize::MAX, Unmetered, policy) };\n',
                 'builds an owner outside the fixture helpers'),
                # (b) an extra assumption, as the harness had before it was restated.
                (fixture, fixture + '    kani::assume(original <= owner.len());\n', 'assumes more than a fixture helper'),
                ('    let pointer = owner.as_slice().as_ptr();\n    match owner.push_within_capacity(()) {',
                 '    kani::assume(owner.len() < owner.capacity());\n    let pointer = owner.as_slice().as_ptr();\n    match owner.push_within_capacity(()) {',
                 'assumes more than a fixture helper'),
                # A store to an owner word by the harness narrows the state like an assumption.
                (fixture, fixture + '    owner.len = Checked::new(0);\n', 'stores to an owner word itself')):
            with self.subTest(message=message, new=new), tempfile.TemporaryDirectory() as tmp:
                root = self.copy(tmp)
                self.edit(root, proof, old, new)
                with self.assertRaisesRegex(AssertionError, 'harness contract is not admissible.*' + message):
                    check_instantiated(root, closed)
        # The contract name is the harness, and the fixture is the owner's own.
        row = premise_status.INSTANTIATED_KANI[names[0]]
        with patch.dict(premise_status.INSTANTIATED_KANI, {names[0]: {**row, 'harness': premise_status.INSTANTIATED_KANI[names[1]]['harness']}}):
            with self.assertRaisesRegex(AssertionError, 'harness contract of another harness'):
                check_instantiated(ROOT, closed)
        with patch.dict(premise_status.INSTANTIATED_KANI, {names[0]: {**row, 'owner': 'Buffer'}}):
            with self.assertRaisesRegex(AssertionError, 'fixture of another owner'):
                check_instantiated(ROOT, closed)
        # (d) rows: inside a function of the owner only. The guard of Vec<u8>::try_write_fmt and the
        # staging rows of a free function are not, and stay stated under other contracts.
        guard = dict(file='src/vec.rs', function='try_resize_with_init', context='Vec < T , P , L >')
        check_instantiated(ROOT, closed, [(guard, names[0]), (dict(guard, file='src/vec/convenience.rs', function='push_within_capacity'), names[1])])
        for other in (dict(guard, file='src/vec/convenience.rs', function='try_write_fmt', context='Vec < u8 , P , L >'),
                      dict(guard, file='src/vec/edit.rs', function='stage_push', context=''), dict(guard, file='src/deque.rs')):
            with self.assertRaisesRegex(AssertionError, 'outside a function of the owner'):
                check_instantiated(ROOT, closed, [(other, names[0])])
        self.assertEqual(disposition('kani:staging_push_preserves_every_admitted_word_owner',
                                     {'kani:staging_push_preserves_every_admitted_word_owner'}, closed), STATED_NOT_PROVED)
        text = (ROOT / 'scripts/caller_bindings.py').read_text()
        self.assertEqual(text.count("contract='extend_operation' if fn=='try_write_fmt' else 'kani:suffix_guard_restores_every_admitted_original_length'"), 1)

    def test_split_rows_are_routed_by_the_binding_script(self):
        from caller_bindings import WRITES
        self.assertEqual({key: WRITES[key][0] for key in (('src/vec.rs', 'try_extend_copy'), ('src/vec.rs', 'try_extend_cloned'),
                                                           ('src/vec/convenience.rs', 'try_extend_from_within'),
                                                           ('src/vec/convenience.rs', 'try_resize_owned'),
                                                           ('src/vec.rs', 'resize_storage'), ('src/vec.rs', 'try_push'),
                                                           ('src/vec.rs', 'grow_for_push'), ('src/boxed/buffer.rs', 'append'),
                                                           ('src/vec/ownership.rs', 'into_iter'))},
                         {('src/vec.rs', 'try_extend_copy'): 'owner_bulk_commit', ('src/vec.rs', 'try_extend_cloned'): 'owner_bulk_commit',
                          ('src/vec/convenience.rs', 'try_extend_from_within'): 'clone_within_owner',
                          ('src/vec/convenience.rs', 'try_resize_owned'): 'owned_resize_in_owner',
                          ('src/vec.rs', 'resize_storage'): 'resized_owner', ('src/vec.rs', 'try_push'): 'push_growth_caller',
                          ('src/vec.rs', 'grow_for_push'): 'push_growth_caller', ('src/boxed/buffer.rs', 'append'): 'buffer_append',
                          ('src/vec/ownership.rs', 'into_iter'): 'owned_iterator_constructor'})
        text = (ROOT / 'scripts/caller_bindings.py').read_text()
        self.assertEqual(text.count("contract='owned_iterator_constructor' if 'owner' in actual else 'cursor_before_read'"), 1)
        self.assertEqual(text.count("elif f=='src/vec.rs' and fn=='drop' and compact(row['context']).startswith('Allocation'):contract='owner_storage_release'"), 1)
        self.assertEqual(text.count("contract=proof('commit_reserved_owner'),role='safe-bulk-clone-dispatch'"), 1)
        self.assertEqual(text.count("assert compact(row['context']).startswith('IntoIter<T,'),('unbound iterator method',row)\n            contract='owned_iterator_cursor'"), 1)
        self.assertEqual(text.count("elif f=='src/boxed/slice.rs' and fn in ('next','next_back','drop','as_slice','as_mut_slice'):contract='cursor_before_read'"), 1)

    def test_vec_capacity_contracts_take_rule_a_and_each_unsound_case_is_refused(self):
        import local_acceptance as la
        import owner_closure
        from premise_status import INSTANTIATED_LOCAL, disposition
        closed = self.CLOSED
        vec = {n for n, row in la.CONTRACTS.items() if row.get('area') == 'vec'}
        self.assertEqual(vec, {'resized_owner', 'push_growth_caller'})
        accepted = la.check(ROOT, closed)
        for contract in vec:
            self.assertEqual(la.owners(la.CONTRACTS[contract]), ('Vec',))
            self.assertEqual(accepted[contract], [la.VEC_INSTANTIATIONS])
            self.assertEqual(disposition(contract, {contract}, closed), INSTANTIATED_LOCAL)
            with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
                disposition(contract, {contract}, {**closed, 'Vec': dict(closed=False)})
            with self.assertRaisesRegex(AssertionError, 'not verified'):
                la.check(ROOT, closed, verified=set(la.CONTRACTS) - {contract} | set(la.ENTRIES))
        with self.assertRaisesRegex(AssertionError, 'owner is not closed'):
            la.check(ROOT, {**closed, 'Vec': dict(closed=False)})
        model = la.VEC_MODEL
        # (1) A conjunct without a discharge, and a listed local fact that is missing.
        for old, new in (('    requires owner_valid(s,size),s.len<=capacity<=s.limit,byte_valid(capacity,size),',
                          '    requires owner_valid(s,size),s.len<=capacity<=s.limit,byte_valid(capacity,size),capacity>0,'),
                         ('    requires owner_valid(s,size),s.len<=capacity<=s.limit,byte_valid(capacity,size),',
                          '    requires owner_valid(s,size),s.len<=capacity<=s.limit,'),
                         ('    requires len<=cap<=limit,byte_valid(cap,size),\n    ensures match r {Some(next)=>owner_valid(next,size) && next.len==len',
                          '    requires len<=cap<=limit,byte_valid(cap,size),len>0,\n    ensures match r {Some(next)=>owner_valid(next,size) && next.len==len'),
                         ('    requires len<=cap<=limit,byte_valid(cap,size),\n    ensures match r {Some(next)=>owner_valid(next,size) && next.len==len',
                          '    requires len<=cap<=limit,\n    ensures match r {Some(next)=>owner_valid(next,size) && next.len==len')):
            with self.subTest(new=new), tempfile.TemporaryDirectory() as tmp:
                root = self.copy(tmp)
                self.edit(root, model, old, new)
                with self.assertRaisesRegex(AssertionError, 'undischarged or missing local fact'):
                    la.check(root, closed)
        # ... and the owner invariant removed from resized_owner.
        with tempfile.TemporaryDirectory() as tmp:
            root = self.copy(tmp)
            self.edit(root, model, '    requires owner_valid(s,size),s.len<=capacity<=s.limit,', '    requires s.len<=capacity<=s.limit,')
            with self.assertRaisesRegex(AssertionError, 'does not have the owner invariant'):
                la.check(root, closed)
        # (2) The discharge harness out of its group, its stub weakened, a stub attribute
        # removed or added, a caller no longer run, an added assumption.
        for name in ('resize_callers_establish_the_local_facts', 'push_establishes_the_local_facts'):
            groups = owner_closure.harness_groups()
            groups.pop(la.VH + name)
            with self.assertRaisesRegex(AssertionError, 'not in a group'):
                la.check(ROOT, closed, groups=groups)
        proof = la.VEC_PROOF
        for old, new, message in [
                ('            assert!(owner.len.get() <= cap && cap <= owner.limit.max_len());\n', '            assert!(cap <= owner.limit.max_len());\n',
                 'precondition stub changed'),
                ('            assert!(crate::layout::array::<T>(cap).is_ok());\n            Err(Error::Capacity)', '            Err(Error::Capacity)',
                 'precondition stub changed'),
                ('            assert!(len <= cap.get() && cap.get() <= max_len);\n', '            assert!(len <= cap.get());\n',
                 'precondition stub changed'),
                ('        #[kani::stub(crate::vec::Vec::resize_storage, resize_storage_precondition)]\n', '', 'does not stub the row callee'),
                ('        #[kani::stub(crate::vec::grow_for_push, grow_for_push_precondition)]\n',
                 '        #[kani::stub(crate::vec::grow_for_push, grow_for_push_precondition)]\n        #[kani::stub(crate::storage::allocate, allocate)]\n',
                 'does not stub the row callee'),
                ('                _ => owner.try_shrink_to(kani::any()),', '                _ => Ok(()),', 'does not run the product function'),
                ('                let result = owner.try_push(value);', '                let result: Result<(), ()> = Err(());',
                 'does not run the product function'),
                ('            let cap = owner.capacity();\n            let result = match kani::any::<u8>() {',
                 '            let cap = owner.capacity();\n            kani::assume(cap > 0);\n            let result = match kani::any::<u8>() {',
                 'not admissible')]:
            with self.subTest(old=old), tempfile.TemporaryDirectory() as tmp:
                root = self.copy(tmp)
                self.edit(root, proof, old, new)
                with self.assertRaisesRegex(AssertionError, message):
                    la.check(root, closed)
        # (3) A new product call of a stubbed callee, in any file of the module.
        for file, old, new in (('src/vec.rs', '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n        self.try_shrink_to(self.len.get())',
                                '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n        self.resize_storage(self.len.get())'),
                               ('src/vec/convenience.rs', '        self.try_push(value)?;', '        self.grow_to(index, false).map_err(|error| Rejected { value: unreachable!(), error })?;'),
                               ('src/vec/edit.rs', 'fn stage_push<', 'fn stage_grow<T>(p: &mut NonNull<T>, c: &mut crate::capacity::Capacity<T>) {\n'
                                '    let _ = unsafe { super::grow_for_push(p, c, 0, 0, crate::budget::Accounting::Unmetered) };\n}\nfn stage_push<')):
            with self.subTest(file=file), tempfile.TemporaryDirectory() as tmp:
                root = self.copy(tmp)
                self.edit(root, file, old, new)
                with self.assertRaisesRegex(AssertionError, 'Vec call table changed'):
                    la.check(root, closed)
        # ... and a callee whose caller the harness does not enter.
        with patch.dict(la.VEC_ENTRIES, {'resize_storage': ('grow', 'reserve_length')}):
            with self.assertRaisesRegex(AssertionError, 'not run by the harness'):
                la.check(ROOT, closed)
        with patch.dict(la.VEC_ENTRIES, {'resize_storage': ('grow', 'try_shrink_to')}):
            with self.assertRaisesRegex(AssertionError, 'not run by the harness'):
                la.check(ROOT, closed)
        # (4) Rows: inside the pinned functions only.
        good = [(dict(file='src/vec.rs', function='resize_storage', context='Vec < T , P , L >', expression='self.cap = capacity'), 'resized_owner'),
                (dict(file='src/vec.rs', function='grow_to', context='Vec < T , P , L >', expression='self.resize_storage(cap)'), 'resized_owner'),
                (dict(file='src/vec.rs', function='grow_for_push', context='', expression='*cap = capacity'), 'push_growth_caller'),
                (dict(file='src/vec.rs', function='try_push', context='Vec < T , P , L >', expression='self.cap = cap'), 'push_growth_caller')]
        la.check(ROOT, closed, good)
        for site, contract in ((dict(good[0][0], function='try_reserve'), 'resized_owner'),
                               (dict(good[1][0], expression='self.cap = capacity'), 'resized_owner'),
                               (dict(good[0][0], file='src/deque.rs'), 'resized_owner'),
                               (dict(good[2][0], function='stage_push'), 'push_growth_caller'),
                               (dict(good[3][0], context='VecDeque < T , P , L >'), 'push_growth_caller')):
            with self.assertRaisesRegex(AssertionError, 'outside its pinned functions'):
                la.check(ROOT, closed, [(site, contract)])

    def test_vec_raw_parts_literal_is_the_public_unsafe_item(self):
        import premise_status
        from premise_status import TRUSTED, check_instantiated, check_trusted, disposition
        closed = self.CLOSED
        self.assertEqual(disposition('raw_parts_owner', {'raw_parts_owner'}, closed), TRUSTED)
        self.assertNotEqual(disposition('raw_parts_owner', set(), closed), TRUSTED)
        # The library calls of Vec::from_raw_parts are sites of the Vec closure: not closed, no basis.
        for closure in (None, {**closed, 'Vec': dict(closed=False)}):
            with self.assertRaisesRegex(AssertionError, 'library callers are sites of an owner that is not closed'):
                disposition('raw_parts_owner', {'raw_parts_owner'}, closure)
        with patch.dict(premise_status.INSTANTIATED_KANI, {}, clear=True), patch.dict(premise_status._LOCAL_ROWS, {}, clear=True):
            with self.assertRaisesRegex(AssertionError, 'library callers are sites of an owner that is not closed'):
                check_instantiated(ROOT, {**closed, 'Vec': dict(closed=False)})
        site = dict(file='src/vec/ownership.rs', function='from_raw_parts', context='Vec < T , P , L >')
        check_trusted(ROOT, [(site, 'raw_parts_owner')])
        for other in (dict(site, function='try_from_std_in'), dict(site, file='src/vec.rs'), dict(site, context='IntoIter < T , P , L >'),
                      dict(file='src/deque.rs', function='into_vec', context='VecDeque < T , P , L >')):
            with self.assertRaisesRegex(AssertionError, 'outside its public unsafe fn'):
                check_trusted(ROOT, [(other, 'raw_parts_owner')])
        model = 'tools/memory-proof/owner-state.verus.rs'
        old = '    requires vec_raw_parts_contract(len,cap,limit,size),\n'
        for changed in ('    requires vec_raw_parts_contract(len,cap,limit,size),len>0,\n',
                        '    requires len<=cap,vec_raw_parts_contract(len,cap,limit,size),\n',
                        '    requires len<=cap<=limit,byte_valid(cap,size),\n'):
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as tmp:
                root = self.copy(tmp)
                self.edit(root, model, old, changed)
                with self.assertRaisesRegex(AssertionError, 'not exactly its item'):
                    check_trusted(root)
        for file, old, new, message in (
                (model, '    len<=cap && cap<=limit && byte_valid(cap,size)\n}', '    len<=cap && cap<=limit\n}', 'spec changed'),
                ('src/vec/ownership.rs', '    pub unsafe fn from_raw_parts(', '    pub(crate) unsafe fn from_raw_parts(', 'not the public unsafe fn'),
                ('src/vec/ownership.rs', '    /// valid array layout, len <= capacity <= limit.\n', '    /// valid array layout.\n',
                 'does not state the trusted requirement'),
                ('src/vec/ownership.rs', '    /// # Safety\n    /// Unique globally allocated storage', '    /// Unique globally allocated storage',
                 'does not state the trusted requirement')):
            with self.subTest(message=message), tempfile.TemporaryDirectory() as tmp:
                root = self.copy(tmp)
                self.edit(root, file, old, new)
                with self.assertRaisesRegex(AssertionError, message):
                    check_trusted(root)


class BTreeLocalTests(unittest.TestCase):
    """Issue #16 unit 3: the connection of node-local Kani steps to the Verus tree model."""
    def test_connection_holds_and_every_text_defect_is_refused(self):
        import btree_local
        report = btree_local.check(ROOT)
        self.assertEqual([row['statement'] for row in report['statements']], ['split', 'insert', 'root-link', 'merge-leaves', 'steal-left-leaves', 'steal-right-leaves', 'move-suffix', 'remove-leaf', 'link'])
        self.assertEqual([row['refines'] for row in report['statements'][3:]], ['merge_refines', 'steal_left_refines', 'steal_right_refines', 'move_suffix_refines', 'remove_leaf_refines', 'link_refines'])
        self.assertEqual(report['pins'], btree_local.PINS)
        self.assertEqual(sorted(report['open']), ['merge-internal', 'steal-left-internal', 'steal-right-internal'])
        self.assertTrue(all('out-of-memory' in text or 'not run' in text for text in report['open'].values()))
        self.assertFalse(set(btree_local.OPEN) & set(btree_local.STATEMENTS))
        controls = btree_local.text_controls(ROOT)
        self.assertEqual([row['name'] for row in controls],
                         ['statement-file-changed', 'harness-assertion-dropped', 'harness-assumption-added',
                          'model-hypothesis-widened', 'model-reads-another-statement-file', 'product-kernel-changed',
                          'projected-body-changed', 'projected-search-body-changed', 'projected-entry-body-changed',
                          'projected-split-off-body-changed', 'projected-clone-body-changed', 'projected-fix-body-changed',
                          'projected-bulk-start-changed', 'projected-append-start-changed',
                          'projected-remove-at-body-changed', 'projected-packed-border-body-changed',
                          'projected-cursor-last-body-changed', 'projected-cursor-next-body-changed',
                          'projected-extract-if-body-changed', 'projected-range-state-body-changed',
                          'projected-borrow-take-body-changed', 'projected-advance-owned-body-changed',
                          'projected-borrow-remaining-body-changed',
                          'projected-new-in-body-changed', 'projected-root-view-body-changed',
                          'projected-ordered-body-changed',
                          'projected-iter-next-body-changed',
                          'projected-iter-next-back-body-changed',
                          'projected-itermut-next-body-changed',
                          'projected-itermut-next-back-body-changed',
                          'projected-range-next-body-changed',
                          'projected-range-next-back-body-changed',
                          'projected-rangemut-next-body-changed',
                          'projected-rangemut-next-back-body-changed',
                          'projected-iter-clone-body-changed',
                          'projected-iter-default-body-changed',
                          'projected-itermut-default-body-changed',
                          'projected-itermut-fmt-body-changed',
                          'projected-rangemut-fmt-body-changed',
                          'projected-valuesmut-fmt-body-changed',
                          'projected-take-with-body-changed',
                          'projected-get-body-changed',
                          'projected-get-key-value-body-changed',
                          'projected-get-mut-body-changed',
                          'projected-occupied-key-body-changed',
                          'projected-occupied-get-body-changed',
                          'projected-occupied-get-mut-body-changed',
                          'projected-occupied-into-mut-body-changed',
                          'projected-range-clone-body-changed',
                          'projected-range-size-hint-body-changed',
                          'projected-range-mut-size-hint-body-changed',
                          'projected-range-default-body-changed',
                          'projected-range-mut-default-body-changed',
                          'projected-node-len-body-changed',
                          'projected-traversal-requested-node-body-changed',
                          'projected-fixed-open-leaf-body-changed',
                          'projected-allocated-bytes-body-changed',
                          'projected-pool-retire-body-changed',
                          'projected-pool-next-body-changed',
                          'projected-first-key-value-body-changed',
                          'projected-last-key-value-body-changed',
                          'projected-clear-body-changed',
                          'projected-destroy-body-changed',
                          'projected-node-guard-drain-body-changed',
                          'projected-node-guard-drop-body-changed',
                          'sample-stubs-another-function', 'contract-stub-on-an-unlisted-sample'])
        self.assertTrue(all(row['refused'] for row in controls))

    def test_a_statement_without_its_refinement_lemma_is_refused(self):
        import btree_local
        statements = {**btree_local.STATEMENTS,
                      'split': {**btree_local.STATEMENTS['split'], 'requires': 'spec_node_ok(left,internal)'}}
        with self.assertRaisesRegex(AssertionError, 'model lemma hypothesis is not exactly the statement'):
            btree_local.check(ROOT, btree_local.PINS, statements)
        statements = {**btree_local.STATEMENTS,
                      'insert': {**btree_local.STATEMENTS['insert'], 'assumes': []}}
        with self.assertRaisesRegex(AssertionError, 'harness assumptions changed'):
            btree_local.check(ROOT, btree_local.PINS, statements)

    def test_btree_local_grants_no_basis_by_itself(self):
        # The bases come only from the row checker's grant tokens (owner decisions of
        # 2026-12-09): without them every B-tree contract stays stated.
        import btree_local
        from premise_status import DISPOSITIONS, LOCAL_INDUCTION, SAMPLED_PROJECTION, STATED_NOT_PROVED, disposition, premise
        self.assertIn(LOCAL_INDUCTION, DISPOSITIONS)
        self.assertIn(SAMPLED_PROJECTION, DISPOSITIONS)
        site = dict(file='src/collections/btree_map/node.rs', line=1, kind='call', function='split', context='')
        for name in ('btree_actual_insert', 'btree_actual_split', 'btree_commit_split_caller', 'btree_edge_index'):
            self.assertEqual(premise(name)['status'], 'stated-not-proved')
            self.assertEqual(disposition(name, {name}, site=site), STATED_NOT_PROVED)
        import inspect
        self.assertNotIn('premise_status', inspect.getsource(btree_local))

class BTreeCampaignTests(unittest.TestCase):
    """Issue #16 unit 3: the prepared exhaustive campaign and the samples of the internal-children forms."""
    def test_case_range_is_exact_and_a_missing_case_is_refused(self):
        import btree_campaign
        listed = btree_campaign.cases()
        self.assertEqual(btree_campaign.check_cases(listed), 3388)
        with self.assertRaisesRegex(AssertionError, 'case list is not the range'):
            btree_campaign.check_cases(listed[:100] + listed[101:])
        with self.assertRaisesRegex(AssertionError, 'a case is listed twice'):
            btree_campaign.check_cases(listed + listed[:1])
        changed = dict(listed[0], right=listed[0]['right'] + 1)
        with self.assertRaisesRegex(AssertionError, 'case words changed'):
            btree_campaign.check_cases([changed] + listed[1:])

    def test_samples_are_admitted_cases_and_the_range_text_is_pinned(self):
        import btree_local
        self.assertEqual(len(btree_local.SAMPLES), 7)
        for kind, index, left, right in btree_local.SAMPLES.values():
            self.assertTrue(btree_local.case_admitted(kind, index, left, right))
        facts = (btree_local.ROOT / btree_local.FACTS).read_text()
        self.assertTrue(btree_local.strip(btree_local.item(facts, 'pub fn case_admitted(')).endswith(
            '{' + btree_local.CASE_RANGE + '}'))
        self.assertFalse(btree_local.case_admitted(0, 0, 5, 6))
        self.assertTrue(btree_local.case_admitted(0, 0, 5, 5))
        self.assertTrue(btree_local.case_admitted(1, 10, 11, 0))

    def test_outcomes_and_summary_never_count_a_failure_as_a_pass(self):
        import btree_campaign
        ok = 'VERIFICATION:- SUCCESSFUL\n ** 1 of 2 cover properties satisfied\nComplete - 1 successfully verified harnesses, 0 failures, 1 total.'
        self.assertEqual(btree_campaign.outcome(0, ok, False), 'pass')
        self.assertEqual(btree_campaign.outcome(0, ok.replace('1 of 2', '0 of 2'), False), 'tool-error')
        self.assertEqual(btree_campaign.outcome(0, ok, True), 'timeout')
        self.assertEqual(btree_campaign.outcome(1, 'CBMC appears to have run out of memory', False), 'out-of-memory')
        self.assertEqual(btree_campaign.outcome(1, 'VERIFICATION:- FAILED', False), 'fail')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'r.jsonl'
            first = btree_campaign.cases()[0]
            path.write_text(json.dumps(dict(first, outcome='pass', source='other')) + '\n')
            report = btree_campaign.summary([path], 'current')
            self.assertEqual(report['passed'], 0)
            self.assertFalse(report['complete'])
            self.assertEqual(report['other']['stale source'], 1)


class BTreeRowMapTests(unittest.TestCase):
    """Issue #16 unit 3: the mapping of the stated B-tree rows covers exactly the stated contracts."""
    def test_mapping_covers_the_stated_contracts_and_refuses_gaps(self):
        import btree_rowmap
        rows = [(name, 'stated-not-proved') for name in btree_rowmap.MAP] + [('btree_initial_state', 'established')]
        report = btree_rowmap.check(rows)
        # 53, plus the three contracts split from btree_cursor_state (coordinator acceptance of 2026-12-18).
        self.assertEqual(report['contracts'], 56)
        with self.assertRaisesRegex(AssertionError, 'mapping does not cover'):
            btree_rowmap.check(rows + [('btree_unknown_caller', 'stated-not-proved')])
        with self.assertRaisesRegex(AssertionError, 'mapping does not cover'):
            btree_rowmap.check(rows[1:])
        statuses = {row['status'] for row in btree_rowmap.MAP.values()}
        self.assertLessEqual(statuses, {'candidate', 'needs-map-word', 'needs-model', 'needs-local-step', 'needs-callers',
                                        'needs-projection'})

    def test_every_listed_theorem_is_in_the_model_and_every_blocker_is_missing(self):
        import copy
        import btree_rowmap
        rows = [(name, 'stated-not-proved') for name in btree_rowmap.MAP]
        known = btree_rowmap.model_theorems()
        for name, row in btree_rowmap.MAP.items():
            for kind, items in row['blockers'].items():
                self.assertEqual(len(items), sum(1 for m in row['missing'] if m.split(': ')[0] in
                                                 {'projection': 'new projection', 'local_step': 'local step',
                                                  'model': 'model'}[kind] and m.split(': ', 1)[1] in items), name)
            if row['status'] == 'candidate':
                continue
            self.assertTrue(row['missing'], name)
        broken = copy.deepcopy(btree_rowmap.MAP)
        broken['btree_clone_caller']['theorem'] = 'clone_words, a_theorem_not_in_the_model'
        saved = btree_rowmap.MAP
        try:
            btree_rowmap.MAP = broken
            with self.assertRaisesRegex(AssertionError, 'theorem not in the model'):
                btree_rowmap.check(rows)
        finally:
            btree_rowmap.MAP = saved
        self.assertIn('clone_words', known)


class BTreeMapWordTests(unittest.TestCase):
    """Issue #16 unit 3, item 5 option (a): the map-word closure of BTreeMap (model-theorem)."""
    def test_every_word_store_has_an_entry_and_other_structs_grant_nothing(self):
        import owner_closure
        result = owner_closure.map_word_report(ROOT, ROOT / 'target/verification/test-map-words')
        self.assertEqual(result['counts'], {'model-theorem': 49, 'not-owner-word': 5})
        self.assertTrue(result['closed'])
        self.assertTrue(all(s['grants'] == 'nothing' for s in result['sites'] if s['disposition'] == 'not-owner-word'))
        self.assertTrue(all(s['basis_note'] == 'map words by model projection'
                            for s in result['sites'] if s['disposition'] == 'model-theorem'))
        # BTreeMap is not an instantiated-kani owner.
        self.assertNotIn('BTreeMap', owner_closure.OWNERS)

    def test_a_missing_entry_or_a_changed_theorem_pin_is_refused(self):
        import owner_closure
        table = dict(owner_closure.BTREE_SITES)
        table.popitem()
        with self.assertRaisesRegex(AssertionError, 'site without an entry'):
            owner_closure.map_word_report(ROOT, ROOT / 'target/verification/test-map-words', table=table)
        pins = dict(owner_closure.MAP_THEOREM_PINS, insert_height_below='0' * 64)
        with patch.dict(owner_closure.MAP_THEOREM_PINS, pins):
            with self.assertRaisesRegex(AssertionError, 'theorem statement changed'):
                owner_closure.map_word_report(ROOT, ROOT / 'target/verification/test-map-words')


class BTreeRowCheckTests(unittest.TestCase):
    """Issue #16 unit 3: the per-row checker moves no row and grants nothing without a counting receipt."""
    def test_without_a_receipt_no_row_would_move(self):
        import btree_rowcheck
        result = btree_rowcheck.evaluate(local_receipt=None, samples_receipt=None, map_words=dict(closed=False))
        self.assertEqual(result['moved'], 0)
        self.assertEqual(result['would_move']['rows'], 0)
        self.assertIn('no receipt', result['contracts']['btree_actual_split']['reasons'])
        sampled = result['contracts']['btree_actual_merge']
        self.assertEqual(sampled['candidate_basis'], btree_rowcheck.SAMPLED)
        self.assertTrue(any(label.startswith('sampled; campaign ') for label in sampled['labels']))


    def test_only_granted_btree_contracts_take_a_btree_basis(self):
        # Owner decisions of 2026-12-09: the two B-tree bases come only from a row-checker
        # grant token, only on B-tree sites, and only with the checker controls detected.
        import btree_bindings
        import btree_rowcheck as rc
        import premise_status as ps
        self.assertIn(ps.LOCAL_INDUCTION, ps.NAMED_BASES)
        self.assertIn(ps.SAMPLED_PROJECTION, ps.NAMED_BASES)
        _, bindings = btree_bindings.check()
        verified = {rc.CONTROLS_CHECKED, rc.GRANT + 'btree_actual_split:' + rc.LOCAL}
        import collections
        granted = collections.Counter()
        for b in bindings:
            got = rc.basis(b['contract'], b['site'], verified)
            if got:
                granted[(b['contract'], got)] += 1
        self.assertEqual(dict(granted), {('btree_actual_split', rc.LOCAL): 2})
        site = next(b['site'] for b in bindings if b['contract'] == 'btree_actual_split')
        self.assertIsNone(rc.basis('btree_actual_split', site, verified - {rc.CONTROLS_CHECKED}))
        self.assertIsNone(rc.basis('btree_actual_split', dict(site, file='src/vec.rs'), verified))

    def test_a_row_must_lie_inside_a_pinned_body_not_beside_a_namesake(self):
        # A pinned body is located by its anchor and head, so a function of the same name in
        # another impl of the same file is not a projected body unless it is pinned under its own
        # anchor; the checker refuses a row there by line, not by name. Pool::next, beside the
        # pinned PlanningStream::next, is pinned under the Pool anchor since retire_chain
        # (2026-12-20); each `next` lies in its own span.
        import btree_bindings
        import btree_rowcheck as rc
        spans = rc.projected_spans(ROOT)
        names = rc.projected_functions()
        _, bindings = btree_bindings.check()
        bulk = 'src/collections/btree_map/bulk.rs'
        nexts = {b['site']['context'].split(' ')[0]: b['site'] for b in bindings
                 if b['site']['file'] == bulk and b['site']['function'] == 'next'}
        self.assertIn((bulk, 'next'), names)
        self.assertTrue(rc.inside_projected(spans, bulk, nexts['PlanningStream']['line']))
        self.assertTrue(rc.inside_projected(spans, bulk, nexts['Pool']['line']))
        own = [[s for s in spans[bulk] if s[0] <= nexts[k]['line'] <= s[1]] for k in ('PlanningStream', 'Pool')]
        self.assertTrue(own[0] and own[1] and not set(own[0]) & set(own[1]))
        self.assertFalse(rc.inside_projected(spans, bulk, None))

    def test_the_node_view_builders_are_pinned(self):
        # View model (part H): root_view and NodeView::child are the only builders of a
        # NodeView, and no code writes a field of one. A new builder or field write fails here.
        import re
        root = Path(__file__).resolve().parents[1]
        files = {str(f.relative_to(root)): f.read_text() for f in (root / 'src').rglob('*.rs')}
        named = sorted(name for name, text in files.items() if 'NodeView' in text)
        self.assertEqual(named, ['src/collections/btree_map.rs', 'src/collections/btree_map/view.rs'])
        self.assertEqual(sum(len(re.findall(r'\broot_view\s*\(', t)) for t in files.values()), 1)
        lib = files['src/collections/btree_map.rs']
        self.assertEqual(lib.count('NodeView'), 2)
        self.assertEqual(lib.count('view::NodeView {'), 1)
        view = files['src/collections/btree_map/view.rs']
        head = "impl<'a, K, V> NodeView<'a, K, V> {"
        self.assertEqual(view.count(head), 1)
        body = view[view.index(head):view.index('\n}\n', view.index(head))]
        self.assertEqual(body.count('Self {'), 1)
        self.assertNotIn('&mut self', body)
        self.assertIsNone(re.search(r'\.(node|height|marker)\s*=[^=]', body))
        outside = view.replace(body, '')
        self.assertIsNone(re.search(r'NodeView\s*\{\s*node', outside))
        self.assertEqual(view.count('NodeView'), 6)

    def test_the_node_view_builder_closure_is_enforced_by_the_checker(self):
        # Coordinator decision of 2026-12-18: the "only builders" claim of the view rows comes from
        # the scanner inventory inside the checker run, not from the text test above alone.
        import btree_rowcheck
        import btree_rowmap
        import owner_closure
        flagged = sorted(c for c, r in btree_rowmap.MAP.items() if r.get('view_builders'))
        self.assertEqual(flagged, ['btree_view_child_caller', 'btree_view_index'])
        out = ROOT / 'target/verification/test-view-builders'
        words = owner_closure.map_word_report(ROOT, out / 'map-words')
        report = owner_closure.view_builder_report(ROOT, out, words)
        self.assertTrue(report['closed'], report['reasons'])
        self.assertEqual(set(map(tuple, report['builders'])), owner_closure.VIEW_BUILDERS)
        self.assertFalse(owner_closure.view_builder_report(ROOT, out, None)['closed'])
        for got in (None, dict(closed=False, reasons=['x'])):
            result = btree_rowcheck.evaluate(local_receipt=None, samples_receipt=None, map_words=words,
                                             view_builders=got)
            for contract in flagged:
                reasons = result['contracts'][contract]['reasons']
                self.assertTrue(any('NodeView builder' in r for r in reasons), reasons)

    def test_the_iterator_state_closure_is_enforced_by_the_checker(self):
        # Coordinator decision of 2026-12-19 (A-iterator (a), (c)): the iterator states and the occupied
        # entry are built and changed only inside pinned bodies, by the scanner inventory in the checker
        # run; the four contracts that already rest on it are flagged.
        import btree_rowcheck
        import btree_rowmap
        import owner_closure
        flagged = sorted(c for c, r in btree_rowmap.MAP.items() if r.get('iter_states'))
        self.assertEqual(flagged, ['btree_actual_drop_skip', 'btree_actual_leaf_edge',
                                   'btree_borrow_interval_caller', 'btree_borrow_remaining_caller',
                                   'btree_borrow_take_caller', 'btree_cursor', 'btree_cursor_literals',
                                   'btree_cursor_step_caller', 'btree_descend_caller', 'btree_found_slot_caller',
                                   'btree_retire_chain_caller', 'btree_state_take_caller'])
        out = ROOT / 'target/verification/test-iter-states'
        words = owner_closure.map_word_report(ROOT, out / 'map-words')
        report = owner_closure.iter_state_report(ROOT, out, words)
        self.assertTrue(report['closed'], report['reasons'])
        self.assertEqual(sorted({b[3] for b in report['builders']}),
                         sorted(owner_closure.ITER_STATE_STRUCTS))
        for got in (None, dict(closed=False, reasons=['x'])):
            result = btree_rowcheck.evaluate(local_receipt=None, samples_receipt=None, map_words=words,
                                             iter_states=got)
            for contract in flagged:
                reasons = result['contracts'][contract]['reasons']
                self.assertTrue(any('iterator-state builder closure' in r or 'iterator states' in r
                                    for r in reasons), reasons)

    def test_a_range_wrapper_field_leaves_its_wrapper_only_inside_a_pinned_body(self):
        # Coordinator decision of 2026-12-20, option (ii): tuple field 0 of Range/RangeMut is enforced by
        # the scanner in the checker run; an unpinned `.0` on an interval state is refused.
        import btree_rowcheck as rc
        import owner_closure as oc
        spans = rc.projected_spans(ROOT)
        pinned = lambda f, line: rc.inside_projected(spans, f, line)
        reasons, resolved = oc.range_wrapper_report(ROOT, pinned)
        self.assertEqual(reasons, [])
        self.assertTrue(any('local bound to Cleanup' in why for _, why in resolved))
        self.assertTrue(any('every definition returns a tuple' in why for _, why in resolved))
        work = Path(tempfile.mkdtemp(prefix='range-wrapper-', dir=ROOT / 'target/verification'))
        try:
            shutil.copytree(ROOT / 'src', work / 'src')
            path = work / 'src/collections/btree_map.rs'
            anchor = "    pub fn root_view(&self) -> Option<view::NodeView<'_, K, V>> {\n"
            text = path.read_text()
            self.assertEqual(text.count(anchor), 1)
            path.write_text(text.replace(anchor, '    fn probe(&self) -> Option<(&K, &V)>\n    where\n        K: Ord,\n'
                                         '    {\n        let mut r = self.try_range::<K, _>(..).ok()?;\n'
                                         '        r.0.next()\n    }\n' + anchor))
            spans = rc.projected_spans(work)
            reasons, _ = oc.range_wrapper_report(work, lambda f, line: rc.inside_projected(spans, f, line))
            self.assertTrue(any('btree_map.rs' in r and 'r.0' in r for r in reasons), reasons)
        finally:
            shutil.rmtree(work)

    def test_every_use_of_a_bytes_entry_lies_in_a_pinned_body(self):
        # Group A, bytes: every use of `allocated_bytes` is found by the scanner and must lie inside a
        # pinned projected body; an unpinned call elsewhere in the module is found and lies outside.
        import btree_rowcheck as rc
        import btree_rowmap
        self.assertEqual(btree_rowmap.MAP['btree_bytes_caller']['entries'], ['allocated_bytes'])
        spans = rc.projected_spans(ROOT)
        uses = rc.entry_calls(ROOT, ['allocated_bytes'])['allocated_bytes']
        self.assertEqual(len(uses), 2)
        self.assertTrue(all(rc.inside_projected(spans, f, line) for f, line in uses))
        work = Path(tempfile.mkdtemp(prefix='bytes-entry-', dir=ROOT / 'target/verification'))
        try:
            shutil.copytree(ROOT / 'src', work / 'src')
            path = work / 'src/collections/btree_map/bulk.rs'
            anchor = '        let (mut left, mut right) = (PlanningStream::new(self), PlanningStream::new(other));\n'
            text = path.read_text()
            self.assertEqual(text.count(anchor), 1)
            path.write_text(text.replace(anchor, anchor + '        if let Some(n) = other.root {\n'
                                         '            let _ = unsafe { Self::allocated_bytes(n, 0) };\n        }\n'))
            spans = rc.projected_spans(work)
            uses = rc.entry_calls(work, ['allocated_bytes'])['allocated_bytes']
            self.assertEqual(len(uses), 3)
            self.assertEqual(sum(not rc.inside_projected(spans, f, line) for f, line in uses), 1)
        finally:
            shutil.rmtree(work)

    def test_every_use_of_a_destroy_entry_lies_in_a_pinned_body(self):
        # Group C (owner decision of 2026-12-21): `destroy` is called only from `clear` and `drain`,
        # `drain` only from the NodeGuard drop (and its Cleanup), and a NodeGuard is built only in
        # `destroy` and `clone_node`; type positions (`NodeGuard<'_, ..>`) are not constructions.
        import btree_rowcheck as rc
        import btree_rowmap
        names = ['destroy', 'drain', 'NodeGuard {']
        for contract in ('btree_destroy_caller', 'btree_drain_caller'):
            self.assertEqual(btree_rowmap.MAP[contract]['entries'], names)
        spans = rc.projected_spans(ROOT)
        uses = rc.entry_calls(ROOT, names)
        self.assertEqual({name: sorted((f.rsplit('/', 1)[1], line) for f, line in uses[name]) for name in names},
                         {'destroy': [('btree_map.rs', 89), ('node.rs', 501)],
                          'drain': [('node.rs', 520), ('node.rs', 526)],
                          'NodeGuard {': [('node.rs', 539), ('operations.rs', 437)]})
        self.assertTrue(all(rc.inside_projected(spans, f, line) for name in names for f, line in uses[name]))

    def test_every_use_of_a_retire_entry_lies_in_a_pinned_body(self):
        # retire_chain: every use of `take_with`, `take_state` and `advance_owned` is found by the
        # scanner and lies inside a pinned projected body (`take_with` only in `Pool::next` among the
        # bulk bodies); an unpinned call elsewhere is found and lies outside.
        import btree_rowcheck as rc
        import btree_rowmap
        names = ['advance_owned', 'take_state', 'take_with']
        for contract in ('btree_retire_chain_caller', 'btree_cursor'):
            self.assertEqual(btree_rowmap.MAP[contract]['entries'], names)
        spans = rc.projected_spans(ROOT)
        uses = rc.entry_calls(ROOT, names)
        self.assertEqual({name: len(uses[name]) for name in names},
                         dict(advance_owned=4, take_state=2, take_with=1))
        self.assertTrue(all(rc.inside_projected(spans, f, line) for name in names for f, line in uses[name]))
        work = Path(tempfile.mkdtemp(prefix='retire-entry-', dir=ROOT / 'target/verification'))
        try:
            shutil.copytree(ROOT / 'src', work / 'src')
            path = work / 'src/collections/btree_map/bulk.rs'
            anchor = '        let (mut left, mut right) = (PlanningStream::new(self), PlanningStream::new(other));\n'
            text = path.read_text()
            self.assertEqual(text.count(anchor), 1)
            path.write_text(text.replace(anchor, anchor + '        let _ = |s: &mut IntoIter<K, V, P>| '
                                         's.take_with(false, |_, _| {});\n'))
            spans = rc.projected_spans(work)
            uses = rc.entry_calls(work, ['take_with'])['take_with']
            self.assertEqual(len(uses), 2)
            self.assertEqual(sum(not rc.inside_projected(spans, f, line) for f, line in uses), 1)
        finally:
            shutil.rmtree(work)

    def test_every_use_of_a_descend_entry_lies_in_a_pinned_body(self):
        # Descend: every use of the descent entries is found by the scanner and lies inside a pinned
        # projected body; `first_key_value` and `last_key_value` are pinned bodies.
        import btree_rowcheck as rc
        import btree_rowmap
        names = ['Cursor::first', 'Cursor::last', 'Self::first', 'Self::last', 'Self::edge']
        self.assertEqual(btree_rowmap.MAP['btree_descend_caller']['entries'],
                         ['advance_owned', 'take_state', 'take_with'] + names)
        self.assertNotIn('pins_needed', {k for k, v in btree_rowmap.MAP['btree_descend_caller'].items() if v})
        self.assertIn(('src/collections/btree_map.rs', 'first_key_value'), rc.projected_functions())
        self.assertIn(('src/collections/btree_map.rs', 'last_key_value'), rc.projected_functions())
        spans = rc.projected_spans(ROOT)
        uses = rc.entry_calls(ROOT, names)
        self.assertEqual({name: len(uses[name]) for name in names},
                         {'Cursor::first': 2, 'Cursor::last': 3, 'Self::first': 1, 'Self::last': 1, 'Self::edge': 6})
        self.assertTrue(all(rc.inside_projected(spans, f, line) for name in names for f, line in uses[name]))

    def test_a_synthetic_twin_stands_in_when_every_same_named_body_is_pinned(self):
        # Natural twins come first: with `NodeGuard::drop` pinned (group C), `Spares::drop` and
        # `ValueDrop::drop` in node.rs are unpinned bodies of the same name. Where a pinned function
        # has no unpinned namesake (`commit_fit`), the controls use a real binding line outside the
        # pinned spans, renamed to the pinned function.
        import btree_bindings
        import btree_rowcheck as rc
        _, bindings = btree_bindings.check()
        spans, names = rc.projected_spans(), rc.projected_functions()
        twins = rc.twin_sites(spans, names, bindings)
        self.assertEqual(sorted((t['file'], t['function'], t['line']) for t in twins),
                         [('src/collections/btree_map/node.rs', 'drop', 458),
                          ('src/collections/btree_map/node.rs', 'drop', 484)])
        for twin in twins:
            self.assertFalse(twin.get('synthetic'))
            self.assertIn((twin['file'], twin['function']), names)
            self.assertFalse(rc.inside_projected(spans, twin['file'], twin['line']))
        only = {('src/collections/btree_map.rs', 'commit_fit')}
        self.assertLessEqual(only, names)
        synthetic = rc.twin_sites(spans, only, bindings)
        self.assertEqual(len(synthetic), 1)
        self.assertTrue(synthetic[0].get('synthetic'))
        self.assertEqual((synthetic[0]['file'], synthetic[0]['function']), ('src/collections/btree_map.rs', 'commit_fit'))
        self.assertFalse(rc.inside_projected(spans, synthetic[0]['file'], synthetic[0]['line']))
        natural = [dict(contract='x', site=dict(file='src/collections/btree_map/bulk.rs', function='next', line=1))]
        self.assertEqual(rc.twin_sites(spans, names, natural), [natural[0]['site']])

    def test_a_map_word_store_is_covered_only_inside_its_pinned_writer(self):
        import btree_rowcheck as rc
        sites = [dict(disposition='model-theorem', function='bulk_push', context='BTreeMap',
                      file='src/collections/btree_map/bulk.rs', line=1)]
        reasons = rc.writer_reasons(set(), rc.projected_functions(), dict(sites=sites))
        self.assertTrue(any('outside its pinned body' in r for r in reasons), reasons)
        reset = [dict(disposition='model-theorem', function='clear', context='BTreeMap', file='x', line=1)]
        self.assertFalse([r for r in rc.writer_reasons(set(), rc.projected_functions(), dict(sites=reset))
                          if 'map word stored' in r])

    def test_the_cursor_state_split_is_pinned(self):
        # Coordinator acceptance of 2026-12-18: the 32 rows of the old btree_cursor_state split by
        # the premise their rows need; every row keeps a contract and the premise text is unchanged.
        import collections
        import btree_bindings
        import premise_status as ps
        _, bindings = btree_bindings.check()
        split = ('btree_auto_trait_owner', 'btree_cursor_literals', 'btree_cursor_state', 'btree_into_iter_handoff')
        got = collections.defaultdict(set)
        for b in bindings:
            if b['contract'] in split:
                got[b['contract']].add((b['site']['file'].split('/')[-1], b['site']['line']))
        self.assertEqual({k: sorted(v) for k, v in got.items()}, {
            'btree_auto_trait_owner': sorted([('btree_map.rs', 41), ('btree_map.rs', 43), ('iter.rs', 612),
                                              ('iter.rs', 614), ('iter.rs', 681), ('iter.rs', 683),
                                              ('iter.rs', 1005), ('iter.rs', 1007), ('entry.rs', 21),
                                              ('entry.rs', 23), ('entry.rs', 25), ('entry.rs', 27),
                                              ('operations.rs', 364), ('operations.rs', 369)]),
            'btree_cursor_literals': sorted([('btree_map.rs', 66), ('iter.rs', 140), ('iter.rs', 141),
                                             ('iter.rs', 149), ('iter.rs', 150), ('iter.rs', 156), ('iter.rs', 157),
                                             ('iter.rs', 859), ('operations.rs', 283), ('operations.rs', 284),
                                             ('operations.rs', 341), ('operations.rs', 342), ('operations.rs', 379),
                                             ('operations.rs', 380)]),
            'btree_cursor_state': sorted([('node.rs', 143), ('node.rs', 145)]),
            'btree_into_iter_handoff': sorted([('iter.rs', 864), ('iter.rs', 870)]),
        })
        self.assertEqual(sum(1 for b in bindings if b['contract'] in split), 32)
        model = (ROOT / 'tools/memory-proof/btree.verus.rs').read_text()
        premise = ('(index:usize,height:usize)\n    requires index<=11,height<usize::BITS,\n'
                   '    ensures index<65536,height<65536,\n'
                   '        (index as u16) as usize==index,(height as u16) as usize==height,\n{}')
        for name in split:
            self.assertEqual(model.count('proof fn ' + name + premise), 1, name)
            self.assertEqual(ps.premise(name)['status'], 'stated-not-proved', name)

    def test_a_held_row_keeps_its_disposition(self):
        # Coordinator decision of 2026-12-18: a row whose block calls node::drop_pair is held
        # back where the certificate disposes of it, although its contract is granted.
        import btree_bindings
        import btree_rowcheck as rc
        import premise_status as ps
        _, bindings = btree_bindings.check()
        tokens = {rc.CONTROLS_CHECKED, rc.GRANT + 'btree_actual_drop_skip:' + rc.LOCAL,
                  rc.GRANT + 'btree_actual_split:' + rc.LOCAL}
        verified = tokens | {'btree_actual_drop_skip', 'btree_actual_split'}
        got = {b['site']['line']: ps.disposition(b['contract'], verified, site=b['site'])
               for b in bindings if b['contract'] == 'btree_actual_drop_skip'}
        self.assertEqual(got[973], ps.STATED_NOT_PROVED)
        self.assertEqual(sorted(v for k, v in got.items() if k != 973), [rc.LOCAL, rc.LOCAL])
        # A synthetic drop_pair call in a row of a granted contract is held as well.
        site = next(b['site'] for b in bindings if b['contract'] == 'btree_actual_split')
        self.assertEqual(ps.disposition('btree_actual_split', verified, site=site), rc.LOCAL)
        synthetic = dict(site, expression=site['expression'] + ' ; node :: drop_pair (n , i)')
        self.assertEqual(ps.disposition('btree_actual_split', verified, site=synthetic), ps.STATED_NOT_PROVED)
        # The certificate count on the B-tree bases leaves the held row out.
        self.assertEqual(sum(rc.certificate_rows(tokens).values()), 2 + 2)


class GroupATrustRowTests(unittest.TestCase):
    """Issue #16, group A of the unassigned rows (applied by precedent on 2026-12-10): the eight rows bound
    to one item of the trust boundary, and a refusal for each pinned condition."""
    PUBLIC = ('init_from_raw_caller', 'init_mark_initialized_caller', 'init_disarm_field_caller')
    CORE = ('copy_slice_trust_caller', 'array_slice_trust_caller', 'local_array_initialize_caller', 'slice_capacity_caller')
    MODEL = 'tools/memory-proof/raw-owner.verus.rs'

    def copy(self, tmp):
        shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
        shutil.copytree(ROOT / 'tools/direct-verus', Path(tmp) / 'tools/direct-verus')
        shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
        return Path(tmp)

    def edit(self, root, file, old, new):
        path = root / file
        text = path.read_text()
        self.assertEqual(text.count(old), 1, (file, old))
        path.write_text(text.replace(old, new))

    def refused(self, file, old, new, message):
        from premise_status import check_trusted
        with self.subTest(file=file, new=new), tempfile.TemporaryDirectory() as tmp:
            root = self.copy(tmp)
            self.edit(root, file, old, new)
            with self.assertRaisesRegex(AssertionError, message):
                check_trusted(root)

    def test_the_eight_rows_take_their_item_only_while_verified(self):
        from premise_status import TRUSTED, UNPROVED, check_trusted, disposition
        items = check_trusted(ROOT)
        for name in self.PUBLIC:
            self.assertEqual(items[name], 'public-unsafe-caller')
        for name in self.CORE:
            self.assertEqual(items[name], 'core-semantics')
        for name in self.PUBLIC + self.CORE:
            self.assertEqual(disposition(name, {name}), TRUSTED)
            self.assertEqual(disposition(name, set()), UNPROVED)

    def test_rows_only_in_the_pinned_function_and_block(self):
        from premise_status import check_trusted
        good = [(dict(file='src/init.rs', function='from_raw', context='InitSlot < T >', expression='unsafe { InitSlot :: new (ptr) }'), 'init_from_raw_caller'),
                (dict(file='src/init.rs', function='mark_initialized', context='InitSlot < T >', expression='self.initialized = true'), 'init_mark_initialized_caller'),
                (dict(file='src/init.rs', function='disarm_field', context='InitSlot < T >', expression='self.initialized = false'), 'init_disarm_field_caller'),
                (dict(file='src/clone.rs', function='try_copy_slice', context='', expression='unsafe { core :: ptr :: copy_nonoverlapping (a, b, n) ; }'), 'copy_slice_trust_caller'),
                (dict(file='src/clone.rs', function='try_copy_slice_from', context='[T ; N]', expression='unsafe { (core :: slice :: from_raw_parts (a, len), x) }'), 'array_slice_trust_caller'),
                (dict(file='src/clone.rs', function='array_from_fn', context='', expression='unsafe { crate :: init :: prefix :: initialize (ptr, N, & mut initialize) }'), 'local_array_initialize_caller'),
                (dict(file='src/capacity.rs', function='for_slice', context='Capacity < T >', expression='count'), 'slice_capacity_caller')]
        check_trusted(ROOT, good)
        (iit, _), (mark, _), _, (copy, _), (array, _), (local, _), (capacity, _) = good
        for site, contract in (
                (dict(iit, function='new'), 'init_from_raw_caller'),
                (dict(mark, function='write'), 'init_mark_initialized_caller'),
                (dict(mark, context='Box < T , P >'), 'init_mark_initialized_caller'),
                (dict(copy, function='try_copy_slice_from', context='[T ; N]'), 'copy_slice_trust_caller'),
                (dict(array, context=''), 'array_slice_trust_caller'),
                (dict(capacity, function='try_new'), 'slice_capacity_caller'),
                (dict(capacity, file='src/vec/ownership.rs'), 'slice_capacity_caller')):
            with self.assertRaisesRegex(AssertionError, 'outside its public unsafe fn'):
                check_trusted(ROOT, [(site, contract)])
        # The other unsafe block of array_from_fn (assume_init) is not the pinned block.
        with self.assertRaisesRegex(AssertionError, 'not the pinned block'):
            check_trusted(ROOT, [(dict(local, expression='unsafe { storage . assume_init () }'), 'local_array_initialize_caller')])

    def test_public_unsafe_contracts_are_exactly_the_documented_clause(self):
        # The one conjunct, its spec, the signature and the # Safety clause.
        self.refused(self.MODEL, '    requires init_slot_raw_contract(a),\n', '    requires init_slot_raw_contract(a),a.cap>0,\n',
                     'not exactly its item')
        self.refused(self.MODEL, '    requires init_slot_written_contract(written),\n', '    requires written,\n', 'not exactly its item')
        self.refused(self.MODEL, '    raw_valid(a) && a.cap==1\n}', '    raw_valid(a)\n}', 'spec changed')
        self.refused('src/init.rs', '    pub unsafe fn from_raw<', '    pub(crate) unsafe fn from_raw<', 'not the public unsafe fn')
        self.refused('src/init.rs', '    pub unsafe fn mark_initialized(', '    pub fn mark_initialized(', 'not the public unsafe fn')
        self.refused('src/init.rs', '    /// The pointer must be aligned, writable storage for T, initially uninitialized.\n',
                     '    /// The pointer must be aligned.\n', 'does not state the trusted requirement')
        self.refused('src/init.rs', "    /// The value's cleanup ownership must have been transferred to its parent.\n",
                     '    /// The value is dropped elsewhere.\n', 'does not state the trusted requirement')
        self.refused('src/init.rs', '    /// All bytes/fields required by T must now be initialized and valid. Ownership\n',
                     '    /// Ownership\n', 'does not state the trusted requirement')

    def test_core_semantics_contracts_pin_the_whole_function(self):
        # A changed product function (the length guard removed, the kernel replaced, the count
        # changed, the local array changed) is refused; so is a changed spec or an added conjunct.
        self.refused('src/clone.rs', '    if source.len() != destination.len() {\n        return Err(Error::Bounds);\n    }\n    // SAFETY: references',
                     '    // SAFETY: references', 'pinned product function changed')
        self.refused('src/clone.rs', 'let len = match geometry::flatten_count(source.len(), destination.len(), N) {',
                     'let len = match geometry::flatten_count(source.len(), source.len(), N) {', 'pinned product function changed')
        self.refused('src/clone.rs', 'let mut storage = core::mem::MaybeUninit::<[T; N]>::uninit();',
                     'let mut storage = core::mem::MaybeUninit::<[T; 1]>::uninit();', 'pinned product function changed')
        self.refused('src/capacity.rs', 'let count = logical_capacity(mem::size_of::<T>(), values.len(), limit);',
                     'let count = logical_capacity(mem::size_of::<T>(), values.len() + 1, limit);', 'pinned product function changed')
        self.refused(self.MODEL, '    requires safe_slice_pair(a,b,la,lb),\n', '    requires safe_slice_pair(a,b,la,lb),la==lb,\n',
                     'not exactly its item')
        self.refused(self.MODEL, '    len as int*size as int<=isize::MAX as int\n}', '    true\n}', 'spec changed')
        # The guard is modelled in the maintained function, not assumed: the solver controls
        # copy_slice_without_length_guard and slice_capacity_without_extent of
        # verify_owner_protocol.py --mutations refuse the model without it.
        text = (ROOT / 'scripts/verify_owner_protocol.py').read_text()
        self.assertEqual(text.count("('copy_slice_without_length_guard',"), 1)
        self.assertEqual(text.count("('slice_capacity_without_extent',"), 1)

    def test_body_pinned_contracts_need_core_semantics_and_a_safe_fn(self):
        import premise_status
        from premise_status import check_trusted
        with patch.dict(premise_status.TRUST_BOUNDARY, {'copy_slice_trust_caller': 'public-unsafe-caller'}):
            with self.assertRaisesRegex(AssertionError, 'body-pinned trust contract of another item'):
                check_trusted(ROOT)
        row = premise_status.TRUST_TEXT['copy_slice_trust_caller']
        unsafe_body = row['body'].replace('pubfntry_copy_slice<', 'pubunsafefntry_copy_slice<')
        with patch.dict(premise_status.TRUST_TEXT, {'copy_slice_trust_caller': {**row, 'body': unsafe_body}}):
            with self.assertRaisesRegex(AssertionError, 'pinned product function changed|of an unsafe fn'):
                check_trusted(ROOT)

    def test_binding_routes_the_eight_rows(self):
        text = (ROOT / 'scripts/caller_bindings.py').read_text()
        # Owner decision 8ade2a6: the other two stores (write, finish) now default to init_slot_owner.
        for line in ("contract={'mark_initialized':'init_mark_initialized_caller','disarm_field':'init_disarm_field_caller'}.get(fn,'init_slot_owner')",
                     "contract='empty_owner' if fn=='empty' else 'slice_capacity_caller' if fn=='for_slice' else 'capacity_bytes'",
                     "assert group=='G05' and compact(row['context']).startswith('[T;N]'),('unbound array slice block',row)",
                     "elif (f,fn)==('src/clone.rs','try_copy_slice'):contract='copy_slice_trust_caller'",
                     "elif (f,fn)==('src/clone.rs','array_from_fn') and 'prefix::initialize(' in compact(row['expression']):",
                     "elif (f,fn)==('src/init.rs','from_raw'):contract='init_from_raw_caller'"):
            self.assertEqual(text.count(line), 1, line)
        # The routing comes before the group branch, so try_copy_slice_from keeps its inventory group G05.
        self.assertLess(text.index("elif (f,fn)==('src/clone.rs','try_copy_slice_from'):"),
                        text.index("elif group in ('G10','G11','G12','G09','G05'):contract='transferred_credit'"))
        import check_unsafe_inventory
        self.assertEqual(check_unsafe_inventory.EXPECTED['G05'], 31)


class PinnedChainTests(unittest.TestCase):
    """Owner decision of 2026-12-17: the four get_unchecked rows of the [T; N] clones take a pinned chain.
    The four controls of the decision, each refused."""

    def copy(self, tmp):
        shutil.copytree(ROOT / 'tools/memory-proof', Path(tmp) / 'tools/memory-proof')
        shutil.copytree(ROOT / 'src', Path(tmp) / 'src')
        return Path(tmp)

    def refused(self, file, old, new, message):
        import pinned_chain
        with self.subTest(file=file, new=new), tempfile.TemporaryDirectory() as tmp:
            root = self.copy(tmp)
            path = root / file
            text = path.read_text()
            self.assertEqual(text.count(old), 1, (file, old))
            path.write_text(text.replace(old, new))
            with self.assertRaisesRegex(AssertionError, message):
                pinned_chain.check(root)

    def test_chain_is_pinned_and_rows_are_reported_apart(self):
        import pinned_chain
        from premise_status import NAMED_BASES, PINNED_CHAIN, PINNED_CHAIN_CHECKED, PROVED, STATED_NOT_PROVED, UNPROVED, disposition
        self.assertEqual(len(pinned_chain.check(ROOT)), 9)
        self.assertNotEqual(PINNED_CHAIN, PROVED)
        self.assertIn(PINNED_CHAIN, NAMED_BASES)
        site = dict(file='src/clone.rs', function='try_clone', context='[T ; N]', expression='unsafe { self.get_unchecked(i) }')
        full = {'pinned_index_chain', PINNED_CHAIN_CHECKED, pinned_chain.TARGET}
        self.assertEqual(disposition('pinned_index_chain', full, None, site), PINNED_CHAIN)
        self.assertEqual(disposition('pinned_index_chain', full - {'pinned_index_chain'}, None, site), UNPROVED)
        for missing in (PINNED_CHAIN_CHECKED, pinned_chain.TARGET):
            self.assertEqual(disposition('pinned_index_chain', full - {missing}, None, site), STATED_NOT_PROVED)
        for function in ('try_clone_into', 'try_clone_in', 'try_clone_into_in'):
            self.assertEqual(disposition('pinned_index_chain', full, None, dict(site, function=function)), PINNED_CHAIN)

    def test_a_changed_body_anywhere_on_the_chain_is_refused(self):
        # One edit per link that keeps the named links but changes the body.
        for file, old, new in (
                ('src/init/driver.rs', '        result?;\n', '        result?;\n        let _ = end;\n'),
                ('src/init/prefix.rs', '    prefix.state = Checked::new(0);\n    Ok(())', '    prefix.state = Checked::new(0);\n    let _ = length;\n    Ok(())'),
                ('src/init/prefix.rs', '    slot.finish().map_err(InitError::Storage)\n}', '    let _ = index;\n    slot.finish().map_err(InitError::Storage)\n}'),
                ('src/init.rs', '        self.initialized = true;\n        Ok(())\n    }\n}', '        self.initialized = true;\n        let _ = N;\n        Ok(())\n    }\n}'),
                ('src/clone.rs', '    Ok(unsafe { storage.assume_init() })', '    let _ = N;\n    Ok(unsafe { storage.assume_init() })'),
                ('src/clone.rs', '            unsafe { self.get_unchecked(i) }.try_clone_into(element)\n        })\n        .map_err(',
                 '            unsafe { self.get_unchecked(i) }.try_clone_into(element)\n        })\n        .map(|value| value)\n        .map_err(')):
            self.refused(file, old, new, 'pinned chain body changed')

    def test_an_index_modified_between_the_driver_and_the_row_is_refused(self):
        for file, old, new in (
                ('src/init/driver.rs', '        let result = step(index);', '        let result = step(index + 1);'),
                ('src/init/prefix.rs', '|index| unsafe {\n        initialize_one(ptr, index, initialize)', '|index| unsafe {\n        initialize_one(ptr, index + 1, initialize)'),
                ('src/init/prefix.rs', '    initialize(index, &mut slot)', '    initialize(index + 1, &mut slot)'),
                ('src/clone.rs', '        slot.write(f(index)?)', '        slot.write(f(index + 1)?)'),
                ('src/clone.rs', '            unsafe { self.get_unchecked(i) }.try_clone()', '            unsafe { self.get_unchecked(i + 1) }.try_clone()'),
                ('src/clone.rs', '            unsafe { self.get_unchecked(i) }.try_clone_into_in(budget, element)', '            unsafe { self.get_unchecked(i + 1) }.try_clone_into_in(budget, element)')):
            self.refused(file, old, new, 'pinned chain (link|body) changed')

    def test_a_start_other_than_zero_or_another_length_is_refused(self):
        self.refused('src/init/prefix.rs', '        state: Checked::new(0),', '        state: Checked::new(1),', 'pinned chain link changed')
        self.refused('src/init/prefix.rs', 'super::driver::run(&mut prefix.state, length,', 'super::driver::run(&mut prefix.state, length + 1,',
                     'pinned chain link changed')
        self.refused('src/init.rs', 'prefix::initialize(self.ptr.cast::<T>(), N, &mut initialize)', 'prefix::initialize(self.ptr.cast::<T>(), N + 1, &mut initialize)',
                     'pinned chain link changed')
        self.refused('src/clone.rs', 'crate::init::prefix::initialize(ptr, N, &mut initialize)', 'crate::init::prefix::initialize(ptr, N + 1, &mut initialize)',
                     'pinned chain link changed')
        # The model contract stays requires-free and starts from 0.
        self.refused('tools/memory-proof/raw-owner.verus.rs', 'fn pinned_index_chain(n:usize)\n{', 'fn pinned_index_chain(n:usize)\n    requires n>0,\n{',
                     'pinned chain model changed')
        self.refused('tools/memory-proof/raw-owner.verus.rs', '    let mut state=crate::Checked::new(0usize);\n    let _=crate::init::driver::run(&mut state,n,|index:usize| -> (out:Result<(),()>)\n        requires index<n,',
                     '    let mut state=crate::Checked::new(1usize);\n    let _=crate::init::driver::run(&mut state,n,|index:usize| -> (out:Result<(),()>)\n        requires index<n,',
                     'pinned chain model changed')

    def test_the_form_applied_to_any_other_row_is_refused(self):
        import pinned_chain
        from premise_status import PINNED_CHAIN_CHECKED, STATED_NOT_PROVED, disposition
        full = {'pinned_index_chain', PINNED_CHAIN_CHECKED, pinned_chain.TARGET}
        site = dict(file='src/clone.rs', function='try_clone', context='[T ; N]', expression='unsafe { self.get_unchecked(i) }')
        for other in (dict(site, function='array_from_fn', context=''), dict(site, context='Reverse < T >'), dict(site, file='src/vec.rs'),
                      dict(site, expression='unsafe { storage . assume_init () }'), dict(site, expression='unsafe { self.get_unchecked(i + 1) }')):
            with self.assertRaisesRegex(AssertionError, 'applied to another row'):
                disposition('pinned_index_chain', full, None, other)
        # Another contract never takes the basis through this path.
        self.assertFalse(pinned_chain.row('prefix_storage_connection', site))
        self.assertEqual(disposition('prefix_storage_connection', {'prefix_storage_connection', PINNED_CHAIN_CHECKED, pinned_chain.TARGET}, None, site),
                         STATED_NOT_PROVED)
        text = (ROOT / 'scripts/caller_bindings.py').read_text()
        self.assertEqual(text.count("contract='pinned_index_chain'"), 1)


class FreshAllocationTests(unittest.TestCase):
    """Coordinator acceptance of 2026-12-17 (scripts/fresh_allocation.py): the basis
    instantiated-kani+trust@fresh-allocation at two sites. Each listed control is refused."""
    SLOT = dict(file='src/boxed.rs', function='try_init_in', context='Box < T , P >',
                expression='unsafe { crate :: init :: InitSlot :: new (ptr) }')
    PREFIX = dict(file='src/boxed/slice.rs', function='try_init_slice_in', context='Box < [T] , P >',
                  expression='unsafe { crate :: init :: prefix :: initialize (ptr , len , & mut initialize) }')

    def receipt(self, **change):
        import fresh_allocation as f
        run = dict(harnesses=[f.PART2_HARNESS], exit_code=0, solver_counterexample=False)
        run.update(change.get('run', {}))
        groups = [dict(group=f.PART2_GROUP, kani_extra=change.get('extra', [run])), dict(group=f.LAYOUT_GROUP)]
        controls = [dict(name=n, detected=n not in change.get('missed', ())) for n in f.PART2_CONTROLS]
        return dict(status=change.get('status', 'pass'), groups=change.get('groups', groups), controls=controls)

    def refused_body(self, file, old, new):
        import fresh_allocation
        with self.subTest(file=file, new=new), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / 'src', root / 'src')
            path = root / file
            text = path.read_text()
            self.assertEqual(text.count(old), 1, (file, old))
            path.write_text(text.replace(old, new))
            with self.assertRaisesRegex(AssertionError, 'fresh allocation'):
                fresh_allocation.check(root, self.receipt())

    def test_two_sites_pass_and_are_reported_apart(self):
        import fresh_allocation as f
        from premise_status import (BLOCKING, FRESH_ALLOCATION, FRESH_ALLOCATION_CHECKED, INSTANTIATED_TRUST, NAMED_BASES,
                                    STATED_NOT_PROVED, UNPROVED, disposition, premise)
        self.assertEqual(f.check(ROOT, self.receipt()), ['fresh_allocation_prefix_caller', 'fresh_allocation_slot_caller'])
        self.assertNotEqual(FRESH_ALLOCATION, INSTANTIATED_TRUST)
        self.assertIn(FRESH_ALLOCATION, NAMED_BASES)
        self.assertNotIn(FRESH_ALLOCATION, BLOCKING)
        self.assertIn('exclusivity: pinned body, reviewed, not solver-proved', premise('fresh_allocation_slot_caller')['evidence'])
        for contract, site in (('fresh_allocation_slot_caller', self.SLOT), ('fresh_allocation_prefix_caller', self.PREFIX)):
            full = {contract, FRESH_ALLOCATION_CHECKED}
            self.assertEqual(disposition(contract, full, None, site), FRESH_ALLOCATION)
            self.assertEqual(disposition(contract, {contract}, None, site), STATED_NOT_PROVED)
            self.assertEqual(disposition(contract, {FRESH_ALLOCATION_CHECKED}, None, site), UNPROVED)

    def test_a_third_site_is_refused(self):
        from premise_status import FRESH_ALLOCATION_CHECKED, disposition
        third = dict(self.SLOT, function='try_new_in', expression='unsafe { ptr . as_ptr () . write (value) ; }')
        others = (third, dict(self.PREFIX, function='try_copy_from_slice_in'), dict(self.SLOT, file='src/boxed/owned.rs'),
                  dict(self.SLOT, expression='unsafe { crate :: init :: InitSlot :: new (other) }'))
        for site in others:
            with self.subTest(site=site), self.assertRaisesRegex(AssertionError, 'applied to another row'):
                disposition('fresh_allocation_slot_caller', {'fresh_allocation_slot_caller', FRESH_ALLOCATION_CHECKED}, None, site)
        # The contracts are not interchangeable between the two sites.
        with self.assertRaisesRegex(AssertionError, 'applied to another row'):
            disposition('fresh_allocation_prefix_caller', {'fresh_allocation_prefix_caller', FRESH_ALLOCATION_CHECKED}, None, self.SLOT)

    def test_a_changed_body_is_refused(self):
        for file, old, new in (
                # A write to the pointer before the call.
                ('src/boxed.rs', '        let mut slot = unsafe { crate::init::InitSlot::new(ptr) };',
                 '        unsafe { ptr.as_ptr().write_bytes(0, 1) };\n        let mut slot = unsafe { crate::init::InitSlot::new(ptr) };'),
                ('src/boxed/slice.rs', '        unsafe { crate::init::prefix::initialize(ptr, len, &mut initialize) }?;',
                 '        unsafe { ptr.as_ptr().write_bytes(0, 1) };\n        unsafe { crate::init::prefix::initialize(ptr, len, &mut initialize) }?;'),
                # A different layout in the guard than in the allocation.
                ('src/boxed.rs', '        let guard = AllocationGuard(ptr.cast(), Layout::new::<T>(), policy.budget());',
                 '        let guard = AllocationGuard(ptr.cast(), Layout::new::<u8>(), policy.budget());'),
                ('src/boxed/slice.rs', '        let allocation = AllocationGuard(ptr.cast(), layout, policy.budget());',
                 '        let allocation = AllocationGuard(ptr.cast(), Layout::new::<T>(), policy.budget());'),
                # Another layout source, another body.
                ('src/boxed/slice.rs', '        let layout = crate::layout::array::<T>(len).map_err(InitError::Storage)?;',
                 '        let layout = crate::layout::array::<T>(len.max(1)).map_err(InitError::Storage)?;'),
                ('src/boxed.rs', '        slot.finish().map_err(InitError::Storage)?;\n        core::mem::forget(guard);',
                 '        slot.finish().map_err(InitError::Storage)?;\n        let _ = 0;\n        core::mem::forget(guard);')):
            self.refused_body(file, old, new)

    def test_a_missing_part2_receipt_is_refused(self):
        import fresh_allocation as f
        for receipt in (None, self.receipt(status='fail'), self.receipt(extra=[]),
                        self.receipt(run=dict(exit_code=1)), self.receipt(run=dict(solver_counterexample=True)),
                        self.receipt(missed=(f.PART2_CONTROLS[0],)), self.receipt(groups=[dict(group=f.PART2_GROUP)])):
            with self.subTest(receipt=receipt), self.assertRaisesRegex(AssertionError, 'fresh allocation'):
                f.check(ROOT, receipt)

    def test_a_trust_item_outside_the_list_is_refused(self):
        import fresh_allocation as f
        for item in ('not-an-item', 'core-semantics', 'public-unsafe-caller'):
            with self.subTest(item=item), self.assertRaisesRegex(AssertionError, 'trust item outside the fixed list'):
                f.check(ROOT, self.receipt(), item_name=item)

class SlotOwnerTests(unittest.TestCase):
    """Owner decision 8ade2a6 (scripts/slot_owners.py) with the coordinator acceptances of
    2026-12-17: InitSlot and Prefix over a caller-supplied pointer. Each control is refused."""

    def rows(self, stated=()):
        import slot_owners as s
        rows = []
        for key in s.CALL_SITES:
            owner, file, context, function = key
            disposition = 'premise-stated-not-proved' if key in stated else 'instantiated-kani'
            rows.append(dict(site=dict(file=file, function=function, context=context + ('<T>' if context else ''),
                                       kind='unsafe_block', expression='unsafe { ' + s.CALLEES[owner] + ' (ptr) }', line=1),
                             contract='c', disposition=disposition))
        return rows

    def refused(self, file, old, new, message):
        import slot_owners
        with self.subTest(file=file, new=new), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / 'src', root / 'src')
            path = root / file
            text = path.read_text()
            self.assertEqual(text.count(old), 1, (file, old))
            path.write_text(text.replace(old, new))
            with self.assertRaisesRegex(AssertionError, message):
                slot_owners.check(root, root / 'out')

    def test_source_matches_the_pins_and_the_owners_close_jointly(self):
        import slot_owners as s
        self.assertEqual(s.check(ROOT, ROOT / 'target/verification/test-slot-owners'), dict(calls=16, bodies=15, body_sites=9))
        result = s.resolve(self.rows())
        self.assertTrue(result['InitSlot']['closed'] and result['Prefix']['closed'])
        # The two mutual calls are discharged by the joint closure, even while their rows are stated.
        mutual = s.resolve(self.rows(stated=s.MUTUAL))
        self.assertTrue(mutual['InitSlot']['closed'] and mutual['Prefix']['closed'])

    def test_a_new_or_missing_constructor_call_is_refused(self):
        self.refused('src/init/driver.rs', '#[cfg(verus_keep_ghost)]\nuse vstd::prelude::*;',
                     '#[cfg(verus_keep_ghost)]\nuse vstd::prelude::*;\npub(crate) fn extra<T>(p: core::ptr::NonNull<T>) {\n'
                     '    let _slot = unsafe { super::InitSlot::new(p) };\n}', 'unpinned site')
        self.refused('src/clone.rs', 'unsafe { crate::init::prefix::initialize(ptr, N, &mut initialize) }',
                     'unsafe { crate::init::prefix::initialize(ptr, N, &mut initialize) }.and(unsafe { '
                     'crate::init::prefix::initialize(ptr, N, &mut initialize) })', 'call site changed or missing')

    def test_a_stated_caller_row_keeps_both_owners_open(self):
        import slot_owners as s
        for key in (('InitSlot', 'src/scratch.rs', 'Scratch', 'try_resize_with_init'),
                    ('Prefix', 'src/boxed/slice.rs', 'Box', 'try_init_slice_in')):
            result = s.resolve(self.rows(stated={key}))
            # One open owner keeps the other open (joint closure).
            self.assertFalse(result['InitSlot']['closed'] or result['Prefix']['closed'])
            self.assertEqual([(e['file'], e['function']) for e in result[key[0]]['blocking_callers']], [(key[1], key[3])])
        missing = [r for r in self.rows() if r['site']['function'] != 'clone_node']
        self.assertFalse(s.resolve(missing)['Prefix']['closed'])
        forged = s.resolve(self.rows(stated={('InitSlot', 'src/scratch.rs', 'Scratch', 'try_resize_with_init')}))
        forged['InitSlot']['closed'] = forged['Prefix']['closed'] = True
        with self.assertRaisesRegex(AssertionError, 'closed while a caller row is stated'):
            s.consistent(forged)
        half = s.resolve(self.rows())
        half['Prefix']['closed'] = False
        with self.assertRaisesRegex(AssertionError, 'not closed jointly'):
            s.consistent(half)

    def test_an_uncovered_body_site_keeps_both_owners_open(self):
        import slot_owners as s
        key = ('Prefix', 'lend', 'src/init/prefix.rs', 'initialize', '&mutprefix.state')
        table = {**s.BODY_SITES, key: ('uncovered', None)}
        result = s.resolve(self.rows(), table)
        self.assertFalse(result['InitSlot']['closed'] or result['Prefix']['closed'])

    def test_a_trusted_write_outside_the_two_functions_is_refused(self):
        import slot_owners as s
        for key in (('InitSlot', 'write', 'src/init.rs', 'write', 'self.initialized=true'),
                    ('InitSlot', 'write', 'src/init.rs', 'finish', 'self.initialized=false'),
                    ('Prefix', 'write', 'src/init/prefix.rs', 'initialize', 'prefix.state=Checked::new(0)')):
            with self.subTest(key=key), self.assertRaisesRegex(AssertionError, 'the acceptance does not list'):
                s.check_dispositions(ROOT, {**s.BODY_SITES, key: ('trust-boundary', 'public-unsafe-caller')})
        key = next(iter(s.TRUST_WRITES))
        with self.assertRaisesRegex(AssertionError, 'trust item'):
            s.check_dispositions(ROOT, {**s.BODY_SITES, key: ('trust-boundary', 'core-semantics')})
        with self.assertRaisesRegex(AssertionError, 'not in a group'):
            s.check_dispositions(ROOT, {**s.BODY_SITES, key: ('harness', ('init::proofs::not_a_harness',))})

    def test_a_changed_pinned_body_is_refused(self):
        for file, old, new in (
                ('src/init.rs', '            Some(unsafe { self.ptr.as_ref() })', '            Some(unsafe { &*self.ptr.as_ptr() })'),
                ('src/init/prefix.rs', '    if !core::mem::needs_drop::<T>() {', '    if !core::mem::needs_drop::<T>() || false {')):
            self.refused(file, old, new, 'slot owner body changed')
        # A new write of a word, in a body that had none.
        self.refused('src/init.rs', '        Ok(self.ptr)\n', '        self.initialized = false;\n        Ok(self.ptr)\n', 'body sites changed')

    def test_the_form_applied_to_another_type_is_refused(self):
        import slot_owners as s
        original = s.OWNERS
        try:
            s.OWNERS = original + ('Capacity',)
            with self.assertRaisesRegex(AssertionError, 'applied to another type'):
                s.resolve(self.rows())
        finally:
            s.OWNERS = original
        result = s.resolve(self.rows())
        result['Capacity'] = dict(closed=True, callers=[], uncovered=[])
        with self.assertRaisesRegex(AssertionError, 'applied to another type'):
            s.consistent(result)

    def test_rows_only_in_the_listed_contexts(self):
        from premise_status import (INSTANTIATED, STATED_NOT_PROVED, check_instantiated, disposition)
        closed = {name: dict(closed=True) for name in ('Buffer', 'Vec', 'BinaryHeap', 'ScratchBuf', 'Scratch', 'VecDeque',
                                                       'IntoIter', 'Capacity', 'InitSlot', 'Prefix')}
        good = [(dict(file='src/init.rs', function='write', context="InitSlot < '_ , T >"), 'init_slot_owner'),
                (dict(file='src/init.rs', function='try_init_array', context="InitSlot < '_ , [T ; N] >"), 'init_slot_owner'),
                (dict(file='src/init/prefix.rs', function='drop', context='Prefix < T >'), 'prefix_owner'),
                (dict(file='src/init/prefix.rs', function='initialize_one', context=''), 'prefix_owner'),
                (dict(file='src/init/prefix.rs', function='initialize', context=''), 'prefix_owner')]
        for site, contract in good:
            self.assertEqual(disposition(contract, {contract}, closed, site), INSTANTIATED)
            # An open owner leaves the row stated.
            self.assertEqual(disposition(contract, {contract}, {}, site), STATED_NOT_PROVED)
        near = [(dict(file='src/init.rs', function='write', context="InitSlot < 'a , T >"), 'init_slot_owner'),
                (dict(file='src/init.rs', function='as_uninit_ptr', context="InitSlot < '_ , T >"), 'init_slot_owner'),
                (dict(file='src/init.rs', function='try_init_array', context="InitSlot < '_ , [T ; M] >"), 'init_slot_owner'),
                (dict(file='src/init/prefix.rs', function='drop', context='Prefix < U >'), 'prefix_owner'),
                (dict(file='src/init/prefix.rs', function='initialize_two', context=''), 'prefix_owner'),
                (dict(file='src/init/driver.rs', function='initialize', context=''), 'prefix_owner'),
                (dict(file='src/init/prefix.rs', function='initialize', context=''), 'init_slot_owner')]
        for site, contract in near:
            with self.subTest(site=site), self.assertRaisesRegex(AssertionError, 'outside a function of the owner'):
                check_instantiated(ROOT, closed, [(site, contract)])

if __name__=='__main__':unittest.main()
