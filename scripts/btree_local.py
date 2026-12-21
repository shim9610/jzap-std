#!/usr/bin/env python3
"""Connection of the B-tree node-local Kani steps to the Verus tree model.

Issue #16 unit 3 (docs/premise-proofs.md, "Unit 3: B-tree"). Direction
approved by the owner on 2026-12-08; the rule text is a draft that awaits the
owner's confirmation, so this script grants no basis and changes no row.

Three parts are connected here:

A. actual-Rust Kani harnesses (src/collections/btree_map/local_proofs.rs) run
   the real node kernels on one node neighbourhood at a free height and assert
   the node-local statements;
B. the Verus entry tools/direct-verus/btree-tree-model.rs proves, on a
   pointer-free tree, that the model operations keep the whole-tree invariant
   at every height;
C. the statements are one file, src/collections/btree_map/local_fact_proofs.rs,
   compiled by both tools: Kani asserts the executable predicates, Verus
   proves each predicate equal to its specification and proves that the
   specification implies the model operation (`*_refines`).

What this script checks is text: that both tools read the same statement
file, that each harness runs the pinned real kernel and asserts exactly the
pinned statements under exactly the pinned assumptions, that each `*_refines`
lemma takes exactly the statement as its `requires`, and that the product
bodies composed by the model are the reviewed ones. It is a review trigger,
not a solver proof. `--kani` and `--verus` run the tools; `--controls` runs
the deliberate defects of each part.
"""
import argparse
import hashlib
import json
import os
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FACTS = 'src/collections/btree_map/local_fact_proofs.rs'
HARNESSES = 'src/collections/btree_map/local_proofs.rs'
PROOFS = 'src/collections/btree_map/proofs.rs'
MODEL = 'tools/direct-verus/btree-tree-model.rs'
PREFIX = 'collections::btree_map::proofs::local::'
OUT = ROOT / 'target/verification/btree-local'

# sha256 of the comment-stripped, whitespace-free text of each file.
PINS = {
    FACTS: 'be71de59f7a5cbc8c2aea01500f5c0652b42b890aa32be6fd7b1ce794dcd9aa3',
    HARNESSES: 'fae3b855f381c919b74ed7f71fbacc56653b8abbc9fa7da30d041c0075bac835',
    MODEL: '68bda188b70537537b15aabeae29ec625a35bf30d9f6e54120f46abb7736d532',
}

# One entry per node-local statement. `kernel` is the product function the
# harness runs (key of btree_callers.BODIES, whose whole body is pinned there);
# `call` is the call text in the harness; `asserts` and `assumes` are the
# exact assertion and assumption statements of the harness body, in order;
# `spec` is the specification the executable predicate is proved equal to and
# `refines` the model lemma that has exactly that specification as `requires`.
STEAL_ASSERTS = ['node_ok(&old_parent,true)', 'node_ok(&old_left,internal)&&node_ok(&old_right,internal)',
                 'iffrom_left{steal_left_post(&old_parent,&old_left,&old_right,&new_parent,&new_left,&new_right,index,internal,)}'
                 'else{steal_right_post(&old_parent,&old_left,&old_right,&new_parent,&new_left,&new_right,index,internal,)}',
                 'unchanged(&counts(&mutleft_children),&before_left)', 'unchanged(&counts(&mutright_children),&before_right)',
                 'unchanged(&counts(&mutsiblings),&before_siblings)']
STEAL_ASSUMES = ['case_admitted(iffrom_left{1}else{2},index,left_count,right_count,)',
                 'index<parent_count&&parent_count<=11']
STATEMENTS = {
    'split': dict(
        kernel=('node.rs', '', 'fn split<'), harness='local_split_keeps_the_node_condition',
        call='node::split(node,mid,right,height)',
        asserts=['node_ok(&old,internal)', 'split_post(&old,&left,&upper,mid,internal)',
                 'upper.parent==0&&upper.parent_idx==0', 'unchanged(&counts(&mutpool),&before)'],
        assumes=[], predicate='split_post', spec='spec_split_post(*old,*left,*right,mid,internal)',
        refines='split_refines', requires='spec_split_post(old,left,right,mid,internal)', model='m_split'),
    'insert': dict(
        kernel=('node.rs', '', 'fn insert<'), harness='local_insert_keeps_the_node_condition',
        call='node::insert(node,index,(),(),right)',
        asserts=['node_ok(&old,internal)', 'insert_post(&old,&new,index,right_id,right_len,internal)',
                 'unchanged(&counts(&mutpool),&before)'],
        assumes=['count<11&&index<=count'], predicate='insert_post',
        spec='spec_insert_post(*old,*new,i,right,right_count,internal)',
        refines='insert_refines', requires='spec_insert_post(old,new,i,right,right_count,internal)', model='m_insert'),
    'root-link': dict(
        kernel=('node.rs', '', 'unsafe fn set_child<'), harness='local_root_link_gives_the_node_condition',
        call='node::set_child(root,0,child)',
        asserts=['node_ok(&new,true)', 'new.count==0&&new.kids[0]==id(child)&&new.kid_count[0]==child_count',
                 'new.parent==0&&new.parent_idx==0', 'unchanged(&counts(&mutpool),&before)'],
        assumes=['height>0&&child_count<=11'], predicate='node_ok', spec='spec_node_ok(*n,internal)',
        refines='node_ok_is_model_node', requires='spec_node_ok(n,internal)', model='abs'),
    'merge-leaves': dict(
        kernel=('node.rs', '', 'fn merge<'), harness='local_merge_of_leaves_keeps_the_node_condition',
        body='merge_step', call='node::merge(parent,index,height,&Unmetered)',
        asserts=['node_ok(&old_parent,true)', 'node_ok(&old_left,internal)&&node_ok(&old_right,internal)', 'merged==left',
                 'merge_post(&old_parent,&old_left,&old_right,&new_parent,&new_left,index,internal)',
                 'unchanged(&counts(&mutchildren),&before_children)', 'unchanged(&counts(&mutsiblings),&before_siblings)'],
        assumes=['case_admitted(0,index,left_count,right_count)', 'index<parent_count&&parent_count<=11'],
        predicate='merge_post', spec='spec_merge_post(*op,*ol,*or,*np,*nl,i,internal)', refines='merge_refines', requires='spec_merge_post(op,ol,or,np,nl,i,internal),sub(ol.id)==abs(ol,internal,sub),sub(or.id)==abs(or,internal,sub)', model='m_merge'),
    'steal-left-leaves': dict(
        kernel=('node.rs', '', 'fn steal_left<'), harness='local_steal_left_of_leaves_keeps_the_node_condition',
        body='steal_step', call='node::steal_left(parent,index,height)', shared=True,
        asserts=STEAL_ASSERTS, assumes=STEAL_ASSUMES,
        predicate='steal_left_post', spec='spec_steal_left_post(*op,*ol,*or,*np,*nl,*nr,i,internal)',
        refines='steal_left_refines', requires='spec_steal_left_post(op,ol,or,np,nl,nr,i,internal),sub(ol.id)==abs(ol,internal,sub),sub(or.id)==abs(or,internal,sub)', model='m_steal_left'),
    'steal-right-leaves': dict(
        kernel=('node.rs', '', 'fn steal_right<'), harness='local_steal_right_of_leaves_keeps_the_node_condition',
        body='steal_step', call='node::steal_right(parent,index,height)', shared=True,
        asserts=STEAL_ASSERTS, assumes=STEAL_ASSUMES,
        predicate='steal_right_post', spec='spec_steal_right_post(*op,*ol,*or,*np,*nl,*nr,i,internal)',
        refines='steal_right_refines', requires='spec_steal_right_post(op,ol,or,np,nl,nr,i,internal),sub(ol.id)==abs(ol,internal,sub),sub(or.id)==abs(or,internal,sub)', model='m_steal_right'),
    # Owner decision of 2026-12-17, item (b): the kernels of try_split_off and remove_at.
    'move-suffix': dict(
        kernel=('node.rs', '', 'fn move_suffix<'), harness='local_move_suffix_keeps_the_node_condition',
        call='node::move_suffix(left,index,right,height)',
        asserts=['node_ok(&old_left,internal)&&node_ok(&old_right,internal)',
                 'move_suffix_post(&old_left,&old_right,&new_left,&new_right,index,internal)',
                 'unchanged(&counts(&mutpool),&before)'],
        assumes=['count<=11&&index<=count'], predicate='move_suffix_post',
        spec='spec_move_suffix_post(*ol,*or,*nl,*nr,i,internal)', refines='move_suffix_refines',
        requires='spec_move_suffix_post(ol,or,nl,nr,i,internal)', model='m_move_suffix'),
    'remove-leaf': dict(
        kernel=('node.rs', '', 'fn remove_leaf<'), harness='local_remove_leaf_keeps_the_node_condition',
        call='node::remove_leaf(node,index)',
        asserts=['node_ok(&old,false)', 'remove_leaf_post(&old,&new,index)', 'unchanged(&counts(&mutpool),&before)'],
        assumes=['count<=11&&index<count'], predicate='remove_leaf_post', spec='spec_remove_leaf_post(*old,*new,i)',
        refines='remove_leaf_refines', requires='spec_remove_leaf_post(old,new,i)', model='m_remove_leaf'),
    # The general edge form of set_child (clone_node, node::fix); root-link is its fresh-root case.
    'link': dict(
        kernel=('node.rs', '', 'unsafe fn set_child<'), harness='local_link_keeps_the_other_edges',
        call='node::set_child(node,index,child)',
        asserts=['link_post(&old,&new,index,id(child),before[12])', 'unchanged(&counts(&mutpool),&before)'],
        assumes=['height>0&&count<=11&&index<=count'], predicate='link_post',
        spec='spec_link_post(*old,*new,i,child,child_count)', refines='link_refines',
        requires='spec_link_post(old,new,i,child,child_count)', model='m_link'),
}
# Harnesses that exist and do NOT verify here. They are evidence of nothing;
# they are listed so that their assumptions stay pinned and their recorded
# outcome is reported. `--open` reruns them and records the outcome again.
OPEN = {
    'merge-internal': dict(harness='local_merge_of_internal_nodes_keeps_the_node_condition', assumes=['height>0'],
                           recorded='out-of-memory (13.6 GB peak on a 15 GB machine, 2026-12-08) at one fixed case '
                                    '(index 3, left 5, right 5); cause isolated to the edge copy between the two children'),
}
OPEN_HELPER_ASSUMES = {}
OPEN.update({
    'steal-left-internal': dict(harness='local_steal_left_of_internal_nodes_keeps_the_node_condition', assumes=['height>0'],
                                recorded='out-of-memory (13.6 GB peak, default solver, 2026-12-08)'),
    'steal-right-internal': dict(harness='local_steal_right_of_internal_nodes_keeps_the_node_condition', assumes=['height>0'],
                                 recorded='out-of-memory (13.6 GB peak, default solver, 2026-12-08)'),
})
# Samples of the internal-children forms (owner decision of 2026-12-08, unit 3
# item 2): fixed boundary cases, reported as samples and never as a proof over
# the case range. Each body is exactly the pinned call at a free height above
# zero. Value: (kind, index, left, right) with the kinds of `case_admitted`.
SAMPLES = {
    'sample_merge_internal_first_separator_empty_left': (0, 0, 0, 10),
    'sample_merge_internal_last_separator_empty_right': (0, 10, 10, 0),
    'sample_merge_internal_deletion_underflow': (0, 5, 4, 5),
    'sample_steal_left_internal_full_into_empty': (1, 10, 11, 0),
    'sample_steal_left_internal_last_pair': (1, 0, 1, 10),
    'sample_steal_right_internal_full_into_empty': (2, 0, 0, 11),
    'sample_steal_right_internal_last_pair': (2, 10, 10, 1),
}
# Samples that replace `node::edges` by its verified contract (owner decision of
# 2026-12-09, item 1). Its `proof_for_contract` harness must verify first, on
# its own; then these samples run with the default solver.
CONTRACT_HARNESS = 'collections::btree_map::node::contract_proofs::edges_meets_its_contract'
CONTRACT_SAMPLES = {'sample_merge_internal_first_separator_empty_left', 'sample_merge_internal_last_separator_empty_right',
                    'sample_merge_internal_deletion_underflow'}
STEP = {0: 'merge_step(height,{1},{2},{3})', 1: 'steal_step(height,true,{1},{2},{3})', 2: 'steal_step(height,false,{1},{2},{3})'}
# The case range: the compacted body of `case_admitted` in the statement file,
# and its Python reading, which scripts/btree_campaign.py enumerates.
CASE_RANGE = ('if!(kind<=2&&index<=10&&left<=11&&right<=11){returnfalse;}if kind==0{left+right<11}'
              'elseifkind==1{0<left&&right<11}else{left<11&&0<right}').replace(' ', '')


def case_admitted(kind, index, left, right):
    if not (kind <= 2 and index <= 10 and left <= 11 and right <= 11):
        return False
    if kind == 0:
        return left + right < 11
    if kind == 1:
        return 0 < left and right < 11
    return left < 11 and 0 < right


CAMPAIGN = ('#[cfg(jzap_btree_case)]modcampaign{usesuper::*;include!(env!("JZAP_BTREE_CASE"));#[kani::proof]#[kani::unwind(14)]'
            'fncampaign_case(){letheight:usize=kani::any();kani::assume(height>0);matchCASE_KIND{'
            '0=>merge_step(height,CASE_INDEX,CASE_LEFT,CASE_RIGHT),1=>steal_step(height,true,CASE_INDEX,CASE_LEFT,CASE_RIGHT),'
            '_=>steal_step(height,false,CASE_INDEX,CASE_LEFT,CASE_RIGHT),}}}')
# Assumptions of the fixture helpers, each the bound of a header word that the
# node-local condition gives (a child's count is at most eleven).
HELPER_ASSUMES = {'pooled': ['count<=11']}
# Product bodies that the model composes and that no harness runs as a whole:
# reviewed text (btree_callers.BODIES), the projection part of the connection.
VACANT = "impl<'a, K, V, P: AllocationPolicy> VacantEntry<'a, K, V, P> {"
OCCUPIED = "impl<'a, K, V, P: AllocationPolicy> OccupiedEntry<'a, K, V, P> {"
REPAIR = "impl<K, V, P: AllocationPolicy> Drop for Repair<'_, K, V, P> {"
CURSOR = 'impl<K, V> Cursor<K, V> {'
STATE = 'pub(super) struct State<K, V> {'
EXTRACT = 'TryIterator\n    for ExtractIf<'
BORROW = 'impl<K, V> BorrowState<K, V> {'
VIEW = "impl<'a, K, V> NodeView<'a, K, V> {"
BCLONE = 'impl<K, V> Clone for BorrowState<K, V> {'
SCLONE = 'impl<K, V> Clone for State<K, V> {'
INTO = 'impl<K, V, P: AllocationPolicy> IntoIter<K, V, P> {'
INTOIT = 'impl<K, V, P: AllocationPolicy> IntoIterator for BTreeMap<K, V, P> {'
ITER = "impl<'a, K, V> Iter<'a, K, V> {"
ITERMUT = "impl<'a, K, V> IterMut<'a, K, V> {"
PLAN = "impl<'a, K, V> PlanningStream<'a, K, V> {"
DEBUG = "core::fmt::Debug\n    for ExtractIf<'_, K, V, P, F, E>\n{"
POOL = 'impl<K, V, P: AllocationPolicy, const ALLOCATE: bool> Pool<K, V, P, ALLOCATE> {'
NODE_GUARD = "impl<K, V, P: AllocationPolicy> NodeGuard<'_, K, V, P> {"
NODE_GUARD_DROP = "impl<K, V, P: AllocationPolicy> Drop for NodeGuard<'_, K, V, P> {"
PROJECTED = [('btree_map.rs', '', 'fn commit_insert('), ('btree_map.rs', '', 'fn plan_insert('),
             ('btree_map.rs', '', 'fn try_insert_at('), ('btree_map.rs', '', 'unsafe fn commit_fit('),
             ('bulk.rs', '', 'fn bulk_push<'), ('bulk.rs', '', 'fn pillar_from_pool<'),
             ('node.rs', '', 'fn splitpoint('),
             # Owner decision of 2026-12-17 (projections widened), checkpoint 1: the insert path from `search`.
             ('btree_map.rs', '', 'fn search<'), ('btree_map.rs', '', 'fn try_insert_split('),
             ('btree_map.rs', '', 'pub fn try_insert('), ('btree_map.rs', '', 'pub(super) fn try_replace_key('),
             ('btree_map.rs', '', 'pub fn entry('), ('entry.rs', VACANT, 'pub fn try_insert_entry('),
             ('entry.rs', "VacantEntry<'a, K, V, P> {", 'pub fn try_insert_with<'),
             # Checkpoint 2: the split_off group, node::fix and clone_node.
             ('operations.rs', '', 'pub fn try_split_off<'), ('operations.rs', '', 'unsafe fn fix_border('),
             ('operations.rs', '', 'unsafe fn count_subtree('), ('btree_map.rs', '', 'unsafe fn shrink_root('),
             ('operations.rs', '', 'unsafe fn clone_node<'), ('node.rs', '', 'fn fix<'),
             ('operations.rs', '', 'fn try_clone(&self)'), ('operations.rs', '', 'fn try_clone_from(&mut self, source: &Self)'),
             ('operations.rs', '', 'fn try_clone_in(&self, budget: Budget<'),
             # Checkpoint 3: the start state of the packed construction (an empty map, leaf = None).
             ('bulk.rs', '', 'pub(in crate::collections) fn try_from_sorted_source('),
             ('bulk.rs', '', 'pub fn try_append(&mut self, other: &mut Self)'),
             # Removal checkpoint: remove_at with the projected sources of its cursor, and the packed border.
             ('btree_map.rs', '', 'unsafe fn remove_at('), ('btree_map.rs', '', 'pub fn pop_first('),
             ('btree_map.rs', '', 'pub fn pop_last('), ('btree_map.rs', '', 'pub fn remove_entry<'),
             ('btree_map.rs', '', 'fn first_cursor('), ('btree_map.rs', '', 'fn last_cursor('),
             ('btree_map.rs', '', 'pub fn first_entry('), ('btree_map.rs', '', 'pub fn last_entry('),
             ('entry.rs', OCCUPIED, 'pub fn remove_entry(self)'), ('iter.rs', '', 'pub(super) unsafe fn first('),
             ('iter.rs', '', 'pub(super) unsafe fn last('), ('bulk.rs', '', 'unsafe fn fix_packed_border('),
             ('bulk.rs', REPAIR, 'fn drop(&mut self)'),
             # Iterator checkpoint (ExtractIf): the cursor steps, the state step and the start states.
             ('iter.rs', CURSOR, 'unsafe fn next('), ('iter.rs', CURSOR, 'unsafe fn prev('),
             ('iter.rs', STATE, 'unsafe fn take('), ('operations.rs', EXTRACT, 'fn try_next('),
             ('operations.rs', '', 'fn lower<'), ('operations.rs', '', 'fn upper<'),
             ('operations.rs', '', 'fn range_state<'), ('operations.rs', '', 'pub fn try_extract_if<'),
             ('operations.rs', '', 'pub fn try_retain<'),
             # Iterator checkpoint, parts 2 and 3: every function that writes or converts a
             # BorrowState or an owning State, and the take steps.
             ('iter.rs', BORROW, 'unsafe fn edge('), ('iter.rs', BORROW, 'fn empty('),
             ('iter.rs', BORROW, 'fn new<P: AllocationPolicy>('), ('iter.rs', BORROW, 'pub(super) fn remaining('),
             ('iter.rs', BORROW, 'pub(super) unsafe fn interval('),
             ('iter.rs', BORROW, 'unsafe fn take<const EXACT: bool>('), ('iter.rs', BCLONE, 'fn clone('),
             ('iter.rs', STATE, 'pub(super) fn new<P: AllocationPolicy>('),
             ('iter.rs', STATE, 'pub(super) fn empty('), ('iter.rs', SCLONE, 'fn clone('),
             ('iter.rs', '', 'pub(super) unsafe fn advance_owned('), ('iter.rs', INTOIT, 'fn into_iter('),
             ('iter.rs', INTO, 'pub fn as_iter('), ('iter.rs', INTO, 'fn take(&mut self, back: bool)'),
             ('iter.rs', INTO, 'fn take_state('), ('iter.rs', INTO, 'fn drop_next('),
             ('iter.rs', ITER, 'pub(super) fn new<'), ('iter.rs', ITERMUT, 'pub(super) fn new<'),
             ('bulk.rs', PLAN, 'fn new<'), ('bulk.rs', PLAN, 'fn next(&mut self'),
             ('operations.rs', '', 'pub fn try_range<'), ('operations.rs', '', 'pub fn try_range_mut<'),
             ('operations.rs', DEBUG, 'fn fmt('),
             # Cursor literals (coordinator acceptance of 2026-12-18): the empty map of new_in.
             ('btree_map.rs', '', 'pub const fn new_in('),
             # Range and view model (part H): every function that builds a NodeView, and its reads.
             ('btree_map.rs', '', 'pub fn root_view('), ('view.rs', VIEW, 'pub fn keys('),
             ('view.rs', VIEW, 'pub fn values('), ('view.rs', '', 'pub fn child('),
             # Search model (part I): the physical order of two range endpoints.
             ('operations.rs', '', 'fn ordered<'),
             # A-iterator (coordinator decision of 2026-12-19, (b)): the eight borrowed take steps, and
             # every other builder of an Iter/IterMut and borrower of an IntoIter state (the
             # iterator-state closure, owner_closure.iter_state_report).
             ('iter.rs', "impl<'a, K, V> Iterator for Iter<'a, K, V> {", 'fn next(&mut self)'),
             ('iter.rs', "impl<K, V> DoubleEndedIterator for Iter<'_, K, V> {", 'fn next_back(&mut self)'),
             ('iter.rs', "impl<'a, K, V> Iterator for IterMut<'a, K, V> {", 'fn next(&mut self)'),
             ('iter.rs', "impl<K, V> DoubleEndedIterator for IterMut<'_, K, V> {", 'fn next_back(&mut self)'),
             ('iter.rs', "impl<'a, K, V> Iterator for Range<'a, K, V> {", 'fn next(&mut self)'),
             ('iter.rs', "impl<K, V> DoubleEndedIterator for Range<'_, K, V> {", 'fn next_back(&mut self)'),
             ('iter.rs', "impl<'a, K, V> Iterator for RangeMut<'a, K, V> {", 'fn next(&mut self)'),
             ('iter.rs', "impl<K, V> DoubleEndedIterator for RangeMut<'_, K, V> {", 'fn next_back(&mut self)'),
             ('iter.rs', "impl<K, V> Clone for Iter<'_, K, V> {", 'fn clone(&self)'),
             ('iter.rs', "impl<K, V> Default for Iter<'_, K, V> {", 'fn default()'),
             ('iter.rs', "impl<K, V> Default for IterMut<'_, K, V> {", 'fn default()'),
             ('iter.rs', "impl<K: core::fmt::Debug, V: core::fmt::Debug> core::fmt::Debug for IterMut<'_, K, V> {", 'fn fmt('),
             ('iter.rs', "impl<K: core::fmt::Debug, V: core::fmt::Debug> core::fmt::Debug for RangeMut<'_, K, V> {", 'fn fmt('),
             ('iter.rs', "impl<K, V: core::fmt::Debug> core::fmt::Debug for ValuesMut<'_, K, V> {", 'fn fmt('),
             ('iter.rs', 'impl<K, V, P: AllocationPolicy> IntoIter<K, V, P> {', 'pub(super) fn take_with('),
             # A-search found_slot (coordinator decision of 2026-12-19): the found-slot reads of the map and
             # the accessors of an occupied entry.
             ('btree_map.rs', '', 'pub fn get<Q: ?Sized + Ord>('), ('btree_map.rs', '', 'pub fn get_key_value<'),
             ('btree_map.rs', '', 'pub fn get_mut<Q'), ('entry.rs', OCCUPIED, 'pub fn key(&self)'),
             ('entry.rs', OCCUPIED, 'pub fn get(&self)'), ('entry.rs', OCCUPIED, 'pub fn get_mut(&mut self)'),
             ('entry.rs', OCCUPIED, 'pub fn into_mut(self)'),
             # Range-wrapper field closure (coordinator decision of 2026-12-20, option (ii)): the wrapper
             # bodies that read field 0 or build through Self, and the field-0 reads the scanner cannot
             # resolve to a tuple struct other than the wrappers (owner_closure.range_wrapper_report).
             ('iter.rs', "impl<K, V> Clone for Range<'_, K, V> {", 'fn clone(&self)'),
             ('iter.rs', "impl<'a, K, V> Iterator for Range<'a, K, V> {", 'fn size_hint('),
             ('iter.rs', "impl<'a, K, V> Iterator for RangeMut<'a, K, V> {", 'fn size_hint('),
             ('iter.rs', "impl<K, V> Default for Range<'_, K, V> {", 'fn default()'),
             ('iter.rs', "impl<K, V> Default for RangeMut<'_, K, V> {", 'fn default()'),
             ('node.rs', '', 'pub(super) unsafe fn len<K, V>('),
             ('view.rs', "impl<'q, 'a, K: Ord + Borrow<Q>, V, I: Copy + Eq, Q: ?Sized + Ord> Traversal<'q, 'a, K, V, I, Q> {", 'pub fn requested_node('),
             ('view/bplus/fixed/range.rs', '', 'fn open_leaf('),
             # Bytes walk (group A, bytes): the source-tree walk of try_append, read with the view
             # model (each call names a node of the valid tree at the height left below it).
             ('bulk.rs', '', 'unsafe fn allocated_bytes('),
             # retire_chain (coordinator decision of 2026-12-20): the retire sinks of try_append's pool
             # (the only caller of take_with, and the recycle by layout kind).
             ('bulk.rs', POOL, 'unsafe fn retire(&mut self, n: Link<K, V>, h: usize)'),
             ('bulk.rs', POOL, 'fn next(&mut self, stream: &mut IntoIter<K, V, P>)'),
             # Descend (coordinator decision of 2026-12-20): the first and last pair reads.
             ('btree_map.rs', '', 'pub fn first_key_value('), ('btree_map.rs', '', 'pub fn last_key_value('),
             # Destruction (owner decision of 2026-12-21, group C): clear, destroy and the NodeGuard
             # drain and drop (Cleanup) bodies.
             ('btree_map.rs', '', 'pub fn clear(&mut self)'), ('node.rs', '', 'fn destroy<'),
             ('node.rs', NODE_GUARD, 'fn drain(&mut self)'), ('node.rs', NODE_GUARD_DROP, 'fn drop(&mut self)')]
# Theorems of part B that must be present in the verified model.
THEOREMS = ['node_shape', 'guard_start', 'drain_child', 'drain_child_after', 'drain_pair', 'cleanup_free',
            'retire_front', 'retire_back', 'retire_last', 'walk_height', 'merge_keeps_loose', 'merge_refines', 'steal_left_keeps_loose', 'steal_right_keeps_loose',
            'steal_left_refines', 'steal_right_refines', 'ins_keeps_valid', 'insert_root_keeps_valid', 'insert_premises_hold', 'fit_changes_one_leaf',
            'valid_is_loose', 'pillar_is_loose', 'push_keeps_loose', 'push_root_keeps_loose',
            'split_refines', 'insert_refines', 'node_ok_is_model_node',
            'scan_props', 'search_paths_ok', 'searched_insert_premises',
            'move_suffix_refines', 'remove_leaf_refines', 'msplit_is_move_suffix', 'rem_leaf_is_remove_leaf',
            'lscan_props', 'split_path_ok', 'place_returns_the_pair', 'link_refines', 'clone_links_give_the_source',
            'border_valid', 'side_valid', 'split_off_valid', 'steals_spine', 'msplit_spine', 'fix_packed_valid',
            'psteals_props', 'packed_construction_valid', 'first_path_ok', 'last_path_ok', 'pred_path_ok',
            'removal_valid',
            # Iterator model (part E).
            'next_ok', 'prev_ok', 'ends_ok', 'merge_live', 'steal_left_live', 'steal_right_live', 'rem_paths',
            'rem_live', 'names_pair_ok', 'remove_at_live', 'extract_step', 'extract_start', 'pair_node',
            'edge_node', 'bounds_ok', 'range_start', 'linked_inj',
            # Rank model (part F): the borrowed and the owning iterator states.
            'prank_in', 'contains', 'climb_front', 'climb_back', 'down_rank', 'own_front', 'own_back', 'own_start',
            'own_skip', 'own_last', 'own_inv_step', 'bor_new', 'bor_from_owned', 'bor_step', 'bor_inv_step',
            'bor_any_step', 'bor_interval', 'bor_empty', 'enames_unique',
            # Literal model (part G): the cursor literals.
            'cur_words', 'state_empty_ok', 'state_copy_ok', 'peek_ok', 'forgotten_map_words',
            # Range and view model (part H).
            'interval_words', 'root_view_ok', 'view_count_ok', 'view_child_ok',
            # Search model (part I).
            'npath_prefix', 'search_level_ok', 'search_found_ok', 'parent_up', 'count_ok', 'first_names',
            # Part J: the cursor an insert returns (found_slot).
            'ins_piece', 'insert_returns_the_pair']
# Owner decision of 2026-12-09 (item 5, option (a)): the map-word theorems the
# `model-theorem` disposition of scripts/owner_closure.py names.
MAP_WORD_THEOREMS = ['empty_map_words', 'first_pair_words', 'insert_root_words', 'insert_height_below',
                     'shrink_root_words', 'pillar_words', 'push_root_words', 'clone_words', 'move_words',
                     'push_root_height_below', 'push_root_keeps_packed', 'first_pair_is_packed', 'rem_root_words',
                     'split_off_words']
MINIMUM_VERIFIED = 283


def strip(text):
    return re.sub(r'\s+', '', re.sub(r'//[^\n]*', '', text))


def digest(text):
    return hashlib.sha256(strip(text).encode()).hexdigest()


def item(text, head):
    """Text of the one item that starts at `head`, through its closing brace."""
    assert text.count(head) == 1, ('item head is not unique', head, text.count(head))
    start = text.index(head)
    depth = 0
    for at in range(text.index('{', start), len(text)):
        depth += (text[at] == '{') - (text[at] == '}')
        if depth == 0:
            return text[start:at + 1]
    raise AssertionError(('unterminated item', head))


def macro_arguments(body, name):
    """Compacted arguments of every `name!(..)` statement of a compacted body."""
    out = []
    for match in re.finditer(re.escape(name) + r'\(', body):
        depth = 1
        at = match.end()
        while depth:
            depth += (body[at] == '(') - (body[at] == ')')
            at += 1
        out.append(body[match.end():at - 1])
    return out


def check(root=ROOT, pins=None, statements=None):
    """Refuse (AssertionError) unless parts A, B and C are connected as pinned."""
    root = Path(root)
    pins = PINS if pins is None else pins
    statements = STATEMENTS if statements is None else statements
    sys.path.insert(0, str(ROOT / 'scripts'))
    from btree_callers import BODIES
    from verify_edit_loops import block
    texts = {name: (root / name).read_text() for name in (FACTS, HARNESSES, MODEL, PROOFS)}
    for name, pin in pins.items():
        assert digest(texts[name]) == pin, ('B-tree local connection: pinned text changed', name, digest(texts[name]))
    # One statement file for both tools.
    proofs = strip(texts[PROOFS])
    assert '#[path="local_proofs.rs"]modlocal;#[path="local_fact_proofs.rs"]modlocal_facts;' in proofs, \
        'the Kani proof module does not include the statement file'
    model = strip(texts[MODEL])
    assert '#[path="../../src/collections/btree_map/local_fact_proofs.rs"]pubmodfacts;' in model, \
        'the Verus entry does not include the statement file'
    assert (root / FACTS).resolve() == (root / MODEL).parent.joinpath('../../' + FACTS).resolve()
    facts = strip(texts[FACTS])
    harnesses = texts[HARNESSES]
    # The only stub admitted is the verified contract of `edges` on the merge
    # samples (owner decision of 2026-12-09, item 1); any other refuses.
    assert 'kani::any_where' not in harnesses, 'harness file narrows its inputs'
    assert harnesses.count('kani::stub') == harnesses.count('#[kani::stub_verified(node::edges)]') == len(CONTRACT_SAMPLES), \
        'harness file stubs something other than the verified edges contract of the merge samples'
    seen = 0
    for helper, expected in HELPER_ASSUMES.items():
        body = strip(item(harnesses, 'fn ' + helper + '('))
        assert macro_arguments(body, 'kani::assume') == expected, ('fixture assumption changed', helper)
        seen += len(expected)
    rows = []
    counted = set()
    for name, row in statements.items():
        body = strip(item(harnesses, 'fn ' + row.get('body', row['harness']) + '('))
        assert strip(item(harnesses, 'fn ' + row['harness'] + '(')).count(row.get('body', row['harness']) + '(') >= 1
        assert '#[kani::proof]' in strip(harnesses[:harnesses.index('fn ' + row['harness'] + '(')])[-40:], \
            ('not a Kani harness', name)
        assert body.count(row['call']) == 1, ('harness does not run the pinned kernel call once', name)
        assert macro_arguments(body, 'assert!') == row['asserts'], ('harness assertions changed', name,
                                                                    macro_arguments(body, 'assert!'))
        assert macro_arguments(body, 'kani::assume') == row['assumes'], ('harness assumptions changed', name,
                                                                         macro_arguments(body, 'kani::assume'))
        if row.get('body', row['harness']) not in counted:
            counted.add(row.get('body', row['harness']))
            seen += len(row['assumes'])
        assert macro_arguments(body, 'kani::cover!'), ('harness has no cover', name)
        # The executable predicate is proved equal to its specification.
        assert re.search(r'verus_spec\(out=>(?:requiresi<11,)?ensuresout==' + re.escape(row['spec'])
                         + r',\)\)\](?:#\[allow\(clippy::too_many_arguments\)\])?pubfn' + row['predicate'] + r'\(', facts), \
            ('predicate is not proved equal to its specification', name)
        # The model lemma takes exactly the specification as its hypothesis.
        if row['refines'] is not None:
            lemma = strip(item(texts[MODEL], 'proof fn ' + row['refines'] + '('))
            assert re.search(r'\)requires' + re.escape(row['requires']) + r',ensures', lemma), \
                ('model lemma hypothesis is not exactly the statement', name)
            assert row['model'] + '(' in lemma, ('model lemma does not conclude the model operation', name)
        # The kernel the harness runs is the reviewed product body.
        file, anchor, head = row['kernel']
        source = (root / 'src/collections/btree_map' / file).read_text()
        assert strip(block(source, head)) == BODIES[row['kernel']], ('product kernel body changed', name)
        rows.append(dict(statement=name, harness=PREFIX + row['harness'], kernel=head, predicate=row['predicate'],
                         refines=row['refines']))
    for name, row in {**OPEN, **{key: dict(harness=key, assumes=value) for key, value in OPEN_HELPER_ASSUMES.items()}}.items():
        body = strip(item(harnesses, 'fn ' + row['harness'] + '('))
        assert macro_arguments(body, 'kani::assume') == row['assumes'], ('open harness assumptions changed', name)
        seen += len(row['assumes'])
    for name, (kind, index, left, right) in SAMPLES.items():
        assert case_admitted(kind, index, left, right), ('sample outside the case range', name)
        body = strip(item(harnesses, 'fn ' + name + '('))
        expected = 'letheight:usize=kani::any();kani::assume(height>0);' + STEP[kind].format(kind, index, left, right) + ';'
        assert body.endswith('(){' + expected + '}'), ('sample body changed', name, body)
        head = strip(harnesses[:harnesses.index('fn ' + name + '(')])[-80:]
        stubbed = head.endswith('#[kani::stub_verified(node::edges)]')
        assert stubbed == (name in CONTRACT_SAMPLES), ('sample contract stub changed', name)
        seen += 1
    assert strip(item(texts[FACTS], 'pub fn case_admitted(')).endswith('{' + CASE_RANGE + '}'), 'case range changed'
    assert CAMPAIGN in strip(harnesses), 'campaign harness changed'
    seen += 1
    assert len(macro_arguments(strip(harnesses), 'kani::assume')) == seen, 'unlisted assumption in the harness file'
    for key in PROJECTED:
        file, anchor, head = key
        source = (root / 'src/collections' / ('btree_map/' + file if file != 'btree_map.rs' else file)).read_text()
        assert source.count(anchor or head) == 1, ('projected body anchor is ambiguous', key)
        if anchor:
            source = source[source.index(anchor):]
        assert strip(block(source, head)) == BODIES[key], ('projected product body changed', key)
    for theorem in THEOREMS:
        assert 'prooffn' + theorem + '(' in model, ('model theorem missing', theorem)
    assert 'assume(' not in model and 'external_body' not in model and 'admit(' not in model, 'model has an unproved step'
    return dict(statements=rows, samples=SAMPLES, open={name: row['recorded'] for name, row in OPEN.items()}, projected=[' '.join(key) for key in PROJECTED], theorems=THEOREMS,
                pins={name: digest(texts[name]) for name in pins})


def text_controls(root=ROOT):
    """Deliberate defects of part C on copies; each must be refused by `check`."""
    results = []

    def refused(name, change):
        with tempfile.TemporaryDirectory(prefix='jzap-btree-local-') as tmp:
            work = Path(tmp)
            for part in (FACTS, HARNESSES, MODEL, PROOFS):
                (work / part).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(Path(root) / part, work / part)
            for file in ('node.rs', 'bulk.rs', 'entry.rs', 'operations.rs', 'iter.rs', 'view.rs',
                         'view/bplus/fixed/range.rs'):
                (work / 'src/collections/btree_map' / file).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(Path(root) / 'src/collections/btree_map' / file, work / 'src/collections/btree_map' / file)
            shutil.copyfile(Path(root) / 'src/collections/btree_map.rs', work / 'src/collections/btree_map.rs')
            pins, statements = change(work)
            try:
                check(work, pins, statements)
            except AssertionError as error:
                results.append(dict(name=name, refused=True, reason=str(error.args[0])[:120]))
            else:
                results.append(dict(name=name, refused=False))

    def edit(path, old, new):
        text = path.read_text()
        assert text.count(old) == 1, (path, old)
        path.write_text(text.replace(old, new))

    def repin(work):
        return {name: digest((work / name).read_text()) for name in PINS}

    def statement_changed(work):
        edit(work / FACTS, '&& kids_moved(old, mid + 1, right, 0, 11 - mid))', ')')
        return PINS, STATEMENTS
    refused('statement-file-changed', statement_changed)

    def assertion_dropped(work):
        edit(work / HARNESSES, '        assert!(split_post(&old, &left, &upper, mid, internal));\n', '')
        return repin(work), STATEMENTS
    refused('harness-assertion-dropped', assertion_dropped)

    def assumption_added(work):
        edit(work / HARNESSES, '    let mid = node::splitpoint(edge);', '    let mid = node::splitpoint(edge);\n    kani::assume(height == 0);')
        return repin(work), STATEMENTS
    refused('harness-assumption-added', assumption_added)

    def hypothesis_widened(work):
        edit(work / MODEL, 'requires spec_split_post(old, left, right, mid, internal),',
             'requires spec_split_post(old, left, right, mid, internal), mid == 5,')
        return repin(work), STATEMENTS
    refused('model-hypothesis-widened', hypothesis_widened)

    def other_statement_file(work):
        edit(work / MODEL, '#[path = "../../src/collections/btree_map/local_fact_proofs.rs"]',
             '#[path = "../../src/collections/btree_map/local_fact_copy.rs"]')
        return repin(work), STATEMENTS
    refused('model-reads-another-statement-file', other_statement_file)

    def kernel_changed(work):
        edit(work / 'src/collections/btree_map/node.rs', '            fix(right, 0, n);\n        }\n        set_len(right, n);\n        set_len(node, mid);',
             '            fix(right, 1, n);\n        }\n        set_len(right, n);\n        set_len(node, mid);')
        return PINS, STATEMENTS
    refused('product-kernel-changed', kernel_changed)

    def projected_changed(work):
        edit(work / 'src/collections/btree_map.rs', 'let mid = node::splitpoint(cur.index());', 'let mid = node::splitpoint(cur.height());')
        return PINS, STATEMENTS
    refused('projected-body-changed', projected_changed)

    def search_changed(work):
        edit(work / 'src/collections/btree_map.rs', '                while i < count {\n                    match key.cmp(',
             '                while i <= count {\n                    match key.cmp(')
        return PINS, STATEMENTS
    refused('projected-search-body-changed', search_changed)

    def entry_changed(work):
        edit(work / 'src/collections/btree_map/entry.rs', '        let plan = match self.map.plan_insert(self.at) {',
             '        let plan = match self.map.plan_insert(None) {')
        return PINS, STATEMENTS
    refused('projected-entry-body-changed', entry_changed)

    def split_off_changed(work):
        edit(work / 'src/collections/btree_map/operations.rs', '                    a = Some(node::child(left, i));',
             '                    a = Some(node::child(left, add(i, 1)));')
        return PINS, STATEMENTS
    refused('projected-split-off-body-changed', split_off_changed)

    def clone_changed(work):
        edit(work / 'src/collections/btree_map/operations.rs', '            while guard.children <= n {',
             '            while guard.children < n {')
        return PINS, STATEMENTS
    refused('projected-clone-body-changed', clone_changed)

    def fix_changed(work):
        edit(work / 'src/collections/btree_map/node.rs', '    let mut i = from;\n    while i <= to {',
             '    let mut i = from;\n    while i < to {')
        return PINS, STATEMENTS
    refused('projected-fix-body-changed', fix_changed)

    def bulk_start_changed(work):
        edit(work / 'src/collections/btree_map/bulk.rs', '        let mut leaf = None;\n        for pair in source {',
             '        let mut leaf = result.root;\n        for pair in source {')
        return PINS, STATEMENTS
    refused('projected-bulk-start-changed', bulk_start_changed)

    def append_start_changed(work):
        edit(work / 'src/collections/btree_map/bulk.rs', '        let mut leaf = None;\n        struct Repair',
             '        let mut leaf = self.root;\n        struct Repair')
        return PINS, STATEMENTS
    refused('projected-append-start-changed', append_start_changed)

    def remove_at_changed(work):
        edit(work / 'src/collections/btree_map.rs', '                if geometry::consider_left(i)',
             '                if geometry::consider_left(add(i, 1))')
        return PINS, STATEMENTS
    refused('projected-remove-at-body-changed', remove_at_changed)

    def packed_border_changed(work):
        edit(work / 'src/collections/btree_map/bulk.rs', '                while node::len(right) < MIN {',
             '                while node::len(right) < 4 {')
        return PINS, STATEMENTS
    refused('projected-packed-border-body-changed', packed_border_changed)

    def cursor_last_changed(work):
        edit(work / 'src/collections/btree_map/iter.rs', '                Some(Self::new(node, sub(n, 1), 0))',
             '                Some(Self::new(node, n, 0))')
        return PINS, STATEMENTS
    refused('projected-cursor-last-body-changed', cursor_last_changed)

    def cursor_next_changed(work):
        edit(work / 'src/collections/btree_map/iter.rs', '                if i < node::len(p) {\n                    return Some(Self::new(p, i, h));',
             '                if i <= node::len(p) {\n                    return Some(Self::new(p, i, h));')
        return PINS, STATEMENTS
    refused('projected-cursor-next-body-changed', cursor_next_changed)

    def extract_if_changed(work):
        edit(work / 'src/collections/btree_map/operations.rs', '                    let mut tracked = [self.state.front, self.state.back];',
             '                    let mut tracked = [self.state.front, None];')
        return PINS, STATEMENTS
    refused('projected-extract-if-body-changed', extract_if_changed)

    def range_state_changed(work):
        edit(work / 'src/collections/btree_map/operations.rs', '            Bound::Excluded(k) => self.lower(k, false),',
             '            Bound::Excluded(k) => self.lower(k, true),')
        return PINS, STATEMENTS
    refused('projected-range-state-body-changed', range_state_changed)

    def borrow_take_changed(work):
        edit(work / 'src/collections/btree_map/iter.rs', '                        node::child(c.node, if back { c.index() } else { add(c.index(), 1) }),',
             '                        node::child(c.node, c.index()),')
        return PINS, STATEMENTS
    refused('projected-borrow-take-body-changed', borrow_take_changed)

    def advance_owned_changed(work):
        edit(work / 'src/collections/btree_map/iter.rs', '            } else if !back && add(c.index(), 1) < node::len(c.node) {',
             '            } else if !back && c.index() < node::len(c.node) {')
        return PINS, STATEMENTS
    refused('projected-advance-owned-body-changed', advance_owned_changed)

    def as_iter_back_changed(work):
        edit(work / 'src/collections/btree_map/iter.rs', '                    if c.height() == 0 {\n                        c.set_index(add(c.index(), 1));',
             '                    if c.height() > 0 {\n                        c.set_index(add(c.index(), 1));')
        return PINS, STATEMENTS
    refused('projected-borrow-remaining-body-changed', as_iter_back_changed)

    def new_in_changed(work):
        edit(work / 'src/collections/btree_map.rs', '            len: Checked::new(0),\n            policy,\n            marker: PhantomData,',
             '            len: Checked::new(1),\n            policy,\n            marker: PhantomData,')
        return PINS, STATEMENTS
    refused('projected-new-in-body-changed', new_in_changed)

    def root_view_changed(work):
        edit(work / 'src/collections/btree_map.rs', '            height: self.height.get(),\n            marker: PhantomData,\n        })',
             '            height: self.height.get() + 1,\n            marker: PhantomData,\n        })')
        return PINS, STATEMENTS
    refused('projected-root-view-body-changed', root_view_changed)

    def ordered_changed(work):
        edit(work / 'src/collections/btree_map/operations.rs', '                an = p;\n                ai = add(i, i);',
             '                an = p;\n                ai = add(i, add(i, 1));')
        return PINS, STATEMENTS
    refused('projected-ordered-body-changed', ordered_changed)

    # A-iterator (coordinator decision of 2026-12-19, (b)): one body-changed control per new pinned body,
    # each edit made inside its own impl (the eight take steps share their text across impls).
    def edit_after(path, anchor, old, new):
        text = path.read_text()
        assert text.count(anchor) == 1, (path, anchor)
        start = text.index(anchor)
        at = text.index(old, start)
        path.write_text(text[:at] + new + text[at + len(old):])

    iter_rs = 'src/collections/btree_map/iter.rs'
    a_iterator = []
    for ty in ('Iter', 'IterMut', 'Range', 'RangeMut'):
        exact = 'true' if ty in ('Iter', 'IterMut') else 'false'
        other = 'false' if exact == 'true' else 'true'
        a_iterator.append((f'projected-{ty.lower()}-next-body-changed', f"impl<'a, K, V> Iterator for {ty}<'a, K, V> {{",
                           f'take::<{exact}>(false)', f'take::<{other}>(false)'))
        a_iterator.append((f'projected-{ty.lower()}-next-back-body-changed',
                           f"impl<K, V> DoubleEndedIterator for {ty}<'_, K, V> {{",
                           f'take::<{exact}>(true)', f'take::<{other}>(true)'))
    a_iterator += [
        ('projected-iter-clone-body-changed', "impl<K, V> Clone for Iter<'_, K, V> {",
         'state: self.state.clone(),', 'state: BorrowState::empty(),'),
        ('projected-iter-default-body-changed', "impl<K, V> Default for Iter<'_, K, V> {",
         'state: BorrowState::empty(),', 'state: BorrowState::empty().clone(),'),
        ('projected-itermut-default-body-changed', "impl<K, V> Default for IterMut<'_, K, V> {",
         'state: BorrowState::empty(),', 'state: BorrowState::empty().clone(),'),
        ('projected-itermut-fmt-body-changed',
         "impl<K: core::fmt::Debug, V: core::fmt::Debug> core::fmt::Debug for IterMut<'_, K, V> {",
         'state: self.state.clone(),', 'state: BorrowState::empty(),'),
        ('projected-rangemut-fmt-body-changed',
         "impl<K: core::fmt::Debug, V: core::fmt::Debug> core::fmt::Debug for RangeMut<'_, K, V> {",
         'state: self.0.state.clone(),', 'state: BorrowState::empty(),'),
        ('projected-valuesmut-fmt-body-changed', "impl<K, V: core::fmt::Debug> core::fmt::Debug for ValuesMut<'_, K, V> {",
         'state: self.0.state.clone(),', 'state: BorrowState::empty(),'),
        ('projected-take-with-body-changed', 'pub(super) fn take_with(',
         'Self::take_state(&mut self.state, back, retire)', 'Self::take_state(&mut self.state, !back, retire)'),
    ]
    for name, anchor, old, new in a_iterator:
        def changed(work, anchor=anchor, old=old, new=new):
            edit_after(work / iter_rs, anchor, old, new)
            return PINS, STATEMENTS
        refused(name, changed)
    found_slot = [
        ('projected-get-body-changed', 'src/collections/btree_map.rs', 'pub fn get<Q: ?Sized + Ord>(',
         'node::val(c.node, c.index())', 'node::val(c.node, add(c.index(), 1))'),
        ('projected-get-key-value-body-changed', 'src/collections/btree_map.rs', 'pub fn get_key_value<',
         'node::key(c.node, c.index())', 'node::key(c.node, add(c.index(), 1))'),
        ('projected-get-mut-body-changed', 'src/collections/btree_map.rs', 'pub fn get_mut<Q',
         'node::val(c.node, c.index())', 'node::val(c.node, add(c.index(), 1))'),
    ] + [('projected-occupied-' + n.replace('_', '-') + '-body-changed', 'src/collections/btree_map/entry.rs', head,
          'self.at.index()', 'add(self.at.index(), 1)')
         for n, head in (('key', "OccupiedEntry<'a, K, V, P> {\n    pub fn key(&self)"), ('get', 'pub fn get(&self)'),
                         ('get_mut', 'pub fn get_mut(&mut self)'), ('into_mut', 'pub fn into_mut(self)'))]
    found_slot += [
        ('projected-range-clone-body-changed', 'src/collections/btree_map/iter.rs',
         "impl<K, V> Clone for Range<'_, K, V> {", 'Self(self.0.clone())', 'Self(Iter::default())'),
        ('projected-range-size-hint-body-changed', 'src/collections/btree_map/iter.rs',
         "impl<'a, K, V> Iterator for Range<'a, K, V> {", '(0, Some(self.0.state.remaining.get()))', '(0, None)'),
        ('projected-range-mut-size-hint-body-changed', 'src/collections/btree_map/iter.rs',
         "impl<'a, K, V> Iterator for RangeMut<'a, K, V> {", '(0, Some(self.0.state.remaining.get()))', '(0, None)'),
        ('projected-range-default-body-changed', 'src/collections/btree_map/iter.rs',
         "impl<K, V> Default for Range<'_, K, V> {", 'Self(Iter::default())', 'Self(Iter::default().clone())'),
        ('projected-range-mut-default-body-changed', 'src/collections/btree_map/iter.rs',
         "impl<K, V> Default for RangeMut<'_, K, V> {", 'Self(IterMut::default())', 'Self(Default::default())'),
        ('projected-node-len-body-changed', 'src/collections/btree_map/node.rs', 'pub(super) unsafe fn len<K, V>(',
         'usize::from((*node.as_ptr()).len.0)', 'usize::from((*node.as_ptr()).len.0) + 1'),
        ('projected-traversal-requested-node-body-changed', 'src/collections/btree_map/view.rs',
         "impl<'q, 'a, K: Ord + Borrow<Q>, V, I: Copy + Eq, Q: ?Sized + Ord> Traversal<'q, 'a, K, V, I, Q> {", 'self.pending.map(|x| x.0)', 'self.pending.map(|_| None).flatten()'),
        ('projected-fixed-open-leaf-body-changed', 'src/collections/btree_map/view/bplus/fixed/range.rs',
         'fn open_leaf(', 'self.more_leaves = limit == N;', 'self.more_leaves = true;'),
        ('projected-allocated-bytes-body-changed', 'src/collections/btree_map/bulk.rs',
         'unsafe fn allocated_bytes(', 'for i in 0..=node::len(n) {', 'for i in 0..=node::len(n).wrapping_add(1) {'),
        ('projected-pool-retire-body-changed', 'src/collections/btree_map/bulk.rs', POOL,
         'if h == 0 {\n                self.leaves.recycle(n, h)', 'if h <= 1 {\n                self.leaves.recycle(n, h)'),
        ('projected-pool-next-body-changed', 'src/collections/btree_map/bulk.rs', POOL,
         'stream.take_with(false, |n, h| {', 'stream.take_with(true, |n, h| {'),
        ('projected-first-key-value-body-changed', 'src/collections/btree_map.rs', 'pub fn first_key_value(',
         'let c = self.first_cursor()?;', 'let c = self.last_cursor()?;'),
        ('projected-last-key-value-body-changed', 'src/collections/btree_map.rs', 'pub fn last_key_value(',
         'let c = self.last_cursor()?;', 'let c = self.first_cursor()?;'),
        ('projected-clear-body-changed', 'src/collections/btree_map.rs', 'pub fn clear(&mut self)',
         'let root = self.root.take();', 'let root = self.root;'),
        ('projected-destroy-body-changed', 'src/collections/btree_map/node.rs', 'pub(super) unsafe fn destroy<',
         'children: if height == 0 { 0 } else { add(n, 1) },', 'children: if height == 0 { 0 } else { add(n, 2) },'),
        ('projected-node-guard-drain-body-changed', 'src/collections/btree_map/node.rs', NODE_GUARD,
         'while self.children > 0 {', 'while self.children > 1 {'),
        ('projected-node-guard-drop-body-changed', 'src/collections/btree_map/node.rs', NODE_GUARD_DROP,
         'self.0.drain();', ''),
    ]
    for name, file, anchor, old, new in found_slot:
        def changed(work, file=file, anchor=anchor, old=old, new=new):
            edit_after(work / file, anchor, old, new)
            return PINS, STATEMENTS
        refused(name, changed)
    def other_stub(work):
        edit(work / HARNESSES, '#[kani::stub_verified(node::edges)]\nfn sample_merge_internal_deletion_underflow',
             '#[kani::stub_verified(node::fix)]\nfn sample_merge_internal_deletion_underflow')
        return repin(work), STATEMENTS
    refused('sample-stubs-another-function', other_stub)

    def stub_on_a_steal(work):
        edit(work / HARNESSES, '#[kani::unwind(14)]\nfn sample_steal_left_internal_last_pair',
             '#[kani::unwind(14)]\n#[kani::stub_verified(node::edges)]\nfn sample_steal_left_internal_last_pair')
        return repin(work), STATEMENTS
    refused('contract-stub-on-an-unlisted-sample', stub_on_a_steal)
    assert all(row['refused'] for row in results), results
    return results


def measured(command, log, env=None, cwd=ROOT):
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    started = time.time()
    with open(log, 'w') as stream:
        result = subprocess.run(command, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT)
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return result.returncode, Path(log).read_text(), round(time.time() - started, 1), round(max(peak, before) / 1024)


def kani_command(manifest, harness):
    return ['cargo', 'kani', '--manifest-path', str(manifest), '--lib', '--exact', '--harness', PREFIX + harness,
            '-Z', 'unstable-options', '--cbmc-args', '--object-bits', '10']


def run_kani(out=OUT):
    """Each harness alone. A result other than a complete success is a failure."""
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, row in STATEMENTS.items():
        code, log, seconds, peak = measured(kani_command(ROOT / 'Cargo.toml', row['harness']), out / (name + '.kani.log'))
        covers = re.findall(r'(\d+) of (\d+) cover properties satisfied', log)
        passed = (code == 0 and 'VERIFICATION:- SUCCESSFUL' in log
                  and 'Complete - 1 successfully verified harnesses, 0 failures, 1 total.' in log
                  and covers and all(a == b for a, b in covers))
        rows.append(dict(statement=name, harness=PREFIX + row['harness'], passed=bool(passed), seconds=seconds,
                         peak_child_rss_mb=peak, covers=covers,
                         outcome='pass' if passed else 'out-of-memory' if 'out of memory' in log else 'fail'))
    return rows


def run_open(out=OUT):
    """Rerun the harnesses that do not verify; the outcome is recorded, never required."""
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, row in OPEN.items():
        code, log, seconds, peak = measured(kani_command(ROOT / 'Cargo.toml', row['harness']), out / (name + '.kani.log'))
        outcome = ('pass' if code == 0 and 'VERIFICATION:- SUCCESSFUL' in log else
                   'out-of-memory' if 'out of memory' in log else 'fail')
        rows.append(dict(statement=name, outcome=outcome, seconds=seconds, peak_child_rss_mb=peak))
    return rows


def run_samples(out=OUT):
    """The contract proof first, alone; then each sample alone. A pass is evidence for that fixed case only."""
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    command = ['cargo', 'kani', '--lib', '--exact', '--harness', CONTRACT_HARNESS, '-Z', 'unstable-options',
               '-Z', 'function-contracts', '--cbmc-args', '--object-bits', '10']
    code, log, seconds, peak = measured(command, out / 'edges-contract.kani.log')
    contract = (code == 0 and 'VERIFICATION:- SUCCESSFUL' in log
                and 'Complete - 1 successfully verified harnesses, 0 failures, 1 total.' in log)
    rows.append(dict(sample='edges-contract', case=None, passed=bool(contract), seconds=seconds, peak_child_rss_mb=peak,
                     covers=[], outcome='pass' if contract else 'fail'))
    for name, case in SAMPLES.items():
        command = kani_command(ROOT / 'Cargo.toml', name)
        at = command.index('--cbmc-args')
        if name in CONTRACT_SAMPLES:
            if not contract:
                rows.append(dict(sample=name, case=case, passed=False, seconds=0, peak_child_rss_mb=0, covers=[],
                                 outcome='not run: the contract proof did not verify'))
                continue
            command[at:at] = ['-Z', 'function-contracts', '-Z', 'stubbing']
        else:
            command[at:at] = ['--solver', 'kissat']
        code, log, seconds, peak = measured(command, out / (name + '.kani.log'))
        covers = re.findall(r'(\d+) of (\d+) cover properties satisfied', log)
        passed = (code == 0 and 'VERIFICATION:- SUCCESSFUL' in log
                  and 'Complete - 1 successfully verified harnesses, 0 failures, 1 total.' in log
                  and covers and all(int(done) >= 1 for done, _ in covers))
        rows.append(dict(sample=name, case=case, passed=bool(passed), seconds=seconds, peak_child_rss_mb=peak, covers=covers,
                         outcome='pass' if passed else 'out-of-memory' if 'out of memory' in log else 'fail'))
    return rows


def verus_binary():
    sys.path.insert(0, str(ROOT / 'scripts'))
    from verify_direct_verus import executable
    return executable()


def verus_command(entry):
    return [verus_binary(), str(entry), '--crate-type', 'lib', '--crate-name', 'btree_tree_model', '--edition=2024',
            '--no-cheating', '--output-json']


def run_verus(out=OUT, entry=None, name='model'):
    out.mkdir(parents=True, exist_ok=True)
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    started = time.time()
    # The verdict is JSON on stdout; diagnostics go to stderr.
    result = subprocess.run(verus_command(entry or ROOT / MODEL), cwd=ROOT, capture_output=True, text=True)
    seconds = round(time.time() - started, 1)
    peak = round(max(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss, before) / 1024)
    (out / (name + '.verus.json')).write_text(result.stdout)
    (out / (name + '.verus.log')).write_text(result.stderr)
    try:
        verdict = json.loads(result.stdout)['verification-results']
    except (ValueError, KeyError):
        verdict = dict(success=False, verified=0, errors=None)
    return dict(exit_code=result.returncode, seconds=seconds, peak_child_rss_mb=peak, verified=verdict.get('verified'),
                errors=verdict.get('errors'), vir_error=bool(verdict.get('encountered-vir-error')),
                success=bool(result.returncode == 0 and verdict.get('success') and verdict.get('errors') == 0))


# Part A defects: a changed product kernel in a copy; the named harness must
# report a failed check (a compile error or a resource failure is not a detection).
KANI_CONTROLS = [
    ('link-writes-parent-index-zero', 'link', 'node.rs', '(*child.as_ptr()).parent_idx = i as u16;',
     '(*child.as_ptr()).parent_idx = 0;'),
    ('move-suffix-skips-the-relink', 'move-suffix', 'node.rs', '            fix(right, 1, n);\n        }\n        set_len(left, index);',
     '            fix(right, 2, n);\n        }\n        set_len(left, index);'),
    ('remove-leaf-keeps-the-count', 'remove-leaf', 'node.rs', '        set_len(node, super::geometry::remove_span(n, i).2);',
     '        set_len(node, n);'),
    ('split-links-from-edge-one', 'split', 'node.rs', '            fix(right, 0, n);\n        }\n        set_len(right, n);\n        set_len(node, mid);',
     '            fix(right, 1, n);\n        }\n        set_len(right, n);\n        set_len(node, mid);'),
    ('split-keeps-one-more-pair', 'split', 'node.rs', '        set_len(right, n);\n        set_len(node, mid);',
     '        set_len(right, n);\n        set_len(node, add(mid, 1));'),
    ('insert-skips-the-relink', 'insert', 'node.rs', '            fix(node, after, super::geometry::insert_span(n, i).2);',
     '            fix(node, add(after, 1), super::geometry::insert_span(n, i).2);'),
    ('merge-forgets-the-right-pairs', 'merge-leaves', 'node.rs', '        set_len(left, super::geometry::merge_span(l, r).1);',
     '        set_len(left, l);'),
    ('steal-left-keeps-the-left-count', 'steal-left-leaves', 'node.rs', '        set_len(left, l);\n        set_len(right, super::geometry::steal_left_span(left_count, r).1);',
     '        set_len(left, left_count);\n        set_len(right, super::geometry::steal_left_span(left_count, r).1);'),
    ('steal-right-keeps-the-right-count', 'steal-right-leaves', 'node.rs', '        set_len(right, super::geometry::steal_right_span(l, r).1);',
     '        set_len(right, r);'),
    ('root-link-wrong-index', 'root-link', 'node.rs', '        (*child.as_ptr()).parent_idx = i as u16;',
     '        (*child.as_ptr()).parent_idx = add(i, 1) as u16;'),
]
# Part B and C defects: a weakened statement or model in a copy; Verus must
# report at least one error (not a syntax or type error).
VERUS_CONTROLS = [
    # Iterator model (part E): each defect leaves a tracked or stepped cursor outside the tree.
    ('merge-leaves-right-cursors', MODEL,
     "    if c.id == ids(seq![s + 1]) { Cur { id: ids(seq![s]), idx: l + 1 + c.idx, ht: (h - 1) as nat } }",
     "    if c.id == ids(seq![s + 1]) { c }"),
    ('leaf-removal-keeps-later-indices', MODEL,
     "    if c.id == ids(Seq::empty()) && c.idx > j { Cur",
     "    if c.id == ids(Seq::empty()) && c.idx > j + 1 { Cur"),
    ('next-climbs-past-the-last-pair', MODEL,
     "        else if i < at(t, p).count { Some((p, i)) } else { climb(t, p, back) }",
     "        else if i <= at(t, p).count { Some((p, i)) } else { climb(t, p, back) }"),
    ('steal-right-separator-at-the-parent-height', MODEL,
     "Cur { id: ids(seq![s]), idx: p.kids[s as int].count, ht: (h - 1) as nat } }",
     "Cur { id: ids(seq![s]), idx: p.kids[s as int].count, ht: h } }"),
    ('swap-keeps-the-predecessor-cursor', MODEL,
     "idx: rp[h as int], ht: 0 }) { c } else { tr }",
     "idx: rp[h as int], ht: 0 }) { tr } else { tr }"),
    ('parent-walk-without-a-root', MODEL,
     "    par(ids(Seq::empty())) is None\n        && forall|q: Seq<nat>|",
     "    true\n        && forall|q: Seq<nat>|"),
    ('take-keeps-the-taken-front', MODEL,
     "            else { Ends { front: cur_next(t, h, ids, c), back: st.back } },",
     "            else { Ends { front: Some(c), back: st.back } },"),
    # Rank model (part F): each defect moves an iterator edge off the remaining ranks.
    ('borrowed-front-descends-into-the-taken-child', MODEL,
     "        Some(((q, i), if last { (q, i) } else { bedge(t, h, q.push(if back { i } else { i + 1 }), back) }))",
     "        Some(((q, i), if last { (q, i) } else { bedge(t, h, q.push(i), back) }))"),
    ('leaf-edge-front-does-not-advance', MODEL,
     "        Some(((q, i), (q, i + 1)))",
     "        Some(((q, i), (q, i)))"),
    ('drop-skip-one-past-the-remaining', MODEL,
     "            at(t, qf).count - i - 1 } else { prank(t, h, qb, j) - prank(t, h, qf, i) },",
     "            at(t, qf).count - i - 1 } else { prank(t, h, qb, j) - prank(t, h, qf, i) + 1 },"),
    ('as-iter-back-edge-before-the-pair', MODEL,
     "        let bj: nat = if qb.len() == h { j + 1 } else { j };",
     "        let bj: nat = if qb.len() == h { j } else { j };"),
    ('back-edge-at-the-leaf-start', MODEL,
     "    (d, if back { at(t, d).count } else { 0 })",
     "    (d, if back { 0 } else { 0 })"),
    ('owned-count-one-past-the-back', MODEL,
     "            && prank(t, h, qf, i) + rem == prank(t, h, qb, j) + 1)",
     "            && prank(t, h, qf, i) + rem == prank(t, h, qb, j) + 2)"),
    # Literal model (part G): each defect claims a literal word the source does not give.
    ('cursor-index-below-ten', MODEL, "    ensures c.idx < 11, c.ht <= h,", "    ensures c.idx < 10, c.ht <= h,"),
    ('empty-state-with-a-pair-remaining', MODEL,
     "    ensures state_ok(t, h, ids, Ends { front: None, back: None }), own_inv(t, h, qf, i, qb, j, 0),",
     "    ensures state_ok(t, h, ids, Ends { front: None, back: None }), own_inv(t, h, qf, i, qb, j, 1),"),
    ('peek-with-two-remaining', MODEL,
     "        own_inv(t, h, qf, i, qf, i, if rem > 0 { 1 } else { 0 }),",
     "        own_inv(t, h, qf, i, qf, i, if rem > 0 { 2 } else { 0 }),"),
    ('peek-back-at-the-state-back', MODEL,
     "    ensures state_ok(t, h, ids, Ends { front: st.front, back: st.front }),",
     "    ensures state_ok(t, h, ids, Ends { front: st.front, back: st.front }), st.front == st.back,"),
    ('interval-child-two-past-the-pair', MODEL,
     "        c.ht > 0 ==> npath(t, h, q.push(c.idx)) && npath(t, h, q.push(c.idx + 1)),",
     "        c.ht > 0 ==> npath(t, h, q.push(c.idx)) && npath(t, h, q.push(c.idx + 2)),"),
    ('interval-count-below-eleven', MODEL,
     "    ensures c.idx < at(t, q).count, at(t, q).count <= 11, (c.ht > 0) == (q.len() < h),",
     "    ensures c.idx < at(t, q).count, at(t, q).count <= 10, (c.ht > 0) == (q.len() < h),"),
    ('view-child-past-the-count', MODEL,
     "    requires valid(t, h, true), view_at(t, h, ids, id, ht, q), ht > 0, index <= at(t, q).count,",
     "    requires valid(t, h, true), view_at(t, h, ids, id, ht, q), ht > 0, index <= at(t, q).count + 1,"),
    ('view-child-keeps-the-height', MODEL,
     "        view_at(t, h, ids, ids(q.push(index)), (ht - 1) as nat, q.push(index)),",
     "        view_at(t, h, ids, ids(q.push(index)), ht, q.push(index)),"),
    ('view-count-below-eleven', MODEL, "    ensures at(t, q).count <= 11,\n{\n    valid_is_loose(t, h, true);\n    at_loose(t, h, q);\n}\n\n/// `NodeView::child`",
     "    ensures at(t, q).count <= 10,\n{\n    valid_is_loose(t, h, true);\n    at_loose(t, h, q);\n}\n\n/// `NodeView::child`"),
    ('search-level-count-below-eleven', MODEL,
     "        npath(t, h, q) && q.len() == k && k <= h && at(t, q).count <= 11\n",
     "        npath(t, h, q) && q.len() == k && k <= h && at(t, q).count <= 10\n"),
    ('search-found-index-past-the-pair', MODEL,
     "            names(t, h, ids, Cur { id: ids(q), idx: p[p.len() - 1], ht: (h - q.len()) as nat }, q)",
     "            names(t, h, ids, Cur { id: ids(q), idx: p[p.len() - 1] + 1, ht: (h - q.len()) as nat }, q)"),
    ('parent-index-below-the-count', MODEL,
     "                && q[q.len() - 1] <= at(t, p).count && at(t, p).count <= 11",
     "                && q[q.len() - 1] < at(t, p).count && at(t, p).count <= 11"),
    ('count-prefix-below-the-tree', MODEL,
     "        at(t, q).count + kpairs(at(t, q).kids, (h - q.len() - 1) as nat, j) <= pairs(t, h),",
     "        at(t, q).count + kpairs(at(t, q).kids, (h - q.len() - 1) as nat, j) < pairs(t, h),"),
    ('first-names-above-the-leaf', MODEL,
     "        Some((d, j)) => names(t, h, ids, Cur { id: ids(d), idx: j, ht: 0 }, d) && at(t, d).count <= 11,",
     "        Some((d, j)) => names(t, h, ids, Cur { id: ids(d), idx: j, ht: 1 }, d) && at(t, d).count <= 11,"),
    # Retire model (part K, retire_chain): each defect re-reads or re-retires a node of the
    # retired set, or passes a retire walk a height other than the node's own.
    ('front-walk-retires-the-stop-node', MODEL,
     "q2.len() < p.len() <= qf.len() && p == qf.subrange(0, p.len() as int)",
     "q2.len() <= p.len() <= qf.len() && p == qf.subrange(0, p.len() as int)"),
    ('back-walk-retires-the-stop-node', MODEL,
     "q2.len() < p.len() <= qb.len() && p == qb.subrange(0, p.len() as int)",
     "q2.len() <= p.len() <= qb.len() && p == qb.subrange(0, p.len() as int)"),
    ('front-step-reads-a-stale-retired-set', MODEL,
     "rem > 1, dead_ok(t, h, r, prank(t, h, qf, i), prank(t, h, qb, j)),",
     "rem > 1, dead_ok(t, h, r, prank(t, h, qf, i) + 1, prank(t, h, qb, j)),"),
    ('back-step-reads-a-stale-retired-set', MODEL,
     "1 < rem, dead_ok(t, h, r, prank(t, h, qf, i), prank(t, h, qb, j)),",
     "1 < rem, dead_ok(t, h, r, prank(t, h, qf, i), (prank(t, h, qb, j) - 1) as nat),"),
    ('last-walk-with-a-stale-retired-set', MODEL,
     "        dead_ok(t, h, r, prank(t, h, q, i), prank(t, h, q, i)),",
     "        dead_ok(t, h, r, prank(t, h, q, i) + 1, prank(t, h, q, i) + 1),"),
    # Destruction model (part L, owner decision of 2026-12-21): each defect owns past the prefix,
    # skips or re-destroys a child, drops the wrong pair, frees before the last pair or frees twice.
    ('guard-owns-past-the-pairs', MODEL,
     '        gok(x, hx, q, at(x, q).count, at(x, q).kids.len(), fr, dr),',
     '        gok(x, hx, q, at(x, q).count + 1, at(x, q).kids.len(), fr, dr),'),
    ('child-subtree-at-the-parent-height', MODEL,
     '        forall|j: int| 0 <= j < at(x, q).kids.len() ==> loose(#[trigger] at(x, q).kids[j], (hx - q.len() - 1) as nat),',
     '        forall|j: int| 0 <= j < at(x, q).kids.len() ==> loose(#[trigger] at(x, q).kids[j], (hx - q.len()) as nat),'),
    ('disjoint-children-without-the-second-path', MODEL,
     '    requires ext(q.push(j), r), ext(q.push(k), r),\n    ensures j == k,',
     '    requires ext(q.push(j), r),\n    ensures j == k,'),
    ('below-without-the-middle-path', MODEL,
     '    requires ext(q, s), ext(s, r),\n    ensures ext(q, r),',
     '    requires ext(q, s),\n    ensures ext(q, r),'),
    ('child-path-is-its-parent', MODEL,
     '    ensures ext(q, q.push(j)), !ext(q.push(j), q),',
     '    ensures ext(q, q.push(j)), ext(q.push(j), q),'),
    ('destroy-the-wrong-child', MODEL,
     '        untouched(fr, dr, q.push((c - 1) as nat)),\n{',
     '        untouched(fr, dr, q.push(c)),\n{'),
    ('child-destroy-touches-the-parent', MODEL,
     '        frame(fr, dr, fr2, dr2, q.push((c - 1) as nat)),\n',
     '        true,\n'),
    ('drop-the-wrong-pair', MODEL,
     '        !dr.contains((q, (p - 1) as nat)),\n        !fr.contains(q),',
     '        !dr.contains((q, p)),\n        !fr.contains(q),'),
    ('free-before-the-last-pair', MODEL,
     '    requires shape(x, hx), gok(x, hx, q, 0, 0, fr, dr),',
     '    requires shape(x, hx), gok(x, hx, q, 1, 0, fr, dr),'),
    ('guard-node-may-already-be-freed', MODEL,
     '        && !fr.contains(q)\n        && (forall|i: nat| i < p',
     '        && (forall|i: nat| i < p'),
    ('cleanup-with-a-skipped-child', MODEL,
     '        && (forall|j: nat| c <= j < at(x, q).kids.len() ==> gone(',
     '        && (forall|j: nat| c < j < at(x, q).kids.len() ==> gone('),
    ('retire-height-from-the-leaf', MODEL,
     "pub open spec fn walk_ht(h: nat, q: Seq<nat>, k: nat) -> nat { ((h - q.len()) as nat + k) as nat }",
     "pub open spec fn walk_ht(h: nat, q: Seq<nat>, k: nat) -> nat { k }"),
    ('insert-cursor-at-the-pair-count', MODEL,
     "        npath(u, h2, q) && q.len() == h2 && at(u, q) == p && i < p.count",
     "        npath(u, h2, q) && q.len() == h2 && at(u, q) == p && i + 1 < p.count"),
    ('border-repair-stops-at-five', MODEL, "        if n.count >= 6 { p }", "        if n.count >= 5 { p }"),
    ('packed-steals-stop-at-four', MODEL, "    if k == 0 || p.kids[i + 1 as int].count >= 5 { p } else",
     "    if k == 0 || p.kids[i + 1 as int].count >= 4 { p } else"),
    ('predecessor-descends-the-first-edge', MODEL,
     "    if h == 0 { seq![(t.count - 1) as nat] } else { seq![t.count] + last_path(t.kids[t.count as int], (h - 1) as nat) }",
     "    if h == 0 { seq![(t.count - 1) as nat] } else { seq![t.count] + last_path(t.kids[0], (h - 1) as nat) }"),
    ('first-push-into-a-full-leaf', MODEL, "    ensures packed(m_insert(Tree { count: 0, kids: Seq::empty() }, 0, None), 0),",
     "    ensures packed(m_insert(Tree { count: 11, kids: Seq::empty() }, 0, None), 0),"),
    ('clone-links-the-next-child', MODEL,
     "    if k == 0 { t } else { m_link(links(t, s, (k - 1) as nat), (k - 1) as nat, m_clone(s.kids[k - 1])) }",
     "    if k == 0 { t } else { m_link(links(t, s, (k - 1) as nat), (k - 1) as nat, m_clone(s.kids[k as int])) }"),
    ('split-path-steps-past-the-count', MODEL, "    if i < count && below(h, i) { lscan(count, i + 1, h, below) } else { i }",
     "    if i <= count && below(h, i) { lscan(count, i + 1, h, below) } else { i }"),
    ('move-suffix-model-drops-the-boundary-child', MODEL,
     "         Tree { count: (t.count - i) as nat, kids: seq![r0] + t.kids.subrange(i + 1 as int, t.kids.len() as int) })",
     "         Tree { count: (t.count - i) as nat, kids: t.kids.subrange(i + 1 as int, t.kids.len() as int) })"),
    ('returned-pair-claimed-one-further', MODEL,
     "        Ins::Split(l, r) => if e <= splitpoint(e) { e < l.count } else",
     "        Ins::Split(l, r) => if e <= splitpoint(e) { e + 1 < l.count } else"),
    ('search-steps-past-the-count', MODEL, "    if i < count {\n        match reply(h, i) {\n            Reply::Equal => (i, true),",
     "    if i <= count {\n        match reply(h, i) {\n            Reply::Equal => (i, true),"),
    ('search-descends-past-the-last-edge', MODEL,
     "        Searched::Edge(seq![i])\n    } else {\n        match m_search(t.kids[i as int], (h - 1) as nat, reply) {",
     "        Searched::Edge(seq![i])\n    } else {\n        match m_search(t.kids[(i + 1) as int], (h - 1) as nat, reply) {"),
    ('split-loses-the-boundary-child', MODEL,
     "         Tree { count: (t.count - i) as nat, kids: seq![rc] + t.kids.subrange((i + 1) as int, t.kids.len() as int) })",
     "         Tree { count: (t.count - i) as nat, kids: t.kids.subrange((i + 1) as int, t.kids.len() as int) })"),
    ('removal-floor-lowered', MODEL, "    t.count <= 11 && (root || t.count >= 4)\n", "    t.count <= 11 && (root || t.count >= 3)\n"),
    ('removal-keeps-the-leaf-pair', MODEL, "    if h == 0 { Tree { count: (t.count - 1) as nat, kids: t.kids } }",
     "    if h == 0 { Tree { count: t.count, kids: t.kids } }"),
    ('map-words-packed-height-without-full-left-children', MODEL,
     '            && (forall|i: int| 0 <= i < t.count ==> full(#[trigger] t.kids[i], (h - 1) as nat))\n', ''),
    ('model-drops-the-height-refusal', MODEL, '        ins(t, h, path) is Split ==> h < bits - 1,\n', ''),
    ('map-words-split-keeps-the-moved-pair', MODEL,
     '    ensures pairs(m_split(t, mid).0, h) + pairs(m_split(t, mid).1, h) + 1 == pairs(t, h),',
     '    ensures pairs(m_split(t, mid).0, h) + pairs(m_split(t, mid).1, h) == pairs(t, h),'),
    ('map-words-pillar-holds-a-pair', MODEL, "    if h == 0 { Tree { count: 0, kids: Seq::empty() } }\n    else { Tree { count: 0, kids: seq![pillar((h - 1) as nat)] } }",
     "    if h == 0 { Tree { count: 1, kids: Seq::empty() } }\n    else { Tree { count: 0, kids: seq![pillar((h - 1) as nat)] } }"),
    ('statement-without-upper-children', FACTS, '            && spec_kids_moved(old, mid + 1, right, 0, 11 - mid))', '            )'),
    ('statement-without-right-child', FACTS, '            && new.kids[i + 1] == right && new.kid_count[i + 1] == right_count\n', ''),
    ('model-without-occupancy-of-split', MODEL, '    requires valid(t, h, root), t.count == 11, 4 <= mid <= 6,',
     '    requires valid(t, h, root), 4 <= mid <= 6,'),
    ('model-invariant-floor-raised', MODEL, 't.count <= 11 && (root || t.count >= 5)', 't.count <= 11 && (root || t.count >= 6)'),
    ('model-without-count-bound', MODEL, 't.count <= 11 && (root || t.count >= 5)', '(root || t.count >= 5)'),
    ('model-push-into-full-node', MODEL, 'None => if t.count < 11 { Some(m_insert(t, t.count, Some(pillar((h - 1) as nat)))) } else { None },',
     'None => if t.count <= 11 { Some(m_insert(t, t.count, Some(pillar((h - 1) as nat)))) } else { None },'),
    ('model-merge-of-an-overfull-pair', MODEL, '        p.kids[i as int].count + p.kids[i + 1 as int].count + 1 <= 11,\n    ensures loose(m_merge(p, i), h),',
     '        p.kids[i as int].count + p.kids[i + 1 as int].count <= 11,\n    ensures loose(m_merge(p, i), h),'),
    ('model-steal-from-an-empty-left-child', MODEL, '        p.kids[i as int].count > 0, p.kids[i + 1 as int].count < 11,\n    ensures loose(m_steal_left(p, i), h),',
     '        p.kids[i + 1 as int].count < 11,\n    ensures loose(m_steal_left(p, i), h),'),
    ('predicate-ignores-distinct-children', FACTS, '    kids_distinct(n)\n}', '    true\n}'),
    ('node-condition-without-distinct-children', FACTS, '        && spec_kids_distinct(n))\n}', '        )\n}'),
    ('predicate-skips-last-edge', FACTS, '    while i <= n.count {', '    while i < n.count {'),
]


def solver_controls(out=OUT, kani=True, verus=True):
    out.mkdir(parents=True, exist_ok=True)
    results = []
    if kani:
        for name, statement, file, old, new in KANI_CONTROLS:
            with tempfile.TemporaryDirectory(prefix='jzap-btree-local-') as tmp:
                work = Path(tmp)
                shutil.copytree(ROOT / 'src', work / 'src')
                shutil.copytree(ROOT / 'examples', work / 'examples')
                for file_name in ('Cargo.toml', 'Cargo.lock'):
                    shutil.copyfile(ROOT / file_name, work / file_name)
                path = work / 'src/collections/btree_map' / file
                text = path.read_text()
                assert text.count(old) == 1, (name, 'mutation target is not unique')
                path.write_text(text.replace(old, new))
                code, log, seconds, peak = measured(
                    kani_command(work / 'Cargo.toml', STATEMENTS[statement]['harness']), out / (name + '.kani.log'),
                    env=dict(os.environ, CARGO_TARGET_DIR=str(ROOT / 'target/kani-btree-local-controls')))
                detected = (code != 0 and 'VERIFICATION:- FAILED' in log and 'Failed Checks:' in log
                            and 'error[E' not in log and 'out of memory' not in log and 'CBMC failed' not in log)
                results.append(dict(name=name, part='A', tool='kani', detected=bool(detected), seconds=seconds,
                                    peak_child_rss_mb=peak))
    if verus:
        for name, file, old, new in VERUS_CONTROLS:
            with tempfile.TemporaryDirectory(prefix='jzap-btree-local-') as tmp:
                work = Path(tmp)
                for part in (FACTS, MODEL):
                    (work / part).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(ROOT / part, work / part)
                text = (work / file).read_text()
                assert text.count(old) == 1, (name, 'mutation target is not unique')
                (work / file).write_text(text.replace(old, new))
                row = run_verus(out, work / MODEL, name)
                detected = (row['exit_code'] != 0 and isinstance(row['errors'], int) and row['errors'] > 0
                            and not row['vir_error'])
                results.append(dict(name=name, part='C' if file == FACTS else 'B', tool='verus', detected=bool(detected),
                                    errors=row['errors'], verified=row['verified'], seconds=row['seconds']))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kani', action='store_true', help='run each node-local harness alone')
    parser.add_argument('--verus', action='store_true', help='run the tree model')
    parser.add_argument('--controls', action='store_true', help='run the deliberate defects of the selected parts')
    parser.add_argument('--samples', action='store_true', help='run the samples of the internal-children forms (Kissat)')
    parser.add_argument('--open', action='store_true', help='rerun the harnesses listed as not verifying')
    parser.add_argument('--pins', action='store_true', help='print the current digests and exit')
    args = parser.parse_args()
    if args.pins:
        print(json.dumps({name: digest((ROOT / name).read_text()) for name in PINS}, indent=1))
        return 0
    report = dict(connection=check(), text_controls=text_controls() if args.controls else None)
    failures = []
    if args.kani:
        report['kani'] = run_kani()
        failures += [row for row in report['kani'] if not row['passed']]
    if args.verus:
        report['verus'] = run_verus()
        if not (report['verus']['success'] and report['verus']['verified'] >= MINIMUM_VERIFIED):
            failures.append(report['verus'])
    if args.controls and (args.kani or args.verus):
        report['solver_controls'] = solver_controls(kani=args.kani, verus=args.verus)
        failures += [row for row in report['solver_controls'] if not row['detected']]
    if args.samples:
        report['samples'] = run_samples()
        failures += [row for row in report['samples'] if not row['passed']]
    if args.open:
        report['open_runs'] = run_open()
    report['status'] = 'fail' if failures else 'pass'
    report['complete'] = bool(args.kani and args.verus and args.controls and not failures)
    report['basis'] = 'granted per contract by scripts/btree_rowcheck.py from this receipt'
    OUT.mkdir(parents=True, exist_ok=True)
    # A samples-only run keeps its own receipt, so it does not replace the local-step receipt.
    name = 'samples-summary.json' if args.samples and not (args.kani or args.verus or args.controls) else 'summary.json'
    (OUT / name).write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({key: value for key, value in report.items() if key != 'connection'}, indent=1))
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
