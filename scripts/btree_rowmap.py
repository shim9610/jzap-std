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
BULK_ENTRY = ('new reviewed projections of try_from_sorted_source and try_append (the empty map and leaf = None '
              'that the bulk_push call sites of the kernel start from)')
RETURNED_CURSOR = 'model theorem: the cursor commit_insert returns names the inserted pair'
SET_CHILD = ('new reviewed projections of the other callers of the set_child kernel: clone_node, '
             'try_split_off, node::fix')
ROW_LEVEL = 'node-level use of a model theorem at loop positions outside the projected bodies (beyond root/height/len)'


def row(status, kernels=(), theorem=None, callers=(), projection=(), local_step=(), model=(), map_words=False,
        caller=None, pins_needed=()):
    """One contract. `projection`: new reviewed projections (each a new trust item, owner);
    `local_step`: Kani local steps not built; `model`: models or theorem uses that do not exist."""
    blockers = dict(projection=list(projection), local_step=list(local_step), model=list(model))
    return dict(status=status, kernels=list(kernels), caller=caller, theorem=theorem, callers=list(callers),
                pins_needed=list(pins_needed), blockers=blockers, map_words=map_words,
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
    'btree_actual_insert': row('needs-projection', ['insert'], 'insert_refines; insert_premises_hold, '
                               'fit_changes_one_leaf, push_keeps_loose, ' + SEARCH_THEOREMS,
                               ['commit_fit', 'commit_insert', 'bulk_push'], projection=[BULK_ENTRY]),
    'btree_actual_split': row('candidate', ['split'], 'split_refines; insert_premises_hold', ['commit_insert']),
    'btree_actual_merge': row('needs-projection', ['merge'], 'merge_refines, merge_keeps_loose, ' + REMOVAL + ', '
                              + SPLIT_OFF, ['remove_at', 'fix_border', 'fix_packed_border'],
                              projection=['remove_at', 'fix_border', 'fix_packed_border'],
                              local_step=['remove_leaf (runs before the rebalance of remove_at)',
                                          'move_suffix (runs before fix_border)'],
                              model=['packed border model (fix_packed_border)']),
    'btree_actual_steal_left': row('needs-projection', ['steal_left'], 'steal_left_refines, steal_left_keeps_loose, '
                                   + REMOVAL + ', ' + SPLIT_OFF, ['remove_at', 'fix_border', 'fix_packed_border'],
                                   projection=['remove_at', 'fix_border', 'fix_packed_border'],
                                   local_step=['remove_leaf', 'move_suffix'],
                                   model=['packed border model (fix_packed_border)']),
    'btree_actual_steal_right': row('needs-projection', ['steal_right'], 'steal_right_refines, '
                                    'steal_right_keeps_loose, ' + REMOVAL + ', ' + SPLIT_OFF,
                                    ['remove_at', 'fix_border'], projection=['remove_at', 'fix_border'],
                                    local_step=['remove_leaf', 'move_suffix']),
    'btree_actual_move_suffix': row('needs-local-step', ['move_suffix'], SPLIT_OFF, ['try_split_off'],
                                    projection=['try_split_off'],
                                    local_step=['Kani local step of move_suffix at a free height']),
    'btree_actual_remove_leaf': row('needs-local-step', ['remove_leaf'], REMOVAL, ['remove_at'],
                                    projection=['remove_at'], local_step=['Kani local step of remove_leaf']),
    'btree_actual_leaf_edge': row('needs-model', callers=['BorrowState'],
                                  model=['borrowed iterator model (leaf-edge frontier)']),
    'btree_actual_drop_skip': row('needs-model', callers=['IntoIter::drop_next'], map_words=True,
                                  model=['owning iterator model (remaining > 0 at a leaf edge)']),
    # node.rs primitives: every caller must be covered (condition 6)
    **{name: row('needs-callers', callers=['the node kernels and every function that calls the primitive'],
                 projection=['every product caller of the primitive that is not projected (remove_at, '
                             'try_split_off, fix_border, fix_packed_border, clone_node, search, the iterators)'],
                 local_step=['move_suffix', 'remove_leaf'],
                 model=['iterator, range, view, clone (node level) and destruction models'])
       for name in PRIMITIVES},
    'btree_cleanup_prefix': row('needs-model', callers=['NodeGuard', 'Spares', 'InsertPlan'],
                                model=['destruction model (destroy recursion, guard prefix)']),
    'btree_drain_caller': row('needs-model', caller='btree_drain_caller', callers=['NodeGuard::drain'],
                              model=['destruction model']),
    'btree_destroy_caller': row('needs-model', caller='btree_destroy_caller', callers=['clear', 'destroy'],
                                model=['destruction model']),
    # map-level callers; the map words are closed (item 5), the node-level premises are not
    **{name: row('needs-model', ['(level loop)'], caller=name, map_words=True,
                 projection=['the loop body (not a projected body)'],
                 model=[ROW_LEVEL + '; no search, cursor or iterator model'])
       for name in LOOPS},
    'btree_plan_caller': row('candidate', [], SEARCH_THEOREMS + ', insert_premises_hold, insert_height_below',
                             caller='btree_plan_caller', map_words=True),
    'btree_commit_split_caller': row('needs-projection', ['insert', 'split', 'set_child (root link)'],
                                     INSERT + ', split_refines, insert_root_words, insert_height_below, '
                                     + SEARCH_THEOREMS, caller='btree_commit_split_caller', map_words=True,
                                     projection=[SET_CHILD], local_step=['move_suffix (try_split_off)']),
    'btree_rebalance_caller': row('needs-local-step', ['remove_leaf', 'merge', 'steal_left', 'steal_right'],
                                  REMOVAL + ', rem_root_words, shrink_root_words', caller='btree_rebalance_caller',
                                  map_words=True, projection=['remove_at, pop_first, pop_last, remove_entry, '
                                                              'OccupiedEntry::remove_entry'],
                                  local_step=['Kani local step of remove_leaf']),
    'btree_split_off_caller': row('needs-local-step', ['move_suffix', 'set_child (root link)'], SPLIT_OFF,
                                  caller='btree_split_off_caller', map_words=True,
                                  projection=['try_split_off and its search loop over user comparisons', SET_CHILD],
                                  local_step=['Kani local step of move_suffix at a free height']),
    'btree_pillar_caller': row('needs-projection', ['set_child (root link)'], 'pillar_is_loose, pillar_is_packed, '
                               'pillar_words', caller='btree_pillar_caller', map_words=True,
                               projection=[SET_CHILD], local_step=['move_suffix (try_split_off)']),
    'btree_bulk_push_caller': row('needs-projection', ['insert', 'set_child (root link)'],
                                  PACKED + ', first_pair_words, push_root_words, push_root_height_below',
                                  caller='btree_bulk_push_caller', map_words=True,
                                  projection=[SET_CHILD, 'try_from_sorted_source and try_append (the empty map and '
                                              'leaf = None that bulk_push starts from)'],
                                  local_step=['move_suffix (try_split_off)']),
    'btree_cursor_state': row('needs-model', callers=['struct literals of State, BorrowState and the map',
                                                      'node::parent', '14 Send/Sync impls'], map_words=True,
                              model=['iterator model', 'the 14 auto-trait rows follow the Send/Sync direction']),
    'btree_borrow_interval_caller': row('needs-model', caller='btree_borrow_interval_caller',
                                        callers=['BorrowState::interval', 'try_range', 'try_range_mut'],
                                        model=['range model']),
    'btree_shrink_caller': row('needs-local-step', [], 'shrink_root_words, rem_props, border_props',
                               caller='btree_shrink_caller', callers=['shrink_root'], map_words=True,
                               projection=['shrink_root and its callers remove_at, fix_border'],
                               local_step=['remove_leaf (remove_at)', 'move_suffix (try_split_off)']),
    'btree_commit_fit_caller': row('needs-projection', ['insert', 'split', 'set_child (root link)'],
                                   'fit_changes_one_leaf, insert_premises_hold, ' + SEARCH_THEOREMS,
                                   caller='btree_commit_fit_caller', map_words=True,
                                   callers=['commit_fit', 'try_insert_at', 'try_insert_with'],
                                   projection=[SET_CHILD + ' (try_insert_with reads the pair commit_insert returns)'],
                                   local_step=['move_suffix (try_split_off)'], model=[RETURNED_CURSOR]),
    'btree_clone_caller': row('needs-model', [], 'clone_words', caller='btree_clone_caller',
                              callers=['clone_node', 'try_clone', 'try_clone_from', 'try_clone_in'], map_words=True,
                              projection=['clone_node as a projected body of the local induction (its pin in '
                                          'owner_closure.py serves the map words only)', SET_CHILD],
                              local_step=['move_suffix (try_split_off)'],
                              model=['node-level use of the identity clone model (approved for root/height/len '
                                     'only; clone faithfulness is projection-only)']),
    'btree_fix_border_caller': row('needs-local-step', ['merge', 'steal_left', 'steal_right'], SPLIT_OFF,
                                   caller='btree_fix_border_caller', callers=['fix_border'], map_words=True,
                                   projection=['fix_border, try_split_off', 'remove_at (other caller of the kernels)'],
                                   local_step=['move_suffix', 'remove_leaf']),
    'btree_packed_border_caller': row('needs-model', ['steal_left'], PACKED + ', full_is_packed, packed_is_loose',
                                      caller='btree_packed_border_caller',
                                      callers=['fix_packed_border', 'try_from_sorted_source', 'Repair::drop'],
                                      projection=['fix_packed_border, try_from_sorted_source, try_append',
                                                  'remove_at, fix_border (other callers of steal_left)'],
                                      local_step=['remove_leaf', 'move_suffix'],
                                      model=['packed border model (fix_packed_border)']),
    'btree_planned_allocation': row('needs-model', callers=['Pool', 'try_append'],
                                    model=['append planning credit model (pool credit, not tree shape; move_words '
                                           'covers the map words only)']),
    'btree_bytes_caller': row('needs-model', caller='btree_bytes_caller', callers=['allocated_bytes'],
                              model=['traversal model']),
    'btree_view_index': row('needs-model', callers=['NodeView::keys', 'NodeView::values'],
                            model=['view model (a NodeView is a node of a valid tree)']),
    'btree_view_child_caller': row('needs-model', caller='btree_view_child_caller', callers=['NodeView::child'],
                                   model=['view model']),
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
