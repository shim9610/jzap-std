"""Rule A of issue #16 (approved by the owner on 2026-11-28): instantiated-kani+local.

docs/premise-proofs.md, "Extended acceptance and storage validity", has the
rule. A contract is accepted only when `check(root, closure, rows, verified)`
establishes, mechanically:

1. its owner (and wrapper) is closed in the scripts/owner_closure.py report;
2. its compacted maintained `requires` splits exactly into (i) the Vec
   invariant in its expanded accepted text, (ii) the storage text
   `paired_storage(s,cap,size)` of rule B, each at most once, and (iii) the
   listed local facts, each exactly once; for a contract discharged by its
   callers every conjunct is local;
3. every local fact is discharged at every bound row: by verified maintained
   callers (every product call of the contract's product function, from the
   pinned call table checked against the hash-pinned heap files, is in a
   product function whose maintained caller is verified, has its whole body
   pinned, reaches the contract in the pinned maintained call lists and is
   itself accepted), or by an actual-Rust Kani harness that runs the real
   product function with the callee at the row replaced by a pinned
   precondition stub (`-Z stubbing`), is admissible by owner_closure's rules
   and is in a group the certificate runs;
4. every bound row is in a pinned function of the heap files (and, outside
   the contract's own product function, its block calls that function).

The text correspondence of a maintained caller to its pinned product body and
of a stub to its pinned assertion is a review trigger, not a solver proof;
the allocator item of rule B and the compiler facts are trusted.

Rule C (approved by the owner on 2026-11-29), `instantiated-kani+trust`: a
contract may also list trust conjuncts, each naming exactly one item of the
fixed trust boundary; only `core-semantics` (the validity of safe references
and slices) is admitted. Each listed conjunct occurs exactly once, and any
other conjunct refuses the contract. The ScratchBuf contracts (issue #16,
unit 8) are checked against the hash-pinned scratch files and their pinned
bodies (verify_scratch_slice.REVIEWED, scratch_callers.BODIES).

VecDeque (issue #16, deque local premises): the entry callers of
tools/memory-proof/deque.verus.rs require exactly the closed VecDeque invariant
in its accepted text and the storage pairing, with no local fact: each models
the guards of its pinned product body (deque_callers.BODIES) and proves the
facts the unsafe blocks need. They are checked against the hash-pinned deque
files (verify_deque.REVIEWED) by `check_deque`.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASIS = 'instantiated-kani+local'
TRUST_BASIS = 'instantiated-kani+trust'
# Guard induction (issue #16, unit 4; draft for the owner, requested 2026-12-08).
GUARD_BASIS = 'instantiated-kani+guard'
# Rule C admits conjuncts of this fixed trust-boundary item only.
ADMITTED_TRUST = ('core-semantics',)
SCRATCH_MODEL = 'tools/memory-proof/scratch.verus.rs'
OWNED = 'src/scratch/owned.rs'
# The rule B definitions the scratch model repeats from the heap model.
PAIRING = ('spec fn from_allocation(', 'spec fn paired_storage(', 'proof fn paired_raw(')
MODEL = 'tools/memory-proof/binary-heap.verus.rs'
INVARIANT = '{len}<={cap}<={limit},byte_valid({cap},size)'
STORAGE = 'paired_storage({s},{cap},size)'
HEAP = 'src/collections/binary_heap.rs'
CORE = 'src/collections/binary_heap/core.rs'
FILES = (HEAP, CORE, 'src/collections/binary_heap/iter.rs', 'src/collections/binary_heap/geometry.rs')
H = 'collections::binary_heap::proofs::closure::local::closure_'
PROOF = 'src/collections/binary_heap/closure_proofs.rs'
WORDS = dict(len='len', cap='cap', limit='limit', s='s')


def kani(harness, target, stub, body, runs):
    return dict(kind='kani', harness=H + harness, target=target, stub=stub, body=body, runs=runs)


CALLERS = dict(kind='callers')
# Issue #16, Vec and Box local premises: the capacity paths of Vec itself. The
# owner is Vec (no wrapper); the discharge harnesses are in the stubbed module
# of src/vec/growth_proofs.rs, whose fixture owner needs the storage stub of
# `deallocate` when it is dropped.
VEC = 'src/vec.rs'
VEC_MODEL = 'tools/memory-proof/operation-closure.verus.rs'
VEC_PROOF = 'src/vec/growth_proofs.rs'
VH = 'vec::growth_proofs::sized::local::closure_'
VEC_STORAGE_STUBS = ('crate::storage::deallocate,deallocate',)
VEC_INVARIANT = 'owner_valid({s},size)'
# The product calls of the two callees, in every non-proof file of the module
# `vec` (both are private to it): callee -> {(file, function): count}.
VEC_FUNCTIONS = {'resize_storage': r'(?<!fn )\bresize_storage\(', 'grow_to': r'(?<!fn )\bgrow_to\(',
                 'grow_for_push': r'(?<!fn )\bgrow_for_push\('}
VEC_CALLS = {'resize_storage': {(VEC, 'grow_to'): 1, (VEC, 'try_shrink_to'): 1},
             'grow_to': {(VEC, 'grow'): 1, (VEC, 'reserve_length'): 1},
             'grow_for_push': {(VEC, 'try_push'): 1}}
# A callee stubbed in a harness must be entered through every product function
# that calls it; `grow_to` is entered through its two callers.
VEC_ENTRIES = {'resize_storage': ('grow', 'reserve_length', 'try_shrink_to'), 'grow_for_push': ('try_push',)}
VEC_INSTANTIATIONS = ('T = () and T = u8, u64, [u64; 200] and a 64-aligned 64-byte type, each under LengthLimit (any word) '
                      'and Unlimited, from the pinned fixture owners closure_owner and closure_sized_owner; the callee '
                      'at the row is replaced by its precondition stub, which refuses after its assertion')


def vkani(harness, target, stub, body, runs):
    return dict(kind='kani', harness=VH + harness, target=target, stub=stub, body=body, runs=runs,
                proof=VEC_PROOF, storage_stubs=VEC_STORAGE_STUBS)


_VEC_RESIZE = ('resize_callers_establish_the_local_facts', 'crate::vec::Vec::resize_storage', 'resize_storage_precondition',
           'assert!(owner.len.get()<=cap&&cap<=owner.limit.max_len());assert!(crate::layout::array::<T>(cap).is_ok());'
           'Err(Error::Capacity)',
           ['owner.grow(', 'owner.reserve_length(', 'owner.try_reserve(', 'owner.try_reserve_exact(', 'owner.try_shrink_to('])
_VEC_PUSH = ('push_establishes_the_local_facts', 'crate::vec::grow_for_push', 'grow_for_push_precondition',
         'assert!(len<=cap.get()&&cap.get()<=max_len);assert!(crate::layout::array::<T>(cap.get()).is_ok());'
         'Err(Error::Capacity)', ['owner.try_push(value)'])
# Product functions, as (file, impl type or '', function chain): the call
# pattern of each, and the maintained caller of each function that calls one.
FUNCTIONS = {
    'Hole::new': (CORE, r'\bHole::new\('), 'Hole::get': (CORE, r'\bhole\.get\('),
    'Hole::move_to': (CORE, r'\bhole\.move_to\('), 'sift_up': (None, r'\bsift_up\('),
    'sift_down': (None, r'\bsift_down\('), 'sift_bottom': (None, r'\bsift_bottom\('),
    'rebuild': (None, r'\brebuild\('), 'rebuild_tail': (None, r'\brebuild_tail\('),
    'pop_nonempty': (None, r'\bpop_nonempty\('),
}
# The pinned call table: callee -> {(file, impl, chain): count}. Valid only for
# the reviewed sha256 of the heap files (verify_binary_heap.REVIEWED).
CALLS = {
    'Hole::new': {(CORE, '', ('sift_up',)): 1, (CORE, '', ('sift_down',)): 1, (CORE, '', ('sift_bottom',)): 1},
    'Hole::get': {(CORE, '', ('sift_up',)): 1, (CORE, '', ('sift_down',)): 4, (CORE, '', ('sift_bottom',)): 3},
    'Hole::move_to': {(CORE, '', ('sift_up',)): 1, (CORE, '', ('sift_down',)): 2, (CORE, '', ('sift_bottom',)): 3},
    'sift_up': {(HEAP, 'BinaryHeap', ('try_push',)): 1, (CORE, '', ('rebuild_tail',)): 1},
    'sift_down': {(HEAP, 'PeekMut', ('drop',)): 1, (HEAP, 'BinaryHeap', ('into_sorted_vec',)): 1, (CORE, '', ('rebuild',)): 1},
    'sift_bottom': {(CORE, '', ('pop_nonempty',)): 1},
    'rebuild': {(HEAP, 'BinaryHeap', ('from_vec',)): 1, (CORE, '', ('rebuild_tail',)): 1},
    'rebuild_tail': {(HEAP, 'BinaryHeap', ('try_append',)): 1, (HEAP, 'Repair', ('try_retain', 'drop')): 1,
                     (HEAP, 'Repair', ('try_extend', 'drop')): 1},
    'pop_nonempty': {(HEAP, 'BinaryHeap', ('pop',)): 1, (HEAP, 'PeekMut', ('pop',)): 1},
}
# Product function -> (maintained caller, heap_callers.BODIES key of its body).
MAINTAINED = {
    (CORE, '', ('sift_up',)): ('heap_sift_up_caller', ('collections/binary_heap/core.rs', '', 'unsafe fn sift_up<')),
    (CORE, '', ('sift_down',)): ('heap_descend_caller', ('collections/binary_heap/core.rs', '', 'unsafe fn sift_down<')),
    (CORE, '', ('sift_bottom',)): ('heap_sift_bottom_caller', ('collections/binary_heap/core.rs', '', 'unsafe fn sift_bottom<')),
    (CORE, '', ('rebuild',)): ('heap_rebuild_caller', ('collections/binary_heap/core.rs', '', 'fn rebuild<')),
    (CORE, '', ('rebuild_tail',)): ('heap_rebuild_tail_caller', ('collections/binary_heap/core.rs', '', 'fn rebuild_tail<')),
    (CORE, '', ('pop_nonempty',)): ('heap_pop_caller', ('collections/binary_heap/core.rs', '', 'unsafe fn pop_nonempty<')),
    (HEAP, 'BinaryHeap', ('try_push',)): ('heap_push_caller', ('collections/binary_heap.rs', '', 'pub fn try_push(')),
    (HEAP, 'PeekMut', ('drop',)): ('heap_peek_drop_caller', ('collections/binary_heap.rs', "Drop for PeekMut<'_, T, P, L> {", 'fn drop(')),
    (HEAP, 'BinaryHeap', ('into_sorted_vec',)): ('heap_sorted_caller', ('collections/binary_heap.rs', '', 'pub fn into_sorted_vec(')),
    (HEAP, 'BinaryHeap', ('from_vec',)): ('heap_from_vec_caller', ('collections/binary_heap.rs', '', 'pub fn from_vec(')),
    (HEAP, 'BinaryHeap', ('try_append',)): ('heap_append_caller', ('collections/binary_heap.rs', '', 'pub fn try_append(')),
    (HEAP, 'Repair', ('try_retain', 'drop')): ('heap_retain_repair_caller', ('collections/binary_heap.rs', 'pub fn try_retain<E>(', 'fn drop(')),
    (HEAP, 'Repair', ('try_extend', 'drop')): ('heap_extend_repair_caller', ('collections/binary_heap.rs', 'pub fn try_extend<I: TryIntoIterator<Item = T>>(', 'fn drop(')),
}
POP_RUNS = ['heap.pop()', 'PeekMut::pop(guard)']
SCRATCH = 'src/scratch.rs'
SCRATCH_INVARIANT = '{len}<={cap}'
# Rule C conjuncts, each of the item core-semantics: the borrowed storage field
# (its validity and length) and the borrowed source of a copy (its validity,
# length, element layout and disjointness from the `&mut` destination).
SLICE_STORAGE = (('raw_valid(s)', 'core-semantics'), ('s.cap==cap', 'core-semantics'))
SOURCE_SLICE = (('raw_valid(source)', 'core-semantics'), ('source.cap==count', 'core-semantics'),
                ('source.size==s.size', 'core-semantics'), ('source.align==s.align', 'core-semantics'),
                ('source.baseasint+source.capasint*source.sizeasint<=s.baseasint'
                 '||s.baseasint+s.capasint*s.sizeasint<=source.baseasint', 'core-semantics'))
# VecDeque (issue #16, deque local premises). The accepted text of the closed
# VecDeque invariant (`closure_invariant` of src/deque/closure_proofs.rs, pinned
# in owner_closure.OWNERS): `len <= cap <= limit`, the byte bound of
# `layout::array::<T>(cap)`, and the head conjunct `ring_head`.
DEQUE_MODEL = 'tools/memory-proof/deque.verus.rs'
DEQUE_INVARIANT = '{len}<={cap}<={limit},byte_valid({cap},size),ring_head({head},{cap},size)'
DEQUE_WORDS = dict(WORDS, head='head')
DEQUE, DEQUE_EDIT, DEQUE_ITER = 'src/deque.rs', 'src/deque/edit.rs', 'src/deque/iter.rs'
# The definitions the deque model adds to the rule B text, as compacted text:
# the head conjunct (compared with the pinned Kani invariant in `check_deque`)
# and the lemma that gives the ring and storage premises of the inner callers.
DEQUE_HEAD = ('spec fn ring_head(', 'specfnring_head(head:usize,cap:usize,size:usize)->bool{'
              'ifsize==0||cap==0{head==0}else{head<cap}')
DEQUE_HEAD_KANI = ('ifmem::size_of::<T>()==0||owner.cap.get()==0{owner.head.get()==0}'
                   'else{owner.head.get()<owner.cap.get()}')
DEQUE_LEMMA = ('proof fn closed_ring(', 'prooffnclosed_ring(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,'
               'size:usize)requireslen<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),'
               'paired_storage(s,cap,size),ensuresraw_valid(s),s.cap==cap,ring(head,len,cap,size==0),'
               '{paired_raw(s,cap,size);')
# contract -> (rows as (file, impl, function), deque_callers.BODIES keys of the modeled product bodies).
DEQUE_ENTRIES = {
    'deque_segments_entry': ([(DEQUE, 'VecDeque', 'as_slices'), (DEQUE, 'VecDeque', 'as_mut_slices'),
                              (DEQUE, 'VecDeque', 'drop'), (DEQUE, 'Tail', 'drop'), (DEQUE_ITER, 'IntoIter', 'fold')],
                             [('deque.rs', '', 'pub fn as_slices('), ('deque.rs', '', 'pub fn as_mut_slices('),
                              ('deque.rs', 'Drop for VecDeque<T, P, L> {', 'fn drop('),
                              ('deque/iter.rs', '', 'fn fold<B, F: FnMut(B, T) -> B>(mut self')]),
    'deque_get_entry': ([(DEQUE, 'VecDeque', 'get'), (DEQUE, 'VecDeque', 'get_mut')],
                        [('deque.rs', '', 'pub fn get('), ('deque.rs', '', 'pub fn get_mut(')]),
    'deque_swap_entry': ([(DEQUE_EDIT, 'VecDeque', 'swap')], [('deque/edit.rs', '', 'pub fn swap(')]),
    'deque_front_entry': ([(DEQUE, 'VecDeque', 'front'), (DEQUE, 'VecDeque', 'front_mut')],
                          [('deque.rs', '', 'pub fn front('), ('deque.rs', '', 'pub fn front_mut(')]),
    'deque_pop_front_entry': ([(DEQUE, 'VecDeque', 'pop_front')], [('deque.rs', '', 'pub fn pop_front(')]),
    'deque_pop_back_entry': ([(DEQUE, 'VecDeque', 'pop_back')], [('deque.rs', '', 'pub fn pop_back(')]),
    'deque_truncate_entry': ([(DEQUE, 'VecDeque', 'truncate')], [('deque.rs', '', 'pub fn truncate(')]),
    'deque_contiguous_entry': ([(DEQUE, 'VecDeque', 'make_contiguous')], [('deque.rs', '', 'pub fn make_contiguous(')]),
    'deque_normalize_entry': ([(DEQUE, 'VecDeque', 'normalize')], [('deque.rs', '', 'fn normalize(')]),
    'deque_shrink_entry': ([(DEQUE, 'VecDeque', 'try_shrink_to')], [('deque.rs', '', 'pub fn try_shrink_to(')]),
    'deque_remove_entry': ([(DEQUE_EDIT, 'VecDeque', 'remove')], [('deque/edit.rs', '', 'pub fn remove(')]),
    'deque_rotate_left_entry': ([(DEQUE_EDIT, 'VecDeque', 'rotate_left')], [('deque/edit.rs', '', 'pub fn rotate_left(')]),
    'deque_rotate_right_entry': ([(DEQUE_EDIT, 'VecDeque', 'rotate_right')], [('deque/edit.rs', '', 'pub fn rotate_right(')]),
    'deque_into_vec_entry': ([(DEQUE, 'VecDeque', 'into_vec')], [('deque.rs', '', 'pub fn into_vec(')]),
    'deque_drain_entry': ([(DEQUE_ITER, 'VecDeque', 'drain')],
                          [('deque/iter.rs', '', 'pub fn drain('), ('vec/edit.rs', '', 'pub(crate) fn checked_range(')]),
    'deque_search_caller': ([(DEQUE_EDIT, 'VecDeque', 'binary_search_by'), (DEQUE_EDIT, 'VecDeque', 'partition_point')],
                            [('deque/edit.rs', '', 'pub fn binary_search_by('), ('deque/edit.rs', '', 'pub fn partition_point(')]),
    'deque_retain_caller': ([(DEQUE_EDIT, 'VecDeque', 'try_retain_mut'), (DEQUE_EDIT, 'Repair', 'drop')],
                            [('deque/edit.rs', '', 'pub fn try_retain_mut<')]),
    'deque_deallocate_caller': ([(DEQUE, 'Allocation', 'drop')],
                                [('deque.rs', "impl Drop for Allocation<'_> {", 'fn drop('),
                                 ('deque.rs', 'Drop for VecDeque<T, P, L> {', 'fn drop(')]),
}
# The requires-free constructor caller (premise_status: no-premise), bound to the
# literals of `new` and `empty`.
DEQUE_NO_PREMISE = ('deque_empty_owner',)
# trust-boundary (premise_status.TRUST_BOUNDARY, item std-adoption; owner decision of 2026-12-08).
DEQUE_TRUSTED = ('deque_raw_parts_caller',)
# The deque contracts left stated, with the reason (checked, with DEQUE_ENTRIES
# and DEQUE_NO_PREMISE, to be every maintained caller bound to a deque site).
DEQUE_LEFT = {
    'deque_grow_caller': 'raw_valid of the storage returned by the reallocation is the allocator trust item, which '
                         'rule C does not admit, beside the capacity facts of Capacity::try_new',
    'deque_write_slice_caller': 'discharged only by its callers; try_append is not accepted',
    'deque_drain_fmt_guard': 'Debug for Drain: the guard invariant is proved on the product guard by Kani for next, '
                             'next_back and Drop only; fmt walks a copy of the span through core::fmt in a loop with no '
                             'bound, which the harnesses do not run (the Verus guard caller is verified)',
    'deque_slot_caller': 'discharged only by its callers; Drain::fmt is not accepted',
    'deque_clone_slice_caller': 'discharged only by its callers; clone_to and try_clone_from are not accepted',
    'deque_append_caller': 'the reservation result, and the validity and disjointness of the two slices of another '
                           'owner (not a slice argument of the function, so not a rule C conjunct)',
    'deque_split_off_caller': 'the reservation result of the fresh owner and the validity and disjointness of its '
                              'storage (the allocator trust item, which rule C does not admit)',
    'deque_clone_slices_caller': 'the fresh allocation (allocator trust item) or the reservation result, and the '
                                 'slices of the source owner',
}
# Owner decision of 2026-12-08 (unit 4, question 2): the growth functions at the
# point after their reservation. The local facts are the reservation results,
# proved by one actual-Rust Kani harness at T = (); each discharge pins the
# reservation idiom in the product body, the same idiom in the harness and the
# harness assertion.
RESERVATION = 'deque::proofs::closure::closure_reservation_establishes_the_local_facts'
DEQUE_PROOF = 'src/deque/closure_proofs.rs'
DEQUE_TRAITS = 'src/deque/traits.rs'


def reservation(body, idiom, runs, assertion):
    return dict(kind='reservation', harness=RESERVATION, body=body, idiom=idiom, runs=runs, assertion=assertion)


_PUSH_RUNS = 'if!(len==owner.capacity()&&owner.grow(1,false).is_err()){'
_PUSH_ASSERT = 'assert!(owner.len()==len&&owner.len()<owner.capacity());'
_PUSH_BACK = reservation(('deque.rs', '', 'pub fn try_push_back('),
                         'letlen=self.len();iflen==self.capacity()&&letErr(error)=self.grow(1,false){returnErr(Rejected{value,error});}',
                         _PUSH_RUNS, _PUSH_ASSERT)
_PUSH_FRONT = reservation(('deque.rs', '', 'pub fn try_push_front('),
                          'ifself.len()==self.capacity()&&letErr(error)=self.grow(1,false){returnErr(Rejected{value,error});}',
                          _PUSH_RUNS, _PUSH_ASSERT)
_INSERT = reservation(('deque/edit.rs', '', 'pub fn try_insert_mut('),
                      'ifindex>self.len(){returnErr(Rejected{value,error:Error::Bounds,});}'
                      'ifletErr(error)=self.try_reserve(1){returnErr(Rejected{value,error});}',
                      'if!(index>owner.len())&&owner.try_reserve(1).is_ok(){',
                      'assert!(owner.len()==len&&index<=owner.len()&&owner.len()<owner.capacity());')
_EXTEND = reservation(('deque/traits.rs', '', 'pub fn try_extend_copy('),
                      'ifvalues.is_empty(){returnOk(());}letlen=self.len();self.try_reserve(values.len())?;',
                      'ifcount!=0&&owner.try_reserve(count).is_ok(){',
                      'assert!(owner.len()==len&&count>0);assert!(len.checked_add(count).is_some_and(|end|end<=owner.capacity()));')
_RESIZE = reservation(('deque/traits.rs', '', 'pub fn try_resize('),
                      'ifnew_len<=self.len(){self.truncate(new_len);returnOk(());}ifT::copy_witness().is_some(){'
                      'letextra=sub(new_len,self.len());self.try_reserve(extra)?;',
                      'if!(new_len<=owner.len())&&owner.try_reserve(sub(new_len,owner.len())).is_ok(){',
                      'assert!(owner.len()==len&&owner.len()<new_len&&new_len<=owner.capacity());')
# contract -> (rows, pinned bodies, local facts, rule C conjuncts).
DEQUE_GROWTH = {
    'deque_push_back_entry': ([(DEQUE, 'VecDeque', 'try_push_back'), (DEQUE, 'VecDeque', 'try_push_back_mut')],
                              [('deque.rs', '', 'pub fn try_push_back('), ('deque.rs', '', 'pub fn try_push_back_mut(')],
                              {'len<cap': _PUSH_BACK}, {}),
    'deque_push_front_entry': ([(DEQUE, 'VecDeque', 'try_push_front')], [('deque.rs', '', 'pub fn try_push_front(')],
                               {'len<cap': _PUSH_FRONT}, {}),
    'deque_push_front_mut_entry': ([(DEQUE, 'VecDeque', 'try_push_front_mut')],
                                   [('deque.rs', '', 'pub fn try_push_front_mut('), ('deque.rs', '', 'pub fn try_push_front(')],
                                   {'len<cap': _PUSH_FRONT}, {}),
    'deque_insert_entry': ([(DEQUE_EDIT, 'VecDeque', 'try_insert_mut')], [('deque/edit.rs', '', 'pub fn try_insert_mut(')],
                           {'index<=len': _INSERT, 'len<cap': _INSERT}, {}),
    # Rule C: the source is the borrowed `values: &[T]` argument.
    'deque_extend_copy_entry': ([(DEQUE_TRAITS, 'VecDeque', 'try_extend_copy')],
                                [('deque/traits.rs', '', 'pub fn try_extend_copy(')],
                                {'count>0': _EXTEND, 'lenasint+countasint<=cap': _EXTEND},
                                {'raw_valid(source)': 'core-semantics', 'source.cap==count': 'core-semantics',
                                 'same_element(source,s)': 'core-semantics', 'apart(source,s)': 'core-semantics'}),
    # Rule C, applied by precedent (2026-12-08) to the borrowed `value: &T`
    # argument: a safe reference is the one-element case of a safe slice.
    'deque_resize_entry': ([(DEQUE_TRAITS, 'VecDeque', 'try_resize')], [('deque/traits.rs', '', 'pub fn try_resize(')],
                           {'len<new_len': _RESIZE, 'new_len<=cap': _RESIZE},
                           {'raw_valid(value)': 'core-semantics', 'value.cap==1': 'core-semantics',
                            'same_element(value,s)': 'core-semantics', 'apart(value,s)': 'core-semantics'}),
}
# Guard induction (draft basis instantiated-kani+guard): the Drain guard. The
# owner word `len` of the borrowed owner is the guard word `start`.
GUARD_SPEC = ('spec fn drain_guard(', 'specfndrain_guard(start:usize,end:usize,tail:usize,cap:usize,span:crate::span::Span)->bool{'
              'span.wf()&&start<=span@.front&&span@.back<=end&&endasint+tailasint<=capasint')
GUARD_CONSTRUCTOR = ('deque_drain_entry', 'drain_guard(out.unwrap().0,out.unwrap().1,out.unwrap().2,cap,out.unwrap().3)')
GUARD_PRESERVED = 'drain_guard(start,end,tail,cap,*final(span))'
# Owner decision of 2026-12-08 (unit 4, question 3): the guard invariant on the
# product guard, by actual-Rust Kani harnesses in the cfg(kani) module below
# deque::iter. The fixture `closure_guard` builds every guard state under the
# pinned pair invariant; the constructor harness establishes it, the step
# harness preserves it and bounds the slot read, the drop harness returns the
# owner to its invariant. Each harness has pinned assertions and a product
# defect control in verify_source.CONTROLS.
GUARD_PROOF = 'src/deque/guard_proofs.rs'
GUARD_H = 'deque::iter::guard_proofs::guard_'
GUARD_KANI_INVARIANT = ('fn closure_guard_invariant<', 'drain.owner.len()==drain.start&&drain.start<=drain.span.front()'
                        '&&drain.span.front()<=drain.span.back()&&drain.span.back()<=drain.end'
                        '&&drain.end.checked_add(drain.tail).is_some_and(|length|length<=drain.owner.capacity())')
GUARD_HARNESSES = {
    'constructor_establishes_the_invariant': (
        ['ifletOk(drain)=owner.drain((closure_bound(),closure_bound())){assert!(closure_guard_invariant(&drain));'
         'assert!(drain.end.checked_add(drain.tail)==Some(len));'], ['guard-deque-drain-tail']),
    'steps_preserve_the_invariant': (
        ['lettaken=drain.next();assert!(taken.is_some()==(front<back));assert!(taken.is_none()||(front<end&&front<end+tail));',
         'lettaken=drain.next_back();assert!(taken.is_some()==(front<back));'
         'assert!(taken.is_none()||(drain.span.back()<end&&drain.span.back()<end+tail));',
         'assert!(closure_guard_invariant(&drain));assert!(drain.end==end&&drain.tail==tail);'],
        ['guard-deque-next-from-back', 'guard-deque-next-back-from-front']),
    'drop_restores_the_owner_invariant': (
        ['drop(drain);assert!(owner.len()==start+tail);closure_exit(&owner,max);'], ['guard-deque-finish-length']),
}
GUARD_NEEDS = {'deque_drain_next_guard': ('constructor_establishes_the_invariant', 'steps_preserve_the_invariant'),
               'deque_drain_next_back_guard': ('constructor_establishes_the_invariant', 'steps_preserve_the_invariant'),
               'deque_drain_finish_guard': ('constructor_establishes_the_invariant', 'drop_restores_the_owner_invariant')}
# The writer set of the guard in the hash-pinned src/deque/iter.rs, as counts of
# compacted text: one literal, no assignment or `&mut` borrow of a guard word,
# the span changed only through the verified Span transitions, and the owner
# words written only at the end of Finish::drop.
GUARD_WRITERS = {
    'literal': (r'\bDrain\{', 1), 'word assignment': (r'\.(?:start|end|tail|span)=[^=]', 0),
    'word borrow': (r'&mut(?:\w+\.)+(?:start|end|tail|span)\b', 0),
    'span copy': (r'letmutremaining=self\.span;', 1), 'span use': (r'\bspan\b', 8),
    'owner length store': (r'd\.owner\.len=', 1), 'owner head store': (r'd\.owner\.head=', 1),
    # Finish::drop (2) and the Retire guard of IntoIter::fold (2): no other owner store.
    'owner store': (r'owner\.(?:len|head|cap|ptr)=[^=]', 4),
}
GUARD_SPAN_METHODS = {'next': 1, 'next_back': 1, 'len': 1, 'clear': 1}
DEQUE_GUARDS = {
    'deque_drain_next_guard': ([(DEQUE_ITER, 'Drain', 'next')], [('deque/iter.rs', '> Iterator for Drain<', 'fn next(')],
                               'drain_guard(start,end,tail,cap,*old(span))'),
    'deque_drain_next_back_guard': ([(DEQUE_ITER, 'Drain', 'next_back')],
                                    [('deque/iter.rs', '> DoubleEndedIterator for Drain<', 'fn next_back(')],
                                    'drain_guard(start,end,tail,cap,*old(span))'),
    'deque_drain_finish_guard': ([(DEQUE_ITER, 'Finish', 'drop')],
                                 [('deque/iter.rs', "Drop for Finish<'_, '_, T, P, L> {", 'fn drop('),
                                  ('deque/iter.rs', "> Drop for Drain<'_, T, P, L> {", 'fn drop(')],
                                 'drain_guard(start,end,tail,cap,*old(span))'),
}
# The unsafe helpers whose every conjunct is discharged by their callers: the
# pinned product call table (file, impl, function) -> (calls, maintained caller).
DEQUE_KERNELS = {
    'deque_copy_ring_caller': dict(pattern=r'\.copy_ring\(', rows=[(DEQUE_EDIT, 'VecDeque', 'copy_ring')],
                                   bodies=[('deque/edit.rs', '', 'unsafe fn copy_ring(')], calls={
        (DEQUE_EDIT, 'VecDeque', 'try_insert_mut'): (2, 'deque_insert_entry'),
        (DEQUE_EDIT, 'VecDeque', 'remove'): (2, 'deque_remove_entry'),
        (DEQUE_EDIT, 'VecDeque', 'rotate_left'): (1, 'deque_rotate_left_entry'),
        (DEQUE_EDIT, 'VecDeque', 'rotate_right'): (1, 'deque_rotate_right_entry'),
        (DEQUE_EDIT, 'Repair', 'drop'): (1, 'deque_retain_caller'),
        (DEQUE_ITER, 'Finish', 'drop'): (2, 'deque_drain_finish_guard')}),
}
# Issue #16, group B (applied by precedent on 2026-12-10): the PeekMut and heap
# Drain guards by the guard induction of the VecDeque Drain (instantiated-kani+guard,
# confirmed 2026-12-08), each with its own Kani proof of the product guard.
HEAP_ITER = 'src/collections/binary_heap/iter.rs'
_PG = 'collections::binary_heap::proofs::peek_guard::peek_'
_DG = 'collections::binary_heap::iter::drain_guard_proofs::drain_'
HEAP_GUARDS = {
    'PeekMut': dict(
        file=HEAP, spec=('spec fn peek_guard(', 'specfnpeek_guard(len:usize,original:usize,cap:usize)->bool{'
                         '0<len&&(original==0||(len==1&&1<original&&original<=cap))'),
        constructor=('heap_peek_entry', 'out.is_some()==>peek_guard(len,out.unwrap(),cap)'),
        # Writer set of the guard words in the hash-pinned binary_heap.rs (compacted text).
        writers={'literal': (r'PeekMut\{', 1), 'original_len store': (r'\.original_len=[^=]', 1),
                 'original_len uses': (r'\boriginal_len\b', 6), 'heap store': (r'\.heap=[^=]', 0),
                 'lends of the heap field': (r'&mut(?:\w+\.)+heap\b', 4), 'original_len borrow': (r'&mut(?:\w+\.)+original_len\b', 0)},
        methods=(r'\.original_len\.(\w+)\(', {'is_none': 1, 'take': 2}),
        proof='src/collections/binary_heap/peek_guard_proofs.rs',
        invariant=('fn closure_peek_invariant<', 'guard.heap.len()>0&&matchguard.original_len{None=>true,'
                   'Some(n)=>guard.heap.len()==1&&n.get()>1&&n.get()<=guard.heap.capacity(),}'),
        harnesses={
            _PG + 'constructor_establishes_the_invariant': (
                ['Some(guard)=>{assert!(closure_peek_invariant(&guard));'], ['guard-heap-peek-construct']),
            _PG + 'steps_preserve_the_invariant': (
                ['assert!(closure_peek_invariant(&guard));assert!(guard.heap.capacity()==cap);'], ['guard-heap-peek-hidden-length']),
            _PG + 'end_restores_the_owner_invariant': (
                ['drop(guard);assert!(heap.len()==restored);', 'assert!(heap.len()==restored-1);'], ['guard-heap-peek-restore-length']),
        }),
    'Drain': dict(
        file=HEAP_ITER, spec=('spec fn heap_drain_guard(', 'specfnheap_drain_guard(len:usize,cap:usize,span:crate::span::Span)->bool{'
                              'len==0&&span.wf()&&span@.back<=cap'),
        constructor=('heap_drain_entry', 'heap_drain_guard(0,cap,out)'),
        writers={'literal': (r'Self\{heap,span\}', 1), 'span store': (r'\.span=[^=]', 0), 'heap store': (r'\.heap=[^=]', 0),
                 'span uses': (r'\bspan\b', 12), 'span borrow': (r'&mut(?:\w+\.)+span\b', 0)},
        methods=(r'\.span\.(\w+)\(', {'front': 2, 'len': 4, 'next': 1, 'next_back': 1, 'clear': 1}),
        proof='src/collections/binary_heap/drain_guard_proofs.rs',
        invariant=('fn closure_drain_invariant<', 'drain.heap.len()==0&&drain.span.front()<=drain.span.back()'
                   '&&drain.span.back()<=drain.heap.capacity()'),
        harnesses={
            _DG + 'constructor_establishes_the_invariant': (
                ['letdrain=heap.drain();assert!(closure_drain_invariant(&drain));'], ['guard-heap-drain-span']),
            _DG + 'steps_preserve_the_invariant': (
                ['assert!(closure_drain_invariant(&drain));assert!(drain.heap.capacity()==cap);'], ['guard-heap-drain-next-from-back']),
            _DG + 'drop_restores_the_owner_invariant': (
                ['drop(drain);assert!(heap.len()==0&&heap.capacity()==cap);closure_exit(&heap,max);'], ['guard-heap-drain-drop-length']),
        }),
}
# contract -> (guard, rows as (file, impl, function, call text or None), the guard conjunct,
# the ensures text that a word-changing caller must have, or None).
_PEEK_FACT = 'peek_guard(len,original,cap)'
HEAP_GUARD_CALLERS = {
    'heap_peek_deref_guard': ('PeekMut', [(HEAP, 'PeekMut', 'deref', None)], _PEEK_FACT, None),
    'heap_peek_deref_mut_guard': ('PeekMut', [(HEAP, 'PeekMut', 'deref_mut', None)], _PEEK_FACT, 'peek_guard(out.0,out.1,cap)'),
    'heap_peek_restore_guard': ('PeekMut', [(HEAP, 'PeekMut', 'drop', 'core::set_len('), (HEAP, 'PeekMut', 'pop', 'core::set_len(')],
                                _PEEK_FACT, None),
    'heap_drain_remaining_guard': ('Drain', [(HEAP_ITER, 'Drain', 'remaining', None)], 'heap_drain_guard(len,cap,span)', None),
    'heap_drain_next_guard': ('Drain', [(HEAP_ITER, 'Drain', 'next', None)], 'heap_drain_guard(len,cap,*old(span))',
                              'heap_drain_guard(len,cap,*final(span))'),
    'heap_drain_next_back_guard': ('Drain', [(HEAP_ITER, 'Drain', 'next_back', None)], 'heap_drain_guard(len,cap,*old(span))',
                                   'heap_drain_guard(len,cap,*final(span))'),
    'heap_drain_drop_guard': ('Drain', [(HEAP_ITER, 'Drain', 'drop', None)], 'heap_drain_guard(len,cap,*old(span))',
                              'heap_drain_guard(len,cap,*final(span))'),
}
# The set_len wrapper, discharged only by its callers: the pinned product call table
# (file, impl, function) -> (calls, maintained caller). heap_drain_set_len_zero is a
# requires-free caller (premise_status: no-premise).
HEAP_SET_LEN = dict(pattern=r'\bset_len\(', calls={
    (HEAP, 'PeekMut', 'deref_mut'): (1, 'heap_peek_deref_mut_guard'), (HEAP, 'PeekMut', 'drop'): (1, 'heap_peek_restore_guard'),
    (HEAP, 'PeekMut', 'pop'): (1, 'heap_peek_restore_guard'), (CORE, '', 'pop_nonempty'): (1, 'heap_pop_caller'),
    (HEAP_ITER, 'Drain', 'new'): (1, 'heap_drain_set_len_zero')})
HEAP_NO_PREMISE = ('heap_drain_set_len_zero',)
# Issue #16, group B (owner decision of 2026-12-10): the compaction transitions
# keep_live and remove_live take the verified-caller discharge across two owners.
# Every product call is one of the two pinned sites, each verified against the
# function's requires: compact_one is direct-source (target vec-compaction), and
# VecDeque::try_retain_mut has the accepted maintained caller deque_retain_caller.
COMPACTION_FILE = 'src/compaction.rs'
COMPACTION_MODEL = 'tools/direct-verus/state-adapters.rs'
COMPACTION_FUNCTIONS = {'c_keep_live': 'keep_live', 'c_remove_live': 'remove_live'}
COMPACTION_DIRECT = ('src/vec/compaction_driver.rs', 'fn compact_one<', 'letread=state.read();letwrite=state.written();letkeep=step(read,write)?;ifkeep{state.keep_live();}else{state.remove_live();}act(read,write,keep);Ok(keep)', 'direct:vec-compaction')
COMPACTION_DEQUE = ('deque_retain_caller', ('deque/edit.rs', '', 'pub fn try_retain_mut<'))
# (file, function) -> occurrences of each name in src/ outside cfg(kani) items, tests and comments.
COMPACTION_SITES = {
    (COMPACTION_FILE, 'keep_live'): {'keep_live': 1}, (COMPACTION_FILE, 'remove_live'): {'remove_live': 1},
    ('src/vec/compaction_driver.rs', 'compact_one'): {'keep_live': 1, 'remove_live': 1},
    ('src/deque/edit.rs', 'try_retain_mut'): {'keep_live': 1, 'remove_live': 1},
}


def strip_cfg_items(text, cfgs=('kani', 'test')):
    """`text` without the items that carry `#[cfg(kani)]` or `#[cfg(test)]`."""
    from owner_closure import block as item_block
    for cfg in cfgs:
        while True:
            m = re.search(r'#\[cfg\(' + cfg + r'\)\]', text)
            if not m:
                break
            rest = text[m.end():]
            brace, semi = rest.find('{'), rest.find(';')
            if semi != -1 and (brace == -1 or semi < brace):
                end = m.end() + semi + 1
            else:
                end = m.end() + brace + 2 + len(item_block(text, m.end() + brace))
            text = text[:m.start()] + text[end:]
    return text


def compaction_scan(root):
    """(file, function) -> name -> count of keep_live/remove_live in src/, outside cfg(kani)
    items (and the files only they include), tests and comments."""
    from owner_closure import strip_comments
    root = Path(root)
    found = {}
    for path in sorted((root / 'src').rglob('*.rs')):
        rel = str(path.relative_to(root))
        text = strip_comments(path.read_text())
        if path.name.endswith('proofs.rs'):
            continue
        text = strip_cfg_items(text)
        fns, _ = functions(text)
        for m in re.finditer(r'\b(keep_live|remove_live)\b', text):
            inside = [x for x in fns if x[3] <= m.start() < x[2]]
            fn = max(inside, key=lambda x: x[3])[0] if inside else ''
            found.setdefault((rel, fn), {})
            found[(rel, fn)][m.group(1)] = found[(rel, fn)].get(m.group(1), 0) + 1
    # A proof file is excluded only when every declaration of it is under cfg(kani).
    for path in sorted((root / 'src').rglob('*proofs.rs')):
        if not re.search(r'\b(keep_live|remove_live)\b', path.read_text()):
            continue
        decls = [p for p in (root / 'src').rglob('*.rs')
                 if re.search(r'#\[path\s*=\s*"' + re.escape(path.name) + r'"\]', p.read_text())]
        assert decls and all(re.search(r'#\[cfg\(kani\)\]\s*#\[path\s*=\s*"' + re.escape(path.name) + r'"\]', p.read_text())
                             for p in decls), ('compaction proof file not only under cfg(kani)', str(path))
    return found


def check_compaction(root, name, verified):
    """The verified-caller discharge of keep_live/remove_live across two owners."""
    import deque_callers
    from owner_closure import strip_comments
    from verify_edit_loops import block
    assert name in COMPACTION_FUNCTIONS, ('compaction discharge outside its two functions', name)
    assert compaction_scan(root) == COMPACTION_SITES, ('compaction call sites changed', compaction_scan(root))
    file, head, pinned, target = COMPACTION_DIRECT
    source = strip_comments((Path(root) / file).read_text())
    assert source.count(head) == 1 and compact(block(source, head)) == pinned, ('pinned compaction call site changed', file)
    spec = compact(source[:source.index(head)].rsplit('#[inline', 1)[-1])
    assert 'verus_spec(' in spec, ('direct-source caller lost its specification', file)
    if verified is not None:
        assert target in verified, ('direct-source caller of the compaction transition is not verified', target)
    caller, key = COMPACTION_DEQUE
    function = COMPACTION_FUNCTIONS[name]
    assert ('guard.state.' + function + '();') in deque_callers.BODIES.get(key, ''), ('pinned compaction call site changed', key)
    assert ('state.' + function + '()') in deque_callers.CALLERS.get(caller, []), ('maintained caller lost the call', caller)
    return caller


# contract -> entry. `owner_words`: the (i)/(ii) mapping, or None for a contract
# discharged by its callers. `rows`: (file, impl, function, call text or None).
CONTRACTS = {
    # Entered with a Vec at the modeled point: (i), (ii) and local facts.
    'heap_push_caller': dict(product=None, owner_words=WORDS, local={'len>0': kani(
        'push_establishes_its_local_fact', 'crate::collections::binary_heap::core::sift_up', 'sift_up_precondition',
        'assert!(data.len()>0);', ['heap.try_push(()'])},
        rows=[(HEAP, 'BinaryHeap', 'try_push', None)]),
    'heap_pop_caller': dict(product='pop_nonempty', owner_words=WORDS, local={'len>0': kani(
        'pop_establishes_its_local_fact', 'crate::collections::binary_heap::core::pop_nonempty', 'pop_nonempty_precondition',
        'assert!(data.len()>0);unsafe{data.as_ptr().read()}', POP_RUNS)},
        rows=[(CORE, '', 'pop_nonempty', None), (HEAP, 'BinaryHeap', 'pop', 'core::pop_nonempty('),
              (HEAP, 'PeekMut', 'pop', 'core::pop_nonempty(')]),
    'heap_peek_drop_caller': dict(product=None, owner_words=dict(WORDS, len='vlen'), local={
        f: kani('peek_drop_establishes_its_local_facts', 'crate::collections::binary_heap::core::sift_down',
                'sift_down_precondition', 'assert!(0<end&&end<=data.len());', ['drop(guard)'])
        for f in ('0<len', 'len<=vlen')},
        rows=[(HEAP, 'PeekMut', 'drop', 'core::sift_down(')]),
    'heap_sorted_caller': dict(product=None, owner_words=WORDS, local={},
                               rows=[(HEAP, 'BinaryHeap', 'into_sorted_vec', None)]),
    # Discharged by their verified callers: every conjunct is local.
    'heap_sift_up_caller': dict(product='sift_up', owner_words=None, local=CALLERS, rows=[(CORE, '', 'sift_up', None)]),
    'heap_descend_caller': dict(product='sift_down', owner_words=None, local=CALLERS, rows=[(CORE, '', 'sift_down', None)]),
    'heap_sift_bottom_caller': dict(product='sift_bottom', owner_words=None, local=CALLERS,
                                    rows=[(CORE, '', 'sift_bottom', None)]),
    'heap_rebuild_caller': dict(product='rebuild', owner_words=None, local=CALLERS, rows=[(CORE, '', 'rebuild', None)]),
    'heap_rebuild_tail_caller': dict(product='rebuild_tail', owner_words=None, local=CALLERS,
                                     rows=[(CORE, '', 'rebuild_tail', None)]),
    'heap_element_caller': dict(product=('Hole::new', 'Hole::get'), owner_words=None, local=CALLERS,
                                rows=[(CORE, 'Hole', 'new', None), (CORE, 'Hole', 'get', None)]),
    'heap_move_caller': dict(product='Hole::move_to', owner_words=None, local=CALLERS,
                             rows=[(CORE, 'Hole', 'move_to', None)]),
    # Issue #16, Vec and Box local premises. resized_owner: entered with the Vec
    # invariant (i) and two local facts of the capacity handed to resize_storage.
    'resized_owner': dict(area='vec', owner='Vec', wrapper=None, model=VEC_MODEL, product='resize_storage',
                          invariant=VEC_INVARIANT, owner_words=dict(s='s', cap='s.cap'), storage=False,
                          local={'s.len<=capacity<=s.limit': vkani(*_VEC_RESIZE), 'byte_valid(capacity,size)': vkani(*_VEC_RESIZE)},
                          rows=[(VEC, 'Vec', 'resize_storage', None), (VEC, 'Vec', 'grow_to', 'self.resize_storage('),
                                (VEC, 'Vec', 'try_shrink_to', 'self.resize_storage(')]),
    # push_growth_caller: the words try_push hands to grow_for_push; every conjunct
    # is a local fact of that call.
    'push_growth_caller': dict(area='vec', owner='Vec', wrapper=None, model=VEC_MODEL, product='grow_for_push',
                               owner_words=None,
                               local={'len<=cap<=limit': vkani(*_VEC_PUSH), 'byte_valid(cap,size)': vkani(*_VEC_PUSH)},
                               rows=[(VEC, '', 'grow_for_push', None), (VEC, 'Vec', 'try_push', None)]),
    # Issue #16, unit 8: the ScratchBuf rows of the copy and clone callers, split
    # per owner. ScratchBuf is a wrapper of its one Vec word.
    # The borrowed Scratch (issue #16, unit 8): owner Scratch, invariant
    # `len <= cap` over the field `storage`; `raw_valid(s)` and `s.cap==cap` are the
    # validity and the length of that safe slice field (rule C).
    **{name: dict(area='scratch', owner='Scratch', wrapper=None, model=SCRATCH_MODEL, product=None,
                  invariant=SCRATCH_INVARIANT, owner_words=dict(WORDS, len=len_word, cap=cap_word), storage=False,
                  local={}, trust=dict(trust), rows=[(SCRATCH, 'Scratch', fn, None) for fn in functions])
       for name, len_word, cap_word, trust, functions in (
           ('scratch_prefix_caller', 'len', 's.cap', SLICE_STORAGE[:1], ('as_slice', 'as_mut_slice')),
           ('scratch_push_caller', 'len', 'cap', SLICE_STORAGE, ('try_push',)),
           ('scratch_truncate_caller', 'old', 'cap', SLICE_STORAGE, ('truncate',)),
           ('scratch_resize_init_caller', 'len', 'cap', SLICE_STORAGE, ('try_resize_with_init',)),
           ('scratch_copy_caller', 'len', 'cap', SLICE_STORAGE + SOURCE_SLICE, ('copy_admitted', 'try_extend_copy')),
           ('scratch_cloned_caller', 'start', 'cap', (), ('try_extend_cloned',)),
           # Issue #16, group B (applied by precedent, 2026-12-10): the is_empty guard of pop is
           # modeled in the caller, as for the VecDeque entry callers; no local fact.
           ('scratch_pop_caller', 'len', 'cap', SLICE_STORAGE, ('pop',)))},
    'scratch_buf_cloned_caller': dict(area='scratch', wrapper='ScratchBuf', model=SCRATCH_MODEL, product=None,
                                      owner_words=dict(WORDS, len='start'), storage=False, local={},
                                      rows=[(OWNED, 'ScratchBuf', 'try_extend_cloned', None)]),
    # VecDeque entry callers: (i) and (ii) only, no local fact.
    **{name: dict(area='deque', owner='VecDeque', wrapper=None, model=DEQUE_MODEL, product=None,
                  invariant=DEQUE_INVARIANT, owner_words=DEQUE_WORDS, local={},
                  rows=[(f, impl, fn, None) for f, impl, fn in rows])
       for name, (rows, _) in DEQUE_ENTRIES.items()},
    **{name: dict(area='deque', owner='VecDeque', wrapper=None, model=DEQUE_MODEL, product=None,
                  invariant=DEQUE_INVARIANT, owner_words=DEQUE_WORDS, local=dict(local), trust=dict(trust),
                  rows=[(f, impl, fn, None) for f, impl, fn in rows])
       for name, (rows, _, local, trust) in DEQUE_GROWTH.items()},
    **{name: dict(area='deque', owner='VecDeque', wrapper=None, model=DEQUE_MODEL, product=None, guard='Drain',
                  invariant=DEQUE_INVARIANT, owner_words=dict(DEQUE_WORDS, len='start'), local={text: dict(kind='guard')},
                  rows=[(f, impl, fn, None) for f, impl, fn in rows])
       for name, (rows, _, text) in DEQUE_GUARDS.items()},
    **{name: dict(area='deque', owner='VecDeque', wrapper=None, model=DEQUE_MODEL, product=None, kernel=True,
                  owner_words=None, local={}, rows=[(f, impl, fn, None) for f, impl, fn in row['rows']])
       for name, row in DEQUE_KERNELS.items()},
    **{name: dict(area='heap-guard', owner='Vec', wrapper='BinaryHeap', product=None, guard=guard, heap_guard=True,
                  owner_words=WORDS, local={fact: dict(kind='heap-guard', guard=guard, preserved=preserved)},
                  rows=rows)
       for name, (guard, rows, fact, preserved) in HEAP_GUARD_CALLERS.items()},
    'heap_set_len_caller': dict(area='heap-guard', owner='Vec', wrapper='BinaryHeap', product=None, kernel=True,
                                heap_kernel=True, owner_words=None, local={}, rows=[(CORE, '', 'set_len', None)]),
    **{name: dict(area='compaction', owner='VecDeque', owners=('Vec', 'VecDeque'), wrapper=None, model=COMPACTION_MODEL,
                  product=None, compaction=True, owner_words=None, local=CALLERS,
                  rows=[(COMPACTION_FILE, 'Compaction', function, None)])
       for name, function in COMPACTION_FUNCTIONS.items()},
    # Rule C: the source of the copy is the borrowed `&[T]` argument.
    'scratch_buf_copy_caller': dict(area='scratch', wrapper='ScratchBuf', model=SCRATCH_MODEL, product=None,
                                    owner_words=WORDS, local={}, trust=dict(SOURCE_SLICE),
                                    rows=[(OWNED, 'ScratchBuf', 'copy_admitted', None)]),
}
# Maintained callers without rows, accepted only as callers: (i) and (ii).
ENTRIES = {name: dict(owner_words=WORDS, local={}) for name in
           ('heap_from_vec_caller', 'heap_append_caller', 'heap_retain_repair_caller', 'heap_extend_repair_caller',
            'heap_peek_entry', 'heap_drain_entry')}
# Left stated, with the reason (checked to be the complement of CONTRACTS).
LEFT = {
    'heap_restore_caller': 'Hole::drop runs as drop glue: there is no product call to a verified caller and no callee '
                           'to stub; its value storage is the stack slot of the hole',
    'heap_peek_caller': 'no row since issue #16 group B: the Deref and DerefMut rows are bound to the PeekMut guard '
                        'callers (HEAP_GUARDS); the contract stays as written, without rows',
}


def compact(text):
    return re.sub(r'\s+', '', re.sub(r'//[^\n]*', '', text))


def requires(root, name, model=MODEL):
    text = (Path(root) / model).read_text()
    heads = list(re.finditer(r'\nfn\s+' + name + r'\s*\(', text))
    assert len(heads) == 1, ('maintained caller missing or duplicated', name)
    rest = text[heads[0].end():]
    head = rest[:rest.index('\n{')]
    m = re.search(r'\brequires\b(.*?)(?:\bensures\b|$)', head, re.S)
    assert m, ('maintained caller without requires', name)
    return conjuncts_of(compact(m.group(1)))


def conjuncts_of(text):
    """The top-level comma-separated conjuncts of a compacted requires clause."""
    parts, depth, current = [], 0, ''
    for c in text:
        if c == ',' and depth == 0:
            parts.append(current)
            current = ''
            continue
        depth += (c in '([{') - (c in ')]}')
        current += c
    parts.append(current)
    return [p for p in parts if p]


def split(root, name, row):
    """The exact split of rule A (2), and of rule C (2'); returns the local conjuncts."""
    conjuncts = requires(root, name, row.get('model', MODEL))
    if row['owner_words'] is None:
        if row['local'] is not CALLERS and not row.get('kernel'):
            # Every conjunct is a listed local fact with its own discharge.
            assert sorted(conjuncts) == sorted(row['local']) and len(set(conjuncts)) == len(conjuncts), \
                ('requires has an undischarged or missing local fact', name, conjuncts, sorted(row['local']))
        return conjuncts
    owner = conjuncts_of(compact(row.get('invariant', INVARIANT).format(**row['owner_words'])))
    storage = compact(STORAGE.format(**row['owner_words']))
    # Each conjunct of the owner invariant occurs exactly once (in any order).
    assert all(conjuncts.count(c) == 1 for c in owner), ('requires does not have the owner invariant', name, conjuncts)
    rest = [c for c in conjuncts if c not in owner]
    if row.get('storage', True):
        assert conjuncts[len(owner):len(owner) + 1] == [storage], \
            ('requires has no paired storage after the owner invariant', name, conjuncts)
    if row.get('storage', True):
        rest.remove(storage)
    assert storage not in rest, ('requires repeats the paired storage', name, conjuncts)
    trust = row.get('trust', {})
    for text, item in trust.items():
        assert item in ADMITTED_TRUST, ('trust conjunct of an item rule C does not admit', name, text, item)
    listed = [c for c in rest if c in trust]
    assert sorted(listed) == sorted(trust) and len(set(listed)) == len(listed), \
        ('requires has a missing or repeated trust conjunct', name, listed, sorted(trust))
    local = [c for c in rest if c not in trust]
    assert sorted(local) == sorted(row['local']) and len(set(local)) == len(local), \
        ('requires has an undischarged or missing local fact', name, local, sorted(row['local']))
    return local


def skip_generics(text):
    """`text` without a leading balanced `<...>`."""
    stripped = text.lstrip()
    if not stripped.startswith('<'):
        return stripped
    depth = 0
    for i, c in enumerate(stripped):
        depth += (c == '<') - (c == '>')
        if depth == 0:
            return stripped[i + 1:]
    return stripped


def functions(text):
    """(name, body start, body end, impl type) of every fn of a product file."""
    impls = []
    for m in re.finditer(r'\bimpl\b[^{;]*\{', text):
        header = skip_generics(m.group(0)[4:])
        target = header.split(' for ')[-1] if ' for ' in header else header
        name = re.match(r'\s*([A-Za-z_]\w*)', target)
        from owner_closure import block
        inner = block(text, m.start())
        impls.append((m.end(), m.end() + len(inner), name.group(1) if name else ''))
    found = []
    for m in re.finditer(r'\bfn\s+(\w+)', text):
        try:
            start = text.index('{', m.end())
            if ';' in text[m.end():start]:
                continue
            from owner_closure import block
            inner = block(text, m.end())
        except ValueError:
            continue
        found.append((m.group(1), start, start + len(inner) + 2, m.start()))
    return found, impls


def call_table(root):
    """The product calls of each heap function, read from the files."""
    from owner_closure import strip_comments
    table = {}
    for f in FILES:
        text = strip_comments((Path(root) / f).read_text())
        fns, impls = functions(text)
        for callee, (where, pattern) in FUNCTIONS.items():
            if where and where != f:
                continue
            for m in re.finditer(pattern, text):
                chain = tuple(n for n, s, e, h in sorted(fns, key=lambda x: x[1]) if s <= m.start() < e)
                inner = [i for i in impls if i[0] <= m.start() < i[1]]
                impl = max(inner, key=lambda i: i[0])[2] if inner else ''
                if f == CORE and impl == 'Hole':
                    impl = ''
                key = (f, impl if f == HEAP else '', chain)
                table.setdefault(callee, {})
                table[callee][key] = table[callee].get(key, 0) + 1
    return table


def reaches(callers, start, target, seen=()):
    """The maintained call graph (heap_callers.CALLERS) reaches `target` from `start`."""
    if start == target:
        return True
    for call in callers.get(start, ()):
        name = call.split('(')[0]
        if name in callers and name not in seen and reaches(callers, name, target, seen + (start,)):
            return True
    return False


def check_kani(root, discharge, closed, groups):
    import owner_closure
    from owner_closure import admissible, strip_comments
    name = discharge['harness']
    assert name in groups, ('discharge harness not in a group the certificate runs', name)
    uses = set()
    reason = admissible(Path(root), name, 'lend', {}, uses=uses)
    assert reason is None, ('discharge harness not admissible', name, reason)
    assert uses <= closed, ('discharge harness assumes an owner that is not closed', name, uses)
    proof = discharge.get('proof', PROOF)
    text = strip_comments((Path(root) / proof).read_text())
    short = name.rsplit('::', 1)[1]
    # The stub attributes of the harness: the row callee, then exactly the listed storage stubs.
    head = re.search(r'#\[kani::proof\]\s*((?:#\[kani::stub\([^\]]*\)\]\s*)+)fn\s+' + short + r'\(', text)
    stubs = [compact(s) for s in re.findall(r'#\[kani::stub\(([^\]]*)\)\]', head.group(1))] if head else []
    assert stubs == [discharge['target'] + ',' + discharge['stub']] + list(discharge.get('storage_stubs', ())), \
        ('discharge harness does not stub the row callee', name)
    stub = re.search(r'(?:unsafe\s+)?fn\s+' + discharge['stub'] + r'\b', text)
    assert stub and compact(owner_closure.block(text, stub.end())) == discharge['body'], \
        ('precondition stub changed', discharge['stub'])
    bodies = owner_closure.functions(root, proof)
    harness = compact(bodies[short][0][0])
    reached = harness + ''.join(compact(b[0]) for n, rows in bodies.items() if n + '(' in harness for b in rows)
    for call in discharge['runs']:
        assert call.replace(' ', '') in reached, ('discharge harness does not run the product function', name, call)


def check(root=ROOT, closure=None, rows=(), verified=None, groups=None):
    """Accept the contracts of CONTRACTS or fail; returns contract -> instantiations."""
    import heap_callers
    import verify_binary_heap
    from owner_closure import harness_groups
    import hashlib
    root = Path(root)
    assert closure is not None, ('instantiated-kani+local owner is not closed', 'no closure report')
    closed = {o for o, r in closure.items() if r.get('closed')}
    check_scratch(root)
    check_vec(root)
    check_deque(root)
    phases = {f: hashlib.sha256((root / f).read_bytes()).hexdigest() for f in verify_binary_heap.FILES}
    assert phases == verify_binary_heap.REVIEWED, 'heap files changed: the call table needs review'
    verify_binary_heap.correspondence(root)
    assert call_table(root) == CALLS, ('heap call table changed', call_table(root))
    heap = {n for n, row in CONTRACTS.items() if row.get('area', 'heap') == 'heap'}
    assert heap | set(LEFT) == {n for n in verify_binary_heap_contracts()}, 'heap contract list changed'
    groups = harness_groups() if groups is None else groups
    accepted = {}

    def accept(name, stack=()):
        if name in accepted:
            return accepted[name]
        assert name not in stack, ('cyclic discharge', stack + (name,))
        row = CONTRACTS.get(name) or ENTRIES.get(name)
        assert row is not None, ('maintained caller is not accepted under rule A', name)
        if verified is not None:
            assert name in verified, ('maintained caller is not verified', name)
        for owner in owners(row):
            assert closure.get(owner, {}).get('closed') is True, ('instantiated-kani+local owner is not closed', name, owner)
        local = split(root, name, row)
        if row.get('compaction'):
            accept(check_compaction(root, name, verified), stack + (name,))
        elif row.get('heap_kernel'):
            table = deque_call_table(root, HEAP_SET_LEN['pattern'], (HEAP, CORE, HEAP_ITER))
            pinned = {site: count for site, (count, _) in HEAP_SET_LEN['calls'].items()}
            assert table == pinned, ('heap set_len call table changed', table)
            for site, (_, caller) in HEAP_SET_LEN['calls'].items():
                assert reaches(heap_callers.CALLERS, caller, name) and caller != name, \
                    ('maintained caller does not reach the contract', caller, name)
                if caller in HEAP_NO_PREMISE:
                    check_no_premise(root, caller)
                    continue
                assert caller in CONTRACTS and any(site == r[:3] for r in CONTRACTS[caller]['rows']) \
                    or caller == 'heap_pop_caller' and site == (CORE, '', 'pop_nonempty'), \
                    ('heap set_len call outside the rows of its maintained caller', site, caller)
                accept(caller, stack + (name,))
        elif row.get('kernel'):
            import deque_callers
            table = deque_call_table(root, DEQUE_KERNELS[name]['pattern'])
            pinned = {site: count for site, (count, _) in DEQUE_KERNELS[name]['calls'].items()}
            assert table == pinned, ('deque call table changed', name, table)
            for site, (_, caller) in DEQUE_KERNELS[name]['calls'].items():
                assert any(site[:3] == (f, impl, fn) for f, impl, fn, _ in CONTRACTS[caller]['rows']), \
                    ('deque kernel call outside the rows of its maintained caller', name, site, caller)
                assert reaches(deque_callers.CALLERS, caller, name) and caller != name, \
                    ('maintained caller does not reach the contract', caller, name)
                accept(caller, stack + (name,))
        elif row['local'] is CALLERS:
            products = row['product'] if isinstance(row['product'], tuple) else (row['product'],)
            for product in products:
                callers = CALLS[product]
                assert callers, ('no product caller', name)
                for site in callers:
                    caller, key = MAINTAINED[site]
                    assert key in heap_callers.BODIES, ('caller body is not pinned', caller, key)
                    assert reaches(heap_callers.CALLERS, caller, name) and caller != name, \
                        ('maintained caller does not reach the contract', caller, name)
                    accept(caller, stack + (name,))
        else:
            for fact in local:
                discharge = row['local'][fact]
                if discharge['kind'] == 'heap-guard':
                    check_heap_guard(root, name, fact, discharge, closed, groups)
                    accept(HEAP_GUARDS[discharge['guard']]['constructor'][0], stack + (name,))
                    continue
                if discharge['kind'] == 'reservation':
                    check_reservation(root, discharge, closed, groups)
                    continue
                if discharge['kind'] == 'guard':
                    check_guard(root, name, fact)
                    check_guard_kani(root, name, closed, groups)
                    accept(GUARD_CONSTRUCTOR[0], stack + (name,))
                    continue
                assert discharge['kind'] == 'kani', ('unknown discharge', name, fact)
                check_kani(root, discharge, closed, groups)
        accepted[name] = instantiations(row)
        return accepted[name]
    for name in CONTRACTS:
        accept(name)
    for site, contract in rows:
        if contract not in CONTRACTS:
            continue
        context = re.sub(r'\s+', '', site.get('context', '')).split('<')[0]
        expression = compact(site.get('expression', ''))
        ok = any(site.get('file') == f and context == impl and site.get('function') == fn
                 and (call is None or call in expression) for f, impl, fn, call in CONTRACTS[contract]['rows'])
        assert ok, ('instantiated-kani+local row outside its pinned functions', contract, site)
    return {name: accepted[name] for name in CONTRACTS}


def basis(name):
    """The guard induction for a guard caller and for a helper discharged through
    one; rule C for a contract with trust conjuncts; else rule A."""
    row = CONTRACTS[name]
    if row.get('guard') or row.get('kernel'):
        return GUARD_BASIS
    return TRUST_BASIS if row.get('trust') else BASIS


def check_no_premise(root, name):
    """A requires-free maintained caller of the heap model, recorded as no-premise."""
    import premise_status
    text = (Path(root) / MODEL).read_text()
    rest = text[text.index('\nfn ' + name + '('):]
    assert 'requires' not in rest[:rest.index('\n{')], ('no-premise heap caller has a requires clause', name)
    assert premise_status.premise(name)['basis'] == 'no-premise', ('heap caller is not recorded as no-premise', name)


def check_heap_guard(root, name, fact, discharge, closed, groups):
    """Guard induction for one heap guard caller: the pinned guard predicate; the
    constructor entry ensures it and a word-changing caller ensures it again; the
    writer set of the guard words in the hash-pinned product file; and the Kani
    proof of the product guard (harnesses run by the certificate, admissible, on a
    closed owner, with pinned assertions and product-defect controls)."""
    import verify_source
    from owner_closure import admissible, strip_comments
    root = Path(root)
    guard = HEAP_GUARDS[discharge['guard']]
    model = (root / MODEL).read_text()
    head, pinned = guard['spec']
    assert model.count(head) == 1, ('guard invariant definition missing or duplicated', head)
    start = model.index(head)
    assert compact(model[start:model.index('\n}\n', start)]) == pinned, ('guard invariant definition changed', head)

    def header(caller):
        rest = model[model.index('\nfn ' + caller + '('):]
        return compact(rest[:rest.index('\n{')])
    entry, ensured = guard['constructor']
    assert ensured in header(entry).split('ensures', 1)[-1], ('guard constructor does not ensure the invariant', name)
    if discharge['preserved']:
        assert discharge['preserved'] in header(name).split('ensures', 1)[-1], ('guard caller does not preserve the invariant', name)
    source = compact(strip_comments((root / guard['file']).read_text()))
    for label, (pattern, count) in guard['writers'].items():
        assert len(re.findall(pattern, source)) == count, ('guard writer set changed', label, len(re.findall(pattern, source)))
    pattern, expected = guard['methods']
    methods = {}
    for method in re.findall(pattern, source):
        methods[method] = methods.get(method, 0) + 1
    assert methods == expected, ('guard word uses changed', methods)
    proof = compact(strip_comments((root / guard['proof']).read_text()))
    ihead, ipinned = guard['invariant']
    assert proof.count(compact(ihead)) == 1 and ipinned in proof, ('Kani guard invariant changed', name)
    controls = {row[0]: row[5] for row in verify_source.CONTROLS}
    for harness, (assertions, defects) in guard['harnesses'].items():
        assert harness in groups, ('guard harness not in a group the certificate runs', harness)
        uses = set()
        reason = admissible(root, harness, 'lend', {}, uses=uses)
        assert reason is None, ('guard harness not admissible', harness, reason)
        assert uses <= closed, ('guard harness assumes an owner that is not closed', harness, uses)
        for text in assertions:
            assert proof.count(text) == 1, ('guard harness assertion changed', harness, text)
        for control in defects:
            assert controls.get(control) == harness, ('guard harness without its product defect control', harness, control)


def deque_call_table(root, pattern, files=None):
    """(file, impl, function) -> number of product calls matching `pattern` in the deque files."""
    from owner_closure import strip_comments
    table = {}
    for f in files or (DEQUE, DEQUE_EDIT, DEQUE_ITER, DEQUE_TRAITS):
        text = strip_comments((Path(root) / f).read_text())
        fns, impls = functions(text)
        # Only impl items (at the start of a line), not `impl Trait` in argument position.
        items = {m.end() for m in re.finditer(r'(?m)^[ \t]*(?:unsafe[ \t]+)?impl\b[^{;]*\{', text)}
        impls = [i for i in impls if i[0] in items]
        for m in re.finditer(pattern, text):
            inside = [x for x in fns if x[1] <= m.start() < x[2]]
            inner = [i for i in impls if i[0] <= m.start() < i[1]]
            key = (f, max(inner, key=lambda i: i[0])[2] if inner else '', max(inside, key=lambda x: x[1])[0] if inside else '')
            table[key] = table.get(key, 0) + 1
    return table


def check_reservation(root, discharge, closed, groups):
    """The reservation harness is run by the certificate, admissible and on a closed
    owner; the pinned reservation idiom is in the pinned product body, and the
    harness has the same idiom followed by the pinned assertion."""
    import deque_callers
    from owner_closure import admissible, strip_comments
    name = discharge['harness']
    assert name in groups, ('discharge harness not in a group the certificate runs', name)
    uses = set()
    reason = admissible(Path(root), name, 'lend', {}, uses=uses)
    assert reason is None, ('discharge harness not admissible', name, reason)
    assert uses <= closed, ('discharge harness assumes an owner that is not closed', name, uses)
    assert discharge['idiom'] in deque_callers.BODIES.get(discharge['body'], ''), \
        ('reservation idiom is not in the pinned product body', discharge['body'])
    proof = compact(strip_comments((Path(root) / DEQUE_PROOF).read_text()))
    assert proof.count(discharge['runs'] + discharge['assertion']) == 1, \
        ('reservation harness does not assert the fact after the idiom', discharge['body'])


def check_guard_kani(root, name, closed, groups):
    """The Kani proof of the product guard for one guard caller: its harnesses are
    run by the certificate, admissible (the guard from the pinned fixture, no
    other assumption) and on a closed owner; the pair invariant and the harness
    assertions are the pinned texts; each harness has its product defect controls."""
    import verify_source
    from owner_closure import admissible, strip_comments
    proof = compact(strip_comments((Path(root) / GUARD_PROOF).read_text()))
    head, pinned = GUARD_KANI_INVARIANT
    assert proof.count(compact(head)) == 1 and pinned in proof, ('Kani guard invariant changed', name)
    controls = {row[0]: row[5] for row in verify_source.CONTROLS}
    for short in GUARD_NEEDS[name]:
        harness = GUARD_H + short
        assert harness in groups, ('guard harness not in a group the certificate runs', harness)
        uses = set()
        reason = admissible(Path(root), harness, 'lend', {}, uses=uses)
        assert reason is None, ('guard harness not admissible', harness, reason)
        assert uses <= closed, ('guard harness assumes an owner that is not closed', harness, uses)
        assertions, defects = GUARD_HARNESSES[short]
        for text in assertions:
            assert proof.count(text) == 1, ('guard harness assertion changed', harness, text)
        for control in defects:
            assert controls.get(control) == harness, ('guard harness without its product defect control', harness, control)


def check_guard(root, name, fact):
    """Guard induction for one Drain caller: the pinned guard predicate; the
    constructor caller ensures it and a caller that changes the span ensures it
    again; the writer set of the guard words in the hash-pinned iter.rs."""
    from owner_closure import strip_comments
    root = Path(root)
    model = (root / DEQUE_MODEL).read_text()
    head, pinned = GUARD_SPEC
    assert model.count(head) == 1, ('guard invariant definition missing or duplicated', head)
    start = model.index(head)
    assert compact(model[start:model.index('\n}\n', start)]) == pinned, ('guard invariant definition changed', head)

    def clause(caller, word):
        rest = model[model.index('\nfn ' + caller + '('):]
        header = compact(rest[:rest.index('\n{')])
        return header.split(word, 1)[1] if word in header else ''
    assert GUARD_CONSTRUCTOR[1] in clause(GUARD_CONSTRUCTOR[0], 'ensures'), ('guard constructor does not ensure the invariant', name)
    signature = compact(model[model.index('\nfn ' + name + '('):].split('->', 1)[0].split('requires', 1)[0])
    if 'span:&mut' in signature:
        assert fact.endswith('*old(span))') and GUARD_PRESERVED in clause(name, 'ensures'), \
            ('guard caller does not preserve the invariant', name)
    else:
        assert fact.endswith(',span)') and 'span:crate::span::Span' in signature, ('guard caller signature changed', name)
    source = compact(strip_comments((root / DEQUE_ITER).read_text()))
    for label, (pattern, count) in GUARD_WRITERS.items():
        assert len(re.findall(pattern, source)) == count, ('guard writer set changed', label, len(re.findall(pattern, source)))
    methods = {}
    for method in re.findall(r'\.span\.(\w+)\(', source):
        methods[method] = methods.get(method, 0) + 1
    assert methods == GUARD_SPAN_METHODS, ('guard span uses changed', methods)


def owners(row):
    """The closure owners a contract rests on: its owner and its wrapper, if any."""
    if row.get('owners'):
        return tuple(row['owners'])
    owner = row.get('owner', 'Vec')
    wrapper = row.get('wrapper', 'BinaryHeap' if owner == 'Vec' else None)
    return (owner,) + ((wrapper,) if wrapper else ())


def instantiations(row):
    if row.get('area') == 'vec':
        return [VEC_INSTANTIATIONS]
    if row.get('compaction'):
        return ['every word for the direct-source caller compact_one (target vec-compaction); T = () for '
                'VecDeque::try_retain_mut through deque_retain_caller on the VecDeque owner closed jointly with Vec']
    if row.get('owner') == 'VecDeque':
        return ['T = () (zero-sized element, where head is 0 and the pointer is dangling) for every VecDeque '
                'constructor and write, jointly with Vec (scripts/owner_closure.py); 15 head stores are not executed '
                'at T = () and have no sized harness',
                'T = u8, u64, [u64; 200] and a 64-aligned 64-byte type for the capacity constructors from an empty '
                'owner, with the storage functions stubbed'] + (
            ['the reservation facts by ' + RESERVATION + ' at T = () (Unmetered; LengthLimit of every word and Unlimited)']
            if any(d.get('kind') == 'reservation' for d in row['local'].values()) or row.get('kernel') else []) + (
            ['the Drain guard invariant on the product guard by actual-Rust Kani harnesses (' + GUARD_H + '*) from every '
             'guard state at T = () (Unmetered; LengthLimit of every word and Unlimited), and by induction over the '
             'maintained callers (Verus, every word); writer set pinned in src/deque/iter.rs']
            if row.get('guard') or row.get('kernel') else [])
    if row.get('owner') == 'Scratch':
        return ['T = () (zero-sized element) over a dangling slice of every length for every Scratch constructor and '
                'write, except the loop store of try_resize_with_init, which is closed by rule D (guarded-store, '
                'scripts/guarded_store.py)']
    if row.get('wrapper') == 'ScratchBuf':
        return ['T = () (zero-sized element) for every ScratchBuf constructor; the Vec closure instantiations']
    return ['T = () (zero-sized element) for every heap method; the Vec closure instantiations']


def check_scratch(root):
    """The scratch files are the reviewed ones, their pinned bodies match, each
    split contract is the maintained caller of its site, and the rule B
    definitions of the scratch model are the heap model's text."""
    import hashlib
    import scratch_callers
    import verify_scratch_slice
    root = Path(root)
    phases = {f: hashlib.sha256((root / f).read_bytes()).hexdigest() for f in verify_scratch_slice.FILES}
    assert phases == verify_scratch_slice.REVIEWED, 'scratch files changed: the bindings need review'
    verify_scratch_slice.correspondence(root)
    for name, row in CONTRACTS.items():
        if row.get('area') != 'scratch':
            continue
        for f, impl, fn, _ in row['rows']:
            assert scratch_callers.SITES.get((f.split('/')[-1], fn)) == name, ('scratch site not bound to', name, fn)
    heap, scratch = ((root / f).read_text() for f in (MODEL, SCRATCH_MODEL))
    for head in PAIRING:
        def definition(text):
            assert text.count(head) == 1, ('rule B definition missing or duplicated', head)
            start = text.index(head)
            return compact(text[start:text.index('\n}\n', start)])
        assert definition(heap) == definition(scratch), ('rule B definition differs from the heap model', head)


def vec_call_table(root):
    """The product calls of the stubbed Vec callees, read from every non-proof file of the module `vec`."""
    from owner_closure import strip_comments
    root = Path(root)
    files = [VEC] + sorted(str(p.relative_to(root)) for p in (root / 'src/vec').glob('*.rs') if not p.name.endswith('proofs.rs'))
    table = {callee: {} for callee in VEC_FUNCTIONS}
    for f in files:
        text = strip_comments((root / f).read_text())
        fns, _ = functions(text)
        for callee, pattern in VEC_FUNCTIONS.items():
            for m in re.finditer(pattern, text):
                inside = [n for n, s, e, h in sorted(fns, key=lambda x: x[1]) if s <= m.start() < e]
                key = (f, inside[-1] if inside else '')
                table[callee][key] = table[callee].get(key, 0) + 1
    return table


def check_vec(root):
    """The Vec callees a discharge harness stubs are called only where the pinned table says, the
    harness enters each through every calling function, and the stubbed paths are the callee paths."""
    assert vec_call_table(root) == VEC_CALLS, ('Vec call table changed', vec_call_table(root))
    for name, row in CONTRACTS.items():
        if row.get('area') != 'vec':
            continue
        product = row['product']
        assert product in VEC_FUNCTIONS and VEC_CALLS[product], ('no product caller', name)
        discharges = list(row['local'].values())
        assert len({d['harness'] for d in discharges}) == 1 and all(d == discharges[0] for d in discharges), \
            ('one harness stubs the callee of a Vec contract', name)
        discharge = discharges[0]
        assert discharge['target'].rsplit('::', 1)[1] == product, ('the stub does not replace the product callee', name)
        for entry in VEC_ENTRIES[product]:
            assert any(run.startswith('owner.' + entry + '(') for run in discharge['runs']), \
                ('discharge harness does not enter the callee through', name, entry)
        # Every function that calls the callee is an entry, or is entered through all of its own callers.
        for _, caller in VEC_CALLS[product]:
            entered = caller in VEC_ENTRIES[product] or (
                caller in VEC_CALLS and all(c in VEC_ENTRIES[product] for _, c in VEC_CALLS[caller]))
            assert entered, ('a caller of the stubbed callee is not run by the harness', name, caller)
def check_deque(root):
    """The deque files are the reviewed ones and their pinned bodies match; each
    entry contract is the maintained caller bound to its sites and every body it
    models is pinned; the rule B definitions of the deque model are the heap
    model's text; the head conjunct and the lemma are the pinned texts, and the
    head conjunct is the one of the Kani closure invariant."""
    import hashlib
    import deque_callers
    import owner_closure
    import verify_deque
    root = Path(root)
    phases = {f: hashlib.sha256((root / f).read_bytes()).hexdigest() for f in verify_deque.FILES}
    assert phases == verify_deque.REVIEWED, 'deque files changed: the bindings need review'
    verify_deque.correspondence(root)
    bound = set(deque_callers.SITES.values())
    every = {**DEQUE_ENTRIES, **{n: r[:2] for n, r in DEQUE_GROWTH.items()}, **{n: r[:2] for n, r in DEQUE_GUARDS.items()},
             **{n: (r['rows'], r['bodies']) for n, r in DEQUE_KERNELS.items()}}
    listed = set(every) | set(DEQUE_LEFT) | set(DEQUE_NO_PREMISE) | set(DEQUE_TRUSTED)
    assert listed == bound and not set(every) & set(DEQUE_LEFT), ('deque contract list changed', sorted(bound ^ listed))
    deque_text = (root / DEQUE_MODEL).read_text()
    for name in DEQUE_NO_PREMISE:
        head = deque_text[deque_text.index('\nfn ' + name + '('):]
        assert 'requires' not in head[:head.index('\n{')], ('no-premise deque caller has a requires clause', name)
    for name, (rows, bodies) in every.items():
        sites = {(f.split('/')[-1], fn, impl) for f, impl, fn in rows}
        actual = {(f, fn, impl) for (f, fn, impl), caller in deque_callers.SITES.items() if caller == name}
        assert {(f, fn, None if (f, fn, None) in deque_callers.SITES else impl) for f, fn, impl in sites} == actual, \
            ('deque site not bound to', name, sorted(map(str, actual)))
        for key in bodies:
            assert key in deque_callers.BODIES, ('deque entry body is not pinned', name, key)
        assert {fn for _, _, fn in rows} <= {re.search(r'fn (\w+)', head).group(1) for _, _, head in bodies} | {'drop'}, \
            ('deque entry row without a pinned body', name)
    heap, deque = ((root / f).read_text() for f in (MODEL, DEQUE_MODEL))
    for head in PAIRING:
        def definition(text):
            assert text.count(head) == 1, ('rule B definition missing or duplicated', head)
            start = text.index(head)
            return compact(text[start:text.index('\n}\n', start)])
        assert definition(heap) == definition(deque), ('rule B definition differs from the heap model', head)
    for head, pinned in (DEQUE_HEAD, DEQUE_LEMMA):
        assert deque.count(head) == 1, ('deque invariant definition missing or duplicated', head)
        start = deque.index(head)
        assert compact(deque[start:deque.index('\n}\n', start)]) == pinned, ('deque invariant definition changed', head)
    assert DEQUE_HEAD_KANI in owner_closure.OWNERS['VecDeque']['invariant'][1], \
        'the Kani closure invariant of VecDeque no longer has the head conjunct'


def verify_binary_heap_contracts():
    """The 13 heap contracts of premise_status (its stated heap entry)."""
    return ('heap_descend_caller', 'heap_element_caller', 'heap_move_caller', 'heap_peek_caller',
            'heap_peek_drop_caller', 'heap_pop_caller', 'heap_push_caller', 'heap_rebuild_caller',
            'heap_rebuild_tail_caller', 'heap_restore_caller', 'heap_sift_bottom_caller',
            'heap_sift_up_caller', 'heap_sorted_caller')
