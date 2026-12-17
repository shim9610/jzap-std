//! Node-local statements of issue #16 unit 3, over a pointer-free snapshot.
//!
//! This one file is compiled twice and never by a product build: by the
//! actual-Rust Kani harnesses of `local_proofs.rs` (`cfg(kani)`), which assert
//! these predicates on snapshots of real nodes around the real node kernels,
//! and by the Verus entry `tools/direct-verus/btree-tree-model.rs`, which
//! proves each predicate equal to its specification and takes the
//! specifications as the hypotheses of the tree model.
#[cfg(verus_keep_ghost)]
use vstd::prelude::*;

/// Header and edge words of one node, with the header words of its children.
/// `id` and `kids` are addresses used as identities; zero is "none".
#[cfg_attr(verus_keep_ghost, verus_verify)]
#[derive(Clone, Copy)]
pub struct Node {
    pub id: usize,
    pub count: usize,
    pub parent: usize,
    pub parent_idx: usize,
    pub kids: [usize; 12],
    pub kid_count: [usize; 12],
    pub linked: [bool; 12],
}

#[cfg(verus_keep_ghost)]
verus! {
/// The node-local condition: a closed count, and for an internal node every
/// edge `0..=count` names a child whose header points back at this slot.
pub open spec fn spec_node_ok(n: Node, internal: bool) -> bool {
    n.count <= 11 && (internal ==> (forall|i: int| 0 <= i <= n.count ==> #[trigger] n.kids[i] != 0)
        && (forall|i: int| 0 <= i <= n.count ==> #[trigger] n.linked[i])
        && spec_kids_distinct(n))
}
/// Item 7 of the rule text (owner, 2026-12-09): the children `0..=count` of an
/// internal node are pairwise distinct.
pub open spec fn spec_kids_distinct(n: Node) -> bool {
    forall|a: int, b: int| #![trigger n.kids[a], n.kids[b]] 0 <= a < b <= n.count ==> n.kids[a] != n.kids[b]
}
pub open spec fn spec_same_header(a: Node, b: Node) -> bool {
    a.id == b.id && a.parent == b.parent && a.parent_idx == b.parent_idx
}
pub open spec fn spec_kids_moved(src: Node, from: int, dst: Node, to: int, n: int) -> bool {
    (forall|k: int| to <= k < to + n ==> #[trigger] dst.kids[k] == src.kids[k - to + from])
        && (forall|k: int| to <= k < to + n ==> #[trigger] dst.kid_count[k] == src.kid_count[k - to + from])
}
pub open spec fn spec_split_post(old: Node, left: Node, right: Node, mid: usize, internal: bool) -> bool {
    old.count == 11 && mid < 11 && left.count == mid && right.count == 10 - mid
        && spec_same_header(old, left)
        && (internal ==> spec_kids_moved(old, 0, left, 0, mid + 1)
            && spec_kids_moved(old, mid + 1, right, 0, 11 - mid))
        && spec_node_ok(left, internal) && spec_node_ok(right, internal)
}
/// `node::merge(parent, i, height, policy)`: `op`, `ol`, `or` are the parent
/// and the two children at separator `i` before; `np` and `nl` the parent and
/// the left child after (the right node is freed). `internal` is the kind of
/// the children.
pub open spec fn spec_merge_post(op: Node, ol: Node, or: Node, np: Node, nl: Node, i: usize, internal: bool) -> bool {
    ol.count + or.count + 1 <= 11 && 0 < op.count <= 11 && i < op.count
        && op.kids[i as int] == ol.id && op.kids[i + 1] == or.id
        && nl.id == ol.id && nl.count == ol.count + or.count + 1
        && (internal ==> spec_kids_moved(ol, 0, nl, 0, ol.count + 1)
            && spec_kids_moved(or, 0, nl, ol.count + 1, or.count + 1))
        && spec_node_ok(nl, internal)
        && np.count == op.count - 1 && spec_same_header(op, np)
        && spec_kids_moved(op, 0, np, 0, i as int)
        && np.kids[i as int] == ol.id && np.kid_count[i as int] == nl.count
        && spec_kids_moved(op, i + 2, np, i + 1, op.count - 1 - i)
        && spec_node_ok(np, true)
}
/// The parent part of a steal at separator `i`: the same children in the
/// same slots, and the counts of the two children at `i` and `i + 1` updated.
pub open spec fn spec_steal_parent(op: Node, np: Node, nl: Node, nr: Node, i: usize) -> bool {
    0 < op.count <= 11 && i < op.count && np.count == op.count && spec_same_header(op, np)
        && spec_kids_moved(op, 0, np, 0, i as int)
        && np.kids[i as int] == nl.id && np.kid_count[i as int] == nl.count
        && np.kids[i + 1] == nr.id && np.kid_count[i + 1] == nr.count
        && spec_kids_moved(op, i + 2, np, i + 2, op.count - 1 - i)
        && spec_node_ok(np, true)
}
/// `node::steal_left(parent, i, height)`: the last pair of the left child
/// moves up, the separator moves down to the front of the right child, and
/// the last child of the left node becomes the first child of the right node.
pub open spec fn spec_steal_left_post(op: Node, ol: Node, or: Node, np: Node, nl: Node, nr: Node, i: usize, internal: bool) -> bool {
    0 < ol.count <= 11 && or.count < 11 && op.kids[i as int] == ol.id && op.kids[i + 1] == or.id
        && spec_same_header(ol, nl) && spec_same_header(or, nr)
        && nl.count == ol.count - 1 && nr.count == or.count + 1
        && (internal ==> spec_kids_moved(ol, 0, nl, 0, ol.count as int)
            && nr.kids[0] == ol.kids[ol.count as int] && nr.kid_count[0] == ol.kid_count[ol.count as int]
            && spec_kids_moved(or, 0, nr, 1, or.count + 1))
        && spec_node_ok(nl, internal) && spec_node_ok(nr, internal)
        && spec_steal_parent(op, np, nl, nr, i)
}
/// `node::steal_right(parent, i, height)`: the mirror image.
pub open spec fn spec_steal_right_post(op: Node, ol: Node, or: Node, np: Node, nl: Node, nr: Node, i: usize, internal: bool) -> bool {
    ol.count < 11 && 0 < or.count <= 11 && op.kids[i as int] == ol.id && op.kids[i + 1] == or.id
        && spec_same_header(ol, nl) && spec_same_header(or, nr)
        && nl.count == ol.count + 1 && nr.count == or.count - 1
        && (internal ==> spec_kids_moved(ol, 0, nl, 0, ol.count + 1)
            && nl.kids[ol.count + 1] == or.kids[0] && nl.kid_count[ol.count + 1] == or.kid_count[0]
            && spec_kids_moved(or, 1, nr, 0, or.count as int))
        && spec_node_ok(nl, internal) && spec_node_ok(nr, internal)
        && spec_steal_parent(op, np, nl, nr, i)
}
/// `node::move_suffix(left, i, right, height)`: `ol` and `or` are the node and
/// the empty pillar node before, `nl` and `nr` the same two nodes after. The
/// pillar node's edge zero (the boundary child) is kept.
pub open spec fn spec_move_suffix_post(ol: Node, or: Node, nl: Node, nr: Node, i: usize, internal: bool) -> bool {
    ol.count <= 11 && i <= ol.count && or.count == 0 && nl.count == i && nr.count == ol.count - i
        && spec_same_header(ol, nl) && spec_same_header(or, nr)
        && (internal ==> spec_kids_moved(ol, 0, nl, 0, i + 1)
            && nr.kids[0] == or.kids[0] && nr.kid_count[0] == or.kid_count[0]
            && spec_kids_moved(ol, i + 1, nr, 1, ol.count - i))
        && spec_node_ok(nl, internal) && spec_node_ok(nr, internal)
}
/// `node::set_child(node, i, child)` at any edge `i <= count` of an internal
/// node: edge `i` names the child and the child points back at it; every
/// other edge `0..=count` and the header are unchanged.
pub open spec fn spec_link_post(old: Node, new: Node, i: usize, child: usize, child_count: usize) -> bool {
    old.count <= 11 && i <= old.count && new.count == old.count && spec_same_header(old, new)
        && new.kids[i as int] == child && new.kid_count[i as int] == child_count && new.linked[i as int]
        && (forall|k: int| 0 <= k <= old.count && k != i ==> #[trigger] new.kids[k] == old.kids[k]
            && new.kid_count[k] == old.kid_count[k] && new.linked[k] == old.linked[k])
}
/// `node::remove_leaf(node, i)` on a leaf: one pair fewer, the same header.
pub open spec fn spec_remove_leaf_post(old: Node, new: Node, i: usize) -> bool {
    old.count <= 11 && i < old.count && new.count == old.count - 1 && spec_same_header(old, new)
}
pub open spec fn spec_insert_post(old: Node, new: Node, i: usize, right: usize, right_count: usize, internal: bool) -> bool {
    old.count < 11 && i <= old.count && new.count == old.count + 1
        && spec_same_header(old, new)
        && (internal ==> spec_kids_moved(old, 0, new, 0, i + 1)
            && new.kids[i + 1] == right && new.kid_count[i + 1] == right_count
            && spec_kids_moved(old, i + 1, new, i + 2, old.count - i))
        && spec_node_ok(new, internal)
}
}

#[cfg_attr(verus_keep_ghost, verus_verify)]
#[cfg_attr(verus_keep_ghost, verus_spec(out => ensures out == spec_node_ok(*n, internal),))]
pub fn node_ok(n: &Node, internal: bool) -> bool {
    if n.count > 11 {
        return false;
    }
    if !internal {
        return true;
    }
    let mut i = 0usize;
    #[cfg_attr(verus_keep_ghost, verus_spec(
        invariant internal, n.count <= 11, i <= n.count + 1,
            forall|j: int| 0 <= j < i ==> #[trigger] n.kids[j] != 0,
            forall|j: int| 0 <= j < i ==> #[trigger] n.linked[j],
        decreases n.count + 1 - i,
    ))]
    while i <= n.count {
        if n.kids[i] == 0 || !n.linked[i] {
            #[cfg(verus_keep_ghost)]
            proof! {
                assert(n.kids[i as int] == 0 || !n.linked[i as int]);
            }
            return false;
        }
        i += 1;
    }
    kids_distinct(n)
}

/// Item 7: no child address appears twice among the edges `0..=count`.
#[cfg_attr(verus_keep_ghost, verus_verify)]
#[cfg_attr(verus_keep_ghost, verus_spec(out =>
    requires n.count <= 11,
    ensures out == spec_kids_distinct(*n),
))]
pub fn kids_distinct(n: &Node) -> bool {
    let mut a = 0usize;
    #[cfg_attr(verus_keep_ghost, verus_spec(
        invariant n.count <= 11, a <= n.count + 1,
            forall|x: int, y: int| #![trigger n.kids[x], n.kids[y]] 0 <= x < a && x < y <= n.count ==> n.kids[x] != n.kids[y],
        decreases n.count + 1 - a,
    ))]
    while a <= n.count {
        let mut b = a + 1;
        #[cfg_attr(verus_keep_ghost, verus_spec(
            invariant n.count <= 11, a <= n.count, a + 1 <= b <= n.count + 1,
                forall|x: int, y: int| #![trigger n.kids[x], n.kids[y]] 0 <= x < a && x < y <= n.count ==> n.kids[x] != n.kids[y],
                forall|y: int| a < y < b ==> n.kids[a as int] != #[trigger] n.kids[y],
            decreases n.count + 1 - b,
        ))]
        while b <= n.count {
            if n.kids[a] == n.kids[b] {
                return false;
            }
            b += 1;
        }
        a += 1;
    }
    true
}

#[cfg_attr(verus_keep_ghost, verus_verify)]
#[cfg_attr(verus_keep_ghost, verus_spec(out => ensures out == spec_same_header(*a, *b),))]
pub fn same_header(a: &Node, b: &Node) -> bool {
    a.id == b.id && a.parent == b.parent && a.parent_idx == b.parent_idx
}

#[cfg_attr(verus_keep_ghost, verus_verify)]
#[cfg_attr(verus_keep_ghost, verus_spec(out =>
    requires from + n <= 12, to + n <= 12,
    ensures out == spec_kids_moved(*src, from as int, *dst, to as int, n as int),
))]
pub fn kids_moved(src: &Node, from: usize, dst: &Node, to: usize, n: usize) -> bool {
    let mut j = 0usize;
    #[cfg_attr(verus_keep_ghost, verus_spec(
        invariant j <= n, from + n <= 12, to + n <= 12,
            forall|k: int| to <= k < to + j ==> #[trigger] dst.kids[k] == src.kids[k - to + from],
            forall|k: int| to <= k < to + j ==> #[trigger] dst.kid_count[k] == src.kid_count[k - to + from],
        decreases n - j,
    ))]
    while j < n {
        if dst.kids[to + j] != src.kids[from + j]
            || dst.kid_count[to + j] != src.kid_count[from + j]
        {
            return false;
        }
        j += 1;
    }
    true
}

/// `node::split(node, mid, right, height)`: `old` is the full node before,
/// `left` the same node after, `right` the empty node that received the upper part.
#[cfg_attr(verus_keep_ghost, verus_verify)]
#[cfg_attr(verus_keep_ghost, verus_spec(out => ensures out == spec_split_post(*old, *left, *right, mid, internal),))]
pub fn split_post(old: &Node, left: &Node, right: &Node, mid: usize, internal: bool) -> bool {
    if !(old.count == 11 && mid < 11 && left.count == mid && right.count == 10 - mid) {
        return false;
    }
    if !same_header(old, left) {
        return false;
    }
    if internal
        && !(kids_moved(old, 0, left, 0, mid + 1) && kids_moved(old, mid + 1, right, 0, 11 - mid))
    {
        return false;
    }
    node_ok(left, internal) && node_ok(right, internal)
}

/// `node::insert(node, i, k, v, right)`: `old` and `new` are the node before
/// and after; `right` is the inserted child (address and count), if internal.
#[cfg_attr(verus_keep_ghost, verus_verify)]
#[cfg_attr(verus_keep_ghost, verus_spec(out => ensures out == spec_insert_post(*old, *new, i, right, right_count, internal),))]
pub fn insert_post(
    old: &Node,
    new: &Node,
    i: usize,
    right: usize,
    right_count: usize,
    internal: bool,
) -> bool {
    if !(old.count < 11 && i <= old.count && new.count == old.count + 1) {
        return false;
    }
    if !same_header(old, new) {
        return false;
    }
    if internal
        && !(kids_moved(old, 0, new, 0, i + 1)
            && new.kids[i + 1] == right
            && new.kid_count[i + 1] == right_count
            && kids_moved(old, i + 1, new, i + 2, old.count - i))
    {
        return false;
    }
    node_ok(new, internal)
}

/// `node::merge(parent, i, height, policy)`; see `spec_merge_post`.
#[cfg_attr(verus_keep_ghost, verus_verify)]
#[cfg_attr(verus_keep_ghost, verus_spec(out => ensures out == spec_merge_post(*op, *ol, *or, *np, *nl, i, internal),))]
pub fn merge_post(
    op: &Node,
    ol: &Node,
    or: &Node,
    np: &Node,
    nl: &Node,
    i: usize,
    internal: bool,
) -> bool {
    if !(ol.count <= 11 && or.count <= 11 && ol.count + or.count + 1 <= 11) {
        return false;
    }
    if !(0 < op.count && op.count <= 11 && i < op.count) {
        return false;
    }
    if !(op.kids[i] == ol.id && op.kids[i + 1] == or.id) {
        return false;
    }
    if !(nl.id == ol.id && nl.count == ol.count + or.count + 1) {
        return false;
    }
    if internal
        && !(kids_moved(ol, 0, nl, 0, ol.count + 1)
            && kids_moved(or, 0, nl, ol.count + 1, or.count + 1))
    {
        return false;
    }
    if !node_ok(nl, internal) {
        return false;
    }
    if !(np.count == op.count - 1 && same_header(op, np)) {
        return false;
    }
    if !(kids_moved(op, 0, np, 0, i) && np.kids[i] == ol.id && np.kid_count[i] == nl.count) {
        return false;
    }
    kids_moved(op, i + 2, np, i + 1, op.count - 1 - i) && node_ok(np, true)
}

/// The parent part of a steal; see `spec_steal_parent`.
#[cfg_attr(verus_keep_ghost, verus_verify)]
#[cfg_attr(verus_keep_ghost, verus_spec(out => ensures out == spec_steal_parent(*op, *np, *nl, *nr, i),))]
pub fn steal_parent(op: &Node, np: &Node, nl: &Node, nr: &Node, i: usize) -> bool {
    if !(0 < op.count && op.count <= 11 && i < op.count) {
        return false;
    }
    if !(np.count == op.count && same_header(op, np)) {
        return false;
    }
    if !(kids_moved(op, 0, np, 0, i) && np.kids[i] == nl.id && np.kid_count[i] == nl.count) {
        return false;
    }
    if !(np.kids[i + 1] == nr.id && np.kid_count[i + 1] == nr.count) {
        return false;
    }
    kids_moved(op, i + 2, np, i + 2, op.count - 1 - i) && node_ok(np, true)
}

/// `node::steal_left(parent, i, height)`; see `spec_steal_left_post`.
#[cfg_attr(verus_keep_ghost, verus_verify)]
#[cfg_attr(verus_keep_ghost, verus_spec(out =>
    requires i < 11,
    ensures out == spec_steal_left_post(*op, *ol, *or, *np, *nl, *nr, i, internal),
))]
#[allow(clippy::too_many_arguments)]
pub fn steal_left_post(
    op: &Node,
    ol: &Node,
    or: &Node,
    np: &Node,
    nl: &Node,
    nr: &Node,
    i: usize,
    internal: bool,
) -> bool {
    if !(0 < ol.count && ol.count <= 11 && or.count < 11) {
        return false;
    }
    if !(op.kids[i] == ol.id && op.kids[i + 1] == or.id) {
        return false;
    }
    if !(same_header(ol, nl) && same_header(or, nr)) {
        return false;
    }
    if !(nl.count == ol.count - 1 && nr.count == or.count + 1) {
        return false;
    }
    if internal
        && !(kids_moved(ol, 0, nl, 0, ol.count)
            && nr.kids[0] == ol.kids[ol.count]
            && nr.kid_count[0] == ol.kid_count[ol.count]
            && kids_moved(or, 0, nr, 1, or.count + 1))
    {
        return false;
    }
    node_ok(nl, internal) && node_ok(nr, internal) && steal_parent(op, np, nl, nr, i)
}

/// `node::steal_right(parent, i, height)`; see `spec_steal_right_post`.
#[cfg_attr(verus_keep_ghost, verus_verify)]
#[cfg_attr(verus_keep_ghost, verus_spec(out =>
    requires i < 11,
    ensures out == spec_steal_right_post(*op, *ol, *or, *np, *nl, *nr, i, internal),
))]
#[allow(clippy::too_many_arguments)]
pub fn steal_right_post(
    op: &Node,
    ol: &Node,
    or: &Node,
    np: &Node,
    nl: &Node,
    nr: &Node,
    i: usize,
    internal: bool,
) -> bool {
    if !(ol.count < 11 && 0 < or.count && or.count <= 11) {
        return false;
    }
    if !(op.kids[i] == ol.id && op.kids[i + 1] == or.id) {
        return false;
    }
    if !(same_header(ol, nl) && same_header(or, nr)) {
        return false;
    }
    if !(nl.count == ol.count + 1 && nr.count == or.count - 1) {
        return false;
    }
    if internal
        && !(kids_moved(ol, 0, nl, 0, ol.count + 1)
            && nl.kids[ol.count + 1] == or.kids[0]
            && nl.kid_count[ol.count + 1] == or.kid_count[0]
            && kids_moved(or, 1, nr, 0, or.count))
    {
        return false;
    }
    node_ok(nl, internal) && node_ok(nr, internal) && steal_parent(op, np, nl, nr, i)
}

/// The case words of the internal-children merge and steal steps, and their
/// full joint range. The step harnesses assume exactly this predicate (with
/// a free parent count above the index); the case generator of
/// `scripts/btree_campaign.py` enumerates exactly the words it admits. A
/// `kind` is 0 for merge, 1 for a steal from the left, 2 for a steal from the
/// right.
#[cfg_attr(verus_keep_ghost, verus_verify)]
pub fn case_admitted(kind: usize, index: usize, left: usize, right: usize) -> bool {
    if !(kind <= 2 && index <= 10 && left <= 11 && right <= 11) {
        return false;
    }
    if kind == 0 {
        left + right < 11
    } else if kind == 1 {
        0 < left && right < 11
    } else {
        left < 11 && 0 < right
    }
}

/// `node::move_suffix(left, i, right, height)`; see `spec_move_suffix_post`.
#[cfg_attr(verus_keep_ghost, verus_verify)]
#[cfg_attr(verus_keep_ghost, verus_spec(out => ensures out == spec_move_suffix_post(*ol, *or, *nl, *nr, i, internal),))]
pub fn move_suffix_post(
    ol: &Node,
    or: &Node,
    nl: &Node,
    nr: &Node,
    i: usize,
    internal: bool,
) -> bool {
    if !(ol.count <= 11
        && i <= ol.count
        && or.count == 0
        && nl.count == i
        && nr.count == ol.count - i)
    {
        return false;
    }
    if !(same_header(ol, nl) && same_header(or, nr)) {
        return false;
    }
    if internal
        && !(kids_moved(ol, 0, nl, 0, i + 1)
            && nr.kids[0] == or.kids[0]
            && nr.kid_count[0] == or.kid_count[0]
            && kids_moved(ol, i + 1, nr, 1, ol.count - i))
    {
        return false;
    }
    node_ok(nl, internal) && node_ok(nr, internal)
}

/// `node::remove_leaf(node, i)`; see `spec_remove_leaf_post`.
#[cfg_attr(verus_keep_ghost, verus_verify)]
#[cfg_attr(verus_keep_ghost, verus_spec(out => ensures out == spec_remove_leaf_post(*old, *new, i),))]
pub fn remove_leaf_post(old: &Node, new: &Node, i: usize) -> bool {
    old.count <= 11 && i < old.count && new.count == old.count - 1 && same_header(old, new)
}

/// `node::set_child(node, i, child)`; see `spec_link_post`.
#[cfg_attr(verus_keep_ghost, verus_verify)]
#[cfg_attr(verus_keep_ghost, verus_spec(out => ensures out == spec_link_post(*old, *new, i, child, child_count),))]
pub fn link_post(old: &Node, new: &Node, i: usize, child: usize, child_count: usize) -> bool {
    if !(old.count <= 11 && i <= old.count && new.count == old.count) {
        return false;
    }
    if !same_header(old, new) {
        return false;
    }
    if !(new.kids[i] == child && new.kid_count[i] == child_count && new.linked[i]) {
        return false;
    }
    let mut k = 0usize;
    #[cfg_attr(verus_keep_ghost, verus_spec(
        invariant old.count <= 11, i <= old.count, k <= old.count + 1,
            forall|j: int| 0 <= j < k && j != i ==> #[trigger] new.kids[j] == old.kids[j]
                && new.kid_count[j] == old.kid_count[j] && new.linked[j] == old.linked[j],
        decreases old.count + 1 - k,
    ))]
    while k <= old.count {
        if k != i
            && !(new.kids[k] == old.kids[k]
                && new.kid_count[k] == old.kid_count[k]
                && new.linked[k] == old.linked[k])
        {
            #[cfg(verus_keep_ghost)]
            proof! {
                assert(!(new.kids[k as int] == old.kids[k as int] && new.kid_count[k as int] == old.kid_count[k as int]
                    && new.linked[k as int] == old.linked[k as int]));
            }
            return false;
        }
        k += 1;
    }
    true
}
