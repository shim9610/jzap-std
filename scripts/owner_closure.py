#!/usr/bin/env python3
"""Decide whether an owner invariant is closed at the zero-sized instantiation.

Issue #16, unit 1 step 9 (docs/premise-proofs.md). The basis
`instantiated-kani` needs an inductive closure: every constructor of the owner
establishes its invariant, every write of an owner word and every lend of one
preserves it, and the set of these sites is pinned. This script reads the
sites from the scanner inventory that `caller_bindings.py` uses (struct
literals, assignments and `state-lend` rows) and the calls of the owner's
public unsafe constructor from the unsafe-operation scanner, and maps each
site through the maintained table `SITES` to the closure harnesses that run
it or to a non-harness disposition with its reason.

It fails (AssertionError) when a site has no entry, when an entry names no
site, when a named harness is not in a `verify_source.py` group that the
certificate runs, or when a pinned fixture helper changed. It reports an
owner as not closed when any site is `uncovered` or `other-unit:<n>`, or is
mapped only to harnesses that are not admissible. Admissibility is read from
the proof source, not declared: the harness and every proof function it calls
(transitively, except the pinned fixture helpers) contain no `kani::assume`
and no `kani::any_where`, build no owner by a struct literal or by
`from_raw_parts`, and a writer harness obtains its owner from a pinned helper.
A harness whose body assumes more is admissible only when it is listed in
`EXTRA_ASSUMPTION`, and then it is evidence only for the site that its entry
names under `path_assumption` with a checked reason.

Owners are decided jointly (issue #16, unit 4): a harness that takes its
state from the helper of another owner (the VecDeque `into_vec` harness
assumes the VecDeque invariant to show the Vec invariant, its `from_vec`
harness the converse) counts only while that owner is closed; the closed set
is the greatest fixpoint. A store that cannot execute at T = () is mapped to
the harness of its function with a checked guard (`check_dead`).

Not decided here: an early `return` on a nondeterministic value restricts the
inputs like an assumption and is not detected by this text check; the
scanner's own channel limits (docs/premise-proofs.md, step 3) apply.
"""
import argparse
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# The fixed trust boundary of docs/premise-proofs.md. A `trust-boundary` entry
# names one of these items; no other reason is accepted.
TRUST_BOUNDARY = {
    'public-unsafe-caller': 'The caller of a public `unsafe fn` meets its documented contract',
    'std-adoption': 'Values adopted from `std` satisfy the `std` invariants',
}
# Owner decision of 2026-12-17: the one closure site that may take the fixed item core-semantics,
# with the compacted, comment-stripped item of its function pinned. No other site of any owner.
CORE_SEMANTICS_ITEM = 'The compiler, core and alloc behave as documented, including the validity of safe references and slices'
CORE_SEMANTICS_SITES = {
    ('Capacity', 'constructor', 'src/capacity.rs', 'Capacity', 'for_slice', 'Self{count,element}', 1):
        'pub(crate)fnfor_slice(values:&[T],limit:usize)->Self{letcount=logical_capacity(mem::size_of::<T>(),values.len(),limit);'
        'Self{count:Checked::new(count),element:PhantomData,}}',
}

OWNERS = {
    'Vec': dict(struct=('src/vec.rs', 'Vec'), words=('len', 'cap', 'limit'),
                invariant=('src/vec/query_proofs.rs',
                           'owner.len.get()<=owner.cap.get()&&owner.cap.get()<=owner.limit.max_len()'
                           '&&(mem::size_of::<T>()!=0&&owner.cap.get()!=0||owner.as_ptr().addr()==mem::align_of::<T>())'),
                constructor_calls=('Vec::from_raw_parts', 'crate::vec::Vec::from_raw_parts', 'super::Vec::from_raw_parts')),
    'Buffer': dict(struct=('src/boxed/buffer.rs', 'Buffer'), words=('len', 'cap', 'layout'),
                   invariant=('src/boxed/buffer_proofs.rs',
                              'owner.len.get()<=owner.cap.get()&&crate::layout::array::<T>(owner.cap.get())==Ok(owner.layout)'),
                   constructor_calls=()),
    # Issue #16, unit 4. `ptr` is not an invariant word; `limit` is never assigned.
    'VecDeque': dict(struct=('src/deque.rs', 'VecDeque'), words=('head', 'len', 'cap', 'limit'),
                     invariant=('src/deque/closure_proofs.rs',
                                'owner.len.get()<=owner.cap.get()&&owner.cap.get()<=owner.limit.max_len()'
                                '&&crate::layout::array::<T>(owner.cap.get()).is_ok()'
                                '&&ifmem::size_of::<T>()==0||owner.cap.get()==0{owner.head.get()==0}'
                                'else{owner.head.get()<owner.cap.get()}'
                                '&&(mem::size_of::<T>()!=0&&owner.cap.get()!=0||owner.probe_ptr().addr()==mem::align_of::<T>())'),
                     constructor_calls=()),
    # Issue #16, unit 8: the borrowed Scratch. `storage` is the caller's slice; its
    # length is the bound. The loop store of try_resize_with_init is closed by
    # rule D (scripts/guarded_store.py), every other site by a harness.
    # Issue #16, group A (owner decision of 2026-12-17): Capacity, one word, invariant the byte
    # bound of the array layout. Its unsafe constructor's calls are sites (`constructor_calls`).
    'Capacity': dict(struct=('src/capacity.rs', 'Capacity'), words=('count',),
                     invariant=('src/vec/growth_proofs.rs', 'crate::layout::array::<T>(owner.get()).is_ok()'),
                     constructor_calls=('Capacity::from_validated_raw', 'crate::capacity::Capacity::from_validated_raw')),
    'Scratch': dict(struct=('src/scratch.rs', 'Scratch'), words=('storage', 'len'),
                    invariant=('src/scratch/closure_proofs.rs', 'owner.len.get()<=owner.storage.len()'),
                    constructor_calls=()),
}


def owner_file(owner, file):
    if owner == 'Vec':
        return file == 'src/vec.rs' or file.startswith('src/vec/')
    if owner == 'VecDeque':
        return file == 'src/deque.rs' or file.startswith('src/deque/')
    if owner == 'Scratch':
        return file == 'src/scratch.rs' or file.startswith('src/scratch/')
    if owner == 'Capacity':
        return file == 'src/capacity.rs'
    return file == 'src/boxed/buffer.rs'


PROOF_FILES = {
    'boxed::buffer::proofs::': 'src/boxed/buffer_proofs.rs',
    'vec::metadata_proofs::': 'src/vec/metadata_proofs.rs',
    'vec::growth_proofs::': 'src/vec/growth_proofs.rs',
    # Issue #16 (owner decision of 2026-12-08): the two harness contracts of the Vec rows.
    'vec::cursor_proofs::': 'src/vec/cursor_proofs.rs',
    'vec::edit::panic_proofs::': 'src/vec/edit_proofs.rs',
    'vec::ownership::panic_proofs::': 'src/vec/ownership_proofs.rs',
    'deque::proofs::closure::': 'src/deque/closure_proofs.rs',
    # Issue #16, unit 4 (owner decision of 2026-12-08): the Drain guard, below deque::iter.
    'deque::iter::guard_proofs::': 'src/deque/guard_proofs.rs',
    'collections::binary_heap::proofs::closure::': 'src/collections/binary_heap/closure_proofs.rs',
    # Issue #16, group B: the PeekMut and heap Drain guards.
    'collections::binary_heap::proofs::peek_guard::': 'src/collections/binary_heap/peek_guard_proofs.rs',
    'collections::binary_heap::iter::drain_guard_proofs::': 'src/collections/binary_heap/drain_guard_proofs.rs',
    'scratch::proofs::closure::': 'src/scratch/closure_proofs.rs',
}
# The fixture helpers a closure harness may take its owner (or guard) from,
# each with the exact assumptions it makes: the owner invariant, or the pair
# invariant of a guard with its owner, and the admission of its words.
HELPERS = {
    ('src/vec/query_proofs.rs', 'closure_owner'): ['kani::assume(closure_invariant(&owner))'],
    ('src/vec/growth_proofs.rs', 'closure_sized_owner'): ['kani::assume(false)', 'kani::assume(closure_invariant(&owner))'],
    ('src/vec/ownership_proofs.rs', 'closure_iter'): ['kani::assume(span.is_ok())', 'kani::assume(closure_iter_invariant(&it))'],
    ('src/vec/edit_proofs.rs', 'closure_drain'): ['kani::assume(span.is_ok())', 'kani::assume(closure_drain_invariant(&drain))'],
    ('src/vec/edit_proofs.rs', 'closure_extract'): ['kani::assume(state.is_ok())', 'kani::assume(closure_extract_invariant(&extract))'],
    ('src/boxed/buffer_proofs.rs', 'closure_owner'): ['kani::assume(layout.is_ok())', 'kani::assume(closure_invariant(&owner))'],
    ('src/deque/closure_proofs.rs', 'closure_deque'): ['kani::assume(closure_invariant(&owner))'],
    # The pair invariant of a Drain guard with the owner it borrows (issue #16, unit 4).
    ('src/deque/guard_proofs.rs', 'closure_guard'): ['kani::assume(span.is_ok())', 'kani::assume(closure_guard_invariant(&drain))'],
    # A Vec under the Vec invariant, read through the getters pinned in VEC_GETTERS.
    ('src/deque/closure_proofs.rs', 'closure_vec_owner'):
        ['kani::assume(owner.len()<=owner.capacity()&&owner.capacity()<=owner.max_len())'],
    # Issue #16, unit 7: a BinaryHeap whose one word is a Vec under the Vec invariant.
    ('src/collections/binary_heap/closure_proofs.rs', 'closure_heap'):
        ['kani::assume(owner.len()<=owner.capacity()&&owner.capacity()<=owner.max_len())'],
    # Issue #16, group B: the pair invariant of a heap guard with the heap it borrows.
    ('src/collections/binary_heap/peek_guard_proofs.rs', 'closure_peek'): ['kani::assume(closure_peek_invariant(&guard))'],
    ('src/collections/binary_heap/drain_guard_proofs.rs', 'closure_drain'):
        ['kani::assume(span.is_ok())', 'kani::assume(closure_drain_invariant(&drain))'],
    # Issue #16, unit 8: a Vec under the Vec invariant, handed to ScratchBuf::from_vec.
    ('src/scratch/closure_proofs.rs', 'closure_vec_owner'):
        ['kani::assume(owner.len()<=owner.capacity()&&owner.capacity()<=owner.max_len())'],
    ('src/scratch/closure_proofs.rs', 'closure_scratch'): ['kani::assume(closure_invariant(&owner))'],
    ('src/vec/growth_proofs.rs', 'closure_capacity'): ['kani::assume(closure_invariant(&owner))'],
}
# The owner whose invariant each helper assumes. A harness that uses a helper
# is evidence for a site only while that owner is closed (the joint closure in
# `report`): the deque's into_vec harness assumes the VecDeque invariant to
# show the Vec invariant, its from_vec harness the converse.
HELPER_OWNERS = {
    ('src/vec/query_proofs.rs', 'closure_owner'): 'Vec',
    ('src/vec/growth_proofs.rs', 'closure_sized_owner'): 'Vec',
    ('src/vec/ownership_proofs.rs', 'closure_iter'): 'Vec',
    ('src/vec/edit_proofs.rs', 'closure_drain'): 'Vec',
    ('src/vec/edit_proofs.rs', 'closure_extract'): 'Vec',
    ('src/boxed/buffer_proofs.rs', 'closure_owner'): 'Buffer',
    ('src/deque/closure_proofs.rs', 'closure_deque'): 'VecDeque',
    ('src/deque/guard_proofs.rs', 'closure_guard'): 'VecDeque',
    ('src/deque/closure_proofs.rs', 'closure_vec_owner'): 'Vec',
    ('src/collections/binary_heap/closure_proofs.rs', 'closure_heap'): 'Vec',
    ('src/collections/binary_heap/peek_guard_proofs.rs', 'closure_peek'): 'Vec',
    ('src/collections/binary_heap/drain_guard_proofs.rs', 'closure_drain'): 'Vec',
    ('src/scratch/closure_proofs.rs', 'closure_vec_owner'): 'Vec',
    ('src/scratch/closure_proofs.rs', 'closure_scratch'): 'Scratch',
    ('src/vec/growth_proofs.rs', 'closure_capacity'): 'Capacity',
}
# The Vec getters closure_vec_owner reads, as whole compacted definitions in src/vec.rs.
VEC_GETTERS = ['#[inline]pubfnlen(&self)->usize{self.len.get()}',
               '#[inline]pubfncapacity(&self)->usize{self.cap.get()}',
               '#[inline]pubfnmax_len(&self)->usize{self.limit.max_len()}']
# The pair invariants the guard helpers assume, pinned as text.
PAIR_INVARIANTS = {
    ('src/vec/edit_proofs.rs', 'closure_drain_invariant'):
        'matchdrain.tail_start.checked_add(drain.tail_len){Some(end)=>{end<=drain.owner.cap.get()'
        '&&(drain.owner.len.get()<=drain.tail_start||drain.tail_len==0)}None=>false,}',
    ('src/vec/edit_proofs.rs', 'closure_extract_invariant'):
        'extract.state.valid()&&extract.state.total()<=extract.owner.cap.get()',
    ('src/vec/ownership_proofs.rs', 'closure_iter_invariant'):
        'it.span.front()<=it.span.back()&&it.span.back()<=it.owner.cap.get()&&it.owner.len.get()==0',
}
# Harnesses that assume more than a helper. Evidence for no site, except the
# one an entry names under `path_assumption`.
EXTRA_ASSUMPTION = {
    'boxed::buffer::proofs::closure_collect_preserves_the_invariant_for_every_unit_owner_and_two_value_source':
        'a source of at most two values',
    'vec::metadata_proofs::closure_bounded_extend_cloned_returns_preserve_the_invariant': 'at most two new elements',
    'vec::metadata_proofs::closure_bounded_resize_returns_preserve_the_invariant': 'at most two new elements',
    'vec::metadata_proofs::closure_bounded_resize_owned_returns_preserve_the_invariant': 'at most two new elements',
    'vec::metadata_proofs::closure_bounded_extend_from_within_returns_preserve_the_invariant': 'at most two new elements',
    'vec::edit::panic_proofs::closure_splice_finish_with_a_tail_preserves_the_invariant': 'tail_len != 0',
    'vec::edit::panic_proofs::closure_splice_finish_with_a_tail_preserves_the_invariant_unlimited': 'tail_len != 0',
}

# The path assumptions an entry may accept: the exact assumption text and the
# one site whose path it selects (check_path_assumption pins that path).
PATH_ASSUMPTIONS = {'tail_len != 0': dict(
    assumes=['kani::assume(tail_len!=0)'],
    site=('Vec', 'write', 'src/vec/edit.rs', 'Splice', 'try_finish', 'self.drain.owner.len=next', 1))}

B = 'boxed::buffer::proofs::closure_'
M = 'vec::metadata_proofs::closure_'
G = 'vec::growth_proofs::closure_'
E = 'vec::edit::panic_proofs::closure_'
O = 'vec::ownership::panic_proofs::closure_'
SIZED_TYPES = ['u8', 'u64', '[u64; 200]', 'Aligned']


def h(*names, sized=(), note=None, path_assumption=None, fresh=None, dead=None, observed=None):
    # `fresh`: the written owner is created in the same function by the pinned
    # statement, so a harness of that function needs no fixture helper.
    # `dead`: the store does not execute at T = () (checked by `check_dead`);
    # the harness runs its function there, but no mutation of the store can be
    # detected at this instantiation. `observed`: the words the call produces
    # are read by the harness through the pinned function named here.
    return dict(disposition='harness', harnesses=list(names), sized=list(sized), note=note,
                path_assumption=path_assumption, fresh=fresh, dead=dead, observed=observed)


def d(disposition, reason, item=None):
    return dict(disposition=disposition, reason=reason, item=item)


VEC_GROWTH = [G + n for n in ('reserve_preserves_the_invariant', 'reserve_exact_preserves_the_invariant',
                              'grow_preserves_the_invariant', 'reserve_length_preserves_the_invariant',
                              'shrink_preserves_the_invariant_of_a_unit_owner')]
VEC_GROWTH_SIZED = ['vec::growth_proofs::sized::closure_' + n for n in (
    'reserve_preserves_the_invariant_of_every_sized_owner', 'reserve_exact_preserves_the_invariant_of_every_sized_owner',
    'grow_preserves_the_invariant_of_every_sized_owner', 'reserve_length_preserves_the_invariant_of_every_sized_owner',
    'shrink_preserves_the_invariant_of_every_sized_owner')]
PUSH_SIZED = ['vec::growth_proofs::sized::closure_push_growth_preserves_the_invariant_of_every_sized_owner']
EXCHANGE = [M + 'buffer_exchange_preserves_the_invariant_of_both_owners',
            M + 'buffer_exchange_preserves_the_invariant_of_both_unlimited_owners']
UNIT_STORAGE = M + 'adopting_constructors_establish_the_invariant_for_unit_storage'
Q = 'deque::proofs::closure::closure_'
SB = 'scratch::proofs::closure::borrowed::closure_'
QL = 'deque::proofs::closure::loops::closure_'
DEQUE_SIZED = ['deque::proofs::closure::sized::closure_capacity_constructors_establish_the_invariant_of_every_sized_owner']
# Stores that do not execute at a zero-sized element: (kind, guard text).
# 'enclosed': every occurrence of the store is inside the block the guard
# opens; 'return': a statement `if <guard> || .. { return ..; }` at the top
# of the function body precedes the store. 'head-zero' guards rest on the
# invariant itself at T = () (head == 0, so the ring is one segment).
ZST_GUARD = ('enclosed', 'ifmem::size_of::<T>()!=0{', 'the store is inside `if mem::size_of::<T>() != 0`')
ZST_RETURN = ('return', 'mem::size_of::<T>()==0', 'the function returns before the store when T is zero-sized')
KIND_GUARD = ('enclosed', 'ifkind!=0{', 'inside `if kind != 0`; at T = () the invariant gives head == 0, so the '
              'ring is one segment and contiguous_kind is 0')
HEAD_GUARD = ('enclosed', 'ifself.head.get()!=0{', 'inside `if self.head.get() != 0`; at T = () the invariant gives head == 0')

# (owner, kind, file, context, function, expression, occurrence) -> entry.
# Expressions are compacted (no whitespace); occurrences count from 1 among
# sites with the same other key parts, in source order.
SITES = {
    # Constructors (struct literals of the owner).
    ('Buffer', 'constructor', 'src/boxed/buffer.rs', 'Buffer', 'new', 'Self{ptr,len,cap,layout,policy}', 1):
        h(B + 'new_establishes_the_invariant', note='instantiated at (), u8, u64, [u64; 200] and a 64-aligned type'),
    ('Vec', 'constructor', 'src/vec.rs', 'Vec', 'new', 'Self{ptr,len,cap,policy,limit,marker}', 1):
        h(M + 'empty_constructors_establish_the_invariant'),
    ('Vec', 'constructor', 'src/vec.rs', 'Vec', 'empty', 'Self{ptr,len,cap,policy,limit,marker}', 1):
        h(M + 'empty_constructors_establish_the_invariant', M + 'capacity_constructors_establish_the_invariant',
          M + 'slice_constructor_establishes_the_invariant',
          sized=['vec::growth_proofs::sized::closure_capacity_constructors_establish_the_invariant_of_every_sized_owner']),
    ('Vec', 'constructor', 'src/vec/ownership.rs', 'Vec', 'from_raw_parts', 'Self{ptr,len,cap,policy,limit,marker}', 1):
        d('trust-boundary', 'the words are the arguments of the public unsafe fn Vec::from_raw_parts, whose '
          'documented contract states len <= capacity <= limit and the layout; each call inside the library is '
          'a site of its own (kind call)', item='public-unsafe-caller'),
    ('Vec', 'constructor', 'src/vec/ownership.rs', 'Vec', 'try_from_std_in', 'Self{ptr,len,cap,policy,limit,marker}', 1):
        h(UNIT_STORAGE, note='at (); the std facts of a sized value are the trust boundary std-adoption'),
    ('Vec', 'constructor', 'src/vec/ownership.rs', 'Vec', 'from_boxed_slice', 'Self{ptr,len,cap,policy,limit,marker}', 1):
        h(UNIT_STORAGE),
    # Calls of the public unsafe constructor inside the library.
    ('Vec', 'call', 'src/vec/convenience.rs', 'Vec', 'try_into_flattened', 'Vec::from_raw_parts', 1):
        h(M + 'flatten_establishes_the_invariant_of_the_element_owner', note='at [(); N], N = 0, 1, 3, usize::MAX'),
    ('Vec', 'call', 'src/deque.rs', 'VecDeque', 'into_vec', 'Vec::from_raw_parts', 1):
        h(Q + 'into_vec_establishes_the_vec_invariant',
          note='the deque owner comes from closure_deque (owner VecDeque); the harness asserts the Vec invariant'),
    ('Vec', 'call', 'src/deque.rs', 'VecDeque', 'try_from_std_in', 'Vec::from_raw_parts', 1):
        h(Q + 'adopting_constructor_establishes_the_invariant_for_unit_storage', observed='from_vec',
          note='at (); for a sized value vec.len() and cap = source.capacity() rest on the trust boundary '
               'std-adoption'),
    ('Vec', 'call', 'src/string/convert.rs', 'String', 'from_raw_parts', 'Vec::from_raw_parts', 1):
        d('not-instantiable', 'builds a Vec<u8> only (String::from_raw_parts takes NonNull<u8>); it forwards the '
          'words of the public unsafe fn String::from_raw_parts, whose contract states that every '
          'Vec::from_raw_parts requirement applies'),
    # Buffer words.
    ('Buffer', 'write', 'src/boxed/buffer.rs', 'Buffer', 'reserve', 'self.cap=Checked::new(proposed)', 1):
        h(B + 'reserve_preserves_the_invariant_for_every_unit_owner', B + 'push_preserves_the_invariant_for_every_unit_owner',
          B + 'append_preserves_the_invariant_for_every_unit_owner',
          sized=['boxed::buffer::proofs::sized::closure_reserve_preserves_the_invariant_for_every_sized_owner']),
    ('Buffer', 'write', 'src/boxed/buffer.rs', 'Buffer', 'reserve', 'self.layout=layout', 1):
        h(B + 'reserve_preserves_the_invariant_for_every_unit_owner', B + 'push_preserves_the_invariant_for_every_unit_owner',
          B + 'append_preserves_the_invariant_for_every_unit_owner',
          sized=['boxed::buffer::proofs::sized::closure_reserve_preserves_the_invariant_for_every_sized_owner']),
    ('Buffer', 'write', 'src/boxed/buffer.rs', 'Buffer', 'push', 'self.len=Checked::new(needed)', 1):
        h(B + 'push_preserves_the_invariant_for_every_unit_owner'),
    ('Buffer', 'write', 'src/boxed/buffer.rs', 'Buffer', 'append', 'self.len=Checked::new(needed)', 1):
        h(B + 'append_preserves_the_invariant_for_every_unit_owner'),
    ('Buffer', 'write', 'src/boxed/buffer.rs', 'Buffer', 'finish', 'self.layout=layout', 1):
        h(B + 'finish_transfers_exactly_the_length_of_every_unit_owner',
          sized=['boxed::buffer::proofs::sized::closure_finish_transfers_exactly_the_length_of_every_sized_owner'],
          note='the owner is consumed into the Box after the store; the harnesses assert the words of the Box'),
    ('Buffer', 'lend', 'src/boxed/buffer.rs', 'Buffer', 'collect', '&mutself.len', 1):
        h(B + 'collect_lend_preserves_the_invariant_for_every_unit_owner_and_open_source',
          note='the harness makes the lend itself; caller_bindings.LEND_HARNESSES pins the statement'),
    ('Buffer', 'lend', 'src/boxed/buffer.rs', 'Buffer', 'collect_rest', '&mutself.len', 1):
        h(B + 'collect_rest_lend_preserves_the_invariant_for_every_unit_owner_and_open_source',
          note='the harness makes the lend itself; caller_bindings.LEND_HARNESSES pins the statement'),
    # Vec capacity.
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'resize_storage', 'self.cap=capacity', 1): h(*VEC_GROWTH, sized=VEC_GROWTH_SIZED),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'try_push', 'self.cap=cap', 1): h(G + 'push_preserves_the_invariant', sized=PUSH_SIZED),
    ('Vec', 'write', 'src/vec.rs', '', 'grow_for_push', '*cap=capacity', 1):
        h(G + 'push_preserves_the_invariant', sized=PUSH_SIZED,
          note='a write through the local reference that try_push stores as self.cap'),
    # Vec length.
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'try_insert', 'self.len=Checked::new(needed)', 1): h(M + 'insert_preserves_the_invariant'),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'pop', 'self.len=next', 1): h(M + 'pop_preserves_the_invariant'),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'remove', 'self.len=next', 1): h(M + 'remove_preserves_the_invariant'),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'swap_remove', 'self.len=next', 1): h(M + 'swap_remove_preserves_the_invariant'),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'truncate', 'self.len=next', 1): h(M + 'truncate_preserves_the_invariant'),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'try_extend_copy', 'self.len=Checked::new(needed)', 1):
        h(M + 'extend_copy_preserves_the_invariant', M + 'clone_establishes_the_invariant_of_the_copy'),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'try_append', 'self.len=Checked::new(needed)', 1): h(M + 'append_preserves_the_invariant_of_both_owners'),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'try_append', 'other.len=Checked::new(0)', 1): h(M + 'append_preserves_the_invariant_of_both_owners'),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'try_split_off', 'tail.len=Checked::new(len)', 1): h(M + 'split_off_preserves_the_invariant_of_both_owners'),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'try_split_off', 'self.len=Checked::new(at)', 1): h(M + 'split_off_preserves_the_invariant_of_both_owners'),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'try_resize_with_init', 'guard.owner.len=next', 1):
        h(M + 'resize_with_init_preserves_the_invariant', M + 'resize_callers_preserve_the_invariant'),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'try_extend_cloned', 'self.len=Checked::new(needed)', 1):
        h(M + 'extend_cloned_witness_preserves_the_invariant', note='the bitwise branch at [(); 1]'),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'try_clone', 'copy.len=Checked::new(0)', 1): h(M + 'clone_establishes_the_invariant_of_the_copy'),
    ('Vec', 'write', 'src/vec/convenience.rs', 'Vec', 'push_within_capacity', 'self.len=next', 1): h(M + 'push_within_capacity_preserves_the_invariant'),
    ('Vec', 'write', 'src/vec/convenience.rs', 'Vec', 'try_set_len', 'self.len=Checked::new(new_len)', 1): h(M + 'set_len_preserves_the_invariant'),
    ('Vec', 'write', 'src/vec/convenience.rs', 'Vec', 'try_extend_from_within', 'guard.owner.len=next', 1): h(M + 'extend_from_within_preserves_the_invariant'),
    ('Vec', 'write', 'src/vec/convenience.rs', 'Vec', 'try_extend_copy_from_within', 'self.len=Checked::new(needed)', 1):
        h(M + 'extend_copy_from_within_preserves_the_invariant'),
    ('Vec', 'write', 'src/vec/convenience.rs', 'Vec', 'try_resize_owned', 'guard.owner.len=next', 1): h(M + 'resize_owned_preserves_the_invariant'),
    ('Vec', 'write', 'src/vec/convenience.rs', 'Vec', 'try_resize_owned', 'guard.owner.len=next', 2): h(M + 'resize_owned_preserves_the_invariant'),
    ('Vec', 'write', 'src/vec/convenience.rs', 'Vec', 'try_into_array', 'self.len=Checked::new(0)', 1):
        d('unobservable', 'the store is followed only by the read of the array and the drop of the consumed owner; '
          'vec::metadata_proofs::closure_into_array_preserves_the_invariant_of_a_returned_owner runs it'),
    ('Vec', 'write', 'src/vec/convenience.rs', 'Vec', 'try_from_array_in', 'result.len=Checked::new(N)', 1):
        h(M + 'array_constructor_establishes_the_invariant', fresh='letmutresult=Self::empty(policy,limit);'),
    ('Vec', 'write', 'src/vec/convenience.rs', 'Vec', 'try_write_vectored', 'self.len=Checked::new(needed)', 1):
        d('not-instantiable', 'defined for Vec<u8> only'),
    ('Vec', 'write', 'src/vec/edit.rs', 'Compact', 'drop', 'self.owner.len=Checked::new(self.state.restored_len())', 1):
        h(E + 'retain_preserves_the_invariant', E + 'dedup_preserves_the_invariant', note='reached on the callback-error return'),
    ('Vec', 'write', 'src/vec/edit.rs', 'Vec', 'try_retain_mut', 'g.owner.len=Checked::new(g.state.written())', 1): h(E + 'retain_preserves_the_invariant'),
    ('Vec', 'write', 'src/vec/edit.rs', 'Vec', 'try_dedup_by', 'g.owner.len=Checked::new(g.state.written())', 1): h(E + 'dedup_preserves_the_invariant'),
    ('Vec', 'write', 'src/vec/edit.rs', 'Vec', 'try_drain', 'self.len=Checked::new(start)', 1): h(E + 'drain_constructor_establishes_the_pair_invariant'),
    ('Vec', 'write', 'src/vec/edit.rs', 'Vec', 'try_extract_if', 'self.len=Checked::new(0)', 1): h(E + 'extract_constructor_establishes_the_pair_invariant'),
    ('Vec', 'write', 'src/vec/edit.rs', 'Drain', 'restore_tail',
     'self.owner.len=Checked::new(crate::arithmetic::bounded::wrapping_add(self.owner.len.get(),self.tail_len,))', 1):
        h(E + 'drain_drop_restores_the_invariant_from_every_pair_state'),
    ('Vec', 'write', 'src/vec/edit.rs', 'ExtractIf', 'drop', 'self.owner.len=Checked::new(self.state.restored_len())', 1):
        h(E + 'extract_drop_restores_the_invariant_from_every_pair_state', E + 'extract_constructor_establishes_the_pair_invariant'),
    ('Vec', 'write', 'src/vec/edit.rs', 'Splice', 'try_finish', 'self.drain.owner.len=next', 1):
        h(E + 'splice_finish_with_a_tail_preserves_the_invariant', E + 'splice_finish_with_a_tail_preserves_the_invariant_unlimited',
          path_assumption='tail_len != 0'),
    ('Vec', 'write', 'src/vec/edit.rs', 'Splice', 'stage_excess', 'self.drain.owner.len=next_len', 1):
        h(E + 'stage_excess_preserves_the_owner_invariant_and_the_filled_pair',
          E + 'stage_excess_preserves_the_owner_invariant_and_the_filled_pair_unlimited'),
    ('Vec', 'write', 'src/vec/edit.rs', 'Splice', 'stage_excess', 'extra.len=Checked::new(0)', 1):
        d('unobservable', 'the store is followed only by `Ok(())` and the drop of the local staging owner `extra`'),
    ('Vec', 'write', 'src/vec/edit.rs', '', 'stage_push', 'extra.len=next', 1): h(E + 'stage_push_preserves_the_invariant'),
    ('Vec', 'write', 'src/vec/ownership.rs', 'Vec', 'into_iter', 'self.len=Checked::new(0)', 1): h(O + 'into_iter_preserves_the_invariant'),
    # Vec lends.
    ('Vec', 'lend', 'src/vec/edit.rs', 'Splice', 'fill', '&mutself.drain.owner.len', 1): h(E + 'splice_fill_preserves_the_owner_and_pair_invariants'),
    ('Vec', 'lend', 'src/vec/edit.rs', '', 'stage_batch', '&mutextra.len', 1): h(E + 'stage_batch_preserves_the_invariant'),
    **{('Vec', 'lend', 'src/vec.rs', 'Vec', 'try_reuse_larger_buffer', expression, 1): h(*EXCHANGE)
       for expression in ('&mutself.ptr', '&mutother.ptr', '&mutself.len', '&mutother.len', '&mutself.cap', '&mutother.cap')},
    # VecDeque (issue #16, unit 4). Constructors.
    ('VecDeque', 'constructor', 'src/deque.rs', 'VecDeque', 'new', 'Self{ptr,cap,head,len,policy,limit,marker}', 1):
        h(Q + 'empty_constructors_establish_the_invariant', note='instantiated at (), u8, u64, [u64; 200] and a 64-aligned type'),
    ('VecDeque', 'constructor', 'src/deque.rs', 'VecDeque', 'empty', 'Self{ptr,cap,head,len,policy,limit,marker}', 1):
        h(Q + 'empty_constructors_establish_the_invariant', Q + 'capacity_constructors_establish_the_invariant',
          Q + 'split_off_preserves_the_invariant_of_both_owners', sized=DEQUE_SIZED),
    ('VecDeque', 'constructor', 'src/deque.rs', 'VecDeque', 'from_vec', 'Self{ptr,len,head,cap,policy,limit,marker}', 1):
        h(Q + 'from_vec_establishes_the_invariant',
          note='the Vec comes from closure_vec_owner (owner Vec): from_vec is reached with every Vec state'),
    ('VecDeque', 'constructor', 'src/deque/traits.rs', 'VecDeque', 'clone_to', 'Self{ptr,cap,head,len,policy,limit,marker}', 1):
        h(Q + 'clone_establishes_the_invariant_of_the_copy', note='the bitwise path at (); the copy is published by its own store'),
    # VecDeque capacity and head of grow.
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'grow', 'self.head=Checked::new(head)', 1):
        h(Q + 'reserve_preserves_the_invariant', Q + 'push_preserves_the_invariant', Q + 'insert_preserves_the_invariant',
          note='at () grown_head(0, len, old, new) is 0'),
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'grow', 'self.cap=cap', 1):
        h(Q + 'reserve_preserves_the_invariant', Q + 'push_preserves_the_invariant', Q + 'insert_preserves_the_invariant',
          sized=DEQUE_SIZED, note='sized only from an empty owner (old == 0), through the capacity constructors'),
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'try_shrink_to', 'self.cap=cap', 1):
        h(Q + 'shrink_preserves_the_invariant_of_a_unit_owner', dead=ZST_RETURN),
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'try_shrink_to', 'self.head=Checked::new(0)', 1):
        h(Q + 'shrink_preserves_the_invariant_of_a_unit_owner', dead=ZST_RETURN),
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'try_shrink_to', 'self.head=Checked::new(head)', 1):
        h(Q + 'shrink_preserves_the_invariant_of_a_unit_owner', dead=ZST_RETURN),
    # VecDeque length and head.
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'try_push_back', 'self.len=Checked::new(add(len,1))', 1):
        h(Q + 'push_preserves_the_invariant'),
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'try_push_front',
     'self.head=Checked::new(geometry::retreat(self.head.get(),1,self.capacity()))', 1):
        h(Q + 'push_preserves_the_invariant', dead=ZST_GUARD),
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'try_push_front', 'self.len=Checked::new(add(self.len(),1))', 1):
        h(Q + 'push_preserves_the_invariant'),
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'pop_front',
     'self.len=Checked::new(geometry::after_pop(self.len(),self.capacity()))', 1): h(Q + 'pop_preserves_the_invariant'),
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'pop_front',
     'self.head=Checked::new(geometry::allocated_physical(self.head.get(),1,self.capacity(),))', 1):
        h(Q + 'pop_preserves_the_invariant', dead=ZST_GUARD),
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'pop_back', 'self.len=Checked::new(last)', 1): h(Q + 'pop_preserves_the_invariant'),
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'truncate', 'self.len=Checked::new(len)', 1):
        h(Q + 'truncate_preserves_the_invariant'),
    **{('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'make_contiguous', expression, occurrence):
       h(Q + 'make_contiguous_preserves_the_invariant', dead=KIND_GUARD)
       for expression, occurrence in (('self.head=Checked::new(0)', 1), ('self.head=Checked::new(b)', 1),
                                      ('self.head=Checked::new(free)', 1), ('self.head=Checked::new(0)', 2))},
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'normalize', 'self.head=Checked::new(0)', 1):
        h(Q + 'into_vec_establishes_the_vec_invariant', dead=HEAD_GUARD),
    ('VecDeque', 'write', 'src/deque/edit.rs', 'VecDeque', 'try_insert_mut',
     'self.head=Checked::new(geometry::retreat(self.head.get(),1,self.capacity()))', 1):
        h(Q + 'insert_preserves_the_invariant', dead=ZST_GUARD),
    ('VecDeque', 'write', 'src/deque/edit.rs', 'VecDeque', 'try_insert_mut', 'self.len=Checked::new(add(self.len(),1))', 1):
        h(Q + 'insert_preserves_the_invariant'),
    ('VecDeque', 'write', 'src/deque/edit.rs', 'VecDeque', 'remove',
     'self.head=Checked::new(geometry::allocated_physical(self.head.get(),1,self.capacity(),))', 1):
        h(Q + 'remove_preserves_the_invariant', dead=ZST_GUARD),
    ('VecDeque', 'write', 'src/deque/edit.rs', 'VecDeque', 'remove', 'self.len=Checked::new(sub(self.len(),1))', 1):
        h(Q + 'remove_preserves_the_invariant'),
    ('VecDeque', 'write', 'src/deque/edit.rs', 'VecDeque', 'rotate_left',
     'self.head=Checked::new(geometry::allocated_physical(self.head.get(),n,self.capacity(),))', 1):
        h(Q + 'rotate_preserves_the_invariant', dead=ZST_RETURN),
    ('VecDeque', 'write', 'src/deque/edit.rs', 'VecDeque', 'rotate_right', 'self.head=Checked::new(head)', 1):
        h(Q + 'rotate_preserves_the_invariant', dead=ZST_RETURN),
    ('VecDeque', 'write', 'src/deque/edit.rs', 'VecDeque', 'try_append', 'self.len=Checked::new(add(len,more))', 1):
        h(Q + 'append_preserves_the_invariant_of_both_owners'),
    ('VecDeque', 'write', 'src/deque/edit.rs', 'VecDeque', 'try_append', 'other.len=Checked::new(0)', 1):
        h(Q + 'append_preserves_the_invariant_of_both_owners'),
    ('VecDeque', 'write', 'src/deque/edit.rs', 'VecDeque', 'try_split_off', 'result.len=Checked::new(count)', 1):
        h(Q + 'split_off_preserves_the_invariant_of_both_owners',
          fresh='letmutresult=Self::empty(self.policy.try_clone()?,self.limit);'),
    ('VecDeque', 'write', 'src/deque/edit.rs', 'VecDeque', 'try_split_off', 'self.len=Checked::new(at)', 1):
        h(Q + 'split_off_preserves_the_invariant_of_both_owners'),
    ('VecDeque', 'write', 'src/deque/edit.rs', 'Repair', 'drop', 'self.owner.len=Checked::new(self.state.restored_len())', 1):
        h(QL + 'retain_preserves_the_invariant',
          note='after the while-let of try_retain_mut, which runs under its loop contract (the predicate restates '
               'ptr through the cfg(kani) getter VecDeque::probe_ptr, owner decision 2026-11-28)'),
    ('VecDeque', 'write', 'src/deque/iter.rs', 'VecDeque', 'drain', 'self.len=Checked::new(start)', 1):
        h(Q + 'drain_preserves_the_invariant'),
    ('VecDeque', 'write', 'src/deque/iter.rs', 'Retire', 'drop',
     'self.owner.len=Checked::new(sub(self.owner.len(),self.consumed))', 1):
        d('unobservable', 'reached only at the end of IntoIter::fold, after core slice folds over the whole ring; fold '
          'consumes the IntoIter, so after the guard only the drop of the consumed owner runs (pinned by '
          'check_retire_fold)'),
    ('VecDeque', 'write', 'src/deque/iter.rs', 'Retire', 'drop',
     'self.owner.head=Checked::new(geometry::physical(self.owner.head.get(),self.consumed,self.owner.capacity(),))', 1):
        d('unobservable', 'as the length store of Retire::drop; also inside `if mem::size_of::<T>() != 0`'),
    ('VecDeque', 'write', 'src/deque/iter.rs', 'Finish', 'drop',
     'd.owner.head=Checked::new(geometry::physical(d.owner.head.get(),removed,d.owner.capacity(),))', 1):
        h(Q + 'drain_preserves_the_invariant', dead=ZST_GUARD),
    ('VecDeque', 'write', 'src/deque/iter.rs', 'Finish', 'drop', 'd.owner.len=Checked::new(add(d.start,d.tail))', 1):
        h(Q + 'drain_preserves_the_invariant'),
    ('VecDeque', 'write', 'src/deque/traits.rs', 'VecDeque', 'clone_to', 'result.len=Checked::new(self.len())', 1):
        h(Q + 'clone_establishes_the_invariant_of_the_copy'),
    ('VecDeque', 'write', 'src/deque/traits.rs', 'VecDeque', 'try_clone_from', 'self.len=Checked::new(0)', 1):
        h(Q + 'clone_from_preserves_the_invariant_of_both_owners'),
    ('VecDeque', 'write', 'src/deque/traits.rs', 'VecDeque', 'try_clone_from', 'self.head=Checked::new(0)', 1):
        h(Q + 'clone_from_preserves_the_invariant_of_both_owners'),
    ('VecDeque', 'write', 'src/deque/traits.rs', 'VecDeque', 'try_clone_from', 'self.len=Checked::new(source.len())', 1):
        h(Q + 'clone_from_preserves_the_invariant_of_both_owners'),
    ('VecDeque', 'write', 'src/deque/traits.rs', 'VecDeque', 'try_extend_copy', 'self.head=Checked::new(0)', 1):
        h(Q + 'extend_copy_preserves_the_invariant'),
    ('VecDeque', 'write', 'src/deque/traits.rs', 'VecDeque', 'try_extend_copy', 'self.len=Checked::new(add(len,values.len()))', 1):
        h(Q + 'extend_copy_preserves_the_invariant'),
    ('VecDeque', 'write', 'src/deque/traits.rs', 'VecDeque', 'try_resize', 'self.len=Checked::new(new_len)', 1):
        h(Q + 'resize_preserves_the_invariant'),
    # The borrowed Scratch (issue #16, unit 8), at T = () over a dangling slice of any length.
    ('Scratch', 'constructor', 'src/scratch.rs', 'Scratch', 'new', 'Self{storage,len}', 1):
        h(SB + 'constructor_establishes_the_invariant'),
    ('Scratch', 'write', 'src/scratch.rs', 'Scratch', 'try_push', 'self.len=Checked::new(end)', 1):
        h(SB + 'push_preserves_the_invariant'),
    ('Scratch', 'write', 'src/scratch.rs', 'Scratch', 'pop', 'self.len=Checked::new(index)', 1):
        h(SB + 'pop_preserves_the_invariant'),
    ('Scratch', 'write', 'src/scratch.rs', 'Scratch', 'truncate', 'self.len=Checked::new(len)', 1):
        h(SB + 'truncate_preserves_the_invariant',
          note='also reached from Scratch::drop (clear) and Rollback::drop (truncate to the original length)'),
    ('Scratch', 'write', 'src/scratch.rs', 'Scratch', 'copy_admitted', 'self.len=Checked::new(end)', 1):
        h(SB + 'extend_copy_preserves_the_invariant', note='through try_extend_copy and the copy path of try_extend_cloned'),
    ('Scratch', 'write', 'src/scratch.rs', 'Scratch', 'try_resize', 'self.len=Checked::new(new_len)', 1):
        h(SB + 'resize_preserves_the_invariant'),
    ('Scratch', 'write', 'src/scratch.rs', 'Scratch', 'try_resize_with_init', 'guard.owner.len=Checked::new(next)', 1):
        dict(disposition='guarded-store', reason='rule D (scripts/guarded_store.py; approved by the owner on 2026-11-29)'),
    # Issue #16, group A (owner decision of 2026-12-17): the Capacity closure. Each harness runs
    # T = () and the sized pointer-free types u8, u64, [u64; 200] and a 64-aligned type.
    ('Capacity', 'constructor', 'src/capacity.rs', 'Capacity', 'empty', 'Self{count,element}', 1): h('vec::growth_proofs::capacity_closure::closure_capacity_constructors_establish_the_invariant'),
    ('Capacity', 'constructor', 'src/capacity.rs', 'Capacity', 'try_new', 'Self{count,element}', 1): h('vec::growth_proofs::capacity_closure::closure_capacity_constructors_establish_the_invariant'),
    ('Capacity', 'constructor', 'src/capacity.rs', 'Capacity', 'from_validated_raw', 'Self{count,element}', 1):
        h('vec::growth_proofs::capacity_closure::closure_capacity_constructors_establish_the_invariant', note='the literal of the unsafe constructor, given the count of a Capacity<T>; each call of the '
                     'constructor is a site of its own (kind call)'),
    # The one core-semantics site the decision admits (CORE_SEMANTICS_SITES pins it and its body).
    ('Capacity', 'constructor', 'src/capacity.rs', 'Capacity', 'for_slice', 'Self{count,element}', 1):
        d('core-semantics', 'the count is logical_capacity of the length of a safe slice argument; a valid Rust '
          'slice satisfies its array byte bound', item='core-semantics'),
    ('Capacity', 'call', 'src/deque.rs', 'VecDeque', 'from_vec', 'Capacity::from_validated_raw', 1):
        h('vec::growth_proofs::sized::closure_capacity_from_vec_establishes_the_invariant', note='re-wraps the count of the consumed Vec, a Capacity<T> of the same T'),
    ('Capacity', 'call', 'src/vec/ownership.rs', 'Vec', 'from_raw_parts', 'Capacity::from_validated_raw', 1):
        d('trust-boundary', 'the count is the capacity argument of the public unsafe fn Vec::from_raw_parts, '
          'whose documented contract states a valid array layout', item='public-unsafe-caller'),
}


def compact(text):
    return re.sub(r'\s+', '', text)


def strip_comments(text):
    return re.sub(r'//[^\n]*', '', text)


def block(text, start):
    opening = text.index('{', start)
    end, depth = opening + 1, 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[opening + 1:end - 1]


def functions(root, file):
    """Every `fn` of a proof file: name -> list of (body, is a harness).

    A `macro_rules!` definition is listed under `name!`, so that a harness that
    expands it is checked with the macro's text."""
    text = strip_comments((Path(root) / file).read_text())
    modules = []
    for m in re.finditer(r'\bmod\s+(\w+)\s*\{', text):
        inner = block(text, m.end() - 1)
        modules.append((m.end(), m.end() + len(inner), m.group(1)))

    def module(position):
        return tuple(name for start, end, name in modules if start <= position < end)
    found = {}
    for m in re.finditer(r'\bmacro_rules!\s*(\w+)\s*', text):
        found.setdefault(m.group(1) + '!', []).append((block(text, m.end()), False, module(m.start())))
    for m in re.finditer(r'\bfn\s+(\w+)\s*[<(]', text):
        harness = bool(re.search(r'#\[kani::proof\]\s*(#\[[^\]]*\]\s*)*$', text[:m.start()]))
        found.setdefault(m.group(1), []).append((block(text, m.end()), harness, module(m.start())))
    return found


def resolve(sources, file, scope, name):
    """The definitions a name in `scope` of `file` can refer to: the innermost
    enclosing module that defines it, else every other proof file's top level."""
    local = sources[file].get(name, [])
    for depth in range(len(scope), -1, -1):
        hits = [(file, x) for x in local if x[2] == scope[:depth]]
        if hits:
            return hits
    return [(f, x) for f, s in sources.items() if f != file for x in s.get(name, []) if not x[2]]


# The proof files whose functions a harness of each owner may call.
PROOF_SETS = {
    'Vec': ['src/vec/query_proofs.rs', 'src/vec/metadata_proofs.rs', 'src/vec/growth_proofs.rs',
            'src/vec/edit_proofs.rs', 'src/vec/ownership_proofs.rs', 'src/vec/cursor_proofs.rs'],
    'Buffer': ['src/boxed/buffer_proofs.rs'],
    'VecDeque': ['src/deque/closure_proofs.rs', 'src/deque/guard_proofs.rs'],
    'BinaryHeap': ['src/collections/binary_heap/closure_proofs.rs', 'src/collections/binary_heap/peek_guard_proofs.rs',
                   'src/collections/binary_heap/drain_guard_proofs.rs'],
    # One proof file holds the ScratchBuf and the borrowed Scratch harnesses.
    'Scratch': ['src/scratch/closure_proofs.rs'],
    # Issue #16, group A: the Capacity harnesses are in the Vec growth proofs.
    'Capacity': ['src/vec/growth_proofs.rs'],
}


def proof_sources(root, owner):
    return {f: functions(root, f) for f in PROOF_SETS[owner]}


def check_fixtures(root):
    """The pinned helpers assume exactly their listed facts; the invariants are the stated text."""
    for (file, name), expected in HELPERS.items():
        bodies = functions(root, file).get(name, [])
        assert len(bodies) == 1, ('fixture helper missing or duplicated', file, name)
        assumes = re.findall(r'kani::assume\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)', compact(bodies[0][0]))
        assert assumes == expected, ('fixture helper assumptions changed', file, name, assumes)
        assert 'any_where' not in bodies[0][0], ('fixture helper restricts a value', file, name)
    for owner, row in OWNERS.items():
        file, text = row['invariant']
        bodies = functions(root, file).get('closure_invariant', [])
        assert len(bodies) == 1 and compact(bodies[0][0]) == text, ('owner invariant changed', owner)
    for (file, name), text in PAIR_INVARIANTS.items():
        bodies = functions(root, file).get(name, [])
        assert len(bodies) == 1 and compact(bodies[0][0]) == text, ('pair invariant changed', file, name)
    assert set(HELPER_OWNERS) == set(HELPERS) and set(HELPER_OWNERS.values()) <= set(OWNERS), 'helper owner table changed'
    vec = compact(strip_comments((Path(root) / 'src/vec.rs').read_text()))
    for getter in VEC_GETTERS:
        assert vec.count(getter) == 1, ('Vec getter read by closure_vec_owner changed', getter)


def check_extra_assumptions(root, groups):
    """EXTRA_ASSUMPTION lists every harness registered with an extra assumption,
    and each listed harness does assume more than a fixture helper."""
    import verify_source
    registered = {name for extras in verify_source.EXTRA.values() for extra in extras
                  if extra.get('extra_assumption') for name in extra['harnesses']}
    assert registered <= set(EXTRA_ASSUMPTION), ('extra-assumption harness not listed', registered - set(EXTRA_ASSUMPTION))
    cache = {}
    for name in EXTRA_ASSUMPTION:
        assert name in groups, ('harness is not in a group that the certificate runs', name)
        assert admissible(root, name, 'write', cache) == 'assumes more than a fixture helper', \
            ('listed extra-assumption harness assumes nothing more', name)


def check_privacy(root):
    """The owner words are private: only the owner's module can write them."""
    for owner, row in OWNERS.items():
        file, name = row['struct']
        text = strip_comments((Path(root) / file).read_text())
        m = re.search(r'\bstruct\s+' + name + r'\s*<', text)
        assert m, ('owner struct missing', owner)
        fields = [f.strip() for f in block(text, m.end()).split(',') if f.strip()]
        assert fields and not [f for f in fields if f.startswith('pub')], ('owner field not private', owner, fields)
        assert {f.split(':')[0].strip() for f in fields} >= set(row['words']), ('owner words changed', owner, fields)
    # Child modules of the owner modules are proof files only, or files inside them.
    for path in [Path(root) / 'src/vec.rs', *sorted((Path(root) / 'src/vec').rglob('*.rs')), Path(root) / 'src/boxed/buffer.rs',
                 Path(root) / 'src/deque.rs', *sorted((Path(root) / 'src/deque').rglob('*.rs')),
                 Path(root) / 'src/scratch.rs', *sorted((Path(root) / 'src/scratch').rglob('*.rs'))]:
        for target in re.findall(r'#\[path\s*=\s*"([^"]+)"\]', strip_comments(path.read_text())):
            assert target.endswith('proofs.rs'), ('owner module includes another file', path, target)


ASSUME = r'kani::assume\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)'


def admissible(root, harness, kind, cache, fresh=False, allowed=(), uses=None):
    """None when the harness is admissible for a site of this kind, else the reason.

    `allowed` lists assumptions (compacted text) that an entry's path
    assumption accepts; any other assumption makes the harness inadmissible.
    `uses`, when given, receives the owners of the fixture helpers the harness
    calls (HELPER_OWNERS)."""
    prefix = max((p for p in PROOF_FILES if harness.startswith(p)), key=len, default=None)
    if prefix is None:
        return 'no proof file is registered for its module'
    file = PROOF_FILES[prefix]
    name = harness.rsplit('::', 1)[1]
    owner = next(o for o, files in PROOF_SETS.items() if file in files)
    sources = cache.setdefault(owner, proof_sources(root, owner))
    own = [x for x in sources[file].get(name, []) if x[1]]
    if len(own) != 1:
        return 'not a single #[kani::proof] function in ' + file
    helpers = set(HELPERS)
    seen, pending, used, texts = set(), [(file, own[0])], set(), []
    while pending:
        f, (body, _, scope) = pending.pop()
        if (f, body) in seen:
            continue
        seen.add((f, body))
        texts.append(body)
        # Every identifier that names a proof function or macro: a call, a
        # function passed by name (to a macro) or a macro invocation.
        for called in set(re.findall(r'(?<![.\w])(\w+!?)', body)):
            for target in resolve(sources, f, scope, called):
                if (target[0], called) in helpers:
                    used.add(called)
                    if uses is not None:
                        uses.add(HELPER_OWNERS[(target[0], called)])
                else:
                    pending.append(target)
    text = compact(''.join(texts))
    extra = re.findall(ASSUME, text)
    if 'any_where' in text or text.count('kani::assume') != len(extra) or sorted(extra) != sorted(allowed):
        return 'assumes more than a fixture helper'
    if (re.search(r'(?<![\w:])(Vec|Buffer|VecDeque|BinaryHeap|ScratchBuf|Scratch|IntoIter)(::<[^{}]*>)?\{', text)
            or re.search(r'(?<![\w:])(Vec|Buffer)(::<.*?>)?::from_raw_parts\(', text) or re.search(r'(?<![\w.])units\(', text)):
        return 'builds an owner outside the fixture helpers'
    # A harness that stores to or lends an owner word itself narrows the state
    # like an assumption; the one exception is the pinned lend statement of a
    # harness in caller_bindings.LEND_HARNESSES, which repeats the product lend.
    from caller_bindings import LEND_HARNESSES
    lend = r'&mut(?:raw)?\w+(?:\.\w+)*\.(?:len|cap|limit|layout|ptr|head|storage)\b'
    pinned = sorted(x for row in LEND_HARNESSES.values() if row['harness'] == harness
                    for _, h in row['statements'] for x in re.findall(lend, h))
    if re.search(r'\.(?:len|cap|limit|layout|ptr|head|storage)[-+*/]?=(?!=)', text):
        return 'stores to an owner word itself'
    if sorted(re.findall(lend, text)) != pinned:
        return 'lends an owner word itself'
    if kind in ('write', 'lend') and not fresh and not used:
        return 'takes no owner from a fixture helper'
    return None


def harness_groups():
    import verify_source
    from source_certificate import FOUNDATION_GROUPS
    run = {}
    for group in FOUNDATION_GROUPS:
        for name in verify_source.GROUPS[group]['harnesses']:
            run.setdefault(name, []).append(group)
        for extra in verify_source.EXTRA.get(group, ()):
            for name in extra['harnesses']:
                run.setdefault(name, []).append(group)
    return run


def raw_parts_calls(root, out):
    """Calls of an owner's public unsafe constructor, from the unsafe-operation scanner."""
    from scanner_tools import scanner
    from caller_bindings import parsed_operations
    root = Path(root)
    files = sorted(str(p.relative_to(root)) for p in (root / 'src').rglob('*.rs') if not p.name.endswith('proofs.rs'))
    rows = json.loads(subprocess.check_output([str(scanner('unsafe_sites')), *files], cwd=root, text=True))
    calls = []
    others = {'Box::from_raw_parts', 'crate::boxed::Box::from_raw_parts', 'NonNull::slice_from_raw_parts',
              'core::ptr::NonNull::slice_from_raw_parts', 'core::slice::from_raw_parts', 'slice::from_raw_parts',
              'alloc::vec::Vec::from_raw_parts'}
    for site in parsed_operations(rows, Path(out) / 'operations'):
        context = compact(site.get('context', '')).split('<')[0]
        for op in site.get('operations', []):
            name = re.sub(r'::<.*?>(?=::)', '', compact(op['operation']))
            if op['kind'] != 'call' or 'from_raw_parts' not in name or name.endswith('from_raw_parts_mut'):
                continue
            if name == 'Self::from_raw_parts':
                name = context + '::from_raw_parts'
            if name in others:
                continue
            owner = next((o for o, row in OWNERS.items() if name in row['constructor_calls'] or name == o + '::from_raw_parts'), None)
            assert owner is not None, ('unclassified from_raw_parts call', site['file'], site['function'], name)
            calls.append(dict(owner=owner, kind='call', file=site['file'], context=context,
                              full_context=compact(site.get('context', '')),
                              function=site['function'], expression='Vec::from_raw_parts', line=site['line']))
    return calls


def unsafe_constructor_calls(root, out):
    """Calls of the `pub(crate) unsafe` constructor of an owner (`constructor_calls`) other than
    `from_raw_parts`, from the unsafe-operation scanner: today Capacity::from_validated_raw."""
    from scanner_tools import scanner
    from caller_bindings import parsed_operations
    root = Path(root)
    files = sorted(str(p.relative_to(root)) for p in (root / 'src').rglob('*.rs') if not p.name.endswith('proofs.rs'))
    rows = json.loads(subprocess.check_output([str(scanner('unsafe_sites')), *files], cwd=root, text=True))
    calls = []
    for site in parsed_operations(rows, Path(out) / 'operations-constructors'):
        for op in site.get('operations', []):
            name = re.sub(r'::<.*?>(?=::)', '', compact(op['operation']))
            if op['kind'] != 'call' or 'from_validated_raw' not in name:
                continue
            owner = next((o for o, row in OWNERS.items() if name in row['constructor_calls']), None)
            assert owner is not None, ('unclassified unsafe constructor call', site['file'], site['function'], name)
            calls.append(dict(owner=owner, kind='call', file=site['file'], context=compact(site.get('context', '')).split('<')[0],
                              full_context=compact(site.get('context', '')), function=site['function'],
                              expression=name.rsplit('::', 2)[-2] + '::from_validated_raw', line=site['line']))
    return calls


def sites(root, out):
    from caller_bindings import inventory, lend_bindings
    rows = inventory(root, out)
    found = []
    constructors = {}
    for r in rows:
        if r['kind'] != 'field':
            continue
        context = compact(r['context']).split('<')[0]
        ctor = compact(r['detail']['constructor'])
        for owner in OWNERS:
            if (ctor == 'Self' and context == owner) or ctor == owner:
                key = (owner, r['file'], context, r['function'], ctor)
                constructors.setdefault(key, []).append(r)
    for (owner, file, context, function, ctor), items in constructors.items():
        assert owner_file(owner, file), ('owner constructed outside its module', owner, file)
        fields = ','.join(compact(x['detail']['field']) for x in items)
        found.append(dict(owner=owner, kind='constructor', file=file, context=context, function=function,
                          expression=ctor + '{' + fields + '}', line=items[0]['line']))
    for r in rows:
        if r['kind'] != 'write':
            continue
        target = compact(r['detail']['target'])
        parts = target.lstrip('*').split('.')
        for owner, row in OWNERS.items():
            if owner_file(owner, r['file']) and parts[-1] in row['words'] and (len(parts) > 1 or target.startswith('*')):
                found.append(dict(owner=owner, kind='write', file=r['file'], context=compact(r['context']).split('<')[0],
                                  full_context=compact(r['context']),
                                  function=r['function'], expression=compact(r['expression']), line=r['line']))
    # caller_bindings binds lends of ptr/len/cap/limit/layout and refuses them
    # outside the foundation files; `head` is a VecDeque word only, so a borrow
    # or pattern binding of any VecDeque word is refused here.
    for r in rows:
        if r['kind'] in ('field_borrow', 'field_pattern') and owner_file('VecDeque', r['file']):
            members = r['detail'].get('members', [r['detail'].get('member')])
            assert not set(members) & set(OWNERS['VecDeque']['words']), ('borrow of a VecDeque word', r['file'], r['line'])
        if r['kind'] in ('field_borrow', 'field_pattern') and owner_file('Scratch', r['file']):
            members = r['detail'].get('members', [r['detail'].get('member')])
            assert not set(members) & set(OWNERS['Scratch']['words']), ('borrow of a Scratch word', r['file'], r['line'])
    lends, _ = lend_bindings(rows, lambda name: name)
    for b in lends:
        r = b['site']
        owner = next(o for o in OWNERS if owner_file(o, r['file']))
        found.append(dict(owner=owner, kind='lend', file=r['file'], context=compact(r['context']).split('<')[0],
                          function=r['function'], expression=compact(r['expression']), line=r['line']))
    found += raw_parts_calls(root, out)
    found += unsafe_constructor_calls(root, out)
    count = {}
    for s in sorted(found, key=lambda s: (s['file'], s['line'])):
        base = (s['owner'], s['kind'], s['file'], s['context'], s['function'], s['expression'])
        count[base] = count.get(base, 0) + 1
        s['occurrence'] = count[base]
        s['key'] = base + (count[base],)
    return found


def check_path_assumption(root):
    """`tail_len != 0` selects the only path of Splice::try_finish that reaches its store."""
    body = compact(strip_comments(block((Path(root) / 'src/vec/edit.rs').read_text(),
                                        (Path(root) / 'src/vec/edit.rs').read_text().index('pub fn try_finish('))))
    branch = 'ifself.drain.tail_len==0{'
    assert body.count(branch) == 1 and body.count('self.drain.owner.len=next;') == 1, 'try_finish shape changed'
    start = body.index(branch) + len(branch) - 1
    inner = block(body, start)
    assert inner.endswith('returnOk(());') and 'self.drain.owner.len=' not in inner, 'empty-tail branch changed'
    end = start + len(inner) + 2
    assert body.index('self.drain.owner.len=next;') > end, 'the store moved into the empty-tail branch'
    before = body[:body.index('self.drain.owner.len=next;')]
    assert not re.search(r'tail_len[-+*/]?=(?!=)|&mut[\w.]*tail_len', before), 'tail_len written before the store'
    case = functions(root, 'src/vec/edit_proofs.rs').get('closure_splice_finish_case', [])
    assert len(case) == 1, 'whole try_finish case missing'
    case = compact(case[0][0])
    assert case.count('kani::assume') == 1 and 'kani::assume(tail_len!=0)' in case and 'lettail_len=drain.tail_len;' in case, \
        'the path assumption of the whole try_finish harness changed'
    return ('the store `self.drain.owner.len = next` follows the `if self.drain.tail_len == 0 { .. return Ok(()); }` '
            'branch, which writes no owner word, and tail_len is not written before it; the harness assumes only '
            'tail_len != 0 beyond its helpers')


def enclosing_body(root, site):
    """The comment-stripped, compacted body of the function that holds the site."""
    text = strip_comments((Path(root) / site['file']).read_text())
    offset = sum(len(line) + 1 for line in text.split('\n')[:site['line'] - 1])
    heads = [m for m in re.finditer(r'\bfn\s+' + site['function'] + r'\b', text) if m.start() < offset]
    assert heads, ('enclosing function not found', site['key'])
    return compact(block(text, heads[-1].end()))


def check_dead(root, site, dead):
    """The store does not execute at T = (): the guard text is checked, the argument recorded."""
    kind, guard, argument = dead
    body = enclosing_body(root, site)
    expression = site['expression']
    total = body.count(expression)
    assert total >= 1, ('dead store not found in its function', site['key'])
    if kind == 'enclosed':
        guarded, start = 0, 0
        while (i := body.find(guard, start)) >= 0:
            guarded += block(body, i + len(guard) - 1).count(expression)
            start = i + len(guard)
        assert guarded == total, ('store not inside its guard', site['key'], guard)
    else:
        first = body.index(expression)
        found = False
        for m in re.finditer(r'if([^{};]*)\{return[^{};]*;\}', body[:first]):
            depth = body[:m.start()].count('{') - body[:m.start()].count('}')
            if depth == 0 and guard in m.group(1).split('||'):
                found = True
        assert found, ('no early return before the store', site['key'], guard)
    return 'not executed at T = (): ' + argument


def check_retire_fold(root):
    """IntoIter::fold consumes its iterator and ends with the second slice fold."""
    text = strip_comments((Path(root) / 'src/deque/iter.rs').read_text())
    heads = [m for m in re.finditer(r'\bfn\s+fold<B,\s*F:\s*FnMut\(B,\s*T\)\s*->\s*B>\(mut self,', text)]
    assert len(heads) == 1, 'IntoIter::fold signature changed'
    body = compact(block(text, heads[0].end()))
    guard = 'letmutguard=Retire{owner:&mutself.owner,consumed:0,};'
    assert body.count(guard) == 1 and body.endswith('letvalue=a.iter().fold(initial,&mutconsume);b.iter().fold(value,consume)'), \
        'IntoIter::fold shape changed'
    assert 'self' not in body[body.index(guard) + len(guard):], 'IntoIter::fold uses self after the guard'
    return ('IntoIter::fold takes `mut self`; after `let mut guard = Retire { owner: &mut self.owner, .. }` it uses '
            'only the slices, and its last expression is `b.iter().fold(value, consume)`, so the guard drop is '
            'followed only by the drop of the consumed owner')


OBSERVED = {'from_vec': [
    ('src/deque.rs', 'pub fn from_vec(',
     'let(ptr,len,cap,policy,limit)=source.into_raw_parts();Self{ptr,len:Checked::new(len),head:Checked::new(0),'
     'cap:unsafe{Capacity::from_validated_raw(cap)},policy,limit,marker:PhantomData,}'),
    ('src/vec/ownership.rs', 'pub fn into_raw_parts(',
     'letowner=core::mem::ManuallyDrop::new(self);(owner.ptr,owner.len.get(),owner.cap.get(),'
     'unsafe{core::ptr::read(&owner.policy)},owner.limit,)')]}


def check_observed(root, site, through):
    """The Vec built at the call goes straight to the pinned functions that copy its words."""
    body = enclosing_body(root, site)
    assert body.count('letowner=unsafe{Vec::from_raw_parts(') == 1 and body.endswith('Ok(Self::from_vec(owner))'), \
        ('the adopted Vec is not handed to from_vec', site['key'])
    for file, head, expected in OBSERVED[through]:
        text = strip_comments((Path(root) / file).read_text())
        assert text.count(head) == 1 and compact(block(text, text.index(head))) == expected, ('pinned body changed', file, head)
    return ('the Vec is passed only to VecDeque::from_vec, which copies len, cap and limit through Vec::into_raw_parts '
            'verbatim; the harness reads them from the deque')


# Issue #16, unit 7. A wrapper is a struct whose one private word is a value of
# a closed owner; its invariant is that owner's invariant of the field. The
# field's words are private to the inner owner's module (check_privacy), so a
# wrapper changes them only through the inner owner's methods, which are its
# sites. `check_wrapper` pins this and maps the wrapper's own sites: every
# struct literal, every lend of the field, every whole-value swap; a write of
# the field or a pattern binding of it fails.
HP = 'collections::binary_heap::proofs::closure::closure_'
SP = 'scratch::proofs::closure::closure_'
HEAP_FILES = ('src/collections/binary_heap.rs', 'src/collections/binary_heap/core.rs',
              'src/collections/binary_heap/geometry.rs', 'src/collections/binary_heap/iter.rs')


def vc(via, reason):
    # `via`: compacted text that occurs exactly once in the enclosing function
    # and hands the field to a method of the inner owner (or exchanges whole values).
    return dict(disposition='inner-closure', via=via, reason=reason)


WRAPPERS = {
    'BinaryHeap': dict(
        struct=('src/collections/binary_heap.rs', 'BinaryHeap'), field='data:Vec<T,P,L>', inner='Vec', files=HEAP_FILES,
        kernel_file='src/collections/binary_heap/core.rs',
        # The two heap helpers that receive the field: only Vec methods touch it.
        helpers={('src/collections/binary_heap/core.rs', 'unsafe fn set_len<'): 'let_=unsafe{data.try_set_len(len)};',
                 ('src/collections/binary_heap/core.rs', 'unsafe fn pop_nonempty<'):
                     'letlast=sub(data.len(),1);letvalue=unsafe{data.as_ptr().add(last).read()};unsafe{set_len(data,last)};'
                     'iflast==0{returnvalue;}letresult=unsafe{data.as_mut_ptr().replace(value)};'
                     'unsafe{sift_bottom(data.as_mut_slice(),0,last)};result'},
        # The kernels that the heap runs on the field's elements take a slice, never the Vec.
        kernels=('unsafefnsift_up<T:Ord>(data:&mut[T],', 'unsafefnsift_down<T:Ord>(data:&mut[T],',
                 'unsafefnsift_bottom<T:Ord>(data:&mut[T],', 'fnrebuild<T:Ord>(data:&mut[T])',
                 'fnrebuild_tail<T:Ord>(data:&mut[T],'),
        # (kind, file, context, function, expression, occurrence) -> entry.
        sites={
            ('constructor', 'src/collections/binary_heap.rs', 'BinaryHeap', 'new', 'Self{data}', 1):
                h(HP + 'constructors_establish_the_invariant'),
            ('constructor', 'src/collections/binary_heap.rs', 'BinaryHeap', 'try_with_capacity', 'Self{data}', 1):
                h(HP + 'constructors_establish_the_invariant'),
            ('constructor', 'src/collections/binary_heap.rs', 'BinaryHeap', 'new_in', 'Self{data}', 1):
                h(HP + 'constructors_establish_the_invariant'),
            ('constructor', 'src/collections/binary_heap.rs', 'BinaryHeap', 'try_with_capacity_in', 'Self{data}', 1):
                h(HP + 'constructors_establish_the_invariant'),
            ('constructor', 'src/collections/binary_heap.rs', 'BinaryHeap', 'from_vec', 'Self{data}', 1):
                h(HP + 'constructors_establish_the_invariant',
                  note='run at N = 3 through try_from_array; the field is the moved-in Vec value, and '
                       'rebuild(data.as_mut_slice()) before the literal takes &mut [T]'),
            ('constructor', 'src/collections/binary_heap.rs', 'BinaryHeap', 'try_clone', 'Self{data}', 1):
                h(HP + 'constructors_establish_the_invariant'),
            ('lend', 'src/collections/binary_heap.rs', 'BinaryHeap', 'pop', '&mutself.data', 1):
                h(HP + 'push_pop_preserve_the_invariant'),
            ('lend', 'src/collections/binary_heap.rs', 'BinaryHeap', 'try_append', '&mutother.data', 1):
                vc('self.data.try_reuse_larger_buffer(&mutother.data)', 'a Vec method (Vec site, the exchange harnesses)'),
            ('lend', 'src/collections/binary_heap.rs', 'BinaryHeap', 'try_append', '&mutother.data', 2):
                vc('self.data.try_append(&mutother.data)', 'a Vec method (Vec site, the append harnesses)'),
            ('swap', 'src/collections/binary_heap.rs', 'BinaryHeap', 'try_append', '::core::mem::swap(self,other)', 1):
                vc('pubfntry_append(&mutself,other:&mutSelf)', 'exchanges two whole BinaryHeap values'),
            ('swap', 'src/collections/binary_heap.rs', 'BinaryHeap', 'try_append', '::core::mem::swap(self,other)', 2):
                vc('pubfntry_append(&mutself,other:&mutSelf)', 'exchanges two whole BinaryHeap values'),
            ('lend', 'src/collections/binary_heap.rs', 'PeekMut', 'deref_mut', '&mutself.heap.data', 1):
                h(HP + 'peek_mut_restores_the_length'),
            ('lend', 'src/collections/binary_heap.rs', 'PeekMut', 'drop', '&mutself.heap.data', 1):
                h(HP + 'peek_mut_restores_the_length'),
            ('lend', 'src/collections/binary_heap.rs', 'PeekMut', 'pop', '&mutthis.heap.data', 1):
                h(HP + 'peek_mut_restores_the_length'),
            ('lend', 'src/collections/binary_heap.rs', 'PeekMut', 'pop', '&mutthis.heap.data', 2):
                h(HP + 'peek_mut_restores_the_length'),
            ('lend', 'src/collections/binary_heap/iter.rs', 'Drain', 'new', '&mutheap.data', 1):
                h(HP + 'drain_retires_the_length'),
        }),
    # Issue #16, unit 8: ScratchBuf, owned fixed storage over one Vec word. Its
    # field is private to scratch::owned (no child module); the Vec words change
    # only through Vec methods (auto-reference calls on `self.values`). It has no
    # helper that receives the field and no kernel.
    'ScratchBuf': dict(
        struct=('src/scratch/owned.rs', 'ScratchBuf'), field='values:Vec<T,P,L>', inner='Vec',
        files=('src/scratch/owned.rs',), kernel_file=None, helpers={}, kernels=(),
        sites={
            **{('constructor', 'src/scratch/owned.rs', 'ScratchBuf', function, expression, 1):
               h(SP + 'constructors_establish_the_invariant')
               for function, expression in (('new', 'Self{values}'), ('try_with_capacity_in', 'Self{values}'),
                                            ('try_with_capacity_and_limit_in', 'ScratchBuf{values}'))},
            ('constructor', 'src/scratch/owned.rs', 'ScratchBuf', 'from_vec', 'Self{values}', 1):
                h(SP + 'from_vec_and_copies_establish_the_invariant',
                  note='the Vec comes from closure_vec_owner (owner Vec): from_vec is reached with every Vec state'),
            ('constructor', 'src/scratch/owned.rs', 'ScratchBuf', 'try_clone', 'Self{values}', 1):
                h(SP + 'from_vec_and_copies_establish_the_invariant'),
            ('constructor', 'src/scratch/owned.rs', 'ScratchBuf', 'try_clone_in', 'ScratchBuf{values}', 1):
                h(SP + 'from_vec_and_copies_establish_the_invariant'),
        }),
}


# Issue #16, Vec and Box local premises: a pair owner keeps one Vec and a cursor
# state, and its invariant ties the cursor to the capacity of that Vec (the
# pair invariant of PAIR_INVARIANTS, assumed by its fixture helper). Its fields
# are private to one file, so every site is read from that file: each struct
# literal (scanner inventory) and each use of a field is mapped to a harness
# that runs it and asserts the pair invariant, or is a pinned read.
def pr(reason):
    return dict(disposition='read', reason=reason)


PAIRS = {
    'IntoIter': dict(
        struct=('src/vec/ownership.rs', 'IntoIter'), fields='owner:Vec<T,P,L>,span:crate::span::Span',
        words=('owner', 'span'), inner='Vec',
        invariant=('src/vec/ownership_proofs.rs', 'closure_iter_invariant'),
        helper=('src/vec/ownership_proofs.rs', 'closure_iter'),
        # The cursor getters take `&self`: whole compacted signatures in the cursor's file.
        getters=('src/span.rs', ('pub(crate)fnfront(&self)->usize{', 'pub(crate)fnlen(&self)->usize{')),
        # (kind, function, expression, occurrence) -> entry.
        sites={
            ('constructor', 'into_iter', 'IntoIter{owner,span}', 1): h(O + 'into_iter_preserves_the_invariant'),
            ('use', 'next', 'self.span.next()', 1): h(O + 'iter_steps_preserve_the_pair_invariant'),
            ('use', 'next_back', 'self.span.next_back()', 1): h(O + 'iter_steps_preserve_the_pair_invariant'),
            ('swap', 'try_clone_from', 'mem::swap(self,&mutreplacement)', 1):
                h(O + 'iter_clone_from_replaces_the_whole_value_under_the_pair_invariant',
                  O + 'whole_value_exchange_keeps_both_invariants'),
            **{('use', function, 'self.span.' + getter + '()', occurrence): pr('a `&self` getter of the cursor')
               for function, getter, occurrence in (
                   ('as_slice', 'front', 1), ('as_slice', 'len', 1), ('size_hint', 'len', 1), ('drop', 'len', 1),
                   ('drop', 'front', 1), ('as_mut_slice', 'front', 1), ('as_mut_slice', 'len', 1),
                   ('try_clone_in', 'len', 1), ('try_clone_in', 'len', 2))},
            **{('use', function, 'self.owner.ptr.as_ptr()', 1): pr('reads the pointer word of the Vec; no word is written')
               for function in ('as_slice', 'next', 'next_back', 'drop', 'as_mut_slice')},
            **{('use', function, 'self.owner.policy.try_clone()', 1): pr('`TryClone::try_clone(&self)` of the policy')
               for function in ('try_clone_from', 'try_clone')},
            **{('use', function, 'self.owner.limit', 1): pr('a copy of the limit word')
               for function in ('try_clone_from', 'try_clone', 'try_clone_in')},
        }),
}


def pair_sites(root, out, name, row):
    """The sites of a pair owner: its literals from the scanner inventory and every use of a field in its file."""
    from caller_bindings import inventory
    root = Path(root)
    file, struct = row['struct']
    text = strip_comments((root / file).read_text())
    m = re.search(r'\bstruct\s+' + struct + r'\s*<', text)
    assert m, ('pair struct missing', name)
    fields = compact(block(text, m.end())).rstrip(',')
    # Private fields: only this file (and proof files it includes) can name them.
    assert fields == row['fields'], ('pair fields changed', name, fields)
    assert not (root / file[:-3]).is_dir(), ('pair module has child files', name)
    for target in re.findall(r'#\[path\s*=\s*"([^"]+)"\]', text):
        assert target.endswith('proofs.rs'), ('pair module includes another file', file, target)
    getter_file, getters = row['getters']
    cursor = compact(strip_comments((root / getter_file).read_text()))
    for head in getters:
        assert cursor.count(head) == 1, ('cursor getter no longer takes &self', name, head)
    words = list(row['words'])
    assert all(re.search(r'(?:^|,)' + w + ':', row['fields']) for w in words), ('pair words are not its fields', name)
    found = []
    for r in inventory(root, Path(out) / ('pair-' + name)):
        if r['file'] != file or r['kind'] != 'field':
            continue
        context = compact(r.get('context', '')).split('<')[0]
        ctor = compact(r['detail']['constructor'])
        if (ctor == 'Self' and context == struct) or ctor == struct:
            found.append((r['line'], 'constructor', r['function'], compact(r['detail']['field'])))
    literals = {}
    for line, kind, function, field in found:
        literals.setdefault(function, []).append((line, field))
    result = []
    for function, items in literals.items():
        assert sorted(f for _, f in items) == sorted(words), ('pair literal without every field', name, function, items)
        result.append(dict(kind='constructor', function=function, expression=struct + '{' + ','.join(words) + '}',
                           line=min(l for l, _ in items)))
    # A literal or a pattern of the struct that the inventory did not list, and a field reached
    # through a receiver that is not a plain name, are refused.
    assert len(re.findall(r'(?<![:\w])' + struct + r'\s*\{', text)) == len(result), ('pair literal or pattern outside the inventory', name)
    assert not re.search(r'[)\]?]\s*\.(?:' + '|'.join(words) + r')\b', text), ('pair field of an unnamed receiver', name)
    # Every use of a field: `x.word` with the calls chained to it, and every whole-value exchange.
    fns = [(n.group(1), text.index('{', n.end()), n.start()) for n in re.finditer(r'\bfn\s+(\w+)', text)
           if ';' not in text[n.end():text.index('{', n.end())]]
    bodies = [(fn, start, start + len(block(text, head)) + 2) for fn, start, head in fns]

    def enclosing(position):
        inside = [fn for fn, start, end in bodies if start <= position < end]
        return inside[-1] if inside else ''
    pattern = (r'(?<![\w.])\w+\.(?:' + '|'.join(words) + r')\b(?:\.\w+(?:\([^()]*\))?)*'
               r'|mem::(?:swap|replace|take)\([^;]*\)')
    for use in re.finditer(pattern, text):
        expression = compact(use.group(0))
        kind = 'swap' if expression.startswith('mem::') else 'use'
        if kind == 'use':
            # Keep the field and at most two links after it, each with a call's arguments.
            expression = re.match(r'\w+\.\w+(?:\.\w+(?:\([^()]*\))?){0,2}', expression).group(0)
        result.append(dict(kind=kind, function=enclosing(use.start()), expression=expression,
                           line=text.count('\n', 0, use.start()) + 1))
    count = {}
    for s in result:
        base = (s['kind'], s['function'], s['expression'])
        count[base] = count.get(base, 0) + 1
        s['occurrence'] = count[base]
        s['key'] = base + (count[base],)
    return result


def pair_report(root, out, closed, groups, cache, pairs=None):
    """A pair owner is closed while its inner owner is closed, every literal, cursor transition and
    whole-value exchange has an admissible harness, and every other use of a field is a pinned read."""
    result = {}
    for name, row in (PAIRS if pairs is None else pairs).items():
        assert row['invariant'] in PAIR_INVARIANTS and row['helper'] in HELPERS, ('pair invariant or helper is not pinned', name)
        assert HELPER_OWNERS[row['helper']] == row['inner'], ('pair helper of another owner', name)
        file = row['struct'][0]
        found = pair_sites(root, out, name, row)
        keys = [s['key'] for s in found]
        assert len(keys) == len(set(keys)), ('duplicate pair site', name)
        missing = [s['key'] for s in found if s['key'] not in row['sites']]
        assert not missing, ('pair site without an entry', missing)
        stale = sorted(set(row['sites']) - set(keys))
        assert not stale, ('pair entry without a site', stale)
        rows = []
        for s in found:
            entry = row['sites'][s['key']]
            r = dict(kind=s['kind'], file=file, line=s['line'], context=name, function=s['function'], expression=s['expression'],
                     occurrence=s['occurrence'], disposition=entry['disposition'])
            if entry['disposition'] == 'harness':
                evidence, refused = [], []
                for harness in entry['harnesses']:
                    assert harness in groups, ('harness is not in a group that the certificate runs', harness)
                    uses = set()
                    reason = admissible(Path(root), harness, 'write' if s['kind'] != 'constructor' else s['kind'], cache, uses=uses)
                    if reason is None and not uses <= closed:
                        reason = 'assumes the invariant of an owner that is not closed: ' + ', '.join(sorted(uses - closed))
                    (refused if reason else evidence).append(dict(harness=harness, groups=groups[harness], reason=reason,
                                                                  uses=sorted(uses)))
                r.update(harnesses=evidence, refused=refused, note=entry.get('note'))
                # Every listed harness is needed: a refused one leaves the site uncovered.
                if refused or not evidence:
                    r['disposition'] = 'uncovered'
            else:
                assert entry['disposition'] == 'read' and s['kind'] == 'use', ('only a field use can be a read', s['key'])
                r.update(reason=entry['reason'])
            rows.append(r)
        blocking = [r for r in rows if r['disposition'] == 'uncovered']
        inner = row['inner'] in closed
        result[name] = dict(closed=inner and not blocking, instantiation='zero-sized element', pair_of=row['inner'],
                            sites=rows, depends_on=[row['inner']],
                            blocking=[dict(kind=r['kind'], file=r['file'], line=r['line'], function=r['function'],
                                           expression=r['expression'], disposition=r['disposition'],
                                           reason=[x['reason'] for x in r.get('refused', [])]) for r in blocking]
                            + ([] if inner else [dict(kind='inner', file=file, line=0, function='',
                                                      expression=row['fields'], disposition='inner-not-closed',
                                                      reason=row['inner'] + ' is not closed')]),
                            sized_capacity_harnesses=[], sized_types=[],
                            counts={k: sum(r['disposition'] == k for r in rows) for k in sorted({r['disposition'] for r in rows})})
    return result


def wrapper_sites(root, out, name, row):
    """The sites of a wrapper from the scanner inventory, with the structural pins."""
    from caller_bindings import inventory
    root = Path(root)
    file, struct = row['struct']
    text = strip_comments((root / file).read_text())
    m = re.search(r'\bstruct\s+' + struct + r'\s*<', text)
    assert m, ('wrapper struct missing', name)
    fields = compact(block(text, m.end())).rstrip(',')
    assert fields == row['field'], ('wrapper fields changed', name, fields)
    actual = {str(p.relative_to(root)) for p in [root / file, *(root / file[:-3]).rglob('*.rs')]
              if not p.name.endswith('proofs.rs')}
    assert actual == set(row['files']), ('wrapper files changed', name, sorted(actual))
    for f in row['files']:
        for target in re.findall(r'#\[path\s*=\s*"([^"]+)"\]', strip_comments((root / f).read_text())):
            assert target.endswith('proofs.rs'), ('wrapper module includes another file', f, target)
    for (f, head), body in row['helpers'].items():
        source = strip_comments((root / f).read_text())
        assert source.count(head) == 1 and compact(block(source, source.index(head))) == body, \
            ('wrapper helper changed', name, head)
    kernels = compact(strip_comments((root / row['kernel_file']).read_text())) if row['kernels'] else ''
    for head in row['kernels']:
        assert kernels.count(head) == 1, ('kernel no longer takes a slice', name, head)
    word = row['field'].split(':')[0]
    rows = inventory(root, Path(out) / ('wrapper-' + name))
    found = []
    for r in rows:
        if r['file'] not in row['files']:
            continue
        context = compact(r.get('context', '')).split('<')[0]
        if r['kind'] == 'field':
            ctor = compact(r['detail']['constructor'])
            if (ctor == 'Self' and context == struct) or ctor == struct:
                assert compact(r['detail']['field']) == word, ('wrapper literal with another field', r)
                found.append(dict(kind='constructor', file=r['file'], context=context, function=r['function'],
                                  expression=ctor + '{' + word + '}', line=r['line']))
        elif r['kind'] == 'write':
            target = compact(r['detail']['target'])
            assert target.lstrip('*').split('.')[-1] != word, ('write of a wrapper word', r['file'], r['line'])
        elif r['kind'] == 'field_pattern':
            assert r['detail'].get('member') != word, ('pattern binding of a wrapper word', r['file'], r['line'])
        elif r['kind'] == 'field_borrow':
            members = r['detail'].get('members', [r['detail'].get('member')])
            if members[-1] == word:
                found.append(dict(kind='lend', file=r['file'], context=context, function=r['function'],
                                  expression=compact(r['expression']), line=r['line']))
        elif r['kind'] == 'protocol_call' and re.search(r'mem::(swap|replace|take)$', compact(r['detail']['callee'])):
            found.append(dict(kind='swap', file=r['file'], context=context, function=r['function'],
                              expression=compact(r['expression']), line=r['line']))
    count = {}
    for s in sorted(found, key=lambda s: (s['file'], s['line'])):
        base = (s['kind'], s['file'], s['context'], s['function'], s['expression'])
        count[base] = count.get(base, 0) + 1
        s['occurrence'] = count[base]
        s['key'] = base + (count[base],)
    return found


def wrapper_report(root, out, closed, groups, cache, wrappers=None):
    """A wrapper is closed while its inner owner is closed and every site is mapped."""
    result = {}
    for name, row in (WRAPPERS if wrappers is None else wrappers).items():
        found = wrapper_sites(root, out, name, row)
        keys = [s['key'] for s in found]
        assert len(keys) == len(set(keys)), ('duplicate wrapper site', name)
        missing = [s['key'] + (s['line'],) for s in found if s['key'] not in row['sites']]
        assert not missing, ('wrapper site without an entry', missing)
        stale = sorted(set(row['sites']) - set(keys))
        assert not stale, ('wrapper entry without a site', stale)
        rows = []
        for s in found:
            entry = row['sites'][s['key']]
            r = dict(kind=s['kind'], file=s['file'], line=s['line'], context=s['context'], function=s['function'],
                     expression=s['expression'], occurrence=s['occurrence'], disposition=entry['disposition'])
            if entry['disposition'] == 'harness':
                evidence, refused = [], []
                for harness in entry['harnesses']:
                    assert harness in groups, ('harness is not in a group that the certificate runs', harness)
                    uses = set()
                    reason = admissible(Path(root), harness, s['kind'], cache, uses=uses)
                    if reason is None and not uses <= closed:
                        reason = 'assumes the invariant of an owner that is not closed: ' + ', '.join(sorted(uses - closed))
                    (refused if reason else evidence).append(dict(harness=harness, groups=groups[harness], reason=reason,
                                                                  uses=sorted(uses)))
                r.update(harnesses=evidence, refused=refused, note=entry.get('note'))
                if not evidence:
                    r['disposition'] = 'uncovered'
            elif entry['disposition'] == 'inner-closure':
                assert s['kind'] != 'constructor', ('a wrapper literal needs a harness', s['key'])
                assert enclosing_body(root, s).count(entry['via']) == 1 or \
                    compact(strip_comments((Path(root) / s['file']).read_text())).count(entry['via']) == 1, \
                    ('pinned hand-over moved', s['key'], entry['via'])
                r.update(via=entry['via'], reason=entry['reason'])
            else:
                raise AssertionError(('unknown wrapper disposition', s['key'], entry['disposition']))
            rows.append(r)
        blocking = [r for r in rows if r['disposition'] == 'uncovered']
        inner = row['inner'] in closed
        result[name] = dict(closed=inner and not blocking, instantiation='zero-sized element', wrapper_of=row['inner'],
                            sites=rows, depends_on=[row['inner']],
                            blocking=[dict(kind=r['kind'], file=r['file'], line=r['line'], function=r['function'],
                                           expression=r['expression'], disposition=r['disposition'],
                                           reason=[x['reason'] for x in r.get('refused', [])]) for r in blocking]
                            + ([] if inner else [dict(kind='inner', file=row['struct'][0], line=0, function='',
                                                      expression=row['field'], disposition='inner-not-closed',
                                                      reason=row['inner'] + ' is not closed')]),
                            sized_capacity_harnesses=[], sized_types=[],
                            counts={k: sum(r['disposition'] == k for r in rows) for k in sorted({r['disposition'] for r in rows})})
    return result


def report(root=ROOT, out=None, table=None, groups=None, wrappers=None, pairs=None):
    root = Path(root)
    out = Path(out or ROOT / 'target/verification/owner-closure')
    out.mkdir(parents=True, exist_ok=True)
    table = SITES if table is None else table
    groups = harness_groups() if groups is None else groups
    check_privacy(root)
    check_fixtures(root)
    check_extra_assumptions(root, groups)
    path_reason = check_path_assumption(root)
    retire_reason = check_retire_fold(root)
    found = sites(root, out)
    keys = [s['key'] for s in found]
    assert len(keys) == len(set(keys)), 'duplicate site key'
    missing = [s for s in found if s['key'] not in table]
    assert not missing, ('site without an entry', [s['key'] + (s['line'],) for s in missing])
    stale = sorted(set(table) - set(keys))
    assert not stale, ('entry without a site', stale)
    cache = {}
    rows_by_owner = {}
    for owner in OWNERS:
        rows = []
        for s in [s for s in found if s['owner'] == owner]:
            entry = table[s['key']]
            row = dict(kind=s['kind'], file=s['file'], line=s['line'], context=s['context'], function=s['function'],
                       expression=s['expression'], occurrence=s['occurrence'], disposition=entry['disposition'])
            if entry['disposition'] == 'harness':
                assert entry['harnesses'], ('harness entry without a harness', s['key'])
                evidence, refused = [], []
                fresh = entry.get('fresh')
                if fresh:
                    source = (root / s['file']).read_text()
                    head = source.index('fn ' + s['function'])
                    assert compact(strip_comments(block(source, head))).count(fresh) == 1, ('fresh owner statement moved', s['key'])
                    row['fresh_owner'] = fresh
                if entry.get('dead'):
                    row['dead'] = check_dead(root, s, entry['dead'])
                if entry.get('observed'):
                    row['observed'] = check_observed(root, s, entry['observed'])
                for name in entry['harnesses']:
                    assert name in groups, ('harness is not in a group that the certificate runs', name)
                    uses = set()
                    if name in EXTRA_ASSUMPTION:
                        # Admissible for this site only when its path assumption
                        # is the harness's one extra assumption, checked above.
                        accepted = PATH_ASSUMPTIONS.get(entry.get('path_assumption'))
                        if accepted and accepted['site'] == s['key'] and entry['path_assumption'] == EXTRA_ASSUMPTION[name]:
                            reason = admissible(root, name, s['kind'], cache, fresh=bool(fresh), allowed=accepted['assumes'],
                                                uses=uses)
                            if reason is None:
                                row['path_assumption'] = dict(assumption=entry['path_assumption'], reason=path_reason)
                        else:
                            reason = 'extra assumption: ' + EXTRA_ASSUMPTION[name]
                    else:
                        reason = admissible(root, name, s['kind'], cache, fresh=bool(fresh), uses=uses)
                    (refused if reason else evidence).append(dict(harness=name, groups=groups[name], reason=reason,
                                                                  uses=sorted(uses)))
                sized = []
                for name in entry.get('sized', []):
                    assert name in groups, ('harness is not in a group that the certificate runs', name)
                    uses = set()
                    reason = admissible(root, name, s['kind'], cache, uses=uses)
                    (refused if reason else sized).append(dict(harness=name, groups=groups[name], reason=reason,
                                                               uses=sorted(uses)))
                row.update(harnesses=evidence, refused=refused, sized=sized, note=entry.get('note'))
            elif entry['disposition'] == 'guarded-store':
                import guarded_store
                row.update(reason=entry['reason'], guarded=guarded_store.check(root, s['key']))
            else:
                row.update(reason=entry['reason'])
                if entry['disposition'] == 'trust-boundary':
                    assert entry.get('item') in TRUST_BOUNDARY, ('trust-boundary outside the fixed list', s['key'])
                    # A constructor literal, or (coordinator acceptance of 2026-12-17, reported to the owner) a call of an owner's unsafe
                    # constructor, inside a public unsafe fn whose arguments are the caller's.
                    assert s['kind'] in ('constructor', 'call'), ('trust-boundary only for a constructor', s['key'])
                    text = compact(strip_comments((root / s['file']).read_text()))
                    assert 'pubunsafefn' + s['function'] + '(' in text, ('not a public unsafe fn', s['key'])
                    row['item'] = TRUST_BOUNDARY[entry['item']]
                elif entry['disposition'] == 'core-semantics':
                    assert entry.get('item') == 'core-semantics' and s['key'] in CORE_SEMANTICS_SITES, \
                        ('core-semantics at a closure site the decision does not admit', s['key'])
                    text = compact(strip_comments((root / s['file']).read_text()))
                    assert text.count(CORE_SEMANTICS_SITES[s['key']]) == 1, ('core-semantics site body changed', s['key'])
                    row['item'] = CORE_SEMANTICS_ITEM
                elif entry['disposition'] == 'not-instantiable':
                    # The enclosing impl fixes the element type to u8: Vec<u8, ..>,
                    # or String, whose bytes are a Vec<u8>.
                    assert s.get('full_context', '').startswith(('Vec<u8,', 'String<')), \
                        ('instantiable at a zero-sized element', s['key'], s.get('full_context'))
                else:
                    assert entry['disposition'] in ('unobservable', 'uncovered') or entry['disposition'].startswith('other-unit:'), \
                        ('unknown disposition', s['key'], entry['disposition'])
                    assert s['kind'] != 'constructor' or entry['disposition'] != 'unobservable', s['key']
                    if entry['disposition'] == 'unobservable' and s['file'] == 'src/deque/iter.rs' and s['context'] == 'Retire':
                        row['pinned'] = retire_reason
            rows.append(row)
        rows_by_owner[owner] = rows
    # Joint closure, a greatest fixpoint: start from every owner closed and
    # remove an owner while one of its sites has no harness whose helpers all
    # belong to owners still closed. The invariants then hold together: each
    # constructor and writer of each closed owner was run assuming only the
    # invariants of closed owners.
    # A harness of an owner may assume that owner's own invariant (the
    # inductive step); the invariants of other owners count only while they
    # are closed.
    closed = set(OWNERS)

    def counts(x, owner):
        return set(x['uses']) - {owner} <= closed
    while True:
        still = set()
        for owner, rows in rows_by_owner.items():
            blocked = [r for r in rows if r['disposition'].startswith('other-unit:') or r['disposition'] == 'uncovered'
                       or (r['disposition'] == 'harness' and not any(counts(x, owner) for x in r['harnesses']))
                       or (r['kind'] == 'constructor' and r['disposition'] not in ('harness', 'trust-boundary', 'core-semantics'))]
            if not blocked:
                still.add(owner)
        if still == closed:
            break
        closed = still
    result = {}
    for owner, rows in rows_by_owner.items():
        for r in rows:
            if r['disposition'] != 'harness':
                continue
            waiting = [x for x in r['harnesses'] if not counts(x, owner)]
            for x in waiting:
                x['reason'] = 'assumes the invariant of an owner that is not closed: ' + ', '.join(
                    o for o in x['uses'] if o not in closed and o != owner)
            r['refused'] = r['refused'] + waiting
            r['harnesses'] = [x for x in r['harnesses'] if counts(x, owner)]
            r['sized'] = [x for x in r['sized'] if counts(x, owner)]
            if not r['harnesses']:
                r['disposition'] = 'uncovered'
        blocking = [r for r in rows if r['disposition'] in ('uncovered',) or r['disposition'].startswith('other-unit:')
                    or (r['kind'] == 'constructor' and r['disposition'] not in ('harness', 'trust-boundary', 'core-semantics'))]
        assert (not blocking) == (owner in closed), ('joint closure inconsistent', owner)
        sized = sorted({x['harness'] for r in rows for x in r.get('sized', [])})
        result[owner] = dict(closed=not blocking, instantiation='zero-sized element', sites=rows,
                             depends_on=sorted({o for r in rows for x in r.get('harnesses', []) for o in x['uses']} - {owner}),
                             blocking=[dict(kind=r['kind'], file=r['file'], line=r['line'], function=r['function'],
                                            expression=r['expression'], disposition=r['disposition'],
                                            reason=r.get('reason') or [x['reason'] for x in r.get('refused', [])])
                                       for r in blocking],
                             sized_capacity_harnesses=sized, sized_types=SIZED_TYPES if sized else [],
                             counts={k: sum(r['disposition'] == k for r in rows) for k in sorted({r['disposition'] for r in rows})})
    result.update(wrapper_report(root, out, closed, groups, cache, wrappers))
    result.update(pair_report(root, out, closed, groups, cache, pairs))
    (out / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


RETAIN_SITE = ('VecDeque', 'write', 'src/deque/edit.rs', 'Repair', 'drop',
               'self.owner.len=Checked::new(self.state.restored_len())', 1)


def controls(root=ROOT, out=None):
    """Defects, each must make the result not closed or fail the script."""
    import shutil
    import tempfile
    out = Path(out or ROOT / 'target/verification/owner-closure') / 'controls'
    results = []

    def copy():
        work = Path(tempfile.mkdtemp(prefix='owner-closure-', dir=out))
        shutil.copytree(Path(root) / 'src', work / 'src')
        # The rule D check reads its verified arithmetic from the direct-Verus entry.
        shutil.copytree(Path(root) / 'tools/direct-verus', work / 'tools/direct-verus')
        return work

    def mutate(work, file, old, new):
        path = work / file
        text = path.read_text()
        assert text.count(old) == 1, ('control anchor', file, old)
        path.write_text(text.replace(old, new))

    out.mkdir(parents=True, exist_ok=True)
    work = copy()
    mutate(work, 'src/boxed/buffer.rs', '        self.len = Checked::new(needed);\n        Ok(())\n    }\n    #[inline]\n    pub(super) fn append',
           '        self.len = Checked::new(needed);\n        self.len = Checked::new(needed);\n        Ok(())\n    }\n    #[inline]\n    pub(super) fn append')
    try:
        report(work, out / 'unmapped')
        results.append(dict(name='unmapped-write', detected=False))
    except AssertionError as error:
        results.append(dict(name='unmapped-write', detected='site without an entry' in str(error), error=str(error)[:300]))
    work = copy()
    mutate(work, 'src/boxed/buffer_proofs.rs', '    let result = owner.push((), kani::any());',
           '    kani::assume(owner.len.get() == 0);\n    let result = owner.push((), kani::any());')
    r = report(work, out / 'assume')
    results.append(dict(name='harness-assumption', detected=not r['Buffer']['closed'], blocking=r['Buffer']['blocking']))
    groups = harness_groups()
    groups.pop(B + 'push_preserves_the_invariant_for_every_unit_owner')
    try:
        report(root, out / 'group', groups=groups)
        results.append(dict(name='harness-out-of-group', detected=False))
    except AssertionError as error:
        results.append(dict(name='harness-out-of-group', detected='not in a group' in str(error), error=str(error)[:300]))
    table = dict(SITES)
    key = ('Buffer', 'lend', 'src/boxed/buffer.rs', 'Buffer', 'collect_rest', '&mutself.len', 1)
    table[key] = d('other-unit:9', 'control')
    r = report(root, out / 'other-unit', table=table)
    results.append(dict(name='other-unit-site', detected=not r['Buffer']['closed'], blocking=r['Buffer']['blocking']))
    # Issue #16, unit 4: the joint closure of Vec and VecDeque.
    work = copy()
    mutate(work, 'src/deque/edit.rs', '        self.len = Checked::new(at);\n        Ok(result)',
           '        self.len = Checked::new(at);\n        self.len = Checked::new(at);\n        Ok(result)')
    try:
        report(work, out / 'deque-unmapped')
        results.append(dict(name='deque-unmapped-write', detected=False))
    except AssertionError as error:
        results.append(dict(name='deque-unmapped-write', detected='site without an entry' in str(error), error=str(error)[:300]))
    # The retain harness weakened by an assumption, or the retain store left
    # without a harness: VecDeque is not closed, and through the joint closure
    # neither is Vec. Then each Vec<->VecDeque conversion harness weakened.
    for name, anchor in [('retain-harness-assumption', '        let result = owner.try_retain_mut(|_| closure_choice());'),
                         ('into-vec-harness-assumption', '    let values = owner.into_vec();'),
                         ('from-vec-harness-assumption', '    let owner = VecDeque::from_vec(source);')]:
        work = copy()
        mutate(work, 'src/deque/closure_proofs.rs', anchor, '    kani::assume(kani::any());\n' + anchor)
        r = report(work, out / name)
        results.append(dict(name=name, detected=not r['Vec']['closed'] and not r['VecDeque']['closed'],
                            blocking=r['Vec']['blocking'] + r['VecDeque']['blocking']))
    table = dict(SITES)
    table[RETAIN_SITE] = d('uncovered', 'control: the retain harness is not registered')
    r = report(root, out / 'retain-uncovered', table=table)
    results.append(dict(name='retain-uncovered', detected=not r['VecDeque']['closed'] and not r['Vec']['closed'],
                        blocking=r['VecDeque']['blocking'] + r['Vec']['blocking']))
    # Issue #16, unit 7: the BinaryHeap wrapper.
    r = report(root, out / 'heap-vec-open', table=table)
    results.append(dict(name='heap-inner-not-closed', detected=not r['BinaryHeap']['closed'] and r['Vec']['closed'] is False,
                        blocking=r['BinaryHeap']['blocking']))
    work = copy()
    mutate(work, 'src/collections/binary_heap/closure_proofs.rs', '    let touch: bool = kani::any();',
           '    kani::assume(kani::any());\n    let touch: bool = kani::any();')
    r = report(work, out / 'heap-assume')
    results.append(dict(name='heap-harness-assumption', detected=not r['BinaryHeap']['closed'] and r['Vec']['closed'],
                        blocking=r['BinaryHeap']['blocking']))
    for name, file, old, new, expected in [
            ('heap-unmapped-lend', 'src/collections/binary_heap.rs', '        self.data.clear()',
             '        (&mut self.data).clear()', 'wrapper site without an entry'),
            ('heap-second-field', 'src/collections/binary_heap.rs', '    data: Vec<T, P, L>,\n}',
             '    data: Vec<T, P, L>,\n    spare: usize,\n}', 'wrapper fields changed'),
            ('heap-field-write', 'src/collections/binary_heap.rs', '        self.data.clear()',
             '        self.data = Vec::new_in(unsafe { core::ptr::read(self.data.allocation_policy()) })', 'write of a wrapper word'),
            ('heap-helper-changed', 'src/collections/binary_heap/core.rs', '    let _ = unsafe { data.try_set_len(len) };',
             '    let _ = unsafe { data.try_set_len(len) };\n    data.clear();', 'wrapper helper changed')]:
        work = copy()
        mutate(work, file, old, new)
        try:
            report(work, out / name)
            results.append(dict(name=name, detected=False))
        except AssertionError as error:
            results.append(dict(name=name, detected=expected in str(error), error=str(error)[:300]))
    # Issue #16, unit 8: the borrowed Scratch and its rule D site.
    key = ('Scratch', 'write', 'src/scratch.rs', 'Scratch', 'try_resize_with_init', 'guard.owner.len=Checked::new(next)', 1)
    scratch_table = dict(SITES)
    scratch_table[key] = d('uncovered', 'control: the loop store without rule D')
    r = report(root, out / 'scratch-guarded-removed', table=scratch_table)
    results.append(dict(name='scratch-guarded-removed', detected=not r['Scratch']['closed'], blocking=r['Scratch']['blocking']))
    work = copy()
    mutate(work, 'src/scratch/closure_proofs.rs', '        let pushed = owner.try_push(()).is_ok();',
           '        kani::assume(owner.is_empty());\n        let pushed = owner.try_push(()).is_ok();')
    r = report(work, out / 'scratch-assume')
    results.append(dict(name='scratch-harness-assumption', detected=not r['Scratch']['closed'], blocking=r['Scratch']['blocking']))
    for name, old, new, expected in [
            ('scratch-unmapped-write', '        self.len = Checked::new(index);',
             '        self.len = Checked::new(index);\n        self.len = Checked::new(index);', 'site without an entry'),
            ('scratch-guarded-admission-ignored',
             '        geometry::admitted_end(0, new_len, self.capacity())\n            .ok_or(InitError::Storage(Error::Capacity))?;\n        let original',
             '        let _ = geometry::admitted_end(0, new_len, self.capacity())\n            .ok_or(InitError::Storage(Error::Capacity));\n        let original',
             'guarded function body changed'),
            ('scratch-storage-borrow', '        let index = self.len();\n        let Some(place)',
             '        let index = self.len();\n        let _ = &mut self.storage;\n        let Some(place)', 'borrow of a Scratch word')]:
        work = copy()
        mutate(work, 'src/scratch.rs', old, new)
        try:
            report(work, out / name)
            results.append(dict(name=name, detected=False))
        except AssertionError as error:
            results.append(dict(name=name, detected=expected in str(error), error=str(error)[:300]))
    # Issue #16, unit 8: the ScratchBuf wrapper.
    r = report(root, out / 'scratchbuf-vec-open', table=table)
    results.append(dict(name='scratchbuf-inner-not-closed', detected=not r['ScratchBuf']['closed'] and r['Vec']['closed'] is False,
                        blocking=r['ScratchBuf']['blocking']))
    work = copy()
    mutate(work, 'src/scratch/closure_proofs.rs', '    let copy = source.try_clone();',
           '    kani::assume(kani::any());\n    let copy = source.try_clone();')
    r = report(work, out / 'scratchbuf-assume')
    results.append(dict(name='scratchbuf-harness-assumption', detected=not r['ScratchBuf']['closed'] and r['Vec']['closed'],
                        blocking=r['ScratchBuf']['blocking']))
    for name, file, old, new, expected in [
            ('scratchbuf-unmapped-lend', 'src/scratch/owned.rs', '        self.values.clear()',
             '        (&mut self.values).clear()', 'wrapper site without an entry'),
            ('scratchbuf-second-field', 'src/scratch/owned.rs', '    values: Vec<T, P, L>,\n}',
             '    values: Vec<T, P, L>,\n    spare: usize,\n}', 'wrapper fields changed'),
            ('scratchbuf-field-write', 'src/scratch/owned.rs', '        self.values.clear()',
             '        self.values = Vec::new_in(unsafe { core::ptr::read(self.values.allocation_policy()) })',
             'write of a wrapper word'),
            ('scratchbuf-unmapped-literal', 'src/scratch/owned.rs', '    pub fn into_vec(self) -> Vec<T, P, L> {\n        self.values\n    }',
             '    pub fn into_vec(self) -> Vec<T, P, L> {\n        self.values\n    }\n    pub fn rewrap(values: Vec<T, P, L>) -> Self {\n        Self { values }\n    }',
             'wrapper site without an entry')]:
        work = copy()
        mutate(work, file, old, new)
        try:
            report(work, out / name)
            results.append(dict(name=name, detected=False))
        except AssertionError as error:
            results.append(dict(name=name, detected=expected in str(error), error=str(error)[:300]))
    # Issue #16, Vec and Box local premises: the pair owner IntoIter.
    r = report(root, out / 'iterator-vec-open', table=table)
    results.append(dict(name='iterator-inner-not-closed', detected=not r['IntoIter']['closed'] and r['Vec']['closed'] is False,
                        blocking=r['IntoIter']['blocking']))
    work = copy()
    mutate(work, 'src/vec/ownership_proofs.rs', '    let remaining = back - front;\n    assert!(it.as_slice().len() == remaining',
           '    let remaining = back - front;\n    kani::assume(remaining > 0);\n    assert!(it.as_slice().len() == remaining')
    r = report(work, out / 'iterator-assume')
    results.append(dict(name='iterator-harness-assumption', detected=not r['IntoIter']['closed'] and r['Vec']['closed'],
                        blocking=r['IntoIter']['blocking']))
    step = '        let index = self.span.next()?;\n'
    for name, file, old, new, expected in [
            ('iterator-unmapped-transition', 'src/vec/ownership.rs', step, '        self.span.clear();\n' + step,
             'pair site without an entry'),
            ('iterator-field-write', 'src/vec/ownership.rs', step, '        self.span = crate::span::Span::full(usize::MAX);\n' + step,
             'pair site without an entry'),
            ('iterator-field-lend', 'src/vec/ownership.rs', step, '        let _ = &mut self.owner;\n' + step,
             'pair site without an entry'),
            ('iterator-unmapped-literal', 'src/vec/ownership.rs', 'impl<T> Default for IntoIter<T> {',
             'impl<T> IntoIter<T> {\n    pub fn rewrap(owner: Vec<T>, span: crate::span::Span) -> Self {\n        IntoIter { owner, span }\n    }\n}\n'
             'impl<T> Default for IntoIter<T> {', 'pair site without an entry'),
            ('iterator-pattern', 'src/vec/ownership.rs', step, '        let IntoIter { span, .. } = self;\n        span.clear();\n' + step,
             'pair literal or pattern outside the inventory'),
            ('iterator-third-field', 'src/vec/ownership.rs', '    span: crate::span::Span,\n}', '    span: crate::span::Span,\n    extra: usize,\n}',
             'pair fields changed'),
            ('iterator-getter-writes', 'src/span.rs', '    pub(crate) fn front(&self) -> usize {', '    pub(crate) fn front(&mut self) -> usize {',
             'cursor getter no longer takes &self')]:
        work = copy()
        mutate(work, file, old, new)
        try:
            report(work, out / name)
            results.append(dict(name=name, detected=False))
        except AssertionError as error:
            results.append(dict(name=name, detected=expected in str(error), error=str(error)[:300]))
    # Owner decision of 2026-12-17: core-semantics only at the for_slice literal of Capacity.
    capacity_try_new = ('Capacity', 'constructor', 'src/capacity.rs', 'Capacity', 'try_new', 'Self{count,element}', 1)
    buffer_new = ('Buffer', 'constructor', 'src/boxed/buffer.rs', 'Buffer', 'new', 'Self{ptr,len,cap,layout,policy}', 1)
    for name, key in [('core-semantics-other-capacity-site', capacity_try_new),
                      ('core-semantics-other-owner-site', buffer_new)]:
        table = dict(SITES)
        table[key] = d('core-semantics', 'control', item='core-semantics')
        try:
            report(root, out / name, table=table)
            results.append(dict(name=name, detected=False))
        except AssertionError as error:
            results.append(dict(name=name, detected='core-semantics at a closure site the decision does not admit' in str(error),
                                error=str(error)[:300]))
    work = copy()
    mutate(work, 'src/capacity.rs', '        let count = logical_capacity(mem::size_of::<T>(), values.len(), limit);',
           '        let count = logical_capacity(mem::size_of::<T>(), values.len(), limit).wrapping_add(1);')
    try:
        report(work, out / 'core-semantics-body-changed')
        results.append(dict(name='core-semantics-body-changed', detected=False))
    except AssertionError as error:
        results.append(dict(name='core-semantics-body-changed', detected='core-semantics site body changed' in str(error),
                            error=str(error)[:300]))
    shutil.rmtree(out, ignore_errors=True)
    return results



# ---------------------------------------------------------------------------
# Issue #16 unit 3, owner decision of 2026-12-09 (item 5, option (a)): the map
# words of `BTreeMap` (`root`, `height`, `len`) by model theorem and pinned
# projection, and the coordinator decision of the same day (rule A) on the
# same-named fields of other structs.
#
# This closure is separate from `report()`: `BTreeMap` is not an entry of
# OWNERS, it is never an instantiated-kani owner, and its result grants no
# basis by itself. The per-row checker of the two B-tree bases reads it.
#
# A site is a store to a word: a field write `x.w = ..` (state_sites kind
# `write`), a struct literal of `BTreeMap`, or a call of a mutating method on
# the word (`x.root.take()`; found by a text scan here because the state_sites
# inventory has no kind for it). Every site in the files that can reach the
# private fields (`btree_map.rs`, `btree_map/**`) needs an entry:
#
# - `model-theorem`: the stored expression is pinned (it is part of the key),
#   the whole body of the function is pinned (BTREE_BODIES), the entry names
#   the tree-model function the store is read as, and the Verus theorems of
#   tools/direct-verus/btree-tree-model.rs that give the word's condition after
#   it. The theorem statements are pinned (MAP_THEOREM_PINS), the model file has
#   no `assume`, `admit` or `external_body`, and Verus `--no-cheating` must pass
#   when `verus=True`. Trust: the reviewed projection of the two B-tree bases,
#   extended to the map words; not a solver proof of the product.
# - `not-owner-word`: the store is to a field of another struct with the same
#   name. For `self.w` the enclosing impl's self type is not `BTreeMap` and its
#   own struct definition has the field `w` (so no auto-deref reaches
#   `BTreeMap`); otherwise the whole body and the signature are pinned. Grants
#   nothing.
# - `uncovered`: no theorem yet; the owner is not closed while one remains.
# ---------------------------------------------------------------------------
import hashlib

BTREE_STRUCT = ('src/collections/btree_map.rs', 'BTreeMap')
BTREE_WORDS = ('root', 'height', 'len')
BTREE_MODEL = 'tools/direct-verus/btree-tree-model.rs'
# Methods on a word that only read it (`Checked::get`, `Option<Link>` is Copy).
BTREE_READ_METHODS = {'get', 'is_none', 'is_some', 'map', 'checked_sub', 'ok_or'}
MAP_WORDS_NOTE = 'map words by model projection'


def btree_file(file):
    return file == 'src/collections/btree_map.rs' or file.startswith('src/collections/btree_map/')


def mt(model, theorems, note=None, callers=()):
    # `callers`: (file, context, function) whose pinned bodies give the stored
    # value (e.g. `new_len` passed into `commit_fit`).
    return dict(disposition='model-theorem', model=model, theorems=list(theorems), note=note, callers=list(callers))


def nw(how, reason):
    return dict(disposition='not-owner-word', how=how, reason=reason)


BM = 'src/collections/btree_map.rs'
BULK = 'src/collections/btree_map/bulk.rs'
OPS = 'src/collections/btree_map/operations.rs'
ITER = 'src/collections/btree_map/iter.rs'
CLONE_LABEL = 'identity model; clone faithfulness is projection-only'
MOVE_LABEL = 'identity model; move faithfulness is projection-only'
CLONE_NODE = ('src/collections/btree_map/operations.rs', '', 'clone_node')
INSERT = (('src/collections/btree_map.rs', 'BTreeMap', 'try_insert_at'),
          ('src/collections/btree_map/entry.rs', 'VacantEntry', 'try_insert_with'))
PLAN = (('src/collections/btree_map.rs', 'BTreeMap', 'plan_insert'),)

# (kind, file, context, function, expression, occurrence) -> entry
BTREE_SITES = {
    ('constructor', BM, 'BTreeMap', 'new_in', 'Self{root,height,len,policy,marker}', 1):
        mt('map_pairs(None, 0)', ['empty_map_words']),
    ('write', BM, 'BTreeMap', 'clear', 'self.len=Checked::new(0)', 1): mt('map_pairs(None, 0)', ['empty_map_words']),
    ('write', BM, 'BTreeMap', 'clear', 'self.height=Checked::new(0)', 1): mt('map_pairs(None, 0)', ['empty_map_words']),
    ('method', BM, 'BTreeMap', 'clear', 'self.root.take()', 1): mt('map_pairs(None, 0)', ['empty_map_words']),
    ('write', BM, 'BTreeMap', 'remove_at', 'self.len=Checked::new(sub(self.len(),1))', 1):
        mt('rem_root', ['rem_root_words'], note='the predecessor swap moves no count; shrink_root pinned',
           callers=[(BM, 'BTreeMap', 'shrink_root')]),
    ('write', BM, 'BTreeMap', 'shrink_root', 'self.root=Some(child)', 1): mt('m_shrink_root', ['shrink_root_words']),
    ('write', BM, 'BTreeMap', 'shrink_root', 'self.height=Checked::new(sub(self.height.get(),1))', 1):
        mt('m_shrink_root', ['shrink_root_words']),
    ('write', BM, 'BTreeMap', 'commit_fit', 'self.len=new_len', 1):
        mt('insert_root', ['insert_root_words'], note='the fit at a leaf: ins is Fit', callers=INSERT),
    ('write', BM, 'BTreeMap', 'plan_insert', 'plan.root=Some(node::allocate(plan.new_height.get(),&self.policy)?)', 1):
        mt('insert_root', ['insert_root_words', 'insert_height_below'],
           note='the new root of a root split; planned only below usize::BITS - 1 (the refusal in this pinned body)'),
    ('write', BM, 'BTreeMap', 'commit_insert', 'self.root=plan.root.take()', 1):
        mt('m_insert', ['first_pair_words'], note='the first pair of an empty map', callers=PLAN),
    ('method', BM, 'BTreeMap', 'commit_insert', 'plan.root.take()', 1):
        mt('m_insert', ['first_pair_words'], note='the first pair of an empty map', callers=PLAN),
    ('write', BM, 'BTreeMap', 'commit_insert', 'self.len=plan.new_len', 1):
        mt('m_insert', ['first_pair_words'], note='the first pair of an empty map', callers=PLAN),
    ('method', BM, 'BTreeMap', 'commit_insert', 'plan.root.take()', 2):
        mt('insert_root', ['insert_root_words', 'insert_height_below'], callers=PLAN),
    ('write', BM, 'BTreeMap', 'commit_insert', 'self.root=Some(root)', 1):
        mt('insert_root', ['insert_root_words', 'insert_height_below'], callers=PLAN),
    ('write', BM, 'BTreeMap', 'commit_insert', 'self.height=plan.new_height', 1):
        mt('insert_root', ['insert_root_words', 'insert_height_below'], callers=PLAN),
    ('write', BM, 'BTreeMap', 'commit_insert', 'self.len=plan.new_len', 2):
        mt('insert_root', ['insert_root_words'], callers=PLAN),
    ('method', BM, 'InsertPlan', 'drop', 'self.root.take()', 1): nw('self-field', 'InsertPlan.root'),
    ('write', BULK, 'BTreeMap', 'pillar_from_pool', 'map.root=Some(pool.take(0)?)', 1):
        mt('pillar', ['pillar_words'], note='len stays 0 from new_in'),
    ('write', BULK, 'BTreeMap', 'pillar_from_pool', 'map.root=Some(n)', 1):
        mt('pillar', ['pillar_words'], note='len stays 0 from new_in'),
    ('write', BULK, 'BTreeMap', 'pillar_from_pool', 'map.height=Checked::new(add(map.height.get(),1))', 1):
        mt('pillar', ['pillar_words'], note='the loop stops at the height argument'),
    ('write', BULK, 'BTreeMap', 'bulk_push', 'self.root=Some(n)', 1): mt('m_insert', ['first_pair_words']),
    ('write', BULK, 'BTreeMap', 'bulk_push', 'self.len=Checked::new(1)', 1): mt('m_insert', ['first_pair_words']),
    ('write', BULK, 'BTreeMap', 'bulk_push', 'self.root=Some(parent)', 1): mt('push_root', ['push_root_words']),
    ('write', BULK, 'BTreeMap', 'bulk_push', 'self.height=Checked::new(target_height)', 1):
        mt('push_root', ['push_root_height_below', 'push_root_keeps_packed', 'first_pair_is_packed'],
           note='the destination starts empty and only bulk_push writes it before fix_packed_border (pinned callers)',
           callers=[(BULK, 'BTreeMap', 'try_from_sorted_source'), (BULK, 'BTreeMap', 'try_append')]),
    ('method', BULK, 'BTreeMap', 'bulk_push', 'right.root.take()', 1):
        mt('pillar', ['pillar_words'], note='the pillar map is left without a root and no pair'),
    ('write', BULK, 'BTreeMap', 'bulk_push', 'self.len=Checked::new(add(self.len(),1))', 1):
        mt('push_root', ['push_root_words']),
    ('write', BULK, 'BTreeMap', 'try_append', 'self.root=other.root.take()', 1): mt('words_ok', ['move_words'], note=MOVE_LABEL),
    ('method', BULK, 'BTreeMap', 'try_append', 'other.root.take()', 1): mt('map_pairs(None, 0)', ['empty_map_words']),
    ('write', BULK, 'BTreeMap', 'try_append', 'self.height=other.height', 1): mt('words_ok', ['move_words'], note=MOVE_LABEL),
    ('write', BULK, 'BTreeMap', 'try_append', 'self.len=other.len', 1): mt('words_ok', ['move_words'], note=MOVE_LABEL),
    ('write', BULK, 'BTreeMap', 'try_append', 'other.height=Checked::new(0)', 1): mt('map_pairs(None, 0)', ['empty_map_words']),
    ('write', BULK, 'BTreeMap', 'try_append', 'other.len=Checked::new(0)', 1): mt('map_pairs(None, 0)', ['empty_map_words']),
    ('method', ITER, 'BTreeMap', 'into_iter', 'self.root.take()', 1): mt('map_pairs(None, 0)', ['empty_map_words']),
    ('write', ITER, 'BTreeMap', 'into_iter', 'self.len=Checked::new(0)', 1): mt('map_pairs(None, 0)', ['empty_map_words']),
    ('write', 'src/collections/btree_map/node.rs', '', 'set_len', '(*node.as_ptr()).len=Count(nasu16)', 1):
        nw('pinned-signature', 'Node.len through the pinned signature `node: Link<K, V>`'),
    ('write', 'src/collections/btree_map/view.rs', 'Lookup', 'provide',
     'self.height=Checked::new(super::sub(self.height.get(),1))', 1): nw('self-field', 'view::Lookup.height'),
    ('write', 'src/collections/btree_map/view/bplus.rs', 'Lookup', 'descend', 'self.height=height', 1):
        nw('self-field', 'bplus::Lookup.height'),
    ('write', 'src/collections/btree_map/view/bplus/partial.rs', 'PartialLookup', 'descend', 'self.height=height', 1):
        nw('self-field', 'partial::PartialLookup.height'),
}
SPLIT_CALLERS = [(OPS, 'BTreeMap', 'fix_border'), (OPS, 'BTreeMap', 'count_subtree'), (BM, 'BTreeMap', 'shrink_root')]
for _e in ('right.root=Some(node::allocate(0,&self.policy)?)', 'right.root=Some(parent)',
           'right.height=Checked::new(add(right.height.get(),1))'):
    BTREE_SITES[('write', OPS, 'BTreeMap', 'try_split_off', _e, 1)] = \
        mt('pillar', ['pillar_words'], note='the right pillar, built up to the height of self (len 0 from new_in)')
for _e in ('self.len=Checked::new(count)', 'right.len=Checked::new(sub(old,count))', 'right.len=Checked::new(count)',
           'self.len=Checked::new(sub(old,count))'):
    BTREE_SITES[('write', OPS, 'BTreeMap', 'try_split_off', _e, 1)] = \
        mt('msplit', ['split_off_words'], note='count_subtree read as pairs; the other side takes the rest',
           callers=SPLIT_CALLERS)
# The clone root stores are keyed by their first characters (the call is long).
BTREE_CLONE_ROOTS = {'try_clone': 'result.root=Some(unsafe{clone_node(root,self.height.get(),&r',
                     'try_clone_from': 'replacement.root=Some(unsafe{clone_node(root,source.height.g',
                     'try_clone_in': 'result.root=Some(unsafe{clone_node(root,self.height.get(),&b'}
for _f, _src in [('try_clone', 'self'), ('try_clone_from', 'source'), ('try_clone_in', 'self')]:
    _dst = 'replacement' if _f == 'try_clone_from' else 'result'
    for _w in ('height', 'len'):
        BTREE_SITES[('write', OPS, 'BTreeMap', _f, f'{_dst}.{_w}={_src}.{_w}', 1)] = \
            mt('m_clone', ['clone_words'], note=CLONE_LABEL, callers=[CLONE_NODE])
    BTREE_SITES[('write', OPS, 'BTreeMap', _f, BTREE_CLONE_ROOTS[_f], 1)] = \
        mt('m_clone', ['clone_words'], note=CLONE_LABEL, callers=[CLONE_NODE])
# sha256 of the compacted body of each pinned function, (file, context, function).
BTREE_BODIES = {
    ('src/collections/btree_map.rs', 'BTreeMap', 'clear'): 'dd658251c7abf94e30360e9f4e4b6d90bd7b88e0eacd580540fae3693e00cbd7',
    ('src/collections/btree_map.rs', 'BTreeMap', 'commit_fit'): 'f7842e8a73b247726281fd29c161b3675e51bb2fc6ffc323e694e5163c36dcb9',
    ('src/collections/btree_map.rs', 'BTreeMap', 'commit_insert'): 'c904552476928fc86f3079b7eaf74717a23295baa3536c1d097537cfc61fdda6',
    ('src/collections/btree_map.rs', 'BTreeMap', 'new_in'): 'd66ab9e351613a17606dbe9e9fb18c3ee7ee3953df1c5ff9a36f77140a6f8112',
    ('src/collections/btree_map.rs', 'BTreeMap', 'plan_insert'): '0c99d768fc652aca5de355b29e852fc05012a46c0936c73b607ae065bce9ec31',
    ('src/collections/btree_map.rs', 'BTreeMap', 'remove_at'): '2317edd740bc34e52a61f29624146ef8af97d0f44f13a8a767c9b7262d997da6',
    ('src/collections/btree_map.rs', 'BTreeMap', 'shrink_root'): '18f4eeab878c9d60047ffb45af7254a68d83a6cf82b51419db1724a78277b26c',
    ('src/collections/btree_map.rs', 'BTreeMap', 'try_insert_at'): '46f9305e22a6e880548c7eeed635af65386c109b13f8a38a3a22549ac1a962de',
    ('src/collections/btree_map/bulk.rs', 'BTreeMap', 'bulk_push'): '977e7fda5c844d5e6474245dedb0ca1aef4bb580a4385a2d820a977f66ed9368',
    ('src/collections/btree_map/bulk.rs', 'BTreeMap', 'pillar_from_pool'): 'af0d3541dbb2edf7f2b04f1aa292c7f2b451df18760c49fd10cf7c08d111d539',
    ('src/collections/btree_map/bulk.rs', 'BTreeMap', 'try_from_sorted_source'): 'cdbac3eedfc5579e42935122f2d5fc587fa82c82479980742dffc9b493012e5f',
    ('src/collections/btree_map/bulk.rs', 'BTreeMap', 'try_append'): 'c9f028cf6ec6a3693df5c99158bdf2d5a93bd8f6c448439dd549551208c54665',
    ('src/collections/btree_map/entry.rs', 'VacantEntry', 'try_insert_with'): '850b560b01796f735baf746405eb1401d086c3d941ee89468f3c67c297200c57',
    ('src/collections/btree_map/iter.rs', 'BTreeMap', 'into_iter'): '9216584c9b98f13ca8052c1050baecac15c01e407871ee629689b473aa0770b4',
    ('src/collections/btree_map/node.rs', '', 'set_len'): 'd0fc09b7eaeb015862c9dbeb5e48c650e6085bea0b604dab9b3dcedad90f5708',
    ('src/collections/btree_map/operations.rs', 'BTreeMap', 'try_split_off'): 'd73d7088a454b8989860c486f6e5b09629cda2b23d23ce7f6e6331baeced9734',
    ('src/collections/btree_map/operations.rs', 'BTreeMap', 'fix_border'): '6eb3fa637348e7ddf609097dcb2faa46de704c2a1a4765a9a6f47471f877e87c',
    ('src/collections/btree_map/operations.rs', 'BTreeMap', 'count_subtree'): '56340be8003bc7c1faf8be82111e8f87a6921a3842ef06110f892654efb13bd8',
    ('src/collections/btree_map/operations.rs', '', 'clone_node'): 'd3017d8f018e8b48e5c05cd68147d6a2fb12877b66eb99cdbfff62a2a08840f8',
    ('src/collections/btree_map/operations.rs', 'BTreeMap', 'try_clone'): 'a21410a385741b7de71227d28ff227030a968371c99d3733e946a512ff9e66c7',
    ('src/collections/btree_map/operations.rs', 'BTreeMap', 'try_clone_from'): '5e2a18d4e6b58beaa4870e45e55ac1bf359da5986d9887b274a212a2899d5500',
    ('src/collections/btree_map/operations.rs', 'BTreeMap', 'try_clone_in'): 'f89e00700cb5465037c1b7b27137274c6130db4ef2a08959006c3243c50ac3f3',
}
# sha256 of the compacted statement (signature, requires, ensures) of each theorem.
MAP_THEOREM_PINS = {
    'empty_map_words': '95e717d1a07538634dabaa9e71f208a35123f5dc99655ad541557132a480a6e6',
    'first_pair_words': 'dc256083efbf187e0ef9697f58b069c1748dfcf821cf4fbe0f2397b268c5b8fc',
    'insert_root_words': 'a7bfccabf9d7c1457076dc3617f84a435806e56c101cd354819f9b9794c5c036',
    'insert_height_below': '950bedbdb4ed4019eec4df801f1249e31af547e573077414b299cfd9bc4fd0db',
    'shrink_root_words': '7e82a2752e855ddf920ef0d0d882c5880231b3f3e17bbda45d1dba74dd823a48',
    'pillar_words': 'fc3de7aad6aafcf49bf963becd891fb2aaffa9abffff0e0183a8ebb2414f757b',
    'push_root_words': '4206e382c99297c1e39ab50cbef6f25c198fccb8742ff97fecf9ff061e2090db',
    'clone_words': '7bc8fdbefec2ad8925a5fe7b07727d8d36e1e306c7d9a3c45ecc296e794773b2',
    'move_words': '8930ef5619e5455ebf61c42e22c7fe81a3542ebba8eee4c1238580ed09b088e7',
    'push_root_height_below': '38621fb33e6c362af0e4917da91776c1da0582b4ceeb55b0592e40b9607db285',
    'push_root_keeps_packed': 'aa6526e123df193c7ec2a9dfcefa9f3fe9cf417a9492e0da083d962bde06a0f5',
    'first_pair_is_packed': '987e0b1babb67b8e71559725e009c02ba35f32dac47c82851b76a4c6085ca4a2',
    'rem_root_words': '7f6c92c76f118a0988716a65d11c81d5a1afeb44c700a0d64cf2c6785cfa2067',
    'split_off_words': '00c783b124e2225b875620546d6145e7c8930ba89460f30d69988f9a8ca89a24',
}
# Pinned signatures of `pinned-signature` sites.
BTREE_SIGNATURES = {('src/collections/btree_map/node.rs', 'set_len'): 'pub(super)unsafefnset_len<K,V>(node:Link<K,V>,n:usize)'}


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def btree_bodies(rows):
    """(file, context, function) -> compacted body, the outermost body row."""
    found = {}
    for r in rows:
        if r['kind'] == 'body' and btree_file(r['file']):
            key = (r['file'], compact(r['context']).split('<')[0], r['function'])
            span = (r['line'], r['end_line'])
            found.setdefault(key, []).append((span, compact(r['expression'])))
    out = {}
    for key, items in found.items():
        outer = [x for x in items if not any(o[0][0] <= x[0][0] and x[0][1] <= o[0][1] and o != x for o in items)]
        assert len(outer) == 1, ('two bodies under one key', key)
        out[key] = outer[0]
    return out


def btree_kani_regions(text):
    """Line ranges of `#[cfg(kani)]` / `#[cfg(test)]` modules (not in the inventory)."""
    regions = []
    for m in re.finditer(r'#\[cfg\((?:kani|test)\)\]\s*mod\s+\w+\s*\{', text):
        inner = block(text, m.end() - 1)
        start = text.count('\n', 0, m.start()) + 1
        regions.append((start, start + inner.count('\n') + 1))
    return regions


def btree_sites(root, out):
    from caller_bindings import inventory
    rows = inventory(root, out)
    bodies = btree_bodies(rows)
    found = []
    ctor = {}
    for r in rows:
        if r['kind'] == 'field' and btree_file(r['file']):
            context = compact(r['context']).split('<')[0]
            c = compact(r['detail']['constructor'])
            if c == 'BTreeMap' or (c == 'Self' and context == 'BTreeMap'):
                ctor.setdefault((r['file'], context, r['function'], c), []).append(r)
        if r['kind'] == 'field' and not btree_file(r['file']):
            assert compact(r['detail']['constructor']) != 'BTreeMap', ('BTreeMap built outside its module', r['file'])
    for (file, context, function, c), items in ctor.items():
        fields = ','.join(compact(x['detail']['field']) for x in items)
        found.append(dict(kind='constructor', file=file, context=context, function=function,
                          expression=c + '{' + fields + '}', line=items[0]['line']))
    for r in rows:
        if not btree_file(r['file']):
            continue
        if r['kind'] in ('write', 'compound_write'):
            target = compact(r['detail'].get('target', r['expression'].split('=')[0]))
            parts = target.lstrip('*').split('.')
            if parts[-1] in BTREE_WORDS and (len(parts) > 1 or target.startswith('*')):
                found.append(dict(kind='write', file=r['file'], context=compact(r['context']).split('<')[0],
                                  function=r['function'], expression=compact(r['expression']), line=r['line']))
        if r['kind'] in ('field_borrow', 'field_pattern'):
            members = r['detail'].get('members', [r['detail'].get('member')])
            assert not set(members) & set(BTREE_WORDS), ('borrow or pattern of a map word name', r['file'], r['line'])
    # Mutating method calls on a word: a text scan, placed in its function by the body rows.
    by_file = {}
    for (file, context, function), (span, _) in bodies.items():
        by_file.setdefault(file, []).append((span, context, function))
    files = sorted({r['file'] for r in rows if btree_file(r['file'])})
    for file in files:
        text = strip_comments((Path(root) / file).read_text())
        skip = btree_kani_regions(text)
        for m in re.finditer(r'([A-Za-z_][\w.]*)\.(root|height|len)\.(\w+)\s*\(', text):
            if m.group(3) in BTREE_READ_METHODS:
                continue
            line = text.count('\n', 0, m.start()) + 1
            if any(a <= line <= b for a, b in skip):
                continue
            inside = [x for x in by_file.get(file, []) if x[0][0] <= line <= x[0][1]]
            assert inside, ('method call on a word outside any scanned body', file, line)
            span, context, function = min(inside, key=lambda x: x[0][1] - x[0][0])
            found.append(dict(kind='method', file=file, context=context, function=function,
                              expression=compact(m.group(0)) + ')', line=line))
    count = {}
    for s in sorted(found, key=lambda s: (s['file'], s['line'])):
        if s['kind'] == 'write' and s['function'] in BTREE_CLONE_ROOTS and s['expression'].startswith(BTREE_CLONE_ROOTS[s['function']]):
            s['expression'] = BTREE_CLONE_ROOTS[s['function']]
        base = (s['kind'], s['file'], s['context'], s['function'], s['expression'])
        count[base] = count.get(base, 0) + 1
        s['occurrence'] = count[base]
        s['key'] = base + (count[base],)
    return found, bodies


def btree_struct_fields(root, file, name):
    """The field names of each struct `name` defined in `file` (the impl's file)."""
    text = strip_comments((Path(root) / file).read_text())
    names = []
    for m in re.finditer(r'\bstruct\s+' + name + r'\b[^{;(]*\{', text):
        fields = [f.strip() for f in block(text, m.end() - 1).split(',') if f.strip()]
        names.append({re.sub(r'^pub(\([^)]*\))?\s*', '', f).split(':')[0].strip() for f in fields})
    return names


def theorem_statements(root):
    text = strip_comments((Path(root) / BTREE_MODEL).read_text())
    out = {}
    for m in re.finditer(r'\bpub\s+proof\s+fn\s+(\w+)\s*\(', text):
        out[m.group(1)] = compact(text[m.start():text.index('{', m.end())])
    return out, text


def check_model(root, verus=False):
    statements, text = theorem_statements(root)
    for word in ('assume(', 'admit(', 'external_body', 'assume_specification'):
        assert word not in text, ('the model uses ' + word,)
    from btree_local import MAP_WORD_THEOREMS
    for name in MAP_WORD_THEOREMS:
        assert name in statements, ('map-word theorem missing', name)
        assert sha(statements[name]) == MAP_THEOREM_PINS[name], ('map-word theorem statement changed', name)
    assert set(MAP_THEOREM_PINS) == set(MAP_WORD_THEOREMS), 'map-word theorem pin table changed'
    run = None
    if verus:
        from btree_local import run_verus
        run = run_verus(Path(root) / 'target/verification/map-words', Path(root) / BTREE_MODEL, 'map-words')
        assert run['success'], ('Verus did not verify the model', run)
    return statements, run


def map_word_report(root=ROOT, out=None, table=None, verus=False):
    root = Path(root)
    out = Path(out or ROOT / 'target/verification/map-words')
    out.mkdir(parents=True, exist_ok=True)
    table = BTREE_SITES if table is None else table
    # The words are private fields of BTreeMap.
    text = strip_comments((root / BM).read_text())
    m = re.search(r'\bstruct\s+BTreeMap\s*<', text)
    assert m, 'BTreeMap struct missing'
    fields = [f.strip() for f in block(text, m.end()).split(',') if f.strip()]
    assert not [f for f in fields if f.startswith('pub')], ('BTreeMap field not private', fields)
    assert {f.split(':')[0].strip() for f in fields} >= set(BTREE_WORDS), ('BTreeMap words changed', fields)
    statements, run = check_model(root, verus=verus)
    model_text = strip_comments((root / BTREE_MODEL).read_text())
    found, bodies = btree_sites(root, out)
    keys = [s['key'] for s in found]
    assert len(keys) == len(set(keys)), 'duplicate site key'
    missing = [s['key'] + (s['line'],) for s in found if s['key'] not in table]
    assert not missing, ('site without an entry', missing)
    stale = sorted(set(table) - set(keys))
    assert not stale, ('entry without a site', stale)
    pinned = {}
    rows = []
    for s in found:
        entry = table[s['key']]
        row = dict(kind=s['kind'], file=s['file'], line=s['line'], context=s['context'], function=s['function'],
                   expression=s['expression'], occurrence=s['occurrence'], disposition=entry['disposition'])
        if entry['disposition'] == 'model-theorem':
            for key in [(s['file'], s['context'], s['function'])] + [tuple(c) for c in entry['callers']]:
                assert key in bodies, ('pinned body missing', key)
                assert sha(bodies[key][1]) == BTREE_BODIES.get(key), ('pinned body changed', key)
                pinned[key] = BTREE_BODIES[key]
            name = entry['model'].split('(')[0]
            assert re.search(r'\bspec\s+fn\s+' + name + r'\s*\(', model_text), ('model function missing', entry['model'])
            from btree_local import MAP_WORD_THEOREMS
            for t in entry['theorems']:
                assert t in MAP_WORD_THEOREMS and t in statements, ('not a map-word theorem', t)
            row.update(model=entry['model'], theorems=entry['theorems'], note=entry.get('note'),
                       callers=entry['callers'], basis_note=MAP_WORDS_NOTE)
            if entry.get('note') in (CLONE_LABEL, MOVE_LABEL):
                row['label'] = entry['note']
        elif entry['disposition'] == 'not-owner-word':
            if entry['how'] == 'self-field':
                word = s['expression'].split('.')[1].split('=')[0]
                assert s['expression'].startswith('self.' + word), ('not a store through self', s['key'])
                assert s['context'] and s['context'] != 'BTreeMap', ('the self type is BTreeMap', s['key'])
                # The self type is defined in the file of its impl, once.
                defs = btree_struct_fields(root, s['file'], s['context'])
                assert len(defs) == 1, ('struct definition of the self type not in the impl file once', s['context'], len(defs))
                assert word in defs[0], ('the self type has no such field', s['context'], word)
            else:
                assert entry['how'] == 'pinned-signature', entry
                key = (s['file'], s['context'], s['function'])
                assert sha(bodies[key][1]) == BTREE_BODIES.get(key), ('pinned body changed', key)
                source = compact(strip_comments((root / s['file']).read_text()))
                assert source.count(BTREE_SIGNATURES[(s['file'], s['function'])]) == 1, ('pinned signature changed', key)
                pinned[key] = BTREE_BODIES[key]
            row.update(reason=entry['reason'], grants='nothing')
        else:
            assert entry['disposition'] == 'uncovered', ('unknown map-word disposition', s['key'], entry['disposition'])
            row.update(reason=entry['reason'])
        rows.append(row)
    stale_bodies = sorted(set(BTREE_BODIES) - set(pinned))
    assert not stale_bodies, ('pinned body without a site', stale_bodies)
    blocking = [r for r in rows if r['disposition'] == 'uncovered']
    result = dict(owner='BTreeMap', words=list(BTREE_WORDS), closed=not blocking, sites=rows,
                  counts={k: sum(r['disposition'] == k for r in rows) for k in sorted({r['disposition'] for r in rows})},
                  blocking=[dict(file=r['file'], line=r['line'], function=r['function'], expression=r['expression'],
                                 reason=r['reason']) for r in blocking],
                  verus=run, trust='reviewed projection of the two B-tree bases, extended to the map words; '
                  'not a solver proof of the product', basis_note=MAP_WORDS_NOTE, grants='nothing by itself')
    (out / 'map-words.json').write_text(json.dumps(result, indent=2) + '\n')
    return result



# Defects of the map-word closure; each must be refused with the named reason.
# The copies need not compile: the closure reads text and the scanner inventory.
MAP_WORD_CONTROLS = [
    ('changed-store-expression', 'src/collections/btree_map.rs', '        self.len = new_len;\n        at\n',
     '        self.len = new_len.min(new_len);\n        at\n', 'site without an entry'),
    ('changed-pinned-body', 'src/collections/btree_map.rs', '        let mut right_child = None;\n',
     '        let mut right_child: Option<_> = None;\n', 'pinned body changed'),
    ('unmapped-writer', 'src/collections/btree_map.rs', '        self.height = Checked::new(0);\n        if let Some(root) = root {',
     '        self.height = Checked::new(0);\n        self.len = Checked::new(0);\n        if let Some(root) = root {',
     'site without an entry'),
    ('unmapped-method-store', 'src/collections/btree_map/bulk.rs', '            other.len = Checked::new(0);\n',
     '            other.len = Checked::new(0);\n            let _ = other.root.replace(None);\n', 'site without an entry'),
    ('weakened-theorem', 'tools/direct-verus/btree-tree-model.rs',
     '        insert_root(t, h, path).1 == if ins(t, h, path) is Split { h + 1 } else { h },\n', '',
     'map-word theorem statement changed'),
    ('model-drops-the-height-refusal', 'tools/direct-verus/btree-tree-model.rs',
     '        ins(t, h, path) is Split ==> h < bits - 1,\n', '', 'map-word theorem statement changed'),
    ('word-store-in-a-not-owner-impl', 'src/collections/btree_map/view/bplus.rs', '        self.height = height;\n',
     '        self.height = height;\n        self.height = height;\n', 'site without an entry'),
    ('changed-pinned-signature', 'src/collections/btree_map/node.rs',
     'pub(super) unsafe fn set_len<K, V>(node: Link<K, V>, n: usize) {', 'pub(super) unsafe fn set_len<K, V>(node: *mut Node<K, V>, n: usize) {',
     'pinned signature changed'),
    ('struct-loses-the-field', 'src/collections/btree_map/view/bplus.rs', '    height: usize,\n', '    levels: usize,\n',
     'the self type has no such field'),
    # The clone theorem is the identity: only the pinned bodies see a defective copy.
    ('clone-drops-a-subtree', 'src/collections/btree_map/operations.rs', '            while guard.children <= n {',
     '            while guard.children < n {', 'pinned body changed'),
    ('clone-changes-len', 'src/collections/btree_map/operations.rs',
     '        result.height = self.height;\n        result.len = self.len;\n        Ok(result)\n    }\n    fn try_clone_from',
     '        result.height = self.height;\n        result.len = Checked::new(0);\n        Ok(result)\n    }\n    fn try_clone_from',
     'site without an entry'),
    ('count-subtree-skips-the-pairs', 'src/collections/btree_map/operations.rs',
     '            let mut total = count;\n', '            let mut total = 0;\n', 'pinned body changed'),
    ('append-move-changed', 'src/collections/btree_map/bulk.rs', '            self.height = other.height;\n',
     '            self.height = other.height;\n            other.root = None;\n', 'site without an entry'),
]


def map_word_controls(root=ROOT, out=None):
    import shutil
    import tempfile
    out = Path(out or ROOT / 'target/verification/map-words') / 'controls'
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for name, file, old, new, expected in MAP_WORD_CONTROLS:
        work = Path(tempfile.mkdtemp(prefix='map-words-', dir=out))
        shutil.copytree(Path(root) / 'src', work / 'src')
        shutil.copytree(Path(root) / 'tools/direct-verus', work / 'tools/direct-verus')
        path = work / file
        text = path.read_text()
        assert text.count(old) == 1, ('control anchor', name, file)
        path.write_text(text.replace(old, new))
        try:
            map_word_report(work, out / name)
            results.append(dict(name=name, detected=False))
        except AssertionError as error:
            results.append(dict(name=name, detected=expected in str(error), error=str(error)[:300]))
        shutil.rmtree(work)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'target/verification/owner-closure')
    parser.add_argument('--controls', action='store_true', help="Also run the defect controls")
    parser.add_argument('--map-words', action='store_true',
                        help='Only the BTreeMap map-word closure (model-theorem), with Verus; with --controls, its controls')
    args = parser.parse_args()
    if args.map_words:
        result = map_word_report(ROOT, args.output / 'map-words', verus=True)
        print(f"BTreeMap map words: closed={str(result['closed']).lower()}; sites by disposition {result['counts']}; "
              f"Verus verified {result['verus']['verified']}, errors {result['verus']['errors']}")
        for site in result['sites']:
            evidence = ', '.join(site.get('theorems', [])) or site.get('reason', '')
            print(f"  {site['disposition']:<15} {site['kind']:<11} {site['file']}:{site['line']} {site['function']} "
                  f"`{site['expression']}`#{site['occurrence']}: {evidence}")
        if args.controls:
            results = map_word_controls(ROOT, args.output / 'map-words')
            for row in results:
                print(f"control {row['name']}: {'detected' if row['detected'] else 'NOT DETECTED'}")
            assert all(row['detected'] for row in results), 'a map-word control was not detected'
        print(args.output / 'map-words' / 'map-words.json')
        return
    result = report(ROOT, args.output)
    for owner, row in result.items():
        print(f"{owner}: closed={str(row['closed']).lower()} at the {row['instantiation']}; sites by disposition {row['counts']}"
              + (f"; harnesses assume the invariant of {', '.join(row['depends_on'])}" if row['depends_on'] else ''))
        for site in row['sites']:
            evidence = ', '.join(x['harness'].rsplit('::', 1)[1] for x in site.get('harnesses', [])) or site.get('reason', '')
            marks = ' [not executed at T = ()]' if site.get('dead') else ''
            print(f"  {site['disposition']:<16} {site['kind']:<11} {site['file']}:{site['line']} {site['function']} "
                  f"`{site['expression']}`#{site['occurrence']}: {evidence}{marks}")
        if row['sized_capacity_harnesses']:
            print(f"  sized capacity paths ({', '.join(row['sized_types'])}): "
                  + ', '.join(x.rsplit('::', 1)[1] for x in row['sized_capacity_harnesses']))
        for site in row['blocking']:
            print(f"  BLOCKING {site['file']}:{site['line']} {site['function']}: {site['disposition']} ({site['reason']})")
    if args.controls:
        results = controls(ROOT, args.output)
        for row in results:
            print(f"control {row['name']}: {'detected' if row['detected'] else 'NOT DETECTED'}")
        assert all(row['detected'] for row in results), 'a defect control was not detected'
    print(args.output / 'summary.json')


if __name__ == '__main__':
    main()


# ---------------------------------------------------------------------------
# NodeView builders (coordinator decision of 2026-12-18): the view rows read
# `view_at` of the tree model for every NodeView, which holds only if the
# views are built by `root_view` and `NodeView::child` alone and no field of a
# view is written. This closure reads the same scanner inventory as the map
# words (struct literals, field writes, field borrows and patterns) plus the
# same text scan for mutating method calls on a field, in the files that can
# reach the `pub(super)` fields (`btree_map.rs`, `btree_map/**`); a literal of
# NodeView anywhere else is refused too. A write to a field named like a view
# field is allowed only as a store to a map word already disposed of by the
# map-word closure (`model-theorem`), or as `self.f` in an impl whose own
# struct, defined once in the impl's file, has the field `f` and is not
# NodeView. The two builder bodies are pinned projected bodies
# (btree_local.PROJECTED, btree_callers.BODIES). Grants nothing by itself.
# ---------------------------------------------------------------------------
VIEW_STRUCT = ('src/collections/btree_map/view.rs', 'NodeView')
VIEW_FIELDS = ('node', 'height', 'marker')
VIEW_BUILDERS = {('src/collections/btree_map.rs', 'BTreeMap', 'root_view'),
                 ('src/collections/btree_map/view.rs', 'NodeView', 'child')}
VIEW_READ_METHODS = BTREE_READ_METHODS | {'as_ptr', 'cast'}


def view_builder_report(root=ROOT, out=None, map_words=None):
    """Reasons the NodeView builder closure does not hold (closed when there are none)."""
    from caller_bindings import inventory
    root = Path(root)
    out = Path(out or ROOT / 'target/verification/view-builders')
    out.mkdir(parents=True, exist_ok=True)
    reasons = []
    text = strip_comments((root / VIEW_STRUCT[0]).read_text())
    found = list(re.finditer(r'\bstruct\s+NodeView\b[^{;(]*\{', text))
    defs = [re.findall(r'(\w+)\s*:(?!:)', block(text, m.end() - 1)) for m in found]
    if len(defs) != 1 or sorted(defs[0]) != sorted(VIEW_FIELDS):
        reasons.append(f'NodeView fields changed: {defs}')
    rows = inventory(root, out / 'inventory')
    bodies = btree_bodies(rows)
    word_sites = {(s['file'], s['line']) for s in (map_words or {}).get('sites', [])
                  if s.get('disposition') == 'model-theorem'}
    if map_words is None or not map_words.get('closed'):
        reasons.append('the map-word closure is not available or not closed')
    builders, writes = set(), []
    for r in rows:
        context = compact(r['context']).split('<')[0]
        if r['kind'] == 'field':
            c = compact(r['detail']['constructor'])
            if c.split('::')[-1] == 'NodeView' or (c == 'Self' and context == 'NodeView'):
                if not btree_file(r['file']):
                    reasons.append(f"NodeView built outside its module: {r['file']}:{r['line']}")
                builders.add((r['file'], context, r['function']))
            continue
        if not btree_file(r['file']):
            continue
        if r['kind'] in ('write', 'compound_write'):
            target = compact(r['detail'].get('target', r['expression'].split('=')[0]))
            parts = target.lstrip('*').split('.')
            if parts[-1] not in VIEW_FIELDS or not (len(parts) > 1 or target.startswith('*')):
                continue
            site = dict(file=r['file'], line=r['line'], context=context, function=r['function'], target=target)
            if (r['file'], r['line']) in word_sites:
                site['allowed'] = 'map-word store (model-theorem)'
            elif target == 'self.' + parts[-1] and context != 'NodeView':
                own = btree_struct_fields(root, r['file'], context)
                if len(own) == 1 and parts[-1] in own[0]:
                    site['allowed'] = f'field of {context}, defined in {r["file"]}'
            if 'allowed' not in site:
                reasons.append(f"write to a view field name outside the allowed stores: {r['file']}:{r['line']} {target}")
            writes.append(site)
        if r['kind'] in ('field_borrow', 'field_pattern'):
            members = r['detail'].get('members', [r['detail'].get('member')])
            if set(members) & set(VIEW_FIELDS):
                reasons.append(f"borrow or pattern of a view field name: {r['file']}:{r['line']}")
    for key in sorted(builders - VIEW_BUILDERS):
        reasons.append(f'NodeView builder outside the pinned builders: {key}')
    for key in sorted(VIEW_BUILDERS - builders):
        reasons.append(f'pinned NodeView builder not found: {key}')
    # Mutating method calls on a field: the text scan of the map words, placed by the body rows.
    by_file = {}
    for (file, context, function), (span, _) in bodies.items():
        by_file.setdefault(file, []).append((span, context, function))
    for file in sorted({r['file'] for r in rows if btree_file(r['file'])}):
        text = strip_comments((root / file).read_text())
        skip = btree_kani_regions(text)
        for m in re.finditer(r'([A-Za-z_][\w.]*)\.(node|height|marker)\.(\w+)\s*\(', text):
            if m.group(3) in VIEW_READ_METHODS:
                continue
            line = text.count('\n', 0, m.start()) + 1
            if any(a <= line <= b for a, b in skip):
                continue
            reasons.append(f'mutating method call on a view field name: {file}:{line} {compact(m.group(0))})')
    result = dict(owner='NodeView', fields=list(VIEW_FIELDS), closed=not reasons, reasons=reasons,
                  builders=sorted(builders), writes=writes, grants='nothing by itself')
    (out / 'view-builders.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


# ---------------------------------------------------------------------------
# Iterator-state builder closure (coordinator decision of 2026-12-19, A-iterator (a)).
# The iterator rows read cursors out of State, BorrowState, Iter, IterMut, IntoIter,
# PlanningStream, ExtractIf and OccupiedEntry values and rely on each value satisfying the
# model invariant of its builder (own_inv, bor_inv, state_ok, a found or inserted cursor). This
# closure, from the same scanner inventory as the map-word and NodeView closures, requires:
# - each struct is defined once in its file with exactly the listed fields;
# - every literal of one of them in the B-tree module (including `Self { .. }` in its own impl)
#   lies inside a pinned projected body; a struct of the same name defined in another file is a
#   different type and is left out (FixedTree's own `Range` and `State`-like helpers);
# - every write to, borrow of or pattern on a field named `state`, `front`, `back`, `remaining`,
#   `at` or `map`, and every mutating method call on such a field, lies inside a pinned projected body,
#   or is `self.f` in an impl whose own struct (defined once in the impl's file, not one of the
#   listed structs) has the field `f`.
# Not tracked: the tuple wrappers `Range(Iter)` / `RangeMut(IterMut)` and the key/value
# adapters, whose only field is an `Iter`/`IterMut` value built under this closure. Grants
# nothing by itself.
# ---------------------------------------------------------------------------
ITER_STATE_STRUCTS = {
    'State': ('src/collections/btree_map/iter.rs', ('front', 'back', 'remaining')),
    'BorrowState': ('src/collections/btree_map/iter.rs', ('front', 'back', 'remaining')),
    'Iter': ('src/collections/btree_map/iter.rs', ('state', 'marker')),
    'IterMut': ('src/collections/btree_map/iter.rs', ('state', 'marker')),
    'IntoIter': ('src/collections/btree_map/iter.rs', ('state', 'policy')),
    'PlanningStream': ('src/collections/btree_map/bulk.rs', ('state', 'marker')),
    'ExtractIf': ('src/collections/btree_map/operations.rs', ('map', 'state', 'predicate', 'marker')),
    'OccupiedEntry': ('src/collections/btree_map/entry.rs', ('map', 'at')),
}
# `map`: the exclusive map borrow of ExtractIf and OccupiedEntry; a change of the tree through it outside a
# pinned body would leave the held cursors stale.
ITER_STATE_FIELDS = ('state', 'front', 'back', 'remaining', 'at', 'map')
ITER_STATE_READ_METHODS = BTREE_READ_METHODS | {'height', 'index', 'clone'}


def struct_field_names(root, file, name):
    """Field names of each named-field struct `name` defined in `file`."""
    text = strip_comments((Path(root) / file).read_text())
    return [re.findall(r'(\w+)\s*:(?!:)', re.sub(r'<[^{}]*?>', '', block(text, m.end() - 1)))
            for m in re.finditer(r'\bstruct\s+' + name + r'\b[^{;(]*\{', text)]


# The tuple wrappers of an interval state (coordinator decision of 2026-12-20, option (ii)): the
# `Range`/`RangeMut` field `0` is `pub(super)` in `iter.rs`, so only the B-tree module can name it.
# Their pinned take steps run the range take; the exact take of `Iter`/`IterMut` must never run on
# the interval state they hold. The scanner requires that the inner value leaves a wrapper only
# inside a pinned body: every `.0` outside the pinned bodies resolves to a tuple struct other than
# the wrappers, and every wrapper literal or pattern (and `Self(..)`/`Self {..}` in their impls)
# lies inside a pinned body.
RANGE_WRAPPERS = {
    'Range': "pub struct Range<'a, K, V>(pub(super) Iter<'a, K, V>);",
    'RangeMut': "pub struct RangeMut<'a, K, V>(pub(super) IterMut<'a, K, V>);",
}
RANGE_WRAPPER_FILE = 'src/collections/btree_map/iter.rs'


def blank_literals(text):
    """`text` with string and char literal contents blanked (same length and newlines)."""
    def keep(m):
        return re.sub(r'[^\n]', ' ', m.group(0))
    text = re.sub(r'r(#*)"(?:.|\n)*?"\1', keep, text)
    text = re.sub(r'"(?:\\.|[^"\\])*"', keep, text)
    return re.sub(r"'(?:\\.|[^'\\\n])'", keep, text)


def brace_end(text, opening):
    depth = 0
    for at in range(opening, len(text)):
        depth += (text[at] == '{') - (text[at] == '}')
        if depth == 0:
            return at
    return len(text) - 1


def ghost_spans(text):
    """Character spans of `#[cfg_attr(verus_keep_ghost, ..)]` attributes (not in the product build)."""
    spans = []
    for m in re.finditer(r'#\[\s*cfg_attr\s*\(\s*verus_keep_ghost\b', text):
        depth = 0
        for at in range(m.start() + 1, len(text)):
            depth += (text[at] in '([{') - (text[at] in ')]}')
            if depth == 0:
                break
        spans.append((m.start(), at))
    return spans


def impl_self(header):
    """The self type name of an `impl` header (`$name` for a macro parameter)."""
    rest = re.sub(r'^\s*(?:unsafe\s+)?impl\s*', '', header)
    if rest.startswith('<'):
        depth = 0
        for at, c in enumerate(rest):
            depth += (c == '<') - (c == '>')
            if depth == 0:
                rest = rest[at + 1:]
                break
    rest = re.split(r'\bwhere\b', rest)[0]
    depth, parts, cur = 0, [], ''
    for c in rest:
        depth += (c == '<') - (c == '>')
        cur += c
        if depth == 0 and cur.endswith(' for ') or (depth == 0 and re.search(r'\sfor\s$', cur)):
            parts.append(cur)
            cur = ''
    m = re.match(r'\s*(?:[\w:]+::)?(\$?\w+)', cur)
    return m.group(1) if m else None


def kani_only_files(root):
    """B-tree files compiled only under `cfg(kani)`: `#[cfg(kani)] mod x;` and the `#[path]` modules in them."""
    base = Path(root) / 'src/collections'
    out = set()
    text = (base / 'btree_map.rs').read_text()
    for m in re.finditer(r'#\[cfg\(kani\)\]\s*mod\s+(\w+)\s*;', text):
        rel = 'src/collections/btree_map/' + m.group(1) + '.rs'
        out.add(rel)
        inner = (Path(root) / rel).read_text()
        for p in re.findall(r'#\[path\s*=\s*"([^"]+)"\]', inner):
            out.add('src/collections/btree_map/' + p)
    return out


_TUPLE_RETURNS = {}


def tuple_returns(root, name, module=None):
    """For every `fn name` in `src/` (in every file of module `module` when the call names one): does
    its declared return type start with `(` (a tuple)?"""
    key = (str(root), name, module)
    if key not in _TUPLE_RETURNS:
        found = []
        for path in sorted((Path(root) / 'src').rglob('*.rs')):
            if module and not (path.stem == module or (path.stem == 'mod' and path.parent.name == module)):
                continue
            text = blank_literals(strip_comments(path.read_text()))
            for m in re.finditer(r'\bfn\s+' + re.escape(name) + r'\b', text):
                end = min([x for x in (text.find('{', m.end()), text.find(';', m.end())) if x >= 0] or [len(text)])
                sig = text[m.end():end]
                found.append(bool(re.search(r'->\s*\(', sig)))
        _TUPLE_RETURNS[key] = found
    return _TUPLE_RETURNS[key]


def range_wrapper_report(root, pinned):
    """Reasons the `Range`/`RangeMut` field-`0` closure does not hold, and the `.0` sites it resolved."""
    root = Path(root)
    reasons, resolved = [], []
    home = strip_comments((root / RANGE_WRAPPER_FILE).read_text())
    for name, definition in RANGE_WRAPPERS.items():
        if home.count(definition) != 1 or len(re.findall(r'\bstruct\s+' + name + r'\b', home)) != 1:
            reasons.append(f'{name} definition changed in {RANGE_WRAPPER_FILE}')
    skip_files = kani_only_files(root)
    files = ['src/collections/btree_map.rs'] + sorted(
        str(p.relative_to(root)) for p in (root / 'src/collections/btree_map').rglob('*.rs'))
    for file in files:
        if file in skip_files:
            continue
        raw = strip_comments((root / file).read_text())
        text = blank_literals(raw)
        kani = btree_kani_regions(text)
        ghosts = ghost_spans(text)

        def line_of(at):
            return text.count('\n', 0, at) + 1

        def skipped(at):
            line = line_of(at)
            return (any(a <= line <= b for a, b in kani) or any(a <= at <= b for a, b in ghosts)
                    or pinned(file, line))

        impls = []
        for m in re.finditer(r'(?m)^[ \t]*(?:unsafe\s+)?impl\b', text):
            opening = text.find('{', m.end())
            if opening < 0:
                continue
            impls.append((opening, brace_end(text, opening), impl_self(text[m.start():opening])))
        fns = []
        for m in re.finditer(r'\bfn\s+\w+', text):
            semi, opening = text.find(';', m.end()), text.find('{', m.end())
            if opening < 0 or (0 <= semi < opening):
                continue
            fns.append((opening, brace_end(text, opening)))
        macros = []
        for m in re.finditer(r'\bmacro_rules!\s*(\w+)\s*\{', text):
            macros.append((m.end() - 1, brace_end(text, m.end() - 1), m.group(1)))

        def innermost(spans, at):
            inside = [s for s in spans if s[0] <= at <= s[1]]
            return min(inside, key=lambda s: s[1] - s[0]) if inside else None

        def tuple_struct(name):
            if re.search(r'\bstruct\s+' + re.escape(name) + r'\b\s*(?:<[^;{(]*>)?\s*\(', text):
                return True
            # A tuple struct that a macro of this file defines from its first parameter.
            for opening, close, macro in macros:
                d = re.search(r'\bstruct\s+\$(\w+)\b\s*(?:<[^;{(]*>)?\s*\(', text[opening:close])
                first = re.search(r'\(\s*\$(\w+)\s*:\s*ident', text[opening:close])
                if d and first and d.group(1) == first.group(1) and re.search(
                        r'\b' + macro + r'!\s*\(\s*' + re.escape(name) + r'\b', text):
                    return True
            return False

        def plain_tuple(name, at):
            """`name` is a tuple struct of this file other than the wrappers (a macro parameter is
            resolved through every invocation of its macro in this file)."""
            if name is None:
                return False
            if not name.startswith('$'):
                return name not in RANGE_WRAPPERS and tuple_struct(name)
            macro = innermost(macros, at)
            if macro is None:
                return False
            calls = re.findall(r'\b' + macro[2] + r'!\s*\(\s*(\w+)', text)
            return bool(calls) and all(c not in RANGE_WRAPPERS and (tuple_struct(c) or re.search(
                r'\bstruct\s+\$' + name[1:] + r'\b', text[macro[0]:macro[1]])) for c in calls)

        def tuple_call(before):
            """The free function whose call ends `before`, when every function of that name in `src/`
            returns a tuple type (a tuple's field 0 is never a wrapper's)."""
            depth, at = 0, len(before) - 1
            while at >= 0:
                depth += (before[at] == ')') - (before[at] == '(')
                if depth == 0:
                    break
                at -= 1
            m = re.search(r'((?:\w+::)*)(\w+)\s*$', before[:at])
            if not m or before[:m.start()].rstrip().endswith('.'):
                return None
            module = m.group(1).rstrip(':').split('::')[-1] if m.group(1) else None
            defs = tuple_returns(root, m.group(2), module if module not in (None, 'self', 'super', 'crate') else None)
            return m.group(2) if defs and all(defs) else None

        for m in re.finditer(r'\.0\b', text):
            at = m.start()
            if at == 0 or skipped(at):
                continue
            before = text[:at]
            if re.search(r'(?<![\w.])\d+$', before) or before.endswith('.'):
                continue  # a float literal or a range `..0`
            chain = re.search(r'[\w.]*$', before).group(0)
            prev = before[len(before) - len(chain) - 1] if len(before) > len(chain) else ''
            site = f'{file}:{line_of(at)} {(chain or before[-12:].strip()) + ".0"}'
            if not chain and before.endswith(')'):
                callee = tuple_call(before)
                if callee:
                    resolved.append((site, f'call of {callee}, every definition returns a tuple'))
                    continue
            if chain and '.' not in chain and prev not in '.)]' and not re.match(r'\d', chain):
                if chain == 'self':
                    imp = innermost(impls, at)
                    if imp and plain_tuple(imp[2], at):
                        resolved.append((site, f'self of {imp[2]}'))
                        continue
                else:
                    body = innermost(fns, at)
                    if body:
                        btext = text[body[0]:body[1]]
                        uses = list(re.finditer(r'\b' + re.escape(chain) + r'\b', btext))
                        lets = re.findall(r'\blet\s+(?:mut\s+)?' + re.escape(chain) + r'\s*=\s*(\w+)\s*\(', btext)
                        others = [u for u in uses if not btext[u.end():u.end() + 1] == '.'
                                  and not re.search(r'\blet\s+(?:mut\s+)?$', btext[:u.start()])]
                        if len(lets) == 1 and len(re.findall(r'\blet\s+(?:mut\s+)?' + re.escape(chain) + r'\b', btext)) == 1 \
                                and not others and plain_tuple(lets[0], at):
                            resolved.append((site, f'local bound to {lets[0]}'))
                            continue
            reasons.append(f'tuple field 0 outside the pinned bodies, not resolved to a tuple struct other '
                           f'than the range wrappers: {site}')
        own = {n for n in RANGE_WRAPPERS if file != RANGE_WRAPPER_FILE and re.search(r'\bstruct\s+' + n + r'\b', text)}
        for m in re.finditer(r'(::\s*)?\b(Range|RangeMut)\s*[({]', text):
            if skipped(m.start()):
                continue
            if m.group(2) in own and not m.group(1):
                continue  # this file's own struct of that name
            reasons.append(f'{m.group(2)} literal or pattern outside the pinned bodies: {file}:{line_of(m.start())}')
        for m in re.finditer(r'\bSelf\s*[({]', text):
            if re.search(r'->\s*$', text[:m.start()]):
                continue  # a return type
            imp = innermost(impls, m.start())
            if imp and imp[2] in RANGE_WRAPPERS and file == RANGE_WRAPPER_FILE and not skipped(m.start()):
                reasons.append(f'{imp[2]} built or destructured through Self outside the pinned bodies: '
                               f'{file}:{line_of(m.start())}')
    return reasons, resolved


def iter_state_report(root=ROOT, out=None, map_words=None):
    """Reasons the iterator-state builder closure does not hold (closed when there are none)."""
    import btree_rowcheck
    from caller_bindings import inventory
    root = Path(root)
    out = Path(out or ROOT / 'target/verification/iter-states')
    out.mkdir(parents=True, exist_ok=True)
    reasons = []
    for name, (file, fields) in sorted(ITER_STATE_STRUCTS.items()):
        defs = struct_field_names(root, file, name)
        if len(defs) != 1 or sorted(defs[0]) != sorted(fields):
            reasons.append(f'{name} fields changed: {defs}')
    spans = btree_rowcheck.projected_spans(root)
    rows = inventory(root, out / 'inventory')
    own_cache = {}

    def own_struct(file, name):
        if (file, name) not in own_cache:
            own_cache[(file, name)] = struct_field_names(root, file, name)
        return own_cache[(file, name)]

    def pinned(file, line):
        return btree_rowcheck.inside_projected(spans, file, line)

    builders, writes, separated = set(), [], []
    for r in rows:
        if not btree_file(r['file']):
            continue
        context = compact(r['context']).split('<')[0]
        if r['kind'] == 'field':
            full = compact(r['detail']['constructor'])
            c = full.split('::')[-1]
            name = context if c == 'Self' else c
            if name not in ITER_STATE_STRUCTS:
                continue
            home = ITER_STATE_STRUCTS[name][0]
            # A bare name (or Self) in a file that defines its own struct of that name is that
            # file's type; a path-qualified literal is never separated.
            if r['file'] != home and '::' not in full and own_struct(r['file'], name):
                separated.append((r['file'], r['line'], name))
                continue
            if not pinned(r['file'], r['line']):
                reasons.append(f"{name} built outside the pinned bodies: {r['file']}:{r['line']} ({r['function']})")
            builders.add((r['file'], context, r['function'], name))
            continue
        if r['kind'] in ('write', 'compound_write'):
            target = compact(r['detail'].get('target', r['expression'].split('=')[0]))
            parts = target.lstrip('*').split('.')
            if parts[-1] not in ITER_STATE_FIELDS or not (len(parts) > 1 or target.startswith('*')):
                continue
            site = dict(file=r['file'], line=r['line'], context=context, function=r['function'], target=target)
            if pinned(r['file'], r['line']):
                site['allowed'] = 'inside a pinned body'
            elif target == 'self.' + parts[-1] and context not in ITER_STATE_STRUCTS:
                own = own_struct(r['file'], context)
                if len(own) == 1 and parts[-1] in own[0]:
                    site['allowed'] = f'field of {context}, defined in {r["file"]}'
            if 'allowed' not in site:
                reasons.append(f"write to an iterator-state field name outside the pinned bodies: "
                               f"{r['file']}:{r['line']} {target}")
            writes.append(site)
        if r['kind'] in ('field_borrow', 'field_pattern'):
            members = r['detail'].get('members', [r['detail'].get('member')])
            if set(members) & set(ITER_STATE_FIELDS) and not pinned(r['file'], r['line']):
                own = own_struct(r['file'], context) if context not in ITER_STATE_STRUCTS else []
                base = compact(r['expression'])
                if not (len(own) == 1 and set(members) & set(ITER_STATE_FIELDS) <= own[0]
                        and re.search(r'\bself\.', base)):
                    reasons.append(f"borrow or pattern of an iterator-state field name outside the pinned bodies: "
                                   f"{r['file']}:{r['line']}")
    by_file = {}
    for (file, context, function), (span, _) in btree_bodies(rows).items():
        by_file.setdefault(file, []).append((span, context))
    for file in sorted({r['file'] for r in rows if btree_file(r['file'])}):
        text = strip_comments((root / file).read_text())
        skip = btree_kani_regions(text)
        pattern = r'([A-Za-z_][\w.]*)\.(' + '|'.join(ITER_STATE_FIELDS) + r')\.(\w+)\s*(?:::<[^>]*>)?\s*\('
        for m in re.finditer(pattern, text):
            if m.group(3) in ITER_STATE_READ_METHODS:
                continue
            line = text.count('\n', 0, m.start()) + 1
            if any(a <= line <= b for a, b in skip) or pinned(file, line):
                continue
            inside = [x for x in by_file.get(file, []) if x[0][0] <= line <= x[0][1]]
            context = min(inside, key=lambda x: x[0][1] - x[0][0])[1] if inside else None
            if m.group(1) == 'self' and context and context not in ITER_STATE_STRUCTS:
                own = own_struct(file, context)
                if len(own) == 1 and m.group(2) in own[0]:
                    continue
            reasons.append(f'mutating method call on an iterator-state field name outside the pinned bodies: '
                           f'{file}:{line} {compact(m.group(0))})')
    wrapper_reasons, wrapper_sites = range_wrapper_report(root, pinned)
    reasons.extend(wrapper_reasons)
    result = dict(owner='iterator states', structs=sorted(ITER_STATE_STRUCTS), fields=list(ITER_STATE_FIELDS),
                  wrappers=sorted(RANGE_WRAPPERS), closed=not reasons, reasons=reasons, builders=sorted(builders),
                  writes=writes, wrapper_fields=wrapper_sites, separated=sorted(set(separated)),
                  grants='nothing by itself')
    (out / 'iter-states.json').write_text(json.dumps(result, indent=2) + '\n')
    return result
