#!/usr/bin/env python3
"""Checker of the basis pinned-ownership-induction for the Box and Vec owners.

Issue #16, unit 2 (docs/premise-proofs.md, rule "Pinned ownership induction",
revised by the owner on 2026-11-30, third and fourth sets). It uses the
mechanism of the instantiated-kani owner closure (scripts/owner_closure.py):
the scanner inventory of scripts/caller_bindings.py gives every product site
that writes a ledger word (condition (a)) or a charge field of a Box owner
or of the Vec owner (condition (b); the Vec step of 2026-12-01); each charge site is mapped in the pinned table SITES to the
actual-Rust Kani harnesses that run it, or to `open`/`excluded` with a
reason. An owner is closed only when every one of its sites is mapped to
harnesses. It fails (AssertionError) when a site has no entry, an entry
names no site, a pinned body or harness changed, a harness or a proof
function assumes anything, or a ledger word is written outside the pinned
verified functions.

What a row gets (premise_status.charge_basis): a row of one of the four
credit contracts in a function of CHARGE_ROWS. A `create` function charges
and sets the owner in the same function; it needs its harnesses verified. A
`consume` function uses the charge of an owner that existed before the call;
it needs, in addition, that owner closed. Every row needs the direct Verus
targets local-budget and concurrent-budget (the ledger sum), the
instantiated-kani@method harnesses and control of the real-build LedgerCell,
policy determinism (scripts/policy_spec.py) and the Kani body-mutation
controls of CONTROLS, all in the certificate's verified set.

Limits (stated with the rows): the inventory reads pinned source text through
the scanner's channels, not MIR; the harnesses cover the listed
instantiations only. The projection tools/memory-proof/owner-credit.verus.rs
is not used.
"""
import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

PROOFS = 'src/boxed/charge_proofs.rs'
HARNESS_MODULE = 'boxed::charge_proofs'
# The Vec step (2026-12-01): its harnesses are in a cfg(kani) module of src/vec.rs.
VEC_PROOFS = 'src/vec/charge_proofs.rs'
VEC_MODULE = 'vec::charge_proofs'
CONTRACTS = ('allocation_credit', 'reallocation_credit', 'released_credit', 'transferred_credit')
# The owners and the fields that name their charge.
OWNERS = {
    'Box': ('ptr', 'policy'),
    'Buffer': ('ptr', 'layout', 'policy'),
    'IntoIter': ('ptr', 'layout', 'policy'),
    'AllocationGuard': ('0', '1', '2'),
    'CallRelease': ('policy', 'bytes'),
    # The Vec step: the Vec owner and the release guard local to its Drop body.
    'Vec': ('ptr', 'cap', 'policy'),
    'Allocation': ('0', '1', '2'),
    # Step 6: the VecDeque owner and the release guard local to its Drop body
    # (also named `Allocation` in the source; keyed here as DequeAllocation).
    'VecDeque': ('ptr', 'cap', 'policy'),
    'DequeAllocation': ('0', '1', '2'),
}
VEC_OWNERS = ('Vec', 'Allocation')
DEQUE_OWNERS = ('VecDeque', 'DequeAllocation')
# Private fields: only the boxed module (src/boxed.rs, src/boxed/**) can name
# the Box owners' fields, only the vec module (src/vec.rs, src/vec/**) the Vec
# fields, and the Drop-local `Allocation` struct is visible only inside
# `Vec::drop` (compiler item: private-field and item visibility).


def boxed_file(file):
    return file == 'src/boxed.rs' or file.startswith('src/boxed/')


def vec_file(file):
    return file == 'src/vec.rs' or file.startswith('src/vec/')


def deque_file(file):
    return file == 'src/deque.rs' or file.startswith('src/deque/')


# Public unsafe constructors of a Box other than from_raw_parts; a library call
# of one is a site of its own.
UNSAFE_BOX_FNS = ('from_utf8_unchecked', 'from_bytes_unchecked', 'from_raw', 'assume_init')
# Exported or internal macros whose bodies name a Box owner constructor.
MACROS = ('box_unsize', 'pin_box_unsize', 'downcast', 'error_downcast')

# (a) The writers of the local ledger words, from the inventory's protocol
# `set` calls: (impl, function) -> receiver. Creation: the MemoryBudget::new
# literal. Each listed function is verified on the product source (target
# local-budget) or is a Drop body pinned to its verified model.
LEDGER_SETS = sorted([
    ('MemoryBudget', 'reserve', 'self.available'),
    ('MemoryBudget', 'release', 'self.occupied'),
    ('MemoryBudget', 'release', 'self.available'),
    ('Reservation', 'commit', 'self.budget.occupied'),
    ('Reservation', 'drop', 'self.budget.available'),
    ('Reservation', 'drop_model', 'self.budget.available'),
])
LEDGER_CREATION = [('src/budget.rs', 'MemoryBudget', 'new', 'occupied'), ('src/budget.rs', 'MemoryBudget', 'new', 'available'),
                   ('src/budget/concurrent.rs', 'ConcurrentMemoryBudget', 'new', 'used'),
                   ('src/budget/concurrent.rs', 'ConcurrentMemoryBudget', 'new', 'used')]
LEDGER_WORDS = ('occupied', 'available', 'used')

H = HARNESS_MODULE + '::'
V = VEC_MODULE + '::'
# Step 6: the VecDeque harnesses are in a module of the cfg(kani) file
# src/deque/proofs.rs (src/deque.rs is pinned whole by scripts/verify_deque.py).
DEQUE_PROOFS = 'src/deque/charge_proofs.rs'
DEQUE_MODULE = 'deque::proofs::charge'
Q = DEQUE_MODULE + '::'
# Each proof file and the module path of its harnesses.
PROOF_FILES = {PROOFS: H, VEC_PROOFS: V, DEQUE_PROOFS: Q}


def qualify(name):
    """A harness name of CHARGE_ROWS with its module path (Box names are bare)."""
    return name if '::' in name else H + name


def h(*names):
    return dict(disposition='harness', harnesses=[qualify(n) for n in names])


def unrolled(*names):
    """A site harnessed only by UNROLLED_HARNESSES: the entry carries their basis."""
    return dict(h(*names), basis='; '.join(UNROLLED_HARNESSES[qualify(n)][1] for n in names))


def d(disposition, reason):
    return dict(disposition=disposition, reason=reason)


def out(reason, *names):
    """A site that only extracts a group owner's charge into an owner outside the
    group: harnessed by the harnesses of the extraction step itself, with the reason
    no group owner stays armed (course correction of 2026-12-01)."""
    return dict(h(*names), reason=reason)


# The joint induction group (course correction of 2026-12-01). Box, Vec and the
# owners built from them hand charges to one another (Box to Vec, Vec to Box, Box to
# IntoIter, guards and CallRelease), so a per-owner closure could never close any of
# them: each waited on another. The group closes as one induction: every site of
# every member is harness (verified) or trust.
# Buffer is kept outside the group (reported as a deviation from the instruction for
# the owner's decision): no Buffer site takes a charge from a group owner, so its own
# closure is a self-contained induction, and putting it in the group would return
# its three proved rows to stated with no proof gap. The group depends on it (the
# Box::from_raw_parts site in Buffer::finish takes the Buffer's charge), so a group
# member is closed only when Buffer is closed too (GROUP_DEPENDS).
GROUP = ('Box', 'IntoIter', 'AllocationGuard', 'CallRelease', 'Vec', 'Allocation', 'VecDeque', 'DequeAllocation')
GROUP_DEPENDS = ('Buffer',)


OPEN_BOX = 'consumes an existing Box, whose owner is not closed'
# Owner rule (2026-11-26 item (3), restated 2026-12-01): a site whose words
# come from the arguments of a public `unsafe fn` is the caller's promise, and
# it counts as trust only while that function's `# Safety` section states the
# charge requirement (TRUST_DOCS, checked on the source). A requirement the
# library made up is not put in the manual; it has to be proved instead.
def trust(doc):
    return dict(disposition='trust', doc=doc, reason='public unsafe caller promise, stated in the # Safety section')


# (file, public unsafe fn) -> the charge clause its `# Safety` section must state.
TRUST_DOCS = {
    ('src/boxed/owned.rs', 'from_raw_parts'): '`policy` must own the existing charge for the full allocation',
    ('src/boxed/owned.rs', 'from_raw'): 'without a budget charge',
    ('src/vec/ownership.rs', 'from_raw_parts'): 'The budget of `policy` must already hold a charge of exactly '
                                                '`capacity * size_of::<T>()` bytes',
    ('src/string/convert.rs', 'from_raw_parts'): 'All Vec::from_raw_parts allocation, initialized-prefix, limit and budget',
}
OPEN_UNSAFE_VALUE = ('the # Safety section covers value validity only; the charge comes from an input Box through '
                     'library code, so it is ours to prove and the Box owner is not closed')
OPEN_PRIVATE_UNSAFE = 'a private unsafe fn: library code moves the charge of an input Box, and the Box owner is not closed'
NEW = ('box_try_new_in_local', 'box_try_new_in_owned')
INIT = ('box_try_init_in_local',)
CLONE = ('box_try_clone_local',)
UNINIT = ('box_try_new_uninit_and_zeroed_in_local',)
STD = ('box_try_from_std_in_local',)
EMPTY = ('box_slice_empty_in_local',)
INIT_SLICE = ('box_slice_try_init_slice_in_local',)
COPY_SLICE = ('box_slice_try_copy_from_slice_in_local',)
UNINIT_SLICE = ('box_slice_try_new_uninit_and_zeroed_slice_in_local',)
STD_VEC = ('box_slice_try_from_std_vec_in_local',)
BUFFER = ('buffer_push_and_drop_local', 'buffer_push_and_finish_local', 'buffer_append_and_finish_local')
# The Vec harnesses (src/vec/charge_proofs.rs), fully qualified.
VEC_NEW = (V + 'vec_new_unmetered',)
VEC_EMPTY = (V + 'vec_new_in_local', V + 'vec_try_push_local')
VEC_STD = (V + 'vec_try_from_std_in_local', V + 'vec_try_from_std_in_owned')
VEC_RESIZE = (V + 'vec_reserve_and_shrink_local', V + 'vec_try_into_boxed_slice_local')
VEC_PUSH = (V + 'vec_try_push_local',)
VEC_REUSE = (V + 'vec_try_reuse_larger_buffer_local',)
VEC_CLONE_FROM = (V + 'vec_try_clone_from_equal_local', V + 'vec_try_clone_from_release_local', V + 'vec_try_clone_from_charge_local')
VEC_ITER_CLONE_FROM = (V + 'vec_into_iter_try_clone_from_release_local',)
VEC_RAW = (V + 'vec_raw_parts_local',)
VEC_INTO_STD = (V + 'vec_into_std_local',)
VEC_LEAK = (V + 'vec_leak_local',)
VEC_FLATTEN = (V + 'vec_try_into_flattened_local',)
VEC_BOXED = (V + 'vec_try_into_boxed_slice_local',)
VEC_DROP = (V + 'vec_new_in_local', V + 'vec_reserve_and_shrink_local', V + 'vec_try_push_local')
STRING = ('box_string_conversions_local',)
# Step 6: the VecDeque harnesses (src/deque/charge_proofs.rs), fully qualified.
DQ_NEW = (Q + 'deque_new_unmetered',)
DQ_EMPTY = (Q + 'deque_new_in_local',)
DQ_GROW = (Q + 'deque_new_in_local', Q + 'deque_grow_unwrapped_fixed', Q + 'deque_grow_wrapped_fixed',
           Q + 'deque_grow_wrapped_exact_fixed')
DQ_SHRINK = (Q + 'deque_shrink_fixed', Q + 'deque_shrink_wrapped_fixed', Q + 'deque_shrink_wrapped_back_fixed')
DQ_CLONE = (Q + 'deque_try_clone_fixed',)
DQ_ROUND = (Q + 'deque_vec_round_trip_fixed', Q + 'deque_vec_round_trip_wrapped_fixed')
DQ_STD = (Q + 'deque_try_from_std_in_local', Q + 'deque_try_from_std_in_owned')
DQ_FROM_VEC = DQ_ROUND + DQ_STD
DQ_INTO_VEC = DQ_ROUND
DQ_DROP = (Q + 'deque_new_in_local', Q + 'deque_grow_unwrapped_fixed', Q + 'deque_shrink_fixed')
DQ_EXCHANGE = (Q + 'deque_try_clone_from_exchange_fixed',)
UNSIZE = ('box_unsize_local',)
PIN_UNSIZE = ('box_pin_unsize_local',)
# Step 6 row bindings: the Pinned functions.
PINNED = ('box_pinned_local',)
PINNED_STD = ('box_pinned_unmetered_std',)
DOWNCAST = ('box_downcast_local',)
ERROR_DOWNCAST = ('box_error_downcast_local',)
# The text each harness of a macro site must reach (its own item, or a proof-file
# fn or macro it names, transitively), compacted: an expansion of that macro.
MACRO_TOKENS = {
    'box_unsize': ('box_unsize!(',),
    'pin_box_unsize': ('pin_box_unsize!(',),
    'downcast': ('dyncore::any::Any', '.downcast::<'),
    'error_downcast': ('dyncore::error::Error', '.downcast::<'),
}
# Step 5 (2026-12-01): the consuming Box functions.
INTO_INNER = ('box_into_inner_local',)
INTO_SLICE = ('box_into_boxed_slice_and_array_local',)
TAKE_WRITE = ('box_take_and_write_local',)
ASSUME = ('box_assume_init_local',)
LEAK = ('box_leak_local',)
UNMETERED_STD = ('box_unmetered_raw_and_std',)
INTO_ITER = ('box_slice_into_iter_local',)
STR = ('box_str_local',)
STR_STD = ('box_str_from_std_string_local',)
STR_CHARS = ('box_str_from_chars_local', 'box_str_from_two_chars_local')
STR_TEXTS = ('box_str_from_texts_local',)
C_STR = ('box_c_str_local',)
CLONE_FROM = ('box_try_clone_from_local',)
SLICE_CLONE_FROM = ('box_slice_try_clone_from_local',)
STR_CLONE_FROM = ('box_str_try_clone_from_local',)
C_STR_CLONE_FROM = ('box_c_str_try_clone_from_local',)
CALL = ('box_call_with_local',)
OS_STR = ('box_os_str_local',)
OS_STRING = ('box_os_string_and_path_buf_local',)
OS_CLONE_FROM = ('box_os_str_try_clone_from_local',)
PATH_CLONE_FROM = ('box_path_try_clone_from_local',)
VEC_FROM_BOX = (V + 'vec_from_boxed_slice_local',)
# Owner approval of 2026-12-08: the Box charge released by Strong::try_from_box_with.
STRONG_FROM_BOX = ('strong_rc_try_from_box_with_fixed', 'strong_rc_slice_try_from_box_with_fixed',
                   'strong_arc_try_from_box_with_fixed', 'strong_try_from_box_with_local')
# Harnesses that need the `std` feature (OsStr, Path); scripts/verify_budget_native.py
# runs them in a second Kani invocation with `--features std`.
STD_HARNESSES = tuple(H + x for x in OS_STR + OS_STRING + OS_CLONE_FROM + PATH_CLONE_FROM)
# Harnesses run without `--cfg jzap_loop_contracts` (owner approval of 2026-12-06,
# option (a)): in a third Kani invocation of scripts/verify_budget_native.py, with
# the product loops unrolled (no loop contract) and unwinding assertions on. Each
# is marked in its proof file by UNROLLED_MARK, which removes it from the build
# with the loop contracts; harness -> (unwind bound, basis). The basis is the
# exact instantiation text the site entry, the summary and the docs carry, so the
# harness is never presented as a run of the contract configuration.
UNROLLED_MARK = '#[cfg(not(jzap_loop_contracts))]'
UNROLLED_BASIS = ('unrolled without the loop contract, unwinding assertions on, unwind 8, length 1 / (0, 1), '
                  'fixed ledger (256, 0)')
UNROLLED_HARNESSES = {DQ_EXCHANGE[0]: (8, UNROLLED_BASIS)}
FROM_UTF8 = STR + STR_STD + STR_CHARS + STR_TEXTS
# Every harness that runs Box::into_raw_parts (its ptr::read of the policy).
INTO_RAW_PARTS = (STRING + INTO_INNER + INTO_SLICE + TAKE_WRITE + ASSUME + LEAK + UNMETERED_STD + INTO_ITER + FROM_UTF8 + C_STR
                  + CALL + VEC_FROM_BOX + OS_STR + OS_STRING)
# Harnesses that drop a live Box (Box::drop builds its AllocationGuard).
BOX_DROP = NEW + INTO_SLICE + TAKE_WRITE + ASSUME + CLONE_FROM + SLICE_CLONE_FROM

# (owner, kind, file, context, function, expression, occurrence) -> entry.
SITES = {
    # Box literals.
    ('Box', 'constructor', 'src/boxed.rs', 'Box', 'try_new_in', 'Self{ptr,policy,marker}', 1): h(*NEW),
    ('Box', 'constructor', 'src/boxed.rs', 'Box', 'try_init_in', 'Self{ptr,policy,marker}', 1): h(*INIT),
    ('Box', 'constructor', 'src/boxed.rs', 'Box', 'try_clone', 'Self{ptr,policy,marker}', 1): h(*CLONE),
    ('Box', 'constructor', 'src/boxed/owned.rs', 'Box', 'from_raw_parts', 'Self{ptr,policy,marker}', 1):
        trust(('src/boxed/owned.rs', 'from_raw_parts')),
    # Library calls of Box::from_raw_parts.
    ('Box', 'raw-call', 'src/boxed/owned.rs', 'Box', 'try_new_uninit_in', 'Box::from_raw_parts', 1): h(*UNINIT),
    ('Box', 'raw-call', 'src/boxed/owned.rs', 'Box', 'try_new_zeroed_in', 'Box::from_raw_parts', 1): h(*UNINIT),
    ('Box', 'raw-call', 'src/boxed/owned.rs', 'Box', 'try_from_std_in', 'Self::from_raw_parts', 1): h(*STD),
    ('Box', 'raw-call', 'src/boxed/slice.rs', 'Box', 'empty_in', 'Self::from_raw_parts', 1): h(*EMPTY),
    ('Box', 'raw-call', 'src/boxed/slice.rs', 'Box', 'try_init_slice_in', 'Self::from_raw_parts', 1): h(*INIT_SLICE),
    ('Box', 'raw-call', 'src/boxed/slice.rs', 'Box', 'try_copy_from_slice_in', 'Self::from_raw_parts', 1): h(*COPY_SLICE),
    ('Box', 'raw-call', 'src/boxed/slice.rs', 'Box', 'try_new_uninit_slice_in', 'Box::from_raw_parts', 1): h(*UNINIT_SLICE),
    ('Box', 'raw-call', 'src/boxed/slice.rs', 'Box', 'try_new_zeroed_slice_in', 'Box::from_raw_parts', 1): h(*UNINIT_SLICE),
    ('Box', 'raw-call', 'src/boxed/slice.rs', 'Box', 'try_from_std_vec_in', 'Self::from_raw_parts', 1): h(*STD_VEC),
    ('Box', 'raw-call', 'src/boxed/buffer.rs', 'Buffer', 'finish', 'Box::from_raw_parts', 1): h(*BUFFER[1:]),
    # Step 5: library calls of Box::from_raw_parts in the consuming functions;
    # each harness runs the function on a Box built by a harnessed constructor.
    **{('Box', 'raw-call', f, 'Box', fn, e, 1): h(*hs) for f, fn, e, hs in (
        ('src/boxed/owned.rs', 'into_boxed_slice', 'Box::from_raw_parts', INTO_SLICE),
        ('src/boxed/owned.rs', 'take', 'Box::from_raw_parts', TAKE_WRITE),
        ('src/boxed/owned.rs', 'write', 'Box::from_raw_parts', TAKE_WRITE),
        ('src/boxed/slice.rs', 'try_into_array', 'Box::from_raw_parts', INTO_SLICE),
        ('src/boxed/string.rs', 'into_bytes', 'Box::from_raw_parts', STR),
        ('src/boxed/foreign.rs', 'try_into_bytes_with_nul', 'Box::from_raw_parts', C_STR),
        ('src/boxed/foreign.rs', 'try_into_os_str', 'Box::from_raw_parts', OS_STR),
        ('src/boxed/foreign.rs', 'try_from_os_str', 'Self::from_raw_parts', OS_STR),
        ('src/boxed/foreign.rs', 'try_from_std_path_buf_in', 'Self::from_raw_parts', OS_STRING),
        # Value-validity unsafe functions: the charge comes from the input Box
        # through library code, so it is proved here, not trusted.
        ('src/boxed/owned.rs', 'assume_init', 'Box::from_raw_parts', ASSUME),
        ('src/boxed/slice.rs', 'assume_init', 'Box::from_raw_parts', ASSUME),
        ('src/boxed/string.rs', 'from_utf8_unchecked', 'Self::from_raw_parts', FROM_UTF8))},
    ('Box', 'raw-call', 'src/boxed/owned.rs', 'Box', 'from_raw', 'Self::from_raw_parts', 1): trust(('src/boxed/owned.rs', 'from_raw')),
    # The private from_bytes_unchecked: 1 is Box<CStr>, 2 is Box<OsStr> (std).
    ('Box', 'raw-call', 'src/boxed/foreign.rs', 'Box', 'from_bytes_unchecked', 'Self::from_raw_parts', 1): h(*C_STR),
    ('Box', 'raw-call', 'src/boxed/foreign.rs', 'Box', 'from_bytes_unchecked', 'Self::from_raw_parts', 2): h(*OS_STR, *OS_STRING),
    # Vec to Box inside the closure group (GROUP): the charge comes from a group Vec.
    ('Box', 'raw-call', 'src/vec/ownership.rs', 'Vec', 'try_into_boxed_slice', 'crate::boxed::Box::from_raw_parts', 1): h(*VEC_BOXED),
    # Whole-owner replacements (`*self = replacement`): the old owner is dropped.
    # foreign.rs: 1 is Box<CStr>, 2 is Box<OsStr>, 3 is Box<Path> (2 and 3 need std).
    **{('Box', 'write', f, 'Box', 'try_clone_from', '*self', n): h(*hs)
       for f, n, hs in (('src/boxed.rs', 1, CLONE_FROM), ('src/boxed/foreign.rs', 1, C_STR_CLONE_FROM),
                        ('src/boxed/foreign.rs', 2, OS_CLONE_FROM), ('src/boxed/foreign.rs', 3, PATH_CLONE_FROM),
                        ('src/boxed/slice.rs', 1, SLICE_CLONE_FROM), ('src/boxed/string.rs', 1, STR_CLONE_FROM))},
    # Extractions of a Box's charge (into_raw_parts).
    **{('Box', 'extract', f, c, fn, e, 1): h(*hs) for f, c, fn, e, hs in (
        ('src/boxed/owned.rs', 'Box', 'into_inner', 'Self::into_raw_parts', INTO_INNER),
        ('src/boxed/owned.rs', 'Box', 'into_boxed_slice', 'Self::into_raw_parts', INTO_SLICE),
        ('src/boxed/owned.rs', 'Box', 'take', 'Self::into_raw_parts', TAKE_WRITE),
        ('src/boxed/owned.rs', 'Box', 'write', 'Self::into_raw_parts', TAKE_WRITE),
        ('src/boxed/owned.rs', 'Box', 'into_raw', 'Self::into_raw_parts', UNMETERED_STD),
        ('src/boxed/owned.rs', 'Box', 'leak', 'Self::into_raw_parts', LEAK),
        ('src/boxed/owned.rs', 'Box', 'assume_init', 'Self::into_raw_parts', ASSUME),
        ('src/boxed/slice.rs', 'Box', 'assume_init', 'Self::into_raw_parts', ASSUME),
        ('src/boxed/slice.rs', 'Box', 'into_iter', 'Self::into_raw_parts', INTO_ITER),
        ('src/boxed/slice.rs', 'Box', 'into_std_vec', 'Self::into_raw_parts', UNMETERED_STD),
        ('src/boxed/slice.rs', 'Box', 'try_into_array', 'Self::into_raw_parts', INTO_SLICE),
        ('src/boxed/string.rs', 'Box', 'into_bytes', 'Self::into_raw_parts', STR),
        ('src/boxed/string.rs', 'Box', 'from_utf8_unchecked', 'Box::into_raw_parts', FROM_UTF8),
        ('src/boxed/foreign.rs', 'Box', 'try_into_bytes_with_nul', 'Self::into_raw_parts', C_STR),
        ('src/boxed/foreign.rs', 'Box', 'try_into_os_str', 'Self::into_raw_parts', OS_STR),
        ('src/boxed/foreign.rs', 'Box', 'try_from_os_str', 'Box::into_raw_parts', OS_STR),
        ('src/boxed/foreign.rs', 'Box', 'try_from_std_path_buf_in', 'Box::into_raw_parts', OS_STRING),
        # The Box's charge moves to the Vec (the Vec literal there stays open).
        ('src/vec/ownership.rs', 'Vec', 'from_boxed_slice', 'crate::boxed::Box::into_raw_parts', VEC_FROM_BOX),
        ('src/boxed/call.rs', '', 'call_with', 'Box::into_raw_parts', CALL))},
    # Extraction out of the group: into_raw_parts disarms the Box, then this function
    # releases its charge (storage::deallocate). Open until 2026-12-08: under Kani the
    # old ptr::eq check of control_from_value was always false; the approved metadata-word
    # check reaches the success branch (owner approval of 2026-12-08).
    ('Box', 'extract', 'src/shared/convert.rs', 'Strong', 'try_from_box_with', 'crate::boxed::Box::into_raw_parts', 1):
        h(*STRONG_FROM_BOX),
    ('Box', 'extract', 'src/boxed/foreign.rs', 'Box', 'from_bytes_unchecked', 'Box::into_raw_parts', 1): h(*C_STR),
    ('Box', 'extract', 'src/boxed/foreign.rs', 'Box', 'from_bytes_unchecked', 'Box::into_raw_parts', 2): h(*OS_STR, *OS_STRING),
    ('Box', 'extract', 'src/boxed/owned.rs', 'Box', 'into_raw_parts', 'ptr::read(&this.policy)', 1): h(*INTO_RAW_PARTS),
    # Buffer.
    ('Buffer', 'constructor', 'src/boxed/buffer.rs', 'Buffer', 'new', 'Self{ptr,len,cap,layout,policy}', 1): h(*BUFFER),
    ('Buffer', 'write', 'src/boxed/buffer.rs', 'Buffer', 'reserve', 'self.ptr', 1): h(*BUFFER),
    ('Buffer', 'write', 'src/boxed/buffer.rs', 'Buffer', 'reserve', 'self.layout', 1): h(*BUFFER),
    ('Buffer', 'write', 'src/boxed/buffer.rs', 'Buffer', 'finish', 'self.ptr', 1): h(*BUFFER[1:]),
    ('Buffer', 'write', 'src/boxed/buffer.rs', 'Buffer', 'finish', 'self.layout', 1): h(*BUFFER[1:]),
    ('Buffer', 'extract', 'src/boxed/buffer.rs', 'Buffer', 'finish', 'ptr::read(&owner.policy)', 1): h(*BUFFER[1:]),
    # IntoIter: built from an existing Box.
    ('IntoIter', 'constructor', 'src/boxed/slice.rs', 'Box', 'into_iter', 'IntoIter{ptr,span,layout,policy,marker}', 1): h(*INTO_ITER),
    # AllocationGuard constructions.
    ('AllocationGuard', 'constructor', 'src/boxed.rs', 'Box', 'try_init_in', 'AllocationGuard', 1): h(*INIT),
    ('AllocationGuard', 'constructor', 'src/boxed/slice.rs', 'Box', 'try_init_slice_in', 'AllocationGuard', 1): h(*INIT_SLICE),
    ('AllocationGuard', 'constructor', 'src/boxed/buffer.rs', 'Buffer', 'drop', 'AllocationGuard', 1): h(BUFFER[0]),
    ('AllocationGuard', 'constructor', 'src/boxed.rs', 'Box', 'drop', 'AllocationGuard', 1): h(*BOX_DROP),
    ('AllocationGuard', 'constructor', 'src/boxed/owned.rs', 'Box', 'into_inner', 'AllocationGuard', 1): h(*INTO_INNER),
    ('AllocationGuard', 'constructor', 'src/boxed/slice.rs', 'IntoIter', 'drop', 'AllocationGuard', 1): h(*INTO_ITER),
    # CallRelease: built and dropped only inside the safe library function call_with
    # (owner decisions of 2026-12-01: CallRelease::new removed, into_call_parts replaced).
    ('CallRelease', 'constructor', 'src/boxed/call.rs', '', 'call_with', 'CallRelease{policy,bytes}', 1): h(*CALL),
    # Calls of the other public unsafe Box constructors inside the library.
    ('Box', 'unsafe-call', 'src/boxed/string.rs', 'Box', 'empty_in', 'Self::from_utf8_unchecked', 1): h(*STR),
    ('Box', 'unsafe-call', 'src/boxed/string.rs', 'Box', 'try_from_str_in', 'Self::from_utf8_unchecked', 1): h(*STR),
    ('Box', 'unsafe-call', 'src/boxed/string.rs', 'Box', 'try_from_utf8', 'Self::from_utf8_unchecked', 1): h(*STR),
    ('Box', 'unsafe-call', 'src/boxed/string.rs', 'Box', 'try_from_std_string_in', 'Self::from_utf8_unchecked', 1): h(*STR_STD),
    ('Box', 'unsafe-call', 'src/boxed/text.rs', 'Box', 'try_from_fallible_chars_in', 'Self::from_utf8_unchecked', 1): h(*STR_CHARS),
    ('Box', 'unsafe-call', 'src/boxed/text.rs', 'Box', 'try_from_fallible_texts_in', 'Self::from_utf8_unchecked', 1): h(*STR_TEXTS),
    ('Box', 'unsafe-call', 'src/boxed/foreign.rs', 'Box', 'try_from_c_str_in', 'Self::from_bytes_unchecked', 1): h(*C_STR),
    ('Box', 'unsafe-call', 'src/boxed/foreign.rs', 'Box', 'try_from_bytes_with_nul', 'Self::from_bytes_unchecked', 1): h(*C_STR),
    ('Box', 'unsafe-call', 'src/boxed/foreign.rs', 'Box', 'try_from_os_str_in', 'Self::from_bytes_unchecked', 1): h(*OS_STR),
    ('Box', 'unsafe-call', 'src/boxed/foreign.rs', 'Box', 'try_from_std_os_string_in', 'Self::from_bytes_unchecked', 1): h(*OS_STRING),
    # The std Box adoption calls from_raw (a trust site) with the std owner's
    # pointer; the harness checks the unmetered owner names no ledger.
    ('Box', 'unsafe-call', 'src/boxed/owned.rs', 'Box', 'from_std', 'Self::from_raw', 1): h(*UNMETERED_STD),
    ('Box', 'unsafe-call', 'src/string/convert.rs', 'String', 'try_into_boxed_str', 'crate::boxed::Box::from_utf8_unchecked', 1):
        h(*STRING),
    # Macro bodies (follow-up of 2026-12-01): each is mapped to harnesses that run
    # actual expansions of it (MACRO_TOKENS ties each harness to the expansion; the
    # macro text is pinned in PIN_MACROS).
    ('Box', 'macro', 'src/boxed/owned.rs', '', 'box_unsize', '', 1): h(*UNSIZE),
    ('Box', 'macro', 'src/boxed/pinned.rs', '', 'pin_box_unsize', '', 1): h(*PIN_UNSIZE),
    ('Box', 'macro', 'src/boxed/traits.rs', '', 'downcast', '', 1): h(*DOWNCAST),
    ('Box', 'macro', 'src/boxed/traits.rs', '', 'error_downcast', '', 1): h(*ERROR_DOWNCAST),
    # The Vec owner (the Vec step of 2026-12-01). Constructors.
    ('Vec', 'constructor', 'src/vec.rs', 'Vec', 'new', 'Self{ptr,len,cap,policy,limit,marker}', 1): h(*VEC_NEW),
    ('Vec', 'constructor', 'src/vec.rs', 'Vec', 'empty', 'Self{ptr,len,cap,policy,limit,marker}', 1): h(*VEC_EMPTY),
    ('Vec', 'constructor', 'src/vec/ownership.rs', 'Vec', 'try_from_std_in', 'Self{ptr,len,cap,policy,limit,marker}', 1): h(*VEC_STD),
    ('Vec', 'constructor', 'src/vec/ownership.rs', 'Vec', 'from_raw_parts', 'Self{ptr,len,cap,policy,limit,marker}', 1):
        trust(('src/vec/ownership.rs', 'from_raw_parts')),
    ('Vec', 'constructor', 'src/vec/ownership.rs', 'Vec', 'from_boxed_slice', 'Self{ptr,len,cap,policy,limit,marker}', 1):
        h(*VEC_FROM_BOX),
    # Writes of the storage words (resize_storage; try_push after grow_for_push,
    # which writes the caller's words through its &mut parameters).
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'resize_storage', 'self.ptr', 1): h(*VEC_RESIZE),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'resize_storage', 'self.cap', 1): h(*VEC_RESIZE),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'try_push', 'self.ptr', 1): h(*VEC_PUSH),
    ('Vec', 'write', 'src/vec.rs', 'Vec', 'try_push', 'self.cap', 1): h(*VEC_PUSH),
    ('Vec', 'write', 'src/vec.rs', '', 'grow_for_push', '*ptr', 1): h(*VEC_PUSH),
    ('Vec', 'write', 'src/vec.rs', '', 'grow_for_push', '*cap', 1): h(*VEC_PUSH),
    # Exchanges (mem::swap) of storage words or of whole owners.
    ('Vec', 'swap', 'src/vec.rs', 'Vec', 'try_reuse_larger_buffer', 'mem::swap(&mutself.ptr,&mutother.ptr)', 1): h(*VEC_REUSE),
    ('Vec', 'swap', 'src/vec.rs', 'Vec', 'try_reuse_larger_buffer', 'mem::swap(&mutself.len,&mutother.len)', 1): h(*VEC_REUSE),
    ('Vec', 'swap', 'src/vec.rs', 'Vec', 'try_reuse_larger_buffer', 'mem::swap(&mutself.cap,&mutother.cap)', 1): h(*VEC_REUSE),
    ('Vec', 'swap', 'src/vec.rs', 'Vec', 'try_clone_from', 'mem::swap(self,&mutreplacement)', 1): h(*VEC_CLONE_FROM),
    ('Vec', 'swap', 'src/vec/ownership.rs', 'IntoIter', 'try_clone_from', 'mem::swap(self,&mutreplacement)', 1): h(*VEC_ITER_CLONE_FROM),
    # Extractions: into_raw_parts reads the policy out of the disarmed owner;
    # every method call of into_raw_parts takes a Vec's charge out.
    ('Vec', 'extract', 'src/vec/ownership.rs', 'Vec', 'into_raw_parts', 'ptr::read(&owner.policy)', 1):
        h(*VEC_RAW, *VEC_INTO_STD, *VEC_LEAK, *VEC_FLATTEN, *VEC_BOXED, *STRING),
    ('Vec', 'extract', 'src/vec/convenience.rs', 'Vec', 'leak', '.into_raw_parts()', 1): h(*VEC_LEAK),
    ('Vec', 'extract', 'src/vec/convenience.rs', 'Vec', 'try_into_flattened', '.into_raw_parts()', 1): h(*VEC_FLATTEN),
    ('Vec', 'extract', 'src/vec/ownership.rs', 'Vec', 'into_std', '.into_raw_parts()', 1): h(*VEC_INTO_STD),
    ('Vec', 'extract', 'src/vec/ownership.rs', 'Vec', 'try_into_boxed_slice', '.into_raw_parts()', 1): h(*VEC_BOXED),
    # String is exactly one Vec<u8> word (`String { bytes: Vec<u8, P, L> }`), so its
    # conversions are inside the group and are harnessed.
    ('Vec', 'extract', 'src/string/convert.rs', 'String', 'into_raw_parts', '.into_raw_parts()', 1): h(*STRING),
    # Step 6: VecDeque is a group member, so its conversions with Vec are intra-group.
    ('Vec', 'extract', 'src/deque.rs', 'VecDeque', 'from_vec', '.into_raw_parts()', 1): h(*DQ_FROM_VEC),
    # Library calls of Vec::from_raw_parts.
    ('Vec', 'raw-call', 'src/vec/convenience.rs', 'Vec', 'try_into_flattened', 'Vec::from_raw_parts', 1): h(*VEC_FLATTEN),
    ('Vec', 'raw-call', 'src/string/convert.rs', 'String', 'from_raw_parts', 'Vec::from_raw_parts', 1): trust(('src/string/convert.rs', 'from_raw_parts')),
    ('Vec', 'raw-call', 'src/deque.rs', 'VecDeque', 'into_vec', 'Vec::from_raw_parts', 1): h(*DQ_INTO_VEC),
    ('Vec', 'raw-call', 'src/deque.rs', 'VecDeque', 'try_from_std_in', 'Vec::from_raw_parts', 1): h(*DQ_STD),
    # The release guard of Vec::drop.
    ('Allocation', 'constructor', 'src/vec.rs', 'Vec', 'drop', 'Allocation', 1): h(*VEC_DROP),
    # Step 6: the VecDeque owner. Literals.
    ('VecDeque', 'constructor', 'src/deque.rs', 'VecDeque', 'new', 'Self{ptr,cap,head,len,policy,limit,marker}', 1): h(*DQ_NEW),
    ('VecDeque', 'constructor', 'src/deque.rs', 'VecDeque', 'empty', 'Self{ptr,cap,head,len,policy,limit,marker}', 1): h(*DQ_EMPTY),
    ('VecDeque', 'constructor', 'src/deque.rs', 'VecDeque', 'from_vec', 'Self{ptr,len,head,cap,policy,limit,marker}', 1): h(*DQ_FROM_VEC),
    ('VecDeque', 'constructor', 'src/deque/traits.rs', 'VecDeque', 'clone_to', 'Self{ptr,cap,head,len,policy,limit,marker}', 1): h(*DQ_CLONE),
    # Writes of the storage words (grow; try_shrink_to).
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'grow', 'self.ptr', 1): h(*DQ_GROW),
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'grow', 'self.cap', 1): h(*DQ_GROW),
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'try_shrink_to', 'self.ptr', 1): h(*DQ_SHRINK),
    ('VecDeque', 'write', 'src/deque.rs', 'VecDeque', 'try_shrink_to', 'self.cap', 1): h(*DQ_SHRINK),
    # The whole-owner exchange of try_clone_from.
    ('VecDeque', 'swap', 'src/deque/traits.rs', 'VecDeque', 'try_clone_from', 'mem::swap(self,&mutreplacement)', 1):
        unrolled(*DQ_EXCHANGE),
    # into_vec reads the policy out of the disarmed owner.
    ('VecDeque', 'extract', 'src/deque.rs', 'VecDeque', 'into_vec', 'ptr::read(&owner.policy)', 1): h(*DQ_INTO_VEC),
    # The release guard of VecDeque::drop.
    ('DequeAllocation', 'constructor', 'src/deque.rs', 'VecDeque', 'drop', 'Allocation', 1): h(*DQ_DROP),
}

# Functions whose credit rows get the basis: (file, context, function) ->
# (kind, owner whose closure a consume row needs, harnesses).
CHARGE_ROWS = {
    ('src/boxed.rs', 'Box', 'try_new_in'): ('create', None, NEW),
    ('src/boxed.rs', 'Box', 'try_init_in'): ('create', None, INIT),
    ('src/boxed.rs', 'Box', 'try_clone'): ('create', None, CLONE),
    ('src/boxed/owned.rs', 'Box', 'try_new_uninit_in'): ('create', None, UNINIT),
    ('src/boxed/owned.rs', 'Box', 'try_new_zeroed_in'): ('create', None, UNINIT),
    ('src/boxed/owned.rs', 'Box', 'try_from_std_in'): ('create', None, STD),
    ('src/boxed/slice.rs', 'Box', 'empty_in'): ('create', None, EMPTY),
    ('src/boxed/slice.rs', 'Box', 'try_init_slice_in'): ('create', None, INIT_SLICE),
    ('src/boxed/slice.rs', 'Box', 'try_copy_from_slice_in'): ('create', None, COPY_SLICE),
    ('src/boxed/slice.rs', 'Box', 'try_new_uninit_slice_in'): ('create', None, UNINIT_SLICE),
    ('src/boxed/slice.rs', 'Box', 'try_new_zeroed_slice_in'): ('create', None, UNINIT_SLICE),
    ('src/boxed/slice.rs', 'Box', 'try_from_std_vec_in'): ('create', None, STD_VEC),
    ('src/boxed/buffer.rs', 'Buffer', 'reserve'): ('consume', 'Buffer', BUFFER),
    ('src/boxed/buffer.rs', 'Buffer', 'finish'): ('consume', 'Buffer', BUFFER[1:]),
    ('src/boxed/buffer.rs', 'Buffer', 'drop'): ('consume', 'Buffer', BUFFER[:1]),
    # The Vec step. The std adoption charges and sets the owner in one function;
    # every other Vec row uses the charge of an existing Vec and needs the Vec
    # owner closed.
    ('src/vec/ownership.rs', 'Vec', 'try_from_std_in'): ('create', None, VEC_STD),
    ('src/vec.rs', 'Vec', 'resize_storage'): ('consume', 'Vec', VEC_RESIZE),
    ('src/vec.rs', '', 'grow_for_push'): ('consume', 'Vec', VEC_PUSH),
    ('src/vec.rs', 'Vec', 'drop'): ('consume', 'Vec', VEC_DROP),
    ('src/vec/ownership.rs', 'Vec', 'into_raw_parts'): ('consume', 'Vec', VEC_RAW),
    ('src/vec/ownership.rs', 'Vec', 'into_std'): ('consume', 'Vec', VEC_INTO_STD),
    ('src/vec/ownership.rs', 'Vec', 'try_into_boxed_slice'): ('consume', 'Vec', VEC_BOXED),
    ('src/vec/convenience.rs', 'Vec', 'try_into_flattened'): ('consume', 'Vec', VEC_FLATTEN),
    # Step 5: the consuming Box functions. Each uses the charge of a Box (or of an
    # IntoIter, guard or CallRelease built from one) that existed before the
    # call, so each needs its owner closed.
    ('src/boxed.rs', 'Box', 'drop'): ('consume', 'Box', BOX_DROP),
    ('src/boxed.rs', 'AllocationGuard', 'drop'): ('consume', 'AllocationGuard', INIT + INTO_INNER + BOX_DROP),
    ('src/boxed/call.rs', 'CallRelease', 'drop'): ('consume', 'CallRelease', CALL),
    ('src/boxed/call.rs', '', 'call_with'): ('consume', 'Box', CALL),
    ('src/boxed/owned.rs', 'Box', 'into_raw_parts'): ('consume', 'Box', INTO_RAW_PARTS),
    ('src/boxed/owned.rs', 'Box', 'into_inner'): ('consume', 'Box', INTO_INNER),
    ('src/boxed/owned.rs', 'Box', 'into_boxed_slice'): ('consume', 'Box', INTO_SLICE),
    ('src/boxed/owned.rs', 'Box', 'take'): ('consume', 'Box', TAKE_WRITE),
    ('src/boxed/owned.rs', 'Box', 'write'): ('consume', 'Box', TAKE_WRITE),
    ('src/boxed/owned.rs', 'Box', 'assume_init'): ('consume', 'Box', ASSUME),
    ('src/boxed/owned.rs', 'Box', 'into_std'): ('consume', 'Box', UNMETERED_STD),
    ('src/boxed/owned.rs', 'Box', 'from_std'): ('consume', 'Box', UNMETERED_STD),
    ('src/boxed/slice.rs', 'Box', 'try_into_array'): ('consume', 'Box', INTO_SLICE),
    ('src/boxed/slice.rs', 'Box', 'into_std_vec'): ('consume', 'Box', UNMETERED_STD),
    ('src/boxed/slice.rs', 'Box', 'assume_init'): ('consume', 'Box', ASSUME),
    ('src/boxed/slice.rs', 'IntoIter', 'drop'): ('consume', 'IntoIter', INTO_ITER),
    ('src/boxed/string.rs', 'Box', 'empty_in'): ('consume', 'Box', STR),
    ('src/boxed/string.rs', 'Box', 'try_from_str_in'): ('consume', 'Box', STR),
    ('src/boxed/string.rs', 'Box', 'try_from_utf8'): ('consume', 'Box', STR),
    ('src/boxed/string.rs', 'Box', 'from_utf8_unchecked'): ('consume', 'Box', FROM_UTF8),
    ('src/boxed/string.rs', 'Box', 'into_bytes'): ('consume', 'Box', STR),
    ('src/boxed/string.rs', 'Box', 'into_std_string'): ('consume', 'Box', UNMETERED_STD),
    ('src/boxed/string.rs', 'Box', 'try_clone_from'): ('consume', 'Box', STR_CLONE_FROM),
    ('src/boxed/string.rs', 'Box', 'try_from_std_string_in'): ('consume', 'Box', STR_STD),
    ('src/boxed/text.rs', 'Box', 'try_from_fallible_chars_in'): ('consume', 'Box', STR_CHARS),
    ('src/boxed/text.rs', 'Box', 'try_from_fallible_texts_in'): ('consume', 'Box', STR_TEXTS),
    ('src/boxed/foreign.rs', 'Box', 'try_from_c_str_in'): ('consume', 'Box', C_STR),
    ('src/boxed/foreign.rs', 'Box', 'try_from_bytes_with_nul'): ('consume', 'Box', C_STR),
    # Two functions share this key (Box<CStr> and Box<OsStr>); both bodies are pinned.
    ('src/boxed/foreign.rs', 'Box', 'from_bytes_unchecked'): ('consume', 'Box', C_STR + OS_STR + OS_STRING),
    ('src/boxed/foreign.rs', 'Box', 'try_into_bytes_with_nul'): ('consume', 'Box', C_STR),
    ('src/boxed/foreign.rs', 'Box', 'try_from_os_str_in'): ('consume', 'Box', OS_STR),
    ('src/boxed/foreign.rs', 'Box', 'try_from_std_os_string_in'): ('consume', 'Box', OS_STRING),
    ('src/boxed/foreign.rs', 'Box', 'try_from_os_str'): ('consume', 'Box', OS_STR),
    ('src/boxed/foreign.rs', 'Box', 'try_into_os_str'): ('consume', 'Box', OS_STR),
    ('src/boxed/foreign.rs', 'Box', 'try_from_std_path_buf_in'): ('consume', 'Box', OS_STRING),
    # The macro bodies (pinned by PIN_MACROS).
    ('src/boxed/owned.rs', '', 'box_unsize'): ('consume', 'Box', UNSIZE),
    ('src/boxed/pinned.rs', '', 'pin_box_unsize'): ('consume', 'Box', PIN_UNSIZE),
    ('src/boxed/traits.rs', '', 'downcast'): ('consume', 'Box', DOWNCAST),
    ('src/boxed/traits.rs', '', 'error_downcast'): ('consume', 'Box', ERROR_DOWNCAST),
    # Step 6 row bindings (owner approval of 2026-12-02). The Pinned functions
    # move or lend the charge of an existing Box (the only field of Pinned).
    ('src/boxed/pinned.rs', 'Box', 'into_pin'): ('consume', 'Box', PINNED),
    ('src/boxed/pinned.rs', 'Pinned', 'as_ref'): ('consume', 'Box', PINNED),
    ('src/boxed/pinned.rs', 'Pinned', 'as_mut'): ('consume', 'Box', PINNED),
    ('src/boxed/pinned.rs', 'Pinned', 'into_std'): ('consume', 'Box', PINNED_STD),
    ('src/boxed/pinned.rs', 'Pinned', 'from_std'): ('consume', 'Box', PINNED_STD),
    # The release in Vec::drop is in the Drop impl of the Drop-local struct
    # `Allocation`, so its rows have the context `Allocation`, not `Vec`. Its
    # owner is the closure owner `Allocation` (built only by Vec::drop).
    ('src/vec.rs', 'Allocation', 'drop'): ('consume', 'Allocation', VEC_DROP),
}
# Instantiations of the harnesses, as listed with each row.
INSTANTIATIONS = {
    'box_try_new_in_local': 'T = () and u64, P = Budget::Limited',
    'box_try_new_in_owned': 'T = () and u64, P = OwnedBudget',
    'vec_new_unmetered': 'T = () and u64, P = Unmetered (Vec::new)',
    'vec_new_in_local': 'T = () and u64, L = Unlimited and LengthLimit(any), P = Budget::Limited',
    'vec_try_from_std_in_local': 'std Vec<()> (len, cap) = (3, 3); Vec<u64> (0, 0), (1, 3), (3, 3) with LengthLimit(any); P = Budget::Limited',
    'vec_try_from_std_in_owned': 'std Vec<()> (3, 3), Vec<u64> (1, 3); P = OwnedBudget',
    'vec_reserve_and_shrink_local': 'T = () (arbitrary amounts); T = u64 (reserve_exact, reserve, shrink_to) = (1, 3, 1) and (3, 0, 0); P = Budget::Limited',
    'vec_try_push_local': 'T = () three pushes; T = u64 three pushes, Unlimited and LengthLimit(1); P = Budget::Limited',
    'vec_try_reuse_larger_buffer_local': 'T = () and u64, lengths 1 and 2; P = Budget::Limited (one ledger)',
    'vec_try_clone_from_equal_local': 'T = u64, lengths (1, 1); P = Budget::Limited',
    'vec_try_clone_from_release_local': 'T = u64, lengths (1, 0); P = Budget::Limited',
    'vec_try_clone_from_charge_local': 'T = u64, lengths (0, 1); P = Budget::Limited',
    'vec_into_iter_try_clone_from_release_local': 'T = u64, lengths (1, 0); P = Budget::Limited',
    'vec_raw_parts_local': 'T = () and u64, length 1; P = Budget::Limited',
    'vec_into_std_local': 'T = () and u64, length 1; P = Budget::Limited',
    'vec_leak_local': 'T = () and u64, length 1; P = Budget::Limited',
    'vec_try_into_flattened_local': '[(); 3], [u64; 0], [u64; 2], length 1; P = Budget::Limited',
    'vec_try_into_boxed_slice_local': 'T = () and u64 (exact capacity 3), length 1; P = Budget::Limited',
    # Step 5.
    'box_into_inner_local': 'T = () and u64; P = Budget::Limited',
    'box_into_boxed_slice_and_array_local': 'T = () and u64 (one-element slice, arrays of 1 and 2); P = Budget::Limited',
    'box_take_and_write_local': 'T = () and u64; P = Budget::Limited',
    'box_assume_init_local': 'T = () and u64; [()] length 3, [u64] lengths 0 and 3; P = Budget::Limited',
    'box_leak_local': 'T = () and u64; P = Budget::Limited (charge kept, taken back by from_raw_parts)',
    'box_unmetered_raw_and_std': 'T = () and u64, one-element slice; P = Unmetered (no ledger)',
    'box_slice_into_iter_local': '[()] length 3, [u64] lengths 0, 1 and 3; P = Budget::Limited',
    'box_str_local': '"ab", two arbitrary bytes, the empty str; P = Budget::Limited',
    'box_str_from_std_string_local': 'String "ab" with capacity 2 and 3; P = Budget::Limited',
    'box_str_from_chars_local': "chars ['a'] (1 byte); P = Budget::Limited over the fixed ledger (limit 16, no prior charge) "
                                "only: an arbitrary limit, an arbitrary u8 limit, and a second ledger state ran CBMC out of memory",
    'box_str_from_two_chars_local': "chars ['a', U+00E9] (3 bytes, the growth path); P = Budget::Limited over the fixed ledgers "
                                    "(limit 16, prior 0: collected) and (limit 16, prior 14: refused at the growth)",
    'box_str_from_texts_local': 'one chunk "ab" (a 2-byte charge; two chunks ran CBMC out of memory); P = Budget::Limited',
    'box_unsize_local': 'T = () and u64: T to dyn Any, [T; 2] to [T] (written here), and into_slice (the library expansion)',
    'box_pin_unsize_local': 'T = () and u64: a pinned [T; 2] to a pinned [T], then Pinned::into_inner',
    'box_pinned_local': 'T = () and u64: into_pin, as_ref, as_mut, then into_inner or a dropped Pinned; P = Budget::Limited',
    'box_pinned_unmetered_std': 'T = () and u64: into_pin, into_std, from_std, as_ref, into_inner; P = Unmetered (no ledger)',
    'box_downcast_local': 'u64 behind dyn Any, dyn Any + Send, dyn Any + Send + Sync (the three library expansions); '
                          'refused (u32) and accepted (u64)',
    'box_error_downcast_local': 'a harness-local Error type Fault(u64) through try_from_error_in for dyn Error, + Send, '
                                '+ Send + Sync (the three library expansions); refused (Other) and accepted (Fault)',
    'box_c_str_local': 'c"ab", three arbitrary bytes; P = Budget::Limited',
    'box_try_clone_from_local': 'a 264-byte TryClone value without a copy witness; P = Budget::Limited',
    'box_slice_try_clone_from_local': '[u64] lengths (1, 2); P = Budget::Limited',
    'box_str_try_clone_from_local': '"a" from "bc"; P = Budget::Limited',
    'box_c_str_try_clone_from_local': 'c"a" from c"bc"; P = Budget::Limited',
    'box_call_with_local': 'T = () and u64, the call drops or returns the std owner; P = Budget::Limited',
    'box_os_str_local': 'OsStr "ab" (std); P = Budget::Limited',
    'box_os_string_and_path_buf_local': 'OsString and PathBuf "ab" (std); P = Budget::Limited',
    'box_os_str_try_clone_from_local': 'OsStr "a" from "bc" (std); P = Budget::Limited',
    'box_path_try_clone_from_local': 'Path "a" from "bc" (std); P = Budget::Limited',
    'vec_from_boxed_slice_local': '[()] length 3, [u64] lengths 0 and 3; P = Budget::Limited',
    # Step 6: every harness but deque_new_unmetered, deque_new_in_local and the
    # std adoption runs over fixed ledger states: the arbitrary local ledger ran
    # CBMC out of memory for each of them.
    'deque_new_unmetered': 'T = () and u64; P = Unmetered (VecDeque::new)',
    'deque_new_in_local': 'T = () and u64; new_in and with_limit_in (LengthLimit(any)); push at both ends; P = Budget::Limited',
    'deque_grow_unwrapped_fixed': 'u64 ring of capacity 3 at head 0; try_reserve(1) and try_reserve_exact(2); '
                                  'fixed ledger (256, 0), and (40, 0) refusing try_reserve',
    'deque_grow_wrapped_fixed': 'u64 ring of capacity 3 at head 2 (wrapped); try_reserve(1); fixed ledger (256, 0) and (40, 0)',
    'deque_grow_wrapped_exact_fixed': 'u64 ring of capacity 3 at head 2; try_reserve_exact(2); fixed ledger (256, 0) and (40, 0)',
    'deque_shrink_fixed': 'u64 ring of capacity 3 at head 0, one value popped (front or back); try_shrink_to(0); '
                          'fixed ledger (256, 0), and (30, 0) refusing',
    'deque_shrink_wrapped_fixed': 'u64 ring of capacity 3 at head 2, pop_front; try_shrink_to(0) (normalize, restore on refusal); '
                                  'fixed ledger (256, 0) and (30, 0)',
    'deque_shrink_wrapped_back_fixed': 'u64 ring of capacity 3 at head 2, pop_back; try_shrink_to(0); fixed ledger (256, 0) and (30, 0)',
    'deque_try_clone_fixed': 'u64, length 1 (copy-witness path); fixed ledger (256, 0), and (36, 0) refusing the copy',
    'deque_vec_round_trip_fixed': 'T = () and u64, Vec capacity 3, length 2: from_vec, into_vec, from_vec, into_std; fixed ledger (256, 0)',
    'deque_vec_round_trip_wrapped_fixed': 'u64, as above with a push_front (wrapped ring, normalized by into_vec); fixed ledger (256, 0)',
    'deque_try_from_std_in_local': 'std VecDeque<()> and <u64> with capacity 2, one value, or two with a push_front (wrapped); '
                                   'P = Budget::Limited over the arbitrary local ledger',
    'deque_try_from_std_in_owned': 'std VecDeque<u64>, two values (wrapped); P = OwnedBudget (arbitrary limit and prior charge)',
    'box_string_conversions_local': 'String "ab" (pushed into String::new_in), raw parts and back, then a boxed str; P = Budget::Limited',
    # Owner approval of 2026-12-08: Strong::try_from_box_with.
    'strong_rc_try_from_box_with_fixed': 'Rc<u64> from a Box<u64> on a fixed ledger (4096, 0); shared policy Budget::Limited '
                                         'over a fixed ledger: limit 4096 (converted) and 0 (refused)',
    'strong_rc_slice_try_from_box_with_fixed': 'Rc<[u64]> of length 1 from a Box<[u64]> on a fixed ledger (4096, 0); shared '
                                               'policy Budget::Limited over a fixed ledger: limit 4096 (converted) and 0 (refused)',
    'strong_arc_try_from_box_with_fixed': 'Arc<u64> from a Box<u64> on a fixed ledger (4096, 0); shared policy Budget::Limited '
                                          'over a fixed ledger: limit 4096 (converted) and 0 (refused)',
    'strong_try_from_box_with_local': 'Rc<u64> from a Box<u64>; the Box ledger and the shared ledger (Budget::Limited) each '
                                      'an arbitrary local ledger (arbitrary limit and prior charge)',
    # Owner approval of 2026-12-06, option (a): the basis text first, then the details.
    'deque_try_clone_from_exchange_fixed': UNROLLED_BASIS + '; T = a one-byte TryClone without a copy witness (Token); '
                                           'try_clone_from with lengths (1, 1) and (0, 1), refused at fixed ledgers (16, 0) and (8, 0)',
}
DEFAULT_INSTANTIATION = 'T = () and u64 (slices: lengths 0, 1 and 3), P = Budget::Limited'
# Kani body-mutation controls run by scripts/verify_budget_native.py --mutations
# (rule controls 3 to 5); each must be detected.
CONTROLS = {
    'charge-construct-other-accounting': dict(file='src/boxed.rs',
        old='        let ptr = match storage::allocate(Layout::new::<T>(), policy.budget()) {\n',
        new='        let ptr = match storage::allocate(Layout::new::<T>(), crate::budget::Accounting::Unmetered) {\n',
        harness='box_try_new_in_local'),
    'charge-release-other-bytes': dict(file='src/boxed.rs',
        old='        let layout = Layout::for_value(self.as_ref());\n',
        new='        let layout = Layout::new::<u8>();\n',
        harness='box_try_new_in_local'),
    'charge-release-other-policy': dict(file='src/boxed.rs',
        old='        let _allocation = AllocationGuard(self.ptr.cast(), layout, self.policy.budget());\n',
        new='        let _allocation = AllocationGuard(self.ptr.cast(), layout, crate::budget::Accounting::Unmetered);\n',
        harness='box_try_new_in_local'),
    # The Vec step: construction, release and reallocation against another
    # accounting or of another byte count.
    'vec-construct-other-accounting': dict(file='src/vec/ownership.rs',
        old='            let reservation = match policy.budget().reserve(layout.size()) {\n',
        new='            let reservation = match crate::budget::Accounting::Unmetered.reserve(layout.size()) {\n',
        harness=V + 'vec_try_from_std_in_local', proofs=VEC_PROOFS),
    'vec-release-other-bytes': dict(file='src/vec.rs',
        old='        let _allocation = Allocation(self.ptr.cast(), self.layout(), self.policy.budget());\n',
        new='        let _allocation = Allocation(self.ptr.cast(), Layout::new::<u8>(), self.policy.budget());\n',
        harness=V + 'vec_new_in_local', proofs=VEC_PROOFS),
    'vec-release-other-policy': dict(file='src/vec.rs',
        old='        let _allocation = Allocation(self.ptr.cast(), self.layout(), self.policy.budget());\n',
        new='        let _allocation = Allocation(self.ptr.cast(), self.layout(), crate::budget::Accounting::Unmetered);\n',
        harness=V + 'vec_new_in_local', proofs=VEC_PROOFS),
    # Step 5: a consuming function's release of a different byte count or
    # against another accounting, and a call release of a different count.
    'box-into-inner-release-other-bytes': dict(file='src/boxed/owned.rs',
        old='        let _storage = AllocationGuard(ptr.cast(), Layout::new::<T>(), policy.budget());\n',
        new='        let _storage = AllocationGuard(ptr.cast(), Layout::new::<u8>(), policy.budget());\n',
        harness='box_into_inner_local'),
    'box-into-iter-release-other-policy': dict(file='src/boxed/slice.rs',
        old='        let _allocation = AllocationGuard(self.ptr.cast(), self.layout, self.policy.budget());\n',
        new='        let _allocation = AllocationGuard(self.ptr.cast(), self.layout, crate::budget::Accounting::Unmetered);\n',
        harness='box_slice_into_iter_local'),
    'box-call-release-other-bytes': dict(file='src/boxed/call.rs',
        old='    let _release = CallRelease { policy, bytes };\n',
        new='    let _release = CallRelease { policy, bytes: 0 };\n',
        harness='box_call_with_local'),
    # Step 6: the VecDeque release and reallocation.
    'deque-release-other-bytes': dict(file='src/deque.rs',
        old='        let _allocation = Allocation(self.ptr.cast(), self.cap.layout(), self.policy.budget());\n',
        new='        let _allocation = Allocation(self.ptr.cast(), core::alloc::Layout::new::<u8>(), self.policy.budget());\n',
        harness=Q + 'deque_new_in_local', proofs=DEQUE_PROOFS),
    'deque-release-other-policy': dict(file='src/deque.rs',
        old='        let _allocation = Allocation(self.ptr.cast(), self.cap.layout(), self.policy.budget());\n',
        new='        let _allocation = Allocation(self.ptr.cast(), self.cap.layout(), crate::budget::Accounting::Unmetered);\n',
        harness=Q + 'deque_new_in_local', proofs=DEQUE_PROOFS),
    'deque-reallocate-other-bytes': dict(file='src/deque.rs',
        old='                self.cap.layout(),\n                layout,\n                self.policy.budget(),\n            )?\n',
        new='                core::alloc::Layout::new::<T>(),\n                layout,\n                self.policy.budget(),\n            )?\n',
        harness=Q + 'deque_grow_wrapped_fixed', proofs=DEQUE_PROOFS),
    # Owner approval of 2026-12-08: the release of the Box's charge in
    # Strong::try_from_box_with, of another byte count or against another accounting.
    'strong-from-box-release-other-bytes': dict(file='src/shared/convert.rs',
        old='                layout,\n                source_policy.budget(),\n',
        # A zero-byte layout: storage::deallocate then skips the dealloc call, so
        # Kani's dealloc layout check does not stop the path before the ledger
        # assertion (a one-byte layout failed only that check).
        new='                Layout::new::<()>(),\n                source_policy.budget(),\n',
        harness='strong_rc_try_from_box_with_fixed'),
    'strong-from-box-release-other-policy': dict(file='src/shared/convert.rs',
        old='                source_policy.budget(),\n',
        new='                crate::budget::Accounting::Unmetered,\n',
        harness='strong_rc_try_from_box_with_fixed'),
    'vec-reallocate-other-bytes': dict(file='src/vec.rs',
        old='                    self.ptr.cast(),\n                    self.layout(),\n                    new_layout,\n',
        new='                    self.ptr.cast(),\n                    Layout::new::<T>(),\n                    new_layout,\n',
        harness=V + 'vec_reserve_and_shrink_local', proofs=VEC_PROOFS),
}


def compact(text):
    return re.sub(r'\s+', '', text)


def strip_comments(text):
    return re.sub(r'//[^\n]*', '', text)


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def block_end(text, start):
    depth = 0
    for i in range(start, len(text)):
        if text[i] == '{':
            depth += 1
        elif text[i] == '}':
            depth -= 1
            if depth == 0:
                return i + 1
    raise AssertionError('unbalanced block')


def ledger_writers(rows):
    """(a): the local ledger words are set only in the pinned functions; no other access writes them."""
    sets, creations = [], []
    for r in rows:
        ctx = compact(r['context']).split('<')[0]
        d = r.get('detail', {})
        if r['kind'] == 'protocol_method' and d.get('method') == 'set':
            receiver = compact(d['receiver'])
            if receiver.split('.')[-1] in LEDGER_WORDS:
                sets.append((ctx, r['function'], receiver))
        ledgers = ('MemoryBudget', 'ConcurrentMemoryBudget')
        if r['kind'] == 'field' and compact(d.get('field', '')) in LEDGER_WORDS and (
                compact(d['constructor']) in ledgers or (compact(d['constructor']) == 'Self' and ctx in ledgers)):
            creations.append((r['file'], ctx, r['function'], compact(d['field'])))
        if r['kind'] == 'write' and compact(d.get('target', '')).split('.')[-1] in LEDGER_WORDS and '.' in compact(d['target']):
            raise AssertionError(('assignment to a ledger word', r['file'], r['line']))
        if r['kind'] in ('field_borrow', 'field_pattern'):
            members = d.get('members', [d.get('member')])
            assert not set(members) & set(LEDGER_WORDS), ('borrow of a ledger word', r['file'], r['line'])
    assert sorted(sets) == LEDGER_SETS, ('ledger word writer set changed', sorted(sets))
    assert sorted(creations) == sorted(LEDGER_CREATION), ('ledger word creation changed', sorted(creations))
    return dict(sets=sets, creations=creations)


def text_ledger_checks(root):
    """Supplementary fail-closed text checks of (a) for the channels the inventory does not record."""
    for path in sorted((Path(root) / 'src').rglob('*.rs')):
        if path.name.endswith('proofs.rs'):
            continue
        rel = str(path.relative_to(root))
        text = strip_comments(path.read_text())
        if rel != 'src/budget/ledger_cell.rs':
            assert not re.search(r'LedgerCell::set\b|LedgerCell::new\b(?!\()', text), ('LedgerCell call outside the method form', rel)
        for m in re.finditer(r'\.(occupied|available)\b(?!\s*\()\s*\.?\s*(\w*)', text):
            assert m.group(2) in ('get', 'set', 'id'), ('ledger word accessed outside get/set', rel, m.group(0))
    import ledger_atomic_spec
    ledger_atomic_spec.check(root)


def charge_sites(root, rows):
    """Every product site that writes a charge field of a Box owner or of the Vec owner."""
    found = []
    literals = {}
    vec_borrows = []
    for r in rows:
        ctx = compact(r['context']).split('<')[0]
        d = r.get('detail', {})
        file = r['file']
        if r['kind'] == 'field' and (boxed_file(file) or vec_file(file) or deque_file(file)):
            ctor = compact(d['constructor'])
            # The owners of each module (the vec module's IntoIter is not the Box slice IntoIter,
            # nor is the deque module's).
            mine = (DEQUE_OWNERS if deque_file(file) else VEC_OWNERS if vec_file(file)
                    else [o for o in OWNERS if o not in VEC_OWNERS + DEQUE_OWNERS])
            owner = ctor if ctor in mine else (ctx if ctor == 'Self' and ctx in mine else None)
            if owner:
                literals.setdefault((owner, file, ctx, r['function'], ctor), []).append(r)
        if r['kind'] == 'write' and vec_file(file):
            target = compact(d['target'])
            if ('.' in target and target.split('.')[-1] in OWNERS['Vec']) or target in ('*self', '*ptr', '*cap', '*policy'):
                found.append(dict(owner='Vec', kind='write', file=file, context=ctx, function=r['function'],
                                  expression=target, line=r['line']))
        if r['kind'] in ('field_borrow', 'field_pattern') and vec_file(file):
            members = d.get('members', [d.get('member')])
            if set(members) & set(OWNERS['Vec']):
                vec_borrows.append((file, r['line'], r['kind']))
        # Step 6: the deque module, as the vec module.
        if r['kind'] == 'write' and deque_file(file):
            target = compact(d['target'])
            if ('.' in target and target.split('.')[-1] in OWNERS['VecDeque']) or target == '*self':
                found.append(dict(owner='VecDeque', kind='write', file=file, context=ctx, function=r['function'],
                                  expression=target, line=r['line']))
        if r['kind'] in ('field_borrow', 'field_pattern') and deque_file(file):
            members = d.get('members', [d.get('member')])
            if set(members) & set(OWNERS['VecDeque']):
                vec_borrows.append((file, r['line'], r['kind']))
        if r['kind'] == 'write' and boxed_file(file):
            target = compact(d['target'])
            if ('.' in target and target.split('.')[-1] in OWNERS.get(ctx, ())) or (target == '*self' and ctx in OWNERS):
                found.append(dict(owner=ctx, kind='write', file=file, context=ctx, function=r['function'],
                                  expression=target, line=r['line']))
        if r['kind'] in ('field_borrow', 'field_pattern') and boxed_file(file):
            members = d.get('members', [d.get('member')])
            assert not set(members) & set(OWNERS.get(ctx, ())), ('borrow of a charge field', file, r['line'])
        if r['kind'] == 'protocol_call':
            callee = compact(d['callee'])
            if callee == 'AllocationGuard':
                found.append(dict(owner='AllocationGuard', kind='constructor', file=file, context=ctx, function=r['function'],
                                  expression='AllocationGuard', line=r['line']))
            elif callee == 'Allocation' and vec_file(file):
                found.append(dict(owner='Allocation', kind='constructor', file=file, context=ctx, function=r['function'],
                                  expression='Allocation', line=r['line']))
            elif callee == 'Allocation' and deque_file(file):
                found.append(dict(owner='DequeAllocation', kind='constructor', file=file, context=ctx, function=r['function'],
                                  expression='Allocation', line=r['line']))
            elif re.search(r'(^|::)(swap|replace|take)$', callee) and deque_file(file) and not (
                    # The element exchange of VecDeque::swap moves two initialized
                    # slots of one allocation; it names no charge word.
                    callee == 'ptr::swap' and compact(d.get('arguments', '')) == 'self.slot(a),self.slot(b)'):
                found.append(dict(owner='VecDeque', kind='swap', file=file, context=ctx, function=r['function'],
                                  expression=callee + '(' + compact(d.get('arguments', '')) + ')', line=r['line']))
            elif callee.endswith('Vec::from_raw_parts') and not re.match(r'(::)?(alloc|std)::', callee) or (
                    callee == 'Self::from_raw_parts' and ctx == 'Vec'):
                found.append(dict(owner='Vec', kind='raw-call', file=file, context=ctx, function=r['function'],
                                  expression=callee, line=r['line']))
            elif re.search(r'(^|::)(swap|replace|take)$', callee) and vec_file(file):
                found.append(dict(owner='Vec', kind='swap', file=file, context=ctx, function=r['function'],
                                  expression=callee + '(' + compact(d.get('arguments', '')) + ')', line=r['line']))
            elif callee.endswith('::from_raw_parts') and ('boxed::Box' in callee or callee == 'Box::from_raw_parts'
                                                         or (callee == 'Self::from_raw_parts' and ctx == 'Box')):
                found.append(dict(owner='Box', kind='raw-call', file=file, context=ctx, function=r['function'],
                                  expression=callee, line=r['line']))
            elif callee.endswith('::into_raw_parts') and ('boxed::Box' in callee or callee == 'Box::into_raw_parts'
                                                         or (callee == 'Self::into_raw_parts' and ctx == 'Box')):
                found.append(dict(owner='Box', kind='extract', file=file, context=ctx, function=r['function'],
                                  expression=callee, line=r['line']))
            elif re.search(r'(^|::)(swap|replace)$', callee) and boxed_file(file):
                raise AssertionError(('swap or replace in a Box owner file', file, r['line'], callee))
        if r['kind'] == 'body' and not file.endswith('proofs.rs'):
            body = compact(r['expression'])
            for m in re.finditer(r'ptr::read\(&([\w.]+)\.(\w+)\)', body):
                owner = 'Buffer' if ctx == 'Buffer' else ('Box' if ctx == 'Box' else None)
                if vec_file(file):
                    owner = 'Vec'
                if deque_file(file):
                    owner = 'VecDeque'
                if owner and m.group(2) in OWNERS[owner]:
                    found.append(dict(owner=owner, kind='extract', file=file, context=ctx, function=r['function'],
                                      expression='ptr::read(&' + m.group(1) + '.' + m.group(2) + ')', line=r['line']))
            for m in re.finditer(r'(?<![\w:])((?:crate::boxed::)?Box|Self)::(' + '|'.join(UNSAFE_BOX_FNS) + r')\(', body):
                if m.group(1) == 'Self' and ctx != 'Box':
                    continue
                if (r['function'], m.group(2)) == (m.group(2), m.group(2)):
                    continue
                found.append(dict(owner='Box', kind='unsafe-call', file=file, context=ctx, function=r['function'],
                                  expression=m.group(1) + '::' + m.group(2), line=r['line']))
            # A method call of into_raw_parts takes a Vec's charge out (the Box
            # form is the associated function, matched above as a protocol call).
            for _ in re.finditer(r'\.into_raw_parts\(\)', body):
                found.append(dict(owner='Vec', kind='extract', file=file, context=ctx, function=r['function'],
                                  expression='.into_raw_parts()', line=r['line']))
    # A borrow or pattern binding of a Vec storage word only as an argument of a
    # recorded exchange on the same line.
    exchanged = {(s['file'], s['line']) for s in found if s['kind'] == 'swap'}
    for file, line, kind in vec_borrows:
        assert (file, line) in exchanged and kind == 'field_borrow', ('borrow of a charge field', file, line)
    for (owner, file, ctx, function, ctor), items in literals.items():
        found.append(dict(owner=owner, kind='constructor', file=file, context=ctx, function=function,
                          expression=ctor + '{' + ','.join(compact(x['detail']['field']) for x in items) + '}',
                          line=items[0]['line']))
    for path in sorted((Path(root) / 'src').rglob('*.rs')):
        rel = str(path.relative_to(root))
        if rel.endswith('proofs.rs'):
            continue
        text = strip_comments(path.read_text())
        for m in re.finditer(r'\bmacro_rules!\s*(\w+)', text):
            inner = text[m.end():block_end(text, text.index('{', m.end()))]
            if re.search(r'from_raw_parts|CallRelease|into_inner_unchecked|into_raw_parts', inner) and 'boxed' in inner + rel:
                found.append(dict(owner='Box', kind='macro', file=rel, context='', function=m.group(1), expression='',
                                  line=text[:m.start()].count('\n') + 1, body=sha(compact(inner))))
            elif re.search(r'(?<!alloc::vec::)Vec::from_raw_parts|\.into_raw_parts\(\)', inner) or (
                    (vec_file(rel) or deque_file(rel)) and re.search(r'from_raw_parts|into_raw_parts|ptr::read|\.ptr\b|\.cap\b|\.policy\b', inner)):
                found.append(dict(owner='Vec', kind='macro', file=rel, context='', function=m.group(1), expression='',
                                  line=text[:m.start()].count('\n') + 1, body=sha(compact(inner))))
    count = {}
    for s in sorted(found, key=lambda s: (s['file'], s['line'], s['kind'], s['expression'])):
        base = (s['owner'], s['kind'], s['file'], s['context'], s['function'], s['expression'])
        count[base] = count.get(base, 0) + 1
        s['key'] = base + (count[base],)
    return found


def bodies(rows):
    """(file, context, function) -> sha256 of the compacted body, from the inventory's body rows."""
    out = {}
    for r in rows:
        if r['kind'] == 'body':
            key = (r['file'], compact(r['context']).split('<')[0], r['function'])
            out.setdefault(key, []).append(sha(compact(r['expression'])))
    return out


def proof_items(root, file=PROOFS):
    """Every fn of a proof file: name -> (compacted item, assertion lines, cover count, is harness)."""
    text = strip_comments((Path(root) / file).read_text())
    out = {}
    for m in re.finditer(r'((?:#\[[^\]]*\]\s*)*)fn\s+(\w+)\s*[<(]', text):
        item = text[m.start():block_end(text, text.index('{', m.end()))]
        # A repeated name (a trait method of a harness-local type) gets the
        # suffix @2, @3, .. in file order, so every item stays pinned.
        name, k = m.group(2), 1
        while name in out:
            k += 1
            name = f'{m.group(2)}@{k}'
        out[name] = dict(sha=sha(compact(item)), harness='#[kani::proof]' in m.group(1), text=item,
                               std='#[cfg(feature="std")]' in compact(m.group(1)),
                               unrolled=compact(UNROLLED_MARK) in compact(m.group(1)),
                               unwind=re.findall(r'#\[kani::unwind\((\d+)\)\]', compact(m.group(1))),
                               assertions=[l.strip() for l in item.splitlines() if 'assert' in l],
                               covers=item.count('kani::cover!'))
    # Proof-file macros (case generators of the macro-site harnesses), pinned as items too.
    for m in re.finditer(r'\bmacro_rules!\s*(\w+)', text):
        item = text[m.start():block_end(text, text.index('{', m.end()))]
        out['macro:' + m.group(1)] = dict(sha=sha(compact(item)), harness=False, std=False, unrolled=False, unwind=[], assertions=[],
                                          covers=item.count('kani::cover!'), text=item)
    return text, out


def reach(items, name):
    """The text of a proof-file item and of every proof-file fn or macro it names, transitively."""
    seen, todo, text = set(), [name], ''
    while todo:
        n = todo.pop()
        if n in seen or n not in items:
            continue
        seen.add(n)
        body = items[n]['text']
        text += body
        for other in items:
            base = other[len('macro:'):] if other.startswith('macro:') else other.split('@')[0]
            suffix = '!' if other.startswith('macro:') else '('
            if other not in seen and re.search(r'\b' + re.escape(base) + r'\s*(::<[^>]*>)?\s*' + re.escape(suffix), body):
                todo.append(other)
    return text


def check_harnesses(root, pins):
    """Each proof file: no assumption or stub, its harness set is the listed one, every item pinned."""
    out = dict(harnesses=[], proof_sha={})
    for file, module in PROOF_FILES.items():
        text, items = proof_items(root, file)
        assert 'kani::assume' not in text and 'any_where' not in text, 'a charge harness restricts its inputs'
        assert not re.search(r'\bstub\b|kani::stub', text), 'a charge harness stubs a product function'
        harnesses = sorted(n for n, i in items.items() if i['harness'])
        listed = sorted(x[len(module):] for x in harness_names() if x.startswith(module))
        assert harnesses == listed, ('charge harness set changed', file, harnesses, listed)
        # The std-gated harnesses are exactly the ones run with `--features std`.
        gated = sorted(module + n for n in harnesses if items[n]['std'])
        assert gated == sorted(x for x in STD_HARNESSES if x.startswith(module)), ('std-gated harness set changed', file, gated)
        # The harnesses marked UNROLLED_MARK are exactly the listed unrolled ones,
        # each with its pinned unwind bound, and none of them is std-gated.
        marked = sorted(module + n for n in harnesses if items[n]['unrolled'])
        assert marked == sorted(x for x in UNROLLED_HARNESSES if x.startswith(module)), ('unrolled harness set changed', file, marked)
        for x in marked:
            item = items[x[len(module):]]
            assert item['unwind'] == [str(UNROLLED_HARNESSES[x][0])] and not item['std'], ('unrolled harness bound changed', x, item['unwind'])
        # Each harness of a macro site reaches an expansion of that macro.
        for k, e in SITES.items():
            if k[1] != 'macro' or e['disposition'] != 'harness':
                continue
            for x in e['harnesses']:
                if x.startswith(module):
                    reached = compact(reach(items, x[len(module):]))
                    assert all(tok in reached for tok in MACRO_TOKENS[k[4]]), ('macro site harness does not expand the macro', k[4], x)
        current = {n: i['sha'] for n, i in items.items()}
        expected = pins.get(file, {})
        assert current == expected, ('charge harness or helper changed', file,
                                     {n for n in set(current) | set(expected) if current.get(n) != expected.get(n)})
        for n in harnesses:
            assert items[n]['covers'] >= 1 or any(items[c]['covers'] for c in items if not items[c]['harness']), ('harness without cover', n)
        out['harnesses'] += [module + n for n in harnesses]
        out['proof_sha'][file] = sha(compact(text))
    return out


def report(root=ROOT, out=None, pins=None, body_pins=None, table=None):
    from caller_bindings import inventory
    root = Path(root)
    out = Path(out) if out else root / 'target/verification/charge-closure'
    out.mkdir(parents=True, exist_ok=True)
    rows = inventory(root, out)
    table = SITES if table is None else table
    pins = PINS if pins is None else pins
    body_pins = PIN_BODIES if body_pins is None else body_pins
    ledger = ledger_writers(rows)
    text_ledger_checks(root)
    sites = charge_sites(root, rows)
    keys = [s['key'] for s in sites]
    assert len(keys) == len(set(keys)), 'duplicated charge site key'
    missing = [k for k in keys if k not in table]
    assert not missing, ('charge site without an entry', missing)
    extra = [k for k in table if k not in set(keys)]
    assert not extra, ('charge entry names no site', extra)
    harness = check_harnesses(root, pins)
    # Pinned bodies: every function holding a harness-mapped site or a CHARGE_ROWS row.
    found = bodies(rows)
    # Macro sites are pinned by their macro text (PIN_MACROS), not by an inventory body.
    macro_keys = {(k[2], k[3], k[4]) for k in table if k[1] == 'macro'}
    pinned_functions = ({(k[2], k[3], k[4]) for k, e in table.items() if e['disposition'] == 'harness'} | set(CHARGE_ROWS)) - macro_keys
    macros = {s['file'] + '|' + s['function']: s['body'] for s in sites if s['kind'] == 'macro'
              and table.get(s['key'], {}).get('disposition') == 'harness'}
    assert macros == PIN_MACROS, ('pinned macro body changed', sorted(k for k in set(macros) | set(PIN_MACROS)
                                                                   if macros.get(k) != PIN_MACROS.get(k)))
    current = {key: found.get(key) for key in sorted(pinned_functions)}
    assert all(v for v in current.values()), ('pinned function missing', [k for k, v in current.items() if not v])
    # Several functions of one file can share a key (impls of Box<CStr>, Box<OsStr>
    # and Box<Path>); the key then pins the sorted list of all their bodies.
    current = {'|'.join(k): v[0] if len(v) == 1 else sorted(v) for k, v in current.items()}
    assert current == body_pins, ('pinned function body changed', sorted(k for k in set(current) | set(body_pins)
                                                                         if current.get(k) != body_pins.get(k)))
    safety_docs(root)
    owners = {}
    for owner in OWNERS:
        mine = [(k, table[k]) for k in keys if k[0] == owner]
        owners[owner] = dict(sites=len(mine), harness=sum(e['disposition'] == 'harness' for _, e in mine),
                             open=[dict(key=list(k), reason=e['reason']) for k, e in mine if e['disposition'] == 'open'],
                             excluded=[dict(key=list(k), reason=e['reason']) for k, e in mine if e['disposition'] == 'excluded'],
                             trust=[dict(key=list(k), doc=list(e['doc'])) for k, e in mine if e['disposition'] == 'trust'],
                             harnesses=sorted({x for _, e in mine if e['disposition'] == 'harness' for x in e['harnesses']}),
                             statically_closed=all(e['disposition'] in ('harness', 'trust') for _, e in mine))
    # A member of the joint group is statically closed only with the whole group.
    group_static = all(e['disposition'] in ('harness', 'trust') for k, e in table.items() if k[0] in GROUP + GROUP_DEPENDS)
    for owner in GROUP:
        owners[owner]['statically_closed'] = group_static
    result = dict(status='pass', ledger=ledger, sites=len(sites), owners=owners, harnesses=harness['harnesses'],
                  group=dict(members=list(GROUP), statically_closed=group_static,
                             blocking=[dict(key=list(k), disposition=e['disposition'], reason=e.get('reason'))
                                       for k, e in table.items() if k[0] in GROUP and e['disposition'] not in ('harness', 'trust')]),
                  rows={'|'.join(k): dict(kind=v[0], owner=v[1], harnesses=[qualify(x) for x in v[2]],
                                          instantiation='; '.join(INSTANTIATIONS.get(x.rsplit('::', 1)[-1], DEFAULT_INSTANTIATION)
                                                                  for x in v[2]))
                        for k, v in CHARGE_ROWS.items()},
                  unrolled=[dict(key=list(k), harnesses=e['harnesses'], basis=e['basis']) for k, e in table.items() if 'basis' in e],
                  controls=sorted(CONTROLS), note='Writer sets from the scanner inventory (the instantiated-kani owner-closure '
                  'mechanism), Kani harnesses on the real functions for the listed instantiations; the owner-credit projection is not used.')
    (out / 'summary.json').write_text(json.dumps(result, indent=1) + '\n')
    return result


def harness_names():
    """Every charge harness named by SITES or CHARGE_ROWS, with its module path."""
    return sorted({x for e in SITES.values() if e['disposition'] == 'harness' for x in e['harnesses']}
                  | {qualify(n) for _, _, hs in CHARGE_ROWS.values() for n in hs})


def closed(owner, verified, table=None):
    """The owner is closed: every site is mapped to harnesses that all verified, or is a
    public unsafe caller promise stated in its # Safety section (checked by safety_docs).
    A member of GROUP is closed only when every site of every member is."""
    table = SITES if table is None else table
    members = GROUP + GROUP_DEPENDS if owner in GROUP else (owner,)
    entries = [e for k, e in table.items() if k[0] in members]
    return bool(entries) and all(e['disposition'] == 'trust' or (e['disposition'] == 'harness' and
                                 all('kani:' + x in verified for x in e['harnesses'])) for e in entries)


def trusted(owner):
    """The public unsafe functions whose caller promise the owner's closure relies on."""
    members = GROUP + GROUP_DEPENDS if owner in GROUP else (owner,)
    return sorted({e['doc'] for k, e in SITES.items() if k[0] in members and e['disposition'] == 'trust'})


def closure_controls():
    """What-if controls of the group closure (no Kani run): with every open and excluded
    group site taken as harnessed and every harness verified, the group closes; it does
    not close when one intra-group harness is missing, nor when an external creation
    site is open again."""
    every = {'kani:' + x for x in harness_names()}
    filled = {k: (h(*NEW) if k[0] in GROUP and e['disposition'] in ('open', 'excluded') else e) for k, e in SITES.items()}
    results = []
    assert closed('Box', every, filled) and closed('Vec', every, filled), 'group does not close in the what-if table'
    for name, verified, table, expected in (
            ('group-without-one-intra-group-harness', every - {'kani:' + VEC_FROM_BOX[0]}, filled, False),
            ('group-without-the-box-drop-harness', every - {'kani:' + H + 'box_try_new_in_owned'}, filled, False),
            ('group-without-a-buffer-harness', every - {'kani:' + H + BUFFER[0]}, filled, False),
            ('group-with-external-creation-open',  every,
             {**filled, ('Vec', 'raw-call', 'src/deque.rs', 'VecDeque', 'into_vec', 'Vec::from_raw_parts', 1):
              d('open', 'what-if: a creation from an external owner')}, False),
            ('group-without-a-deque-harness', every - {'kani:' + DQ_GROW[1]}, filled, False)):
        got = [closed(o, verified, table) for o in GROUP]
        assert not any(got) if not expected else all(got), ('group closure control not refused', name)
        results.append(dict(name=name, refused=True))
    return results


def safety_clause(root, file, name):
    """The `# Safety` section of the `pub unsafe fn name` of `file` states the TRUST_DOCS clause.
    Raises when the fn is missing, duplicated or not a public unsafe fn."""
    clause = TRUST_DOCS[(file, name)]
    lines = (Path(root) / file).read_text().splitlines()
    heads = [i for i, line in enumerate(lines) if re.match(r'\s*pub unsafe fn ' + re.escape(name) + r'\s*[(<]', line)]
    assert len(heads) == 1, ('public unsafe fn of a trust site missing or duplicated', file, name)
    i = heads[0] - 1
    while i >= 0 and lines[i].strip().startswith('#['):
        i -= 1
    doc = []
    while i >= 0 and lines[i].strip().startswith('///'):
        doc.insert(0, lines[i].strip()[3:].strip())
        i -= 1
    if '# Safety' not in doc:
        return False
    return clause in ' '.join(doc[doc.index('# Safety') + 1:])


def stated_safety_clauses(root):
    """The TRUST_DOCS functions whose `# Safety` section states the clause on this source.
    The certificate marks each as verified (premise_status.TRUST_DOC); a row bound to the
    trust-boundary item public-unsafe-caller needs the mark of its function (step 6 row
    bindings, owner approval of 2026-12-02)."""
    return sorted(key for key in TRUST_DOCS if safety_clause(root, *key))


def safety_docs(root):
    """Each trust site's function is a `pub unsafe fn` whose `# Safety` section states its pinned clause."""
    used = {e['doc'] for e in SITES.values() if e['disposition'] == 'trust'}
    assert used == set(TRUST_DOCS), ('trust document set changed', sorted(used ^ set(TRUST_DOCS)))
    for file, name in TRUST_DOCS:
        assert safety_clause(root, file, name), ('the # Safety section does not state the charge requirement', file, name)


def trust_row_controls(root=ROOT):
    """A trust-boundary credit row (premise_status.TRUST_BOUNDARY_ROWS) returns to stated
    when its function's `# Safety` section no longer states the TRUST_DOCS clause, and a
    row outside the listed functions is never trust-boundary."""
    import premise_status as ps
    root = Path(root)
    results = []
    site = dict(file='src/boxed/owned.rs', context='Box < T , P >', function='from_raw_parts')
    vec_site = dict(file='src/vec/ownership.rs', context='Vec < T , P , L >', function='from_raw_parts')
    base = {'transferred_credit'}
    marks = {ps.TRUST_DOC + f + '|' + n for f, n in stated_safety_clauses(root)}
    assert ps.disposition('transferred_credit', base | marks, None, site) == ps.TRUSTED, 'trust row not bound on the source'
    assert ps.disposition('transferred_credit', base | marks, None, vec_site) == ps.TRUSTED, 'trust row not bound on the source'
    for name, file, old, new, row in (
            ('trust-row-without-box-clause', 'src/boxed/owned.rs',
             '/// Its metadata must be valid. `policy` must own the existing charge for the\n',
             '/// Its metadata must be valid. `policy` must hold the storage for the\n', site),
            ('trust-row-without-vec-clause', 'src/vec/ownership.rs',
             '    /// The budget of `policy` must already hold a charge of exactly\n',
             '    /// The budget of `policy` must already hold storage for\n', vec_site)):
        with tempfile.TemporaryDirectory(prefix='jzap-trust-row-') as tmp:
            work = Path(tmp)
            shutil.copytree(root / 'src', work / 'src')
            path = work / file
            text = path.read_text()
            assert text.count(old) == 1, ('control anchor requires review', name)
            path.write_text(text.replace(old, new))
            marks = {ps.TRUST_DOC + f + '|' + n for f, n in stated_safety_clauses(work)}
            got = ps.disposition('transferred_credit', base | marks, None, row)
            assert got == ps.STATED_NOT_PROVED, ('trust row control not refused', name, got)
            results.append(dict(name=name, refused=True, disposition=got))
    # Not trust-boundary: from_raw (its policy literal is library code), and a credit
    # row of another contract inside a listed function.
    marks = {ps.TRUST_DOC + f + '|' + n for f, n in stated_safety_clauses(root)}
    raw = dict(file='src/boxed/owned.rs', context='Box < T >', function='from_raw')
    for name, contract, row in (
            ('trust-row-unlisted-function', 'transferred_credit', raw),
            ('trust-row-other-contract', 'released_credit', site)):
        got = ps.disposition(contract, base | {contract} | marks, None, row)
        assert got != ps.TRUSTED, ('trust row control not refused', name, got)
        results.append(dict(name=name, refused=True, disposition=got))
    # from_raw is instantiated-kani+trust (owner approval of 2026-12-08) only with the
    # caller's clause stated and the policy determinism harnesses and control verified.
    import policy_spec
    facts = {'kani:' + h for h in policy_spec.harness_names()} | {'kani-control:' + policy_spec.CONTROL}
    assert ps.disposition('transferred_credit', base | marks | facts, None, raw) == ps.INSTANTIATED_TRUST, 'mixed row not bound on the source'
    unmetered = 'kani:' + policy_spec.HARNESS_MODULE + '::' + policy_spec.SIMPLE[('Unmetered', 'budget')]
    for name, verified in (
            ('kani-trust-row-without-harness', base | marks | facts - {unmetered}),
            ('kani-trust-row-without-control', base | marks | facts - {'kani-control:' + policy_spec.CONTROL})):
        got = ps.disposition('transferred_credit', verified, None, raw)
        assert got == ps.STATED_NOT_PROVED, ('mixed row control not refused', name, got)
        results.append(dict(name=name, refused=True, disposition=got))
    old = '    /// Same storage and ownership conditions as from_raw_parts, without a budget charge.\n'
    with tempfile.TemporaryDirectory(prefix='jzap-trust-row-') as tmp:
        work = Path(tmp)
        shutil.copytree(root / 'src', work / 'src')
        path = work / 'src/boxed/owned.rs'
        text = path.read_text()
        assert text.count(old) == 1, ('control anchor requires review', 'kani-trust-row-without-clause')
        path.write_text(text.replace(old, '    /// Same storage and ownership conditions as from_raw_parts.\n'))
        changed = {ps.TRUST_DOC + f + '|' + n for f, n in stated_safety_clauses(work)}
        got = ps.disposition('transferred_credit', base | changed | facts, None, raw)
        assert got == ps.STATED_NOT_PROVED, ('mixed row control not refused', 'kani-trust-row-without-clause', got)
        results.append(dict(name='kani-trust-row-without-clause', refused=True, disposition=got))
    return results


def controls(root=ROOT, out=None):
    """The scanner refuses each listed defect on a copy (rule controls 1, 2 and 6)."""
    root = Path(root)
    out = Path(out) if out else root / 'target/verification/charge-closure/controls'
    results = []

    def mutate(name, file, old, new, message):
        with tempfile.TemporaryDirectory(prefix='jzap-charge-') as tmp:
            work = Path(tmp)
            shutil.copytree(root / 'src', work / 'src')
            path = work / file
            text = path.read_text()
            assert text.count(old) == 1, ('control anchor requires review', name)
            path.write_text(text.replace(old, new))
            try:
                report(work, out / name)
            except AssertionError as error:
                assert message in str(error), ('control refused for another reason', name, str(error)[:300])
                results.append(dict(name=name, refused=True, reason=str(error)[:200]))
                return
            raise AssertionError(('control not refused', name))
    mutate('new-charge-field-writer', 'src/boxed/buffer.rs', '        self.len = Checked::new(needed);\n        Ok(())\n    }\n    #[inline]\n    pub(super) fn append(',
           '        self.len = Checked::new(needed);\n        self.layout = Layout::new::<T>();\n        Ok(())\n    }\n    #[inline]\n    pub(super) fn append(',
           'charge site without an entry')
    mutate('ledger-writer-outside-verified', 'src/budget.rs', '    pub const fn limit(&self) -> usize {\n        self.limit\n',
           '    pub const fn limit(&self) -> usize {\n        self.available.set(0);\n        self.limit\n',
           'ledger word writer set changed')
    mutate('harness-assumes', PROOFS, '    let ledger = MemoryBudget::new(kani::any());\n',
           '    let ledger = MemoryBudget::new(kani::any());\n    kani::assume(ledger.limit() < 64);\n',
           'restricts its inputs')
    mutate('vec-new-charge-field-writer', 'src/vec.rs',
           '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n        self.try_shrink_to(self.len.get())\n',
           '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n        self.cap = self.cap;\n'
           '        self.try_shrink_to(self.len.get())\n',
           'charge site without an entry')
    mutate('vec-harness-assumes', VEC_PROOFS, '    let ledger = MemoryBudget::new(kani::any());\n',
           '    let ledger = MemoryBudget::new(kani::any());\n    kani::assume(ledger.limit() < 64);\n',
           'restricts its inputs')
    mutate('vec-storage-word-borrowed', 'src/vec.rs',
           '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n        self.try_shrink_to(self.len.get())\n',
           '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n        let _words = &mut self.cap;\n'
           '        self.try_shrink_to(self.len.get())\n',
           'borrow of a charge field')
    mutate('shared-key-body-changed', 'src/boxed/foreign.rs',
           '            let replacement = Self::try_from_path_in(source.as_ref(), self.policy.try_clone()?)?;\n',
           '            let replacement = Self::try_from_path_in(source.as_ref(), self.policy.try_clone()?).map_err(|e| e)?;\n',
           'pinned function body changed')
    mutate('std-harness-ungated', PROOFS, '#[cfg(feature = "std")]\n#[kani::proof]\n#[kani::unwind(5)]\nfn box_os_str_local() {\n',
           '#[kani::proof]\n#[kani::unwind(5)]\nfn box_os_str_local() {\n', 'std-gated harness set changed')
    # Unrolled harnesses (owner approval of 2026-12-06): a listed harness without
    # its mark, or with another unwind bound, is refused.
    mutate('unrolled-harness-unmarked', DEQUE_PROOFS,
           '#[cfg(not(jzap_loop_contracts))]\n#[kani::proof]\n#[kani::unwind(8)]\nfn deque_try_clone_from_exchange_fixed() {\n',
           '#[kani::proof]\n#[kani::unwind(8)]\nfn deque_try_clone_from_exchange_fixed() {\n', 'unrolled harness set changed')
    mutate('unrolled-harness-bound-changed', DEQUE_PROOFS,
           '#[cfg(not(jzap_loop_contracts))]\n#[kani::proof]\n#[kani::unwind(8)]\nfn deque_try_clone_from_exchange_fixed() {\n',
           '#[cfg(not(jzap_loop_contracts))]\n#[kani::proof]\n#[kani::unwind(2)]\nfn deque_try_clone_from_exchange_fixed() {\n',
           'unrolled harness bound changed')
    mutate('unrolled-mark-on-another-harness', DEQUE_PROOFS,
           '#[kani::proof]\n#[kani::unwind(5)]\nfn deque_try_clone_fixed() {\n',
           '#[cfg(not(jzap_loop_contracts))]\n#[kani::proof]\n#[kani::unwind(5)]\nfn deque_try_clone_fixed() {\n',
           'unrolled harness set changed')
    # Macro sites (follow-up of 2026-12-01).
    mutate('macro-harness-removed', PROOFS,
           '#[kani::proof]\n#[kani::unwind(5)]\nfn box_downcast_local() {\n    let ledger = local();\n    downcast_any(&ledger);\n}\n',
           '', 'charge harness set changed')
    mutate('macro-harness-without-expansion', PROOFS, '        let pinned = crate::pin_box_unsize!(pinned => [T]);\n',
           '        let pinned = Box::into_pin(unsafe { super::Pinned::into_inner_unchecked(pinned) }.into_slice());\n',
           'macro site harness does not expand the macro')
    mutate('macro-body-changed', 'src/boxed/owned.rs', '        let __coerced: *mut $target = __ptr.as_ptr();\n',
           '        let __coerced: *mut $target = __ptr.as_ptr().cast();\n', 'pinned macro body changed')
    # Step 6: the deque module.
    mutate('deque-new-charge-field-writer', 'src/deque.rs',
           '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n        self.try_shrink_to(self.len())\n',
           '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n        self.cap = self.cap;\n'
           '        self.try_shrink_to(self.len())\n',
           'charge site without an entry')
    mutate('deque-storage-word-borrowed', 'src/deque.rs',
           '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n        self.try_shrink_to(self.len())\n',
           '    pub fn try_shrink_to_fit(&mut self) -> Result<(), Error> {\n        let _words = &mut self.cap;\n'
           '        self.try_shrink_to(self.len())\n',
           'borrow of a charge field')
    mutate('constructor-body-changed', 'src/boxed.rs', '        let ptr = match storage::allocate(Layout::new::<T>(), policy.budget()) {\n',
           '        let ptr = match storage::allocate(Layout::new::<T>(), crate::budget::Accounting::Unmetered) {\n',
           'pinned function body changed')
    # Owner approval of 2026-12-08: a changed release in Strong::try_from_box_with.
    mutate('strong-from-box-release-changed', 'src/shared/convert.rs', '                source_policy.budget(),\n',
           '                crate::budget::Accounting::Unmetered,\n', 'pinned function body changed')
    mutate('safety-doc-without-charge', 'src/vec/ownership.rs',
           '    /// The budget of `policy` must already hold a charge of exactly\n',
           '    /// The budget of `policy` must already hold storage for\n',
           'does not state the charge requirement')
    mutate('trust-site-not-public-unsafe', 'src/boxed/owned.rs',
           '    pub unsafe fn from_raw_parts(ptr: NonNull<T>, policy: P) -> Self {\n',
           '    pub(crate) unsafe fn from_raw_parts(ptr: NonNull<T>, policy: P) -> Self {\n',
           'public unsafe fn of a trust site missing')
    return results


# sha256 of each compacted, comment-stripped item of the proof file.
PIN_HARNESSES = {
    'assume_init': 'e439eedd528e1691864f3a67f9a1c6d48705f3e7ce07269981cd530861b71198',
    'assume_init_slice': 'cbce3dadc288e2d620a92c76cb06465423679f0cd1d4f066d96e02eb3ed9c6eb',
    'box_assume_init_local': '900e0529f720833b9d7c5f2a653e88f7b3da1e706042f8b3c6da896f91190e41',
    'box_c_str_local': 'd17676d10ca647a0590e987a0bd44e97ac1ada38a01f48a912d6c68d44da7a4a',
    'box_c_str_try_clone_from_local': 'eae2e6a37df65d054a9d960298d89b4237f8afdd4819fedd2f5106132ed42c00',
    'box_call_with_local': '244914c509269e8f91d16928555b5e38075e99bf273fb7d218c7ca37dc4cc926',
    'box_downcast_local': '7d523f37069316fa64e6e6f5a61c2f0c191572bb04cd42738a3ebe548d23bc2c',
    'box_error_downcast_local': '6f35c2c95b7c2a8ba20968e3ae608935ecd8955b422e02bedcb6299d1ec4df58',
    'box_into_boxed_slice_and_array_local': '3f705895a11f4208ce2bec59fbd0872c9efddb22c22722d71208a3a99d80f2f5',
    'box_into_inner_local': '4ac237b728f2d7c99ceaaab3749c2a62a7697749b02c6f7bf927a03758c82468',
    'box_leak_local': '0bc5651548d389e32c1bc81f7b0c611860f21db6de3feed9331b594738098712',
    'box_os_str_local': '317e1cb97a34bc4191f3f6e11004dbeb5a5f8668e4f8407d6605f02ec96fa986',
    'box_os_str_try_clone_from_local': '99badfb1926b6fdd565d9e44c5dc01441d64d5d227e6ad1bca9b2620583e2820',
    'box_os_string_and_path_buf_local': '1990430fd5976aab8124593a13d798624db604a954528c1101db9a89c8ed4a00',
    'box_path_try_clone_from_local': '62cc9b903579a01fa3d2016be14c0d8a0145a067f49f38bcf68aa18ba95ce8be',
    'box_pin_unsize_local': '7568ef59958ed2bc38c3259d90c3d7d440d0daa77364eb65b0a0965f5a6826b9',
    'box_pinned_local': '5ad40293fb46a9692d1c85b524c1011d1ac29b8e1d7a965e3259ef3f63d7255f',
    'box_pinned_unmetered_std': '50c9212de39519f3319667ffb93bfe2fc6357d8aa97f8f01ec702956ae79de1f',
    'box_slice_empty_in_local': '8691acbd969974583b1675fde268e5d1c2033ca52b5ecf7b965487570b10ecea',
    'box_slice_into_iter_local': 'f48cfe1c03106a185201750ceb4666cef4326bd7d47817360e472a23d6ae5fd6',
    'box_slice_try_clone_from_local': '0402e6e9b4c8be0b88d62d67029b97e0e424a592daae4bc792bccdc6c6d13b2d',
    'box_slice_try_copy_from_slice_in_local': '7aba0c5fa5e8c6b1392c10ce5088e0a429d773a8c1ab8023c2b9ae7806671775',
    'box_slice_try_from_std_vec_in_local': 'a3be76faae01d1ff0ba805ff317bfac3168c486a529ed0d21ec3c22ba217d1e7',
    'box_slice_try_init_slice_in_local': '9218c4f6a2c59330ab2ae784bb73c014aae201944cc8b2e3e065a1528641d25d',
    'box_slice_try_new_uninit_and_zeroed_slice_in_local': '72fb66f0d26c3527a92b3c4ff7044f38b8c2cfcf936c3e6118330e213980596d',
    'box_str_from_chars_local': '6272c8c811847a69e0ce8702f97c4d0e24b3d6efc567b44170f7feb2f3050c95',
    'box_str_from_std_string_local': '68811b853fe5f94ada6dcab2ff63d45925daa46993bfb00df08e2f15519c7e15',
    'box_str_from_texts_local': '4c070b33214b4cf3e44c4254aaa54dcf384d6e6656916643d5d9fbc85e6de3cc',
    'box_str_from_two_chars_local': '796318b85caa5ea810e05954f746febd9b5558f88d8d3279c8ab4a9c74a7b501',
    'box_str_local': '665c4486d066edba74ecf3f7859e6e2b33aa9dbabf3096e26570d2a77ed4786a',
    'box_str_try_clone_from_local': 'de943a1644019f0152256dd4511ce05bf0380ae663be7cf6a6b86d6697c7bc9d',
    'box_string_conversions_local': '8782422465e464ad964c57de3f07d2347ed80abb57d5df02ef0e71e2cbd6a416',
    'box_take_and_write_local': 'e7a6a931d195e15083833806b7c5ef9c22bcbbf27763e0d4edc93e70465003ab',
    'box_try_clone_from_local': '004871f086da5e164b608086c4608b695b1d11a0113133916a5a1a24e9eef8d1',
    'box_try_clone_local': '1a9193d501ba733fc75d4fe1f2e478b49da06317f4849b4bfbc65d6729b1e994',
    'box_try_from_std_in_local': '327f57a3c94e1209171a2e7586d1b6d7ca718f535a7e9c9a2e75c232b2017af7',
    'box_try_init_in_local': '2f17564d5e6eb6f246e450235f646556023dc11d99fd6928233e7fbf00b3dc05',
    'box_try_new_in_local': '00a3c0af43a1e90fc1f7ea35fe49efb2c41d02e88709927539b3db444e462579',
    'box_try_new_in_owned': 'd76bc0421b80a046b03c6e1eeee5ac160e3c7b13d9be534694fa2c0a29b2869c',
    'box_try_new_uninit_and_zeroed_in_local': '0685072d58c62227309bbe32193a3d38c43257b13dca8aa3c2a8a668b691ebab',
    'box_unmetered_raw_and_std': '86de43627644d349073a86b9986f30ef1ad027ea63d307998528753bb0e3f3fb',
    'box_unsize_local': '1b24c500c40bb51d9f36c2f75ca2c90135e86cf7d1ec0feaf25a16e9d3e88098',
    'buffer_append_and_finish': 'cb570cbc3ab3bb4a2222f7b3ca5926f39867cae64c4a21ba3ce8a924a7b3b4c7',
    'buffer_append_and_finish_local': '642d072212fbec9ad9535c911b7a98f8d9d4d83e35b3e5ec384c165ddce0e32a',
    'buffer_push_and_drop': '9f5c31f8bfdeb7045e5473693a5fa224ed2afe4ca84acecc610ba2c814e3142d',
    'buffer_push_and_drop_local': '390c6ff5bf2665c24ce43dde78320c8893972e00244acfe98e9de5aa7f685978',
    'buffer_push_and_finish': 'be67e55b7376cbdcc63e9aeb9c54890224372316c200bb2a0645a2a31a1f60af',
    'buffer_push_and_finish_local': '69f96566a2b6e34d36d4fcb0e9b791983e61649b6f32ecde0bcb6af57f35e86b',
    'c_str_conversions': '98c9c5124bb5a71f1e788a24b01c7b51547c9981cadba4520851f67a5eab18fc',
    'call_with_local': '8b4fc17c434ad6193f356a127fc65ee6c84d5fad8649f0f27883abe54e2ad17d',
    'charged': '8153db710a80c5feb12a460a451ae77f79ddfd8083d0434bed512f221c12bbf5',
    'committed': '84f7be48d659d2044b12fe02ad8b8275492feaa5899c11873d9f6a1c0f6e453d',
    'downcast_any': '74ddfc537901b2d27e7381cd74dff0eb87dac39c2dfa2e643a81670a2f3e4ad7',
    'downcast_error': '6279fba10a8b29647ee6447b1ffd398d9562d70f48098d301e7580e0be51775c',
    'empty_in': 'b04b8f36888535a592330a8f4a9098d7d52f1493927106ef09e6b897e29590aa',
    'fixed': 'a934fd9fb6bdf1e771590ceac754e40556c6690908e0e008efabfc560aea1107',
    'fmt': '1748391f28d773d7d991a1e3142a382be517324b298aea1f50b56df4cfa979d3',
    'fmt@2': 'c87cbf1e478a077269c6d574300a0ed54baaf5353cec2a5df0028ad62528d3b3',
    'from_box_fixed': '80ffa43e185cfabfae34d88784e1af65c9bbd0ae684a9a9451e7a920322d9708',
    'from_box_slice_fixed': 'c2c4bf9977131ddf64d194e62b7ec9e27e8668d573be1ee963ec3d0e686f0c4d',
    'from_box_with': '3d839abaa2d338b1d618040491c6214e7c683581868f478952e9e40342a9febd',
    'into_boxed_slice': '37623604cf016da1c9eb7ea93952fe8a2c5c634ea724494439da9bcff0514256',
    'into_inner': 'ee8c4b9b714f919e09f0e6db3b4d97501c3fc360e526beaa04c1a054a868523b',
    'into_iter': 'e64dec72b2d073cab60b85510563d0c22f86d25c8cd9f9c6f17671b038059f6f',
    'leak': '9341608b5b0d2fa597f3d5653c8fd3c990de39b4567b7cddd1cf763871c039e9',
    'local': 'c0412ba4e36784541c4449deb26ad7418973c88dba1dbb5b7396357f3f454efd',
    'macro:downcast_case': 'badc8b81cc0ba17d31762badc511d6eb75699aa0d727933fe41329aabe26bb96',
    'macro:error_case': 'bef136e8fa374926a4d80d05f3358c0bf2d8418b3ee7cf2bd38324a3ba331d2e',
    'os_str_conversions': '3653e685e2f662ebda91ac8241f15a0342f11a46a6570cc35e3e23e751d18150',
    'os_string_and_path_buf': '2ec5f9a2151a186dbe7b880317c7c6e1ee12b442b5df6ce6f20b289e7591a431',
    'pin_unsize': '8f0afb167bb21834875d9d9a9cb224a0781a6715812365d5467b0c5ad358d3a0',
    'pinned': 'd9bb599cab0cc98d5005d0f229ebb5f8fb717ad2746c90d0ee12ff8a2b6cd88b',
    'pinned_std': 'f4349203dd8f785fc6f859f5a70b5264226114f404b54033bb79409896daf701',
    'replaced': 'dff2c1f1aa7bb877bb3ec6d1a5cec622b5a059a84bf3c1940e55b62621c7c803',
    'str_conversions': '8f3dd72543e076fe9e0647a1c75a044942edbb952109037d06359eab23b0dec1',
    'str_from_chars': 'c54de1b1ed0b3e0fde62d7eed430e6ce2a72fbdc39181514b0c951a6d59ec767',
    'str_from_std_string': 'e82688e7c2c0365d9e3c7bf1670934932d890e94a9ee0603b6b22fd07486343d',
    'str_from_texts': '4bf1d84a98e1be46186bc9d6c43e10a43ae01fb359b42f1779d9bbfed774bbb8',
    'string_conversions': 'e8d04220fc5e9ab00bd38b1bd064b7dae7ea6a29a007e328aed976a6449bdc2d',
    'strong_arc_try_from_box_with_fixed': '9fb06c807286295fdabd08c885443614596fc1e6987a73a98854aca4de2e8dd8',
    'strong_rc_slice_try_from_box_with_fixed': '839a77ad664d6203684ad9a51fc54b7ab4ab09772da056857ee5423575580880',
    'strong_rc_try_from_box_with_fixed': '02cd3b06dcc15fd2e5294a586aaa893023e9da714152f18b9dc7d5c3d368f7ff',
    'strong_try_from_box_with_local': '6a222fcf0d5cac9dd14290a89736f33d62e055e76ff52c44f9c82f0e7d74addc',
    'take_and_write': '53e43b565c56042b91e966e0b51a354ad46df0a6c7c532bd8eac7f654e2623b2',
    'try_clone': 'a9945ecf9c55f0a320a7a72ec9ad6543f196326b431b9d0f8102f274933ed545',
    'try_clone@2': '680f0590e61248db89f762440ea1b53b6dd4c9d70db5ecb74590618ab84169a0',
    'try_clone_from_c_str': '97f9284d381dd73369baf6caf2cf89981ca8a041e075b1a485df217390c4ad3a',
    'try_clone_from_os_str': 'e5f65695db3388880f12e3ce940f78d0f681962d59165ebbd6c7e1a6ec70ecb8',
    'try_clone_from_path': '1867395bc490016f28dce64270e4dda87b40e83f1765992aa913c1906f16cc54',
    'try_clone_from_sized': 'ebfa56714bb8b63c08c09d419299f48953e1099bc6c5fadd80b30e10890053e8',
    'try_clone_from_slice': '76e3c149ef6099769875b708b65b238a83e176db9a1a674c9ac26ac244d26daf',
    'try_clone_from_str': '4793ff41518d514935aff192bc488749891b37acad399e4c4a610a4303b62b9e',
    'try_copy_from_slice_in': 'bd340f1fb50e436fcdd7b4752a16cfab5f7657b89b59c7260326e84f98cd8d19',
    'try_from_std_in': '359fb78a27a337517cd472b3d3256c4027ffdb64bdb027710db9e9a8e5062f61',
    'try_from_std_vec_in': '7b4bde0625226e35217e08e82ec4b896269697cb41d29f4f8b3ae2fae7730e0d',
    'try_init_in': 'afcfe50b505dcd6aab5c642641b5a89f9895c7b0bf31b01350d614a3c3d2032e',
    'try_init_slice_in': '6444d1a555dc745ad33268ccbd8b720908b32f456004aec9ddedef05e446ab08',
    'try_new_in': '75a2ea932c607628a4be67e1ff048c95345ff0f531ca9ba3907d20cdc8493dd0',
    'try_new_uninit_in': '2293ffdc910187df4329328c55dda4594da38b05e23509a7baded24cc2ba5a30',
    'try_new_uninit_slice_in': 'f6abe9ac724414fa9eb211be07cb765ede63f0837386521209ed0c024924213e',
    'uncharged': 'e8e0dd2211dd1809b60580157d6af9cd4448f019d4f5d6ba6ed28363158f78f0',
    'unmetered': 'f1eec77c41aec8cadeba333bbf9f8dafc314d8c9f5e5c467050f5c97237b8a57',
    'unsize': '67703357a5afcd275838be5ec2a40f5ee451df58d7ef485887fb226615a3ccaa',
}
# sha256 of each compacted, comment-stripped item of the Vec proof file.
PIN_VEC_HARNESSES = {
    'charged': 'f710ec06d2cf27811e013c75da1d1bfb956289f6fbd9cae57e6ca2b0f3708458',
    'clone_from': '77e384c153be012a78b8aad6aa86a028f1147aea9a4d18f303bdeae05a69cb87',
    'committed': '84f7be48d659d2044b12fe02ad8b8275492feaa5899c11873d9f6a1c0f6e453d',
    'flatten': '6cd9db3cde04f37442c51575e1724a603511c0b811acbab59979a96a6b537af9',
    'from_boxed_slice': '57a4eab96b6d5967a1cbfa61272b1cbc3b5fa116791f4a020dfe0b50e6e5db72',
    'into_boxed_slice': 'd85cd12e2016d641b8851cc94aa55df46006ae85f3e8813d8f9ee1f570adec4d',
    'into_iter_clone_from': '443f0a4dbbaea01a83f7c03b9584d0717553ab35537a068a324bfe1bf6f94172',
    'into_std': 'e4738e11f8ab58872cf86153945c4fe760efd30bba129eb99b882e7506638bd1',
    'leak': '0797259bb106053bd39ff4a421ffb09c8327cdd0cd108b345060c4a2b9e955db',
    'local': 'c0412ba4e36784541c4449deb26ad7418973c88dba1dbb5b7396357f3f454efd',
    'new_in': '9cf5be54c6b6eddd7a13e1834fbfca9a1376d08e46fe19aea0c873ea8dc73390',
    'push': 'a818a5fcf4bdfec7f8c767e75a4b85a3c8c4a017b6630bf2495a80640761d37a',
    'raw_parts': '51a644deb55adba26f3673f39a9c0fc33751317c8c35c37b8fc866e209294b5e',
    'reserve_and_shrink': '760815022fbabcd0ad5ceef35d47cf5a29ff0c8ec1013730e8512eb6c74b3ef2',
    'reuse_larger_buffer': 'f0ce352ea11c751150303544ed6e13588c5d9b4b202effa8237359367ffbc218',
    'try_from_std_in': 'f7e82b916ef829ba2ee1d97bcac3ad92fd86859d7696dfdb16263e5963bc1736',
    'vec_from_boxed_slice_local': '26e28926fd149bdb94e29ddcfaea768ed50e4becc848fc51e056b20234bc2f2f',
    'vec_into_iter_try_clone_from_release_local': 'b2ded9d89e11f7f58f3a0c19f524846e9793eb6e2e83973c50d669392ddc12e4',
    'vec_into_std_local': 'a9ba195a012afa01cc573dfaadf4e5afde2c599af294921e0f53ae24661e9dc3',
    'vec_leak_local': 'c15d1e7a363aba3d32dc74f9200460e962a9494421ce42988aec8eacf241956d',
    'vec_new_in_local': '3135d51f31ed46ac6da4c9b5c9f26b57dcae97b877a30c31d7b97d8c121a3b4d',
    'vec_new_unmetered': '90f5cbe1db883a818bc22621770e49f9da8231fe0bccf79b1dc6767a2a91699a',
    'vec_raw_parts_local': 'beb32d2af7a68100720a1ec3c8445890872209764bf81f9b9b7993dab147cb57',
    'vec_reserve_and_shrink_local': '3d74675a0be25af27c7b88209dfb5fd5818647e692b6579c1b9390660b807495',
    'vec_try_clone_from_charge_local': 'c9f3dacbe01345a00d9758b64a33e808f990762923424924586bc03f5af375b7',
    'vec_try_clone_from_equal_local': '32291eccdc0c4d56719d12e270b2e0838a4ccbc56a6d18c076a4715a29795a12',
    'vec_try_clone_from_release_local': '207ba1df8fca7b97fde9e09b624c3abf1f5eb21584bec7c10e58558e2ce99b91',
    'vec_try_from_std_in_local': '619b7d782afbbeeadf73cb5606b72e32a377313db5e4090a0bf7d13cd867e81a',
    'vec_try_from_std_in_owned': '3a9e25c0b57f58a3815fc29474ddb6d9af5ca5420aa0fa05b99949bbc64e83f0',
    'vec_try_into_boxed_slice_local': '4f6604e97483f07306b83c91915fde6b3803722f31a878d282c06d9256d038c8',
    'vec_try_into_flattened_local': '836e1b937b94000f00802cf5bedb1f47c375347ca34c92f646fb8ae2fd38b810',
    'vec_try_push_local': 'e70ccb0db5a454c518abaa1a78c7d0cbe8d6c0c41c061ca205950a7dbfbe5418',
    'vec_try_reuse_larger_buffer_local': '175689fa86d72be0e4aec146a8764ce539db7f8c58c087fc1d51c946aa697395',
}
# sha256 of each compacted, comment-stripped item of the VecDeque proof file.
PIN_DEQUE_HARNESSES = {
    'charged': 'd58f063044f25d3c97193e2a111214b9b05c31d1aeb252ae7d9f9926ed9b26f4',
    'clone': '56ac5cee27ab6da522bdbcabe681e8211edfb5168fe755b96460cfe2d1d99a48',
    'committed': '84f7be48d659d2044b12fe02ad8b8275492feaa5899c11873d9f6a1c0f6e453d',
    'deque_grow_unwrapped_fixed': '4e3a3b7f5e6ff84528bb55255b638ad248264eed63770b6bdd59e81d8530ad09',
    'deque_grow_wrapped_exact_fixed': 'd9716d370e1370438f01565215a32eab5ea65fd4e98be47ee8438a41142ad487',
    'deque_grow_wrapped_fixed': '8427b9e364e158b14894a501ae1e5a5e6ccf9448c3664d536b765ec6a0e4d573',
    'deque_new_in_local': '94b00d4b1ab88969b5667fb1572ceddfee3128d9d53d0edc60f8d0ca27c5fd61',
    'deque_new_unmetered': 'baf468f63794db29a1dc64a78bd34592c454f1d4a09579b5e8e3a549db0ac952',
    'deque_shrink_fixed': '49070fe669ad81593704428459b473af3644f7a054f369b7e0a0a36bfd0604dd',
    'deque_shrink_wrapped_back_fixed': '2bea0ce516b72710ce9b1b3dfc2c18bf2d301486d34e3fca37d0e04fab27330d',
    'deque_shrink_wrapped_fixed': '0006c63b5cc0e3b8711ce6e2e2e237b8fa481daa8b32d090b19eb5e46c7be381',
    'deque_try_clone_fixed': '555109a6edcdf459c76e987dc8660d17cd9146dbd853cba4bcc6791da441ffdf',
    'deque_try_clone_from_exchange_fixed': 'c7c7bb070fcc9d6770a2d5cc74ddae2a3ac303c255fff5e2592b8ae0bbc30985',
    'deque_try_from_std_in_local': 'd78df7b59dbff8ecfdd9e2ad938ba136d9755bb5d8d631823e7282bf5f6c476d',
    'deque_try_from_std_in_owned': 'ebafe29c3a6ecf3bd377d7080198008bca6104b5cdb883e680605d8bd781be55',
    'deque_vec_round_trip_fixed': '27290b27e5e9ec8302643b6a278402c72fa410aa736a0e6995a5618a242016e2',
    'deque_vec_round_trip_wrapped_fixed': 'ba3521d1e51946a9e1a73d67bb87426662b361274543fe668887d3a9c2b66001',
    'exchange': '58280132d3f9983f6d1f61865bbc352df8b735c0519a4622de93e9bed862f0e3',
    'fixed': 'a934fd9fb6bdf1e771590ceac754e40556c6690908e0e008efabfc560aea1107',
    'from_std': '7f84da0778828b2ea01ea0f082034c174a4ec5c3b98c4dc31eecb9bb71e8a8ee',
    'grow': '45fef9287f0bef5133a22dc92d2800b4f5c4638ce54a32b3d16b7eff453b7310',
    'local': 'c0412ba4e36784541c4449deb26ad7418973c88dba1dbb5b7396357f3f454efd',
    'new_in': '8b3d0cd3afb611e3c9ac36aa75917238ef4d6410b0ffe0c94c653a2efdbde5ef',
    'ring': '9dc0e4ac0c504963d1fe2edb22c25a99c001e39612c91e5b0e586994990edc89',
    'shrink': '223748756680b6aa5e42481191421722e7db8349b1fd2c282552668350b39de8',
    'tokens': 'c603ace7f7dd8d0e05024b233948483caa1c88dafc69aa942169a0b47e661f76',
    'try_clone': '955dd07afb9155054990d96a3e6e1c5da0ed26edb327d1c3591fd64f53e065f7',
    'vec_charged': '6b265e94d1527b9f1b698a94b037d7e89677a4884c2dd8745870b626d8ee0d58',
    'vec_round_trip': 'f45e59cd6e55bd4f786356255378aae558370fd255aea84e7cfcefbde09dc7e4',
}
PINS = {PROOFS: PIN_HARNESSES, VEC_PROOFS: PIN_VEC_HARNESSES, DEQUE_PROOFS: PIN_DEQUE_HARNESSES}
# sha256 of each compacted, comment-stripped macro_rules body of a harness-mapped macro site.
PIN_MACROS = {
    'src/boxed/owned.rs|box_unsize': '7132c1b88094bc32872effe46c655c3c54d96d6797a2a676e6839a977512949f',
    'src/boxed/pinned.rs|pin_box_unsize': 'b2fc80315eeac13786b210cd85d1fbfdcd0d6ff8682ae7b81cb249a11a5ef0da',
    'src/boxed/traits.rs|downcast': '19f38ecb346f358ab6bfc7dfa3f61ce177a9aeab3c007032977c0aa265190389',
    'src/boxed/traits.rs|error_downcast': '31d7547948c9ef5b7193d3173723cda47900278de99b1caf9c5d470dcf3ab55f',
}
# sha256 of each compacted body (inventory body rows) of a pinned function.
PIN_BODIES = {
    'src/boxed.rs|AllocationGuard|drop': 'f0ae92654386f4a7558f397545137b9bf4f6a948be5152172e7411dd16e3ef54',
    'src/boxed.rs|Box|drop': '5c7633317dc7c568fe0f4809cd9a8c8ae4aaf2fc1b8c556f7855efe86964b444',
    'src/boxed.rs|Box|try_clone': '4ca930206b310dffd8c912fca9b4da9f6394ed184e5fe2cd9656d149872a6256',
    'src/boxed.rs|Box|try_clone_from': '8e332494eb37d70ff06458808e62f532dcccc40d3278d2b43f7884a3c82e32be',
    'src/boxed.rs|Box|try_init_in': '8f3a113ccd94048b41757f9c17c30766bd39e1f1946fbda454d0fe70b18a5500',
    'src/boxed.rs|Box|try_new_in': '35dba52da4107d230ff891f1ef254d8a70f19e8478c851d4475236f57e1a1495',
    'src/boxed/buffer.rs|Buffer|drop': '80297191ddef83b40523479b115d2ae497ef70e7b4fd1c95ca549dbf83083200',
    'src/boxed/buffer.rs|Buffer|finish': '0dec96363c8d7f6522a59d65bfc9280dfa2dbe5f3d6dfb8dcad2031481235fc7',
    'src/boxed/buffer.rs|Buffer|new': '182ae783fe5d2d1867154488b4d4da27f841d4120bc43b8ffd9182b23c8a08a2',
    'src/boxed/buffer.rs|Buffer|reserve': '3eee54baa4d9daa18d8136492b39469896cd9a86157856e1f6c4db5659869b5c',
    'src/boxed/call.rs|CallRelease|drop': 'b0a8f4d3e1fb3c8ab186928f688e58b8477e42a3103f0e1b687367e2e4a27d85',
    'src/boxed/call.rs||call_with': '5b0baf6ca74600a87935349e7f7e89056a093107340fcb3da789fd7674405423',
    'src/boxed/foreign.rs|Box|from_bytes_unchecked': ['6aa14a82f0658a6c4002b551a4ea2eb125fdcadca9b6fe6033494a5f11a3f564', 'aebcd930af30ac47626833fece5675dc43258505febb962aec134ff1d6dab169'],
    'src/boxed/foreign.rs|Box|try_clone_from': ['4ceefe693dcff7bc44524ccf333f8765a78eb3651d6490b9d654de883eb3eb2b', '61799ebc7865a61baaaa18a094595d423e8d053e450e52d60dd7ea4b66fffd16', 'c1516fca21953833b48d0b2a5eed9d8db562435ed676011c89e211f66d7276ee'],
    'src/boxed/foreign.rs|Box|try_from_bytes_with_nul': '73f94823a1807bd889fbe5050483c5f7f7da65135be3b709a663c25d5e73b848',
    'src/boxed/foreign.rs|Box|try_from_c_str_in': 'ef61b9e79a72d9a118dce8d7e958b4729fb4f58431ab1943b3fba6de6faa733e',
    'src/boxed/foreign.rs|Box|try_from_os_str': ['4ec17986b28fb7f220ddfda4678aa49a2eccea6b959f4a235356c8c2fdc716ec', 'e51412ec15863def9dab9043c1c2bd5f22ea1535b5b0184f49f56c70ab23fdbe'],
    'src/boxed/foreign.rs|Box|try_from_os_str_in': 'e1a8b6d6864833173b567c325fb86b423d2248a0b6864a6c8fd120ea461f5740',
    'src/boxed/foreign.rs|Box|try_from_std_os_string_in': 'e3a688637fea8ca47d4313654fbcd4395217749696f8c69684d8e8c091a85a28',
    'src/boxed/foreign.rs|Box|try_from_std_path_buf_in': '364073c94c6d82997c380a322d6781a8a8e61fc0fd40aa1c9b39b3b77ec8952e',
    'src/boxed/foreign.rs|Box|try_into_bytes_with_nul': 'b53c1e901640300b646a83823a9a0083f51fabfc2e767facd6e9a1052fecf10b',
    'src/boxed/foreign.rs|Box|try_into_os_str': '3257b7f68d550b06e9ebf6002408fc5896ab0f22fc55dee7fe9b5bed5fc30a1d',
    'src/boxed/owned.rs|Box|assume_init': 'ba745b35e47aaa1d398a0ec6af447d0d2d48614edab2772d14caa1a7f5688cda',
    'src/boxed/owned.rs|Box|from_std': 'ce632783a4585665ab56da1b6841359dcb7aabff2143448c18120fc3a92c975b',
    'src/boxed/owned.rs|Box|into_boxed_slice': 'd728a3debd330e97ccee757e0d1e7e5023255d9ca785154001c89fd50e3f5273',
    'src/boxed/owned.rs|Box|into_inner': '94d8b7fa683d4b9fe9abb535dadc121b29d2e2ae60e966c3c5616e5cdb441de6',
    'src/boxed/owned.rs|Box|into_raw': '53de265a0d9ca0abfcec8d02d34edb1b55bb2c6ca2106aeb6453463b556a5796',
    'src/boxed/owned.rs|Box|into_raw_parts': 'abe0914b876ea0fcb0c7588a2c3842e15ba70b5bc57a614275a8a63547a9c485',
    'src/boxed/owned.rs|Box|into_std': 'd104d75db8f1a93820d7a1b9b57ef8d63511004e5e88ae66c5b189aa0cb0294b',
    'src/boxed/owned.rs|Box|leak': '539df54567e8b0caad01acb423149dd33b5f31510f8842f299f4d154b5680f2e',
    'src/boxed/owned.rs|Box|take': '1eca989e7826cdbe94ae7a1f15ef93f7c892c9426cce45613a3345ad7660c760',
    'src/boxed/owned.rs|Box|try_from_std_in': '722dadfe48a3dbe841504d82e54a0c6c56dafd351e8f5f28bce8766e7644d287',
    'src/boxed/owned.rs|Box|try_new_uninit_in': '2c248c201e8cf583d2563eb6d50d18fa55359205613582f149def8a9a8441509',
    'src/boxed/owned.rs|Box|try_new_zeroed_in': 'b5f7f230bc1fa8188bbae737929c6c3bdf5fdf307bacb5c0e530c5e3c7d9269a',
    'src/boxed/owned.rs|Box|write': '11172d38ec8b257780ada25216b8acc0429ec31d1de056df24f20bca8216b313',
    'src/boxed/pinned.rs|Box|into_pin': 'd06cdce2f495f3e3e6b7041b82e5bf38b0509f58cd6f9caf48752003cb0aa385',
    'src/boxed/pinned.rs|Pinned|as_mut': '372f336dfd80e083148478b026b774656372c9902eea25191dd6ad82f0e77907',
    'src/boxed/pinned.rs|Pinned|as_ref': '1f846e83c15121ee0345d0ccc361363a7900f996d32109c50735ea38fef45d1a',
    'src/boxed/pinned.rs|Pinned|from_std': 'df856ad042a90114d77409d786abd09f4306fa176c7964b2f5485a5e43a0b359',
    'src/boxed/pinned.rs|Pinned|into_std': '843bb4444fd81187a25be89883a27f5d8748e0bfed28e6fe38359146e5c2d75a',
    'src/boxed/slice.rs|Box|assume_init': 'a601c9b7fc9332a16dade5ccc4aaff261cc01cfcba16d8dc024957335072321e',
    'src/boxed/slice.rs|Box|empty_in': '18545077390ccb71e6d2a8c8b3a5e060d1180d652e8fe85ce4aa96da47cdfc29',
    'src/boxed/slice.rs|Box|into_iter': 'a80cb12f8784be24fe10650d48e90307201f76ed6bb678be0d44254a4faf963b',
    'src/boxed/slice.rs|Box|into_std_vec': 'f05689c03661dca8ba12157be616e1d7ef3e95c10edfafdc2e0e302c0cfd3ba3',
    'src/boxed/slice.rs|Box|try_clone_from': '65836025a2a86b5cc0263809efc796aca89165f0292ace64ec607e276e9f9b1b',
    'src/boxed/slice.rs|Box|try_copy_from_slice_in': 'a69a562eb4a847b29c444333f6632769fb97ccdbf624252ce93eeb50cf45d07c',
    'src/boxed/slice.rs|Box|try_from_std_vec_in': '7bb91fdc9e6d73e70730a6b2e5a4d994584c50a2fdad95bfc157ed9508cee0aa',
    'src/boxed/slice.rs|Box|try_init_slice_in': 'eb63de5c6ca232a88f1f3a6b3c77f9910a74be29a78a370e00dc95e6fd187c2c',
    'src/boxed/slice.rs|Box|try_into_array': '22bc10123e3ed458c21a9cdd9b670bb1d958d5d4676b9c33ec4e76b81f9ed9eb',
    'src/boxed/slice.rs|Box|try_new_uninit_slice_in': '4b6680a6023f2a1104a2e8c7a13a6affd51bc4123ec807434609d61574929d16',
    'src/boxed/slice.rs|Box|try_new_zeroed_slice_in': 'fe62d9d2f768f59086161da57a1ee01c33b3a8501aff5545759c32c10da8dee9',
    'src/boxed/slice.rs|IntoIter|drop': '26a62171415743a73e2d44180cf5b709f84e1fdf6b18cdda89725b7d49b1c09b',
    'src/boxed/string.rs|Box|empty_in': '0cd2d7bed56b80935604e0c4b6d2495c179de0c6432db2ff82a410cdaf4c95ab',
    'src/boxed/string.rs|Box|from_utf8_unchecked': 'fd1e92c33c1b367f08b163d5b423191b2a5f7acc60ee8b8f4cfe24285dfbe45d',
    'src/boxed/string.rs|Box|into_bytes': '706030839298e605723ab8278cb7d909145546c4632e6c2514a570a997a65cc6',
    'src/boxed/string.rs|Box|into_std_string': 'efb7834803d5a7777d7a8145e3339a29e78a023c9dcf6591c1b89fd24a824145',
    'src/boxed/string.rs|Box|try_clone_from': '9e24accf6a8221d11f18bb8b3e34ff4eb1b06851fcd87907a56e74a87ae37cd5',
    'src/boxed/string.rs|Box|try_from_std_string_in': 'ef9de83ffbe2fdcde478114157708043a724aa835c9a57d4833126375b8f5cb8',
    'src/boxed/string.rs|Box|try_from_str_in': '6c80dbfa425e068a050933ef768be9c89c7a5e223be5b7d580e9872d0e8961a3',
    'src/boxed/string.rs|Box|try_from_utf8': '54d6df07ea3ed24d6a2d8087b4320d9f8c27a5a2c96862a06655be29d9cc0fe3',
    'src/boxed/text.rs|Box|try_from_fallible_chars_in': 'a8e47add41d64299cae6fbc21fd8ec985076870dbddf45c94272883101f6d481',
    'src/boxed/text.rs|Box|try_from_fallible_texts_in': 'e1a83292b4589ef0205d461511dfab2c43ab696b5f58cfa9ac02a59282103715',
    'src/deque.rs|VecDeque|drop': 'f36de642cb8d84755bbd5ccfb154f2fa04da66d1e128e8510458fa217d573533',
    'src/deque.rs|VecDeque|empty': '7b3be705224c12213cbe38316a3284142b923e0134b3222d2f5c2180b327fa09',
    'src/deque.rs|VecDeque|from_vec': '32877a3dab8d6d8a61e75df5d08e5fbc1a60882b7c706cc695224f60b8327849',
    'src/deque.rs|VecDeque|grow': 'c2056d8bde81ebaa022c9b78a72c26110234a421c066dc1083b02d92e0e83343',
    'src/deque.rs|VecDeque|into_vec': 'c308280787fc9fb473c8e1b0c99d3f57134e23dacfeaf66379503278f537e9a9',
    'src/deque.rs|VecDeque|new': '2f35a79eedfb588c36429114ed309f42114b724aee4c4b66ddbafd104dee88c9',
    'src/deque.rs|VecDeque|try_from_std_in': '2f93d166762bf550b73f290dd35d36dd7fca38cf577b57c8986a8522416a8443',
    'src/deque.rs|VecDeque|try_shrink_to': '4a23eb0d58ab21996e3343da0c8f82511176580647b8f23873b3c404a4a116e9',
    'src/deque/traits.rs|VecDeque|clone_to': '25b3bb75170bab1ee8fd607626e6815f72bce98e27a1ca957851c54b9fdbbb37',
    'src/deque/traits.rs|VecDeque|try_clone_from': '9fde474de21249719627a28e69bc94c510154423c9cd8255ab705532e6aff2c7',
    'src/shared/convert.rs|Strong|try_from_box_with': '0d1b9557a5fcc8f2bb9d4fe2064fdd32ea96e4fc581e44af68f185c200404647',
    'src/string/convert.rs|String|into_raw_parts': '906aa05febea7810e68cd735cdb7955e23256c9be6bcaaef6c91b89e1e94b068',
    'src/string/convert.rs|String|try_into_boxed_str': '39187861d38dfd78df7fc27ff5f2c3c9933bdeda8e48350469ebd17417d1eba5',
    'src/vec.rs|Allocation|drop': '791be9ba0bcbbd508b7e1b4e81a335db41864461866463c204e2df6bc2440f7b',
    'src/vec.rs|Vec|drop': '272a6ca3ffed32b034f07a9d287945d8f36cec3d73cace39fafd956fc317876a',
    'src/vec.rs|Vec|empty': '661f54110e8184cdacb7ca786b4568bfee65a093f39cfc7e906c5eb78c2836cd',
    'src/vec.rs|Vec|new': '14eb62cd7806440734c363ed9e129f026441aeb4216b1586174d18c06e493869',
    'src/vec.rs|Vec|resize_storage': 'c74f2929b42b69a86f743db162ff311bc825b6a8ff9e5677944ff5ddfe2fdb43',
    'src/vec.rs|Vec|try_clone_from': '721c7d121de9313d2e791d836ab1aea2d8f430e0b87295846a5e835c397c46c0',
    'src/vec.rs|Vec|try_push': '263622016e49a2d52e2e7f3b8ec3b0aee9c7c0db89f4f4d79a87d7828b04e8b7',
    'src/vec.rs|Vec|try_reuse_larger_buffer': '0c134fbf22191f856074cea05dd69fed57a41b6f734112cb981cee77a89421f0',
    'src/vec.rs||grow_for_push': 'cd48942b7a3650bd1f6b649e099f272a4f202734aa908811738b570ead69049a',
    'src/vec/convenience.rs|Vec|leak': '2d1eab5b7014423334b5c2bfbfea0e1982136be40f52f6dce2483002dfa39af0',
    'src/vec/convenience.rs|Vec|try_into_flattened': '331f939d034d33adb75cc8a34c3ec831b48ed05d58e292092a0c0d88520e674c',
    'src/vec/ownership.rs|IntoIter|try_clone_from': 'dcd5a7ea56fb3cb7266139d6a0ae4d30a961cd965e0bc0504bb740472061fffb',
    'src/vec/ownership.rs|Vec|from_boxed_slice': 'faf39c6701907440df330eb885fa576a0e9c79c708f6dc36b128e0ad7556a1c6',
    'src/vec/ownership.rs|Vec|into_raw_parts': '79500ad0aacf278e9ec7ddefb8a885c560cc9596d372aef53bbb2f286f4753d5',
    'src/vec/ownership.rs|Vec|into_std': '0361ad625d2c53329ea953ac611ce16f1a77585bb8a0e65c7aad65c925a006f5',
    'src/vec/ownership.rs|Vec|try_from_std_in': '105b7ffa271fe60a0138e4edb4a6ac566d863090e72297fbaa48f964e48aea70',
    'src/vec/ownership.rs|Vec|try_into_boxed_slice': 'b0ef5c6ee84a7742048c6d4aa28385a404451f1ae48130978076fc531c76644d',
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--controls', action='store_true')
    parser.add_argument('--print-pins', action='store_true')
    args = parser.parse_args()
    if args.print_pins:
        from caller_bindings import inventory
        rows = inventory(ROOT, ROOT / 'target/verification/charge-closure')
        print(json.dumps(dict(macros={s['file'] + '|' + s['function']: s['body'] for s in charge_sites(ROOT, rows) if s['kind'] == 'macro'},
                              harnesses={f: {n: i['sha'] for n, i in proof_items(ROOT, f)[1].items()} for f in PROOF_FILES},
                              bodies={'|'.join(k): v[0] if len(v) == 1 else sorted(v) for k, v in sorted(bodies(rows).items())
                                      if k in {(x[2], x[3], x[4]) for x, e in SITES.items() if e['disposition'] == 'harness'} | set(CHARGE_ROWS)}),
                         indent=1))
        return
    result = report()
    print(json.dumps({o: dict(sites=v['sites'], harness=v['harness'], open=len(v['open']), excluded=len(v['excluded']),
                              statically_closed=v['statically_closed']) for o, v in result['owners'].items()}))
    print('group', json.dumps(dict(statically_closed=result['group']['statically_closed'],
                                   blocking=[b['key'][0] + ' ' + b['key'][4] + ' ' + b['disposition'] for b in result['group']['blocking']])))
    if args.controls:
        done = controls()
        print(f'{len(done)} scanner controls refused')
        group = closure_controls()
        print(f'{len(group)} group closure controls refused')
        done += group
        rows = trust_row_controls()
        print(f'{len(rows)} trust row controls refused')
        done += rows
        (ROOT / 'target/verification/charge-closure/controls.json').write_text(json.dumps(done, indent=1) + '\n')


if __name__ == '__main__':
    main()
