//! Issue #16 unit 3: the node-local statements and the pointer-free tree model.
#![feature(proc_macro_hygiene)]
#[path = "../../src/collections/btree_map/local_fact_proofs.rs"]
pub mod facts;

// Part B: a pointer-free tree. A node is its pair count and the sequence of
// its child subtrees; parent links are the position in that sequence. The
// two model operations are what the node-local statements of `facts` say of
// one node (part C: the `*_refines` lemmas below prove that implication), and
// `ins` composes them along a root-to-leaf path the way
// `BTreeMap::commit_insert` composes `node::split` and `node::insert` (that
// correspondence is a reviewed projection of the pinned product body, not a
// solver proof). The theorems hold for every height.
use vstd::prelude::*;
use facts::*;
verus! {

pub struct Tree { pub count: nat, pub kids: Seq<Tree> }

/// The whole-tree invariant: closed counts, uniform depth `h`, `count + 1`
/// children per internal node, and the occupancy floor of a non-root node.
pub open spec fn valid(t: Tree, h: nat, root: bool) -> bool
    decreases h,
{
    t.count <= 11 && (root || t.count >= 5)
        && if h == 0 { t.kids.len() == 0 } else {
            t.kids.len() == t.count + 1 && (root ==> t.count >= 1)
                && forall|i: int| 0 <= i < t.kids.len() ==> valid(#[trigger] t.kids[i], (h - 1) as nat, false)
        }
}

pub open spec fn splitpoint(edge: nat) -> nat {
    if edge < 5 { 4 } else if edge <= 6 { 5 } else { 6 }
}

/// `node::split` in the model: the lower `mid` pairs stay, the pair `mid`
/// moves up, the upper `10 - mid` pairs and their children go right.
pub open spec fn m_split(t: Tree, mid: nat) -> (Tree, Tree) {
    if t.kids.len() == 0 {
        (Tree { count: mid, kids: Seq::empty() }, Tree { count: (10 - mid) as nat, kids: Seq::empty() })
    } else {
        (Tree { count: mid, kids: t.kids.subrange(0, mid + 1 as int) },
         Tree { count: (10 - mid) as nat, kids: t.kids.subrange(mid + 1 as int, 12) })
    }
}

/// `node::insert` in the model: one more pair at edge `i`, and for an
/// internal node the new right child at edge `i + 1`.
pub open spec fn m_insert(t: Tree, i: nat, right: Option<Tree>) -> Tree {
    Tree { count: t.count + 1, kids: match right { Some(r) => t.kids.insert(i + 1 as int, r), None => t.kids } }
}

pub enum Ins { Fit(Tree), Split(Tree, Tree) }

/// One level of `commit_insert`: insert at edge `e` if the node has room,
/// otherwise split at the product split point and insert into the half that
/// holds the edge.
pub open spec fn place(t: Tree, e: nat, right: Option<Tree>) -> Ins {
    if t.count < 11 {
        Ins::Fit(m_insert(t, e, right))
    } else {
        let mid = splitpoint(e);
        let (l, r) = m_split(t, mid);
        if e <= mid { Ins::Split(m_insert(l, e, right), r) }
        else { Ins::Split(l, m_insert(r, (e - (mid + 1)) as nat, right)) }
    }
}

pub open spec fn path_ok(t: Tree, h: nat, path: Seq<nat>) -> bool
    decreases h,
{
    path.len() == h + 1 && path[0] <= t.count
        && (h > 0 ==> path_ok(t.kids[path[0] as int], (h - 1) as nat, path.subrange(1, path.len() as int)))
}

/// Insertion of one pair at the leaf edge that `path` names.
pub open spec fn ins(t: Tree, h: nat, path: Seq<nat>) -> Ins
    decreases h,
{
    let e = path[0];
    if h == 0 {
        place(t, e, None)
    } else {
        match ins(t.kids[e as int], (h - 1) as nat, path.subrange(1, path.len() as int)) {
            Ins::Fit(c) => Ins::Fit(Tree { count: t.count, kids: t.kids.update(e as int, c) }),
            Ins::Split(l, r) => place(Tree { count: t.count, kids: t.kids.update(e as int, l) }, e, Some(r)),
        }
    }
}

/// The root step: a split of the root grows the tree by one level, through
/// `set_child(root, 0, left)` and an insert at edge zero.
pub open spec fn insert_root(t: Tree, h: nat, path: Seq<nat>) -> (Tree, nat) {
    match ins(t, h, path) {
        Ins::Fit(u) => (u, h),
        Ins::Split(l, r) => (m_insert(Tree { count: 0, kids: seq![l] }, 0, Some(r)), h + 1),
    }
}

proof fn place_keeps_valid(t: Tree, h: nat, root: bool, e: nat, right: Option<Tree>)
    requires
        valid(t, h, root), e <= t.count,
        h == 0 ==> right is None,
        h > 0 ==> right is Some && valid(right->Some_0, (h - 1) as nat, false),
    ensures
        match place(t, e, right) {
            Ins::Fit(u) => valid(u, h, root),
            Ins::Split(l, r) => valid(l, h, false) && valid(r, h, false),
        },
{
    if t.count < 11 {
        insert_keeps_valid(t, h, root, e, right);
    } else {
        let mid = splitpoint(e);
        let (l, r) = m_split(t, mid);
        split_gives_halves(t, h, root, mid);
        if e <= mid {
            insert_keeps_shape(l, h, e, right);
        } else {
            insert_keeps_shape(r, h, (e - (mid + 1)) as nat, right);
        }
    }
}

/// Counts and children of a node, without the occupancy floor.
pub open spec fn shape(t: Tree, h: nat) -> bool {
    t.count <= 11 && if h == 0 { t.kids.len() == 0 } else {
        t.kids.len() == t.count + 1
            && forall|i: int| 0 <= i < t.kids.len() ==> valid(#[trigger] t.kids[i], (h - 1) as nat, false)
    }
}

proof fn split_gives_halves(t: Tree, h: nat, root: bool, mid: nat)
    requires valid(t, h, root), t.count == 11, 4 <= mid <= 6,
    ensures shape(m_split(t, mid).0, h), shape(m_split(t, mid).1, h),
        m_split(t, mid).0.count == mid, m_split(t, mid).1.count == 10 - mid,
{
    let (l, r) = m_split(t, mid);
    if h > 0 {
        assert forall|i: int| 0 <= i < l.kids.len() implies valid(#[trigger] l.kids[i], (h - 1) as nat, false) by {
            assert(l.kids[i] == t.kids[i]);
        }
        assert forall|i: int| 0 <= i < r.kids.len() implies valid(#[trigger] r.kids[i], (h - 1) as nat, false) by {
            assert(r.kids[i] == t.kids[i + mid + 1]);
        }
    }
}

proof fn insert_keeps_shape(t: Tree, h: nat, e: nat, right: Option<Tree>)
    requires
        shape(t, h), t.count < 11, e <= t.count,
        h == 0 ==> right is None,
        h > 0 ==> right is Some && valid(right->Some_0, (h - 1) as nat, false),
    ensures shape(m_insert(t, e, right), h), m_insert(t, e, right).count == t.count + 1,
{
    let u = m_insert(t, e, right);
    if h > 0 {
        let r = right->Some_0;
        assert forall|i: int| 0 <= i < u.kids.len() implies valid(#[trigger] u.kids[i], (h - 1) as nat, false) by {
            if i < e + 1 { assert(u.kids[i] == t.kids[i]); }
            else if i == e + 1 { assert(u.kids[i] == r); }
            else { assert(u.kids[i] == t.kids[i - 1]); }
        }
    }
}

proof fn insert_keeps_valid(t: Tree, h: nat, root: bool, e: nat, right: Option<Tree>)
    requires
        valid(t, h, root), t.count < 11, e <= t.count,
        h == 0 ==> right is None,
        h > 0 ==> right is Some && valid(right->Some_0, (h - 1) as nat, false),
    ensures valid(m_insert(t, e, right), h, root),
{
    insert_keeps_shape(t, h, e, right);
}

/// Extension: insertion along any path keeps the whole-tree invariant below
/// the root, at every height.
pub proof fn ins_keeps_valid(t: Tree, h: nat, root: bool, path: Seq<nat>)
    requires valid(t, h, root), path_ok(t, h, path),
    ensures
        match ins(t, h, path) {
            Ins::Fit(u) => valid(u, h, root),
            Ins::Split(l, r) => valid(l, h, false) && valid(r, h, false),
        },
    decreases h,
{
    let e = path[0];
    if h == 0 {
        place_keeps_valid(t, h, root, e, None);
    } else {
        let rest = path.subrange(1, path.len() as int);
        ins_keeps_valid(t.kids[e as int], (h - 1) as nat, false, rest);
        match ins(t.kids[e as int], (h - 1) as nat, rest) {
            Ins::Fit(c) => {
                let u = Tree { count: t.count, kids: t.kids.update(e as int, c) };
                assert forall|i: int| 0 <= i < u.kids.len() implies valid(#[trigger] u.kids[i], (h - 1) as nat, false) by {
                    if i != e { assert(u.kids[i] == t.kids[i]); }
                }
            },
            Ins::Split(l, r) => {
                let u = Tree { count: t.count, kids: t.kids.update(e as int, l) };
                assert forall|i: int| 0 <= i < u.kids.len() implies valid(#[trigger] u.kids[i], (h - 1) as nat, false) by {
                    if i != e { assert(u.kids[i] == t.kids[i]); }
                }
                assert(valid(u, h, root));
                place_keeps_valid(u, h, root, e, Some(r));
            },
        }
    }
}

/// The whole operation: the tree after `commit_insert` is valid as a root, at
/// the old height or one above it.
pub proof fn insert_root_keeps_valid(t: Tree, h: nat, path: Seq<nat>)
    requires valid(t, h, true), path_ok(t, h, path),
    ensures valid(insert_root(t, h, path).0, insert_root(t, h, path).1, true),
{
    ins_keeps_valid(t, h, true, path);
    match ins(t, h, path) {
        Ins::Fit(u) => {},
        Ins::Split(l, r) => {
            let base = Tree { count: 0, kids: seq![l] };
            assert(base.kids[0] == l);
            insert_keeps_shape(base, h + 1, 0, Some(r));
        },
    }
}

// The premises of the insertion rows, as consequences of the invariant at
// every level of the path. `level` counts from the leaves, as the packed
// cursor height of the product does; `top` is the height of the whole tree.
// At each level: the edge is inside the twelve slots (`edge<=11`), the node
// count is closed (`count<=11`), the split point is the product's and leaves
// room in both halves, and a node that has a parent lies below the top with
// a parent index inside the parent's slots (`level<height`,
// `parent_index<=11`). `btree_commit_split_caller`, `btree_plan_caller`,
// `btree_commit_fit_caller`, `btree_actual_insert` and `btree_actual_split`
// state these as `requires`.
pub open spec fn insert_premises(t: Tree, level: nat, top: nat, path: Seq<nat>) -> bool
    decreases level,
{
    let e = path[0];
    e <= 11 && t.count <= 11 && level <= top
        && (t.count < 11 ==> e <= t.count && t.count + 1 <= 11)
        && (t.count == 11 ==> 4 <= splitpoint(e) <= 6
            && (e <= splitpoint(e) || e - (splitpoint(e) + 1) <= 10 - splitpoint(e)))
        && (level > 0 ==> level - 1 < top && e <= t.count
            && insert_premises(t.kids[e as int], (level - 1) as nat, top, path.subrange(1, path.len() as int)))
}

pub proof fn insert_premises_hold(t: Tree, level: nat, top: nat, root: bool, path: Seq<nat>)
    requires valid(t, level, root), path_ok(t, level, path), level <= top,
    ensures insert_premises(t, level, top, path),
    decreases level,
{
    if level > 0 {
        insert_premises_hold(t.kids[path[0] as int], (level - 1) as nat, top, false,
            path.subrange(1, path.len() as int));
    }
}

/// The fast path of `try_insert_at`/`commit_fit`: a leaf with room takes the
/// pair and no ancestor changes its count or children sequence length.
pub proof fn fit_changes_one_leaf(t: Tree, h: nat, root: bool, path: Seq<nat>)
    requires valid(t, h, root), path_ok(t, h, path), h == 0, t.count < 11,
    ensures ins(t, h, path) == Ins::Fit(m_insert(t, path[0], None)),
        valid(m_insert(t, path[0], None), h, root),
{
    ins_keeps_valid(t, h, root, path);
}

// Packed construction (`BTreeMap::bulk_push`): pairs are appended at the
// right border, a full border grows a pillar of empty nodes, and the
// occupancy floor is restored only afterwards by `fix_packed_border`. The
// invariant that holds between pushes is `loose`: closed counts, uniform
// depth and `count + 1` children, without the floor.
pub open spec fn loose(t: Tree, h: nat) -> bool
    decreases h,
{
    t.count <= 11 && if h == 0 { t.kids.len() == 0 } else {
        t.kids.len() == t.count + 1
            && forall|i: int| 0 <= i < t.kids.len() ==> loose(#[trigger] t.kids[i], (h - 1) as nat)
    }
}

pub proof fn valid_is_loose(t: Tree, h: nat, root: bool)
    requires valid(t, h, root),
    ensures loose(t, h),
    decreases h,
{
    if h > 0 {
        assert forall|i: int| 0 <= i < t.kids.len() implies loose(#[trigger] t.kids[i], (h - 1) as nat) by {
            valid_is_loose(t.kids[i], (h - 1) as nat, false);
        }
    }
}

/// `pillar_from_pool(h)`: a chain of empty nodes, one child each.
pub open spec fn pillar(h: nat) -> Tree
    decreases h,
{
    if h == 0 { Tree { count: 0, kids: Seq::empty() } }
    else { Tree { count: 0, kids: seq![pillar((h - 1) as nat)] } }
}

pub proof fn pillar_is_loose(h: nat)
    ensures loose(pillar(h), h),
    decreases h,
{
    if h > 0 {
        pillar_is_loose((h - 1) as nat);
        assert(pillar(h).kids[0] == pillar((h - 1) as nat));
    }
}

/// One `bulk_push` below the root: append in the rightmost leaf if it has
/// room, otherwise at the lowest border node with room, with a new pillar as
/// its right child; `None` when the whole border is full.
pub open spec fn push(t: Tree, h: nat) -> Option<Tree>
    decreases h,
{
    if h == 0 {
        if t.count < 11 { Some(m_insert(t, t.count, None)) } else { None }
    } else {
        match push(t.kids[t.count as int], (h - 1) as nat) {
            Some(c) => Some(Tree { count: t.count, kids: t.kids.update(t.count as int, c) }),
            None => if t.count < 11 { Some(m_insert(t, t.count, Some(pillar((h - 1) as nat)))) } else { None },
        }
    }
}

/// The root step of `bulk_push`: a full border gets a new root over the old
/// tree (`set_child(parent, 0, n)`) and a pillar of the old height.
pub open spec fn push_root(t: Tree, h: nat) -> (Tree, nat) {
    match push(t, h) {
        Some(u) => (u, h),
        None => (m_insert(Tree { count: 0, kids: seq![t] }, 0, Some(pillar(h))), h + 1),
    }
}

proof fn append_keeps_loose(t: Tree, h: nat, right: Option<Tree>)
    requires
        loose(t, h), t.count < 11,
        h == 0 ==> right is None,
        h > 0 ==> right is Some && loose(right->Some_0, (h - 1) as nat),
    ensures loose(m_insert(t, t.count, right), h),
{
    let u = m_insert(t, t.count, right);
    if h > 0 {
        assert forall|i: int| 0 <= i < u.kids.len() implies loose(#[trigger] u.kids[i], (h - 1) as nat) by {
            if i < t.count + 1 { assert(u.kids[i] == t.kids[i]); }
            else { assert(u.kids[i] == right->Some_0); }
        }
    }
}

/// Every node kernel call of `bulk_push` is under its precondition (an insert
/// at `count < 11` and edge `count`), and the tree stays `loose`.
pub proof fn push_keeps_loose(t: Tree, h: nat)
    requires loose(t, h),
    ensures match push(t, h) { Some(u) => loose(u, h), None => true },
    decreases h,
{
    if h == 0 {
        if t.count < 11 { append_keeps_loose(t, h, None); }
    } else {
        push_keeps_loose(t.kids[t.count as int], (h - 1) as nat);
        match push(t.kids[t.count as int], (h - 1) as nat) {
            Some(c) => {
                let u = Tree { count: t.count, kids: t.kids.update(t.count as int, c) };
                assert forall|i: int| 0 <= i < u.kids.len() implies loose(#[trigger] u.kids[i], (h - 1) as nat) by {
                    if i != t.count { assert(u.kids[i] == t.kids[i]); }
                }
            },
            None => {
                if t.count < 11 {
                    pillar_is_loose((h - 1) as nat);
                    append_keeps_loose(t, h, Some(pillar((h - 1) as nat)));
                }
            },
        }
    }
}

pub proof fn push_root_keeps_loose(t: Tree, h: nat)
    requires loose(t, h),
    ensures loose(push_root(t, h).0, push_root(t, h).1),
{
    push_keeps_loose(t, h);
    if push(t, h) is None {
        let base = Tree { count: 0, kids: seq![t] };
        assert(base.kids[0] == t);
        pillar_is_loose(h);
        append_keeps_loose(base, h + 1, Some(pillar(h)));
    }
}

// Removal, first operation: `node::merge(parent, i, ..)` in the model. The
// two children at separator `i` become one node that also holds the
// separator pair; the parent loses the pair and its right edge.
pub open spec fn m_merge(p: Tree, i: nat) -> Tree {
    let l = p.kids[i as int];
    let r = p.kids[i + 1 as int];
    let m = Tree { count: l.count + r.count + 1, kids: l.kids + r.kids };
    Tree { count: (p.count - 1) as nat, kids: p.kids.update(i as int, m).remove(i + 1 as int) }
}

/// Under the kernel's precondition (the merged node fits), a merge keeps the
/// counts, the uniform depth and the children counts at every height. The
/// occupancy floor of the parent is the caller's concern (`remove_at` goes on
/// to the parent), so the conclusion is `loose`.
pub proof fn merge_keeps_loose(p: Tree, h: nat, i: nat)
    requires
        loose(p, h), h > 0, 0 < p.count, i < p.count,
        p.kids[i as int].count + p.kids[i + 1 as int].count + 1 <= 11,
    ensures loose(m_merge(p, i), h),
{
    let l = p.kids[i as int];
    let r = p.kids[i + 1 as int];
    let m = Tree { count: l.count + r.count + 1, kids: l.kids + r.kids };
    let u = m_merge(p, i);
    assert(loose(l, (h - 1) as nat) && loose(r, (h - 1) as nat));
    if h > 1 {
        assert forall|j: int| 0 <= j < m.kids.len() implies loose(#[trigger] m.kids[j], (h - 2) as nat) by {
            if j < l.kids.len() { assert(m.kids[j] == l.kids[j]); }
            else { assert(m.kids[j] == r.kids[j - l.kids.len()]); }
        }
    }
    assert(loose(m, (h - 1) as nat));
    assert forall|j: int| 0 <= j < u.kids.len() implies loose(#[trigger] u.kids[j], (h - 1) as nat) by {
        if j < i { assert(u.kids[j] == p.kids[j]); }
        else if j == i { assert(u.kids[j] == m); }
        else { assert(u.kids[j] == p.kids[j + 1]); }
    }
}

// Removal, the two steals in the model. A leaf child has no children, an
// internal one moves its boundary child with the pair.
pub open spec fn m_steal_left(p: Tree, i: nat) -> Tree {
    let l = p.kids[i as int];
    let r = p.kids[i + 1 as int];
    let nl = Tree { count: (l.count - 1) as nat,
        kids: if l.kids.len() == 0 { l.kids } else { l.kids.subrange(0, l.count as int) } };
    let nr = Tree { count: r.count + 1,
        kids: if l.kids.len() == 0 { r.kids } else { seq![l.kids[l.count as int]] + r.kids } };
    Tree { count: p.count, kids: p.kids.update(i as int, nl).update(i + 1 as int, nr) }
}

pub open spec fn m_steal_right(p: Tree, i: nat) -> Tree {
    let l = p.kids[i as int];
    let r = p.kids[i + 1 as int];
    let nl = Tree { count: l.count + 1,
        kids: if r.kids.len() == 0 { l.kids } else { l.kids.push(r.kids[0]) } };
    let nr = Tree { count: (r.count - 1) as nat,
        kids: if r.kids.len() == 0 { r.kids } else { r.kids.subrange(1, r.kids.len() as int) } };
    Tree { count: p.count, kids: p.kids.update(i as int, nl).update(i + 1 as int, nr) }
}

pub proof fn steal_left_keeps_loose(p: Tree, h: nat, i: nat)
    requires
        loose(p, h), h > 0, i < p.count,
        p.kids[i as int].count > 0, p.kids[i + 1 as int].count < 11,
    ensures loose(m_steal_left(p, i), h),
{
    let l = p.kids[i as int];
    let r = p.kids[i + 1 as int];
    let u = m_steal_left(p, i);
    let nl = u.kids[i as int];
    let nr = u.kids[i + 1 as int];
    assert(loose(l, (h - 1) as nat) && loose(r, (h - 1) as nat));
    if h > 1 {
        assert forall|j: int| 0 <= j < nl.kids.len() implies loose(#[trigger] nl.kids[j], (h - 2) as nat) by {
            assert(nl.kids[j] == l.kids[j]);
        }
        assert forall|j: int| 0 <= j < nr.kids.len() implies loose(#[trigger] nr.kids[j], (h - 2) as nat) by {
            if j == 0 { assert(nr.kids[j] == l.kids[l.count as int]); } else { assert(nr.kids[j] == r.kids[j - 1]); }
        }
    }
    assert(loose(nl, (h - 1) as nat) && loose(nr, (h - 1) as nat));
    assert forall|j: int| 0 <= j < u.kids.len() implies loose(#[trigger] u.kids[j], (h - 1) as nat) by {
        if j != i && j != i + 1 { assert(u.kids[j] == p.kids[j]); }
    }
}

pub proof fn steal_right_keeps_loose(p: Tree, h: nat, i: nat)
    requires
        loose(p, h), h > 0, i < p.count,
        p.kids[i as int].count < 11, p.kids[i + 1 as int].count > 0,
    ensures loose(m_steal_right(p, i), h),
{
    let l = p.kids[i as int];
    let r = p.kids[i + 1 as int];
    let u = m_steal_right(p, i);
    let nl = u.kids[i as int];
    let nr = u.kids[i + 1 as int];
    assert(loose(l, (h - 1) as nat) && loose(r, (h - 1) as nat));
    if h > 1 {
        assert forall|j: int| 0 <= j < nl.kids.len() implies loose(#[trigger] nl.kids[j], (h - 2) as nat) by {
            if j < l.kids.len() { assert(nl.kids[j] == l.kids[j]); } else { assert(nl.kids[j] == r.kids[0]); }
        }
        assert forall|j: int| 0 <= j < nr.kids.len() implies loose(#[trigger] nr.kids[j], (h - 2) as nat) by {
            assert(nr.kids[j] == r.kids[j + 1]);
        }
    }
    assert(loose(nl, (h - 1) as nat) && loose(nr, (h - 1) as nat));
    assert forall|j: int| 0 <= j < u.kids.len() implies loose(#[trigger] u.kids[j], (h - 1) as nat) by {
        if j != i && j != i + 1 { assert(u.kids[j] == p.kids[j]); }
    }
}

/// The abstraction after an operation: the named children take their new
/// snapshots, every other address keeps its subtree.
pub open spec fn upd(sub: spec_fn(usize) -> Tree, a: usize, t: Tree) -> spec_fn(usize) -> Tree {
    |x: usize| if x == a { t } else { sub(x) }
}

/// `spec_merge_post` implies `m_merge` on the abstracted nodes. Beside the
/// statement the lemma takes only that the abstraction names the two merged
/// children by their snapshots. The subtrees of the other siblings are kept
/// because their addresses differ from the merged child's: the statement has
/// the node-local condition of the new parent, whose children are pairwise
/// distinct (item 7).
pub proof fn merge_refines(op: Node, ol: Node, or: Node, np: Node, nl: Node, i: usize, internal: bool,
    sub: spec_fn(usize) -> Tree)
    requires
        spec_merge_post(op, ol, or, np, nl, i, internal),
        sub(ol.id) == abs(ol, internal, sub), sub(or.id) == abs(or, internal, sub),
    ensures abs(np, true, upd(sub, ol.id, abs(nl, internal, sub))) == m_merge(abs(op, true, sub), i as nat),
{
    let sub2 = upd(sub, ol.id, abs(nl, internal, sub));
    let p = abs(op, true, sub);
    let l = p.kids[i as int];
    let r = p.kids[i + 1 as int];
    assert(l == abs(ol, internal, sub) && r == abs(or, internal, sub));
    let m = Tree { count: l.count + r.count + 1, kids: l.kids + r.kids };
    assert(abs(nl, internal, sub).kids =~= l.kids + r.kids);
    assert(abs(nl, internal, sub) == m);
    let want = p.kids.update(i as int, m).remove(i + 1 as int);
    assert forall|j: int| 0 <= j <= np.count implies #[trigger] sub2(np.kids[j]) == want[j] by {
        if j < i {
            assert(np.kids[j] == op.kids[j]);
            assert(np.kids[j] != np.kids[i as int]);
        } else if j > i {
            assert(np.kids[j] == op.kids[j + 1]);
            assert(np.kids[j] != np.kids[i as int]);
        }
    }
    assert(abs(np, true, sub2).kids =~= want);
}

/// `spec_steal_left_post` implies `m_steal_left`, as in `merge_refines`.
pub proof fn steal_left_refines(op: Node, ol: Node, or: Node, np: Node, nl: Node, nr: Node, i: usize, internal: bool,
    sub: spec_fn(usize) -> Tree)
    requires
        spec_steal_left_post(op, ol, or, np, nl, nr, i, internal),
        sub(ol.id) == abs(ol, internal, sub), sub(or.id) == abs(or, internal, sub),
    ensures abs(np, true, upd(upd(sub, ol.id, abs(nl, internal, sub)), or.id, abs(nr, internal, sub)))
        == m_steal_left(abs(op, true, sub), i as nat),
{
    let sub2 = upd(upd(sub, ol.id, abs(nl, internal, sub)), or.id, abs(nr, internal, sub));
    let p = abs(op, true, sub);
    assert(np.kids[i as int] != np.kids[i + 1 as int]);
    assert(p.kids[i as int] == abs(ol, internal, sub) && p.kids[i + 1 as int] == abs(or, internal, sub));
    let m = m_steal_left(p, i as nat);
    assert(abs(nl, internal, sub).kids =~= m.kids[i as int].kids);
    assert(abs(nr, internal, sub).kids =~= m.kids[i + 1 as int].kids);
    assert forall|j: int| 0 <= j <= np.count implies #[trigger] sub2(np.kids[j]) == m.kids[j] by {
        if j != i && j != i + 1 {
            assert(np.kids[j] == op.kids[j]);
            assert(np.kids[j] != np.kids[i as int] && np.kids[j] != np.kids[i + 1 as int]);
        }
    }
    assert(abs(np, true, sub2).kids =~= m.kids);
}

/// `spec_steal_right_post` implies `m_steal_right`, as in `merge_refines`.
pub proof fn steal_right_refines(op: Node, ol: Node, or: Node, np: Node, nl: Node, nr: Node, i: usize, internal: bool,
    sub: spec_fn(usize) -> Tree)
    requires
        spec_steal_right_post(op, ol, or, np, nl, nr, i, internal),
        sub(ol.id) == abs(ol, internal, sub), sub(or.id) == abs(or, internal, sub),
    ensures abs(np, true, upd(upd(sub, ol.id, abs(nl, internal, sub)), or.id, abs(nr, internal, sub)))
        == m_steal_right(abs(op, true, sub), i as nat),
{
    let sub2 = upd(upd(sub, ol.id, abs(nl, internal, sub)), or.id, abs(nr, internal, sub));
    let p = abs(op, true, sub);
    assert(np.kids[i as int] != np.kids[i + 1 as int]);
    assert(p.kids[i as int] == abs(ol, internal, sub) && p.kids[i + 1 as int] == abs(or, internal, sub));
    let m = m_steal_right(p, i as nat);
    assert(abs(nl, internal, sub).kids =~= m.kids[i as int].kids);
    assert(abs(nr, internal, sub).kids =~= m.kids[i + 1 as int].kids);
    assert forall|j: int| 0 <= j <= np.count implies #[trigger] sub2(np.kids[j]) == m.kids[j] by {
        if j != i && j != i + 1 {
            assert(np.kids[j] == op.kids[j]);
            assert(np.kids[j] != np.kids[i as int] && np.kids[j] != np.kids[i + 1 as int]);
        }
    }
    assert(abs(np, true, sub2).kids =~= m.kids);
}

// Part C, solver-checked half: a node snapshot is abstracted to a model node
// by naming the subtree below each child address. The node-local statements
// that the Kani harnesses assert imply the model operations.
pub open spec fn abs(n: Node, internal: bool, sub: spec_fn(usize) -> Tree) -> Tree {
    Tree {
        count: n.count as nat,
        kids: if internal { Seq::new((n.count + 1) as nat, |i: int| sub(n.kids[i])) } else { Seq::empty() },
    }
}

pub proof fn split_refines(old: Node, left: Node, right: Node, mid: usize, internal: bool, sub: spec_fn(usize) -> Tree)
    requires spec_split_post(old, left, right, mid, internal),
    ensures
        abs(left, internal, sub) == m_split(abs(old, internal, sub), mid as nat).0,
        abs(right, internal, sub) == m_split(abs(old, internal, sub), mid as nat).1,
{
    let t = abs(old, internal, sub);
    if internal {
        assert(abs(left, internal, sub).kids =~= t.kids.subrange(0, mid + 1 as int));
        assert(abs(right, internal, sub).kids =~= t.kids.subrange(mid + 1 as int, 12));
    }
}

pub proof fn insert_refines(old: Node, new: Node, i: usize, right: usize, right_count: usize, internal: bool, sub: spec_fn(usize) -> Tree)
    requires spec_insert_post(old, new, i, right, right_count, internal),
    ensures
        abs(new, internal, sub) == m_insert(abs(old, internal, sub), i as nat,
            if internal { Some(sub(right)) } else { None }),
{
    let t = abs(old, internal, sub);
    if internal {
        assert(abs(new, internal, sub).kids =~= t.kids.insert(i + 1 as int, sub(right)));
    }
}

/// The node-local condition is the node part of the model invariant.
pub proof fn node_ok_is_model_node(n: Node, internal: bool, sub: spec_fn(usize) -> Tree)
    requires spec_node_ok(n, internal),
    ensures abs(n, internal, sub).count <= 11,
        internal ==> abs(n, internal, sub).kids.len() == abs(n, internal, sub).count + 1,
        !internal ==> abs(n, internal, sub).kids.len() == 0,
{
}

// Map words (owner decision of 2026-12-09, item 5, option (a)). `BTreeMap`
// keeps `len`, the number of pairs of its tree, and `height`, the depth of its
// root. `pairs` counts the pairs of a model tree at height `h`; `kpairs`
// counts the pairs of the first `n` children of height `h`. The theorems
// below give the value of both words after each model operation that a
// pinned writer of the map is read as.
pub open spec fn pairs(t: Tree, h: nat) -> nat
    decreases h, 1nat, 0nat,
{
    if h == 0 { t.count } else { t.count + kpairs(t.kids, (h - 1) as nat, t.kids.len()) }
}

pub open spec fn kpairs(s: Seq<Tree>, h: nat, n: nat) -> nat
    decreases h + 1, 0nat, n,
{
    if n == 0 { 0 } else { kpairs(s, h, (n - 1) as nat) + pairs(s[n - 1], h) }
}

proof fn kpairs_ext(s: Seq<Tree>, t: Seq<Tree>, h: nat, n: nat)
    requires n <= s.len(), n <= t.len(), forall|j: int| 0 <= j < n ==> s[j] == t[j],
    ensures kpairs(s, h, n) == kpairs(t, h, n),
    decreases n,
{
    if n > 0 { kpairs_ext(s, t, h, (n - 1) as nat); }
}

proof fn kpairs_split(s: Seq<Tree>, h: nat, k: nat, n: nat)
    requires k <= n <= s.len(),
    ensures kpairs(s, h, n) == kpairs(s, h, k) + kpairs(s.subrange(k as int, n as int), h, (n - k) as nat),
    decreases n,
{
    let tail = s.subrange(k as int, n as int);
    if n > k {
        kpairs_split(s, h, k, (n - 1) as nat);
        let shorter = s.subrange(k as int, n - 1);
        kpairs_ext(tail, shorter, h, (n - 1 - k) as nat);
        assert(tail[n - k - 1] == s[n - 1]);
    }
}

proof fn kpairs_first(s: Seq<Tree>, h: nat, n: nat)
    requires 0 < n <= s.len(),
    ensures kpairs(s, h, n) == pairs(s[0], h) + kpairs(s.subrange(1, n as int), h, (n - 1) as nat),
{
    kpairs_split(s, h, 1, n);
    assert(kpairs(s, h, 0) == 0);
    assert(kpairs(s, h, 1) == pairs(s[0], h));
}

proof fn kpairs_concat(a: Seq<Tree>, b: Seq<Tree>, h: nat)
    ensures kpairs(a + b, h, a.len() + b.len()) == kpairs(a, h, a.len()) + kpairs(b, h, b.len()),
{
    let c = a + b;
    kpairs_split(c, h, a.len(), a.len() + b.len());
    kpairs_ext(c, a, h, a.len());
    kpairs_ext(c.subrange(a.len() as int, (a.len() + b.len()) as int), b, h, b.len());
}

proof fn kpairs_update(s: Seq<Tree>, h: nat, e: nat, c: Tree)
    requires e < s.len(),
    ensures kpairs(s.update(e as int, c), h, s.len()) + pairs(s[e as int], h) == kpairs(s, h, s.len()) + pairs(c, h),
{
    let u = s.update(e as int, c);
    let n = s.len();
    kpairs_split(s, h, e, n);
    kpairs_split(u, h, e, n);
    kpairs_ext(s, u, h, e);
    kpairs_first(s.subrange(e as int, n as int), h, (n - e) as nat);
    kpairs_first(u.subrange(e as int, n as int), h, (n - e) as nat);
    kpairs_ext(s.subrange(e as int, n as int).subrange(1, (n - e) as int),
        u.subrange(e as int, n as int).subrange(1, (n - e) as int), h, (n - e - 1) as nat);
}

proof fn kpairs_insert(s: Seq<Tree>, h: nat, i: nat, r: Tree)
    requires i <= s.len(),
    ensures kpairs(s.insert(i as int, r), h, s.len() + 1) == kpairs(s, h, s.len()) + pairs(r, h),
{
    let u = s.insert(i as int, r);
    let n = s.len();
    kpairs_split(s, h, i, n);
    kpairs_split(u, h, i, n + 1);
    kpairs_ext(s, u, h, i);
    kpairs_first(u.subrange(i as int, (n + 1) as int), h, (n + 1 - i) as nat);
    kpairs_ext(u.subrange(i as int, (n + 1) as int).subrange(1, (n + 1 - i) as int), s.subrange(i as int, n as int), h, (n - i) as nat);
}

proof fn kpairs_remove(s: Seq<Tree>, h: nat, i: nat)
    requires i < s.len(),
    ensures kpairs(s.remove(i as int), h, (s.len() - 1) as nat) + pairs(s[i as int], h) == kpairs(s, h, s.len()),
{
    let u = s.remove(i as int);
    assert(u.insert(i as int, s[i as int]) =~= s);
    kpairs_insert(u, h, i, s[i as int]);
}

/// A node split keeps every pair but the one that moves up.
proof fn split_pairs(t: Tree, h: nat, mid: nat)
    requires loose(t, h), t.count == 11, mid <= 10,
    ensures pairs(m_split(t, mid).0, h) + pairs(m_split(t, mid).1, h) + 1 == pairs(t, h),
{
    if h > 0 {
        let (l, r) = m_split(t, mid);
        kpairs_split(t.kids, (h - 1) as nat, mid + 1, 12);
        kpairs_ext(l.kids, t.kids, (h - 1) as nat, mid + 1);
    }
}

/// One level of `commit_insert`: the new pair and the pairs of the new right
/// child are added, and on a split one pair moves up.
proof fn place_pairs(t: Tree, h: nat, e: nat, right: Option<Tree>)
    requires
        loose(t, h), e <= t.count,
        h == 0 <==> right is None,
    ensures ({
        let rp: nat = match right { Some(r) => pairs(r, (h - 1) as nat), None => 0 };
        match place(t, e, right) {
            Ins::Fit(u) => pairs(u, h) == pairs(t, h) + 1 + rp,
            Ins::Split(l, r) => pairs(l, h) + pairs(r, h) == pairs(t, h) + rp,
        }
    }),
{
    if t.count < 11 {
        if h > 0 { kpairs_insert(t.kids, (h - 1) as nat, e + 1, right->Some_0); }
    } else {
        let mid = splitpoint(e);
        let (l, r) = m_split(t, mid);
        split_pairs(t, h, mid);
        if h > 0 {
            if e <= mid { kpairs_insert(l.kids, (h - 1) as nat, e + 1, right->Some_0); }
            else { kpairs_insert(r.kids, (h - 1) as nat, (e - (mid + 1)) as nat + 1, right->Some_0); }
        }
    }
}

/// `ins` adds exactly one pair: a fit has one more pair, a split's halves
/// hold the old pairs (the new one replaces the one that moves up).
pub proof fn ins_pairs(t: Tree, h: nat, root: bool, path: Seq<nat>)
    requires valid(t, h, root), path_ok(t, h, path),
    ensures match ins(t, h, path) {
        Ins::Fit(u) => pairs(u, h) == pairs(t, h) + 1,
        Ins::Split(l, r) => pairs(l, h) + pairs(r, h) == pairs(t, h),
    },
    decreases h,
{
    let e = path[0];
    valid_is_loose(t, h, root);
    if h == 0 {
        place_pairs(t, h, e, None);
    } else {
        let c = t.kids[e as int];
        let rest = path.subrange(1, path.len() as int);
        ins_pairs(c, (h - 1) as nat, false, rest);
        match ins(c, (h - 1) as nat, rest) {
            Ins::Fit(u) => {
                kpairs_update(t.kids, (h - 1) as nat, e, u);
            },
            Ins::Split(l, r) => {
                let t2 = Tree { count: t.count, kids: t.kids.update(e as int, l) };
                kpairs_update(t.kids, (h - 1) as nat, e, l);
                ins_keeps_valid(c, (h - 1) as nat, false, rest);
                valid_is_loose(l, (h - 1) as nat, false);
                assert forall|i: int| 0 <= i < t2.kids.len() implies loose(#[trigger] t2.kids[i], (h - 1) as nat) by {
                    if i != e { assert(t2.kids[i] == t.kids[i]); }
                }
                place_pairs(t2, h, e, Some(r));
            },
        }
    }
}

proof fn kpairs_short(s: Seq<Tree>, h: nat)
    ensures
        s.len() >= 1 ==> kpairs(s, h, 1) == pairs(s[0], h),
        s.len() >= 2 ==> kpairs(s, h, 2) == pairs(s[0], h) + pairs(s[1], h),
{
    assert(kpairs(s, h, 0) == 0);
    assert(kpairs(s, h, 1) == kpairs(s, h, 0) + pairs(s[0], h));
    assert(kpairs(s, h, 2) == kpairs(s, h, 1) + pairs(s[1], h));
}

/// The two map words over an optional root: no root holds no pair.
pub open spec fn map_pairs(root: Option<Tree>, h: nat) -> nat {
    match root { Some(t) => pairs(t, h), None => 0 }
}

/// `new_in`, `clear` and `into_iter` leave no root: `len == 0` and
/// `height == 0` are the words of the empty map.
pub proof fn empty_map_words()
    ensures map_pairs(None, 0) == 0,
{
}

/// The first pair of an empty map (`commit_insert` without a root, and the
/// first `bulk_push`): a fresh leaf holds one pair, at height 0.
pub proof fn first_pair_words()
    ensures pairs(m_insert(Tree { count: 0, kids: Seq::empty() }, 0, None), 0) == 1,
{
}

/// `commit_insert` (and `commit_fit`, the fit at a leaf): one more pair, and
/// the height grows by one exactly when the root splits.
pub proof fn insert_root_words(t: Tree, h: nat, path: Seq<nat>)
    requires valid(t, h, true), path_ok(t, h, path),
    ensures
        pairs(insert_root(t, h, path).0, insert_root(t, h, path).1) == pairs(t, h) + 1,
        insert_root(t, h, path).1 == if ins(t, h, path) is Split { h + 1 } else { h },
{
    ins_pairs(t, h, true, path);
    if let Ins::Split(l, r) = ins(t, h, path) {
        let u = m_insert(Tree { count: 0, kids: seq![l] }, 0, Some(r));
        assert(u.kids =~= seq![l, r]);
        kpairs_short(u.kids, h);
    }
}

/// The refusal of `plan_insert`: a root split is planned only while
/// `height < usize::BITS - 1`, so the height after `commit_insert` stays
/// below `usize::BITS` (`bits` is that width).
pub proof fn insert_height_below(t: Tree, h: nat, path: Seq<nat>, bits: nat)
    requires valid(t, h, true), path_ok(t, h, path), h < bits,
        ins(t, h, path) is Split ==> h < bits - 1,
    ensures insert_root(t, h, path).1 < bits,
{
    insert_root_words(t, h, path);
}

/// `shrink_root`: an empty internal root is replaced by its only child one
/// level down, with the same pairs.
pub open spec fn m_shrink_root(t: Tree) -> Tree { t.kids[0] }

pub proof fn shrink_root_words(t: Tree, h: nat)
    requires loose(t, h), h > 0, t.count == 0,
    ensures pairs(m_shrink_root(t), (h - 1) as nat) == pairs(t, h),
{
    kpairs_short(t.kids, (h - 1) as nat);
}

/// `pillar_from_pool`: a pillar holds no pair at any height.
pub proof fn pillar_words(h: nat)
    ensures pairs(pillar(h), h) == 0,
    decreases h,
{
    if h > 0 {
        pillar_words((h - 1) as nat);
        kpairs_short(pillar(h).kids, (h - 1) as nat);
    }
}

/// `bulk_push`: one more pair below the root.
pub proof fn push_pairs(t: Tree, h: nat)
    requires loose(t, h),
    ensures match push(t, h) { Some(u) => pairs(u, h) == pairs(t, h) + 1, None => true },
    decreases h,
{
    if h > 0 {
        push_pairs(t.kids[t.count as int], (h - 1) as nat);
        match push(t.kids[t.count as int], (h - 1) as nat) {
            Some(c) => { kpairs_update(t.kids, (h - 1) as nat, t.count, c); },
            None => {
                if t.count < 11 {
                    pillar_words((h - 1) as nat);
                    kpairs_insert(t.kids, (h - 1) as nat, t.count + 1, pillar((h - 1) as nat));
                }
            },
        }
    }
}

/// The root step of `bulk_push`: one more pair, and one more level exactly
/// when the whole border is full.
pub proof fn push_root_words(t: Tree, h: nat)
    requires loose(t, h),
    ensures
        pairs(push_root(t, h).0, push_root(t, h).1) == pairs(t, h) + 1,
        push_root(t, h).1 == if push(t, h) is None { h + 1 } else { h },
{
    push_pairs(t, h);
    if push(t, h) is None {
        let u = m_insert(Tree { count: 0, kids: seq![t] }, 0, Some(pillar(h)));
        assert(u.kids =~= seq![t, pillar(h)]);
        pillar_words(h);
        kpairs_short(u.kids, h);
    }
}

/// The two map words of a map with `root` at height `h`: `len` counts its
/// pairs and `h` is below the word width `bits`.
pub open spec fn words_ok(root: Option<Tree>, h: nat, len: nat, bits: nat) -> bool {
    len == map_pairs(root, h) && h < bits
}

/// `clone_node` read as the identity on the model tree. The faithfulness of
/// the copy is on the projection side only (the pinned body of `clone_node`).
pub open spec fn m_clone(t: Tree) -> Tree { t }

/// The clones copy `height` and `len` and the model tree: identity model;
/// clone faithfulness is projection-only.
pub proof fn clone_words(root: Option<Tree>, h: nat, len: nat, bits: nat)
    requires words_ok(root, h, len, bits),
    ensures words_ok(match root { Some(t) => Some(m_clone(t)), None => None }, h, len, bits),
{
}

/// The move of `try_append`: the destination takes the source's three words
/// unchanged and the source is left without a root, `len` and `height` 0.
pub proof fn move_words(root: Option<Tree>, h: nat, len: nat, bits: nat)
    requires words_ok(root, h, len, bits),
    ensures words_ok(root, h, len, bits), words_ok(None, 0, 0, bits),
{
}

// The height of packed construction. `bulk_push` grows a new root only when
// its whole right border is full; it has no refusal of its own. Between
// pushes the tree is `packed`: every child left of the border is `full`
// (every node holds 11 pairs). A full tree of height `h` holds
// `12^(h+1) - 1` pairs, so a new root of height `h + 1` needs
// `2^(h+1) < 12^(h+1) <= len + 1 <= 2^bits`, that is `h + 1 < bits`.
pub open spec fn pow12(n: nat) -> nat decreases n { if n == 0 { 1 } else { 12 * pow12((n - 1) as nat) } }
pub open spec fn pow2(n: nat) -> nat decreases n { if n == 0 { 1 } else { 2 * pow2((n - 1) as nat) } }

pub open spec fn full(t: Tree, h: nat) -> bool
    decreases h,
{
    t.count == 11 && if h == 0 { t.kids.len() == 0 } else {
        t.kids.len() == 12 && forall|i: int| 0 <= i < 12 ==> full(#[trigger] t.kids[i], (h - 1) as nat)
    }
}

pub open spec fn packed(t: Tree, h: nat) -> bool
    decreases h,
{
    t.count <= 11 && if h == 0 { t.kids.len() == 0 } else {
        t.kids.len() == t.count + 1
            && (forall|i: int| 0 <= i < t.count ==> full(#[trigger] t.kids[i], (h - 1) as nat))
            && packed(t.kids[t.count as int], (h - 1) as nat)
    }
}

proof fn kpairs_uniform(s: Seq<Tree>, h: nat, n: nat, v: nat)
    requires n <= s.len(), forall|i: int| 0 <= i < n ==> pairs(#[trigger] s[i], h) == v,
    ensures kpairs(s, h, n) == n * v,
    decreases n,
{
    if n > 0 {
        kpairs_uniform(s, h, (n - 1) as nat, v);
        assert(kpairs(s, h, n) == kpairs(s, h, (n - 1) as nat) + pairs(s[n - 1], h));
        assert(pairs(s[n - 1], h) == v);
        let k = (n - 1) as nat;
        assert(k * v + v == n * v) by (nonlinear_arith) requires n == k + 1;
    } else {
        assert(n * v == 0) by (nonlinear_arith) requires n == 0;
    }
}

proof fn full_pairs(t: Tree, h: nat)
    requires full(t, h),
    ensures pairs(t, h) + 1 == pow12(h + 1),
    decreases h,
{
    assert(pow12(h + 1) == 12 * pow12(h));
    pow12_positive(h);
    if h == 0 {
        assert(pow12(0) == 1);
    } else {
        assert forall|i: int| 0 <= i < 12 implies pairs(#[trigger] t.kids[i], (h - 1) as nat) == pow12(h) - 1 by {
            full_pairs(t.kids[i], (h - 1) as nat);
        }
        let v = (pow12(h) - 1) as nat;
        kpairs_uniform(t.kids, (h - 1) as nat, 12, v);
        assert(12 * v + 11 + 1 == 12 * pow12(h)) by (nonlinear_arith) requires v + 1 == pow12(h);
    }
}

proof fn pow12_positive(n: nat)
    ensures pow12(n) >= 1,
    decreases n,
{
    if n > 0 { pow12_positive((n - 1) as nat); }
}

proof fn pow2_below_pow12(n: nat)
    requires n >= 1,
    ensures pow2(n) < pow12(n),
    decreases n,
{
    assert(pow2(n) == 2 * pow2((n - 1) as nat));
    assert(pow12(n) == 12 * pow12((n - 1) as nat));
    if n == 1 {
        assert(pow2(0) == 1 && pow12(0) == 1);
    } else {
        pow2_below_pow12((n - 1) as nat);
    }
}

proof fn pow2_monotone(a: nat, b: nat)
    requires a >= b,
    ensures pow2(a) >= pow2(b),
    decreases a,
{
    if a > b { pow2_monotone((a - 1) as nat, b); }
}

proof fn full_is_packed(t: Tree, h: nat)
    requires full(t, h),
    ensures packed(t, h), loose(t, h),
    decreases h,
{
    if h > 0 {
        assert forall|i: int| 0 <= i < t.kids.len() implies loose(#[trigger] t.kids[i], (h - 1) as nat) by {
            full_is_packed(t.kids[i], (h - 1) as nat);
        }
        full_is_packed(t.kids[11], (h - 1) as nat);
    }
}

proof fn packed_is_loose(t: Tree, h: nat)
    requires packed(t, h),
    ensures loose(t, h),
    decreases h,
{
    if h > 0 {
        assert forall|i: int| 0 <= i < t.kids.len() implies loose(#[trigger] t.kids[i], (h - 1) as nat) by {
            if i < t.count { full_is_packed(t.kids[i], (h - 1) as nat); }
            else { packed_is_loose(t.kids[i], (h - 1) as nat); }
        }
    }
}

proof fn pillar_is_packed(h: nat)
    ensures packed(pillar(h), h),
    decreases h,
{
    if h > 0 {
        pillar_is_packed((h - 1) as nat);
        assert(pillar(h).kids[0] == pillar((h - 1) as nat));
    }
}

/// A packed tree whose border is full (`push` finds no room) is full.
proof fn packed_without_room_is_full(t: Tree, h: nat)
    requires packed(t, h), push(t, h) is None,
    ensures full(t, h),
    decreases h,
{
    if h > 0 {
        packed_without_room_is_full(t.kids[t.count as int], (h - 1) as nat);
        assert forall|i: int| 0 <= i < 12 implies full(#[trigger] t.kids[i], (h - 1) as nat) by {}
    }
}

/// `bulk_push` keeps the tree packed.
pub proof fn push_root_keeps_packed(t: Tree, h: nat)
    requires packed(t, h),
    ensures packed(push_root(t, h).0, push_root(t, h).1),
{
    push_keeps_packed(t, h);
    if push(t, h) is None {
        packed_without_room_is_full(t, h);
        pillar_is_packed(h);
        let u = m_insert(Tree { count: 0, kids: seq![t] }, 0, Some(pillar(h)));
        assert(u.kids =~= seq![t, pillar(h)]);
    }
}

proof fn push_keeps_packed(t: Tree, h: nat)
    requires packed(t, h),
    ensures match push(t, h) { Some(u) => packed(u, h), None => true },
    decreases h,
{
    if h > 0 {
        let b = t.kids[t.count as int];
        push_keeps_packed(b, (h - 1) as nat);
        match push(b, (h - 1) as nat) {
            Some(c) => {
                let u = Tree { count: t.count, kids: t.kids.update(t.count as int, c) };
                assert forall|i: int| 0 <= i < u.count implies full(#[trigger] u.kids[i], (h - 1) as nat) by {
                    assert(u.kids[i] == t.kids[i]);
                }
            },
            None => {
                if t.count < 11 {
                    packed_without_room_is_full(b, (h - 1) as nat);
                    pillar_is_packed((h - 1) as nat);
                    let u = m_insert(t, t.count, Some(pillar((h - 1) as nat)));
                    assert forall|i: int| 0 <= i < u.count implies full(#[trigger] u.kids[i], (h - 1) as nat) by {
                        assert(u.kids[i] == t.kids[i]);
                    }
                    assert(u.kids[u.count as int] == pillar((h - 1) as nat));
                }
            },
        }
    }
}

/// The first pair of packed construction is a packed leaf.
pub proof fn first_pair_is_packed()
    ensures packed(m_insert(Tree { count: 0, kids: Seq::empty() }, 0, None), 0),
{
}

/// The new root of `bulk_push` stays below `usize::BITS`: `len` is a word
/// (`len < 2^bits`) and counts the pairs of the full old tree.
pub proof fn push_root_height_below(t: Tree, h: nat, len: nat, bits: nat)
    requires packed(t, h), len == pairs(t, h), len < pow2(bits), push(t, h) is None,
    ensures push_root(t, h).1 < bits,
{
    packed_without_room_is_full(t, h);
    full_pairs(t, h);
    pow2_below_pow12(h + 1);
    if h + 1 >= bits { pow2_monotone(h + 1, bits); }
}

// Removal (`BTreeMap::remove_at`). The pair is removed at a leaf (an internal
// pair is first swapped with its predecessor, which moves no count). Walking
// up, a child below the floor (4 pairs) is repaired by its parent exactly as
// the product loop does: a steal from the left sibling when `i > 0` and the
// two do not fit together, a steal from the right sibling when `i == 0` and
// the two do not fit, otherwise a merge with the left sibling (`i > 0`) or the
// right one. A steal ends the walk (the parent keeps its count); a merge moves
// the check to the parent. An internal root left without pairs is replaced by
// its only child (`shrink_root`).
pub open spec fn m_fix(p: Tree, i: nat) -> Tree {
    if i > 0 && p.kids[i - 1].count + p.kids[i as int].count + 1 > 11 { m_steal_left(p, (i - 1) as nat) }
    else if i == 0 && 0 < p.count && p.kids[1].count + p.kids[0].count + 1 > 11 { m_steal_right(p, 0) }
    else { m_merge(p, if i > 0 { (i - 1) as nat } else { 0 }) }
}

pub open spec fn rpath_ok(t: Tree, h: nat, path: Seq<nat>) -> bool
    decreases h,
{
    path.len() == h + 1 && if h == 0 { path[0] < t.count } else {
        path[0] <= t.count && rpath_ok(t.kids[path[0] as int], (h - 1) as nat, path.subrange(1, path.len() as int))
    }
}

pub open spec fn rem(t: Tree, h: nat, path: Seq<nat>) -> Tree
    decreases h,
{
    let e = path[0];
    if h == 0 { Tree { count: (t.count - 1) as nat, kids: t.kids } }
    else {
        let c = rem(t.kids[e as int], (h - 1) as nat, path.subrange(1, path.len() as int));
        let u = Tree { count: t.count, kids: t.kids.update(e as int, c) };
        if c.count < 5 { m_fix(u, e) } else { u }
    }
}

pub open spec fn rem_root(t: Tree, h: nat, path: Seq<nat>) -> (Tree, nat) {
    let r = rem(t, h, path);
    if h > 0 && r.count == 0 { (m_shrink_root(r), (h - 1) as nat) } else { (r, h) }
}

/// The node after removal below it: the occupancy floor lowered to 4, every
/// child valid. At the root the floor is 0 and an internal root may be empty.
pub open spec fn low(t: Tree, h: nat, root: bool) -> bool {
    t.count <= 11 && (root || t.count >= 4)
        && if h == 0 { t.kids.len() == 0 } else {
            t.kids.len() == t.count + 1
                && forall|i: int| 0 <= i < t.kids.len() ==> valid(#[trigger] t.kids[i], (h - 1) as nat, false)
        }
}

proof fn merge_pairs(p: Tree, h: nat, i: nat)
    requires loose(p, h), h > 0, i < p.count,
    ensures pairs(m_merge(p, i), h) == pairs(p, h),
{
    let l = p.kids[i as int];
    let r = p.kids[i + 1 as int];
    let m = Tree { count: l.count + r.count + 1, kids: l.kids + r.kids };
    assert(loose(l, (h - 1) as nat) && loose(r, (h - 1) as nat));
    if h > 1 { kpairs_concat(l.kids, r.kids, (h - 2) as nat); }
    assert(pairs(m, (h - 1) as nat) == pairs(l, (h - 1) as nat) + pairs(r, (h - 1) as nat) + 1);
    let u = p.kids.update(i as int, m);
    kpairs_update(p.kids, (h - 1) as nat, i, m);
    assert(u[i + 1 as int] == r);
    kpairs_remove(u, (h - 1) as nat, i + 1);
}

proof fn steal_left_pairs(p: Tree, h: nat, i: nat)
    requires loose(p, h), h > 0, i < p.count, p.kids[i as int].count > 0,
    ensures pairs(m_steal_left(p, i), h) == pairs(p, h),
{
    let l = p.kids[i as int];
    let r = p.kids[i + 1 as int];
    let u = m_steal_left(p, i);
    let nl = u.kids[i as int];
    let nr = u.kids[i + 1 as int];
    assert(loose(l, (h - 1) as nat) && loose(r, (h - 1) as nat));
    if h > 1 {
        let g = (h - 2) as nat;
        kpairs_split(l.kids, g, l.count, l.count + 1);
        kpairs_ext(nl.kids, l.kids, g, l.count);
        let tail = l.kids.subrange(l.count as int, (l.count + 1) as int);
        kpairs_short(tail, g);
        assert(tail[0] == l.kids[l.count as int]);
        kpairs_concat(seq![l.kids[l.count as int]], r.kids, g);
        kpairs_short(seq![l.kids[l.count as int]], g);
        assert(nr.kids == seq![l.kids[l.count as int]] + r.kids);
    }
    assert(pairs(nl, (h - 1) as nat) + pairs(nr, (h - 1) as nat) == pairs(l, (h - 1) as nat) + pairs(r, (h - 1) as nat));
    let a = p.kids.update(i as int, nl);
    kpairs_update(p.kids, (h - 1) as nat, i, nl);
    assert(a[i + 1 as int] == r);
    kpairs_update(a, (h - 1) as nat, i + 1, nr);
}

proof fn steal_right_pairs(p: Tree, h: nat, i: nat)
    requires loose(p, h), h > 0, i < p.count, p.kids[i + 1 as int].count > 0,
    ensures pairs(m_steal_right(p, i), h) == pairs(p, h),
{
    let l = p.kids[i as int];
    let r = p.kids[i + 1 as int];
    let u = m_steal_right(p, i);
    let nl = u.kids[i as int];
    let nr = u.kids[i + 1 as int];
    assert(loose(l, (h - 1) as nat) && loose(r, (h - 1) as nat));
    if h > 1 {
        let g = (h - 2) as nat;
        let first = seq![r.kids[0]];
        assert(nl.kids == l.kids + first);
        kpairs_concat(l.kids, first, g);
        kpairs_short(first, g);
        kpairs_first(r.kids, g, r.kids.len());
        assert(nr.kids == r.kids.subrange(1, r.kids.len() as int));
    }
    assert(pairs(nl, (h - 1) as nat) + pairs(nr, (h - 1) as nat) == pairs(l, (h - 1) as nat) + pairs(r, (h - 1) as nat));
    let a = p.kids.update(i as int, nl);
    kpairs_update(p.kids, (h - 1) as nat, i, nl);
    assert(a[i + 1 as int] == r);
    kpairs_update(a, (h - 1) as nat, i + 1, nr);
}

proof fn low_is_loose(t: Tree, h: nat, root: bool)
    requires low(t, h, root),
    ensures loose(t, h),
{
    if h > 0 {
        assert forall|j: int| 0 <= j < t.kids.len() implies loose(#[trigger] t.kids[j], (h - 1) as nat) by {
            valid_is_loose(t.kids[j], (h - 1) as nat, false);
        }
    }
}

proof fn valid_is_low(t: Tree, h: nat, root: bool)
    requires valid(t, h, root),
    ensures low(t, h, root),
{
}

proof fn low_floor_is_valid(t: Tree, h: nat)
    requires low(t, h, false), t.count >= 5,
    ensures valid(t, h, false),
{
}

/// A node of height `ch` made of two valid siblings' children and a separator.
proof fn joined_valid(a: Seq<Tree>, b: Seq<Tree>, count: nat, ch: nat)
    requires
        5 <= count <= 11,
        ch == 0 ==> a.len() == 0 && b.len() == 0,
        ch > 0 ==> a.len() + b.len() == count + 1,
        ch > 0 ==> forall|j: int| 0 <= j < a.len() ==> valid(#[trigger] a[j], (ch - 1) as nat, false),
        ch > 0 ==> forall|j: int| 0 <= j < b.len() ==> valid(#[trigger] b[j], (ch - 1) as nat, false),
    ensures valid(Tree { count, kids: a + b }, ch, false),
{
    let n = Tree { count, kids: a + b };
    if ch > 0 {
        assert forall|j: int| 0 <= j < n.kids.len() implies valid(#[trigger] n.kids[j], (ch - 1) as nat, false) by {
            if j < a.len() { assert(n.kids[j] == a[j]); } else { assert(n.kids[j] == b[j - a.len()]); }
        }
    } else {
        assert(n.kids =~= Seq::<Tree>::empty());
    }
}

/// The repair of an underflowing child `i` (count 4, every grandchild valid):
/// each kernel call is under its precondition, the pairs are kept, and the
/// parent loses a pair only on a merge.
pub proof fn fix_step(p: Tree, h: nat, root: bool, i: nat)
    requires
        h > 0, p.count <= 11, (root ==> p.count >= 1), (!root ==> p.count >= 5),
        p.kids.len() == p.count + 1, i <= p.count,
        low(p.kids[i as int], (h - 1) as nat, false), p.kids[i as int].count == 4,
        forall|j: int| 0 <= j < p.kids.len() && j != i ==> valid(#[trigger] p.kids[j], (h - 1) as nat, false),
    ensures
        pairs(m_fix(p, i), h) == pairs(p, h),
        low(m_fix(p, i), h, root),
        fix_premises(p, i),
{
    let g = (h - 1) as nat;
    let c = p.kids[i as int];
    assert(loose(p, h)) by {
        assert forall|j: int| 0 <= j < p.kids.len() implies loose(#[trigger] p.kids[j], g) by {
            if j == i { low_is_loose(c, g, false); } else { valid_is_loose(p.kids[j], g, false); }
        }
    }
    if i > 0 && p.kids[i - 1].count + c.count + 1 > 11 {
        let s = (i - 1) as nat;
        let l = p.kids[s as int];
        steal_left_pairs(p, h, s);
        let u = m_steal_left(p, s);
        let nl = u.kids[s as int];
        let nr = u.kids[i as int];
        if h > 1 {
            assert forall|j: int| 0 <= j < nl.kids.len() implies valid(#[trigger] nl.kids[j], (h - 2) as nat, false) by {
                assert(nl.kids[j] == l.kids[j]);
            }
            assert forall|j: int| 0 <= j < nr.kids.len() implies valid(#[trigger] nr.kids[j], (h - 2) as nat, false) by {
                if j == 0 { assert(nr.kids[j] == l.kids[l.count as int]); } else { assert(nr.kids[j] == c.kids[j - 1]); }
            }
        }
        assert(valid(nl, g, false) && valid(nr, g, false));
        assert forall|j: int| 0 <= j < u.kids.len() implies valid(#[trigger] u.kids[j], g, false) by {
            if j != s && j != i { assert(u.kids[j] == p.kids[j]); }
        }
    } else if i == 0 && 0 < p.count && p.kids[1].count + p.kids[0].count + 1 > 11 {
        let r = p.kids[1];
        steal_right_pairs(p, h, 0);
        let u = m_steal_right(p, 0);
        let nl = u.kids[0];
        let nr = u.kids[1];
        if h > 1 {
            assert forall|j: int| 0 <= j < nl.kids.len() implies valid(#[trigger] nl.kids[j], (h - 2) as nat, false) by {
                if j < c.kids.len() { assert(nl.kids[j] == c.kids[j]); } else { assert(nl.kids[j] == r.kids[0]); }
            }
            assert forall|j: int| 0 <= j < nr.kids.len() implies valid(#[trigger] nr.kids[j], (h - 2) as nat, false) by {
                assert(nr.kids[j] == r.kids[j + 1]);
            }
        }
        assert(valid(nl, g, false) && valid(nr, g, false));
        assert forall|j: int| 0 <= j < u.kids.len() implies valid(#[trigger] u.kids[j], g, false) by {
            if j != 0 && j != 1 { assert(u.kids[j] == p.kids[j]); }
        }
    } else {
        let s: nat = if i > 0 { (i - 1) as nat } else { 0 };
        let l = p.kids[s as int];
        let r = p.kids[s + 1 as int];
        merge_pairs(p, h, s);
        joined_valid(l.kids, r.kids, l.count + r.count + 1, g);
        let u = m_merge(p, s);
        let mg = Tree { count: l.count + r.count + 1, kids: l.kids + r.kids };
        assert forall|j: int| 0 <= j < u.kids.len() implies valid(#[trigger] u.kids[j], g, false) by {
            if j < s { assert(u.kids[j] == p.kids[j]); }
            else if j == s { assert(u.kids[j] == mg); }
            else { assert(u.kids[j] == p.kids[j + 1]); }
        }
    }
}

/// The kernel preconditions at the repair: the steal takes from a sibling
/// with pairs into a child with room; the merge fits in one node.
pub open spec fn fix_premises(p: Tree, i: nat) -> bool {
    if i > 0 && p.kids[i - 1].count + p.kids[i as int].count + 1 > 11 {
        p.kids[i - 1].count > 0 && p.kids[i as int].count < 11
    } else if i == 0 && 0 < p.count && p.kids[1].count + p.kids[0].count + 1 > 11 {
        p.kids[0].count < 11 && p.kids[1].count > 0
    } else {
        let s: nat = if i > 0 { (i - 1) as nat } else { 0 };
        s < p.count && p.kids[s as int].count + p.kids[s + 1 as int].count + 1 <= 11
    }
}

/// Removal at every level: one pair fewer, the node `low`, and every repair
/// under its kernel preconditions.
pub proof fn rem_props(t: Tree, h: nat, root: bool, path: Seq<nat>)
    requires valid(t, h, root), rpath_ok(t, h, path),
    ensures pairs(rem(t, h, path), h) + 1 == pairs(t, h), low(rem(t, h, path), h, root),
    decreases h,
{
    if h > 0 {
        let e = path[0];
        let rest = path.subrange(1, path.len() as int);
        let c0 = t.kids[e as int];
        rem_props(c0, (h - 1) as nat, false, rest);
        let c = rem(c0, (h - 1) as nat, rest);
        let u = Tree { count: t.count, kids: t.kids.update(e as int, c) };
        valid_is_loose(c0, (h - 1) as nat, false);
        kpairs_update(t.kids, (h - 1) as nat, e, c);
        if c.count < 5 {
            fix_step(u, h, root, e);
        } else {
            low_floor_is_valid(c, (h - 1) as nat);
            assert forall|j: int| 0 <= j < u.kids.len() implies valid(#[trigger] u.kids[j], (h - 1) as nat, false) by {
                if j != e { assert(u.kids[j] == t.kids[j]); }
            }
        }
    }
}

/// `remove_at` with `shrink_root`: one pair fewer, a valid root, and the
/// height never above the old one.
pub proof fn rem_root_words(t: Tree, h: nat, path: Seq<nat>)
    requires valid(t, h, true), rpath_ok(t, h, path),
    ensures
        pairs(rem_root(t, h, path).0, rem_root(t, h, path).1) + 1 == pairs(t, h),
        rem_root(t, h, path).1 <= h,
        valid(rem_root(t, h, path).0, rem_root(t, h, path).1, true),
{
    rem_props(t, h, true, path);
    let r = rem(t, h, path);
    if h > 0 && r.count == 0 {
        low_is_loose(r, h, true);
        shrink_root_words(r, h);
        assert(valid(r.kids[0], (h - 1) as nat, false));
        valid_false_is_root(r.kids[0], (h - 1) as nat);
    }
}

proof fn valid_false_is_root(t: Tree, h: nat)
    requires valid(t, h, false),
    ensures valid(t, h, true),
{
}

// Split (`BTreeMap::try_split_off`). The right map starts as a pillar of the
// same height. Along the search path, `node::move_suffix` leaves the pairs
// before edge `i` (and the children up to `i`) on the left and moves the rest
// to the pillar node, whose edge zero takes the right part of child `i`.
// `fix_border` then shrinks empty roots, repairs the selected border top down
// (a merge when the two border children fit, else steals until the border
// child holds 6 pairs; at most 6 steals) and shrinks again. `count_subtree`
// counts the pairs of the lower map and the other takes the rest.
pub open spec fn spath_ok(t: Tree, h: nat, path: Seq<nat>) -> bool
    decreases h,
{
    path.len() == h + 1 && path[0] <= t.count
        && (h > 0 ==> spath_ok(t.kids[path[0] as int], (h - 1) as nat, path.subrange(1, path.len() as int)))
}

pub open spec fn msplit(t: Tree, h: nat, path: Seq<nat>) -> (Tree, Tree)
    decreases h,
{
    let i = path[0];
    if h == 0 {
        (Tree { count: i, kids: Seq::empty() }, Tree { count: (t.count - i) as nat, kids: Seq::empty() })
    } else {
        let (lc, rc) = msplit(t.kids[i as int], (h - 1) as nat, path.subrange(1, path.len() as int));
        (Tree { count: i, kids: t.kids.subrange(0, i as int).push(lc) },
         Tree { count: (t.count - i) as nat, kids: seq![rc] + t.kids.subrange((i + 1) as int, t.kids.len() as int) })
    }
}

pub proof fn msplit_props(t: Tree, h: nat, path: Seq<nat>)
    requires loose(t, h), spath_ok(t, h, path),
    ensures
        pairs(msplit(t, h, path).0, h) + pairs(msplit(t, h, path).1, h) == pairs(t, h),
        loose(msplit(t, h, path).0, h), loose(msplit(t, h, path).1, h),
    decreases h,
{
    if h > 0 {
        let i = path[0];
        let g = (h - 1) as nat;
        let rest = path.subrange(1, path.len() as int);
        let c = t.kids[i as int];
        msplit_props(c, g, rest);
        let (lc, rc) = msplit(c, g, rest);
        let (l, r) = msplit(t, h, path);
        let n = t.kids.len();
        // left: kids[0..i] and lc
        kpairs_split(t.kids, g, i, n);
        kpairs_first(t.kids.subrange(i as int, n as int), g, (n - i) as nat);
        assert(l.kids =~= t.kids.subrange(0, i as int) + seq![lc]);
        kpairs_concat(t.kids.subrange(0, i as int), seq![lc], g);
        kpairs_short(seq![lc], g);
        kpairs_ext(t.kids, t.kids.subrange(0, i as int), g, i);
        // right: rc and kids[i+1..]
        kpairs_concat(seq![rc], t.kids.subrange((i + 1) as int, n as int), g);
        kpairs_short(seq![rc], g);
        kpairs_ext(t.kids.subrange(i as int, n as int).subrange(1, (n - i) as int), t.kids.subrange((i + 1) as int, n as int), g,
            (n - i - 1) as nat);
        assert forall|j: int| 0 <= j < l.kids.len() implies loose(#[trigger] l.kids[j], g) by {
            if j < i { assert(l.kids[j] == t.kids[j]); } else { assert(l.kids[j] == lc); }
        }
        assert forall|j: int| 0 <= j < r.kids.len() implies loose(#[trigger] r.kids[j], g) by {
            if j == 0 { assert(r.kids[j] == rc); } else { assert(r.kids[j] == t.kids[j + i]); }
        }
    }
}

pub open spec fn shrink_all(t: Tree, h: nat) -> (Tree, nat)
    decreases h,
{
    if h > 0 && t.count == 0 { shrink_all(t.kids[0], (h - 1) as nat) } else { (t, h) }
}

pub proof fn shrink_all_props(t: Tree, h: nat)
    requires loose(t, h),
    ensures pairs(shrink_all(t, h).0, shrink_all(t, h).1) == pairs(t, h), shrink_all(t, h).1 <= h,
        loose(shrink_all(t, h).0, shrink_all(t, h).1),
    decreases h,
{
    if h > 0 && t.count == 0 {
        shrink_root_words(t, h);
        shrink_all_props(t.kids[0], (h - 1) as nat);
    }
}

/// The steal loop of `fix_border` at separator `sep`, with fuel `k`: steal
/// into the border child until it holds 6 pairs.
pub open spec fn steals(p: Tree, sep: nat, left: bool, k: nat) -> Tree
    decreases k,
{
    if k == 0 { p } else {
        let n = if left { p.kids[sep as int] } else { p.kids[sep + 1 as int] };
        if n.count >= 6 { p }
        else { steals(if left { m_steal_right(p, sep) } else { m_steal_left(p, sep) }, sep, left, (k - 1) as nat) }
    }
}

proof fn steals_props(p: Tree, h: nat, sep: nat, left: bool, k: nat)
    requires
        loose(p, h), h > 0, sep < p.count,
        p.kids[sep as int].count + p.kids[sep + 1 as int].count >= 11,
    ensures
        loose(steals(p, sep, left, k), h), pairs(steals(p, sep, left, k), h) == pairs(p, h),
        steals(p, sep, left, k).count == p.count,
        steals(p, sep, left, k).kids[sep as int].count + steals(p, sep, left, k).kids[sep + 1 as int].count
            == p.kids[sep as int].count + p.kids[sep + 1 as int].count,
    decreases k,
{
    if k > 0 {
        let n = if left { p.kids[sep as int] } else { p.kids[sep + 1 as int] };
        if n.count < 6 {
            let q = if left { m_steal_right(p, sep) } else { m_steal_left(p, sep) };
            if left {
                steal_right_keeps_loose(p, h, sep);
                steal_right_pairs(p, h, sep);
            } else {
                steal_left_keeps_loose(p, h, sep);
                steal_left_pairs(p, h, sep);
            }
            steals_props(q, h, sep, left, (k - 1) as nat);
        }
    }
}

/// `fix_border` below the root: top down along the selected border.
pub open spec fn border(t: Tree, h: nat, left: bool) -> Tree
    decreases h,
{
    if h == 0 || t.count == 0 { t } else {
        let sep: nat = if left { 0 } else { (t.count - 1) as nat };
        let a = t.kids[sep as int];
        let b = t.kids[sep + 1 as int];
        if a.count + 1 + b.count <= 11 {
            let p = m_merge(t, sep);
            Tree { count: p.count, kids: p.kids.update(sep as int, border(p.kids[sep as int], (h - 1) as nat, left)) }
        } else {
            let p = steals(t, sep, left, 6);
            let j: nat = if left { sep } else { sep + 1 };
            Tree { count: p.count, kids: p.kids.update(j as int, border(p.kids[j as int], (h - 1) as nat, left)) }
        }
    }
}

pub proof fn border_props(t: Tree, h: nat, left: bool)
    requires loose(t, h),
    ensures loose(border(t, h, left), h), pairs(border(t, h, left), h) == pairs(t, h),
    decreases h,
{
    if h > 0 && t.count > 0 {
        let g = (h - 1) as nat;
        let sep: nat = if left { 0 } else { (t.count - 1) as nat };
        let a = t.kids[sep as int];
        let b = t.kids[sep + 1 as int];
        let (p, j) = if a.count + 1 + b.count <= 11 {
            merge_keeps_loose(t, h, sep);
            merge_pairs(t, h, sep);
            (m_merge(t, sep), sep)
        } else {
            steals_props(t, h, sep, left, 6);
            (steals(t, sep, left, 6), if left { sep } else { sep + 1 })
        };
        assert(loose(p.kids[j as int], g));
        border_props(p.kids[j as int], g, left);
        let c = border(p.kids[j as int], g, left);
        kpairs_update(p.kids, g, j, c);
        let u = Tree { count: p.count, kids: p.kids.update(j as int, c) };
        assert forall|x: int| 0 <= x < u.kids.len() implies loose(#[trigger] u.kids[x], g) by {
            if x != j { assert(u.kids[x] == p.kids[x]); }
        }
    }
}

/// One side after the split: shrink, repair the border, shrink.
pub open spec fn side(t: Tree, h: nat, left: bool) -> (Tree, nat) {
    let (a, ha) = shrink_all(t, h);
    shrink_all(border(a, ha, left), ha)
}

/// `try_split_off`: the two maps hold every pair of the old one, at heights
/// no greater than the old height; `count_subtree` of either side gives its
/// `len`, and the other side's `len` is the rest.
pub proof fn split_off_words(t: Tree, h: nat, path: Seq<nat>)
    requires valid(t, h, true), spath_ok(t, h, path),
    ensures ({
        let (l, r) = msplit(t, h, path);
        let (lt, lh) = side(l, h, false);
        let (rt, rh) = side(r, h, true);
        pairs(lt, lh) + pairs(rt, rh) == pairs(t, h) && lh <= h && rh <= h
    }),
{
    valid_is_loose(t, h, true);
    msplit_props(t, h, path);
    let (l, r) = msplit(t, h, path);
    shrink_all_props(l, h);
    shrink_all_props(r, h);
    let (la, lah) = shrink_all(l, h);
    let (ra, rah) = shrink_all(r, h);
    border_props(la, lah, false);
    border_props(ra, rah, true);
    shrink_all_props(border(la, lah, false), lah);
    shrink_all_props(border(ra, rah, true), rah);
}


// The search of `BTreeMap::search` (a reviewed projection of the pinned
// product body). At each level the index starts at 0 and moves right while
// the user's comparison says Greater, stops on Less and finds on Equal. The
// replies are an arbitrary function of the level and the index: only one node
// per level is visited, and nothing is assumed of the user's `Ord`.
pub enum Reply { Less, Equal, Greater }

pub open spec fn scan(count: nat, i: nat, h: nat, reply: spec_fn(nat, nat) -> Reply) -> (nat, bool)
    decreases count - i,
{
    if i < count {
        match reply(h, i) {
            Reply::Equal => (i, true),
            Reply::Less => (i, false),
            Reply::Greater => scan(count, i + 1, h, reply),
        }
    } else {
        (i, false)
    }
}

pub proof fn scan_props(count: nat, i: nat, h: nat, reply: spec_fn(nat, nat) -> Reply)
    requires i <= count,
    ensures scan(count, i, h, reply).0 <= count,
        scan(count, i, h, reply).1 ==> scan(count, i, h, reply).0 < count,
    decreases count - i,
{
    if i < count {
        match reply(h, i) {
            Reply::Greater => scan_props(count, i + 1, h, reply),
            _ => {},
        }
    }
}

/// `Search::Found` (a pair) or `Search::Vacant(Some(..))` (a leaf edge), as
/// the path of indices from the root.
pub enum Searched { Pair(Seq<nat>), Edge(Seq<nat>) }

pub open spec fn m_search(t: Tree, h: nat, reply: spec_fn(nat, nat) -> Reply) -> Searched
    decreases h,
{
    let (i, found) = scan(t.count, 0, h, reply);
    if found {
        Searched::Pair(seq![i])
    } else if h == 0 {
        Searched::Edge(seq![i])
    } else {
        match m_search(t.kids[i as int], (h - 1) as nat, reply) {
            Searched::Pair(p) => Searched::Pair(seq![i] + p),
            Searched::Edge(p) => Searched::Edge(seq![i] + p),
        }
    }
}

/// A path to an initialized pair: edges on the way down, a pair index last.
pub open spec fn pair_ok(t: Tree, h: nat, path: Seq<nat>) -> bool
    decreases h,
{
    path.len() >= 1 && path[0] <= t.count
        && if path.len() == 1 { path[0] < t.count } else if h == 0 { false } else {
            pair_ok(t.kids[path[0] as int], (h - 1) as nat, path.subrange(1, path.len() as int))
        }
}

/// Whatever the user's comparison replies, a search of a valid tree ends at a
/// pair it may read or at a leaf edge that `path_ok` admits.
pub proof fn search_paths_ok(t: Tree, h: nat, root: bool, reply: spec_fn(nat, nat) -> Reply)
    requires valid(t, h, root),
    ensures match m_search(t, h, reply) {
        Searched::Pair(p) => pair_ok(t, h, p),
        Searched::Edge(p) => path_ok(t, h, p),
    },
    decreases h,
{
    scan_props(t.count, 0, h, reply);
    let (i, found) = scan(t.count, 0, h, reply);
    if !found && h > 0 {
        assert(valid(t.kids[i as int], (h - 1) as nat, false));
        search_paths_ok(t.kids[i as int], (h - 1) as nat, false, reply);
        match m_search(t.kids[i as int], (h - 1) as nat, reply) {
            Searched::Pair(p) => { assert((seq![i] + p).subrange(1, (seq![i] + p).len() as int) =~= p); },
            Searched::Edge(p) => { assert((seq![i] + p).subrange(1, (seq![i] + p).len() as int) =~= p); },
        }
    }
}

/// The insert path from a search: the vacant edge of a search of the map's
/// root gives the premises of every level of `commit_insert` and `plan_insert`.
pub proof fn searched_insert_premises(t: Tree, h: nat, reply: spec_fn(nat, nat) -> Reply)
    requires valid(t, h, true),
    ensures match m_search(t, h, reply) {
        Searched::Pair(p) => pair_ok(t, h, p),
        Searched::Edge(p) => path_ok(t, h, p) && insert_premises(t, h, h, p),
    },
{
    search_paths_ok(t, h, true, reply);
    match m_search(t, h, reply) {
        Searched::Edge(p) => insert_premises_hold(t, h, h, true, p),
        _ => {},
    }
}


// `node::move_suffix` and `node::remove_leaf` in the model, the two node
// kernels of `try_split_off` and `remove_at`, with the refinement lemmas that
// take exactly the Kani statements as hypotheses.
pub open spec fn m_move_suffix(t: Tree, i: nat, r0: Tree) -> (Tree, Tree) {
    if t.kids.len() == 0 {
        (Tree { count: i, kids: Seq::empty() }, Tree { count: (t.count - i) as nat, kids: Seq::empty() })
    } else {
        (Tree { count: i, kids: t.kids.subrange(0, i + 1 as int) },
         Tree { count: (t.count - i) as nat, kids: seq![r0] + t.kids.subrange(i + 1 as int, t.kids.len() as int) })
    }
}

pub open spec fn m_remove_leaf(t: Tree) -> Tree {
    Tree { count: (t.count - 1) as nat, kids: t.kids }
}

pub proof fn move_suffix_refines(ol: Node, or: Node, nl: Node, nr: Node, i: usize, internal: bool,
    sub: spec_fn(usize) -> Tree)
    requires spec_move_suffix_post(ol, or, nl, nr, i, internal),
    ensures
        abs(nl, internal, sub) == m_move_suffix(abs(ol, internal, sub), i as nat, sub(or.kids[0])).0,
        abs(nr, internal, sub) == m_move_suffix(abs(ol, internal, sub), i as nat, sub(or.kids[0])).1,
{
    let t = abs(ol, internal, sub);
    if internal {
        assert(abs(nl, internal, sub).kids =~= t.kids.subrange(0, i + 1 as int));
        assert(abs(nr, internal, sub).kids =~= seq![sub(or.kids[0])] + t.kids.subrange(i + 1 as int, t.kids.len() as int));
    }
}

pub proof fn remove_leaf_refines(old: Node, new: Node, i: usize, sub: spec_fn(usize) -> Tree)
    requires spec_remove_leaf_post(old, new, i),
    ensures abs(new, false, sub) == m_remove_leaf(abs(old, false, sub)),
{
    assert(abs(new, false, sub).kids =~= abs(old, false, sub).kids);
}

/// `msplit` is `m_move_suffix` at every level: the left node keeps edge `i`,
/// whose subtree is split further, and the pillar node's edge zero takes the
/// right part of that child.
pub proof fn msplit_is_move_suffix(t: Tree, h: nat, path: Seq<nat>)
    requires loose(t, h), spath_ok(t, h, path),
    ensures
        h == 0 ==> msplit(t, h, path) == m_move_suffix(t, path[0], t),
        h > 0 ==> ({
            let rest = path.subrange(1, path.len() as int);
            let (lc, rc) = msplit(t.kids[path[0] as int], (h - 1) as nat, rest);
            let (l, r) = m_move_suffix(t, path[0], rc);
            msplit(t, h, path) == (Tree { count: l.count, kids: l.kids.update(path[0] as int, lc) }, r)
        }),
{
    if h > 0 {
        let i = path[0];
        let rest = path.subrange(1, path.len() as int);
        let (lc, rc) = msplit(t.kids[i as int], (h - 1) as nat, rest);
        let (l, r) = m_move_suffix(t, i, rc);
        assert(t.kids.len() == t.count + 1);
        assert(l.kids.update(i as int, lc) =~= t.kids.subrange(0, i as int).push(lc));
        assert(r.kids =~= seq![rc] + t.kids.subrange((i + 1) as int, t.kids.len() as int));
    } else {
        assert(t.kids.len() == 0);
    }
}

/// `rem` at a leaf is `m_remove_leaf`.
pub proof fn rem_leaf_is_remove_leaf(t: Tree, path: Seq<nat>)
    ensures rem(t, 0, path) == m_remove_leaf(t),
{
}


// The path loop of `try_split_off` (a reviewed projection of the pinned
// product body): at each level the index moves right while the user's
// comparison says the stored key is below the split key. `below` is an
// arbitrary function of the level and the index.
pub open spec fn lscan(count: nat, i: nat, h: nat, below: spec_fn(nat, nat) -> bool) -> nat
    decreases count - i,
{
    if i < count && below(h, i) { lscan(count, i + 1, h, below) } else { i }
}

pub proof fn lscan_props(count: nat, i: nat, h: nat, below: spec_fn(nat, nat) -> bool)
    requires i <= count,
    ensures lscan(count, i, h, below) <= count,
    decreases count - i,
{
    if i < count && below(h, i) { lscan_props(count, i + 1, h, below); }
}

pub open spec fn m_split_path(t: Tree, h: nat, below: spec_fn(nat, nat) -> bool) -> Seq<nat>
    decreases h,
{
    let i = lscan(t.count, 0, h, below);
    if h == 0 { seq![i] } else { seq![i] + m_split_path(t.kids[i as int], (h - 1) as nat, below) }
}

/// Whatever the user's comparison replies, the path of `try_split_off` is
/// admitted by `msplit`.
pub proof fn split_path_ok(t: Tree, h: nat, below: spec_fn(nat, nat) -> bool)
    requires loose(t, h),
    ensures spath_ok(t, h, m_split_path(t, h, below)),
    decreases h,
{
    let i = lscan(t.count, 0, h, below);
    lscan_props(t.count, 0, h, below);
    if h > 0 {
        assert(loose(t.kids[i as int], (h - 1) as nat));
        split_path_ok(t.kids[i as int], (h - 1) as nat, below);
        let p = m_split_path(t, h, below);
        assert(p.subrange(1, p.len() as int) =~= m_split_path(t.kids[i as int], (h - 1) as nat, below));
    }
}

/// The cursor `commit_insert` returns: the inserted pair is at an index below
/// the count of the node that holds it after the leaf step.
pub proof fn place_returns_the_pair(t: Tree, e: nat, right: Option<Tree>)
    requires t.count <= 11, e <= t.count,
    ensures match place(t, e, right) {
        Ins::Fit(n) => e < n.count,
        Ins::Split(l, r) => if e <= splitpoint(e) { e < l.count } else { ((e - (splitpoint(e) + 1)) as nat) < r.count },
    },
{
}


// `node::set_child(node, i, child)` at any edge in the model, and the
// construction of `clone_node`: a node with the source's count whose edges
// `0..=count` are linked one by one to the clones of the source's children
// (the identity model: clone faithfulness is projection-only).
pub open spec fn m_link(t: Tree, i: nat, c: Tree) -> Tree {
    Tree { count: t.count, kids: t.kids.update(i as int, c) }
}

pub proof fn link_refines(old: Node, new: Node, i: usize, child: usize, child_count: usize, sub: spec_fn(usize) -> Tree)
    requires spec_link_post(old, new, i, child, child_count),
    ensures abs(new, true, sub) == m_link(abs(old, true, sub), i as nat, sub(child)),
{
    assert(abs(new, true, sub).kids =~= abs(old, true, sub).kids.update(i as int, sub(child)));
}

pub open spec fn links(t: Tree, s: Tree, k: nat) -> Tree
    decreases k,
{
    if k == 0 { t } else { m_link(links(t, s, (k - 1) as nat), (k - 1) as nat, m_clone(s.kids[k - 1])) }
}

proof fn links_prefix(t: Tree, s: Tree, k: nat)
    requires t.kids.len() == s.kids.len(), k <= s.kids.len(),
    ensures links(t, s, k).count == t.count, links(t, s, k).kids.len() == t.kids.len(),
        forall|j: int| 0 <= j < k ==> #[trigger] links(t, s, k).kids[j] == s.kids[j],
    decreases k,
{
    if k > 0 { links_prefix(t, s, (k - 1) as nat); }
}

/// After the pair loop (the count) and the child loop (every edge), the node
/// `clone_node` builds is the source node.
pub proof fn clone_links_give_the_source(t: Tree, s: Tree)
    requires t.count == s.count, t.kids.len() == s.kids.len(),
    ensures links(t, s, s.kids.len()) == s,
{
    links_prefix(t, s, s.kids.len());
    assert(links(t, s, s.kids.len()).kids =~= s.kids);
}


// Validity of the two maps of `try_split_off` (closing the induction for this
// writer). `msplit` leaves a spine on each side: every child off the border
// is a valid non-root subtree, and the border child is a spine one level
// down. `fix_border` then repairs top down; a repaired non-root node keeps at
// least 6 pairs, so a merge below it leaves it at least 5.
pub open spec fn bidx(t: Tree, left: bool) -> nat { if left { 0 } else { t.count } }

pub open spec fn spine(t: Tree, h: nat, left: bool) -> bool
    decreases h,
{
    t.count <= 11 && if h == 0 { t.kids.len() == 0 } else {
        t.kids.len() == t.count + 1
            && (forall|j: int| 0 <= j < t.kids.len() && j != bidx(t, left) ==> valid(#[trigger] t.kids[j], (h - 1) as nat, false))
            && spine(t.kids[bidx(t, left) as int], (h - 1) as nat, left)
    }
}

/// Closed counts and valid non-root children, without a floor on the node itself.
pub open spec fn kids_valid(t: Tree, h: nat) -> bool {
    t.count <= 11 && if h == 0 { t.kids.len() == 0 } else {
        t.kids.len() == t.count + 1
            && forall|j: int| 0 <= j < t.kids.len() ==> valid(#[trigger] t.kids[j], (h - 1) as nat, false)
    }
}

proof fn valid_is_spine(t: Tree, h: nat, root: bool, left: bool)
    requires valid(t, h, root),
    ensures spine(t, h, left),
    decreases h,
{
    if h > 0 {
        valid_is_spine(t.kids[bidx(t, left) as int], (h - 1) as nat, false, left);
    }
}

proof fn msplit_spine(t: Tree, h: nat, root: bool, path: Seq<nat>)
    requires valid(t, h, root), spath_ok(t, h, path),
    ensures spine(msplit(t, h, path).0, h, false), spine(msplit(t, h, path).1, h, true),
    decreases h,
{
    if h > 0 {
        let i = path[0];
        let rest = path.subrange(1, path.len() as int);
        let c = t.kids[i as int];
        msplit_spine(c, (h - 1) as nat, false, rest);
        let (lc, rc) = msplit(c, (h - 1) as nat, rest);
        let (l, r) = msplit(t, h, path);
        assert(l.kids =~= t.kids.subrange(0, i as int).push(lc));
        assert(l.kids[i as int] == lc);
        assert forall|j: int| 0 <= j < l.kids.len() && j != bidx(l, false) implies
            valid(#[trigger] l.kids[j], (h - 1) as nat, false) by {
            assert(l.kids[j] == t.kids[j]);
        }
        assert(r.kids[0] == rc);
        assert forall|j: int| 0 <= j < r.kids.len() && j != bidx(r, true) implies
            valid(#[trigger] r.kids[j], (h - 1) as nat, false) by {
            assert(r.kids[j] == t.kids[j + i]);
        }
    }
}

proof fn shrink_spine(t: Tree, h: nat, left: bool)
    requires spine(t, h, left),
    ensures spine(shrink_all(t, h).0, shrink_all(t, h).1, left),
        shrink_all(t, h).1 > 0 ==> shrink_all(t, h).0.count >= 1,
    decreases h,
{
    if h > 0 && t.count == 0 {
        assert(bidx(t, left) == 0);
        shrink_spine(t.kids[0], (h - 1) as nat, left);
    }
}

proof fn kids_valid_floor(t: Tree, h: nat)
    requires kids_valid(t, h), t.count >= 5,
    ensures valid(t, h, false),
{
}

/// The steals of `fix_border` on a border child below its sibling's spare
/// pairs: the border child ends with at least 6 pairs (or as it was), the
/// sibling stays valid, the border child stays a spine.
proof fn steals_spine(p: Tree, h: nat, sep: nat, left: bool, k: nat)
    requires
        h > 0, p.count <= 11, sep < p.count, p.kids.len() == p.count + 1,
        p.kids[sep as int].count + p.kids[sep + 1 as int].count >= 11,
        p.kids[sep as int].count + p.kids[sep + 1 as int].count <= 22,
        left ==> spine(p.kids[sep as int], (h - 1) as nat, left) && valid(p.kids[sep + 1 as int], (h - 1) as nat, false),
        !left ==> spine(p.kids[sep + 1 as int], (h - 1) as nat, left) && valid(p.kids[sep as int], (h - 1) as nat, false),
        k + (if left { p.kids[sep as int].count } else { p.kids[sep + 1 as int].count }) >= 6,
    ensures ({
        let q = steals(p, sep, left, k);
        let (b, s) = if left { (q.kids[sep as int], q.kids[sep + 1 as int]) } else { (q.kids[sep + 1 as int], q.kids[sep as int]) };
        q.count == p.count && q.kids.len() == p.kids.len()
            && (forall|j: int| 0 <= j < p.kids.len() && j != sep && j != sep + 1 ==> #[trigger] q.kids[j] == p.kids[j])
            && b.count >= 6 && spine(b, (h - 1) as nat, left) && valid(s, (h - 1) as nat, false)
    }),
    decreases k,
{
    let n = if left { p.kids[sep as int] } else { p.kids[sep + 1 as int] };
    if k > 0 && n.count < 6 {
        let q = if left { m_steal_right(p, sep) } else { m_steal_left(p, sep) };
        let a = p.kids[sep as int];
        let b = p.kids[sep + 1 as int];
        let g = (h - 1) as nat;
        if left {
            let na = q.kids[sep as int];
            let nb = q.kids[sep + 1 as int];
            assert(b.count >= 6);
            if g > 0 {
                assert(na.kids =~= a.kids.push(b.kids[0]));
                assert(valid(b.kids[0], (g - 1) as nat, false));
                assert forall|j: int| 0 <= j < na.kids.len() && j != bidx(na, left) implies
                    valid(#[trigger] na.kids[j], (g - 1) as nat, false) by {
                    if j < a.kids.len() { assert(na.kids[j] == a.kids[j]); }
                }
                assert(na.kids[0] == a.kids[0]);
                assert forall|j: int| 0 <= j < nb.kids.len() implies valid(#[trigger] nb.kids[j], (g - 1) as nat, false) by {
                    assert(nb.kids[j] == b.kids[j + 1]);
                }
            }
            assert(spine(na, g, left));
            assert(valid(nb, g, false));
        } else {
            let na = q.kids[sep as int];
            let nb = q.kids[sep + 1 as int];
            assert(a.count >= 6);
            if g > 0 {
                assert(nb.kids =~= seq![a.kids[a.count as int]] + b.kids);
                assert(valid(a.kids[a.count as int], (g - 1) as nat, false));
                assert forall|j: int| 0 <= j < nb.kids.len() && j != bidx(nb, left) implies
                    valid(#[trigger] nb.kids[j], (g - 1) as nat, false) by {
                    if j > 0 { assert(nb.kids[j] == b.kids[j - 1]); }
                }
                assert(nb.kids[bidx(nb, left) as int] == b.kids[bidx(b, left) as int]);
                assert forall|j: int| 0 <= j < na.kids.len() implies valid(#[trigger] na.kids[j], (g - 1) as nat, false) by {
                    assert(na.kids[j] == a.kids[j]);
                }
            }
            assert(spine(nb, g, left));
            assert(valid(na, g, false));
        }
        steals_spine(q, h, sep, left, (k - 1) as nat);
    }
}

/// `fix_border` below a node: closed counts and valid children everywhere,
/// and the node loses at most one pair (a merge of its border children).
pub proof fn border_valid(t: Tree, h: nat, left: bool, root: bool)
    requires spine(t, h, left), h > 0 ==> t.count >= 1, !root ==> t.count >= 6,
    ensures kids_valid(border(t, h, left), h), border(t, h, left).count + 1 >= t.count,
        border(t, h, left).count <= t.count,
    decreases h,
{
    if h > 0 {
        let g = (h - 1) as nat;
        let sep: nat = if left { 0 } else { (t.count - 1) as nat };
        let a = t.kids[sep as int];
        let b = t.kids[sep + 1 as int];
        if a.count + 1 + b.count <= 11 {
            let p = m_merge(t, sep);
            let m = Tree { count: a.count + b.count + 1, kids: a.kids + b.kids };
            assert(p.kids[sep as int] == m);
            if left {
                assert(bidx(t, left) == sep && sep + 1 != bidx(t, left));
                assert(spine(a, g, left));
                assert(valid(b, g, false));
            } else {
                assert(bidx(t, left) == sep + 1 && sep != bidx(t, left));
                assert(spine(b, g, left));
                assert(valid(a, g, false));
            }
            assert(m.count >= 6);
            if g > 0 {
                assert(a.kids.len() == a.count + 1 && b.kids.len() == b.count + 1);
                if left {
                    assert(m.kids[0] == a.kids[0]);
                    assert forall|j: int| 0 <= j < m.kids.len() && j != bidx(m, left) implies
                        valid(#[trigger] m.kids[j], (g - 1) as nat, false) by {
                        if j < a.kids.len() { assert(m.kids[j] == a.kids[j]); } else { assert(m.kids[j] == b.kids[j - a.kids.len()]); }
                    }
                } else {
                    assert(m.kids[bidx(m, left) as int] == b.kids[bidx(b, left) as int]);
                    assert forall|j: int| 0 <= j < m.kids.len() && j != bidx(m, left) implies
                        valid(#[trigger] m.kids[j], (g - 1) as nat, false) by {
                        if j < a.kids.len() { assert(m.kids[j] == a.kids[j]); } else { assert(m.kids[j] == b.kids[j - a.kids.len()]); }
                    }
                }
            }
            assert(spine(m, g, left));
            border_valid(m, g, left, false);
            kids_valid_floor(border(m, g, left), g);
            let u = border(t, h, left);
            assert(u.kids =~= p.kids.update(sep as int, border(m, g, left)));
            assert forall|j: int| 0 <= j < u.kids.len() implies valid(#[trigger] u.kids[j], g, false) by {
                if j < sep { assert(u.kids[j] == t.kids[j]); }
                else if j > sep { assert(u.kids[j] == t.kids[j + 1]); }
            }
        } else {
            let p = steals(t, sep, left, 6);
            let j0: nat = if left { sep } else { sep + 1 };
            if left {
                assert(bidx(t, left) == sep && sep + 1 != bidx(t, left));
                assert(spine(a, g, left));
                assert(valid(b, g, false));
            } else {
                assert(bidx(t, left) == sep + 1 && sep != bidx(t, left));
                assert(spine(b, g, left));
                assert(valid(a, g, false));
            }
            assert(a.count <= 11 && b.count <= 11);
            steals_spine(t, h, sep, left, 6);
            border_valid(p.kids[j0 as int], g, left, false);
            kids_valid_floor(border(p.kids[j0 as int], g, left), g);
            let u = border(t, h, left);
            assert(u.kids =~= p.kids.update(j0 as int, border(p.kids[j0 as int], g, left)));
            assert forall|j: int| 0 <= j < u.kids.len() implies valid(#[trigger] u.kids[j], g, false) by {
                if j != j0 && j != sep && j != sep + 1 { assert(u.kids[j] == t.kids[j]); }
            }
        }
    }
}

/// Each map of `try_split_off` is valid after `fix_border`: shrink, repair,
/// shrink (`side`).
pub proof fn side_valid(t: Tree, h: nat, left: bool)
    requires spine(t, h, left),
    ensures valid(side(t, h, left).0, side(t, h, left).1, true),
{
    shrink_spine(t, h, left);
    let (a, ha) = shrink_all(t, h);
    border_valid(a, ha, left, true);
    let u = border(a, ha, left);
    if ha > 0 && u.count == 0 {
        let c = u.kids[0];
        assert(valid(c, (ha - 1) as nat, false));
        assert(shrink_all(c, (ha - 1) as nat) == (c, (ha - 1) as nat));
        assert(shrink_all(u, ha) == shrink_all(c, (ha - 1) as nat));
    } else {
        assert(shrink_all(u, ha) == (u, ha));
    }
}

pub proof fn split_off_valid(t: Tree, h: nat, path: Seq<nat>)
    requires valid(t, h, true), spath_ok(t, h, path),
    ensures
        valid(side(msplit(t, h, path).0, h, false).0, side(msplit(t, h, path).0, h, false).1, true),
        valid(side(msplit(t, h, path).1, h, true).0, side(msplit(t, h, path).1, h, true).1, true),
{
    msplit_spine(t, h, true, path);
    side_valid(msplit(t, h, path).0, h, false);
    side_valid(msplit(t, h, path).1, h, true);
}


// `fix_packed_border` (a reviewed projection of the pinned product body): top
// down along the right border of a packed tree, the border child takes pairs
// from its full left sibling until it holds 5 (at most 5 steals), then the
// repair descends into it. The output of the packed construction is valid.
pub open spec fn psteals(p: Tree, i: nat, k: nat) -> Tree
    decreases k,
{
    if k == 0 || p.kids[i + 1 as int].count >= 5 { p } else { psteals(m_steal_left(p, i), i, (k - 1) as nat) }
}

pub open spec fn fix_packed(t: Tree, h: nat) -> Tree
    decreases h,
{
    if h == 0 || t.count == 0 { t } else {
        let i = (t.count - 1) as nat;
        let p = psteals(t, i, 5);
        Tree { count: p.count, kids: p.kids.update(i + 1 as int, fix_packed(p.kids[i + 1 as int], (h - 1) as nat)) }
    }
}

proof fn full_is_valid(t: Tree, h: nat)
    requires full(t, h),
    ensures valid(t, h, false), packed(t, h),
    decreases h,
{
    if h > 0 {
        assert forall|j: int| 0 <= j < t.kids.len() implies valid(#[trigger] t.kids[j], (h - 1) as nat, false)
            && packed(t.kids[j], (h - 1) as nat) by {
            full_is_valid(t.kids[j], (h - 1) as nat);
        }
    }
}

/// A left sibling that has given pairs away: closed count, full children.
pub open spec fn spent(l: Tree, g: nat) -> bool {
    l.count <= 11 && if g == 0 { l.kids.len() == 0 } else {
        l.kids.len() == l.count + 1 && forall|j: int| 0 <= j < l.kids.len() ==> full(#[trigger] l.kids[j], (g - 1) as nat)
    }
}

proof fn spent_valid(l: Tree, g: nat)
    requires spent(l, g), l.count >= 5,
    ensures valid(l, g, false),
{
    if g > 0 {
        assert forall|j: int| 0 <= j < l.kids.len() implies valid(#[trigger] l.kids[j], (g - 1) as nat, false) by {
            full_is_valid(l.kids[j], (g - 1) as nat);
        }
    }
}

proof fn psteals_props(p: Tree, h: nat, i: nat, k: nat)
    requires
        h > 0, p.count <= 11, i + 1 == p.count, p.kids.len() == p.count + 1,
        spent(p.kids[i as int], (h - 1) as nat), packed(p.kids[i + 1 as int], (h - 1) as nat),
        p.kids[i as int].count + p.kids[i + 1 as int].count >= 11,
        p.kids[i + 1 as int].count >= 5 ==> p.kids[i as int].count >= 6,
        p.kids[i + 1 as int].count + k >= 5,
    ensures ({
        let q = psteals(p, i, k);
        q.count == p.count && q.kids.len() == p.kids.len()
            && (forall|j: int| 0 <= j < i ==> #[trigger] q.kids[j] == p.kids[j])
            && spent(q.kids[i as int], (h - 1) as nat) && q.kids[i as int].count >= 6
            && packed(q.kids[i + 1 as int], (h - 1) as nat) && q.kids[i + 1 as int].count >= 5
    }),
    decreases k,
{
    let l = p.kids[i as int];
    let r = p.kids[i + 1 as int];
    let g = (h - 1) as nat;
    if r.count >= 5 {
        assert(l.count >= 6);
    } else {
        let q = m_steal_left(p, i);
        let nl = q.kids[i as int];
        let nr = q.kids[i + 1 as int];
        assert(l.count >= 7);
        if g > 0 {
            assert(full(l.kids[l.count as int], (g - 1) as nat));
            assert forall|j: int| 0 <= j < nl.kids.len() implies full(#[trigger] nl.kids[j], (g - 1) as nat) by {
                assert(nl.kids[j] == l.kids[j]);
            }
            assert(nr.kids =~= seq![l.kids[l.count as int]] + r.kids);
            assert forall|j: int| 0 <= j < nr.count implies full(#[trigger] nr.kids[j], (g - 1) as nat) by {
                if j > 0 { assert(nr.kids[j] == r.kids[j - 1]); }
            }
            assert(nr.kids[nr.count as int] == r.kids[r.count as int]);
        }
        assert(spent(nl, g));
        assert(packed(nr, g));
        psteals_props(q, h, i, (k - 1) as nat);
    }
}

/// The border repair of a packed tree gives valid children everywhere and
/// keeps the node's count.
pub proof fn fix_packed_valid(t: Tree, h: nat)
    requires packed(t, h), h > 0 ==> t.count >= 1,
    ensures kids_valid(fix_packed(t, h), h), fix_packed(t, h).count == t.count,
    decreases h,
{
    if h > 0 {
        let g = (h - 1) as nat;
        let i = (t.count - 1) as nat;
        full_is_valid(t.kids[i as int], g);
        assert(spent(t.kids[i as int], g));
        psteals_props(t, h, i, 5);
        let p = psteals(t, i, 5);
        fix_packed_valid(p.kids[i + 1 as int], g);
        kids_valid_floor(fix_packed(p.kids[i + 1 as int], g), g);
        spent_valid(p.kids[i as int], g);
        let u = fix_packed(t, h);
        assert(u.kids =~= p.kids.update(i + 1 as int, fix_packed(p.kids[i + 1 as int], g)));
        assert forall|j: int| 0 <= j < u.kids.len() implies valid(#[trigger] u.kids[j], g, false) by {
            if j < i { assert(u.kids[j] == t.kids[j]); full_is_valid(t.kids[j], g); }
        }
    }
}

/// The map after the packed construction and `fix_packed_border` is valid.
pub proof fn packed_construction_valid(t: Tree, h: nat)
    requires packed(t, h), h > 0 ==> t.count >= 1,
    ensures valid(fix_packed(t, h), h, true),
{
    fix_packed_valid(t, h);
}


// The cursors `remove_at` receives (reviewed projections of the pinned
// product bodies): `Cursor::first`/`Cursor::last` descend the first or last
// edges to a leaf with pairs; an internal pair found by `search` is first
// swapped with its predecessor, the last pair of the last leaf of the subtree
// left of it (`Cursor::last` of that child). Each gives a removal path.
pub open spec fn first_path(t: Tree, h: nat) -> Seq<nat>
    decreases h,
{
    if h == 0 { seq![0nat] } else { seq![0nat] + first_path(t.kids[0], (h - 1) as nat) }
}

pub open spec fn last_path(t: Tree, h: nat) -> Seq<nat>
    decreases h,
{
    if h == 0 { seq![(t.count - 1) as nat] } else { seq![t.count] + last_path(t.kids[t.count as int], (h - 1) as nat) }
}

pub proof fn first_path_ok(t: Tree, h: nat, root: bool)
    requires valid(t, h, root), h == 0 ==> t.count >= 1,
    ensures rpath_ok(t, h, first_path(t, h)),
    decreases h,
{
    if h > 0 {
        first_path_ok(t.kids[0], (h - 1) as nat, false);
        let p = first_path(t, h);
        assert(p.subrange(1, p.len() as int) =~= first_path(t.kids[0], (h - 1) as nat));
    }
}

pub proof fn last_path_ok(t: Tree, h: nat, root: bool)
    requires valid(t, h, root), h == 0 ==> t.count >= 1,
    ensures rpath_ok(t, h, last_path(t, h)),
    decreases h,
{
    if h > 0 {
        last_path_ok(t.kids[t.count as int], (h - 1) as nat, false);
        let p = last_path(t, h);
        assert(p.subrange(1, p.len() as int) =~= last_path(t.kids[t.count as int], (h - 1) as nat));
    }
}

pub open spec fn pred_path(t: Tree, h: nat, p: Seq<nat>) -> Seq<nat>
    decreases h,
{
    if h == 0 { p }
    else if p.len() <= 1 { seq![p[0]] + last_path(t.kids[p[0] as int], (h - 1) as nat) }
    else { seq![p[0]] + pred_path(t.kids[p[0] as int], (h - 1) as nat, p.subrange(1, p.len() as int)) }
}

/// The pair `remove_at` removes is at a removal path: the found pair itself
/// at a leaf, else its predecessor.
pub proof fn pred_path_ok(t: Tree, h: nat, root: bool, p: Seq<nat>)
    requires valid(t, h, root), pair_ok(t, h, p),
    ensures rpath_ok(t, h, pred_path(t, h, p)),
    decreases h,
{
    if h > 0 {
        let c = t.kids[p[0] as int];
        if p.len() <= 1 {
            last_path_ok(c, (h - 1) as nat, false);
            let q = pred_path(t, h, p);
            assert(q.subrange(1, q.len() as int) =~= last_path(c, (h - 1) as nat));
        } else {
            pred_path_ok(c, (h - 1) as nat, false, p.subrange(1, p.len() as int));
            let q = pred_path(t, h, p);
            assert(q.subrange(1, q.len() as int) =~= pred_path(c, (h - 1) as nat, p.subrange(1, p.len() as int)));
        }
    } else {
        assert(p.len() == 1);
    }
}

/// The removal writer keeps the map valid for every cursor its projected
/// callers pass: a found pair (`search`) or the first or last pair.
pub proof fn removal_valid(t: Tree, h: nat, p: Seq<nat>)
    requires valid(t, h, true), pair_ok(t, h, p) || p == first_path(t, h) || p == last_path(t, h),
        h == 0 ==> t.count >= 1,
    ensures valid(rem_root(t, h, if pair_ok(t, h, p) { pred_path(t, h, p) } else { p }).0,
        rem_root(t, h, if pair_ok(t, h, p) { pred_path(t, h, p) } else { p }).1, true),
{
    if pair_ok(t, h, p) {
        pred_path_ok(t, h, true, p);
        rem_root_words(t, h, pred_path(t, h, p));
    } else if p == first_path(t, h) {
        first_path_ok(t, h, true);
        rem_root_words(t, h, p);
    } else {
        last_path_ok(t, h, true);
        rem_root_words(t, h, p);
    }
}

}
