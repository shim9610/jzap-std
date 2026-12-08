#!/usr/bin/env python3
"""Closure of the shared allocation guard `Allocation<C, P>` (issue #16 unit 6).

Owner decision on question 2 of 2026-12-08 (docs/premise-proofs.md,
"Allocation as an owner"): `Allocation<C, P>` (src/shared.rs) is an
`instantiated-kani` owner, with rule A local facts, for the fresh-allocation
rows of the shared constructors, under three widenings limited to this owner:

1. whole-method harnesses at sized payload types with pointer access;
2. rows outside a function of the owner, in the shared constructor that
   holds the fresh guard (and in the crate-private unsafe function that the
   constructor hands the guard's pointer to);
3. local facts discharged at `core` callees by Kani's own pointer checks of
   the real function, not by a precondition stub of a product callee.

The owner has one literal and no writer. This script reads its sites from the
scanner (`state_sites`), compares them with the pinned table, maps each to the
harnesses of `src/shared/allocation_proofs.rs`, pins every item of that file
and refuses any assumption in it, pins the exact split of the maintained
`requires` of every contract a row is bound to, and checks for every row that
its function holds a fresh guard, is a method of the guard, or is an unsafe
function called only from functions that hold one.

It is not a solver proof for every payload type: the instantiations are
listed with every row (`ROWS`), and a row has a basis only while every
harness and every Kani product-defect control is verified
(`premise_status.allocation_basis`).
"""
import argparse
import collections
import hashlib
import json
import re
import tempfile
from pathlib import Path

import credit_closure as cc
from credit_closure import compact, strip_comments

ROOT = Path(__file__).resolve().parents[1]
PROOFS = 'src/shared/allocation_proofs.rs'
MODULE = 'shared::proofs::allocation::'
MODEL = 'tools/memory-proof/shared.verus.rs'
S, C, V = 'src/shared.rs', 'src/shared/convert.rs', 'src/shared/value.rs'
GUARD = 'Allocation<C,P>'
FRESH = r'Allocation::<C,[PQ]>::new\('
# The calls counted in the pinned function bodies: the guard's constructor and
# methods, and the unsafe functions a constructor hands the guard's pointer to.
CALLS = (r'(Allocation::<C,[PQ]>::new)\(', r'\b(?:a|allocation)\.(finish|data)\(', r'\.(control)::<', r'\.(clone_into)\(',
         r'(?<![\w.])(control_from_value)::<')
HANDED = ('control', 'clone_into', 'control_from_value')


def inventory(root):
    """Counter of (kind, file, context, function, text): the guard's literal, every forget,
    every assignment in the shared files, and the calls above in the scanner's body rows."""
    state, _ = cc.scan(root)
    found = collections.Counter()
    for row in state:
        file, context, function = row['file'], compact(row['context']), row['function']
        if file == cc.COUNTERS:
            continue
        expression, detail = compact(row['expression']), row.get('detail') or {}
        key = lambda kind, text: (kind, file, context, function, text)
        if row['kind'] == 'field' and detail.get('constructor') == 'Self' and context == GUARD:
            found[key('literal', expression)] += 1
        elif row['kind'] == 'field' and detail.get('constructor') == 'Allocation':
            found[key('literal', 'Allocation{' + expression + '}')] += 1
        elif row['kind'] == 'write':
            found[key('write', expression)] += 1
        elif row['kind'] == 'protocol_call' and compact(detail.get('callee')) == 'core::mem::forget':
            # A guard is forgotten as `self` in its own method or as the local `a`.
            if (context == GUARD and expression == 'core::mem::forget(self)') or expression in ('core::mem::forget(a)', 'core::mem::forget(allocation)'):
                found[key('forget', expression)] += 1
        elif row['kind'] == 'body':
            for pattern in CALLS:
                for name in re.findall(pattern, expression):
                    found[key('call', name)] += 1
    return found


def bodies(root):
    """(file, context, function) -> the compacted bodies of the scanner's body rows."""
    state, _ = cc.scan(root)
    out = collections.defaultdict(list)
    for row in state:
        if row['kind'] == 'body':
            out[(row['file'], compact(row['context']), row['function'])].append(compact(row['expression']))
    return out


H = dict(
    NEW='allocation_new_establishes_the_invariant_for_every_layout',
    DATA='allocation_data_is_the_payload_place',
    METERED='allocation_new_establishes_the_invariant_under_a_metered_header',
    SIZED='allocation_sized_constructors_place_the_payload',
    UNWRITTEN='allocation_unwritten_and_cyclic_constructors_place_the_payload',
    CLONED='allocation_cloning_constructors_place_the_payload',
    SLICE64='allocation_slice_constructors_place_every_element_u64',
    SLICE8='allocation_slice_constructors_place_every_element_u8',
    TEXT='allocation_text_constructors_place_every_byte',
    BOX='allocation_box_conversion_places_the_payload',
    NATIVE='allocation_native_shape_constructors_place_every_byte',
)
HARNESSES = tuple(H.values())
# Harnesses that need the `std` feature (OsStr, Path): run in a second Kani invocation with
# `--features std`; they are absent from the default build.
STD_HARNESSES = (H['NATIVE'],)
DEFAULT_HARNESSES = tuple(n for n in HARNESSES if n not in STD_HARNESSES)
I_LAYOUT = 'every valid value Layout; LocalCount with Unmetered, AtomicCount with Budget::Limited'
I_DATA = I_LAYOUT + '; Allocation::data at every size below 2^16 and alignment up to 4096'
I_SIZED = 'T = u8, u64, a three-word struct and a 64-aligned type; Rc, Unmetered'
I_CLONED = 'T = u8 and u64; Rc, Unmetered'
I_SLICE = '[u8] and [u64] of every length 0 to 2 and every content; Rc, Unmetered'
I_TEXT = 'str "" and "ab", CStr "ab"; Rc, Unmetered'
I_BOX = 'Box<u64> and Box<[u64]> of length 2; Rc, Unmetered'
I_NATIVE = 'OsStr and Path "" and "ab" (std feature); Rc, Unmetered'


def h(runs, *names):
    return dict(disposition='harness', harnesses=[H[n] for n in names], runs=runs)


# (file, context, function) -> the harnesses that run every guard site of that function.
FUNCTIONS = {
    (S, GUARD, 'new'): h('Allocation::<LocalCount,Unmetered>::new(value,Unmetered,1,kani::any())', 'NEW', 'METERED', 'DATA'),
    (S, GUARD, 'finish'): h('Rc::<T>::try_new_in(value,Unmetered)', 'SIZED', 'SLICE64'),
    (S, 'Strong<T,C,P>', 'try_new_in'): h('Rc::<T>::try_new_in(value,Unmetered)', 'SIZED'),
    (S, 'Strong<T,C,P>', 'try_init_in'): h('Rc::<T>::try_new_with_in(Unmetered,||Ok::<T,()>(value))', 'SIZED'),
    (S, 'Strong<T,C,P>', 'try_new_zeroed_in'): h('Rc::<u64>::try_new_zeroed()', 'UNWRITTEN'),
    (S, 'Strong<T,C,P>', 'try_new_cyclic_in'): h('Rc::<u64>::try_new_cyclic(|_|Ok::<u64,()>(value))', 'UNWRITTEN'),
    (S, 'Strong<T,C,P>', 'try_init_cyclic_in'): h('Rc::<u64>::try_init_cyclic_in(Unmetered,|_,slot|slot.write(value).map_err(|_|()))', 'UNWRITTEN'),
    (C, 'Strong<T,C,P>', 'try_from_box_with'): h('Rc::<u64>::try_from_box_with(boxed,Unmetered)', 'BOX'),
    (C, 'Strong<T,C,P>', 'try_from_ref_in'): h('Rc::<T>::try_from_ref(&value)', 'CLONED', 'TEXT'),
    (C, 'Strong<[T],C,P>', 'try_from_std_vec_in'): h('Rc::<[T]>::try_from_std_vec(standard)', 'SLICE64', 'SLICE8'),
    (V, 'Strong<T,C,P>', 'try_clone_payload_with'): h('Rc::try_clone_payload_with(&owner,Unmetered)', 'CLONED'),
    (V, 'Strong<T,C,P>', 'try_make_mut'): h('Rc::try_make_mut(&mutalias)', 'CLONED'),
    (V, 'Strong<[T],C,P>', 'uninit_slice'): h('Rc::<[u64]>::try_new_zeroed_slice(2)', 'UNWRITTEN'),
    (V, 'Strong<[T],C,P>', 'try_from_slice_in'): h('Rc::<[T]>::try_from_slice(source)', 'SLICE64', 'SLICE8'),
    (V, 'Strong<[T],C,P>', 'try_copy_from_slice_in'): h('Rc::<[T]>::try_copy_from_slice(source)', 'SLICE64', 'SLICE8'),
    (V, 'Strong<[T],C,P>', 'try_from_vec_in'): h('Rc::<[T]>::try_from_vec_in(vector)', 'SLICE64', 'SLICE8'),
    (V, 'Strong<str,C,P>', 'try_from_str_in'): h('Rc::<str>::try_from_str(text)', 'TEXT'),
}
# The pinned inventory: key -> count. Filled from `inventory` on the reviewed tree.
SITES = {
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_init_cyclic_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_init_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_init_in', 'data'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_init_in', 'finish'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_new_cyclic_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_new_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_new_in', 'data'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_new_in', 'finish'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_new_zeroed_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared.rs', 'Strong<T,C,P>', 'try_new_zeroed_in', 'finish'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<T,C,P>', 'try_from_box_with', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<T,C,P>', 'try_from_box_with', 'control_from_value'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<T,C,P>', 'try_from_box_with', 'data'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<T,C,P>', 'try_from_box_with', 'finish'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<T,C,P>', 'try_from_ref_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<T,C,P>', 'try_from_ref_in', 'clone_into'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<T,C,P>', 'try_from_ref_in', 'control'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<T,C,P>', 'try_from_ref_in', 'finish'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<[T],C,P>', 'try_from_std_vec_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<[T],C,P>', 'try_from_std_vec_in', 'control'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<[T],C,P>', 'try_from_std_vec_in', 'data'): 1,
    ('call', 'src/shared/convert.rs', 'Strong<[T],C,P>', 'try_from_std_vec_in', 'finish'): 1,
    ('call', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_clone_payload_with', 'Allocation::<C,Q>::new'): 1,
    ('call', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_clone_payload_with', 'clone_into'): 1,
    ('call', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_clone_payload_with', 'control'): 1,
    ('call', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_clone_payload_with', 'finish'): 1,
    ('call', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_make_mut', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_make_mut', 'clone_into'): 1,
    ('call', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_make_mut', 'control'): 1,
    ('call', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_make_mut', 'data'): 1,
    ('call', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_make_mut', 'finish'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'try_copy_from_slice_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'try_copy_from_slice_in', 'control'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'try_copy_from_slice_in', 'data'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'try_copy_from_slice_in', 'finish'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'try_from_slice_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'try_from_slice_in', 'clone_into'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'try_from_slice_in', 'control'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'try_from_slice_in', 'finish'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'try_from_vec_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'try_from_vec_in', 'control'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'try_from_vec_in', 'data'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'try_from_vec_in', 'finish'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'uninit_slice', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/value.rs', 'Strong<[T],C,P>', 'uninit_slice', 'finish'): 1,
    ('call', 'src/shared/value.rs', 'Strong<str,C,P>', 'try_from_str_in', 'Allocation::<C,P>::new'): 1,
    ('call', 'src/shared/value.rs', 'Strong<str,C,P>', 'try_from_str_in', 'clone_into'): 1,
    ('call', 'src/shared/value.rs', 'Strong<str,C,P>', 'try_from_str_in', 'control'): 1,
    ('call', 'src/shared/value.rs', 'Strong<str,C,P>', 'try_from_str_in', 'finish'): 1,
    ('forget', 'src/shared.rs', 'Allocation<C,P>', 'finish', 'core::mem::forget(self)'): 1,
    ('forget', 'src/shared.rs', 'Strong<T,C,P>', 'try_init_cyclic_in', 'core::mem::forget(a)'): 1,
    ('forget', 'src/shared.rs', 'Strong<T,C,P>', 'try_new_cyclic_in', 'core::mem::forget(a)'): 1,
    ('forget', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_make_mut', 'core::mem::forget(a)'): 1,
    ('literal', 'src/shared.rs', 'Allocation<C,P>', 'new', 'layout'): 1,
    ('literal', 'src/shared.rs', 'Allocation<C,P>', 'new', 'marker:PhantomData'): 1,
    ('literal', 'src/shared.rs', 'Allocation<C,P>', 'new', 'offset'): 1,
    ('literal', 'src/shared.rs', 'Allocation<C,P>', 'new', 'ptr'): 1,
    ('write', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_make_mut', '*this=a.finish(ptr)'): 1,
    ('write', 'src/shared/value.rs', 'Strong<T,C,P>', 'try_make_mut', 'this.ptr=ptr'): 1,
}
# sha256 of each comment-stripped, whitespace-free fn item of the proof file.
PIN_ITEMS = {
    'same': 'eea047bd93dc50a2714f5aca0b4d7f295a03d0e6d80246e9f32ce5083ad13cff',
    'invariant': '544d8239f504239ceb6ad302223ddfabe278f6bbdcf39e901fd6825b02b5ae3d',
    'allocation_new_establishes_the_invariant_for_every_layout': '541c6687155a837707c5499af97bd23b3bc6f73a6e75e6ce0b9506182f7ec91e',
    'allocation_data_is_the_payload_place': '4834726f7e6a1e82f7522c86ad70b50df00f10224dd2a5a5538ea7031ad46a9a',
    'allocation_new_establishes_the_invariant_under_a_metered_header': '140a4c41031980317129ac63eec1d09207fc01547e60299b33d21d8cb49ffcd1',
    'sized': 'b7ec579391a7fad727daef31833d8f582afb2efb0e4616b0dd022c75186cf9e3',
    'allocation_sized_constructors_place_the_payload': '88d7d81d14e7008e816dbd3ea48960daf9cd1a9209136ef17b10c681f5640fb3',
    'allocation_unwritten_and_cyclic_constructors_place_the_payload': 'd62f08e04029e9cb4d10195746750cd78730615e16d5a9347e1af3ee68a69fe4',
    'cloned': '12da2e256ea6e5f3e72bb6271a3f5ed3e95cfe0f8a88e72fb13d083d0af789ec',
    'allocation_cloning_constructors_place_the_payload': 'fc91cf09cdf6b00c65c7ef1d93aa448a56b3bd1bf3b5acf0540a06de04078050',
    'slices': '00c9154376345f127466f9b10d7695fe43078d422f3995c8b04b11aee0b577f9',
    'allocation_slice_constructors_place_every_element_u64': 'e15cd5e22d8defee616ea5e936f75e1c74147e8b0caacf9b6614cfc9bcfb1b2b',
    'allocation_slice_constructors_place_every_element_u8': '7cfe760d05813bdb7dac10b5d48a23a1d6228c1635ab672d2d962639df04d9cd',
    'allocation_text_constructors_place_every_byte': 'd2166ce11e90afeee5a18b3274a0e9d5a8f49ffcaec41bc7161b7931aa116725',
    'allocation_box_conversion_places_the_payload': '1603ec83f5cc68ccea30bd609510f1c0114610e17d596b9d16a0c3d9ecab346d',
    'allocation_native_shape_constructors_place_every_byte': '51b9e673aac29d28a742c216857c8f57ee955ec538a431416ce6a234c5dd5fe9',
}

KANI = 'instantiated-kani'
LOCAL = 'instantiated-kani+local'
VALUE, HEADER, BYTES, SLICE = 'shared_value_caller', 'shared_header_caller', 'shared_bytes_copy_caller', 'shared_slice_copy_caller'
CONTROL = 'unsafe{%s.control::<C,P>(a.ptr)}'
CLONE = 'unsafe{%s.clone_into(data(ptr))?;}'


def r(contract, basis, callee, instantiation, *names, block=None):
    """A row: its contract, the basis it may have, the text of the callee in its block that
    Kani checks (widening 3), the instantiation listed with it and its harnesses."""
    return dict(contract=contract, basis=basis, callee=callee, instantiation=instantiation,
                harnesses=[H[n] for n in names], block=block)


# (file, context, function) -> the rows of that function. `block` selects one unsafe block
# where the function holds several rows; otherwise the contract selects.
ROWS = {
    (S, GUARD, 'new'): [r(VALUE, LOCAL, '.as_ptr().write(Control{', I_LAYOUT, 'NEW', 'METERED')],
    (S, GUARD, 'data'): [r('shared_data_caller', KANI, 'self.ptr.as_ptr().add(self.offset)', I_DATA, 'DATA', 'NEW')],
    (S, GUARD, 'drop'): [r(VALUE, LOCAL, 'crate::storage::deallocate(self.ptr,self.layout,', I_LAYOUT, 'NEW', 'METERED')],
    (S, 'Strong<T,C,P>', 'try_new_in'): [r(VALUE, LOCAL, 'allocation.data().cast::<T>().write(value)', I_SIZED, 'SIZED')],
    (S, 'Strong<T,C,P>', 'try_init_in'): [r(VALUE, LOCAL, 'NonNull::new_unchecked(allocation.data().cast::<T>())', I_SIZED, 'SIZED')],
    (C, '', 'control_from_value'): [
        r('shared_pointer_frame', LOCAL, '.cast::<*mutu8>().write(base.as_ptr())', I_BOX, 'BOX'),
        r(VALUE, LOCAL, 'new.add(i).read()!=old.add(i).read()', I_BOX, 'BOX')],
    (C, 'Strong<T,C,P>', 'try_from_box_with'): [
        r('shared_payload_extent', LOCAL, 'control_from_value::<T,C,P>(value.as_ref(),a.ptr)', I_BOX, 'BOX'),
        r(BYTES, LOCAL, 'core::ptr::copy_nonoverlapping(source.as_ptr().cast::<u8>(),a.data(),layout.size())', I_BOX, 'BOX')],
    (C, 'Strong<[T],C,P>', 'try_from_std_vec_in'): [
        r(HEADER, LOCAL, '.control::<C,P>(a.ptr)', I_SLICE, 'SLICE64', 'SLICE8'),
        r(SLICE, LOCAL, 'core::ptr::copy_nonoverlapping(value.as_ptr(),a.data().cast::<T>(),value.len())', I_SLICE, 'SLICE64', 'SLICE8')],
    (C, 'Strong<T,C,P>', 'try_from_ref_in'): [
        r(HEADER, LOCAL, '.control::<C,P>(a.ptr)', I_CLONED + '; ' + I_TEXT, 'CLONED', 'TEXT', block=CONTROL % 'source'),
        r(HEADER, LOCAL, '.clone_into(data(ptr))', I_CLONED + '; ' + I_TEXT, 'CLONED', 'TEXT', block=CLONE % 'source')],
    (V, 'T', 'clone_into'): [r(VALUE, LOCAL, 'NonNull::new_unchecked(destination)', I_CLONED, 'CLONED')],
    (V, '[T]', 'clone_into'): [
        r(HEADER, LOCAL, 'NonNull::new_unchecked(destination.cast::<T>())', I_SLICE, 'SLICE64', 'SLICE8'),
        r('shared_prefix_driver', LOCAL, 'self.get_unchecked(index)', I_SLICE, 'SLICE64', 'SLICE8',
          block='unsafe{self.get_unchecked(index)}'),
        r('shared_prefix_driver', LOCAL, 'crate::init::prefix::initialize(ptr,self.len(),&mutinitialize)', I_SLICE, 'SLICE64', 'SLICE8',
          block='unsafe{crate::init::prefix::initialize(ptr,self.len(),&mutinitialize)}')],
    (V, 'str', 'clone_into'): [r(BYTES, LOCAL, 'core::ptr::copy_nonoverlapping(self.as_ptr(),destination.cast::<u8>(),self.len())', I_TEXT, 'TEXT')],
    (V, 'core::ffi::CStr', 'clone_into'): [
        r(BYTES, LOCAL, 'core::ptr::copy_nonoverlapping((selfas*constSelf).cast::<u8>(),dst.cast::<u8>(),Layout::for_value(self).size())', I_TEXT, 'TEXT')],
    # The byte copy of the native_shape macro (OsStr, Path); its expansion is the `clone_into`
    # that try_from_ref_in calls with the fresh guard's payload pointer.
    (V, '', 'native_shape'): [
        r(BYTES, LOCAL, 'core::ptr::copy_nonoverlapping((selfas*constSelf).cast::<u8>(),dst.cast::<u8>(),Layout::for_value(self).size())', I_NATIVE, 'NATIVE')],
    (V, 'Strong<T,C,P>', 'try_clone_payload_with'): [
        r(HEADER, LOCAL, '.control::<C,Q>(a.ptr)', I_CLONED, 'CLONED', block='unsafe{this.as_ref().control::<C,Q>(a.ptr)}'),
        r(HEADER, LOCAL, '.clone_into(data(ptr))', I_CLONED, 'CLONED', block=CLONE % 'this.as_ref()')],
    (V, 'Strong<T,C,P>', 'try_make_mut'): [
        r(HEADER, LOCAL, '.control::<C,P>(a.ptr)', I_CLONED, 'CLONED', block=CONTROL % 'this.as_ref()'),
        r(HEADER, LOCAL, '.clone_into(data(ptr))', I_CLONED, 'CLONED', block=CLONE % 'this.as_ref()')],
    (V, 'Strong<[T],C,P>', 'try_from_slice_in'): [
        r(HEADER, LOCAL, '.control::<C,P>(a.ptr)', I_SLICE, 'SLICE64', 'SLICE8', block=CONTROL % 'source'),
        r(HEADER, LOCAL, '.clone_into(data(ptr))', I_SLICE, 'SLICE64', 'SLICE8', block=CLONE % 'source')],
    (V, 'Strong<[T],C,P>', 'try_copy_from_slice_in'): [
        r(HEADER, LOCAL, '.control::<C,P>(a.ptr)', I_SLICE, 'SLICE64', 'SLICE8'),
        r(SLICE, LOCAL, 'core::ptr::copy_nonoverlapping(source.as_ptr(),a.data().cast::<T>(),source.len())', I_SLICE, 'SLICE64', 'SLICE8')],
    (V, 'Strong<[T],C,P>', 'try_from_vec_in'): [
        r(HEADER, LOCAL, '.control::<C,P>(a.ptr)', I_SLICE, 'SLICE64', 'SLICE8'),
        r(SLICE, LOCAL, 'core::ptr::copy_nonoverlapping(source.as_ptr(),a.data().cast::<T>(),source.len())', I_SLICE, 'SLICE64', 'SLICE8')],
    (V, 'Strong<str,C,P>', 'try_from_str_in'): [
        r(HEADER, LOCAL, '.control::<C,P>(a.ptr)', I_TEXT, 'TEXT', block=CONTROL % 'source'),
        r(HEADER, LOCAL, '.clone_into(data(ptr))', I_TEXT, 'TEXT', block=CLONE % 'source')],
}
# The exact split of the maintained `requires` of every contract a row is bound to (rule A,
# condition 2): the conjuncts that are the owner invariant in the words of the storage model
# (the allocation is the storage of its layout and the payload range lies inside it), and the
# local facts, each discharged at the row's callee by the Kani run of the real function.
SPLIT = {
    'shared_data_caller': dict(owner=['raw_valid(a)', 'a.size==1', 'offsetasint+payloadasint<=a.cap'], local=[]),
    BYTES: dict(owner=['raw_valid(a)', 'a.size==1', 'offsetasint+bytesasint<=a.cap'],
                local=['raw_valid(source)', 'source.cap==bytes', 'same_element(source,a)', 'apart(source,a)']),
    VALUE: dict(owner=[], local=['raw_valid(p)', 'p.cap==1']),
    HEADER: dict(owner=[], local=['raw_valid(h)']),
    SLICE: dict(owner=[], local=['raw_valid(p)', 'p.cap==len', 'raw_valid(source)', 'source.cap==len',
                                 'same_element(source,p)', 'apart(source,p)']),
    'shared_prefix_driver': dict(owner=[], local=['raw_valid(p)', 'p.cap==length', 'raw_valid(source)', 'source.cap==length']),
    'shared_payload_extent': dict(owner=[], local=['offsetasint+payloadasint<=total', 'total<=isize::MAXasusize']),
    'shared_pointer_frame': dict(owner=[], local=['word<=frame']),
}


def requires(root, name):
    """The top-level conjuncts of the maintained `requires` of an exec or proof function."""
    import local_acceptance
    text = (Path(root) / MODEL).read_text()
    heads = list(re.finditer(r'\n(?:proof )?fn\s+' + name + r'\s*\(', text))
    assert len(heads) == 1, ('maintained function missing or duplicated', name)
    rest = text[heads[0].end():]
    head = rest[:rest.index('\n{')]
    m = re.search(r'\brequires\b(.*?)(?:\bensures\b|$)', head, re.S)
    assert m, ('maintained function without requires', name)
    return local_acceptance.conjuncts_of(local_acceptance.compact(m.group(1)))


def check_split(root, split=None):
    split = SPLIT if split is None else split
    used = {row['contract'] for rows in ROWS.values() for row in rows}
    assert used == set(split), ('contract of a row without a pinned split', sorted(used ^ set(split)))
    for name, parts in split.items():
        found = requires(root, name)
        assert found == parts['owner'] + parts['local'], ('maintained requires is not the pinned split', name, found)
        kani = [row for rows in ROWS.values() for row in rows if row['contract'] == name and row['basis'] == KANI]
        assert not kani or not parts['local'], ('instantiated-kani row of a contract with local facts', name)
    return sorted(split)


def check_proofs(root, pins=None):
    """The proof file is the pinned text and assumes nothing."""
    pins = PIN_ITEMS if pins is None else pins
    text = (Path(root) / PROOFS).read_text()
    found = cc.items(text)
    digests = {name: hashlib.sha256(body.encode()).hexdigest() for name, body in found.items()}
    assert digests == pins, ('allocation proof item differs from its pin',
                             sorted(n for n in set(digests) | set(pins) if digests.get(n) != pins.get(n)))
    stripped = re.sub(r'\s+', '', strip_comments(text))
    for word in ('kani::assume', 'kani::any_where', 'kani::stub'):
        assert word not in stripped, ('the allocation proofs may not use', word)
    proofs = set(re.findall(r'#\[kani::proof\](?:\s*#\[kani::unwind\(\d+\)\])?\s*fn\s+(\w+)', strip_comments(text)))
    assert proofs == set(HARNESSES), ('harness set differs from the table', sorted(proofs ^ set(HARNESSES)))
    module = (Path(root) / 'src/shared/proofs.rs').read_text()
    assert re.sub(r'\s+', '', module).count('#[path="allocation_proofs.rs"]modallocation;') == 1, 'allocation proofs not included'
    return found


def check(root=ROOT, sites=None, functions=None, pins=None):
    """Compare the inventory with the pinned table; returns the mapped sites."""
    root = Path(root)
    sites = SITES if sites is None else sites
    functions = FUNCTIONS if functions is None else functions
    found = dict(inventory(root))
    missing = sorted(k for k in found if k not in sites)
    assert not missing, ('allocation site without an entry', missing)
    gone = sorted(k for k in sites if k not in found)
    assert not gone, ('allocation entry without a site', gone)
    changed = sorted(k for k in sites if sites[k] != found[k])
    assert not changed, ('allocation site count changed', changed)
    literals = sorted(k[4] for k in found if k[0] == 'literal')
    assert literals == ['layout', 'marker:PhantomData', 'offset', 'ptr'] and all(k[3] == 'new' for k in found if k[0] == 'literal'), \
        ('the guard has another literal', literals)
    # No writer: every assignment of the shared files is one of the two handle stores of
    # try_make_mut, which the credit closure maps (neither names a guard field).
    writes = sorted(k for k in found if k[0] == 'write')
    assert writes == [('write', V, 'Strong<T,C,P>', 'try_make_mut', '*this=a.finish(ptr)'),
                      ('write', V, 'Strong<T,C,P>', 'try_make_mut', 'this.ptr=ptr')], ('an assignment in the shared files', writes)
    proofs = check_proofs(root, pins)
    used = set()
    out = []
    for key in sorted(found):
        kind, file, context, function, text = key
        where = (file, context, function)
        if kind == 'write' or (kind == 'call' and text in HANDED + ('data',) and where not in functions):
            out.append(dict(key=key, disposition='row', reason='a use of the guard pointer; its rows are in ROWS'))
            continue
        assert where in functions, ('allocation site in a function without a disposition', key)
        used.add(where)
        entry = functions[where]
        assert entry['harnesses'] and all(n in proofs for n in entry['harnesses']), ('unknown harness', key)
        reached = ''.join(proofs[n] for n in entry['harnesses'][:1]) + ''.join(
            body for name, body in proofs.items() if name + '::<' in proofs[entry['harnesses'][0]] or name + '(' in proofs[entry['harnesses'][0]])
        assert entry['runs'] in reached, ('harness does not run the function of its site', where, entry['harnesses'][0])
        out.append(dict(key=key, **entry))
    assert used == set(functions), ('function disposition without a site', sorted(set(functions) - used))
    return out


def row(contract, site):
    """The ROWS entry of one certificate row, or None."""
    key = (site.get('file'), compact(site.get('context')), site.get('function'))
    block = compact(site.get('expression'))
    for entry in ROWS.get(key, ()):
        if entry['contract'] == contract and (entry['block'] is None or entry['block'] == block) and entry['callee'] in block:
            return entry
    return None


def check_rows(root, bindings=None):
    """Every ROWS entry is exactly one bound row whose block holds the pinned callee, and its
    function is a method of the guard, holds a fresh guard, or is an unsafe function that
    only functions holding a fresh guard call (widening 2)."""
    import shared_bindings
    root = Path(root)
    bindings = shared_bindings.check(root) if bindings is None else bindings
    text = bodies(root)
    holds = {where for where, found in text.items() if any(re.search(FRESH, body) for body in found)}
    # The callers of the three handed functions: each holds a fresh guard.
    for where, found in text.items():
        for body in found:
            if re.search(r'\.control::<|\.clone_into\(|(?<![\w.])control_from_value::<', body):
                assert where in holds, ('the guard pointer is handed on by a function without a fresh guard', where)
    hits = collections.Counter()
    for b in bindings:
        entry = row(b['contract'], b['site'])
        if entry is not None:
            where = (b['site']['file'], compact(b['site']['context']), b['site']['function'])
            hits[(where, entry['contract'], entry['block'], entry['callee'])] += 1
    for where, rows in ROWS.items():
        handed = where[2] in HANDED + ('native_shape',) and where[0] in (C, V)
        assert where[1] == GUARD or where in holds or handed, ('row in a function that holds no fresh guard', where)
        for entry in rows:
            assert entry['basis'] in (KANI, LOCAL) and entry['harnesses'] and entry['instantiation'], ('incomplete row', where)
            assert hits[(where, entry['contract'], entry['block'], entry['callee'])] == 1, \
                ('allocation row entry is not exactly one bound row', where, entry['contract'], entry['callee'])
    check_split(root)
    return sum(hits.values())


def qualify(name):
    return MODULE + name


# Deliberate defects the check must refuse: (name, file, old, new, expected message).
TEXT_CONTROLS = (
    ('guard-field-written', S, '    fn data(&self) -> *mut u8 {\n', '    fn shift(&mut self) {\n        self.offset = 0;\n    }\n    fn data(&self) -> *mut u8 {\n',
     'allocation site without an entry'),
    ('guard-second-literal', S, '    fn data(&self) -> *mut u8 {\n',
     '    fn alias(&self) -> Self {\n        Self { ptr: self.ptr, layout: self.layout, offset: self.offset, marker: PhantomData }\n    }\n'
     '    fn data(&self) -> *mut u8 {\n', 'allocation site without an entry'),
    ('guard-forgotten', V, '        let ptr = unsafe { source.control::<C, P>(a.ptr) };\n        // SAFETY: same checked layout and disjoint',
     '        let ptr = unsafe { source.control::<C, P>(a.ptr) };\n        core::mem::forget(a);\n        // SAFETY: same checked layout and disjoint',
     'allocation site without an entry'),
    ('harness-assumes', PROOFS, '    let len = (kani::any::<u8>() % 3) as usize;\n', '    let len = (kani::any::<u8>() % 3) as usize;\n    kani::assume(len > 0);\n',
     'allocation proof item differs from its pin'),
    ('harness-assertion-removed', PROOFS, '    assert!(a.layout.size() - a.offset >= value.size());\n', '', 'allocation proof item differs from its pin'),
)
# Product defects a harness must detect: (name, widening, file, old, new, harness, the failed check).
KANI_CONTROLS = (
    ('allocation-layout-without-the-payload', 'closure', S, '        .extend(value)\n', '        .extend(Layout::new::<()>())\n', 'NEW', 'assertion failed'),
    ('allocation-drop-other-layout', 'widening 1', S, '                self.layout,\n                policy.budget(),',
     '                Layout::new::<Control<C, P, ()>>(),\n                policy.budget(),', 'NEW', 'rust_dealloc must be called on an object whose allocated size matches its layout'),
    ('allocation-data-one-beyond', 'widening 1', S, 'unsafe { self.ptr.as_ptr().add(self.offset) }', 'unsafe { self.ptr.as_ptr().add(self.offset).add(1) }', 'DATA', None),
    ('allocation-payload-write-shifted', 'widening 3', S, 'allocation.data().cast::<T>().write(value);', 'allocation.data().add(1).cast::<T>().write(value);', 'SIZED', None),
    ('allocation-slice-copy-one-more', 'widening 3', V,
     '            core::ptr::copy_nonoverlapping(source.as_ptr(), a.data().cast::<T>(), source.len());\n        }\n        Ok(a.finish(ptr))',
     '            core::ptr::copy_nonoverlapping(source.as_ptr(), a.data().cast::<T>(), source.len().wrapping_add(1));\n        }\n        Ok(a.finish(ptr))',
     'SLICE64', None),
    ('allocation-str-copy-one-more', 'widening 3', V, 'core::ptr::copy_nonoverlapping(self.as_ptr(), destination.cast::<u8>(), self.len());',
     'core::ptr::copy_nonoverlapping(self.as_ptr(), destination.cast::<u8>(), self.len().wrapping_add(1));', 'TEXT', None),
    ('allocation-native-copy-one-more', 'widening 3', V, '                        dst.cast::<u8>(),\n                        Layout::for_value(self).size(),',
     '                        dst.cast::<u8>(),\n                        Layout::for_value(self).size().wrapping_add(1),', 'NATIVE', None),
    ('allocation-slice-control-shorter', 'widening 2', V, 'let p = NonNull::slice_from_raw_parts(base.cast::<T>(), self.len());',
     'let p = NonNull::slice_from_raw_parts(base.cast::<T>(), self.len().wrapping_add(1));', 'SLICE64', None),
    ('allocation-box-copy-shifted', 'widening 2', C, 'core::ptr::copy_nonoverlapping(source.as_ptr().cast::<u8>(), a.data(), layout.size());',
     'core::ptr::copy_nonoverlapping(source.as_ptr().cast::<u8>(), a.data().add(1), layout.size());', 'BOX', None),
)


def controls(root=ROOT):
    """Every text control and every table control is refused with its message."""
    results = []

    def refused(name, message, call):
        try:
            call()
        except AssertionError as error:
            assert message in str(error), ('control refused for another reason', name, str(error)[:300])
            results.append(dict(name=name, refused=message))
        else:
            raise AssertionError(('control accepted', name))
    for name, file, old, new, message in TEXT_CONTROLS:
        with tempfile.TemporaryDirectory(prefix='allocation-control-') as tmp:
            cc.copy(root, tmp)
            cc.edit(tmp, file, old, new)
            refused(name, message, lambda: check(tmp))
    # Widening 2: the guard pointer handed on by a function that holds no fresh guard.
    with tempfile.TemporaryDirectory(prefix='allocation-control-') as tmp:
        cc.copy(root, tmp)
        cc.edit(tmp, V, '        let ptr = unsafe { NonNull::new_unchecked(data(owner.ptr).cast::<T>()) };',
                '        let _ = unsafe { [0u8; 0].control::<C, P>(owner.ptr.cast()) };\n'
                '        let ptr = unsafe { NonNull::new_unchecked(data(owner.ptr).cast::<T>()) };')
        refused('pointer-handed-on-without-a-guard', 'handed on by a function without a fresh guard',
                lambda: check_rows(tmp, bindings=[]))
    # Widening 3: a row whose block no longer holds the pinned callee is not a row.
    with tempfile.TemporaryDirectory(prefix='allocation-control-') as tmp:
        cc.copy(root, tmp)
        cc.edit(tmp, S, 'allocation.data().cast::<T>().write(value);', 'allocation.data().cast::<T>().write_volatile(value);')
        import shared_bindings
        saved = dict(shared_bindings.PHASES)
        try:
            # The phase pin refuses the change first; look past it to this check.
            key = (S, 'Strong<T,C,P>', 'try_new_in')
            shared_bindings.PHASES[key] = [x.replace('.write(value)', '.write_volatile(value)') for x in saved[key]]
            refused('row-callee-changed', 'allocation row entry is not exactly one bound row', lambda: check_rows(tmp))
        finally:
            shared_bindings.PHASES.clear()
            shared_bindings.PHASES.update(saved)
    extra = dict(ROWS)
    extra[(S, 'Strong<T,C,P>', 'as_ptr')] = [r(HEADER, LOCAL, 'data(this.ptr)', I_SIZED, 'SIZED')]
    saved = dict(ROWS)
    try:
        ROWS.clear()
        ROWS.update(extra)
        refused('row-in-a-function-without-a-guard', 'row in a function that holds no fresh guard', lambda: check_rows(root))
    finally:
        ROWS.clear()
        ROWS.update(saved)
    refused('split-with-an-unlisted-conjunct', 'maintained requires is not the pinned split',
            lambda: check_split(root, {**SPLIT, HEADER: dict(owner=[], local=[])}))
    refused('kani-row-with-local-facts', 'instantiated-kani row of a contract with local facts',
            lambda: check_split(root, {**SPLIT, 'shared_data_caller': dict(owner=SPLIT['shared_data_caller']['owner'][:2],
                                                                           local=SPLIT['shared_data_caller']['owner'][2:])}))
    refused('entry-without-site', 'allocation entry without a site',
            lambda: check(root, sites={**SITES, ('forget', S, GUARD, 'data', 'core::mem::forget(self)'): 1}))
    refused('harness-not-running-its-function', 'harness does not run the function of its site',
            lambda: check(root, functions={**FUNCTIONS, (V, 'Strong<str,C,P>', 'try_from_str_in'): h('Rc::<str>::try_from_str(text)', 'BOX')}))
    return results


def kani(root=ROOT, out=None):
    """Run the harnesses; every one verifies and every cover is satisfied."""
    out = Path(out or ROOT / 'target/verification/shared/allocation')
    out.mkdir(parents=True, exist_ok=True)
    code, log = run_kani(root, DEFAULT_HARNESSES, out / 'kani.log')
    n = len(DEFAULT_HARNESSES)
    assert code == 0 and f'Complete - {n} successfully verified harnesses, 0 failures, {n} total.' in log, log[-3000:]
    code, more = run_kani(root, STD_HARNESSES, out / 'kani-std.log', features='std')
    m = len(STD_HARNESSES)
    assert code == 0 and f'Complete - {m} successfully verified harnesses, 0 failures, {m} total.' in more, more[-3000:]
    log += more
    n += m
    covers = re.findall(r'\*\* (\d+) of (\d+) cover properties satisfied', log)
    assert len(covers) == n and all(a == b and int(b) > 0 for a, b in covers), ('unsatisfied or missing cover', covers)
    return dict(harnesses=[qualify(x) for x in HARNESSES], covers=sum(int(b) for _, b in covers))


def run_kani(root, names, log, features=None):
    import subprocess
    command = ['cargo', 'kani', '--lib', *(['--features', features] if features else []), '--exact',
               *[a for n in names for a in ('--harness', qualify(n))]]
    result = subprocess.run(command, cwd=root, text=True, capture_output=True)
    Path(log).write_text(result.stdout + result.stderr)
    return result.returncode, result.stdout + result.stderr


def kani_controls(root=ROOT, out=None):
    """Each product defect fails its harness on a property check, not on a build or unwinding error."""
    out = Path(out or ROOT / 'target/verification/shared/allocation')
    out.mkdir(parents=True, exist_ok=True)
    results = []
    with tempfile.TemporaryDirectory(prefix='allocation-kani-', dir=out) as tmp:
        cc.copy(root, tmp)
        for name, widening, file, old, new, harness, expected in KANI_CONTROLS:
            path = Path(tmp) / file
            saved = path.read_text()
            cc.edit(tmp, file, old, new)
            code, log = run_kani(tmp, [H[harness]], out / (name + '.log'), features='std' if H[harness] in STD_HARNESSES else None)
            path.write_text(saved)
            failed = re.findall(r'Failed Checks: ([^\n]*)', log)
            assert code != 0 and 'error[E' not in log and 'VERIFICATION:- FAILED' in log and failed, (name, log[-3000:])
            assert not any('unwinding' in f for f in failed), ('control failed on an unwinding bound', name, failed)
            assert expected is None or any(expected in f for f in failed), ('control failed on another check', name, failed)
            results.append(dict(name=name, widening=widening, harness=qualify(H[harness]), failed=failed[0][:160], detected=True))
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
        for name, body in cc.items((ROOT / PROOFS).read_text()).items():
            print(f'    {name!r}: {hashlib.sha256(body.encode()).hexdigest()!r},')
        return
    sites = check(ROOT)
    report = dict(sites=len(sites), rows=check_rows(ROOT), contracts=check_split(ROOT))
    if a.controls:
        report['controls'] = controls(ROOT)
    if a.kani:
        report['kani'] = kani(ROOT)
    if a.kani_controls:
        report['kani_controls'] = kani_controls(ROOT)
    out = ROOT / 'target/verification/shared/allocation'
    out.mkdir(parents=True, exist_ok=True)
    (out / 'summary.json').write_text(json.dumps(report, indent=2, default=list) + '\n')
    print(json.dumps(dict(sites=report['sites'], rows=report['rows'], contracts=len(report['contracts']),
                          controls=len(report.get('controls', [])), harnesses=len(report.get('kani', {}).get('harnesses', [])),
                          kani_controls=len(report.get('kani_controls', []))), indent=1))


if __name__ == '__main__':
    main()
