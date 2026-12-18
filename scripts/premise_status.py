"""Premise status of the contracts that source obligations are bound to.

A verified contract proves its conclusion under its `requires`. A binding only
names the contract; it does not show that the call site establishes those
premises. A row counts as proved only when this table records how the premise
is established:

- ``no-premise``: the contract has no `requires`; it holds for every input.
- ``state-invariant``: the premise is the invariant of a closed state type
  whose constructors and transitions are verified on the product source.
- ``verified-caller``: the premise is discharged at every product call by a
  caller verified with Verus on the product source.
- ``direct-source``: the call is inside a product function whose own
  `verus_spec` is verified directly (the enclosing function is checked by
  `verify_wrapping_memory.py`).

Two further bases were approved by the owner on 2026-11-26 (issue #16). They
are reported under their own names and counts, never as
``solver-and-source-connected``, and do not block completion:

- ``instantiated-kani``: the premise is the owner invariant, closed at the
  zero-sized instantiation as decided by ``scripts/owner_closure.py`` (every
  constructor and writer runs under an actual-Rust Kani harness that assumes
  only the invariant; the writers are pinned by the scanner). It is not a
  solver proof for every ``T``; the instantiations are listed with the
  contract. ``check_instantiated`` refuses the basis when the owner is not
  closed, when the maintained ``requires`` is not exactly the owner invariant
  (plus ``call_requires``), or when a bound row is not in a function of the
  owner generic in its element type.
- ``trust-boundary``: every bound row's premise is exactly one item of the
  fixed list ``TRUST_BOUNDARY_ITEMS`` (docs/premise-proofs.md). A contract is
  bound by ``TRUST_BOUNDARY``; since the step 6 row bindings (owner approval of
  2026-12-02) a credit row inside a public unsafe fn is bound by
  ``TRUST_BOUNDARY_ROWS``, only while that fn's ``# Safety`` section states its
  ``scripts/charge_closure.TRUST_DOCS`` clause on the source.

A further basis was approved by the owner on 2026-11-30 (issue #16, unit 2):

- ``pinned-drop-model``: the row is in a Drop body pinned to a verified model
  (scripts/pinned_drop.py), or in that model, or the contract's every product
  caller is verified or such a Drop body. Reported under its own name.

A second basis was approved on 2026-11-30 (issue #16, unit 2):

- ``relaxed-projection``: the row is in the wrapper of the concurrent ledger
  word (src/budget/concurrent/ledger_atomic.rs), pinned by
  scripts/ledger_atomic_spec.py, whose Verus form the target concurrent-budget
  verifies. Trusted: each Relaxed compare_exchange and fetch_sub on that one
  location is an atomic RMW reading its immediate predecessor in the
  location's modification order; load is related to no ghost state. Reported
  under its own name.

A third basis was approved on 2026-11-30 (issue #16, unit 2, owner decision of
that day on the LedgerCell rows):

- ``instantiated-kani@method``: the row is in a method listed in ``ROW_KANI``
  whose actual-Rust Kani harness checks it over every input of the listed
  instantiation (no ``kani::assume``, every input ``kani::any()``), with the
  specification pinned against the Verus form by scripts/ledger_cell_spec.py,
  and the body-mutation control of ``ROW_KANI`` detected. Since the third set of
  owner decisions of 2026-11-30 it also admits exactly ``OwnedBudget::budget``
  and ``OwnedConcurrentBudget::budget`` (scripts/policy_spec.py, ``METHOD_SPECS``),
  the fact (c) of pinned-ownership-induction. It is a per-method
  functional proof, not an owner invariant with an inductive closure, and is
  never merged into ``instantiated-kani``. Reported under its own name.

Row bases (``ROW_BASES``, 2026-11-30): a contract whose rows do not all meet
one basis lists the functions whose rows do; its other rows stay stated.

Every other contract is ``stated-not-proved``: its premise is written in a
maintained function or a harness assumption and no proof connects it to the
product state at the call site. An unknown contract fails closed.

Evidence paths are relative to the repository root. Line numbers are those of
the commit that introduced this table.
"""
import re
from pathlib import Path

MIGRATION = 'docs/direct-source-migration.md'

# Verus declarations that carry a proof obligation: exec and proof functions.
# A `spec fn` is a definition; its name is never evidence of a proof.
_DECLARATION = re.compile(
    r'\b((?:(?:pub(?:\([^)]*\))?|open|closed|uninterp|broadcast|const|unsafe|'
    r'spec(?:\([^)]*\))?|proof|exec)\s+)*)fn\s+(\w+)')


def verified_function_names(text):
    """Names of the exec and proof functions declared in Verus source text."""
    return {name for modifiers, name in _DECLARATION.findall(text)
            if not re.search(r'\bspec\b', modifiers)}


def _rows(basis, evidence, names):
    return {name: dict(status='established', basis=basis, evidence=evidence) for name in names}


ESTABLISHED = {
    **_rows('no-premise', 'The maintained function has no requires clause: '
            'tools/memory-proof/operation-closure.verus.rs:272 (empty_buffer), :276 (array_import); '
            'tools/memory-proof/owner-state.verus.rs:11 (empty_owner); '
            'tools/memory-proof/shared.verus.rs:161 (concurrent_admit), :251 (shared_increment_caller), '
            ':301 (shared_clone_weak_caller); tools/memory-proof/scratch.verus.rs:120; '
            'tools/memory-proof/btree.verus.rs:203; tools/direct-verus/budget-ledger.rs:57; '
            'tools/direct-verus/state-adapters.rs:9, :12, :15, :55; tools/direct-verus/init-adapters.rs:4; '
            'tools/memory-proof/wrapping-memory.verus.rs:75',
            ['empty_buffer', 'array_import', 'empty_owner', 'concurrent_admit',
             'shared_increment_caller', 'shared_clone_weak_caller', 'scratch_admitted_length_caller',
             'btree_initial_state', 'ledger_new', 'c_full', 'c_first_kept', 'c_try_prefix',
             'e_try_range', 'initialized_box_prefix', 'external_count_before_allocation']),
    # Issue #16 unit 6, question 4 (applied by precedent on 2026-12-08; docs/premise-proofs.md,
    # "Applied by precedent"): the counter kernels of src/shared/count.rs that hold for every word.
    **_rows('no-premise', 'The maintained function has no requires clause (tools/memory-proof/shared.verus.rs): '
            'load, new, initial_weak, live_count, external_weaks, take_last, unique and publish of LocalCount '
            'restated over an arbitrary loaded word (the AtomicCount bodies stay stated); the product bodies '
            'are pinned by shared_bindings.PHASES and the rows routed by shared_bindings.TOTAL_KERNELS '
            '(check_total_kernels)',
            ['shared_count_read_caller', 'shared_take_last_caller', 'shared_unique_caller', 'shared_publish_caller']),
    # Issue #16 group C (question 4 of unit 6 applied by precedent on 2026-12-10; docs/premise-proofs.md,
    # "Group C (budget), step 1"): budget bodies that hold for every word.
    **_rows('no-premise', 'The maintained function has no requires clause (tools/memory-proof/shared.verus.rs): '
            'Accounting::same_domain and is_metered, MemoryBudget::limit, ConcurrentMemoryBudget::limit, '
            'ConcurrentReservation::bytes, ConcurrentCharge::bytes, ConcurrentBudget::try_clone, and the two '
            'retain bodies restated over arbitrary words (the charge left in the ledger by retain is not '
            'claimed); the product bodies are pinned by shared_bindings.PHASES and the rows routed by '
            'shared_bindings.BUDGET_KERNELS (check_budget_kernels)',
            ['budget_same_domain_caller', 'budget_is_metered_caller', 'budget_field_caller',
             'budget_copy_clone_caller', 'budget_retain_caller']),
    **_rows('no-premise', 'hash_empty_owner has no requires (tools/memory-proof/hash-map.verus.rs; issue #16 unit 5). '
            'Its one row is the struct literal of RawTable::empty (src/collections/hash_map/raw.rs), whose '
            'whole text scripts/hash_map_bindings.py pins (PRODUCT): mask, len and growth are the literal 0, '
            'and the contract states only that these words are zero and that len + growth is the capacity '
            'of the zero mask (the product raw::capacity_for)',
            ['hash_empty_owner']),
    **_rows('no-premise', 'deque_empty_owner has no requires (tools/memory-proof/deque.verus.rs; checked by '
            'local_acceptance.check_deque): the constructor words of VecDeque::new and VecDeque::empty '
            '(head 0, length 0 and the capacity of Capacity::empty through the product kernel '
            'logical_capacity) satisfy the VecDeque invariant for every limit and element size, as '
            'empty_owner does for Vec',
            ['deque_empty_owner']),
    **_rows('no-premise', 'Issue #16, group B (applied by precedent, 2026-12-10): heap_drain_set_len_zero has no '
            'requires (tools/memory-proof/binary-heap.verus.rs): the set_len(&mut heap.data, 0) of the heap Drain::new '
            'is admitted for every capacity. Body pinned in scripts/heap_callers.py',
            ['heap_drain_set_len_zero']),
    **_rows('no-premise', 'Issue #16, group B (applied by precedent, 2026-12-10): scratch_empty_owner and '
            'scratch_rollback_original have no requires (tools/memory-proof/scratch.verus.rs). The first is the '
            'literal len 0 of Scratch::new over any storage; the second is the guard word original of the Rollback '
            'and OwnedRollback guards of try_extend, which is only passed to the safe truncate and is admitted for '
            'every word. Bodies pinned in scripts/scratch_callers.py',
            ['scratch_empty_owner', 'scratch_rollback_original']),
    **_rows('no-premise', 'replaced_owner has no requires (tools/memory-proof/operation-closure.verus.rs): '
            'each bound row is `*self = replacement`, the move of one complete safe value into a Box '
            'owner (src/boxed.rs, src/boxed/foreign.rs, src/boxed/slice.rs, src/boxed/string.rs, '
            'src/clone.rs), and the contract states only that the published words are the replacement\'s',
            ['replaced_owner']),
    **_rows('no-premise', 'The only requires of staged_collection_loop '
            '(tools/memory-proof/edit-loops.verus.rs) is call_requires of its two callbacks, which '
            'holds for every safe Rust closure; it has no numeric premise. The numeric requires of the '
            'driver it models is the premise of staged_collection_extent, which is stated-not-proved',
            ['staged_collection_loop']),
    **_rows('no-premise', 'safe_iterator_state has no requires (tools/memory-proof/operation-closure.verus.rs). '
            'Its eight rows are in src/iter.rs, which has no unsafe code and no storage state '
            '(scripts/caller_bindings.py asserts both): checked countdowns of Take and the default '
            'methods, a moved fold value and the fields of Take, FromStd and FromResults',
            ['safe_iterator_state']),
    **_rows('no-premise', 'guarded_increment has no requires (tools/direct-verus/init-adapters.rs) and '
            'calls the product wrapping_add under the same guard. Its two rows are the increments '
            'of init::driver::run (after `while state.get() < end`) and vec::staging_driver::run '
            '(after `if len >= limit { return }`); verify_wrapping_memory.guarded_stores pins each '
            'guard next to its increment, so neither can wrap whatever the caller passed. The '
            'numeric requires of the two functions is a separate premise (admitted_cursor, '
            'staged_collection_extent) and stays stated',
            ['guarded_increment']),
    **_rows('no-premise', 'Actual-Rust Kani harness over every machine word without an assumption: '
            'src/span.rs:116 (Span::full), src/init/collection_proofs.rs:5',
            ['kani:full_constructor_establishes_order',
             'kani:local_cursor_publication_preserves_every_word']),
    **_rows('state-invariant', 'Compaction/Extraction wf(): private fields (src/compaction.rs:8, :210); '
            'every constructor ensures wf (src/compaction.rs:36-72, :253-265) and every transition '
            'preserves it, verified on the product methods by the direct-foundation state group '
            '(scripts/verify_source.py:128-134); '
            'the adapters (tools/direct-verus/state-adapters.rs:30-92) require only wf',
            ['c_keep_next', 'c_remove_next', 'c_restored_len', 'c_remaining',
             'e_keep_next', 'e_remove_next', 'e_stop', 'e_written', 'e_remaining',
             'e_unvisited_len', 'e_restored_len']),
    **_rows('state-invariant', 'Kani harness src/vec/edit_proofs.rs:11 assumes only the Extraction '
            'invariant write <= read <= end <= total, closed as for e_* above',
            ['kani:extraction_drop_restores_every_numeric_cursor_exactly']),
    **_rows('state-invariant', 'Span front <= back: Span::try_new rejects front > back and Span::full '
            'starts at 0 (src/span.rs:33, :45); src/span.rs:125 checks both transitions and clear for '
            'every word (state group, scripts/verify_source.py:128-134); '
            'tools/direct-verus/state-adapters.rs:97, :103 require only front <= back',
            ['kani:both_transitions_preserve_order_and_exact_length', 'cursor_remaining',
             'iterator_cursor']),
    **_rows('state-invariant', 'CharBytes position <= len <= 4: the only constructor sets position 0 '
            'and len 0 (field check, scripts/caller_bindings.py:455-457); the utf8-native Kani harness '
            'src/boxed/text_proofs.rs:5-22 runs try_next on every valid state and an arbitrary char',
            ['utf8_byte_cursor']),
    **_rows('direct-source', 'The bound site is inside a product function with its own verus_spec, '
            'verified by the named target of verify_direct_verus.py',
            ['direct:budget-admit', 'direct:shared-numeric', 'direct:fixed-bplus',
             'direct:bplus-partial']),
    # Issue #16, unit 2 (owner decisions of 2026-11-30). The adapters bind the
    # wrapping sites of budget_numeric::pending, ::reserve and ::retire; every
    # product call of those three functions is in a MemoryBudget method verified
    # on the product source (target local-budget, --no-cheating), where Verus
    # checks the callee's numeric requires. check_verified_callers pins the call
    # set and the enclosing specifications.
    **_rows('verified-caller', 'Every product call of the bound budget_numeric function is inside a MemoryBudget '
            'method with its own verus_spec, verified by the direct target local-budget under --no-cheating: '
            'pending in MemoryBudget::reserved, reserve in MemoryBudget::reserve, retire in MemoryBudget::release '
            '(scripts/premise_status.py check_verified_callers pins the call set)',
            ['reserved', 'reserve', 'release']),
}


# Issue #16, unit 2: the basis pinned-drop-model (approved by the owner on
# 2026-11-30, docs/premise-proofs.md, "Pinned Drop model"). A Drop body is the
# pinned text checked by scripts/pinned_drop.py, its model with token-identical
# statements is verified under --no-cheating (target local-budget), and the
# trusted fact is that Rust runs drop at most once per value, with its fields
# intact, and not after mem::forget (compiler item). Reported under its own
# name; it is not direct-source.
PINNED_DROP = 'pinned-drop-model'
# Issue #16, unit 2: the basis instantiated-kani@method (approved by the owner on
# 2026-11-30, docs/premise-proofs.md, "Per-method instantiated Kani"). A row is in
# a method of ROW_KANI proved by its own actual-Rust Kani harness over every input
# of the listed instantiation, the clauses pinned by scripts/ledger_cell_spec.py
# and the ROW_KANI body-mutation control detected. Not an owner invariant with an
# inductive closure (that is instantiated-kani, which needs owner_closure.py);
# reported under its own name and never merged into instantiated-kani.
METHOD_KANI = 'instantiated-kani@method'
# Issue #16, unit 2: the basis relaxed-projection (approved by the owner on
# 2026-11-30, docs/premise-proofs.md, "Relaxed projection"). A row is in the
# wrapper of the concurrent ledger word (src/budget/concurrent/ledger_atomic.rs),
# pinned by scripts/ledger_atomic_spec.py, whose Verus form the target
# concurrent-budget verifies under --no-cheating. Trusted, exactly: for the one
# location ConcurrentMemoryBudget::used each compare_exchange and fetch_sub
# (Relaxed) is an atomic RMW reading its immediate predecessor in that
# location's modification order; load is related to no ghost state. Conditions:
# no data is published through used, and the load specification is unrelated
# to the ghost state. To be replaced when Verus supports memory orderings.
RELAXED = 'relaxed-projection'
RELAXED_FACT = ('relaxed-projection (approved 2026-11-30): for the single location ConcurrentMemoryBudget::used, '
                'each compare_exchange and fetch_sub (Relaxed) is an atomic read-modify-write reading its immediate '
                'predecessor in that location\'s modification order (every ordering); load is related to no ghost '
                'state; conditions checked by scripts/ledger_atomic_spec.py: no data published through used, no '
                'postcondition on load')
PINNED_DROP_TARGET = 'local-budget'
PINNED_DROP_FACT = ('each Drop body is the pinned text (scripts/pinned_drop.py); its model, token for token the same '
                    'statements, is verified under --no-cheating by the direct target local-budget; trusted: Rust '
                    'runs drop at most once per value, with its fields intact, and not after mem::forget '
                    '(compiler item)')
# Contracts whose every product caller is verified or a pinned Drop body: the
# wrapping site of budget_numeric::credit (callers MemoryBudget::release,
# Reservation::commit and the Reservation Drop body, through its model).
PINNED_DROP_CONTRACTS = {name: dict(status=PINNED_DROP, basis=PINNED_DROP, evidence=PINNED_DROP_FACT + '; every other '
                                    'product call of budget_numeric::credit is in a verified MemoryBudget method '
                                    '(check_verified_callers)')
                         for name in ('commit', 'cancel')}
# The product calls of the four budget_numeric functions, by (impl, function):
# 'verified' when the enclosing function carries its own verus_spec in the
# verified crate, 'pinned' when it is a Drop body pinned to its model, and
# 'model' for the verification-only model itself (also verified).
BUDGET_NUMERIC_CALLERS = {
    'pending': {('MemoryBudget', 'reserved'): 'verified'},
    'reserve': {('MemoryBudget', 'reserve'): 'verified'},
    'retire': {('MemoryBudget', 'release'): 'verified'},
    'credit': {('MemoryBudget', 'release'): 'verified', ('Reservation', 'commit'): 'verified',
               ('Reservation', 'drop'): 'pinned', ('Reservation', 'drop_model'): 'model'},
}
# Contract -> (callee, the basis its calls meet).
BUDGET_NUMERIC_CONTRACTS = {'reserved': ('pending', 'verified-caller'), 'reserve': ('reserve', 'verified-caller'),
                            'release': ('retire', 'verified-caller'), 'commit': ('credit', PINNED_DROP),
                            'cancel': ('credit', PINNED_DROP)}
# Row bases of contracts whose rows do not all meet one basis: (file, impl,
# function) -> basis. A row of the contract outside the table keeps the
# contract's own status (stated). check_row_bases checks every entry:
# 'direct-source' rows must be in a function with its own verus_spec in the
# verified crate, PINNED_DROP rows in a pinned Drop body or its verified
# model; and a row gets its basis only while the target is in the verified set.
ROW_BASES = {
    'ledger_reserve': {('src/budget.rs', 'MemoryBudget', 'reserve'): 'direct-source'},
    'ledger_commit': {('src/budget.rs', 'Reservation', 'commit'): 'direct-source'},
    'ledger_release': {('src/budget.rs', 'MemoryBudget', 'release'): 'direct-source',
                       # The real-build LedgerCell form (issue #16 unit 2, 2026-11-30): actual-Rust
                       # Kani over every machine word, its clauses pinned against the Verus form by
                       # scripts/ledger_cell_spec.py. The Verus-form Debug body (a fixed name, compiled
                       # only under verus_keep_ghost) is not listed and stays stated.
                       ('src/budget/ledger_cell.rs', 'LedgerCell', 'new'): METHOD_KANI,
                       ('src/budget/ledger_cell.rs', 'LedgerCell', 'get'): METHOD_KANI,
                       ('src/budget/ledger_cell.rs', 'LedgerCell', 'set'): METHOD_KANI,
                       ('src/budget/ledger_cell.rs', 'LedgerCell', 'fmt', '{fmt::Debug::fmt(&self.0,f)}'):
                           METHOD_KANI},
    'ledger_cancel': {('src/budget.rs', 'Reservation', 'drop'): PINNED_DROP,
                      ('src/budget.rs', 'Charge', 'drop'): PINNED_DROP,
                      ('src/budget.rs', 'Reservation', 'drop_model'): PINNED_DROP,
                      ('src/budget.rs', 'Charge', 'drop_model'): PINNED_DROP},
    # The concurrent ledger (issue #16 unit 2, 2026-11-30): the functions verified by
    # the target concurrent-budget, the two pinned Drop bodies and their models, and
    # the wrapper of the ledger word (relaxed-projection). The cfg(jzap_loom) `new`
    # (a test build) is listed by its body text and is not verified: it stays stated,
    # as do limit, the bytes getters, retain and ConcurrentBudget::try_clone.
    'concurrent_commit_preserves_tokens': {
        ('src/budget/concurrent.rs', 'ConcurrentMemoryBudget', 'new',
         '{Self{limit,used:LedgerAtomic::new(0,#[cfg(verus_keep_ghost)]limit),}}'): 'direct-source',
        ('src/budget/concurrent.rs', 'ConcurrentMemoryBudget', 'used'): 'direct-source',
        ('src/budget/concurrent.rs', 'ConcurrentMemoryBudget', 'available'): 'direct-source',
        ('src/budget/concurrent.rs', 'ConcurrentReservation', 'commit'): 'direct-source',
        ('src/budget/concurrent.rs', 'ConcurrentReservation', 'drop'): PINNED_DROP,
        ('src/budget/concurrent.rs', 'ConcurrentCharge', 'drop'): PINNED_DROP,
        ('src/budget/concurrent.rs', 'ConcurrentReservation', 'drop_model'): PINNED_DROP,
        ('src/budget/concurrent.rs', 'ConcurrentCharge', 'drop_model'): PINNED_DROP,
        ('src/budget/concurrent/ledger_atomic.rs', 'LedgerAtomic', 'new'): RELAXED,
        ('src/budget/concurrent/ledger_atomic.rs', 'LedgerAtomic', 'load'): RELAXED,
        ('src/budget/concurrent/ledger_atomic.rs', 'LedgerAtomic', 'compare_exchange'): RELAXED,
        ('src/budget/concurrent/ledger_atomic.rs', 'LedgerAtomic', 'fetch_sub'): RELAXED,
        # The real-build Debug body reads the word with the same Relaxed load; the
        # Verus-form Debug body (verification build only) is not listed.
        ('src/budget/concurrent/ledger_atomic.rs', 'LedgerAtomic', 'fmt', '{fmt::Debug::fmt(&self.0,f)}'): RELAXED,
    },
    'shared_release_credit': {('src/budget/concurrent.rs', 'ConcurrentMemoryBudget', 'release'): 'direct-source',
                              # Accounting::release (2026-11-30, continuation of the concurrent ledger):
                              # verified with the charge token as a cfg-only ghost parameter; its seven
                              # bare-count callers are not verified and pass Tracked::assume_new().
                              ('src/budget.rs', 'Accounting', 'release'): 'direct-source'},
    # storage::deallocate (issue #16 unit 2, 2026-11-30): verified with the charge
    # token as a cfg-only ghost parameter over the owner-approved std entries of
    # tools/direct-verus/std-specs.rs (Layout, NonNull, Layout::size, NonNull::as_ptr,
    # alloc::alloc::dealloc). A free function: its impl is ''. Its callers are not
    # verified and pass Tracked::assume_new(); their rows stay stated.
    'released_credit': {('src/storage.rs', '', 'deallocate'): 'direct-source'},
}
ROW_BASIS_TARGET = 'direct:' + PINNED_DROP_TARGET
CONCURRENT_TARGET = 'direct:concurrent-budget'
# The direct target that must be verified for a row basis, by file.
ROW_TARGETS = {'src/budget/concurrent.rs': CONCURRENT_TARGET, 'src/budget/concurrent/ledger_atomic.rs': CONCURRENT_TARGET}
# instantiated-kani@method row bases: the file of the rows, the instantiation
# named in the certificate, the Kani harnesses (actual Rust, every machine word)
# whose results must be in the verified set, and the body-mutation control of
# scripts/verify_budget_native.py --mutations that must be detected (in the
# verified set as 'kani-control:<name>'); their clauses are pinned against the
# Verus form by scripts/ledger_cell_spec.py (checked by check_row_bases).
ROW_KANI = {
    'src/budget/ledger_cell.rs': dict(
        instantiation='LedgerCell real-build form (Cell<usize>), every usize value',
        harnesses=('budget::ledger_cell::proofs::ledger_cell_new_holds_every_word',
                   'budget::ledger_cell::proofs::ledger_cell_get_reads_without_writing',
                   'budget::ledger_cell::proofs::ledger_cell_set_stores_every_word_and_leaves_other_cells',
                   'budget::ledger_cell::proofs::ledger_cell_debug_reads_without_writing'),
        control='ledger-cell-get-changed'),
    # Issue #16 unit 2, third set of owner decisions of 2026-11-30: exactly the two
    # owning policies' budget methods (non-generic), their determinism pinned by
    # scripts/policy_spec.py. No certificate row is in this file; the admission is
    # the fact (c) of pinned-ownership-induction.
    'src/budget/owned.rs': dict(
        instantiation='OwnedBudget and OwnedConcurrentBudget (non-generic), every limit, a ledger transition and a '
                      'try_clone between the two calls',
        harnesses=('budget::owned::proofs::owned_budget_names_one_ledger_on_every_call',
                   'budget::owned::proofs::owned_concurrent_budget_names_one_ledger_on_every_call'),
        control='owned-budget-changed'),
}
# The pinning check of each instantiated-kani@method file (module of scripts/).
METHOD_SPECS = {'src/budget/ledger_cell.rs': 'ledger_cell_spec', 'src/budget/owned.rs': 'policy_spec'}


def method_spec(file):
    import importlib
    assert file in METHOD_SPECS, ('instantiated-kani@method row outside ROW_KANI', file)
    return importlib.import_module(METHOD_SPECS[file])


def method_admits(spec, report, owner, name):
    """The pinned specification has a clause for this (type, method)."""
    if hasattr(spec, 'METHODS'):
        return (owner, name) in spec.METHODS
    return owner == spec.TYPE and name in {row['operation'] for row in report['clauses']}


# Issue #16 unit 2: the basis pinned-ownership-induction (owner decisions of
# 2026-11-30, third and fourth sets; docs/premise-proofs.md, "Pinned ownership
# induction"). A row of one of the four credit contracts in a function of
# scripts/charge_closure.CHARGE_ROWS, granted only while every fact it relies
# on is proved or a Rust guarantee: the charge closure checked on this source
# (scanner inventory, pinned harnesses and bodies), its Kani harnesses and the
# Kani body-mutation controls verified, for a consume row the source owner
# closed, the direct Verus targets local-budget and concurrent-budget (ledger
# sum), the instantiated-kani@method LedgerCell harnesses and control, and
# policy determinism (scripts/policy_spec.py). The contract a row is bound to
# (tools/memory-proof/owner-credit.verus.rs) is proved over the product local
# ledger by the direct target ledger-refinement, whose contract predicates are
# pinned to the projection by scripts/ledger_refinement.py (the marker below,
# added by scripts/source_certificate.py after that check passes). Reported
# under its own name; it does not block completion (owner decision of
# 2026-11-30, fourth set: a row relying on anything unproved does not get the
# basis and stays stated).
OWNERSHIP = 'pinned-ownership-induction'
# A consume row whose owner closes only with a public unsafe caller promise
# (trust item public-unsafe-caller, the charge clause stated in the function's
# # Safety section, scripts/charge_closure.TRUST_DOCS). Its own name, as
# instantiated-kani+trust; the owner rule of 2026-12-01.
OWNERSHIP_TRUST = 'pinned-ownership-induction+trust'
CHARGE_CHECKED = 'charge-closure:checked'
# Issue #16 unit 6: pinned-credit-induction (owner decision 1 of 2026-12-08) and its +trust form
# (question 6, applied by the precedent of pinned-ownership-induction+trust). A row of
# scripts/credit_closure.ROWS has it only while the closure is checked on this source
# (CREDIT_CHECKED, added by the certificate after credit_closure.check passes), every harness of
# the closure and every Kani product-defect control is in the verified set. Rows in functions
# generic in the counter list the instantiation C = LocalCount (question 7, by the precedent of
# instantiated-kani); Arc is not covered.
CREDIT = 'pinned-credit-induction'
CREDIT_TRUST = 'pinned-credit-induction+trust'
CREDIT_CHECKED = 'credit-closure:checked'


def credit_basis(contract, site, verified):
    """CREDIT or CREDIT_TRUST when the row meets every condition of the basis, else None."""
    import credit_closure as cc
    if site is None or CREDIT_CHECKED not in verified:
        return None
    if not cc.row(contract, site):
        return None
    needed = [*('kani:' + cc.qualify(h) for h in cc.HARNESSES), *('kani-control:' + c[0] for c in cc.KANI_CONTROLS)]
    if not all(x in verified for x in needed):
        return None
    return CREDIT_TRUST if cc.TRUST_DOCS else CREDIT
OWNERSHIP_TARGETS = ('direct:local-budget', 'direct:concurrent-budget')
REFINEMENT_FACTS = ('direct:ledger-refinement', 'ledger-refinement:checked')


def charge_basis(contract, site, verified):
    """OWNERSHIP when the row meets every condition of the basis, else None."""
    import charge_closure as cc
    if contract not in cc.CONTRACTS or site is None:
        return None
    key = (site.get('file'), re.sub(r'\s+', '', site.get('context', '')).split('<')[0], site.get('function'))
    row = cc.CHARGE_ROWS.get(key)
    if row is None or CHARGE_CHECKED not in verified:
        return None
    kind, owner, harnesses = row
    cell = ROW_KANI['src/budget/ledger_cell.rs']
    needed = [*OWNERSHIP_TARGETS, *REFINEMENT_FACTS,
              *('kani:' + cc.qualify(h) for h in harnesses), *('kani-control:' + c for c in cc.CONTROLS),
              *('kani:' + h for h in cell['harnesses']), 'kani-control:' + cell['control']]
    if not all(x in verified for x in needed) or not policy_determinism(verified):
        return None
    if kind == 'consume' and not cc.closed(owner, verified):
        return None
    return OWNERSHIP_TRUST if kind == 'consume' and cc.trusted(owner) else OWNERSHIP


def check_method_kani(root):
    """Every ROW_KANI entry matches its pinned specification: harnesses and control."""
    assert set(ROW_KANI) == set(METHOD_SPECS), ('ROW_KANI files differ from the pinned specifications', sorted(ROW_KANI))
    out = {}
    for file, row in ROW_KANI.items():
        spec = method_spec(file)
        report = spec.check(root)
        assert file == spec.SOURCE, ('instantiated-kani@method row outside ROW_KANI', file)
        assert sorted(row['harnesses']) == report['harnesses'], ('ROW_KANI harnesses differ from the pinned clauses', file)
        assert row.get('control') == spec.CONTROL, ('ROW_KANI control is not the pinned body mutation', file)
        out[file] = report
    return out


def policy_determinism(verified):
    """Condition (c) of pinned-ownership-induction: every determinism harness of
    scripts/policy_spec.py and the body-mutation control are in the verified set."""
    import policy_spec
    return all('kani:' + h in verified for h in policy_spec.harness_names()) \
        and 'kani-control:' + policy_spec.CONTROL in verified
_IMPL = re.compile(r"(?m)^impl\b[^{]*\{")


def _impl_name(header):
    m = re.match(r"impl(?:<[^>]*>)?\s+(?:[\w:]+(?:<[^>]*>)?\s+for\s+)?(\w+)", header)
    return m.group(1) if m else None


def _functions(text):
    """(impl, function, head index, attribute segment, impl head index) of every fn of a file."""
    impls = [(m.start(), _impl_name(m.group(0))) for m in _IMPL.finditer(text)]
    out = []
    for m in re.finditer(r"\bfn\s+(\w+)", text):
        owner, at = None, None
        for start, name in impls:
            if start < m.start():
                owner, at = name, start
        # The attributes of this fn: back to the end of the previous method or
        # the header of its impl block (a specification may hold braces).
        line = text.rfind('\n', 0, m.start())
        # A free function's attributes start after the previous item's closing brace.
        cut = max(text.rfind('\n    }\n', 0, line), text.rfind('\n}\n', 0, line), at if at is not None else 0)
        out.append((owner, m.group(1), m.start(), text[cut:m.start()], at))
    return out


def _block_end(text, start):
    depth = 0
    for i in range(start, len(text)):
        if text[i] == '{':
            depth += 1
        elif text[i] == '}':
            depth -= 1
            if depth == 0:
                return i + 1
    raise AssertionError('unbalanced block')


def _enclosing(text, index):
    best = None
    for row in _functions(text):
        if row[2] < index:
            best = row
    return best


def _verified_function(text, owner, name, body=None):
    """The fn `name` of `owner` carries its own verus_spec and is under verus_verify.

    `body` (whitespace removed) selects one of several functions of that name."""
    owner = owner or None  # '' names a free function (no impl)
    found = [row for row in _functions(text) if (row[0], row[1]) == (owner, name)]
    if body is not None:
        def own_body(row):
            start = text.index('{', text.index(')', row[2]))
            return _compact(text[start:_block_end(text, start)])
        found = [row for row in found if own_body(row) == body]
    assert len(found) == 1, ('verified function missing or duplicated', owner, name, len(found))
    _, _, head, segment, at = found[0]
    assert 'verus_spec(' in segment, ('no verus_spec on the enclosing function', owner, name)
    # The impl's own attributes: the lines just above its header.
    above = text[max(0, text.rfind('}\n', 0, at)):at] if at is not None else ''
    assert 'verus_verify' in segment or 'verus_verify' in above, ('enclosing function is not verus_verify', owner, name)
    for word in ('external_body', 'external_fn_specification', 'assume_specification', 'verifier::external'):
        assert word not in segment, ('trusted enclosing function', owner, name, word)


def check_verified_callers(root):
    """Pin every product call of the four budget_numeric functions and the basis of each caller."""
    import pinned_drop
    root = Path(root)
    seen = {name: {} for name in BUDGET_NUMERIC_CALLERS}
    for path in sorted((root / 'src').rglob('*.rs')):
        rel = str(path.relative_to(root))
        if rel == 'src/budget_numeric.rs':
            continue
        text = path.read_text()
        for m in re.finditer(r"budget_numeric::(\w+)\s*\(", text):
            assert m.group(1) in seen, ('unpinned budget_numeric call', rel, m.group(1))
            assert rel == 'src/budget.rs', ('budget_numeric call outside src/budget.rs', rel)
            owner, name = _enclosing(text, m.start())[:2]
            seen[m.group(1)][(owner, name)] = seen[m.group(1)].get((owner, name), 0) + 1
    for callee, callers in BUDGET_NUMERIC_CALLERS.items():
        assert set(seen[callee]) == set(callers), ('budget_numeric caller set changed', callee, seen[callee])
    text = (root / 'src/budget.rs').read_text()
    pinned = {row['type'] for row in pinned_drop.check(root)['models']}
    for callee, callers in BUDGET_NUMERIC_CALLERS.items():
        for (owner, name), kind in callers.items():
            if kind in ('verified', 'model'):
                _verified_function(text, owner, name)
            else:
                assert kind == 'pinned' and name == 'drop' and owner in pinned, \
                    ('caller is neither verified nor a pinned Drop body', callee, owner, name)
    for contract, (callee, basis) in BUDGET_NUMERIC_CONTRACTS.items():
        kinds = set(BUDGET_NUMERIC_CALLERS[callee].values())
        entry = premise(contract)
        if basis == 'verified-caller':
            assert kinds == {'verified'} and entry['status'] == 'established' and entry['basis'] == basis, \
                ('verified-caller contract with a caller that is not verified', contract)
        else:
            assert 'pinned' in kinds and entry['status'] == PINNED_DROP, ('pinned-drop-model contract mismatch', contract)
    return {contract: basis for contract, (_, basis) in BUDGET_NUMERIC_CONTRACTS.items()}


def _compact(text):
    return re.sub(r',(?=\))', '', re.sub(r'\s+', '', text or ''))


def row_basis(contract, site, verified):
    """The basis of one row of a contract listed in ROW_BASES, or None.

    A key may name a function (file, impl, function) or one body of it
    (file, impl, function, body text with whitespace removed); the body key is
    tried first. An instantiated-kani@method row needs its harnesses and its
    body-mutation control in `verified`."""
    if contract not in ROW_BASES or site is None or ROW_TARGETS.get(site.get('file'), ROW_BASIS_TARGET) not in verified:
        return None
    context = re.sub(r'\s+', '', site.get('context', '')).split('<')[0]
    key = (site.get('file'), context, site.get('function'))
    table = ROW_BASES[contract]
    basis = table.get(key + (_compact(site.get('expression')),)) if site.get('expression') else None
    if basis is None:
        basis = table.get(key)
    if basis == METHOD_KANI:
        kani = ROW_KANI.get(site.get('file'))
        if kani is None or not all('kani:' + h in verified for h in kani['harnesses']) \
                or 'kani-control:' + kani['control'] not in verified:
            return None
    return basis


def check_row_bases(root, rows=(), verified=()):
    """Refuse a row basis that its function does not meet. Returns the row counts per contract and basis."""
    import pinned_drop
    root = Path(root)
    texts = {}
    pinned = {row['type'] for row in pinned_drop.check(root)['models']}
    for contract, table in ROW_BASES.items():
        assert premise(contract)['status'] == 'stated-not-proved', ('row-based contract must default to stated', contract)
        for key, basis in table.items():
            file, owner, name = key[:3]
            text = texts.setdefault(file, (root / file).read_text())
            assert basis != INSTANTIATED, ('instantiated-kani is an owner-closure basis, not a row basis', contract, key)
            if basis == METHOD_KANI:
                assert file in ROW_KANI and file in METHOD_SPECS, ('instantiated-kani@method row outside ROW_KANI', contract, key)
                spec = method_spec(file)
                report = spec.check(root)
                assert file == spec.SOURCE, ('instantiated-kani@method row outside ROW_KANI', contract, key)
                assert sorted(ROW_KANI[file]['harnesses']) == report['harnesses'], ('ROW_KANI harnesses differ from the pinned clauses', key)
                assert ROW_KANI[file].get('control') == spec.CONTROL, ('ROW_KANI control is not the pinned body mutation', key)
                assert method_admits(spec, report, owner, name), ('instantiated-kani@method row without a pinned clause', key)
                if name == 'fmt':
                    assert len(key) == 4 and key[3] == spec.REAL_BUILD['fmt'].split('Result', 1)[1], \
                        ('only the real-build Debug body is covered', key)
                continue
            if basis == RELAXED:
                import ledger_atomic_spec
                assert file == ledger_atomic_spec.SOURCE, ('relaxed-projection row outside the wrapper', contract, key)
                ledger_atomic_spec.check(root)
                if name == 'fmt':
                    assert len(key) == 4 and key[3] == '{fmt::Debug::fmt(&self.0,f)}', ('only the real-build Debug body', key)
                continue
            if basis == 'direct-source' or name == 'drop_model':
                _verified_function(text, owner, name, key[3] if len(key) == 4 else None)
            else:
                assert basis == PINNED_DROP and name == 'drop' and owner in pinned, ('unpinned Drop row', contract, owner)
    check_method_kani(root)
    used = {}
    for site, contract in rows:
        basis = row_basis(contract, site, verified) or charge_basis(contract, site, verified)
        if basis:
            used.setdefault(contract, {}).setdefault(basis, 0)
            used[contract][basis] += 1
    return used


# The fixed trust boundary (docs/premise-proofs.md, "Trust boundary"). A reason
# outside this list is not accepted.
TRUST_BOUNDARY_ITEMS = {
    'core-semantics': 'The compiler, core and alloc behave as documented, including the validity of safe '
                      'references and slices',
    'allocator-storage': 'A successful allocation or reallocation returns storage valid for the requested layout',
    'public-unsafe-caller': 'The caller of a public unsafe fn meets its documented contract',
    'std-adoption': 'Values adopted from std satisfy the std invariants',
    'returning-callback': 'User callbacks return and satisfy the stated trait laws',
    # Owner decision of 2026-12-08 (issue #16 unit 5, question 4).
    'entropy-source': 'The operating system and C library calls of the entropy source behave as documented',
}
# contract -> item of TRUST_BOUNDARY_ITEMS. Considered at step 9 and left
# stated: raw_parts_owner (its rows are the literal of Vec::from_raw_parts,
# also reached from library callers in src/deque.rs), adopted_owner (also
# requires the budget invariant), capacity_bytes (Capacity::from_validated_raw
# is pub(crate), not a public unsafe contract).
# Issue #16, Vec and Box local premises: raw_parts_owner binds the literal of the
# public unsafe Vec::from_raw_parts. Its `# Safety` section states the three
# words and the layout (the owner's rule restated on 2026-12-01: a requirement
# stated there is the caller's obligation), and each library call of the
# function is a site of the Vec closure, which must be closed (TRUST_TEXT).
TRUST_BOUNDARY = {'string_raw_parts_caller': 'public-unsafe-caller',
                  # Issue #16 unit 6: the one unsafe block of each public unsafe count function of
                  # Strong (src/shared.rs); its premise is the caller's documented contract.
                  'shared_raw_increment_caller': 'public-unsafe-caller',
                  'shared_raw_decrement_caller': 'public-unsafe-caller',
                  # Issue #16 unit 6, question 5 (applied by precedent on 2026-12-08): NonNull::new_unchecked
                  # of a pointer read out of a NonNull; the Rust guarantee that a NonNull is not null.
                  'shared_non_null_caller': 'core-semantics',
                  # Issue #16 unit 5: the seven unsafe blocks of src/collections/hash_map/entropy.rs.
                  'hash_entropy_caller': 'entropy-source',
                  # Owner decision of 2026-12-08: the lane values of the NEON intrinsics (src/collections/hash_map/group.rs).
                  'hash_neon_mask_octet': 'core-semantics', 'hash_neon_nibble_pair': 'core-semantics',
                  # Issue #16 unit 4, question 4 (owner decision of 2026-12-08): the storage start of the
                  # Vec that std hands over in VecDeque::try_from_std_in ("a value handed over by std").
                  'deque_raw_parts_caller': 'std-adoption',
                  # Issue #16, Vec and Box local premises: the literal of Vec::from_raw_parts.
                  'raw_parts_owner': 'public-unsafe-caller',
                  # Issue #16, group A of the unassigned rows (applied by precedent on 2026-12-10).
                  'init_from_raw_caller': 'public-unsafe-caller', 'init_mark_initialized_caller': 'public-unsafe-caller',
                  'init_disarm_field_caller': 'public-unsafe-caller',
                  'copy_slice_trust_caller': 'core-semantics', 'array_slice_trust_caller': 'core-semantics',
                  'local_array_initialize_caller': 'core-semantics', 'slice_capacity_caller': 'core-semantics',
                  # Issue #16, group B: the from_bytes cast of a safe &mut [u8] (core-semantics).
                  'scratch_bytes_storage_caller': 'core-semantics'}
# Issue #16 unit 2, step 6 row bindings (owner approval of 2026-12-02): rows of
# the four credit contracts inside a public unsafe fn whose premise is exactly
# the charge promise of its caller, stated in the fn's # Safety section (the
# clause of scripts/charge_closure.TRUST_DOCS). (file, impl, function) -> item.
# A row is bound only while the clause is stated on the source: the certificate
# adds TRUST_DOC + 'file|function' to the verified set for each function whose
# clause scripts/charge_closure.stated_safety_clauses finds. Box::from_raw is
# not one of them (its premise also needs its own policy literal `Unmetered` to
# name no ledger, which is library code, not the caller's promise): it is a
# KANI_TRUST_ROWS row below.
TRUST_BOUNDARY_ROWS = {
    ('src/boxed/owned.rs', 'Box', 'from_raw_parts'): 'public-unsafe-caller',
    ('src/vec/ownership.rs', 'Vec', 'from_raw_parts'): 'public-unsafe-caller',
}
TRUST_DOC = 'trust-doc:'
# The pinned text of each such function (whitespace removed): the premise is the
# caller's promise only for this body, which stores the caller's words unchanged.
TRUST_ROW_TEXT = {
    ('src/boxed/owned.rs', 'Box', 'from_raw_parts'): dict(
        contracts=('transferred_credit',),
        text='pubunsafefnfrom_raw_parts(ptr:NonNull<T>,policy:P)->Self{Self{ptr,policy,marker:PhantomData,}}'),
    ('src/vec/ownership.rs', 'Vec', 'from_raw_parts'): dict(
        contracts=('transferred_credit',),
        text='pubunsafefnfrom_raw_parts(ptr:NonNull<T>,len:usize,capacity:usize,policy:P,limit:L,)->Self{Self{ptr,'
             'len:Checked::new(len),cap:unsafe{crate::capacity::Capacity::from_validated_raw(capacity)},policy,limit,'
             'marker:PhantomData,}}'),
}


# Issue #16 unit 2 (owner approval of 2026-12-08): a credit row whose premise is
# the charge promise of the public unsafe caller (the TRUST_DOCS clause, marked
# stated on the source) together with one library fact proved by actual-Rust
# Kani. Reported as instantiated-kani+trust; the row-level rule is separate
# from rule C of scripts/local_acceptance.py (contract-level, core-semantics).
# Box::from_raw: the caller promises storage without a budget charge; the
# library's policy literal `Unmetered` names no ledger (the pinned impl and the
# harness of scripts/policy_spec.py, SIMPLE[('Unmetered', 'budget')]).
KANI_TRUST_ROWS = {
    ('src/boxed/owned.rs', 'Box', 'from_raw'): dict(
        item='public-unsafe-caller', contracts=('transferred_credit',),
        text='pubunsafefnfrom_raw(ptr:*mutT)->Self{unsafe{Self::from_raw_parts(NonNull::new_unchecked(ptr),Unmetered)}}',
        fact=('Unmetered', 'budget')),
}


def kani_trust_row(contract, site, verified):
    """INSTANTIATED_TRUST for a KANI_TRUST_ROWS credit row whose # Safety clause is marked stated
    and whose Kani fact (policy determinism, with its control) is verified, else None."""
    if site is None:
        return None
    key = (site.get('file'), re.sub(r'\s+', '', site.get('context', '')).split('<')[0], site.get('function'))
    if key not in KANI_TRUST_ROWS or contract not in KANI_TRUST_ROWS[key]['contracts']:
        return None
    if TRUST_DOC + key[0] + '|' + key[2] not in verified or not policy_determinism(verified):
        return None
    return 'instantiated-kani+trust'


def check_kani_trust_rows(root, rows=None):
    """Refuse a KANI_TRUST_ROWS entry unless its item is public-unsafe-caller with a TRUST_DOCS
    clause, its function is a `pub unsafe fn` with exactly the pinned text, its contracts are
    credit contracts, and its Kani fact is a pinned simple policy of scripts/policy_spec.py.
    Returns key -> item."""
    import charge_closure as cc
    import local_acceptance
    import policy_spec
    rows = KANI_TRUST_ROWS if rows is None else rows
    assert not set(rows) & set(TRUST_BOUNDARY_ROWS), 'a row is both trust-boundary and instantiated-kani+trust'
    for key, row in rows.items():
        file, _, name = key
        assert row['item'] == 'public-unsafe-caller' and (file, name) in cc.TRUST_DOCS, ('mixed row without a TRUST_DOCS clause', key)
        assert set(row['contracts']) <= set(cc.CONTRACTS), ('mixed row of a non-credit contract', key)
        assert row['fact'] in policy_spec.SIMPLE, ('mixed row whose Kani fact is not a pinned policy harness', key)
        assert row['text'].startswith('pubunsafefn' + name + '('), ('not a public unsafe fn', key)
        source = local_acceptance.compact((Path(root) / file).read_text())
        assert source.count(row['text']) == 1, ('mixed row function changed', key)
    return {key: row['item'] for key, row in rows.items()}


def trust_row(contract, site, verified):
    """TRUSTED for a credit row of TRUST_BOUNDARY_ROWS whose # Safety clause is marked stated, else None."""
    if site is None:
        return None
    key = (site.get('file'), re.sub(r'\s+', '', site.get('context', '')).split('<')[0], site.get('function'))
    if key not in TRUST_BOUNDARY_ROWS or contract not in TRUST_ROW_TEXT[key]['contracts']:
        return None
    return TRUSTED if TRUST_DOC + key[0] + '|' + key[2] in verified else None


# Issue #16, unit 9 (rebinding approved by the owner on 2026-11-29): the pinned
# text of each trust-boundary contract. `check_trusted` accepts a contract only
# when its maintained requires is exactly the listed conjuncts (one, naming the
# item), the spec it names is the pinned definition, the product function is
# the public unsafe fn of the item, and every bound row is in that function.
TRUST_TEXT = {
    'string_raw_parts_caller': dict(
        model='tools/memory-proof/string.verus.rs',
        requires=['string_raw_parts_contract(s,len,cap,limit)'],
        spec=('spec fn string_raw_parts_contract(',
              'specfnstring_raw_parts_contract(s:RawStorage,len:usize,cap:usize,limit:usize)->bool{'
              'len<=cap&&cap<=limit&&raw_valid(s)&&s.cap==cap&&s.size==1&&s.align==1'),
        file='src/string/convert.rs', impl='String', function='from_raw_parts',
        signature='pubunsafefnfrom_raw_parts(ptr:NonNull<u8>,len:usize,cap:usize,policy:P,limit:L,)->Self{'),
    # `safety_clause`: the clause the `# Safety` section of the function must state.
    # `owner`: the closure owner whose sites include every library call of the
    # function; the basis holds only while scripts/owner_closure.py reports it closed.
    'raw_parts_owner': dict(
        model='tools/memory-proof/owner-state.verus.rs',
        requires=['vec_raw_parts_contract(len,cap,limit,size)'],
        spec=('spec fn vec_raw_parts_contract(',
              'specfnvec_raw_parts_contract(len:usize,cap:usize,limit:usize,size:usize)->bool{'
              'len<=cap&&cap<=limit&&byte_valid(cap,size)'),
        file='src/vec/ownership.rs', impl='Vec', function='from_raw_parts',
        signature='pubunsafefnfrom_raw_parts(ptr:NonNull<T>,len:usize,capacity:usize,policy:P,limit:L,)->Self{',
        safety_clause='valid array layout, len <= capacity <= limit.', owner='Vec'),
    # Issue #16 unit 6. `safety` is the function's whole `# Safety` section with its
    # signature line, as source text: the documented contract the spec writes out.
    # `body` is the whole function (whitespace removed): the pointer is the caller's.
    **{name: dict(
        model='tools/memory-proof/shared.verus.rs',
        requires=['shared_raw_credit_contract(h,strong)'],
        spec=('spec fn shared_raw_credit_contract(',
              'specfnshared_raw_credit_contract(h:RawStorage,strong:usize)->bool{raw_valid(h)&&strong>=1'),
        file='src/shared.rs', impl='Strong', function=function, signature=signature, safety=safety, body=body)
       for name, function, signature, safety, body in (
           ('shared_raw_increment_caller', 'try_increment_strong_count',
            'pubunsafefntry_increment_strong_count(ptr:NonNull<Control<C,P,T>>)->Result<(),Error>{',
            '    /// # Safety\n'
            '    /// ptr names a live allocation of this exact type with an existing strong\n'
            '    /// credit. Success creates one additional credit; failure changes nothing.\n'
            '    pub unsafe fn try_increment_strong_count(',
            'pubunsafefntry_increment_strong_count(ptr:NonNull<Control<C,P,T>>)->Result<(),Error>{'
            'let(strong,weak)=unsafe{counts(ptr)};ifstrong.upgrade(weak)?{Ok(())}else{Err(Error::InvalidStructure)}}'),
           ('shared_raw_decrement_caller', 'decrement_strong_count',
            'pubunsafefndecrement_strong_count(ptr:NonNull<Control<C,P,T>>){',
            '    /// # Safety\n'
            '    /// ptr owns one live strong credit of this exact type, which is consumed.\n'
            '    pub unsafe fn decrement_strong_count(',
            'pubunsafefndecrement_strong_count(ptr:NonNull<Control<C,P,T>>){drop(unsafe{Self::from_raw(ptr)});}'))},
    # Issue #16 unit 6, question 5. `rows` names the pinned row table: (file, function, block) -> the
    # statement that reads the operand out of a NonNull, directly before the block.
    # Issue #16, group B (applied by precedent, 2026-12-10): the cast of the safe `&mut [u8]`
    # argument of Scratch::from_bytes, in the body-pinned form of group A: `body` is the whole
    # function and `block` the call each bound row must contain (whitespace removed).
    'scratch_bytes_storage_caller': dict(
        model='tools/memory-proof/scratch.verus.rs',
        requires=['safe_byte_slice(s)'],
        spec=('spec fn safe_byte_slice(', 'specfnsafe_byte_slice(s:RawStorage)->bool{raw_valid(s)&&s.size==1&&s.align==1'),
        file='src/scratch.rs', impl='Scratch', function='from_bytes',
        body="pubfnfrom_bytes(bytes:&'amut[u8])->Self{letstorage=unsafe{slice::from_raw_parts_mut(bytes.as_mut_ptr().cast::<MaybeUninit<u8>>(),bytes.len())};Self::new(storage)}",
        block='slice::from_raw_parts_mut(bytes.as_mut_ptr().cast::<MaybeUninit<u8>>(),bytes.len())'),
    # Issue #16 unit 4: the whole function is pinned, and `adopts` are the std
    # conversion and the three words read from its result, inside that body.
    'deque_raw_parts_caller': dict(
        model='tools/memory-proof/deque.verus.rs',
        requires=['std_adopted_storage(s)'],
        spec=('spec fn std_adopted_storage(', 'specfnstd_adopted_storage(s:RawStorage)->bool{raw_valid(s)'),
        file='src/deque.rs', impl='VecDeque', function='try_from_std_in',
        signature='pubfntry_from_std_in(source:alloc::collections::VecDeque<T>,policy:P,limit:L,)'
                  '->Result<Self,Rejected<alloc::collections::VecDeque<T>>>{',
        adopts=('letmutvec=mem::ManuallyDrop::new(alloc::vec::Vec::from(source));',
                'Vec::from_raw_parts(NonNull::new_unchecked(vec.as_mut_ptr()),vec.len(),cap,policy,limit,)'),
        body='pubfntry_from_std_in(source:alloc::collections::VecDeque<T>,policy:P,limit:L,)->Result<Self,Rejected<alloc::collections::VecDeque<T>>>{letcap=ifmem::size_of::<T>()==0{limit.max_len()}else{source.capacity()};ifsource.len()>limit.max_len()||cap>limit.max_len(){returnErr(Rejected{value:source,error:Error::Capacity,});}let(_,layout)=matchCapacity::<T>::try_new(cap){Ok(x)=>x,Err(error)=>{returnErr(Rejected{value:source,error,});}};{letreservation=matchpolicy.budget().reserve(layout.size()){Ok(r)=>r,Err(error)=>{returnErr(Rejected{value:source,error,});}};ifletSome(r)=reservation{r.commit().retain()}}letmutvec=mem::ManuallyDrop::new(alloc::vec::Vec::from(source));letowner=unsafe{Vec::from_raw_parts(NonNull::new_unchecked(vec.as_mut_ptr()),vec.len(),cap,policy,limit,)};Ok(Self::from_vec(owner))}'),
    'shared_non_null_caller': dict(
        model='tools/memory-proof/shared.verus.rs',
        requires=['shared_non_null_source(address)'],
        spec=('spec fn shared_non_null_source(', 'specfnshared_non_null_source(address:usize)->bool{address!=0'),
        rows='NON_NULL_ROWS'),
    # `calls`: the rows are the pinned call blocks of scripts/hash_map_bindings.ENTROPY_CALLS
    # (free functions of one file) instead of the body of one public unsafe fn.
    'hash_entropy_caller': dict(
        model='tools/memory-proof/hash-map.verus.rs',
        requires=['entropy_source_contract(length,written)'],
        spec=('spec fn entropy_source_contract(',
              'specfnentropy_source_contract(length:usize,written:isize)->bool{written<=length'),
        file='src/collections/hash_map/entropy.rs', calls='entropy_calls',
        functions=('sys_getrandom', 'read_urandom', 'os_seed')),
    'hash_neon_mask_octet': dict(
        model='tools/memory-proof/hash-map.verus.rs', proof=True,
        requires=['neon_weighted_octet(a,b,c,d,e,f,g,h)'],
        spec=('spec fn neon_weighted_octet(',
              'specfnneon_weighted_octet(a:u8,b:u8,c:u8,d:u8,e:u8,f:u8,g:u8,h:u8)->bool{a&1==a&&b&2==b&&c&4==c&&d&8==d'
              '&&e&16==e&&f&32==f&&g&64==g&&h&128==h'),
        file='src/collections/hash_map/group.rs', calls='neon_calls', functions=('neon_mask',)),
    'hash_neon_nibble_pair': dict(
        model='tools/memory-proof/hash-map.verus.rs', proof=True,
        requires=['neon_comparison_pair(lo,hi)'],
        spec=('spec fn neon_comparison_pair(',
              'specfnneon_comparison_pair(lo:u8,hi:u8)->bool{(lo==0||lo==255)&&(hi==0||hi==255)'),
        file='src/collections/hash_map/group.rs', calls='neon_calls', functions=('neon_nibbles',)),
    # Issue #16, group A (applied by precedent on 2026-12-10). The public unsafe fns of InitSlot: the
    # one conjunct is the documented contract, which the `# Safety` section must state.
    **{name: dict(model='tools/memory-proof/raw-owner.verus.rs', requires=[conjunct], spec=spec, file='src/init.rs', impl='InitSlot',
                  function=function, signature=signature, safety_clause=clause)
       for name, conjunct, spec, function, signature, clause in (
           ('init_from_raw_caller', 'init_slot_raw_contract(a)',
            ('spec fn init_slot_raw_contract(', 'specfninit_slot_raw_contract(a:RawStorage)->bool{raw_valid(a)&&a.cap==1'),
            'from_raw', "pubunsafefnfrom_raw<'a>(ptr:NonNull<T>)->InitSlot<'a,T>whereT:'a,{",
            'The pointer must be aligned, writable storage for T, initially uninitialized.'),
           ('init_mark_initialized_caller', 'init_slot_written_contract(written)',
            ('spec fn init_slot_written_contract(', 'specfninit_slot_written_contract(written:bool)->bool{written'),
            'mark_initialized', 'pubunsafefnmark_initialized(&mutself)->Result<(),Error>{',
            'All bytes/fields required by T must now be initialized and valid.'),
           ('init_disarm_field_caller', 'init_slot_transferred_contract(transferred)',
            ('spec fn init_slot_transferred_contract(', 'specfninit_slot_transferred_contract(transferred:bool)->bool{transferred'),
            'disarm_field', 'pubunsafefndisarm_field(mutself){',
            "The value's cleanup ownership must have been transferred to its parent."))},
    # `core-semantics` with the whole product function pinned (`body`, comment-stripped and
    # compacted); every row is an unsafe block or literal of that function containing `block`.
    'copy_slice_trust_caller': dict(
        model='tools/memory-proof/raw-owner.verus.rs', requires=['safe_slice_pair(a,b,la,lb)'],
        spec=('spec fn safe_slice_pair(', 'specfnsafe_slice_pair(a:RawStorage,b:RawStorage,la:usize,lb:usize)->bool{'
              'raw_valid(a)&&raw_valid(b)&&a.cap==la&&b.cap==lb&&a.size==b.size&&a.align==b.align'
              '&&(a.baseasint+a.capasint*a.sizeasint<=b.baseasint||b.baseasint+b.capasint*b.sizeasint<=a.baseasint)'),
        file='src/clone.rs', impl='', function='try_copy_slice', block='core::ptr::copy_nonoverlapping(',
        body='pubfntry_copy_slice<T:Copy>(source:&[T],destination:&mut[T])->Result<(),Error>{ifsource.len()!=destination.len()'
             '{returnErr(Error::Bounds);}unsafe{core::ptr::copy_nonoverlapping(source.as_ptr(),destination.as_mut_ptr(),'
             'source.len());}Ok(())}'),
    'array_slice_trust_caller': dict(
        model='tools/memory-proof/raw-owner.verus.rs', requires=['safe_array_slice_pair(a,b,source,destination,width,size)'],
        spec=('spec fn safe_array_slice_pair(', 'specfnsafe_array_slice_pair(a:RawStorage,b:RawStorage,source:usize,'
              'destination:usize,width:usize,size:usize)->bool{raw_valid(a)&&raw_valid(b)&&a.cap==source&&b.cap==destination'
              '&&a.size==b.size&&a.align==b.align&&a.sizeasint==widthasint*sizeasint&&sizeasint%a.alignasint==0'),
        file='src/clone.rs', impl='[T;N]', function='try_copy_slice_from', block='core::slice::from_raw_parts(',
        body='fntry_copy_slice_from(source:&[Self],destination:&mut[Self])->Option<Result<(),Error>>{letlen=match'
             'geometry::flatten_count(source.len(),destination.len(),N){Ok(len)=>len,Err(error)=>returnSome(Err(error)),};'
             'let(source,destination)=unsafe{(core::slice::from_raw_parts(source.as_ptr().cast::<T>(),len),'
             'core::slice::from_raw_parts_mut(destination.as_mut_ptr().cast::<T>(),len),)};T::try_copy_slice_from(source,destination)}'),
    'local_array_initialize_caller': dict(
        model='tools/memory-proof/raw-owner.verus.rs', requires=['local_array_storage(a,n)'],
        spec=('spec fn local_array_storage(', 'specfnlocal_array_storage(a:RawStorage,n:usize)->bool{raw_valid(a)&&a.cap==n'),
        file='src/clone.rs', impl='', function='array_from_fn', block='crate::init::prefix::initialize(ptr,N,',
        body="pub(crate)fnarray_from_fn<T,constN:usize>(mutf:implFnMut(usize)->Result<T,Error>,)->Result<[T;N],Error>{"
             "letmutstorage=core::mem::MaybeUninit::<[T;N]>::uninit();letptr=core::ptr::NonNull::from(&mutstorage).cast::<T>();"
             "letmutinitialize=|index,slot:&mutcrate::init::InitSlot<'_,T>|{slot.write(f(index)?).map(|_|()).map_err(|e|e.error)};"
             "unsafe{crate::init::prefix::initialize(ptr,N,&mutinitialize)}.map_err(|e|matche{crate::error::InitError::Storage(e)"
             "|crate::error::InitError::Initialize(e)=>e,})?;Ok(unsafe{storage.assume_init()})}"),
    'slice_capacity_caller': dict(
        model='tools/memory-proof/raw-owner.verus.rs', requires=['safe_slice_extent(len,size)'],
        spec=('spec fn safe_slice_extent(', 'specfnsafe_slice_extent(len:usize,size:usize)->bool{lenasint*sizeasint<=isize::MAXasint'),
        file='src/capacity.rs', impl='Capacity', function='for_slice', block='',
        body='pub(crate)fnfor_slice(values:&[T],limit:usize)->Self{letcount=logical_capacity(mem::size_of::<T>(),values.len(),limit);'
             'Self{count:Checked::new(count),element:PhantomData,}}'),
}


def safety_section(root, file, name):
    """The doc comment of the one `pub unsafe fn name` of `file`, from its `# Safety` heading on."""
    lines = (Path(root) / file).read_text().splitlines()
    heads = [i for i, line in enumerate(lines) if re.match(r'\s*pub unsafe fn ' + re.escape(name) + r'\s*[(<]', line)]
    assert len(heads) == 1, ('not the public unsafe fn of the item', file, name)
    i = heads[0] - 1
    while i >= 0 and lines[i].strip().startswith('#['):
        i -= 1
    doc = []
    while i >= 0 and lines[i].strip().startswith('///'):
        doc.insert(0, lines[i].strip()[3:].strip())
        i -= 1
    return ' '.join(doc[doc.index('# Safety'):]) if '# Safety' in doc else ''


def _proof_requires(root, name, model):
    """The conjuncts of the `requires` of a maintained `proof fn`."""
    import local_acceptance
    text = (Path(root) / model).read_text()
    heads = list(re.finditer(r'\nproof\s+fn\s+' + name + r'\s*\(', text))
    assert len(heads) == 1, ('maintained lemma missing or duplicated', name)
    rest = text[heads[0].end():]
    m = re.search(r'\brequires\b(.*?)(?:\bensures\b|$)', rest[:rest.index('\n{')], re.S)
    assert m, ('maintained lemma without requires', name)
    return local_acceptance.conjuncts_of(local_acceptance.compact(m.group(1)))


# Issue #16 unit 6, owner decision on question 2 of 2026-12-08 (docs/premise-proofs.md, "Allocation
# as an owner"): rows of scripts/allocation_closure.ROWS are instantiated-kani (the guard's own
# invariant) or instantiated-kani+local (a local fact discharged at the row's callee by the Kani
# run of the real function), under the three widenings limited to the owner Allocation<C, P>. A
# row has the basis only while the closure is checked on this source (ALLOCATION_CHECKED, added
# by the certificate after allocation_closure.check and check_rows pass) and every harness and
# every Kani product-defect control of the closure is in the verified set.
ALLOCATION_CHECKED = 'allocation-closure:checked'


def allocation_basis(contract, site, verified):
    """INSTANTIATED or INSTANTIATED_LOCAL for a row of the allocation closure, else None."""
    import allocation_closure as ac
    if site is None or ALLOCATION_CHECKED not in verified:
        return None
    entry = ac.row(contract, site)
    if entry is None:
        return None
    needed = [*('kani:' + ac.qualify(h) for h in ac.HARNESSES), *('kani-control:' + c[0] for c in ac.KANI_CONTROLS)]
    if not all(x in verified for x in needed):
        return None
    return entry['basis']



# Issue #16 unit 6, the composition of the credit and allocation closures (owner decisions
# 699434f, 07fe4e4 and cffb6b5): rows of scripts/handle_closure.ROWS. Every handle can be one a
# user rebuilt by the public unsafe from_raw, so the rows take the +trust form.
HANDLE = 'pinned-handle-induction'
HANDLE_TRUST = 'pinned-handle-induction+trust'


def handle_basis(contract, site, verified):
    import handle_closure
    return handle_closure.basis(contract, site, verified)


# Issue #16 unit 5, the basis auto-trait-shadow (owner decisions a31ffad and 7492d77 on
# claude/busy-turing-9o50cg): the eight unsafe impl Send/Sync rows of scripts/auto_trait_basis.ROWS.
AUTO_TRAIT = 'auto-trait-shadow'


def auto_trait_basis(contract, site, verified, closure=None):
    import auto_trait_basis
    return auto_trait_basis.basis(contract, site, verified, closure)


# Issue #16 unit 3, the two B-tree bases (owner decisions of 2026-12-09 on
# claude/busy-turing-9o50cg: the rule text, item 2 as a temporary non-blocking
# exception, item 5 option (a)): granted per contract by scripts/btree_rowcheck.py.
LOCAL_INDUCTION = 'local-induction@projection'
SAMPLED_PROJECTION = 'model-projection@sampled-kani'


def btree_basis(contract, site, verified):
    import btree_rowcheck
    return btree_rowcheck.basis(contract, site, verified)


# Issue #16 unit 5, the hash basis (owner decision d2be10c on claude/busy-turing-9o50cg):
# rows granted by scripts/hash_rowcheck.py. Closed as a follow-up, NOT completion: the basis
# is not in NAMED_BASES, its rows are in BLOCKING, and the certificate lists them in the
# separate "follow-up" group, never in a proved or completed count.
HASH_FOLLOWUP = 'model-projection@kani-k46'


def hash_basis(contract, site, verified):
    import hash_rowcheck
    return hash_rowcheck.basis(contract, site, verified)


# Issue #16 unit 5, owner decision 5957efd (option 1): a hash-only trust-row check for
# HashMap::get_disjoint_unchecked_mut (scripts/hash_trust_row.py). Separate from
# TRUST_BOUNDARY_ROWS / check_trusted_rows, which keep their meaning; item public-unsafe-caller.
def hash_trust_row(contract, site, verified):
    import hash_trust_row
    return hash_trust_row.basis(contract, site, verified)


TOTAL_KERNEL_CONTRACTS = ('shared_count_read_caller', 'shared_take_last_caller', 'shared_unique_caller', 'shared_publish_caller')


def check_total_kernels(root, rows=()):
    """Issue #16 unit 6, question 4: the four contracts have no requires, and each of their rows is a
    whole body of a LocalCount method routed by shared_bindings.TOTAL_KERNELS (AtomicCount rows stay
    stated: owner decision on question 3)."""
    import shared_bindings
    text = (Path(root) / 'tools/memory-proof/shared.verus.rs').read_text()
    assert set(shared_bindings.TOTAL_KERNELS.values()) == set(TOTAL_KERNEL_CONTRACTS), 'total kernel contracts changed'
    for name in TOTAL_KERNEL_CONTRACTS:
        heads = list(re.finditer(r'\nfn\s+' + name + r'\s*\(', text))
        assert len(heads) == 1, ('maintained caller missing or duplicated', name)
        rest = text[heads[0].end():]
        head = rest[:rest.index('\n{')]
        assert not re.search(r'\brequires\b', head) and re.search(r'\bensures\b', head), ('total kernel contract with a requires', name)
        assert premise(name) == dict(ESTABLISHED[name]) and premise(name)['basis'] == 'no-premise', ('not a no-premise contract', name)
    for site, contract in rows:
        if contract not in TOTAL_KERNEL_CONTRACTS:
            continue
        context = re.sub(r'\s+', '', site.get('context', ''))
        assert site.get('file') == 'src/shared/count.rs' and site.get('kind') == 'body' and context == 'LocalCount' \
            and shared_bindings.TOTAL_KERNELS.get(site.get('function')) == contract, ('total kernel row outside its method', contract, site)
    return TOTAL_KERNEL_CONTRACTS


BUDGET_KERNEL_CONTRACTS = ('budget_same_domain_caller', 'budget_is_metered_caller', 'budget_field_caller',
                           'budget_copy_clone_caller', 'budget_retain_caller')


def check_budget_kernels(root, rows=()):
    """Issue #16 group C (question 4 of unit 6 applied by precedent): the five contracts have no
    requires, each of their rows is a whole body routed by shared_bindings.BUDGET_KERNELS, and each
    routed body is pinned by shared_bindings.PHASES."""
    import shared_bindings
    text = (Path(root) / 'tools/memory-proof/shared.verus.rs').read_text()
    assert set(shared_bindings.BUDGET_KERNELS.values()) == set(BUDGET_KERNEL_CONTRACTS), 'budget kernel contracts changed'
    assert len(shared_bindings.BUDGET_KERNELS) == 9 and set(shared_bindings.BUDGET_KERNELS) <= set(shared_bindings.PHASES), \
        'budget kernel rows changed'
    for name in BUDGET_KERNEL_CONTRACTS:
        heads = list(re.finditer(r'\nfn\s+' + name + r'\s*\(', text))
        assert len(heads) == 1, ('maintained caller missing or duplicated', name)
        rest = text[heads[0].end():]
        head = rest[:rest.index('\n{')]
        assert not re.search(r'\brequires\b', head) and re.search(r'\bensures\b', head), ('budget kernel contract with a requires', name)
        assert premise(name) == dict(ESTABLISHED[name]) and premise(name)['basis'] == 'no-premise', ('not a no-premise contract', name)
    for site, contract in rows:
        if contract not in BUDGET_KERNEL_CONTRACTS:
            continue
        assert site.get('kind') == 'body' and shared_bindings.budget_kernel(site) == contract, \
            ('budget kernel row outside its body', contract, site)
    return BUDGET_KERNEL_CONTRACTS


def check_trusted(root, rows=(), table=None):
    """Refuse the basis trust-boundary unless its contract text is exactly one fixed item."""
    import local_acceptance
    table = TRUST_TEXT if table is None else table
    assert set(table) == set(TRUST_BOUNDARY), ('trust-boundary contract without a pinned text', sorted(TRUST_BOUNDARY))
    for name, row in table.items():
        assert TRUST_BOUNDARY[name] in TRUST_BOUNDARY_ITEMS, ('trust-boundary item outside the fixed list', name)
        conjuncts = _proof_requires(root, name, row['model']) if row.get('proof') \
            else local_acceptance.requires(root, name, row['model'])
        assert conjuncts == row['requires'], ('trust-boundary requires is not exactly its item', name, conjuncts)
        text = (Path(root) / row['model']).read_text()
        head, expected = row['spec']
        assert text.count(head) == 1, ('trust-boundary spec missing or duplicated', name)
        start = text.index(head)
        assert local_acceptance.compact(text[start:text.index('\n}\n', start)]) == expected, \
            ('trust-boundary spec changed', name)
        if 'rows' in row:
            # A Rust guarantee about an operand (core-semantics): every pinned block follows
            # the pinned statement that reads its operand out of a NonNull.
            assert TRUST_BOUNDARY[name] == 'core-semantics', ('row-pinned trust contract of another item', name)
            import shared_bindings
            pinned = getattr(shared_bindings, row['rows'])
            assert pinned, ('trust-boundary contract without pinned rows', name)
            for (file, function, block), origin in pinned.items():
                assert 'NonNull::new_unchecked(' in block and 'from_raw' not in block, ('not a bare NonNull::new_unchecked block', block)
                assert re.search(r'=(?:NonNull::slice_from_raw_parts\(|Self::into_raw\(this\)|__ptr\.as_ptr\(\))', origin), \
                    ('operand is not read out of a NonNull', origin)
                source = local_acceptance.compact((Path(root) / file).read_text())
                body = block[len('unsafe'):] if block.startswith('unsafe') else block
                found = re.findall(re.escape(origin) + r'(?:letptr=)?unsafe' + re.escape(body), source)
                assert len(found) == 1, ('pinned NonNull row changed', file, function, block)
            continue
        if row.get('calls'):
            import hash_map_bindings
            assert row['file'] in (hash_map_bindings.ENTROPY_FILE, hash_map_bindings.NEON_FILE)
            getattr(hash_map_bindings, row['calls'])(root)
            continue
        if 'body' in row and 'signature' not in row:
            # Issue #16, group A: a Rust guarantee about the safe references, slices or local arrays
            # of one product function, pinned whole; its guards are modelled in the maintained fn.
            assert TRUST_BOUNDARY[name] == 'core-semantics', ('body-pinned trust contract of another item', name)
            source = local_acceptance.compact(re.sub(r'//[^\n]*', '', (Path(root) / row['file']).read_text()))
            assert source.count(row['body']) == 1, ('pinned product function changed', name)
            assert 'unsafe' not in row['body'].split('{', 1)[0], ('a body-pinned trust contract of an unsafe fn', name)
            continue
        assert TRUST_BOUNDARY[name] in ('public-unsafe-caller', 'std-adoption'), ('signature-pinned trust contract of another item', name)
        source = local_acceptance.compact((Path(root) / row['file']).read_text())
        if TRUST_BOUNDARY[name] == 'std-adoption':
            # The adopted words come from the pinned std conversion inside the pinned whole body.
            assert row.get('adopts') and all(text in row.get('body', '') for text in row['adopts']), \
                ('std-adoption contract without its pinned std conversion', name)
        assert source.count(row['signature']) == 1, ('not the public unsafe fn of the item', name)
        if 'safety_clause' in row:
            assert row['safety_clause'] in safety_section(root, row['file'], row['function']), \
                ('the # Safety section does not state the trusted requirement', name)
        # Optional pins (issue #16 unit 6): the documented contract and the whole body.
        if 'safety' in row:
            assert (Path(root) / row['file']).read_text().count(row['safety']) == 1, \
                ('documented contract of the public unsafe fn changed', name)
        if 'body' in row:
            assert source.count(row['body']) == 1, ('public unsafe fn body changed', name)
    for site, contract in rows:
        if contract not in table:
            continue
        row = table[contract]
        if 'rows' in row:
            import shared_bindings
            key = (site.get('file'), site.get('function'), shared_bindings.compact(site.get('expression')))
            assert key in getattr(shared_bindings, row['rows']), ('trust-boundary row outside its pinned rows', contract, site)
            continue
        if row.get('calls'):
            import hash_map_bindings
            assert site.get('file') == row['file'] and site.get('kind') == 'unsafe_block' \
                and site.get('function') in row['functions'] and not site.get('context', '').strip(), \
                ('trust-boundary row outside its pinned calls', contract, site)
            continue
        context = re.sub(r'\s+', '', site.get('context', '')).split('<')[0]
        assert site.get('file') == row['file'] and context == row['impl'] and site.get('function') == row['function'], \
            ('trust-boundary row outside its public unsafe fn', contract, site)
        if 'block' in row:
            assert row['block'] in re.sub(r'\s+', '', site.get('expression', '')), ('trust-boundary row is not the pinned block', contract, site)
    check_trusted_rows(root)
    check_kani_trust_rows(root)
    check_total_kernels(root, rows)
    check_budget_kernels(root, rows)
    return {name: TRUST_BOUNDARY[name] for name in table}


def check_trusted_rows(root, rows=None, text=None):
    """Refuse a TRUST_BOUNDARY_ROWS entry unless its item is in the fixed list, its function
    is a TRUST_DOCS public unsafe fn with exactly the pinned text, and its contracts are credit
    contracts. Returns key -> item."""
    import charge_closure as cc
    import local_acceptance
    rows = TRUST_BOUNDARY_ROWS if rows is None else rows
    text = TRUST_ROW_TEXT if text is None else text
    assert set(rows) == set(text), ('trust-boundary row without a pinned text', sorted(set(rows) ^ set(text)))
    for key, item in rows.items():
        file, _, name = key
        assert item in TRUST_BOUNDARY_ITEMS, ('trust-boundary item outside the fixed list', key)
        assert item == 'public-unsafe-caller' and (file, name) in cc.TRUST_DOCS, ('trust-boundary row without a TRUST_DOCS clause', key)
        assert set(text[key]['contracts']) <= set(cc.CONTRACTS), ('trust-boundary row of a non-credit contract', key)
        pinned = text[key]['text']
        assert pinned.startswith('pubunsafefn' + name + '('), ('not a public unsafe fn', key)
        source = local_acceptance.compact((Path(root) / file).read_text())
        assert source.count(pinned) == 1, ('trust-boundary row function changed', key)
    return dict(rows)

# The owner invariants in the words of the maintained functions, and the
# instantiations at which scripts/owner_closure.py closes them.
OWNER_INVARIANT = {
    'Buffer': dict(requires='{len}<={cap},byte_valid({cap},size)',
                   files=('src/boxed/buffer.rs',),
                   instantiations=['T = () for every method and lend (zero-sized element, Unmetered)',
                                   'T = u8, u64, [u64; 200] and a 64-aligned 64-byte type for reserve and finish, '
                                   'with storage::reallocate and storage::deallocate stubbed']),
    # Issue #16, unit 4: Vec closes jointly with VecDeque. The maintained
    # functions state the Vec invariant in two texts: `owner_valid` of an
    # OwnerState, or its expansion over the three words (`form='expanded'`).
    'Vec': dict(requires='owner_valid({s},size)',
                expanded='{len}<={cap}<={limit},byte_valid({cap},size)',
                files=('src/vec.rs', 'src/vec/convenience.rs', 'src/vec/edit.rs', 'src/vec/ownership.rs'),
                instantiations=['T = () for every Vec method and lend (zero-sized element, Unmetered; one exchange '
                                'fixture with Budget::Limited), jointly with VecDeque (scripts/owner_closure.py)',
                                'T = [(); 1] and [(); N] for the bitwise extension and try_into_flattened',
                                'T = u8, u64, [u64; 200] and a 64-aligned 64-byte type for the capacity paths '
                                '(try_reserve, try_reserve_exact, grow, reserve_length, try_shrink_to, the capacity '
                                'constructors), with the storage functions stubbed']),
    # Issue #16, Vec and Box local premises: the pair owner vec::IntoIter (scripts/owner_closure.py,
    # PAIRS). The harness invariant closure_iter_invariant (front <= back <= owner.cap, owner.len == 0)
    # with the Vec invariant of its owner implies this text.
    'IntoIter': dict(requires='{front}<={back}<={cap},byte_valid({cap},size)',
                     files=('src/vec/ownership.rs',),
                     instantiations=['T = () for the literal of Vec::into_iter, the two cursor steps, the whole-value '
                                     'exchange of try_clone_from and every method of the iterator (zero-sized element, '
                                     'Unmetered, LengthLimit of any word and Unlimited), on a Vec closed by '
                                     'scripts/owner_closure.py; every other use of the two fields is a pinned read']),
    # Owner decision of 2026-12-17 (issue #16, group A): Capacity closed in the instantiated-kani
    # form. The harness invariant layout::array::<T>(count).is_ok() implies this text.
    'Capacity': dict(requires='{cap}asint*sizeasint<=isize::MAXasint',
                     files=('src/capacity.rs',),
                     instantiations=['T = () for every constructor literal and library call of '
                                     'Capacity::from_validated_raw (zero-sized element; scripts/owner_closure.py)',
                                     'T = u8, u64, [u64; 200] and a 64-aligned 64-byte type for the constructors, the '
                                     'from_validated_raw literal and the call in VecDeque::from_vec, with '
                                     'storage::deallocate stubbed']),
    # Owner decision 8ade2a6 with the coordinator acceptances of 2026-12-17 (scripts/slot_owners.py):
    # InitSlot and Prefix over a caller-supplied pointer. `a` is the storage the slot pointer names.
    # Prefix: restated over its real fields (ptr, state); the earlier text named `length`, not a field.
    'InitSlot': dict(requires='raw_valid({a}),{a}.cap==1',
                     files=('src/init.rs',),
                     instantiations=['T = (), u8, u64, [u64; 200] and a 64-aligned 64-byte type, and a drop-counting '
                                     'element (arrays of 2 and 3), over real local MaybeUninit storage; default Kani '
                                     'checks, -Z uninit-checks not used (does not compile on this crate, see '
                                     'docs/verification/memory-proof/README.md); reads of uninitialized memory are not '
                                     'instrumented by this proof']),
    'Prefix': dict(requires='raw_valid({a}),{state}<={a}.cap',
                   files=('src/init/prefix.rs',),
                   instantiations=['T = (), u8, u64, [u64; 200] and a 64-aligned 64-byte type over a local array of 3, '
                                   'every length up to 3 and every failure index, and a drop-counting element; default '
                                   'Kani checks, -Z uninit-checks not used (does not compile on this crate, see '
                                   'docs/verification/memory-proof/README.md); reads of uninitialized memory are not '
                                   'instrumented by this proof']),
}
# The two slot owners close jointly in scripts/slot_owners.py, only when every caller row of their
# constructors is non-blocking; while open, their instantiated rows are stated (not an error).
SLOT_OWNERS = ('InitSlot', 'Prefix')
# Coordinator acceptance 3 of 2026-12-17: the exact (file, context, function) of their rows.
SLOT_CONTEXTS = ({('src/init.rs', "InitSlot<'_,T>", fn) for fn in ('new', 'write', 'get', 'finish', 'drop')}
                 | {('src/init.rs', "InitSlot<'_,[T;N]>", 'try_init_array'), ('src/init/prefix.rs', 'Prefix<T>', 'drop'),
                    ('src/init/prefix.rs', '', 'initialize_one'), ('src/init/prefix.rs', '', 'initialize')})
_BUFFER_EVIDENCE = ('scripts/owner_closure.py reports Buffer closed at the zero-sized element (constructor new, the '
                    'writes of reserve, push, append and finish, the lends of collect and collect_rest, each under '
                    'a closure harness of the buffer group); the maintained requires is the Buffer invariant '
                    'len <= cap with the byte bound, which the harness invariant (layout::array::<T>(cap) == layout) '
                    'implies')
_VEC_EVIDENCE = ('scripts/owner_closure.py reports Vec closed at the zero-sized element jointly with VecDeque (every '
                 'Vec constructor, length and capacity store, lend and library call of Vec::from_raw_parts under a '
                 'closure harness, except the trust-boundary literal of the public unsafe Vec::from_raw_parts, two '
                 'u8-only and two unobservable stores; the VecDeque into_vec harness assumes the VecDeque invariant, '
                 'closed with the retain loop contract approved on 2026-11-28); the maintained requires is the Vec '
                 'invariant len <= cap <= limit with the byte bound, which is vacuous at T = () and asserted by the '
                 'sized capacity harnesses')
_ITER_EVIDENCE = ('scripts/owner_closure.py reports the pair owner IntoIter (src/vec/ownership.rs) closed at the zero-sized '
                  'element: its one literal, its two cursor transitions and its whole-value exchange each under a closure '
                  'harness that assumes only the pair invariant and the Vec invariant and asserts both on every exit, every '
                  'other use of its two private fields a pinned read, and Vec closed; the maintained requires is the pair '
                  'invariant front <= back <= cap with the byte bound of the Vec capacity')
_CAPACITY_EVIDENCE = ('scripts/owner_closure.py reports Capacity closed (owner decision of 2026-12-17): the literals of '
                      'empty, try_new and from_validated_raw and the call in VecDeque::from_vec under closure harnesses '
                      'that assert layout::array::<T>(count).is_ok(), the literal of for_slice under core-semantics '
                      '(its body pinned), and the call in the public unsafe Vec::from_raw_parts under '
                      'public-unsafe-caller; the maintained requires cap * size <= isize::MAX is implied by the '
                      'harness invariant, vacuous at T = () and asserted at the sized instantiations')
_SLOT_EVIDENCE = ('scripts/slot_owners.py (owner decision 8ade2a6, coordinator acceptances of 2026-12-17): InitSlot and '
                  'Prefix closed jointly only when every pinned constructor call has a non-blocking caller row and every '
                  'body site is covered (actual-Rust Kani harnesses over real local storage; the writes of the public '
                  'unsafe mark_initialized and disarm_field under public-unsafe-caller); default Kani checks; '
                  '-Z uninit-checks not used (does not compile on this crate, see memory-proof README); reads of '
                  'uninitialized memory are not instrumented by this proof')
_EVIDENCE = {'Buffer': None, 'Vec': _VEC_EVIDENCE, 'IntoIter': _ITER_EVIDENCE, 'Capacity': _CAPACITY_EVIDENCE,
             'InitSlot': _SLOT_EVIDENCE, 'Prefix': _SLOT_EVIDENCE}
INSTANTIATED_KANI = {
    'buffer_reserve': dict(owner='Buffer', maintained='tools/memory-proof/owner-state.verus.rs',
                           words=dict(len='len', cap='cap'), call_requires=()),
    'buffer_push': dict(owner='Buffer', maintained='tools/memory-proof/operation-closure.verus.rs',
                        words=dict(len='len', cap='cap'), call_requires=()),
    'buffer_finish': dict(owner='Buffer', maintained='tools/memory-proof/operation-closure.verus.rs',
                          words=dict(len='len', cap='cap'), call_requires=()),
    'buffer_collect': dict(owner='Buffer', maintained='tools/memory-proof/operation-closure.verus.rs',
                           words=dict(len='initial', cap='initial_cap'), call_requires=('cb', 'alloc')),
    # Issue #16, Vec and Box local premises: Buffer::append, restated without a limit.
    # Issue #16, Vec and Box local premises: the methods of the Vec iterator.
    'owned_iterator_cursor': dict(owner='IntoIter', maintained='tools/memory-proof/wrapping-memory.verus.rs',
                                  words=dict(front='front', back='back', cap='cap'), call_requires=()),
    # Owner decision of 2026-12-08 (question 1): the Vec invariant of two owners, the text compared
    # once per listed owner word; every row still in Vec<T, P, L>.
    'append_owner': dict(owner='Vec', maintained='tools/memory-proof/owner-state.verus.rs',
                         words=[dict(s='destination'), dict(s='source')], call_requires=()),
    'exchanged_owners': dict(owner='Vec', maintained='tools/memory-proof/owner-state.verus.rs',
                             words=[dict(s='a'), dict(s='b')], call_requires=()),
    # Applied by precedent on 2026-12-08 (question 2; the rule text and buffer_collect): exactly the
    # Vec invariant plus call_requires of the callbacks. `callbacks` lists whole conjunct texts.
    'initialized_operation': dict(owner='Vec', maintained='tools/memory-proof/operation-closure.verus.rs',
                                  words=dict(s='s'), call_requires=('cb',)),
    'complete_splice': dict(owner='Vec', maintained='tools/memory-proof/operation-closure.verus.rs',
                            words=dict(s='original'), call_requires=('cb', 'alloc')),
    'retained_in_owner': dict(owner='Vec', maintained='tools/memory-proof/edit-loops.verus.rs', form='expanded',
                              words=dict(len='len', cap='cap', limit='limit'), call_requires=(),
                              callbacks=('forall|i:usize|call_requires(cb,(i,))',)),
    'dedup_in_owner': dict(owner='Vec', maintained='tools/memory-proof/edit-loops.verus.rs', form='expanded',
                           words=dict(len='len', cap='cap', limit='limit'), call_requires=(),
                           callbacks=('forall|i:usize,j:usize|call_requires(cb,(i,j))',)),
    # Owner decision of 2026-12-08 (question 3): the contract is an actual-Rust Kani harness that
    # scripts/owner_closure.py finds admissible (owner only from a pinned fixture helper, no other
    # assumption, registered in a certificate group); every row in Vec<T, P, L>.
    'kani:suffix_guard_restores_every_admitted_original_length': dict(
        owner='Vec', harness='vec::cursor_proofs::suffix_guard_restores_every_admitted_original_length'),
    'kani:within_capacity_push_preserves_every_numeric_owner': dict(
        owner='Vec', harness='vec::cursor_proofs::within_capacity_push_preserves_every_numeric_owner'),
    'buffer_append': dict(owner='Buffer', maintained='tools/memory-proof/operation-closure.verus.rs',
                          words=dict(len='len', cap='cap'), call_requires=()),
    # Vec (issue #16, unit 4 step E): requires exactly the Vec invariant, every row in Vec<T, P, L>.
    **{name: dict(owner='Vec', maintained='tools/memory-proof/' + file, words=dict(s=s), call_requires=())
       for name, file, s in (('checked_owner_length', 'owner-state.verus.rs', 's'),
                             ('split_owner', 'owner-state.verus.rs', 'original'),
                             ('shortened_owner', 'operation-closure.verus.rs', 's'),
                             ('owner_to_array', 'operation-closure.verus.rs', 's'))},
    **{name: dict(owner='Vec', maintained='tools/memory-proof/' + file, form='expanded',
                  words=dict(len='len', cap='cap', limit='limit'), call_requires=())
       for name, file in (('memory_reserve', 'wrapping-memory.verus.rs'),
                          ('insertion_before_moves', 'wrapping-memory.verus.rs'),
                          ('internal_copy_before_append', 'wrapping-memory.verus.rs'),
                          ('drain_constructor', 'operation-closure.verus.rs'))},
    # Issue #16, Vec and Box local premises: the maintained requires restated as
    # exactly the Vec invariant, every row in Vec<T, P, L> (docs/premise-proofs.md).
    **{name: dict(owner='Vec', maintained='tools/memory-proof/owner-state.verus.rs', words=dict(s='s'),
                  call_requires=()) for name in ('owner_bulk_commit',)},
    **{name: dict(owner='Vec', maintained='tools/memory-proof/wrapping-memory.verus.rs', form='expanded',
                  words=dict(len='len', cap='cap', limit='limit'), call_requires=())
       for name in ('checked_index_before_access', 'removal_before_moves', 'swap_remove_before_moves',
                    'spare_view_before_slice', 'owned_resize_in_owner', 'clone_within_owner',
                    'owned_iterator_constructor')},
    # Owner decision of 2026-12-17 (issue #16, group A): every row in Capacity<T>.
    'capacity_bytes': dict(owner='Capacity', maintained='tools/direct-verus/layout-adapters.rs',
                           words=dict(cap='cap'), call_requires=()),
    # Owner decision 8ade2a6: the rows of the InitSlot and Prefix bodies (SLOT_CONTEXTS).
    'init_slot_owner': dict(owner='InitSlot', maintained='tools/memory-proof/raw-owner.verus.rs',
                            words=dict(a='a'), call_requires=()),
    'prefix_owner': dict(owner='Prefix', maintained='tools/memory-proof/raw-owner.verus.rs',
                         words=dict(a='a', state='state'), call_requires=()),
}


def maintained_requires(root, contract):
    """The compacted `requires` clause of a maintained function, from its source."""
    row = INSTANTIATED_KANI[contract]
    text = (Path(root) / row['maintained']).read_text()
    heads = [m for m in re.finditer(r'\bfn\s+' + contract + r'\s*[<(]', text)]
    assert len(heads) == 1, ('maintained function missing or duplicated', contract)
    rest = text[heads[0].end():]
    # The clause ends at `ensures`, or at the body when there is none.
    m = re.search(r'\brequires\b(.*?)(?:\bensures\b|$)', rest[:rest.index('{')] if '{' in rest else rest, re.S)
    assert m, ('maintained function without requires', contract)
    return re.sub(r'\s+', '', m.group(1))


_CALLBACK = re.compile(r'forall\|\w+:usize(?:,\w+:usize)*\|call_requires\(\*?\w+,\(\w+(?:,\w+)*,?\)\)')


def expected_requires(contract):
    row = INSTANTIATED_KANI[contract]
    form = OWNER_INVARIANT[row['owner']][row.get('form', 'requires')]
    # One owner word mapping, or a list of two (owner decision of 2026-12-08): the invariant
    # text once per listed owner, on distinct words.
    words = row['words'] if isinstance(row['words'], list) else [row['words']]
    assert 1 <= len(words) <= 2 and len({tuple(sorted(w.items())) for w in words}) == len(words), \
        ('instantiated-kani contract over repeated or too many owners', contract)
    text = ','.join(form.format(**w) for w in words)
    for callback in row['call_requires']:
        text += ',forall|i:usize|call_requires(*' + callback + ',(i,))'
    for conjunct in row.get('callbacks', ()):
        # Only a call_requires of a callback may stand beside the invariant.
        assert _CALLBACK.fullmatch(conjunct), ('listed conjunct is not a call_requires of a callback', contract, conjunct)
        text += ',' + conjunct
    return text + ','


def check_harness_contract(root, contract, row, closure, groups=None):
    """Owner decision of 2026-12-08: a `kani:` contract is instantiated-kani only when its harness
    is registered in a certificate group and admissible by scripts/owner_closure.py as a writer
    harness (its owner only from a pinned fixture helper, no other assumption, no owner built or
    stored by the harness), and the fixture helpers it uses belong to its owner alone."""
    import owner_closure
    harness = row['harness']
    assert contract == 'kani:' + harness.rsplit('::', 1)[1], ('harness contract of another harness', contract)
    groups = owner_closure.harness_groups() if groups is None else groups
    assert harness in groups, ('harness contract is not in a group that the certificate runs', contract)
    uses = set()
    reason = owner_closure.admissible(Path(root), harness, 'write', {}, uses=uses)
    assert reason is None, ('harness contract is not admissible', contract, reason)
    assert uses == {row['owner']}, ('harness contract takes its owner from the fixture of another owner', contract, sorted(uses))


def check_instantiated(root, closure, rows=(), verified=None, groups=None):
    """Refuse the basis instantiated-kani unless it is established mechanically.

    `closure` is the report of scripts/owner_closure.py; `rows` are certificate
    rows (site, contract). Returns the instantiations per contract."""
    listed = {}
    for contract, row in INSTANTIATED_KANI.items():
        owner = row['owner']
        if owner in SLOT_OWNERS and not (closure or {}).get(owner, {}).get('closed'):
            # An open slot owner leaves its rows stated (disposition); nothing is listed.
            continue
        assert closure is not None and closure.get(owner, {}).get('closed') is True, \
            ('instantiated-kani contract whose owner is not closed', contract, owner)
        if 'harness' in row:
            check_harness_contract(root, contract, row, closure, groups)
            listed[contract] = OWNER_INVARIANT[owner]['instantiations']
            continue
        actual = maintained_requires(root, contract)
        assert actual == expected_requires(contract), \
            ('maintained requires is not exactly the owner invariant', contract, actual, expected_requires(contract))
        listed[contract] = OWNER_INVARIANT[owner]['instantiations']
    for site, contract in rows:
        if contract not in INSTANTIATED_KANI:
            continue
        owner = INSTANTIATED_KANI[contract]['owner']
        context = re.sub(r'\s+', '', site.get('context', ''))
        if owner in SLOT_OWNERS:
            assert (site.get('file'), context, site.get('function')) in SLOT_CONTEXTS \
                and site.get('file') in OWNER_INVARIANT[owner]['files'], \
                ('instantiated-kani row outside a function of the owner generic in its element', contract, site)
            continue
        # Capacity has the element as its one type parameter (owner decision of 2026-12-17).
        assert site.get('file') in OWNER_INVARIANT[owner]['files'] and (
            context.startswith(owner + '<T,') or (owner == 'Capacity' and context == owner + '<T>')), \
            ('instantiated-kani row outside a function of the owner generic in its element', contract, site)
    # trust-boundary (issue #16, unit 9): exactly one fixed item, checked; not listed.
    check_trusted(root, rows)
    for contract, row in TRUST_TEXT.items():
        if 'owner' in row:
            assert closure is not None and closure.get(row['owner'], {}).get('closed') is True, \
                ('trust-boundary contract whose library callers are sites of an owner that is not closed', contract)
    # Rule A (instantiated-kani+local), checked separately and listed under its name.
    if _LOCAL_ROWS:
        for contract, instantiations in _local.check(root, closure, rows, verified, groups).items():
            listed[contract] = instantiations
    return listed


def _stated(reason, names):
    return {name: dict(status='stated-not-proved', basis='stated-not-proved', evidence=reason) for name in names}


STATED = {
    **_stated(f'Vec/Buffer owner premises (len <= cap <= limit, owner_valid, byte_valid, the Drain/hole '
              f'invariants, the range validator result, the reservation result) are requires of the '
              f'maintained function; {MIGRATION}:1882-1886, 1949-1951',
              ['adopted_owner', 'boxed_to_owner',
               'buffer_span',
               'clone_within_operation', 'commit_reserved_owner',
               'compaction_before_move', 'compaction_before_element',
               'cursor_before_read', 'dedup_loop', 'extend_operation',
               'extract_next_loop', 'extraction_before_move', 'hole_move', 'hole_restore',
               'owned_resize_operation', 'prefix_storage_connection',
               'reservation_before_bulk_write',
               'retained_loop', 'splice_fill_loop',
               'splice_operation', 'stage_operation',
               'vectored_owner', 'owner_remaining_limit',
               'owner_spare_capacity', 'drain_before_tail_restore',
               'span_clear_caller', 'span_next_caller', 'span_next_back_caller', 'span_remaining_caller']),
    # Issue #16 (Vec and Box local premises): the one row that the split of
    # checked_index_before_access leaves outside Vec<T, P, L>.
    **_stated('The release of the owner storage by the local guard `Allocation` inside `Drop for Vec` '
              '(src/vec.rs): the guard copies the pointer, the capacity layout and the accounting of the '
              'owner when it is built. The row is in the guard\'s own drop, not in a function of '
              'Vec<T, P, L>, so the Vec closure does not reach it and no closure pins the guard words to '
              'the owner (tools/memory-proof/wrapping-memory.verus.rs, owner_storage_release)',
              ['owner_storage_release']),
    # A directly verified function does not discharge its own requires. The two
    # stores below follow a guard inside such a function, so the modular call
    # cannot wrap; the function's numeric requires still has to be met by its
    # product callers, and those are not verified.
    **_stated('The store `*state = Checked::new(wrapping_add(index, 1))` follows the loop guard '
              '`state.get() < end` inside init::driver::run (src/init/driver.rs), which has its own '
              'verus_spec, verified by the direct target init-prefix. That function requires '
              '`old(state)@ <= end`; its product callers init::prefix::initialize (a cursor started '
              'at 0) and init::collection::fill (for Buffer::collect, Buffer::collect_rest, '
              'Splice::fill and stage_batch, which pass an owner length and an end) are not verified '
              'to meet it. admitted_cursor (tools/direct-verus/init-adapters.rs) restates the same '
              'requires',
              ['admitted_cursor']),
    **_stated('`wrapping_add(len, 1)` follows `if len >= limit { return }` inside '
              'vec::staging_driver::run (src/vec/staging_driver.rs), which has its own verus_spec, '
              'verified by the direct target vec-staging. That function requires '
              '`initial_cap <= limit` and `byte_valid(initial_cap, size)`; its one product caller, '
              'Splice::stage_excess (src/vec/edit.rs), is not verified to meet them. '
              'staged_collection_extent (tools/direct-verus/vec-adapters.rs) restates the same '
              'requires',
              ['staged_collection_extent']),
    **_stated('write > 0 is required (tools/direct-verus/state-adapters.rs:27); the try_dedup_by '
              'closure that calls previous_kept is unverified Rust',
              ['c_previous_kept']),
    **_stated('The Kani harness assumes the owner premise len <= cap <= limit '
              '(src/vec/staging_proofs.rs:10); its rows are in the free function stage_push',
              ['kani:staging_push_preserves_every_admitted_word_owner']),
    **_stated('Ghost ledger premises (wf, key membership, owns(l, c)) and the local budget invariant '
              'occupied + available <= limit with charge ownership for release are stated; the '
              'refinement of the model ledger by the local MemoryBudget ghost is proved by the direct '
              'target ledger-refinement (local ledger only, not the concurrent ledger), but the ghost '
              'ledger and charge token at an unverified call site are not established. Issue #16 unit 2 '
              '(owner decisions of 2026-11-30): the rows of ledger_reserve, ledger_commit and '
              'ledger_release inside MemoryBudget::reserve, Reservation::commit and '
              'MemoryBudget::release are direct-source and the four ledger_cancel rows '
              'pinned-drop-model (ROW_BASES below); four of the five LedgerCell forwarding rows of '
              'ledger_release (the real-build new, get, set and Debug bodies) are instantiated-kani@method '
              'by actual-Rust Kani over every usize (ROW_KANI), the Verus-form Debug body stays stated '
              '(tools/direct-verus/budget-ledger.rs, budget-adapters.rs, '
              'tools/memory-proof/owner-credit.verus.rs, shared.verus.rs:172)',
              ['ledger_reserve', 'ledger_commit', 'ledger_cancel', 'ledger_release',
               'allocation_credit', 'reallocation_credit', 'released_credit', 'transferred_credit',
               'concurrent_commit_preserves_tokens']),
    **_stated('The Kani harness assumes the budget invariant (src/budget_proofs.rs:4-13) whose '
              'preservation by release rests on the stated charge-ownership premise',
              ['kani:budget::panic_proofs::reservation_and_commit_preserve_every_valid_state']),
    **_stated('Bounded Kani scenarios on concrete small states; they do not establish the premise for '
              'every state reaching the bound site',
              ['kani:budget::concurrent::proofs::actual_concurrent_reservation_commit_and_cancel',
               'kani:collections::binary_heap::proofs::actual_owner_pop_peek_and_drain_protocols',
               'kani:collections::hash_map::proofs::hash_set_replace_preserves_slot_class_length_and_credit',
               'kani:deque::proofs::actual_clone_limits_and_consuming_fold',
               'kani:deque::proofs::actual_insert_remove_and_drain',
               'kani:deque::proofs::actual_ring_moves_and_contiguous_growth',
               'kani:scratch::proofs::actual_borrowed_admission_rollback_and_bytes',
               'kani:scratch::proofs::actual_owned_storage_never_grows_after_construction']),
    **_stated(f'B-tree tree premises (counts <= 11, cursor and parent indices, heights, node shape) '
              f'are stated; {MIGRATION}:2424-2432, 2819-2823',
              ['btree_actual_drop_skip', 'btree_actual_insert', 'btree_actual_leaf_edge',
               'btree_actual_merge', 'btree_actual_move_suffix', 'btree_actual_remove_leaf',
               'btree_actual_split', 'btree_actual_steal_left', 'btree_actual_steal_right',
               'btree_borrow_interval_caller', 'btree_borrow_remaining_caller', 'btree_borrow_take_caller',
               'btree_bound_caller', 'btree_bulk_push_caller', 'btree_bytes_caller', 'btree_cleanup_prefix',
               'btree_clone_caller', 'btree_closed_node_count', 'btree_commit_fit_caller',
               'btree_commit_split_caller', 'btree_count_caller', 'btree_count_index', 'btree_cursor',
               'btree_auto_trait_owner', 'btree_cursor_literals', 'btree_into_iter_handoff',
               'btree_cursor_state', 'btree_cursor_step_caller', 'btree_descend_caller',
               'btree_destroy_caller', 'btree_drain_caller', 'btree_edge_address_index', 'btree_edge_index',
               'btree_edges_index', 'btree_fix_border_caller', 'btree_fix_caller', 'btree_found_slot_caller',
               'btree_layout_slot', 'btree_ordered_caller', 'btree_packed_border_caller',
               'btree_pair_address_index', 'btree_pair_index', 'btree_pairs_index', 'btree_pillar_caller',
               'btree_plan_caller', 'btree_planned_allocation', 'btree_rebalance_caller',
               'btree_replace_index', 'btree_replace_key_caller', 'btree_retire_chain_caller',
               'btree_search_node_caller', 'btree_shrink_caller', 'btree_split_off_caller',
               'btree_state_take_caller', 'btree_view_child_caller', 'btree_view_index']),
    **_stated(f'Hash-table shape, credit and tag/ownership invariants are stated; '
              f'{MIGRATION}:2114-2132, 2312-2322',
              ['hash_auto_trait_owner', 'hash_allocate_caller', 'hash_allocation_caller', 'hash_clear_run_caller', 'hash_clone_caller',
               'hash_erase_caller', 'hash_find_insert_caller', 'hash_insert_at_caller', 'hash_layout_ranges',
               'hash_physical_duplicates',
               'hash_probe_caller', 'hash_rehash_pending', 'hash_reset_caller', 'hash_resize_caller',
               'hash_retire_caller', 'hash_scan_caller', 'hash_set_control_caller', 'hash_slot_caller']),
    **_stated(f'Heap premises (raw_valid storage, slice length equals the heap length, at most '
              f'isize::MAX elements) are stated; {MIGRATION}:2570-2574, 2771-2775. Issue #16 unit 7: '
              f'scripts/owner_closure.py reports BinaryHeap closed as a wrapper of its one Vec word, but no '
              f'maintained requires is exactly the Vec invariant (each adds raw_valid storage and local index '
              f'facts) and every row is in a heap function, so instantiated-kani does not apply',
              ['heap_peek_caller', 'heap_restore_caller']),
    # Issue #16, deque local premises: 18 entry callers are instantiated-kani+local
    # (scripts/local_acceptance.py, DEQUE_ENTRIES). The callers below keep the
    # raw_valid/ring form; local_acceptance.DEQUE_LEFT has the reason of each one
    # that still has rows, and eight have none (deque_contiguous_caller,
    # deque_normalize_caller, deque_pop_back_caller, deque_pop_front_caller,
    # deque_remove_caller, deque_rotate_caller, deque_shrink_caller,
    # deque_slices_caller: reached only through the entry callers).
    **_stated(f'Ring premises (ring(head, len, cap), reservation results, target capacities) are stated; '
              f'{MIGRATION}:2644-2652',
              ['deque_append_caller', 'deque_clone_slice_caller', 'deque_clone_slices_caller',
               'deque_contiguous_caller',
               'deque_drain_drop_caller', 'deque_extend_copy_caller', 'deque_front_caller', 'deque_get_caller',
               'deque_grow_caller', 'deque_insert_caller', 'deque_normalize_caller', 'deque_pop_back_caller',
               'deque_pop_front_caller', 'deque_push_back_caller', 'deque_push_front_caller',
               'deque_remove_caller', 'deque_drain_fmt_guard', 'deque_slot_caller', 'deque_resize_copy_caller',
               'deque_rotate_caller', 'deque_shrink_caller',
               'deque_slices_caller', 'deque_split_off_caller', 'deque_write_slice_caller']),
    **_stated(f'Shared counter words of a live owner (shared_valid) and the allocation/payload extents '
              f'are stated; {MIGRATION}:2970-2975, 2991-2996',
              ['shared_buffered_clone_caller', 'shared_bytes_copy_caller', 'shared_count_credit',
               'shared_cyclic_publish', 'shared_data_caller', 'shared_header_caller', 'shared_last_strong',
               'shared_last_weak', 'shared_layout_extent', 'shared_payload_extent', 'shared_pointer_frame',
               'shared_prefix_driver', 'shared_release_caller', 'shared_release_credit',
               'shared_slice_copy_caller', 'shared_source_retirement', 'shared_typed_transfer',
               'shared_value_caller', 'shared_buffered_reservation_extent']),
    **_stated('String byte extents: string_push_caller and string_replace_caller require the owner '
              'premises len <= cap <= limit and raw_valid storage (tools/memory-proof/string.verus.rs:113, '
              ':136); retain_next, retain_restore and string_drain_restore require the retain/drain cursor '
              'state (read <= original, written <= read, a valid range; :3, :16, :71). The product '
              'String methods are not verified against these requires',
              ['string_push_caller', 'string_replace_caller', 'retain_next', 'retain_restore',
               'string_drain_restore']),
    **_stated('UTF-8 validity of the owner bytes is the String type invariant: every mutator writes '
              'scalars encoded by write_scalar (proved valid UTF-8 for every char by this harness, '
              'src/string/proofs.rs:56) or copies validated UTF-8, std String values are valid by the std '
              'invariant, and the from_raw_parts block is bound to string_raw_parts_caller (trust-boundary, issue #16 unit 9); no proof closes the '
              'invariant over every mutator',
              ['kani:string::proofs::scalar_encoding_fits_four_bytes_and_is_utf8']),
    **_stated('Projection lemma over Seq<bool> (tools/consumer-audit/bplus_core_guards.rs:69-91); the '
              'product descend loop is bound to it only by a whole-file SHA-256 '
              '(scripts/bplus_bindings.py) and is not verified against initialized_ancestors',
              ['lookup_path_read']),
}

INSTANTIATED = 'instantiated-kani'
TRUSTED = 'trust-boundary'
# Rule A of issue #16 (approved by the owner on 2026-11-28), its own name.
INSTANTIATED_LOCAL = 'instantiated-kani+local'
# Rule C of issue #16 (approved by the owner on 2026-11-29), its own name.
INSTANTIATED_TRUST = 'instantiated-kani+trust'
# Guard induction of issue #16 (unit 4; drafted for the owner on 2026-12-08), its own name.
INSTANTIATED_GUARD = 'instantiated-kani+guard'
import local_acceptance as _local
_LOCAL_EVIDENCE = ('scripts/local_acceptance.py: the Vec invariant and the storage pairing of rule B (closed in '
                   'scripts/owner_closure.py, BinaryHeap a wrapper of Vec), local facts discharged at every row by '
                   'verified maintained callers (tools/memory-proof/binary-heap.verus.rs, whole product bodies '
                   'pinned in scripts/heap_callers.py) or by actual-Rust Kani precondition-stub harnesses '
                   '(src/collections/binary_heap/closure_proofs.rs, module local)')
_BORROWED_EVIDENCE = ('scripts/local_acceptance.py: the Scratch invariant len <= storage.len(), closed in '
                      'scripts/owner_closure.py by actual-Rust Kani harnesses at T = () for the literal and six writes and '
                      'by rule D (guarded-store, scripts/guarded_store.py; approved 2026-11-29) for the loop store of '
                      'try_resize_with_init; the maintained callers tools/memory-proof/scratch.verus.rs, whole product '
                      'bodies pinned in scripts/scratch_callers.py')
_SCRATCH_EVIDENCE = ('scripts/local_acceptance.py: the Vec invariant (and, for the copy, the storage pairing of rule B), '
                     'closed in scripts/owner_closure.py with ScratchBuf a wrapper of Vec; the maintained callers '
                     'tools/memory-proof/scratch.verus.rs, whole product bodies pinned in scripts/scratch_callers.py')
_VEC_LOCAL_EVIDENCE = ('scripts/local_acceptance.py (issue #16, Vec and Box local premises): the Vec invariant, closed in '
                       'scripts/owner_closure.py; the local facts of the capacity handed to Vec::resize_storage and of the '
                       'words handed to grow_for_push, discharged by actual-Rust Kani precondition-stub harnesses that run '
                       'every product function calling the callee (src/vec/growth_proofs.rs, module sized::local; the '
                       'product call table is pinned)')
_DEQUE_EVIDENCE = ('scripts/local_acceptance.py: the closed VecDeque invariant (len <= cap <= limit, the byte bound and '
                   'the head conjunct) and the storage pairing of rule B, closed in scripts/owner_closure.py jointly with '
                   'Vec by actual-Rust Kani harnesses at T = () (the sized head stores are not executed there); the entry '
                   'callers of tools/memory-proof/deque.verus.rs have no other premise: they model the guards of the '
                   'whole product bodies pinned in scripts/deque_callers.py and prove the index facts for every word')
_TRUST_EVIDENCE = (' Rule C (approved 2026-11-29): the source premises of the copy (raw_valid(source), its length, its '
                   'element layout and its disjointness from the destination) are the validity of the borrowed &[T] '
                   'argument, the fixed trust item: ' + TRUST_BOUNDARY_ITEMS['core-semantics'])
_LOCAL_ROWS = {name: dict(status=_local.basis(name), basis=_local.basis(name), owner=_local.owners(row)[0],
                          owners=_local.owners(row), instantiations=_local.instantiations(row),
                          trust=sorted(set(row.get('trust', {}).values())),
                          evidence=(_DEQUE_EVIDENCE if row.get('area') == 'deque' else _BORROWED_EVIDENCE if row.get('owner') == 'Scratch' else _SCRATCH_EVIDENCE if row.get('area') == 'scratch'
                                    else _VEC_LOCAL_EVIDENCE if row.get('area') == 'vec' else _LOCAL_EVIDENCE)
                          + (_TRUST_EVIDENCE if row.get('trust') else ''))
               for name, row in _local.CONTRACTS.items()}
_INSTANTIATED_ROWS = {name: dict(status=INSTANTIATED, basis=INSTANTIATED, owner=row['owner'],
                                 instantiations=OWNER_INVARIANT[row['owner']]['instantiations'],
                                 evidence=_EVIDENCE[row['owner']] or _BUFFER_EVIDENCE) for name, row in INSTANTIATED_KANI.items()}
_TRUSTED_ROWS = {name: dict(status=TRUSTED, basis=TRUSTED, item=item, evidence=TRUST_BOUNDARY_ITEMS[item])
                 for name, item in TRUST_BOUNDARY.items()}
_tables = (ESTABLISHED, STATED, _INSTANTIATED_ROWS, _TRUSTED_ROWS, _LOCAL_ROWS, PINNED_DROP_CONTRACTS)
assert sum(map(len, _tables)) == len(set().union(*_tables)), 'a contract has two premise statuses'
_CHAIN_ROWS = {'pinned_index_chain': dict(status='no-premise@pinned-chain', basis='no-premise@pinned-chain',
                                         evidence='scripts/pinned_chain.py (owner decision of 2026-12-17): the bound i < N from '
                                                  'the directly verified init::driver::run, through the pinned bodies of '
                                                  'prefix::initialize (from 0), initialize_one and try_init_array / array_from_fn; '
                                                  'a text pin, not a solver proof')}
assert not set(_CHAIN_ROWS) & set().union(*_tables), 'a contract has two premise statuses'
# Coordinator acceptance of 2026-12-17 under rule A, reported to the owner (scripts/fresh_allocation.py).
_FRESH_EVIDENCE = ('scripts/fresh_allocation.py: the fresh Ok pointer of storage::allocate passed directly to the call at '
                   'one of two pinned sites; what the system allocator returns is the trust item allocator-storage, what '
                   'allocate_impl returns is the actual-Rust Kani harness ' 'proofs::allocate_pointer (every valid Layout, '
                   'every Accounting variant, its three controls detected); the layout fact is Layout::new::<T>() '
                   '(core-semantics) or the verified layout::array result; exclusivity: pinned body, reviewed, not '
                   'solver-proved')
_FRESH_ROWS = {name: dict(status='instantiated-kani+trust@fresh-allocation', basis='instantiated-kani+trust@fresh-allocation',
                          item='allocator-storage', evidence=_FRESH_EVIDENCE)
               for name in ('fresh_allocation_slot_caller', 'fresh_allocation_prefix_caller')}
assert not set(_FRESH_ROWS) & (set().union(*_tables) | set(_CHAIN_ROWS)), 'a contract has two premise statuses'
PREMISES = {**ESTABLISHED, **STATED, **_INSTANTIATED_ROWS, **_TRUSTED_ROWS, **_LOCAL_ROWS, **PINNED_DROP_CONTRACTS, **_CHAIN_ROWS,
            **_FRESH_ROWS}

PROVED = 'solver-and-source-connected'
# Owner decision of 2026-12-17 (scripts/pinned_chain.py): a requires-free contract tied to its four
# rows by a chain of pinned product bodies. The connection is a text pin, not a solver proof, so the
# rows are reported under this name, apart from solver-proved rows. A row has it only while the chain
# is checked on this source (PINNED_CHAIN_CHECKED, added by the certificate after
# pinned_chain.check passes) and the driver's direct target is verified.
PINNED_CHAIN = 'no-premise@pinned-chain'
PINNED_CHAIN_CHECKED = 'pinned-chain:checked'
# Coordinator acceptance of 2026-12-17 under rule A (scripts/fresh_allocation.py): two call sites
# only. A row has it only while fresh_allocation.check passed on this source and receipt
# (FRESH_ALLOCATION_CHECKED, added by the certificate); otherwise it is stated.
FRESH_ALLOCATION = 'instantiated-kani+trust@fresh-allocation'
FRESH_ALLOCATION_CHECKED = 'fresh-allocation:checked'
STATED_NOT_PROVED = 'premise-stated-not-proved'
UNPROVED = 'unproved'
# Every disposition, in report order. The approved named bases are separate.
DISPOSITIONS = (PROVED, INSTANTIATED, METHOD_KANI, INSTANTIATED_LOCAL, INSTANTIATED_TRUST, INSTANTIATED_GUARD, TRUSTED, PINNED_DROP,
                RELAXED, OWNERSHIP, OWNERSHIP_TRUST, CREDIT, CREDIT_TRUST, HANDLE, HANDLE_TRUST, AUTO_TRAIT, PINNED_CHAIN, FRESH_ALLOCATION,
                LOCAL_INDUCTION, SAMPLED_PROJECTION, HASH_FOLLOWUP, STATED_NOT_PROVED, UNPROVED)
# The named bases: reported under their own names; they do not block completion.
# The two B-tree bases are in this list under the owner's temporary non-blocking
# exception of 2026-12-09 (they rely on a reviewed projection).
NAMED_BASES = (INSTANTIATED, METHOD_KANI, INSTANTIATED_LOCAL, INSTANTIATED_TRUST, INSTANTIATED_GUARD, TRUSTED, PINNED_DROP, RELAXED, OWNERSHIP, OWNERSHIP_TRUST,
               CREDIT, CREDIT_TRUST, HANDLE, HANDLE_TRUST, AUTO_TRAIT, PINNED_CHAIN, FRESH_ALLOCATION, LOCAL_INDUCTION, SAMPLED_PROJECTION)
# The follow-up bases (owner decision d2be10c): reported under their own names and
# counts in a separate group; their rows block completion.
FOLLOW_UP = (HASH_FOLLOWUP,)
# Every disposition that blocks completion.
BLOCKING = FOLLOW_UP + (STATED_NOT_PROVED, UNPROVED)
assert not set(FOLLOW_UP) & set(NAMED_BASES), 'a follow-up basis is also a named basis'


def premise(contract):
    """The recorded premise status of one contract; unknown contracts fail closed."""
    assert contract in PREMISES, ('contract has no recorded premise status', contract)
    return PREMISES[contract]


def disposition(contract, verified, closure=None, site=None):
    """One rule for every certificate row.

    A contract that is not in the verified set is unproved. A verified contract
    is solver-and-source-connected only when its premise is established;
    instantiated-kani only while `closure` (the owner_closure.py report) has its
    owner closed, and the call fails otherwise; trust-boundary when it is listed
    with an item of the fixed list; pinned-drop-model when its every product
    caller is verified or a pinned Drop body (issue #16 unit 2). A row of a
    contract in ROW_BASES gets the basis of its function when `site` is listed
    there and the local-budget target is verified (direct-source is reported as
    solver-and-source-connected); otherwise its premise is stated and not proved.
    """
    if contract not in verified:
        return UNPROVED
    status = premise(contract)['status']
    if status == PINNED_CHAIN:
        import pinned_chain
        # Refuses a row outside the four; stated until the chain is checked and the driver verified.
        on_chain = site is not None and pinned_chain.row(contract, site)
        return PINNED_CHAIN if on_chain and PINNED_CHAIN_CHECKED in verified and pinned_chain.TARGET in verified \
            else STATED_NOT_PROVED
    if status == FRESH_ALLOCATION:
        import fresh_allocation
        # Refuses a row outside the two sites; stated until the check passed on this source.
        on_site = site is not None and fresh_allocation.row(contract, site)
        return FRESH_ALLOCATION if on_site and FRESH_ALLOCATION_CHECKED in verified else STATED_NOT_PROVED
    basis = row_basis(contract, site, verified)
    if basis == 'direct-source':
        return PROVED
    if basis == PINNED_DROP:
        return PINNED_DROP
    if basis == METHOD_KANI:
        return METHOD_KANI
    if basis == RELAXED:
        return RELAXED
    if basis is None and trust_row(contract, site, verified):
        return TRUSTED
    if basis is None and hash_trust_row(contract, site, verified):
        return TRUSTED
    if basis is None and kani_trust_row(contract, site, verified):
        return INSTANTIATED_TRUST
    owned = charge_basis(contract, site, verified) if basis is None else None
    if owned:
        return owned
    credit = credit_basis(contract, site, verified) if basis is None else None
    if credit:
        return credit
    guard = allocation_basis(contract, site, verified) if basis is None else None
    if guard:
        return guard
    handle = handle_basis(contract, site, verified) if basis is None else None
    if handle:
        return handle
    auto = auto_trait_basis(contract, site, verified, closure) if basis is None else None
    if auto:
        return auto
    tree = btree_basis(contract, site, verified) if basis is None else None
    if tree:
        return tree
    followup = hash_basis(contract, site, verified) if basis is None else None
    if followup:
        return followup
    if status == PINNED_DROP:
        return PINNED_DROP if ROW_BASIS_TARGET in verified else STATED_NOT_PROVED
    if status == 'established':
        return PROVED
    if status == INSTANTIATED:
        owner = INSTANTIATED_KANI[contract]['owner']
        if owner in SLOT_OWNERS and not (closure or {}).get(owner, {}).get('closed'):
            return STATED_NOT_PROVED
        assert closure is not None and closure.get(owner, {}).get('closed') is True, \
            ('instantiated-kani contract whose owner is not closed', contract, owner)
        return INSTANTIATED
    if status in (INSTANTIATED_LOCAL, INSTANTIATED_TRUST, INSTANTIATED_GUARD):
        owners = PREMISES[contract]['owners']
        assert closure is not None and all(closure.get(o, {}).get('closed') is True for o in owners), \
            (status + ' contract whose owner is not closed', contract)
        return status
    if status == TRUSTED:
        owner = TRUST_TEXT[contract].get('owner')
        assert owner is None or (closure is not None and closure.get(owner, {}).get('closed') is True), \
            ('trust-boundary contract whose library callers are sites of an owner that is not closed', contract)
        return TRUSTED
    return STATED_NOT_PROVED


def row_premise(contracts):
    """Premise status of a modular call bound to several contracts."""
    statuses = [premise(name)['status'] for name in contracts]
    if statuses and all(s == 'established' for s in statuses):
        return 'established'
    if statuses and all(s in ('established', PINNED_DROP) for s in statuses):
        return PINNED_DROP
    return 'stated-not-proved'
