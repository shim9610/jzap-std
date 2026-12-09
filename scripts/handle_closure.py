#!/usr/bin/env python3
"""Composition of the credit and allocation closures for the Rc handles (issue #16 unit 6).

Owner decisions of 2026-12-08 (docs/premise-proofs.md, "Unit 6: owner decision on
the composition of the credit and allocation closures", `699434f`, and "Unit 6,
composition: owner decision on question A, inline finish", `07fe4e4`). A row
reached through a handle that existed before its function needs "the block this
handle points to holds the payload at the place and layout its guard built".
The basis proposed for it is `pinned-handle-induction` (with `+trust` when a row
inherits a trust item from the credit closure). Its five conditions:

1. *Writer set of the handle pointer.* Every write of the pointer of a `Strong`
   or `Weak` (the scanner's literals and assignments, read through
   `credit_closure.inventory`) is pinned in `SOURCES` and is one of: the result
   of `Allocation::finish` on a guard whose `ptr` the argument is derived from
   (the definition of each argument pinned, `FINISH`); a copy of the pointer of
   another live handle; one of the three inline `finish` sites accepted on
   question A, each pinned with its statements in order and no use of the guard
   after its `forget` (`INLINE`); or a `from_raw` literal, whose acceptance is
   question B and still open (`B_DECIDED`). Any other source fails the check.
2. *Liveness.* The credit closure is checked on the same source.
3. *Initialization.* The cyclic rows close only while the pinned credit harness
   asserts, in both cyclic branches, that the construction weak cannot upgrade
   during the callback, and the publication follows the payload write
   (pinned order).
4. *Controls.* Text controls refused by this check; Kani product-defect controls
   detected by the harnesses.
5. *Report.* Its own basis name, counted separately, never a solver proof.

While question B is open no row has the basis (`basis` returns None).
"""
import argparse
import hashlib
import json
import re
import tempfile
from pathlib import Path

import allocation_closure as ac
import credit_closure as cc
from credit_closure import compact, strip_comments

ROOT = Path(__file__).resolve().parents[1]
PROOFS = 'src/shared/handle_proofs.rs'
MODULE = 'shared::proofs::handle::'
S, V, T = 'src/shared.rs', 'src/shared/value.rs', 'src/shared/traits.rs'
BASIS = 'pinned-handle-induction'
TRUST_BASIS = 'pinned-handle-induction+trust'
# Question B (from_raw sources), decided by the owner on 2026-12-08 (`cffb6b5`): a user
# call of the public unsafe from_raw is the caller's promise (+trust, public-unsafe-caller);
# the library callers and the Rc macros are library code, each cast pinned (FROM_RAW) and
# read back through the new handle by a harness, with a product-defect control per cast.
B_DECIDED = True
U = 'src/shared/unsize.rs'
C = 'src/shared/convert.rs'
# (file, function) -> the pinned text of the cast (whitespace removed, from the file's
# comment-stripped source), and the harness that reads the payload through the new handle.
FROM_RAW = {
    (C, 'into_slice'): ('letraw=Self::into_raw(this);letpointer:*mutControl<C,P,[T]>=raw.as_ptr();'
                        'unsafe{Strong::from_raw(NonNull::new_unchecked(pointer))}', 'SLICE_CASTS'),
    (C, 'try_into_array'): ('ifthis.len()!=N{returnErr(this);}letptr=Self::into_raw(this).cast::<Control<C,P,[T;N]>>();'
                            'Ok(unsafe{Strong::from_raw(ptr)})', 'SLICE_CASTS'),
    (C, 'into_bytes'): ('letraw=Self::into_raw(this);unsafe{Strong::from_raw(NonNull::new_unchecked(raw.as_ptr()as*mutControl<C,P,[u8]>))}',
                        'SLICE_CASTS'),
    (V, 'assume_init'): ('letptr=Self::into_raw(this).cast::<Control<C,P,T>>();unsafe{Strong::from_raw(ptr)}', 'ASSUME_INIT'),
    (V, 'assume_init[]'): ('letraw=Self::into_raw(this);letptr=unsafe{NonNull::new_unchecked(raw.as_ptr()as*mutControl<C,P,[T]>)};'
                           'unsafe{Strong::from_raw(ptr)}', 'ASSUME_INIT'),
    (T, 'downcast'): ('if!this.as_ref().is::<T>(){returnErr(this);}letptr=Self::into_raw(this).cast::<Control<C,P,T>>();'
                      'Ok(unsafe{Strong::from_raw(ptr)})', 'RAW_CASTS'),
    (S, 'decrement_strong_count'): ('pubunsafefndecrement_strong_count(ptr:NonNull<Control<C,P,T>>){drop(unsafe{Self::from_raw(ptr)});}',
                                    'RAW_CASTS'),
    (U, 'rc_unsize'): ('let__raw=$crate::rc::Rc::into_raw($value);let__coerced:*mut$crate::shared::Control<$crate::shared::count::LocalCount,_,$target>='
                       '__raw.as_ptr();unsafe{$crate::rc::Rc::from_raw(core::ptr::NonNull::new_unchecked(__coerced))}', 'RAW_CASTS'),
    (U, 'rc_weak_unsize'): ('let__raw=$crate::rc::Weak::into_raw($value);let__coerced=__raw.map(|__ptr|{let__p:*mut$crate::shared::Control<'
                            '$crate::shared::count::LocalCount,_,$target>=__ptr.as_ptr();unsafe{core::ptr::NonNull::new_unchecked(__p)}});'
                            'unsafe{$crate::rc::Weak::from_raw(__coerced)}', 'RAW_CASTS'),
    (U, 'pin_rc_unsize'): ('let__owner=unsafe{$crate::shared::Pinned::into_inner_unchecked(__pinned)};'
                           'unsafe{$crate::rc::Rc::into_pin_unchecked($crate::rc_unsize!(__owner=>$target))}', 'RAW_CASTS'),
}
# The calls of from_raw per file (comment-stripped, whitespace removed): the pinned callers,
# the two definitions, WeakRelease's deallocation through alloc::boxed::Box::from_raw, and
# the two Arc macros (Arc is not covered by the Rc induction).
FROM_RAW_COUNTS = {S: 4, C: 3, V: 2, T: 1, U: 4}
ARC_MACROS = {(U, 'arc_unsize'): 'unsafe{$crate::sync::Arc::from_raw(core::ptr::NonNull::new_unchecked(__coerced))}',
              (U, 'arc_weak_unsize'): 'unsafe{$crate::sync::Weak::from_raw(__coerced)}'}

# Condition 1: every handle pointer source of the credit inventory, by key.
SOURCES = {
    ('handle', S, 'Allocation<C,P>', 'finish', 'Strong{ptr:ptr}'): 'finish',
    ('handle-write', V, 'Strong<T,C,P>', 'try_make_mut', '*this=a.finish(ptr)'): 'finish',
    ('handle', S, 'Strong<T,C,P>', 'try_clone', 'Strong{ptr:this.ptr}'): 'copy',
    ('handle', S, 'Strong<T,C,P>', 'try_downgrade', 'Weak{ptr:Some(this.ptr)}'): 'copy',
    ('handle', S, 'Weak<T,C,P>', 'try_clone', 'Weak{ptr:self.ptr}'): 'copy',
    ('handle', S, 'Weak<T,C,P>', 'try_upgrade', 'Strong{ptr:ptr}'): 'copy',
    ('handle', S, 'Strong<T,C,P>', 'try_new_cyclic_in', 'Strong{ptr:ptr}'): 'inline',
    ('handle', S, 'Strong<T,C,P>', 'try_new_cyclic_in', 'Weak{ptr:Some(ptr)}'): 'inline',
    ('handle', S, 'Strong<T,C,P>', 'try_init_cyclic_in', 'Strong{ptr:ptr}'): 'inline',
    ('handle', S, 'Strong<T,C,P>', 'try_init_cyclic_in', 'Weak{ptr:Some(ptr)}'): 'inline',
    ('handle-write', V, 'Strong<T,C,P>', 'try_make_mut', 'this.ptr=ptr'): 'inline',
    ('handle', S, 'Strong<T,C,P>', 'from_raw', 'Strong{ptr:ptr}'): 'from-raw',
    ('handle', S, 'Weak<T,C,P>', 'from_raw', 'Weak{ptr:ptr}'): 'from-raw',
    ('handle', S, 'Weak<T,C,P>', 'new', 'Weak{ptr:None}'): 'empty',
}
# The copy sources: the statement that reads the pointer of the live handle.
COPIES = {
    (S, 'Strong<T,C,P>', 'try_clone'): 'Ok(Self{ptr:this.ptr,',
    (S, 'Strong<T,C,P>', 'try_downgrade'): 'Ok(Weak{ptr:Some(this.ptr),',
    (S, 'Weak<T,C,P>', 'try_clone'): 'Ok(Self{ptr:self.ptr,',
    (S, 'Weak<T,C,P>', 'try_upgrade'): 'letSome(ptr)=self.ptrelse{',
}
# Every call of finish, and the definition of its argument from the same guard.
FINISH = {
    (S, 'Strong<T,C,P>', 'try_new_in'): ('allocation', 'letptr=allocation.ptr.cast::<Control<C,P,T>>();'),
    (S, 'Strong<T,C,P>', 'try_init_in'): ('allocation', 'letptr=allocation.ptr.cast::<Control<C,P,T>>();'),
    (S, 'Strong<T,C,P>', 'try_new_zeroed_in'): ('a', 'letp=a.ptr.cast::<Control<C,P,MaybeUninit<T>>>();'),
    ('src/shared/convert.rs', 'Strong<T,C,P>', 'try_from_box_with'):
        ('a', 'letptr=matchunsafe{control_from_value::<T,C,P>(value.as_ref(),a.ptr)}{'),
    ('src/shared/convert.rs', 'Strong<T,C,P>', 'try_from_ref_in'): ('a', 'letptr=unsafe{source.control::<C,P>(a.ptr)};'),
    ('src/shared/convert.rs', 'Strong<[T],C,P>', 'try_from_std_vec_in'):
        ('a', 'letptr=unsafe{value.as_slice().control::<C,P>(a.ptr)};'),
    (V, 'Strong<T,C,P>', 'try_clone_payload_with'): ('a', 'letptr=unsafe{this.as_ref().control::<C,Q>(a.ptr)};'),
    (V, 'Strong<T,C,P>', 'try_make_mut'): ('a', 'letptr=unsafe{this.as_ref().control::<C,P>(a.ptr)};'),
    (V, 'Strong<[T],C,P>', 'try_copy_from_slice_in'): ('a', 'letptr=unsafe{source.control::<C,P>(a.ptr)};'),
    (V, 'Strong<[T],C,P>', 'try_from_slice_in'): ('a', 'letptr=unsafe{source.control::<C,P>(a.ptr)};'),
    (V, 'Strong<[T],C,P>', 'try_from_vec_in'): ('a', 'letptr=unsafe{source.as_slice().control::<C,P>(a.ptr)};'),
    (V, 'Strong<[T],C,P>', 'uninit_slice'):
        ('a', 'letraw=NonNull::slice_from_raw_parts(a.ptr.cast::<MaybeUninit<T>>(),len);'
              'letptr=unsafe{NonNull::new_unchecked(raw.as_ptr()as*mutControl<C,P,[MaybeUninit<T>]>)};'),
    (V, 'Strong<str,C,P>', 'try_from_str_in'): ('a', 'letptr=unsafe{source.control::<C,P>(a.ptr)};'),
}
CYCLIC_HEAD = ('leta=Allocation::<C,P>::new(Layout::new::<T>(),policy,0,false).map_err(InitError::Storage)?;'
               'letptr=a.ptr.cast::<Control<C,P,T>>();core::mem::forget(a);letweak=Weak{ptr:Some(ptr),marker:PhantomData};')
CYCLIC_TAIL = 'core::mem::forget(weak);Ok(Self{ptr,marker:PhantomData})}'
# Question A: the three inline finish sites. Each: the fragments in order, and the
# end of the region after the forget in which the guard may not occur.
INLINE = {
    (S, 'Strong<T,C,P>', 'try_new_cyclic_in'): dict(
        order=['{' + CYCLIC_HEAD, 'unsafe{data(ptr).write(value);let(strong,weak)=counts(ptr);strong.publish(weak);}', CYCLIC_TAIL],
        forget='core::mem::forget(a);', until=None),
    (S, 'Strong<T,C,P>', 'try_init_cyclic_in'): dict(
        order=['{' + CYCLIC_HEAD, 'slot.finish().map_err(InitError::Storage)?;unsafe{let(strong,weak)=counts(ptr);strong.publish(weak);}',
               CYCLIC_TAIL],
        forget='core::mem::forget(a);', until=None),
    (V, 'Strong<T,C,P>', 'try_make_mut'): dict(
        order=['leta=Allocation::<C,P>::new(layout,Self::allocation_policy(this).try_clone()?,1,false)?;',
               'letptr=unsafe{this.as_ref().control::<C,P>(a.ptr)};',
               'ifunsafe{counts(old).0.take_last()}{',
               'this.ptr=ptr;core::mem::forget(a);drop(WeakRelease(old));}else{'],
        forget='core::mem::forget(a);', until='}else{'),
}
# Condition 3: the assertion the credit harness makes in both cyclic branches.
NO_UPGRADE = 'assert!(matches!(weak.try_upgrade(),Ok(None)));'
CYCLIC_HARNESS = 'credit_cyclic_constructors_publish_one_strong_credit'

H = dict(
    GET_MUT='handle_get_mut_writes_the_payload_place',
    CONSUME='handle_consuming_functions_read_the_payload_place',
    MAKE_MUT='handle_make_mut_moves_the_payload_bytes',
    INIT_SLICE='handle_init_slice_writes_every_element',
    SLICE_CASTS='handle_slice_casts_keep_the_payload_place',
    ASSUME_INIT='handle_assume_init_keeps_the_payload_place',
    RAW_CASTS='handle_unsizing_and_raw_casts_keep_the_payload_place',
)
HARNESSES = tuple(H.values())
PIN_ITEMS = {
    'unique': '57b0977f3212a47caf8a0acb42dc7ff8f1d7329ba8627d0a57f48e6b18785ee5',
    'handle_get_mut_writes_the_payload_place': '3472ed85697a12c3fe48e9d87c0d057529b3fe54c1a1070727db1fe7c960398b',
    'consume': '513e4dc3faa02665e4afec39d0b642e7bfe6bab50bfe4699d7e1d51f795b5fd6',
    'handle_consuming_functions_read_the_payload_place': '0c7605d6d2fa38730d46662762ef35e21d25f4be0522a6fd6b4419f4699178cc',
    'handle_make_mut_moves_the_payload_bytes': 'c4e0b03f1a6307c629bb0fcf29553aac7191e647261aaabbdccf7e8c2871e352',
    'handle_init_slice_writes_every_element': '58f32d99b5e27761b287105600afe7d6445d90a928b1764b44393d5f6500aff4',
    'handle_slice_casts_keep_the_payload_place': '684a1da477c935b8c89853e63e27fe023e55158eab7524d209c2b84abb40c81f',
    'handle_assume_init_keeps_the_payload_place': '78481acb0d498f64862b162b94dbd264cce7b042a1708af27eb248e6277c9e71',
    'handle_unsizing_and_raw_casts_keep_the_payload_place': '17ceee0004146827d5f9a3a617571236da88dffefb1f348af40fe21ae38926c5',
}
I_SIZED = 'T = u64 and a 64-aligned type; Rc, Unmetered'
VALUE = 'shared_value_caller'


def r(contract, callee, instantiation, harnesses, cyclic=False, block=None):
    return dict(contract=contract, callee=callee, instantiation=instantiation, harnesses=list(harnesses),
                cyclic=cyclic, block=block)


A = 'allocation_'
# The 12 rows of group (a): (file, context, function) -> rows. `harnesses` names the
# harnesses that run the function (handle, credit or allocation ones, fully named).
ROWS = {
    (S, 'Strong<T,C,P>', 'try_unwrap'): [r(VALUE, 'data(this.ptr).read()', I_SIZED, [MODULE + H['CONSUME']])],
    (S, 'Strong<T,C,P>', 'into_inner'): [r(VALUE, 'data(this.ptr).read()', I_SIZED, [MODULE + H['CONSUME']])],
    (S, 'Strong<T,C,P>', 'get_mut'): [r(VALUE, '&mut*data(this.ptr)', I_SIZED, [MODULE + H['GET_MUT']])],
    (S, '', 'drop_slow'): [r(VALUE, 'core::ptr::drop_in_place(data(ptr))', I_SIZED, [MODULE + H['CONSUME']])],
    (T, 'Strong<T,C,P>', 'as_ref'): [r(VALUE, '&*data(self.ptr)', I_SIZED, [MODULE + H['GET_MUT'], MODULE + H['CONSUME']])],
    (V, 'Strong<T,C,P>', 'try_make_mut'): [
        r(VALUE, '&mut*data(this.ptr)', 'T = u64; Rc, Unmetered', [MODULE + H['MAKE_MUT']], block='unsafe{&mut*data(this.ptr)}'),
        r('shared_bytes_copy_caller', 'core::ptr::copy_nonoverlapping(data(old).cast::<u8>(),a.data(),layout.size())',
          'T = u64; Rc, Unmetered', [MODULE + H['MAKE_MUT']])],
    (S, 'Strong<T,C,P>', 'try_new_cyclic_in'): [
        r(VALUE, 'data(ptr).write(value)', 'T = u64; Rc, Unmetered', [cc.MODULE + CYCLIC_HARNESS, ac.MODULE + A + 'unwritten_and_cyclic_constructors_place_the_payload'],
          cyclic=True)],
    (S, 'Strong<T,C,P>', 'try_init_cyclic_in'): [
        r(VALUE, 'crate::init::InitSlot::new(NonNull::new_unchecked(data(ptr)))', 'T = u64; Rc, Unmetered',
          [cc.MODULE + CYCLIC_HARNESS, ac.MODULE + A + 'unwritten_and_cyclic_constructors_place_the_payload'], cyclic=True)],
    (V, 'Strong<[T],C,P>', 'try_init_slice_in'): [
        r('shared_prefix_driver', 'crate::init::prefix::initialize(ptr,len,&mutinitialize)', '[u64] of every length 0 to 2; Rc, Unmetered',
          [MODULE + H['INIT_SLICE']]),
        r('shared_payload_extent', 'Strong::<[MaybeUninit<T>],C,P>::assume_init(owner)', '[u64] of every length 0 to 2; Rc, Unmetered',
          [MODULE + H['INIT_SLICE']])],
}
CR = 'shared::proofs::credit::'
# Owner decision of 2026-12-09, item 2 (`10142d6`): the 8 typed-transfer and Rc macro rows.
# Each names the question-B pin of the cast it performs (FROM_RAW), the handle harness that
# reads the payload through the new handle, and the credit harness that runs the conversion.
TRANSFER = {
    (C, 'Strong<[T],C,P>', 'try_into_array'): r('shared_payload_extent', 'Strong::from_raw(ptr)', '[u64] of length 1 and 2, N = 2; Rc, Unmetered',
        [MODULE + 'handle_slice_casts_keep_the_payload_place', CR + 'credit_converting_constructors_start_with_one_strong_credit']),
    (C, 'Strong<[T],C>', 'try_default'): r('shared_payload_extent', 'Strong::<[MaybeUninit<T>],C>::assume_init(empty)', '[u64] of length 0; Rc, Unmetered',
        [MODULE + 'handle_assume_init_keeps_the_payload_place']),
    (T, '', 'downcast'): r('shared_typed_transfer', 'Strong::from_raw(ptr)', 'u64 as dyn Any; Rc, Unmetered',
        [MODULE + 'handle_unsizing_and_raw_casts_keep_the_payload_place', CR + 'credit_unsizing_and_downcast_keep_the_credit']),
    (U, '', 'rc_unsize'): r('shared_header_caller', '$crate::rc::Rc::from_raw(core::ptr::NonNull::new_unchecked(__coerced))', 'u64 as dyn Any; Rc, Unmetered',
        [MODULE + 'handle_unsizing_and_raw_casts_keep_the_payload_place', CR + 'credit_unsizing_and_downcast_keep_the_credit']),
    (U, '', 'rc_weak_unsize'): r('shared_typed_transfer', '$crate::rc::Weak::from_raw(__coerced)', 'u64 as dyn Any; Rc, Unmetered',
        [MODULE + 'handle_unsizing_and_raw_casts_keep_the_payload_place', CR + 'credit_unsizing_and_downcast_keep_the_credit']),
    (V, 'Strong<MaybeUninit<T>,C,P>', 'assume_init'): r('shared_typed_transfer', 'Strong::from_raw(ptr)', 'u64; Rc, Unmetered',
        [MODULE + 'handle_assume_init_keeps_the_payload_place', CR + 'credit_sized_constructors_start_with_one_strong_credit']),
    (V, 'Strong<[MaybeUninit<T>],C,P>', 'assume_init'): r('shared_typed_transfer', 'Strong::from_raw(ptr)', '[u64] of length 0 and 2; Rc, Unmetered',
        [MODULE + 'handle_assume_init_keeps_the_payload_place', CR + 'credit_slice_constructors_start_with_one_strong_credit']),
}
# pin_rc_unsize: its two blocks are one entry each.
PIN_BLOCKS = ('$crate::shared::Pinned::into_inner_unchecked(__pinned)', '$crate::rc::Rc::into_pin_unchecked($crate::rc_unsize!(__owner=>$target))')
TRANSFER_PINS = {  # row function -> the FROM_RAW key of the cast it performs
    'try_into_array': (C, 'try_into_array'), 'try_default': (V, 'assume_init[]'), 'downcast': (T, 'downcast'),
    'rc_unsize': (U, 'rc_unsize'), 'rc_weak_unsize': (U, 'rc_weak_unsize'), 'pin_rc_unsize': (U, 'pin_rc_unsize'),
    ('assume_init', 'Strong<MaybeUninit<T>,C,P>'): (V, 'assume_init'), ('assume_init', 'Strong<[MaybeUninit<T>],C,P>'): (V, 'assume_init[]'),
}
# The call each harness must contain for each row function (whitespace removed).
TRANSFER_RUNS = {
    'try_into_array': 'Rc::<[u64]>::try_into_array::<2>(', 'try_default': '<Rc<[u64]>ascrate::TryDefault>::try_default()',
    'downcast': 'Rc::<dyncore::any::Any>::downcast::<u64>(', 'rc_unsize': 'crate::rc_unsize!(', 'rc_weak_unsize': 'crate::rc_weak_unsize!(',
    'pin_rc_unsize': 'crate::pin_rc_unsize!(', 'assume_init': '::assume_init(',
}
ROWS.update({key: [entry] for key, entry in TRANSFER.items()})
ROWS[(U, '', 'pin_rc_unsize')] = [
    r('shared_payload_extent', block, 'u64 as dyn Any, pinned; Rc, Unmetered',
      [MODULE + 'handle_unsizing_and_raw_casts_keep_the_payload_place', CR + 'credit_unsizing_and_downcast_keep_the_credit'], block='{' + block + '}')
    for block in PIN_BLOCKS]


def check_transfers(root):
    """Item 2 of 2026-12-09: each transfer row's cast is a question-B pin, and every harness it
    names runs its function (the credit harness and the handle harness)."""
    handle = check_proofs(root)
    credit = cc.items((Path(root) / cc.PROOFS).read_text())
    for (file, context, function), entries in ROWS.items():
        if function not in TRANSFER_RUNS:
            continue
        pin = TRANSFER_PINS.get((function, context)) or TRANSFER_PINS.get(function)
        assert pin in FROM_RAW, ('transfer row without a question-B pin', function)
        for entry in entries:
            for name in entry['harnesses']:
                short = name.rsplit('::', 1)[1]
                body = handle.get(short) or credit.get(short)
                assert body and TRANSFER_RUNS[function] in body, ('transfer harness does not run its function', function, short)
    return sorted({k[2] for k in ROWS if k[2] in TRANSFER_RUNS})


# try_make_mut holds two `&mut *data(this.ptr)` blocks (the unique return and the final one).
MAKE_MUT_BLOCKS = 2


def check_sources(root, sources=None):
    """Condition 1 on the source: every handle pointer source is pinned and admitted."""
    sources = SOURCES if sources is None else sources
    found = {k: n for k, n in cc.inventory(root).items() if k[0] in ('handle', 'handle-write')}
    missing = sorted(k for k in found if k not in sources)
    assert not missing, ('handle pointer from a source outside the pinned writer set', missing)
    gone = sorted(k for k in sources if k not in found)
    assert not gone, ('handle source entry without a site', gone)
    bodies = ac.bodies(root)
    body = lambda where: ''.join(bodies.get(where, ()))
    for key, kind in sources.items():
        where = key[1:4]
        if kind == 'copy':
            assert COPIES.get(where) and COPIES[where] in body(where), ('copy source changed', where)
        elif kind == 'inline':
            assert where in INLINE, ('inline source outside the three accepted sites', where)
        elif kind == 'finish':
            pass
        elif kind == 'from-raw':
            assert where[2] == 'from_raw' and where[1] in ('Strong<T,C,P>', 'Weak<T,C,P>'), ('from_raw source elsewhere', key)
            assert B_DECIDED, ('from_raw source while question B is open', key)
        else:
            assert kind == 'empty' and key[4] == 'Weak{ptr:None}', ('unknown handle source', key)
    # Every finish call: its argument is defined, as pinned, from the same guard.
    calls = {}
    for where, texts in bodies.items():
        for text in texts:
            for guard, argument in re.findall(r'(\w+)\.finish\((\w+)\)', text):
                calls.setdefault(where, []).append((guard, argument, text))
    calls.pop((S, 'Allocation<C,P>', 'finish'), None)
    assert set(calls) == set(FINISH), ('finish call set changed', sorted(set(calls) ^ set(FINISH)))
    for where, found_calls in calls.items():
        guard, definition = FINISH[where]
        for g, argument, text in found_calls:
            assert g == guard and definition in text and ('let' + argument + '=') in definition \
                and (guard + '.ptr') in definition, ('finish argument not derived from its own guard as pinned', where)
    check_inline(root, bodies)
    check_from_raw(root)
    return found


def check_inline(root, bodies=None):
    """Question A: each inline site has its fragments in order, the guard's forget,
    and no use of the guard after the forget (to the end of its region)."""
    bodies = ac.bodies(root) if bodies is None else bodies
    for where, pin in INLINE.items():
        texts = bodies.get(where, ())
        assert len(texts) == 1, ('inline site missing', where)
        text = texts[0]
        at = 0
        for fragment in pin['order']:
            index = text.find(fragment, at)
            assert index >= 0, ('inline finish site changed', where, fragment[:60])
            at = index + len(fragment)
        start = text.index(pin['forget']) + len(pin['forget'])
        assert text.count(pin['forget']) == 1, ('inline site forgets its guard more than once', where)
        end = text.index(pin['until'], start) if pin['until'] else len(text)
        assert not re.search(r'(?<![A-Za-z0-9_.])a(?![A-Za-z0-9_])', text[start:end]), ('guard used after its forget', where)
    return sorted(INLINE)


def check_from_raw(root):
    """Question B: every from_raw call of the shared files is a pinned library caller,
    a definition, the deallocation of WeakRelease, or an Arc macro; each pinned cast is on
    the source and has its harness."""
    texts = {f: compact(strip_comments((Path(root) / f).read_text())) for f in FROM_RAW_COUNTS}
    counts = {f: text.count('from_raw(') for f, text in texts.items()}
    assert counts == FROM_RAW_COUNTS, ('from_raw call set changed', counts)
    assert texts[S].count('pubunsafefnfrom_raw(') == 2 and texts[S].count('alloc::boxed::Box::from_raw(') == 1
    for (file, function), (cast, harness) in FROM_RAW.items():
        assert texts[file].count(cast) == 1, ('pinned from_raw cast changed', file, function)
        assert harness in H, ('from_raw caller without a harness', function)
    for (file, name), text in ARC_MACROS.items():
        assert texts[file].count(text) == 1, ('Arc macro changed', name)
    return sorted(f for _, f in FROM_RAW)


def check_initialization(root):
    """Condition 3: both cyclic branches of the pinned credit harness assert no upgrade
    during the callback; publication follows the payload write (INLINE order)."""
    found = cc.items((Path(root) / cc.PROOFS).read_text())
    body = found[CYCLIC_HARNESS]
    assert body.count(NO_UPGRADE) >= 2, ('a cyclic branch of the credit harness does not assert no upgrade', CYCLIC_HARNESS)
    assert body.count('try_new_cyclic(') == 1 and body.count('try_init_cyclic_in(') == 1
    return True


def check_proofs(root, pins=None):
    pins = PIN_ITEMS if pins is None else pins
    text = (Path(root) / PROOFS).read_text()
    found = cc.items(text)
    digests = {name: hashlib.sha256(body.encode()).hexdigest() for name, body in found.items()}
    assert digests == pins, ('handle proof item differs from its pin',
                             sorted(n for n in set(digests) | set(pins) if digests.get(n) != pins.get(n)))
    stripped = re.sub(r'\s+', '', strip_comments(text))
    for word in ('kani::assume', 'kani::any_where', 'kani::stub'):
        assert word not in stripped, ('the handle proofs may not use', word)
    proofs = set(re.findall(r'#\[kani::proof\](?:\s*#\[kani::unwind\(\d+\)\])?\s*fn\s+(\w+)', strip_comments(text)))
    assert proofs == set(HARNESSES), ('harness set differs from the table', sorted(proofs ^ set(HARNESSES)))
    module = re.sub(r'\s+', '', (Path(root) / 'src/shared/proofs.rs').read_text())
    assert module.count('#[path="handle_proofs.rs"]modhandle;') == 1, 'handle proofs not included'
    return found


def row(contract, site):
    key = (site.get('file'), compact(site.get('context')), site.get('function'))
    block = compact(site.get('expression'))
    for entry in ROWS.get(key, ()):
        if entry['contract'] == contract and entry['callee'] in block and (entry['block'] is None or entry['block'] == block):
            return entry
    return None


def check_rows(root, bindings=None):
    """Every ROWS entry names bound rows of its function (try_make_mut's final and unique
    `&mut *data` blocks are one entry), and every row's harnesses are known."""
    import shared_bindings
    bindings = shared_bindings.check(root) if bindings is None else bindings
    hits = {}
    for b in bindings:
        entry = row(b['contract'], b['site'])
        if entry is not None:
            where = (b['site']['file'], compact(b['site']['context']), b['site']['function'])
            hits[(where, entry['contract'], entry['callee'])] = hits.get((where, entry['contract'], entry['callee']), 0) + 1
    proofs = set(check_proofs(root))
    credit = set(cc.items((Path(root) / cc.PROOFS).read_text()))
    allocation = set(ac.HARNESSES)
    check_transfers(root)
    for where, entries in ROWS.items():
        for entry in entries:
            count = hits.get((where, entry['contract'], entry['callee']), 0)
            expected = MAKE_MUT_BLOCKS if entry['block'] and where[2] == 'try_make_mut' else 1
            assert count == expected, ('handle row entry is not its bound rows', where, entry['contract'], count)
            for name in entry['harnesses']:
                short = name.rsplit('::', 1)[1]
                assert short in proofs | credit | allocation, ('unknown harness of a handle row', name)
            assert not entry['cyclic'] or where in INLINE, ('cyclic row outside the inline sites', where)
    return sum(hits.values())


HANDLE_CHECKED = 'handle-closure:checked'


def needed():
    """Everything a row of the basis relies on, as names in the certificate's verified set."""
    import premise_status as ps
    return ([HANDLE_CHECKED, ps.CREDIT_CHECKED, ps.ALLOCATION_CHECKED]
            + ['kani:' + qualify(n) for n in HARNESSES] + ['kani-control:' + c[0] for c in KANI_CONTROLS]
            + ['kani:' + cc.qualify(n) for n in cc.HARNESSES] + ['kani-control:' + c[0] for c in cc.KANI_CONTROLS]
            + ['kani:' + ac.qualify(n) for n in ac.HARNESSES] + ['kani-control:' + c[0] for c in ac.KANI_CONTROLS])


def status(verified, root=ROOT):
    """What blocks the rows: an undecided question B, then any missing piece of evidence."""
    blocked = [] if B_DECIDED else ['question B (from_raw sources) is open']
    blocked += [x for x in needed() if x not in verified]
    return dict(state='blocked' if blocked else 'ready', blocked=blocked)


def basis(contract, site, verified):
    """TRUST_BASIS for a row of ROWS while every condition holds, else None. Every handle can be
    one a user rebuilt by the public unsafe from_raw (question B, source 1), so the rows take
    the +trust form (item public-unsafe-caller)."""
    if not B_DECIDED or site is None or row(contract, site) is None:
        return None
    if not all(x in verified for x in needed()):
        return None
    return TRUST_BASIS


def qualify(name):
    return MODULE + name


def check_cast_pin(root):
    """Control: a cast that differs from its pin is refused."""
    saved = dict(FROM_RAW)
    try:
        FROM_RAW[(C, 'into_slice')] = (saved[(C, 'into_slice')][0].replace('raw.as_ptr()', 'raw.as_ptr().byte_add(8)'), 'SLICE_CASTS')
        return check_from_raw(root)
    finally:
        FROM_RAW.clear()
        FROM_RAW.update(saved)


def check_transfer_change(root, what):
    """Controls: a transfer row whose harness does not run its function, or whose cast has no pin."""
    key = (C, 'Strong<[T],C>', 'try_default')
    saved_rows, saved_pins = dict(ROWS), dict(TRANSFER_PINS)
    try:
        if what == 'harness':
            entry = dict(ROWS[key][0], harnesses=[MODULE + 'handle_get_mut_writes_the_payload_place'])
            ROWS[key] = [entry]
        else:
            TRANSFER_PINS['try_default'] = (V, 'not-a-pin')
        return check_transfers(root)
    finally:
        ROWS.clear()
        ROWS.update(saved_rows)
        TRANSFER_PINS.clear()
        TRANSFER_PINS.update(saved_pins)


TEXT_CONTROLS = (
    ('handle-from-another-source', S, '    pub fn ptr_eq(this: &Self, other: &Self) -> bool {\n',
     '    pub fn dangling_alias(this: &Self) -> Self {\n        let _ = this;\n        Self { ptr: NonNull::dangling(), marker: PhantomData }\n    }\n'
     '    pub fn ptr_eq(this: &Self, other: &Self) -> bool {\n', 'handle pointer from a source outside the pinned writer set'),
    ('handle-pointer-offset', S, '        Ok(Self {\n            ptr: this.ptr,\n',
     '        Ok(Self {\n            ptr: unsafe { this.ptr.byte_add(0) },\n', 'handle pointer from a source outside the pinned writer set'),
    ('finish-argument-offset', S, '        let ptr = allocation.ptr.cast::<Control<C, P, T>>();\n        // SAFETY: exact T layout',
     '        let ptr = unsafe { allocation.ptr.byte_add(8) }.cast::<Control<C, P, T>>();\n        // SAFETY: exact T layout',
     'finish argument not derived from its own guard as pinned'),
    ('inline-forget-removed', S, '        let ptr = a.ptr.cast::<Control<C, P, T>>();\n        core::mem::forget(a);\n        let weak = Weak {\n            ptr: Some(ptr),\n            marker: PhantomData,\n        };\n        let value',
     '        let ptr = a.ptr.cast::<Control<C, P, T>>();\n        let weak = Weak {\n            ptr: Some(ptr),\n            marker: PhantomData,\n        };\n        core::mem::forget(a);\n        let value',
     'inline finish site changed'),
    ('inline-pointer-from-another-source', S, '        let ptr = a.ptr.cast::<Control<C, P, T>>();\n        core::mem::forget(a);\n        let weak = Weak {\n            ptr: Some(ptr),\n            marker: PhantomData,\n        };\n        // SAFETY: allocation is held',
     '        let ptr = NonNull::<Control<C, P, T>>::dangling();\n        core::mem::forget(a);\n        let weak = Weak {\n            ptr: Some(ptr),\n            marker: PhantomData,\n        };\n        // SAFETY: allocation is held',
     'inline finish site changed'),
    ('inline-guard-used-after-forget', V, '            this.ptr = ptr;\n            core::mem::forget(a);\n            drop(WeakRelease(old));',
     '            this.ptr = ptr;\n            core::mem::forget(a);\n            drop(WeakRelease(old));\n            let _ = &a;',
     'inline finish site changed'),
    ('library-from-raw-caller-added', S, '    pub fn ptr_eq(this: &Self, other: &Self) -> bool {\n',
     '    pub fn rebuild(this: Self) -> Self {\n        unsafe { Self::from_raw(Self::into_raw(this)) }\n    }\n'
     '    pub fn ptr_eq(this: &Self, other: &Self) -> bool {\n', 'from_raw call set changed'),
    ('cyclic-publication-before-the-write', S, '            data(ptr).write(value);\n            let (strong, weak) = counts(ptr);\n            strong.publish(weak);',
     '            let (strong, weak) = counts(ptr);\n            strong.publish(weak);\n            data(ptr).write(value);',
     'inline finish site changed'),
)
# Product defects a harness must detect: (name, file, old, new, harness module path).
KANI_CONTROLS = (
    ('handle-payload-offset', S, '        Some(unsafe { &mut *data(this.ptr) })',
     '        Some(unsafe { &mut *data(this.ptr).byte_add(1) })', MODULE + H['GET_MUT']),
    ('handle-cyclic-read-before-initialization', S,
     '        let mut slot = unsafe { crate::init::InitSlot::new(NonNull::new_unchecked(data(ptr))) };\n        initialize(&weak, &mut slot)',
     '        let mut slot = unsafe { crate::init::InitSlot::new(NonNull::new_unchecked(data(ptr))) };\n'
     '        unsafe {\n            let (strong, weak) = counts(ptr);\n            strong.publish(weak);\n        }\n        initialize(&weak, &mut slot)',
     cc.MODULE + CYCLIC_HARNESS),
    # Question B: one product-defect control per library cast (a wrong offset or a wrong length).
    ('cast-into-slice-offset', C, '        let pointer: *mut Control<C, P, [T]> = raw.as_ptr();',
     '        let pointer: *mut Control<C, P, [T]> = unsafe { raw.as_ptr().byte_add(8) };', MODULE + H['SLICE_CASTS']),
    ('cast-try-into-array-length', C, '        if this.len() != N {', '        if this.len() > N {', MODULE + H['SLICE_CASTS']),
    ('cast-into-bytes-offset', C, '                raw.as_ptr() as *mut Control<C, P, [u8]>',
     '                raw.as_ptr().byte_add(8) as *mut Control<C, P, [u8]>', MODULE + H['SLICE_CASTS']),
    ('cast-assume-init-offset', V, '        let ptr = Self::into_raw(this).cast::<Control<C, P, T>>();\n        // SAFETY: same layout/receipt',
     '        let ptr = unsafe { Self::into_raw(this).byte_add(8) }.cast::<Control<C, P, T>>();\n        // SAFETY: same layout/receipt',
     MODULE + H['ASSUME_INIT']),
    ('cast-assume-init-slice-offset', V, 'NonNull::new_unchecked(raw.as_ptr() as *mut Control<C, P, [T]>)',
     'NonNull::new_unchecked(raw.as_ptr().byte_add(8) as *mut Control<C, P, [T]>)', MODULE + H['ASSUME_INIT']),
    ('cast-downcast-offset', T, '                let ptr = Self::into_raw(this).cast::<Control<C, P, T>>();',
     '                let ptr = unsafe { Self::into_raw(this).byte_add(8) }.cast::<Control<C, P, T>>();', MODULE + H['RAW_CASTS']),
    ('cast-decrement-offset', S, '        drop(unsafe { Self::from_raw(ptr) });', '        drop(unsafe { Self::from_raw(ptr.byte_add(8)) });',
     MODULE + H['RAW_CASTS']),
    ('cast-rc-unsize-offset', U, '$crate::shared::count::LocalCount, _, $target> =\n            __raw.as_ptr();',
     '$crate::shared::count::LocalCount, _, $target> =\n            unsafe { __raw.as_ptr().byte_add(8) };', MODULE + H['RAW_CASTS']),
    ('cast-rc-weak-unsize-offset', U, '$crate::shared::count::LocalCount, _, $target> =\n                __ptr.as_ptr();',
     '$crate::shared::count::LocalCount, _, $target> =\n                unsafe { __ptr.as_ptr().byte_add(8) };', MODULE + H['RAW_CASTS']),
    ('handle-make-mut-copy-shifted', V, 'core::ptr::copy_nonoverlapping(data(old).cast::<u8>(), a.data(), layout.size());',
     'core::ptr::copy_nonoverlapping(data(old).cast::<u8>().add(1), a.data(), layout.size());', MODULE + H['MAKE_MUT']),
)


def controls(root=ROOT):
    results = []
    for name, file, old, new, message in TEXT_CONTROLS:
        with tempfile.TemporaryDirectory(prefix='handle-control-') as tmp:
            cc.copy(root, tmp)
            cc.edit(tmp, file, old, new)
            try:
                check_sources(tmp)
            except AssertionError as error:
                assert message in str(error), ('control refused for another reason', name, str(error)[:300])
                results.append(dict(name=name, refused=message))
            else:
                raise AssertionError(('control accepted', name))
    for name, call, message in (
            ('source-table-entry-without-a-site', lambda: check_sources(root, {**SOURCES, ('handle', S, 'Strong<T,C,P>', 'as_ptr', 'Strong{ptr:x}'): 'copy'}),
             'handle source entry without a site'),
            ('from-raw-elsewhere', lambda: check_sources(root, {**SOURCES, ('handle', S, 'Strong<T,C,P>', 'try_clone', 'Strong{ptr:this.ptr}'): 'from-raw'}),
             'from_raw source elsewhere'),
            ('cast-without-its-pin', lambda: check_cast_pin(root), 'pinned from_raw cast changed'),
            ('transfer-harness-not-running-its-function', lambda: check_transfer_change(root, 'harness'), 'transfer harness does not run its function'),
            ('transfer-row-without-a-pin', lambda: check_transfer_change(root, 'pin'), 'transfer row without a question-B pin'),
            ('inline-outside-the-three', lambda: check_sources(root, {**SOURCES, ('handle', S, 'Strong<T,C,P>', 'try_clone', 'Strong{ptr:this.ptr}'): 'inline'}),
             'inline source outside the three accepted sites')):
        try:
            call()
        except AssertionError as error:
            assert message in str(error), ('control refused for another reason', name, str(error)[:300])
            results.append(dict(name=name, refused=message))
        else:
            raise AssertionError(('control accepted', name))
    return results


def kani(root=ROOT, out=None):
    out = Path(out or ROOT / 'target/verification/shared/handle')
    out.mkdir(parents=True, exist_ok=True)
    import subprocess
    command = ['cargo', 'kani', '--lib', '--exact', *[a for n in HARNESSES for a in ('--harness', qualify(n))]]
    result = subprocess.run(command, cwd=root, text=True, capture_output=True)
    log = result.stdout + result.stderr
    (out / 'kani.log').write_text(log)
    n = len(HARNESSES)
    assert result.returncode == 0 and f'Complete - {n} successfully verified harnesses, 0 failures, {n} total.' in log, log[-3000:]
    covers = re.findall(r'\*\* (\d+) of (\d+) cover properties satisfied', log)
    assert len(covers) == n and all(a == b and int(b) > 0 for a, b in covers), ('unsatisfied or missing cover', covers)
    return dict(harnesses=[qualify(x) for x in HARNESSES], covers=sum(int(b) for _, b in covers))


def kani_controls(root=ROOT, out=None):
    import subprocess
    out = Path(out or ROOT / 'target/verification/shared/handle')
    out.mkdir(parents=True, exist_ok=True)
    results = []
    with tempfile.TemporaryDirectory(prefix='handle-kani-', dir=out) as tmp:
        cc.copy(root, tmp)
        for name, file, old, new, harness in KANI_CONTROLS:
            path = Path(tmp) / file
            saved = path.read_text()
            cc.edit(tmp, file, old, new)
            result = subprocess.run(['cargo', 'kani', '--lib', '--exact', '--harness', harness], cwd=tmp, text=True, capture_output=True)
            path.write_text(saved)
            log = result.stdout + result.stderr
            (out / (name + '.log')).write_text(log)
            failed = re.findall(r'Failed Checks: ([^\n]*)', log)
            assert result.returncode and 'error[E' not in log and 'VERIFICATION:- FAILED' in log and failed, (name, log[-3000:])
            assert not any('unwinding' in f for f in failed), ('control failed on an unwinding bound', name, failed)
            results.append(dict(name=name, harness=harness, failed=failed[0][:160], detected=True))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--controls', action='store_true')
    parser.add_argument('--kani', action='store_true')
    parser.add_argument('--kani-controls', action='store_true')
    parser.add_argument('--print', action='store_true')
    a = parser.parse_args()
    if a.print:
        for name, body in cc.items((ROOT / PROOFS).read_text()).items():
            print(f'    {name!r}: {hashlib.sha256(body.encode()).hexdigest()!r},')
        return
    report = dict(sources=len(check_sources(ROOT)), inline=check_inline(ROOT), initialization=check_initialization(ROOT),
                  rows=check_rows(ROOT))
    if a.controls:
        report['controls'] = controls(ROOT)
    if a.kani:
        report['kani'] = kani(ROOT)
    if a.kani_controls:
        report['kani_controls'] = kani_controls(ROOT)
    verified = {'kani:' + n for n in report.get('kani', {}).get('harnesses', [])}
    report['status'] = status(verified)
    out = ROOT / 'target/verification/shared/handle'
    out.mkdir(parents=True, exist_ok=True)
    (out / 'summary.json').write_text(json.dumps(report, indent=2, default=list) + '\n')
    print(json.dumps(dict(sources=report['sources'], rows=report['rows'], controls=len(report.get('controls', [])),
                          harnesses=len(report.get('kani', {}).get('harnesses', [])),
                          kani_controls=len(report.get('kani_controls', [])), status=report['status']), indent=1))


if __name__ == '__main__':
    main()
