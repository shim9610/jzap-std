#!/usr/bin/env python3
"""Credit closure of the Rc handles (issue #16 unit 6): pinned-credit-induction.

Owner decision 1 of 2026-12-08 (docs/premise-proofs.md, "Unit 6 decisions" and
"Pinned credit induction"). The premise "a live Strong/Weak handle holds one
credit of its block" is an induction over the sites that create or retire a
handle and the sites that write a counter word. This script reads those sites
from the scanner inventory (`state_sites`, `unsafe_sites`; the same scanners
that `caller_bindings.py`, `owner_closure.py` and `charge_closure.py` read),
compares them with the pinned table `SITES`, and maps each site to the
actual-Rust Kani harnesses of `src/shared/credit_proofs.rs` that run its
function at `C = LocalCount` (Rc), or to a disposition with its reason.

It fails (AssertionError) when a site has no entry, an entry has no site or
another count, a harness item or a fixture helper differs from its pin, the
proof file assumes anything outside the three fixture helpers, a mapped
harness is missing, or the `# Safety` clause of a trust site is not on the
source. `status(verified)` reports the closure as `closed` only when every
harness of every site is in the verified set.

Not decided here: Arc (`AtomicCount`) is outside the basis, and every function
body of the shared files is pinned separately by `shared_bindings.PHASES`,
which this script runs first. The text channels below (calls of the counter
writers, `ManuallyDrop::new`, `from_raw`) are counted in the scanner's `body`
rows of those pinned bodies; the scanner does not record them as rows of
their own.
"""
import argparse
import collections
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASIS = 'pinned-credit-induction'
TRUST_BASIS = 'pinned-credit-induction+trust'
PROOFS = 'src/shared/credit_proofs.rs'
MODULE = 'shared::proofs::credit::'
COUNTERS = 'src/shared/count.rs'


def compact(text):
    return re.sub(r',(?=[)}])', '', re.sub(r'\s+', '', text or ''))


def strip_comments(text):
    return re.sub(r'//[^\n]*', '', text)


def files(root):
    root = Path(root)
    return ['src/shared.rs', *sorted(str(p.relative_to(root)) for p in (root / 'src/shared').glob('*.rs')
                                     if not p.name.endswith('proofs.rs'))]


def scan(root):
    from scanner_tools import scanner
    listed = files(root)
    state = json.loads(subprocess.check_output([str(scanner('state_sites')), *listed], cwd=root, text=True))
    unsafe = json.loads(subprocess.check_output([str(scanner('unsafe_sites')), *listed], cwd=root, text=True))
    return state, unsafe


# The calls counted in the pinned function bodies: the counter writers of the
# trait, the handle retirements that do not run Drop, the raw entries and the
# header constructor. Longer names first.
CALLS = (r'\.(clone_strong|clone_weak|release_weak|take_last|increment|upgrade|release|publish|retire)\(',
         r'(?<![.\w:])(retire|drop_slow|WeakRelease)\(',
         r'(ManuallyDrop::new)\((?:this|self)\)',
         r'(?<![\w])(from_raw)\(',
         r'(Allocation::<C,[PQ]>::new)\(',
         r'(C::new)\(')


def inventory(root):
    """Counter of (kind, file, context, function, text) over the Rc side of the shared files."""
    state, unsafe = scan(root)
    found = collections.Counter()
    for row in state:
        file, context, function = row['file'], compact(row['context']), row['function']
        expression, detail = compact(row['expression']), row.get('detail') or {}
        key = lambda kind, text: (kind, file, context, function, text)
        if row['kind'] == 'field':
            constructor = detail.get('constructor')
            if constructor == 'Control' and detail.get('field') in ('strong', 'weak'):
                found[key('header-word', expression)] += 1
            if constructor == 'Self':
                constructor = context.split('<')[0]
            if detail.get('field') == 'ptr' and constructor in ('Strong', 'Weak'):
                found[key('handle', constructor + '{ptr:' + compact(detail['value']) + '}')] += 1
        elif row['kind'] == 'write':
            if file == COUNTERS:
                assert context == 'AtomicCount', ('a LocalCount assignment outside Cell::set', row)
                continue
            found[key('handle-write', expression)] += 1
        elif row['kind'] == 'field_borrow':
            found[key('policy-borrow', expression)] += 1
        elif row['kind'] == 'protocol_call' and compact(detail.get('callee')) == 'core::mem::forget':
            found[key('forget', expression)] += 1
        elif row['kind'] == 'protocol_method' and detail.get('method') == 'set':
            assert file == COUNTERS and context == 'LocalCount', ('a Cell::set outside LocalCount', row)
            found[key('word-write', expression)] += 1
        elif row['kind'] == 'body' and context != 'AtomicCount':
            for pattern in CALLS:
                for name in re.findall(pattern, expression):
                    found[key('call', name)] += 1
    for row in unsafe:
        if row['kind'] == 'macro_unsafe_block' and 'from_raw' in row['expression']:
            found[('macro', row['file'], '', row['function'], compact(row['expression']))] += 1
    return found



H = dict(
    ALLOC='credit_allocation_new_writes_the_given_words',
    SIZED='credit_sized_constructors_start_with_one_strong_credit',
    SLICE='credit_slice_constructors_start_with_one_strong_credit',
    CONVERT='credit_converting_constructors_start_with_one_strong_credit',
    VECTOR='credit_vector_constructors_start_with_one_strong_credit',
    CLONE='credit_clone_and_downgrade_add_one_credit',
    DROP='credit_drop_releases_one_strong_credit',
    METERED='credit_metered_drop_retires_the_strong_word',
    UNWRAP='credit_unwrap_takes_only_the_last_strong_credit',
    RAW='credit_raw_pointer_keeps_the_credit',
    WEAK_LIVE='credit_weak_of_a_live_block',
    WEAK_DEAD='credit_weak_of_a_retired_block',
    CYCLIC='credit_cyclic_constructors_publish_one_strong_credit',
    MAKE_MUT='credit_make_mut_moves_exactly_one_strong_credit',
    UNSIZE='credit_unsizing_and_downcast_keep_the_credit',
)
HARNESSES = tuple(H.values())


def h(runs, *names):
    """Harness disposition: `runs` is text the first harness must contain (the call
    of the site's function, whitespace removed); the others are further evidence."""
    return dict(disposition='harness', harnesses=[H[n] for n in names], runs=runs)


def d(disposition, reason):
    return dict(disposition=disposition, reason=reason)


# (file, public unsafe fn) -> the credit clause its `# Safety` section states.
# A trust site is the struct literal of that function: the credit of the new
# handle is the caller's promise (trust item public-unsafe-caller).
TRUST_DOCS = {
    ('src/shared.rs', 'Strong<T,C,P>', 'from_raw'):
        '    /// # Safety\n'
        '    /// ptr must own one unreconstructed strong credit returned by into_raw, of\n'
        '    /// exactly this counter/policy/payload type, with valid metadata and lifetime.\n'
        '    pub unsafe fn from_raw(ptr: NonNull<Control<C, P, T>>) -> Self {\n',
    ('src/shared.rs', 'Weak<T,C,P>', 'from_raw'):
        '    /// # Safety\n'
        '    /// ptr owns one weak credit returned by into_raw with identical type,\n'
        '    /// accounting and lifetime. None represents an empty weak handle.\n'
        '    pub unsafe fn from_raw(ptr: Option<NonNull<Control<C, P, T>>>) -> Self {\n',
}
S, C, V, K, U, T = 'src/shared.rs', 'src/shared/convert.rs', 'src/shared/value.rs', COUNTERS, 'src/shared/unsize.rs', 'src/shared/traits.rs'
ARC = 'an Arc macro: AtomicCount is outside this basis (owner decision 1: Rc only)'
# (file, context, function) -> the disposition of every site in that function.
FUNCTIONS = {
    (S, 'Allocation<C,P>', 'new'): h('Allocation::<LocalCount,Unmetered>::new(layout,Unmetered,strong,kani::any())', 'ALLOC'),
    (S, 'Allocation<C,P>', 'finish'): h('fresh(Rc::<u64>::try_new(kani::any()).ok().unwrap());', 'SIZED', 'SLICE'),
    (S, 'Allocation<C,P>', 'drop'): h('drop(a);', 'ALLOC', 'SIZED'),
    (S, '', 'drop_slow'): h('drop(owner);', 'DROP', 'METERED'),
    (S, '', 'retire'): h('drop(owner);', 'METERED', 'DROP'),
    (S, 'Strong<T,C,P>', 'drop'): h('drop(owner);', 'DROP', 'METERED'),
    (S, 'Strong<T,C,P>', 'into_inner'): h('Rc::into_inner(owner)', 'UNWRAP'),
    (S, 'Strong<T,C,P>', 'try_unwrap'): h('Rc::try_unwrap(owner)', 'UNWRAP'),
    (S, 'Strong<T,C,P>', 'into_raw'): h('Rc::into_raw(owner)', 'RAW'),
    (S, 'Strong<T,C,P>', 'try_increment_strong_count'): h('Rc::<u64>::try_increment_strong_count(raw)', 'RAW'),
    (S, 'Strong<T,C,P>', 'decrement_strong_count'): h('Rc::<u64>::decrement_strong_count(raw)', 'RAW'),
    (S, 'Strong<T,C,P>', 'try_clone'): h('Rc::try_clone(&owner)', 'CLONE'),
    (S, 'Strong<T,C,P>', 'try_downgrade'): h('Rc::try_downgrade(&owner)', 'CLONE'),
    (S, 'Strong<T,C,P>', 'try_new_in'): h('Rc::<u64>::try_new_in(kani::any(),Unmetered)', 'SIZED'),
    (S, 'Strong<T,C,P>', 'try_init_in'): h('Rc::<u64>::try_new_with_in(Unmetered,||Ok::<u64,()>(kani::any()))', 'SIZED'),
    (S, 'Strong<T,C,P>', 'try_new_zeroed_in'): h('Rc::<u64>::try_new_zeroed()', 'SIZED'),
    (S, 'Strong<T,C,P>', 'try_new_cyclic_in'): h('Rc::<u64>::try_new_cyclic(|weak|{', 'CYCLIC'),
    (S, 'Strong<T,C,P>', 'try_init_cyclic_in'): h('Rc::<u64>::try_init_cyclic_in(Unmetered,|weak,slot|{', 'CYCLIC'),
    (S, 'Strong<T,C,P>', 'from_raw'): d('trust', 'public-unsafe-caller'),
    (S, 'Weak<T,C,P>', 'from_raw'): d('trust', 'public-unsafe-caller'),
    (S, 'Weak<T,C,P>', 'new'): h('RcWeak::<u64>::new()', 'WEAK_DEAD'),
    (S, 'Weak<T,C,P>', 'try_upgrade'): h('held.try_upgrade()', 'WEAK_LIVE', 'WEAK_DEAD'),
    (S, 'Weak<T,C,P>', 'try_clone'): h('held.try_clone()', 'WEAK_LIVE', 'WEAK_DEAD'),
    (S, 'Weak<T,C,P>', 'into_raw'): h('held.into_raw()', 'WEAK_LIVE'),
    (S, 'Weak<T,C,P>', 'drop'): h('drop(held);', 'WEAK_LIVE', 'WEAK_DEAD'),
    (S, 'WeakRelease<T,C,P>', 'drop'): h('drop(held);', 'WEAK_DEAD', 'DROP', 'METERED'),
    (C, 'Strong<T,C,P>', 'try_from_box_with'): h('Rc::<u64>::try_from_box_with(boxed,Unmetered)', 'CONVERT'),
    (C, 'Strong<T,C,P>', 'try_from_ref_in'): h('Rc::<u64>::try_from_ref(&*source)', 'SIZED'),
    (C, 'Strong<[T],C,P>', 'try_from_std_vec_in'): h('Rc::<[u64]>::try_from_std_vec(standard)', 'VECTOR'),
    (C, 'Strong<[T;N],C,P>', 'into_slice'): h('Rc::<[u64;2]>::into_slice(array)', 'CONVERT'),
    (C, 'Strong<[T],C,P>', 'try_into_array'): h('Rc::<[u64]>::try_into_array::<2>(slice)', 'CONVERT'),
    (C, 'Strong<str,C,P>', 'into_bytes'): h('Rc::<str>::into_bytes(text)', 'CONVERT'),
    (K, 'LocalCount', 'increment'): h('Rc::try_clone(&owner)', 'CLONE', 'WEAK_LIVE'),
    (K, 'LocalCount', 'clone_strong'): h('Rc::try_clone(&owner)', 'CLONE'),
    (K, 'LocalCount', 'clone_weak'): h('Rc::try_downgrade(&owner)', 'CLONE', 'WEAK_LIVE'),
    (K, 'LocalCount', 'upgrade'): h('held.try_upgrade()', 'WEAK_LIVE', 'RAW'),
    (K, 'LocalCount', 'release'): h('drop(owner);', 'DROP', 'UNWRAP'),
    (K, 'LocalCount', 'release_weak'): h('drop(held);', 'WEAK_DEAD', 'WEAK_LIVE', 'DROP'),
    (K, 'LocalCount', 'take_last'): h('Rc::try_unwrap(owner)', 'UNWRAP', 'MAKE_MUT'),
    (K, 'LocalCount', 'publish'): h('Rc::<u64>::try_new_cyclic(|weak|{', 'CYCLIC'),
    (K, 'LocalCount', 'retire'): h('drop(owner);', 'METERED'),
    (V, 'Strong<MaybeUninit<T>,C,P>', 'assume_init'): h('Rc::<core::mem::MaybeUninit<u64>>::assume_init(zeroed)', 'SIZED'),
    (V, 'Strong<[MaybeUninit<T>],C,P>', 'assume_init'): h('Rc::<[core::mem::MaybeUninit<u64>]>::assume_init(zeroed)', 'SLICE'),
    (V, 'Strong<T,C,P>', 'try_clone_payload_with'): h('Rc::try_clone_payload_with(&source,Unmetered)', 'SIZED'),
    (V, 'Strong<T,C,P>', 'try_make_mut'): h('Rc::try_make_mut(&mutowner)', 'MAKE_MUT'),
    (V, 'Strong<[T],C,P>', 'uninit_slice'): h('Rc::<[u64]>::try_new_uninit_slice(2)', 'SLICE'),
    (V, 'Strong<[T],C,P>', 'try_from_slice_in'): h('Rc::<[u64]>::try_from_slice(&values)', 'SLICE'),
    (V, 'Strong<[T],C,P>', 'try_copy_from_slice_in'): h('Rc::<[u64]>::try_copy_from_slice(&values)', 'SLICE'),
    (V, 'Strong<[T],C,P>', 'try_from_vec_in'): h('Rc::<[u64]>::try_from_vec_in(vector)', 'VECTOR'),
    (V, 'Strong<str,C,P>', 'try_from_str_in'): h('Rc::<str>::try_from_str("ab")', 'CONVERT'),
    (T, '', 'downcast'): h('Rc::<dyncore::any::Any>::downcast::<u64>(refused)', 'UNSIZE'),
    (U, '', 'rc_unsize'): h('crate::rc_unsize!(owner=>dyncore::any::Any)', 'UNSIZE'),
    (U, '', 'rc_weak_unsize'): h('crate::rc_weak_unsize!(held=>dyncore::any::Any)', 'UNSIZE'),
    (U, '', 'arc_unsize'): d('arc', ARC),
    (U, '', 'arc_weak_unsize'): d('arc', ARC),
}
# Sites that are not a credit transition, by key: counted and pinned like the others.
OTHER = {
    ('call', S, 'WeakRelease<T,C,P>', 'drop', 'from_raw'):
        'alloc::boxed::Box::from_raw of the ManuallyDrop tail: the deallocation of the block, not a handle',
    ('call', S, 'WeakRelease<T,C,P>', 'drop', 'release'):
        'Accounting::release of the ledger bytes (unit 2), not a counter word',
}
# The pinned inventory: key -> count. Filled from `inventory` on the reviewed tree.
SITES = {
    ('call', 'src/shared.rs', '', 'drop_slow', 'WeakRelease'): 1,
    ('call', 'src/shared.rs', '', 'drop_slow', 'retire'): 1,
    ('call', 'src/shared.rs', '', 'retire', 'retire'): 1,
    ('call', 'src/shared.rs', 'Allocation<C,P>', 'new', 'C::new'): 2,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'decrement_strong_count', 'from_raw'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'drop', 'drop_slow'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'drop', 'release'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'into_inner', 'ManuallyDrop::new'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'into_inner', 'WeakRelease'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'into_inner', 'release'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'into_inner', 'retire'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'into_raw', 'ManuallyDrop::new'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_clone', 'clone_strong'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_downgrade', 'clone_weak'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_increment_strong_count', 'upgrade'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_init_cyclic_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_init_cyclic_in', 'publish'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_init_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_new_cyclic_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_new_cyclic_in', 'publish'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_new_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_new_zeroed_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_unwrap', 'ManuallyDrop::new'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_unwrap', 'WeakRelease'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_unwrap', 'retire'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_unwrap', 'take_last'): 1,
    ('call', 'src/shared.rs', 'Weak<T,C,P>', 'drop', 'WeakRelease'): 1,
    ('call', 'src/shared.rs', 'Weak<T,C,P>', 'into_raw', 'ManuallyDrop::new'): 1,
    ('call', 'src/shared.rs', 'Weak<T,C,P>', 'try_clone', 'clone_weak'): 1,
    ('call', 'src/shared.rs', 'Weak<T,C,P>', 'try_upgrade', 'upgrade'): 1,
    ('call', 'src/shared.rs', 'WeakRelease<T,C,P>', 'drop', 'from_raw'): 1,
    ('call', 'src/shared.rs', 'WeakRelease<T,C,P>', 'drop', 'release'): 1,
    ('call', 'src/shared.rs', 'WeakRelease<T,C,P>', 'drop', 'release_weak'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<T,C,P>', 'try_from_box_with', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<T,C,P>', 'try_from_ref_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<[T;N],C,P>', 'into_slice', 'from_raw'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<[T],C,P>', 'try_from_std_vec_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<[T],C,P>', 'try_into_array', 'from_raw'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<str,C,P>', 'into_bytes', 'from_raw'): 1,
    ('call', 'src/shared/count.rs', 'LocalCount', 'clone_strong', 'increment'): 1,
    ('call', 'src/shared/count.rs', 'LocalCount', 'clone_weak', 'increment'): 1,
    ('call', 'src/shared/count.rs', 'LocalCount', 'release_weak', 'release'): 1,
    ('call', 'src/shared/count.rs', 'LocalCount', 'upgrade', 'increment'): 1,
    ('call', 'src/shared/value.rs', 'Strong<MaybeUninit<T>,C,P>', 'assume_init', 'from_raw'): 1,
    ('call', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_clone_payload_with', 'Allocation::<C,Q>::new'): 1,
    ('call', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_make_mut', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_make_mut', 'WeakRelease'): 1,
    ('call', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_make_mut', 'retire'): 1,
    ('call', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_make_mut', 'take_last'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[MaybeUninit<T>],C,P>', 'assume_init', 'from_raw'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'try_copy_from_slice_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'try_from_slice_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'try_from_vec_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'uninit_slice', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/value.rs', 'Strong<str,C,P>', 'try_from_str_in', 'Allocation::<C,P>::new'): 1,
    ('forget', 'src/shared.rs', 'Allocation<C,P>', 'finish', 'core::mem::forget(self)'): 1,
    ('forget', 'src/shared.rs', 'Strong<T,C,P>', 'into_inner', 'core::mem::forget(this)'): 1,
    ('forget', 'src/shared.rs', 'Strong<T,C,P>', 'try_init_cyclic_in', 'core::mem::forget(a)'): 1,
    ('forget', 'src/shared.rs', 'Strong<T,C,P>', 'try_init_cyclic_in', 'core::mem::forget(weak)'): 1,
    ('forget', 'src/shared.rs', 'Strong<T,C,P>', 'try_new_cyclic_in', 'core::mem::forget(a)'): 1,
    ('forget', 'src/shared.rs', 'Strong<T,C,P>', 'try_new_cyclic_in', 'core::mem::forget(weak)'): 1,
    ('forget', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_make_mut', 'core::mem::forget(a)'): 1,
    ('handle', 'src/shared.rs', 'Allocation<C,P>', 'finish', 'Strong{ptr:ptr}'): 1,
    ('handle', 'src/shared.rs', 'Strong<T,C,P>', 'from_raw', 'Strong{ptr:ptr}'): 1,
    ('handle', 'src/shared.rs', 'Strong<T,C,P>', 'try_clone', 'Strong{ptr:this.ptr}'): 1,
    ('handle', 'src/shared.rs', 'Strong<T,C,P>', 'try_downgrade', 'Weak{ptr:Some(this.ptr)}'): 1,
    ('handle', 'src/shared.rs', 'Strong<T,C,P>', 'try_init_cyclic_in', 'Strong{ptr:ptr}'): 1,
    ('handle', 'src/shared.rs', 'Strong<T,C,P>', 'try_init_cyclic_in', 'Weak{ptr:Some(ptr)}'): 1,
    ('handle', 'src/shared.rs', 'Strong<T,C,P>', 'try_new_cyclic_in', 'Strong{ptr:ptr}'): 1,
    ('handle', 'src/shared.rs', 'Strong<T,C,P>', 'try_new_cyclic_in', 'Weak{ptr:Some(ptr)}'): 1,
    ('handle', 'src/shared.rs', 'Weak<T,C,P>', 'from_raw', 'Weak{ptr:ptr}'): 1,
    ('handle', 'src/shared.rs', 'Weak<T,C,P>', 'new', 'Weak{ptr:None}'): 1,
    ('handle', 'src/shared.rs', 'Weak<T,C,P>', 'try_clone', 'Weak{ptr:self.ptr}'): 1,
    ('handle', 'src/shared.rs', 'Weak<T,C,P>', 'try_upgrade', 'Strong{ptr:ptr}'): 1,
    ('handle-write', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_make_mut', '*this=a.finish(ptr)'): 1,
    ('handle-write', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_make_mut', 'this.ptr=ptr'): 1,
    ('header-word', 'src/shared.rs', 'Allocation<C,P>', 'new', 'strong:C::new(ifretired{count::retired_state(layout.size())}else{strong})'): 1,
    ('header-word', 'src/shared.rs', 'Allocation<C,P>', 'new', 'weak:C::new(C::initial_weak(retired))'): 1,
    ('macro', 'src/shared/traits.rs', '', 'downcast', '{Strong::from_raw(ptr)}'): 1,
    ('macro', 'src/shared/unsize.rs', '', 'arc_unsize', '{$crate::sync::Arc::from_raw(core::ptr::NonNull::new_unchecked(__coerced))}'): 1,
    ('macro', 'src/shared/unsize.rs', '', 'arc_weak_unsize', '{$crate::sync::Weak::from_raw(__coerced)}'): 1,
    ('macro', 'src/shared/unsize.rs', '', 'rc_unsize', '{$crate::rc::Rc::from_raw(core::ptr::NonNull::new_unchecked(__coerced))}'): 1,
    ('macro', 'src/shared/unsize.rs', '', 'rc_weak_unsize', '{$crate::rc::Weak::from_raw(__coerced)}'): 1,
    ('policy-borrow', 'src/shared.rs', 'Allocation<C,P>', 'drop', '&mut(*header).policy'): 1,
    ('policy-borrow', 'src/shared.rs', 'WeakRelease<T,C,P>', 'drop', '&mut(*self.0.as_ptr()).policy'): 1,
    ('word-write', 'src/shared/count.rs', 'LocalCount', 'increment', 'self.0.set(admitted_count(old)?)'): 1,
    ('word-write', 'src/shared/count.rs', 'LocalCount', 'publish', 'self.0.set(1)'): 1,
    ('word-write', 'src/shared/count.rs', 'LocalCount', 'release', 'self.0.set(crate::arithmetic::bounded::wrapping_sub(old,1))'): 1,
    ('word-write', 'src/shared/count.rs', 'LocalCount', 'retire', 'self.0.set(retired_state(bytes))'): 1,
    ('word-write', 'src/shared/count.rs', 'LocalCount', 'take_last', 'self.0.set(0)'): 1,
}
# sha256 of each comment-stripped, whitespace-free fn item of the proof file.
PIN_ITEMS = {
    'words': 'c72aaf65a877a119431647d0e25b4f4c777fb341d4e80e062bbc48f29d698b90',
    'set_words': '9063d02ff9f8d9415000b5653de632068600ca40bfac32fb4d08927240d888d7',
    'credit_live': 'a444c3c82564ad72fe7df00cd95e6518e2717706307a596a9b0bd963d95c7b1f',
    'credit_live_weak': '50eb73ce3f1ea7549bf3fbe1eb721a87c72b5f6daa716cf7a5e5362e2f09beb3',
    'credit_dead': '363f312931d6c648017fb8acd8fac4048562f446225324782d5d0210395fdf43',
    'fresh': 'a9e6ed05b9c72599daf3094f7535d20c83baf833b5a2bef79578dbc0c78b1b71',
    'credit_allocation_new_writes_the_given_words': 'b37b77ef196d53a8a761be6bed5577f6020367b92b18fb729b5e056b8e058084',
    'credit_sized_constructors_start_with_one_strong_credit': 'c764f6c58b5deaf8166d07d9bb7d340d4731efa0e442c0288619772009c4018d',
    'credit_slice_constructors_start_with_one_strong_credit': '01fe9cb51aec44d0886d36790666cc9ad86589eec83693aad6051bb8d1171978',
    'credit_converting_constructors_start_with_one_strong_credit': '58bbddf0e38b0d35106a150d17021a83144f44d83dc1fcb44a5281b97b2f58ac',
    'credit_vector_constructors_start_with_one_strong_credit': '326fdf4fb804b13a47d0c867383c1a35c972c39cfecdae8606c3dcdd37238328',
    'credit_clone_and_downgrade_add_one_credit': '40a8bd9701ca619a7149f56a5e295795d3e7dad4c71cb269ce5074d675486c75',
    'credit_drop_releases_one_strong_credit': '7a8669645b5c908dbb2bc5d96f5460d576f80ef423d62fc17ae966463a092027',
    'credit_metered_drop_retires_the_strong_word': 'a5eb75c27e5eafaa3546d43173792de7283c2f654c04227e9d150c71c39d397b',
    'credit_unwrap_takes_only_the_last_strong_credit': '07b4fee1de2b1bcced0374d17ed3c824487da422ea767f1a1aebb2e7b9c93553',
    'credit_raw_pointer_keeps_the_credit': 'e346ad8014b587cc003e0ee4ada7cc20bde48f025da96ed30221e72113f6a06c',
    'credit_weak_of_a_live_block': '7212b038d8d335d3e00cd268ef76fa3635894c9a4da22ee320fb0914b104c5eb',
    'credit_weak_of_a_retired_block': 'c48650a78b3c898ba01065d06fd13e90960687a92fe2affae00cc79798f18ee3',
    'credit_cyclic_constructors_publish_one_strong_credit': '94768c3503e8e985e85b676b2532c3dfda58f92c489a6fb98440384ab3127580',
    'credit_make_mut_moves_exactly_one_strong_credit': 'dbe2febf252382be4b68a1dc275889f5018bce56c2a4f1794e5ed2dca7b9f5ae',
    'credit_unsizing_and_downcast_keep_the_credit': 'ad9a3ce495e06eebf2eefb9353bf9e0967645654fa95ed4426318b55d9c436cd',
}
# The only assumptions of the proof file, by fixture helper.
ASSUMES = {
    'credit_live': ['kani::assume(1<=strong&&strong<=MAX_COUNT&&1<=weak&&weak<=MAX_COUNT);'],
    'credit_live_weak': ['kani::assume(1<=strong&&strong<=MAX_COUNT&&2<=weak&&weak<=MAX_COUNT);'],
    'credit_dead': ['kani::assume(1<=weak&&weak<=MAX_COUNT);'],
}


RC = 'C = LocalCount (Rc); Arc is not covered'
RC_ONLY = 'Rc code only'
B = 'src/budget/owned.rs'
P = 'src/shared/pinned.rs'
HEADER, RELEASE = 'shared_header_caller', 'shared_release_caller'
# The rows that may have the basis: (file, context, function) -> the contracts whose premise is
# the credit and the header storage only, the instantiation listed with the row, and, where the
# function also holds rows of another premise under the same contract, the exact blocks.
ROWS = {
    **{(S, '', f): dict(contracts=(HEADER,), instantiation=RC) for f in ('counts', 'data')},
    **{(S, 'Strong<T,C,P>', f): dict(contracts=(HEADER,), instantiation=RC)
       for f in ('try_init_cyclic_in', 'try_unwrap', 'as_ptr', 'allocation_policy', 'strong_count', 'weak_count', 'get_mut')},
    **{(S, 'Weak<T,C,P>', f): dict(contracts=(HEADER,), instantiation=RC)
       for f in ('try_upgrade', 'strong_count', 'weak_count', 'as_ptr')},
    (S, 'Strong<T,C,P>', 'into_inner'): dict(contracts=(RELEASE,), instantiation=RC),
    (S, 'Strong<T,C,P>', 'drop'): dict(contracts=(RELEASE, 'shared_last_strong'), instantiation=RC),
    (S, 'WeakRelease<T,C,P>', 'drop'): dict(contracts=(RELEASE,), instantiation=RC),
    (C, 'Strong<[T;N],C,P>', 'into_slice'): dict(contracts=(HEADER,), instantiation=RC),
    (C, 'Strong<str,C,P>', 'into_bytes'): dict(contracts=(HEADER,), instantiation=RC),
    (P, 'Strong<T,C,P>', 'try_into_pin'): dict(contracts=(HEADER,), instantiation=RC),
    (P, 'Pinned<T,C,P>', 'as_ref'): dict(contracts=('shared_typed_transfer',), instantiation=RC),
    (V, 'Strong<T,C,P>', 'try_make_mut'): dict(contracts=(HEADER,), instantiation=RC,
                                               blocks=('unsafe{counts(this.ptr)}', 'unsafe{counts(old).0.take_last()}')),
    (V, 'Strong<[T],C,P>', 'try_init_slice_in'): dict(contracts=(HEADER,), instantiation=RC),
    (K, 'LocalCount', 'release'): dict(contracts=(RELEASE,), instantiation=RC_ONLY),
    (K, 'LocalCount', 'release_weak'): dict(contracts=(RELEASE,), instantiation=RC_ONLY),
    **{(B, 'OwnedBudget', f): dict(contracts=('shared_typed_transfer',), instantiation=RC_ONLY)
       for f in ('ledger', 'limit', 'occupied', 'reserved', 'available', 'budget')},
}


def row(contract, site):
    """The ROWS entry of one certificate row, or None."""
    key = (site.get('file'), compact(site.get('context')), site.get('function'))
    entry = ROWS.get(key)
    if entry is None or contract not in entry['contracts']:
        return None
    if 'blocks' in entry and compact(site.get('expression')) not in entry['blocks']:
        return None
    return entry


def check_rows(root, bindings=None):
    """Every ROWS entry names bound rows of its contracts, in a file of the inventory or an Rc
    wrapper, and the OwnedBudget rows hold an Rc (the pinned field)."""
    import shared_bindings
    bindings = shared_bindings.check(root) if bindings is None else bindings
    hit = collections.Counter()
    for b in bindings:
        if row(b['contract'], b['site']):
            hit[(b['site']['file'], compact(b['site']['context']), b['site']['function'])] += 1
    assert set(hit) == set(ROWS), ('credit row entry without a bound row', sorted(set(ROWS) - set(hit)))
    for (file, context, function), entry in ROWS.items():
        assert file in files(root) or file == B, ('credit row outside the shared files', file)
        if 'blocks' in entry:
            assert hit[(file, context, function)] == len(entry['blocks']), ('pinned credit block changed', function)
    owned = re.sub(r'\s+', '', (Path(root) / B).read_text())
    assert 'pubstructOwnedBudget{inner:crate::rc::Rc<MemoryBudget>,}' in owned, 'OwnedBudget does not hold an Rc'
    return dict(hit)


def items(text):
    """name -> compacted fn item of a comment-stripped Rust file (top-level fns)."""
    text = strip_comments(text)
    found = {}
    for m in re.finditer(r'(?m)^fn\s+(\w+)', text):
        start = text.index('{', m.end())
        depth = 0
        for i in range(start, len(text)):
            depth += (text[i] == '{') - (text[i] == '}')
            if depth == 0:
                break
        assert m.group(1) not in found, ('duplicate proof item', m.group(1))
        found[m.group(1)] = re.sub(r'\s+', '', text[m.start():i + 1])
    return found


def check_proofs(root, pins=None):
    """The proof file is the pinned text: every fn item, the harness set and the assumptions."""
    pins = PIN_ITEMS if pins is None else pins
    text = (Path(root) / PROOFS).read_text()
    found = items(text)
    digests = {name: hashlib.sha256(body.encode()).hexdigest() for name, body in found.items()}
    assert digests == pins, ('credit proof item differs from its pin',
                             sorted(n for n in set(digests) | set(pins) if digests.get(n) != pins.get(n)))
    stripped = re.sub(r'\s+', '', strip_comments(text))
    assert 'kani::any_where' not in stripped, 'kani::any_where in the credit proofs'
    assumed = {name: re.findall(r'kani::assume\(.*?\);', body) for name, body in found.items()}
    assert {n: a for n, a in assumed.items() if a} == ASSUMES, ('assumption outside the pinned fixture helpers', assumed)
    assert stripped.count('kani::assume(') == sum(map(len, ASSUMES.values())), 'assumption outside a fn item'
    proofs = set(re.findall(r'#\[kani::proof\](?:\s*#\[kani::unwind\(\d+\)\])?\s*fn\s+(\w+)', strip_comments(text)))
    assert proofs == set(HARNESSES), ('harness set differs from the table', sorted(proofs ^ set(HARNESSES)))
    module = (Path(root) / 'src/shared/proofs.rs').read_text()
    assert re.sub(r'\s+', '', module).count('#[path="credit_proofs.rs"]modcredit;') == 1, 'credit proofs not included'
    return found


def check(root=ROOT, sites=None, functions=None, pins=None):
    """Compare the inventory with the pinned table and return the mapped sites."""
    root = Path(root)
    sites = SITES if sites is None else sites
    functions = FUNCTIONS if functions is None else functions
    found = dict(inventory(root))
    missing = sorted(k for k in found if k not in sites)
    assert not missing, ('credit site without an entry', missing)
    gone = sorted(k for k in sites if k not in found)
    assert not gone, ('credit entry without a site', gone)
    changed = sorted(k for k in sites if sites[k] != found[k])
    assert not changed, ('credit site count changed', changed)
    bodies = check_proofs(root, pins)
    source = {f: (root / f).read_text() for f in {k[0] for k in TRUST_DOCS}}
    out = []
    used = set()
    for key in sorted(found):
        kind, file, context, function, text = key
        if key in OTHER:
            out.append(dict(key=key, disposition='other', reason=OTHER[key]))
            continue
        where = (file, context, function)
        assert where in functions, ('credit site in a function without a disposition', key)
        used.add(where)
        entry = functions[where]
        row = dict(key=key, **entry)
        if entry['disposition'] == 'harness':
            assert entry['harnesses'] and all(n in bodies for n in entry['harnesses']), ('unknown harness', key)
            assert entry['runs'] in bodies[entry['harnesses'][0]], ('harness does not run the function of its site', where, entry['harnesses'][0])
        elif entry['disposition'] == 'trust':
            assert where in TRUST_DOCS and entry['reason'] == 'public-unsafe-caller', ('trust site outside the pinned list', key)
            assert kind == 'handle', ('a trust site is the literal of a public unsafe constructor', key)
            assert source[file].count(TRUST_DOCS[where]) == 1, ('credit clause of the public unsafe fn changed', where)
        else:
            assert entry['disposition'] == 'arc' and kind == 'macro' and 'sync::' in text, ('unknown disposition', key)
        out.append(row)
    assert used == set(functions), ('function disposition without a site', sorted(set(functions) - used))
    assert set(OTHER) <= set(found), 'pinned non-credit site is gone'
    return out


def qualify(name):
    return MODULE + name


def status(verified, root=ROOT, rows=None):
    """`open` while a harness of a site is not verified; else `closed+trust` when the
    closure rests on the two public unsafe constructors, else `closed`."""
    rows = check(root) if rows is None else rows
    needed = {n for r in rows if r['disposition'] == 'harness' for n in r['harnesses']}
    waiting = sorted(n for n in needed if 'kani:' + qualify(n) not in verified)
    trust = sorted({r['key'][1:4] for r in rows if r['disposition'] == 'trust'})
    state = 'open' if waiting else 'closed+trust' if trust else 'closed'
    return dict(state=state, waiting=waiting, trust=trust,
                arc=sorted({r['key'][3] for r in rows if r['disposition'] == 'arc'}),
                sites=len(rows), harnesses=sorted(needed))


def copy(root, tmp):
    """The whole tree without build output: Cargo.toml names examples, benches and tests."""
    shutil.copytree(Path(root), Path(tmp), dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns('target', '.git', '__pycache__'))


def edit(root, file, old, new):
    path = Path(root) / file
    text = path.read_text()
    assert text.count(old) == 1, ('control anchor', file, old)
    path.write_text(text.replace(old, new))


# Deliberate defects the check must refuse: (name, file, old, new, expected message).
TEXT_CONTROLS = (
    ('new-handle-literal', 'src/shared.rs', '    pub fn ptr_eq(this: &Self, other: &Self) -> bool {\n        core::ptr::addr_eq(this.ptr.as_ptr(), other.ptr.as_ptr())',
     '    pub fn alias(this: &Self) -> Self {\n        Self { ptr: this.ptr, marker: PhantomData }\n    }\n'
     '    pub fn ptr_eq(this: &Self, other: &Self) -> bool {\n        core::ptr::addr_eq(this.ptr.as_ptr(), other.ptr.as_ptr())',
     'credit site without an entry'),
    ('handle-forgotten', 'src/shared.rs', '    pub fn into_raw(this: Self) -> NonNull<Control<C, P, T>> {\n        ManuallyDrop::new(this).ptr',
     '    pub fn into_raw(this: Self) -> NonNull<Control<C, P, T>> {\n        let ptr = this.ptr;\n        core::mem::forget(this);\n        ptr',
     'credit site without an entry'),
    ('writer-call-added', 'src/shared.rs', '        let (strong, weak) = unsafe { counts(this.ptr) };\n        strong.live_count(weak)',
     '        let (strong, weak) = unsafe { counts(this.ptr) };\n        strong.publish(weak);\n        strong.live_count(weak)',
     'credit site without an entry'),
    ('word-write-added', 'src/shared/count.rs', '    fn load(&self) -> usize {\n        self.0.get()',
     '    fn load(&self) -> usize {\n        self.0.set(1);\n        self.0.get()', 'credit site without an entry'),
    ('handle-pointer-written', 'src/shared/pinned.rs', '        if !C::unique(strong, weak) {\n            return Err(this);',
     '        if !C::unique(strong, weak) {\n            let mut this = this;\n            this.ptr = this.ptr;\n            return Err(this);',
     'credit site without an entry'),
    ('writer-call-removed', 'src/shared.rs', '            counts(this.ptr).0.clone_strong()?;\n', '', 'credit entry without a site'),
    ('harness-assumes', PROOFS, '    let ptr = owner.ptr;\n    drop(owner);\n    if strong > 1 {\n        assert!(words(ptr) == (strong - 1, weak));',
     '    let ptr = owner.ptr;\n    kani::assume(strong > 1);\n    drop(owner);\n    if strong > 1 {\n        assert!(words(ptr) == (strong - 1, weak));',
     'credit proof item differs from its pin'),
    ('fixture-widened', PROOFS, 'kani::assume(1 <= weak && weak <= MAX_COUNT);', 'kani::assume(weak <= MAX_COUNT);',
     'credit proof item differs from its pin'),
    ('harness-assertion-removed', PROOFS, '            assert!(strong < MAX_COUNT && words(owner.ptr) == (strong + 1, weak));\n            assert!(Rc::ptr_eq',
     '            assert!(Rc::ptr_eq', 'credit proof item differs from its pin'),
    ('trust-clause-removed', 'src/shared.rs', '    /// ptr must own one unreconstructed strong credit returned by into_raw, of\n',
     '    /// ptr is a control pointer of\n', 'credit clause of the public unsafe fn changed'),
)
# Product defects a harness must detect: (name, file, old, new, harness).
KANI_CONTROLS = (
    ('credit-clone-without-increment', 'src/shared.rs', '            counts(this.ptr).0.clone_strong()?;\n', '', 'CLONE'),
    ('credit-header-two-weak', 'src/shared.rs', 'weak: C::new(C::initial_weak(retired)),', 'weak: C::new(2),', 'ALLOC'),
    ('credit-release-two', 'src/shared/count.rs', 'self.0.set(crate::arithmetic::bounded::wrapping_sub(old, 1));',
     'self.0.set(crate::arithmetic::bounded::wrapping_sub(old, 2));', 'DROP'),
    ('credit-take-last-keeps-the-word', 'src/shared/count.rs', '        self.0.set(0);\n        true', '        self.0.set(1);\n        true', 'UNWRAP'),
    ('credit-make-mut-keeps-the-implicit-weak', 'src/shared/value.rs', '            drop(WeakRelease(old));\n', '', 'MAKE_MUT'),
    ('credit-publish-two', 'src/shared/count.rs', '    fn publish(&self, _weak: &Self) {\n        self.0.set(1);',
     '    fn publish(&self, _weak: &Self) {\n        self.0.set(2);', 'CYCLIC'),
    ('credit-downgrade-without-increment', 'src/shared.rs', '            counts(this.ptr).1.clone_weak()?;\n', '', 'CLONE'),
    ('credit-upgrade-of-a-retired-block', 'src/shared/count.rs', '        if live && (old == 0 || old > MAX_COUNT) {', '        if live && old > MAX_COUNT {', 'WEAK_DEAD'),
)


def controls(root=ROOT):
    """Every text control is refused with its message; the table controls are refused too."""
    results = []
    for name, file, old, new, message in TEXT_CONTROLS:
        with tempfile.TemporaryDirectory(prefix='credit-control-') as tmp:
            copy(root, tmp)
            edit(tmp, file, old, new)
            try:
                check(tmp)
            except AssertionError as error:
                assert message in str(error), ('control refused for another reason', name, str(error)[:300])
                results.append(dict(name=name, refused=message))
            else:
                raise AssertionError(('control accepted', name))
    extra = ('handle', S, 'Strong<T,C,P>', 'as_ptr', 'Strong{ptr:this.ptr}')
    for name, kwargs, message in (
            ('entry-without-site', dict(sites={**SITES, extra: 1}), 'credit entry without a site'),
            ('site-count-changed', dict(sites={**SITES, ('call', S, 'Allocation<C,P>', 'new', 'C::new'): 3}), 'credit site count changed'),
            ('function-without-site', dict(functions={**FUNCTIONS, (S, 'Strong<T,C,P>', 'as_ptr'): h('drop(owner);', 'DROP')}),
             'function disposition without a site'),
            ('harness-not-running-its-function', dict(functions={**FUNCTIONS, (S, 'Strong<T,C,P>', 'try_clone'): h('Rc::try_clone(&owner)', 'DROP')}),
             'harness does not run the function of its site'),
            ('trust-outside-the-list', dict(functions={**FUNCTIONS, (S, 'Strong<T,C,P>', 'try_clone'): d('trust', 'public-unsafe-caller')}),
             'trust site outside the pinned list')):
        try:
            check(root, **kwargs)
        except AssertionError as error:
            assert message in str(error), ('control refused for another reason', name, str(error)[:300])
            results.append(dict(name=name, refused=message))
        else:
            raise AssertionError(('control accepted', name))
    rows = check(root)
    verified = {'kani:' + qualify(n) for n in HARNESSES}
    assert status(verified, root, rows)['state'] == 'closed+trust'
    for name in HARNESSES:
        assert status(verified - {'kani:' + qualify(name)}, root, rows)['state'] == 'open', ('closed without', name)
    results.append(dict(name='harness-not-verified', refused='open'))
    return results


def run_kani(root, names, log):
    command = ['cargo', 'kani', '--lib', '--exact', *[a for n in names for a in ('--harness', qualify(n))]]
    r = subprocess.run(command, cwd=root, text=True, capture_output=True)
    Path(log).write_text(r.stdout + r.stderr)
    return r.returncode, r.stdout + r.stderr


def kani(root=ROOT, out=None):
    """Run the harnesses; every one verifies and every cover is satisfied."""
    out = Path(out or ROOT / 'target/verification/shared/credit')
    out.mkdir(parents=True, exist_ok=True)
    code, log = run_kani(root, HARNESSES, out / 'kani.log')
    n = len(HARNESSES)
    assert code == 0 and f'Complete - {n} successfully verified harnesses, 0 failures, {n} total.' in log, log[-3000:]
    covers = re.findall(r'\*\* (\d+) of (\d+) cover properties satisfied', log)
    assert len(covers) == n and all(a == b and int(b) > 0 for a, b in covers), ('unsatisfied or missing cover', covers)
    return dict(harnesses=[qualify(x) for x in HARNESSES], covers=sum(int(b) for _, b in covers))


def kani_controls(root=ROOT, out=None):
    """Each product defect ends in a failed assertion of its harness, not in a build error."""
    out = Path(out or ROOT / 'target/verification/shared/credit')
    out.mkdir(parents=True, exist_ok=True)
    results = []
    with tempfile.TemporaryDirectory(prefix='credit-kani-', dir=out) as tmp:
        copy(root, tmp)
        for name, file, old, new, harness in KANI_CONTROLS:
            path = Path(tmp) / file
            saved = path.read_text()
            edit(tmp, file, old, new)
            code, log = run_kani(tmp, [H[harness]], out / (name + '.log'))
            path.write_text(saved)
            failed = re.search(r'Failed Checks: assertion failed:[^\n]*\n\s*File: "[^"]*credit_proofs\.rs"', log)
            assert code != 0 and 'error[E' not in log and 'VERIFICATION:- FAILED' in log and failed, (name, log[-3000:])
            results.append(dict(name=name, harness=qualify(H[harness]), detected=True))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--controls', action='store_true')
    parser.add_argument('--kani', action='store_true')
    parser.add_argument('--kani-controls', action='store_true')
    parser.add_argument('--print', action='store_true', help='print the inventory and the item digests')
    a = parser.parse_args()
    if a.print:
        for key, count in sorted(inventory(ROOT).items()):
            print(f'    {key!r}: {count},')
        for name, body in items((ROOT / PROOFS).read_text()).items():
            print(f'    {name!r}: {hashlib.sha256(body.encode()).hexdigest()!r},')
        return
    import shared_bindings
    rows = check(ROOT)
    bound = check_rows(ROOT, shared_bindings.check(ROOT))
    verified = set()
    report = dict(sites=len(rows), rows=sum(bound.values()), dispositions=dict(collections.Counter(r['disposition'] for r in rows)))
    if a.controls:
        report['controls'] = controls(ROOT)
    if a.kani:
        report['kani'] = kani(ROOT)
        verified = {'kani:' + n for n in report['kani']['harnesses']}
    if a.kani_controls:
        report['kani_controls'] = kani_controls(ROOT)
    report['status'] = status(verified, ROOT, rows)
    out = ROOT / 'target/verification/shared/credit'
    out.mkdir(parents=True, exist_ok=True)
    (out / 'summary.json').write_text(json.dumps(report, indent=2, default=list) + '\n')
    print(json.dumps(dict(sites=report['sites'], rows=report['rows'], dispositions=report['dispositions'], state=report['status']['state'],
                          waiting=len(report['status']['waiting']), controls=len(report.get('controls', [])),
                          kani_controls=len(report.get('kani_controls', []))), indent=1))


if __name__ == '__main__':
    main()
