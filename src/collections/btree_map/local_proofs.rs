//! Issue #16 unit 3, part A: node-local steps of the real node kernels.
//!
//! Each harness builds one node neighbourhood on real allocations (the node,
//! its children when it is internal, and the node an operation adds), with
//! every header word that the kernel may not rely on left arbitrary, runs the
//! real kernel once and asserts the statement of `local_fact_proofs.rs` on
//! snapshots taken before and after. The node's height is a free `usize`:
//! only `height > 0` decides the node kind, and the children are built for
//! `height - 1`. Nothing outside the neighbourhood is allocated, so an access
//! to any other node (a grandchild, the parent) fails in Kani; the header
//! words of the neighbourhood that must not change are asserted equal.
use super::super::node::{self, Link};
use super::local_facts::{
    Node, case_admitted, insert_post, link_post, merge_post, move_suffix_post, node_ok, remove_leaf_post,
    split_post, steal_left_post, steal_right_post,
};
use crate::budget::Unmetered;
use core::ptr::{NonNull, addr_of_mut};

type Ref = Link<(), ()>;

fn id(node: Ref) -> usize {
    node.as_ptr() as usize
}

/// Reads the header of `node` and, for an internal node, edges `0..=count`
/// with the header words of the children they name.
unsafe fn snapshot(node: Ref, internal: bool) -> Node {
    // SAFETY: the harness owns the node; an internal node has its edges up to
    // the stored count written by the fixture or by the kernel under test.
    unsafe {
        let mut out = Node {
            id: id(node),
            count: node::len(node),
            parent: match (*node.as_ptr()).parent {
                Some(parent) => id(parent),
                None => 0,
            },
            parent_idx: usize::from((*node.as_ptr()).parent_idx),
            kids: [0; 12],
            kid_count: [0; 12],
            linked: [false; 12],
        };
        if internal {
            let mut i = 0;
            while i < 12 && i <= out.count {
                let child = node::child(node, i);
                out.kids[i] = id(child);
                out.kid_count[i] = node::len(child);
                out.linked[i] = (*child.as_ptr()).parent == Some(node)
                    && usize::from((*child.as_ptr()).parent_idx) == i;
                i += 1;
            }
        }
        out
    }
}

/// A fresh node of the kind of `height` with an arbitrary count word.
fn detached(height: usize, count: usize) -> Option<Ref> {
    // The two kinds are allocated on separate paths, each with a fixed layout.
    let node = if height > 0 {
        node::allocate::<(), (), _>(1, &Unmetered).ok()?
    } else {
        node::allocate::<(), (), _>(0, &Unmetered).ok()?
    };
    // SAFETY: fresh node; the pairs are zero-sized, so any count is initialized.
    unsafe { node::set_len(node, count) };
    Some(node)
}

/// Header storage of the children of one neighbourhood. A kernel reads and
/// writes only the header of a child, so a child is its header alone; every
/// header of the pool is compared before and after the kernel (`counts`).
/// The storage is untyped words (two per header of zero-sized pairs): CBMC
/// 6.11 aborts on an array of structs that hold zero-sized arrays.
type Pool = [u64; 26];
const _: () =
    assert!(size_of::<node::Leaf<(), ()>>() == 16 && align_of::<node::Leaf<(), ()>>() == 8);

/// The header at `slot` of the pool.
unsafe fn header(pool: *mut Pool, slot: usize) -> Ref {
    // SAFETY: `slot < 13`, so the two words of the header are inside the pool.
    unsafe { NonNull::new_unchecked(pool.cast::<u64>().add(slot * 2).cast()) }
}

/// Child `slot` of the pool: no parent, an arbitrary count of at most eleven.
unsafe fn pooled(pool: *mut Pool, slot: usize) -> Ref {
    let count: usize = kani::any();
    kani::assume(count <= 11);
    // SAFETY: `slot < 13`; header fields are written before any read.
    unsafe {
        let child = header(pool, slot);
        addr_of_mut!((*child.as_ptr()).parent).write(None);
        addr_of_mut!((*child.as_ptr()).parent_idx).write(0);
        node::set_len(child, count);
        child
    }
}

/// The count words of all thirteen pool headers.
unsafe fn counts(pool: *mut Pool) -> [usize; 13] {
    let mut out = [0; 13];
    let mut slot = 0;
    while slot < 13 {
        // SAFETY: every pool header was initialized by `neighbourhood`.
        out[slot] = unsafe { node::len(header(pool, slot)) };
        slot += 1;
    }
    out
}

/// Element-wise equality of two count snapshots.
fn unchanged(after: &[usize; 13], before: &[usize; 13]) -> bool {
    let mut slot = 0;
    while slot < 13 {
        if after[slot] != before[slot] {
            return false;
        }
        slot += 1;
    }
    true
}

/// A node of `count` pairs at `height` under the node-local condition: when
/// internal, edges `0..=count` name pool children `0..=count`. Every pool
/// header is initialized. The node's own parent words are arbitrary and are
/// not dereferenceable.
unsafe fn neighbourhood(height: usize, count: usize, pool: *mut Pool) -> Option<Ref> {
    let node = detached(height, count)?;
    let mut slot = 0;
    while slot < 13 {
        // SAFETY: slot inside the pool.
        let child = unsafe { pooled(pool, slot) };
        if height > 0 && slot <= count {
            // SAFETY: internal node, edge inside the twelve slots.
            unsafe { node::set_child(node, slot, child) };
        }
        slot += 1;
    }
    let parent: usize = kani::any();
    let parent_idx: u16 = kani::any();
    // SAFETY: header words only; the address is never dereferenced.
    unsafe {
        (*node.as_ptr()).parent = NonNull::new(core::ptr::without_provenance_mut(parent));
        (*node.as_ptr()).parent_idx = parent_idx;
    }
    Some(node)
}

/// `node::split` on a full node of any height keeps the node-local condition
/// of both halves and moves exactly the upper children.
#[kani::proof]
#[kani::unwind(14)]
fn local_split_keeps_the_node_condition() {
    let height: usize = kani::any();
    let edge: usize = kani::any();
    let internal = height > 0;
    let mid = node::splitpoint(edge);
    let mut pool: Pool = [0; 26];
    // SAFETY: the neighbourhood is the kernel's documented precondition.
    unsafe {
        let Some(node) = neighbourhood(height, 11, &mut pool) else {
            return;
        };
        let Some(right) = detached(height, 0) else {
            return;
        };
        let old = snapshot(node, internal);
        let before = counts(&mut pool);
        assert!(node_ok(&old, internal));
        let _pair = node::split(node, mid, right, height);
        let left = snapshot(node, internal);
        let upper = snapshot(right, internal);
        assert!(split_post(&old, &left, &upper, mid, internal));
        assert!(upper.parent == 0 && upper.parent_idx == 0);
        assert!(unchanged(&counts(&mut pool), &before));
    }
    kani::cover!(internal);
    kani::cover!(!internal);
}

/// `node::insert` into a node that is not full, at any height and edge, keeps
/// the node-local condition and links the new right child.
#[kani::proof]
#[kani::unwind(14)]
fn local_insert_keeps_the_node_condition() {
    let height: usize = kani::any();
    let count: usize = kani::any();
    let index: usize = kani::any();
    kani::assume(count < 11 && index <= count);
    let internal = height > 0;
    let mut pool: Pool = [0; 26];
    // SAFETY: the neighbourhood is the kernel's documented precondition.
    unsafe {
        let Some(node) = neighbourhood(height, count, &mut pool) else {
            return;
        };
        // The inserted child is pool header twelve, which no edge names yet.
        let right = if internal {
            Some(header(&mut pool, 12))
        } else {
            None
        };
        let old = snapshot(node, internal);
        let before = counts(&mut pool);
        assert!(node_ok(&old, internal));
        node::insert(node, index, (), (), right);
        let new = snapshot(node, internal);
        let (right_id, right_len) = match right {
            Some(right) => (id(right), before[12]),
            None => (0, 0),
        };
        assert!(insert_post(
            &old, &new, index, right_id, right_len, internal
        ));
        assert!(unchanged(&counts(&mut pool), &before));
    }
    kani::cover!(internal && index < count);
    kani::cover!(!internal);
}

/// `node::move_suffix` at any height and edge index moves the pairs after the
/// edge and, when internal, the children after it to the empty pillar node,
/// whose edge zero keeps its boundary child.
#[kani::proof]
#[kani::unwind(14)]
fn local_move_suffix_keeps_the_node_condition() {
    let height: usize = kani::any();
    let count: usize = kani::any();
    let index: usize = kani::any();
    kani::assume(count <= 11 && index <= count);
    let internal = height > 0;
    let mut pool: Pool = [0; 26];
    // SAFETY: the neighbourhood and the pillar node are the kernel's documented precondition.
    unsafe {
        let Some(left) = neighbourhood(height, count, &mut pool) else {
            return;
        };
        let Some(right) = detached(height, 0) else {
            return;
        };
        if internal {
            // The boundary child is pool header twelve, which no edge of `left` names.
            node::set_child(right, 0, header(&mut pool, 12));
        }
        let old_left = snapshot(left, internal);
        let old_right = snapshot(right, internal);
        let before = counts(&mut pool);
        assert!(node_ok(&old_left, internal) && node_ok(&old_right, internal));
        node::move_suffix(left, index, right, height);
        let new_left = snapshot(left, internal);
        let new_right = snapshot(right, internal);
        assert!(move_suffix_post(
            &old_left, &old_right, &new_left, &new_right, index, internal
        ));
        assert!(unchanged(&counts(&mut pool), &before));
    }
    kani::cover!(internal && index < count);
    kani::cover!(!internal);
}

/// `node::remove_leaf` on a leaf at any index below its count removes one
/// pair and keeps the header. The literal height is the whole case: the
/// kernel's contract is a leaf slot.
#[kani::proof]
#[kani::unwind(14)]
fn local_remove_leaf_keeps_the_node_condition() {
    let count: usize = kani::any();
    let index: usize = kani::any();
    kani::assume(count <= 11 && index < count);
    let mut pool: Pool = [0; 26];
    // SAFETY: a leaf with an initialized slot `index`, the kernel's precondition.
    unsafe {
        let Some(node) = neighbourhood(0, count, &mut pool) else {
            return;
        };
        let old = snapshot(node, false);
        let before = counts(&mut pool);
        assert!(node_ok(&old, false));
        let _pair = node::remove_leaf(node, index);
        let new = snapshot(node, false);
        assert!(remove_leaf_post(&old, &new, index));
        assert!(unchanged(&counts(&mut pool), &before));
    }
    kani::cover!(index + 1 < count);
    kani::cover!(index + 1 == count);
}

/// `node::set_child(node, index, child)` at any edge of an internal node of
/// any count and height (the form `clone_node` and `node::fix` use) links the
/// child at that edge and leaves every other edge and the header unchanged.
#[kani::proof]
#[kani::unwind(14)]
fn local_link_keeps_the_other_edges() {
    let height: usize = kani::any();
    let count: usize = kani::any();
    let index: usize = kani::any();
    kani::assume(height > 0 && count <= 11 && index <= count);
    let mut pool: Pool = [0; 26];
    // SAFETY: an internal node with edges `0..=count` written and a live child header.
    unsafe {
        let Some(node) = neighbourhood(height, count, &mut pool) else {
            return;
        };
        // The linked child is pool header twelve, which no edge names yet.
        let child = header(&mut pool, 12);
        let old = snapshot(node, true);
        let before = counts(&mut pool);
        node::set_child(node, index, child);
        let new = snapshot(node, true);
        assert!(link_post(&old, &new, index, id(child), before[12]));
        assert!(unchanged(&counts(&mut pool), &before));
    }
    kani::cover!(index < count);
    kani::cover!(index == count && count > 0);
}

/// The new root of a root split: `node::set_child(root, 0, child)` on a fresh
/// internal node gives the node-local condition at count zero.
#[kani::proof]
#[kani::unwind(14)]
fn local_root_link_gives_the_node_condition() {
    let height: usize = kani::any();
    let child_count: usize = kani::any();
    kani::assume(height > 0 && child_count <= 11);
    let mut pool: Pool = [0; 26];
    // SAFETY: fresh internal root and a live child of the level below.
    unsafe {
        let Some(root) = detached(height, 0) else {
            return;
        };
        let Some(child) = neighbourhood(height - 1, child_count, &mut pool) else {
            return;
        };
        let before = counts(&mut pool);
        node::set_child(root, 0, child);
        let new = snapshot(root, true);
        assert!(node_ok(&new, true));
        assert!(new.count == 0 && new.kids[0] == id(child) && new.kid_count[0] == child_count);
        assert!(new.parent == 0 && new.parent_idx == 0);
        assert!(unchanged(&counts(&mut pool), &before));
    }
    kani::cover!(height > 1);
}

/// `node::merge` of two adjacent children at any height keeps the node-local
/// condition of the parent and of the merged child, and moves exactly the
/// right child's children. The parent, the two children and the headers of
/// their children and of the other siblings are the whole neighbourhood.
#[kani::proof]
#[kani::unwind(14)]
fn local_merge_of_leaves_keeps_the_node_condition() {
    // The literal is the whole case `height == 0`. With a symbolic height CBMC
    // also encodes the edge copy of the internal branch between the two
    // children, which exhausts memory (docs/premise-proofs.md, Unit 3).
    merge_step(0, kani::any(), kani::any(), kani::any());
}

/// The same step for children that are internal nodes, at any height above zero.
#[kani::proof]
#[kani::unwind(14)]
fn local_merge_of_internal_nodes_keeps_the_node_condition() {
    let height: usize = kani::any();
    kani::assume(height > 0);
    merge_step(height, kani::any(), kani::any(), kani::any());
}

/// One merge at separator `index` of children with `left_count` and
/// `right_count` pairs; the parent count is free above the index.
fn merge_step(height: usize, index: usize, left_count: usize, right_count: usize) {
    let parent_count: usize = kani::any();
    kani::assume(case_admitted(0, index, left_count, right_count));
    kani::assume(index < parent_count && parent_count <= 11);
    let internal = height > 0;
    let mut siblings: Pool = [0; 26];
    let mut children: Pool = [0; 26];
    // SAFETY: the neighbourhood is the kernel's documented precondition.
    unsafe {
        let Some(parent) = detached(1, parent_count) else {
            return;
        };
        let Some(left) = detached(height, left_count) else {
            return;
        };
        let Some(right) = detached(height, right_count) else {
            return;
        };
        // The children of the left node are pool headers `0..=left_count`,
        // those of the right node the headers after them.
        let mut slot = 0;
        while slot < 13 {
            let child = pooled(&mut children, slot);
            if internal && slot <= left_count {
                node::set_child(left, slot, child);
            } else if internal && slot <= left_count + right_count + 1 {
                node::set_child(right, slot - (left_count + 1), child);
            }
            slot += 1;
        }
        let mut slot = 0;
        while slot < 13 {
            let sibling = pooled(&mut siblings, slot);
            if slot <= parent_count {
                let child = if slot == index {
                    left
                } else if slot == index + 1 {
                    right
                } else {
                    sibling
                };
                node::set_child(parent, slot, child);
            }
            slot += 1;
        }
        let grandparent: usize = kani::any();
        let grandparent_idx: u16 = kani::any();
        (*parent.as_ptr()).parent = NonNull::new(core::ptr::without_provenance_mut(grandparent));
        (*parent.as_ptr()).parent_idx = grandparent_idx;

        let old_parent = snapshot(parent, true);
        let old_left = snapshot(left, internal);
        let old_right = snapshot(right, internal);
        let before_children = counts(&mut children);
        let before_siblings = counts(&mut siblings);
        assert!(node_ok(&old_parent, true));
        assert!(node_ok(&old_left, internal) && node_ok(&old_right, internal));
        let merged = node::merge(parent, index, height, &Unmetered);
        assert!(merged == left);
        let new_parent = snapshot(parent, true);
        let new_left = snapshot(left, internal);
        assert!(merge_post(
            &old_parent,
            &old_left,
            &old_right,
            &new_parent,
            &new_left,
            index,
            internal
        ));
        assert!(unchanged(&counts(&mut children), &before_children));
        assert!(unchanged(&counts(&mut siblings), &before_siblings));
    }
    kani::cover!(index + 1 < parent_count);
    kani::cover!(index + 1 == parent_count && left_count == 0);
    // Reachable on the success path of every case, so that a fixed case in
    // which both covers above are unsatisfiable still shows it was reached.
    kani::cover!(left_count + right_count < 11);
}

/// Leaf children: `node::steal_left` keeps the node-local condition of the
/// parent and of both children. The literal is the whole case `height == 0`.
#[kani::proof]
#[kani::unwind(14)]
fn local_steal_left_of_leaves_keeps_the_node_condition() {
    steal_step(0, true, kani::any(), kani::any(), kani::any());
}

/// Internal children at any height above zero.
#[kani::proof]
#[kani::unwind(14)]
fn local_steal_left_of_internal_nodes_keeps_the_node_condition() {
    let height: usize = kani::any();
    kani::assume(height > 0);
    steal_step(height, true, kani::any(), kani::any(), kani::any());
}

/// Leaf children: `node::steal_right`, the mirror image.
#[kani::proof]
#[kani::unwind(14)]
fn local_steal_right_of_leaves_keeps_the_node_condition() {
    steal_step(0, false, kani::any(), kani::any(), kani::any());
}

/// Internal children at any height above zero.
#[kani::proof]
#[kani::unwind(14)]
fn local_steal_right_of_internal_nodes_keeps_the_node_condition() {
    let height: usize = kani::any();
    kani::assume(height > 0);
    steal_step(height, false, kani::any(), kani::any(), kani::any());
}

/// One steal through separator `index`, from the left child when `from_left`.
/// The neighbourhood is that of `merge_step`: the parent, the two children
/// and the headers of their children and of the other siblings.
fn steal_step(height: usize, from_left: bool, index: usize, left_count: usize, right_count: usize) {
    let parent_count: usize = kani::any();
    kani::assume(case_admitted(
        if from_left { 1 } else { 2 },
        index,
        left_count,
        right_count,
    ));
    kani::assume(index < parent_count && parent_count <= 11);
    let internal = height > 0;
    let mut siblings: Pool = [0; 26];
    let mut left_children: Pool = [0; 26];
    let mut right_children: Pool = [0; 26];
    // SAFETY: the neighbourhood is the kernel's documented precondition.
    unsafe {
        let Some(parent) = detached(1, parent_count) else {
            return;
        };
        let Some(left) = detached(height, left_count) else {
            return;
        };
        let Some(right) = detached(height, right_count) else {
            return;
        };
        let mut slot = 0;
        while slot < 13 {
            let left_child = pooled(&mut left_children, slot);
            let right_child = pooled(&mut right_children, slot);
            if internal && slot <= left_count {
                node::set_child(left, slot, left_child);
            }
            if internal && slot <= right_count {
                node::set_child(right, slot, right_child);
            }
            let sibling = pooled(&mut siblings, slot);
            if slot <= parent_count {
                let child = if slot == index {
                    left
                } else if slot == index + 1 {
                    right
                } else {
                    sibling
                };
                node::set_child(parent, slot, child);
            }
            slot += 1;
        }
        let grandparent: usize = kani::any();
        let grandparent_idx: u16 = kani::any();
        (*parent.as_ptr()).parent = NonNull::new(core::ptr::without_provenance_mut(grandparent));
        (*parent.as_ptr()).parent_idx = grandparent_idx;

        let old_parent = snapshot(parent, true);
        let old_left = snapshot(left, internal);
        let old_right = snapshot(right, internal);
        let before_left = counts(&mut left_children);
        let before_right = counts(&mut right_children);
        let before_siblings = counts(&mut siblings);
        assert!(node_ok(&old_parent, true));
        assert!(node_ok(&old_left, internal) && node_ok(&old_right, internal));
        if from_left {
            node::steal_left(parent, index, height);
        } else {
            node::steal_right(parent, index, height);
        }
        let new_parent = snapshot(parent, true);
        let new_left = snapshot(left, internal);
        let new_right = snapshot(right, internal);
        assert!(if from_left {
            steal_left_post(
                &old_parent,
                &old_left,
                &old_right,
                &new_parent,
                &new_left,
                &new_right,
                index,
                internal,
            )
        } else {
            steal_right_post(
                &old_parent,
                &old_left,
                &old_right,
                &new_parent,
                &new_left,
                &new_right,
                index,
                internal,
            )
        });
        assert!(unchanged(&counts(&mut left_children), &before_left));
        assert!(unchanged(&counts(&mut right_children), &before_right));
        assert!(unchanged(&counts(&mut siblings), &before_siblings));
    }
    kani::cover!(index + 1 < parent_count);
    kani::cover!(index + 1 == parent_count);
}

// Samples of the internal-children forms (owner decision of 2026-12-08,
// unit 3 item 2): fixed boundary cases of the real kernels at a free height
// above zero. They are samples, not a proof over the case range; the
// exhaustive campaign is `scripts/btree_campaign.py`.
// The merge samples replace `node::edges` by its contract, verified against the
// real body by `node::contract_proofs::edges_meets_its_contract` (owner
// decision of 2026-12-09, item 1); with the real copy they run out of memory
// on a 15 GB machine.

/// Merge at the first separator, the left child empty and the right child at
/// the largest occupancy that fits.
#[kani::proof]
#[kani::unwind(14)]
#[kani::stub_verified(node::edges)]
fn sample_merge_internal_first_separator_empty_left() {
    let height: usize = kani::any();
    kani::assume(height > 0);
    merge_step(height, 0, 0, 10);
}

/// Merge at the last separator, the mirror image.
#[kani::proof]
#[kani::unwind(14)]
#[kani::stub_verified(node::edges)]
fn sample_merge_internal_last_separator_empty_right() {
    let height: usize = kani::any();
    kani::assume(height > 0);
    merge_step(height, 10, 10, 0);
}

/// Merge of an underflowing child with a minimal sibling, the case that
/// deletion produces (4 + 5 + 1 = 10 pairs).
#[kani::proof]
#[kani::unwind(14)]
#[kani::stub_verified(node::edges)]
fn sample_merge_internal_deletion_underflow() {
    let height: usize = kani::any();
    kani::assume(height > 0);
    merge_step(height, 5, 4, 5);
}

/// Steal from a full left child into an empty right child at the last separator.
#[kani::proof]
#[kani::unwind(14)]
fn sample_steal_left_internal_full_into_empty() {
    let height: usize = kani::any();
    kani::assume(height > 0);
    steal_step(height, true, 10, 11, 0);
}

/// Steal from a one-pair left child into the fullest right child that admits it.
#[kani::proof]
#[kani::unwind(14)]
fn sample_steal_left_internal_last_pair() {
    let height: usize = kani::any();
    kani::assume(height > 0);
    steal_step(height, true, 0, 1, 10);
}

/// Steal from a full right child into an empty left child at the first separator.
#[kani::proof]
#[kani::unwind(14)]
fn sample_steal_right_internal_full_into_empty() {
    let height: usize = kani::any();
    kani::assume(height > 0);
    steal_step(height, false, 0, 0, 11);
}

/// Steal from a one-pair right child into the fullest left child that admits it.
#[kani::proof]
#[kani::unwind(14)]
fn sample_steal_right_internal_last_pair() {
    let height: usize = kani::any();
    kani::assume(height > 0);
    steal_step(height, false, 10, 10, 1);
}

/// One case of the exhaustive campaign. `scripts/btree_campaign.py` writes a
/// file with the four case constants, points `JZAP_BTREE_CASE` at it and
/// builds with `--cfg jzap_btree_case`; no other build compiles this module.
#[cfg(jzap_btree_case)]
mod campaign {
    use super::*;
    include!(env!("JZAP_BTREE_CASE"));
    #[kani::proof]
    #[kani::unwind(14)]
    fn campaign_case() {
        let height: usize = kani::any();
        kani::assume(height > 0);
        match CASE_KIND {
            0 => merge_step(height, CASE_INDEX, CASE_LEFT, CASE_RIGHT),
            1 => steal_step(height, true, CASE_INDEX, CASE_LEFT, CASE_RIGHT),
            _ => steal_step(height, false, CASE_INDEX, CASE_LEFT, CASE_RIGHT),
        }
    }
}
