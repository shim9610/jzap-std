#!/usr/bin/env python3
"""Mapping of the stated B-tree rows to kernels, maintained callers and model theorems.

Issue #16 unit 3, owner decision of 2026-12-09 ("the B-tree rule text", second
version): before any row moves, each of the 221 stated rows is mapped to the
node kernels its function calls, the maintained caller that holds its
premise, and the model theorem that proves that premise from the whole-tree
invariant, and each is marked with what is still missing. This file grants no
basis; it is the input of the per-row checker that is still to be built.

The rows come from `btree_bindings.check()` (225 bindings, 4 already
`no-premise`). They are mapped per contract; `FUNCTIONS` lists, per contract,
the (file, function, type) groups of its rows, and `check()` refuses a
mapping that misses a stated row or names one that is not bound.

Status of a contract (`status`):

- `candidate`: every condition of `local-induction@projection` is met except
  the per-row checker itself (and the pins it lists under `pins_needed`);
- `needs-map-word`: the premise names a word of the map (`height <
  usize::BITS`, a length, `remaining > 0`, a recount limit), which needs item 5;
- `needs-model`: no model operation or theorem yet for the operation the row
  belongs to (listed under `missing`);
- `needs-local-step`: a kernel the function calls has no Kani local step yet;
- `needs-callers`: a primitive whose rows can move only when every product
  caller is covered (condition 6), and some are not;
- `needs-projection`: a body the premise depends on is not a projected body;
  projecting it is a new reviewed projection, a new trust item for the owner.

Each contract also lists, under `theorem`, the theorems of the verified model
that cover a part of its premise, and under `blockers` what is still needed:
`projection` (new reviewed projections), `local_step` (Kani local steps not
built) and `model` (models, or node-level model-theorem uses beyond the map
words root/height/len, that do not exist). `missing` is the flat list of the
blockers; a contract with any blocker does not move. `map_words` marks a
premise that also names a map word (it needs the closed map-word closure).
`entries` names private `unsafe fn`s whose premise the contract's theorems give at
every call: the checker scans every call of each and requires it inside a pinned body.
- `auto-trait`: an `unsafe impl Send/Sync` row; its premise is not a tree word
  and it follows the separate owner direction of 2026-12-08 on `Send`/`Sync`.
A contract can carry more than one blocker; `status` names the first.
"""
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

COVERED_KERNELS = {  # Kani local step, exhaustive (E) or sampled for the internal forms (S)
    'insert': 'E', 'split': 'E', 'set_child (root link)': 'E',
    'merge': 'E leaf / S internal', 'steal_left': 'E leaf / S internal', 'steal_right': 'E leaf / S internal',
}
MODEL = {  # operation -> theorems in tools/direct-verus/btree-tree-model.rs
    'insert path': ['ins_keeps_valid', 'insert_root_keeps_valid', 'insert_premises_hold', 'fit_changes_one_leaf'],
    'packed push': ['push_keeps_loose', 'push_root_keeps_loose', 'pillar_is_loose'],
    'merge': ['merge_keeps_loose', 'merge_refines'],
    'steals': ['steal_left_keeps_loose', 'steal_right_keeps_loose', 'steal_left_refines', 'steal_right_refines'],
}
# Theorems verified in the pinned model (`btree_local.py --verus`), by operation.
INSERT = 'insert_refines, insert_premises_hold, ins_keeps_valid, insert_root_keeps_valid'
REMOVAL = 'rem_props, fix_step, joined_valid, low_floor_is_valid, merge_pairs, steal_left_pairs, steal_right_pairs'
SPLIT_OFF = 'msplit_props, shrink_all_props, border_props, split_off_words'
PACKED = 'push_keeps_loose, push_root_keeps_loose, pillar_is_loose, push_keeps_packed, push_root_keeps_packed'
SEARCH_THEOREMS = 'searched_insert_premises, search_paths_ok, scan_props'
REMOVE_AT = 'remove_at (removal group)'
LEAF_LABEL = 'reviewed step (not solver-proved): bulk_push keeps leaf at the last leaf of the push model'
REMOVAL_PATHS = 'removal_valid, pred_path_ok, first_path_ok, last_path_ok'
PACKED_BORDER = 'packed_construction_valid, fix_packed_valid, psteals_props'
SPLIT_PATH = 'split_path_ok, lscan_props'
ITER = ('extract_step, extract_start, range_start, remove_at_live, rem_live, rem_paths, names_pair_ok, next_ok, '
        'prev_ok, bounds_ok, linked_inj')
ITER_LABEL = ('iterator model: tracked and stepped cursors stay pairs of the tree (index, height, address), not the '
              'same pair; distinct addresses from the parent links of the node condition (reviewed projection)')
RANK = ('own_start, own_front, own_back, own_inv_step, own_skip, own_last, bor_new, bor_from_owned, bor_step, '
        'bor_inv_step, bor_any_step, bor_interval, bor_empty, enames_unique, climb_front, climb_back, down_rank, '
        'prank_in, contains, next_ok, prev_ok, range_start, extract_step, linked_inj')
# Cursor literals (coordinator acceptance of 2026-12-18): the State literals store cursors that
# first_cursor, last_cursor, lower or upper produced, a copy, the peek of fmt, or none; the map
# literals store the words of a map without a root.
LITERALS = ('cur_words, ends_ok, own_start, bounds_ok, range_start, extract_start, bor_from_owned, '
            'state_empty_ok, state_copy_ok, peek_ok, empty_map_words, forgotten_map_words')
LITERAL_LABEL = ('literal model: each stored cursor names a pair of the valid tree (index below the node '
                 'count, height at most the tree height); the height word itself is bounded by the map-word '
                 'closure')
INTERVAL = 'range_start, bounds_ok, ends_ok, linked_inj, interval_words, bor_interval'
INTERVAL_LABEL = ('range model: each endpoint of range_state names a pair of the valid tree (index below a count '
                  'of at most 11); interval reads the child next to an internal pair, which exists')
VIEW = 'root_view_ok, view_count_ok, view_child_ok'
RETIRE = ('retire_front, retire_back, retire_last, walk_height, own_start, own_front, own_back, own_inv_step, '
          'own_last, next_ok, prev_ok, climb_front, climb_back, contains, enames_unique, linked_inj')
RETIRE_LABEL = ('retire model (part K): a ghost set of retired paths stays outside the live ranks; each step reads and '
                'retires only nodes that meet the live ranks before it (none read after its retirement, none retired '
                'twice), and the walk passes each node its own height (layout kind); the ledger side of '
                'deallocate/recycle and the needs_drop branch of drop_next stay stated')
RETIRE_ENTRIES = ['advance_owned', 'take_state', 'take_with']
DESTROY = 'node_shape, guard_start, drain_child, drain_child_after, drain_pair, cleanup_free'
DESTROY_LABEL = ('destruction model (part L): a NodeGuard owns exactly the pairs below `pairs` and the children '
                 'below `children` of its node (a whole node from destroy, a partial one from the error return '
                 'of clone_node); drain destroys each owned child (a complete subtree one level down) and drops '
                 'each owned pair once, recording each decrement before the call; Cleanup frees the node after '
                 'its last pair and child; no double free, no owning past the prefix; the ledger/policy side '
                 'of free stays stated')
LANG_UNWIND = ('+lang-unwind (owner decision of 2026-12-21): trusted Rust language unwind and ownership rule, not '
               'solver-proved and not on the fixed trust-boundary list: a K/V Drop (or clone closure) that '
               'unwinds has consumed only its own item; the tree is exclusively owned by the destroying code, so '
               'safe user code cannot reach it; a second panic during unwinding aborts. User unsafe code that '
               'reaches the tree through raw pointers is outside it (public unsafe caller promise)')
DESTROY_ENTRIES = ['destroy', 'drain', 'NodeGuard {']
DESCEND_ENTRIES = ['Cursor::first', 'Cursor::last', 'Self::first', 'Self::last', 'Self::edge']
SEARCH_LABEL = ('search model: each node the search, a bound or a parent walk reads is a node of the valid tree on a '
                'path (count <= 11, edge index <= count); a parent link is the edge one level up (linked)')
INSERT_CURSOR_LABEL = ('insert-cursor model: the cursor commit_fit / commit_insert return names the leaf piece that '
                       'holds the inserted pair, at a leaf path of the tree after every split (part J); the leaf '
                       'address by the reviewed projection of the node condition (linked)')
BYTES_LABEL = ('bytes model: allocated_bytes is called only from pinned bodies (try_append with the source root '
               'and height, and itself with child i <= count at height - 1); each call names a node of the valid '
               'source tree at the height left below it, read with the view model (root_view_ok, view_count_ok, '
               'view_child_ok); the map words by the map-word closure')
VIEW_LABEL = ('view model: root_view and NodeView::child are the only builders of a NodeView; each names a node of '
              'the borrowed valid tree at the height left below it; the map height word is bounded by the '
              'map-word closure')
RANK_LABEL = ('rank model: iterator edges stand at in-order ranks of the tree; the exact remaining count is the '
              'rank distance, and every node a take or advance reads meets the remaining ranks (as_iter of a '
              'partially consumed IntoIter included); node addresses and parent links by the reviewed projection '
              'of the node condition (linked); not covered: drop_pair after advance_owned in the needs_drop branch '
              'of drop_next, and retiring each node once (btree_forest_branch)')
ROW_LEVEL = 'node-level use of a model theorem at loop positions outside the projected bodies (beyond root/height/len)'


def row(status, kernels=(), theorem=None, callers=(), projection=(), local_step=(), model=(), map_words=False,
        caller=None, pins_needed=(), labels=(), view_builders=False, iter_states=False, entries=()):
    """One contract. `projection`: new reviewed projections (each a new trust item, owner);
    `local_step`: Kani local steps not built; `model`: models or theorem uses that do not exist."""
    blockers = dict(projection=list(projection), local_step=list(local_step), model=list(model))
    return dict(status=status, kernels=list(kernels), caller=caller, theorem=theorem, callers=list(callers),
                pins_needed=list(pins_needed), blockers=blockers, map_words=map_words, labels=list(labels),
                view_builders=view_builders, iter_states=iter_states, entries=list(entries),
                missing=[f'{kind}: {item}' for kind, items in (('new projection', projection),
                                                               ('local step', local_step), ('model', model))
                         for item in items])


PRIMITIVES = ('btree_count_index', 'btree_pair_address_index', 'btree_edge_address_index', 'btree_edge_index',
              'btree_pairs_index', 'btree_edges_index', 'btree_replace_index', 'btree_pair_index',
              'btree_fix_caller', 'btree_closed_node_count', 'btree_layout_slot')
LOOPS = ('btree_descend_caller', 'btree_found_slot_caller', 'btree_search_node_caller', 'btree_replace_key_caller',
         'btree_cursor_step_caller', 'btree_state_take_caller', 'btree_retire_chain_caller',
         'btree_borrow_remaining_caller', 'btree_borrow_take_caller', 'btree_bound_caller', 'btree_ordered_caller',
         'btree_count_caller', 'btree_cursor')
MAP = {
    # node.rs kernels
    'btree_actual_insert': row('candidate', ['insert'], 'insert_refines; insert_premises_hold, '
                               'fit_changes_one_leaf, push_keeps_loose, push_keeps_packed, first_pair_is_packed, '
                               + SEARCH_THEOREMS, ['commit_fit', 'commit_insert', 'bulk_push'],
                               labels=[LEAF_LABEL]),
    'btree_actual_split': row('candidate', ['split'], 'split_refines; insert_premises_hold', ['commit_insert']),
    'btree_actual_merge': row('candidate', ['merge'], 'merge_refines, merge_keeps_loose, ' + REMOVAL + ', '
                              + SPLIT_OFF + ', ' + REMOVAL_PATHS + ', ' + ITER,
                              ['remove_at', 'fix_border', 'fix_packed_border'], labels=[ITER_LABEL]),
    'btree_actual_steal_left': row('candidate', ['steal_left'], 'steal_left_refines, steal_left_keeps_loose, '
                                   + REMOVAL + ', ' + SPLIT_OFF + ', ' + REMOVAL_PATHS + ', ' + PACKED_BORDER + ', '
                                   + ITER, ['remove_at', 'fix_border', 'fix_packed_border'], labels=[ITER_LABEL]),
    'btree_actual_steal_right': row('candidate', ['steal_right'], 'steal_right_refines, '
                                    'steal_right_keeps_loose, ' + REMOVAL + ', ' + SPLIT_OFF + ', ' + REMOVAL_PATHS
                                    + ', ' + ITER, ['remove_at', 'fix_border'], labels=[ITER_LABEL]),
    'btree_actual_move_suffix': row('candidate', ['move_suffix'], 'move_suffix_refines, msplit_is_move_suffix, '
                                    + SPLIT_PATH + ', ' + SPLIT_OFF, ['try_split_off']),
    'btree_actual_remove_leaf': row('candidate', ['remove_leaf'], 'remove_leaf_refines, '
                                    'rem_leaf_is_remove_leaf, ' + REMOVAL + ', ' + REMOVAL_PATHS + ', ' + ITER,
                                    ['remove_at'], labels=[ITER_LABEL]),
    'btree_actual_leaf_edge': row('candidate', [], RANK, callers=['BorrowState'], map_words=True,
                                  labels=[RANK_LABEL], iter_states=True),
    'btree_actual_drop_skip': row('candidate', [], RANK, callers=['IntoIter::drop_next'], map_words=True,
                                  iter_states=True,
                                  labels=[RANK_LABEL, 'held back (coordinator, 2026-12-18): the needs_drop block '
                                          'of drop_next; drop_pair on a possibly deferred node is not modelled '
                                          '(btree_rowcheck.UNMODELLED)']),
    # node.rs primitives: every caller must be covered (condition 6)
    **{name: row('needs-callers', callers=['the node kernels and every function that calls the primitive'],
                 projection=['every product caller of the primitive that is not projected (remove_at, '
                             'fix_packed_border, the bulk entry points, the iterators, the views)'],
                 model=['iterator, range, view, clone (node level) and destruction models'])
       for name in PRIMITIVES},
    # Group C (owner decision of 2026-12-21): the free calls (btree_map.rs 394, node.rs 458 and 522)
    # carry the ledger/policy side of free (stays stated, condition (d)); the ValueDrop row
    # (node.rs 484) lies in drop_pair, which iter.rs:973 also calls (held, not modelled).
    'btree_cleanup_prefix': row('needs-model', callers=['NodeGuard', 'Spares', 'InsertPlan'],
                                model=['free callers 394, 458, 522: ledger/policy side of free (owner decision '
                                       '2026-12-21, condition (d))',
                                       'ValueDrop 484: drop_pair is also called from iter.rs:973, held as not '
                                       'modelled (drop_pair on a possibly deferred node)']),
    'btree_drain_caller': row('candidate', [], DESTROY, caller='btree_drain_caller', callers=['NodeGuard::drain'],
                              labels=[DESTROY_LABEL, LANG_UNWIND], entries=DESTROY_ENTRIES),
    'btree_destroy_caller': row('candidate', [], DESTROY + ', valid_is_loose', caller='btree_destroy_caller',
                                callers=['clear', 'drain'], map_words=True, labels=[DESTROY_LABEL, LANG_UNWIND],
                                entries=DESTROY_ENTRIES),
    # map-level callers; the map words are closed (item 5), the node-level premises are not
    **{name: row('needs-model', ['(level loop)'], caller=name, map_words=True,
                 projection=['the loop body (not a projected body)'],
                 model=[ROW_LEVEL + '; no search, cursor or iterator model'])
       for name in LOOPS},
    'btree_plan_caller': row('candidate', [], SEARCH_THEOREMS + ', insert_premises_hold, insert_height_below',
                             caller='btree_plan_caller', map_words=True),
    'btree_commit_split_caller': row('candidate', ['insert', 'split', 'set_child (root link)'],
                                     INSERT + ', split_refines, insert_root_words, insert_height_below, '
                                     + SEARCH_THEOREMS, caller='btree_commit_split_caller', map_words=True),
    'btree_rebalance_caller': row('candidate', ['remove_leaf', 'merge', 'steal_left', 'steal_right'],
                                  REMOVAL + ', rem_root_words, shrink_root_words, remove_leaf_refines, '
                                  'rem_leaf_is_remove_leaf, ' + REMOVAL_PATHS + ', ' + ITER,
                                  caller='btree_rebalance_caller', map_words=True, labels=[ITER_LABEL]),
    'btree_split_off_caller': row('candidate', ['move_suffix', 'set_child (root link)'],
                                  SPLIT_OFF + ', ' + SPLIT_PATH + ', msplit_is_move_suffix, move_suffix_refines, '
                                  'pillar_is_loose', caller='btree_split_off_caller', map_words=True),
    'btree_pillar_caller': row('candidate', ['set_child (root link)'], 'pillar_is_loose, pillar_is_packed, '
                               'pillar_words', caller='btree_pillar_caller', map_words=True),
    'btree_bulk_push_caller': row('candidate', ['insert', 'set_child (root link)'],
                                  PACKED + ', first_pair_is_packed, first_pair_words, push_root_words, '
                                  'push_root_height_below, empty_map_words', caller='btree_bulk_push_caller',
                                  map_words=True, labels=[LEAF_LABEL]),
    # The old btree_cursor_state split by the premise its rows need (coordinator acceptance of 2026-12-18).
    'btree_cursor_state': row('needs-callers', callers=['node::parent and every product caller of it'],
                              projection=['every product caller of node::parent (bulk.rs, iter.rs, operations.rs, '
                                          'btree_map.rs)'],
                              model=['parent_idx as a model word (primitive-caller model)']),
    'btree_auto_trait_owner': row('needs-model', callers=['14 unsafe impl Send/Sync'],
                                  model=['auto-trait-shadow for a B-tree domain: an owner decision, not requested']),
    'btree_into_iter_handoff': row('needs-model', callers=['BTreeMap::into_iter'],
                                   model=['destruction and ownership models (node::free of the empty root, '
                                          'the policy read out of ManuallyDrop)']),
    'btree_cursor_literals': row('candidate', [], LITERALS, callers=['State::new', 'State::empty', 'State::clone',
                                                                    'range_state', 'try_retain', 'ExtractIf::fmt',
                                                                    'new_in', 'into_iter'],
                                 map_words=True, labels=[LITERAL_LABEL], iter_states=True),
    # Range and view model (part H): interval of a range state; views of the borrowed tree.
    'btree_borrow_interval_caller': row('candidate', [], INTERVAL, caller='btree_borrow_interval_caller',
                                        callers=['BorrowState::interval', 'try_range', 'try_range_mut'],
                                        labels=[INTERVAL_LABEL], iter_states=True),
    'btree_shrink_caller': row('candidate', [], 'shrink_root_words, rem_props, border_props, ' + REMOVAL_PATHS
                               + ', split_off_valid, ' + ITER, caller='btree_shrink_caller', callers=['shrink_root'],
                               map_words=True, labels=[ITER_LABEL]),
    'btree_commit_fit_caller': row('candidate', ['insert', 'split', 'set_child (root link)'],
                                   'fit_changes_one_leaf, insert_premises_hold, place_returns_the_pair, '
                                   + SEARCH_THEOREMS, caller='btree_commit_fit_caller', map_words=True,
                                   callers=['commit_fit', 'try_insert_at', 'try_insert_with']),
    'btree_clone_caller': row('candidate', ['set_child (link)'], 'clone_words, link_refines, '
                              'clone_links_give_the_source', caller='btree_clone_caller',
                              callers=['clone_node', 'try_clone', 'try_clone_from', 'try_clone_in'], map_words=True,
                              labels=['identity model; clone faithfulness is projection-only']),
    'btree_fix_border_caller': row('candidate', ['merge', 'steal_left', 'steal_right'], SPLIT_OFF
                                   + ', border_valid, side_valid, split_off_valid, steals_spine, msplit_spine',
                                   caller='btree_fix_border_caller', callers=['fix_border'], map_words=True),
    'btree_packed_border_caller': row('candidate', ['steal_left'], PACKED + ', full_is_packed, packed_is_loose, '
                                      + PACKED_BORDER, caller='btree_packed_border_caller',
                                      callers=['fix_packed_border', 'try_from_sorted_source', 'Repair::drop']),
    'btree_planned_allocation': row('needs-model', callers=['Pool', 'try_append'],
                                    model=['append planning credit model (pool credit, not tree shape; move_words '
                                           'covers the map words only)']),
    'btree_bytes_caller': row('candidate', [], VIEW, caller='btree_bytes_caller',
                              callers=['try_append', 'allocated_bytes'], map_words=True, labels=[BYTES_LABEL],
                              entries=['allocated_bytes']),
    'btree_view_index': row('candidate', [], VIEW, callers=['root_view', 'NodeView::keys', 'NodeView::values'],
                            map_words=True, view_builders=True, labels=[VIEW_LABEL]),
    'btree_view_child_caller': row('candidate', [], VIEW, caller='btree_view_child_caller',
                                   callers=['root_view', 'NodeView::child'], map_words=True, view_builders=True,
                                   labels=[VIEW_LABEL]),
    # Search model (part I, group A): the search loop, the found and vacant cursors, the parent walks of
    # lower/upper/ordered and count_subtree. Each enclosing body is a pinned projection.
    'btree_search_node_caller': row('candidate', [], 'scan_props, search_paths_ok, search_level_ok',
                                    caller='btree_search_node_caller', callers=['search'], map_words=True,
                                    labels=[SEARCH_LABEL]),
    'btree_replace_key_caller': row('candidate', [], 'search_paths_ok, search_found_ok',
                                    caller='btree_replace_key_caller', callers=['try_replace_key'],
                                    map_words=True, labels=[SEARCH_LABEL]),
    'btree_bound_caller': row('candidate', [], 'search_found_ok, bounds_ok, next_ok, prev_ok, parent_up, '
                              'npath_prefix, linked_inj', caller='btree_bound_caller', callers=['lower', 'upper'],
                              map_words=True, labels=[SEARCH_LABEL]),
    'btree_ordered_caller': row('candidate', [], 'range_start, bounds_ok, ends_ok, parent_up, npath_prefix, '
                                'linked_inj', caller='btree_ordered_caller', callers=['range_state', 'ordered'],
                                map_words=True, labels=[SEARCH_LABEL]),
    'btree_count_caller': row('candidate', [], 'count_ok, split_off_words, split_off_valid',
                              caller='btree_count_caller', callers=['try_split_off', 'count_subtree'],
                              map_words=True, labels=[SEARCH_LABEL]),
    # A-iterator (coordinator decisions of 2026-12-19): the cursor steps, the owning and ExtractIf state
    # steps, the borrowed take steps and BorrowState::remaining. Each enclosing body is pinned; every
    # state read comes from a builder under the iterator-state closure.
    # retire_chain (coordinator decision of 2026-12-20): the retire walk of advance_owned and the
    # deallocate of IntoIter::take, on the retired-set theorems of part K. The callers of
    # advance_owned, take_state and take_with (the only places a retire closure is given) are
    # scanned by the checker and must lie inside pinned bodies.
    'btree_retire_chain_caller': row('candidate', [], RETIRE, caller='btree_retire_chain_caller',
                                     callers=['IntoIter::take_state', 'IntoIter::drop_next', 'PlanningStream::next'],
                                     map_words=True, iter_states=True, labels=[RANK_LABEL, RETIRE_LABEL],
                                     entries=RETIRE_ENTRIES),
    # Coordinator decision of 2026-12-20, option (A): the row stays stated.
    'btree_cursor': row('needs-model', [], RETIRE, callers=['IntoIter::take'], map_words=True, iter_states=True,
                        labels=[RANK_LABEL, RETIRE_LABEL], entries=RETIRE_ENTRIES,
                        model=['deallocate caller: ledger side (policy handoff iter.rs:870, charge token '
                               'Tracked::assume_new) not proved; tree words covered by retire_front/back/last, '
                               'dead_ok, walk_height']),
    'btree_descend_caller': row('candidate', [], RETIRE + ', root_view_ok, first_names, bor_new, bor_step',
                                caller='btree_descend_caller', map_words=True, iter_states=True,
                                labels=[RANK_LABEL, RETIRE_LABEL], entries=RETIRE_ENTRIES + DESCEND_ENTRIES),
    'btree_cursor_step_caller': row('candidate', [], 'next_ok, prev_ok, extract_step, extract_start, own_start, '
                                    'own_front, own_back, own_inv_step, own_last, linked_inj',
                                    caller='btree_cursor_step_caller',
                                    callers=['Cursor::next', 'Cursor::prev', 'State::take', 'lower', 'upper',
                                             'IntoIter::take_state', 'ExtractIf::try_next'],
                                    map_words=True, iter_states=True, labels=[ITER_LABEL, RANK_LABEL]),
    'btree_state_take_caller': row('candidate', [], 'extract_step, extract_start, range_start, next_ok, prev_ok, '
                                   'own_start, own_front, own_inv_step, own_last, linked_inj',
                                   caller='btree_state_take_caller',
                                   callers=['State::take', 'ExtractIf::try_next', 'PlanningStream::next'],
                                   map_words=True, iter_states=True, labels=[ITER_LABEL, RANK_LABEL]),
    'btree_borrow_take_caller': row('candidate', [], 'bor_step, bor_inv_step, bor_any_step, bor_new, '
                                    'bor_from_owned, bor_interval, bor_empty, enames_unique, linked_inj',
                                    caller='btree_borrow_take_caller',
                                    callers=['BorrowState::take', 'Iter', 'IterMut', 'Range', 'RangeMut'],
                                    map_words=True, iter_states=True, labels=[RANK_LABEL]),
    'btree_borrow_remaining_caller': row('candidate', [], 'bor_from_owned, bor_interval, bor_empty, own_inv_step, '
                                         'range_start, linked_inj', caller='btree_borrow_remaining_caller',
                                         callers=['IntoIter::as_iter', 'BorrowState::interval', 'ExtractIf::fmt'],
                                         map_words=True, iter_states=True, labels=[RANK_LABEL]),
    # A-search found_slot (coordinator decision of 2026-12-19): the found-slot reads of get, get_key_value,
    # get_mut and try_insert, and the accessors of an OccupiedEntry, whose cursor comes from entry (found),
    # first_entry / last_entry (the end cursors) or the insert paths (the returned cursor, part J).
    'btree_found_slot_caller': row('candidate', [], 'search_paths_ok, search_found_ok, ends_ok, first_names, '
                                   'place_returns_the_pair, insert_returns_the_pair, fit_changes_one_leaf, '
                                   'insert_premises_hold, linked_inj', caller='btree_found_slot_caller',
                                   callers=['get', 'get_key_value', 'get_mut', 'try_insert', 'OccupiedEntry::key',
                                            'OccupiedEntry::get', 'OccupiedEntry::get_mut', 'OccupiedEntry::into_mut'],
                                   map_words=True, iter_states=True, labels=[SEARCH_LABEL, INSERT_CURSOR_LABEL]),
}
MODEL_FILE = ROOT / 'tools/direct-verus/btree-tree-model.rs'


def model_theorems(path=MODEL_FILE):
    import re
    return set(re.findall(r'^\s*(?:pub\s+)?proof\s+fn\s+(\w+)', Path(path).read_text(), re.M))

def check(rows=None):
    """Refuse a mapping that misses a stated contract or names an unbound one; return counts."""
    if rows is None:
        import btree_bindings
        import premise_status
        _, bindings = btree_bindings.check()
        rows = [(b['contract'], premise_status.premise(b['contract'])['status']) for b in bindings]
    stated = collections.Counter(contract for contract, status in rows if status != 'established')
    assert set(stated) == set(MAP), ('mapping does not cover the stated contracts',
                                     sorted(set(stated) - set(MAP)), sorted(set(MAP) - set(stated)))
    by_status = collections.Counter()
    by_blocker = collections.Counter()
    known = model_theorems()
    for contract, count in stated.items():
        by_status[MAP[contract]['status']] += count
        named = [t.strip() for t in re.split(r'[;,]', MAP[contract].get('theorem') or '') if t.strip()]
        assert set(named) <= known, ('theorem not in the model', contract, sorted(set(named) - known))
        for kind, items in MAP[contract]['blockers'].items():
            if items:
                by_blocker[kind] += count
    return dict(contracts=len(stated), rows=sum(stated.values()), by_status=dict(by_status),
                rows_by_blocker=dict(by_blocker),
                candidates={name: stated[name] for name, row in MAP.items() if row['status'] == 'candidate'})


if __name__ == '__main__':
    print(json.dumps(check(), indent=1))
