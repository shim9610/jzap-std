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
- `auto-trait`: an `unsafe impl Send/Sync` row; its premise is not a tree word
  and it follows the separate owner direction of 2026-12-08 on `Send`/`Sync`.
A contract can carry more than one blocker; `status` names the first.
"""
import collections
import json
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
MAP = {
    # node.rs kernels
    'btree_actual_insert': dict(status='candidate', kernels=['insert'], caller=None,
        theorem='insert_refines; insert_premises_hold, fit_changes_one_leaf, push_keeps_loose',
        callers=['commit_fit', 'commit_insert', 'bulk_push'],
        pins_needed=['search (vacant edge index <= count) and VacantEntry::try_insert_with in the projected bodies']),
    'btree_actual_split': dict(status='candidate', kernels=['split'], caller=None,
        theorem='split_refines; insert_premises_hold', callers=['commit_insert'], pins_needed=[]),
    'btree_actual_merge': dict(status='needs-model', kernels=['merge'], caller=None, theorem='merge_refines, merge_keeps_loose',
        callers=['remove_at', 'fix_border', 'fix_packed_border'],
        missing=['removal model (the rebalance loop: when it merges, child 4 and sibling 5)', 'split_off border model',
                 'packed border model']),
    'btree_actual_steal_left': dict(status='needs-model', kernels=['steal_left'], caller=None,
        theorem='steal_left_refines, steal_left_keeps_loose', callers=['remove_at', 'fix_border', 'fix_packed_border'],
        missing=['removal model', 'split_off border model', 'packed border model']),
    'btree_actual_steal_right': dict(status='needs-model', kernels=['steal_right'], caller=None,
        theorem='steal_right_refines, steal_right_keeps_loose', callers=['remove_at', 'fix_border'],
        missing=['removal model', 'split_off border model']),
    'btree_actual_move_suffix': dict(status='needs-local-step', kernels=['move_suffix'], caller=None, theorem=None,
        callers=['try_split_off'], missing=['Kani local step of move_suffix at a free height', 'split_off model']),
    'btree_actual_remove_leaf': dict(status='needs-local-step', kernels=['remove_leaf'], caller=None, theorem=None,
        callers=['remove_at'], missing=['Kani local step of remove_leaf', 'removal model']),
    'btree_actual_leaf_edge': dict(status='needs-model', kernels=[], caller=None, theorem=None,
        callers=['BorrowState'], missing=['borrowed iterator model (leaf-edge frontier)']),
    'btree_actual_drop_skip': dict(status='needs-map-word', kernels=[], caller=None, theorem=None,
        callers=['IntoIter::drop_next'], missing=['item 5 (remaining)', 'owning iterator model']),
    # node.rs primitives: every caller must be covered (condition 6)
    **{name: dict(status='needs-callers', kernels=[], caller=None, theorem=None,
                  callers=['the node kernels and every function that calls the primitive'],
                  missing=['move_suffix and remove_leaf local steps', 'removal, split_off, iterator, clone and '
                           'destruction models'])
       for name in ('btree_count_index', 'btree_pair_address_index', 'btree_edge_address_index', 'btree_edge_index',
                    'btree_pairs_index', 'btree_edges_index', 'btree_replace_index', 'btree_pair_index',
                    'btree_fix_caller', 'btree_closed_node_count', 'btree_layout_slot')},
    'btree_cleanup_prefix': dict(status='needs-model', kernels=[], caller=None, theorem=None,
        callers=['NodeGuard', 'Spares', 'InsertPlan'], missing=['destruction model (destroy recursion, guard prefix)']),
    'btree_drain_caller': dict(status='needs-model', kernels=[], caller='btree_drain_caller', theorem=None,
        callers=['NodeGuard::drain'], missing=['destruction model']),
    'btree_destroy_caller': dict(status='needs-model', kernels=[], caller='btree_destroy_caller', theorem=None,
        callers=['clear', 'destroy'], missing=['destruction model']),
    # map-level callers with a map word in the premise
    **{name: dict(status='needs-map-word', kernels=['(level loop)'], caller=name, theorem=None, callers=[],
                  missing=['item 5 (height < usize::BITS or a length)', 'model theorem at the loop positions'])
       for name in ('btree_descend_caller', 'btree_found_slot_caller', 'btree_search_node_caller',
                    'btree_replace_key_caller', 'btree_plan_caller', 'btree_commit_split_caller',
                    'btree_rebalance_caller', 'btree_cursor_step_caller', 'btree_state_take_caller',
                    'btree_retire_chain_caller', 'btree_borrow_remaining_caller', 'btree_borrow_take_caller',
                    'btree_bound_caller', 'btree_split_off_caller', 'btree_ordered_caller', 'btree_pillar_caller',
                    'btree_bulk_push_caller', 'btree_count_caller', 'btree_cursor')},
    'btree_cursor_state': dict(status='needs-map-word', kernels=[], caller=None, theorem=None,
        callers=['struct literals of State, BorrowState and the map', 'node::parent', '14 Send/Sync impls'],
        missing=['item 5 (height < usize::BITS)', 'iterator model', 'the 14 auto-trait rows follow the Send/Sync direction']),
    'btree_borrow_interval_caller': dict(status='needs-model', kernels=[], caller='btree_borrow_interval_caller',
        theorem=None, callers=['BorrowState::interval', 'try_range', 'try_range_mut'], missing=['range model']),
    'btree_shrink_caller': dict(status='needs-model', kernels=[], caller='btree_shrink_caller', theorem=None,
        callers=['shrink_root'], missing=['removal model (root shrink)']),
    'btree_commit_fit_caller': dict(status='needs-model', kernels=['insert'], caller='btree_commit_fit_caller',
        theorem='fit_changes_one_leaf', callers=['commit_fit', 'try_insert_at', 'try_insert_with'],
        missing=['the premise replies@.len() >= count is the maintained caller\'s model of the user comparison '
                 'replies of `search`; it needs `search` projected onto the model path']),
    'btree_clone_caller': dict(status='needs-model', kernels=[], caller='btree_clone_caller', theorem=None,
        callers=['clone_node', 'try_clone', 'try_clone_from', 'try_clone_in'], missing=['clone model']),
    'btree_fix_border_caller': dict(status='needs-model', kernels=['merge', 'steal_left', 'steal_right'],
        caller='btree_fix_border_caller', theorem=None, callers=['fix_border'], missing=['split_off border model']),
    'btree_packed_border_caller': dict(status='needs-model', kernels=['steal_left'], caller='btree_packed_border_caller',
        theorem=None, callers=['fix_packed_border', 'try_from_sorted_source', 'Repair::drop'],
        missing=['packed border model']),
    'btree_planned_allocation': dict(status='needs-model', kernels=[], caller=None, theorem=None,
        callers=['Pool', 'try_append'], missing=['append planning credit model (pool credit, not tree shape)']),
    'btree_bytes_caller': dict(status='needs-model', kernels=[], caller='btree_bytes_caller', theorem=None,
        callers=['allocated_bytes'], missing=['traversal model']),
    'btree_view_index': dict(status='needs-model', kernels=[], caller=None, theorem=None,
        callers=['NodeView::keys', 'NodeView::values'], missing=['view model (a NodeView is a node of a valid tree)']),
    'btree_view_child_caller': dict(status='needs-model', kernels=[], caller='btree_view_child_caller', theorem=None,
        callers=['NodeView::child'], missing=['view model']),
}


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
    for contract, count in stated.items():
        by_status[MAP[contract]['status']] += count
    return dict(contracts=len(stated), rows=sum(stated.values()), by_status=dict(by_status),
                candidates={name: stated[name] for name, row in MAP.items() if row['status'] == 'candidate'})


if __name__ == '__main__':
    print(json.dumps(check(), indent=1))
