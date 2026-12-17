#!/usr/bin/env python3
"""Verify selected original Rust groups; never generate a positive proof body.

Verus includes executable product modules. Kani compiles the product crate and
its in-crate harnesses. Negative controls edit disposable source copies and must
reach a solver counterexample, rather than fail compilation.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from verify_direct_verus import verify as verus, executable

ROOT = Path(__file__).resolve().parents[1]
GROUPS = {
    'vec-staging': dict(harnesses=[
        'vec::edit::staging_proofs::staging_push_preserves_every_admitted_word_owner',
        'vec::edit::staging_proofs::staging_controller_preserves_word_extents_and_source_order',
        'vec::edit::staging_proofs::staging_push_preserves_every_three_byte_prefix',
    ], loop_contracts=False, verus=['vec-staging'], scope='Executable staging controller in both Verus word domains; actual owning Vec push over every admitted native-word unit owner and bounded-source executions with all-word limits/capacities. Unabstracted byte-prefix leaf checks and existing Vec Miri/ASan cover nonzero storage separately.'),
    'vec-splice-fill': dict(harnesses=[
        'vec::edit::panic_proofs::splice_fill_preserves_every_admitted_word_hole_and_tail',
        'vec::edit::panic_proofs::empty_tail_splice_publishes_past_the_tail_start',
        'init::collection::proofs::local_cursor_publication_preserves_every_word',
        'init::collection::proofs::local_fill_publishes_every_admitted_word_prefix',
    ], cfgs=['jzap_init_loop_contracts'], verus=['init-prefix'], scope='Actual Splice fill delegates to the original initialization cursor. Both Verus word domains retain exact successful history and progress; actual Rust covers every valid native-word hole/tail coordinate and arbitrary source end/error/success, exact length publication and tail restoration. The empty-tail branch of try_finish runs on every native-word length with up to two replacement values: the length is published past an unchanged tail_start. Existing unabstracted typed initialization checks and Vec memory scenarios are reused.'),
    'vec-extraction': dict(harnesses=[
        'vec::edit::panic_proofs::extraction_preserves_every_valid_cursor_state',
    ], verus=['vec-extraction'], scope='Original executable selected-first ExtractIf scan and conditional compaction over every admitted machine-word cursor state and arbitrary callback replies in both Verus widths. Native Rust checks the actual iterator and cold error transition; typed contents and provenance are checked separately.'),
    'vec-extraction-values': dict(harnesses=[
        'vec::edit::extraction_proofs::extraction_errors_mutation_and_order_match_standard_for_every_three_element_input',
    ], loop_contracts=False, object_bits=16, scope='Actual unabstracted Vec ExtractIf/std content, error payload, callback count and retained order for all byte payloads, Boolean replies, ranges and error ordinals over lengths zero through three. Unwinding assertions remain enabled; separate from the full-word control proof.'),
    'vec-compaction': dict(harnesses=[
        'vec::edit::panic_proofs::retain_all_lengths_with_loop_contracts',
        'vec::edit::panic_proofs::dedup_all_lengths_with_loop_contracts',
    ], solver='z3', verus=['vec-compaction'], scope='Original executable retain/dedup prefix and compaction control, arbitrary admitted word lengths and callback replies in both Verus word widths. Actual Rust all-word ZST owner/guard checks; nonzero contents and provenance are separate.'),
    'vec-compaction-values': dict(harnesses=[
        'vec::edit::compaction_proofs::retain_error_and_mutation_match_standard_for_every_four_element_input',
        'vec::edit::compaction_proofs::dedup_error_and_mutation_match_standard_for_every_four_element_input',
    ], loop_contracts=False, scope='Actual unabstracted Vec and std content/error/callback-order comparison for every prefix length through four, every four u8 payloads and Boolean reply vector, and every error ordinal through four. Nonzero physical memory; separate from the all-word control proof.'),
    'btree-node-spans': dict(harnesses=['collections::btree_map::geometry_proofs::node_spans_cover_every_admitted_word_coordinate', 'collections::btree_map::proofs::set_replacement_every_initialized_slot', 'collections::btree_map::proofs::leaf_insert_remove_every_slot', 'collections::btree_map::proofs::split_every_incoming_edge', 'collections::btree_map::proofs::external_view_arbitrary_shape_never_indexes_unchecked', 'collections::btree_map::proofs::borrow_left_every_occupancy', 'collections::btree_map::proofs::borrow_right_every_occupancy', 'collections::btree_map::proofs::merge_every_fitting_occupancy', 'collections::btree_map::proofs::suffix_every_node_edge'], verus=['btree-node-spans'], scope='Seven original executable node span producers: complete admitted word-sized counts/indices in both Verus word domains, actual native scalar equations and the eight existing actual node/view typed harnesses without input-domain changes. Python does not translate node expressions; caller routing/ownership correspondence and generic physical memory retain read-only guards and Miri/ASan.'),
    'btree-packed-shape': dict(harnesses=[
        'collections::btree_map::bulk::shape_proofs::packed_shape_covers_every_machine_word_length',
    ], verus=['btree-packed-shape'], scope='Actual output_shape body and loop, every word input and both Verus word domains; exact leaves, success and branch/height/nonoverflow/termination properties. Native Kani calls the actual function for every usize length; the prior native/u32 copied bodies are removed.'),
    'btree-delete-decisions': dict(harnesses=[
        'collections::btree_map::geometry_proofs::deletion_decisions_cover_every_admitted_word_input',
    ], verus=['btree-delete-decisions'], scope='Actual deletion eligibility and capacity decisions over all prior word-sized numeric inputs, both Verus word domains, plus native arithmetic. The existing actual all-occupancy node kernels and Miri check typed memory/caller paths separately. A supplemental whole-rebalancer heap probe ran out of memory and is not a claimed proof; the original numeric domain is retained in full.'),
    'btree-frontiers': dict(harnesses=[
        'collections::btree_map::geometry_proofs::cleanup_frontier_preserves_every_word_count_and_remainder',
        'collections::btree_map::geometry_proofs::borrowed_leaf_edge_preserves_every_word_coordinate',
        'collections::btree_map::iter::borrowed_edge_proofs::borrowed_leaf_interval_preserves_each_slot_and_ends',
        'collections::btree_map::iter::drop_frontier_proofs::no_drop_leaf_cleanup_consumes_each_valid_owned_prefix_once',
    ], verus=['btree-frontiers'], scope='Actual all-word cleanup and borrowed leaf geometry in both Verus word domains and native Rust; actual borrowed leaf intervals and owning no-drop cleanup over every admitted physical byte-leaf prefix/endpoint (<=11), including field publication, termination and deallocation.'),
    'btree-plan-counts': dict(harnesses=[
        'collections::btree_map::bulk::count_proofs::observed_deficits_preserve_each_all_word_field_and_retirement_frame',
        'collections::btree_map::bulk::count_proofs::retirement_increments_only_the_selected_all_word_counter',
    ], verus=['btree-plan-counts'], scope='Actual all-word deficit/successor and NodeCounts field transitions in both Verus word domains. Actual Rust state methods cover arbitrary field values and all height choices, exact observation and unaffected-field framing. Closed-tree credits and output-shape models remain separate.'),
    'btree-search-cursors': dict(harnesses=[
        'collections::btree_map::geometry_proofs::search_step_preserves_every_word_interval',
        'collections::btree_map::iter::borrowed_edge_proofs::packed_cursor_methods_preserve_every_admitted_coordinate',
        'collections::btree_map::view::search_proofs::validated_slice_search_matches_std_on_every_small_query',
    ], verus=['btree-search-cursors'], scope='Actual all-word search-step and packed cursor kernels through direct Verus in both word domains; Kani checks every word interval step and owned cursor coordinate, actual validated sorted NodeSlice prefixes up to eight u8 keys for every u8 query.'),
    'shared-numeric': dict(harnesses=['shared::proofs::'+name for name in (
        'count_admission_all_machine_words', 'local_count_admission_never_changes_on_failure',
        'local_release_consumes_one_credit_without_wrap', 'retired_word_preserves_every_valid_allocation_size',
        'retirement_preserves_every_valid_weak_credit',
    )], verus=['shared-numeric','shared-numeric-reduced'], scope='Original admission and retired word encoding/decoding for all admitted word inputs, native/reduced constants and both Verus word domains. Existing actual Rust checks cover all-word admission, local cells, retired payload bytes and sequential atomic retirement/weak credit; concurrency/platform models remain separate.'),
    'vec-layout-growth': dict(harnesses=[
        'vec::growth_proofs::storage_growth_publishes_only_the_admitted_capacity_for_every_numeric_owner',
        'vec::growth_proofs::push_growth_matches_grow_one_for_every_full_numeric_owner',
        'capacity::proofs::constructors_and_reconstructed_layout_preserve_each_byte_bound',
        'wrapping_memory_proofs::every_wrapping_result_is_checked_before_reservation_or_reallocation',
    ], verus=['vec-layout-growth'], scope='Original array ceiling and Vec size-aware growth proposal for all admitted word input states in both Verus word domains. Actual grow_to publication checks all valid growing unit-owner metadata under both sealed policies; actual Capacity constructors retain all-word byte-layout domains, and the existing two-byte reservation witness retains arbitrary incoming-word refusal checks.'),
    'string-cursors': dict(harnesses=[
        'string::cursor_proofs::retain_cursors_and_error_cleanup_preserve_scalar_contents',
        'string::cursor_proofs::drain_cleanup_removes_only_the_validated_scalar_range',
        'string::proofs::edit_geometry_all_machine_words',
        'string::proofs::deletion_requires_no_growth_for_every_valid_range',
    ], verus=['string-cursors'], scope='Executable cursor advance/retained-suffix/drain arithmetic for every admitted word input in both Verus word domains. Actual Rust verifies all-word Edit geometry and deletion admission; typed content checks use four fixed scalar pairs covering UTF-8 widths 1..4, all retain/error replies, scalar-boundary drain ranges and front/back consumption. Existing all-Unicode encoding proofs remain unchanged. Pinned core models remain separately identified.'),
    'vec-cursors': dict(harnesses=[
        'vec::cursor_proofs::within_capacity_push_preserves_every_numeric_owner',
        'vec::cursor_proofs::suffix_guard_restores_every_admitted_original_length',
        'vec::edit::panic_proofs::extraction_drop_restores_every_numeric_cursor_exactly',
        'vec::edit::panic_proofs::extraction_drop_preserves_nonzero_prefix_and_unvisited_values',
    ], verus=['vec-cursors'], scope='Original append/removed-suffix arithmetic for all word inputs in both Verus word domains. Original within-capacity owner publication, suffix guard and exact extraction-drop length use arbitrary native-word numeric states; nonzero extraction moves cover every valid cursor tuple through four elements. No Vec-kernel body projection.'),
    'owner-metadata': dict(harnesses=[
        'vec::metadata_proofs::every_numeric_length_update_and_refusal_preserves_other_metadata',
        'vec::metadata_proofs::original_empty_constructors_and_standard_adoption_cover_every_unit_length_limit',
        'vec::metadata_proofs::boxed_and_vector_unit_owners_transfer_every_word_length_without_moving_storage',
        'vec::query_proofs::every_valid_zst_owner_query_and_spare_partition',
    ], verus=['owner-metadata'], scope='Original logical capacity, standard-adoption admission and reused initialized-length admission for all word-sized numeric inputs in both Verus word domains. Actual empty/standard/boxed owner adapters and query/length updates use all-word unit storage; internal representation fixtures preserve the complete numeric envelope without violating the public raw-parts ZST admission contract. Nonzero provenance remains separate.'),
    'buffer': dict(harnesses=[
        'init::collection::proofs::every_word_leaf_offset_and_source_reply',
        'init::collection::proofs::typed_spans_preserve_the_prefix_and_exact_source_consumption',
        'boxed::buffer::proofs::every_valid_unit_owner_reservation_matches_the_numeric_result',
        'proofs::collected_slice_reallocation_preserves_values',
    ], verus=['buffer'], scope='Original Buffer reservation geometry and stop/error classifier with direct all-word Verus contracts; original shared cursor for arbitrary admitted spans. Actual Rust checks cover every word-sized unit-owner reservation state and leaf offset, bounded nonzero prefix/consumption/cleanup and the real allocating public collection path. Outer growth/owner composition remains separately identified.'),
    'init-prefix': dict(harnesses=[
        'proofs::scalar_array_clone_preserves_values',
        'proofs::heap_array_slot_checks_every_partial_position',
        'proofs::dynamic_slice_initialization_and_budget_cleanup',
        'init::prefix::proofs::every_word_leaf_index_and_normalized_reply',
        'init::prefix::proofs::cleanup_owns_exactly_the_completed_prefix_and_current_slot',
        # Owner decision 8ade2a6, coordinator acceptance 1a: the InitSlot and Prefix body closure.
        'init::proofs::closure_slot_bodies_preserve_the_invariant_at_every_type',
        'init::proofs::closure_slot_drops_each_written_value_exactly_once',
        'init::proofs::closure_try_init_array_owns_exactly_the_written_elements',
        'init::proofs::closure_try_init_array_reads_back_at_every_type',
        'init::prefix::proofs::closure_prefix_initializes_exactly_length_elements_at_every_type',
    ], verus=['init-prefix'], scope='Original shared array/slice initialization loop: all-word progress, successful callback history and termination through direct Verus. Actual slot leaf for every word index and normalized callback reply; nonzero-element cleanup over lengths 0..3 through Kani; generic physical ownership retains Miri/ASan and Rust contracts.'),
    'arithmetic': dict(harnesses=['arithmetic::proofs::' + name for name in (
        'addition_reports_every_native_overflow', 'subtraction_reports_every_native_overflow',
        'multiplication_reports_every_native_overflow', 'wrapping_addition_matches_modular_result',
        'wrapping_subtraction_matches_modular_result', 'wrapping_multiplication_matches_modular_result',
        'division_reports_zero_and_every_native_overflow', 'wrapping_division_only_rejects_zero',
        'remainder_reports_zero_and_signed_overflow', 'wrapping_remainder_only_rejects_zero',
        'checked_operators_preserve_all_primitive_results',
    )], verus=['integer'], solver='z3', scope='Original 12 primitive implementations and generic Checked forwarding: complete mathematical add/sub/mul contracts through direct Verus; all-input checked, wrapping, division/remainder and Checked API equivalence through actual-Rust Kani.'),
    'budget': dict(harnesses=['proofs::budget_arithmetic_and_raii'] + ['budget::panic_proofs::' + name for name in (
        'reservation_and_commit_preserve_every_valid_state',
        'release_preserves_every_valid_owned_charge_partition',
        'every_other_owner_transition_preserves_existing_entitlements',
    )], verus=['local-budget'], scope='Original local Cell/RAII transitions over every valid machine-word accounting state, including arbitrary other-owner transitions preserving live entitlements; direct runtime numeric contracts and logical ownership ledger.'),
    'vec-geometry': dict(harnesses=['proofs::vec_required_length_checks_all_overflow_and_limit_cases', 'proofs::vec_growth_proposal_fits_limit_without_rejecting_fitting_length', 'vec::bounds_proofs::every_endpoint_and_getter_order'], verus=['vec-geometry'], scope='Original Vec length, growth and endpoint normalization for every machine-word input, including exact refusal, all Bound forms and returning getter order through direct Verus and actual-Rust Kani. No length/growth/range projection.'),
    'vec-conversion': dict(harnesses=['vec::geometry_proofs::flattened_owner_checks_all_word_lengths_and_preserves_rejection'], verus=['vec-flatten'], scope='Original flattened shape math for every word-sized width and valid layout, plus the actual owner adapter with arbitrary ZST lengths/limits at widths 0, 1, 3 and usize::MAX, including pointer/policy limit preservation and exact rejection.'),
    'vec-queries': dict(harnesses=['vec::query_proofs::every_valid_zst_owner_query_and_spare_partition'], verus=['vec-queries'], scope='Original remaining-limit, spare-capacity and split-spare methods for arbitrary valid machine-word metadata at ZST owners and both sealed policies; unchanged nonzero-element pointer/aliasing scenarios remain separate. Original policy methods and used subtraction have direct both-word-domain Verus contracts.'),
    'layout': dict(harnesses=['layout::proofs::original_layout_matches_core_for_every_count', 'capacity::proofs::constructors_and_reconstructed_layout_preserve_each_byte_bound'], verus=['layout'], scope='Original array numeric admission for every count and size through direct Verus; actual generic Layout adapter and reconstructed capacity layouts for arbitrary counts at byte/word/odd-size/aligned/ZST types. Exact acceptance and Layout refusal, not just success-conditional safety.'),
    'state': dict(harnesses=[
        'compaction::proofs::constructors_establish_every_numeric_bound',
        'compaction::proofs::both_transitions_close_all_invariant_states_and_queries',
        'compaction::proofs::constructors_and_all_transitions_preserve_range_and_cleanup',
        'span::proofs::full_constructor_establishes_order',
        'span::proofs::both_transitions_preserve_order_and_exact_length',
    ], script='verify_state_types.py', scope='All 31 original Compaction/Extraction/Span numeric methods through Verus, including both 32/64-bit word domains, plus actual-Rust all-word inductive state harnesses. Pending caller projections call the original methods through maintained adapters.'),
    'slot': dict(harnesses=[
        'proofs::slot_write_read_reject_and_cleanup',
        'proofs::slot_finish_requires_write_and_transfers_ownership',
        'init::proofs::finish_transfers_exactly_one_owned_value',
    ], scope='Actual slot methods: arbitrary u64 values, rejection preserving input, initialization queries, cleanup and exact destructor ownership transfer. Numeric array-prefix and generic provenance contracts are separate.'),
    'clone': dict(harnesses=[
        'proofs::nested_array_reuse_preserves_values_and_mismatch_destination',
        'clone::proofs::nested_array_adapter_checks_arbitrary_word_lengths',
    ], verus=['clone','array-caller'], scope='Actual count admission for every usize length and width and typed-array extent composition in both Verus word domains; actual nested-array adapter for arbitrary word lengths at widths 0, 1, 3 and usize::MAX and nonzero u8 payload equality/mismatch preservation (Kani).'),
    'deque-closure': dict(harnesses=[], scope='Closure harnesses of the VecDeque owner invariant (issue #16, unit 4): every constructor, writer and the two Vec::from_raw_parts calls of src/deque.rs run from an arbitrary owner that satisfies len <= cap <= limit, the byte bound and the ring bound on head (or a Vec under its invariant), asserting the invariant on every return. Actual Rust at a zero-sized element for every word under both length policies; the capacity constructors also at four sized elements with the storage functions stubbed. Not a proof for sized ring paths that touch storage.'),
    'heap-closure': dict(harnesses=[], scope='Closure harnesses of the BinaryHeap wrapper (issue #16, unit 7): its one word is a Vec, so its invariant is the Vec invariant of that field (scripts/owner_closure.py, WRAPPERS). The six struct literals, try_push, pop, PeekMut (deref_mut, drop, pop, forget) and Drain (new, next, next_back, drop, forget) run from an arbitrary heap under the Vec invariant, asserting it and the guard state (the hidden length and its restoration, the drained length) on every return. Actual Rust at a zero-sized element for every word under both length policies. Not a proof for sized elements, nor of try_append, try_retain, try_extend and into_sorted_vec, whose rebuild loops have no bound at a zero-sized element.'),
    'scratch-closure': dict(harnesses=[], scope='Closure harnesses of the ScratchBuf wrapper (issue #16, unit 8): its one word is a Vec, so its invariant is the Vec invariant of that field (scripts/owner_closure.py, WRAPPERS). The six struct literals (new, try_with_capacity_in, try_with_capacity_and_limit_in, from_vec of every Vec under its invariant, try_clone and try_clone_in of such a ScratchBuf) run at a zero-sized element for every word under both length policies, asserting the Vec invariant of the field and its rule B pairing through the public getters. Not a proof for sized elements, and not of the borrowed Scratch owner, whose loop store is not closed (docs/premise-proofs.md, unit 8).'),
    'vec-element-loops': dict(harnesses=[], scope='Closure harnesses of the Vec loops that run under a loop contract added for them (issue #16, unit 1 step 8): try_resize_owned, try_extend_from_within and try_extend_fallible with its iterator entry points. Actual Rust at a zero-sized element, every length, capacity and limit word under both length policies, requests and sources without a bound, clone and source results chosen on every call. The for loop runs as the Kani model of the range. Not a proof for sized elements.'),
}
# Closure harnesses (issue #16, docs/premise-proofs.md): each builds its owner
# with the one fixture helper of its module, whose only assumption is the shared
# invariant, runs an actual owner method and asserts the invariant on every
# return. They run in the Kani invocation of their module's group.
CLOSURE = {
    'buffer': ['boxed::buffer::proofs::closure_' + name for name in (
        'new_establishes_the_invariant',
        'reserve_preserves_the_invariant_for_every_unit_owner',
        'push_preserves_the_invariant_for_every_unit_owner',
        'append_preserves_the_invariant_for_every_unit_owner',
        'collect_preserves_the_invariant_for_every_unit_owner_and_two_value_source',
        'finish_transfers_exactly_the_length_of_every_unit_owner',
    )],
    'owner-metadata': ['vec::metadata_proofs::closure_' + name for name in (
        'empty_constructors_establish_the_invariant',
        'capacity_constructors_establish_the_invariant',
        'array_constructor_establishes_the_invariant',
        'slice_constructor_establishes_the_invariant',
        'adopting_constructors_establish_the_invariant_for_unit_storage',
        'insert_preserves_the_invariant',
        'pop_preserves_the_invariant',
        'remove_preserves_the_invariant',
        'swap_remove_preserves_the_invariant',
        'truncate_preserves_the_invariant',
        'push_within_capacity_preserves_the_invariant',
        'set_len_preserves_the_invariant',
        'extend_copy_preserves_the_invariant',
        'append_preserves_the_invariant_of_both_owners',
        'buffer_exchange_preserves_the_invariant_of_both_owners',
        'buffer_exchange_preserves_the_invariant_of_both_unlimited_owners',
        'split_off_preserves_the_invariant_of_both_owners',
        'clone_establishes_the_invariant_of_the_copy',
        'extend_copy_from_within_preserves_the_invariant',
        'into_array_preserves_the_invariant_of_a_returned_owner',
        'flatten_establishes_the_invariant_of_the_element_owner',
        # Under the loop contract of try_resize_with_init: no bound on the request.
        'resize_with_init_preserves_the_invariant',
        # The whole-owner replacement of try_clone_from.
        'clone_from_replaces_the_whole_owner_under_the_invariant',
    )] + ['vec::ownership::panic_proofs::closure_' + name for name in (
        'into_iter_preserves_the_invariant',
        # The pair an IntoIter keeps with its owner (its own fixture helper).
        'iter_steps_preserve_the_pair_invariant',
        'iter_clone_establishes_the_pair_invariant_of_the_copy',
        'iter_clone_from_replaces_the_whole_value_under_the_pair_invariant',
        'iter_default_establishes_the_pair_invariant',
        # Runs no product statement: mem::swap on the two types.
        'whole_value_exchange_keeps_both_invariants',
    )],
    'vec-layout-growth': ['vec::growth_proofs::closure_' + name for name in (
        'reserve_preserves_the_invariant',
        'reserve_exact_preserves_the_invariant',
        'grow_preserves_the_invariant',
        'reserve_length_preserves_the_invariant',
        'push_preserves_the_invariant',
        'shrink_preserves_the_invariant_of_a_unit_owner',
    )] + [
        # Issue #16, group A (owner decision of 2026-12-17): the Capacity constructors and literal.
        'vec::growth_proofs::capacity_closure::closure_capacity_constructors_establish_the_invariant'],
    'vec-compaction': ['vec::edit::panic_proofs::closure_' + name for name in (
        'retain_preserves_the_invariant',
        'dedup_preserves_the_invariant',
    )],
    # The staging leaves are here, not in vec-staging: stage_batch runs the
    # shared cursor under its loop contract, which this group enables.
    'vec-splice-fill': ['vec::edit::panic_proofs::closure_' + name for name in (
        'drain_constructor_establishes_the_pair_invariant',
        'drain_drop_restores_the_invariant_from_every_pair_state',
        'splice_fill_preserves_the_owner_and_pair_invariants',
        'stage_push_preserves_the_invariant',
        'stage_batch_preserves_the_invariant',
        # From every pair state; the pair invariant is asserted for the states
        # of the phase a completed fill leaves (len == tail_start).
        'move_tail_preserves_the_owner_invariant_and_the_filled_pair',
        'stage_excess_preserves_the_owner_invariant_and_the_filled_pair',
        'stage_excess_preserves_the_owner_invariant_and_the_filled_pair_unlimited',
    )],
    'vec-extraction': ['vec::edit::panic_proofs::closure_' + name for name in (
        'extract_constructor_establishes_the_pair_invariant',
        'extract_drop_restores_the_invariant_from_every_pair_state',
    )],
    # Second instantiations: the bitwise branch of try_extend_cloned at a
    # zero-sized array, and Capacity::for_slice.
    # The callers of the try_resize_with_init loop with their own callbacks run
    # under its loop contract, without a bound on the request.
    'clone': ['vec::metadata_proofs::closure_extend_cloned_witness_preserves_the_invariant',
              'vec::metadata_proofs::closure_resize_callers_preserve_the_invariant'],
    'layout': ['layout::proofs::closure_slice_capacity_matches_the_slice_layout'],
    'deque-closure': ['deque::proofs::closure::closure_' + name for name in (
        'reservation_establishes_the_local_facts',
        'empty_constructors_establish_the_invariant',
        'capacity_constructors_establish_the_invariant',
        'reserve_preserves_the_invariant',
        'push_preserves_the_invariant',
        'pop_preserves_the_invariant',
        'truncate_preserves_the_invariant',
        'make_contiguous_preserves_the_invariant',
        'shrink_preserves_the_invariant_of_a_unit_owner',
        'insert_preserves_the_invariant',
        'remove_preserves_the_invariant',
        'rotate_preserves_the_invariant',
        'append_preserves_the_invariant_of_both_owners',
        'split_off_preserves_the_invariant_of_both_owners',
        'drain_preserves_the_invariant',
        'clone_establishes_the_invariant_of_the_copy',
        'clone_from_preserves_the_invariant_of_both_owners',
        'extend_copy_preserves_the_invariant',
        'resize_preserves_the_invariant',
        # The VecDeque constructor from a Vec under the Vec invariant.
        'from_vec_establishes_the_invariant',
        # The two calls of Vec::from_raw_parts in src/deque.rs.
        'into_vec_establishes_the_vec_invariant',
        'adopting_constructor_establishes_the_invariant_for_unit_storage',
    )] + [
        # The retain loop under its loop contract (src/deque/edit.rs).
        'deque::proofs::closure::loops::closure_retain_preserves_the_invariant',
    ],
    'heap-closure': ['collections::binary_heap::proofs::closure::closure_' + name for name in (
        'constructors_establish_the_invariant',
        'push_pop_preserve_the_invariant',
        'peek_mut_restores_the_length',
        'drain_retires_the_length',
    )] + [
        # Issue #16, group B: the PeekMut and heap Drain guards on the product guards.
        'collections::binary_heap::proofs::peek_guard::peek_constructor_establishes_the_invariant',
        'collections::binary_heap::proofs::peek_guard::peek_steps_preserve_the_invariant',
        'collections::binary_heap::proofs::peek_guard::peek_end_restores_the_owner_invariant',
        'collections::binary_heap::iter::drain_guard_proofs::drain_constructor_establishes_the_invariant',
        'collections::binary_heap::iter::drain_guard_proofs::drain_steps_preserve_the_invariant',
        'collections::binary_heap::iter::drain_guard_proofs::drain_drop_restores_the_owner_invariant',
    ],
    'scratch-closure': ['scratch::proofs::closure::closure_' + name for name in (
        'constructors_establish_the_invariant',
        'from_vec_and_copies_establish_the_invariant',
    )] + ['scratch::proofs::closure::borrowed::closure_' + name for name in (
        # The borrowed Scratch (issue #16, unit 8); the loop store of
        # try_resize_with_init is rule D (scripts/guarded_store.py), not a harness.
        'constructor_establishes_the_invariant',
        'push_preserves_the_invariant',
        'pop_preserves_the_invariant',
        'truncate_preserves_the_invariant',
        'extend_copy_preserves_the_invariant',
        'resize_preserves_the_invariant',
    )],
    'vec-element-loops': ['vec::metadata_proofs::closure_' + name for name in (
        'resize_owned_preserves_the_invariant',
        'extend_from_within_preserves_the_invariant',
        'extend_fallible_preserves_the_invariant',
        'iterator_entry_points_preserve_the_invariant',
    )],
}
for _group, _names in CLOSURE.items():
    GROUPS[_group]['harnesses'] = GROUPS[_group]['harnesses'] + _names
# Closure harnesses that need Kani options their group does not use run in
# their own invocation of that group: `stubbing` replaces the storage functions
# named by the harness attributes (-Z stubbing); `cfgs` are added to the group's;
# `loop_contracts` replaces the group's choice. `extra_assumption` names what
# these harnesses assume beyond the shared invariant: they are evidence for the
# stated inputs only, not closure evidence.
EXTRA = {
    # Owner decision of 2026-12-17 (the pointer returned by storage::allocate), part 2: the
    # allocator entries stubbed as the trust item allocator-storage (scripts/fresh_allocation.py).
    'budget': [dict(harnesses=['proofs::allocate_pointer::allocate_returns_the_allocator_result_or_an_aligned_address'],
                    cfgs=[], stubbing=True)],
    'buffer': [dict(harnesses=['boxed::buffer::proofs::sized::closure_' + name for name in (
        'reserve_preserves_the_invariant_for_every_sized_owner',
        'finish_transfers_exactly_the_length_of_every_sized_owner',
    )], cfgs=['jzap_closure_stubs'], stubbing=True),
        # The two lends of the owner length to init::collection::fill, each made
        # by its harness (caller_bindings.LEND_HARNESSES pins the statement), for
        # a source without a bound: the cursor loop runs under its contract.
        dict(harnesses=['boxed::buffer::proofs::closure_' + name for name in (
            'collect_lend_preserves_the_invariant_for_every_unit_owner_and_open_source',
            'collect_rest_lend_preserves_the_invariant_for_every_unit_owner_and_open_source',
        )], cfgs=['jzap_init_loop_contracts'])],
    'vec-layout-growth': [dict(harnesses=['vec::growth_proofs::sized::closure_' + name for name in (
        'reserve_preserves_the_invariant_of_every_sized_owner',
        'reserve_exact_preserves_the_invariant_of_every_sized_owner',
        'grow_preserves_the_invariant_of_every_sized_owner',
        'reserve_length_preserves_the_invariant_of_every_sized_owner',
        'shrink_preserves_the_invariant_of_every_sized_owner',
        'push_growth_preserves_the_invariant_of_every_sized_owner',
        'capacity_constructors_establish_the_invariant_of_every_sized_owner',
    )], cfgs=['jzap_closure_stubs'], stubbing=True),
        # Issue #16, Vec and Box local premises (rule A): the local facts of
        # resized_owner and push_growth_caller at the call of the product callee,
        # each by a precondition stub of that callee.
        dict(harnesses=['vec::growth_proofs::sized::local::closure_' + name for name in (
            'resize_callers_establish_the_local_facts',
            'push_establishes_the_local_facts',
        )], cfgs=['jzap_closure_stubs'], stubbing=True),
        # Issue #16, group A (owner decision of 2026-12-17): the Capacity call in VecDeque::from_vec.
        dict(harnesses=['vec::growth_proofs::sized::closure_capacity_from_vec_establishes_the_invariant'],
             cfgs=['jzap_closure_stubs'], stubbing=True)],
    'deque-closure': [dict(harnesses=[
        'deque::proofs::closure::sized::closure_capacity_constructors_establish_the_invariant_of_every_sized_owner',
    ], cfgs=['jzap_closure_stubs'], stubbing=True),
        # Issue #16, unit 4 (owner decision of 2026-12-08): the Drain guard invariant on the product guard.
        dict(harnesses=['deque::iter::guard_proofs::guard_' + name for name in (
            'constructor_establishes_the_invariant', 'steps_preserve_the_invariant', 'drop_restores_the_owner_invariant')])],
    # Issue #16, unit 7 (rule A): the local facts of the heap entry callers at
    # the call, each by a precondition stub of the callee at the row.
    'heap-closure': [dict(harnesses=['collections::binary_heap::proofs::closure::local::closure_' + name for name in (
        'push_establishes_its_local_fact',
        'pop_establishes_its_local_fact',
        'peek_drop_establishes_its_local_facts',
    )], cfgs=['jzap_closure_stubs'], stubbing=True)],
    # The whole try_finish on the path with a retained tail. The empty-tail
    # branch is a loop over the source without a contract.
    'vec-splice-fill': [dict(harnesses=['vec::edit::panic_proofs::closure_' + name for name in (
        'splice_finish_with_a_tail_preserves_the_invariant',
        'splice_finish_with_a_tail_preserves_the_invariant_unlimited',
    )], extra_assumption='a retained tail (tail_len != 0)')],
    # The element loops are unwound for at most two new elements. Without
    # --cfg jzap_loop_contracts the loop of try_resize_with_init is unwound too.
    'clone': [dict(harnesses=['vec::metadata_proofs::closure_bounded_' + name for name in (
        'extend_cloned_returns_preserve_the_invariant',
        'resize_returns_preserve_the_invariant',
        'resize_owned_returns_preserve_the_invariant',
        'extend_from_within_returns_preserve_the_invariant',
    )], loop_contracts=False, extra_assumption='at most two new elements per call')],
}


def options(group, harness=None):
    """Kani options of a group, or of the extra invocation that owns a harness."""
    row = GROUPS[group]
    result = dict(solver=row.get('solver', 'cadical'), loop_contracts=row.get('loop_contracts', True),
                  object_bits=row.get('object_bits', 10), cfgs=tuple(row.get('cfgs', ())), stubbing=False)
    for extra in EXTRA.get(group, ()):
        if harness in extra['harnesses']:
            result.update(cfgs=result['cfgs'] + tuple(extra.get('cfgs', ())), stubbing=extra.get('stubbing', False),
                          loop_contracts=extra.get('loop_contracts', result['loop_contracts']))
    return result


CONTROLS = [
    ('staging-publication','vec-staging','src/vec/edit.rs',
     '    extra.len = next;', '    extra.len = extra.len;',
     'vec::edit::staging_proofs::staging_push_preserves_every_admitted_word_owner'),
    ('staging-source-classification','vec-staging','src/vec/staging_driver.rs',
     '            Err(error) => return (Err(error), new_len, new_cap),',
     '            Err(_) => return (Ok(false), new_len, new_cap),',
     'vec::edit::staging_proofs::staging_controller_preserves_word_extents_and_source_order'),
    ('staging-slot','vec-staging','src/vec/edit.rs',
     'extra.ptr.as_ptr().add(extra.len.get()).write(value)',
     'extra.ptr.as_ptr().write(value)',
     'vec::edit::staging_proofs::staging_push_preserves_every_three_byte_prefix'),
    ('vec-splice-fill-end', 'vec-splice-fill', 'src/vec/edit.rs',
     '                self.drain.tail_start,\n                &mut self.replacement,',
     '                self.drain.owner.cap.get(),\n                &mut self.replacement,',
     'vec::edit::panic_proofs::splice_fill_preserves_every_admitted_word_hole_and_tail'),
    ('vec-splice-empty-tail-push', 'vec-splice-fill', 'src/vec/edit.rs',
     '                self.drain.owner.try_push(value).map_err(|e| e.error)?;',
     '                drop(value);',
     'vec::edit::panic_proofs::empty_tail_splice_publishes_past_the_tail_start'),
    ('vec-splice-fill-error', 'vec-splice-fill', 'src/vec/edit.rs',
     '        .map_err(InitError::Initialize)\n    }\n    /// Complete replacement',
     '        .map_err(|_| InitError::Storage(Error::Bounds))\n    }\n    /// Complete replacement',
     'vec::edit::panic_proofs::splice_fill_preserves_every_admitted_word_hole_and_tail'),
    ('vec-extraction-retirement', 'vec-extraction-values', 'src/vec/compaction_driver.rs',
     '            let _ = state.remove_next();\n            return Ok(Some(read));',
     '            let _ = state.keep_next();\n            return Ok(Some(read));',
     'vec::edit::extraction_proofs::extraction_errors_mutation_and_order_match_standard_for_every_three_element_input'),
    ('collection-prefix-publication', 'vec-splice-fill', 'src/init/collection.rs',
     '        *self.output = *self.current;', '        *self.output = *self.output;',
     'init::collection::proofs::local_cursor_publication_preserves_every_word'),
    ('vec-extraction-source', 'vec-extraction-values', 'src/vec/edit.rs',
     'filter(unsafe { &mut *pointer.as_ptr().add(read) })',
     'filter(unsafe { &mut *pointer.as_ptr() })',
     'vec::edit::extraction_proofs::extraction_errors_mutation_and_order_match_standard_for_every_three_element_input'),
    ('vec-extraction-error-stop', 'vec-extraction-values', 'src/vec/edit.rs',
     '        self.state.stop();\n        Some(Err(error))',
     '        Some(Err(error))',
     'vec::edit::extraction_proofs::extraction_errors_mutation_and_order_match_standard_for_every_three_element_input'),

    ('vec-retain-source', 'vec-compaction-values', 'src/vec/edit.rs',
     'keep(unsafe { &mut *pointer.as_ptr().add(read) })',
     'keep(unsafe { &mut *pointer.as_ptr().add(_write) })',
     'vec::edit::compaction_proofs::retain_error_and_mutation_match_standard_for_every_four_element_input'),
    ('vec-retain-retirement', 'vec-compaction-values', 'src/vec/compaction_driver.rs',
     'let Some(read) = state.remove_next() else {', 'let Some(read) = state.peek() else {',
     'vec::edit::compaction_proofs::retain_error_and_mutation_match_standard_for_every_four_element_input'),
    ('vec-dedup-decision', 'vec-compaction-values', 'src/vec/edit.rs',
     '.map(|duplicate| !duplicate)', '.map(|duplicate| duplicate)',
     'vec::edit::compaction_proofs::dedup_error_and_mutation_match_standard_for_every_four_element_input'),
    ('btree-node-length-routing', 'btree-node-spans', 'src/collections/btree_map/node.rs', 'set_len(node, super::geometry::insert_span(n, i).2);', 'set_len(node, super::geometry::insert_span(n, i).0);', 'collections::btree_map::proofs::leaf_insert_remove_every_slot'),

    ('btree-node-native-tail', 'btree-node-spans', 'src/collections/btree_map/geometry.rs', '(after, sub(old, index), add(old, 1), add(after, 1))', '(after, add(sub(old, index), 1), add(old, 1), add(after, 1))', 'collections::btree_map::geometry_proofs::node_spans_cover_every_admitted_word_coordinate'),
    ('btree-node-insert-routing', 'btree-node-spans', 'src/collections/btree_map/node.rs', 'pairs(node, i, node, after, tail);', 'pairs(node, i, node, i, tail);', 'collections::btree_map::proofs::leaf_insert_remove_every_slot'),
    ('btree-node-split-routing', 'btree-node-spans', 'src/collections/btree_map/node.rs', 'super::geometry::split_span(len(node), mid)', 'super::geometry::split_span(len(node), add(mid, 1))', 'collections::btree_map::proofs::split_every_incoming_edge'),

    ('btree-shape-native-height', 'btree-packed-shape', 'src/collections/btree_map/bulk.rs',
     'height = height.checked_add(1).ok_or(Error::Capacity)?;', 'height = height.checked_add(32).ok_or(Error::Capacity)?;',
     'collections::btree_map::bulk::shape_proofs::packed_shape_covers_every_machine_word_length'),
    ('btree-shape-native-ceiling', 'btree-packed-shape', 'src/collections/btree_map/bulk.rs',
     'if level % 12 != 0 { 1 } else { 0 }', '0',
     'collections::btree_map::bulk::shape_proofs::packed_shape_covers_every_machine_word_length'),
    ('btree-delete-native-separator', 'btree-delete-decisions', 'src/collections/btree_map/geometry.rs',
     'add(add(sibling, child), 1) > super::node::CAP', 'add(sibling, child) > super::node::CAP',
     'collections::btree_map::geometry_proofs::deletion_decisions_cover_every_admitted_word_input'),
    ('btree-delete-native-equality', 'btree-delete-decisions', 'src/collections/btree_map/geometry.rs',
     'add(add(sibling, child), 1) > super::node::CAP', 'add(add(sibling, child), 1) >= super::node::CAP',
     'collections::btree_map::geometry_proofs::deletion_decisions_cover_every_admitted_word_input'),
    ('btree-cleanup-publication', 'btree-frontiers', 'src/collections/btree_map/iter.rs',
     'self.state.remaining = Checked::new(sub(self.state.remaining.get(), skip));', 'self.state.remaining = Checked::new(0);',
     'collections::btree_map::iter::drop_frontier_proofs::no_drop_leaf_cleanup_consumes_each_valid_owned_prefix_once'),
    ('btree-borrowed-direction', 'btree-frontiers', 'src/collections/btree_map/iter.rs',
     'super::geometry::leaf_edge(c.index(), node::len(c.node), back)', 'super::geometry::leaf_edge(c.index(), node::len(c.node), false)',
     'collections::btree_map::iter::borrowed_edge_proofs::borrowed_leaf_interval_preserves_each_slot_and_ends'),
    ('btree-observe-input-field', 'btree-plan-counts', 'src/collections/btree_map/bulk.rs',
     'allocation_deficit(self.leaves, leaves, retired.leaves)', 'allocation_deficit(self.leaves, branches, retired.leaves)',
     'collections::btree_map::bulk::count_proofs::observed_deficits_preserve_each_all_word_field_and_retirement_frame'),
    ('btree-retire-height-choice', 'btree-plan-counts', 'src/collections/btree_map/bulk.rs',
     'let count = if height == 0 {', 'let count = if height != 0 {',
     'collections::btree_map::bulk::count_proofs::retirement_increments_only_the_selected_all_word_counter'),
    ('btree-cursor-update-argument', 'btree-search-cursors', 'src/collections/btree_map/iter.rs',
     'super::geometry::replace_index(self.position, index)', 'super::geometry::replace_index(self.position, 0)',
     'collections::btree_map::iter::borrowed_edge_proofs::packed_cursor_methods_preserve_every_admitted_coordinate'),
    ('btree-search-count-argument', 'btree-search-cursors', 'src/collections/btree_map/view.rs',
     'let mut high = keys.len();', 'let mut high = 0;',
     'collections::btree_map::view::search_proofs::validated_slice_search_matches_std_on_every_small_query'),
    ('shared-local-admission-argument', 'shared-numeric', 'src/shared/count.rs',
     'self.0.set(admitted_count(old)?);', 'self.0.set(admitted_count(0)?);',
     'shared::proofs::local_count_admission_never_changes_on_failure'),
    ('shared-retired-bytes-argument', 'shared-numeric', 'src/shared/count.rs',
     'self.0.store(retired_state(bytes), Ordering::Release);',
     'self.0.store(retired_state(0), Ordering::Release);',
     'shared::proofs::retirement_preserves_every_valid_weak_credit'),
    # Changing the push's additional count to zero is an equivalent mutant: the
    # doubling proposal or the later capacity refusal gives the same result.
    ('push-growth-current-capacity-argument', 'vec-layout-growth', 'src/vec.rs',
     'growth_for_layout(cap.get(), needed, max_len', 'growth_for_layout(0, needed, max_len',
     'vec::growth_proofs::push_growth_matches_grow_one_for_every_full_numeric_owner'),
    ('push-growth-exact-argument', 'vec-layout-growth', 'src/vec.rs',
     'mem::size_of::<T>(), false)?;', 'mem::size_of::<T>(), true)?;',
     'vec::growth_proofs::push_growth_matches_grow_one_for_every_full_numeric_owner'),
    ('layout-growth-size-argument', 'vec-layout-growth', 'src/vec.rs',
     '            mem::size_of::<T>(),\n            exact,', '            1,\n            exact,',
     'vec::growth_proofs::storage_growth_publishes_only_the_admitted_capacity_for_every_numeric_owner'),
    ('layout-growth-needed-argument', 'vec-layout-growth', 'src/vec.rs',
     '            self.cap.get(),\n            needed,\n            self.max_len(),',
     '            self.cap.get(),\n            0,\n            self.max_len(),',
     'vec::growth_proofs::storage_growth_publishes_only_the_admitted_capacity_for_every_numeric_owner'),
    ('layout-growth-exact-argument', 'vec-layout-growth', 'src/vec.rs',
     '            mem::size_of::<T>(),\n            exact,', '            mem::size_of::<T>(),\n            false,',
     'vec::growth_proofs::storage_growth_publishes_only_the_admitted_capacity_for_every_numeric_owner'),
    ('string-retain-written-argument', 'string-cursors', 'src/string/edit.rs',
     'super::numeric::advance(guard.written.get(), width)', 'super::numeric::advance(guard.read.get(), width)',
     'string::cursor_proofs::retain_cursors_and_error_cleanup_preserve_scalar_contents'),
    ('string-retain-restore-argument', 'string-cursors', 'src/string/edit.rs',
     'super::numeric::restore(self.read.get(), self.written.get(), self.original.get())',
     'super::numeric::restore(self.read.get(), self.read.get(), self.original.get())',
     'string::cursor_proofs::retain_cursors_and_error_cleanup_preserve_scalar_contents'),
    ('string-drain-start-argument', 'string-cursors', 'src/string/edit.rs',
     'super::numeric::drain(self.start, self.end, owner.len())',
     'super::numeric::drain(self.end, self.end, owner.len())',
     'string::cursor_proofs::drain_cleanup_removes_only_the_validated_scalar_range'),
    ('push-capacity-argument', 'vec-cursors', 'src/vec/convenience.rs',
     'geometry::append_cursor(self.len, self.cap.get())', 'geometry::append_cursor(self.len, self.max_len())',
     'vec::cursor_proofs::within_capacity_push_preserves_every_numeric_owner'),
    ('suffix-original-length', 'vec-cursors', 'src/vec.rs',
     'self.owner.truncate(self.original);', 'self.owner.truncate(0);',
     'vec::cursor_proofs::suffix_guard_restores_every_admitted_original_length'),
    ('extraction-copy-destination', 'vec-cursors', 'src/vec/edit.rs',
     'self.owner.ptr.as_ptr().add(self.state.written()),\n                    self.state.unvisited_len(),',
     'self.owner.ptr.as_ptr().add(self.state.read()),\n                    self.state.unvisited_len(),',
     'vec::edit::panic_proofs::extraction_drop_preserves_nonzero_prefix_and_unvisited_values'),
    ('extraction-restored-length', 'vec-cursors', 'src/compaction.rs',
     'wrapping_sub(self.total.get(), self.deleted.get())',
     'self.total.get()',
     'vec::edit::panic_proofs::extraction_drop_restores_every_numeric_cursor_exactly'),
    ('owner-empty-capacity-argument', 'owner-metadata', 'src/capacity.rs',
     'logical_capacity(mem::size_of::<T>(), 0, limit)', 'logical_capacity(mem::size_of::<T>(), 0, 0)',
     'vec::metadata_proofs::original_empty_constructors_and_standard_adoption_cover_every_unit_length_limit'),
    ('owner-slice-capacity-argument', 'owner-metadata', 'src/capacity.rs',
     'logical_capacity(mem::size_of::<T>(), values.len(), limit)', 'logical_capacity(mem::size_of::<T>(), values.len(), 0)',
     'vec::metadata_proofs::boxed_and_vector_unit_owners_transfer_every_word_length_without_moving_storage'),
    ('owner-adoption-length-argument', 'owner-metadata', 'src/vec/ownership.rs',
     '            source.len(),\n            source.capacity(),', '            0,\n            source.capacity(),',
     'vec::metadata_proofs::original_empty_constructors_and_standard_adoption_cover_every_unit_length_limit'),
    ('owner-length-capacity-argument', 'owner-metadata', 'src/vec/convenience.rs',
     'required_len(0, new_len, self.cap.get())?', 'required_len(0, new_len, self.max_len())?',
     'vec::metadata_proofs::every_numeric_length_update_and_refusal_preserves_other_metadata'),
    ('collection-missing-write', 'buffer', 'src/init/collection.rs',
     'unsafe { ptr.as_ptr().add(index).write(value) };', 'drop(value);',
     'init::collection::proofs::typed_spans_preserve_the_prefix_and_exact_source_consumption'),
    ('collection-wrong-offset', 'buffer', 'src/init/collection.rs',
     'ptr.as_ptr().add(index).write(value)', 'ptr.as_ptr().add(index.wrapping_add(1)).write(value)',
     'init::collection::proofs::typed_spans_preserve_the_prefix_and_exact_source_consumption'),
    ('collection-none-status', 'buffer', 'src/init/collection.rs',
     'Err(Stop::End) => Ok(false),', 'Err(Stop::End) => Ok(true),',
     'init::collection::proofs::every_word_leaf_offset_and_source_reply'),
    ('collection-error-status', 'buffer', 'src/init/collection.rs',
     'Err(Stop::Source(error)) => Err(error),', 'Err(Stop::Source(_error)) => Ok(false),',
     'init::collection::proofs::every_word_leaf_offset_and_source_reply'),
    ('buffer-reservation-argument', 'buffer', 'src/boxed/buffer.rs',
     'super::buffer_numeric::reservation(self.len.get(), self.cap.get(), additional, hint)',
     'super::buffer_numeric::reservation(self.len.get(), self.cap.get(), 0, hint)',
     'boxed::buffer::proofs::every_valid_unit_owner_reservation_matches_the_numeric_result'),
    ('collection-initial-bound', 'buffer', 'src/boxed/buffer.rs',
     'fill(self.ptr, &mut self.len, reserved_end, &mut iter)',
     'fill(self.ptr, &mut self.len, reserved_end.wrapping_add(1), &mut iter)',
     'proofs::collected_slice_reallocation_preserves_values'),
    ('collection-growth-bound', 'buffer', 'src/boxed/buffer.rs',
     'fill(self.ptr, &mut self.len, self.cap.get(), &mut iter)',
     'fill(self.ptr, &mut self.len, self.cap.get().wrapping_add(1), &mut iter)',
     'proofs::collected_slice_reallocation_preserves_values'),
    ('init-array-caller-extent', 'init-prefix', 'src/init.rs',
     'prefix::initialize(self.ptr.cast::<T>(), N, &mut initialize)',
     'prefix::initialize(self.ptr.cast::<T>(), 0, &mut initialize)',
     'proofs::heap_array_slot_checks_every_partial_position'),
    ('init-slice-caller-extent', 'init-prefix', 'src/boxed/slice.rs',
     'crate::init::prefix::initialize(ptr, len, &mut initialize)',
     'crate::init::prefix::initialize(ptr, 0, &mut initialize)',
     'proofs::dynamic_slice_initialization_and_budget_cleanup'),
    ('init-clone-caller-extent', 'init-prefix', 'src/clone.rs',
     'crate::init::prefix::initialize(ptr, N, &mut initialize)',
     'crate::init::prefix::initialize(ptr, 0, &mut initialize)',
     'proofs::scalar_array_clone_preserves_values'),
    ('init-leaf-callback-index', 'init-prefix', 'src/init/prefix.rs',
     'initialize(index, &mut slot)', 'initialize(index.wrapping_add(1), &mut slot)',
     'init::prefix::proofs::every_word_leaf_index_and_normalized_reply'),
    ('init-leaf-finish', 'init-prefix', 'src/init/prefix.rs',
     'slot.finish().map_err(InitError::Storage)', 'core::mem::forget(slot); Ok(())',
     'init::prefix::proofs::every_word_leaf_index_and_normalized_reply'),
    ('init-prefix-disarm', 'init-prefix', 'src/init/prefix.rs',
     'prefix.state = Checked::new(0);', 'prefix.state = Checked::new(length);',
     'init::prefix::proofs::cleanup_owns_exactly_the_completed_prefix_and_current_slot'),
    ('init-prefix-cleanup', 'init-prefix', 'src/init/prefix.rs',
     '                self.state.get(),', '                0,',
     'init::prefix::proofs::cleanup_owns_exactly_the_completed_prefix_and_current_slot'),
    ('query-remaining-input', 'vec-queries', 'src/vec.rs',
     'wrapping_sub(self.max_len(), self.len.get())',
     'wrapping_sub(self.len.get(), self.len.get())',
     'vec::query_proofs::every_valid_zst_owner_query_and_spare_partition'),
    ('query-spare-count', 'vec-queries', 'src/vec/convenience.rs',
     '\n                crate::arithmetic::bounded::wrapping_sub(self.cap.get(), self.len.get()),\n',
     '\n                crate::arithmetic::bounded::wrapping_sub(self.cap.get(), 0),\n',
     'vec::query_proofs::every_valid_zst_owner_query_and_spare_partition'),
    ('capacity-runtime-callee', 'layout', 'src/capacity.rs',
     'wrapping_mul(self.count.get(), mem::size_of::<T>())',
     'crate::arithmetic::bounded::wrapping_add(self.count.get(), mem::size_of::<T>())',
     'capacity::proofs::constructors_and_reconstructed_layout_preserve_each_byte_bound'),
    ('layout-hidden-panic', 'layout', 'src/layout.rs',
     '    let bytes = numeric::array_bytes(count, size)?;',
     '    if count == 17 { panic!("layout source control"); }\n    let bytes = numeric::array_bytes(count, size)?;',
     'layout::proofs::original_layout_matches_core_for_every_count'),
    ('layout-spurious-refusal', 'layout', 'src/layout.rs',
     '    let bytes = numeric::array_bytes(count, size)?;',
     '    if count == 17 { return Err(Error::Layout); }\n    let bytes = numeric::array_bytes(count, size)?;',
     'layout::proofs::original_layout_matches_core_for_every_count'),
    ('flatten-adapter-width', 'vec-conversion', 'src/vec/convenience.rs',
     '            mem::size_of::<T>(),\n            N,',
     '            mem::size_of::<T>(),\n            0,',
     'vec::geometry_proofs::flattened_owner_checks_all_word_lengths_and_preserves_rejection'),
    ('vec-range-getter-order', 'vec-geometry', 'src/vec/edit.rs',
     'let start = super::bounds::lower(range.start_bound())?;\n    let end = super::bounds::upper(range.end_bound(), len)?;',
     'let end_bound = range.end_bound();\n    let start = super::bounds::lower(range.start_bound())?;\n    let end = super::bounds::upper(end_bound, len)?;',
     'vec::bounds_proofs::every_endpoint_and_getter_order'),
    ('vec-length-hidden-panic', 'vec-geometry', 'src/vec.rs',
     'pub(crate) fn required_len(len: usize, additional: usize, limit: usize) -> Result<usize, Error> {',
     'pub(crate) fn required_len(len: usize, additional: usize, limit: usize) -> Result<usize, Error> {\n    if len == 17 && additional == 19 { panic!("length source control"); }',
     'proofs::vec_required_length_checks_all_overflow_and_limit_cases'),
    ('budget-reserve-hidden-panic', 'budget', 'src/budget.rs',
     '        Ok(Reservation {\n',
     '        if bytes == 1 { panic!("unmodeled admission side effect"); }\n        Ok(Reservation {\n',
     'budget::panic_proofs::reservation_and_commit_preserve_every_valid_state'),
    ('arithmetic-wrapped-add', 'arithmetic', 'src/arithmetic.rs',
     'self.wrapping_add(rhs)', 'self.wrapping_sub(rhs)',
     'arithmetic::proofs::wrapping_addition_matches_modular_result'),
    ('arithmetic-wrapped-sub', 'arithmetic', 'src/arithmetic.rs',
     'self.wrapping_sub(rhs)', 'self.wrapping_add(rhs)',
     'arithmetic::proofs::wrapping_subtraction_matches_modular_result'),
    ('arithmetic-wrapped-mul', 'arithmetic', 'src/arithmetic.rs',
     'self.wrapping_mul(rhs)', 'self.wrapping_add(rhs)',
     'arithmetic::proofs::wrapping_multiplication_matches_modular_result'),
    ('arithmetic-div-zero', 'arithmetic', 'src/arithmetic.rs',
     'fn try_div(self, rhs: Self) -> Result<Self, $err> {\n                if rhs == 0 {',
     'fn try_div(self, rhs: Self) -> Result<Self, $err> {\n                if rhs == 1 {',
     'arithmetic::proofs::division_reports_zero_and_every_native_overflow'),
    ('arithmetic-rem-zero', 'arithmetic', 'src/arithmetic.rs',
     'fn try_rem(self, rhs: Self) -> Result<Self, $err> {\n                if rhs == 0 {',
     'fn try_rem(self, rhs: Self) -> Result<Self, $err> {\n                if rhs == 1 {',
     'arithmetic::proofs::remainder_reports_zero_and_signed_overflow'),
    ('arithmetic-checked-forward', 'arithmetic', 'src/arithmetic/checked.rs',
     'operator!(Add, add, try_add, ArithmeticError, all(), +);',
     'operator!(Add, add, try_sub, ArithmeticError, all(), +);',
     'arithmetic::proofs::checked_operators_preserve_all_primitive_results'),
    ('slot-write-flag', 'slot', 'src/init.rs',
     'unsafe { self.ptr.as_ptr().write(value) };\n        self.initialized = true;',
     'unsafe { self.ptr.as_ptr().write(value) };\n        self.initialized = false;',
     'proofs::slot_write_read_reject_and_cleanup'),
    ('slot-finish-ownership', 'slot', 'src/init.rs',
     '        self.initialized = false;\n        Ok(())',
     '        self.initialized = true;\n        Ok(())',
     'init::proofs::finish_transfers_exactly_one_owned_value'),
    ('clone-width-argument', 'clone', 'src/clone.rs',
     'geometry::flatten_count(source.len(), destination.len(), N)',
     'geometry::flatten_count(source.len(), destination.len(), 0)',
     'proofs::nested_array_reuse_preserves_values_and_mismatch_destination'),
    # Closure controls: each makes one writer break the shared invariant.
    ('closure-buffer-new-length', 'buffer', 'src/boxed/buffer.rs',
     '            len: Checked::new(0),\n            cap: Checked::new(0),',
     '            len: Checked::new(1),\n            cap: Checked::new(0),',
     'boxed::buffer::proofs::closure_new_establishes_the_invariant'),
    ('closure-buffer-reserve-capacity', 'buffer', 'src/boxed/buffer.rs',
     'self.cap = Checked::new(proposed);', 'self.cap = Checked::new(additional);',
     'boxed::buffer::proofs::closure_reserve_preserves_the_invariant_for_every_unit_owner'),
    ('closure-buffer-push-length', 'buffer', 'src/boxed/buffer.rs',
     'unsafe { self.ptr.as_ptr().add(self.len.get()).write(value) };\n        self.len = Checked::new(needed);',
     'unsafe { self.ptr.as_ptr().add(self.len.get()).write(value) };\n        self.len = Checked::new(needed.wrapping_add(1));',
     'boxed::buffer::proofs::closure_push_preserves_the_invariant_for_every_unit_owner'),
    ('closure-buffer-append-length', 'buffer', 'src/boxed/buffer.rs',
     '                values.len(),\n            )\n        };\n        self.len = Checked::new(needed);',
     '                values.len(),\n            )\n        };\n        self.len = Checked::new(needed.wrapping_add(1));',
     'boxed::buffer::proofs::closure_append_preserves_the_invariant_for_every_unit_owner'),
    ('closure-buffer-collect-initial-bound', 'buffer', 'src/boxed/buffer.rs',
     'fill(self.ptr, &mut self.len, reserved_end, &mut iter)',
     'fill(self.ptr, &mut self.len, reserved_end.wrapping_add(1), &mut iter)',
     'boxed::buffer::proofs::closure_collect_preserves_the_invariant_for_every_unit_owner_and_two_value_source'),
    ('closure-buffer-collect-growth-bound', 'buffer', 'src/boxed/buffer.rs',
     'fill(self.ptr, &mut self.len, self.cap.get(), &mut iter)',
     'fill(self.ptr, &mut self.len, self.cap.get().wrapping_add(1), &mut iter)',
     'boxed::buffer::proofs::closure_collect_preserves_the_invariant_for_every_unit_owner_and_two_value_source'),
    ('closure-buffer-finish-length', 'buffer', 'src/boxed/buffer.rs',
     'NonNull::slice_from_raw_parts(self.ptr, self.len.get())',
     'NonNull::slice_from_raw_parts(self.ptr, self.cap.get())',
     'boxed::buffer::proofs::closure_finish_transfers_exactly_the_length_of_every_unit_owner'),
    # The lend harnesses run the product fill on the lent length: a reservation
    # that admits one more than it reserved, and a driver that publishes a
    # length past the span, must each end in a counterexample.
    ('closure-buffer-collect-lend-end', 'buffer', 'src/boxed/buffer.rs',
     '            return Ok(needed);', '            return Ok(needed.wrapping_add(1));',
     'boxed::buffer::proofs::closure_collect_lend_preserves_the_invariant_for_every_unit_owner_and_open_source'),
    ('closure-buffer-collect-rest-lend-publication', 'buffer', 'src/init/collection.rs',
     '        *self.output = *self.current;', '        *self.output = Checked::new(usize::MAX);',
     'boxed::buffer::proofs::closure_collect_rest_lend_preserves_the_invariant_for_every_unit_owner_and_open_source'),
    ('closure-buffer-sized-reserve-layout', 'buffer', 'src/boxed/buffer.rs',
     'let layout = crate::layout::array::<T>(proposed)?;', 'let layout = crate::layout::array::<T>(needed)?;',
     'boxed::buffer::proofs::sized::closure_reserve_preserves_the_invariant_for_every_sized_owner'),
    ('closure-buffer-sized-finish-length', 'buffer', 'src/boxed/buffer.rs',
     'NonNull::slice_from_raw_parts(self.ptr, self.len.get())',
     'NonNull::slice_from_raw_parts(self.ptr, self.cap.get())',
     'boxed::buffer::proofs::sized::closure_finish_transfers_exactly_the_length_of_every_sized_owner'),
    ('closure-vec-new-length', 'owner-metadata', 'src/vec.rs',
     '            len: Checked::new(0),\n            cap: crate::capacity::Capacity::empty(usize::MAX),',
     '            len: Checked::new(1),\n            cap: crate::capacity::Capacity::empty(usize::MAX),',
     'vec::metadata_proofs::closure_empty_constructors_establish_the_invariant'),
    ('closure-vec-empty-length', 'owner-metadata', 'src/vec.rs',
     '            len: Checked::new(0),\n            cap: crate::capacity::Capacity::empty(limit.max_len()),',
     '            len: Checked::new(1),\n            cap: crate::capacity::Capacity::empty(limit.max_len()),',
     'vec::metadata_proofs::closure_empty_constructors_establish_the_invariant'),
    ('closure-vec-empty-capacity', 'owner-metadata', 'src/capacity.rs',
     'logical_capacity(mem::size_of::<T>(), 0, limit)',
     'logical_capacity(mem::size_of::<T>(), 0, usize::MAX)',
     'vec::metadata_proofs::closure_capacity_constructors_establish_the_invariant'),
    ('closure-vec-array-length', 'owner-metadata', 'src/vec/convenience.rs',
     'result.len = Checked::new(N);',
     'result.len = Checked::new(N.wrapping_add(1));',
     'vec::metadata_proofs::closure_array_constructor_establishes_the_invariant'),
    ('closure-vec-slice-extension', 'owner-metadata', 'src/vec/convenience.rs',
     '        result.try_extend_cloned(source)?;\n',
     '',
     'vec::metadata_proofs::closure_slice_constructor_establishes_the_invariant'),
    ('closure-vec-adoption-length', 'owner-metadata', 'src/vec/ownership.rs',
     '            source.len(),\n            source.capacity(),',
     '            0,\n            source.capacity(),',
     'vec::metadata_proofs::closure_adopting_constructors_establish_the_invariant_for_unit_storage'),
    ('closure-vec-insert-length', 'owner-metadata', 'src/vec.rs',
     '            place.write(value);\n        }\n        self.len = Checked::new(needed);',
     '            place.write(value);\n        }\n        self.len = Checked::new(needed.wrapping_add(1));',
     'vec::metadata_proofs::closure_insert_preserves_the_invariant'),
    ('closure-vec-pop-length', 'owner-metadata', 'src/vec.rs',
     '(self.len - Checked::new(1)).ok()?',
     '(self.len + Checked::new(1)).ok()?',
     'vec::metadata_proofs::closure_pop_preserves_the_invariant'),
    ('closure-vec-remove-length', 'owner-metadata', 'src/vec.rs',
     '            self.len = next;\n            Ok(value)',
     '            self.len = Checked::new(usize::MAX);\n            Ok(value)',
     'vec::metadata_proofs::closure_remove_preserves_the_invariant'),
    ('closure-vec-swap-remove-length', 'owner-metadata', 'src/vec.rs',
     'let next = geometry::shortened(self.len, index)?;\n        self.len = next;',
     'let next = geometry::shortened(self.len, index)?;\n        self.len = Checked::new(next.get().wrapping_add(2));',
     'vec::metadata_proofs::closure_swap_remove_preserves_the_invariant'),
    ('closure-vec-truncate-length', 'owner-metadata', 'src/vec.rs',
     '        self.len = next;\n        if !mem::needs_drop::<T>() {',
     '        self.len = Checked::new(usize::MAX);\n        if !mem::needs_drop::<T>() {',
     'vec::metadata_proofs::closure_truncate_preserves_the_invariant'),
    ('closure-vec-push-within-capacity', 'owner-metadata', 'src/vec/convenience.rs',
     'geometry::append_cursor(self.len, self.cap.get())',
     'geometry::append_cursor(self.len, self.max_len())',
     'vec::metadata_proofs::closure_push_within_capacity_preserves_the_invariant'),
    ('closure-vec-set-len-bound', 'owner-metadata', 'src/vec/convenience.rs',
     'required_len(0, new_len, self.cap.get())?',
     'required_len(0, new_len, self.max_len())?',
     'vec::metadata_proofs::closure_set_len_preserves_the_invariant'),
    ('closure-vec-extend-copy-length', 'owner-metadata', 'src/vec.rs',
     '                source.len(),\n            )\n        };\n        self.len = Checked::new(needed);',
     '                source.len(),\n            )\n        };\n        self.len = Checked::new(needed.wrapping_add(1));',
     'vec::metadata_proofs::closure_extend_copy_preserves_the_invariant'),
    ('closure-vec-append-length', 'owner-metadata', 'src/vec.rs',
     '        self.len = Checked::new(needed);\n        other.len = Checked::new(0);',
     '        self.len = Checked::new(needed.wrapping_add(1));\n        other.len = Checked::new(0);',
     'vec::metadata_proofs::closure_append_preserves_the_invariant_of_both_owners'),
    ('closure-vec-append-source-length', 'owner-metadata', 'src/vec.rs',
     '        other.len = Checked::new(0);',
     '        other.len = Checked::new(usize::MAX);',
     'vec::metadata_proofs::closure_append_preserves_the_invariant_of_both_owners'),
    ('closure-vec-exchange-limit-check', 'owner-metadata', 'src/vec.rs',
     '            || self.max_len() != other.max_len()\n',
     '',
     'vec::metadata_proofs::closure_buffer_exchange_preserves_the_invariant_of_both_owners'),
    ('closure-vec-exchange-capacity', 'owner-metadata', 'src/vec.rs',
     '        mem::swap(&mut self.cap, &mut other.cap);\n',
     '',
     'vec::metadata_proofs::closure_buffer_exchange_preserves_the_invariant_of_both_unlimited_owners'),
    ('closure-vec-split-tail-length', 'owner-metadata', 'src/vec.rs',
     '        tail.len = Checked::new(len);',
     '        tail.len = Checked::new(usize::MAX);',
     'vec::metadata_proofs::closure_split_off_preserves_the_invariant_of_both_owners'),
    ('closure-vec-split-head-length', 'owner-metadata', 'src/vec.rs',
     '        self.len = Checked::new(at);',
     '        self.len = Checked::new(usize::MAX);',
     'vec::metadata_proofs::closure_split_off_preserves_the_invariant_of_both_owners'),
    ('closure-vec-clone-length', 'owner-metadata', 'src/vec.rs',
     '        copy.len = Checked::new(0);',
     '        copy.len = Checked::new(1);',
     'vec::metadata_proofs::closure_clone_establishes_the_invariant_of_the_copy'),
    ('closure-vec-extend-within-length', 'owner-metadata', 'src/vec/convenience.rs',
     '                count.get(),\n            );\n        }\n        self.len = Checked::new(needed);',
     '                count.get(),\n            );\n        }\n        self.len = Checked::new(needed.wrapping_add(1));',
     'vec::metadata_proofs::closure_extend_copy_from_within_preserves_the_invariant'),
    ('closure-vec-into-array-length-check', 'owner-metadata', 'src/vec/convenience.rs',
     '        if self.len.get() != N {',
     '        if self.len.get() == N {',
     'vec::metadata_proofs::closure_into_array_preserves_the_invariant_of_a_returned_owner'),
    ('closure-vec-flatten-words', 'owner-metadata', 'src/vec/convenience.rs',
     'Vec::from_raw_parts(ptr.cast(), len, cap, policy, limit)',
     'Vec::from_raw_parts(ptr.cast(), cap, len, policy, limit)',
     'vec::metadata_proofs::closure_flatten_establishes_the_invariant_of_the_element_owner'),
    ('closure-vec-into-iter-length', 'owner-metadata', 'src/vec/ownership.rs',
     '        let back = self.len.get();\n        self.len = Checked::new(0);',
     '        let back = self.len.get();\n        self.len = Checked::new(usize::MAX);',
     'vec::ownership::panic_proofs::closure_into_iter_preserves_the_invariant'),
    ('closure-vec-resize-init-length', 'owner-metadata', 'src/vec.rs',
     '            slot.finish().map_err(InitError::Storage)?;\n            guard.owner.len = next;',
     '            slot.finish().map_err(InitError::Storage)?;\n            guard.owner.len = Checked::new(usize::MAX);',
     'vec::metadata_proofs::closure_resize_with_init_preserves_the_invariant'),
    ('closure-vec-resize-init-reservation', 'owner-metadata', 'src/vec.rs',
     '        self.try_reserve(additional.get())\n            .map_err(InitError::Storage)?;\n        let original = self.len.get();',
     '        self.try_reserve(0)\n            .map_err(InitError::Storage)?;\n        let original = self.len.get();',
     'vec::metadata_proofs::closure_resize_with_init_preserves_the_invariant'),
    ('closure-vec-clone-from-swap', 'owner-metadata', 'src/vec.rs',
     "        mem::swap(self, &mut replacement);\n        Ok(())\n    }\n}\nimpl<'a, T: TryCloneIn<'a>",
     "        Ok(())\n    }\n}\nimpl<'a, T: TryCloneIn<'a>",
     'vec::metadata_proofs::closure_clone_from_replaces_the_whole_owner_under_the_invariant'),
    ('closure-vec-iter-step', 'owner-metadata', 'src/span.rs',
     '        let next = Checked::new(wrapping_add(self.front.get(), 1));\n        self.front = next;',
     '        let next = Checked::new(wrapping_add(self.front.get(), 1));\n        self.front = self.back;',
     'vec::ownership::panic_proofs::closure_iter_steps_preserve_the_pair_invariant'),
    ('closure-vec-iter-clone-length', 'owner-metadata', 'src/vec/ownership.rs',
     '        let back = self.len.get();\n        self.len = Checked::new(0);',
     '        let back = self.len.get();\n        self.len = Checked::new(usize::MAX);',
     'vec::ownership::panic_proofs::closure_iter_clone_establishes_the_pair_invariant_of_the_copy'),
    ('closure-vec-iter-clone-from-swap', 'owner-metadata', 'src/vec/ownership.rs',
     '        mem::swap(self, &mut replacement);\n        Ok(())\n    }\n    fn try_clone(&self)',
     '        Ok(())\n    }\n    fn try_clone(&self)',
     'vec::ownership::panic_proofs::closure_iter_clone_from_replaces_the_whole_value_under_the_pair_invariant'),
    ('closure-vec-iter-default-length', 'owner-metadata', 'src/vec/ownership.rs',
     '        let back = self.len.get();\n        self.len = Checked::new(0);',
     '        let back = self.len.get();\n        self.len = Checked::new(usize::MAX);',
     'vec::ownership::panic_proofs::closure_iter_default_establishes_the_pair_invariant'),
    # Issue #16, Vec and Box local premises: the pair invariant of the iterator
    # with its owner (the pair owner IntoIter of scripts/owner_closure.py).
    ('closure-vec-iter-pair-constructor-span', 'owner-metadata', 'src/vec/ownership.rs',
     '            span: crate::span::Span::full(back),',
     '            span: crate::span::Span::full(usize::MAX),',
     'vec::ownership::panic_proofs::closure_into_iter_preserves_the_invariant'),
    ('closure-vec-iter-pair-step-back', 'owner-metadata', 'src/span.rs',
     '        let next = Checked::new(wrapping_sub(self.back.get(), 1));\n        self.back = next;',
     '        let next = Checked::new(wrapping_sub(self.back.get(), 1));\n        self.back = Checked::new(usize::MAX);',
     'vec::ownership::panic_proofs::closure_iter_steps_preserve_the_pair_invariant'),
    ('closure-vec-resize-capacity', 'vec-layout-growth', 'src/vec.rs',
     'crate::capacity::Capacity::try_new(cap)?;',
     'crate::capacity::Capacity::try_new(cap.wrapping_add(1))?;',
     'vec::growth_proofs::closure_reserve_preserves_the_invariant'),
    ('closure-vec-reserve-exact-needed', 'vec-layout-growth', 'src/vec.rs',
     '            self.cap.get(),\n            needed,\n            self.max_len(),',
     '            self.cap.get(),\n            0,\n            self.max_len(),',
     'vec::growth_proofs::closure_reserve_exact_preserves_the_invariant'),
    ('closure-vec-grow-limit', 'vec-layout-growth', 'src/vec.rs',
     'required_len(self.len.get(), additional, self.max_len())?;\n        self.grow_to(needed, exact)',
     'required_len(self.len.get(), additional, usize::MAX)?;\n        self.grow_to(needed, exact)',
     'vec::growth_proofs::closure_grow_preserves_the_invariant'),
    ('closure-vec-reserve-length-growth', 'vec-layout-growth', 'src/vec.rs',
     '            self.grow_to(needed, false)?;',
     '            let _ = needed;',
     'vec::growth_proofs::closure_reserve_length_preserves_the_invariant'),
    ('closure-vec-push-growth-limit', 'vec-layout-growth', 'src/vec.rs',
     'growth_for_layout(cap.get(), needed, max_len, ',
     'growth_for_layout(cap.get(), needed, usize::MAX, ',
     'vec::growth_proofs::closure_push_preserves_the_invariant'),
    ('closure-vec-shrink-unit-return', 'vec-layout-growth', 'src/vec.rs',
     '        if mem::size_of::<T>() == 0 {\n            return Ok(());\n        }\n        let cap = self.len.get().max(minimum_capacity);',
     '        let cap = self.len.get().max(minimum_capacity);',
     'vec::growth_proofs::closure_shrink_preserves_the_invariant_of_a_unit_owner'),
    ('closure-vec-retain-length', 'vec-compaction', 'src/vec/edit.rs',
     '        g.owner.len = Checked::new(g.state.written());\n        mem::forget(g);\n        Ok(())\n    }\n    pub fn try_retain<E>',
     '        g.owner.len = Checked::new(original.wrapping_add(1));\n        mem::forget(g);\n        Ok(())\n    }\n    pub fn try_retain<E>',
     'vec::edit::panic_proofs::closure_retain_preserves_the_invariant'),
    ('closure-vec-compact-drop-length', 'vec-compaction', 'src/vec/edit.rs',
     '                remaining,\n            );\n        }\n        self.owner.len = Checked::new(self.state.restored_len());',
     '                remaining,\n            );\n        }\n        self.owner.len = Checked::new(usize::MAX);',
     'vec::edit::panic_proofs::closure_retain_preserves_the_invariant'),
    ('closure-vec-dedup-length', 'vec-compaction', 'src/vec/edit.rs',
     '        g.owner.len = Checked::new(g.state.written());\n        mem::forget(g);\n        Ok(())\n    }\n    pub fn dedup_by',
     '        g.owner.len = Checked::new(original.wrapping_add(1));\n        mem::forget(g);\n        Ok(())\n    }\n    pub fn dedup_by',
     'vec::edit::panic_proofs::closure_dedup_preserves_the_invariant'),
    ('closure-vec-drain-tail-length', 'vec-splice-fill', 'src/vec/edit.rs',
     'let tail_len = (self.len - Checked::new(end))',
     'let tail_len = (self.len - Checked::new(start))',
     'vec::edit::panic_proofs::closure_drain_constructor_establishes_the_pair_invariant'),
    ('closure-vec-drain-restored-length', 'vec-splice-fill', 'src/vec/edit.rs',
     '            self.owner.len.get(),\n            self.tail_len,\n        ));',
     '            self.owner.len.get(),\n            self.tail_start,\n        ));',
     'vec::edit::panic_proofs::closure_drain_drop_restores_the_invariant_from_every_pair_state'),
    ('closure-vec-splice-fill-end', 'vec-splice-fill', 'src/vec/edit.rs',
     '                self.drain.tail_start,\n                &mut self.replacement,',
     '                self.drain.owner.cap.get(),\n                &mut self.replacement,',
     'vec::edit::panic_proofs::closure_splice_fill_preserves_the_owner_and_pair_invariants'),
    ('closure-vec-stage-push-reservation', 'vec-splice-fill', 'src/vec/edit.rs',
     '    extra.try_reserve(1)?;\n',
     '',
     'vec::edit::panic_proofs::closure_stage_push_preserves_the_invariant'),
    ('closure-vec-stage-batch-end', 'vec-splice-fill', 'src/vec/edit.rs',
     '    let end = extra.capacity();',
     '    let end = extra.max_len();',
     'vec::edit::panic_proofs::closure_stage_batch_preserves_the_invariant'),
    ('closure-vec-splice-fill-phase', 'vec-splice-fill', 'src/init/collection.rs',
     '        Err(Stop::End) => Ok(false),',
     '        Err(Stop::End) => Ok(true),',
     'vec::edit::panic_proofs::closure_splice_fill_preserves_the_owner_and_pair_invariants'),
    ('closure-vec-move-tail-reservation', 'vec-splice-fill', 'src/vec/edit.rs',
     '        self.drain.owner.try_reserve(required)?;',
     '        self.drain.owner.try_reserve(additional)?;',
     'vec::edit::panic_proofs::closure_move_tail_preserves_the_owner_invariant_and_the_filled_pair'),
    ('closure-vec-stage-excess-length', 'vec-splice-fill', 'src/vec/edit.rs',
     '        self.drain.owner.len = next_len;',
     '        self.drain.owner.len = Checked::new(next_len.get().wrapping_add(1));',
     'vec::edit::panic_proofs::closure_stage_excess_preserves_the_owner_invariant_and_the_filled_pair'),
    ('closure-vec-stage-excess-growth', 'vec-splice-fill', 'src/vec/edit.rs',
     '        if needed > self.drain.owner.cap.get() {',
     '        if false {',
     'vec::edit::panic_proofs::closure_stage_excess_preserves_the_owner_invariant_and_the_filled_pair_unlimited'),
    ('closure-vec-splice-finish-length', 'vec-splice-fill', 'src/vec/edit.rs',
     '        self.drain.owner.len = next;\n        if !self.fill()? {',
     '        self.drain.owner.len = Checked::new(next.get().wrapping_add(1));\n        if !self.fill()? {',
     'vec::edit::panic_proofs::closure_splice_finish_with_a_tail_preserves_the_invariant'),
    ('closure-vec-splice-finish-move', 'vec-splice-fill', 'src/vec/edit.rs',
     '        self.move_tail(additional)?;\n',
     '',
     'vec::edit::panic_proofs::closure_splice_finish_with_a_tail_preserves_the_invariant_unlimited'),
    ('closure-vec-extract-constructor-length', 'vec-extraction', 'src/vec/edit.rs',
     '        self.len = Checked::new(0);\n        Ok(ExtractIf {',
     '        self.len = Checked::new(usize::MAX);\n        Ok(ExtractIf {',
     'vec::edit::panic_proofs::closure_extract_constructor_establishes_the_pair_invariant'),
    ('closure-vec-extract-drop-length', 'vec-extraction', 'src/vec/edit.rs',
     '        self.owner.len = Checked::new(self.state.restored_len());\n    }\n}\n\n#[must_use',
     '        self.owner.len = Checked::new(usize::MAX);\n    }\n}\n\n#[must_use',
     'vec::edit::panic_proofs::closure_extract_drop_restores_the_invariant_from_every_pair_state'),
    ('closure-vec-sized-capacity-count', 'vec-layout-growth', 'src/capacity.rs',
     '        Ok((\n            Self {\n                count: Checked::new(count),',
     '        Ok((\n            Self {\n                count: Checked::new(count.wrapping_add(1)),',
     'vec::growth_proofs::sized::closure_reserve_preserves_the_invariant_of_every_sized_owner'),
    ('closure-vec-sized-reserve-exact-additional', 'vec-layout-growth', 'src/vec.rs',
     '            self.grow(additional, true)?;',
     '            self.grow(additional.wrapping_sub(1), true)?;',
     'vec::growth_proofs::sized::closure_reserve_exact_preserves_the_invariant_of_every_sized_owner'),
    ('closure-vec-sized-grow-limit', 'vec-layout-growth', 'src/vec.rs',
     'required_len(self.len.get(), additional, self.max_len())?;\n        self.grow_to(needed, exact)',
     'required_len(self.len.get(), additional, usize::MAX)?;\n        self.grow_to(needed, exact)',
     'vec::growth_proofs::sized::closure_grow_preserves_the_invariant_of_every_sized_owner'),
    ('closure-vec-sized-reserve-length-growth', 'vec-layout-growth', 'src/vec.rs',
     '            self.grow_to(needed, false)?;',
     '            let _ = needed;',
     'vec::growth_proofs::sized::closure_reserve_length_preserves_the_invariant_of_every_sized_owner'),
    ('closure-vec-sized-shrink-capacity', 'vec-layout-growth', 'src/vec.rs',
     'let cap = self.len.get().max(minimum_capacity);',
     'let cap = self.len.get().min(minimum_capacity);',
     'vec::growth_proofs::sized::closure_shrink_preserves_the_invariant_of_every_sized_owner'),
    ('closure-vec-sized-push-growth-limit', 'vec-layout-growth', 'src/vec.rs',
     'growth_for_layout(cap.get(), needed, max_len, ',
     'growth_for_layout(cap.get(), needed, usize::MAX, ',
     'vec::growth_proofs::sized::closure_push_growth_preserves_the_invariant_of_every_sized_owner'),
    ('closure-vec-sized-constructor-reservation', 'vec-layout-growth', 'src/vec.rs',
     'Self::new_in(policy);\n        result.try_reserve_exact(capacity)?;',
     'Self::new_in(policy);\n        let _ = capacity;',
     'vec::growth_proofs::sized::closure_capacity_constructors_establish_the_invariant_of_every_sized_owner'),
    # Owner decision 8ade2a6, acceptance 1a: the four controls of the InitSlot/Prefix body closure.
    ('slot-write-one-past', 'init-prefix', 'src/init/prefix.rs',
     '    let pointer = unsafe { NonNull::new_unchecked(ptr.as_ptr().add(index)) };',
     '    let pointer = unsafe { NonNull::new_unchecked(ptr.as_ptr().wrapping_add(index).wrapping_add(1)) };',
     'init::prefix::proofs::closure_prefix_initializes_exactly_length_elements_at_every_type'),
    ('slot-finish-without-write', 'init-prefix', 'src/init.rs',
     '        if !self.initialized {\n            return Err(Error::Uninitialized);\n        }\n        self.initialized = false;',
     '        self.initialized = false;',
     'init::proofs::closure_slot_drops_each_written_value_exactly_once'),
    ('slot-drop-unwritten', 'init-prefix', 'src/init.rs',
     '    fn drop(&mut self) {\n        if self.initialized {',
     '    fn drop(&mut self) {\n        if true {',
     'init::proofs::closure_slot_drops_each_written_value_exactly_once'),
    ('slot-prefix-drop-past-state', 'init-prefix', 'src/init/prefix.rs',
     '                self.state.get(),\n            ));',
     '                crate::arithmetic::bounded::wrapping_add(self.state.get(), 1),\n            ));',
     'init::prefix::proofs::cleanup_owns_exactly_the_completed_prefix_and_current_slot'),
    # Owner decision of 2026-12-17, part 2 of the storage::allocate pointer (scripts/fresh_allocation.py).
    ('fresh-allocation-pointer-offset', 'budget', 'src/storage.rs',
     '        r.commit().retain();\n    }\n    Ok(ptr)',
     '        r.commit().retain();\n    }\n    Ok(unsafe { NonNull::new_unchecked(ptr.as_ptr().wrapping_byte_add(1)) })',
     'proofs::allocate_pointer::allocate_returns_the_allocator_result_or_an_aligned_address'),
    ('fresh-allocation-zero-size-unaligned', 'budget', 'src/storage.rs',
     'core::num::NonZeroUsize::new(layout.align())',
     'core::num::NonZeroUsize::new(layout.align().wrapping_add(1))',
     'proofs::allocate_pointer::allocate_returns_the_allocator_result_or_an_aligned_address'),
    ('fresh-allocation-null-accepted', 'budget', 'src/storage.rs',
     '        .ok_or(Error::Allocation {\n            size: layout.size(),\n            align: layout.align(),\n        })?',
     '        .unwrap_or(NonNull::dangling())',
     'proofs::allocate_pointer::allocate_returns_the_allocator_result_or_an_aligned_address'),
    # Issue #16, group A (owner decision of 2026-12-17): the Capacity closure harnesses.
    ('closure-capacity-validated-raw-count', 'vec-layout-growth', 'src/capacity.rs',
     '        Self {\n            count: Checked::new(count),\n            element: PhantomData,\n        }\n    }\n    #[inline]\n    pub(crate) fn get',
     '        Self {\n            count: Checked::new(count.wrapping_add(1)),\n            element: PhantomData,\n        }\n    }\n    #[inline]\n    pub(crate) fn get',
     'vec::growth_proofs::capacity_closure::closure_capacity_constructors_establish_the_invariant'),
    ('closure-capacity-deque-from-vec', 'vec-layout-growth', 'src/deque.rs',
     '            cap: unsafe { Capacity::from_validated_raw(cap) },',
     '            cap: unsafe { Capacity::from_validated_raw(usize::MAX) },',
     'vec::growth_proofs::sized::closure_capacity_from_vec_establishes_the_invariant'),
    # Issue #16, Vec and Box local premises (rule A): a product caller that hands
    # the callee a capacity or words outside the local facts fails the stub.
    ('local-vec-resize-shrink-below-length', 'vec-layout-growth', 'src/vec.rs',
     'let cap = self.len.get().max(minimum_capacity);',
     'let cap = self.len.get().min(minimum_capacity);',
     'vec::growth_proofs::sized::local::closure_resize_callers_establish_the_local_facts'),
    ('local-vec-resize-grow-above-limit', 'vec-layout-growth', 'src/vec.rs',
     'required_len(self.len.get(), additional, self.max_len())?;\n        self.grow_to(needed, exact)',
     'required_len(self.len.get(), additional, usize::MAX)?;\n        self.grow_to(needed, exact)',
     'vec::growth_proofs::sized::local::closure_resize_callers_establish_the_local_facts'),
    ('local-vec-resize-grow-byte-bound', 'vec-layout-growth', 'src/vec.rs',
     '            mem::size_of::<T>(),\n            exact,',
     '            0,\n            exact,',
     'vec::growth_proofs::sized::local::closure_resize_callers_establish_the_local_facts'),
    ('local-vec-push-growth-words', 'vec-layout-growth', 'src/vec.rs',
     '(self.ptr, self.cap, self.len.get(), self.max_len());',
     '(self.ptr, self.cap, self.max_len(), self.len.get());',
     'vec::growth_proofs::sized::local::closure_push_establishes_the_local_facts'),
    ('closure-vec-witness-length', 'clone', 'src/vec.rs',
     '                    source.len(),\n                )\n            };\n            self.len = Checked::new(needed);',
     '                    source.len(),\n                )\n            };\n            self.len = Checked::new(needed.wrapping_add(1));',
     'vec::metadata_proofs::closure_extend_cloned_witness_preserves_the_invariant'),
    ('closure-vec-bounded-resize-step', 'clone', 'src/vec.rs',
     'let next = (guard.owner.len + Checked::new(1))\n                .map_err(|_| InitError::Storage(Error::Capacity))?;',
     'let next = (guard.owner.len + Checked::new(2))\n                .map_err(|_| InitError::Storage(Error::Capacity))?;',
     'vec::metadata_proofs::closure_bounded_extend_cloned_returns_preserve_the_invariant'),
    ('closure-vec-bounded-resize-commit', 'clone', 'src/vec.rs',
     '        mem::forget(guard);\n        Ok(())\n    }\n    pub fn try_resize_with<E>',
     '        Ok(())\n    }\n    pub fn try_resize_with<E>',
     'vec::metadata_proofs::closure_bounded_resize_returns_preserve_the_invariant'),
    ('closure-vec-resize-callers-commit', 'clone', 'src/vec.rs',
     '        mem::forget(guard);\n        Ok(())\n    }\n    pub fn try_resize_with<E>',
     '        Ok(())\n    }\n    pub fn try_resize_with<E>',
     'vec::metadata_proofs::closure_resize_callers_preserve_the_invariant'),
    ('closure-vec-resize-owned-loop-length', 'vec-element-loops', 'src/vec/convenience.rs',
     '            guard.owner.len = next;\n        }\n        let next = match guard.owner.len + Checked::new(1) {',
     '            guard.owner.len = Checked::new(next.get().wrapping_add(1));\n        }\n        let next = match guard.owner.len + Checked::new(1) {',
     'vec::metadata_proofs::closure_resize_owned_preserves_the_invariant'),
    ('closure-vec-resize-owned-last-length', 'vec-element-loops', 'src/vec/convenience.rs',
     '        guard.owner.len = next;\n        mem::forget(guard);',
     '        guard.owner.len = Checked::new(next.get().wrapping_add(1));\n        mem::forget(guard);',
     'vec::metadata_proofs::closure_resize_owned_preserves_the_invariant'),
    ('closure-vec-extend-within-loop-length', 'vec-element-loops', 'src/vec/convenience.rs',
     '            guard.owner.len = next;\n        }\n        mem::forget(guard);',
     '            guard.owner.len = Checked::new(next.get().wrapping_add(1));\n        }\n        mem::forget(guard);',
     'vec::metadata_proofs::closure_extend_from_within_preserves_the_invariant'),
    ('closure-vec-extend-within-reservation', 'vec-element-loops', 'src/vec/convenience.rs',
     '        self.try_reserve(count.get())?;\n        let original = self.len.get();\n        let guard = SuffixGuard {',
     '        self.try_reserve(0)?;\n        let original = self.len.get();\n        let guard = SuffixGuard {',
     'vec::metadata_proofs::closure_extend_from_within_preserves_the_invariant'),
    ('closure-vec-extend-fallible-length', 'vec-element-loops', 'src/vec.rs',
     '                .map_err(|e| InitError::Storage(e.error))?;\n        }\n        mem::forget(guard);',
     '                .map_err(|e| InitError::Storage(e.error))?;\n            guard.owner.len = Checked::new(usize::MAX);\n        }\n        mem::forget(guard);',
     'vec::metadata_proofs::closure_extend_fallible_preserves_the_invariant'),
    ('closure-vec-iterator-constructor-length', 'vec-element-loops', 'src/vec/convenience.rs',
     '        result.try_extend_fallible(iter)?;\n        Ok(result)',
     '        result.try_extend_fallible(iter)?;\n        result.len = Checked::new(usize::MAX);\n        Ok(result)',
     'vec::metadata_proofs::closure_iterator_entry_points_preserve_the_invariant'),
    ('closure-vec-bounded-resize-owned-loop-length', 'clone', 'src/vec/convenience.rs',
     '            guard.owner.len = next;\n        }\n        let next = match guard.owner.len + Checked::new(1) {',
     '            guard.owner.len = Checked::new(next.get().wrapping_add(1));\n        }\n        let next = match guard.owner.len + Checked::new(1) {',
     'vec::metadata_proofs::closure_bounded_resize_owned_returns_preserve_the_invariant'),
    ('closure-vec-bounded-resize-owned-last-length', 'clone', 'src/vec/convenience.rs',
     '        guard.owner.len = next;\n        mem::forget(guard);',
     '        guard.owner.len = Checked::new(next.get().wrapping_add(1));\n        mem::forget(guard);',
     'vec::metadata_proofs::closure_bounded_resize_owned_returns_preserve_the_invariant'),
    ('closure-vec-bounded-extend-within-length', 'clone', 'src/vec/convenience.rs',
     '            guard.owner.len = next;\n        }\n        mem::forget(guard);',
     '            guard.owner.len = Checked::new(next.get().wrapping_add(1));\n        }\n        mem::forget(guard);',
     'vec::metadata_proofs::closure_bounded_extend_from_within_returns_preserve_the_invariant'),
    ('closure-slice-capacity-limit', 'layout', 'src/capacity.rs',
     'logical_capacity(mem::size_of::<T>(), values.len(), limit)',
     'logical_capacity(mem::size_of::<T>(), values.len(), 0)',
     'layout::proofs::closure_slice_capacity_matches_the_slice_layout'),
    ('closure-deque-empty-head', 'deque-closure', 'src/deque.rs',
     '            cap: Capacity::empty(limit.max_len()),\n            head: Checked::new(0),',
     '            cap: Capacity::empty(limit.max_len()),\n            head: Checked::new(1),',
     'deque::proofs::closure::closure_empty_constructors_establish_the_invariant'),
    ('closure-deque-capacity-head', 'deque-closure', 'src/deque.rs',
     '        let mut value = Self::new_in(policy);\n        value.try_reserve_exact(cap)?;\n        Ok(value)',
     '        let mut value = Self::new_in(policy);\n        value.try_reserve_exact(cap)?;\n        value.head = Checked::new(1);\n        Ok(value)',
     'deque::proofs::closure::closure_capacity_constructors_establish_the_invariant'),
    ('closure-deque-reserve-capacity', 'deque-closure', 'src/deque.rs',
     '        let new = if exact {\n            needed\n        } else {',
     '        let new = if exact {\n            sub(needed, 1)\n        } else {',
     'deque::proofs::closure::closure_reserve_preserves_the_invariant'),
    # Issue #16, unit 4 (2026-12-08): the reservation result used as a local fact.
    ('closure-deque-reservation-result', 'deque-closure', 'src/deque.rs',
     '        let new = if exact {\n            needed\n        } else {',
     '        let new = if exact {\n            sub(needed, 1)\n        } else {\n            return Ok(());\n            #[allow(unreachable_code)]',
     'deque::proofs::closure::closure_reservation_establishes_the_local_facts'),
    # Issue #16, unit 4: product defects of the Drain guard.
    ('guard-deque-drain-tail', 'deque-closure', 'src/deque/iter.rs',
     '        let tail = sub(self.len(), end);',
     '        let tail = sub(self.len(), start);',
     'deque::iter::guard_proofs::guard_constructor_establishes_the_invariant'),
    ('guard-deque-next-from-back', 'deque-closure', 'src/deque/iter.rs',
     '        self.span.next().map(|i| {',
     '        self.span.next_back().map(|i| {',
     'deque::iter::guard_proofs::guard_steps_preserve_the_invariant'),
    ('guard-deque-next-back-from-front', 'deque-closure', 'src/deque/iter.rs',
     '        self.span.next_back().map(|i| {',
     '        self.span.next().map(|i| {',
     'deque::iter::guard_proofs::guard_steps_preserve_the_invariant'),
    ('guard-deque-finish-length', 'deque-closure', 'src/deque/iter.rs',
     '                d.owner.len = Checked::new(add(d.start, d.tail));',
     '                d.owner.len = Checked::new(add(d.end, d.tail));',
     'deque::iter::guard_proofs::guard_drop_restores_the_owner_invariant'),
    ('closure-deque-push-back-length', 'deque-closure', 'src/deque.rs',
     '        self.len = Checked::new(add(len, 1));',
     '        self.len = Checked::new(add(len, 2));',
     'deque::proofs::closure::closure_push_preserves_the_invariant'),
    ('closure-deque-pop-back-length', 'deque-closure', 'src/deque.rs',
     '        self.len = Checked::new(last);',
     '        self.len = Checked::new(add(last, 2));',
     'deque::proofs::closure::closure_pop_preserves_the_invariant'),
    ('closure-deque-truncate-length', 'deque-closure', 'src/deque.rs',
     '            self.len = Checked::new(len);\n            return;',
     '            self.len = Checked::new(add(len, 1));\n            return;',
     'deque::proofs::closure::closure_truncate_preserves_the_invariant'),
    ('closure-deque-contiguous-length', 'deque-closure', 'src/deque.rs',
     '        unsafe { slice::from_raw_parts_mut(self.ptr.as_ptr().add(self.head.get()), len) }',
     '        unsafe { slice::from_raw_parts_mut(self.ptr.as_ptr().add(self.head.get()), cap) }',
     'deque::proofs::closure::closure_make_contiguous_preserves_the_invariant'),
    ('closure-deque-shrink-unit-return', 'deque-closure', 'src/deque.rs',
     '        if mem::size_of::<T>() == 0 || new >= self.capacity() {',
     '        if new >= self.capacity() {',
     'deque::proofs::closure::closure_shrink_preserves_the_invariant_of_a_unit_owner'),
    ('closure-deque-insert-length', 'deque-closure', 'src/deque/edit.rs',
     '            self.len = Checked::new(add(self.len(), 1));\n            Ok(&mut *p)',
     '            self.len = Checked::new(add(self.len(), 2));\n            Ok(&mut *p)',
     'deque::proofs::closure::closure_insert_preserves_the_invariant'),
    ('closure-deque-remove-length', 'deque-closure', 'src/deque/edit.rs',
     '        self.len = Checked::new(sub(self.len(), 1));\n        Some(value)',
     '        self.len = Checked::new(sub(self.len(), 2));\n        Some(value)',
     'deque::proofs::closure::closure_remove_preserves_the_invariant'),
    ('closure-deque-rotate-bound', 'deque-closure', 'src/deque/edit.rs',
     '    pub fn rotate_left(&mut self, n: usize) -> Result<(), Error> {\n        if n > self.len() {',
     '    pub fn rotate_left(&mut self, n: usize) -> Result<(), Error> {\n        if n >= self.len() {',
     'deque::proofs::closure::closure_rotate_preserves_the_invariant'),
    ('closure-deque-append-length', 'deque-closure', 'src/deque/edit.rs',
     '        self.len = Checked::new(add(len, more));',
     '        self.len = Checked::new(add(len, add(more, 1)));',
     'deque::proofs::closure::closure_append_preserves_the_invariant_of_both_owners'),
    ('closure-deque-split-off-length', 'deque-closure', 'src/deque/edit.rs',
     '        result.len = Checked::new(count);',
     '        result.len = Checked::new(add(count, 1));',
     'deque::proofs::closure::closure_split_off_preserves_the_invariant_of_both_owners'),
    ('closure-deque-drain-finish-length', 'deque-closure', 'src/deque/iter.rs',
     '                d.owner.len = Checked::new(add(d.start, d.tail));',
     '                d.owner.len = Checked::new(add(d.end, d.tail));',
     'deque::proofs::closure::closure_drain_preserves_the_invariant'),
    ('closure-deque-clone-length', 'deque-closure', 'src/deque/traits.rs',
     '            result.len = Checked::new(self.len());',
     '            result.len = Checked::new(add(self.len(), 1));',
     'deque::proofs::closure::closure_clone_establishes_the_invariant_of_the_copy'),
    ('closure-deque-clone-from-length', 'deque-closure', 'src/deque/traits.rs',
     '            self.len = Checked::new(source.len());',
     '            self.len = Checked::new(add(source.len(), 1));',
     'deque::proofs::closure::closure_clone_from_preserves_the_invariant_of_both_owners'),
    ('closure-deque-extend-copy-length', 'deque-closure', 'src/deque/traits.rs',
     '        self.len = Checked::new(add(len, values.len()));',
     '        self.len = Checked::new(add(len, add(values.len(), 1)));',
     'deque::proofs::closure::closure_extend_copy_preserves_the_invariant'),
    ('closure-deque-resize-length', 'deque-closure', 'src/deque/traits.rs',
     '            self.len = Checked::new(new_len);',
     '            self.len = Checked::new(add(new_len, 1));',
     'deque::proofs::closure::closure_resize_preserves_the_invariant'),
    ('closure-deque-from-vec-head', 'deque-closure', 'src/deque.rs',
     '            head: Checked::new(0),\n            cap: unsafe { Capacity::from_validated_raw(cap) },',
     '            head: Checked::new(1),\n            cap: unsafe { Capacity::from_validated_raw(cap) },',
     'deque::proofs::closure::closure_from_vec_establishes_the_invariant'),
    ('closure-deque-into-vec-length', 'deque-closure', 'src/deque.rs',
     '                owner.len(),\n                owner.capacity(),',
     '                add(owner.len(), 1),\n                owner.capacity(),',
     'deque::proofs::closure::closure_into_vec_establishes_the_vec_invariant'),
    ('closure-deque-adopt-length-check', 'deque-closure', 'src/deque.rs',
     '        if source.len() > limit.max_len() || cap > limit.max_len() {',
     '        if cap > limit.max_len() {',
     'deque::proofs::closure::closure_adopting_constructor_establishes_the_invariant_for_unit_storage'),
    ('closure-deque-retain-length', 'deque-closure', 'src/deque/edit.rs',
     '                self.owner.len = Checked::new(self.state.restored_len());',
     '                self.owner.len = Checked::new(add(self.state.restored_len(), 1));',
     'deque::proofs::closure::loops::closure_retain_preserves_the_invariant'),
    ('closure-deque-sized-capacity', 'deque-closure', 'src/deque.rs',
     '        let new = if exact {\n            needed\n        } else {',
     '        let new = if exact {\n            add(needed, 1)\n        } else {',
     'deque::proofs::closure::sized::closure_capacity_constructors_establish_the_invariant_of_every_sized_owner'),
    # Issue #16, unit 7: the BinaryHeap wrapper and its guards.
    ('closure-heap-clone-length', 'heap-closure', 'src/collections/binary_heap.rs',
     '        self.data.try_clone().map(|data| Self { data })',
     '        self.data.try_clone().map(|mut data| {\n            data.clear();\n            Self { data }\n        })',
     'collections::binary_heap::proofs::closure::closure_constructors_establish_the_invariant'),
    ('closure-heap-pop-length', 'heap-closure', 'src/collections/binary_heap/core.rs',
     '    unsafe { set_len(data, last) };',
     '    unsafe { set_len(data, crate::arithmetic::bounded::wrapping_add(last, 2)) };',
     'collections::binary_heap::proofs::closure::closure_push_pop_preserve_the_invariant'),
    ('closure-heap-peek-hidden-length', 'heap-closure', 'src/collections/binary_heap.rs',
     '            unsafe { core::set_len(&mut self.heap.data, 1) };',
     '            unsafe { core::set_len(&mut self.heap.data, 2) };',
     'collections::binary_heap::proofs::closure::closure_peek_mut_restores_the_length'),
    ('closure-heap-peek-restore-length', 'heap-closure', 'src/collections/binary_heap.rs',
     '            unsafe { core::set_len(&mut self.heap.data, len.get()) };',
     '            unsafe { core::set_len(&mut self.heap.data, crate::arithmetic::bounded::wrapping_sub(len.get(), 1)) };',
     'collections::binary_heap::proofs::closure::closure_peek_mut_restores_the_length'),
    ('closure-heap-peek-pop-restore', 'heap-closure', 'src/collections/binary_heap.rs',
     '            unsafe { core::set_len(&mut this.heap.data, len.get()) };',
     '            unsafe { core::set_len(&mut this.heap.data, 1) };',
     'collections::binary_heap::proofs::closure::closure_peek_mut_restores_the_length'),
    # Issue #16, group B: product defects of the PeekMut and heap Drain guards.
    ('guard-heap-peek-construct', 'heap-closure', 'src/collections/binary_heap.rs',
     '                original_len: None,',
     '                original_len: NonZeroUsize::new(2),',
     'collections::binary_heap::proofs::peek_guard::peek_constructor_establishes_the_invariant'),
    ('guard-heap-peek-hidden-length', 'heap-closure', 'src/collections/binary_heap.rs',
     '            unsafe { core::set_len(&mut self.heap.data, 1) };',
     '            unsafe { core::set_len(&mut self.heap.data, 2) };',
     'collections::binary_heap::proofs::peek_guard::peek_steps_preserve_the_invariant'),
    ('guard-heap-peek-restore-length', 'heap-closure', 'src/collections/binary_heap.rs',
     '            unsafe { core::set_len(&mut self.heap.data, len.get()) };',
     '            unsafe { core::set_len(&mut self.heap.data, crate::arithmetic::bounded::wrapping_sub(len.get(), 1)) };',
     'collections::binary_heap::proofs::peek_guard::peek_end_restores_the_owner_invariant'),
    ('guard-heap-drain-span', 'heap-closure', 'src/collections/binary_heap/iter.rs',
     '        let span = Span::full(heap.len());',
     '        let span = Span::full(heap.capacity().wrapping_add(1));',
     'collections::binary_heap::iter::drain_guard_proofs::drain_constructor_establishes_the_invariant'),
    ('guard-heap-drain-next-from-back', 'heap-closure', 'src/collections/binary_heap/iter.rs',
     '        self.span.next().map(|index| {',
     '        self.span.next_back().map(|index| {',
     'collections::binary_heap::iter::drain_guard_proofs::drain_steps_preserve_the_invariant'),
    ('guard-heap-drain-drop-length', 'heap-closure', 'src/collections/binary_heap/iter.rs',
     '        self.span.clear();\n',
     '        self.span.clear();\n        unsafe { super::core::set_len(&mut self.heap.data, len) };\n',
     'collections::binary_heap::iter::drain_guard_proofs::drain_drop_restores_the_owner_invariant'),
    ('closure-heap-drain-length', 'heap-closure', 'src/collections/binary_heap/iter.rs',
     '        unsafe { super::core::set_len(&mut heap.data, 0) };',
     '        unsafe { super::core::set_len(&mut heap.data, 1) };',
     'collections::binary_heap::proofs::closure::closure_drain_retires_the_length'),
    ('closure-heap-local-push-empty', 'heap-closure', 'src/collections/binary_heap.rs',
     '        self.data.try_push(value)?;\n',
     '        self.data.try_push(value)?;\n        self.data.clear();\n',
     'collections::binary_heap::proofs::closure::local::closure_push_establishes_its_local_fact'),
    ('closure-heap-local-pop-guard', 'heap-closure', 'src/collections/binary_heap.rs',
     '    pub fn pop(&mut self) -> Option<T> {\n        if self.is_empty() {',
     '    pub fn pop(&mut self) -> Option<T> {\n        if false {',
     'collections::binary_heap::proofs::closure::local::closure_pop_establishes_its_local_fact'),
    ('closure-heap-local-peek-drop-end', 'heap-closure', 'src/collections/binary_heap.rs',
     '            unsafe { core::sift_down(self.heap.data.as_mut_slice(), 0, len.get()) };',
     '            unsafe { core::sift_down(self.heap.data.as_mut_slice(), 0, crate::arithmetic::bounded::wrapping_add(len.get(), 1)) };',
     'collections::binary_heap::proofs::closure::local::closure_peek_drop_establishes_its_local_facts'),
    # Issue #16, unit 8: the ScratchBuf wrapper.
    ('closure-scratchbuf-limit', 'scratch-closure', 'src/scratch/owned.rs',
     '            values: Vec::try_with_capacity_and_limit_in(capacity, limit, policy)?,',
     '            values: Vec::try_with_capacity_and_limit_in(capacity, capacity, policy)?,',
     'scratch::proofs::closure::closure_constructors_establish_the_invariant'),
    ('closure-scratchbuf-clone-length', 'scratch-closure', 'src/scratch/owned.rs',
     '        let mut result = Self { values };\n        result.try_extend_cloned(self.as_slice())?;',
     '        let mut result = Self { values };\n        let _ = &mut result;',
     'scratch::proofs::closure::closure_from_vec_and_copies_establish_the_invariant'),
    ('closure-scratchbuf-clone-in-length', 'scratch-closure', 'src/scratch/owned.rs',
     '            .try_resize_with_init(self.len(), |index, slot| {',
     '            .try_resize_with_init(crate::arithmetic::bounded::wrapping_sub(self.len(), self.len()), |index, slot| {',
     'scratch::proofs::closure::closure_from_vec_and_copies_establish_the_invariant'),
    ('closure-scratch-new-length', 'scratch-closure', 'src/scratch.rs',
     '            storage,\n            len: Checked::new(0),',
     '            storage,\n            len: Checked::new(1),',
     'scratch::proofs::closure::borrowed::closure_constructor_establishes_the_invariant'),
    ('closure-scratch-push-length', 'scratch-closure', 'src/scratch.rs',
     '        self.len = Checked::new(end);\n        Ok(place.write(value))',
     '        self.len = Checked::new(crate::arithmetic::bounded::wrapping_add(end, 1));\n        Ok(place.write(value))',
     'scratch::proofs::closure::borrowed::closure_push_preserves_the_invariant'),
    ('closure-scratch-pop-length', 'scratch-closure', 'src/scratch.rs',
     '        self.len = Checked::new(index);',
     '        self.len = Checked::new(crate::arithmetic::bounded::wrapping_add(index, 2));',
     'scratch::proofs::closure::borrowed::closure_pop_preserves_the_invariant'),
    ('closure-scratch-truncate-guard', 'scratch-closure', 'src/scratch.rs',
     '        if len >= old {\n            return;\n        }',
     '        if len == old {\n            return;\n        }',
     'scratch::proofs::closure::borrowed::closure_truncate_preserves_the_invariant'),
    ('closure-scratch-copy-length', 'scratch-closure', 'src/scratch.rs',
     '        }\n        self.len = Checked::new(end);\n    }',
     '        }\n        self.len = Checked::new(crate::arithmetic::bounded::wrapping_add(end, 1));\n    }',
     'scratch::proofs::closure::borrowed::closure_extend_copy_preserves_the_invariant'),
    ('closure-scratch-resize-length', 'scratch-closure', 'src/scratch.rs',
     '            self.len = Checked::new(new_len);',
     '            self.len = Checked::new(crate::arithmetic::bounded::wrapping_add(new_len, 1));',
     'scratch::proofs::closure::borrowed::closure_resize_preserves_the_invariant'),
    # Issue #16, unit 7 (rule B): the pointer/capacity pairing in the closure.
    ('closure-vec-empty-pairing', 'owner-metadata', 'src/vec.rs',
     '            ptr: NonNull::dangling(),\n            len: Checked::new(0),\n            cap: crate::capacity::Capacity::empty(limit.max_len()),',
     '            ptr: unsafe { NonNull::new_unchecked(NonNull::<T>::dangling().as_ptr().wrapping_byte_add(8)) },\n            len: Checked::new(0),\n            cap: crate::capacity::Capacity::empty(limit.max_len()),',
     'vec::metadata_proofs::closure_empty_constructors_establish_the_invariant'),
    ('closure-vec-sized-grow-pairing', 'vec-layout-growth', 'src/vec.rs',
     '        self.ptr = ptr.cast();\n        self.cap = capacity;\n        Ok(())',
     '        let _ = ptr;\n        self.cap = capacity;\n        Ok(())',
     'vec::growth_proofs::sized::closure_reserve_preserves_the_invariant_of_every_sized_owner'),
    ('closure-deque-sized-grow-pairing', 'deque-closure', 'src/deque.rs',
     '        self.ptr = ptr;\n        self.cap = cap;\n        Ok(())',
     '        let _ = ptr;\n        self.cap = cap;\n        Ok(())',
     'deque::proofs::closure::sized::closure_capacity_constructors_establish_the_invariant_of_every_sized_owner'),
]
CONTROLS_HARNESS = {name: harness for name, _group, _file, _old, _new, harness in CONTROLS}
# Only negative controls use these small concrete counterexamples. Positive
# arithmetic proofs still cover every bit pattern of all twelve integer types.
WITNESSES = {
    'vec-extraction-source': '{ let Ok(mut v)=crate::vec::Vec::<u8>::try_with_capacity(3) else{return;};\nassert!(v.try_extend_copy(&[1,2,3]).is_ok());\nlet mut it=v.try_extract_if(..,|value|{*value=value.wrapping_add(17);Ok::<_,()>(*value&1==0)}).unwrap();\nassert_eq!(it.next(),Some(Ok(18)));assert_eq!(it.next(),Some(Ok(20)));assert!(it.next().is_none());drop(it);\nv.as_slice()==&[19] }',
    'vec-extraction-retirement': '{ let Ok(mut v)=crate::vec::Vec::<u8>::try_with_capacity(3) else{return;};\nassert!(v.try_extend_copy(&[1,2,3]).is_ok());\nlet mut it=v.try_extract_if(..,|value|{*value=value.wrapping_add(17);Ok::<_,()>(*value&1==0)}).unwrap();\nassert_eq!(it.next(),Some(Ok(18)));assert_eq!(it.next(),Some(Ok(20)));assert!(it.next().is_none());drop(it);\nv.as_slice()==&[19] }',
    'vec-extraction-error-stop': '{ let Ok(mut v)=crate::vec::Vec::<u8>::try_with_capacity(3) else{return;};\nassert!(v.try_extend_copy(&[1,2,3]).is_ok());\nlet mut it=v.try_extract_if(..,|value| if *value==1 {Err(())}else{Ok(true)}).unwrap();\nassert_eq!(it.next(),Some(Err(())));it.next().is_none() }',
    'vec-retain-source': '{ let Ok(mut v) = crate::vec::Vec::<u8>::try_with_capacity(3) else { return; };\nassert!(v.try_extend_copy(&[1,2,3]).is_ok());\nassert!(v.try_retain_mut(|value| { *value = value.wrapping_add(17); Ok::<_,()>(*value & 1 == 0) }).is_ok());\nv.as_slice() == &[18,20] }',
    'vec-retain-retirement': '{ let Ok(mut v) = crate::vec::Vec::<u8>::try_with_capacity(3) else { return; };\nassert!(v.try_extend_copy(&[1,2,3]).is_ok());\nassert!(v.try_retain_mut(|value| { *value = value.wrapping_add(17); Ok::<_,()>(*value & 1 == 0) }).is_ok());\nv.as_slice() == &[18,20] }',
    'vec-dedup-decision': '{ let Ok(mut v) = crate::vec::Vec::<u8>::try_with_capacity(3) else { return; };\nassert!(v.try_extend_copy(&[1,1,2]).is_ok());\nassert!(v.try_dedup_by(|a,b| Ok::<_,()>(*a == *b)).is_ok());\nv.as_slice() == &[1,2] }',
    'arithmetic-wrapped-add': '7u8.wrap_add(9) == 16',
    'arithmetic-wrapped-sub': '9u8.wrap_sub(7) == 2',
    'arithmetic-wrapped-mul': '6u8.wrap_mul(7) == 42',
    'arithmetic-div-zero': '0u8.try_div(0) == Err(crate::DivisionError::DivisionByZero)',
    'arithmetic-rem-zero': '0u8.try_rem(0) == Err(crate::DivisionError::DivisionByZero)',
    'arithmetic-checked-forward': '(crate::Checked::new(2u8) + crate::Checked::new(3u8)).map(crate::Checked::get) == Ok(5u8)',
}


def kani(root, out, harnesses, *, failure=False, target=None, solver='cadical', loop_contracts=True, object_bits=10, cfgs=(), stubbing=False):
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.pop('RUSTFLAGS', None)
    flags = ['--cfg jzap_loop_contracts'] if loop_contracts else []
    if any(not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name) for name in cfgs):
        raise ValueError('Invalid verification cfg')
    flags += ['--cfg '+name for name in cfgs]
    if flags:
        env['RUSTFLAGS'] = ' '.join(flags)
    if solver == 'z3':
        # Scalar division/remainder use the same bundled SMT backend as the
        # original arithmetic campaign. Kani locates z3 through PATH.
        env['PATH'] = str(Path(shutil.which(executable())).resolve().parent) + os.pathsep + env['PATH']
    env.pop('CARGO_ENCODED_RUSTFLAGS', None)
    if target:
        env['CARGO_TARGET_DIR'] = str(target)
    command = ['cargo', 'kani', '--lib', '--exact', '--solver', solver]
    if loop_contracts:
        command += ['-Z', 'loop-contracts']
    if stubbing:
        command += ['-Z', 'stubbing']
    for name in harnesses:
        command += ['--harness', name]
    # Match the established whole-memory campaign's CBMC backend settings.
    # Object bits encode object identity, not the usize input or loop range.
    command += ['-Z', 'unstable-options', '--cbmc-args', '--object-bits', str(object_bits)]
    with (out / 'kani.log').open('w') as log:
        result = subprocess.run(command, cwd=root, env=env, stdout=log, stderr=log)
    log = (out / 'kani.log').read_text()
    total = len(harnesses)
    expected = f'Complete - {0 if failure else total} successfully verified harnesses, {total if failure else 0} failures, {total} total.'
    if expected not in log or (result.returncode != 0) != failure:
        raise RuntimeError('Unexpected actual-Rust result; see ' + str(out / 'kani.log'))
    if failure and not re.search(r'- Status: FAILURE', log):
        raise RuntimeError('Negative control did not reach a solver failure')
    return dict(command=command, exit_code=result.returncode, harnesses=harnesses,
                solver_counterexample=failure, log=str(out / 'kani.log'))


def verify(groups, out, mutations=False):
    if not __debug__:
        raise RuntimeError('Verification requires Python assertions; remove -O/PYTHONOPTIMIZE')
    if not groups or len(groups) != len(set(groups)) or any(name not in GROUPS for name in groups):
        raise ValueError('Choose distinct registered direct-source groups')
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    lock = (out / '.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    (out / 'summary.json').unlink(missing_ok=True)
    paths = sorted((ROOT / 'src').rglob('*.rs'))
    paths += sorted((ROOT / 'tools/direct-verus').glob('*.rs'))
    # The B-tree adapters are composed behind the storage kernel.
    paths += [ROOT / 'tools/memory-proof' / name for name in ('core-contracts.verus.rs', 'pointer-checks.verus.rs', 'extent.verus.rs', 'storage.verus.rs')]
    paths += [ROOT / 'Cargo.toml', ROOT / 'Cargo.lock']
    paths += sorted((ROOT / 'scripts').glob('*.py'))
    paths += [ROOT / 'tools/panic-audit' / p for p in
              ('Cargo.toml', 'Cargo.lock', 'src/bin/state_sites.rs')]
    fingerprint = lambda: hashlib.sha256(b''.join(
        str(p.relative_to(ROOT)).encode() + b'\0' + p.read_bytes() for p in paths)).hexdigest()
    before = fingerprint()
    results, controls = [], []
    for name in groups:
        group = GROUPS[name]
        row = dict(group=name, scope=group['scope'], kind='direct-product-source')
        if group.get('script'):
            output = out / name / 'verus'
            command = ['python3', 'scripts/' + group['script'], '--output', str(output)]
            subprocess.run(command, cwd=ROOT, check=True)
            row['direct_state'] = json.loads((output / 'summary.json').read_text())
            if not (row['direct_state']['status'] == 'pass' and row['direct_state']['source_unchanged']):
                raise RuntimeError('Missing original state proof result')
            if not (row['direct_state']['controls_run'] and len(row['direct_state']['controls']) == 11
                    and all(c['detected'] for c in row['direct_state']['controls'])):
                raise RuntimeError('Missing actual state or word-domain negative controls')
            if len(row['direct_state']['domain_controls']) != 5 or not all(
                    c['detected'] and c['compiled'] for c in row['direct_state']['domain_controls']):
                raise RuntimeError('Missing compiled state scope controls')
        if group.get('verus'):
            row['verus'] = verus(out=out / name / 'verus', targets=group['verus'], mutations=mutations)
        row['kani'] = kani(ROOT, out / name, group['harnesses'], **options(name))
        row['kani_extra'] = [kani(ROOT, out / name / ('extra-' + str(index)), extra['harnesses'],
                                  **options(name, extra['harnesses'][0]))
                             for index, extra in enumerate(EXTRA.get(name, ()))]
        results.append(row)
        print(name + ': PASS (original Rust)', flush=True)
    if mutations:
        for name, group, file, old, new, harness in CONTROLS:
            if group not in groups:
                continue
            with tempfile.TemporaryDirectory(prefix='jzap-original-source-') as temporary:
                work = Path(temporary)
                for folder in ('src', 'examples'):
                    shutil.copytree(ROOT / folder, work / folder)
                for file_name in ('Cargo.toml', 'Cargo.lock'):
                    shutil.copy(ROOT / file_name, work / file_name)
                path = work / file
                text = path.read_text()
                if text.count(old) != 1:
                    raise RuntimeError('Mutation anchor requires review: ' + name)
                path.write_text(text.replace(old, new))
                if name in WITNESSES:
                    driver = work / 'src/lib.rs'
                    with driver.open('a') as source:
                        source.write('\n#[cfg(kani)] #[kani::proof] #[kani::unwind(14)]\nfn source_mutation_control() {\n'
                                     'use crate::{TryArithmetic, WrappingArithmetic};\n'
                                     'assert!(' + WITNESSES[name] + ');\n}\n')
                    harness = 'source_mutation_control'
                result = kani(work, out / name, [harness], failure=True,
                              target=ROOT / 'target/verification/direct-source-mutants',
                              **options(group, None if name in WITNESSES else CONTROLS_HARNESS[name]))
                controls.append(dict(name=name, group=group, file=file, detected=True,
                                     method='actual Rust solver counterexample',
                                     witness=WITNESSES.get(name), result=result))
                print(name + ': detected', flush=True)
    if fingerprint() != before:
        raise RuntimeError('Direct verification inputs changed during execution')
    report = dict(status='pass', kind='direct-product-source', source_sha256=before,
                  source_unchanged=True, groups=results, controls=controls, mutations_run=mutations)
    (out / 'summary.json').write_text(json.dumps(report, indent=2) + '\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--group', choices=GROUPS, action='append')
    parser.add_argument('--mutations', action='store_true')
    parser.add_argument('--output', type=Path, default=ROOT / 'target/verification/direct-source')
    args = parser.parse_args()
    verify(list(dict.fromkeys(args.group or GROUPS)), args.output, args.mutations)
    print(args.output / 'summary.json')


if __name__ == '__main__':
    main()
